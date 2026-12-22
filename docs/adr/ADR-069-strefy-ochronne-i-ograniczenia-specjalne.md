# ADR-069 — Strefy ochronne i ograniczenia specjalne: obszary CPK, cmentarze z BDOT10k, uzdrowiska z rejestru Ministra Zdrowia

Status: **Zaakceptowany** 2026-12-22 (issue #322, Task 23.16, AU-216), z **otwartymi decyzjami właściciela** (pkt 9).
Powiązane: [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md) (brak danych ≠ brak ograniczeń), [ADR-050](ADR-050-rozlaczne-statusy-wyniku.md) (statusy sekcji),
[ADR-064](ADR-064-osuwiska-i-ruchy-masowe-sopo10k.md) (pasmo tolerancji ±10 m, odległość zaokrąglona do 10 m, bez pola i udziału przecięcia),
[ADR-063](ADR-063-zabytki-i-ochrona-archeologiczna-z-rejestrow-nid.md) i [ADR-067](ADR-067-geologia-i-wody-podziemne-pig-pib.md) (wzorzec sekcji informacyjnej),
katalog źródeł: `cpk_wfs`, `mz_spa_register`, `closed_areas_geoportal`, `bdot10k` w `docs/data_sources/catalog.yaml`.

## Kontekst

OnGeo pokazuje „Strefy ochronne i ograniczenia specjalne”: cmentarze (bufor 50 m i obecność w 300 m), tereny zamknięte, strefy ochrony uzdrowiskowej i obszary prawa pierwokupu
Centralnego Portu Komunikacyjnego. Zadanie wymaga osobnych podwarstw z komunikatem informacyjnym oraz — gdy źródło nie ma potwierdzonego kontraktu — `contract_required` (warunek stopu SW1).

Spike SW1 (2026-12-22, wyłącznie oficjalne usługi publiczne):

* **CPK:** usługa GUGiK `mapy.geoportal.gov.pl/wss/ext/CPK/CentralnyPortKomunikacyjny` (MapServer, WFS 2.0.0, `Fees = NONE`, `AccessConstraints = NONE`). Cztery warstwy: `Zakazy_inwestycyjne_sz`
  (zakazy inwestycyjne i szczególne zasady nabywania nieruchomości, w tym prawo pierwokupu, art. 29b ustawy o CPK), `Zakazy_inwestycyjne`, `Prawo_wykonywania_badan`, `Plany_Rezerwacji_Terenu`.
  Geometria w EPSG:2180 (osie northing, easting także w `bbox`), obiekty bez stabilnego identyfikatora, pusty wynik to poprawna kolekcja, błąd to `ows:ExceptionReport` z HTTP 200. Skala map z załączników nie jest podana.
* **Cmentarze:** BDOT10k `OT_KUSC_A` (kompleks sakralny) z rodzajami *cmentarz komunalny*, *wojenny*, *wyznaniowy* — bez `kategoriaIstnienia`; paczki 0262 (6 cmentarzy dla ludzi z 25 obiektów) i 1261 (40 ze 152).
* **Uzdrowiska:** jedyne oficjalne źródło to rejestr Ministra Zdrowia (wersja 17.0, 2026-12-17: 48 uzdrowisk i 7 obszarów ochrony), dwie tabele niespacjalne na poziomie gminy, bez TERYT i bez granic stref A, B, C.
* **Tereny zamknięte:** GUGiK wycofał warstwę w 2022 r.; publicznej usługi ani zbioru nie znaleziono.
* **Strefy lotniskowe (PAŻP/ULC):** bez publicznej usługi przestrzennej.

## Decyzje

1. **Jedna sekcja `special_zones` z czterema podwarstwami** (`cpk`, `cemeteries`, `spa`, `closed_areas`), każda z własnym statusem `available | no_match | no_coverage | unavailable | unknown` (rozłączne, ADR-050),
   własnym źródłem i kodem przyczyny. Status całej sekcji to najlepszy status z trzech sprawdzalnych podwarstw (kolejność `available > unavailable > no_match > no_coverage > unknown`); `closed_areas` nie wchodzi do agregatu,
   bo nigdy nie bywa sprawdzone. Niedostępna podwarstwa jest zawsze widoczna osobno — awaria nigdy nie daje „brak ograniczenia”.
2. **CPK: źródło `cpk_wfs`, `contract_confirmed`.** Adapter pobiera cztery warstwy niezależnie (obwiednia w EPSG:2180, strony po 100 obiektów, limity bajtów i czasu). Awaria części warstw przy znalezionych obiektach daje `available` z `SPECIAL_ZONES_CPK_PARTIAL`;
   brak trafień przy choć jednej nieudanej warstwie to `unavailable`, nie `no_match`. Zmiana schematu (brak `msGeometry`, inna nazwa warstwy, `ExceptionReport`, ucięty XML, nieparzysta liczba współrzędnych) to `SPECIAL_ZONES_CPK_CONTRACT_MISMATCH`.
   Tekst opisu i podstawa prawna pochodzą ze źródła — bez własnej klasyfikacji. Promień 500 m (`SPECIAL_ZONES_CPK_RADIUS_M`).
3. **Cmentarze z lokalnego wydania BDOT10k** (bez nowego źródła w sieci): import `OT_KUSC_A` tylko dla trzech rodzajów cmentarzy dla ludzi (cmentarze zwierząt i zespoły sakralne odrzucane z powodem `not_a_cemetery`), tekst wolny (nazwa) nie jest przechowywany.
   Obiekty trafiają do istniejącej tabeli `bdot_network_features` (`class_code = 'OT_KUSC_A'`); jedyna migracja `060_bdot_cemeteries` poszerza jej `CHECK` (down_revision `058_contract_version_512`). Kompletność klasy jest zapisana per wydanie
   (`class_stats.cemeteries`): wydanie sprzed zmiany to `no_coverage` z `SPECIAL_ZONES_CEMETERIES_CLASS_NOT_IMPORTED` do uzupełnienia importem, a pusta partycja przy zapisanej liczbie obiektów to `unavailable`.
   Progi OnGeo: **50 m** („w pobliżu”) i **300 m** („obecność”) liczone od obrysu działki do poligonu cmentarza.
4. **Reguła skali (decyzja właściciela 2026-12-21, ADR-064) zastosowana także tu.** Obrys działki z EGiB jest dokładniejszy o rzędy wielkości niż mapy 1:10 000 (BDOT10k) i załączniki do aktów (skala nieznana), dlatego: relacja to `within_or_near`
   (obszar obejmuje działkę albo jest do 10 m od niej) lub `outside`; `distance_m` tylko dla `outside`, zaokrąglona do 10 m, nigdy 0 i `null` w pasie; **brak pola przecięcia i udziału w %**. Stan progu (`within`/`threshold_band`/`beyond`) uwzględnia ±10 m
   z obu stron progu, więc działka 55 m od cmentarza jest „na granicy progu 50 m”, a nie „poza”. Promień wyszukiwania cmentarzy to 300 m + pas 10 m.
5. **Uzdrowiska: tylko poziom gminy.** Migawka rejestru (`backend/app/data/spa_register.json`, budowana skryptem `build_spa_register.py` z dwóch plików XLSX Ministerstwa, SHA-256 w pliku) mapuje wpisy na kody TERYT z granic PRG.
   Wynik mówi, że **gmina figuruje w rejestrze**; położenie działki względem stref A, B, C pozostaje nieustalone (`zones_located = false`, `SPECIAL_ZONES_SPA_ZONES_NOT_LOCATED`) — bez granic nie wolno twierdzić inaczej.
   Dla działek bez kodu gminy (teren złożony, narysowany) status to `unknown`, nie `no_match`. Dwie gminy o tej samej nazwie (Lidzbark Warmiński, Ustka) są przypisane obu.
6. **Tereny zamknięte: `contract_required`** (`closed_areas_geoportal`, `production_ready: false`). Podwarstwa ma stałe `no_coverage` z `SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE` i komunikatem „nie sprawdzono”. Strefy lotniskowe, strefy ochronne cmentarzy z planów miejscowych
   i strefy ochronne ujęć wody są wyliczone w polu `not_covered` (API, karta, raport) jako poza zakresem.
7. **Informacyjny charakter.** Sekcja nie wchodzi do wniosków ani do oceny zgodności; w kompletności `special_zones_cpk/cemeteries/spa` są `checked` albo `out_of_scope` (jak `geology`), nigdy „niekompletne z powodu stref”. Każda podwarstwa jest w macierzy jakości (wersja 1.8)
   z własnym `source_id` (`cpk_wfs`, `bdot10k`, `mz_spa_register`).
8. **Redystrybucja.** `cpk_wfs`: `derived_only` na dowodzie z metadanych usługi (`Fees/AccessConstraints = NONE`) — nie jest to decyzja właściciela projektu (ta z 2026-12-21 dotyczy PIG-PIB i NID); warstwa `layers/special_zones_cpk.geojson` (obszary przycięte do okna wyszukiwania, czyli geometria pochodna) trafia do paczki audytowej przy `allowed` i `derived_only`,
   a jest pomijana (z wpisem w manifeście) przy `forbidden` i `unconfirmed`; surowe odpowiedzi usługi nie są przepisywane. `mz_spa_register`: `unconfirmed` (brak warunków ponownego wykorzystania na stronie rejestru). `bdot10k` (cmentarze): bez zmian względem klasy. Pisma: `redistribution-queries/01-gugik.md` pkt 6.
9. **Otwarte decyzje właściciela:** (a) pisemne potwierdzenie GUGiK dla CPK (licencja, skala map z załączników, czy wolno przyciętą geometrię w pakiecie) i Ministerstwa Zdrowia dla rejestru; (b) czy zdobyć granice stref uzdrowiskowych (uchwały gmin, załączniki do rozporządzeń) — bez nich pozostaje poziom gminy;
   (c) czy szukać źródła terenów zamkniętych i stref lotniskowych (PAŻP, ULC, MON) poza usługami publicznymi; (d) promienie 500 m (CPK) i 300 m (cmentarze), próg 50 m, kandydat limit 50; (e) czy włączyć cmentarze zwierząt; (f) reguła świeżości (domyślnie jak dla pozostałych źródeł informacyjnych);
   (g) wybór agregatu statusu sekcji; (h) czy uzdrowiska dla terenu złożonego mają zwracać listę gmin przecinanych (dziś `unknown`).

## Konsekwencje

* Kontrakt odpowiedzi: nowe pole `special_zones` (schemat 1.0), sufiks `+zones-v1.0`, kontekst opcjonalny 1.6, jakość 1.8, kompletność 1.6, eksporter audytu 1.13.0, etykiety `2026-12-22.2`. Jedna migracja `060_bdot_cemeteries` (rozszerzenie `CHECK`).
* Nowe ustawienia: `SPECIAL_ZONES_ENABLED`, `SPECIAL_ZONES_CPK_RADIUS_M`, `SPECIAL_ZONES_CEMETERY_RADIUS_M`, `SPECIAL_ZONES_CANDIDATE_LIMIT`, `SPECIAL_ZONES_TIMEOUT_SECONDS`, `SPECIAL_ZONES_MAX_RESPONSE_BYTES`, `SPECIAL_ZONES_STATEMENT_TIMEOUT_MS`.
* Zamrożone dane: `tests/fixtures/source_contracts/cpk_wfs/` (7 działek, cztery warstwy każda, SHA-256 w manifeście), `bdot10k_cemeteries/` (paczki 0262 i 1261 z pełną klasą), `mz_spa_register/` (dwa pliki XLSX).
* Raport: tabele 5.10–5.13 po sekcji geologii; mapa raportu i paczka audytowa dostają warstwy `special_zones_cpk` i `special_zones_cemeteries`.

## Alternatywy

* **Osobne źródło sieciowe dla cmentarzy (np. WMS/WFS GUGiK BDOT10k)** — odrzucone: lokalne wydanie jest szybsze, odtwarzalne i już przechodzi przez kontrolę pokrycia.
* **Cmentarze z OpenStreetMap** — odrzucone: poza oficjalnymi źródłami (zasady zadania).
* **Pole przecięcia i udział % dla CPK** — odrzucone na mocy reguły skali (ADR-064): fałszywa precyzja.
* **Strefy A/B/C uzdrowisk jako gmina = strefa** — odrzucone: byłoby twierdzeniem o położeniu, którego źródło nie daje.
* **Łączne „brak ograniczeń specjalnych”** — odrzucone: sekcja nie może twierdzić braku wobec niesprawdzonych podwarstw (tereny zamknięte, lotnictwo).
