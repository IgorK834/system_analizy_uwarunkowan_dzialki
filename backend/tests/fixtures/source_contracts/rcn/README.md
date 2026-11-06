# Zamrożone odpowiedzi usługi RCN (BK-802)

Rzeczywiste odpowiedzi `https://mapy.geoportal.gov.pl/wss/service/rcn` (GUGiK) pobrane skryptem
`backend/scripts/capture_rcn_fixtures.py` (czas i SHA-256 odpowiedzi surowych: `metadata.json`). Kontrakt:
`docs/data_sources/rcn_contracts.md`.

- `capabilities_wfs.xml`, `describe_*.xsd` — GetCapabilities i DescribeFeatureType czterech warstw (`dzialki`, `budynki`,
  `lokale`, `powiaty`).
- `hits_teryt_1261_krakow.xml` — `resultType=hits` dla powiatu z danymi (Kraków); `hits_teryt_9999_none.xml` — kod bez
  danych (`numberMatched="0"`). Żaden z 380 kodów powiatów z PRG nie miał 0 wierszy (2026-11-04), więc przypadek
  „brak pokrycia” jest kontrolny (kod nieistniejący), nie realny powiat.
- `getfeature_dzialki_land_unbuilt_legnica.xml` — próbka z Legnicy (powiat 0262): powierzchnie w **m²**, w przeciwieństwie do ha w Krakowie.
- `getfeature_dzialki_land_unbuilt_krakow.xml`, `getfeature_lokale_krakow.xml`, `getfeature_budynki_krakow.xml` —
  próbki GetFeature (do 100 wierszy; EPSG:2180, kolejność osi northing/easting) z okolicy punktu N=241500, E=568000.

**Dane osobowe.** Skrypt usuwa z próbek atrybuty osobowe i opisowe (twórca i numer dokumentu, strony transakcji, opis
nieruchomości, adresy, oznaczenie transakcji). Usługa zwraca je mimo `PROPERTYNAME`; parser aplikacji też je odrzuca —
test `test_market.py` wstawia je syntetycznie do jednego wiersza, by to sprawdzić.
