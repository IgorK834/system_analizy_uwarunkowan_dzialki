# ADR-064 — Osuwiska i ruchy masowe: SOPO10k przez `identify`, rozłączne statusy i pokrycie gmin

Status: **Zaakceptowany** 2026-12-21 (issue #315, Task 23.9); decyzje właściciela z 2026-12-21 (pkt 6 i 8) rozstrzygnięte, kontrakt sekcji 1.1.
Powiązane: [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md) (rozłączne statusy, brak danych ≠ brak ograniczeń), [ADR-050](ADR-050-rozlaczne-statusy-wyniku.md) (statusy sekcji), katalog źródeł `sopo_rest` w `docs/data_sources/catalog.yaml`.

## Kontekst

Wcześniej klasa „Osuwiska” macierzy dodatkowych ograniczeń była wyłącznie `research`: źródło `sopo_wms` dawało podgląd bez wartości. Zbadano usługę PIG-PIB
`https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/geozagrozenia/sopo_obszary/MapServer` (SOPO10k, System Osłony Przeciwosuwiskowej, zbiór dane.gov.pl nr 1297).

Ustalenia spike’u (2026-12-20, odpowiedzi zamrożone w `backend/tests/fixtures/source_contracts/sopo/`):

* warstwy wektorowe nie wspierają operacji `query`, WFS ani FeatureServer; **działa operacja `identify`** (EPSG:2180, `tolerance=0`, `returnGeometry=true`),
* warstwa 13 = strefy aktywności osuwisk (klasy: aktywne ciągle, okresowo, nieaktywne), warstwa 12 = tereny zagrożone, limit 1000 obiektów (`exceededTransferLimit`),
* warstwa `sopo_stan` (operacja `query`) to wykaz gmin objętych opracowaniem (491) z rokiem zakończenia i aktualnością terenową,
* odległości z adaptera zgadzają się z niezależnym pomiarem Shapely oraz z zakresem 33–71 m odczytanym z OnGeo dla działki 23/8 w Górze Kalwarii.

## Decyzje

1. **Kanał wektorowy: `identify` + `sopo_stan`.** Adapter (`analysis/infrastructure/landslides.py`) odpytuje obie warstwy stref na obwiedni działki rozszerzonej o promień i pobiera wykaz gmin. Obcięcie odpowiedzi,
   treść niebędąca JSON-em, ciało `error` i nieznana etykieta aktywności są błędem kontraktu (`SOPO_RESPONSE_TRUNCATED`, `SOPO_CONTRACT_MISMATCH`), nigdy cichym „brakiem”.
2. **Rozłączne statusy sekcji `landslides`:** `available` (strefy w promieniu), `no_match` (gmina w wykazie, brak stref w promieniu), `no_coverage` (gmina bez opracowania), `unavailable`, `unknown` (zapis sprzed sekcji).
   Brak stref nigdy nie jest prezentowany jako „brak osuwiska”; nieznana wielkość to `null`, nie 0.
3. **Pokrycie.** Strefy znalezione w gminie spoza wykazu albo promień wykraczający poza gminy opracowane dają `partial` w macierzy jakości (ręczna weryfikacja). `no_coverage` jest w kompletności `out_of_scope`
   (`LANDSLIDES_OUT_OF_COVERAGE`), więc `complete` pozostaje osiągalne tam, gdzie opracowania nie ma; zapis sprzed sekcji też jest poza zakresem tamtej analizy.
4. **Promień 500 m** (`LANDSLIDES_RADIUS_M`, 50–5000) to **udokumentowana wartość domyślna projektu**, nie wymóg źródła. Odległość liczona jest od obrysu działki do granicy strefy w EPSG:2180.
5. **Skala 1:10 000.** Wynik jest orientacyjny: nie ocenia stateczności zbocza i nie zastępuje dokumentacji geologiczno-inżynierskiej; zastrzeżenie (z powodem: inna dokładność SOPO10k niż obrysu z EGiB, pkt 8) jest stałym polem odpowiedzi i raportu.
6. **Redystrybucja `allowed` (decyzja właściciela projektu, 2026-12-21).** Dane SOPO są utworem (cytowanie autorów). Brak pisemnego potwierdzenia właściciela danych, ale ponieważ praca jest niekomercyjna, właściciel projektu
   uznał redystrybucję za dopuszczoną: w katalogu `sopo_rest` ma `redistribution: allowed` z jawnym `redistribution_decision` (`project_owner_decision`, zakres `non_commercial`, atrybucja obowiązkowa),
   dowodami oficjalnymi (dane.gov.pl, CC BY 4.0 dla zbioru 1297) i `redistribution_owner_confirmed: false`. Plik `layers/landslides.geojson` trafia więc do pakietu audytowego (z atrybucją w README i `sources.json`).
   Przy użyciu komercyjnym wartość trzeba ponownie sprawdzić z PIG-PIB (`docs/data_sources/redistribution-queries/05-pig-pib.md`).
7. **Uzgodnienie z klasą „Osuwiska” macierzy dodatkowej.** Klasa jest teraz `enabled`, typu `reference_section` — odwołuje się do sekcji `landslides` tej samej analizy (status i źródło), nie niesie własnych wartości
   i nie odpytuje usługi drugi raz, więc obie nie mogą się sprzeczać (`additional-matrix/1.2`).
8. **Rozstrzygnięte 2026-12-21: nie łączymy SOPO10k z precyzją EGiB.** Opis usługi PIG-PIB uznaje za niewskazane analizy przestrzenne łączące SOPO z danymi o dużo większej dokładności (np. EGiB).
   Obrys działki pochodzi z ULDK, czyli z geometrii EGiB (dokładność rzędu centymetrów–decymetrów), a SOPO10k to mapa 1:10 000: dokładność graficzna ok. 1 mm na mapie to **ok. 10 m w terenie**, do tego dochodzi
   generalizacja kartograficzna (granica strefy jest uproszczoną, interpretowaną linią, nie pomiarem). Pole i udział przecięcia, relacja `intersects`/`touches`/`disjoint` oraz odległość podana co do centymetra
   sugerowałyby dokładność, której źródło nie ma — to właśnie takie zestawienie, którego usługa odradza. Wybrano wariant najbardziej rygorystyczny (nie „łagodniejszy” z samym zastrzeżeniem):
   * **pole i udział przecięcia są usunięte** z kontraktu (API, schemat, karta, raport, warstwa audytu, mapowanie pól) i nie są liczone na potrzeby wyniku;
   * **relacja jest pasmem tolerancji** `POSITIONAL_TOLERANCE_M = 10 m` (1 mm na mapie 1:10 000): `within_or_near` — strefa obejmuje działkę albo leży w odległości do 10 m od jej obrysu („w zasięgu strefy lub w pasie
     niepewności mapy ±10 m”), `outside` — dalej;
   * **odległość tylko dla stref `outside`**, zaokrąglona do najbliższych 10 m (połówki w górę), nigdy 0 (`distance_m >= 10`); dla `within_or_near` jest `null` (`null` ≠ 0 m). Pola zestawienia
     `nearest_*_distance_m` mają tę samą regułę: `null`, gdy brak stref danej grupy albo jej najbliższa strefa jest w pasie; liczba takich stref jest w `within_or_near_count`;
   * statusy sekcji i semantyka pokrycia (pkt 2–3) bez zmian; zastrzeżenie skali podaje powód i jest na karcie, w raporcie (uwaga pod nagłówkiem i sekcja ograniczeń) oraz w opisie pola API;
   * przykłady zamrożonych fixtures: Góra Kalwaria 23/8 — najbliższa strefa 32,5 m → **30 m**, najbliższa aktywna 71,05 m → **70 m**; Mogilany 151/6 — strefa aktywna ciągle `within_or_near`, bez pola i udziału.
   Zwykłe użycie wyniku nie traci sensu: użytkownik nadal dowiaduje się, czy działka jest w zasięgu strefy lub tuż przy niej oraz w jakiej odległości rzędu dziesiątek metrów leży najbliższa strefa; nie dostaje fałszywej precyzji.

## Konsekwencje

* Kontrakt odpowiedzi: pole `landslides`, od 2026-12-21 sufiks `+landslides-v1.1` (1.0 → 1.1: usunięte `intersection_area_sqm`, `intersection_pct` i `summary.intersecting_count`; nowe `summary.within_or_near_count`; `relation` ∈ {`within_or_near`, `outside`}; `distance_m` bywa `null`),
  schemat kontekstów opcjonalnych 1.3.1, jakość 1.6, kompletność 1.4, eksporter audytu 1.11.1.
* Zapisane analizy w kontrakcie 1.0 nadal się wczytują: odczyt migruje je do 1.1 (pole i udział przecięcia są odrzucane, `intersects`/`touches` i odległość do 10 m dają `within_or_near`, pozostałe odległości są zaokrąglane
  do 10 m, zestawienie przeliczane z listy obiektów) i dodaje ostrzeżenie o migracji; test regresyjny pilnuje, że to się nie wywraca.
* Raport 5.5–5.6 nie ma kolumny przecięcia; odległości mają prefiks „ok.” i krok 10 m. Etykiety `landslide_relation` w słowniku (wersja `2026-12-21.3`).
* Pakiet audytowy: plik `layers/landslides.geojson` jest dołączany (pkt 6), a jego właściwości niosą `relation` i zaokrągloną odległość (`null` w pasie). Eksporter 1.11.1.
* Brak migracji bazy: sekcja jest zapisywana w migawce `optional_contexts`.
* Odświeżanie: reguła 7 dni to decyzja projektu (źródło nie deklaruje interwału).

## Alternatywy

* **WMS `GetFeatureInfo`** — odrzucone: bez wektora, odległości i przecięcia nie da się obliczyć.
* **Import całego zbioru do PostGIS** — odrzucone na teraz: brak potwierdzonej licencji redystrybucji i dostępnego pliku zbiorczego; `identify` jest wystarczający.
