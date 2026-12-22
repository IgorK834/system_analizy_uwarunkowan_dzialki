# ADR-067 — Geologia i wody podziemne: warunki budowlane 1:300 000, obiekty CBDH i otwory CBDG z PIG-PIB

Status: **Zaakceptowany** 2026-12-21 (issue #320, Task 23.14), z **otwartymi decyzjami właściciela** (pkt 8).
Powiązane: [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md) (brak danych ≠ brak ograniczeń), [ADR-050](ADR-050-rozlaczne-statusy-wyniku.md) (statusy sekcji),
[ADR-064](ADR-064-osuwiska-i-ruchy-masowe-sopo10k.md) (wzorzec sekcji sieciowej PIG-PIB), katalog źródeł `pig_geology_rest` w `docs/data_sources/catalog.yaml`.

## Kontekst

OnGeo ma sekcje geologiczne: Szczegółowa Mapa Geologiczna, geologiczne warunki budowlane, głębokość zwierciadła wód, hydrogeologia, GZWP i obiekty hydrogeologiczne w 200 m.
Aplikacja miała już dwie klasy w macierzy „Dodatkowe uwarunkowania” (BK-805): `geology` (Atlas geologiczno-inżynierski, tylko atlasy wybranych miast) i `hydrogeology` (GZWP, WFS).

Spike SW1 (2026-12-21, wyłącznie publiczne usługi ArcGIS PIG-PIB, odpowiedzi zamrożone w `backend/tests/fixtures/source_contracts/pig_geology/`):

* `geoinz/pmgip300k` warstwa 4 (Przeglądowa mapa geologiczno-inżynierska Polski 1:300 000): 79 609 wydzieleń z opisem warunków budowlanych, `query` z obwiednią w EPSG:2180 działa; pokrycie z lukami, arkusze z lat 1955–1958,
* `hydrogeologia/cbdh_otwory` warstwa 0 (obiekty hydrogeologiczne CBDH) i `cbdg_otwory` warstwa 0 (otwory CBDG): punkty z głębokością obiektu, przeznaczeniem, stratygrafią, rokiem i flagą likwidacji; **bez głębokości zwierciadła wody i bez profilu litologicznego**,
* `geoinz/MgiP50k` (głębokość do pierwszego poziomu wodonośnego, warunki geologiczno-inżynierskie) obejmuje tylko 4 arkusze (Gdańsk, Turek, Józefów, Zebrzydowice); `geoinz/smgip50k` nie ma wydzieleń na działkach kontrolnych; `hydrogeologia/mwp` (monitoring, 3513 punktów) nie ma wartości w pobliżu przypadków kontrolnych,
* przypadek `141801_4.0701.23/8` (Góra Kalwaria): wydzielenie serii 18 „glin zwałowych” z warunkami „dobre; pogarszają się w miarę wzrostu zawodnienia” i jeden obiekt CBDH w 200 m. OnGeo podaje dla tej działki warunki „dostateczne lub złe” i wodę 5–10 m p.p.t. — **wartości te pochodzą z opracowań większej skali, których żaden publiczny kanał wektorowy PIG-PIB nie udostępnia; rozbieżność jest udokumentowana, a nie „naprawiona”**.

## Decyzje

1. **Jedno źródło katalogowe `pig_geology_rest`** z trzema zasobami (`geology_conditions`, `geology_cbdh`, `geology_cbdg`), jeden `source_id` w macierzy jakości. Adapter `analysis/infrastructure/geology.py` odpytuje je niezależnie (obwiednia w EPSG:2180; przecięcie i odległość liczone lokalnie).
2. **Sekcja `geology` składa się z dwóch części:** `conditions` (wydzielenia pod działką: opis, pole i udział przecięcia, skala/arkusz/rok) i `objects` (CBDH + CBDG w promieniu, odległość od obrysu). Opis warunków jest tekstem źródła — **nie wprowadzamy własnej klasyfikacji** („dobre/złe”), bo mapy 1:300 000 nie da się jej uczciwie uzasadnić.
3. **Rozłączne statusy:** `available` (jest co najmniej jeden fakt), `no_coverage` (brak wydzielenia mapy i brak obiektów — to NIE „dobre warunki”), `unavailable` (błąd usługi, zmiana kontraktu, odpowiedź obcięta — także gdy druga część nic nie znalazła), `unknown` (zapis sprzed sekcji); `no_match` jest zarezerwowany. Awaria jednej części przy znalezionych faktach drugiej daje `available` z `reason_code` i `partial` w macierzy jakości.
4. **Null ≠ 0:** odległości i głębokość to `null`, gdy nie ma obiektu; zestawienie obiektów jest `null`, gdy części nie sprawdzono.
5. **Zakres jawnie ograniczony:** `not_covered` wylicza to, czego sekcja nie obejmuje (Szczegółowa Mapa Geologiczna Polski, głębokość zwierciadła wody, profil litologiczny, mapy dużej skali). Lista jest w odpowiedzi API, karcie, raporcie PDF i ograniczeniach. GZWP pozostaje w klasie `hydrogeology` macierzy dodatkowej (`gzwp_wfs`), a atlasy miast w klasie `geology` (`pig_geology_rest` ich nie dubluje).
6. **Promień 200 m** (`GEOLOGY_RADIUS_M`, 50–2000) wynika z zakresu OnGeo („obiekty hydrogeologiczne w 200 m”) i jest wartością projektu, nie wymogiem źródła.
7. **Redystrybucja `allowed` (decyzja właściciela projektu 2026-12-21, praca niekomercyjna — jak dla `sopo_rest`).** Usługi mają tylko `copyrightText: PIG-PIB`; zbiory CBDH (nr 460) i CBDG (nr 677) mają na dane.gov.pl domyślną CC BY 4.0, ale nie wskazują usług, a dla mapy 1:300 000 nie znaleziono zbioru. Strona zasad PIG-PIB jest za ochroną antybotową (nie obchodzono). Pierwotnie pliki warstw były pomijane; po decyzji właściciela z 2026-12-21 (dane PIG-PIB w pracy niekomercyjnej, obowiązkowa atrybucja) `layers/geology_conditions.geojson` i `layers/geology_objects.geojson` trafiają do pakietu audytowego. `redistribution_owner_confirmed` pozostaje `false` (brak pisemnego potwierdzenia PIG-PIB); użycie komercyjne wymaga ponownego sprawdzenia.
8. **Otwarte decyzje właściciela:** (a) czy zdobyć od PIG-PIB dane dużej skali (SMGP 1:50 000, mapy geologiczno-inżynierskie) i głębokość zwierciadła — bez nich AC „23/8: dostateczne lub złe, woda 5–10 m” nie jest odtwarzalne; (b) licencja redystrybucji; (c) promień 200 m i 7-dniowa reguła świeżości; (d) czy sekcja ma wejść do wniosków raportu (dziś tylko ustalenie informacyjne z zastrzeżeniem).

## Konsekwencje

* Kontrakt odpowiedzi: nowe pole `geology`, sufiks `+geology-v1.0`, schemat kontekstów opcjonalnych 1.5, jakość 1.7, kompletność 1.5, eksporter audytu 1.12.0. Jedna migracja: `058_contract_version_512` poszerza `analyses.result_contract_version` z 256 do 512 znaków — `RESULT_CONTRACT_VERSION` po dołożeniu `+geology-v1.0` ma 228 znaków i przekroczyłby zapas 32 znaków przy limicie 256 (przekroczenie dawałoby 503 `PERSISTENCE_FAILED` dopiero na żywo). Sekcja jest zapisywana w snapshocie `optional_contexts` (bez nowej kolumny).
* Macierz jakości ma nową sekcję `geology` (`source_id=pig_geology_rest`); kompletność traktuje `no_coverage` i zapis sprzed sekcji jako `out_of_scope`.
* E2E: trasa `pig_geology` serwuje zamrożone odpowiedzi dla Góry Kalwarii 23/8, a dla pozostałych działek syntetyczne „brak wydzieleń i obiektów”; trasa atlasu (`geoinz_wfs`) została zawężona, by nie przechwytywała nowych usług.

## Alternatywy

* **Atlas geologiczno-inżynierski jako jedyne źródło** — już użyty w BK-805, ale tylko wybrane miasta (poza nimi `no_coverage`).
* **MgiP50k / SMGP 1:50 000** — odrzucone: 4 arkusze / brak wydzieleń na działkach kontrolnych.
* **Własna klasyfikacja warunków (dobre/średnie/złe) z tekstu źródła** — odrzucona: nieuzasadniona dla skali 1:300 000.
