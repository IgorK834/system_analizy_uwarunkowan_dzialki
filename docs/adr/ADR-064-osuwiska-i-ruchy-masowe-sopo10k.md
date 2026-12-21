# ADR-064 — Osuwiska i ruchy masowe: SOPO10k przez `identify`, rozłączne statusy i pokrycie gmin

Status: **Zaakceptowany** 2026-12-21 (issue #315, Task 23.9), z jedną **otwartą decyzją właściciela** (pkt 8).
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
5. **Skala 1:10 000.** Wynik jest orientacyjny: nie ocenia stateczności zbocza i nie zastępuje dokumentacji geologiczno-inżynierskiej; zastrzeżenie jest stałym polem odpowiedzi i raportu.
6. **Redystrybucja `unconfirmed`.** Dane SOPO są utworem (cytowanie autorów); brak potwierdzonej licencji na redystrybucję surowej geometrii. W pakiecie audytowym plik warstwy jest pomijany z powodem w manifeście,
   a fakty pochodne (status, odległości, klasy) są w `analysis.json`. Geometria stref w odpowiedzi API służy wyłącznie do wyświetlenia na mapie.
7. **Uzgodnienie z klasą „Osuwiska” macierzy dodatkowej.** Klasa jest teraz `enabled`, typu `reference_section` — odwołuje się do sekcji `landslides` tej samej analizy (status i źródło), nie niesie własnych wartości
   i nie odpytuje usługi drugi raz, więc obie nie mogą się sprzeczać (`additional-matrix/1.2`).
8. **Otwarta decyzja właściciela: użycie z danymi EGiB.** Opis usługi uznaje za niewskazane łączenie danych SOPO10k z danymi o znacznie większej dokładności (np. EGiB). Projekt nie nakłada tej analizy
   automatycznie (odległość od działki do strefy jest faktem geometrycznym o wskazanej skali), ale **właściciel musi rozstrzygnąć**, czy takie zestawienie jest dopuszczalne w produkcie oraz jakie zastrzeżenie
   ma towarzyszyć wynikowi. Uwaga jest widoczna w katalogu źródeł i w tym ADR.

## Konsekwencje

* Kontrakt odpowiedzi: nowe pole `landslides`, sufiks `+landslides-v1.0`, schemat kontekstów opcjonalnych 1.3.1, jakość 1.6, kompletność 1.4, eksporter audytu 1.10.0.
* Brak migracji bazy: sekcja jest zapisywana w migawce `optional_contexts`.
* Odświeżanie: reguła 7 dni to decyzja projektu (źródło nie deklaruje interwału).

## Alternatywy

* **WMS `GetFeatureInfo`** — odrzucone: bez wektora, odległości i przecięcia nie da się obliczyć.
* **Import całego zbioru do PostGIS** — odrzucone na teraz: brak potwierdzonej licencji redystrybucji i dostępnego pliku zbiorczego; `identify` jest wystarczający.
