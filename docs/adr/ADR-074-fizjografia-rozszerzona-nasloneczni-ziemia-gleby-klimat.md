# ADR-074 — Fizjografia rozszerzona: nasłonecznienie sezonowe i objętość robót ziemnych z NMT, gleby (WMS GUGiK), klimat (`contract_required`)

Status: **Zaakceptowany** 2026-12-22 (issue #321, Task 23.15, AU-215), z **otwartymi decyzjami właściciela** (pkt 9).
Powiązane: [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md) (brak danych ≠ brak ograniczeń), [ADR-050](ADR-050-rozlaczne-statusy-wyniku.md) (statusy sekcji), [ADR-055](ADR-055-fakt-heurystyka-przyblizenie-techniczne.md)
(fakt / heurystyka / przybliżenie techniczne), [ADR-064](ADR-064-osuwiska-i-ruchy-masowe-sopo10k.md) (reguła skali: bez pola i % dla źródeł drobnoskalowych), [ADR-063](ADR-063-zabytki-i-ochrona-archeologiczna-z-rejestrow-nid.md)
(próbkowanie punktów działki przez WMS GetFeatureInfo), [ADR-073](ADR-073-planowane-drogi-koleje-i-swiatlowod-contract-required.md) (wzorzec `contract_required`); model nasłonecznienia BK-805 (`domain/sunlight.py`).

## Kontekst

OnGeo podaje dla działki fizjografię rozszerzoną: gleby, nasłonecznienie sezonowe, objętość ziemi do przemieszczenia i klimat. Zadanie wymaga, żeby nasłonecznienie i objętość ziemi były liczone
**deterministycznie z rastra NMT pobranego już w analizie** (BK-302, 1 m, EPSG:2180), a gleby i klimat przeszły spike SW1: wyłącznie oficjalne, publiczne, udokumentowane punkty dostępu lub zbiory do pobrania;
bez prywatnych punktów końcowych (`polska.e-mapa.net`, `osm.smartsdi.pl`), bez obchodzenia ochrony przed automatami i bez zakładania kont; podsekcja bez potwierdzonego kontraktu ma `contract_required`.
**OnGeo nie było odpytywane** — porównanie dla działki 23/8 jest z niezależnym obliczeniem, nie z OnGeo.

## Decyzje

### 1. Nasłonecznienie sezonowe z NMT (`terrain.relief.sunlight`)

* Moduł `analysis/domain/terrain_sunlight.py` (`terrain-sunlight-direct-horizon/1.0`) **rozszerza, nie powiela** model BK-805: używa funkcji geometrii Słońca z `domain/sunlight.py`
  (`declination_rad`, `sunrise_hour_angle_rad`, `sun_altitude_azimuth`, `CHARACTERISTIC_DATES`, tarcza −0,833°). BK-805 pozostaje szybkim modelem zamkniętym dla jednej średniej powierzchni
  (wiersz „nasłonecznienie” w `additional_constraints`, klasa z tego samego zakresu); ten moduł rozstrzyga nasłonecznienie piksel po pikselu (lokalny spadek i ekspozycja Horna jak w BK-302 plus zacienienie reliefem).
  Obie wartości są jawnie opisane jako różne metody (`SUNLIGHT_RELATION_NOTE` w odpowiedzi); żadna nie nadpisuje drugiej.
* Cztery daty (20 III, 21 VI, 22 IX, 21 XII), krok ≤ 6 min, do 400 pikseli próbkowanych równomiernie, horyzont reliefu w sektorach 10° do 300 m lub brzegu okna, bilinearna interpolacja wzdłuż promienia.
  Wynik: średnia, minimum i maksimum godzin bezpośredniego Słońca na dobę oraz długość dnia nad płaskim horyzontem. Dzień polarny/noc polarna: godziny `null` (nie 0).
* **Założenia i granice** (w odpowiedzi, PDF i UI): bezchmurne niebo, tylko wiązka bezpośrednia; zacienienie wyłącznie reliefem NMT w oknie rastra (obrys + bufor 2 px) — NMT nie zawiera zabudowy ani roślinności,
  więc godziny są **górną granicą** dla terenu zabudowanego i zadrzewionego; to nie dokumentacja nasłonecznienia wg WT.
* Pozycja pola w kontrakcie to `terrain.relief.sunlight` (nie `terrain.sunlight` z opisu zadania): wynik zależy od tych samych pochodnych rastra i ma ten sam status dostępności co reszta reliefu;
  `TERRAIN_RESULT_SCHEMA_VERSION` 1.1 → 1.2, `terrain-v1.2` w `RESULT_CONTRACT_VERSION`.

### 2. Objętość robót ziemnych (`terrain.relief.earthworks`)

* Moduł `analysis/domain/earthworks.py` (`earthworks-pixel-columns/1.0`): wykop i nasyp jako suma różnic wysokości rastra i powierzchni odniesienia × pole piksela (1 m²) po pikselach wewnątrz obrysu.
  Dwa scenariusze o jawnych założeniach: wyrównanie do średniej wysokości oraz najlepiej dopasowana płaszczyzna (metoda najmniejszych kwadratów na współrzędnych wyśrodkowanych; spadek i azymut płaszczyzny podane).
  Piksele bez danych są pomijane (nie zerowane), udział użytych pikseli jest w wyniku; objętość zaokrąglona do 0,1 m³ bez `-0,0`.
* Założenia: NMT to teren bez zabudowy i roślinności; bez humusu, rozluźnienia, skarp, fundamentów i odwodnienia; pole = suma pikseli, nie pole ewidencyjne; błąd wysokościowy nie jest propagowany. To rząd wielkości, nie kosztorys.

### 3. Test na rastrze syntetycznym i na realnych działkach

* `tests/test_terrain_earthworks.py` i `tests/test_terrain_sunlight.py`: rastry syntetyczne o znanym wyniku analitycznym (rampa: wykop = nasyp = 50 m³; pochyła płaszczyzna: spadek 22,36% i azymut 243,4°;
  płaska powierzchnia: długość dnia z niezależnej, zamkniętej formuły Meeusa; zbocza 30° S/N; ściana blokująca poranek).
* `tests/test_terrain_real_parcels_independent.py` (3 działki: 23/8, Zakopane, Warszawa) porównuje moduł z **niezależną implementacją NumPy** (central-difference, krok 1 min, wszystkie piksele; raster przez `gdal_translate`).
  Wartości dla **Góra Kalwaria 23/8** (`141801_4.0701.23/8`, szer. 51,989°, realny raster 1 m pobrany 2026-12-22 z WCS GUGiK, 1199 pikseli, wysokości 118,269–118,959 m, średni spadek Horna 2,66%):

| Data | Moduł (średnia, godz./dobę) | Niezależnie (NumPy) | Długość dnia |
|---|---|---|---|
| 20 III | 11,61 | 11,66 | 12,10 |
| 21 VI | 16,14 | 16,07 | 16,73 |
| 22 IX | 11,80 | 11,73 | 12,29 |
| 21 XII | 7,05 | 6,92 | 7,75 |

  Objętość: wyrównanie do średniej (118,608 m) — wykop = nasyp = 72,0 m³ (niezależnie 72,011); najlepsza płaszczyzna (spadek 1,18%, azymut 357,2°) — 21,5 m³, maks. 0,351/0,355 m. Rozbieżność godzin ≤ 0,13 h wynika z różnicy
  schematów (próbkowanie ≤ 400 pikseli i krok 6 min vs wszystkie piksele i 1 min). **OnGeo nie było odpytywane**; wartości OnGeo z opisu zadania nie są tu powtarzane ani porównywane.

### 4. Gleby (`soils`, źródło `geoportal_soil_agri_wms`) — spike SW1 2026-12-22

* Oficjalny punkt dostępu: usługa Geoportalu „MapaGlebowoRolnicza” (`mapy.geoportal.gov.pl/wss/service/pub/guest/MapaGlebowoRolnicza/MapServer/WMSServer`, wydawca GUGiK). **Anonimowo działa wyłącznie WMS 1.3.0**; ArcGIS REST i WFS
  odpowiadają HTTP 401, więc geometria konturów nie jest dostępna. Zasady: atrybuty konturu przez GetFeatureInfo w punktach działki (jak ADR-063), bez obliczeń na obrazie WMS.
* Kontrakt: `BBOX` w EPSG:2180 w kolejności (northing, easting); `QUERY_LAYERS=0,1` zwraca w jednej odpowiedzi kontur (pole `KOMPLEKS`) i znacznik zasięgu; pusta odpowiedź = punkt poza zasięgiem; `ESRI_OID` zmienia się przy każdym
  zapytaniu, więc identyfikatorem jest `LOKALNYID`. Pokrycie kraju nie jest pełne, a warstwa zasięgu jest zgrubną obwiednią.
* **Reguła małej skali (decyzja właściciela, ADR-064):** sekcja jest punktowa — **bez m², % i odległości** (dane archiwalne, w części wektoryzowane z map z lat 60.–70.; przykład 23/8: stan 01.01.1966). Kody (`KOMPLEKS`, `TYPPODTYP`, `PODLOZE1..5`)
  są przekazywane dosłownie; usługa nie ma słownika, więc **nie interpretujemy żyzności ani klasy**. Brak konturu w zasięgu to `no_match` (nie „brak gleb”), punkty poza zasięgiem to `no_coverage`, błąd usługi/zmiana kontraktu to `unavailable`
  z kodem przyczyny (także gdy część punktów nie została sprawdzona i nic nie znaleziono). Dwa kolejne błędy przerywają dalsze zapytania, ale niesprawdzone punkty są liczone jako niesprawdzone.
* Kontrakt API: `SoilsResult` 1.0 (`+soils-v1.0`), `OPTIONAL_CONTEXTS_SCHEMA_VERSION` 1.8 → 1.9, jakość 1.9 → 1.10 (sekcja `soils`), kompletność 1.7 → 1.8 (`soils` poza zakresem przy `no_coverage` i zapisie sprzed sekcji), eksporter audytu 1.14.0 → 1.15.0
  (sekcja w `analysis.json`; brak osobnej warstwy, bo usługa nie udostępnia geometrii), etykiety `2026-12-22.5`. Raport PDF: Tabela 5.16; UI: `SoilsCard`.
* Test na zamrożonych odpowiedziach (`tests/fixtures/source_contracts/soil_agri_wms/`, 4 działki korpusu + 2 punkty poza zasięgiem, skrót SHA-256) i wstrzykiwanie awarii (timeout, HTTP 5xx, nie-XML, `ServiceExceptionReport`, zmiana kontraktu, częściowa awaria).
  Wynik dla 23/8: jeden kontur (kompleks 6, typ/podtyp Bk, podłoże ps, źródło Mgr5000, stan 01.01.1966) we wszystkich 9 punktach.

### 5. Klimat (`imgw_climate_normals`) — `contract_required`

* Oficjalne normy klimatyczne 1991–2020 IMGW-PIB (`klimat.imgw.pl/pl/climate-normals/`) to tabele HTML/PDF dla stacji synoptycznych; nie znaleziono pliku maszynowego, WFS ani API. Publiczny katalog `danepubliczne.imgw.pl` nie podaje
  współrzędnych stacji, a regulamin wymaga atrybucji i umowy dla użycia komercyjnego. Przypisanie działki do stacji albo interpolacja z kilkudziesięciu stacji synoptycznych byłaby własnym, niezweryfikowanym modelem (ADR-055), nie faktem ze źródła.
* **Wynik: `contract_required`** (`contract_confirmed: false`, `production_ready: false`, `redistribution: unconfirmed`); `ensure_source_runnable` odrzuca źródło (test). **Nie dodano sekcji klimatu** do API/UI/PDF; brak sekcji znaczy „nie sprawdzono”, a gleby
  wymieniają klimat w `not_covered`. Dowody: `backend/tests/fixtures/source_contracts/climate_imgw/evidence.json`. Nie użyto prywatnych map klimatycznych ani serwisów komercyjnych.

### 6. Reguły wspólne

Statusy rozłączne, kody przyczyn, provenance (`source_id`, URL, czas pobrania, SHA-256 odpowiedzi, `data_as_of_reason`), `null ≠ 0`, błąd źródła nigdy nie jest „brakiem ograniczeń”; obliczenia w EPSG:2180;
nowe `source_id` mają etykiety w `shared/labels.pl.json`; `soils_enabled` / `SOILS_ENABLED` wyłącza sekcję jawnie (`FEATURE_DISABLED`, nie „brak”).

### 7. Redystrybucja i licencja

Usługa gleb ma `Fees = no conditions apply` i `AccessConstraints = otherRestrictions` bez treści, bez nazwanej licencji; decyzja właściciela z 2026-12-21 dotyczyła PIG-PIB i NID, więc **nie jest rozciągana** — `redistribution: unconfirmed`
(pytanie dopisane do `redistribution-queries/01-gugik.md`, pkt 7). Atrybucja „Źródło: Główny Urząd Geodezji i Kartografii, Geoportal — Mapa glebowo-rolnicza (usługa WMS)” jest w katalogu i w sekcji.

### 8. Odchylenia od opisu zadania

(a) Pola nasłonecznienia i objętości są pod `terrain.relief.*`, nie `terrain.sunlight`/`terrain.earthworks`. (b) Zasada „małej skali” dla gleb zastąpiła podanie powierzchni/udziału konturu (i tak niedostępnych bez geometrii).
(c) Klimat nie ma sekcji — `contract_required`. (d) Limit długości `RESULT_CONTRACT_VERSION` w teście kompletności wynosi 512 znaków (kolumna `analyses.result_contract_version` ma `String(512)` od migracji 058; test mówił 256, a nowa wersja ma 261 znaków).

### 9. Decyzje właściciela (otwarte)

(a) Czy powiększyć bufor pobieranego okna NMT (dziś obrys + 2 px), aby uwzględnić cień wzniesień sąsiadujących z działką — kosztem rozmiaru żądania WCS i czasu analizy. (b) Czy do nasłonecznienia dodać NMPT/zabudowę (BDOT10k budynki)
jako osobny scenariusz „z zabudową sąsiednią”. (c) Czy pokazywać gleby w UI/PDF przy `no_coverage`/`no_match` (dziś tak, z jawnym komunikatem). (d) Redystrybucja usługi gleb (pismo do GUGiK) i rozciągnięcie decyzji niekomercyjnej.
(e) Słownik kodów kompleksu i typu gleby — zapytanie do GUGiK; do czasu odpowiedzi kody są pokazywane bez opisu. (f) Klimat: zapytanie do IMGW-PIB o plik norm ze współrzędnymi stacji i warunki użycia w produkcie (umowa), albo rezygnacja.
(g) Dokładne granice pokrycia mapy glebowo-rolniczej (ogłoszenia usługi wymieniają tylko wybrane województwa).

## Konsekwencje

Nasłonecznienie sezonowe i objętość ziemi są dostępne z istniejącego rastra bez dodatkowych zapytań (czas dodatkowy ≈ 0,4 s na działkę 23/8). Gleby dodają do 9 lekkich zapytań WMS na działkę (równolegle z pozostałymi sekcjami sieciowymi) i zachowują
rozłączne statusy; brak konturu nie jest komunikowany jako brak gleb. Klimat pozostaje nieobsłużony do czasu maszynowego źródła. Test niezależnego porównania wymaga GDAL (`requires_gdal`) i jest pomijany tam, gdzie go nie ma.
