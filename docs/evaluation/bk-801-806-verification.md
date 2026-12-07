# BK-801 – BK-806 — protokół odbioru (2026-11-05)

Zakres (P2): widok 3D stref planu nad terenem NMT (BK-801), kontekst rynkowy z RCN (BK-802), dostępność POI/izochrony
(BK-803), pozwolenia na budowę (BK-804), macierz dodatkowych uwarunkowań (BK-805) i ciągły import krajowy z
harmonogramem (BK-806). Decyzje architektoniczne: [ADR-032](../adr/ADR-032-widok-3d-i-konteksty-opcjonalne-p2.md) i
[ADR-033](../adr/ADR-033-harmonogram-importu-krajowego.md). Kontrakty źródeł: [`rcn_contracts.md`](../data_sources/rcn_contracts.md),
[`nmt_contracts.md`](../data_sources/nmt_contracts.md) (sekcja 4), [`additional_constraints.md`](../data_sources/additional_constraints.md),
[`accessibility_research.md`](../data_sources/accessibility_research.md), [`building_permits.md`](../data_sources/building_permits.md).
Obsługa operacyjna: [`docs/operations/imports.md`](../operations/imports.md).

Stan wyjściowy: `main` na `e261f95`; wszystkie zmiany są **niezatwierdzone** (zgodnie z poleceniem: bez commitów i pushów).
Head Alembic po pracach: `044_import_scheduler` (nowe migracje `043_optional_contexts`, `044_import_scheduler`).

## Wynik w skrócie

| Zadanie | Wynik | Najważniejsze zastrzeżenie |
| --- | --- | --- |
| BK-801 widok 3D | **spełnione** na żywo (przeglądarka, kafle NMT, ekstruzja) | demonstracja tylko dla 7 gmin korpusu; wysokości NMT z REST `GetHByPointList`, bo WCS GRID1 nie działał 2026-11-04 |
| BK-802 rynek (RCN) | **spełnione**; kanał potwierdzony (WFS GUGiK, Dz.U. 2026 poz. 1094); **jedna jednostka wyniku: m²** (iteracja 2) | licencja/redystrybucja otwarta: `derived_only`; jednostka źródła różni się między powiatami (ha vs m²) i jest tylko śladem pochodzenia |
| BK-803 dostępność | **spełnione (iteracje 2–3)** — dostawca: BDOT10k (sieć dróg, ścieżki piesze, przystanki, funkcje budynków), izochrony i trasy pieszo/samochodem | wydania sprzed iteracji 3 wymagają ponownego importu paczki (uzupełnienie w miejscu); prędkości modelowe; nazwy przystanków nie są czytane; RSPO/GTFS nadal `research` |
| BK-804 pozwolenia | **spełnione (iteracja 2)** — pliki zbiorcze CSV GUNB (zgoda właściciela na pobranie i ocenę), import do PostgreSQL | plik nie rozróżnia pozwolenia/odmowy/uchylenia (`registered`); licencja GUNB nienazwana (`derived_only`) |
| BK-805 macierz 8 klas | **spełnione dla 6 z 8 klas** (hałas, powietrze, geologia, hydrogeologia, lasy, nasłonecznienie); `research`: osuwiska, gleby | żadna klasa bez potwierdzonego kontraktu nie jest włączona; powietrze to kontekst punktowy, hałas bywa `unavailable` przy zimnym starcie usługi |
| BK-806 import krajowy | **spełnione**: harmonogram, kolejka/dzierżawa/lock, checkpointy, backoff, limity, manifest atomowy z wycofaniem, panel, alerty, próba obciążeniowa | uruchomiono na żywo 5 partycji z 462, nie cały kraj (23 min dla importu pełnego — ADR-026) |

Zależność z treści zadań: „zakres P2 uruchamiać po bramce release BK-705”. Bramka BK-705 (release candidate) **nie została
sprawdzona jako zamknięta** — prace wykonano na wyraźne polecenie właściciela, a zmiany nie są wydane.

## Polecenia i bramki

