# Obserwowalność i SLO (#341, Task 25.4 / AU-404)

Backend wystawia metryki Prometheus pod `GET /metrics` (za tokenem), pisze logi w JSON z `request_id`, a katalog `deploy/` zawiera
reguły alarmów, dashboard Grafany i opcjonalny stos Prometheus + Grafana. Domyślny `docker-compose.yml` nie uruchamia żadnego
z tych serwisów.

## SLO

| SLO | Cel | Pomiar | Alarm |
| --- | --- | --- | --- |
| Dostępność analiz | >= 99% odpowiedzi `POST /analyze` bez 5xx | `dzialki_http_requests_total{route="/analyze",method="POST"}` wg `status_class` | `AnalysisServerErrorSpike` (5xx > 5% w 5 min, >= 3 błędy), `AnalysisAvailabilitySloBurn` (5xx > 1% w 1 h) |
| Opóźnienie analiz (synchronicznie) | p95 <= 20 s | `dzialki_http_request_duration_seconds` dla `POST /analyze` (w tym trafienia w cache) | `AnalysisLatencyP95AboveSlo` (p95 > 20 s przez 15 min) |
| Dostępność źródła | źródło nie zawodzi w większości żądań | `dzialki_source_requests_total{source,outcome}` | `SourceUnavailable` (> 50% żądań 5xx/timeout/error przez 5 min, >= 3 żądania), `SourceSectionsUnavailable` (> 50% sekcji `unavailable`/`error`) |
| Budżet żądań do Rejestru Urbanistycznego | 0 przekroczeń `RU_POG_REQUEST_BUDGET` (Task 22.5) | `dzialki_ru_budget_exceeded_total` | `RuRequestBudgetExceeded` (dowolne przekroczenie w 15 min) |
| Czas do pierwszej odpowiedzi | p95 <= 1 s | `dzialki_analysis_first_response_seconds` | `AnalysisFirstResponseSlow` |
| Limiter | wspólny licznik w PostgreSQL dostępny | `dzialki_rate_limit_degraded_total` | `RateLimitDegraded` |

