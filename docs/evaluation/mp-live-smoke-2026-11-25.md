# Live smoke MPZP po pracach MP-03…MP-11 — 2026-11-25

Pomiar na żywych usługach publicznych (korpus referencyjny 30 działek, `POST /analyze`, bez `force_refresh`), porównany z przebiegiem z 2026-10-13. Główne pytanie to kryterium MP-05 z `docs/research/mpzp-parser-backlog.md`: spadek liczby `MPZP_DOCUMENT_OR_SYMBOL_MISSING` i `MPZP_DISCOVERY_UNAVAILABLE` względem 14 i 11.

**Wynik w jednym zdaniu: kryterium MP-05 w części „smoke” nie jest spełnione.** Oba kody mają te same wartości co 2026-10-13 (14 i 11), liczba działek ze strefą MPZP wciąż wynosi 4 (te same 4 działki, te same 5 stref). Zmiana jest widoczna w kontrakcie odpowiedzi (stany parametrów, ustalenia opisowe, nowe kody łańcucha aktów), nie w liczbie ustalonych stref.

## Przebiegi i pliki

| Przebieg | Tryb parsera | Raport | Dane |
|---|---|---|---|
| 2026-10-13 (punkt odniesienia) | `legacy` | [2026-10-13.md](results/live-smoke/2026-10-13.md) | `2026-10-13.json` |
| 2026-11-25 | `legacy` (domyślny) | [2026-11-25-legacy.md](results/live-smoke/2026-11-25-legacy.md) | `2026-11-25-legacy.json` |
| 2026-11-25 | `v3` | [2026-11-25-v3.md](results/live-smoke/2026-11-25-v3.md) | `2026-11-25-v3.json` |

Uruchomienie: osobny projekt Compose `smoke1125` (po przebiegach `down -v`), obraz `dzialki-backend-runtime`, kod z drzewa roboczego zamontowany do odczytu (`backend/app`, `backend/alembic`), backend na `127.0.0.1:18000`, świeża baza (migracje do `head`), `--env-file /dev/null`. Model językowy wyłączony (`MPZP_LLM_ENABLED=false`), `MPZP_INDEX_ENABLED=false`, bez kluczy w kontenerze. Polecenie: `python3 -I backend/scripts/live_smoke_corpus.py --base-url http://127.0.0.1:18000 --concurrency 3 --previous <poprzedni>.json --output … --json-output …`. Commit drzewa: `9b7a920` + niezacommitowane zmiany. Dla każdego przebiegu baza była nowa, więc cache analiz był pusty.

Skrypt smoke nie zapisuje treści stref, dlatego statusy parametrów, ustalenia opisowe i ślady odwołań policzono dodatkowym, jednorazowym odczytem odpowiedzi (`POST /analyze` po przebiegu, trafienie w cache analizy tego samego backendu; pola `mpzp_zones[].parameter_statuses`, `descriptive_provisions`, `parameters[].via_reference`). Skrypt pomocniczy nie jest częścią repozytorium.

## Tabela przed / po

