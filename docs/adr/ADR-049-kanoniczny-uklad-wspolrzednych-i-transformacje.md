# ADR-049 — Kanoniczny układ współrzędnych: EPSG:2180 do obliczeń, EPSG:4326 do prezentacji, EPSG:3857 tylko dla kafli

Status: **Zaakceptowany** 2026-12-20 (Task 8.4, issue #250). Utrwala konwencję obecną w kodzie od początku projektu; bez zmian kontraktu API.
Powiązane: [ADR-001](ADR-001-modular-monolith.md) (`app.shared` jako publiczny typ CRS), [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md) (CRS w katalogu źródeł),
[ADR-007](ADR-007-pog-vector-tiles-and-shared-presentation.md) (kafle MVT), [ADR-010](ADR-010-report-v2-and-deterministic-maps.md) (kadr mapy raportu), [ADR-020](ADR-020-mpzp-acts-ru-channel-precedence-and-state.md) (oś RU).

## Kontekst

Dane wejściowe są w kilku układach: ULDK i BDOT10k w EPSG:2180 (PUWG 1992), przeglądarka i GeoJSON w EPSG:4326, kafle webowe w EPSG:3857, a Rejestr Urbanistyczny w EPSG:2180 z kolejnością osi
północ–wschód w `bbox` i `gml:posList` (ADR-020). Pole powierzchni i odległości w stopniach albo w Web Mercator są błędne, a pomylona kolejność osi daje poprawnie wyglądające, ale przesunięte wyniki.

## Decyzje

1. **EPSG:2180 jest jedynym układem obliczeń.** Pola, przecięcia, odległości i bufory liczy się wyłącznie w metrach EPSG:2180; kolumny geometrii mają SRID 2180 (`backend/app/models/parcel.py`,
   test migracji `backend/tests/test_alembic_integration.py::test_parcels_geometry_has_srid_2180_after_migration`). Stała `CANONICAL_CRS` i lista dozwolonych układów źródłowych leżą w `backend/app/shared/crs.py`
   (importowalnej z `domain`); katalog źródeł wymusza `target_crs = EPSG:2180` i odrzuca nieznane kody (`backend/app/core/data_sources.py`, `backend/tests/test_data_sources.py`).
2. **EPSG:4326 wyłącznie do prezentacji i wymiany.** GeoJSON w odpowiedzi API, eksporty GPX/KML (obsługują wyłącznie 4326) i geometrie wycinków do mapy powstają przez `transform_geometry_to_wgs84`
   (`backend/app/services/geojson.py`); pola odpowiedzi nigdy nie są liczone z geometrii 4326 (`geometry_geojson` strefy POG to „przecięcie jako GeoJSON EPSG:4326 — wyłącznie do prezentacji”,
   `backend/app/schemas/analyze.py`). Formaty GPX i KML odrzucają wejście w 2180 z podpowiedzią (`backend/tests/test_exports.py`).
3. **EPSG:3857 tylko dla kafli i podkładów.** Wektorowe kafle MVT (POG) są generowane przez `ST_Transform(..., 3857)` w SQL (`backend/app/modules/imports/infrastructure/pog_map_tables.py`,
   `backend/app/modules/planning/infrastructure/mvt.py`); kafle terenu przeliczają współrzędne 3857→2180 przed odczytem rastra (`backend/app/modules/analysis/infrastructure/terrain_tiles.py`).
   Wyników liczbowych nie wyprowadza się z kafli.
4. **Zawsze `always_xy=True`.** Każdy `pyproj.Transformer` w projekcie jest tworzony z `always_xy=True`, więc współrzędne to (x, y) = (długość, szerokość) lub (wschód, północ); wyjątki osi
   (RU: północ, wschód) są obsłużone lokalnie w adapterze i opisane w ADR-020 oraz w fixtures `backend/tests/fixtures/`. Zapytanie ULDK używa jawnego SRID (`xy=X,Y,2180`, `backend/app/services/uldk.py`).
5. **Transformacja na granicy, jednokrotnie.** Dane importowane są reprojektowane do 2180 w `repair_geometry` (`backend/app/modules/imports/infrastructure/repository.py`) przed naprawą topologii w PostGIS;
   punkty z przeglądarki (`lon`, `lat`) są przeliczane do 2180 raz (`backend/app/services/geometry.py`, funkcja zgłasza `ValueError` dla punktów spoza Polski; testy w `backend/tests/test_geometry.py`).
6. **Raport i snapshot mapy są w 2180.** Kadr mapy raportu jest metryczny w EPSG:2180 (ADR-010; `backend/app/modules/reporting/domain/map_snapshot.py`, `backend/tests/test_report_map.py`); kafle podkładu
   są przeliczane do 2180 siatką czworokątów w trakcie renderowania (`backend/app/services/report_basemap_fetch.py`; WMTS służy tylko jako obraz).
7. **Pakiet audytowy opisuje układy osobno:** analiza w 2180, GeoJSON w 4326 (`backend/tests/test_audit_export.py::test_crs_are_described_separately_and_geojson_is_wgs84`).

## Alternatywy

* **Obliczenia w 4326 / geografii PostGIS.** Odrzucone: pole i bufory w metrach są wymogiem domeny, a dane źródłowe i tak są w 2180.
* **Przechowywanie w 3857.** Odrzucone: zniekształca pola i odległości na szerokościach Polski.
* **Zapis geometrii w układzie źródła.** Odrzucone: przecięcia między źródłami wymagałyby transformacji w każdym zapytaniu.

## Konsekwencje i ograniczenia

* Pole to pole w odwzorowaniu EPSG:2180; system nie koryguje zniekształceń odwzorowania ani nie porównuje z polem ewidencyjnym jako „prawdą” (EGiB jest osobnym, informacyjnym kontekstem — ADR-031).
* Granica `shared`/`domain` pozostaje wolna od `pyproj`; transformacje żyją w `services` i `infrastructure` (zob. [ADR-056](ADR-056-wyjatki-services-i-plan-migracji-modulow.md)).
* Test jednego miejsca prawdy nie istnieje dla wszystkich transformerów: spójność `always_xy` utrzymuje przegląd kodu i testy lokalne (`backend/tests/test_geometry.py`, `backend/tests/test_address_local_index.py`).

## Dowody (kod i testy)

* Kod: `backend/app/shared/crs.py`, `backend/app/services/geometry.py`, `backend/app/services/geojson.py`, `backend/app/modules/imports/infrastructure/repository.py`.
* Testy: `backend/tests/test_geometry.py`, `backend/tests/test_data_sources.py`, `backend/tests/test_alembic_integration.py`, `backend/tests/test_exports.py`, `backend/tests/test_audit_export.py`, `backend/tests/test_report_map.py`, `backend/tests/test_address_local_index.py`.
