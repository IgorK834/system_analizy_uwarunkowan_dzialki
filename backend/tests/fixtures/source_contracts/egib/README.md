# Zamrożone odpowiedzi powiatowych usług WFS z EGiB (AU-212, spike SW1)

Odpowiedzi pobrano 2026-10-28 (około 11:01–11:02 UTC) z publicznych usług WFS 2.0.0 dwóch powiatów korpusu. Zapytania
miały postać używaną przez adapter: `PROPERTYNAME` z listy dozwolonych atrybutów (bez `GRUPA_REJESTROWA` i innych
danych osobowych), `FILTER` bez przestrzeni nazw po `ID_DZIALKI` i bez geometrii.

| Plik | Usługa | Co zawiera |
| --- | --- | --- |
| `warsaw_dzialki_describe.xml` | https://wms2.um.warszawa.pl/geoserver/wfs/wfs, `wfs:dzialki` (GeoServer, EPSG:2178) | schemat: `POLE_EWIDENCYJNE`, `KLASOUZYTKI_EGIB`, `GRUPA_REJESTROWA`, `NUMER_JEDNOSTKI`, `DATA`, geometria |
| `warsaw_dzialki_getfeature_empty_attributes.xml` | j.w., działka `146510_8.0502.1/3` | rekord bez `POLE_EWIDENCYJNE` i `KLASOUZYTKI_EGIB` (elementy pominięte = null) |
| `legnica_dzialki_describe.xml` | https://wms.legnica.eu/iip/ows, `ms:dzialki` (MapServer, EPSG:2176) | ten sam zestaw atrybutów |
| `legnica_dzialki_getfeature_empty_attributes.xml` | j.w., działka `026201_1.0004.473` | rekord z pustymi elementami `POLE_EWIDENCYJNE` i `KLASOUZYTKI_EGIB` |
| `legnica_dzialki_getfeature_no_match.xml` | j.w., identyfikator `026201_9.9999.1` | odpowiedź bez rekordów (`numberReturned="0"`) |

Wnioski kontraktowe (pełny opis w `docs/data_sources/catalog.yaml`, źródło `egib_powiat_wfs`):

* oba powiaty publikują kolumny powierzchni urzędowej i klasoużytków, ale **bez wartości**: Warszawa 0 z 287751 rekordów
  z `POLE_EWIDENCYJNE`, `GRUPA_REJESTROWA`, `NUMER_JEDNOSTKI`; Legnica 0 z 3000 próbkowanych (z 25697);
* żaden z powiatów nie ma warstwy użytków gruntowych w WFS;
* nginx Legnicy odpowiada 403 na parametr `FILTER` zawierający adres `http://` (deklarację przestrzeni nazw FES),
  dlatego adapter wysyła filtr bez przestrzeni nazw (działa też w GeoServerze Warszawy);
* GeoServer Warszawy odpowiada 400 (`java.io.IOException`) na `startIndex` bez `sortBy`, a klient OGC zawsze stronicuje,
  dlatego adapter dodaje `sortBy=ID_DZIALKI` (MapServer Legnicy przyjmuje oba warianty).

Z tych powodów źródło ma status `contract_required`. Wartościowe rekordy używane w testach parsera (`available`) są
**syntetyczne** — powstały przez wstawienie wartości do rzeczywistej struktury odpowiedzi (patrz `tests/test_egib.py`) i nie
dowodzą formatu żywych danych, którego żaden powiat dziś nie publikuje.