| Wskaźnik | 2026-10-13 `legacy` | 2026-11-25 `legacy` | 2026-11-25 `v3` |
|---|---:|---:|---:|
| Odpowiedzi HTTP 200 / 5xx / brak | 30 / 0 / 0 | 30 / 0 / 0 | 30 / 0 / 0 |
| `MPZP_DOCUMENT_OR_SYMBOL_MISSING` | 14 | **14** | **14** |
| `MPZP_DISCOVERY_UNAVAILABLE` | 11 | **11** | **11** |
| `MPZP_VECTOR_UNAVAILABLE` | 4 | 4 | 4 |
| `MPZP_NOT_FOUND` | 1 | 1 | 1 |
| `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT` | 3 | 0 | 0 |
| `ZONE_SECTION_AMBIGUOUS` | 3 | 3 | 0 |
| `PARAMETER_CONFLICT` | 1 | 1 | 1 |
| `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` (nowy, MP-05) | 0 | 1 | 1 |
| `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` (nowy, MP-05) | 0 | 1 | 1 |
| `MPZP_ACT_CHAIN_UNRESOLVED`, `MPZP_ACT_NOT_IN_RU` | 0 | 0 | 0 |
| Działki z ≥ 1 strefą MPZP / suma stref | 4 / 5 | **4 / 5** | **4 / 5** |
| Strefy z `parameter_statuses` | brak pola | 5 z 5 | 5 z 5 |
| Pary strefa–parametr (5 stref × 9) | — | 45 | 45 |
| — `stated` | — | 1 | 0 |
| — `not_stated_in_text` | — | 18 | 41 |
| — `on_drawing` | — | 0 | 2 |
| — `unresolved` | — | 26 | 2 |
| — z `references_followed = true` | — | 0 | 45 |
| Strefy z `descriptive_provisions` / liczba ustaleń | brak pola | 5 z 5 / 36 | 5 z 5 / 25 |
| Wartości z `via_reference` | brak pola | 0 | 0 |
| Czas odpowiedzi p50 / p95 / maks. [s] | 12,2 / 45,3 / 60,3 | 62,2 / 71,3 / 83,9 | 62,2 / 100,4 / 111,8 |
| Sprawdzone sekcje (`completeness`) | 4–7 z 10 | 1–4 z 11 | 1–4 z 11 |
| `complete` | 0 z 30 | 0 z 30 | 0 z 30 |

Powody braku wartości (`reason_code`) w strefach: `legacy` — `SECTION_UNCERTAIN` 25, `NOT_IN_ZONE_SECTION_TEXT` 18, `VALUE_CONFLICT` 1; `v3` — `NOT_IN_SECTION_OR_REFERENCED_TEXT` 41, `ON_DRAWING_REFERENCE` 2, `VALUE_CONFLICT` 2.

Strefy (te same w obu trybach): `KP.1` (`126105_9.0001.580/4`), `MW/U.4` (`126105_9.0001.49/2`), `ZP.4` i `U.9` (`126105_9.0001.540/15`), `ZPb.9` (`126105_9.0119.181/10`). Wszystkie cztery działki ze strefami leżą w jednej gminie (TERYT 1261) i miały strefy już 2026-10-13.

## Wyjaśnienie: dlaczego liczby kodów się nie zmieniły

Rozkład kodów jest co do działki taki sam jak 2026-10-13 (porównanie `warning_codes` per działka: bez żadnych zniknięć kodów MPZP poza `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT`).

**11 × `MPZP_DISCOVERY_UNAVAILABLE`** — źródłem jest KIMPZP („Usługa MPZP gminy w KIMPZP zwróciła błąd albo nie odpowiedziała dla żadnego punktu działki”), nie RU:
- gmina 146510 (4 działki: `146510_8.0502.1/3`, `…0310.82/2`, `…0504.1`, `…0309.1/4`): KIMPZP bez odpowiedzi. Zapytanie RU o akty (`app-mpzp/wfs`, `AktPlanowaniaPrzestrzennego`) dla `…0502.1/3` (`live-smoke-20261125172002-001`) i `…0309.1/4` (`-004`) zwróciło **HTTP 400 `Invalid request`** (ponowione ręcznie jednym zapytaniem — ta sama odpowiedź, `ExceptionReport` `NoApplicableCode`); w logu `ru_mpzp_acts_fetch_failed`. Dla pozostałych dwóch działek RU odpowiedziało bez błędu i bez aktu. Nie ustalono, czy 400 wynika z rozmiaru ramki `bbox` (ok. 258 × 614 m), czy ze strony usługi — do zbadania osobno.
- gmina 246101 (7 działek: `…0056.155/3`, `…0055.68/13`, `…0081.7`, `…0056.110/1`, `…0001.1043`, `…0004.737/26`, `…0004.741/132`): KIMPZP niedostępny, ale **RU wskazuje akty** przynajmniej dla dwóch z nich, więc kod zostaje w odpowiedzi obok nowych kodów MP-05 (poniżej). Pozostałe pięć działek nie dostało żadnego kodu łańcucha aktów.