Testy backendu w izolowanym projekcie compose (kod z drzewa roboczego, kopia repozytorium bez `.env`, własna baza PostGIS):

```bash
PROJ=<nazwa> backend-test-run pytest -m 'not docker_cli' -q -p no:cacheprovider --cov=app --cov-fail-under=80
```

Frontend (obraz z targetem `test`, bez zależności od hosta):

```bash
docker build --build-context shared=./shared --target test -t dzialki-frontend-test:bk80 ./frontend
docker run --rm dzialki-frontend-test:bk80 sh -c 'npm run typecheck && npm run lint && npm run test:coverage && npm run build'
```

Wyniki:

| Bramka | Wynik |
| --- | --- |
| Backend, pełny zestaw (`-m 'not docker_cli'`, `--cov-fail-under=80`) | **5693 passed, 1 failed, 3 deselected**; pokrycie **95,26%** (próg 80% spełniony), 13 min 23 s |
| Jedyny niepowodzenie: `test_analysis_singleflight.py::test_six_parallel_requests_for_a_new_parcel_run_one_analysis` | **flake czasowy, niezwiązany z P2**: token dostępu zawiera znacznik czasu w sekundach, a test porównuje go z tokenem wygenerowanym chwilę później (różnica na granicy sekundy); plik uruchomiony osobno: **13 passed** |
| Backend, poprzedni pełny przebieg (przed poprawką zapisu źródeł) | 5690 passed, 1 failed (`test_audit_e2e`: źródło RCN zapisane bez odpytania usługi — poprawione, patrz niżej) |
| `ruff check app tests scripts` | **All checks passed** (jedna nieużywana stała w `test_market.py` usunięta) |
| `scripts/check_mypy_baseline.py` | **brak nowych zgłoszeń** (17 znanych w bazie, 17 bieżących; cztery nowe `rowcount` w `scheduler_repository.py` naprawione rzutowaniem na `CursorResult`) |
| Frontend: `typecheck`, `lint`, `test:coverage`, `build` | **80 plików, 835 testów**, pokrycie 98,01% / 91,52% / 98,65% / 98,94% (instrukcje/gałęzie/funkcje/linie), `next build` z trasą `/operations` |
| Próba obciążeniowa (`-m load`, w pełnym zestawie) | 2 500 partycji, 84 cykle, maks. 60 żądań/min/host, 42,4 min czasu symulowanego |

Pokrycie nowych modułów (w pełnym przebiegu): `market` 95–99%, `terrain_tiles` 94–99%, `accessibility` 99%, `scheduler` 99%,
`scheduler_runners` 97%. Najsłabsze miejsca: `modules/imports/api/scheduler_cli.py` **28%** (CLI sprawdzone na żywo i przez testy
harmonogramu, ale bez osobnych testów wywołań wiersza poleceń), `services/optional_contexts.py` **69%** (gałęzie sieciowe `_market_sync` i obsługi
błędów sprawdzone na żywo, nie w testach jednostkowych) i `infrastructure/additional/hydrogeology.py` 85%.

Błędy wykryte przy odbiorze i naprawione: (1) `test_audit_e2e` — źródło `rcn_wfs` trafiało do rejestru źródeł zapisanej analizy także wtedy, gdy
kontekst rynku był wyłączony i usługa nie została odpytana; teraz jest zapisywane tylko po próbie odczytu (ta sama reguła co na liście
`sources` odpowiedzi); (2) runner partycji i panel — patrz sekcja BK-806.

## BK-801 — widok 3D

* Kafle `raster-dem` kodowania Terrarium (`R·256 + G + B/256 − 32768`) serwuje `GET /api/v1/map/terrain/{z}/{x}/{y}.png`; metadane
  (źródło, wydanie, licencja, próbkowanie, gminy demonstracji) zwraca `GET /api/v1/map/terrain/metadata`. Kafle z 21×21 próbek
  NMT próbkowanych bilinearnie do 256 px, z=9–13, cache dyskowy przypięty do wydania i budżet pobrań.
