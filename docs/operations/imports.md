# Operacje: harmonogram, panel i wycofanie importów krajowych (BK-806)

Decyzja architektoniczna: [ADR-033](../adr/ADR-033-harmonogram-importu-krajowego.md). Scheduler jest osobnym procesem tego samego
modularnego monolitu z trwałą kolejką w PostgreSQL — bez zewnętrznej kolejki.

## Model

- **Partycja** = para `(źródło, TERYT)` w `import_partitions`: stan (`idle|running|succeeded|failed|blocked`), dzierżawa
  (`lease_owner`, `lease_until`), checkpoint, liczniki niepowodzeń, termin następnej próby, SHA treści, liczności.
- **Przejęcie** jednym atomowym `UPDATE … FOR UPDATE SKIP LOCKED` z blokadą doradczą `pg_try_advisory_xact_lock` na `źródło+TERYT`:
  dwie instancje nigdy nie importują tego samego zakresu; partycja z wygasłą dzierżawą (zabity proces) jest przejmowana z
  checkpointem, a spóźniony worker nie może zapisać wyniku (`complete`/`save_checkpoint` zwracają `False`).
- **Wznowienie**: runner dostaje `resume` (ostatni checkpoint) i wznawia od niego — nic nie ginie ani nie jest zapisywane drugi raz.
- **Deduplikacja po SHA**: identyczna treść przy odświeżeniu to `unchanged` (bez ponownej publikacji).
- **Backoff**: wykładniczy (domyślnie 60 s × 2ⁿ, maks. 6 h) z deterministycznym rozrzutem ±10%. Wady danych (`qa_*`, `gml_*`,
  `contract_*`) **blokują** partycję do zmiany danych — ponowienie dałoby ten sam wynik.
- **Budżety**: limit żądań na host na minutę (`IMPORT_BUDGET_REQUESTS_PER_HOST_PER_MINUTE`, domyślnie 60) i okno bajtów
  (`IMPORT_BUDGET_BYTES_PER_WINDOW`, domyślnie 8 GiB/h). Przekroczenie oddaje partycje (bez trzymania dzierżaw) do następnego cyklu.
- **Wydania** (`import_release_manifests`): manifest powstaje atomowo; jest **aktywny wyłącznie przy komplecie sukcesów** wszystkich
  oczekiwanych partycji. Niepełny wynik zapisuje się jako `partial` z rzeczywistym pokryciem, a aktywne wskazanie się nie zmienia.
  Rollout: `pilot → region → national`; etap wymaga aktywnego, kompletnego wydania etapu poprzedniego.
- **Wycofanie** przestawia aktywne wskazanie na poprzednie kompletne wydanie; historia (manifesty, raporty zapisane wcześniej)
  zostaje — manifest jest niezmienny.
- **Alerty** (`import_alert_state`): klucze `import:<źródło>:health` i `…:freshness`. Wysyłka tylko przy zmianie stanu/progu
  (`opened`, `changed`, `recovered`) oraz przypomnienie po `IMPORT_ALERT_REMINDER_HOURS`; identyczne kolejne błędy nie spamują.
  Kanały: log oraz opcjonalny webhook (`IMPORT_ALERT_WEBHOOK_URL`, https). **Adres webhooka jest sekretem** — w logach pojawia się
  wyłącznie host, a wpisy `httpx` zawierające adres są odfiltrowane.

## Uruchomienie

```bash
docker compose --profile scheduler up -d import-scheduler
docker compose run --rm backend python -m app.modules.imports scheduler seed --source pog_app     # zakłada partycje z wykazu RU
docker compose run --rm backend python -m app.modules.imports scheduler run --source pog_app --once
docker compose run --rm backend python -m app.modules.imports scheduler publish --source pog_app --stage pilot --terc-prefix 12
docker compose run --rm backend python -m app.modules.imports scheduler rollback --source pog_app --reason "wadliwe wydanie"
docker compose run --rm backend python -m app.modules.imports scheduler status --source pog_app
```

