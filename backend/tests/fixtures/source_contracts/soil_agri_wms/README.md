# Zamrożone odpowiedzi WMS Mapy glebowo-rolniczej GUGiK (#321, AU-215)

Odpowiedzi `GetFeatureInfo` (`text/xml`, WMS 1.3.0, EPSG:2180, `QUERY_LAYERS=0,1`, okno 20 × 20 m, piksel 1 m) usługi
`https://mapy.geoportal.gov.pl/wss/service/pub/guest/MapaGlebowoRolnicza/MapServer/WMSServer`, pobrane skryptem
`backend/scripts/freeze_soils_fixtures.py` 2026-12-22 (bajty bez zmian; skróty SHA-256 w `manifest.json`).

* `gora_kalwaria_23_8/` — działka `141801_4.0701.23/8`: kompleks 6, typ/podtyp Bk, podłoże ps, źródło Mgr5000, stan 01.01.1966 (wszystkie 9 punktów).
* `warszawa_plasko/`, `krakow_zakrzowek/` — kontury o kodach `Tnk` i `Tz` bez typu i bez daty stanu (usługa nie ma słownika kodów; system ich nie interpretuje).
* `zakopane_stok/` — kontur `Ls`/`Bw`, w dwóch punktach drugi, nakładający się kontur `Tz` (lista konturów nie jest rozłączna).
* `outside_baltic/`, `outside_czechia/` — punkty poza zasięgiem opracowania: pusta `FeatureInfoResponse` (nie błąd, nie „brak gleb”).

`point_<n>.xml` odpowiada n-temu punktowi próbkowania (`manifest.json`, `points_epsg2180`). `ESRI_OID` w odpowiedziach zmienia się przy każdym
zapytaniu, więc nie służy jako identyfikator (używamy `LOKALNYID`). ArcGIS REST i WFS tej usługi zwracają HTTP 401 (anonimowo działa wyłącznie WMS).
Użycie: `tests/test_soils_contract.py`, `tests/e2e_server.py` (E2E). Redystrybucja źródła `unconfirmed` (katalog źródeł).