**14 × `MPZP_DOCUMENT_OR_SYMBOL_MISSING`** — KIMPZP podaje oznaczenie planu, ale bez linku do tekstu uchwały, a RU nie ma aktu w tym punkcie: gmina 026201 (5 działek: `…1319/4` — XXVI/277/04, `…410/1` — XLI/366/09, `…530` — XVI/164/99, `…579/9` — XV/151/11, `…578/2`), gmina 281603 (5: `…496/5` — XXI/232/20, `…358`, `…740`, `…2.0002.130` — XLVII/602/10, `…431/66` — XVI/139/15) i gmina 022104 (4, m.in. `…2.0002.352` — XXVIII/139/2026). Bez dokumentu parser nie ma czego czytać; ta część MP-05 (RU jako kanał dokumentu) nie dała tu wyniku, bo RU w tych punktach nie zwraca aktu.

**Nowe kody MP-05 (2 działki):**
- `246101_1.0056.155/3` — `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS`: dwa akty RU, każdy w innej części działki (XIX/380/2025, obowiązuje od 2026-01-12; LIII/749/1998, od 1998-04-01). Zamiast pustego wyniku jest jawny powód i łańcuch.
- `246101_1.0055.68/13` — `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL`: wskazano plan XIX/380/2025 i adres jego tekstu z RU, ale żadne źródło nie podało symbolu strefy (RU nie ma wydzieleń stref). To przypadek „akt wskazany, dokument jest, strefy brak” — rozróżnienie, którego 2026-10-13 nie robiono, ale bez zysku w liczbie stref.

Obie działki miały wcześniej tylko `MPZP_DISCOVERY_UNAVAILABLE`; po MP-05 mają dodatkowo konkretny kod, a nadal zero stref.

**Strefy, parametry.** Strefy ma te same 4 działki, bo tylko tam KIMPZP daje wektor lub punktowe discovery z dokumentem (`MPZP_VECTOR_UNAVAILABLE` 4 — strefa przypisana z punktu, z obniżoną pewnością). MP-03 widać w kontrakcie: każda strefa ma `parameter_statuses` (9 parametrów) i `descriptive_provisions`, a ostrzeżenie `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT` (3 działki) zniknęło. Tryb `v3` zamienia 26 pozycji `unresolved` (`SECTION_UNCERTAIN`) na 41 `not_stated_in_text` z cytatem i `references_followed = true`, dodaje 2 × `on_drawing` (`MW/U.4`, `U.9`) i usuwa `ZONE_SECTION_AMBIGUOUS` (3 → 0). Jedyna wartość `stated` w trybie `legacy` (`ZPb.9`) w `v3` jest zgłoszona jako `unresolved` (`VALUE_CONFLICT` 2); `v3` ma mniej ustaleń opisowych (25 wobec 36) i mniej kandydatów w `parameters` (29 wobec 39). Nie rozstrzygamy z tego, który tryb jest poprawniejszy — to zadanie ewaluatora offline z prawdą podstawową (MP-02), nie smoke’u.

**`via_reference` (MP-11): 0 wartości** w obu trybach. Odwołania zostały przejrzane (`references_followed` w 45 z 45 par w `v3`), ale w 5 strefach żadna wartość nie została ustalona przez odwołanie; efekt MP-11 widać tu wyłącznie jako uczciwsze `not_stated_in_text` zamiast `unresolved`.

## Co wynika dla MP-05

