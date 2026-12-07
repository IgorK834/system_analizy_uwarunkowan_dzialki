# AU-210, AU-211, AU-212 — protokół odbioru (2026-10-28)

Zakres: parametry geometrii, tabela wierzchołków i pliki do pobrania (AU-210 / Task 23.10), analiza terenu z kilku działek
albo wielokąta (AU-211 / Task 23.11), nieosobowe dane EGiB (AU-212 / Task 23.12). Decyzje: [ADR-031](../adr/ADR-031-teren-zlozony-pliki-obrysu-i-egib-nieosobowe.md),
kontrakt EGiB: [`egib_contracts.md`](../data_sources/egib_contracts.md). Stan wyjściowy: `main` na `e261f95`, czyste drzewo; head Alembic
`040_bdot_powerlines` (w treści zadań figuruje `030`, to dane nieaktualne).

**Wynik w skrócie.** AU-210 i AU-211 spełniają kryteria akceptacji na żywych danych. AU-212 kończy się warunkiem stopu SW1:
źródło ma status **`contract_required`** (powiaty publikują kolumny, ale nie wartości), a pełna ścieżka (adapter, kontrakt,
zapis, jakość, raport, UI, ZIP, testy awarii) jest zaimplementowana i działa po dopisaniu zasobu do katalogu.

## Kryteria akceptacji

| Zadanie | Kryterium | Wynik | Dowód |
| --- | --- | --- | --- |
| AU-210 | `23/8`: 6 wierzchołków (pozycji pierścienia), obwód 137,85 m zgodne z niezależnym obliczeniem | **spełnione**: pierścień ma 6 pozycji (5 różnych punktów), obwód 137,848 m, pole 1199,011 m² | `tests/test_exports.py` (czysty Python + pyproj), żywe API |
| AU-210 | długość/szerokość/współczynnik kształtu zgodne z niezależnym obliczeniem | **spełnione**: minimalny prostokąt z otoczki wypukłej (czysty Python) = `minimum_rotated_rectangle` do 1e-6 m; `4πP/O²` identyczne dla wszystkich 30 działek korpusu | `tests/test_exports.py`, smoke korpusu |
| AU-210 | pliki otwierają się w QGIS i aplikacji GPS; walidacja formatów w testach | **spełnione z zastrzeżeniem**: GPX 1.1 i KML 2.2 przechodzą walidację XSD (`lxml`); wszystkie pliki otwiera OGR (silnik QGIS, GDAL 3.10) — QGIS ani aplikacja GPS nie były uruchamiane | `tests/test_exports.py`, weryfikacja żywych plików (niżej) |
| AU-211 | `23/7 + 23/8` = 2399 m² ± 1 m² | **spełnione**: 2398,116 m² (różnica 0,884 m²); obwód sumy 197,749 m; 7 wierzchołków | żywe API, `tests/test_area_analysis.py` |
| AU-211 | wielokąt nieprawidłowy → 422 | **spełnione**: samoprzecięcie, zerowe pole, poza Polską, > 500 wierzchołków, > 100 ha, > 20 działek, duplikaty — 422 z komunikatem | `tests/test_area_analysis.py` (e2e przez `/analyze`) |
| AU-211 | test odporności i limitów | **spełnione** | j.w. |
| AU-212 | kontrakt potwierdzony per powiat albo `contract_required`; w żadnej odpowiedzi/PDF/ZIP nie ma pól osobowych | **`contract_required`** (Warszawa 1465, Legnica 0262); właściwość po schemacie OpenAPI i test e2e z „niesforną” usługą | `tests/test_no_personal_data.py`, `tests/test_egib.py` |
| AU-212 | sekcja widoczna w API, UI, PDF i paczce; macierz jakości ze `source_id`; failure injection → `unavailable`/`unknown` | **spełnione**: `source_id: egib_powiat_wfs`, timeout/5xx/HTML/zmiana schematu/wiele rekordów → `unavailable`, błąd adaptera → `unknown`; nigdy „brak ograniczenia” | `tests/test_egib.py`, `tests/test_no_personal_data.py` |

## Spike kontraktu EGiB (SW1)

Szczegóły w [`egib_contracts.md`](../data_sources/egib_contracts.md). Skrót: Warszawa (287 751 działek) i Legnica (próbka 3000 z 25 697)
publikują `POLE_EWIDENCYJNE` i `KLASOUZYTKI_EGIB` bez wartości, nie mają warstwy użytków; wzorcowa usługa GUGiK zwróciła Bad Gateway.
Znalezione przy okazji cechy kontraktu, które adapter uwzględnia: nginx Legnicy odpowiada 403 na `FILTER` z adresem `http://`
(adapter wysyła filtr bez przestrzeni nazw), GeoServer Warszawy odpowiada 400 na `startIndex` bez `sortBy` (adapter dodaje `sortBy`).
Oba warianty sprawdzono na żywych usługach tym samym zestawem parametrów, jaki wysyła adapter.

Nie zbadano powiatów 0221, 1261, 2461 i 2816 z korpusu — to otwarta decyzja (ADR-031, pkt „Do potwierdzenia”).

