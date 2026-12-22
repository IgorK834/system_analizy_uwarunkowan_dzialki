# Publiczne API analiz (`/api/v1`)

Dostęp serwer–serwer dla klientów z kluczem API: pojedyncze zlecenia analiz i analiza wsadowa (lista działek z JSON albo CSV). Decyzje i uzasadnienie: [ADR-066](adr/ADR-066-publiczne-api-klucze-i-analiza-wsadowa.md). Pełna, aktualna specyfikacja OpenAPI (z przykładami i opisem błędów) jest pod `/docs` i `/openapi.json` instancji (w profilu `production` wyłączona — wtedy dostajesz plik od operatora).

W przykładach: `API` = adres API, `KEY` = Twój klucz (`dzk_…`).

## Uwierzytelnianie i klucze

* Klucz przekazuj **wyłącznie w nagłówku**: `Authorization: Bearer $KEY` (albo `X-API-Key: $KEY`). Klucz w adresie URL jest odrzucany (400) — trafiałby do logów i historii.
* Klucze wydaje operator (`ADMIN_API_KEYS`); klucz widać **raz**, w odpowiedzi na wydanie — zapisz go od razu. Nie ma sposobu na jego odczytanie później; zgubiony klucz odwołaj i wydaj nowy.

```sh
# operator: wydanie klucza (limity pominięte = wartości domyślne z API_KEY_DEFAULT_*)
curl -sS -X POST "$API/api/v1/admin/api-keys" -H "X-Admin-Key: $ADMIN_KEY" -H 'Content-Type: application/json' \
  -d '{"name":"Bank X","scopes":["analyses:read","analyses:write","batches:read","batches:write"],"daily_quota":300,"max_active_jobs":3}'
# operator: lista, zmiana limitów, odwołanie
curl -sS "$API/api/v1/admin/api-keys" -H "X-Admin-Key: $ADMIN_KEY"
curl -sS -X PATCH "$API/api/v1/admin/api-keys/<key_id>" -H "X-Admin-Key: $ADMIN_KEY" -H 'Content-Type: application/json' -d '{"daily_quota":1000}'
curl -sS -X DELETE "$API/api/v1/admin/api-keys/<key_id>" -H "X-Admin-Key: $ADMIN_KEY"
```

| Zakres | Uprawnia do |
|---|---|
| `analyses:write` | `POST /api/v1/analyses`, `DELETE /api/v1/analyses/{job_id}` |
| `analyses:read` | `GET /api/v1/analyses/{job_id}` i `…/report.pdf` |
| `batches:write` | `POST /api/v1/batches`, `POST /api/v1/batches/csv`, `DELETE /api/v1/batches/{id}` |
| `batches:read` | `GET /api/v1/batches/{id}`, `…/summary.csv`, `…/results.zip` |

`GET /api/v1/usage` działa dla każdego ważnego klucza i pokazuje limity oraz zużycie.

## Limity

| Limit | Odpowiedź po przekroczeniu |
|---|---|
| żądania na minutę (per klucz) | 429 `RATE_LIMITED`, `Retry-After`, `RateLimit-Limit` |
| budżet analiz w ostatnich 24 h (per klucz) | 429 `QUOTA_EXCEEDED`, `Retry-After` = czas do zwolnienia budżetu; cała partia jest odrzucana, nic nie powstaje |
| jednocześnie aktywne zadania (pojedyncze zlecenia) | 429 `CONCURRENCY_LIMIT` |
| rozmiar partii (limit klucza, sufit instalacji) | 422 `BATCH_TOO_LARGE` |
| rozmiar CSV | 422 `INVALID_BATCH_INPUT` |
| żądania per IP przed uwierzytelnieniem | 429 `RATE_LIMITED` |

Elementy partii ponad limit aktywnych zadań klucza **czekają** (`pending`) i są zlecane w miarę zwalniania miejsc — to nie błąd.

## Pojedyncza analiza

Te same metody wejścia co `POST /analyze` (`map`, `address`, `parcel_id`, `parcels`, `polygon`).

