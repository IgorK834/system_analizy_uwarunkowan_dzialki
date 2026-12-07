# ADR-031: teren złożony, parametry i pliki obrysu, nieosobowe dane EGiB

- Status: zaakceptowana (decyzje właściciela oznaczone w sekcji „Do potwierdzenia”)
- Data: 2026-10-28
- Zadania: AU-210 / Task 23.10, AU-211 / Task 23.11, AU-212 / Task 23.12

## Kontekst

Aplikacja liczyła tylko pole i obwód pojedynczej działki, GeoJSON działki trafiał wyłącznie do pakietu audytowego, a
`AnalyzeRequest` znał trzy metody (`map`, `address`, `parcel_id`). Konkurencyjny produkt podaje parametry geometryczne,
tabelę punktów granicznych, pliki do pobrania, analizę dowolnego „terenu” i dane ewidencyjne (użytek, klasa gleby,
powierzchnia urzędowa). Dane do pierwszych trzech już mamy w geometrii; EGiB wymaga źródła, którego kontraktu nie znaliśmy.

## Decyzja

### AU-210 — parametry geometrii, wierzchołki i pliki

1. `GeometryMetrics` zyskuje `length_m`, `width_m` (boki minimalnego prostokąta obrysu — `minimum_rotated_rectangle`,
   liczone po przesunięciu geometrii do jej środka, bo współrzędne EPSG:2180 gubią ok. 10⁻⁵ m przy obrocie wokół odległego
   początku) i `shape_factor = 4·π·P / O²` (izoperymetryczny, 1 dla koła; O obejmuje otwory). Wzór jest w API, raporcie i
   README. Geometria zdegenerowana daje `null`, nigdy 0.
2. `parcel.boundary` to numerowana tabela wierzchołków (x — wschód, y — północ w EPSG:2180; lon/lat WGS84; długość
   odcinka do następnego, ostatni łączy się z pierwszym, więc suma = obwód). Wierzchołek zamykający pierścień nie jest
   osobnym punktem (dla 23/8 pierścień ma 6 pozycji, 5 różnych punktów). Tabela mówi wprost, że to wierzchołki obrysu ze
   źródła, a nie numerowane punkty graniczne z rejestru EGiB. W API jest przycięta do 2000 wierzchołków (`truncated`);
   pełne listy są w plikach.
3. `GET /analyze/{id}/export/{gpx|csv|txt|kml|geojson}?crs=4326|2180` generuje pliki wyłącznie ze snapshotu (geometria w
   `parcels`, źródło i stan z odtworzonej odpowiedzi). **GPX 1.1 i KML 2.2 są z definicji w WGS84**, więc `crs=2180` dla
   nich to 422 z podpowiedzią (współrzędne 2180 są w opisach punktów); wpisanie metrów do atrybutów `lat`/`lon` psułoby
   plik w aplikacjach GPS i XSD. CSV, TXT i GeoJSON mają wersje 4326 i 2180 (GeoJSON 2180 niesie jawny element `crs`, jak
   zapisuje GDAL). Bajty są deterministyczne (czas z analizy, nie z zegara). Dostęp jak do raportu (token w nagłówku albo
   `access_token`), limit jak raport.
4. Pakiet audytowy (`audit-exporter/1.8.0`) dostaje katalog `exports/` ze wszystkimi dozwolonymi kombinacjami i
   `exports/SHA256SUMS` (format `sha256sum -c`); sumy są też w `manifest.json`. Pliki są pochodne od geometrii działki, więc
   podlegają **tej samej decyzji `redistribution` co `parcel.geojson`**; tabela wierzchołków w `analysis.json` jest
   zastępowana liczbą (`moved_to_exports`), żeby pominięta geometria nie wyciekała jej współrzędnymi.

### AU-211 — teren z kilku działek albo wielokąt

