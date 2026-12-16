# Monitor dryfu kontraktów źródeł (BK-703, #356)

Narzędzie `backend/scripts/check_contract_drift.py` porównuje **na żywo** pobrane kontrakty usług z **zamrożonymi**
kopiami w `backend/tests/fixtures` i zapisuje raport do przeglądu. Nigdy nie zmienia zatwierdzonych kontraktów.

## Co jest sprawdzane

| Rodzina | Cele (identyfikator → zamrożony plik) |
|---|---|
| RU (`ru.*`) | `ru.wms_pog.capabilities`, `ru.wfs_pog.capabilities`, `ru.csw.capabilities`, `ru.wfs_pog.describe_feature_type`, `ru.app_schema.planowanie_przestrzenne_3_0` (`fixtures/ru`, adres z `ru/manifest.json`) oraz `ru.wfs_mpzp.capabilities` / `ru.wfs_mpzp.describe_feature_type` (`fixtures/source_contracts/mpzp`) |
| KIMPZP (`kimpzp.*`) | `kimpzp.wms.capabilities` (fixture WMS 1.3.0 z 2026-12-16 bez bloku kontaktowego; stary 1.1.1 w `kimpzp/regression/`, poza monitorem) i 10 próbek `GetFeatureInfo` z `source_contracts/kimpzp/manifest.json` (adres żądania z manifestu) |
| ULDK (`uldk.*`) | `uldk.sample.get_parcel_by_id` (`source_contracts/uldk/poprawna_146510_8.0502.1_3.txt`) |

## Jak porównuje

* **Semantyka** (nie zależy od kolejności elementów): wersje, `ServiceType`, opłaty i ograniczenia dostępu, układy
  współrzędnych (CRS/SRS), typy cech (`FeatureType`) i warstwy WMS (`queryable`, CRS), operacje (adresy URL GET/POST,
  formaty, parametry), a dla schematów XSD przestrzeń nazw, importy, typy i pola. Próbki KIMPZP/ULDK porównują
  sygnaturę (wynik parsera produkcyjnego: status, kody powodów, czy są akty; status, liczba kolumn, rodzaj geometrii i
  SRID), a nie dane.
* **SHA-256**: stary (zamrożony) i nowy (pobrany) trafiają do raportu. Inny skrót przy tej samej semantyce to wynik
  `cosmetic` (np. `updateSequence`, znaczniki czasu).
* **Przycięte fixtures** (`kimpzp.wms.capabilities` jest pozbawiony bloku kontaktowego): usunięcia i zmiany są
  dryfem, nowe elementy tylko informacją (`info_findings`).

## Wyniki celu (rozłączne)

`unchanged` | `cosmetic` | `drift` | `unavailable`. `unavailable` (timeout, błąd transportu lub HTTP, pusta albo
nieczytelna odpowiedź, DTD w odpowiedzi, brak zamrożonej kopii) niesie dowód (`reason`, `detail`, `http_status`,
`checked_at`) i **nigdy** nie oznacza „bez zmian”. Wynik ogólny: `drift` > `unavailable` > `ok`.

## Raport

`contract-drift.json` i `contract-drift.md` w katalogu z `--output-dir`: data (`checked_at`), liczniki, dla dryfu
lista różnic (usunięto / dodano / zmieniono ścieżkę semantyczną), stary i nowy SHA, **zalecany zakres przeglądu**
(pliki kodu i dokumentacji danej rodziny) oraz `integrity.approved_fixtures_unchanged` (skróty zamrożonych plików
przed i po przebiegu). Katalog wyników nie może leżeć w `tests/fixtures` ani `docs/data_sources`.

Kody wyjścia: `0` brak dryfu, `1` dryf, `3` brak dryfu, ale są cele niedostępne, `2` błąd użycia.

## Bezpieczeństwo przebiegu

Żądania idą przez `OgcClient` (allowlista hostów celów, HTTPS, brak przekierowań, sprawdzenie DNS/IP, limit
4 MiB, brak DTD i encji). Skrypt nie importuje `app.core.settings`, nie dotyka bazy, `catalog.yaml` ani aktywnego
wydania. Nowy kontrakt jest promowany wyłącznie ręcznie: po przeglądzie odświeża się fixtures
(`backend/scripts/fetch_ru_contracts.py`, `capture_kimpzp_fixtures.py`) i dokumentację kontraktu.

## Harmonogram

`.github/workflows/contract-drift.yml`: wtorek 04:23 UTC i `workflow_dispatch`; nie blokuje PR. Raport trafia do
artefaktu i podsumowania zadania; przy dryfie workflow otwiera zgłoszenie „Dryf kontraktów usług źródłowych” albo
dopisuje komentarz do już otwartego (token `GITHUB_TOKEN`, uprawnienia `issues: write`, `contents: read`).
Niedostępność daje tylko ostrzeżenie w przebiegu.

## Testy

`backend/tests/test_contract_drift.py` (offline, `httpx.MockTransport` przez prawdziwy `OgcClient`, gniazda
zablokowane): zmieniony fixture (usunięty typeName/CRS, zmieniony URL i wersja) daje czytelny diff; przestawienie
elementów nie daje zmiany; timeout daje `unavailable` z dowodem; przebieg nie zmienia fixtures ani `catalog.yaml`.
