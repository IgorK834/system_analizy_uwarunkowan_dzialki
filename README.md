# System analizy uwarunkowań przestrzennych działki

Aplikacja do automatycznej analizy potencjału inwestycyjnego działki na podstawie danych GIS, planów miejscowych (MPZP), planów ogólnych gmin (POG), obszarów uzupełnienia zabudowy (OUZ), uzbrojenia terenu, ryzyka powodziowego oraz form ochrony przyrody.

## Uruchomienie

Domyślną ścieżką uruchomienia projektu jest **Docker Compose**. Cały system (backend, frontend, baza PostgreSQL/PostGIS) startuje w kontenerach — nie wymaga lokalnej instalacji PostgreSQL ani innych zależności systemowych na macOS.

### Pierwsze uruchomienie

```bash
cp .env.example .env
docker compose up --build
```

W `.env` ustaw stałe `ACCESS_TOKEN_SECRETS=local1:<wynik polecenia openssl rand -hex 32>` — bez niego tokeny dostępu do
raportów przestają działać po każdym restarcie backendu (zob. „Dostęp, limity i status analizy”).

Tylko baza danych (bez backendu):

```bash
cp .env.example .env
docker compose up -d db
```

Tylko backend z bazą:

```bash
docker compose up -d db backend
curl http://localhost:8000/health
```

Po uruchomieniu całego zestawu frontend jest dostępny pod adresem
`http://localhost:3000`, a API pod `http://localhost:8000`.

### Stan po pierwszym uruchomieniu

Po `docker compose up --build` baza zawiera tylko schemat (migracje wykonuje usługa `migrate` pod blokadą doradczą; wiele workerów i replik: `docs/operations/deployment.md`): **nie ma żadnych
zaimportowanych danych**. Aplikacja działa, ale w stanie ograniczonym. Pomiar na czystych wolumenach i żywych usługach
(2026-10-08, kontener `backend` z kodem z drzewa roboczego):

