# ADR-041: Wspólny limiter w PostgreSQL, bezpieczny start wielu workerów i migracje jako osobny krok

- Status: **Zaakceptowany technicznie (2026-12-17)**
- Zakres: #339 (Task 25.2, AU-402, audyt R4/R6). Zmienia konsekwencję przyjętą w ADR-017 pkt 2 („limiter pozostaje w procesie”).
- Powiązane: ADR-001 (granice modułów), ADR-015 (kontrakt błędów), ADR-017 (limiter, single-flight), #381 (sloty OCR na blokadach doradczych).
- Instrukcja operacyjna: `docs/operations/deployment.md`.

## Kontekst

Limiter z AU-006 liczył w pamięci procesu: przy `--workers N` efektywny limit rósł N razy. `alembic upgrade head` wykonywał entrypoint każdego kontenera (wyścig przy replikach, np. równoległe `CREATE TABLE`). Pusty `ACCESS_TOKEN_SECRET` oznacza losowy klucz procesu, więc przy N procesach token podpisany przez jeden był odrzucany przez inny. Pula SQLAlchemy miała stałe domyślne (5 + 10) niezależnie od liczby procesów.

## Decyzje

1. **Wspólny licznik w PostgreSQL, nie Redis.** Projekt ma już PostgreSQL jako jedyną zależność stanu (single-flight AU-007, sloty OCR #381, kolejki importu). Redis to nowy komponent do utrzymania i zabezpieczenia; przepustowość żądań z limitem (jedno atomowe `INSERT … ON CONFLICT` na żądanie) jest tu wystarczająca. Tabela `rate_limit_counters` (migracja 050, `UNLOGGED`), okno stałe jak dotąd (nie przesuwne: zachowanie zgodne z limiterem lokalnym i prostsze atomowo; granica okna dopuszcza krótkotrwały rozbieg do 2 × próg na styku okien, jak w poprzedniej implementacji). Czas z zegara bazy. Port/adapter: `app/core/rate_limit.py` (zależność FastAPI, limiter lokalny jako zapas) + `app/core/rate_limit_store.py` (magazyn); `RATE_LIMIT_BACKEND=memory` wyłącza wspólny magazyn.
2. **Awaria bazy: fail-soft dla wszystkich klas.** Zapytanie o licznik z własną pulą (2 + 2), limitem czasu 1 s i obwodem 5 s; po błędzie liczy lokalny licznik procesu (limit nigdy nie znika, żądanie nigdy nie dostaje 500 z powodu limitera). Kontrakt 429 bez zmian. Uzasadnienie i tabela klas w `deployment.md`.
3. **Migracje jako osobny krok z blokadą.** `python -m app.db.migrate` = `alembic upgrade head` pod sesyjną `pg_try_advisory_lock` (jak single-flight i sloty OCR). Usługa `migrate` w Compose; usługi aplikacyjne `depends_on: migrate: service_completed_successfully` i `RUN_MIGRATIONS=false`. Entrypoint domyślnie nadal migruje (`RUN_MIGRATIONS=true`), ale tym samym modułem i pod tą samą blokadą — zgodność wsteczna dla `backend-test`, stosu E2E i `docker run`; równoległy start nie psuje schematu w żadnym wariancie.
4. **Odmowa startu.** `app.main` wywołuje `check_startup()`: przy więcej niż jednym procesie (`WEB_CONCURRENCY` albo `--workers N`/`-w N` w wierszu poleceń, dziedziczonym przez procesy potomne) lub `APP_ENV=production` brak `ACCESS_TOKEN_SECRET(S)` kończy start błędem. Kontrola jest w `app.main`, nie w `Settings`, żeby nie blokować narzędzi (`migrate`, `pog-sync`, `demo-seed`), które importują ustawienia bez serwowania tokenów.
5. **Pula połączeń wymiarowana liczbą procesów.** `procesy × (pool_size + max_overflow + 4) ≤ DB_CONNECTION_BUDGET` (80); bez jawnych wartości pula jest wyliczana, jawne ponad budżet powodują odmowę startu. Jeden proces zachowuje dotychczasowe 5 + 10.

## Konsekwencje

* Limit jest łączny dla wszystkich procesów i replik na jedną bazę (test: dwa procesy `spawn`, 16 żądań, limit 10 → dokładnie 10 × 200; kontrola z `memory`: 16 × 200).
* Każde żądanie z limitem kosztuje jedno krótkie zapytanie; wywołanie biegnie w wątku (`asyncio.to_thread`), nie blokuje pętli zdarzeń.
* Wdrożenie kroczące między wydaniami o innych numerach linii `rate_limit(...)` ma chwilowo rozłączne liczniki polityk (nazwa polityki = moduł:linia, albo jawny parametr `name`).
* Nowa migracja 050 (nie zmienia `AnalyzeResponse`; wersje schematu i kontraktu wyniku bez zmian).

## Decyzje do właściciela

* Czy któraś klasa endpointów ma być **fail-closed** (np. 503 zamiast limitu lokalnego dla analizy/raportów) albo odwrotnie bez limitu — wybrano fail-soft dla wszystkich.
* Wartość `DB_CONNECTION_BUDGET` (80) względem rzeczywistego `max_connections` docelowej bazy oraz docelowa liczba workerów/replik.
* Czy `APP_ENV=production` ma być ustawiane w docelowym profilu wdrożenia (domyślnie `development`, więc pojedynczy lokalny proces nadal startuje bez klucza).
* Czy wspólnym licznikiem objąć też limity LLM (`MPZP_LLM_MAX_*`), dziś w procesie.
