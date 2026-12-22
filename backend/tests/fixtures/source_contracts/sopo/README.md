# Zamrożone odpowiedzi SOPO10k (PIG-PIB), #315

Odpowiedzi usługi `https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/geozagrozenia/sopo_obszary/MapServer` pobrane skryptem
`backend/scripts/freeze_sopo_fixtures.py` (bajty bez zmian; skróty SHA-256 w `manifest.json`).

* `gora_kalwaria_23_8/` — działka `141801_4.0701.23/8`: osiem stref nieaktywnych i okresowych 33–71 m od działki (OnGeo: 33–71 m).
* `mogilany_151_6/` — działka przecinająca strefę aktywną (kontrakt 1.1: `within_or_near`, bez pola i udziału przecięcia).
* `stan.json` — warstwa `sopo_stan` (wykaz gmin), `identify_13.json` — strefy aktywności, `identify_12.json` — tereny zagrożone.

Użycie: `tests/test_landslides_contract.py`, `tests/e2e_server.py` (E2E). Dane SOPO są utworem; redystrybucja `unconfirmed` (katalog źródeł).