* Poza gminami korpusu kafel zwraca 404, a UI pozostaje w 2D z komunikatem. Brak WebGL, błąd metadanych i brak kafli NMT mają osobne
  komunikaty; widok wraca do 2D bez utraty wybranej działki, motywu i filtra.
* Ekstruzja: `max_building_height_m` ≥ 0 jest wysokością względną w skali 1:1; **brak parametru nie jest 0 m** (strefa nie jest
  wyciągana, ma przerywany obrys). Wyrażenie stylu sprawdzono ewaluatorem specyfikacji — to wykryło błąd `to-number(null) = 0`,
  poprawiony przez `typeof == "number"`.
* Skala pionowa i etykieta wizualizacji są stale widoczne; panel „Źródła i wersje danych widoku 3D” podaje NMT, wydanie kafli,
  stan POG i zakres demonstracji.

Żywa weryfikacja (osobny projekt compose `bk80live`, klon wolumenu z importem krajowym POG, backend na 127.0.0.1:18000):

* kafel PNG 75 922 B; drugi odczyt z cache; poza obszarem demonstracji 404;
* wysokości z kafla zgodne z `GetHByXY` NMT z dokładnością do 0,6 m;
* przeglądarka: ekstruzja widoczna, suwaki pochylenia (0–75°) i przewyższenia (×1–×3), „Resetuj widok” i „Wróć do 2D” zachowują
  działkę, motyw „height” i filtr „binding”; żądania kafli DEM kończą się 200.

Ograniczenie: usługa WCS GRID1 NMT nie działała 2026-11-04, dlatego kafle liczone są z REST `GetHByPointList` (adres do ~7 000 znaków,
współrzędne całkowite, porcjowanie po długości adresu). Układ wysokości (`vertical_datum`) usługa nie podaje — UI pokazuje to wprost.

## BK-802 — rynek (RCN)

* Kanał: `https://mapy.geoportal.gov.pl/wss/service/rcn` (WFS GUGiK; Dz.U. 2026 poz. 1094, zał. 2), warstwy `dzialki`, `budynki`,
  `lokale`, `powiaty`. Serwer ignoruje `PROPERTYNAME`, więc adapter przepuszcza wyłącznie pola z listy dozwolonych (dane osobowe
  nigdy nie trafiają do wyniku — test `no_personal_data`).
* Filtry: okno czasowe (data dokumentu), promień, rodzaj nieruchomości. Deduplikacja po sygnaturze nieruchomości i ostatniej wersji.
  Cena jednostkowa tylko dla udziału 1/1 z własnością i poprawnym mianownikiem (grunt: powierzchnia gruntu; lokal: powierzchnia użytkowa).
  Mediana i kwartyle metodą typu 7; **próba < 5 ukrywa statystyki**; wynik nie jest wyceną.
* Znaleziona na żywo cecha źródła: jednostka powierzchni gruntu zależy od powiatu (Kraków i Pisz: hektary, Legnica: m²) — dopasowanie
  jednostki z geometrii (`infer_area_unit`) z ostrzeżeniem w odpowiedzi; zamrożona próbka Legnicy w testach.
* Pokrycie = liczba trafień z filtrem TERYT (`ms:powiaty` nie jest miarą pokrycia).

| Działka | Zapytanie domyślne (1 000 m, 24 mies.) | Komentarz |
| --- | --- | --- |
| Kraków `126105_9.0001.311` | 4 transakcje, 0 z ceną → statystyki ukryte | wszystkie udziały częściowe |
| Pisz `281603_4.0001.443` | 14 transakcji, 5 wolnego rynku, 0 z ceną → ukryte | 7 `sprzedazBezprzetargowa` poza wolnym rynkiem |
| Legnica `026201_1.0010.519` | 18 transakcji, 17 wolnego rynku, 0 z ceną → ukryte | jednostka m² wykryta z geometrii |