```sh
curl -sS -X POST "$API/api/v1/analyses" -H "Authorization: Bearer $KEY" \
  -H 'Idempotency-Key: zlecenie-2026-12-21-001' -H 'Content-Type: application/json' \
  -d '{"method":"parcel_id","parcel_identifier":"141801_4.0701.23/8"}'
# 202 {"job_id":"…","status":"queued","status_url":"/api/v1/analyses/…", …}

curl -sS "$API/api/v1/analyses/$JOB_ID" -H "Authorization: Bearer $KEY"      # status, sekcje, wynik (AnalyzeResponse) albo błąd
curl -sS "$API/api/v1/analyses/$JOB_ID/report.pdf" -H "Authorization: Bearer $KEY" -o raport.pdf
curl -sS -X DELETE "$API/api/v1/analyses/$JOB_ID" -H "Authorization: Bearer $KEY"   # anulowanie (idempotentne)
```

Odczyt obsługuje `ETag`/`If-None-Match` (304 bez zmian). Wynik zlecenia jest przechowywany 24 h po zakończeniu (`RETENTION_ANALYSIS_JOB_HOURS`); pole `result.access_token` otwiera raport i pakiet audytowy pod `/report/{analysis_id}` (ważne do `expires_at` tokenu).

## Analiza wsadowa

```sh
# z pliku CSV (nagłówek wymagany: parcel_identifier albo identyfikator; opcjonalnie ref; separator , lub ;)
printf 'parcel_identifier,ref\n141801_4.0701.23/8,A-1\n141801_4.0701.23/7,A-2\n' > dzialki.csv
curl -sS -X POST "$API/api/v1/batches/csv?label=Portfel%20Q4" -H "Authorization: Bearer $KEY" \
  -H 'Idempotency-Key: portfel-q4' -H 'Content-Type: text/csv' --data-binary @dzialki.csv

# albo JSON
curl -sS -X POST "$API/api/v1/batches" -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"label":"Portfel Q4","items":[{"parcel_identifier":"141801_4.0701.23/8","ref":"A-1"}]}'

curl -sS "$API/api/v1/batches/$BATCH_ID" -H "Authorization: Bearer $KEY"                 # status i elementy
curl -sS "$API/api/v1/batches/$BATCH_ID/summary.csv" -H "Authorization: Bearer $KEY" -o podsumowanie.csv
curl -sS "$API/api/v1/batches/$BATCH_ID/results.zip" -H "Authorization: Bearer $KEY" -o wyniki.zip
curl -sS -X DELETE "$API/api/v1/batches/$BATCH_ID" -H "Authorization: Bearer $KEY"      # anulowanie
```

**Status elementu**: `pending` (czeka na miejsce w limicie klucza), `queued`, `running`, `succeeded`, `failed` (błąd analizy — pole `error.code` jak w odpowiedzi synchronicznej, np. `PARCEL_NOT_FOUND`), `cancelled`, `rejected` (odrzucony przy przyjęciu: `INVALID_PARCEL_IDENTIFIER`, `DUPLICATE_IN_BATCH`, `INVALID_ITEM_REFERENCE`), `expired` (wynik usunięty przez retencję). **`failed`, `rejected` i `expired` nigdy nie oznaczają „brak ograniczeń”** — to brak wyniku.
**Status partii**: `processing`, `completed` (wszystkie udane), `completed_with_errors`, `failed` (żaden element nie został policzony), `cancelled`.

`summary.csv` (UTF-8 z BOM): `index, ref, parcel_identifier, status, error_code, error_detail, analysis_id, analysis_status, completeness, completeness_headline, area_sqm, mpzp_zones, pog_legal_status, pog_coverage_status, risks_count, risks, risk_sections, job_sections, report_file`. Komórki zaczynające się od `= + - @` mają przed sobą apostrof.

`results.zip`: `summary.csv`, `manifest.json` (statusy, kody błędów, SHA-256 każdego pliku), `items/<nr>/analysis.json` (bez tokenu dostępu) i `items/<nr>/report.pdf` dla elementów udanych. Dopóki partia trwa: 409 `BATCH_NOT_FINISHED` (`?partial=true` pozwala pobrać stan bieżący). `?include_reports=false` pomija PDF-y (wymagane przy więcej niż `API_BATCH_ZIP_MAX_ITEMS_WITH_REPORTS` udanych elementach).

