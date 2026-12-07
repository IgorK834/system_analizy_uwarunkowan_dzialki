# Dostępność: POI i izochrony — dostawca i raport rozpoznania (BK-803)

Rozpoznanie 2026-11-04, **decyzja o dostawcy 2026-11-05**. Wynik: **dostawcą sieci i punktów usług jest BDOT10k (GUGiK)** — dane
rządowe, otwarte, już zaimportowane lokalnie (`bdot_roads`, `bdot_buildings`; źródło `bdot10k`, `production`). Sekcja `accessibility`
liczy izochrony 5/10/15 min i trasy do najbliższych punktów usług **osobno pieszo i samochodem**, po sieci (izochrona nie jest buforem
kołowym). Bez aktywnego wydania BDOT10k w otoczeniu punktu startu wynik to `no_coverage` (`ACCESSIBILITY_NO_NETWORK_COVERAGE`) —
nigdy „brak usług”. **Od iteracji 3 (2026-11-05) importowane są także ścieżki piesze (`OT_SKRP_L`) i przystanki (`OT_OIKM_P`)**; wydanie powiatu sprzed
tej zmiany nie ma tych klas, więc dostępność nie liczy przystanków i wprost to mówi, dopóki paczka nie zostanie zaimportowana ponownie (uzupełnienie w miejscu).

## Wybór dostawcy sieci

| Kandydat | Zbadano | Wniosek |
| --- | --- | --- |
| **BDOT10k, osie jezdni `OT_SKJZ_L`** (GUGiK) | Paczka powiatu Kraków (2026-05-27): 33 585 osi. Pomiar topologii (centrum Krakowa, 2 774 końców osi): **92,7% to wspólny węzeł z innym odcinkiem**, 0,2% leży na wnętrzu innego odcinka, 7,1% to końce ślepe. Klasy: autostrada 99, droga ekspresowa 106, główna ruchu przyśpieszonego 619, główna 691, zbiorcza 2 989, lokalna 4 013, dojazdowa 6 141, wewnętrzna 18 927; 341 odcinków ponad powierzchnią gruntu (nadjazdy), 26 pod powierzchnią. | **Wybrany.** Rządowe, bezpłatne, wersjonowane (paczka powiatu, SHA-256, `data_as_of`), spójna sieć (osie dzielone na skrzyżowaniach). Ograniczenia: brak prędkości, jednokierunkowości i zamknięć (prędkości są **modelowe**, w wyniku jako założenia). |
| OSRM, serwer demonstracyjny `router.project-osrm.org` | Zapytanie testowe zwróciło trasę. | Polityka: dostęp może zostać cofnięty, brak gwarancji — **nie jest kontraktem produkcyjnym**. |
| Valhalla FOSSGIS | `/status` HTTP 200. | Instancja demonstracyjna z limitami — nie do produkcji. |
| Samodzielnie hostowany OSRM/Valhalla na ekstrakcie OSM | Brak w repozytorium. | Legalna ścieżka (ODbL), ale nie rządowa i wymaga osobnego wdrożenia — **alternatywa na przyszłość** (`route_provider_osm`: `research`). |

Model: graf budowany na żądanie z osi jezdni aktywnych wydań w promieniu 12 km od punktu startu (końce osi na siatce 0,25 m =
węzły; geometrie nie są przecinane, więc nadjazdy nie tworzą fałszywych połączeń). Pieszo: wszystkie klasy poza autostradą i drogą
ekspresową (4,8 km/h); samochód: 80 / 50 / 40 / 35 / 30 / 20 / 15 km/h wg klasy (założenie projektowe, nie atrybut źródła).
Wersja sieci w wyniku = `bdot10k-<TERYT>:<SHA-256:12>`, wersja profilu `profiles/1.1-bdot10k`, wersja silnika `graph-dijkstra/1.0`.
Izochrona sięgająca brzegu pobranej sieci (promień − 400 m) jest oznaczana jako zaniżona (`truncated_minutes`), a sieć obcięta
granicą zaimportowanych powiatów — ostrzeżeniem.

## Punkty usług (POI)