Analiza asynchroniczna (#338, ADR-045) dodała dwa pomiary, których wcześniej nie było:

| SLO | Cel | Metryka | Alarm |
| --- | --- | --- | --- |
| Czas do pierwszej odpowiedzi | p95 <= 1 s (202 z identyfikatorem zadania albo 200 z cache) | `dzialki_analysis_first_response_seconds{result}` | `AnalysisFirstResponseSlow` (p95 > 1 s przez 15 min, >= 10 żądań) |
| Czas do pierwszej sekcji | p95 <= 3 s (cel z backlogu; **bez alarmu**, do potwierdzenia po tygodniu ruchu) | `dzialki_analysis_first_section_seconds` (od utworzenia zadania do pierwszej gotowej sekcji; liczy też czas w kolejce) | brak |

Proces roboczy jest osobnym procesem: metryki `dzialki_analysis_jobs_total{outcome}`, `dzialki_analysis_first_section_seconds` i
`dzialki_analysis_job_queue_wait_seconds` oraz etapy (`dzialki_stage_duration_seconds`) pochodzą z jego własnego `/metrics` (port
`ANALYSIS_WORKER_METRICS_PORT` = 9101, ten sam `METRICS_TOKEN`; zadanie scrape `dzialki-worker`). Przy `ANALYSIS_EMBEDDED_WORKER=true`
(E2E, dev) są w `/metrics` backendu. Opóźnienie „synchroniczne” (p95 <= 20 s) dotyczy teraz trybu `?wait=true`; w trybie domyślnym
`POST /analyze` kończy się w ułamku sekundy, a czas analizy mierzy `dzialki_analysis_duration_seconds` w procesie roboczym.

Błąd źródła nigdy nie jest „brakiem ograniczeń”: awaria źródła w analizie daje sekcję `unavailable`/`unknown` (HTTP 200), a nie 5xx
analizy. Dlatego awaria źródła ma własne metryki i alarmy (`dzialki_source_requests_total`, `dzialki_section_results_total`),
niezależne od SLO dostępności analiz.

## Metryki

Nazwy, etykiety i znaczenie: `backend/app/core/metrics.py`. Etykiety mają ograniczoną kardynalność (szablon trasy, stała nazwa
etapu, źródło z katalogu hostów, klasa statusu, klucz sekcji); nie zawierają identyfikatorów działek, adresów ani tekstu odpowiedzi.

| Metryka | Etykiety | Znaczenie |
| --- | --- | --- |
| `dzialki_http_requests_total`, `dzialki_http_request_duration_seconds` | `method`, `route`, `status_class` | Żądania API per szablon trasy (`/metrics` nie liczy samego siebie; trasa niedopasowana = `unmatched`; wyjątek poza handlerem = 5xx) |
| `dzialki_analyses_total`, `dzialki_analysis_duration_seconds` | `cache` (`hit`/`miss`), `status` | Zakończone analizy w orkiestratorze |
| `dzialki_stage_duration_seconds` | `stage` | Czas etapów orkiestratora (`parcel_lookup`, `geometry`, `mpzp_zones_total`, `save_analysis`…); etapy zagnieżdżają się i nakładają, więc ich suma nie jest czasem analizy. Etap „30 s Krakowa” widać jako p95 konkretnego `stage` |
| `dzialki_source_requests_total`, `dzialki_source_request_duration_seconds` | `source`, `outcome` (`2xx`…`5xx`, `timeout`, `error`) | Każde żądanie `httpx` wychodzące z procesu (liczone zawsze, niezależnie od `REQUEST_TIMING_ENABLED`). Host spoza katalogu `SOURCE_BY_HOST` = `other` |
| `dzialki_section_results_total` | `section`, `source`, `status` | Status jakości każdej sekcji świeżej analizy (macierz BK-504), per źródło z katalogu |
| `dzialki_ru_budget_exceeded_total` | — | Analizy, w których odmówiono żądania do RU po wyczerpaniu budżetu |
| `dzialki_rate_limit_degraded_total` | — | Decyzje limitera z licznika lokalnego (baza limitera niedostępna) |
| `dzialki_events_total` | `event` (maks. 128 nazw, reszta `other`) | Wszystkie liczniki `upstream_metrics` (`uldk.response.-1`, `ocr.outcome.*`…) — to samo co `GET /health/upstream` |

Zakres: metryki dotyczą świeżych analiz i żądań HTTP API; nie obejmują zadań importu (`pog-sync`, `import-scheduler`) ani generowania
raportów PDF poza ogólnym licznikiem tras. Alarmowanie importów realizuje panel BK-806 (`/api/v1/operations/imports`).

## Uwierzytelnienie `GET /metrics`

* `METRICS_TOKEN` (min. 16 znaków) włącza endpoint; scrape wysyła `Authorization: Bearer <token>`. Porównanie w stałym czasie.
* Bez tokenu endpoint odpowiada 404 (fail closed), przy złym albo braku tokenu — 401 z `WWW-Authenticate: Bearer`. Nigdy nie jest publiczny.
* Limit zapytań (`RATE_LIMIT_DATA_PER_MINUTE`) działa przed sprawdzeniem tokenu, więc ogranicza zgadywanie.
* Nie wystawiaj `/metrics` przez publiczny reverse proxy: scrape powinien iść siecią wewnętrzną (`backend:8000`).
* Token jest redagowany w logach (`metrics_token=<redacted>`); trzymaj go poza repozytorium (`.env`, sekret Dockera).

Wiele workerów (`WEB_CONCURRENCY` > 1): domyślnie metryki są lokalne dla procesu, a scrape trafia do jednego z nich. Dla wielu workerów
ustaw `PROMETHEUS_MULTIPROC_DIR` na pusty katalog (np. tmpfs) czyszczony przy starcie kontenera — `/metrics` agreguje wtedy pliki
wszystkich procesów (tryb `prometheus_client`, nietestowany w tym zadaniu na żywym stosie z wieloma workerami).

## Logi JSON

`LOG_FORMAT=json` (domyślnie) zapisuje jedną linię JSON na rekord: `ts` (UTC), `level`, `logger`, `request_id`, `message`, a dla
zdarzeń analizy także `event` i `fields` (te same pola co w tekście `analysis_event=…`); wyjątki w `exc`, pola `extra=` w `extra`.
Sekrety są redagowane jak w logach tekstowych. `request_id` jest tym samym identyfikatorem co nagłówek `X-Request-ID` i pole
`request_id` w odpowiedzi błędu — wyszukanie w logach: `jq 'select(.request_id=="…")'`. `LOG_FORMAT=text` przywraca format czytelny
w terminalu. Logi uvicorna (`uvicorn.access`/`uvicorn.error`) pozostają w formacie uvicorna.

## Uruchomienie stosu (opcjonalnie)

```bash
export METRICS_TOKEN="$(openssl rand -hex 24)"
printf '%s' "$METRICS_TOKEN" > deploy/prometheus/metrics_token && chmod 644 deploy/prometheus/metrics_token
export GRAFANA_ADMIN_PASSWORD='<silne hasło>'
docker compose -f docker-compose.yml -f deploy/docker-compose.observability.yml up -d backend prometheus grafana
```

Prometheus: `127.0.0.1:9090`, Grafana: `127.0.0.1:3001` (dashboard „Dzialki - SLO, etapy i zrodla” jest wgrywany z
`deploy/grafana/dashboards/dzialki-slo.json`). Obrazy są przypięte skrótem; plik tokenu jest w `.gitignore`.

## Alarmy i ich test

Reguły: `deploy/prometheus/alerts.yml`. Test reguł: `deploy/prometheus/alerts.test.yml` (wstrzyknięta awaria źródła, timeouty,
skok 5xx, wypalanie budżetu błędu, opóźnienie, budżet RU, degradacja limitera, utrata scrape'u, przebieg zdrowy bez alarmów):

```bash
cd deploy/prometheus
docker run --rm --entrypoint promtool -v "$PWD":/w:ro -w /w prom/prometheus:v3.17.0 check rules alerts.yml
docker run --rm --entrypoint promtool -v "$PWD":/w:ro -w /w prom/prometheus:v3.17.0 test rules alerts.test.yml
```

Ten sam test uruchamia `backend/tests/test_observability_assets.py::test_promtool_alert_rules_pass_in_a_container` (znacznik
`docker_cli`, wymaga Dockera na hoście; poza CI, które wyklucza `docker_cli`). Spójność reguł i dashboardu z kodem (każda użyta metryka
istnieje w rejestrze, każdy alarm ma test) sprawdzają pozostałe testy tego pliku w CI.

Procedura po alarmie `SourceUnavailable`: sprawdź `docs/operations/kimpzp-outages.md` (rejestr awarii KIMPZP), status dostawcy,
`GET /health/upstream` (liczniki odpowiedzi) i logi po `request_id` z odpowiedzi użytkownika. Alarm `RuRequestBudgetExceeded`: porównaj
`RU_POG_REQUEST_BUDGET` z liczbą żądań na analizę (zdarzenie `pog_ru_discovery` w logu: `requests`, `budget`).

## Ograniczenia i decyzje właściciela

* Progi alarmów (5%/1%/20 s/50%) są propozycją zgodną z SLO z backlogu; do potwierdzenia po tygodniu realnego ruchu.
* Brak Alertmanagera i kanału powiadomień (#374): reguły alarmują w Prometheusie/Grafanie; routing do e-maila/komunikatora to osobna decyzja.
* Przebieg na żywych usługach (live smoke) nie był uruchamiany w tym zadaniu — dashboard i alarmy sprawdzono na zamrożonych
  odpowiedziach (respx) i na seriach testowych `promtool`; panel zasilony przebiegiem live smoke wymaga uruchomienia stosu przy
  workflow `live-smoke.yml` albo skryptu `backend/scripts/live_smoke_corpus.py` przeciw backendowi z `METRICS_TOKEN`.
* Czas p95 obejmuje trafienia w cache (szybkie), więc SLO opóźnienia jest łagodniejsze niż p95 samych analiz świeżych; ten drugi
  przekrój to `dzialki_analysis_duration_seconds{cache="miss"}` (panel „p95 czasu analizy w orkiestratorze”).
