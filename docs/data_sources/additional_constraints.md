# Dodatkowe uwarunkowania środowiskowe i terenowe — macierz ośmiu klas (BK-805)

Rozpoznanie 2026-11-04, **uzupełnione 2026-11-05 o wybór źródeł dla klas `research`**. Macierz w kodzie
(`backend/app/modules/analysis/domain/additional.py`, `ADDITIONAL_MATRIX`, wersja `additional-matrix/1.1`) jest jedynym źródłem prawdy;
ten dokument jest jej odwzorowaniem, a test `test_additional_constraints.py::test_matrix_document_lists_every_class_and_status` pilnuje
zgodności nazw klas i statusów. Inne kategorie niż poniższe osiem wymagają jawnego rozszerzenia macierzy — nie ma wpisu „inne”.

Zasady: przecięcia tylko z wektorów w EPSG:2180; wartości rastrowe z jawną rozdzielczością i statystyką; **WMS wyłącznie jako podgląd**,
bez pól obliczeniowych; brak danych ≠ brak ograniczenia; awaria usługi nie jest „brakiem przecięcia”; klasa bez potwierdzonego kontraktu ma
status `research` i jest wyłączona z wniosków (sekcja ją pokazuje, nie pomija). **Stan po 2026-11-05: sześć klas `enabled`, dwie `research`.**

