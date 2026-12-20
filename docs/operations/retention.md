# Retencja danych i czyszczenie (#342, ADR-042)

Polecenie: `python -m app.maintenance purge [--dry-run] [--only KATEGORIA ...] [--analysis-days N ...]`.

```sh
# podgląd (nic nie usuwa i nie bierze blokady): jedna linia JSON ze stanem per kategoria
docker compose --profile maintenance run --rm -T retention-purge python -m app.maintenance purge --dry-run
# wykonanie
docker compose --profile maintenance run --rm -T retention-purge
```

Wyjście: jedna linia JSON na stdout (`found` = ile elementów spełnia politykę, `deleted` = ile usunięto, w `--dry-run` zawsze 0, dla plików także `bytes_found`/`bytes_freed`). Kod wyjścia: `0` gotowe, `1` błąd w co najmniej jednej kategorii (pozostałe wykonano), `2` błąd użycia, `3` inne czyszczenie trzyma blokadę (nic nie zrobiono, można ponowić).

## Polityka i progi

| Kategoria (`--only`) | Co jest usuwane | Próg (zmienna środowiska, domyślnie) |
|---|---|---|
| `analyses` | analizy bez odczytu: `GREATEST(analyzed_at, last_accessed_at)` starsze niż próg, razem z wierszami potomnymi (strefy, parametry, POG, infrastruktura, ryzyka, rekordy źródeł, przypięty dokument); zostaje znacznik `analysis_tombstones` (sam identyfikator) | `RETENTION_ANALYSIS_DAYS` = 365 |
| `analysis_jobs` | zakończone zadania analizy asynchronicznej (`succeeded`/`failed`/`cancelled`) starsze niż próg; wynik analizy zostaje (zadanie wskazuje go kluczem obcym `ON DELETE SET NULL`) | `RETENTION_ANALYSIS_JOB_HOURS` = 24 |
| `rate_limit_counters` | wiersze limitera (#339) starsze niż próg | `RETENTION_RATE_LIMIT_COUNTER_HOURS` = 24 |
| `llm_cache` | `mpzp_llm_extractions` starsze niż próg (jak `planning purge-llm-cache`) | `MPZP_LLM_CACHE_RETENTION_DAYS` = 180 |
| `tile_cache` | pliki kafli w `MAP_TILE_CACHE_DIR` nieodświeżane dłużej niż próg; katalog kafli NMT (`TERRAIN_TILES_CACHE_DIR`) jest pomijany | `RETENTION_TILE_CACHE_DAYS` = 45 (powyżej `ORTO_TILE_STALE_TTL_SECONDS` = 30 dni) |
| `import_artifacts` | **pliki** oryginałów importu, do których odwołują się wyłącznie wydania spoza „aktywne + N poprzednich” (na źródło i zakres), starsze niż minimalny wiek, niewskazywane przez rastry, dokumenty ani słownik adresów; wiersze `source_artifacts` (SHA-256, adres, rozmiar) zostają | `RETENTION_IMPORT_ARTIFACT_KEEP_RELEASES` = 2, `RETENTION_IMPORT_ARTIFACT_MIN_AGE_DAYS` = 30 |

Partia: `RETENTION_BATCH_SIZE` = 200 wierszy na transakcję. Każdy próg ma odpowiednik w wierszu poleceń (`--analysis-days`, `--tile-cache-days`, `--artifact-keep-releases`, `--artifact-min-age-days`, `--rate-limit-counter-hours`, `--llm-cache-days`, `--batch-size`).

## Współbieżność z aplikacją

* Dwa czyszczenia nie nakładają się: sesyjna blokada doradcza PostgreSQL (`retention-purge`); drugie kończy się kodem 3.
* Analizy są usuwane partiami w osobnych transakcjach (`FOR UPDATE SKIP LOCKED` z ponownym sprawdzeniem progu), więc odczyt analizy w trakcie czyszczenia ani go nie blokuje, ani nie traci znacznika; analiza odczytana w ostatniej chwili zostaje.
* Odczyt wyniku (raport, załącznik, pakiet audytowy, eksport, wydanie linków, trafienie w cache analizy) ustawia `analyses.last_accessed_at`, co najwyżej raz na dobę na analizę (jedno `UPDATE` na osobnym połączeniu; błąd znacznika nie psuje odpowiedzi).
* Pliki kafli usunięte równolegle z przycinaniem w aplikacji są ignorowane; brakujący kafel jest po prostu pobierany ponownie.

## Odpowiedź API po czyszczeniu

Raport, załącznik, pakiet audytowy, eksport, linki, dokument przypięty i wznowienie dla usuniętej analizy zwracają `404` z `ErrorResponse`: `error = ANALYSIS_EXPIRED`, `detail` = „Analiza wygasła: …”, `request_id` (nagłówek `X-Request-ID`). Nieistniejący identyfikator nadal daje `404 NOT_FOUND`. Token dostępu jest podpisany (HMAC) i niezależny od wiersza analizy, więc ważny jeszcze link dostaje komunikat o wygaśnięciu, a nie 403 ani 500.

## Harmonogram

Nie dodano do `import-scheduler` (ten proces działa na partycjach importu i kolejce zleceń; czyszczenie jest jednorazowe i niezależne). Zalecany cron hosta (co noc, poza godzinami szczytu; uruchomienia mogą się nakładać — blokada chroni):

```cron
30 2 * * *  cd /ścieżka/do/repo && docker compose --profile maintenance run --rm -T retention-purge >> logs/cron/retention.log 2>&1
```

Przed pierwszym wdrożeniem uruchom `--dry-run` i sprawdź liczby (szczególnie `analyses` i `import_artifacts`).