5. Nowe metody `parcels` (2–20 identyfikatorów ULDK, bez powtórzeń) i `polygon` (GeoJSON Polygon/MultiPolygon w WGS84,
   ≤ 500 wierzchołków bez zamknięcia). Limity: ≤ 100 ha sumy geometrii. Naruszenie to 422 z komunikatem po polsku;
   nieznana działka w zestawie to 404 z jej identyfikatorem (żadna nie jest po cichu pomijana), niedostępność ULDK to 503.
6. Analiza liczy się na **sumie geometrii** (jedna spójna odpowiedź i jeden raport), a `area_composition` opisuje części:
   pole, obwód, udział, nakładanie (suma pól części − pole sumy), liczbę rozłącznych płatów i **rozbicie stref MPZP i POG
   na części** (przecięcia w EPSG:2180). Strefy bez geometrii wektorowej dają `unknown` z kodem powodu, nigdy zerowy udział.
7. Wielokąt użytkownika **nie jest naprawiany po cichu** (`make_valid`): samoprzecięcie, brak pola albo za mało punktów to 422
   z przyczyną. Geometrie z ULDK są naprawiane jak w analizie pojedynczej działki.
8. Tożsamość terenu to `MULTI-<sha256>` (działki) albo `POLY-<sha256>` (wielokąt), gdzie skrót liczony jest z
   znormalizowanej sumy geometrii w EPSG:2180 (siatka 1 cm, kanoniczna kolejność wierzchołków, WKB 2D). Ten sam obrys daje
   ten sam klucz niezależnie od kolejności działek i początku pierścienia; prefiks rozdziela oba rodzaje, bo skład części
   jest elementem wyniku. Klucz jest w `parcels.parcel_identifier`, kolumnę poszerzono do 80 znaków (migracja `041`,
   cofnięcie odmawia przy dłuższych identyfikatorach zamiast je przycinać) i jest kluczem cache oraz single-flight (AU-007).
9. Gmina (TERYT) terenu: z działek, gdy wszystkie są z jednej gminy; dla wielokąta z ULDK w punktach reprezentatywnych.
   Gdy gminy nie da się ustalić albo jest ich kilka, dane przypisane do gminy (np. POG na żądanie) nie są wybierane dla
   żadnej, a odpowiedź mówi o tym ostrzeżeniem w składzie terenu.
10. Źródłem geometrii wielokąta jest `user_polygon` (poza katalogiem, jak `manual_user_input`): nie ma świeżości, jest
    oznaczony `USER_SUPPLIED_GEOMETRY`, a jego pochodne mogą trafić do paczki także bez katalogu, bo to dane użytkownika.

### AU-212 — nieosobowe dane EGiB (warunek stopu SW1)

11. Spike kontraktu (2026-10-28) na dwóch powiatach korpusu: Warszawa (GeoServer, 287 751 działek) i Legnica (MapServer,
    25 697) publikują w WFS kolumny `POLE_EWIDENCYJNE` i `KLASOUZYTKI_EGIB`, **ale bez wartości** (Warszawa: 0 rekordów z
    wartością; Legnica: 0 z 3000 próbkowanych), nie mają warstwy użytków, a wzorcowa usługa GUGiK odpowiedziała Bad Gateway.
    Źródło `egib_powiat_wfs` ma więc status `contract_required` (warunek stopu SW1, zadanie nie blokuje etapu): katalog
    nie ma zasobów, a produkcyjny orchestrator nie wykonuje żadnego żądania do usług powiatów.
12. Mimo to sekcja `egib` jest w pełni zbudowana: port w `application`, adapter WFS w `infrastructure` (klient OGC,
    allowlista hostów, limity), kontrakt wyniku z rozłącznymi statusami **per działka**, zapis (migracja `042`), macierz
    jakości (`source_id: egib_powiat_wfs`), raport (Tabela 1.5), UI i paczka audytowa (rekordy tylko jako referencja i
    SHA-256, dopóki katalog nie potwierdzi redystrybucji). Powiat zaczyna działać po dopisaniu do katalogu zasobu
    `parcels_<kod>` (z `field_units` dla powierzchni) i zmianie statusu na `production` — bez zmian w kodzie.