| Klasa | Status | Źródło (zweryfikowane) | Jednostka | Skala / czas | Kontrakt | Licencja | Możliwość obliczenia | Ograniczenia |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Hałas | `enabled` | MKiŚ Ekoportal: strategiczne mapy akustyczne 2017 (dyrektywa 2002/49/WE) — WFS `iip.ekoportal.gov.pl/geoserver/ows`, 14 warstw Lden/Lnight (główne drogi, koleje, lotniska, aglomeracje) | dB (Lden, Lnight), klasy 5-dB; m², % działki | mapy 2017 r., cykl 5-letni | potwierdzony: GetCapabilities (96 typów), DescribeFeatureType, GetFeature; EPSG:2180, oś (northing, easting); atrybuty `db_low`/`db_high` | „Brak opłat”, „Brak ograniczeń w publicznym dostępie”; `derived_only` | tak — przecięcie wektorowe | Mapy obejmują tylko główne drogi, koleje, lotniska i aglomeracje >100 tys.; **brak przecięcia nie oznacza ciszy**. Usługa wolna (1–35 s na warstwę). |
| Jakość powietrza | `enabled` | GIOŚ API v1 `api.gios.gov.pl/pjp-api/v1/rest`: `station/findAll` (288 stacji) i `aqindex/getIndex/<id>` | kategoria indeksu, wskaźniki NO2/PM10/PM2.5/O3/SO2; odległość stacji [km] | godzinowo, stacje punktowe | potwierdzony (JSON-LD; `Accept: application/json` → HTTP 406) | dane Państwowego Monitoringu Środowiska; nazwanej licencji nie podano; `derived_only` | tak — **jako kontekst** (najbliższe stacje ≤25 km), nie wartość dla działki | Stacja to punkt, indeks to stan z chwili odczytu, nie średnia roczna; brak stacji nie oznacza czystego powietrza. |
| Geologia | `enabled` | PIG-PIB Atlas geologiczno-inżynierski (BDGI), ArcGIS REST `geoinz/geoinz_wfs/MapServer` — zapytania `query` z poligonem | klasy opisowe; m², % działki | atlasy wybranych miast (np. Atlas Krakowa) | potwierdzony: opis usługi, `query` punktowy i poligonowy, EPSG:2180; zasięg z warstwy „Obszar atlasu” | brak warunków dostępu i użytkowania (metadane); `derived_only` | tak — przecięcie wektorowe, wyłącznie w zasięgu atlasu | Poza atlasem `no_coverage` (nigdy „brak warunków”); mapa 1:10 000 nie zastępuje dokumentacji geologiczno-inżynierskiej. |
| Hydrogeologia (GZWP) | `enabled` | PIG-PIB GZWP — WFS 2.0.0 (`hydrogeologia/gzwp/MapServer/WFSServer`), 3 warstwy poligonowe | m², % działki; głębokość [m]; rok | stan udokumentowania wg atrybutu | potwierdzony: GetCapabilities, DescribeFeatureType, GetFeature; EPSG:2180, oś (northing, easting) | „brak warunków dostępu i użytkowania” (metadane); `derived_only` | tak — przecięcie wektorowe | Przecięcie z GZWP nie jest decyzją ani strefą ochronną. |
| Gleby | `research` | **Wybrane:** EGiB (klasoużytki, klasy bonitacyjne) — usługi powiatowe WFS bez opublikowanych wartości (AU-212, `egib_powiat_wfs`: `contract_required`). **Odrzucone:** KIEG (`integracja.gugik.gov.pl`) — wyłącznie WMS, GetFeatureInfo objęty zakazem harvestingu; Geoportal „Mapa glebowo-rolnicza” — WMS, pokrycie częściowe | klasa bonitacyjna | stan ewidencji | niepotwierdzony (powiaty publikują kolumny, nie wartości) | ograniczony do zakresu art. 40a ust. 2 pkt 1 Pgik | nie — brak wartości w źródle; WMS tylko podgląd | Odblokowanie: powiat z wartościami klasoużytków albo wniosek o dane EGiB; do tego czasu EGiB zwraca `unknown`. |
| Lasy | `enabled` | BDOT10k: pokrycie terenu i odległość do lasu — istniejąca sekcja `land_cover` (ADR-028/029) | m², %, m | wydanie BDOT10k przypięte do analizy | potwierdzony: lokalny import | dane otwarte (katalog: `bdot10k`) | tak — z sekcji `land_cover` tej samej analizy | Las w BDOT10k to klasa pokrycia, nie status prawny lasu; zero tylko dla w pełni sklasyfikowanej działki. |
| Nasłonecznienie (model) | `enabled` | Model astronomiczny (przybliżenie NOAA) + spadek i ekspozycja z NMT (sekcja `terrain`) | h, °, stosunek względny | dni charakterystyczne | nie dotyczy (model wewnętrzny) | nie dotyczy | tak — z jawnymi założeniami | Bezchmurnie, wiązka bezpośrednia, bez zacienienia przez otoczenie. |
| Osuwiska | `research` | **Wybrane:** PIG-PIB SOPO (zbiór dane.gov.pl nr 1297, CC BY 4.0). Usługa `geozagrozenia/sopo_obszary` (14 warstw, EPSG:2180) udostępnia **wyłącznie WMS**: `query` wyłączone (HTTP 400 „requested capability is not supported”), brak FeatureServer i WFS | obszar, stopień aktywności — tylko podgląd | stan rejestru SOPO (miesięcznie) | WMS potwierdzony; kanał wektorowy niedostępny | dane SOPO są utworem (cytowanie autorów); PIG-PIB zastrzega cele dopuszczalne i niewskazane | nie — WMS jest wyłącznie podglądem | Odblokowanie: wniosek do PIG-PIB o wektor SOPO10k (plik/WFS) z warunkami cytowania; skala 1:10 000. |

## Dlaczego klasy `research` zostały takie (po rozpoznaniu 2026-11-05)

* **Osuwiska** — najlepsze źródło jest rządowe i otwarte (SOPO), ale usługa celowo nie udostępnia wektora: `sopo_obszary` ma `capabilities: Map,Query`,
  lecz każde zapytanie `query` kończy się HTTP 400; WFS i FeatureServer nie istnieją; aplikacja `mapa.osuwiska.pgi.gov.pl` jest za ochroną Incapsula. Opis usługi
  wymaga cytowania autorów i odradza łączenie z danymi EGiB. Liczenie przecięć z obrazu WMS jest wykluczone zasadą macierzy.