## Idempotencja

`Idempotency-Key` (1–128 znaków `A-Za-z0-9._:~-`) działa dla `POST /api/v1/analyses`, `/batches` i `/batches/csv`. Powtórzenie z tą samą treścią zwraca istniejące zlecenie/partię (200, `Idempotent-Replayed: true`, bez zużycia budżetu); inna treść z tym samym kluczem to 409 `IDEMPOTENCY_KEY_REUSED`. Klucze idempotencji są per klucz API.

## Błędy

Każdy błąd ma ciało `{"error": "KOD", "detail": "…", "request_id": "…"}` (`request_id` także w nagłówku `X-Request-ID` — podaj go operatorowi). Kody: `UNAUTHORIZED` (401, jeden komunikat dla braku/błędnego/wygasłego/odwołanego klucza), `INSUFFICIENT_SCOPE` (403), `RATE_LIMITED`/`QUOTA_EXCEEDED`/`CONCURRENCY_LIMIT` (429), `BATCH_TOO_LARGE`/`INVALID_BATCH_INPUT`/`VALIDATION_ERROR` (422), `IDEMPOTENCY_KEY_REUSED`/`BATCH_NOT_FINISHED` (409), `QUEUE_FULL`/`SERVICE_UNAVAILABLE` (503, `Retry-After`).

## Konfiguracja (operator)

`RATE_LIMIT_API_V1_PER_MINUTE`, `API_KEY_DEFAULT_*` (domyślne limity nowych kluczy), `API_BATCH_MAX_ITEMS`, `API_BATCH_CSV_MAX_BYTES`, `API_BATCH_DISPATCH_INTERVAL_SECONDS`, `API_BATCH_ZIP_MAX_ITEMS_WITH_REPORTS`, `RETENTION_API_JOB_DAYS` — zob. `.env.example`. Publiczne API wymaga działającej kolejki (`ANALYSIS_ASYNC_ENABLED=true`) i procesu workera.

## Obserwowanie działek (`/watches`)

Okresowe ponowne analizy działki z listą zmian (ADR-068). Dostęp bez kont: założenie obserwacji wymaga tokenu analizy (`X-Analysis-Token`), a dalsze wywołania — tokenu obserwacji (`X-Watch-Token`, `dzw_…`, zwracany **raz** w polu `watch_token`; w bazie jest tylko jego skrót). Brak/zły token, cudza i nieistniejąca obserwacja dają to samo `403 WATCH_ACCESS_DENIED`.

| Metoda i ścieżka | Opis |
| --- | --- |
| `POST /watches` | `{analysis_id, interval_days?, label?}` → `201` ze stanem i `watch_token`. `409` (analiza nie jest ukończona), `404` (brak analizy), `422` (teren złożony), `429` (limity). |
| `GET /watches/{id}` | Stan: następne/ostatnie sprawdzenie, wynik (`changed|unchanged|unverified|failed`), niesprawdzone sekcje, liczba nieprzeczytanych zmian. |
| `PATCH /watches/{id}` | `interval_days`, `label` (null czyści), `paused` (wstrzymanie/wznowienie). |
| `DELETE /watches/{id}` | `204`; usuwa też dziennik. |
| `GET /watches/{id}/changes` | Dziennik: `changes_only`, `unseen_only`, `limit`, `offset`. Wpis: `trigger` (`schedule|release|manual`), `summary`, `changes[]` (sekcja, ścieżka, `before`/`after`, `description`), `unverified[]`, `established_sections`. |
| `POST /watches/{id}/changes/seen` | `{up_to_id?}` → `{marked}`. |
| `POST /watches/{id}/check` | `202 {status: queued|already_pending}`; `429 WATCH_CHECK_TOO_SOON` z `Retry-After`; `503 WATCH_QUEUE_FULL`. |

Źródło, które nie odpowiedziało, **nie jest zmianą** ani „brakiem ograniczeń” — taka sekcja trafia do `unverified`, a poprzedni stan zostaje zachowany. Konfiguracja: zmienne `WATCH_*` i `RETENTION_WATCH_DIFF_DAYS` (`.env.example`).