## Weryfikacja na żywych usługach

Środowisko: osobny projekt compose (`au210live`), kod z drzewa roboczego, baza PostGIS świeża (migracje do `042_egib_section`), żywe ULDK,
ISOK, GDOŚ, NMT, KIMPZP i Rejestr Urbanistyczny. W świeżej bazie nie ma importów BDOT10k ani POG, dlatego droga, zabudowa, pokrycie terenu
i POG mają `no_coverage`/`unknown` (jak w poprzednich odbiorach); to nie dotyczy sprawdzanych tu sekcji.

**Teren `23/7 + 23/8`** (`POST /analyze`, metoda `parcels`): HTTP 200, `MULTI-7e233b2b…`, pole 2398,116 m², obwód 197,749 m, długość 63,047 m,
szerokość 40,096 m, współczynnik kształtu 0,7706, 7 wierzchołków, części 1199,11 i 1199,01 m² (po 50,00%), nakładanie 0 m², jeden płat,
`egib`: `no_coverage` / `EGIB_CONTRACT_REQUIRED`, sekcja `egib` w macierzy jakości ze `source_id` `egib_powiat_wfs` i jako „poza zakresem” w kompletności.

**Pliki i paczka** (to samo żądanie): 8 plików (GPX, KML, CSV×2, TXT×2, GeoJSON×2) z poprawnymi sumami `X-Export-SHA256`;
`gpx?crs=2180` → 422 z podpowiedzią, bez tokenu → 403, `crs=3857` → 422. Niezależna weryfikacja plików pobranych z żywego API:

| Sprawdzenie | Wynik |
| --- | --- |
| XSD GPX 1.1 / KML 2.2 (`lxml`) | OK / OK |
| OGR otwiera GPX, KML, GeoJSON 4326/2180, CSV 4326/2180 | wszystkie; 7 punktów obrysu w każdym |
| CRS GeoJSON 2180 wg OGR | EPSG:2180 |
| pole i obwód z poligonu GeoJSON odczytanego przez OGR i policzonego Shapely | 2398,116 m² / 197,749 m (= odpowiedź API) |
| paczka audytowa: `verify_audit_package.py` | `OK: 19 plików zgodnych z manifest.json`; `exports/SHA256SUMS` zgodne z plikami; `audit-exporter/1.8.0` |

PDF raportu: 200, 210 588 B (Tabela 1.2 z długością/szerokością/współczynnikiem, 1.3 wierzchołki, 1.4 skład terenu, 1.5 EGiB).

**Interfejs** (przeglądarka, obraz produkcyjny frontendu): zakładka „Teren” — lista działek (Enter dodaje, duplikat i zły format dają komunikat, limit 20),
analiza zwraca kartę „Skład terenu”, wartości długości/szerokości/współczynnika, tabelę wierzchołków, 8 przycisków pobrania (pobranie
CSV 2180: preflight CORS + GET, UI pokazuje SHA-256); rysowanie wielokąta na mapie (4 wierzchołki → 964,69 m², 36,47 × 26,45 m, `egib`: „nie dotyczy”).
Wykryte i poprawione podczas sprawdzania: (1) panel warstw zasłaniał formularz „Teren” (dodano klasę `search-panel-area`, test układu i kontrola
`elementFromPoint`), (2) wyścig flagi rysowania z inspektorem POG (flaga idzie do rodzica synchronicznie z kliknięciem), (3) nazwa wielokąta z kropką
dziesiętną, (4) EGiB dla wielokąta opisany jako „brak kontraktu” (jest „nie dotyczy”), (5) surowy klucz `MULTI-…` w opisie raportu, (6) przycisk importu
POG bez kodu gminy dla wielokąta.

## Live smoke

`docs/evaluation/results/au210-212/`:

* `live-smoke-korpus-30.{md,json}` — korpus referencyjny 30 działek: **30/30 HTTP 200, 0×5xx, 0 braków odpowiedzi**, `complete` 0/30 (jak wcześniej:
  w świeżej bazie brak POG), parametry geometrii w 30/30 odpowiedzi, `egib` w 30/30 `no_coverage (EGIB_CONTRACT_REQUIRED)`.
* `live-smoke-teren-zlozony.{md,json}` — 6 przypadków z [manifestu](au210-212-smoke-manifest.json) (pojedyncza 23/8, teren 23/7+23/8, wielokąt = obrys 23/8,
  wielokąt ok. 5,6 ha, dwie rozłączne działki z Warszawy, działka z Legnicy): 6/6 HTTP 200, 0×5xx. Wielokąt będący obrysem 23/8 ma pole i wymiary
  identyczne z działką (1199,01 m²; 40,10 × 33,06 m).

Korpus 30 działek nie zawiera działek terenu złożonego ani wielokątów; pokrywa je osobny manifest.

## Bramki jakości

Wszystkie polecenia jak w `.github/workflows/ci.yml`, na ostatecznym drzewie roboczym (2026-10-28).

