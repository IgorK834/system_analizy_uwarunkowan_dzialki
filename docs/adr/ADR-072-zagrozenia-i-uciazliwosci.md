# ADR-072 — Zagrożenia i uciążliwości: hałas i powietrze odnotowane z istniejących klas, azbest z Bazy Azbestowej, trzy podsekcje `contract_required`

Status: **Zaakceptowany** 2026-12-22 (issue #319, Task 23.13, AU-213), z **otwartymi decyzjami właściciela** (pkt 10).
Powiązane: [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md) (brak danych ≠ brak ograniczeń), [ADR-050](ADR-050-rozlaczne-statusy-wyniku.md) (statusy sekcji),
[ADR-064](ADR-064-osuwiska-i-ruchy-masowe-sopo10k.md) i [ADR-069](ADR-069-strefy-ochronne-i-ograniczenia-specjalne.md) (reguła skali: pasmo tolerancji, zaokrąglenie do 10 m; tu zastosowana odwrotnie, patrz pkt 4),
[ADR-067](ADR-067-geologia-i-wody-podziemne-pig-pib.md) (wzorzec sekcji informacyjnej), BK-805 (klasy `noise` i `air_quality` w `additional_constraints`),
katalog źródeł: `bazaazbestowa_wfs`, `gios_concentration_map`, `bdot10k_nuisance_objects`, `egms_subsidence`, `nmt_water_stagnation` w `docs/data_sources/catalog.yaml`.

## Kontekst

Zadanie wymienia sześć podsekcji: hałas, powietrze, azbest, obiekty uciążliwe, osiadanie terenu i stagnację wody. Każda ma mieć osobny, rozłączny status
(`available | no_match | no_coverage | unavailable | unknown`), kod przyczyny i pochodzenie; co najmniej trzy z potwierdzonym kontraktem i testami, pozostałe z jawnym uzasadnieniem w katalogu.
Wartości OnGeo dla działki 23/8 (hałas 40–45 dB na 90% działki, PM10 20 µg/m³) są wyłącznie porównaniem kontrolnym; OnGeo nie jest odpytywane.

Spike SW1 (2026-12-22, wyłącznie oficjalne usługi publiczne, bez kont i bez obchodzenia zabezpieczeń):

* **Hałas i powietrze już istnieją** (BK-805): klasa `noise` (strategiczne mapy akustyczne 2017, WFS Ekoportalu MKiŚ) i `air_quality` (stacje i indeks GIOŚ) mają potwierdzone kontrakty, zamrożone odpowiedzi i testy. Opis zadania („aplikacja żadnej z nich nie ma”) jest nieaktualny.
* **Roczny model stężeń GIOŚ — nowe ustalenie.** `api.gios.gov.pl/pjp-api/v1/rest/concentration/getDistributionsOfConcentrationsMap?year=&indicatorType=OZ&indicator=PM10_sr_roczna` zwraca ogólnopolski GeoJSON (EPSG:4326)
  wielokątów o atrybutach `nazwa_wska`, `typ_wskaz`, `rok`, `wartosc`. Lata 2019–2022 odpowiadają HTTP 200; 2023 i 2024 zwracają błąd `API-ERR-100003`. Odpowiedź PM10 2022 ma 66,6 MB (127 043 wielokąty; 2021: 110,9 MB; czas 14–23 s),
  więc wymaga importu do PostGIS, a nie zapytania na żądanie. Wartość 2022 dla działki Góra Kalwaria 23/8 to **21,9 µg/m³** (OnGeo: 20; różnica 1,9, zgodne co do rzędu wielkości). Notatki BK-805 o braku publicznego kanału są nieaktualne.
* **Azbest — pełny kontrakt.** Baza Azbestowa (MRiT) ma publiczną usługę WFS GeoAzbest: `https://esip.bazaazbestowa.gov.pl/geoserver/wfs/ows` (adres `…/wfs/wfs` z GetCapabilities zwraca 404).
  Warstwy: `wyroby_dzialki` (obrysy działek z wyrobami, geometria `geom_dzialki`, ok. 2,08 mln), `budynki_z_azbestem` (obrysy budynków, `geom_obiektu`, ok. 1,84 mln) i `wyroby_rury` (linie, 3 625; nieużywana).
  Format `application/gml+xml; version=3.2` zwraca HTTP 400 — adapter prosi o `text/xml; subtype=gml/3.2`; bez `outputFormat` serwer odpowiada błędem „Multiple responses”. EPSG:2180 z osiami (northing, easting), także w `bbox`. Zapytanie 600 × 600 m trwa ok. 0,1 s.
  Usługa nie podaje daty zestawu danych; bazę zasilają gminy i marszałkowie. Pokrycie gminy: `cql_filter=teryt='XXXXXX'` z `count=1` daje `numberMatched` (240406 → 1413, 126101 → 0, 146501 → 0).
* **Obiekty uciążliwe, osiadanie, stagnacja wody — brak źródła spełniającego kryteria bez decyzji właściciela** (pkt 6).

## Decyzje

1. **Jedna sekcja `nuisances` z sześcioma podsekcjami**, każda z własnym statusem, kodem przyczyny i źródłem. Status zbiorczy to najlepszy status z trzech sprawdzalnych podsekcji (`noise`, `air_quality`, `asbestos`)
   w kolejności `available > unavailable > no_match > no_coverage > unknown`; trzy podsekcje `contract_required` nie wchodzą do agregatu. Niedostępna podsekcja jest zawsze widoczna osobno — awaria nigdy nie daje „brak zagrożenia”.
2. **Hałas i powietrze są odnotowywane, nie odpytywane ponownie.** `NoiseBlock` i `AirQualityBlock` kopiują status, kod przyczyny, najwyższą klasę Lden/Lnight (`strongest_*_class`, liczbę trafień, rok mapy) i najbliższą stację z klas `additional_constraints`.
   Dzięki temu nie ma dwóch kopii zapytań ani rozjazdu wartości; klasa `research` lub brak klasy to jawny `no_coverage`/`unavailable`, nie „cisza”. Poza zakresem pozostają źródła lokalne hałasu i roczny model powietrza (`not_covered`).
3. **Azbest: źródło `bazaazbestowa_wfs`, `contract_confirmed`.** Adapter (`AsbestosWfsSource`) pobiera dwie warstwy niezależnie po obwiedni działki + promień 100 m (`NUISANCES_ASBESTOS_RADIUS_M`) i osobno sprawdza pokrycie gminy (TERYT z identyfikatora działki).
   Status: znalezione wpisy → `available` (przy awarii jednej warstwy z `NUISANCES_ASBESTOS_PARTIAL`); brak wpisów i awaria warstwy → `unavailable`; brak gminy → `unknown`; pokrycia gminy nie sprawdzono → `unknown`; gmina bez żadnej działki w bazie → `no_coverage`
   (`NUISANCES_ASBESTOS_COMMUNE_NO_RECORDS`: gmina mogła nie wprowadzić danych); w pozostałych przypadkach `no_match` z ostrzeżeniem, że baza jest zasilana przez gminy i brak wpisu nie dowodzi braku azbestu. Zmiana schematu (nazwa warstwy, brak geometrii,
   `ExceptionReport`, ucięty XML, brak `numberMatched`) to `NUISANCES_ASBESTOS_CONTRACT_MISMATCH`.
4. **Precyzja: tu obrysy są kadastralne, więc reguła skali NIE nakłada pasma ±10 m.** ADR-064 i ADR-069 zabraniają fałszywej precyzji przy mapach drobnoskalowych; obrysy `geom_dzialki` pochodzą z ewidencji (działki), a `geom_obiektu` z obrysów budynków, więc odległość jest liczona w EPSG:2180
   na rzeczywistej geometrii i zaokrąglana do **1 m** (nigdy 0). Relacja `on_parcel` zachodzi, gdy identyfikator ze źródła równa się identyfikatorowi działki albo pole wspólne ≥ 1 m²; wtedy `distance_m = null`, a `overlap_sqm` jest podane.
   Wartości te nie są wnioskami: stopień pilności i lata pochodzą ze źródła bez własnej klasyfikacji.
5. **Prywatność.** Pola `rodzaj_podmiotu`, `regon` i ilości wyrobu **nie są czytane ani zapisywane**; w zamrożonych odpowiedziach REGON jest zerowany (jedyna zmiana bajtów źródła, opisana w `fixtures/.../README.md`). Skrypt `freeze_asbestos_fixtures.py` robi to przy pobieraniu.
6. **Trzy podsekcje `contract_required` (stałe `no_coverage` z jawnym kodem):**
   * `nuisance_objects` (`bdot10k_nuisance_objects`) — „obiekt uciążliwy” nie jest klasą BDOT10k; wybór klas (zbiorniki, transformatory, oczyszczalnie, ferma, …) i promienia to decyzja właściciela;
   * `subsidence` (`egms_subsidence`) — Europejski Model Ruchów Gruntu (Copernicus) wymaga konta EU Login i importu; konta nie utworzono, więc kontrakt niepotwierdzony; układ źródłowy EPSG:3035 nie jest na liście CRS katalogu, wpisano zastępczo EPSG:4326 do czasu rozszerzenia listy;
   * `water_stagnation` (`nmt_water_stagnation`) — depresje bezodpływowe z NMT to heurystyka bez zbioru kontrolnego i progów potwierdzonych przez właściciela; bez nich nie wolno twierdzić o stagnacji ani jej braku.
7. **Redystrybucja.** `bazaazbestowa_wfs`: `derived_only` na dowodzie z metadanych usługi (`Fees/AccessConstraints = NONE`) — nie jest to decyzja właściciela; warstwa `layers/nuisances_asbestos.geojson` (obrysy przycięte do okna wyszukiwania; bez pól o podmiocie i ilości) trafia do paczki audytowej
   przy `allowed` i `derived_only`, a jest pomijana (z wpisem w manifeście) przy `forbidden` i `unconfirmed`. `gios_concentration_map`: `unconfirmed`. Szkic pisma do MRiT: `redistribution-queries/10-mrit-baza-azbestowa.md`.
8. **Informacyjny charakter i kompletność.** Sekcja nie wchodzi do wniosków ani do oceny zgodności. W macierzy jakości (wersja 1.9) jest jedna sekcja `nuisances_asbestos` z `source_id = bazaazbestowa_wfs` (hałas i powietrze mają już własne wpisy
   w sekcji dodatkowych uwarunkowań); w kompletności (1.7) jest `checked` albo `out_of_scope`, nigdy „niekompletne z powodu zagrożeń”. Świeżość: reguła domyślna 7 dni na dowodzie braku deklaracji usługi (do decyzji, pkt 10f).
9. **Porównania kontrolne z OnGeo (bez zapytań do OnGeo), działka 23/8 Góra Kalwaria.** PM10: model roczny GIOŚ 2022 = 21,9 µg/m³ wobec 20 µg/m³ OnGeo (zgodne). Hałas: mapa strategiczna dróg 2017 przecina obwiednię działki w 10 obiektach klas 50–69 dB (Lden),
   czyli wyżej niż 40–45 dB OnGeo — przyczyny rozbieżności nie zbadano (metodę OnGeo znamy tylko z opisu zadania); **nie policzono udziału powierzchni działki w klasach**, więc wniosku o zgodności nie ma i pozycja zostaje do przeglądu właściciela.
10. **Otwarte decyzje właściciela:** (a) pisemne potwierdzenie MRiT warunków ponownego wykorzystania Bazy Azbestowej (i czy wolno przyciętą geometrię w pakiecie) oraz GIOŚ dla map stężeń; (b) promień 100 m i limit kandydatów 50; (c) import rocznego modelu stężeń GIOŚ (66–111 MB na wskaźnik i rok; lata 2023–2024 niedostępne) i wybór wskaźników;
   (d) klasy BDOT10k dla obiektów uciążliwych i promienie; (e) konto EU Login dla EGMS i zakres importu; (f) reguła świeżości azbestu; (g) progi heurystyki stagnacji wody i zbiór kontrolny; (h) czy odczytywać warstwę `wyroby_rury` (instalacje azbestowo-cementowe, 3 625 odcinków);
   (i) agregat statusu sekcji; (j) czy `no_coverage` gminy bez wpisów ma blokować wnioski, czy tylko informować.

## Konsekwencje

* Kontrakt odpowiedzi: nowe pole `nuisances` (schemat 1.0), sufiks `+nuis-v1.0`, kontekst opcjonalny 1.7, jakość 1.9, kompletność 1.7, eksporter audytu 1.14.0, etykiety `2026-12-22.3`. Bez migracji bazy.
* Nowe ustawienia: `NUISANCES_ENABLED`, `NUISANCES_ASBESTOS_RADIUS_M` (pozostałe — kandydaci, limit czasu, limit bajtów — w `settings.py`).
* Zamrożone dane: `tests/fixtures/source_contracts/bazaazbestowa_wfs/` (4 działki + gmina bez wpisów; SHA-256 w manifeście), `gios_concentration_map/pm10_2022_excerpt.json` (wycinek 3 działek; SHA-256 pełnej odpowiedzi 66,6 MB w manifeście wycinka).
* Raport: tabele 5.14–5.15 po sekcji stref ochronnych; mapa raportu i paczka audytowa dostają warstwę `nuisances_asbestos`.

## Alternatywy

* **Nowe zapytania do usług hałasu i powietrza w sekcji `nuisances`** — odrzucone: dublowałyby BK-805 i mogły rozjechać wartości w jednej analizie.
* **Pasmo ±10 m i zaokrąglenie do 10 m dla azbestu** — odrzucone: geometria jest kadastralna; byłoby to sztuczne pogorszenie dokładności.
* **Odczyt REGON i ilości wyrobu** — odrzucone: dane o osobach i podmiotach nie są potrzebne do ustalenia położenia i zwiększają ryzyko.
* **Heurystyka stagnacji wody z NMT bez zbioru kontrolnego** — odrzucona: niesprawdzalna; byłaby twierdzeniem bez podstaw.
* **Konto EU Login dla EGMS na potrzeby spike'u** — odrzucone: tworzenie kont wymaga zgody właściciela.
