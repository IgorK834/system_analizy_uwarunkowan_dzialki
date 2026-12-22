# ADR-073 — Planowane drogi i koleje oraz światłowód: spike SW1 bez potwierdzonego kontraktu (`contract_required`)

Status: **Zaakceptowany** 2026-12-22 (issue #323, Task 23.17, AU-217), z **otwartymi decyzjami właściciela** (pkt 5).
Powiązane: [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md) (brak danych ≠ brak ograniczeń), [ADR-050](ADR-050-rozlaczne-statusy-wyniku.md) (statusy sekcji),
[ADR-064](ADR-064-osuwiska-i-ruchy-masowe-sopo10k.md) (reguła skali: pasmo ±10 m, odległość do 10 m, bez pola i %), [ADR-069](ADR-069-strefy-ochronne-i-ograniczenia-specjalne.md) (usługa CPK `cpk_wfs`),
katalog źródeł: `gddkia_planned_roads`, `plk_planned_rail`, `uke_fibre_access` w `docs/data_sources/catalog.yaml`.

## Kontekst

OnGeo podaje drogi i koleje planowane lub w budowie w promieniu 1 km oraz dostęp do światłowodu. Zadanie dopuszcza dwie podsekcje wyłącznie wtedy, gdy kontrakt źródła da się potwierdzić w spike'u SW1
(oficjalny, udokumentowany, publiczny punkt dostępu lub zbiór do pobrania; geometria do obliczeń w EPSG:2180; status inwestycji; licencja). W przeciwnym razie źródło dostaje `contract_required`
z uzasadnieniem, a zadanie nie blokuje etapu (warunek stopu SW1). Zasady spike'u: bez nieudokumentowanych punktów końcowych aplikacji, bez obchodzenia ochrony przed automatami, bez zakładania kont.

## Wyniki spike'u (2026-12-22)

Zamrożone odpowiedzi: `backend/tests/fixtures/source_contracts/planned_transport_fibre/` (opis w `README.md`), test: `backend/tests/test_planned_transport_fibre_contracts.py`.

1. **Drogi — GDDKiA.** (a) Geoportal „Sieć drogowa (GDDKiA)” (`mapy.geoportal.gov.pl/wss/ext/GDDKiA/SiecDrogowa`, oficjalna lista usług Geoportalu): wyłącznie WMS 1.3.0, `Fees/AccessConstraints = NONE`;
   WFS wyłączony („WFS request not enabled”); pięć warstw sieci istniejącej (punkty, drogi główne, główne ruchu przyspieszonego, ekspresowe, autostrady), bez statusu inwestycji. Obliczenia na rastrze WMS są zakazane (SW3).
   (b) dane.gov.pl, zbiór 2753 „Stan budowy dróg” (CC0 1.0, co pół roku): XLSX z czterema kolumnami tekstowymi (odcinek, długość, numer drogi, stan), bez geometrii, współrzędnych i TERYT.
   (c) UKE „Rejestr inwestycji planowanych” (zbiór 731, CC BY 4.0): CSV tekstowy, bez współrzędnych, ostatnia aktualizacja 2020-04-30. **Wynik: `contract_required`.**
2. **Koleje — PKP PLK i Port Polska.** PLK publikuje inwestycje w interaktywnej mapie (`mapa.plk-sa.pl`) i dokumentach PDF; w dane.gov.pl nie ma zbioru PLK, a lista usług Geoportalu zawiera tylko istniejące „Przejazdy kolejowe”.
   Usługa Port Polska (`cpk_wfs`) ma cztery warstwy obszarowe (zakazy, pierwokup, badania, rezerwacja) — bez linii kolejowych; adaptera CPK nie powielono ani nie rozszerzono. Mapa kolejowa Port Polska jest według właściciela poglądowa. **Wynik: `contract_required`.**
3. **Światłowód — UKE.** `internet.gov.pl` (następca SIIS) udostępnia dane jako interaktywną mapę; zbiór dane.gov.pl 3284 (CC0 1.0, miesięcznie) ma jedyny zasób typu HTML. Indeks REST aplikacji istnieje, ale
   punkty adresowe i eksporty wymagają uwierzytelnienia (403/401), nie ma publicznej dokumentacji, a serwis chroni się przed automatami — niczego nie obchodzono. SIIS API (zbiór 588) jest wyłączone; archiwa 2013–2021 nieaktualne;
   COCOM (zbiór 2235) to agregaty bez adresów. **Wynik: `contract_required`.**

## Decyzje

1. Trzy źródła mają w katalogu `status: contract_required`, `contract_confirmed: false`, `production_ready: false`; `ensure_source_runnable` odrzuca je (test). Żadne z nich nie jest odpytywane przez analizę.
2. **Nie dodano sekcji `planned_transport` ani `fibre` do `AnalyzeResponse`**, UI, PDF, paczki audytowej ani macierzy jakości: sekcja bez żadnego źródła mogłaby zostać odczytana jako „brak inwestycji / brak światłowodu”,
   a to jest dokładnie błąd zakazany regułą „brak danych ≠ brak ograniczenia”. Brak sekcji = „nie sprawdzono”; stan jest jawny w katalogu i w tym ADR. W konsekwencji nie zmieniono wersji schematu, `RESULT_CONTRACT_VERSION`,
   optional contexts, eksportera audytu, jakości ani kompletności; jedyna zmiana wersji to etykiety źródeł `2026-12-22.3` (nowe `source_id` w `shared/labels.pl.json`).
3. Gdy źródło się pojawi, obowiązuje wzorzec ADR-069: sekcja z rozłącznymi statusami, `data_as_of`, provenance; geometria w EPSG:2180; **reguła skali** — mapy inwestycji (przebiegi poglądowe, korytarze studialne) nie mają dokładności EGiB, więc
   pasmo ±10 m, odległość zaokrąglona do 10 m, bez pola i % przecięcia; dla światłowodu liczba adresów w 200 m to fakt o punktach adresowych, nie o działce. Źródło pozostaje `derived_only`/`unconfirmed`, dopóki redystrybucja nie zostanie potwierdzona.
4. Kryteria ponownej kontroli (wystarczy jedno na podsekcję): GDDKiA/GUGiK włączy WFS albo udostępni wektor ze statusem (w budowie/przetarg/przygotowanie); PLK lub Port Polska opublikuje linie/korytarze jako WFS lub plik; UKE udostępni
   publiczny eksport punktów adresowych z technologią (FTTH) albo udokumentowane anonimowe API.
5. **Decyzje właściciela (otwarte):** (a) czy zwrócić się pisemnie do GDDKiA/PLK/UKE o dane wektorowe (UKE: eksport otwartych danych z internet.gov.pl zgodnie z rozdz. 2C ustawy o wspieraniu rozwoju usług i sieci telekomunikacyjnych);
   (b) czy akceptować do przyszłej sekcji dane tylko tekstowe (stan budowy dróg) bez geometrii — rekomendacja: nie, bo nie spełniają promienia 1 km; (c) czy pokazywać w UI statyczną informację „planowanych inwestycji i światłowodu nie sprawdzono” (rekomendacja: tak, po decyzji o kształcie karty);
   (d) redystrybucja po znalezieniu źródła.

## Konsekwencje

Kryteria akceptacji „kontrakt albo `contract_required` dla każdej podsekcji” spełnione; punkty o widoczności sekcji w API/UI/PDF/paczce i testy failure injection dotyczą sekcji, której nie wprowadzono — pozostają w puli zadania do czasu znalezienia źródła.