* **Gleby** — klasy bonitacyjne są w EGiB, ale usługi powiatowe nie publikują wartości (AU-212). Krajowa integracja (KIEG) ma tylko WMS i zakazuje
  harvestingu GetFeatureInfo; mapa glebowo-rolnicza (WMS Geoportalu) pokrywa część kraju. Alternatywy nierządowe (SoilGrids) nie dają klas bonitacyjnych.

## Przypadki referencyjne klas włączonych

| Klasa | Przypadek | Oczekiwany wynik (test) |
| --- | --- | --- |
| Hałas | Kraków, centrum (E 567 000–567 060, N 244 200–244 260), zamrożone odpowiedzi 2026-11-05 | przecięcie z klasami hałasu dróg aglomeracji Lden (`db_low` < `db_high`, suma pól ≤ 3 600 m²); Lnight tylko dla źródeł z trafieniem Lden |
| Geologia | ta sama działka | Atlas Krakowa (I04): seria gruntów „antropogeniczne, nierozdzielone” (QhA), przydatność „małokorzystne”, warunki budowlane „ograniczone”, woda 5–10 m; brak gruntów słabych i pustek |
| Jakość powietrza | Kraków, Rynek (50,0614°N 19,9372°E) | do trzech najbliższych stacji ≤25 km, posortowane wg odległości; „Brak indeksu” to brak wartości, nie kategoria |
| Hydrogeologia | Pisz (N 643756, E 685851), działka 60 × 60 m | GZWP udokumentowany nr 216 „Sandr Kurpie” (główny, 1998, głębokość 2–10 m) pokrywa 100% działki; plus poligon nieudokumentowany |
| Hydrogeologia | Warszawa (N 486757, E 637382) | dwa poligony nieudokumentowane |
| Hydrogeologia | Kraków (N 244246, E 567045) | `no_match` — wszystkie trzy warstwy sprawdzone |
| Lasy | działka sklasyfikowana: 400 m² lasu z 1000 m²; odległość do lasu 120 m | 40% działki; las w promieniu 5 km: 120 m |
| Nasłonecznienie | Warszawa 52,2297°N | dzień 16 h 47 min (21.06) i 7 h 42 min (21.12) wg tablic astronomicznych (±3 min) |

## Fixtures i skrypty

- `backend/tests/fixtures/source_contracts/gzwp/` — zamrożone odpowiedzi PIG-PIB (`backend/scripts/capture_gzwp_fixtures.py`).
- `backend/tests/fixtures/source_contracts/{noise,atlas,gios}/` — zamrożone odpowiedzi Ekoportalu, atlasu i GIOŚ z 2026-11-05
  (`backend/scripts/capture_environment_fixtures.py`; poligony przycięte do okna 600 m wokół działki, struktura i atrybuty bez zmian).
- Pułapki: osie `urn:ogc:def:crs:EPSG::2180` to (northing, easting) także w `bbox`; nazwy atrybutów GZWP mają polskie litery (`Głębokość_od__m_`);
  Ekoportal zwraca duże poligony (do 2,4 MB) i bywa wolny — adapter odpytuje Lden równolegle, a Lnight tylko dla rodzajów źródeł z trafieniem Lden
  (założenie: Lnight ≥ 50 dB występuje tam, gdzie Lden ≥ 55 dB); pierścienie ESRI: zewnętrzne zgodnie z ruchem wskazówek zegara; `exceededTransferLimit` = wynik niepełny.
- Wpisy katalogu: `ekoportal_noise_wfs`, `pig_geoinz_atlas`, `gios_api`, `gzwp_wfs` (`production`, `derived_only`); `cbdg_otwory_wfs`, `sopo_wms`
  (`research`); `egib_powiat_wfs` (`contract_required`).