1. Kryterium smoke („spadek `MPZP_DOCUMENT_OR_SYMBOL_MISSING` i `MPZP_DISCOVERY_UNAVAILABLE` względem 14 i 11”) **niespełnione**: 14 → 14, 11 → 11, w obu trybach. Korpus referencyjny nie jest w tej mierze wrażliwy na MP-03…MP-11, bo te prace działają po stronie interpretacji aktu, a blokują tu źródła: KIMPZP (brak odpowiedzi lub brak linku) i RU (brak aktu w punkcie lub HTTP 400).
2. Kryterium „przy kilku aktach wynik zawiera łańcuch albo jawny powód (0 pustych wyników bez kodu)”: **spełnione w obserwowanej próbie** — obie działki z aktami RU w gminie 246101 mają jawny kod. Próba to 2 działki, a `MPZP_ACT_CHAIN_UNRESOLVED` i `MPZP_ACT_NOT_IN_RU` nie wystąpiły ani razu, więc te gałęzie nie zostały przećwiczone na żywo.
3. Największa dźwignia na liczby 14 i 11 jest poza parserem: (a) zbadać HTTP 400 RU dla `bbox` w gminie 146510 (czy rozmiar ramki, czy parametry — jeśli ramka, zawężenie ramki do działki mogłoby dać akty tam, gdzie dziś jest błąd); (b) dla gmin 026201, 281603, 022104 źródłem dokumentu może być tylko RU lub inny kanał niż link z KIMPZP — to kwestia pozyskania danych (MP-14) i pokrycia RU, nie algorytmu; (c) w gminie 246101 brak symboli stref w RU wymaga wektora z KIMPZP (obecnie niedostępny) albo ścieżki bez symbolu (MP-09 / ręczny wybór).
4. Należy zmienić miarę smoke: liczba kodów ostrzeżeń jest zbyt gruba (mieszanie źródeł). Lepiej raportować per gmina: czy RU zwraca akt, czy KIMPZP zwraca link, i przesuwać próg dopiero po MP-02 (lejek etapów), jak zapisano w backlogu.

## Błąd wykryty w smoke (nie naprawiano)

`report_map_snapshot_freeze_failed` (poziom ERROR, odpowiedź mimo to 200 — zamrożenie migawki mapy raportu się nie powiodło), obie wersje parsera, ta sama działka `246101_1.0056.155/3` (jedyna z kilkoma aktami RU w częściach działki; `request_id` `live-smoke-20261125172002-009` w `legacy`, `live-smoke-20261125173342-009` w `v3`). Ślad: `app/services/report_map_snapshot.py`, `_mpzp_acts_map` → `_clip_geojson(act.intersection_geojson, clip)` → `_clip`, wiersz 622, `KeyError: 'coordinates'` (przecięcie aktu po przycięciu nie ma `coordinates`, np. pusta geometria lub kolekcja). Konsekwencja: dla działki z `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` raport PDF może nie dostać migawki mapy. Pliki raportu nie były tu zmieniane ani oceniane pod kątem trwających prac nad raportem PDF.

## Ograniczenia pomiaru

- **Zmienność usług.** Wyniki to jedna próbka z jednego popołudnia. KIMPZP i RU mogą różnić się między przebiegami; ten sam KIMPZP „niedostępny” z 2026-10-13 był niedostępny także dziś dla tych samych 11 działek, co sugeruje stan trwały, ale tego nie dowodzi.
- **Czasy nieporównywalne.** p50 12,2 s (10-13) wobec 62,2 s (11-25) w obu trybach prawie nie zależy od MPZP: w logu widać `SERVICE_HTTP_ERROR` powodzi (ISOK, 17 z 30), błędy HTTP 500 usługi GDOŚ i limity czasu usług dodatkowych (hałas), a w każdej analizie ok. 39 s przerwy bez żadnego wpisu między zapytaniami RCN a RU (nieprzypisane, prawdopodobnie limit czasu któregoś zapytania, który nie zostawia wpisu httpx). Wolniejszy ogon `v3` (p95 100 s) jest w tej samej próbie, nie wiadomo, czy to koszt parsera.
- **Środowisko inne niż 2026-10-13.** Wtedy baza miała BDOT10k (droga i zabudowa `available` 30/30) i dane POG; tu baza jest pusta (`NO_ACTIVE_RELEASE`, brak pokrycia lokalnego), stąd `completeness` 1–4 z 11 wobec 4–7 z 10. Porównano wyłącznie sekcję MPZP, która od lokalnej bazy nie zależy (akty i dokumenty pochodzą z RU/KIMPZP na żywo).
- **Brak prawdy podstawowej.** Smoke liczy kody, strefy i statusy, nie poprawność wartości; „więcej `not_stated_in_text`” nie znaczy „lepiej”. Do oceny jakości służy ewaluacja offline (MP-01/MP-02), której ten pomiar nie zastępuje.
- Model językowy był wyłączony; tryb `v3` mierzono bez niego, więc to nie jest wynik konfiguracji z `.env` dewelopera.
- Pierwsza próba przebiegu `v3` była nieważna (wspólny katalog tymczasowy z równolegle pracującym agentem nadpisał plik override; backend wstał bez portów i bez zamontowanego kodu, 30 × błąd połączenia). Powtórzono przebieg na świeżej bazie z poprawnym override; raporty `2026-11-25-v3.*` pochodzą z powtórzenia.