| Kategoria | Źródło | Status |
| --- | --- | --- |
| Szkoły i przedszkola (`school`) | BDOT10k, `OT_BUBD_A.funkcjaSzczegolowa`: przedszkole (223 w Krakowie), szkoła podstawowa (169), ponadpodstawowa (112), wyższa (285) | **liczone** — lokalizacja i podtyp; BDOT10k nie niesie nazw placówek |
| Opieka zdrowotna (`health`) | BDOT10k: szpital (144), placówka ochrony zdrowia (165), apteka | **liczone** |
| Handel i usługi (`shop`) | BDOT10k: dom towarowy lub handlowy (84), obiekt handlowo-usługowy (2 827) | **liczone** |
| **Przystanki (`stop`)** | BDOT10k `OT_OIKM_P` (Kraków: *przystanek autobusowy lub tramwajowy* 1 728, *stacja lub przystanek kolejowy* 26; importowane do `bdot_network_features`, migracja 046) | **liczone** dla wydań z zaimportowaną klasą — odległość w linii prostej, czas i długość trasy do trzech najbliższych; **bez nazwy** (tekst wolny nie jest czytany); wydanie bez klasy: `ACCESSIBILITY_STOPS_NOT_IMPORTED` |
| Szkoły z RSPO | `rspo.gov.pl` to aplikacja Angular z własnym API (`/api/Dictionary/...`); udokumentowane API `api-rspo.men.gov.pl` nie rozwiązuje się z tego środowiska (lokalny resolver i WebFetch: `ENOTFOUND`), więc **nie zweryfikowano** go ani nie stwierdzono jego braku; zbiór na dane.gov.pl (id 839, CC BY 4.0) to coroczny plik XLSX bez potwierdzonych współrzędnych | `poi_education_rspo`: `research` — brak potwierdzonego kanału z współrzędnymi |
| GTFS / NAP | dane.gov.pl, zbiór „Krajowy Punkt Dostępowy (KPD)” (id 1739, CC0) to wykaz usług informacji o podróżach multimodalnych (CSV kwartalnie), **nie zbiór przystanków**; GTFS publikują poszczególni organizatorzy | `poi_public_transport`: `research` |

**Korekta wcześniejszego raportu (2026-11-04):** stwierdzenie, że domena RSPO „nie rozwiązuje się w DNS”, dotyczy tylko tego środowiska
(publiczny resolver zwrócił adres, ale narzędzia nie mogły go użyć) — nie jest dowodem braku API. Do czasu weryfikacji z innej sieci
RSPO pozostaje nieużywany.

**Sieć piesza (iteracja 3).** `OT_SKRP_L` (Kraków: 21 893 odcinków — *aleja lub pasaż* 21 251, *ścieżka* 556, *droga dla rowerów* 86) jest częścią grafu pieszego
(4,8 km/h; samochód ich nie widzi). Pomiar łączności (centrum Krakowa, 1 802 końców ścieżek): 76% spotyka koniec innej ścieżki, tylko 2% koniec drogi, a **13% leży na
wnętrzu drogi (T-skrzyżowanie bez węzła)** — dlatego koniec ścieżki w odległości ≤ 0,5 m od wnętrza odcinka „w poziomie” dzieli ten odcinek w tym punkcie (odcinki ponad lub pod
powierzchnią nie są dzielone). Efekt na żywo (Kraków, centrum): izochrona piesza 5/10/15 min 0,147 / 0,777 / 1,795 km² (ten sam punkt bez ścieżek: 0,139 / 0,682 / 1,607 km²; dojazd samochodem bez zmian: ścieżek nie używa); trzy najbliższe przystanki
w 327–449 m trasy (4,1–5,6 min).

## Port, silnik i założenia

- Port `RouteProvider` (`application/ports.py`): `snap`, `route`, `isochrones`, wersje silnika/sieci/profilu. Brak połączenia = `reachable=false`
  i brak czasu (nigdy 0).
- Silnik `GraphRouteProvider`: Dijkstra po jawnym grafie; snapping do najbliższego węzła sieci dostępnej dla trybu (maks. 150 m) z zapisem
  odległości; izochrony 5/10/15 min jako obszar osiągalnych odcinków (bufor 25 m); cache wiązany z wersją sieci, profilem i wejściem; budżet
  zapytań na analizę. Zweryfikowany na grafie kontrolnym (rzeka z jednym mostem: A i C w linii prostej 200 m, po sieci 2200 m; odłączona
  wyspa → brak trasy; zamknięty odcinek pomijany; izochrona 15 min < 10% koła) oraz na rzeczywistej sieci Krakowa (zagnieżdżone izochrony,
  samochód dalej niż pieszo, izochrona poniżej koła o promieniu marszu).
- Adapter `accessibility_bdot.py`: `load_bdot_accessibility` (bramka katalogu `ensure_source_runnable("bdot10k")`, graf, POI) — czyta tylko
  lokalne tabele aktywnych wydań, niczego nie pobiera. Awaria bazy to `unavailable` (`ACCESSIBILITY_PROVIDER_ERROR`), nie „brak usług”.
- Snapshot (`analyses.optional_contexts.accessibility`, schemat 1.1) odtwarza wynik z wersjami i geometrią (EPSG:4326) bez ponownego routingu.

## Co jeszcze poprawi wynik

1. ~~Import `OT_OIKM_P` i `OT_SKRP_L`~~ — zrobione (iteracja 3). Wydania zaimportowane wcześniej uzupełnia ponowny import tej samej paczki
   (`python -m app.modules.imports bdot10k --powiat <TERYT>`), a harmonogram robi to dla 380 powiatów co 30 dni (`scheduler seed --source bdot10k`).
2. Potwierdzenie RSPO z sieci, w której host się rozwiązuje (nazwy placówek i współrzędne).
3. Opcjonalnie samodzielnie hostowany silnik na ekstrakcie OSM (jednokierunkowość, prędkości, zakazy skrętu).