Ścieżka statystyk na żywych danych (Kraków, promień 2 000 m, 36 mies., [dowód](results/bk-801-806/rcn-live-statistics-2026-11-05.txt)):
125 transakcji, 104 wolnego rynku, **20 z ceną**, mediana 3 578 PLN/m², Q1 500, Q3 10 837 — bardzo szeroki rozrzut (różne przeznaczenia
gruntów), co potwierdza, że wynik nie może być odczytywany jako wycena. Promień 5 000 m daje `MARKET_RESULT_LIMIT_EXCEEDED` (limit 3 000 obiektów),
czyli bez cichego obcinania.

## BK-803 i BK-804 — kanały niepotwierdzone

* BK-803: port `RouteProvider`/`PoiProvider`, silnik grafowy (Dijkstra, profile pieszo i samochodem) i izochrony z wersjami
  sieci/POI/profilu są zaimplementowane i testowane na grafie syntetycznym. `build_route_provider` **odmawia** uruchomienia bez
  potwierdzonego dostawcy w katalogu (`ACCESSIBILITY_CONTRACT_NOT_CONFIRMED`); nie powstaje okrąg udający izochronę. Raport:
  [`accessibility_research.md`](../data_sources/accessibility_research.md).
* BK-804: adapter odmawia uruchomienia bez potwierdzonego API (`PERMITS_CONTRACT_NOT_CONFIRMED`); dopasowania po adresie byłyby
  wyłącznie kandydatami. Raport z rozstrzygnięciem i listą tego, co odblokuje integrację: [`building_permits.md`](../data_sources/building_permits.md).
  Zbiorcze pliki CSV GUNB **nie zostały pobrane** — pobieranie wymaga osobnej zgody właściciela.
* Na żywo (Kraków, Pisz, Legnica): oba konteksty zwracają `unavailable` z kodem przyczyny, linkiem do raportu i w PDF.

## BK-805 — macierz dodatkowych uwarunkowań

Macierz ma 8 klas; włączona jest tylko klasa z potwierdzonym kontraktem.

| Klasa | Status | Podstawa |
| --- | --- | --- |
| hydrogeologia | włączona | WFS PIG-PIB GZWP (przecięcie wielokątów; w Pisz: 216 Sandr Kurpie, 100% działki) |
| lasy | włączona | z `land_cover` (BDOT10k); bez aktywnego wydania → `no_coverage` |
| nasłonecznienie | włączona | model NOAA (równonoc/przesilenia, nachylenie i ekspozycja z NMT), wersja modelu w wyniku |
| hałas, jakość powietrza, geologia, gleby, osuwiska | `research` | brak potwierdzonego kanału (np. GDOŚ WMS udostępnia 10 warstw ochrony przyrody); WMS to tylko podgląd |

Żywe wyniki per działka: [live-analyses-2026-11-04.json](results/bk-801-806/live-analyses-2026-11-04.json). Hydrogeologia: Pisz `available`,
Kraków i Legnica `no_match` (brak przecięcia ≠ brak danych — rozróżnione w odpowiedzi).

## BK-806 — import krajowy

* Tabele `import_partitions`, `import_release_manifests`, `import_alert_state` (migracja `044`). Claim: `UPDATE … FOR UPDATE SKIP LOCKED`
  + `pg_try_advisory_xact_lock` na parę źródło+TERYT; dzierżawa z wygaśnięciem i przejęciem; checkpoint wznawia przerwany przebieg.
* Backoff 60 s·2ⁿ do 6 h z deterministycznym jitterem ±10%; limity na host (60 żądań/min) i budżet pobierania (200 kB/min); wady danych
  (`qa_*`, `gml_*`, `contract_*`) blokują partycję zamiast ponawiać.
* Manifest wydania aktywny tylko, gdy wszystkie oczekiwane partycje zakończyły się sukcesem (etapy pilotaż → region → kraj);
  wycofanie przywraca poprzednie kompletne wydanie, historia nic nie kasuje; raporty zapisane przed wdrożeniem pozostają czytelne.
* Alerty: tylko przy zmianie stanu lub odcisku (fingerprint) oraz przypomnienia; adres webhooka nigdy nie trafia do logów.
* Panel `/operations` i API `GET /api/v1/operations/imports`, `POST …/publish`, `POST …/rollback` wyłącznie z kluczem administracyjnym.
* Próba obciążeniowa (`-m load`, zamrożone dane lokalne): 2 500 partycji, 84 cykle, maks. 60 żądań/min na hosta, 42,4 min czasu symulowanego.

