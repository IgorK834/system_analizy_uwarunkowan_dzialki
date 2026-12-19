# Operacje: wdrożenie z wieloma workerami i replikami (#339, ADR-041)

Jak uruchomić backend w więcej niż jednym procesie (`uvicorn --workers N`, `WEB_CONCURRENCY`) albo w kilku kontenerach z jedną bazą PostgreSQL tak, żeby limity, tokeny, migracje i pula połączeń zachowywały się jak przy jednym procesie.

## Lista kontrolna

1. **Stały klucz tokenów.** Ustaw `ACCESS_TOKEN_SECRETS=kid:sekret` (albo `ACCESS_TOKEN_SECRET`; `openssl rand -hex 32`). Przy `WEB_CONCURRENCY` > 1, `--workers N` (lub `-w N`) oraz `APP_ENV=production` aplikacja **odmawia startu** bez klucza (`StartupConfigurationError` przy imporcie `app.main`, kontener kończy się z błędem). Pusty klucz to losowy klucz każdego procesu: token podpisany przez jednego workera byłby odrzucony przez innego.
2. **Migracje osobnym krokiem.** `docker compose up` uruchamia najpierw jednorazową usługę `migrate` (`python -m app.db.migrate`); `backend`, `pog-sync`, `import-scheduler*`, `address-index-sync` i `demo-seed` czekają na jej sukces (`service_completed_successfully`) i mają `RUN_MIGRATIONS=false`. Ręcznie: `docker compose run --rm migrate`. W pipeline'ie wdrożeniowym uruchom `migrate` przed rozsunięciem replik.
3. **Wspólny limiter** (`RATE_LIMIT_BACKEND=postgres`, domyślnie): jeden limit na klienta i politykę dla wszystkich procesów i kontenerów z tą samą bazą.
4. **Pula połączeń.** Ustaw `DB_CONNECTION_BUDGET` poniżej `max_connections` bazy (domyślnie 80 przy 100) i liczbę procesów (`WEB_CONCURRENCY`); pula jest wyliczana automatycznie.
5. Za reverse proxy ustaw `RATE_LIMIT_TRUST_FORWARDED_FOR`, `RATE_LIMIT_TRUSTED_PROXIES`, `TRUSTED_PROXY_COUNT` (patrz `.env.example`).

Przykład (4 procesy w jednym kontenerze):

```bash
ACCESS_TOKEN_SECRETS="k1:$(openssl rand -hex 32)" WEB_CONCURRENCY=4 docker compose up -d --build
```

Kilka replik: `docker compose up -d --scale backend=3` wymaga zdjęcia stałego mapowania portu `8000:8000` (np. przez proxy / własny plik override); każda replika dzieli liczniki, blokady single-flight i sloty OCR przez bazę.

## Wspólny limiter

* **Magazyn:** tabela `rate_limit_counters` (migracja `050`, `UNLOGGED`): wiersz na (polityka, klient) z początkiem okna stałego 60 s i licznikiem. Zliczenie to jedno atomowe `INSERT … ON CONFLICT DO UPDATE` (blokada wiersza szereguje żądania z wielu procesów); czas okna pochodzi z zegara bazy, więc zegary hostów nie mają znaczenia. Nieaktualne wiersze (starsze niż godzina) są usuwane okazjonalnie przy zliczaniu.
* **Polityka** = nazwa utworzona z modułu i linii wywołania `rate_limit(...)`, taka sama we wszystkich procesach tego wydania; podczas wdrożenia kroczącego między wersjami o innych numerach linii liczniki starej i nowej wersji są rozłączne (limit chwilowo do 2 ×).
* **Klucz klienta** bez zmian (`client_key`: adres połączenia albo klient z zaufanego proxy; IPv6 do /64).
* **Kontrakt 429** bez zmian: `ErrorResponse` (`error=RATE_LIMITED`, `request_id`), `Retry-After` (sekundy do końca okna wg zegara bazy), nagłówki CORS i `X-Request-ID`.
* **Koszt:** jedno krótkie zapytanie na żądanie z limitem (osobna pula 2 + 2 połączeń na proces, nie pula żądań). Kafle (limit 1200/min) to najgorętszy przypadek: jeden wiersz na klienta. Jeśli to przeszkadza, `RATE_LIMIT_BACKEND=memory` wraca do licznika procesu (N × limit).

### Awaria bazy: decyzja fail-soft (dla wszystkich klas endpointów)

