# ADR-048 — Hierarchia źródeł urzędowych i fallbacków: katalog jako jedyne źródło kontraktów, guard uruchomienia, WMS tylko podgląd

Status: **Zaakceptowany** 2026-12-20 (Task 8.4, issue #250). Dokument utrwala decyzję już zaimplementowaną; nie wprowadza zmian w kodzie ani w kontrakcie API.
Powiązane: [ADR-001](ADR-001-modular-monolith.md) (granice modułów), [ADR-002](ADR-002-pog-legal-status-and-coverage.md), [ADR-016](ADR-016-kimpzp-discovery-acts-and-source-status.md),
[ADR-020](ADR-020-mpzp-acts-ru-channel-precedence-and-state.md), [ADR-026](ADR-026-krajowy-stan-pog-rejestr-wersji-aktow.md), [ADR-034](ADR-034-dostawcy-p2-zrodla-rzadowe.md), [ADR-050](ADR-050-rozlaczne-statusy-wyniku.md), [ADR-051](ADR-051-wydania-danych-i-provenance.md).

## Kontekst

System odpowiada na pytania prawne i planistyczne o działkę. Dane pochodzą z kilkudziesięciu usług o bardzo różnej wiarygodności: urzędowych (ULDK, Rejestr Urbanistyczny, KIMPZP, BDOT10k, ISOK, GDOŚ),
podglądowych (WMS/WMTS), eksperymentalnych i takich, których kontrakt albo licencja nie są potwierdzone. Bez jawnej hierarchii adapter mógłby po cichu użyć źródła „jakiegokolwiek”
i przedstawić wynik jako urzędowy, a awaria źródła mogłaby zostać odczytana jako „brak ograniczenia”.

## Decyzje

1. **Jedno źródło prawdy o kontraktach: katalog.** `docs/data_sources/catalog.yaml` jest walidowany przez `backend/app/core/data_sources.py` (`SourceStatus`: `production`, `research`, `contract_required`,
   `no_redistribution`, `placeholder`; CRS tylko z `ALLOWED_SOURCE_CRS`; `target_crs` zawsze `EPSG:2180`). Katalog zawiera 34 wpisy (22 `production`, 7 `research`, 3 `contract_required`,
   1 `no_redistribution`, 1 `placeholder` — stan na 2026-12-20; liczby sprawdza `grep`, nie test, więc mogą się rozjechać z kolejnymi zmianami katalogu). Adresy, warstwy, licencje i CRS nie są wymyślane: brak potwierdzenia = status `research` albo `contract_required` i `production_ready: false`.
2. **Guard uruchomienia.** `ensure_source_runnable` odrzuca źródło, które nie jest jednocześnie `production`, `production_ready` i `contract_confirmed`. Adaptery nowych sekcji wywołują go w korzeniu kompozycji
   (`backend/app/modules/analysis/composition.py`: NMT, BDOT10k, EGiB, rynek, hydrogeologia, hałas, geologia). Dla MPZP dodatkowo `MpzpDataClassification` (`vector_zones`, `act_boundary_document`, `raster`, `unknown`)
   rozstrzyga, co źródło faktycznie potwierdza (ADR-004, ADR-020): RU i KIMPZP nie są źródłami stref wektorowych.
3. **„Urzędowe” to właściwość źródła i dowodu, nie adresu URL.** Status prawny POG wynika wyłącznie z urzędowego kodu (RU/INSPIRE); `PogStatusEvidence.official` odróżnia dowód urzędowy od pochodnego
   (`backend/app/schemas/analyze.py`, `backend/app/shared/planning_status.py`). Brak kodu to `unknown`, nigdy zgadywanie z dat albo obecności geometrii (ADR-002).
4. **Kolejność prób jest jawna i różna dla każdej sekcji; fallback nigdy nie podnosi pewności.**
   * POG: lokalny, przypięty stan krajowy (import GML RU, ADR-026) → discovery w RU przez WFS (ADR-023) → ostatnia potwierdzona wartość z dostępnością `stale` → `unknown`/`unavailable`
     (`_analyze_pog_best_effort` w `backend/app/services/analysis_orchestrator.py`).
   * MPZP: lokalny wektor wydzieleń (`vector_intersection`) → akt z discovery KIMPZP/RU i dokument (`document_candidate`) → symbol podany ręcznie (`manual_user_input`) → `legacy` dla zapisów sprzed wersjonowania
     (`MpzpAssignmentMethod`); szczegóły w [ADR-053](ADR-053-mpzp-wektor-najpierw-i-dowod-z-dokumentu.md).
   * Środowisko: ISOK i GDOŚ wyłącznie przez WFS; WMS ISOK (`isok_wms_fallback_url` w `backend/app/core/settings.py`) jest tylko linkiem referencyjnym do ręcznej weryfikacji wizualnej — analiza rastra WMS nie jest zaimplementowana (`backend/app/services/isok.py`), więc awaria WFS daje `unavailable`, nie wynik z WMS.
5. **WMS/WMTS to wyłącznie podgląd.** Rastrowe kafle (`backend/app/routers/map_tiles.py`, `backend/app/services/wms_tiles.py`) nie są podstawą ustaleń; wartości liczbowe i statusy pochodzą z danych wektorowych,
   dokumentów albo ręcznego wpisu użytkownika. Podkład „Mapa” (OSM) przechodzi przez własne proxy z cache ([ADR-047](ADR-047-dostawca-kafli-podkladowych-i-polityka-osm.md)).
6. **Redystrybucja i świeżość są własnościami źródła, nie wyniku.** `redistribution` i `freshness_policy` żyją w katalogu (`backend/app/shared/data_quality.py`); pakiet audytowy zawiera tylko to, na co pozwala
   wpis katalogu (ADR-011, `backend/app/modules/reporting/application/audit_export.py`).

## Alternatywy

* **Adaptery bez katalogu, konfiguracja w `.env`.** Odrzucone: brak kontraktu, licencji i guardu; łatwo o „placeholder w produkcji” (tak było z dawnym adresem KIUT, zob. `backend/app/services/kiut.py`).
* **Jedno „najlepsze” źródło na sekcję.** Odrzucone: RU jest niekompletny, KIMPZP bywa niedostępny (`docs/operations/kimpzp-outages.md`); potrzebne są kanały równoległe i jawny stan, gdy się rozchodzą (ADR-020).
* **Automatyczny wybór wyniku z podglądu WMS.** Odrzucone: brak kontraktu atrybutów i brak geometrii.

## Konsekwencje i ograniczenia

* Każde nowe źródło wymaga wpisu w katalogu i fixture kontraktu (`backend/tests/fixtures/source_contracts/`); bez tego guard blokuje uruchomienie.
* Fallback jest widoczny w wyniku (osobne ostrzeżenie, `stale`, `assignment_method`), więc UI i raport mogą go oznaczyć (legenda w `docs/architecture/README.md`).
* Guard katalogu nie działa w ścieżce zwykłego żądania HTTP dla wszystkich adapterów historycznych (ULDK, ISOK, GDOŚ w `backend/app/services/`); ich kontrakty chronią testy zgodności z katalogiem, nie guard w czasie działania.
* Stan katalogu nie jest dowodem dostępności usługi; dryf kontraktów wykrywa zadanie `contract-drift` (`docs/data_sources/contract_drift.md`).

## Dowody (kod i testy)

* Kod: `backend/app/core/data_sources.py`, `docs/data_sources/catalog.yaml`, `backend/app/modules/analysis/composition.py`, `backend/app/services/analysis_orchestrator.py`, `backend/app/shared/planning_status.py`.
* Testy: `backend/tests/test_data_sources.py` (walidacja katalogu, guard, spójność z adapterami), `backend/tests/test_planning_status.py`, `backend/tests/test_pog_status_pipeline.py`, `backend/tests/test_contract_drift.py`, `backend/tests/test_redistribution_evidence.py`.
