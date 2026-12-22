# Operacje: E2E w przeglądarce i regresja wizualna (BK-701, AU-310)

Playwright steruje prawdziwym frontendem (build produkcyjny Next.js), który rozmawia z prawdziwym backendem na PostGIS. Wszystkie usługi zewnętrzne
(ULDK, UUG, KIMPZP, Rejestr Urbanistyczny, ISOK, GDOŚ, NMT REST/WCS, KIUT, WMS podglądu, dokumenty uchwał oraz źródła kontekstów P2: RCN, GZWP, hałas, atlas geologiczny, GIOŚ) odpowiadają zamrożonymi odpowiedziami,
a kafle mapy podstawowej są lokalne. Stos nie ma dostępu do internetu.

```bash
cd frontend && npm run e2e                      # wszystkie scenariusze (to samo: scripts/e2e.sh z katalogu głównego)
E2E_ARGS='-g adres' scripts/e2e.sh              # wybrane scenariusze
E2E_ARGS='--repeat-each=3' scripts/e2e.sh       # sprawdzenie powtarzalności
E2E_ARGS=--update-snapshots scripts/e2e.sh      # odnowienie wzorców zrzutów (npm run e2e:update)
docker compose -p dzialki-e2e --env-file /dev/null -f docker-compose.e2e.yml up -d --build --wait frontend   # sam stos
docker compose -p dzialki-e2e --env-file /dev/null -f docker-compose.e2e.yml run --rm e2e                    # sam runner
```

Wymaga tylko Dockera (obraz Playwright jest przypięty skrótem). Skrypt nie czyta `.env`, a sprząta **wyłącznie własny projekt Compose**
(`dzialki-e2e`, nadpisywalny przez `E2E_PROJECT`): `down -v` na starcie, po przebiegu i przy przerwaniu. Stos deweloperski i jego wolumeny
(w tym dane POG) pozostają nietknięte. Ślady, zrzuty, raport HTML i JUnit oraz `stack.log` trafiają do `frontend/e2e-artifacts/` (poza gitem).

## Architektura

* `docker-compose.e2e.yml` — samodzielny plik (nazwa `dzialki-e2e`): `db` (PostGIS na tmpfs), `backend`, `frontend`, `e2e`. Sieć `e2e` ma
  `internal: true`, więc żaden kontener nie wychodzi do internetu. Frontend jest budowany z `NEXT_PUBLIC_API_BASE_URL=http://backend:8000`.
* `backend/tests/e2e_server.py` — uruchamia niezmienioną aplikację `app.main:app` (port 8000) oraz API sterujące (port 9000, tylko w sieci E2E).
  Proces podmienia warstwę HTTP (`respx`), a źródła odpowiadają zamrożonymi odpowiedziami z `backend/tests/fixtures` — tymi samymi, na których stoi macierz
  failure injection (`failure_matrix.py`, BK-604). API sterujące: reset bazy i pamięci podręcznych, wstrzyknięcie awarii źródła (`/__e2e/faults`),
  lista naruszeń, próba żądania spoza zbioru, tekst PDF i odczyt wiersza analizy wprost z bazy (niezależnie od API).
* `frontend/e2e/` — scenariusze, `support/` (fixtures, klient API sterującego, czytnik ZIP, pomiar zasłonięć), `__screenshots__/` (wzorce).

## Blokada egressu (dwie warstwy i dowód)