| Bramka | Wynik |
| --- | --- |
| Backend: `pytest -m 'not docker_cli' --cov=app --cov-fail-under=80` (obraz `backend-test`) | **5498 passed**, 3 deselected, 0 failed; pokrycie **95,32%** (próg 80%) |
| Pokrycie nowych modułów backendu | `exports` (router i serwis) 100%, `egib` (domena, aplikacja, serwis) 100%, `parcel_response` 100%, `reporting/application/exports` 99%, `area_composition` 96%, `schemas/area` 94%, `egib_wfs` 92%, `area_geometry` 82% |
| `ruff check` | czysto |
| `mypy` | brak nowych uwag |
| Skan sekretów | 0 trafień |
| Frontend: `npm run lint` | czysto |
| Frontend: `npm run typecheck` | czysto |
| Frontend: `npm run test:coverage` | **749 testów w 67 plikach**, wszystkie zielone; pokrycie ogółem 98,02% (instrukcje), 91,47% (gałęzie), 98,95% (funkcje), 99,02% (linie) |
| Pokrycie nowych modułów frontendu | `lib/area.ts` 98,6%, `lib/download.ts` 100%, `lib/egib.ts` 100%, `AreaCompositionCard` 100%, `BoundaryPointsTable` 100%, `EgibCard` 100%, `DrawPolygonControl` 98,9%, `ExportDownloads` 94,6% |
| Frontend: `npm run build` | zakończony powodzeniem |
| Live smoke: korpus 30 działek | 30/30 HTTP 200, **5xx = 0** ([wynik](results/au210-212/live-smoke-korpus-30.md)) |
| Live smoke: teren złożony i wielokąt | manifest 2 przypadków bez 5xx ([wynik](results/au210-212/live-smoke-teren-zlozony.md)) |

Jedna bramka zgłasza uwagę niezwiązaną ze zmianami AU-210–212 i nie została naprawiona w tym zakresie (zmiana locka wymaga
decyzji właściciela):

* `pip-audit` na `requirements-dev.txt`: `filelock 4.0.12` (3 CVE). Ten sam wynik daje lock z `main` sprzed zmian; lock został
  zmieniony wyłącznie o `lxml` (walidacja XSD w testach).

Zgłoszoną przy odbiorze krytyczną podatność `next 16.0.0–16.4.0` (3 ogłoszenia) usunięto na prośbę właściciela osobną zmianą:
`next` 16.3.8 → **16.4.3** (`frontend/package.json` i `package-lock.json`, lock generowany `npm@11`; w locku zmieniły się wyłącznie
pakiety `next` i `@next/*` oraz metadane `libc` platform natywnych). Po zmianie: `npm audit --omit=dev --audit-level=high` →
**0 vulnerabilities**, lint i typecheck czyste, 749 testów w 67 plikach zielone (pokrycie bez zmian: 98,02% / 91,47% / 98,95% /
99,02%), `next build` poprawny, a obraz produkcyjny (`--target runtime`) ładuje mapę w przeglądarce (worker MapLibre serwowany jako
JavaScript, kafle rysowane, brak błędów poza oczekiwanym brakiem backendu). Pełny `npm audit` (z narzędziami deweloperskimi, krok
informacyjny) wskazuje 5 uwag w zależnościach dev (`@vitest/mocker`, `undici`, `zod` i pochodne); nie ruszano ich.

## Ograniczenia i otwarte sprawy

* AU-212 nie dostarcza żadnej wartości ewidencyjnej z żywej usługi: żaden zbadany powiat jej nie publikuje. Parser powierzchni i klasoużytków był sprawdzony
  wyłącznie na rekordach **syntetycznych** (wartości wstawione w rzeczywistą strukturę odpowiedzi); jednostka i format wymagają potwierdzenia na pierwszym powiecie z danymi.
* QGIS i aplikacja GPS nie były uruchamiane; zastępnikiem jest OGR/GDAL (ten sam silnik wektorowy co w QGIS) i walidacja XSD.
* Rozbicie stref MPZP/POG na części dotyczy stref z geometrią wektorową; po ręcznym podaniu symbolu MPZP pozostaje `unknown`. W świeżej bazie live
  rozbicie POG było `unknown` (brak importu POG), a poprawność udziałów sprawdzono na realnym przecięciu w teście e2e (strefa pokrywająca dokładnie 23/8:
  23/7 `no_match`, 23/8 100%).
* `pip-audit` na `requirements-dev.txt` zgłasza 3 podatności w `filelock 4.0.12` (CVE-2026-112907/112913/112940, poprawka w 4.2.1). Ten sam wynik jest dla locka sprzed
  zmiany; `lxml 6.1.3` (nowa zależność deweloperska) nie jest zgłaszany. Lock nie został podniesiony w ramach tych zadań.
* Zależność deweloperska `lxml` i pliki XSD w `backend/tests/fixtures/schemas/` (pobrane z oficjalnych adresów, pochodzenie i sumy w README tego katalogu) są nowe.
* Pozostałe pytania do właściciela: ADR-031, sekcja „Do potwierdzenia”.