Kody wyjścia: `0` ok, `1` błąd, `3` cykl z niepowodzeniami partycji albo wydanie niepełne (nieaktywne).

## Panel operacyjny

Strona `/operations` (frontend) czyta `GET /api/v1/operations/imports` i pokazuje rzeczywiste: pokrycie (z wyników partycji),
świeżość i opóźnienie, nieudane przebiegi z kodami, liczności, otwarte alerty oraz historię wydań z publikacją i wycofaniem.
Endpointy `/api/v1/operations/*` wymagają `X-Admin-Key` z `ADMIN_API_KEYS`; bez skonfigurowanych kluczy są wyłączone (403).
Klucz nie jest zapisywany w przeglądarce. Wycofanie wymaga powodu i drugiego potwierdzenia; operator z klucza trafia do logu.

Liczności: „Akty w partycjach” to akty gminy przetworzone w przebiegu **oraz** niezmienione (nie pobierane ponownie), a „pobrano” to bajty
zmierzone przez potok importu — przebieg bez zmian ma 0 B i nie jest błędem. Otwarty alert pokazuje przyczynę z ostatniej obserwacji
(pole `detail`: pokrycie, liczba partycji z błędem, kody błędów); alert zdrowia otwiera się też przy pokryciu poniżej
`IMPORT_ALERT_MIN_COVERAGE_PCT` (domyślnie 90%), nawet gdy żadna partycja nie ma błędu — tak jest w trakcie pierwszego wdrożenia.

## Reakcja na typowe stany

| Objaw | Znaczenie | Działanie |
| --- | --- | --- |
| partycja `blocked`, kod `qa_rejected`/`gml_*` | wada danych źródła | sprawdź akt w RU; po poprawie danych ustaw partycję na `idle` |
| partycja `failed`, rosnące „następna próba” | błąd operacyjny (HTTP, limit czasu) | poczekaj na backoff; sprawdź usługę źródłową |
| wydanie `partial` | nie wszystkie partycje etapu mają sukces | to nie jest wydanie krajowe — aktywne pozostaje poprzednie |
| alert `health` bez błędnych partycji | pokrycie poniżej progu (import jeszcze trwa) | poczekaj na kolejne cykle albo obniż próg na czas wdrożenia |
| alert `freshness` | brak udanego importu od `IMPORT_ALERT_STALE_HOURS` | sprawdź proces `import-scheduler` i dzierżawy |

## Próba obciążeniowa

`pytest -m load tests/test_import_scheduler.py -s` (zamrożone dane lokalne, atrapa runnera, bez sieci): 2 500 partycji, limit
60 żądań/min/host i 200 kB/min — wynik w [odbiorze BK-806](../evaluation/bk-801-806-verification.md).


## Pozwolenia na budowę z plików GUNB (`gunb_rwdz`, BK-804)

Źródło ma 18 partycji: 16 plików decyzji (`woj-02` … `woj-32`) i 2 pliki zgłoszeń (`zgl-2016-2021`, `zgl-2022-up`); host `wyszukiwarka.gunb.gov.pl`.

```bash
python -m app.modules.imports permits --list                    # klucze partycji
python -m app.modules.imports permits --partition woj-12        # import ręczny (JSON na stdout)
python -m app.modules.imports scheduler seed --source gunb_rwdz # 18 partycji w harmonogramie
python -m app.modules.imports scheduler run --source gunb_rwdz --once
```

* `HEAD` przed pobraniem: te same `ETag`/`Last-Modified` i ta sama wersja parsera → **0 B**; zmienione nagłówki, ta sama treść (SHA-256) → pobranie bez zapisu.
* Wymiana partycji jest jedną transakcją; błąd w środku strumienia zostawia poprzednią wersję. Kody `contract_*` (zmieniony układ kolumn, uszkodzony ZIP) blokują partycję.
* Rozmiar: ok. 0,5 GB do pobrania (18 plików) i ok. 9 mln rekordów; pokrycie i świeżość: `GET /api/v1/operations/imports?source=gunb_rwdz` (panel `/operations` pokazuje domyślnie `pog_app`); stan pliku = `Last-Modified` GUNB.
* Brak zaimportowanego pliku województwa to w wyniku analizy `no_coverage` (`PERMITS_PARTITION_NOT_IMPORTED`), nie „brak pozwoleń”.

