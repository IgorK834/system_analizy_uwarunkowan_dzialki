# ADR-071 — KIUT/GESUT: kontrakt wektorowy niepotwierdzony (jawne wyłączenie) i najbliższa podstacja z BDOT10k (Task 23.7, #313)

Status: przyjęta technicznie 2026-12-22; wartości oznaczone „Proponowany” czekają na właściciela produktu.
Powiązane: [ADR-044](ADR-044-linie-energetyczne-bdot10k.md) (linie energetyczne, sekcja `power_lines`), [ADR-025](ADR-025-bdot10k-droga-i-zabudowa-sasiednia.md)
(wydania powiatowe BDOT10k, statusy rozłączne), [ADR-064](ADR-064-osuwiska-i-ruchy-masowe-sopo10k.md) (pasmo ±10 m dla danych topograficznych),
[ADR-069](ADR-069-strefy-ochronne-i-ograniczenia-specjalne.md) (klasy sieci BDOT10k w `bdot_network_features`).

## Problem

#313 miał dwie części: linie energetyczne w 200 m (zrobione w #391/ADR-044) oraz rozstrzygnięcie, czy istnieje publiczny kontrakt WEKTOROWY KIUT/GESUT
do liczenia odległości do sieci uzbrojenia. Dodatkowo OnGeo podaje „najbliższą podstację”, a w wyniku `power_lines` jej nie było.

## Decyzje

1. **KIUT/GESUT w postaci wektorowej jest jawnie wyłączony z obliczeń** (spike SW1, 2026-12-22). Źródło `kiut_gesut` zostaje `contract_required`,
   `contract_confirmed: false`; adapter `app/services/kiut.py` nadal nie wysyła żądań (guard katalogu). Wpis katalogu ma uzasadnienie i `last_manual_verification`.
2. **Podgląd WMS (`kiut_wms`) pozostaje podglądem „nie służy do obliczania odległości”** — to zdanie jest w notach `kiut_coverage.py`, w UI i w PDF; test
   `test_wms_preview_stays_labelled_as_unusable_for_distances` je pilnuje. Nie liczymy odległości z rastra ani z tekstu `GetFeatureInfo`.
3. **Najbliższa podstacja** jest częścią sekcji `power_lines` (`nearest_substation`, schemat `power_lines` **1.1**, pakiet kontekstów **1.7**) i pochodzi z
   BDOT10k: obiekty `OT_KUPG_A` (poligony) i `OT_KUPG_P` (punkty) o `rodzaj` = *podstacja elektroenergetyczna* (kompleks przemysłowo-gospodarczy).
   Własny, rozłączny status `available|no_match|no_coverage|unavailable|unknown`; błąd źródła nigdy nie jest „brakiem podstacji”, `null` ≠ 0.
4. **Precyzja topograficzna, nie ewidencyjna:** odległość od poligonu działki do geometrii podstacji (EPSG:2180) jest zaokrąglana do **10 m** i podawana
   z tolerancją **±10 m**; kontrakt nie ma pól powierzchni ani udziałów (jak SOPO10k, ADR-064 i decyzja właściciela z 2026-12-21).
5. **Sekcja pozostaje informacyjna** (poza macierzą jakości i kompletnością, ADR-044 pkt 6). AC #313 (pkt 3) mówi o wpisie w macierzy jakości, ale pozostawienie
   `power_lines` poza macierzą zatwierdził właściciel produktu 2026-12-20, a podstacja jest polem tej samej sekcji z tego samego źródła `bdot10k` — nie nowym źródłem.
   Rozbieżność z literą AC jest świadoma i czeka na potwierdzenie właściciela (jeśli AC ma wygrać: wpis `power_lines` z `source_id=bdot10k` w `section_quality`).

## Dowód spike'u KIUT (zamrożony w `backend/tests/fixtures/source_contracts/kiut_vector_spike/`, SHA-256 w `manifest.json`)

Wyłącznie publiczne, oficjalne punkty GUGiK (`integracja.gugik.gov.pl`), pojedyncze zapytania tylko do odczytu, bez omijania zabezpieczeń:

* `SERVICE=WFS&REQUEST=GetCapabilities` zwraca **`WMS_Capabilities`** (brak `WFS_Capabilities`); `DescribeFeatureType` zwraca stronę HTML. Usługa jest usługą
  zbiorczą „prezentacji danych” składaną z usług **WMS** jednostek powiatowych, które zdecydowały się do niej dołączyć (abstrakt usługi); `Fees` = brak opłat,
  `AccessConstraints` = NONE, ale to dotyczy podglądu, nie praw do danych GESUT.
* Warstwy sieci (`przewod_elektroenergetyczny`, `przewod_wodociagowy`, …) są kaskadowane i widoczne tylko w skali do **1:1000**; `GetFeatureInfo` ma formaty
  tylko `text/xml` i `text/html` (brak GML).