## Dopisek 22:10 UTC — powtórka `v3` po poprawce adaptera RU i migawki mapy

Cel: zmierzyć skutek dwóch poprawek z 2026-11-25 — pomijania uszkodzonego rekordu RU (kod `MPZP_RU_RECORD_UNREADABLE`, `docs/data_sources/ru_contracts.md`, sekcja „Uszkodzony rekord w odpowiedzi RU”) oraz `report_map_snapshot._clip` (wcześniej `KeyError: 'coordinates'`). Raport: [2026-11-25-v3-after-ru-fix.md](results/live-smoke/2026-11-25-v3-after-ru-fix.md) (+ `.json`). Metoda ta sama co wyżej: projekt Compose `smoke1125b`, własny plik override w nowym katalogu tymczasowym, backend na `127.0.0.1:18100`, obraz `dzialki-backend-runtime`, kod `backend/app` i `backend/alembic` z drzewa roboczego tylko do odczytu, `--env-file /dev/null`, `MPZP_LLM_ENABLED=false`, `MPZP_PARSER_MODE=v3`, `MPZP_INDEX_ENABLED=false`, świeża baza, `--concurrency 3`, `--previous 2026-11-25-v3.json`. Start 21:57:57 UTC, 679,6 s. Statusy parametrów liczono jak wcześniej dodatkowym odczytem (`POST /analyze`, trafienie w cache). Po przebiegu `down -v`.

### Tabela przed / po (`v3`, ten sam dzień)

| Wskaźnik | `v3` 17:33 (przed) | `v3` 21:57 (po) |
|---|---:|---:|
| HTTP 200 / 5xx / brak odpowiedzi | 30 / 0 / 0 | 30 / 0 / 0 |
| `MPZP_DOCUMENT_OR_SYMBOL_MISSING` | 14 | 14 |
| `MPZP_DISCOVERY_UNAVAILABLE` | 11 | 11 |
| `MPZP_RU_RECORD_UNREADABLE` | — (kod nie istniał) | 0 |
| `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` / `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` (MP-05) | 1 / 1 | 1 / 1 |
| `MPZP_ACT_CHAIN_UNRESOLVED`, `MPZP_ACT_NOT_IN_RU` | 0 / 0 | 0 / 0 |
| `MPZP_VECTOR_UNAVAILABLE`, `MPZP_NOT_FOUND`, `PARAMETER_CONFLICT` | 4, 1, 1 | 4, 1, 1 |
| Działki z ≥ 1 strefą MPZP / suma stref | 4 / 5 | 4 / 5 (te same) |
| Pary strefa–parametr (45): `not_stated_in_text` / `on_drawing` / `unresolved` / `stated` | 41 / 2 / 2 / 0 | 41 / 2 / 2 / 0 |
| `references_followed = true`, wartości `via_reference` | 45, 0 | 45, 0 |
| Ustalenia opisowe (strefy z nimi) | 25 (5 z 5) | 25 (5 z 5) |
| Czas p50 / p95 / maks. [s] | 62,2 / 100,4 / 111,8 | 61,6 / 88,2 / 108,9 |
| `complete` | 0 z 30 | 0 z 30 |

Sekcja MPZP i parametry są identyczne co do wartości. Różnice w `completeness` (np. `1 z 11`: 3 → 10, `nature` brakujące: 9 → 17) wynikają ze zmienności usług ISOK/GDOŚ w tej próbce, nie z MPZP. Czasy nie dają podstaw do wniosku o wpływie poprawek (p95 niższy o ok. 12 s, ale zmienność usług zewnętrznych jest większa niż ta różnica).