| Obszar | Co zobaczysz po starcie | Dlaczego i co z tym zrobić |
|---|---|---|
| **Warstwa POG** | Pusta. Panel mapy: „Warstwa POG niedostępna: baza nie zawiera jeszcze zaimportowanych planów ogólnych.”; `GET /api/v1/map/pog/state` → `404`; `GET /api/v1/coverage/pog` pokazuje 0 zaimportowanych gmin. W analizie `pog` nie ma stref, a ostrzeżenia mówią `POG_DISCOVERY_ONLY` i `POG_NOT_FOUND_IN_SOURCE`. | Strefy POG pochodzą wyłącznie z lokalnego, wersjonowanego stanu importowanego z Rejestru Urbanistycznego; obraz niczego nie zawiera. 404 to „brak zaimportowanych gmin”, nie „brak planu”. → [import POG dla kraju](#import-pog-krajowy), [import jednej gminy](#import-pog). |
| **Wyszukiwanie adresów** | Działa ograniczony fallback UUG. Z 6 typowych zapisów pełnego adresu działa **1**: „Miasto, Ulica N” (także „Miasto, ul. Ulica N” i samo „Miasto”). **0 wyników** dla „Ulica N, Miasto”, „Miasto Ulica N”, „Ulica N Miasto”, „Ulica N” i „kod, Miasto, Ulica N”. | Lokalny indeks adresów jest pusty (`GET /api/v1/search/addresses/status` → `ready: false`). → [indeks adresów](#lokalny-indeks-podpowiedzi-adresowych). Identyfikator działki (`122101_1.0001.1234/2`) i kliknięcie mapy działają od razu. |
| **Status analizy** | Wszystkie 30 działek korpusu referencyjnego daje `200 partial`, `complete` = 0 (live smoke [2026-10-12](docs/evaluation/results/live-smoke/2026-10-12.md) i [2026-10-13](docs/evaluation/results/live-smoke/2026-10-13.md)) — ale od AU-104 odpowiedź niesie **pasek kompletności** (`completeness`, `headline`): ile sekcji w zakresie sprawdzono i których brakuje (np. „4 z 10 sekcji sprawdzono; brak: MPZP, strefy POG, OUZ, OZS, OSDIS, droga i dostęp, zabudowa sąsiednia, relacja MPZP–POG. Poza zakresem: uzbrojenie terenu.” — droga i zabudowa dochodzą po [imporcie BDOT10k](#import-bdot10k)). | `complete` ⇔ wszystkie sekcje w zakresie analizy są sprawdzone ([ADR-022](docs/adr/ADR-022-definicja-complete-i-status-naglowkowy.md)); MPZP wystarczy z aktu i dokumentu, lokalny wektor nie jest warunkiem. Na korpusie blokuje to przede wszystkim POG (pokrycie `partial`: discovery wskazuje akt i strefy, ale bez analizy powierzchniowej). `partial` nie jest błędem — to uczciwy stan niepełnej wiedzy. |
| **Droga i zabudowa sąsiednia** | Sekcje „Transport i dostęp do drogi” oraz „Zabudowa sąsiednia” mają status `no_coverage` (`NO_ACTIVE_RELEASE`): brak zaimportowanego powiatu BDOT10k. `GET /api/v1/coverage/bdot10k` zwraca pustą listę powiatów. | Dane pochodzą z lokalnych wydań BDOT10k (jeden powiat = jedno wydanie); brak wydania to „nie wiadomo”, nigdy „brak drogi” ani „brak budynków”. → [import BDOT10k](#import-bdot10k). |
| **Czas analizy** | Pierwsza analiza działki: p50 ≈ 16 s, p95 ≈ 42 s (30 działek, równoległość 3, żywe usługi); powtórzenie z cache jest natychmiastowe. | Odpytywane są żywe usługi (ULDK, KIMPZP, KIUT, ISOK, GDOŚ, NMT). |

Wynik `partial` jest zapisywany w cache na **15 minut**, a `complete` na `ANALYSIS_CACHE_MAX_AGE_DAYS` dni (domyślnie 7);
`complete` z awarią KIMPZP żyje 15 minut ([ADR-078](docs/adr/ADR-078-czas-zycia-wyniku-przy-awarii-kimpzp.md)).
`force_refresh=true` omija cache (limit 5/min).

#### Kroki wymagane do pełnego obrazu

<a id="import-pog"></a>
**1. Import POG** (jedna gmina, wymaga sieci; `--dry-run` sprawdza źródło bez publikacji):

```bash
docker compose exec backend python -m app.modules.imports pog --source pog_app --act-id 246101-POG --teryt 246101
```

`--act-id` to etykieta aktu nadawana przy imporcie, `--teryt` — TERYT gminy (tu Bielsko-Biała). Pomiar (2026-10-12, `--dry-run`): **123–187 s** przy 4
równoległych żądaniach stron (dotychczas 359 s; 1 akt, 1168 stref, 213 obszarów OUZ i 16 śródmiejskich); postęp z ETA idzie na stderr co ≤ 10 s, wynik to jedna linia JSON na stdout, a przerwany import (kod wyjścia **3**) wznawia to samo polecenie
([runbook](docs/operations/pog-import.md), [ADR-024](docs/adr/ADR-024-import-pog-rownolegly-wznawianie-postep.md)). Czas zależy od Rejestru Urbanistycznego, a nie od komputera (ten sam import 2026-10-13 przy wolniejszej odpowiedzi RU i równoległym obciążeniu maszyny: 566 s). Po imporcie analiza działki `246101_1.0056.155/3` ma 3 strefy POG
(`binding`, pokrycie `available`); status zostaje `partial`, bo MPZP i relacja MPZP–POG nie są w pełni sprawdzone (2026-10-13, po imporcie POG i BDOT10k: „8 z 10 sekcji sprawdzono; brak: MPZP, relacja MPZP–POG”; KIMPZP odpowiadał błędem) — sam brak lokalnego wektora MPZP nie obniża statusu ([ADR-022](docs/adr/ADR-022-definicja-complete-i-status-naglowkowy.md)). Polecenie i kontrakt usług:
[`docs/data_sources/ru_contracts.md`](docs/data_sources/ru_contracts.md).

<a id="import-pog-krajowy"></a>
**1a. Import POG dla całego kraju albo wybranych gmin** (z plików GML całych aktów z publicznego API Rejestru Urbanistycznego; [ADR-026](docs/adr/ADR-026-krajowy-stan-pog-rejestr-wersji-aktow.md), [runbook](docs/operations/pog-import.md)):

```bash
docker compose exec backend python -m app.modules.imports pog-national --plan-only          # plan z wykazu RU, nic nie pobiera
docker compose exec backend python -m app.modules.imports pog-national --concurrency 3      # cały kraj, przyrostowo i wznawialnie
docker compose exec backend python -m app.modules.imports pog-national --terc 246101 --terc 026201   # tylko wybrane gminy
docker compose exec backend python -m app.modules.imports pog-status                        # stan rejestru, wykazu RU i kolejki
docker compose --profile sync up -d pog-sync                                                # harmonogram: kolejka zleceń + odświeżanie co 24 h
```

Pomiar 2026-10-13 (żywy RU): pierwsze zasilenie **465 aktów POG w 462 gminach — 23 min, 3,0 GB pobrane, baza 4,0 GB** (plus 3,0 GB artefaktów GML; łącznie ok. 7 GB); 464 akty zaimportowane, jeden (Bolków) odrzucony przez kontrolę jakości
z powodu wady danych w źródle (udział 150% w strefie). Przebieg przyrostowy bez zmian: 10 s. Import wielu gmin **nie ukrywa żadnej z nich** — mapa, inspektor, analiza, raport i pakiet audytowy czytają jeden krajowy stan
(numer stanu, `GET /api/v1/map/pog/state`); analiza przypina numer stanu i `content_hash` użytych wersji aktów. Analiza działki w gminie, która ma plan w RU, a nie jest zaimportowana, zleca jej import w tle i mówi o tym w odpowiedzi.
Pokrycie: `GET /api/v1/coverage/pog` i panel „Pokrycie importu planów ogólnych” na mapie (cztery rozłączne stany gminy: zaimportowana / plan w RU, jeszcze niezaimportowany / brak aktu w wykazie RU / źródło niedostępne —
żaden z nich nie jest komunikatem „brak planu”).

<a id="import-bdot10k"></a>
**1b. Import BDOT10k** (jeden powiat; pobiera paczkę ZIP z `opendata.geoportal.gov.pl`, od ok. 5 MB do ok. 90 MB; `--dry-run` czyta i waliduje bez publikacji):

Import obejmuje osie jezdni, budynki, 12 klas pokrycia terenu i linie
elektroenergetyczne (`OT_SULN_L`), zapisane w EPSG:2180 i powiązane z wydaniem
powiatu. Liczności wszystkich czterech grup widać w ekranie „Pokrycie” oraz
`GET /api/v1/coverage/bdot10k`; brak zaimportowanej klasy daje `null`, nie 0.
Ekran pozwala też zlecić import powiatu. Samą kolejkę (bez krajowego
odświeżania POG) obsłuży `python -m app.modules.imports pog-sync --no-schedule`.

```bash
docker compose exec backend python -m app.modules.imports bdot10k --powiat 2461
```

`--powiat` to czterocyfrowy TERYT powiatu (tu Bielsko-Biała; pierwsze dwie cyfry wskazują województwo w adresie paczki). Paczkę można podać z dysku (`--package sciezka/2461_GML.zip`) albo z adresu `https`
z hosta dozwolonego w katalogu źródeł. Polecenie zapisuje oryginał z SHA-256, importuje osie jezdni (`OT_SKJZ_L`), obrysy budynków (`OT_BUBD_A`), pokrycie (`OT_PT*_A`), linie (`OT_SULN_L`) i granicę powiatu (`OT_ADJA_A`), a wynik drukuje jako jedną linię JSON;
ten sam SHA-256 daje to samo wydanie (import idempotentny), a nowa paczka powiatu wygasza tylko jego poprzednie wydanie. Czas importu w kontenerze deweloperskim: 2–25 s zależnie od powiatu. Pokrycie sprawdzisz:
`curl 'http://localhost:8000/api/v1/coverage/bdot10k?lon=19.05&lat=49.82'`. Kontrakt, liczności i weryfikacja: [`road_contracts.md`](docs/data_sources/road_contracts.md), [`building_contracts.md`](docs/data_sources/building_contracts.md).

**2. Indeks adresów (`address-index-sync`)** — zob. [Lokalny indeks podpowiedzi adresowych](#lokalny-indeks-podpowiedzi-adresowych)
(czas i rozmiar zależą od zakresu).

<a id="dane-demonstracyjne"></a>
**3. Dane demonstracyjne (jedna komenda, AU-014).** `scripts/demo_seed.sh` (albo `docker compose --profile demo run --rm demo-seed`
przy już działającym `docker compose up`) zasila bazę pięcioma gminami demo — **Bielsko-Biała, Legnica, Warszawa** (korpus referencyjny, obszar widoku 3D) oraz **Cieszyn i Sejny**
(miasta z obowiązującym aktem POG w Rejestrze Urbanistycznym): importuje ich POG (`pog-national --terc …`), buduje
indeks adresowy ograniczony do ich TERYT i **sprawdza przez API**, że gminy mają stan `imported` na mapie POG, a podpowiedzi
„Miasto, Ulica N” i „Ulica N Miasto” pochodzą z lokalnego indeksu. Polecenie jest idempotentne (drugie uruchomienie niczego nie pobiera
ponownie) i kończy się kodem ≠ 0 przy niepełnym imporcie (`3` — ponów to samo polecenie). Pomiary czasu, wybór gmin i rozwiązywanie
problemów: [docs/operations/demo.md](docs/operations/demo.md). Słownik adresowy Warszawy ma ok. 3,4 GiB po rozpakowaniu, dlatego limit
`ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES` jest podniesiony do 4 GiB **wyłącznie** w usłudze `demo-seed` (inne usługi: 2 GiB).

```bash
scripts/demo_seed.sh                  # start bazy i backendu + zasilenie + kontrola; postęp na stderr, wynik: jedna linia JSON
scripts/demo_seed.sh --verify-only    # tylko kontrola przez API
```

#### Przewodnik dla recenzenta (5 kroków)

1. **Uruchom** (pierwszy build trwa kilka minut): `cp .env.example .env && docker compose up --build -d`
2. **Zaimportuj dane** (najprościej: `scripts/demo_seed.sh`, ok. 1–2 min — krok 3 wyżej; albo ręcznie 2–10 min zależnie od Rejestru Urbanistycznego, krok 1 wyżej; opcjonalnie krok 1b — droga i zabudowa):
   `docker compose exec backend python -m app.modules.imports pog --source pog_app --act-id 246101-POG --teryt 246101`
3. **Otwórz** `http://localhost:3000`, zakładka „Identyfikator działki”, wpisz `246101_1.0056.155/3` → „Analizuj działkę”
   (po ≈ 30 s: strefy POG z importu, status `partial` i lista ostrzeżeń).
4. **Pobierz PDF**: przycisk „Pobierz raport PDF” (plik `raport_analizy_<id>.pdf`) oraz „Pobierz pakiet audytowy (ZIP)” —
   interfejs pokazuje sumę SHA-256 paczki.
5. **Zweryfikuj ZIP** (tylko Python 3, bez zależności):
   `python3 backend/scripts/verify_audit_package.py analiza_<id>_pakiet_audytowy.zip --package-sha256 <suma z interfejsu>`
   → `OK: 8 plików zgodnych z manifest.json.`

To samo bez przeglądarki (token dostępu idzie nagłówkiem, nie w adresie):

```bash
curl -s -X POST http://localhost:8000/analyze -H 'Content-Type: application/json' \
  -d '{"method":"parcel_id","parcel_identifier":"246101_1.0056.155/3"}' -o analiza.json
ID=$(python3 -c "import json;print(json.load(open('analiza.json'))['analysis_id'])")
TOKEN=$(python3 -c "import json;print(json.load(open('analiza.json'))['access_token'])")
curl -s -H "X-Analysis-Token: $TOKEN" -o raport.pdf http://localhost:8000/report/$ID
curl -s -D naglowki.txt -H "X-Analysis-Token: $TOKEN" -o paczka.zip http://localhost:8000/report/$ID/audit.zip
python3 backend/scripts/verify_audit_package.py paczka.zip \
  --package-sha256 "$(grep -i x-audit-package-sha256 naglowki.txt | awk '{print $2}' | tr -d '\r')"
```

### Warstwy podglądowe WMS

Nakładki MPZP, POG i uzbrojenia terenu KIUT nie odpytują usług Geoportalu
bezpośrednio z przeglądarki. Frontend pobiera bezpieczny rejestr z
`GET /api/v1/map/preview-sources`, a kafle z
`GET /api/v1/map/tiles/{mpzp|pog|kiut}/{z}/{x}/{y}.png`. Backend weryfikuje PNG
i zapisuje je w named volume `map_tile_cache`.

Każde źródło ma osobny timeout, limit współbieżności i okres ważności w
`backend/app/core/wms_preview_sources.json`. MPZP i POG są świeże przez 24
godziny, KIUT przez 6 godzin; podczas przejściowej awarii może zostać podany
starszy kafel. Nagłówek `X-Tile-Cache` rozróżnia odpowiedzi `MISS`, `HIT` i
`STALE`.

Warstwy służą wyłącznie do podglądu. Brak obiektów nie potwierdza braku planu
ani sieci, a KIUT nie jest używany do wyznaczania odległości do przyłączy.

### Podkład ortofotomapy (OSM / ORTO)

Podkład „Mapa” (#343, ADR-047): w profilu produkcyjnym (`docker-compose.prod.yml`) przeglądarka nie łączy się z
`tile.openstreetmap.org` — kafle idą przez proxy z cache w backendzie
(`GET /api/v1/map/tiles/osm/{z}/{x}/{y}.png`; `BASEMAP_*`, `NEXT_PUBLIC_BASEMAP_MODE=proxy`). W trybie deweloperskim
(`direct`) kafle są pobierane bezpośrednio z OSM, a na mapie widać notatkę o tym. Atrybucja jest zawsze pokazana.

Przełącznik „Podkład mapy” przełącza OpenStreetMap i ortofotomapę Geoportalu
(GUGiK) bez przeładowania strony; wybór jest pamiętany w `localStorage`
(domyślnie OSM). Kafle ortofotomapy przeglądarka pobiera wyłącznie z backendu
(`GET /api/v1/map/tiles/orto/{z}/{x}/{y}.jpg`), który proxy-uje WMTS Geoportalu
(zoom 0–19, EPSG:3857) i zapisuje kafle w `map_tile_cache` (zmienne
`ORTO_TILE_CACHE_TTL_SECONDS`, `ORTO_TILE_STALE_TTL_SECONDS`,
`ORTO_TILE_BROWSER_TTL_SECONDS`, `ORTO_TILE_CACHE_MAX_BYTES`). Powyżej zoomu 19
mapa powiększa kafle po stronie klienta. Atrybucja GUGiK / Geoportal jest
widoczna przy aktywnym podkładzie ortofotomapy; szczegóły i licencja:
`docs/data_sources/catalog.yaml` (`orto_wmts`).
Źródła, ograniczenia i informacje o buforowaniu są stale widoczne w panelu
warstw oraz w nocie strony.

`GET /api/v1/map/coverage/kiut?lon=&lat=` odpytuje wskaźnikową warstwę WMS
`gesut` i zwraca `covered`, `not_covered` albo `unknown`. Timeout i błąd usługi
zawsze dają `unknown`, nigdy `not_covered`. Ten sam wynik jest zapisywany jako
`utilities_preview` w snapshotcie analizy i trafia do panelu oraz raportu PDF;
nie zawiera odległości ani liczby sieci.

### Wektorowa mapa POG z krajowego stanu (BK-401–403, ADR-026)

Mapa analityczna planu ogólnego nie korzysta z WMS: backend wystawia kafle
Mapbox Vector Tile z **krajowego stanu POG** (wszystkie zaimportowane gminy)
w PostGIS, z tabel do wyświetlania `pog_map_*` (EPSG:3857, trzy stopnie
uproszczenia geometrii zależne od zoomu, indeksy GiST).

- `GET /api/v1/map/pog/state` — metadane bieżącego stanu krajowego
  (`state_id`, rodzaj zmiany, liczba aktów wg statusu, zasięg, `coverage_areas[]`,
  `layer_min_zoom`, `map_ready`, wersja i SHA stylu) oraz adresy kafli
  **przypięte do `state_id`** (osobne źródła `binding` i `project`); 404, gdy
  baza nie ma zaimportowanych gmin (to nie jest „brak planu”).
- `GET /api/v1/map/pog/states/{state_id}` — metadane konkretnego, także starszego
  stanu (odtworzenie stanu mapy).
- `GET /api/v1/map/pog/states/{state_id}/{z}/{x}/{y}.mvt?edition=all|binding|project`
  — warstwy `act_boundary` (granica aktu w kolorze statusu, od z0), `zones` (od z11),
  `ouz`, `downtown`, `social_infrastructure_standard` (od z12); pusty kafel to `200`
  z pustym protobufem, błędne z/x/y lub edycja `422`, nieznany stan `404`,
  przekroczony limit obiektów/bajtów `413`; `ETag` + `If-None-Match` → `304`,
  nagłówki `X-Tile-Cache`, `X-Pog-State`, `X-Pog-Edition`, `X-Pog-Tile-Schema`,
  `X-Pog-Tile-Features`. Import kolejnej gminy tworzy nowy numer stanu, więc kafle
  przypięte do starego numeru się nie zmieniają.
- Pomiar (stan krajowy 464 akty, 518 tys. obiektów): zimne p95 niepustych kafli
  z6 13 ms, z11 57 ms, z14 30 ms; największy kafel 199 KB; 0 kafli > 500 KB
  ([wyniki](docs/evaluation/results/pog-national/live/tiles-binding.json)).

Parametry stref w kaflu liczy ta sama funkcja domenowa co analiza działki, więc
kliknięta cecha ma te same wartości co wynik analizy tej samej geometrii. Limity
i cache ustawiają zmienne `POG_TILE_*` (`backend/app/core/settings.py`).

Kolory, progi, jednostki, etykiety 13 ustawowych stref i wzory OUZ/OZS/OSDIS są
w jednym pliku `shared/pog-presentation.json`, czytanym przez frontend
(`lib/pogZones.ts`, `lib/pogThemes.ts`) i backend (`app/core/pog_presentation.py`,
raport PDF). Oba obrazy kopiują go z kontekstu budowania `shared`
(`additional_contexts` w `docker-compose.yml`). Decyzje: `docs/adr/ADR-007-pog-vector-tiles-and-shared-presentation.md`.

### Inspektor obiektu, agregaty stref i stan warstwy POG (BK-404–406)

- **Kliknięcie mapy nie uruchamia analizy.** Otwiera inspektor punktu, który
  natychmiast pokazuje z kafli wszystkie obiekty POG w punkcie (nakładające się
  strefy, OUZ/OZS/OSDIS — bez duplikatów z sąsiednich kafli): symbol, cztery
  parametry z jednostkami (`null` ≠ 0), profile po polsku, akt/status z plakietką projektu, uchwała, Dziennik Urzędowy, daty i odnośnik do karty aktu w Rejestrze Urbanistycznym; na przeglądzie krajowym (z0–z13) kliknięcie granicy gminy pokazuje akt i jego status.
  Pełną analizę działki uruchamia dopiero przycisk „Analizuj działkę w tym
  punkcie”. `Escape` zamyka panel i przywraca focus.
- `GET /api/v1/map/pog/states/{state_id}/features/{feature_id}` — szczegóły
  obiektu spoza kafla (pełna etykieta, nazwy profili, uchwała i urzędowy kod
  statusu aktu); `feature_id` to atrybut z kafla (z ukośnikami, kodowany jako
  `%2F`) albo `planning_feature:<id>`; ETag/304, `404`/`409`/`422`.
- `GET /api/v1/map/pog/states/{state_id}/summary?act_id=…` albo
  `?teryt=…&edition=binding|project` — struktura powierzchniowa stref aktu lub
  gminy (`area_sqkm`, `share_pct`, `zone_count`, `is_complete`, jawny mianownik,
  luka, nakładanie) policzona w EPSG:2180 **przy imporcie** (migracja `024`),
  bez obliczeń przestrzennych w HTTP; ETag/304. Brak granicy aktu daje
  `share_pct = null`, nie 100%. Wydanie opublikowane przed migracją `024`
  uzupełnia ponowny import jego artefaktu.
- Metadane stanu mają `coverage_areas[]` (zasięg i kompletność każdego aktu).
  Panel mapy pokazuje stan warstwy `loading | available | partial | no_coverage
  | error | stale` (niezależny od statusu prawnego), datę danych, przycisk
  „Ponów wczytanie warstwy” (zachowuje dotychczasowe dane) i stałą plakietkę
  „projekt / dane niewiążące”. Projekt ma też własny wzór na mapie
  (`style_version` `2026.10.14-1` w `shared/pog-presentation.json`; `overview_color` dla przeglądu krajowego).

Decyzje: `docs/adr/ADR-009-pog-inspector-area-summaries-layer-state.md`.

### Raport PDF v2 i deterministyczne mapy (BK-501–503)

`GET /report/{analysis_id}` (token dostępu: nagłówek `X-Analysis-Token` albo `?access_token=…`; bez zmian kontraktu: `application/pdf`,
`Content-Disposition: attachment; filename="raport_analizy_{id}.pdf"`, `404`
dla nieistniejącej analizy, `500` bez szczegółów WeasyPrint) buduje raport
**wyłącznie** z zapisanego snapshotu analizy i zamrożonego snapshotu map — nie
uruchamia analizy i nie pobiera żadnych źródeł ani WMS.

- Dziesięć sekcji w stałej kolejności: identyfikacja i geometria, podsumowanie,
  MPZP, POG + OUZ/OZS/OSDIS, środowisko, teren, infrastruktura/transport,
  jakość i kompletność, źródła/provenance, ograniczenia; załącznik A to
  mapowanie pól `AnalyzeResponse` (`docs/report/field-mapping.md`). Każda wartość
  jest oznaczona jako fakt źródłowy, wynik obliczenia, przybliżenie albo dane
  ręczne; `null` = „nie określono” (≠ 0), puste sekcje podają powód; brak
  scoringu i średnich parametrów stref.
- Pełne tabele: strefy MPZP (pole m², udział %, akt/wydanie), parametry z
  jednostkami i odsyłaczami `[E#]` do evidence uchwały (strona, segment, SHA-256
  dokumentu `[D#]`), sprzeczności z listą kandydatów; strefy POG, parametry i
  profile (wiersz na strefę), status aktu, osobne tabele OUZ, OZS i OSDIS.
- Mapy (działka, MPZP, POG w trybie tematycznym, ISOK/GDOŚ) są zamrażane przy
  zapisie analizy w `analyses.report_map_snapshot` (migracja `025`): geometrie
  EPSG:2180, kadr, podziałka, kolejność warstw, style z wersją, font, wydania i
  daty danych oraz hash semantyczny. Render lokalny (Pillow) na neutralnym tle
  albo na zapisanym artefakcie podkładu z SHA-256.
- Konfiguracja: `REPORT_MAP_POG_THEME` (`zones` | `intensity` |
  `building_coverage` | `height` | `biologically_active`, zamrażany z analizą),
  `REPORT_MAP_BASEMAP_ARTIFACT_DIR` (katalog `*.png` + `*.json` z `sha256`,
  `bbox` EPSG:2180, licencją i `allowed_for_report`; puste = neutralne tło).
  Usunięto `REPORT_MAP_BASEMAP_ENABLED`, `REPORT_MAP_WMS_*`,
  `REPORT_MAP_KIMPZP_OVERLAY_ENABLED`, `REPORT_MAP_KIUT_OVERLAY_ENABLED`.
- Szablon: `backend/app/templates/report.html`. Fixtures i mapy referencyjne:
  `backend/tests/fixtures/reports/` (odświeżenie:
  `python -m tests.fixtures.reports.build_fixtures --maps` w kontenerze).

Decyzje: `docs/adr/ADR-010-report-v2-and-deterministic-maps.md`; odbiór:
`docs/evaluation/results/bk-501-503-verification.md`.

### Macierz kompletności i świeżości oraz pakiet audytowy (BK-504, BK-505)

**Macierz jakości sekcji.** Dla każdej z 10 sekcji analizy (także pustej)
`AnalyzeResponse.section_quality` niesie: status według kontraktu źródła
(`available`, `partial`, `no_coverage`, `unavailable`, `error`, `unknown`,
`out_of_scope`, `awaiting_input` — brak pokrycia i błąd są odrębne), `source_id`
z katalogu albo kod powodu jego braku, `fetched_at` (czas pobrania, nie wejścia
aktu w życie), wydanie i wersję danych, flagę `manual_review_required`,
świeżość (`fresh` | `stale` | `unknown`), `policy_version` i `reason_codes`, a do
tego legendę i `matrix_sha256`. Ocenę wystawia `save_analysis` **raz**, z punktem
odniesienia `analyzed_at`, i zapisuje w `analyses.section_quality` (migracja
`026`); cache, API, PDF i eksport tylko ją czytają — historyczny stan nie zmienia
się z upływem czasu ani po zmianie polityki.

- **Świeżość zależy od źródła.** Reguła wieku (`freshness_policy`: `max_age_days`,
  `basis`, `rationale`) jest opcjonalnym polem wpisu w
  `docs/data_sources/catalog.yaml`. Źródło bez reguły ma świeżość `unknown` —
  **nie ma globalnego TTL**, a źródło z `expected_update_interval: "unknown"`
  nie może mieć reguły (walidator katalogu). Obecnie reguły (7 dni,
  `project_decision`) mają wyłącznie usługi na żywo `isok`, `gdos`, `nmt`,
  `nmt_wcs`. Czas z przyszłości, bez strefy albo brak czasu daje `unknown`.
- **Wiek na dzień eksportu to osobne ostrzeżenie** (tabela 8.3 PDF, blok „na dziś”
  w UI); nie zmienia zapisanej oceny ani `matrix_sha256`. Analizy sprzed migracji
  nie są uzupełniane — odczyt odtwarza macierz z `origin=reconstructed` (kod
  `LEGACY_QUALITY_RECONSTRUCTED`) i jej nie zapisuje.
- Zmiana kontraktu wyniku: `RESULT_CONTRACT_VERSION` ma `+quality-v1.0` (wyniki
  z cache sprzed zmiany nie są serwowane). Adaptery ULDK, KIMPZP, KIUT WMS i POG
  podają teraz `source_id` z katalogu.

**Pakiet audytowy.** `GET /report/{analysis_id}/audit.zip`
(token jak dla raportu PDF — nagłówek `X-Analysis-Token` albo `?access_token=…`; limit zapytań jak dla raportu PDF; `404` brak analizy, `413` limit
rozmiaru, `500` bez szczegółów) strumieniuje ZIP zbudowany wyłącznie z zapisanego
snapshotu: `analysis.json`, `sources.json`, `parcel.geojson`, dozwolone
`layers/*.geojson`, `README.md` (CRS, data analizy, znaczenie statusów) i
`manifest.json` (`schema_version`, nazwa, bajty i SHA-256 każdego pliku poza
manifestem, pominięte artefakty). Hash paczki jest poza archiwum:
nagłówek `X-Audit-Package-SHA256`. GeoJSON jest w EPSG:4326, obliczenia w
EPSG:2180 (opisane osobno). Wpisy są posortowane, mają stały znacznik czasu i
bezpieczne nazwy; w plikach nie ma czasu eksportu, więc ten sam snapshot w tej
samej wersji eksportera (`audit-exporter/1.1.0`) daje identyczne bajty.

- **Redystrybucja steruje dołączaniem.** `redistribution` w katalogu
  (`allowed` | `derived_only` | `forbidden` | `unconfirmed`, domyślnie
  `unconfirmed`): warstwa pochodna trafia do pakietu, gdy każde jej źródło ma
  `allowed` albo `derived_only`; surowe atrybuty (np. `pog.raw_attributes`) —
  tylko przy `allowed`. Zakaz (także źródło nieznane) zostawia w manifeście
  wyłącznie referencję, SHA-256 i powód; rejestr źródeł nadal opisuje źródło.
  Wartości w katalogu to ostrożna interpretacja pola `license` i wymagają
  potwierdzenia właściciela danych.
- **Limity** (`AUDIT_EXPORT_MAX_FILES` = 200, `AUDIT_EXPORT_MAX_FILE_BYTES` = 32 MiB,
  `AUDIT_EXPORT_MAX_TOTAL_BYTES` = 64 MiB) — przekroczenie kończy się `413`, nie
  okrojonym pakietem.
- **Weryfikacja offline** (tylko biblioteka standardowa Pythona 3; zmiana jednego
  bajtu jest wykrywana z nazwą pliku):

```bash
python3 backend/scripts/verify_audit_package.py analiza_123_pakiet_audytowy.zip \
  --package-sha256 <wartość nagłówka X-Audit-Package-SHA256>
```

- UI: `ResultPanel` pokazuje macierz z legendą (status ma tekst i znak, nie tylko
  kolor), `ReportDownloadButton` — drugi przycisk „Pobierz pakiet audytowy (ZIP)”
  z sumą SHA-256 paczki, porównywaną z sumą pobranych bajtów.

Decyzje: `docs/adr/ADR-011-section-quality-matrix-and-audit-package.md`; odbiór:
`docs/evaluation/results/bk-504-505-verification.md`.

### Akty MPZP z Rejestru Urbanistycznego, stan MPZP i sekcje stref (AU-101–AU-103)

- **Akty z dwóch kanałów.** Obok KIMPZP (akty w punktach działki, bez geometrii) backend odpytuje WFS Rejestru Urbanistycznego
  (`app-mpzp`, `source_id: mpzp_ru`) o akty z granicą, przecina je z działką **w EPSG:2180** (`intersection_area_sqm`, `intersection_pct`)
  i scala po numerze uchwały w `AnalyzeResponse.mpzp_acts[]` (numer, tytuł, daty, status prawny, link, udział działki, `sources: kimpzp|mpzp_ru`,
  zgodność kanałów, `manual_review_required`). Akt, który tylko dotyka obwiedni działki, jest odrzucany z diagnostyką; akty nie są strefami
  i RU nigdy nie zasila `vector_zones`. Przy kilku aktach bez rozstrzygnięcia zwracane są oba (reguła informacyjna `mpzp-act-precedence/1.2`,
  data wejścia w życie sama nie rozstrzyga, a uchylenie działa tylko w granicach aktu uchylającego) i `manual_review_required`; rozbieżność kanałów to ostrzeżenie `MPZP_CHANNEL_MISMATCH`.
  Gdy akty obejmują różne części działki, a jeden ma co najmniej 95% (próg roboczy), czytany jest jego tekst z widocznym zastrzeżeniem, że
  parametry nie dotyczą reszty działki (`mpzp-dominant-act/1.0`, ADR-036).
  UI pokazuje listę aktów z linkiem do uchwały i mapę granic aktów, raport PDF — tabele 3.6/3.7 i „Mapę 3a”, pakiet audytowy — warstwę
  `layers/mpzp_acts.geojson` (RU: `redistribution: allowed`).
- **Stan MPZP** (`AnalyzeResponse.mpzp_status`): rozłączne `available | ambiguous | no_match | no_coverage | unavailable | unknown` z `reason_code`,
  kanałami i źródłem rozstrzygającym. „Brak serwisu” → `no_coverage`, pusta odpowiedź działającej usługi → `no_match`, timeout/5xx → `unavailable`
  (nigdy `no_match`), dwa nierozstrzygnięte akty → `ambiguous`. Komunikaty UI, PDF i pakietu audytowego pochodzą z jednego modułu
  (`app/shared/mpzp_status_text.py`); wiersz macierzy jakości `mpzp` ma właściwe `source_id`.
- **Ustawienia kanału RU:** `RU_MPZP_ACTS_ENABLED` (domyślnie `true`; `false` = kanał nieodpytany, stan to odnotowuje), `RU_MPZP_TIMEOUT_SECONDS`
  (30), `RU_MPZP_MAX_RESPONSE_BYTES` (8 MiB). Migracje `033` (`analyses.mpzp_acts`) i `034` (`analyses.mpzp_status`), obie kolumny nullable — starsze
  analizy się nie uzupełniają, a wyniki o `MPZP_RESULT_SCHEMA_VERSION` < 3.0 nie są serwowane z cache.
- **Sekcje stref w uchwale (AU-102).** Parser rozwija zakresy symboli (`1KDZ-11KDZ`), rozpoznaje wprowadzenia „Ustalenia szczegółowe dla terenu…”
  i zdania wyznaczające strefę oraz zapisy opisowe kart terenu (`z podstawowym przeznaczeniem na…`, `możliwość lokalizacji…`). Brak sekcji ma jawny powód:
  `ZONE_NOT_IN_DOCUMENT` (symbol nie występuje w czytelnym tekście) albo `SCANNED_NO_OCR` (skan bez tekstu) — nigdy „brak ograniczeń”. Fetcher idzie za linkami
  stron BIP (dokument → karta → plik; do 2 skoków, ta sama witryna, walidacja SSRF). Pomiar: zbiór `backend/tests/fixtures/mpzp_live`
  (9 uchwał, 41 stref) i `python -m scripts.evaluate_mpzp_live`; **adnotacje przygotował asystent AI bez przeglądu człowieka, a zbiór nie jest ślepy**
  — zob. analizę przyczyn.

Decyzje: `docs/adr/ADR-020-mpzp-acts-ru-channel-precedence-and-state.md`, `docs/adr/ADR-021-mpzp-zone-section-detection.md`; analiza przyczyn:
`docs/evaluation/au-102-zone-section-causes.md`; odbiór: `docs/evaluation/au-101-103-verification.md`.

### Kompletność analizy, discovery POG i import POG (AU-104–AU-106)

- **Kompletność (AU-104).** `AnalyzeResponse.completeness` i `headline` zastępują sztywną plakietkę `partial`; `status` zostaje dla zgodności i wynika z kompletności. Migracja `035_completeness`
  (`analyses.completeness` JSONB, nullable; `result_contract_version` poszerzone do 128 znaków, a w `036_bdot10k_context` do 256), `COMPLETENESS_RESULT_SCHEMA_VERSION` 1.0 w sygnaturze cache, raport `report-v2/2026.10.12-1`, pakiet audytowy `audit-exporter/1.4.0`.
  Live smoke raportuje histogram brakujących sekcji i podstawę ustalenia MPZP. Decyzja: [ADR-022](docs/adr/ADR-022-definicja-complete-i-status-naglowkowy.md).
- **Discovery POG w RU (AU-105).** Cztery zapytania WFS z `bbox` kafla zamiast pętli „punkt × ~48 warstw WMS”: **4–5 żądań HTTP na analizę** (przed: 46–288), budżet `RU_POG_REQUEST_BUDGET` = 6 z alarmem
  `ru_pog.budget_exceeded` w `GET /health/upstream`, cache zapytań (typ, kafel) 24 h z deduplikacją, wyłącznik `RU_POG_DISCOVERY_ENABLED`. **Poprawiono błąd osi:** RU czyta `bbox` dla `EPSG:2180` w kolejności północ,wschód;
  poprzedni silnik odpytywał lustrzane współrzędne (na korpusie 9 fałszywych i 5 przeoczonych wyników `binding`). `POG_RESULT_SCHEMA_VERSION` 2.5. Decyzja i porównanie: [ADR-023](docs/adr/ADR-023-discovery-pog-ru-wfs-budzet-zadan.md).
- **Import POG (AU-106).** `--concurrency`, `--fresh`, `--no-resume`, `--progress-interval`; stderr z postępem, stdout z JSON, kody wyjścia 0/1/2/3; checkpoint `import_runs.checkpoint` i magazyn stron. Zob. [runbook](docs/operations/pog-import.md)
  i [ADR-024](docs/adr/ADR-024-import-pog-rownolegly-wznawianie-postep.md); odbiór wszystkich trzech zadań: [au-104-106-verification.md](docs/evaluation/au-104-106-verification.md).

### POG dla całej Polski: rejestr wersji aktów, import krajowy, mapa i analiza (ADR-026; issues #300, #258, #301, #335, #303)

- **Błąd modelu i jego poprawka.** Dotychczas aktywne było jedno wydanie POG na źródło, więc import gminy B ukrywał gminę A w analizie, kafelkach i inspektorze (test odtwarzający: `backend/tests/test_pog_multi_commune.py`,
  zapis czerwonego przebiegu w `docs/evaluation/results/pog-national/regression-before-fix.txt`). Teraz o widoczności decyduje **temporalny rejestr aktywnych wersji aktów** (`pog_registry_entries` nad rosnącymi numerami stanów
  `pog_registry_states`); wydanie jest rekordem audytowym przebiegu. Migracja **`037_pog_registry`** (obecny head) zamienia istniejące aktywne wydanie POG w pierwszy stan i przywraca akty ukryte przez dawny model; tabele mapy dla
  istniejących danych buduje `pog-map-rebuild` (`map_ready = false` do tego czasu).
- **Import i odświeżanie.** `pog-national` (wykaz RU → pliki GML aktów → rejestr; równolegle, wznawialnie, przyrostowo, z wycofywaniem aktów, które RU wycofało — bez kasowania historii), usługa `pog-sync` z blokadą przed dublami,
  kolejka zleceń i import „na żądanie” (analiza mówi o zleceniu wprost). Pomiar i kody przyczyn: [runbook](docs/operations/pog-import.md). `/health/imports` pokazuje stan, opóźnienie i kolejkę.
- **Analiza.** `pog.registry_state_id` i `pog.pinned_act_versions` (identyfikator i `content_hash` każdej użytej wersji aktu) odtwarzają raport i pakiet audytowy po późniejszych importach; cache analiz jest unieważniany zmianą
  aktów **gminy działki**, a nie importem innej gminy. `POG_RESULT_SCHEMA_VERSION` 2.7: strefy-okruchy styku (udział < 0,5% **i** pole < 1 m², progi `POG_SLIVER_MIN_PCT`/`POG_SLIVER_MIN_SQM`) są poza tabelą stref, zachowane w
  `pog.topological_slivers` z flagą i opisane w raporcie i w UI. `docs/report/field-mapping.md` odtworzony.
- **Mapa i pokrycie.** Kafle z krajowego stanu (zob. wyżej), przegląd statusów od z0, panel pokrycia importu i `GET /api/v1/coverage/pog`. Odbiór (komendy, liczby, zrzuty ekranu 1440×900 i 375×812):
  [pog-national-verification.md](docs/evaluation/pog-national-verification.md).
- **Nie zrobiono / do decyzji:** widok 3D zabudowy (z13), kafle granic gmin i powiatów, ortofotomapa i wyszukiwarka działek na mapie POG; Warszawa i Kraków nie mają bieżącego aktu POG w wykazie RU (2026-10-13);
  wartości „Proponowany” (redystrybucja kafli, parametry odświeżania, akt z wadą danych) — zob. ADR-026.

### Droga i zabudowa sąsiednia z BDOT10k (Task 23.1–23.3; BK-304, BK-305)

- **Źródło.** Paczki powiatowe BDOT10k (GML 3.2, EPSG:2180) importowane poleceniem z kroku 1b. Kanału EGiB/KIEG dla budynków **nie ma** (usługa jest WMS-only i zabrania automatycznego pobierania) —
  budynki pochodzą z `OT_BUBD_A`, więc wynik to „kontekst istniejącej zabudowy”, nie obrys ewidencyjny. Wydanie = powiat (`data_releases.scope_key`, migracja `036_bdot10k_context`).
- **Droga (`road_context`).** Odległość od poligonu działki do osi jezdni w EPSG:2180, promienie 25 → 500 m, relacja `intersects`/`touches`/`disjoint`, kategoria zarządzania i klasa drogi. Wynik **nie potwierdza prawnego dostępu do drogi publicznej**
  i nie zawiera takiego pola; to zdanie jest w API, UI, PDF i pakiecie audytowym.
- **Zabudowa (`neighbour_buildings`).** Budynki na działce i w buforach 50/100/200 m (liczba, pole, pokrycie, odległości, kondygnacje), bez nazw i właścicieli; budynek liczy się raz.
- **Statusy rozłączne:** `available`, `no_match` (nic w ograniczonym promieniu — nie dowód braku drogi), `no_coverage` (brak wydania dla obszaru), `unavailable` (błąd/limit), `unknown` (zapis sprzed sekcji).
- **Kontrakt:** `ROAD_RESULT_SCHEMA_VERSION` i `BUILDINGS_RESULT_SCHEMA_VERSION` 1.0 w sygnaturze cache, macierz jakości `quality-v1.1` (11 sekcji), kompletność `completeness/1.1` (transport i zabudowa w zakresie),
  raport `report-v2/2026.10.13-1`, pakiet audytowy `audit-exporter/1.5.0`. Ustawienia: `ROAD_CONTEXT_ENABLED`, `BUILDING_CONTEXT_ENABLED` (wyłączenie daje `unavailable`/`FEATURE_DISABLED`, nie brak obiektu).
- **Niezależna weryfikacja:** 30 działek korpusu porównano z pomiarem Shapely z `gml:posList` oraz z pomiarem GDAL (`backend/scripts/verify_bdot10k_with_gdal.py`; **nie QGIS**) — 30/30 zgodnych.

Decyzje i pozycje do potwierdzenia przez właściciela: [ADR-025](docs/adr/ADR-025-bdot10k-droga-i-zabudowa-sasiednia.md); odbiór: [bdot10k-road-buildings-verification.md](docs/evaluation/bdot10k-road-buildings-verification.md).

### Parametry geometrii, pliki z obrysem, teren złożony i dane ewidencyjne (AU-210–AU-212)

Szczegóły i decyzje: [ADR-031](docs/adr/ADR-031-teren-zlozony-pliki-obrysu-i-egib-nieosobowe.md); odbiór:
[`docs/evaluation/au210-212-verification.md`](docs/evaluation/au210-212-verification.md).

- **Parametry geometrii (AU-210).** `parcel.metrics` ma `length_m` i `width_m` (boki minimalnego prostokąta obrysu) oraz
  `shape_factor = 4·π·P / O²` (1 dla koła; O obejmuje otwory). `parcel.boundary` to numerowana tabela wierzchołków obrysu
  (EPSG:2180: x — wschód, y — północ; WGS84; długość odcinka do następnego) z adnotacją, że to wierzchołki obrysu ze źródła,
  a nie punkty graniczne z rejestru EGiB. Raport PDF: Tabela 1.2–1.3.
- **Pliki do pobrania (AU-210).** `GET /analyze/{id}/export/{gpx|csv|txt|kml|geojson}?crs=4326|2180` (token jak do raportu:
  nagłówek `X-Analysis-Token` albo `access_token`). GPX 1.1 i KML 2.2 są zdefiniowane tylko w WGS84, więc `crs=2180` dla nich to
  `422`; CSV, TXT i GeoJSON mają obie wersje. Pliki powstają ze snapshotu (bez odpytywania źródeł), są deterministyczne i trafiają
  do katalogu `exports/` pakietu audytowego razem z `exports/SHA256SUMS` — podlegają tej samej regule `redistribution` co
  `parcel.geojson`.

  ```bash
  curl -s -H "X-Analysis-Token: $TOKEN" -o obrys.gpx "http://localhost:8000/analyze/$ID/export/gpx"
  curl -s -H "X-Analysis-Token: $TOKEN" -o punkty_2180.csv "http://localhost:8000/analyze/$ID/export/csv?crs=2180"
  ```

- **Teren z kilku działek albo wielokąt (AU-211).** `POST /analyze` przyjmuje też `{"method": "parcels", "parcel_identifiers": [...]}`
  (2–20 działek) i `{"method": "polygon", "geometry": <GeoJSON Polygon/MultiPolygon w WGS84>, "label": "..."}` (≤ 500 wierzchołków).
  Teren ma do 100 ha; naruszenie limitu albo nieprawidłowy (np. samoprzecinający się) wielokąt to `422` z komunikatem, a nieznana
  działka w zestawie to `404` z jej identyfikatorem. Analiza liczy się na sumie geometrii, a `area_composition` rozbija wynik na
  działki składowe (pole, obwód, nakładanie, strefy MPZP i POG w każdej części). Klucz terenu to `MULTI-`/`POLY-` + SHA-256
  znormalizowanej geometrii w EPSG:2180 (migracja `041_area_analysis`). W interfejsie: zakładka „Teren” (lista działek albo
  rysowanie wielokąta na mapie). Raport PDF: Tabela 1.4.
- **Nieosobowe dane EGiB (AU-212).** Sekcja `egib` (powierzchnia urzędowa, użytki, klasy gleby per działka) czyta wyłącznie atrybuty
  z listy dozwolonej z powiatowych usług WFS; grupa rejestrowa, właściciele i inne dane osobowe nie są pobierane, zapisywane ani
  udostępniane. **Źródło ma status `contract_required`**: zbadane powiaty (Warszawa, Legnica) publikują kolumny bez wartości,
  więc sekcja zwraca `no_coverage` (`EGIB_CONTRACT_REQUIRED`) bez żadnego żądania do usług powiatów. Kontrakt kontroluje
  `python backend/scripts/probe_egib_contract.py`; opis: [`docs/data_sources/egib_contracts.md`](docs/data_sources/egib_contracts.md).

### Zakres P2: widok 3D, kontekst rynku, dostępność, pozwolenia, dodatkowe uwarunkowania i harmonogram importu (BK-801–BK-806)

Funkcje opcjonalne, poza rdzeniem oceny; nie zmieniają statusu analizy ani kompletności (decyzje: [ADR-032](docs/adr/ADR-032-widok-3d-i-konteksty-opcjonalne-p2.md),
[ADR-033](docs/adr/ADR-033-harmonogram-importu-krajowego.md)). Status źródła w katalogu decyduje o uruchomieniu: `production` — działa,
`research` — runtime odmawia, a sekcja pokazuje powód.

- **Widok 3D (BK-801)** — przełącznik 2D/3D w panelu mapy: ekstruzja stref wg `max_building_height_m` (od terenu, skala 1:1) na terenie
  NMT (`GET /api/v1/map/terrain/{z}/{x}/{y}.png`, kodowanie Terrarium, tylko gminy korpusu, z9–z13). Brak WebGL, NMT albo obszar
  poza korpusem zostawia mapę w 2D. Kontrakt NMT: [nmt_contracts.md](docs/data_sources/nmt_contracts.md), sekcja 4.
- **Rynek nieruchomości (BK-802)** — statystyki cen jednostkowych transakcji z RCN w jawnym oknie, promieniu i rodzaju (próba < 5
  ukrywa statystyki); to obserwacje, nie wycena. Kontrakt: [rcn_contracts.md](docs/data_sources/rcn_contracts.md).
- **Dostępność (BK-803)** — port `RouteProvider` i silnik grafowy; dostawca niepotwierdzony (`research`), więc w runtime sekcja jest
  niedostępna: [accessibility_research.md](docs/data_sources/accessibility_research.md).
- **Pozwolenia na budowę (BK-804)** — brak publicznego API (`research`): [building_permits.md](docs/data_sources/building_permits.md).
- **Dodatkowe uwarunkowania (BK-805)** — macierz ośmiu klas (włączone: hydrogeologia GZWP, lasy, nasłonecznienie):
  [additional_constraints.md](docs/data_sources/additional_constraints.md).
- **Harmonogram importu krajowego (BK-806)** — `docker compose --profile scheduler up -d import-scheduler`, panel `/operations`
  (klucz `ADMIN_API_KEYS`), wydania z wycofaniem i alerty: [operations/imports.md](docs/operations/imports.md). Odbiór:
  [bk-801-806-verification.md](docs/evaluation/bk-801-806-verification.md).

### Lokalny indeks podpowiedzi adresowych

Autocomplete korzysta z lokalnego PostgreSQL/PostGIS zasilanego oficjalnymi,
pełnymi i przyrostowymi paczkami słowników PRG Adresy / EMUiA GUGiK. Pierwszy
pełny import jest zadaniem utrzymaniowym i może pobierać duży wolumen danych:

```bash
docker compose --profile maintenance run --rm address-index-sync
```

Podczas developmentu można ograniczyć import do województwa, powiatu albo
gminy (TERYT ma odpowiednio 2, 4 albo 7 cyfr):

```bash
docker compose --profile maintenance run --rm address-index-sync \
  python -m app.modules.location.infrastructure.dictionary_import \
  sync --mode full --scope 14
```

Kolejne aktualizacje używają checkpointu `verId` poprzedniego wydania:

```bash
docker compose --profile maintenance run --rm address-index-sync \
  python -m app.modules.location.infrastructure.dictionary_import \
  sync --mode incremental --scope 14
```

Gotowość można sprawdzić przez
`GET /api/v1/search/addresses/status` albo polecenie `status`. Nowe wydanie jest
publikowane atomowo po kontroli jakości; w czasie importu API nadal czyta
poprzednie. Dopóki nie istnieje pierwsze wydanie, działa ograniczony fallback
UUG, który nie zapewnia pełnych sugestii dla krótkich prefiksów.

### Testy, jakość i łańcuch dostaw (AU-010)

**Backend.** `docker compose up` buduje obraz produkcyjny (`runtime`): zależności z `backend/requirements.lock`
(dokładne wersje i skróty SHA-256, instalacja z `--require-hashes`), bez `pytest`, `tests/` i `scripts/`.
Narzędzia testowe (`pytest`, `respx`, `pytest-cov`, `pytest-xdist`, `ruff`, `mypy`, `pip-audit`) są w `backend/requirements-dev.txt`
i trafiają wyłącznie do obrazu `test` (usługa `backend-test`, profil `test`):

```bash
docker compose --profile test run --rm backend-test pytest -m 'not docker_cli' --cov=app --cov-fail-under=80
docker compose --profile test run --rm --no-deps --entrypoint sh backend-test -c \
  'ruff check . && python scripts/check_mypy_baseline.py'
docker compose --profile test run --rm --no-deps --entrypoint sh backend-test -c \
  'pip-audit --require-hashes --disable-pip --ignore-vuln CVE-2026-137940 -r requirements.lock && pip-audit --require-hashes --disable-pip -r requirements-dev.txt'
```

Testy równolegle (`pytest-xdist`, jak w CI, gdzie działają 4 procesy) — każdy proces dostaje własną bazę sklonowaną ze
zmigrowanego szablonu i usuwaną po przebiegu (`backend/tests/xdist_support.py`). Lokalnie zalecane są 2 procesy (mniej pamięci;
obraz PostGIS jest emulowany na arm64):

```bash
docker compose --profile test run --rm backend-test pytest -n 2 --dist loadfile -m 'not docker_cli' --cov=app --cov-fail-under=80
```

Bez `-n` (także pojedyncze pliki) testy korzystają z bazy z `DATABASE_URL` jak dotąd. `FAILURE_INJECTION_OUT` działa tylko bez `-n`.
Po przerwaniu procesu przez `kill -9` mogą zostać bazy `xdist_*` — usuwa się je ręcznie albo razem z wolumenem.

Zależności zmienia się w `requirements.in` / `requirements-dev.in`, a lock generuje (kontener `python:3.13-slim`, `pip-tools >= 7`):
`pip-compile --generate-hashes --allow-unsafe --strip-extras --no-header --annotation-style=line requirements.in -o requirements.lock`
(polecenie dla pliku dev jest w nagłówku `requirements-dev.txt`). `mypy` obejmuje `app/modules/*`; znane zgłoszenia są w
`backend/mypy-baseline.txt`, a bramka odrzuca tylko NOWE (`python scripts/check_mypy_baseline.py --update` po świadomej zmianie).
Obrazy bazowe (`python`, `node`, `postgis`) są przypięte digestem; aktualizacje przypięć wykonuje się ręcznie (podatne wersje wykrywają `npm audit` i `pip-audit` w CI).

**Frontend** (Vitest, React Testing Library, ESLint, `npm audit`) — bez lokalnego Node.js, w obrazie testowym:

```bash
docker build --build-context shared=./shared --target test -t dzialki-frontend-test ./frontend
docker run --rm -e NEXT_PUBLIC_API_BASE_URL=http://localhost:8000 dzialki-frontend-test \
  sh -c 'npm audit --omit=dev --audit-level=high && npm run lint && npm run typecheck && npm run test:coverage && npm run build'
```

CI (`.github/workflows/ci.yml`) uruchamia te same bramki w trzech zadaniach: backend (build `runtime` i `test`, kontrola, że obraz
produkcyjny nie zawiera narzędzi testowych, `ruff`, `mypy`, `pip-audit`, testy równoległe z `--cov-fail-under=80`), powtarzalność buildu (dwa
buildy bez cache dają identyczną listę pakietów) i frontend (`npm audit --omit=dev --audit-level=high`, ESLint, `tsc`, testy, build).

### Punkt odniesienia BK-001

[Stan projektu na commicie `8418bdd`](docs/current_state.md) rozdziela funkcje
działające od planowanych i od niezacommitowanych zmian katalogu źródeł.
[Wyniki i ograniczenia pomiaru](docs/evaluation/results/baseline/README.md)
zawierają polecenia, logi, kody wyjścia oraz raporty coverage. Izolowany
pomiar dokładnego commita można odtworzyć poleceniem:

```bash
./scripts/capture_baseline.sh
```

Skrypt korzysta z `git archive`, osobnego projektu Compose i przykładowej
konfiguracji `.env.example`; nie kopiuje lokalnego `.env` ani zmian roboczych.

### Rzeczywisty korpus referencyjny BK-002

[Opis doboru, źródeł i odtwarzania offline](docs/evaluation/corpus.md) dokumentuje
30 rzeczywistych działek z oczekiwanymi wynikami domenowymi. Korpus jest
oddzielony od syntetycznych fixtures i można go sprawdzić bez sieci:

```bash
docker compose --profile test run --rm backend-test pytest tests/test_reference_corpus.py -q
```

### Ground truth i ewaluacja BK-003/BK-004

[Protokół niezależnego ground truth](docs/evaluation/ground_truth_protocol.md)
opisuje źródła, CRS, kolejność transformacji, tolerancje i drugą sesję dla 20%
próby. [Harness ewaluacyjny](docs/evaluation/harness.md) generuje komplet
raportów offline jednym poleceniem:

```bash
python3 backend/scripts/evaluate_reference_corpus.py \
  --corpus backend/tests/fixtures/reference_corpus/manifest.json \
  --output-dir docs/evaluation/results/reference-corpus \
  --mode offline \
  --fail-on-regression
```

### Live smoke i ewaluacja na żywych usługach (AU-011)

Testy offline (zamrożone odpowiedzi) nie wykrywają awarii widocznych dopiero na żywo — audyt 2026-10-05 znalazł 27% korpusu
z HTTP 500 mimo zielonego CI. Dlatego ten sam korpus 30 działek jest regularnie mierzony na działającym backendzie.

```bash
# Live smoke: POST /analyze dla całego korpusu (równoległość 3, Retry-After, limit 20/min); wymaga tylko `pip install httpx`
python3 backend/scripts/live_smoke_corpus.py --base-url http://localhost:8000 \
  --manifest backend/tests/fixtures/reference_corpus/manifest.json --concurrency 3 \
  --output docs/evaluation/results/live-smoke/$(date +%F).md

# Metryki pól względem ground truth na wynikach live, obok trybu offline (uruchamiaj w kontenerze: wymaga shapely i kodu aplikacji)
docker compose --profile test run --rm backend-test python scripts/evaluate_reference_corpus.py \
  --mode live --base-url http://backend:8000 --output-dir /tmp/reference-corpus-live
```

- **Raport** (`<data>.md` i `<data>.json`): histogram statusów HTTP i `status` analizy, kody błędów (`ErrorResponse.error`),
  czasy p50/p95, liczba stref MPZP i POG (brak sekcji to `—`, nie 0), liczba `complete`, tabela wszystkich 30 działek
  i sekcja **„Zmiany względem poprzedniego przebiegu”** (nowe regresje i naprawy względem najnowszego raportu JSON z tego samego
  katalogu albo wskazanego `--previous`; `--previous none` wyłącza porównanie). W raporcie nie ma tokenów dostępu.
- **Kod wyjścia:** `0` — brak odpowiedzi 5xx; `1` — jakakolwiek odpowiedź 5xx albo brak odpowiedzi (próg: 0); `2` — błąd
  użycia. `--fail-on-regression` dodaje `1` dla nowych regresji. HTTP 429 jest ponawiane po `Retry-After`, a 5xx — nigdy.
- **Tryb `--mode live` ewaluatora** oblicza te same metryki co tryb offline (identyfikacja działki, klasa i udział strefy,
  przecięcia ISOK/GDOŚ, kompletność pól, czasy), ale z odpowiedzi API, i zapisuje `offline-vs-live.{md,json}` — różnicę metryk
  i statusów sekcji per działka. Przypadek z HTTP ≠ 200 jest widoczny jako `failed`, a nie pomijany.
- **Cotygodniowy przebieg:** [`.github/workflows/live-smoke.yml`](.github/workflows/live-smoke.yml) (`workflow_dispatch` +
  poniedziałek 03:17 UTC; nie blokuje PR). Uruchamia stos w Actions, oba polecenia powyżej i zapisuje wynik jako artefakt
  przebiegu oraz podsumowanie zadania; niczego nie commituje — raport do śledzenia kopiujesz do
  `docs/evaluation/results/live-smoke/`.
- **Wynik z 2026-10-08:** [live-smoke/2026-10-08.md](docs/evaluation/results/live-smoke/2026-10-08.md) — 30/30 HTTP 200,
  0 odpowiedzi 5xx (audyt: 27% HTTP 500), wszystkie `partial`, strefy MPZP dla 4 działek, POG dla 0 (pusty import).
  Dowody AU-011: raport wyżej, skrypt `backend/scripts/live_smoke_corpus.py` i workflow
  [`live-smoke.yml`](.github/workflows/live-smoke.yml); osobna nota odbioru AU-011–013 nie została napisana. Decyzje o
  tokenach dostępu (AU-012): [ADR-019](docs/adr/ADR-019-expiring-access-tokens-and-key-rotation.md).

### Badania ilościowe BK-601–BK-603

Trzy badania działają offline na zamrożonych danych i zapisują komplet artefaktów
(JSON, CSV, Markdown, SVG, zamrożony manifest z hashami). Opis, wyniki, ograniczenia i
mapowanie na kryteria akceptacji: [odbiór BK-601–603](docs/evaluation/bk-601-603-verification.md).

```bash
# BK-601: poprawność na korpusie referencyjnym (pola, statusy, rejestr błędów, determinizm)
python3 backend/scripts/evaluate_reference_corpus.py --study --repeat 3

# BK-602: centroid vs pełne przecięcie (kontrole, granice z korpusu, symulacja)
python3 backend/scripts/compare_centroid_intersection.py \
  --output-dir docs/evaluation/results/centroid

# BK-603 / PV3-03: parser MPZP na anotowanym korpusie (korpus: backend/tests/fixtures/mpzp_evaluation);
# wyniki silnika w docs/evaluation/results/parser/<silnik>/, porównanie wielu silników w .../comparison/
python3 backend/scripts/evaluate_mpzp_parser.py --mode offline \
  --output-dir docs/evaluation/results/parser
```

Parser MPZP v3 (wariant C: rdzeń deterministyczny + ekstrakcja modelem językowym z weryfikacją
cytatu) jest przygotowywany w Epicu 20. Gotowe są: ewaluator wielosilnikowy z metryką `source_consistent`
(PV3-03), protokół i narzędzia nowego zbioru końcowego (PV3-02) oraz narzędzie spike’u modelu i
[ADR-012](docs/adr/ADR-012-mpzp-llm-extraction.md) (PV3-01, pomiar na żywo wykonany 2026-10-02; decyzja właściciela: GO, 2026-10-05).
Stan i polecenia: [odbiór PV3-01–03](docs/evaluation/pv3-01-03-verification.md).
Fundament parsera v3 (PV3-04–06): wspólna reguła symbolu strefy (do 40 znaków, jeden plik przypadków dla
API i UI), drzewo struktury dokumentu z blokami stref i resolver zakresu strefy, dostępny w ewaluatorze
jako silnik `v3` (`--engine legacy v3`); produkcja nadal używa trybu `legacy`. Stan, wyniki i ograniczenia:
[odbiór PV3-04–06](docs/evaluation/pv3-04-06-verification.md).
Silnik wartości liczbowych (PV3-07–09): jeden deterministyczny silnik oparty o leksykon
(`app/modules/planning/domain/quantity_*.py`, wersja parsera `mpzp-parser/3.0-det`) współdzielony przez
aplikację i ewaluator; warunki wartości (`conditional` ≠ `conflict`, API/PDF/paczka audytowa/UI pokazują
warunek) oraz skalibrowana pewność z artefaktem `backend/app/core/mpzp_confidence_calibration.json`
(pasma low/medium/high z zmierzonymi błędami, raport niezawodności w ewaluatorze). Rekalibracja po każdej
zmianie silnika: `python3 backend/scripts/calibrate_mpzp_confidence.py` (`--check` sprawdza zgodność).
Stan, liczby i ograniczenia: [odbiór PV3-07–09](docs/evaluation/pv3-07-09-verification.md),
[ADR-013](docs/adr/ADR-013-mpzp-quantity-engine-conditions-calibration.md).
Ścieżka modelu językowego (PV3-10/11): port `StructuredExtractionProvider` (`planning/application`), adapter
Gemini przez REST (`planning/infrastructure/llm`, wyłączony domyślnie: `MPZP_LLM_ENABLED=false`, klucz tylko
z `GEMINI_API_KEY`), kontrakt wyjścia z wersjonowaną instrukcją i schematem oraz usługa ekstrakcji bloków
stref; wynik modelu to wyłącznie kandydat do ręcznej weryfikacji, a w CI nie ma internetu ani klucza
(odtwarzanie złotych odpowiedzi). Stan i ograniczenia: [odbiór PV3-10/11](docs/evaluation/pv3-10-11-verification.md).
Tryb parsera (PV3-12–14): `MPZP_PARSER_MODE=legacy` (domyślny, bez zmian zachowania), `v3` (rdzeń
deterministyczny na blokach stref), `hybrid_shadow` (odpowiedź = `v3`, model liczony w tle do porównań) albo
`hybrid` (`v3` + kandydaci modelu po bramkach deterministycznych G1–G8, zawsze `ai_candidate`); tryby z modelem
wymagają `MPZP_LLM_ENABLED=true`, a niedostępny model daje wynik deterministyczny z ostrzeżeniem
`MPZP_LLM_UNAVAILABLE`. Odpowiedzi modelu są cache'owane w `mpzp_llm_extractions` (bez treści żądania); zapisy
poza retencją usuwa `docker compose exec backend python -m app.modules.planning purge-llm-cache`. Stan i
ograniczenia: [odbiór PV3-12–14](docs/evaluation/pv3-12-14-verification.md).
Limity, dane i bramka (PV3-15–17): twarde limity doby/miesiąca (`MPZP_LLM_DAILY_*`, `MPZP_LLM_MONTHLY_*`),
współbieżność, częstotliwość i budżet czasu; dostawca modelu jest **przetwarzającym** publiczny tekst aktu, nie
źródłem danych (do modelu nie trafiają identyfikator działki ani dane użytkownika); kill switch bez wdrożenia:
`docker compose exec backend touch /var/lib/dzialki/llm-disabled`. Skanowanie sekretów:
`python3 backend/scripts/secret_scan.py .`. Szczegóły: [ADR-014](docs/adr/ADR-014-llm-data-handling.md),
[odbiór PV3-15–17](docs/evaluation/pv3-15-17-verification.md).

Oznaczenie, monitoring i obsługa (PV3-18–20): wartość z modelu językowego jest w UI, raporcie PDF i pakiecie audytowym
(`audit-exporter/1.2.0`, blok `model_provenance`) **zawsze oznaczona** — „odczyt automatyczny (model językowy),
zweryfikowany z cytatem — wymaga potwierdzenia” — z cytatem, stroną, warunkami, modelem, wersją instrukcji i skrótem
odpowiedzi; wartość deterministyczna nigdy nie jest tak oznaczana, a odczyt nie jest interpretacją prawną. Z odpowiedzi
modelu pakiet audytowy niesie tylko skrót i zweryfikowany cytat (cytat zgodnie z `redistribution` źródła). `GET /health`
raportuje komponent `llm` (`ok`/`degraded`/`disabled`, nigdy „failed”, bez wpływu na gotowość), a model i prompt są
przypięte (`model_pin.json`): zmiana bez ponownej ewaluacji `--live` i wpisu w ADR jest wykrywana. Runbook (włączanie,
wyłączanie, limity, alarmy, kontrola dryfu, rotacja klucza, zmiana modelu) z wynikiem próby:
[`docs/operations/mpzp-llm.md`](docs/operations/mpzp-llm.md). Stan i ograniczenia: [odbiór PV3-18–20](docs/evaluation/pv3-18-20-verification.md).

```bash
curl -s http://localhost:8000/health                                  # components.llm: ok | degraded | disabled
python3 backend/scripts/check_llm_pin.py check                        # przypięcie vs ustawienia, kod, Compose, .env.example, ADR
python3 backend/scripts/check_llm_pin.py check --require-evaluation   # bramka wdrożeniowa (dziś kod 1: brak ewaluacji --live)
python3 backend/scripts/rehearse_llm_runbook.py                       # próba runbooka offline (14 kroków)
# RĘCZNIE, poza CI — wysyłają publiczny tekst aktów do dostawcy, kosztują, wymagają zgody i GEMINI_API_KEY:
python3 backend/scripts/check_llm_drift.py --confirm-public-text     # dryf: bieżące wyjścia vs zamrożone odtworzenie
python3 backend/scripts/evaluate_mpzp_parser.py --engine v3 hybrid --live --model gemini-3.8-flash \
  --llm-replay <katalog odpowiedzi> --output-dir docs/evaluation/results/<bieg>   # ponowna ewaluacja pary (model, prompt)
```

**Ograniczenia (stan 2026-10-05):** ścieżka modelu jest wyłączona domyślnie, a decyzja o włączeniu produkcyjnym nie została
podjęta (bramka jakości `NOT_DECIDABLE`); przypięta para `gemini-3.8-flash` + `mpzp-extraction/1` **nie ma ponownej
ewaluacji na zbiorze złotym**; progi alarmów to propozycja bez kalibracji na ruchu; zbiór ewaluacyjny BK-603 (21 próbek, 9
gmin) ma anotacje asystenta AI bez przeglądu człowieka, a silnik v3 był na nim rozwijany — wyniki są rozwojowe i nie są
gwarancją jakości.

Geometrie stref POG dla dokładnej części BK-602 zamraża ręcznie (z siecią, poza CI)
`backend/scripts/freeze_pog_zone_layers.py`.

### Reprodukcja wyników pracy i pakiet dowodowy (release candidate, #357)

[`docs/evidence/INDEX.md`](docs/evidence/INDEX.md) wiąże każdą grupę plików z `docs/evaluation/results/` z poleceniem, które ją wytworzyło, i trybem
(`offline` / `live` / `test` / `ręczny`); [`MANIFEST.sha256`](docs/evidence/MANIFEST.sha256) zawiera skrót SHA-256 każdego pliku wyników.

```bash
python3 backend/scripts/evidence_pack.py verify --strict   # skróty, kompletność indeksu, przypięte obrazy (Python 3.11+, bez sieci i Dockera)
# odtworzenie kluczowych tabel offline (obraz testowy backendu: shapely i kod aplikacji):
docker compose --profile test run --rm -v "$PWD:/repo:ro" -e REPO_ROOT=/repo -e PYTHONPATH=/repo/backend \
  --entrypoint python backend-test /repo/backend/scripts/evidence_pack.py reproduce
scripts/release_candidate.sh --out ./release-evidence       # raport wydania poza gitem; nie tworzy tagu ani wydania
```

Ograniczenia: wyniki `live` (żywe usługi) nie powtarzają się na żądanie; tabela parsera MPZP z BK-603 nie odtwarza się na bieżącym `HEAD` (silnik zmienił się po
zamrożeniu); inicjalizacja danych i czysty start `docker compose up` — [demo](docs/operations/demo.md). Procedura wydania, szkic notatki i decyzje
właściciela: [`RELEASE_PROCEDURE.md`](docs/evidence/RELEASE_PROCEDURE.md), [ADR-061](docs/adr/ADR-061-pakiet-dowodowy-wydania.md).

## Wymagania

- Docker
- Docker Compose

## Baza danych (PostgreSQL 16 + PostGIS 3.4)

Baza działa jako kontener `db` w sieci Docker. Backend łączy się z nią po hoście `db:5432` — **nie** przez `localhost`.

Dane są przechowywane w named volume `postgres_data`, a kafelki WMS w
`map_tile_cache`:

- `docker compose down` — zatrzymuje kontenery, **zachowuje** dane w wolumenie,
- `docker compose down -v` — zatrzymuje kontenery i **usuwa** wolumen wraz z danymi bazy.

### Debugowanie bazy (psql)

```bash
docker compose exec db psql -U app -d dzialki
```

Przykładowe zapytania kontrolne:

```sql
SELECT PostGIS_Version();
SELECT srid FROM spatial_ref_sys WHERE srid = 2180;
```

Port `5432` jest wystawiony wyłącznie na interfejsie loopback hosta (`127.0.0.1`)
w celach developerskich (klient DB, debug) — baza ma domyślne dane dostępowe i
nie jest widoczna w sieci. Kod aplikacji nie powinien używać `localhost:5432`
wewnątrz kontenera backendu.

### Uprawnienia kontenera backendu i cache analiz

Backend działa jako użytkownik `app`, nie `root`. Nowe wolumeny `map_tile_cache`
i `import_artifacts` dziedziczą właściciela z obrazu. Wolumeny utworzone przez
wcześniejszy obraz są własnością `root` i wymagają jednorazowej naprawy:

```bash
docker compose run --rm --user root --entrypoint chown backend \
  -R app:app /var/cache/dzialki /var/lib/dzialki
```

### Dostęp, limity i status analizy

- **Raport PDF, pakiet audytowy, dokument uchwały i wznowienie analizy** (`GET /report/{id}`,
  `GET /report/{id}/audit.zip`, `GET /analyze/{id}` (zapisana analiza ze snapshotu, #332),
  `GET /analyze/{id}/pending-document`, `POST /analyze/{id}/links`, `POST /analyze/resume`) wymagają tokenu dostępu (AU-012, [ADR-019](docs/adr/ADR-019-expiring-access-tokens-and-key-rotation.md)).
  Token (pole `access_token` odpowiedzi analizy, generowane przy każdej odpowiedzi — także z cache) ma postać
  `v2.<exp>.<kid>.<sig>`: HMAC-SHA256 po `analysis_id|exp`, **wygasa** (domyślnie po 30 dniach,
  `ACCESS_TOKEN_TTL_SECONDS`) i jest związany z jedną analizą. Zalecany nośnik to nagłówek `X-Analysis-Token` (interfejs
  wysyła go tak; nie trafia do logów ani `Referer`); raport, pakiet i dokument przyjmują też parametr `access_token`,
  `POST /analyze/resume` — pole `access_token` body. Brak, zły, cudzy lub **wygasły** token to zawsze `403` o tej samej
  treści, niezależnie od tego, czy analiza istnieje; `404`/`409` pojawiają się dopiero po poprawnym tokenie.
  `POST /analyze/{id}/links` (token w nagłówku; ciało opcjonalne `{"purpose": "download" | "share"}`) wydaje link do PDF i
  ZIP: `download` ważny 15 min (`ACCESS_TOKEN_DOWNLOAD_TTL_SECONDS`), `share` jak token analizy (30 dni); link nigdy nie
  przeżywa tokenu, z którego powstał. Odpowiedzi raportów i tokenów mają `Referrer-Policy: no-referrer` oraz
  `Cache-Control: private, no-store`, a w dzienniku dostępu uvicorna wartość to `access_token=***`. Tokeny w wersji
  sprzed AU-012 (bez terminu) nie są już akceptowane — wystarczy ponowić analizę.
  **Klucze:** `ACCESS_TOKEN_SECRETS=kid:sekret,kid2:sekret2|RRRR-MM-DD` (`openssl rand -hex 32`); pierwszy wpis
  podpisuje, kolejne tylko weryfikują — rotacja bez unieważniania linków: dopisz nowy klucz na początku, stary zostaw do
  końca okresu przejściowego (data po `|`), potem usuń. Pojedynczy `ACCESS_TOKEN_SECRET` działa jak klucz `default`; bez
  żadnego sekretu tokeny ważą do restartu backendu (a przy wielu workerach nie działają między nimi).
- **Akceptacja/odrzucenie rastrów** (`POST /api/v1/raster-assets/{id}/accept|reject`)
  wymaga nagłówka `X-Admin-Key`. Klucze konfiguruje `ADMIN_API_KEYS`
  (`operator:klucz,...`); operator w audycie pochodzi z klucza. Bez kluczy
  endpointy są wyłączone.
- **Limity zapytań** (429 + `Retry-After`): jeden limiter i jeden klucz klienta dla
  wszystkich endpointów publicznych, okno 60 s, osobny licznik na politykę.
  Domyślne progi (żądań/min na klienta): `POST /analyze` 20, z `force_refresh=true`
  5, raport i dokument 30, pokrycie KIUT 60, **kafle WMS i MVT 1200**
  (`RATE_LIMIT_TILES_PER_MINUTE`), `/geocode/suggest` 60, `/api/v1/search/addresses`
  30, pozostałe odczyty (metadane map, wydania POG, dokumenty aktów, sondy zdrowia,
  endpointy z kluczem administracyjnym) 300 (`RATE_LIMIT_DATA_PER_MINUTE`). Test
  `tests/test_rate_limit_coverage.py` pilnuje, że każda trasa z OpenAPI ma limiter i
  zwraca 429 z `Retry-After`. Limiter działa w procesie, więc przy N workerach
  efektywny limit rośnie N razy.
  **Kiedy włączać `X-Forwarded-For`:** domyślnie nagłówek jest ignorowany, a klientem
  jest adres połączenia — `docker-compose.yml` publikuje backend na `0.0.0.0:8000`
  bez proxy, więc nagłówek podaje sam klient i dałoby się nim obejść limit (pomiar z
  audytu: limit 5/min, rotacja nagłówka → 50/50 żądań przeszło; teraz co najwyżej 5).
  Włączaj go tylko za własnym reverse proxy, które dopisuje adres klienta, i tylko
  razem: `RATE_LIMIT_TRUST_FORWARDED_FOR=true`,
  `RATE_LIMIT_TRUSTED_PROXIES=<adres/sieć proxy widziana przez backend>` (CSV, np.
  `172.18.0.0/16`) i `TRUSTED_PROXY_COUNT=<liczba proxy przed backendem>`.
  Klientem jest wpis `X-Forwarded-For` liczony od końca o `TRUSTED_PROXY_COUNT`
  (wcześniejsze wpisy podaje klient), a gdy adres połączenia nie jest na liście
  zaufanych — nagłówek jest ignorowany. Klienci IPv6 są liczeni po prefiksie /64.
- **Jedna analiza na działkę (single-flight):** równoległe `POST /analyze` dla tej
  samej działki dają jedną analizę — pierwsze żądanie liczy, pozostałe czekają i
  dostają jej wynik (to samo `analysis_id`), również z `force_refresh=true`.
  Między workerami działa sesyjna blokada doradcza PostgreSQL. Gdy trwająca analiza
  tej samej działki nie skończy się w `ANALYSIS_SINGLEFLIGHT_WAIT_SECONDS` (240 s),
  oczekujące żądanie dostaje `503 ANALYSIS_IN_PROGRESS` z `Retry-After` — ponowienie
  trafia już w cache. Kolejka (`analysis_singleflight_waiters`) i liczniki
  (`analysis_singleflight.leader|wait|takeover|timeout`) są w `GET /health/upstream`
  (`X-Admin-Key`); log ma wpisy `singleflight=leader|wait`. Wyłącznik:
  `ANALYSIS_SINGLEFLIGHT_ENABLED=false`. Decyzje:
  [ADR-017](docs/adr/ADR-017-resume-token-rate-limit-and-single-flight.md).
- **Pomiar wydajności (BK-605, Task 27.2):** `REQUEST_TIMING_ENABLED=true` (domyślnie `false`) dodaje do odpowiedzi nagłówki `Server-Timing`
  (czas etapów analizy i raportu), `X-Upstream-Requests` i `X-Upstream-Trace` (żądania wychodzące per etap i host); ciało odpowiedzi
  (`AnalyzeResponse`) się nie zmienia. To nie jest system metryk z Task 25.4. Skrypt `backend/scripts/benchmark_analyze.py` mierzy `/analyze`,
  PDF i kafle MVT, a wyniki, warunki i ograniczenia są w `docs/evaluation/results/performance/README.md`. Nagłówki ujawniają nazwy hostów
  usług źródłowych — nie włączaj ich poza pomiarami.
- **Błędy API i `X-Request-ID`**: każda odpowiedź ma nagłówek `X-Request-ID`
  (poprawny identyfikator z żądania jest zachowany, inaczej UUID4), a błąd ma
  ciało `ErrorResponse` (`error`, `detail`, `request_id`) — także `500
  INTERNAL_ERROR`, który ma nagłówki CORS i nie zawiera stack trace. Ten sam
  `request_id` jest w logu serwera (`[request_id]` w każdym wpisie), więc kod
  zgłoszenia z interfejsu wystarcza do znalezienia przyczyny. Kody domenowe:
  `PARCEL_NOT_FOUND` (404), `UPSTREAM_UNAVAILABLE` (503),
  `UPSTREAM_INVALID_RESPONSE` (502), `PERSISTENCE_FAILED` (503, zapis wyniku
  odrzucony przez bazę). Liczniki odpowiedzi ULDK: `GET /health/upstream`
  (`X-Admin-Key`). Decyzje: [ADR-015](docs/adr/ADR-015-api-errors-request-id-and-text-column-policy.md).
- **Status analizy** (AU-104, [ADR-022](docs/adr/ADR-022-definicja-complete-i-status-naglowkowy.md)): `complete` ⇔ **wszystkie sekcje w zakresie analizy są sprawdzone**
  (`available` albo potwierdzone `no_match` dla MPZP); w przeciwnym razie `partial`. MPZP może być ustalone z aktu i dokumentu (`assignment_method=document_candidate`) — lokalny wektor stref jest wyższą jakością,
  nie warunkiem; symbol podany ręcznie, sprzeczne parametry i wektor niepokrywający całej działki nie są sprawdzeniem. Poza zakresem (jawnie wymienione): transport, uzbrojenie terenu (tylko podgląd KIUT) i relacja
  MPZP–POG przy `no_match`. Status prawny POG i ręczna weryfikacja nie obniżają kompletności (są w `completeness.notes` i w komunikacie). Odpowiedź niesie `completeness` (sekcje, stany, podstawa) i `headline`;
  UI pokazuje pasek kompletności, PDF — to samo na stronie 1. `partial` jest normą tam, gdzie POG nie ma pokrycia `available`.

Cache analiz obejmuje oba statusy: `complete` jest serwowany przez `ANALYSIS_CACHE_MAX_AGE_DAYS` dni (domyślnie 7), a
`partial` (oraz `complete` z awarią KIMPZP, ADR-078) przez **15 minut**; `waiting_for_user_input` nie jest cache'owany. Podpis cache obejmuje wersje danych z katalogu, ale
nie dane z usług na żywo (ISOK, GDOŚ, NMT), więc dłuższy TTL oznacza starsze dane o ryzyku.

### Reset bazy danych

```bash
docker compose down -v
docker compose up -d db
```

**Uwaga:** to usuwa wolumen `postgres_data`, czyli **wszystkie** dane w `dzialki`
(zapisane analizy). Nie rób tego bez potwierdzenia, jeśli baza deweloperska
zawiera dane, na których komuś zależy.

#### Baza utknęła w pośredniej rewizji / limit 1600 kolumn (BK-306)

Testy migracji/alembic (`backend/tests/test_alembic_integration.py`,
`test_migration_*.py`, `test_versioned_model.py`) wykonują `alembic
downgrade`/`upgrade`, żeby sprawdzić rollback. Od tej pory (BK-306) robią to
na jednorazowej bazie utworzonej z szablonu `template_postgis`
(`tests/conftest.py::_isolated_migration_database`), a nie na bazie
wskazanej przez `DATABASE_URL` — więc uruchamianie ich lokalnie nie powinno
już dotykać bazy aplikacji.

Jeśli mimo to trafisz na objawy sprzed tej zmiany — `alembic_version`
wskazuje starą rewizję (np. `014_utilities_preview` zamiast najnowszej) i/albo
zapytanie zwraca błąd w rodzaju `tables can have at most 1600 columns`
(PostgreSQL liczy do tego limitu też kolumny już usunięte — `attnum` nie jest
odzyskiwany po `ALTER TABLE ... DROP COLUMN`), to oznacza, że jakiś proces
(stara wersja testów, ręczny `alembic downgrade` na współdzielonej bazie)
zostawił bazę w złym stanie. Sprawdź stan:

```bash
docker compose exec db psql -U app -d dzialki -c "SELECT * FROM alembic_version;"
docker compose exec db psql -U app -d dzialki -c \
  "SELECT count(*) FILTER (WHERE attisdropped) AS dropped, max(attnum) AS max_attnum \
   FROM pg_attribute WHERE attrelid = 'pog_data'::regclass;"
```

Możliwe naprawy, od najmniej do najbardziej inwazyjnej — **zapytaj, zanim
wykonasz którąkolwiek na bazie z danymi, na których komuś zależy**:

1. **Dokończ migrację do head** (nie usuwa danych, jeśli limit kolumn nie
   został jeszcze przekroczony):
   ```bash
   docker compose exec backend alembic upgrade head
   ```
2. **Limit kolumn już przekroczony** (`upgrade head` sam rzuca
   `TooManyColumns`) — kolumn z usuniętymi (`attisdropped`) atrybutami nie da
   się „odzyskać” bez przepisania tabeli. Jedyne wyjście to migracja danych do
   nowej tabeli/bazy (`CREATE TABLE ... AS SELECT` z jawną listą żywych
   kolumn, albo `pg_dump --data-only` + `pg_restore` do świeżo zainicjowanej
   bazy na aktualnym `head`) — zrób to tylko po konsultacji z kimś, kto zna
   wagę danych w tej bazie.
3. **Baza jest tylko środowiskiem testowym bez ważnych danych** — najprościej
   zacząć od zera:
   ```bash
   docker compose down -v
   docker compose up -d db
   docker compose exec backend alembic upgrade head
   ```

## Struktura katalogów

```text
backend/    — API FastAPI, serwisy domenowe, modele, testy
frontend/   — aplikacja Next.js z mapą i panelem wyników
shared/     — artefakty wspólne dla obu obrazów (styl i legenda POG)
docs/       — dokumentacja techniczna (architektura: docs/architecture/, decyzje: docs/adr/)
scripts/    — pomiar punktu odniesienia (capture_baseline.sh); skrypty operacyjne backendu: backend/scripts/
.github/    — CI (ci.yml) oraz cotygodniowy live smoke (live-smoke.yml)
```

**Architektura i decyzje** (Task 8.4, #250): diagramy C4 (kontekst, kontenery, komponenty) i sekwencje pełnej analizy, błędu źródła, ręcznego wznowienia, ponownego PDF, pakietu audytowego oraz importu
są w [docs/architecture/](docs/architecture/README.md) (z legendą official/fallback i live/import/snapshot); decyzje przekrojowe — [ADR-048…056](docs/adr/ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md)
(hierarchia źródeł, CRS, statusy wyniku, wydania i provenance, POG multi-zone, MPZP wektor + dowód z dokumentu, odtwarzalny PDF, granica fakt/przybliżenie, wyjątki od granic modułów).

## Uwaga prawna

Analiza ma charakter **wyłącznie informacyjny** i nie stanowi oficjalnego dokumentu urzędowego ani podstawy do decyzji administracyjnych. Przed podjęciem decyzji inwestycyjnej należy zweryfikować dane w urzędach i u uprawnionych specjalistów.
