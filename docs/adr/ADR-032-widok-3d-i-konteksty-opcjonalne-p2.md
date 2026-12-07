# ADR-032: Widok 3D (terrain + ekstruzja) i opcjonalne konteksty P2 poza macierzą jakości

- Status: Zaakceptowany
- Data: 2026-11-04
- Dotyczy: BK-801, BK-802, BK-803, BK-804, BK-805
- Powiązane: ADR-001, ADR-006, ADR-007, ADR-011, ADR-028, ADR-031

## Kontekst

Zakres P2 jest demonstracyjny albo opcjonalny. Wymaga czterech nowych sekcji wyniku i widoku 3D, ale nie może zmieniać statusu
analizy ani kompletności (BK-504, ADR-022), a każde rozpoznanie źródła musi mieć jawny wynik (`production` albo `research`).

## Decyzje

1. **Widok 3D bez nowej mapy.** `fill-extrusion` (wysokość względna `max_building_height_m` z kafli MVT POG, od powierzchni terenu,
   skala 1:1) i `raster-dem` Terrarium dodaje hook `useTerrain3d` na tej samej instancji mapy co 2D. Przełączenie dodaje/usuwa tylko
   teren, ekstruzję i pochylenie — działka, edycja danych, motyw i warstwy 2D nie są ruszane. Brak wysokości w planie (`null`, tekst,
   wartość ujemna) **nie jest 0 m**: strefa nie jest wyciągana i ma przerywany obrys (filtr z `typeof`, bo `to-number(null)` = 0).
2. **Kafle NMT lokalnie i ograniczone.** `GET /api/v1/map/terrain/{z}/{x}/{y}.png` z REST NMT (ADR: WCS był niedostępny), tylko dla gmin
   korpusu i z9–z13, cache dyskowy przypięty do `terrain_tiles_release`, budżet pobrań na minutę. Brak danych → 404/503, nigdy
   kafel z zerami. Metadane (`/metadata`) zawierają jednostki, kodowanie, wydanie, próbkowanie i rozróżnienie rodzajów wysokości.
3. **Konteksty P2 jako jeden pakiet.** `analyses.optional_contexts` (JSONB, migracja 043) niesie `market`, `accessibility`, `permits`,
   `additional_constraints`; wersja pakietu (`ctx-v1.2`) jest w kluczu cache. Sekcje **nie wchodzą do macierzy jakości ani kompletności**;
   błąd sekcji to `unknown`, nie „brak transakcji/ograniczeń”.
4. **Status źródła decyduje o uruchomieniu.** Wpis katalogu jest jedynym przełącznikiem (`ensure_source_runnable`): `rcn_wfs` i
   `gzwp_wfs` są `production` (`derived_only`), pozostałe źródła P2 — `research`. Dla `research` runtime odmawia uruchomienia adaptera,
   a sekcja pokazuje `unavailable`/`research` z powodem, raportem rozpoznania i ograniczeniami.
5. **Brak danych osobowych.** Parser RCN odrzuca wszystko spoza listy dozwolonej (usługa ignoruje `PROPERTYNAME`); modele wyniku nie mają
   pól osobowych ani wyceny (test własności po schemacie). Źródła wpisują się na listę źródeł analizy tylko po faktycznej próbie.
6. **Raport PDF.** Tabele 1.6 (rynek), 1.7 (dostępność), 1.8 (pozwolenia), 1.9 (dodatkowe uwarunkowania) w sekcji 1 — bez przenumerowania
   dziesięciu sekcji raportu.

## Konsekwencje

Włączenie nowego źródła P2 wymaga: potwierdzenia kontraktu (fixtures z żywych odpowiedzi), wpisu `production` w katalogu i adaptera za
istniejącym portem; kontrakt wyniku nie wymaga zmiany. Niezmienione: statusy analizy, kompletność, macierz jakości.