* Trzy gminy korpusu, `GetFeatureInfo` w skali ok. 1:1000: **Góra Kalwaria (pow. piaseczyński)** — „usługa źródłowa nie zwróciła wyników…”; **Wołów (0262)** — to samo
  zdanie; **Kraków (1261)** — dla `gesut` wyjątek `LayerNotDefined`, dla sieci „brak wyników”. W żadnej odpowiedzi nie ma geometrii ani atrybutów sieci. `GetMap`
  jest przekierowywany (HTTP 302) na węzły `integracja01/02.gugik.gov.pl`, a dla powiatu 1418 raster pochodził z hosta wykonawcy powiatowego (WMS, PNG).
* Powiatowe usługi składowe nie są wyliczone w żadnym oficjalnym wykazie dostępnym z tej usługi, są niejednorodne (WMS), a ich adresy znamy tylko z przekierowań;
  nie używamy ich (poza zakresem „publiczne, oficjalnie udokumentowane”), tak samo jak portali komercyjnych i prywatnych (polska.e-mapa.net, osm.smartsdi.pl).
* Licencja: katalog od początku mówi o dostępie reglamentowanym i umowie z organem prowadzącym zasób; spike jej nie zmienił.

**Wniosek:** kontraktu wektorowego nie da się potwierdzić publicznie, więc zgodnie z warunkiem stopu SW1 źródło zostaje `contract_required`, a zadanie nie blokuje
etapu. Odblokowanie wymaga umowy z konkretnym starostwem (usługa WFS powiatu, typeNames, wersja, CRS) i nowego spike'u z zamrożonymi odpowiedziami.

## Podstacje w BDOT10k — co jest, a czego nie ma

W schemacie BDOT10k 2021 `podstacja elektroenergetyczna` jest rodzajem kompleksu `OT_KUPG` (w powiecie 1418: 7 poligonów i 7 punktów, osobne obiekty). Transformatory
słupowe (`OT_BUIT_P`: `transformator`, 1364 w powiecie 1418) i budynki o funkcji *stacja transformatorowa* (`OT_BUBD_A`) to inne obiekty i **nie** są podstacjami
(nie importujemy ich). BDOT10k nie podaje mocy, napięcia ani możliwości przyłączenia; pole `nazwa` (tekst wolny) nie jest czytane.

## Konsekwencje techniczne

* Migracja `061_bdot_substations` poszerza `ck_bdot_network_class` o `OT_KUPG_A`, `OT_KUPG_P`; wydanie sprzed zmiany nie ma klucza `class_stats.substations`, więc podstacja
  to `no_coverage` z `SUBSTATIONS_NOT_IMPORTED` (nie „brak podstacji”); ponowny import tej samej paczki uzupełnia wydanie w miejscu (jak cmentarze).
* Klasa jest „kompletna” tylko, gdy w paczce są obie warstwy (`A` i `P`); w przeciwnym razie `no_coverage`.
* Promień szukania podstacji `POWER_LINES_SUBSTATION_RADIUS_M` (Proponowany: 5000 m, maks. 20 000). Gdy promień wykracza poza zasięg zaimportowanego powiatu, wynik
  jest częściowy (`search_area_within_coverage=false`, ostrzeżenie, że bliższa podstacja mogła zostać pominięta); wynik to „najbliższa wśród zaimportowanych powiatów”,
  nie „najbliższa w kraju”.
* Eksport audytowy: `analysis.json` niesie nowe pole `power_lines.nearest_substation`; brak nowej warstwy GeoJSON (podstacja nie ma osobnej geometrii w wyniku),
  więc `AUDIT_EXPORTER_VERSION` bez zmiany.

## Kontrola niezależna i OnGeo (działka `141801_4.0701.23/8`, Góra Kalwaria)

Wartości liczone bez kodu aplikacji (regex po `gml:posList` z oficjalnej paczki 1418 i Shapely na geometrii działki z ULDK): w 200 m są **4 istniejące linie średniego
napięcia** (4,16 m, 91,18 m, 196,74 m, 196,74 m); najbliższa podstacja to obiekt `330474AF-BAB9-2EA6-E053-CA2BA8C08578` w odległości 1412,27 m (po zaokrągleniu **1410 m**,
±10 m), a w 5 km są 4 obiekty (dwie pary poligon+punkt). Test `test_power_lines_substations.py` porównuje z tym wynikiem import i zapytanie PostGIS.
**OnGeo nie było odpytywane** (brak publicznego, dozwolonego kanału): zgodność liczby i rodzaju linii z OnGeo (AC #313) pozostaje niezweryfikowana; wynik BDOT10k jest
migawką z 2023-12-31 (`wersja` obiektów), więc różnica względem OnGeo jest możliwa.

## Decyzje właściciela (otwarte)

Promień szukania podstacji (5 km); czy traktować punkty `OT_KUPG_P` i poligony `OT_KUPG_A` jako dwa obiekty tej samej podstacji (dziś osobne, najbliższy wygrywa);
czy pokazywać podstację na mapie i w `layers/*.geojson` (dziś nie); czy kiedykolwiek zawierać umowę ze starostwem na WFS GESUT.