## BDOT10k w harmonogramie (`bdot10k`, BK-803)

Partycja to powiat (TERYT, 4 cyfry); lista 380 powiatów pochodzi z katalogu paczek GUGiK (`PobieranieBDOT10k`, 48 KB, bez geometrii).

```bash
docker compose --profile scheduler run --rm import-scheduler python -m app.modules.imports scheduler seed --source bdot10k
docker compose --profile scheduler up -d import-scheduler-bdot      # odświeżanie co IMPORT_REFRESH_HOURS_BDOT (domyślnie 720 h)
python -m app.modules.imports bdot10k --powiat 1261                  # import ręczny (uzupełnia wydanie sprzed BK-803 o ścieżki i przystanki)
```

* Każdy przebieg pobiera paczkę powiatu (5–89 MB; adresy nie mają walidatorów `HEAD`), ale ta sama paczka (SHA-256) nie tworzy nowego wydania — dlatego okres to miesiąc,
  a budżet pobierania (`IMPORT_BUDGET_BYTES_PER_WINDOW`) i limit hosta ograniczają tempo. Całość to ok. 10 GB na cykl.
* Wydanie sprzed BK-803 (bez `bdot_network_features`) jest uzupełniane **w miejscu** przy ponownym imporcie tej samej paczki (`network_backfilled: 1` w statystykach);
  do tego czasu dostępność nie liczy przystanków i podaje `ACCESSIBILITY_STOPS_NOT_IMPORTED`.
* Wady paczki (`qa_bdot10k_package`, `gml_bdot10k_read`) blokują partycję do zmiany pliku; awaria sieci (`download_error`) ponawia z backoffem.

Usługi compose (profil `scheduler`): `import-scheduler` (POG), `import-scheduler-gunb`, `import-scheduler-bdot` — każda z własną kolejką partycji i okresem odświeżania.

## Jak prowadzić import krajowy 24/7 (rekomendacja)

1. **Jeden proces harmonogramu, kolejka w PostgreSQL** (już jest: ADR-033) — bez zewnętrznej kolejki; kilka replik dzieli kolejkę przez dzierżawy i `SKIP LOCKED`.
2. **Wolno i stale, nie hurtem:** jedna partycja naraz na host, limit 60 żądań/min/host, okno budżetu pobierania (bajty/dobę), backoff 1 min · 2ⁿ do 6 h. Najpierw pilotaż
   (powiat/województwo), potem region, na końcu kraj — każdy etap publikowany atomowo jako manifest wydania.
3. **Częstotliwość zależy od źródła:** pliki GUNB — codziennie nocą wystarczy sprawdzać `HEAD` (0 B), pełny import tylko przy zmianie; POG (RU) i BDOT10k — tygodniowo
   (`import_scheduler_refresh_hours`), bo zmieniają się rzadko; usługi na żądanie (RCN, ISOK, GDOŚ) nie wchodzą do harmonogramu.
4. **Bezpieczne zmiany:** wydanie jest aktywne tylko przy komplecie sukcesów partycji; wycofanie jednym poleceniem; alerty tylko przy zmianie stanu (spadek pokrycia poniżej 90%,
   nieudane partycje, opóźnienie).
5. **Operacje:** panel `/operations` (klucz administracyjny), webhook alertów, `status` w CLI, ręczny `--force` tylko po zmianie parsera.

## Strażnik schematu RU/APP (MP-15)