Weryfikacja na żywo (klon bazy po imporcie krajowym POG; CLI `python -m app.modules.imports scheduler …`):

* `seed` zapisał 462 partycje z katalogu Rejestru Urbanistycznego; `run` wykonał 5 rzeczywistych partycji (020101, 020102, 020105,
  020106, 020201) potokiem krajowym; manifest pilotażowy #1 opublikowany jako aktywny (4/4);
* alert zdrowia otwarty raz (pokrycie 1,08% < 90%), kolejne cykle bez spamu; świeżość „w terminie”;
* panel w przeglądarce pokazuje pokrycie 1,1% (5 z 462), stany partycji, świeżość i opóźnienie, nieudane przebiegi, liczności, otwarty
  alert z przyczyną, aktywne wydanie i historię;
* publikacja etapu „kraj” przy 5 z 462 partycji zapisała wydanie #2 jako **niepełne i nieaktywne** (aktywne zostało #1; baza: `partial`,
  `is_active = f`); wycofanie wymaga dwukrokowego potwierdzenia i kończy się komunikatem „Brak wcześniejszego kompletnego wydania, do którego
  można wrócić” (HTTP 409), bo jedynym kompletnym wydaniem jest aktywne #1.

Znalezione i poprawione przy odbiorze: runner partycji zgłaszał zawsze `0 B` i pomijał akty niezmienione, więc dashboard pokazywał
„Obiektów: 0; pobrano: 0 B”, a budżet pobierania nie widział rzeczywistych bajtów. Teraz liczność to akty przetworzone + niezmienione,
a bajty pochodzą z pomiaru potoku (testy `test_pog_runner_*`). Panel pokazuje też przyczynę otwartego alertu (pokrycie, liczba partycji z błędem).
Partycje z żywego uruchomienia były niezmienione względem klonu, dlatego 0 B pobranych jest tam poprawne. Po poprawce kolejna partycja
(`020302`, uruchomiona przez CLI) zapisała `item_count = 1` (jeden akt niezmieniony) i `0 B`, a panel w przeglądarce pokazał
„Akty w partycjach: 1; pobrano: 0 B” oraz alert „pokrycie 1,3% z 462 partycji; partycje z błędem: 0” bez ponownej wysyłki alertu
([dashboard](results/bk-801-806/operations-dashboard-live-2026-11-05.json)).

## Iteracja 2 (2026-11-05): dostawcy rządowi i m²

Polecenie właściciela: sprowadzić powierzchnie RCN do m², znaleźć dostawców (najlepiej rządowych) dla BK-803/804 i wypełnić je e2e, pobrać i ocenić pliki CSV,
dobrać źródła dla klas `research` w BK-805 oraz opisać rozwiązanie importu krajowego. Decyzje: [ADR-034](../adr/ADR-034-dostawcy-p2-zrodla-rzadowe.md).

### BK-802 — m²

Jednostka źródła (ha/m2) jest ustalana z geometrii odpowiedzi i zaraz po tym wszystkie powierzchnie są w m². Wynik niesie `area_unit: "m2"`, `source_area_units`
(ślad), `median_area_sqm` (ukryta razem ze statystykami) i ostrzeżenie „przeliczono na m²”. Testy: ten sam grunt zapisany w ha i w m² daje identyczne ceny i
powierzchnię; snapshot 1.0 nadal się wczytuje. Na żywo: Kraków (ha) i Pisz (ha) → `area_unit: m2`.

### BK-804 — pliki CSV GUNB

