# ADR-043: Utwardzony profil produkcyjny (proxy z TLS, nagłówki, sekrety z plików)

- Status: **Zaakceptowany technicznie (2026-12-19)**; wartości organizacyjne (domena, zakres zaufanych sieci proxy, polityka nagłówków) do potwierdzenia przez właściciela (zob. „Decyzje do właściciela”).
- Zakres: #340 (Task 25.3, AU-403, audyt R4).
- Powiązane: ADR-041 (odmowa startu bez stałego klucza tokenów, migracje), ADR-042 (retencja), AU-005/006 (limiter i zaufane proxy), AU-012 (`no-referrer` dla raportów).
- Instrukcja operacyjna: `docs/operations/deployment.md`, sekcja „Profil produkcyjny”.

## Kontekst

`docker-compose.yml` publikował backend na `0.0.0.0:8000` i bazę na loopbacku, `/docs` i `/openapi.json` były publiczne, nie było TLS ani nagłówków bezpieczeństwa, a zaufanie do `X-Forwarded-For` zależało od ręcznej konfiguracji. Plik pozostaje stosem deweloperskim (E2E, demo, testy).

## Decyzje

1. **Nakładka `docker-compose.prod.yml`, nie edycja pliku deweloperskiego.** `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build --wait`. Dev i E2E są nietknięte. Nakładka zeruje porty bazy, backendu i frontendu (`ports: !reset []`) i dodaje usługę `caddy` jako jedyny wlot (80/443).
2. **Caddy jako reverse proxy** (`deploy/Caddyfile`), obraz przypięty digestem. Powód: TLS „z pudełka” (Let's Encrypt albo `tls internal` w CI), jeden plik konfiguracji, nagłówki i przekierowania bez dodatkowych komponentów. Jedna domena i jedno źródło (origin): ścieżki `/api/*`, `/analyze*`, `/report/*`, `/geocode*`, `/health`, `/health/live`, `/health/ready` trafiają do backendu, reszta do frontendu. `NEXT_PUBLIC_API_BASE_URL` = `PUBLIC_ORIGIN` (wartość wbudowana w obraz frontendu w czasie budowy), więc przeglądarka nie robi żądań między źródłami; `BACKEND_CORS_ORIGINS` = ta sama domena (obrona w głąb). Poza proxy zostają `/health/llm|upstream|imports` (klucz administracyjny, dostępne z sieci Docker).
3. **Dokumentacja API wyłączona konfiguracją.** `Settings.api_docs_enabled` (`API_DOCS_ENABLED`); `None` = włączona poza `APP_ENV=production`, jawne `true`/`false` nadpisuje. `app.main` przekazuje `docs_url`/`redoc_url`/`openapi_url` = `None` (404). Proxy dodatkowo nie kieruje tych ścieżek do backendu.
4. **Nagłówki ustawia proxy (a nie `next.config.ts`).** Jedno miejsce obejmuje frontend, API i odpowiedzi błędów; nagłówki z `headers()` Next.js działałyby też w trybie deweloperskim i E2E, gdzie CSP bez `unsafe-eval` łamie HMR i zmieniłaby zrzuty. Zestaw: `Strict-Transport-Security: max-age=31536000; includeSubDomains` (bez `preload` — decyzja nieodwracalna), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` (tylko gdy backend nie ustawił własnej; raporty zostają `no-referrer`; OpenStreetMap wymaga Referer przy kaflach), `X-Frame-Options: DENY`, `Permissions-Policy`, `Cross-Origin-Opener-Policy: same-origin`, CSP, bez `Server` i `X-Powered-By`.
5. **CSP** (sprawdzona na działającej aplikacji w Chromium, zob. „Weryfikacja”): `default-src 'self'`; `script-src 'self' 'unsafe-inline'`; `style-src 'self' 'unsafe-inline'`; `img-src 'self' data: blob: https://tile.openstreetmap.org`; `connect-src 'self' https://tile.openstreetmap.org`; `font-src 'self' data:`; `worker-src 'self' blob:`; `child-src 'self' blob:`; `object-src 'none'`; `base-uri 'self'`; `form-action 'self'`; `frame-ancestors 'none'`; `upgrade-insecure-requests`. Jedyne zewnętrzne źródło przeglądarki to kafle OpenStreetMap; WMS/WMTS Geoportalu, KIMPZP, kafle ortofotomapy, glify, MVT POG i NMT idą przez proxy backendu lub z własnej domeny. **Akceptowane ograniczenie:** `'unsafe-inline'` w `script-src` (skrypty rozruchowe Next.js na stronach statycznych nie mają nonce) i w `style-src` (style MapLibre/React). Usunięcie wymaga renderowania dynamicznego z nonce albo skrótów — poza zakresem.
6. **Zaufane proxy tylko w tym profilu.** `RATE_LIMIT_TRUST_FORWARDED_FOR=true`, `RATE_LIMIT_TRUSTED_PROXIES` (domyślnie sieci prywatne `172.16.0.0/12,10.0.0.0/8,192.168.0.0/16`, nadpisywalne `TRUSTED_PROXY_NETWORKS`), `TRUSTED_PROXY_COUNT=1`. Caddy bez `trusted_proxies` nadpisuje `X-Forwarded-For` adresem połączenia, więc klient nie wstrzyknie własnego adresu (sprawdzone: 330 żądań z różnym sfałszowanym nagłówkiem = jeden klient, 30 × 429). Domyślne wartości w `docker-compose.yml` (`false`) bez zmian.
7. **Sekrety z plików.** Compose `secrets:` (pliki z `SECRETS_DIR`, generator `scripts/prod-secrets-init.sh`) montowane w `/run/secrets/*`; `docker-entrypoint.sh` obsługuje `NAZWA_FILE` dla `DATABASE_URL`, `ACCESS_TOKEN_SECRET(S)`, `ADMIN_API_KEYS`, `GEMINI_API_KEY` (plik ma pierwszeństwo; nieczytelny plik = błąd startu, nigdy cichy pusty sekret). Baza dostaje hasło z `POSTGRES_PASSWORD_FILE`, więc produkcja nie używa `app:app`. Obrazy nie zawierają sekretów; `backend/.dockerignore` wyklucza `.env` z kontekstu budowy obrazu backendu. `APP_ENV=production` wymaga `ACCESS_TOKEN_SECRETS` (ADR-041) — kontener bez pliku sekretu się nie uruchomi.
8. **Logi proxy** nie zawierają tokenów: filtr zastępuje `access_token` w adresie oraz nagłówki `X-Analysis-Token` i `X-Admin-Key`.
9. **Kontrola w CI.** Zadanie `production-profile` buduje i uruchamia stos z samopodpisanym TLS (`tls internal`) na portach 8080/8443 i wykonuje `scripts/check_security_headers.sh`: nagłówki na odpowiedziach 200 i 404 (frontend, API), `/docs`, `/redoc`, `/openapi.json` = 404 przez proxy i wprost z sieci Docker, przekierowanie HTTP → HTTPS, porty hosta tylko `caddy`, porty 8000/3000/5432 zamknięte. Ostrzeżenie kończy skrypt kodem 1 tak samo jak błąd.

## Konsekwencje

* Brak zmiany kontraktu API (`AnalyzeResponse`, wersje schematu i kontraktu wyniku bez zmian). Zmiany w kodzie aplikacji: `Settings.api_docs_enabled`/`docs_enabled`, trzy argumenty `FastAPI(...)`, ostrzeżenia startowe `production_warnings` (CORS spoza HTTPS, zaufane proxy bez listy sieci; log, nie odmowa startu).
* `docker-compose.yml` nadal publikuje `8000`, `3000` i `127.0.0.1:5432` — to stos deweloperski; wdrożenie publiczne MUSI używać nakładki.
* Obraz frontendu zawiera adres publiczny w czasie budowy (`NEXT_PUBLIC_*`): zmiana domeny = przebudowa frontendu.
* Pomijamy HTTP/3 (UDP nie jest publikowane).

## Decyzje do właściciela

* Rozstrzygnięte 2026-12-19: TLS przez Let's Encrypt (`CADDY_TLS=<e-mail>` na serwerze publicznym; `internal` zostaje tylko dla CI i prób lokalnych); HSTS z `preload` i `max-age` 2 lata (zgłoszenie domeny na hstspreload.org po uruchomieniu produkcji; `includeSubDomains` obejmuje wszystkie subdomeny domeny produkcyjnej); lista dozwolonych IP dla endpointów administracyjnych — na razie nie.
* Domena produkcyjna i hosting (Compose na jednej maszynie vs orkiestrator, który zastąpi nakładkę).
* Czy zaostrzyć CSP do nonce/skrótów (koszt: renderowanie dynamiczne strony głównej) i czy zastąpić kafle OSM własnym podkładem (wtedy CSP bez źródeł zewnętrznych).
* Zawężenie `TRUSTED_PROXY_NETWORKS` do podsieci projektu Compose, jeśli operator ją ustali (domyślnie sieci prywatne; porty hosta są zamknięte, więc spoza stosu nie da się połączyć z backendem).
* Dostęp do `/operations` (panel) i endpointów z kluczem administracyjnym z internetu — obecnie chronione tylko kluczem i limiterem; rozważyć allowlistę IP w Caddy. Decyzja 2026-12-19: na razie bez allowlisty.
