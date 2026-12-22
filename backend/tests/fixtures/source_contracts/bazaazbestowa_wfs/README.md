# Baza Azbestowa — GeoAzbest (WFS), #319

`<przypadek>/{wyroby_dzialki,budynki_z_azbestem}.xml` to pierwsza strona odpowiedzi `GetFeature` adaptera (bbox obrysu działki + 100 m, EPSG:2180, osie
northing/easting), `<przypadek>/commune.xml` to odpowiedź o pokrycie gminy (`cql_filter=teryt='…'`, `numberMatched` = liczba działek gminy).
Pobrane 2026-12-22 z `esip.bazaazbestowa.gov.pl/geoserver/wfs/ows` skryptem `backend/scripts/freeze_asbestos_fixtures.py`; **jedyna zmiana bajtów:
numery REGON w polu `regon` są zerowane** (pole nie jest czytane przez adapter). Działki z ULDK (GetParcelById, 2026-12-22):

* `bytom_1439` (240406_5.0011.1439) — działka wpisana do bazy, w promieniu 11 wpisów; `gmina_far_384` (240406_5.0013.384) — gmina z 1413 wpisami, brak wpisów w promieniu;
* `krakow_580_4` (126105_9.0001.580/4) — jednostka Kraków 126105 (116 wpisów), jeden wpis w promieniu; `building_3131` (140605_4.0001.3131) — budynki z azbestem;
* `commune_146501_zero` — **tylko** odpowiedź o pokrycie gminy 146501 (`numberMatched=0`, usługa nie ma żadnej działki tej jednostki); nie znaleziono działki ULDK w tej
  jednostce, więc test łączy tę odpowiedź z dowolną geometrią i sprawdza wyłącznie ścieżkę „gmina bez wpisów”.