Pobrano `wynik_malopolskie.zip` (35 824 918 B) i `wynik_zgloszenia_2022_up.zip` (26 189 594 B) do osobnych katalogów; analiza wyłącznie agregatów. Ustalenia i
rozbieżności z opisem GUNB (separator `;`, brak statusu rozstrzygnięcia, dane osobowe w 46% i 99% wierszy) — [building_permits.md](../data_sources/building_permits.md).
Import na żywo: `woj-12` 524 974 rekordy (997 powtórzeń scalonych, 234 odrzucone) w 23,3 s; `zgl-2022-up` 942 949 rekordów w 31,8 s. Analiza centrum Krakowa:
`permits` `available`, 11 dokumentów po numerze działki, jawnie niezaimportowany `zgl-2016-2021`; Pisz: `no_coverage` (`woj-28` nie zaimportowano).

### BK-803 — BDOT10k

Pomiar sieci (centrum Krakowa, 2 774 końców osi): 92,7% wspólne węzły, 0,2% T-skrzyżowania bez węzła, 7,1% końce ślepe. Znalezione i naprawione przy odbiorze: trasa
0 s / 0 m, gdy start i cel przyciągnęły się do tego samego węzła (teraz odcinki dojścia wchodzą do czasu, długości i budżetu izochron); konstrukcja izochrony dojazdu
15 min trwała 5,3–23 s (po uproszczeniu 1,8 s). Na żywo (Kraków): izochrony pieszo 5/10/15 min = 0,12 / 0,62 / 1,54 km², samochodem 5,1 / 26,9 / 66,5 km², 9 tras do
punktów usług na tryb; Pisz: `no_coverage` (brak wydania BDOT10k).

### BK-805 — nowe klasy

* **Hałas** (Ekoportal WFS): na żywo Pisz — klasy Lden 60–64 dB (4,5% działki) i 55–59 dB (9,7%); warstwa głównych dróg ma zimny start 35 s (po rozgrzaniu 8–9 s), więc
  zimne zapytania kończą się `unavailable` (nigdy „brak przecięcia”); wspólny termin 40 s.
* **Geologia** (atlas PIG-PIB): na żywo centrum Krakowa — Atlas Krakowa I04: seria gruntów „antropogeniczne, nierozdzielone” (QhA) 100% działki, warunki budowlane
  „ograniczone”, woda >5 m p.p.t. (91%) i 2–5 m (9%); Pisz: `no_coverage`. Znaleziony i naprawiony błąd: wielokąt działki w adresie GET dawał HTTP 404 serwera
  (filtr jest teraz obwiednią, a przecięcie liczone lokalnie).
* **Jakość powietrza** (GIOŚ): trzy najbliższe stacje w Krakowie (0,91 / 3,7 / 5,06 km, indeks „Dobry”); Pisz: brak stacji w 25 km (`no_match`, nie czyste powietrze).
* **Osuwiska i gleby** — `research`: SOPO udostępnia tylko WMS (`query` wyłączone), EGiB bez wartości, KIEG tylko WMS ([additional_constraints.md](../data_sources/additional_constraints.md)).

Dowody: [`live-analyses-2026-11-05-iteration2.json`](results/bk-801-806/live-analyses-2026-11-05-iteration2.json).

### Odbiór iteracji 2

| Bramka | Wynik |
| --- | --- |
| Backend (`pytest -m 'not docker_cli' --cov=app`, kontener, PostGIS) | **5777 passed**, 3 deselected, pokrycie **95,07%** (próg 80%) |
| `ruff check app tests scripts` | bez uwag |
| `scripts/check_mypy_baseline.py` | brak nowych zgłoszeń (17 znanych) |
| Frontend (`typecheck`, `lint`, `test:coverage`, `build`) | 80 plików / **845 testów**, pokrycie 98,0 / 91,6 / 98,67 / 98,95 (instrukcje/gałęzie/funkcje/linie), build z trasą `/operations` |
| Dokumentacja generowana | `docs/report/field-mapping.md` odtworzony w obrazie backendu (test synchronizacji przechodzi) |

Uwagi: pierwsze uruchomienia zawierały realne błędy znalezione przez odbiór (zob. sekcje wyżej) — brak odtworzenia centrum Krakowa w testach wymusił dobór
działki testowej dla hałasu (pasma 10–30 m); test `test_section_quality` pilnuje zbioru źródeł z regułą świeżości, więc `gunb_rwdz` nie dostał reguły TTL
(sekcja pozwoleń jest poza macierzą jakości). Test `SearchPanel` „21. działki” przekracza 5 s tylko, gdy maszyna jest obciążona innymi bramkami (przeszedł osobno).

