# Operacje: wdrożenie z wieloma workerami i replikami (#339, ADR-041)

Jak uruchomić backend w więcej niż jednym procesie (`uvicorn --workers N`, `WEB_CONCURRENCY`) albo w kilku kontenerach z jedną bazą PostgreSQL tak, żeby limity, tokeny, migracje i pula połączeń zachowywały się jak przy jednym procesie.

## Lista kontrolna

1. **Stały klucz tokenów.** Ustaw `ACCESS_TOKEN_SECRETS=kid:sekret` (albo `ACCESS_TOKEN_SECRET`; `openssl rand -hex 32`). Przy `WEB_CONCURRENCY` > 1, `--workers N` (lub `-w N`) oraz `APP_ENV=production` aplikacja **odmawia startu** bez klucza (`StartupConfigurationError` przy imporcie `app.main`, kontener kończy się z błędem). Pusty klucz to losowy klucz każdego procesu: token podpisany przez jednego workera byłby odrzucony przez innego.
2. **Migracje osobnym krokiem.** `docker compose up` uruchamia najpierw jednorazową usługę `migrate` (`python -m app.db.migrate`); `backend`, `pog-sync`, `import-scheduler*`, `address-index-sync` i `demo-seed` czekają na jej sukces (`service_completed_successfully`) i mają `RUN_MIGRATIONS=false`. Ręcznie: `docker compose run --rm migrate`. W pipeline'ie wdrożeniowym uruchom `migrate` przed rozsunięciem replik.
3. **Wspólny limiter** (`RATE_LIMIT_BACKEND=postgres`, domyślnie): jeden limit na klienta i politykę dla wszystkich procesów i kontenerów z tą samą bazą.
4. **Pula połączeń.** Ustaw `DB_CONNECTION_BUDGET` poniżej `max_connections` bazy (domyślnie 80 przy 100) i liczbę procesów (`WEB_CONCURRENCY`); pula jest wyliczana automatycznie.
5. Wdrożenie publiczne: nakładka `docker-compose.prod.yml` (sekcja „Profil produkcyjny” poniżej) ustawia to wszystko za proxy Caddy. Ręcznie za własnym proxy ustaw `RATE_LIMIT_TRUST_FORWARDED_FOR`, `RATE_LIMIT_TRUSTED_PROXIES`, `TRUSTED_PROXY_COUNT` (patrz `.env.example`).

Przykład (4 procesy w jednym kontenerze):

```bash
ACCESS_TOKEN_SECRETS="k1:$(openssl rand -hex 32)" WEB_CONCURRENCY=4 docker compose up -d --build
```

Kilka replik: `docker compose up -d --scale backend=3` wymaga zdjęcia stałego mapowania portu `8000:8000` (np. przez proxy / własny plik override); każda replika dzieli liczniki, blokady single-flight i sloty OCR przez bazę.

## Profil produkcyjny (#340, ADR-043)

`docker-compose.yml` to stos deweloperski (porty `8000`, `3000`, `127.0.0.1:5432`, dane `app:app`, `/docs` włączone). Wdrożenie publiczne używa nakładki `docker-compose.prod.yml`:

```bash
export PUBLIC_HOST=dzialki.example.pl PUBLIC_ORIGIN=https://dzialki.example.pl CADDY_TLS=admin@example.pl   # Let's Encrypt
scripts/prod-secrets-init.sh ./secrets          # db_password, database_url, access_token_secrets (nie nadpisuje istniejących)
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build --wait
scripts/check_security_headers.sh https://dzialki.example.pl   # kontrola po wdrożeniu (bez --insecure przy prawdziwym certyfikacie)
```

Nie czytaj `.env` z danymi deweloperskimi (`--env-file /dev/null` albo osobny plik produkcyjny); `PUBLIC_HOST` i `PUBLIC_ORIGIN` są wymagane (Compose przerywa bez nich). `PUBLIC_ORIGIN` jest wbudowany w obraz frontendu (`NEXT_PUBLIC_API_BASE_URL`): po zmianie domeny przebuduj `frontend`.

**Co zmienia nakładka**