1. **Przeglądarka** — automatyczny fixture `egress` przechwytuje każde żądanie: przepuszcza tylko frontend i API stosu, kafle `tile.openstreetmap.org` (stos E2E działa w trybie `NEXT_PUBLIC_BASEMAP_MODE=direct`, notatka dev wyłączona; produkcyjny tryb `proxy` jest sprawdzany testami konfiguracji i backendu, #343)
   zastępuje lokalnym PNG 1×1, a resztę blokuje i zapisuje. Po każdym teście sprawdza brak nieoczekiwanych blokad
   (oczekiwane deklaruje się jawnie przez `expectBlocked`).
2. **Backend** — każde żądanie `httpx` spoza zamrożonego katalogu (host, ścieżka albo parametry, np. niezamrożony identyfikator działki) dostaje HTTP 599, trafia
   na listę naruszeń, a test kończy się porażką (`expectBackendViolations` dla oczekiwanych). Dodatkowo sieć Compose jest `internal`.

Dowód: `egress-guard.spec.ts` — żądanie z przeglądarki do obcego adresu jest zablokowane i zapisane, a próba z backendu (`/__e2e/probe`) dostaje 599 i
pojawia się w `/__e2e/violations`.

## Katalog zamrożonych danych

| Działka (stała w `e2e_server.py`) | Źródło odpowiedzi | Scenariusze |
|---|---|---|
| `126105_9.0001.580/4` Kraków, Stare Miasto | realne ULDK, KIMPZP (HTML z aktem rastrowym), NMT REST, RU, ISOK, GDOŚ | po identyfikatorze, po adresie, klik na mapie, PDF/ZIP, częściowy wynik |
| `146510_8.0502.1/3` Warszawa, Śródmieście | realna geometria ULDK; strefy `1MN` (ok. 40%) i `2U` (ok. 60%) z lokalnego wydania MPZP zasianego przy starcie | wielostrefowość |
| `141801_4.0701.23/8` Góra Kalwaria | realne KIMPZP z wieloma aktami | listy aktów |
| `141801_4.0701.23/7` | **jedyna odpowiedź zbudowana ręcznie**: KIMPZP JSON `{"features":[],"vector_available":false}` (kontrakt jak w `tests/test_mpzp.py`) | ręczny symbol strefy |
| `141801_4.0701.9999/9` | realna odpowiedź ULDK „brak wyników” | 404 |
| `246101_1.0056.503/1` | ULDK HTTP 503 (jak w macierzy awarii) | 5xx z `request_id` |

Konteksty P2 (#388, D-18) mają osobny katalog zamrożonych danych (niżej). Dopasowanie działki do żądania KIMPZP/NMT wynika z jej obrysu (`region`), więc klik na mapie i wybór adresu trafiają w tę samą zamrożoną działkę.
Wyszukiwanie gmina → obręb → numer i położenie (#330, ADR-060): `e2e_server.py` zasiewa rejestr `prg_admin_units` z realnych odpowiedzi PRG WFS (`backend/tests/fixtures/prg_units/`) i odpowiada zamrożonymi realnymi odpowiedziami ULDK (`backend/tests/fixtures/uldk_units/`); specy `frontend/e2e/unit-search.spec.ts` i `locate-parcel.spec.ts`. Geolokalizacja wymaga bezpiecznego kontekstu, a stos E2E działa pod `http://frontend:3000` (Chromium 159 odrzuca żądanie położenia także z flagą `--unsafely-treat-insecure-origin-as-secure`), więc `locate-parcel.spec.ts` podstawia `navigator.geolocation` skryptem startowym — okna zgody przeglądarki E2E nie sprawdza. Kolejka przeglądu MPZP (#377): seed `POST /__e2e/mpzp-review/seed`, klucz `ADMIN_API_KEYS` tylko w stosie E2E.

Geologia (#320): `e2e_server.py` odpowiada na żądania PIG-PIB (trasa `pig_geology`: `geoinz/pmgip300k`, `hydrogeologia/cbdh_otwory`, `cbdg_otwory`) rzeczywistymi zamrożonymi odpowiedziami `backend/tests/fixtures/source_contracts/pig_geology/gora_kalwaria_23_8/` dla działki Góra Kalwaria 23/8, a dla pozostałych działek syntetyczną odpowiedzią „brak wydzieleń i obiektów” (`failure_matrix.healthy_pig_geology`, status `no_coverage`); awarię wstrzykuje `POST /__e2e/faults` (`source=pig_geology`, `http_5xx`); spec `frontend/e2e/geology.spec.ts`, pozycja legendy w `result-layers.spec.ts`.

Gleby (#321): trasa `soils_wms` (`mapy.geoportal.gov.pl/.../MapaGlebowoRolnicza/MapServer/WMSServer`) zwraca dla działki Góra Kalwaria 23/8 rzeczywistą zamrożoną odpowiedź GetFeatureInfo (`backend/tests/fixtures/source_contracts/soil_agri_wms/gora_kalwaria_23_8/point_0.xml`), a dla pozostałych działek syntetyczne „punkt poza zasięgiem opracowania” (`failure_matrix.healthy_soils_wms`, status `no_coverage`); awarię wstrzykuje `POST /__e2e/faults` (`source=soils_wms`, `http_5xx`); spec `frontend/e2e/soils.spec.ts`. Nasłonecznienie sezonowe i objętość ziemi (#321) liczą się z rastra NMT serwowanego przez trasę `nmt_wcs`.

Strefy ochronne (#322): trasa `cpk_wfs` (`mapy.geoportal.gov.pl/wss/ext/CPK/CentralnyPortKomunikacyjny`) zwraca poprawną pustą kolekcję WFS 2.0 (`failure_matrix.healthy_cpk_wfs`, status `no_match`), a dla Góry Kalwarii 23/8 jedną warstwę `Zakazy_inwestycyjne_sz` z OPISEM z prawdziwej odpowiedzi usługi i SYNTETYCZNĄ geometrią (prostokąt 60–260 m na wschód od obrysu — w danych usługi ta działka nie ma obszarów CPK; prawdziwe geometrie sprawdza `test_special_zones_cpk_contract.py`). Cmentarze: w stosie E2E nie ma aktywnego wydania BDOT10k, więc podwarstwa to `no_coverage` („nie sprawdzono”); uzdrowiska: gmina spoza rejestru (`no_match`). Awarię wstrzykuje `POST /__e2e/faults` (`source=cpk_wfs`, `http_5xx`); spec `frontend/e2e/special-zones.spec.ts`.

Osuwiska (#315): `e2e_server.py` odpowiada na żądania SOPO10k (host `cbdgmapa.pgi.gov.pl`, ścieżka `/sopo_obszary/`) rzeczywistymi zamrożonymi odpowiedziami `backend/tests/fixtures/source_contracts/sopo/gora_kalwaria_23_8/` dla działki Góra Kalwaria 23/8 (osiem stref 33–71 m), a dla pozostałych działek syntetyczną odpowiedzią „gmina poza wykazem opracowań” (`failure_matrix.healthy_sopo`, status `no_coverage`); spec `frontend/e2e/landslides.spec.ts`, nowa pozycja legendy w `result-layers.spec.ts`.
Adresy pochodzą z fixtures UUG (AU-113). Dokumenty uchwał to PDF zbudowane z realnych stron (`mpzp_live`).

## Konteksty P2 (#388)

**Źródła sieciowe** (`backend/tests/e2e_p2.py`, fixtures `backend/tests/fixtures/e2e_p2/krakow_126105_9.0001.580_4/`): rzeczywiste odpowiedzi usług dla działki
`126105_9.0001.580/4` zapisane skryptem `backend/scripts/capture_e2e_p2_fixtures.py` (kilkadziesiąt żądań tylko do odczytu, uruchamiany ręcznie z internetem;
`manifest.json` ma czas pobrania, adres, status, Content-Type, rozmiar i SHA-256 odpowiedzi surowej). Pobranie: 2026-12-17.

| Trasa (`/__e2e/faults`, `/__e2e/calls`) | Usługa | Wynik dla działki |
|---|---|---|
| `rcn` | RCN, WFS GUGiK (liczba wierszy powiatu + `GetFeature` z filtrem) | 29 wierszy, 7 obserwacji wolnego rynku, 1 z ceną → statystyki ukryte (`MARKET_SAMPLE_TOO_SMALL`) |
| `gzwp` | GZWP, WFS PGI (3 warstwy) | puste kolekcje → „brak przecięcia” |
| `noise` | mapy akustyczne 2017, WFS Ekoportal (do 14 warstw; Lden, potem Lnight) | patrz „Hałas” poniżej |
| `geology` | atlas geologiczno-inżynierski PIG-PIB (REST, 7 warstw) | dane odczytane |
| `air` | GIOŚ (lista stacji + `getIndex` 3 stacji) | dane odczytane |

* **Dopasowanie bez obwiedni:** klucz odpowiedzi to warstwa (`typeNames`, numer warstwy atlasu, ścieżka GIOŚ), a działkę wskazuje środek obszaru zapytania (`region` z `e2e_server.CASES`).
* **Działki bez zestawu P2** (Warszawa, Góra Kalwaria): źródło sieciowe P2 odpowiada HTTP 503, więc sekcja ma status „usługa niedostępna” (nigdy „brak przecięcia”/„brak transakcji”); żądanie nie jest naruszeniem. Powód: zamrożenie realnych odpowiedzi dla każdej działki
  (zwłaszcza hałasu aglomeracji warszawskiej) nie było zakresem #388.
* **Czas:** `reference_date` rynku jest zamrożona na dzień pobrania (`optional_contexts.datetime` w procesie E2E), żeby okno 24 miesięcy nie przesuwało się z kalendarzem.
* **Awarie P2:** `POST /__e2e/faults` z `source` ∈ {`rcn`,`gzwp`,`noise`,`geology`,`air`} i `scenario=http_5xx` (HTTP 503 usługi); `reset` czyści też pamięć podręczną warstw hałasu.
* **Hałas:** usługa Ekoportalu bywa przeciążona (warstwy dróg zwracały HTTP 400 `ExceptionReport` po ok. minucie; warstwa nocna głównych dróg ma w tym obszarze ok. 270 MB, ponad limit adaptera 8 MB — pominięta w zestawie, bo adapter jej nie zażąda
  przy braku trafienia Lden). Zamrożony zestaw to wynik jednego, kompletnego przebiegu w dniu pobrania.

**Dane lokalne** (zasiane przy starcie serwera E2E, `seed_bdot_krakow`, `seed_permits`):

* **BDOT10k powiat Kraków (1261)** — paczka `tests/fixtures/source_contracts/bdot10k_base/1261` (te same drogi i budynki co wycinek `tests/fixtures/bdot10k/1261` plus cała klasa linii energetycznych, #391), importowany produkcyjnym `run_bdot10k_import`. Zasila drogę, zabudowę sąsiednią (budynki na mapie), dostępność (sieć dróg i punkty usług);
  pokrycie terenu/lasy nie ma danych w tej paczce (`forests` = brak pokrycia). Zmienia to cztery wzorce zrzutów odnowione w #388 (`result-krakow-desktop`, `result-krakow-mobile`, `result-partial-desktop`, `basemap-orto-desktop`): nagłówek „6 z 11 sekcji sprawdzono” (było 4; 5 vs 3 w wyniku częściowym — droga i zabudowa sąsiednia mają dane) i budynki sąsiednie narysowane na mapie. Pozostałe wzorce bez zmian.
* **GUNB** — realne próbki plików zbiorczych (Małopolska decyzje, zgłoszenia 2016–2021 i 2022+) importowane produkcyjnym `import_partition`. **Jedyna modyfikacja:** numer działki jednej realnej decyzji
  (`0001/265/1`, decyzja 570/2016) zastąpiono numerem działki E2E (`0001/580/4`), bo próbka nie ma decyzji dla zamrożonej działki; dokument jest więc realny w treści, ale przypisany działce E2E. Pozostałe wiersze dotyczą innych działek.
  Dla Warszawy (województwo mazowieckie bez pliku decyzji) wynik to „nie dotyczy”/brak pokrycia.

**Scenariusze** (`frontend/e2e/p2-contexts.spec.ts`): wszystkie sekcje P2 dostępne; jedno źródło P2 niedostępne (RCN, potem GZWP — sekcja „usługa niedostępna”, reszta wyniku bez zmian); działka bez zestawu P2; trzy zrzuty
(`result-p2-krakow-desktop`, `result-p2-permits-desktop`, `result-p2-additional-desktop`).

## Zakres i ograniczenia (stan faktyczny)

* Konteksty P2 są **włączone** (`MARKET_CONTEXT_ENABLED`, `ADDITIONAL_CONSTRAINTS_ENABLED`, `PERMITS_CONTEXT_ENABLED`, `ACCESSIBILITY_CONTEXT_ENABLED` w `docker-compose.e2e.yml`; #388, D-18) — patrz „Konteksty P2”. Ręczny wybór strefy MPZP nie jest częścią tego zakresu (D-18).
* Podgląd WMS planów zwraca przezroczysty kafel — mapa podstawowa i podkłady nie są sprawdzane pikselowo.
* Panel wyniku (AU-301): karta „Podsumowanie” jest domyślnie rozwinięta, a Geometria, Kompletność i świeżość danych, Źródła i Ostrzeżenia są zwinięte (przyciski `aria-expanded`). Scenariusze czytające te sekcje rozwijają je helperem `openSection` (`e2e/support/fixtures.ts`); `result-summary.spec.ts` sprawdza układ domyślny i obsługę klawiaturą. Wzorce `result-krakow-desktop/mobile`, `result-multi-zone-desktop`, `result-partial-desktop`, `manual-zone-desktop` i `basemap-orto-desktop` odnowiono (zmienił się układ panelu wyniku).
* Podkład ortofotomapy (AU-305): backend dostaje zamrożone realne kafle JPEG GetTile (trasa `orto_tile`: z14 i z19 z Krakowa dla pozostałych zoomów); przeglądarka pobiera je przez proxy backendu, a kafle OSM nadal podstawia Playwright. Scenariusz `basemap.spec.ts` sprawdza przełączenie bez przeładowania, atrybucję, brak żądań do Geoportalu, ten sam kadr, zapamiętany wybór i uszkodzony zapis w localStorage; wzorzec `basemap-orto-desktop.png`.
* Tryb ręcznego symbolu (`manual_zone_required`, `/analyze/resume`) **nie jest osiągalny z żadnego zapisanego HTML-a KIMPZP**: realne odpowiedzi z aktem rastrowym dają
  status „dostępny” (z dokumentem), a dokument bez symbolu — `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL`. Scenariusz używa więc kontraktu JSON z testów jednostkowych
  (patrz tabela). Do rozstrzygnięcia przez właściciela: czy to zamierzone zachowanie produkcyjne.
* Warszawa jest wielostrefowa tylko dzięki lokalnemu wydaniu MPZP zasianemu przy starcie serwera (realny obrys działki, udziały zadane); żadne realne źródło nie
  zwraca wielu stref dla zamrożonej działki.

## Regresja wizualna

Zrzuty w `frontend/e2e/__screenshots__/` (21 wzorców, w tym `basemap-orto-desktop.png` i `basemap-orto-unavailable-desktop.png`, trzy zrzuty sekcji P2 `result-p2-*-desktop.png` oraz sześć zrzutów układu mobilnego/tabletowego z `mobile-sheet.spec.ts` (#333: `search-open-mobile`, `result-sheet-collapsed-mobile`, `result-sheet-full-mobile`, `layers-sheet-mobile`, `initial-tablet`, `result-krakow-tablet`); pozostałe 10: desktop 1280×800 — stan początkowy, podpowiedzi, wynik, wielostrefowość, wynik częściowy, 404, formularz ręczny;
mobile 375×812 — stan początkowy, podpowiedzi, wynik). Próg: `maxDiffPixelRatio` 0,002 i `threshold` 0,2 na piksel (`playwright.config.ts`). Deterministyczność:
obraz Playwright z przypiętą wersją i zestawem czcionek, Chromium z programowym WebGL (SwiftShader), czas zamrożony na 2026-12-08 10:00 (strefa Europe/Warsaw, język pl-PL),
`reducedMotion`, wstrzyknięty CSS wyłączający animacje i przejścia, kafle podstawowe lokalne. Wzorce odnawia się wyłącznie w tym samym obrazie
(`E2E_ARGS=--update-snapshots`); zrzuty z innego systemu lub czcionek nie będą zgodne.

## Scenariusze (44 testy)

Po identyfikatorze; po adresie (lista podpowiedzi widoczna i niezasłonięta wg `document.elementFromPoint`); klik na mapie; 404 oraz 5xx z kodem zgłoszenia równym `X-Request-ID`;
ręczny symbol strefy; wielostrefowość; wynik częściowy (ISOK niedostępny — sekcja powodziowa to „brak danych”, nie „brak ograniczenia”); pobranie PDF i pakietu audytowego
(SHA-256 z nagłówka, manifestu ZIP i obliczony; treść PDF zgodna z panelem i bazą); mobile 375×812 (test z AU-305 + 7 scenariuszy arkuszy dolnych) i tablet 768×1024 (2 scenariusze, #333); dwa testy blokady egressu; dwa testy zasłonięć kontrolek; determinizm; podkład ortofotomapy (2 testy); 10 testów wizualnych; konteksty P2 (3 scenariusze + 3 zrzuty, #388).

## Znane uwagi

* Test zasłonięć znalazł błąd produkcyjny: na pulpicie 1280×800 przycisk „Dodaj do terenu” w panelu wyszukiwania był przykryty przez panel POG. Poprawiono
  `max-height` kontrolek mapy (`frontend/app/globals.css`).
* ~~Na mobile stos wyniku nachodził na panel POG~~ — rozwiązane w #333 (D-20): poniżej 768 px wynik i panel POG leżą w osobnych arkuszach dolnych, a `mobile-sheet.spec.ts` pilnuje braku nakładania, proporcji mapy (>= 50% wysokości), celów dotykowych >= 44 px i klawiatury. Panel wyszukiwania na mobile jest schowany za paskiem „Znajdź działkę” — helper `openSearch` (`e2e/support/fixtures.ts`) otwiera go, a `analyzeParcelId` wywołuje go sam.
* Dla Krakowa NMT zwraca `NMT_RELIEF_WARNING` (siatka WCS nie zgadza się z zamrożonym REST) — to znane zachowanie zamrożonych danych, nie błąd.

**Zabytki NID (#314):** trasa sieciowa `nid` (`backend/tests/e2e_heritage.py`, fixtures `backend/tests/fixtures/source_contracts/nid_heritage/`): warstwy WFS Pomników Historii i UNESCO (przycięte do obiektów wokół działek korpusu) oraz odpowiedzi WMS `GetFeatureInfo` dopasowywane po dokładnym BBOX okna punktu próbkowania dla czterech działek korpusu (w tym Krakowa i Warszawy E2E). Okno spoza zbioru dostaje HTTP 503, więc sekcja ma status „niedostępne” (nigdy „brak zabytków”). Awarię `nid` wstrzykuje `/__e2e/faults` (`http_5xx`); `/__e2e/reset` czyści pamięć warstw WFS. Scenariusze: `frontend/e2e/heritage.spec.ts`.

Zagrożenia i uciążliwości (#319): trasa `bazaazbestowa_wfs` (`esip.bazaazbestowa.gov.pl`) odpowiada na zapytanie o pokrycie gminy (`cql_filter`) `numberMatched=500`, a na zapytanie o obszar — poprawną pustą kolekcją WFS 2.0 (`failure_matrix.healthy_bazaazbestowa_wfs`, status `no_match`); dla Góry Kalwarii 23/8 jeden wpis `wyroby_dzialki` o kształcie z prawdziwej odpowiedzi i SYNTETYCZNEJ geometrii 20–60 m na wschód od obrysu (w danych usługi ta działka nie ma wpisów; prawdziwe geometrie sprawdza `test_nuisances_asbestos_contract.py`). Awarię wstrzykuje `POST /__e2e/faults` (`source=bazaazbestowa_wfs`, `http_5xx`); spec `frontend/e2e/nuisances.spec.ts`.