### Iteracja 3 (2026-11-06): rekomendacje przyjęte przez właściciela

Polecenie: „zdaję się na twoje rekomendacje — zaimplementuj zmiany”. Zrobione: import przystanków i ścieżek pieszych BDOT10k (migracja 046), przystanki i ścieżki w
dostępności, harmonogram dla `gunb_rwdz` i `bdot10k` z osobnymi okresami odświeżania, cache hałasu z dokańczaniem w tle, szkice wniosków o dane
(plik `docs/data_sources/wnioski-o-dane.md` zaginął przed commitem — do ponownego przygotowania; nic nie wysłano).

* **Import klas sieci.** Paczka Kraków: 21 893 ścieżek i 1 754 przystanki (5 lądowisk pominięte jako `not_a_stop`); nazwa przystanku nie jest czytana (polityka braku tekstu wolnego).
  Wydanie zaimportowane przed zmianą jest uzupełniane w miejscu (ta sama paczka → `network_backfilled: 1`, bez nowej etykiety wydania, więc zamrożone oczekiwania etykiet nie zmieniły się).
* **Łączność ścieżek** (pomiar, centrum Krakowa, 1 802 końców): 76% spotyka koniec innej ścieżki, 2% koniec drogi, 13% leży na wnętrzu drogi — stąd dzielenie odcinków w punktach T
  (≤ 0,5 m; odcinki ponad/pod powierzchnią nie są dzielone). Ten sam punkt: izochrona piesza 5/10/15 min 0,147 / 0,777 / 1,795 km² ze ścieżkami wobec 0,139 / 0,682 / 1,607 km² bez nich.
* **Wydajność:** cache listy sąsiedztwa i węzłów per tryb w silniku; ładowanie sieci 3,8 s, cała dostępność ok. 9 s (wobec 4,5 s bez ścieżek).
* **Na żywo (analiza centrum Krakowa, snapshot z bazy):** trzy przystanki autobusowe/tramwajowe w 291 / 292 / 361 m linii prostej → 4,4–6,0 min pieszo i 1,3–1,5 min samochodem;
  ostrzeżenie „przystanki niepoliczone” zniknęło ([live-accessibility-stops-2026-11-06.json](results/bk-801-806/live-accessibility-stops-2026-11-06.json)).
* **Harmonogram na żywo** ([live-scheduler-gunb-bdot-2026-11-06.txt](results/bk-801-806/live-scheduler-gunb-bdot-2026-11-06.txt)): seed 18 plików GUNB i 380 powiatów BDOT10k z katalogu;
  awaria sieci → `download_transport` z backoffem i otwarciem alertów, po ponowieniu `woj-04` (230 612 rekordów, 15,9 MB) i alert `recovered`; ten sam plik → 0 B.
* **Cache hałasu:** zapytanie jest obwiednią działki rozszerzoną do siatki 250 m (sąsiednie działki dzielą wpis), TTL 7 dni, limit 64 MB; warstwa, która nie zdążyła przed terminem 40 s,
  dokańcza się w tle i zapisuje wynik — kolejna analiza tego obszaru nie czeka. Zimny start warstwy głównych dróg (35 s) nadal bywa `unavailable` przy pierwszym zapytaniu.
* **Czego nie zrobiono:** wniosków o dane nie wysłano (wymagają danych i podpisu właściciela); pełnego importu 18 plików GUNB ani 380 paczek BDOT10k nie uruchamiano (tempo i budżet
  pobierania ustala harmonogram); przebiegu `bdot10k` w harmonogramie nie uruchamiano na żywo (jeden powiat zaimportowano poleceniem).
* Uwaga środowiskowa: maszyna testowa usypiała się w trakcie żywych przebiegów (zegar przeskakiwał o godziny), co zerwało dwa połączenia curl; wynik analizy odczytano z zapisanego snapshotu.