| Obszar | Zachowanie |
| --- | --- |
| Porty hosta | tylko `caddy` (`PUBLIC_HTTP_PORT`=80, `PUBLIC_HTTPS_PORT`=443); `db`, `backend`, `frontend` bez portów (dostępne tylko w sieci Docker) |
| TLS | Caddy; `CADDY_TLS=internal` (domyślnie, samopodpisany; CI i próby) albo adres e-mail dla Let's Encrypt (porty 80 i 443 osiągalne z internetu). Własny certyfikat: zamontuj pliki i zmień `tls` w `deploy/Caddyfile` |
| Routing | jedna domena: `/api/*`, `/analyze*`, `/report/*`, `/geocode*`, `/health`, `/health/live`, `/health/ready` → backend; reszta → frontend. `/health/llm`, `/health/upstream`, `/health/imports` i `/docs`, `/redoc`, `/openapi.json` nie są wystawione |
| Dokumentacja API | `APP_ENV=production` wyłącza `/docs`, `/redoc`, `/openapi.json` (404); `API_DOCS_ENABLED=true` włącza ją jawnie (np. wewnętrzne środowisko stagingowe) |
| CORS | `BACKEND_CORS_ORIGINS=${PUBLIC_ORIGIN}`; przy starcie w produkcji ostrzeżenie w logu, jeśli lista zawiera cokolwiek poza `https://` |
| Limiter | `RATE_LIMIT_TRUST_FORWARDED_FOR=true`, `RATE_LIMIT_TRUSTED_PROXIES` (`TRUSTED_PROXY_NETWORKS`, domyślnie sieci prywatne), `TRUSTED_PROXY_COUNT=1`; ustawiane wyłącznie tutaj. Caddy nadpisuje `X-Forwarded-For` |
| Sekrety | pliki w `SECRETS_DIR` → `/run/secrets/*`; kontenery czytają `DATABASE_URL_FILE`, `ACCESS_TOKEN_SECRETS_FILE` (obsługiwane też `ACCESS_TOKEN_SECRET_FILE`, `ADMIN_API_KEYS_FILE`, `GEMINI_API_KEY_FILE`); baza `POSTGRES_PASSWORD_FILE`. `ADMIN_API_KEYS` i `GEMINI_API_KEY` można nadal podać zmienną środowiska albo dodać plik i `*_FILE` we własnej nakładce |
| Pozostałe usługi | `migrate`, `retention-purge`, `pog-sync`, `import-scheduler*`, `address-index-sync`, `demo-seed` czytają adres bazy z tego samego sekretu (`docker compose -f … -f … --profile maintenance run --rm retention-purge`) |
| Proces | `restart: unless-stopped`, `no-new-privileges`; logi dostępu Caddy bez `access_token`, `X-Analysis-Token`, `X-Admin-Key` |

**Nagłówki** (ustawia Caddy na każdej odpowiedzi, także 404): HSTS 2 lata z `includeSubDomains` i `preload` (decyzja właściciela 2026-12-19; zgłoszenie domeny na hstspreload.org po uruchomieniu produkcji), `nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` (raporty zostają `no-referrer`), `X-Frame-Options: DENY`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, CSP z `frame-ancestors 'none'`, `worker-src 'self' blob:` (worker MapLibre), kafle z `https://tile.openstreetmap.org` jako jedynym zewnętrznym źródłem. Akceptowane ograniczenie: `'unsafe-inline'` w `script-src`/`style-src` (Next.js i MapLibre; ADR-043). Nowe zewnętrzne źródło w przeglądarce wymaga dopisania do CSP w `deploy/Caddyfile` — przeglądarka zgłosi je jako `securitypolicyviolation`.

**Podkład mapy (#343, ADR-047):** profil produkcyjny buduje frontend z `NEXT_PUBLIC_BASEMAP_MODE=proxy` — przeglądarka pobiera kafle tylko z własnej domeny (`/api/v1/map/tiles/osm/{z}/{x}/{y}.png`), a CSP nie ma żadnego źródła zewnętrznego (w tym `tile.openstreetmap.org`). Backend łączy się z dostawcą z `BASEMAP_UPSTREAM_URL_TEMPLATE` (puste = OSM; dopuszczalne wyłącznie przy niskim ruchu wg polityki OSM — wybór docelowego dostawcy to decyzja właściciela, ADR-047), z `User-Agent` `BASEMAP_USER_AGENT/<wersja> (+PUBLIC_ORIGIN)`, cache w `MAP_TILE_CACHE_DIR/osm` (czyszczonym przez retencję, ADR-042), maks. 2 równoległymi pobraniami i budżetem `BASEMAP_UPSTREAM_MAX_PER_MINUTE`. Klucz komercyjnego dostawcy: `BASEMAP_UPSTREAM_API_KEY` w środowisku operatora albo plik (`BASEMAP_UPSTREAM_API_KEY_FILE`); atrybucję dostawcy ustaw w `BASEMAP_ATTRIBUTION` (czas budowy frontendu). Zmiana trybu/atrybucji wymaga przebudowy frontendu.

**Kontrola** `scripts/check_security_headers.sh [--insecure] [--http-url URL] [--compose 'docker compose …'] [--closed-ports '8000 3000 5432'] URL` sprawdza nagłówki (HSTS ≥ 6 mies., `nosniff`, Referrer-Policy, CSP bez `unsafe-eval`/wildcardów/`http:`, brak `Server` z wersją i `X-Powered-By`) na `/`, `/health/ready` i odpowiedziach 404, status 404 dla `/docs`, `/redoc`, `/openapi.json` (przez proxy i wprost z kontenera backendu), przekierowanie HTTP → HTTPS, porty hosta (tylko `caddy`) i zamknięte porty. Kod 0 = bez błędów i ostrzeżeń; ostrzeżenie też daje kod 1. W CI: zadanie `production-profile` (`.github/workflows/ci.yml`), lokalnie ta sama sekwencja na portach 18080/18443 (`PUBLIC_HTTP_PORT`, `PUBLIC_HTTPS_PORT`, `PUBLIC_ORIGIN=https://localhost:18443`, `PUBLIC_HOST=localhost`).

**Rotacja i odzyskiwanie.** Zmiana `access_token_secrets` unieważnia wydane tokeny (do czasu użycia listy `kid:sekret,kid2:sekret2` — ADR-041); zmiana hasła bazy wymaga `ALTER USER` w działającej bazie i zgodnej zmiany obu plików (`db_password`, `database_url`) — sama zmiana pliku nie zmienia hasła istniejącego wolumenu `postgres_data`.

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