Gdy zapytanie o licznik zawiedzie (brak połączenia, przekroczony czas `RATE_LIMIT_DB_TIMEOUT_SECONDS`=1 s, błąd SQL), limiter **przechodzi na licznik lokalny procesu** na `RATE_LIMIT_DB_COOLDOWN_SECONDS`=5 s (w tym czasie nie ponawia prób, więc żądania nie czekają na bazę), zapisuje ostrzeżenie w logu (raz na okres awarii) i zwiększa licznik `rate_limit.degraded`. Skutki:

| Klasa endpointów | Zachowanie przy awarii bazy |
| --- | --- |
| Kosztowne (analiza, odświeżenie, raport, dokumenty) | limit nadal obowiązuje, liczony w procesie (efektywnie do N × próg); samo żądanie i tak zwróci 503 `DATABASE_UNAVAILABLE`, jeśli wymaga bazy |
| Kafle, geokodowanie, wyszukiwarka adresów, odczyty (`data`), endpointy z kluczem administracyjnym | j.w.; ochrona przed zgadywaniem `X-Admin-Key` zostaje (do N × próg) |

Wybrano degradację lokalną zamiast „fail-open bez limitu” (awaria bazy nie może znosić ochrony przed nadużyciem) i zamiast „fail-closed 503” (awaria samego limitera nie może wyłączać endpointów niezależnych od bazy, np. kafli z cache). Nigdy nie jest to wyjątek ani 500. Jeśli właściciel woli fail-closed dla wybranych klas, to zmiana lokalna w `app/core/rate_limit.py::_decide` (patrz „Decyzje do właściciela” w ADR-041).

## Migracje

`python -m app.db.migrate` bierze sesyjną blokadę doradczą PostgreSQL (`pg_try_advisory_lock` na kluczu `alembic-migrations`, odpytywanie co 0,5 s) na osobnym połączeniu `AUTOCOMMIT`, wykonuje `alembic upgrade head` i zwalnia blokadę. Pozostałe procesy czekają, a po zwolnieniu `upgrade head` jest dla nich no-opem. Blokada znika razem z połączeniem, więc awaria w trakcie migracji jej nie zostawia. Kody wyjścia: `0` baza na `head`, `1` błąd migracji, `2` blokada zajęta dłużej niż `MIGRATE_LOCK_TIMEOUT_SECONDS` (600 s).

Domyślnie (`RUN_MIGRATIONS` nieustawione = `true`) entrypoint obrazu woła ten sam moduł przed startem procesu — dlatego `backend-test`, stos E2E (`docker-compose.e2e.yml`) i uruchomienia `docker run` bez usługi `migrate` działają jak dotąd, a równoległy start kilku takich kontenerów też jest bezpieczny. Cofnięcie migracji (`alembic downgrade`) pozostaje ręczne i poza blokadą — wykonuj je na zatrzymanych replikach.

## Pula połączeń

Procesy API: `procesy × (pool_size + max_overflow + 4 połączenia limitera) ≤ DB_CONNECTION_BUDGET`. Bez `DB_POOL_SIZE`/`DB_MAX_OVERFLOW` pula jest wyliczana z budżetu (1 proces: 5 + 10 jak domyślne SQLAlchemy; 4: 5 + 10; 8: 2 + 4; 16: 1 + 1). Jawne wartości ponad budżet = odmowa startu z opisem. Poza budżetem są krótkotrwałe połączenia blokad doradczych (single-flight analiz, sloty OCR, blokada migracji, harmonogramy importu) — dlatego budżet ma 20 połączeń zapasu względem 100 domyślnego `max_connections`; przy wielu replikach zsumuj budżety wszystkich kontenerów albo podnieś `max_connections`. Sesyjne blokady wymagają bezpośredniego połączenia z PostgreSQL (nie przez pgbouncer w trybie transaction pooling).

## Metryki i logi (#341)

`GET /metrics` (Prometheus) jest wyłączony bez `METRICS_TOKEN` (min. 16 znaków) i wymaga `Authorization: Bearer <token>`; nie wystawiaj go przez publiczny proxy. Logi są domyślnie w JSON (`LOG_FORMAT=json`, z `request_id`). SLO, alarmy, dashboard i opcjonalny stos Prometheus + Grafana (`deploy/docker-compose.observability.yml`, poza domyślnym stosem): `docs/operations/slo.md`.

## Czego to nie obejmuje

* Pozostałe limity w procesie: `MPZP_LLM_MAX_CONCURRENCY` / `MPZP_LLM_MAX_REQUESTS_PER_MINUTE` (N × wartość, patrz `mpzp-llm.md`), `MAP_TILE_UPSTREAM_MAX_CONCURRENCY` i cache pamięciowe — poza zakresem #339.
* Port `8000:8000` w `docker-compose.yml` pozostaje stały (jedna replika na host); replikacja wymaga proxy.