13. Dane osobowe są wykluczone konstrukcyjnie: adapter żąda wyłącznie atrybutów z listy dozwolonej (`PROPERTYNAME`),
    odrzuca resztę przy parsowaniu (zapamiętuje tylko nazwy), a modele odpowiedzi nie mają pól osobowych — pilnuje tego test
    własności po schemacie OpenAPI (`tests/test_no_personal_data.py`) oraz test e2e z „niesforną” usługą zwracającą grupę
    rejestrową i właściciela (wartości nie dochodzą do API, bazy, raportu ani żadnego pliku paczki).
14. Formatów wartości nie zgadujemy: powierzchnia jest liczbą dopiero z jednostką potwierdzoną w katalogu (`field_units`),
    klasoużytki są rozbijane na użytek i klasę gleby tylko dla członów pasujących do słownika z rozporządzenia o EGiB; reszta
    zostaje w oryginale i wymaga weryfikacji. Parser był sprawdzony wyłącznie na rekordach syntetycznych (rzeczywiste
    powiaty nie publikują wartości).
15. W kompletności (`completeness/1.3`) sekcja `egib` jest poza zakresem, dopóki powiat nie ma potwierdzonego kontraktu
    (`EGIB_CONTRACT_REQUIRED`, `EGIB_ATTRIBUTES_EMPTY`, `EGIB_POLYGON_NOT_A_PARCEL`, zapis sprzed sekcji), więc nie blokuje
    statusu `complete`, ale jest jawnie wymieniona.

## Wersje kontraktu

`geometry-v1.1`, `area-v1.0`, `egib-v1.0`, `quality-v1.4`, `completeness-v1.3` w `RESULT_CONTRACT_VERSION` (cache sprzed zmian
nie jest trafieniem), `audit-exporter/1.8.0`. Migracje `041_area_analysis`, `042_egib_section` dopisane po `040`.

## Konsekwencje

- Wynik nie jest gorszy przy braku źródeł: `unknown`, `no_coverage` i `unavailable` zawsze mają kod powodu.
- Rozbicie stref na części jest obliczeniem informacyjnym na przecięciach w chwili analizy; nie zastępuje odrębnej analizy
  każdej działki, a po ręcznym podaniu symbolu MPZP pozostaje `unknown` (strefa ręczna nie ma geometrii).
- Pliki GPX/KML nie mają wersji 2180; kto potrzebuje metrów, bierze CSV, TXT lub GeoJSON.
- Etykieta terenu (`label`) jest tylko prezentacją i nie wchodzi do klucza: ta sama suma geometrii z inną etykietą trafia
  w cache pierwszej analizy i pokazuje jej nazwę (kolejność działek w żądaniu też nie zmienia klucza, a skład zachowuje
  kolejność pierwszego żądania).
- Zestaw 20 działek to do 20 zapytań do publicznego ULDK na żądanie (równolegle po 4, z istniejącym limitem żądań na klienta i
  single-flight na wynik); ewentualny ostrzejszy limit dla `parcels` jest decyzją operacyjną.

## Do potwierdzenia przez właściciela

1. Czy dla GPX i KML wystarczą współrzędne 2180 w opisach punktów (decyzja: tak, bo formaty są tylko w WGS84).
2. Definicja współczynnika kształtu (`4·π·P/O²`); inny wzór (np. stosunek boków) wymaga zmiany `SHAPE_FACTOR_FORMULA`.
3. Limity 20 działek / 100 ha / 500 wierzchołków (stałe w `app/schemas/area.py`).
4. Które powiaty mają być pierwsze po potwierdzeniu kontraktu EGiB i na jakiej podstawie prawnej (redystrybucja wartości).
5. Czy ograniczyć `POST /analyze` z metodą `parcels` osobnym, ostrzejszym limitem (obciążenie ULDK).
6. Czy sprawdzić pozostałe powiaty korpusu (0221, 1261, 2461, 2816) — nie zostały zbadane w tym spike'u.
