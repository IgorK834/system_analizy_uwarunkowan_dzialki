# Zamrożone odpowiedzi PIG-PIB: warunki budowlane, CBDH, CBDG (#320)

Odpowiedzi usług ArcGIS REST `https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/` (`geoinz/pmgip300k/MapServer/4`, `hydrogeologia/cbdh_otwory/MapServer/0`,
`cbdg_otwory/MapServer/0`) pobrane skryptem `backend/scripts/freeze_geology_fixtures.py` 2026-12-21 (bajty bez zmian; skróty SHA-256 w `manifest.json`).

* `gora_kalwaria_23_8/` — działka `141801_4.0701.23/8`: wydzielenie serii 18 (arkusz Radom, 1955) z warunkami „dobre”, w 200 m obiekty CBDH i otwór CBDG (OnGeo podaje dla niej inne wartości — patrz ADR-067).
* `mogilany_151_6/` — wydzielenie fliszu („średnio dobre”), brak obiektów w 200 m.
* `lodz_38_25/` — działka `106105_9.0006.38/25` (ULDK, GetParcelByXY): obiekty CBDH i otwory CBDG obu rodzajów w 200 m.
* `conditions.json` — warstwa PmgiP300K 4 (obwiednia działki), `cbdh.json` i `cbdg.json` — obiekty punktowe w obwiedni działki powiększonej o 200 m.

Użycie: `tests/test_geology_contract.py`, `tests/e2e_server.py` (E2E). Redystrybucja źródła `unconfirmed` (katalog źródeł).