**Wniosek:** poprawka adaptera RU nie zmieniła liczb na tym korpusie. `MPZP_RU_RECORD_UNREADABLE` nie wystąpił ani razu, więc ścieżka pomijania uszkodzonego rekordu nie została na żywo przećwiczona (nie ma w korpusie punktu, w którym RU oddaje nieczytelny rekord w tej chwili) — brak kodu nie dowodzi działania poprawki, tylko braku przypadku.

### Warszawa (146510_*, 4 działki)

Bez zmian względem przebiegu 17:33: wszystkie cztery `HTTP 200`, `partial`, 0 stref, status MPZP `unavailable`, kod `MPZP_DISCOVERY_UNAVAILABLE` (KIMPZP bez odpowiedzi), bez kodów łańcucha aktów i bez `MPZP_RU_RECORD_UNREADABLE`. W logu dla `146510_8.0502.1/3` (`live-smoke-20261125215757-001`) i `146510_8.0309.1/4` (`-004`) nadal `ru_mpzp_acts_fetch_failed`; zapytania `AktPlanowaniaPrzestrzennego` do RU dostają HTTP 400 `Bad Request` (dla `-001` cztery razy 400, po czym kolejne zapytania `resourceId` zwracają 200, a wynik pozostaje bez aktów i bez strefy). Dla `-002` i `-003` RU odpowiada 200 bez aktu. Czyli poprawka nie przywróciła aktów w gminie 146510; przyczyna 400 pozostaje do zbadania osobno (nie badano w tym przebiegu).

### Migawka mapy raportu (`246101_1.0056.155/3`)

W logu backendu `report_map_snapshot_freeze_failed` **nie występuje** (0 wystąpień; wcześniej `live-smoke-20261125172002-009` i `live-smoke-20261125173342-009`), brak także `Traceback` i `KeyError`. Działka ma nadal `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` (`request_id` `live-smoke-20261125215757-009`). Ograniczenie: ścieżka sukcesu nie loguje, a stos po pomiarze zdjęto, więc nie pobierano raportu PDF ani nie sprawdzano zawartości migawki — potwierdzone jest tylko zniknięcie błędu.

### Ograniczenia

Jedna próbka z jednego przebiegu na żywych usługach; brak prawdy podstawowej (smoke liczy kody, strefy i statusy, nie poprawność wartości); baza świeża i pusta (bez BDOT10k i POG lokalnego); model językowy i indeks wyłączone.

## Dopisek 23:15 UTC — weryfikacja poprawki RU na działce `146510_8.0309.1/4`

Smoke liczy kody z `warnings`, a kody kanału RU trafiają do `mpzp_status.channels[].reason_codes` i `document_selection.reason_codes`,
więc „0 × `MPZP_RU_RECORD_UNREADABLE`” w powtórce nie oznaczało, że ścieżka omijania się nie wykonała. Osobna analiza tej działki
(izolowany stos, `v3`, `force_refresh=true`, 2026-11-25 22:13 UTC) pokazała w logu `ru_mpzp_acts_fetch_failed`, a zaraz po nim
`ru_mpzp_acts_records_skipped`; kanał RU ma kody `MPZP_RU_PARTIAL_RESPONSE` i `MPZP_RU_RECORD_UNREADABLE`, status „odpowiedź
nierozpoznana” i 0 aktów przecinających działkę. Trzy czytelne rekordy (plac Grzybowski, Ściana Wschodnia – część C, zmiana w rejonie
Pałacu Kultury) nie przecinają tej działki, a nieczytelny rekord — najpewniej ten, który ją obejmuje — pozostaje nieczytelny po stronie RU.
Wynik jest więc uczciwy (niepełny, nie „brak planu”), ale nie daje dokumentu. Wniosek: poprawka działa; liczby 14/11 ogranicza stan źródeł
(KIMPZP dla Warszawy i Bielska-Białej, brak łączy w Legnicy, Piszu i Czarnym Borze, uszkodzony rekord RU), a nie kod. Ulepszenie miary:
skrypt smoke powinien zliczać także kody kanałów z `mpzp_status`.