Skrypt `backend/scripts/check_ru_schema_drift.py` sprawdza, czy Rejestr Urbanistyczny zaczął oferować wydzielenia lub regulacje
dla MPZP (dziś `app-mpzp` ma 3 typy, a typy pochodne `WydzieleniePlanistyczne`/`Regulacja` w schemacie APP 3.0 są tylko planu
ogólnego). Pobiera GetCapabilities `app-mpzp` (opcjonalnie `app-pog`), DescribeFeatureType i wskazany w nim schemat, porównuje je
z zamrożonymi kopiami w `backend/tests/fixtures` i drukuje raport tekstowy oraz (opcjonalnie) JSON. Tylko odczyt, 3–5 żądań GET,
TLS zawsze zweryfikowany, klient `OgcClient` z allowlistą hostów (`rejestr-urbanistyczny.gov.pl`, `www.gov.pl`).

Kody wyjścia: `0` bez zmian, `1` zmiana neutralna, `2` zmiana istotna dla MPZP (nowy typ wydzielenia/regulacji, zmiana ich pól
albo typów bazowych, zmiana przestrzeni nazw, zniknięcie typu `app-mpzp`), `3` błąd pobrania lub odczytu (awaria nie jest „bez zmian”).
Wynik trafia do logu operacyjnego (`ru_schema_drift`: INFO przy braku zmian, WARNING przy zmianie z listą różnic w treści, ERROR przy kodzie 3).

```bash
docker run --rm --entrypoint python -w /app \
  -v "$PWD/backend/scripts:/app/scripts:ro" -v "$PWD/backend/app:/app/app:ro" -v "$PWD/backend/tests/fixtures:/app/tests/fixtures:ro" \
  dzialki-backend-test:latest -m scripts.check_ru_schema_drift --pog --json /tmp/ru_schema_drift.json
```

(W kontenerze łańcuch certyfikatów RU jest zaufany; na hoście z Pythonem z python.org weryfikacja TLS może się nie powieść —
nie wyłączaj jej.) Skrypt nie importuje `app.core.settings`, więc nie czyta `.env`.

**Uruchomienie cykliczne — decyzja właściciela.** Harmonogram BK-806 nie jest dołączony: opiera się na partycjach
`źródło + TERYT` w PostgreSQL (dzierżawy, checkpointy, manifesty wydań) i nie ma pojęcia zadania kontrolnego bez partycji, a
dołączenie wymagałoby nowego typu źródła, migracji i zmian w `scheduler.py`/`scheduler_repository.py`. Rekomendacja: raz w tygodniu
(np. poniedziałek rano) polecenie powyżej z crona hosta lub zadania zewnętrznego z `--json` do katalogu logów i alertem na
kod wyjścia `2` albo `3`; kod `1` do przeglądu przy okazji. Częstsze sprawdzanie nie ma sensu — schemat APP zmienia się rzadko.
Pierwszy alert `2` oznacza: ocenić nowy typ i zaplanować jego import (zob. backlog MP-15 i `docs/research/mpzp-parser-improvement-report.md`),
a po decyzji odświeżyć zamrożone kopie (`scripts/capture_ru_mpzp_fixtures.py`, `scripts/fetch_ru_contracts.py`).

## Wykaz gmin zasilających RU aktami MPZP (pkt 3.6, ADR-038 § 5)

```bash
docker compose --profile test run --rm -T -v "$PWD/backend/scripts:/app/scripts:ro" -v "$PWD/backend/app:/app/app" \
  --entrypoint python backend-test -m scripts.build_ru_mpzp_coverage
```

Czyta publiczny wykaz RU (`POST /api/public/published/query`, `planType = LOCAL_SPATIAL_DEVELOPMENT_PLAN`; ok. 190 żądań co 1,2 s, ~4 min) i zapisuje
`backend/app/data/ru_mpzp_coverage.json`. `--check` porównuje z plikiem (kod 1 — nowe lub zniknięte gminy). Kod 3 — błąd albo wykaz niekompletny; plik
zostaje bez zmian. Analiza stwierdza „gmina nie zasila RU” (`MPZP_RU_FEED_ABSENT`) tylko z wykazu kompletnego i nie starszego niż 45 dni, więc odświeżanie
co tydzień (szablon crona) zostawia zapas. Skrypt nie importuje `app.core.settings`.