### Odbiór iteracji 3

| Bramka | Wynik |
| --- | --- |
| Backend (`pytest -m 'not docker_cli' --cov=app`, kontener, PostGIS) | **5807 passed**, 3 deselected; pokrycie **95%** (38 381 instrukcji, 1 890 niepokrytych; próg 80%) |
| `ruff check .` | All checks passed |
| `scripts/check_mypy_baseline.py` | brak nowych zgłoszeń (17 znanych, 17 bieżących) |
| Frontend (`typecheck`, `lint`, `test:coverage`, `build`) | 80 plików / **846 testów**, pokrycie 98 / 91,57 / 98,67 / 98,95 (instrukcje/gałęzie/funkcje/linie), `next build` bez błędów |

Przebieg backendu wykonano na czterech równoległych shardach (po ok. 1 450 testów, każdy z własną bazą PostGIS, zestaw plików rozdzielony zachłannie według liczby testów);
dane pokrycia z shardów połączono poleceniem `coverage combine`, więc liczba pokrycia dotyczy całego zestawu, a nie pojedynczego shardu.

Co wykrył pełny przebieg przed odbiorem:

* **Naruszenie architektury (realne, naprawione):** `api/scheduler_cli.py` importował `BDOT_SOURCE` wprost z `infrastructure/scheduler_runners`; stała jest teraz re-eksportowana przez
  `composition`, jak `POG_SOURCE` (`test_architecture.py::test_real_modules_have_no_architecture_violations`).
* **Flake czasowy (niezwiązany z P2):** `test_cache.py::test_recent_partial_is_short_lived_cache_hit` liczy `_NOW` przy imporcie modułu; gdy pełny przebieg trwa dłużej niż ok. 10 minut
  od zebrania testów, próbka „sprzed 5 minut” przekracza 15-minutowy TTL. W izolacji i na shardach przechodzi.
* Pojedynczy, wolny przebieg (jeden proces) trwał godzinami z powodu usypiania maszyny i obciążenia; stąd shardy. Test `SearchPanel` „21. działki” znów przekroczył 5 s przy obciążeniu
  (frontend uruchomiony obok innego przebiegu) i przeszedł po powtórzeniu bez obciążenia.

### Czego nie sprawdzono

* Widoków w przeglądarce dla nowych sekcji (komponenty są pokryte testami jednostkowymi; weryfikacja żywa dotyczyła API).
* Pełnego importu 18 plików GUNB (zaimportowano 2 z 18) ani importu krajowego POG; live smoke korpusu 30 działek.
* Szybkości analizy przy zimnych usługach: w obciążonym środowisku analiza trwała 40–125 s (hałas czeka do 40 s, a analizy biegły równolegle z bramkami).

## Otwarte decyzje właściciela

1. **Licencje ponownego wykorzystania** — RCN, GUNB (pliki CSV), Ekoportal (mapy akustyczne), PIG-PIB (atlas, GZWP), GIOŚ: nazwanej licencji nie podano; wpisy mają `derived_only`.
2. **Nazwy przystanków (BK-803)** — BDOT10k niesie `nazwa` przystanku, ale jako tekst wolny nie jest czytana (polityka braku tekstu wolnego); włączenie wymaga jawnej decyzji. RSPO do weryfikacji z innej sieci.
3. **Osuwiska i gleby (BK-805)** — akceptacja i podpis szkiców wniosków (plik szkiców zaginął — do ponownego przygotowania): PIG-PIB (wektor SOPO10k) i starostwa (klasoużytki EGiB).
4. **Zakres importu GUNB** — 18 plików (ok. 0,5 GB, ok. 9 mln rekordów): czy importować wszystkie województwa, i z jaką częstotliwością.
5. **Bramka BK-705** — potwierdzenie, że P2 może wejść do wydania; zmiany nie są zatwierdzone ani wypchnięte.
6. **Zakres importu krajowego POG** — pełny import (ok. 2 500 gmin) nie był uruchamiany; okno, budżet pobierania i odbiorca alertów (webhook).
