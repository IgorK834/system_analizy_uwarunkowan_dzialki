# Silnik parsera MPZP — diagnoza, stan wiedzy, konkurencja i plan poprawy

Data: 2026-11-11. Zakres: tylko odczyt repozytorium, publiczne strony i usługi; nie uruchamiano modeli ani ewaluatora w trybie `--live`.
Pliki towarzyszące: [`mpzp-competitor-matrix.csv`](mpzp-competitor-matrix.csv), [`mpzp-parser-backlog.md`](mpzp-parser-backlog.md).

**Oznaczenia statusu tez:** `[repo]` — sprawdzone w plikach repozytorium (ścieżka w tekście); `[źródło Bn]` — strona lub usługa publiczna z bibliografii, dostęp 2026-11-11; `[pomiar]` — własne zapytanie do publicznej usługi wykonane 2026-11-11; `[wniosek]` — moje wnioskowanie z faktów; `[zadanie]` — liczba przejęta z treści zlecenia, niezweryfikowana niezależnie; `[niezweryfikowane]` — wiedza ogólna, której w tej sesji nie potwierdziłem u źródła.

---

## Streszczenie

**Główne wnioski**

1. **Wąskim gardłem produkcji nie jest odczyt liczb, tylko wszystko przed nim.** W smoke z 2026-10-13 tylko 4 z 30 działek dostały jakąkolwiek strefę MPZP; 25 z 30 odpadło, zanim parser zobaczył tekst (14× brak dokumentu lub symbolu, 11× niedostępne odkrycie) `[repo]`. Ewaluator podaje parserowi symbole z anotacji; bez tej podpowiedzi parser odnajduje 11 z 47 symboli (0,234) i zwraca jako „symbole” słowa typu `na`, `symbolami`, `UNKNOWN` `[repo]`.
2. **„Rozjazd” Kraków korpus ↔ produkcja jest w dużej części pozorny.** Trzy działki z analiz na żywo leżą w planie „Stare Miasto” (XII/131/11), a korpusowe 44/44 pochodzi z innych krakowskich planów. Tekst planu „Stare Miasto” (339 tys. znaków) nie zawiera ani razu frazy „wskaźnik intensywności” ani „maksymalna wysokość”; sekcje stref MW/U.4, KP.1, ZP.4, U.9 są opisowe (przeznaczenie, zakazy, dopuszczenia) `[repo]`. Puste pola liczbowe są więc wierne dokumentowi; wadą jest to, że API nie mówi „plan nie ustala tej wartości liczbowo” i nie mieści ustaleń opisowych `[wniosek]`.
3. **Wynik ≈1,0 na korpusie nie jest miarą jakości.** 26 błędów pochodzi z 4 próbek (3 dokumenty i ich symulowane skany); żadna klasa błędu nie występuje w więcej niż jednym dokumencie, więc korpus nie pozwala odróżnić wad systematycznych od jednostkowych `[repo]`/`[wniosek]`.
4. **Model nie pomógł, bo dostał zadanie, w którym nie mógł pomóc**: uzupełnia tylko pary bez pewnej wartości deterministycznej (2 z 250), pracuje na tych samych blokach co rdzeń (dziedziczy błędy zakresu) i nie może usunąć nadmiarowej wartości. 15 błędów wartości to wartości nadmiarowe, nie brakujące `[repo]`/`[wniosek]`.
5. **Danych ustrukturyzowanych u źródła nie ma i nie będzie przed połową 2029 r.** Usługa RU dla MPZP udostępnia trzy typy obiektów (akt, dokument, rysunek) — bez wydzieleń i parametrów `[pomiar]`; schemat APP 3.0 ma parametry liczbowe wyłącznie dla stref planu ogólnego `[repo]`; termin rozszerzenia danych przestrzennych MPZP przesunięto na 1 lipca 2029 r. `[źródło B4]`. Nikt z publicznie widocznych konkurentów nie pokazuje dowodu, że ma te dane inaczej niż z tekstu uchwał.

**Pięć najważniejszych rekomendacji** (szczegóły w części D)

| # | Rekomendacja | Dlaczego pierwsza |
|---|---|---|
| 1 | Zbiór ślepy z anotacją dwóch osób + ewaluator „od działki” bez podpowiedzi symboli (MP-01, MP-02) | bez tego żadnej dalszej zmiany nie da się ocenić; odblokowuje bramkę `NOT_DECIDABLE` |
| 2 | Kontrakt API: „brak wartości z powodem” i ustalenia opisowe (MP-03) | usuwa najbardziej widoczną wadę (Kraków) bez dotykania parsera |
| 3 | Indeks aktów offline per gmina z wersjonowaniem i kolejką przeglądu; RU jako podstawowy kanał dokumentu tam, gdzie jest (MP-05, MP-06) | atakuje 25/30 strat ze smoke i opóźnienie 90–113 s |
| 4 | Model jako weryfikator i rozjemca zakresu (które wartości dotyczą tego symbolu), w trybie wsadowym offline (MP-07) | celuje w 15 błędów nadmiarowych wartości i 9 błędów źródła, a nie w 2 braki |
| 5 | Symbole odporne na OCR i słownik symboli aktu; bramka jakości OCR z drugim odczytem słabych stron (MP-04, MP-08) | 14 z 26 błędów to skutek uszkodzenia symbolu lub tekstu przez OCR |

**Największe ryzyka**

- Zbiór ślepy może pokazać jakość istotnie niższą niż 0,9; plan należy wtedy przebudować pod realne klasy błędów (to cel, nie porażka).
- Dane MPZP w RU są dziś niepełne (7 240 aktów `[pomiar]`), a KIMPZP jest zlepkiem usług gmin o różnej jakości; odkrywanie zostanie zależne od źródeł, na które produkt nie ma wpływu.
- Indeks offline przenosi odpowiedzialność: wartość raz odczytana i pokazywana wielu użytkownikom wymaga przeglądu człowieka i śledzenia zmian aktu.
- Regulaminy geoportali gmin (np. Kraków MSIP) i brak jawnej licencji na kopie uchwał poza RU.

---

## A. Diagnoza w repozytorium

### A.1 Co zweryfikowano, a co przejęto ze zlecenia

| Teza ze zlecenia | Status | Uwaga |
|---|---|---|
| precision 1,000 (248/248), recall 0,992 (248/250), dokładność wartości 0,940 (233/248), end-to-end ze źródłem 0,896 (224/250), `source_consistent` 0,975 / 0,976 | `[repo]` zgodne | `docs/evaluation/results/mpzp-ai-live-2026-11-10/comparison/comparison.md`, `v3/report.md` |
| 21 próbek, 17 dokumentów, 47 stref, 250 oczekiwanych wartości, 423 pary | `[repo]` zgodne | 250 par z wartością + 173 bez |
| 69 wywołań, 155 383 / 70 541 tokenów, 0,76 USD, p50 ok. 25 s | `[repo]` zgodne | `hybrid/observations.json`: p50 24,8 s, maks. 72,3 s na próbkę; p95 ok. 59 s `[zadanie]` |
| 23 odrzucenia bramek G5–G7, żadne z wartością liczbową | `[repo]` zgodne | `hybrid/rejections.csv`: G7 9, G5 8, G6 6 |
| 26 błędów: 15 wartości, 9 `wrong_source`, 2 niewykryte | `[repo]` zgodne | `v3/errors.csv` |
| „14 z 15 błędów wartości w `ocr_simulated`” | `[repo]` **korekta** | w `ocr_simulated` jest 12 z 15 błędów wartości i 2 niewykrycia — razem 14 z 26 błędów |
| Stary parser: recall 0,25 | `[repo]` częściowo | 0,25 podaje ADR-012 (stan z BK-603); raport bramki z 2026-10-05 podaje dla `legacy` 0,832 (`results/parser-v3/gate_report.md`) — liczba zależy od daty pomiaru |
| Domyślny tryb | `[repo]` | `backend/app/core/mpzp_parser_rollout.json`: `default_mode: legacy`, bramka `NOT_DECIDABLE`; lokalny stos ma wg notatek z 2026-11-10 tryb `hybrid` (pliku `.env` nie czytałem) |
| 13 gmin | `[repo]` | README korpusu podaje w jednym miejscu 13 gmin, w innym 9 — niespójność w dokumentacji |

### A.2 Klasyfikacja 26 błędów według przyczyny źródłowej

Wszystkie 26 błędów silnika `v3` (silnik `hybrid` ma identyczne 26) leży w czterech próbkach `[repo]`.

| Kl. | Przyczyna źródłowa | Błędy | Próbka (gmina, format) | Przykład | Etykieta w `errors.csv` |
|---|---|---:|---|---|---|
| R1 | **OCR uszkadza symbol strefy → zakres nierozstrzygnięty → suma wartości wszystkich stref** | 12 | `F12-falenica-sim-ocr` (Warszawa, skan symulowany) | OCR czyta `A1MN` jako `AIMN`, `A1U-O` jako `A1U-0`; dla A1MN wraca wysokość 6/10/11/12 m zamiast 6/10, zabudowa 25/30/35 % zamiast 35, intensywność 0,8/1,0, PBC 60/80 | `implicit_percent` 3, `conditional_value` 3, `value_from_other_context` 6 |
| R2 | **Szum OCR w frazie parametru → brak wykrycia** | 2 | `F11-libertow-sim-ocr` (Mogilany, skan symulowany) | brak intensywności 0,4 i odległości linii zabudowy 6,0 m; ten sam tekst jako PDF (`F08`) jest odczytany w całości (gmina: 8/10) | `ocr_noise_or_wording`, `building_line_not_setback_phrase` |
| R3 | **Identyczne zapisy w sąsiednich paragrafach → dowód z bloku innej strefy** | 6 | `F13-szczytno-2023-multi` (Szczytno, PDF tekstowy) | 1MNW i 1ML-U mają tę samą wysokość 6,0 m dla budynków gospodarczych i kąt dachu 30–45°; wartość poprawna, cytat z sąsiedniego § | `value_from_other_source` |
| R4 | **Klauzula resztowa („w pozostałych terenach”) w liście „w terenie X – …” → dowód spoza bloku** | 3 | `D04-lodz-html-multi` (Łódź, HTML) | wysokość 21,0 m „dla zabudowy frontowej w pozostałych terenach” | `value_from_other_source` |
| R5 | **Ta sama lista → wartość z cudzego wiersza dołączona do właściwej** | 3 | `D04-lodz-html-multi` | PBC 20 % + nadmiarowe 60 %; dla 6.8.MW/U dodatkowo literówka w źródle („6.8MW/U” bez kropki) | `residual_clause` 2, `value_from_other_context` 1 |

Wniosek o R1 jest moim odczytaniem danych `[wniosek]`: etykiety w CSV opisują objaw każdego wiersza, ale te same zapisy w wersji tekstowej (`F01-falenica-multi`) dają 100 %, a przebieg bez podpowiedzi zwraca dla F12 symbole `A1U-0`, `A2MN`, `AIMN` z ostrzeżeniem `ZONE_SCOPE_AMBIGUOUS`. Różni je wyłącznie OCR.

Rozkład według kategorii wskazanych w zleceniu:

| Kategoria ze zlecenia | Błędy w korpusie | Komentarz |
|---|---:|---|
| OCR | 14 (R1, R2) | w całości skany **symulowane** (110 DPI, JPEG 55); dwa prawdziwe skany dają razem 2 oczekiwane wartości — brak podstaw do oceny prawdziwych skanów |
| listy symboli „dla terenów oznaczonych symbolami…”, klauzule resztowe | 6 (R4, R5) | jedna uchwała |
| wartości warunkowe / powtórzone w sąsiednich sekcjach | 6 (R3) | jedna uchwała; błąd dotyczy miejsca dowodu, nie wartości |
| układ tabeli | 0 | korpus ma **jedną** tabelę (Legnica, 10 par, rozwojowa) |
| odwołania „§ 9 ust. 1 pkt 1” | 0 | brak przypadków w katalogu 9 parametrów; w zbiorze `mpzp_live` dwa nierozwiązane zakazy z odwołaniami (Kraków Kleparz `ZPb.9`, Bieńczyce `ZPp.3`) |
| wyjątki „z zastrzeżeniem” | 0 | nie anotowano osobno |
| jednostki, zakresy | 0 | dwa odrzucenia modelu `range_incomplete` (kąt dachu, F12), bez wpływu na wynik |

Luki znane spoza tego korpusu (`docs/evaluation/au-102-zone-section-causes.md`) `[repo]`: silnik nie odtwarza 7 ze 110 parametrów zbioru `mpzp_live` — 4 to luki leksykonu („wysokość elewacji lub attyki budynku” w trzech strefach Legnicy, „liczona do wysokości kalenicy” w Czarnym Borze), 2 to zakazy z odwołaniami, 1 to przeznaczenie w liście wielowierszowej.

### A.3 Systematyczne czy jednostkowe

| Klasa | Liczba dokumentów w korpusie | Ocena | Uzasadnienie |
|---|---:|---|---|
| R1 symbol uszkodzony przez OCR | 1 | **prawdopodobnie systematyczna** `[wniosek]` | pomyłki 1/I i O/0 są typowe dla OCR, a symbole stref składają się głównie z takich znaków; dotyczy każdego skanu |
| R2 szum OCR we frazie | 1 | prawdopodobnie systematyczna `[wniosek]` | jak wyżej; skala zależy od jakości skanu, której korpus nie próbkuje |
| R4/R5 klauzule resztowe i listy symboli | 1 (+ Kraków Kleparz i Pisz w `mpzp_live`: 6 stref z zakresami symboli) | **prawdopodobnie systematyczna** `[wniosek]` | to technika redakcyjna, nie osobliwość Łodzi; trzy gminy w dwóch zbiorach |
| R3 identyczne zapisy w sąsiednich § | 1 | niepewna | częsty układ („ten sam § dla każdej strefy, inne liczby”), ale błąd dotyczy tylko lokalizacji cytatu |
| luki leksykonu | 2 gminy (`mpzp_live`) | systematyczna, o długim ogonie `[wniosek]` | każda nowa gmina wnosi własne sformułowania; to argument za modelem jako drugim odczytem, nie za dopisywaniem fraz |

Uczciwie: **żadna klasa nie występuje w więcej niż jednym dokumencie korpusu ewaluacyjnego**, a błędy są silnie skupione (26 błędów w 4 z 21 próbek). Oceny powyżej są hipotezami do sprawdzenia na zbiorze ślepym, nie wynikami.

### A.4 Rozjazd korpus ↔ produkcja

**Co sprawdziłem w danych repozytorium**

| Obserwacja | Dowód `[repo]` | Wniosek |
|---|---|---|
| Działki 126105_9.0001.49/2, 580/4, 540/15 → strefy MW/U.4, KP.1, ZP.4, U.9 planu „Stare Miasto” | `backend/tests/fixtures/mpzp_live/manifest.json`, pola `corpus_parcel` | to inny dokument niż krakowskie próbki korpusu ewaluacyjnego (plany z osobnymi § i wskaźnikami) |
| Anotacje tych czterech stref zawierają tylko `primary_use`, `prohibition`, `permission` | tamże | anotator też nie znalazł w nich liczb |
| W całym tekście planu: „wskaźnik intensywności” 0×, „maksymalna wysokość” 0×, „wysokość zabudowy” 9× (pojedyncze obiekty, np. pawilony do 6 m), „biologicznie czynn…” 3× | `mpzp_live/krakow_stare_miasto_xii_131_11/pages.json`, 99 stron | plan reguluje zabudowę opisowo; brak liczb jest cechą aktu |
| Model nie zwrócił kandydatów | notatka z 2026-11-10; prompt każe wpisać parę do `not_found`, gdy fragment jej nie podaje (`domain/prompts/mpzp_extraction_v1.md`) | zachowanie poprawne |

**Rozstrzygnięcie:** dla tych czterech stref hipoteza „parser gubi liczby na produkcji” jest **obalona** `[wniosek]`. Nierozstrzygnięte pozostaje, czy plan „Stare Miasto” ustala gabaryty na rysunku albo w przepisach ogólnych odwołujących się do stanu istniejącego — tego z tekstu stron nie da się przesądzić bez przeglądu człowieka `[niezweryfikowane]`. Wada produktu jest realna, ale inna: użytkownik widzi `null` bez wyjaśnienia, a ustalenia opisowe trafiają do ostrzeżenia `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT`.

**Hipoteza „wąskim gardłem jest odkrycie i symbol” — potwierdzona częściowo.** Smoke 2026-10-13 `[repo]`:

| Etap | Działki (z 30) | Kod |
|---|---:|---|
| odkrycie niedostępne (błąd usługi gminy za KIMPZP) | 11 | `MPZP_DISCOVERY_UNAVAILABLE` |
| plan wskazany, brak linku do uchwały lub symbolu | 14 | `MPZP_DOCUMENT_OR_SYMBOL_MISSING` |
| plan nieznaleziony | 1 | `MPZP_NOT_FOUND` |
| strefa zwrócona | 4 (5 stref), wszystkie w Krakowie | w tym 4× `MPZP_VECTOR_UNAVAILABLE`, 3× `ZONE_SECTION_AMBIGUOUS` |

Zastrzeżenie: smoke nie ma prawdy podstawowej („czy działka w ogóle ma MPZP”), więc 4/30 nie jest recall — to dolne ograniczenie skuteczności całego toru. Korpus 30 działek pochodzi z 7 gmin, z których trzy mają 0 aktów w RU.

**Kroki produkcji, których ewaluator nie obejmuje** `[repo]` (`backend/scripts/evaluate_mpzp_parser.py`, `backend/app/services/analysis_orchestrator.py`):

| Krok produkcji | W ewaluatorze | Skutek |
|---|---|---|
| 1. Odkrycie aktu w punkcie (KIMPZP GetFeatureInfo, RU) | pominięte — dokument jest dany | błędy odkrycia niewidoczne |
| 2. Wybór aktu, gdy jest kilka (zmiany, plany nakładające się) | pominięte | produkcja przy kilku aktach nie zwraca nic (AU-004) |
| 3. Pobranie dokumentu (strony BIP, karty załączników, tekst zmiany zamiast planu) | pominięte — zamrożony tekst stron | niewidoczne |
| 4. Ekstrakcja tekstu i OCR całego dokumentu | częściowo — migawki wybranych stron | koszt i jakość OCR 100-stronicowego skanu niemierzone |
| 5. Symbol strefy dla działki (wektor gminy albo punktowe odkrycie) | **wyrocznia**: symbole z anotacji | przebieg bez podpowiedzi: 11/47 = 0,234 |
| 6. Dopasowanie pisowni symbolu z mapy do pisowni w tekście | pominięte | niewidoczne |
| 7. Zakres strefy w tekście | mierzone (pokrycie 294/294, zanieczyszczenie 0/428) — na zbiorze, na którym resolver strojono | wynik rozwojowy |
| 8. Odczyt wartości | mierzone | wynik rozwojowy |
| 9. Mapowanie do płaskiego kontraktu, termin modelu (90 s), cache | pominięte | m.in. przypadek krakowski |

**Jak to zmierzyć (MP-02):** ewaluator „od działki” na zamrożonych odpowiedziach usług (tak jak fixtures KIMPZP/RU już w repo), który raportuje lejek: (a) akt wskazany poprawnie, (b) dokument właściwy i pobrany, (c) symbol poprawny, (d) sekcja strefy poprawna, (e) wartość poprawna z właściwym cytatem — z licznikiem na każdym etapie i przyczyną odpadnięcia. Prawda podstawowa: działka → (numer uchwały, symbol, wartości) ustalona przez człowieka z rysunku i tekstu. Dopiero iloczyn etapów jest liczbą, którą widzi użytkownik.

---

## B. Stan wiedzy

### B.1 Struktura dokumentu i tabele

| Podejście | Co daje | Ograniczenia | Źródło |
|---|---|---|---|
| Tekst z warstwy PDF + reguły (obecne) | tani, deterministyczny, dokładne pozycje znaków do cytatu | łamie się na tabelach, skanach i nietypowych wprowadzeniach sekcji | `[repo]` ADR-021 |
| Parsery układu w potoku (wykrywanie regionów, osobny model tabel) | struktura nagłówków, tabele jako siatka | wyniki tabel bardzo nierówne: w zestawieniu autorów PaddleOCR-VL jeden z popularnych otwartych parserów ma na OmniDocBench TEDS tabel 61,3 (EN), inny ok. 58, PP-StructureV3 ok. 82 | `[źródło B46]` |
| Kompaktowe modele wizyjno-językowe do parsowania stron (ok. 1 mld parametrów) | najlepsze wyniki zbiorcze na OmniDocBench (ok. 95–96 pkt, TEDS tabel ok. 95) | liczby pochodzą od autorów modeli; benchmark jest angielsko-chiński, bez polskich aktów; brak gwarancji zgodności znak-w-znak, której wymaga weryfikator cytatu | `[źródło B46, B47]` |
| Źródłowy XML aktu | hierarchia §/ust./pkt bez zgadywania | akty do dzienników wojewódzkich przygotowuje się w edytorze XML (Legislator) i przekazuje jako paczkę ZIPX `[źródło B52]`; **nie ustaliłem**, czy dzienniki wojewódzkie udostępniają XML publicznie — API ELI Sejmu opisuje Dziennik Ustaw i Monitor Polski, a inne dzienniki „mogą” się dołączyć `[źródło B51]` | do sprawdzenia (MP-17) |

Wnioski dla tego systemu `[wniosek]`:

- Dla PDF z warstwą tekstu obecne drzewo struktury jest właściwym wyborem — daje dokładne zakresy znaków, których wymaga dowód. Narzędzie układu ma sens tylko dla **tabel** i **skanów**, i tylko jako dodatkowy odczyt uzgadniany z tekstem.
- Tabela parametrów („karta terenu” w wierszach, parametry w kolumnach) to w praktyce gotowy rekord strefy. Korpus ma jedną; to największa niezbadana klasa formatu.
- Rekonstrukcję hierarchii polskiego aktu (rozdział → § → ust. → pkt → lit. → tiret) warto opisać gramatyką zgodną z zasadami techniki prawodawczej i testować osobno od odczytu wartości (metryka: zgodność drzewa z anotacją) `[niezweryfikowane]`.

### B.2 OCR skanów

| Opcja | Zalety | Wady / ryzyka | Status dowodu |
|---|---|---|---|
| Tesseract 5 (obecny) | lokalny, darmowy, deterministyczny | wrażliwy na jakość skanu; myli 1/I/l, 0/O — dokładnie znaki symboli stref (R1) | `[repo]` + jeden publiczny rejestr podaje 26,3 % błędów znakowych na syntetycznie degradowanym polskim zbiorze — źródło słabe, panel własny serwisu `[źródło B48]` |
| Otwarte modele nowszej generacji (rodzina PaddleOCR, modele wizyjno-językowe do OCR) | wyraźnie lepsze na benchmarkach układu i tabel | benchmarki bez polszczyzny prawnej; potrzebny GPU albo usługa | `[źródło B46, B47]`; w polskim benchmarku PUMA modele wizyjne wyprzedzają Tesseract, ale metryka mierzy rozumienie, nie błąd znakowy `[źródło B49]` |
| Usługi chmurowe OCR | dobra jakość, tabele, współrzędne | koszt na stronę, wysyłka dokumentu (tu: publicznego), zależność od dostawcy | `[niezweryfikowane]` — brak niezależnego porównania dla polskiego w tej sesji |
| Odczyt strony modelem wizyjnym ogólnego przeznaczenia | radzi sobie ze słabym skanem i tabelą jednocześnie | **może „naprawić” liczbę zgodnie z oczekiwaniem zamiast ją odczytać**; brak pozycji znaków; koszt | `[wniosek]` — dlatego tylko jako drugi odczyt z uzgodnieniem |
| Korekta po OCR | tania poprawa znanych pomyłek | korekta słownikowa nie może dotykać liczb ani symboli; dla symboli potrzebna osobna reguła | `[wniosek]` |

Nie znalazłem publicznego, niezależnego porównania silników OCR na polskich skanach urzędowych z błędem znakowym `[źródło B48, B49 — brak takiego wyniku]`. Rekomendacja metodyczna: własny mały benchmark (30–50 stron prawdziwych skanów uchwał, transkrypcja człowieka), z trzema metrykami: błąd znakowy, **błąd w liczbach i jednostkach** oraz **błąd w symbolach stref**. Dwie ostatnie są jedynymi, które przekładają się na wynik produktu.

Wzorzec o najlepszym stosunku zysku do ryzyka `[wniosek]`:

1. bramka jakości strony (pewność OCR, udział tokenów spoza słownika, gęstość cyfr),
2. dla stron poniżej progu — drugi, niezależny odczyt (inny silnik albo model wizyjny),
3. wartość przyjęta tylko wtedy, gdy oba odczyty zgadzają się co do **liczby i symbolu**; rozbieżność → `needs_review` z obrazem wycinka strony jako dowodem (cytat tekstowy ze skanu jest dowodem słabym; wycinek obrazu jest mocnym).

### B.3 Ekstrakcja modelem językowym z weryfikacją

**Co pokazują pomiary z pokrewnej dziedziny (strefowanie w USA i Kanadzie):**

| Praca | Metoda | Wynik podawany przez autorów | Źródło |
|---|---|---|---|
| NREL — przepisy lokalne o lokalizacji OZE | model + drzewo decyzyjne z wiedzą ekspercką | 85–90 % trafności, wyniki używane w modelach ilościowych | `[źródło B33]` |
| Esri Canada — regulaminy strefowe w Ontario | modele pytanie-odpowiedź | ok. 70 % | `[źródło B34]` |
| NYU „AI and Zoning” | osadzenia tekstu + GPT, pytania binarne i liczbowe | README nie podaje liczb; artykuł niedostępny w tej sesji | `[źródło B35]` |
| Urban Institute / National Zoning Atlas | NLP na kodeksach z Connecticut, punkt odniesienia: atlas kodowany ręcznie | brak standaryzacji dokumentów utrudnia trafność; rekomendacja: model hybrydowy zmniejszający pracę człowieka | `[źródło B31, B32]` |

Wspólny wniosek tych prac: **sam model nie osiąga jakości wystarczającej do publikacji bez kontroli**, a najlepsze wyniki dają układy „model + reguły/wiedza + człowiek”. To zgodne z decyzją ADR-012, że wartość z modelu jest zawsze kandydatem.

**Wzorce i ich przydatność tutaj** `[wniosek]`, chyba że zaznaczono inaczej:

| Wzorzec | Ocena | Uwagi |
|---|---|---|
| Ekstraktor + deterministyczny weryfikator cytatu (obecne G1–G8) | zachować | to najmocniejszy element obecnej ścieżki; biblioteki z „ugruntowaniem w źródle” robią to samo: mapują każdą ekstrakcję na przedział znaków i odrzucają te bez przedziału `[źródło B50]` |
| Ekstrakcja całej karty strefy jednym wywołaniem | **zmienić na to** | obecne zadanie: 9 parametrów × symbol, blok ≤ 6 000 znaków w maks. 6 częściach. Karta strefy (cały §, z tabelą i przepisem ogólnym, do którego § odsyła) pozwala modelowi rozstrzygać warunki i odwołania; okno modelu (1 mln tokenów wg ADR-012 `[repo]`) nie jest ograniczeniem |
| Model jako **weryfikator/rozjemca** wartości deterministycznych | **dodać** | pytanie zamknięte: „która z wartości {6; 10; 11; 12 m} dotyczy A1MN i pod jakim warunkiem — wskaż cytat”. Odpowiada na 15 błędów nadmiarowych wartości |
| Wielokrotne przebiegi i głosowanie (self-consistency) | tylko dla par spornych | spike PV3-01: stabilne wartości w 9 z 10 bloków `[repo]`; niestabilność jest sygnałem do przeglądu, nie do uśredniania. Koszt rośnie liniowo |
| Zespół dwóch różnych modeli | opcjonalnie w trybie offline | zgodność dwóch niezależnych odczytów to dobry predyktor poprawności; wymaga drugiego dostawcy i osobnej oceny zgodności z ADR-014 |
| Wyjście strukturalne ze schematem | zachować | działa: schemat 30/30 w spike’u `[repo]` |
| Dostrajanie małego modelu | **nie teraz** | brak danych uczących z anotacją ludzką; zbiór ślepy nie może być treningowym |
| Dobór modelu pod opóźnienie | mniej istotny po przejściu offline | w trybie wsadowym liczy się koszt i jakość; interfejs wsadowy jest dostępny dla obecnego modelu (`batchGenerateContent` na liście metod w ADR-012 `[repo]`) |

**Dlaczego obecna ścieżka modelu nie dała zysku** (`backend/app/services/mpzp_parser_hybrid.py`, `application/llm_pipeline.py`, `domain/prompts/mpzp_extraction_v1.md`) `[repo]` → `[wniosek]`:

| Przyczyna | Mechanizm |
|---|---|
| Efekt sufitu | `select_targets` wysyła do modelu tylko pary bez pewnej wartości deterministycznej; na korpusie brakowało 2 z 250 |
| Model tylko dodaje | 15 błędów to wartości nadmiarowe; potok nie ma ścieżki, w której model usuwa lub zawęża wartość rdzenia |
| Te same bloki | model dostaje bloki z tego samego resolvera zakresu; gdy zakres jest zły (R1, R4), model dziedziczy błąd — 9 odrzuceń G7 `scope_unresolved` to Łódź |
| Ten sam uszkodzony tekst | dwie brakujące wartości są w skanie symulowanym; model czyta ten sam wynik OCR, nie obraz |
| Bramki słusznie odrzucają | G5 wymaga liczby dosłownie w cytacie (`raw_value_not_numeric` 3×: kondygnacje słownie w Raszkowie), G6 odrzuca wartości spoza dziedziny (`domain_invalid` 6×, min. intensywność) |
| Zakres zadania | prompt obejmuje 9 parametrów liczbowych; nie obejmuje ustaleń opisowych, czyli tego, czego brakuje w Krakowie |
| Opóźnienie | 69 wywołań / 21 próbek, ok. 1 000 tokenów wyjścia na wywołanie (wliczając rozumowanie); przy analizie 90–113 s termin 90 s daje `deadline_exceeded` |

**Co zmienić:** (1) zadanie — z „uzupełnij braki” na „zweryfikuj i rozstrzygnij zakres” plus „wyciągnij kartę strefy”, (2) kontekst — cały § strefy + przepisy, do których odsyła + słownik symboli aktu, (3) wejście dla skanów — wycinek obrazu strony obok tekstu OCR, (4) oczekiwany wynik — także „plan nie ustala” z cytatem negatywnym tam, gdzie to możliwe, oraz ustalenia opisowe, (5) tryb — wsadowy, poza żądaniem, (6) miara — zbiór ślepy z przypadkami, w których rdzeń zawodzi, bo na obecnym korpusie zysku nie da się wykazać niezależnie od jakości modelu.

### B.4 Odwołania i warunki

| Zjawisko | Przykład z repo | Metoda | Ryzyko |
|---|---|---|---|
| Odwołanie wewnętrzne | „zgodnie z ustaleniami § 11”, „o którym mowa w pkt 3” (Kraków Stare Miasto) | graf odwołań na drzewie struktury: rozpoznanie adresu (§/ust./pkt/lit.), rozwinięcie o jeden poziom, wartość z adresu docelowego dziedziczy warunek z miejsca odwołania | odwołania względne („w ust. 2”) wymagają kontekstu bieżącego §; ograniczyć głębokość do 1–2 |
| Klauzula resztowa | „w pozostałych terenach – minimum 20 %” (Łódź) | zbiór resztowy = symbole objęte nagłówkiem listy − symbole wymienione w innych wierszach tej listy; wymaga słownika symboli aktu | literówki symboli w źródle („6.8MW/U”) — porównywać po normalizacji |
| Lista i zakres symboli | „ZPb.1–ZPb.11, ZPb.14” (Kraków), „1KDZ-11KDZ” (Pisz) | już wdrożone (ADR-021); dodać walidację względem słownika symboli aktu | zakresy przez różne rodziny symboli |
| Wartość warunkowa | „dla budynków z dachem płaskim: 6,0 m” | **warunek ≠ konflikt**: obie wartości zostają, każda z warunkiem (już w ADR-013); kontrakt API musi umieć pokazać więcej niż jedną wartość | spłaszczenie do jednej liczby (wybór min./maks.) jest błędem merytorycznym |
| Wyjątek | „z zastrzeżeniem ust. 4”, „z wyjątkiem terenu 2Up” | wyjątek jako krawędź grafu z polaryzacją ujemną; punkt-liść w § wspólnym jako wyjątek (wdrożone w ADR-021) | wyjątki zapisane opisowo |
| Zależność od rysunku | „w strefie SWZ 22 oznaczonej na rysunku planu” (Łódź) | nie da się rozstrzygnąć z tekstu; status `applicability_unresolved` + wskazanie rysunku | udawanie rozstrzygnięcia |

Dla odwołań i wyjątków model językowy jest dobrym **drugim** czytelnikiem (dostaje § i przepisy docelowe, odpowiada, które wartości obowiązują symbol), ale rozwinięcie adresów i dowód muszą pozostać deterministyczne `[wniosek]`.

### B.5 Metodologia oceny

**Rozmiar próby** (własne obliczenia, przedział Wilsona 95 %):

| Oczekiwany odsetek | Półszerokość przedziału | Potrzebne niezależne obserwacje |
|---|---|---:|
| 0,90 | ±0,05 | ok. 140 |
| 0,90 | ±0,03 | ok. 385 |
| 0,95 | ±0,02 | ok. 455 |

Obserwacje **nie są niezależne**: pary z jednego dokumentu mylą się razem (tu: 26 błędów w 4 próbkach). Efekt grupowania = 1 + (m − 1)·ρ; przy 15 parach na dokument i korelacji wewnątrzdokumentowej 0,3 daje to ok. 5, czyli 250 par jest warte ok. 50 niezależnych. Liczy się więc **liczba dokumentów i gmin**, nie par `[wniosek]`.

| Element | Propozycja | Uzasadnienie |
|---|---|---|
| Wielkość | ≥ 60 dokumentów z ≥ 40 gmin, ≥ 10 województw; 2–3 strefy na dokument (150–180 stref, ok. 800–1 000 par) | przy grupowaniu daje przedział ok. ±0,05–0,06 dla wyniku łącznego; obecny plan v2 (≥ 20 próbek, ≥ 10 gmin) wystarcza do wykrycia klas błędów, nie do liczby na bramkę |
| Warstwy | PDF tekstowy / tabela / prawdziwy skan / HTML-wypis × wielkość gminy × rok uchwały (przed 2004, 2004–2015, po 2015) | formaty rzadkie nadreprezentować i raportować z wagami |
| Dobór | **losowy** z operatu (np. akty w RU + lista gmin z KIMPZP), nie „ciekawe przypadki” | obecne korpusy dobierano celowo |
| Jednostka | **działka** → uchwała → symbol → wartości | mierzy tor produkcyjny bez podpowiedzi |
| Anotacja | dwie osoby niezależnie, na 100 % zbioru; trzecia rozstrzyga | obecne anotacje wykonał asystent AI; narzędzie nie może być sędzią we własnej sprawie |
| Zgodność | osobno: obecność parametru (κ Cohena ≥ 0,8), wartość (zgodność dokładna ≥ 0,95), zakres i warunek (α Krippendorffa ≥ 0,8) | różne rodzaje sporu wymagają różnych miar `[niezweryfikowane — progi umowne]` |
| Ślepota | dokumenty niewidziane przez nikogo, kto zmienia parser; wyniki tylko zbiorcze; ograniczona liczba „otwarć” (np. raz na wydanie) | każde obejrzenie błędów zamienia zbiór w rozwojowy — tak stało się z podziałem `final` |
| Rotacja | co kwartał dolosować 10–15 dokumentów; stare przenosić do rozwojowych | chroni przed powolnym przeuczeniem |
| Raportowanie | przedziały z bootstrapu po **gminach**, nie po parach | obecnie bootstrap po próbkach — dobrze, ale gmin jest 13 |

### B.6 Architektura: offline czy w żądaniu

| Kryterium | W żądaniu (obecnie) | Indeks offline per akt |
|---|---|---|
| Opóźnienie | 90–113 s dla Krakowa `[zadanie]`; model +25 s p50 `[repo]` | odczyt z bazy, sekundy; pierwsza analiza w nowej gminie w kolejce |
| Koszt modelu | ok. 0,016 USD na strefę `[zadanie]`, płacony przy każdej analizie bez trafienia cache | płacony raz na wersję aktu; tryb wsadowy tańszy `[niezweryfikowane — cennik]` |
| Jakość | jeden przebieg pod presją czasu | kilka odczytów, uzgadnianie, przegląd człowieka przed publikacją |
| Aktualność | zawsze bieżący dokument | wymaga wykrywania zmian aktu (skrót dokumentu, daty z RU: `obowiazujeOd`, `dokumentZmieniajacy`) |
| Odpowiedzialność | błąd dotyka jednej analizy | błąd powiela się, ale jest **naprawialny raz** i audytowalny |
| Pokrycie | dowolna gmina, o ile odkrycie zadziała | zaczyna się od gmin z ruchem; reszta — tryb awaryjny w żądaniu z jawnym statusem |

Rekomendacja `[wniosek]`: tor dwutorowy. Indeks offline jako źródło podstawowe (rekord: akt → wersja → strefa → parametr → dowód → status przeglądu), przetwarzanie w żądaniu tylko deterministyczne i tylko jako tryb awaryjny dla aktu spoza indeksu, z jednoczesnym wstawieniem aktu do kolejki. Model wyłącznie offline. Tak też działają komercyjni dostawcy danych strefowych za granicą: dane przygotowuje się wcześniej i odświeża okresowo (Regrid: miesięcznie `[źródło B25]`; LandTech: plany digitalizowane „zwykle w ciągu miesiąca” `[źródło B30]`).

---

## C. Konkurencja i źródła danych

Pełna macierz: [`mpzp-competitor-matrix.csv`](mpzp-competitor-matrix.csv). Poniżej skrót. Ograniczenie: oceniałem wyłącznie strony publiczne; niczego nie zamawiałem ani nie zakładałem kont, więc „co faktycznie jest w raporcie” znam tylko z deklaracji dostawców.

### C.1 Polska — źródła publiczne

| Źródło | Co niesie o MPZP | Parametry stref | Dowód |
|---|---|---|---|
| **Rejestr Urbanistyczny**, WFS `app-mpzp` | 3 typy: akt (granica, tytuł, status, daty), dokument formalny (łącze do uchwały), rysunek (łącze do rastra) | **brak**; brak też wydzieleń | `[pomiar]` GetCapabilities; opłaty i warunki: „brak ograniczeń” |
| RU — stan zasilenia 2026-11-11 | 7 240 aktów, 12 641 dokumentów, 9 180 rysunków | — | `[pomiar]` `resultType=hits` |
| RU — harmonogram | działa od 1 lipca 2026; do 30 listopada 2026 dane mogą być niepełne; rozszerzenie danych przestrzennych MPZP i ich udostępnianie przesunięte na **1 lipca 2029** | — | `[źródło B2, B3, B4, B5]` |
| Schemat APP 3.0 | `StrefaPlanistyczna` (plan ogólny) ma pola: maks. nadziemna intensywność, maks. udział powierzchni zabudowy, maks. wysokość, min. udział powierzchni biologicznie czynnej. Typy ogólne `WydzieleniePlanistyczne` i `Regulacja` mają tylko symbol, oznaczenie, geometrię i status; jedynymi typami pochodnymi są obiekty planu ogólnego | dla MPZP **nie przewidziano** | `[repo]` `backend/tests/fixtures/ru/planowaniePrzestrzenne_3_0.xsd` |
| **KIMPZP** (GUGiK), WMS | zlepek usług gmin: 2 380 usług, w tym 661 wektorowych i 1 650 rastrowych (suma składników 2 311 — rozbieżność na stronie usługi); warstwy `granice`, `raster`, `wektor-*` | zależnie od gminy, tylko przez GetFeatureInfo, bez kontraktu | `[źródło B6]`; ok. 43,8 mln wywołań w I kw. 2026 `[źródło B7]` |
| e-Wyrys (gov.pl) | dokument informacyjny o **planie ogólnym** dla wskazanego terenu | parametry stref POG | wzmianka w wynikach wyszukiwania; strony nie otwierałem `[niezweryfikowane]` |
| Geoportale gmin / BIP | uchwały PDF/HTML/skany; część ma WFS wydzieleń (Kraków) | w tekście uchwały | `[repo]` `docs/data_sources/mpzp_contracts.md` |

**Próbka GML z RU (2026-11-11)** `[pomiar]` — 120 aktów (3 strony po 40 z pozycji 0, 4 800, 7 100; pozycja 2 400 zwróciła HTTP 400) i 174 dokumenty (3 strony po ok. 60):

| Miara | Wynik |
|---|---|
| gminy w próbce aktów | 19 (przestrzenie nazw), silnie skupione: jedna gmina = 37 aktów |
| akty z geometrią zasięgu i tytułem | 120/120 |
| akty z powiązanym dokumentem uchwalającym | 109/120 |
| akty z rysunkiem | 113/120 |
| akty z jakimkolwiek atrybutem parametrów lub wydzieleń | **0/120** (schemat ich nie ma) |
| status „prawnie wiążący” / „w opracowaniu” / „w trakcie przyjmowania” | 107 / 11 / 2 |
| dokumenty z łączem do pliku | 174/174 |
| łącza kończące się plikiem PDF / dziennik urzędowy / inne | 145 / 15 / 14 |
| hosty łączy | geoportal miejski 60, portal mapowy dostawcy (e-mapa.net) 47, BIP-y 27+, dziennik wojewódzki 15, RU 8, platforma dostawcy (voxly.pl) 6, zasoby OnGeo 1 |

Odpowiedź na pytanie ze zlecenia: **odsetek gmin publikujących w RU parametry stref MPZP w postaci ustrukturyzowanej wynosi 0 — nie z powodu zaniedbań gmin, lecz dlatego, że usługa i schemat takich danych nie przewidują.** RU jest natomiast dobrym źródłem **łącza do uchwały** (100 % w próbce) i granicy aktu. Próbka jest mała i skupiona; nie jest oszacowaniem dla kraju.

### C.2 Polska — dostawcy systemów dla gmin

| Dostawca | Co robi | Znaczenie |
|---|---|---|
| Geo-System (e-mapa.net, iGeoPlan) | prowadzi rejestr MPZP gmin; wypisy z MPZP zamawiane online i generowane automatycznie w kilka minut (od 2018 r., pierwsze wdrożenie: Chełm); od lipca 2026 wypisy i wyrysy z planu ogólnego ze wskaźnikami | żeby wygenerować wypis, system musi mieć **ustalenia tekstowe przypisane do wydzieleń** — to dane, których produkt nie ma. `[źródło B19, B20, B21]`; liczba gmin: nieustalone |
| GISON | SIP dla gmin (portal `sip.gison.pl`) | `[źródło B22]`; funkcje dla MPZP: nieustalone |
| GIAP / Voxly | łącza do dokumentów części gmin w RU prowadzą do `voxly.pl` | `[pomiar]`; opis produktu: nieustalone |
| OnGeo (jako dostawca) | jedno łącze dokumentu w próbce RU prowadzi do `resources.ongeo.pl/dokumenty/mpzp/…` | `[pomiar]` → firma hostuje dokumenty planistyczne co najmniej jednej gminy `[wniosek]` |

Wniosek `[wniosek]`: w Polsce realną, nieodtwarzalną z publicznych usług przewagę danych mają **dostawcy systemów gminnych**, bo dane wprowadza się u nich przy obsłudze gminy (na podstawie umowy). Ta przewaga jest jednak pocięta na gminy i dostawców i — z tego, co widać publicznie — służy obsłudze urzędu, nie krajowemu produktowi.

### C.3 Polska — serwisy komercyjne dla kupujących i inwestorów

| Serwis | Model | Co deklaruje o MPZP | Deklarowana baza | Dowód |
|---|---|---|---|---|
| **OnGeo.pl** — Raport o Terenie | płatny raport PDF, ok. 10–100 zł; dane GIS/CAD | nazwa i numer uchwały, granice planu, przeznaczenie terenu z powierzchnią i udziałem %; dla planu ogólnego — wskaźniki. Czy podaje wskaźniki **z MPZP**: nieustalone | „dane źródłowe w formie bazy danych wektorowych”, własna zharmonizowana baza; źródeł MPZP nie wymienia | `[źródło B9, B10, B11, B12]` |
| **CenaDzialki.pl** | raporty 9,99 / 119 / 149 zł; płatności „w ostatnich testach” | maks. wysokość, kondygnacje, intensywność, linia zabudowy, dach — „odczyt AI” z uchwały; uchwała w PDF | źródła ogólne (GUGiK, Geoportal, GDOŚ, ISOK, GUNB…); kanał MPZP niewskazany | `[źródło B13]` |
| **Terenoskop.pl** | 49–149 zł za raport | przeznaczenie i „parametry zabudowy” z planu, gdzie znaleźć uchwałę i rysunek; źródło i data przy każdym wyniku | „rejestr gminy” i „krajowa integracja MPZP”; „ten sam zestaw sprawdzeń” dla 2 479 gmin | `[źródło B14]` |
| **Q Development** | 349 / 990 / od 5 900 zł; raport w 1–3 dni robocze | przeznaczenie, wysokość, intensywność, linia zabudowy, kąt dachu; „analiza tekstu planu (AI)” + weryfikacja przez architekta | POG, ortofoto, GESUT, RCN, GDOŚ; kanał MPZP niewskazany | `[źródło B15]` |
| **Certyfikatomat.pl** | 129 / 159 zł | czy działka jest w planie i co z tego wynika; bez deklaracji parametrów liczbowych | „krajowa integracja miejscowych planów”; „nie uzupełniamy luk domysłami” | `[źródło B16]` |
| **Lander** | wersja demonstracyjna, operator nieujawniony | asystent AI odpowiadający o MPZP „z odniesieniami do konkretnych przepisów” | nieustalone | `[źródło B18]` |
| GdzieLezyProblem.pl | raport z werdyktem i czatem AI (wg wyników wyszukiwania) | nieustalone — strona zwróciła HTTP 521 | nieustalone | `[źródło B17]` |
| Portale ogłoszeniowe | — | nie znalazłem publicznego opisu funkcji pokazującej parametry MPZP przy ogłoszeniu | nieustalone | — |

Obserwacje `[wniosek]`:

- Serwisy podające parametry liczbowe z MPZP (CenaDzialki, Q Development) wprost mówią, że **czyta je model z tekstu uchwały**, a droższy wariant dokłada człowieka. To ta sama metoda co w tym produkcie, bez widocznej przewagi danych.
- Serwisy nastawione na „werdykt” (Certyfikatomat, Terenoskop) opierają się na KIMPZP i ograniczają do faktu objęcia planem, przeznaczenia i łącza — czyli do tego, co da się uzyskać bez parsowania.
- **Nikt nie publikuje miar jakości** odczytu ani sposobu oznaczania niepewności pojedynczej wartości. Cytat, strona, warunek i pewność przy każdej wartości to realny wyróżnik tego produktu — o ile przełoży się na pokrycie.
- OnGeo ma najmocniejszą pozycję danych przestrzennych (własna baza wektorowa, relacje z gminami), ale publicznie nie deklaruje wskaźników z tekstu MPZP.

### C.4 Zagranica — produkty

| Produkt | Kraj | Skąd dane strefowe | Dowód |
|---|---|---|---|
| Zoneomics | USA | własny system do pozyskiwania i standaryzacji kodeksów i map; zespół aktualizuje jurysdykcje na żądanie; deklaruje 20 000 gmin | `[źródło B24]` |
| Regrid — Standardized Zoning | USA | **dane od Zoneomics** dołączone do działek; pola m.in. maks. wysokość, FAR, pokrycie działki; ponad 6 000 gmin; aktualizacja miesięczna | `[źródło B25, B26]` |
| TestFit | USA | dane strefowe od Zoneomics (FAR, pokrycie, odległości, wysokość) w narzędziu projektowym | `[źródło B27]` |
| Autodesk Forma | globalnie | brak własnych danych strefowych; integracje (m.in. Zoneomics, Archistar, dane GIS) | `[źródło B28]` |
| Gridics | USA | „kalibracja” kodeksu strefowego miasta do silnika reguł, testowana z urzędem; wdrożenie „w 6 tygodni lub mniej”; miasto jest klientem | `[źródło B23]` |
| Archistar | Australia | „reguły planistyczne z ponad 25 000 źródeł”; w NSW państwo utrzymuje wektorowe warstwy m.in. wysokości zabudowy; metoda digitalizacji tekstu: nieustalone | `[źródło B29]` |
| LandTech (LandInsight) | Wielka Brytania | dane rządowe i samorządowe + własna obróbka; plany lokalne „digitalizowane” zwykle w ciągu miesiąca; z otwartego zbioru rządowego ponad 17 % rekordów wymagało korekty | `[źródło B30]` |
| National Zoning Atlas | USA | ręczne kodowanie przez zespoły; badania nad automatyzacją | `[źródło B31, B32]` |

Wzorzec `[wniosek]`: (1) rynek amerykański skonsolidował się wokół **jednego hurtowego dostawcy danych**, którego dane odsprzedają inni — przewaga to proces i pokrycie, nie tajne źródło; (2) alternatywą jest model „miasto jako klient” (Gridics), gdzie urząd współtworzy i sprawdza dane; (3) narzędzia projektowe danych nie wytwarzają, tylko je kupują.

### C.5 Zagranica — standardy danych planistycznych

| Standard | Czy plan szczegółowy jest maszynowo czytelny u źródła | Kto prowadzi | Uwagi | Dowód |
|---|---|---|---|---|
| **XPlanung / XPlanGML** (Niemcy) | **tak, dla nowych planów** — przy pełnej wektoryzacji ustalenia są atrybutami obiektów, a ustalenia tekstowe przypisuje się do obiektów; plany dawne często tylko jako raster z granicą | gminy; standard utrzymuje XLeitstelle | decyzja IT-Planungsrat z 2017 r., systemy zgodne do lutego 2023; gminy wymagają XPlanGML od wykonawców (np. Norymberga od 1.04.2023). Odsetek dawnych planów w pełnej wektoryzacji: nieustalone | `[źródło B36, B37, B38]` |
| **IMRO → STOP/TPOD** (Holandia) | **tak** — plany obiektowe publikowane centralnie; nowy system ma reguły powiązane z lokalizacjami i „reguły stosowalne”; migracja do 2032 r., w 2025 r. standard przejściowy rósł szybciej niż docelowy | gminy; centralny system państwowy | pokazuje, że nawet dojrzały system przechodzi wieloletnią migrację | `[źródło B39, B40]` |
| **Géoportail de l’Urbanisme / standard CNIG** (Francja) | **częściowo** — strefy są wektorowe i obowiązkowo publikowane (od 2020 r.; publikacja warunkuje wykonalność), ale **regulamin strefy to PDF** wskazany nazwą pliku w atrybucie strefy; brak pól wysokości czy pokrycia | gminy; portal państwowy | najbliższy odpowiednik sytuacji Polski po 2029 r. | `[źródło B41, B42]` |
| **Plandata.dk** (Dania) | **tak, w zakresie kluczowych wskaźników** — gminy mają obowiązek zgłaszać plany cyfrowo; typowe ustalenia zakresu zabudowy to procent zabudowy, wysokość i liczba kondygnacji; dla w pełni cyfrowych planów gminnych PDF nie jest już obowiązkowy | gminy; rejestr państwowy z API | wzorzec „kilka pól liczbowych przy każdym planie” | `[źródło B43, B44, B45]` |
| Polska — APP 3.0 | **nie dla MPZP** (granica aktu + łącza); **tak dla stref planu ogólnego** | gminy; RU | rozszerzenie danych MPZP odroczone do 1.07.2029; zakres rozszerzenia (czy obejmie wskaźniki): nieustalone | `[repo]`, `[źródło B4]` |

### C.6 Odpowiedzi wprost

**(1) Na jakiej bazie wyświetlają MPZP najważniejsi gracze w Polsce?**

- Serwisy publiczne (Geoportal, RU): granice aktów, rysunki rastrowe, łącza do uchwał; treści ustaleń nie przetwarzają.
- Serwisy raportowe: KIMPZP i usługi gmin dla faktu objęcia planem, przeznaczenia i łącza `[źródło B14, B16]`; parametry liczbowe — tam, gdzie są deklarowane — z **odczytu tekstu uchwały modelem językowym**, czasem z weryfikacją człowieka `[źródło B13, B15]`.
- OnGeo: własna zharmonizowana baza wektorowa; źródła MPZP i sposób pozyskania wskaźników — **nieustalone**.
- Dostawcy systemów gminnych: dane wprowadzone przy obsłudze gminy (ustalenia przypisane do wydzieleń), widoczne w portalach gmin i w generowanych wypisach `[źródło B19, B21]`.

**(2) Czy ktoś ma przewagę danych nie do odtworzenia z publicznych źródeł?**

- **Tak, dostawcy systemów gminnych** — ale tylko w „swoich” gminach i na mocy umów z gminami; publicznie nie widać, by budowali z tego produkt krajowy `[wniosek]`.
- **Prawdopodobnie OnGeo** w zakresie geometrii wydzieleń — skala i licencje: nieustalone.
- **Nie widać takiej przewagi u nowych serwisów AI** — korzystają z tych samych publicznych źródeł.
- Nikt nie ma (bo nie istnieje) krajowego, urzędowego zbioru parametrów stref MPZP.

**(3) Co z tego wynika dla strategii danych?**

1. Parsowanie tekstu pozostaje konieczne co najmniej do połowy 2029 r., a dla planów dawnych znacznie dłużej (doświadczenie Niemiec i Holandii: dane dawnych planów uzupełnia się latami).
2. Trwałą wartością jest **własny, wersjonowany indeks**: akt → strefa → parametr → dowód → status przeglądu. Tego nie ma nikt publicznie i tego nie da się szybko skopiować.
3. Przewagą konkurencyjną do pokazania jest **wiarygodność**: dowód przy wartości, jawne „plan nie ustala”, opublikowane miary na zbiorze ślepym.
4. RU traktować jako kanał podstawowy dla odkrycia aktu i dokumentu wszędzie, gdzie gmina go zasiliła; KIMPZP jako uzupełnienie. Śledzić schemat APP (pojawienie się typów wydzieleń MPZP).
5. Rozważyć drogę „gmina/dostawca jako partner” (zgoda na użycie wektora wydzieleń, wymiana: korekty błędów w zamian za dane) — to jedyny sposób na dane, których tekst nie niesie: geometrię stref i przypisanie działka → symbol.

---

## D. Rekomendacje i plan

Pozycje w formie zadań: [`mpzp-parser-backlog.md`](mpzp-parser-backlog.md). „Zysk” podaję jako oczekiwanie z niepewnością; **żadna liczba zysku nie jest wynikiem pomiaru** — pomiar umożliwi dopiero MP-01/MP-02.

### D.1 Plan uporządkowany

| ID | Cel i zmiana | Oczekiwany zysk (niepewność) | Ryzyko | Koszt / opóźnienie | Zależy od | Rozm. | Kryterium akceptacji (na zbiorze ślepym) |
|---|---|---|---|---|---|---|---|
| **MP-01** | Zbiór ślepy v2: ≥ 60 dokumentów, ≥ 40 gmin, dobór losowy warstwowy, dwie osoby + rozstrzygający, jednostka: działka | nie poprawia jakości — umożliwia jej poznanie; odblokowuje bramkę przełączenia (pewne) | koszt pracy ludzi; spór o definicje parametrów | 15–25 osobodni anotacji; 0 kosztu modeli | decyzje właściciela 1–3 | L | walidator profilu `final-v2` bez braków; zgodność anotatorów: obecność κ ≥ 0,8, wartość ≥ 0,95; skrót zamrożenia zapisany przed pierwszym uruchomieniem silnika |
| **MP-02** | Ewaluator „od działki” bez podpowiedzi symboli, z lejkiem etapów na zamrożonych odpowiedziach usług | ujawnia, gdzie giną przypadki; spodziewam się, że > 50 % strat leży przed parserem (średnia pewność, na podstawie smoke) | zamrożone odpowiedzi usług starzeją się | bez kosztu modeli | MP-01 (prawda podstawowa) | M | raport lejka z licznikami i przedziałami po gminach dla 5 etapów; deterministyczny w dwóch biegach |
| **MP-03** | Kontrakt API: status wartości (`stated` / `not_stated_in_text` / `on_drawing` / `unresolved` / `not_checked`) z powodem i cytatem; lista ustaleń opisowych; wiele wartości z warunkami | usuwa klasę „puste pola bez wyjaśnienia” (Kraków: 4 z 5 stref smoke) — wysoka pewność | zmiana kontraktu dla frontendu i PDF; pokusa nadużycia `not_stated` | brak wpływu na opóźnienie | — | M | na zbiorze ślepym: dla par bez wartości w anotacji odsetek z poprawnym powodem ≥ 0,9; 0 przypadków `not_stated_in_text`, gdy anotacja ma wartość |
| **MP-04** | Symbole: słownik symboli aktu (z legendy, listy przeznaczeń, nagłówków), dopasowanie odporne na pomyłki OCR (I/1/l, O/0, spacje, kropki) **tylko gdy jednoznaczne w słowniku**; odrzucanie nie-symboli | usuwa R1 (12 z 26 błędów korpusu) i poprawia odkrywanie symboli z 0,234; skala na prawdziwych skanach nieznana | fałszywe scalenie dwóch realnych symboli — stąd warunek jednoznaczności | znikomy | — | M | recall symboli bez podpowiedzi ≥ 0,8; 0 błędnych przypisań stref na skanach zbioru ślepego; 0 „symboli” niebędących symbolami |
| **MP-05** | Odkrywanie: RU jako kanał podstawowy aktu i dokumentu (granica → dokument uchwalający → łącze), KIMPZP uzupełniająco; reguła wyboru aktu przy kilku (obowiązujący plan + zmiany jako łańcuch) zamiast braku wyniku | zmniejsza 25/30 strat ze smoke; wielkość zależy od zasilenia RU (średnia–niska pewność: 3 z 7 gmin korpusu miały 0 aktów) | RU niepełny do 30.11.2026 i później; błędne łącza gmin | mniej żądań do KIMPZP → krócej | — | M | w lejku MP-02: etap „akt wskazany” ≥ 0,85 i „dokument właściwy” ≥ 0,8 dla gmin obecnych w RU; przy kilku aktach wynik z jawnym łańcuchem, nie pusty |
| **MP-06** | Indeks offline: rejestr aktów per gmina, wersje (skrót dokumentu), wyniki stref, status przeglądu, kolejka przeglądu człowieka; analiza czyta z indeksu | opóźnienie sekcji MPZP z dziesiątek sekund do < 2 s dla aktów w indeksie (wysoka pewność); jakość rośnie przez przegląd | odpowiedzialność za utrwalony błąd; koszt przeglądu; nieaktualność | praca wsadowa; magazyn danych | MP-03, MP-05 | L | p95 czasu sekcji MPZP < 2 s dla aktów w indeksie; każda wartość ma wersję aktu, datę i status przeglądu; zmiana skrótu dokumentu unieważnia wpis w ≤ 24 h |
| **MP-07** | Nowa rola modelu (tylko offline, wsadowo): (a) rozjemca zakresu przy wielu wartościach, (b) ekstrakcja karty strefy z całego §, (c) drugi odczyt dla luk leksykonu; wynik nadal `ai_candidate` po bramkach | celuje w 15 błędów nadmiarowych wartości i długi ogon sformułowań; spodziewany zysk dokładności wartości o kilka punktów procentowych (niska pewność — brak pomiaru) | model „rozstrzyga” źle z pewnością siebie; zmiana promptu unieważnia przypięcie i złote odpowiedzi | koszt rzędu centów na akt; zero wpływu na czas żądania | MP-01, MP-06 | M | sparowane porównanie na zbiorze ślepym: dokładność wartości wyższa o ≥ 3 p.p. przy precision nie niższej (test McNemara, p < 0,05) albo decyzja „nie wdrażać”; 0 przyjętych wartości bez zweryfikowanego cytatu |
| **MP-08** | OCR: bramka jakości strony, drugi odczyt słabych stron (inny silnik lub model wizyjny), przyjęcie tylko przy zgodności liczby i symbolu; dowód = wycinek obrazu; własny benchmark na prawdziwych skanach | usuwa R2 i wzmacnia MP-04; brak danych o prawdziwych skanach (niska pewność co do skali) | „naprawianie” liczb przez model wizyjny — stąd reguła zgodności | drugi odczyt tylko offline | MP-01 (≥ 10 prawdziwych skanów) | M | na skanach zbioru ślepego: błąd w liczbach i symbolach ≤ 2 %; end-to-end ze źródłem ≥ 0,8; każda wartość ze skanu ma wycinek obrazu |
| **MP-09** | Klauzule resztowe i listy „w terenie X – …”: zbiór resztowy liczony ze słownika symboli; wiersz listy jako jednostka zakresu | usuwa R4/R5 (6 błędów); częstość w kraju nieznana | błędny zbiór resztowy przy niepełnym słowniku → wtedy `unresolved`, nie zgadywanie | znikomy | MP-04 | M | na dokumentach z listami w zbiorze ślepym: 0 wartości z cudzego wiersza; klauzula resztowa przypisana poprawnie ≥ 0,9 |
| **MP-10** | Dowód z własnego bloku przy identycznych zapisach w sąsiednich § | usuwa R3 (6 błędów źródła); wysoka pewność | niskie | znikomy | — | S | `source_consistent` ≥ 0,98 na PDF tekstowych zbioru ślepego |
| **MP-11** | Graf odwołań (§/ust./pkt/lit.), głębokość ≤ 2, warunek dziedziczony | odblokowuje ustalenia z odwołaniami (2 znane przypadki; częstość nieznana) | odwołania względne; pętle | znikomy | MP-03 | M | na parach anotowanych jako „przez odwołanie”: poprawne rozwinięcie ≥ 0,85; 0 wartości przypisanych przez odwołanie bez cytatu obu miejsc |
| **MP-12** | Tabele parametrów: rozpoznanie tabeli-karty, wiersz = strefa lub parametr; drugi odczyt narzędziem układu, uzgodnienie | nieznany — korpus ma 1 tabelę | przesunięcia kolumn dają błędne, ale wiarygodnie wyglądające wartości | offline | MP-01 (≥ 5 tabel) | M | na tabelach zbioru ślepego: dokładność wartości ≥ 0,95, 0 pomyłek stref |
| **MP-13** | Przełączenie domyślnego trybu z `legacy` na `v3` (deterministyczny, bez modelu) | `legacy` zwraca wartości spoza sekcji (224 na 41 stref `[repo]`); `v3` — 0 | regresje na nieznanych układach | brak | MP-01, MP-02 | S | bramka PV3-17 policzona na zbiorze ślepym: precision ≥ 0,95, `source_consistent` ≥ 0,98, brak regresji względem `legacy` w teście sparowanym |
| **MP-14** | Polityka danych od gmin i dostawców: wniosek o zgodę Kraków MSIP; wzór prośby o wektor wydzieleń; kanał zgłaszania korekt | jedyne źródło geometrii stref; w Krakowie usuwa `MPZP_VECTOR_UNAVAILABLE` | odmowa; różne licencje | czas kalendarzowy, nie inżynierski | decyzja 6 | M | ≥ 1 podpisana zgoda; rejestr warunków licencji per źródło w katalogu |
| **MP-15** | Strażnik schematu RU/APP: cykliczne sprawdzenie GetCapabilities i XSD pod kątem nowych typów MPZP | wczesne wykrycie danych ustrukturyzowanych | brak | znikomy | — | S | alert przy zmianie listy typów lub przestrzeni nazw; test na zamrożonych odpowiedziach |
| **MP-16** | Leksykon: znane luki („wysokość elewacji lub attyki”, „do kalenicy”, linia zabudowy z odległością) z ponowną kalibracją | 4 z 7 znanych braków `mpzp_live`; niski zysk ogólny | dostrajanie do znanych dokumentów | znikomy | po MP-01 | S | brak regresji na zbiorze ślepym; poprawa wyłącznie na rozwojowym nie jest akceptacją |
| **MP-17** | Rozpoznanie: czy dzienniki wojewódzkie udostępniają XML aktu | jeśli tak — struktura §/ust./pkt bez parsowania dla nowszych aktów | może skończyć się wynikiem negatywnym | 1–2 dni | — | S | notatka z wynikiem dla ≥ 5 dzienników i decyzją |

### D.2 Czego nie warto robić

| Pomysł | Dlaczego nie |
|---|---|
| Dalsze strojenie leksykonu i resolvera na obecnych 21 próbkach | wynik ≈ 1,0 już niczego nie mierzy; każda poprawka zwiększa przeuczenie |
| Model w żądaniu użytkownika | +25 s p50 przy zerowym zysku; termin 90 s i tak wycina go w Krakowie |
| Dostrajanie własnego małego modelu teraz | brak danych uczących z anotacją ludzką; zbiór ślepy nie może nimi być |
| Czytanie całych uchwał modelem wizyjnym zamiast potoku | utrata dokładnych cytatów, ryzyko „naprawiania” liczb, koszt; sens tylko jako drugi odczyt słabych stron |
| Wektoryzacja kolorów z rastrów KIMPZP | ADR-004 słusznie tego zabrania; błąd granicy jest niewidoczny dla użytkownika |
| Traktowanie warstw „wektor” KIMPZP jako geometrii | to obraz WMS; brak kontraktu i licencji na dane |
| Czekanie na dane ustrukturyzowane z RU | najwcześniej 1.07.2029, zakres nieznany, dawne plany jeszcze później |
| Ręczna digitalizacja kraju własnymi siłami | skala nieadekwatna; lepiej: indeks sterowany ruchem + przegląd tylko wartości spornych |
| Jedna liczba „pewności” jako substytut dowodu | kalibracja pochodzi z korpusu rozwojowego; najpierw zbiór ślepy |

### D.3 Decyzje właściciela

| # | Decyzja | Rekomendacja | Konsekwencja „tak” | Konsekwencja „nie” |
|---|---|---|---|---|
| 1 | Kto anotuje zbiór ślepy (dwie osoby + rozstrzygający) i w jakim budżecie | dwie osoby z praktyką czytania planów; 15–25 osobodni | wiarygodna liczba, odblokowana bramka | wszystkie dalsze decyzje „na wiarę” |
| 2 | Rozmiar zbioru: 20 próbek / 10 gmin (obecny plan) czy 60 dokumentów / 40 gmin | etapami: najpierw 20/10 jako zbiór diagnostyczny, potem do 60/40 | liczba nadaje się do bramki i do publikacji | przy 20/10 przedziały za szerokie na decyzję o przełączeniu |
| 3 | Operat losowania i lista do pobrania (wymóg planu v2) | losowanie z aktów RU + dolosowanie gmin spoza RU z KIMPZP | brak stronniczości doboru | zbiór znów „z ciekawych przypadków” |
| 4 | Zmiana kontraktu API (statusy braku, ustalenia opisowe, wiele wartości) | tak, jako wersja kontraktu z okresem przejściowym | znika klasa „puste pola”; praca we frontendzie i PDF | Kraków i podobne plany dalej wyglądają jak awaria |
| 5 | Architektura: indeks offline z kolejką przeglądu | tak; zacząć od gmin z ruchem | szybkie odpowiedzi, naprawialne błędy; potrzebna rola przeglądającego | opóźnienie 90 s+ i model bez sensu ekonomicznego |
| 6 | Kto przegląda kolejkę i jaki jest próg publikacji bez przeglądu | wartości zgodne w dwóch odczytach publikować jako „odczyt automatyczny”; sporne tylko po przeglądzie | jasna odpowiedzialność | wszystko „do weryfikacji” — mała użyteczność |
| 7 | Model: zostawić wyłączony w żądaniu, przenieść do trybu wsadowego | tak; do czasu MP-01 nie zapisywać ewaluacji w przypięciu | koszt pod kontrolą, brak wpływu na czas | płatne wywołania bez zysku |
| 8 | Polityka pozyskania danych: wniosek do Krakowa (MSIP) i rozmowy z dostawcami systemów gminnych | tak; jeden pilotaż | geometria stref i przypisanie działka → symbol | w miastach bez wektora wynik zawsze „z obniżoną pewnością” |
| 9 | Podstawa prawna przechowywania i ponownego użycia tekstów uchwał i ich skrótów w indeksie | potwierdzić z prawnikiem (akty prawa miejscowego co do zasady nie są przedmiotem prawa autorskiego `[niezweryfikowane]`; regulaminy serwisów to osobna kwestia) | indeks bez ryzyka | ograniczenie do łączy i przetwarzania w locie |
| 10 | Czy publikować miary jakości na zbiorze ślepym | tak, po MP-01 | wyróżnik rynkowy | brak dowodu przewagi |

### D.4 Plan pierwszych dwóch tygodni

| Dzień | Praca | Wynik |
|---|---|---|
| 1–2 | Decyzje 1–3; losowanie operatu z RU (aktów jest 7 240) i lista do zatwierdzenia; definicje parametrów dla anotatorów | zatwierdzona lista ok. 36 dokumentów do przesiewu |
| 1–3 | MP-03: projekt kontraktu (statusy braku, ustalenia opisowe, wiele wartości) + przegląd z frontendem | ADR i schemat |
| 2–4 | MP-02: szkielet ewaluatora „od działki” na istniejących fixtures KIMPZP/RU; lejek dla 30 działek korpusu referencyjnego z ręcznie ustaloną prawdą dla ≥ 15 z nich | pierwszy lejek z licznikami |
| 3–6 | Przesiew i migawki dokumentów; anotacja pierwszych 10 dokumentów przez dwie osoby; pomiar zgodności i poprawka protokołu | zgodność anotatorów, poprawiony protokół |
| 4–7 | MP-04 i MP-10 (deterministyczne, niezależne od zbioru): słownik symboli, dopasowanie odporne na OCR, dowód z własnego bloku | zmiany + testy regresji; bez strojenia na zbiorze ślepym |
| 6–9 | MP-05: RU jako kanał podstawowy dokumentu; reguła łańcucha aktów | lejek MP-02 przed i po |
| 8–10 | Anotacja do 20 dokumentów; zamrożenie zbioru diagnostycznego; **pierwsze uruchomienie** `legacy` i `v3` na zbiorze ślepym | pierwsza niezależna liczba; lista klas błędów |
| 10 | Przegląd wyników z właścicielem: korekta kolejności MP-06…MP-12 wg realnych klas błędów; decyzje 5–8 | zaktualizowany backlog |

---

## Czego nie udało się ustalić

1. Czy plan „Stare Miasto” w Krakowie ustala gabaryty na rysunku lub przez odwołanie do stanu istniejącego (wymaga przeglądu człowieka).
2. Rzeczywistej skuteczności toru produkcyjnego — smoke nie ma prawdy podstawowej.
3. Jakości na prawdziwych skanach i na tabelach — korpus ma 2 skany (2 wartości) i 1 tabelę.
4. Skąd OnGeo bierze dane MPZP, jakie ma pokrycie i czy podaje wskaźniki z tekstu MPZP.
5. Zawartości raportów konkurentów (wymaga zakupu lub konta — do decyzji użytkownika); GdzieLezyProblem.pl nie odpowiadał (HTTP 521).
6. Liczby gmin obsługiwanych przez dostawców systemów (Geo-System, GISON, GIAP/Voxly) i zakresu danych MPZP, które prowadzą.
7. Zakresu rozszerzenia danych przestrzennych MPZP planowanego na 1.07.2029 (czy obejmie wskaźniki, czy tylko wydzielenia).
8. Czy dzienniki urzędowe województw udostępniają XML aktów.
9. Odsetka dawnych planów w pełnej wektoryzacji w Niemczech; metody digitalizacji w Archistar i Gridics.
10. Niezależnego porównania silników OCR dla polskich skanów urzędowych.
11. Łącznej liczby obowiązujących MPZP w Polsce (potrzebnej do oceny, jaką część stanowi 7 240 aktów w RU).
12. Treści artykułu MDPI o AI w analizie MPZP (HTTP 403) i artykułu NYU (README bez liczb).

---

## Bibliografia

Dostęp do wszystkich pozycji: 2026-11-11. Pozycje oznaczone † znam tylko ze streszczenia wyników wyszukiwania (strony nie otwierałem).

- **B1** Rejestr Urbanistyczny, WFS MPZP — `https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-mpzp/wfs?service=WFS&version=2.0.0&request=GetCapabilities` (oraz zapytania `GetFeature`, `resultType=hits`)
- **B2** † gov.pl, „Rejestr Urbanistyczny uruchomiony” — https://www.gov.pl/web/zagospodarowanieprzestrzenne/rejestr-urbanistyczny-uruchomiony
- **B3** † gov.pl, informacja dla JST w sprawie RU — https://www.gov.pl/web/zagospodarowanieprzestrzenne/informacja-dla-jst-w-sprawie-rejestru-urbanistycznego
- **B4** † gov.pl, „Reforma planowania przestrzennego – usprawnienia i więcej czasu na plany ogólne” — https://www.gov.pl/web/rozwoj-technologia/reforma-planowania-przestrzennego-usprawnienia-i-wiecej-czasu-na-plany-ogolne
- **B5** † Dz.U. 2026 poz. 860 — https://eli.gov.pl/eli/DU/2026/860/ogl
- **B6** GUGiK, strona usługi KIMPZP — https://mapy.geoportal.gov.pl/wss/ext/KrajowaIntegracjaMiejscowychPlanowZagospodarowaniaPrzestrzennego?lang=en
- **B7** † Geoportal, statystyki usług, I kw. 2026 — https://www.geoportal.gov.pl/aktualnosci/statystyki-wykorzystania-uslug-krajowej-integracji-oraz-powiatowych-uslug-sieciowych-podsumowanie-i-kwartalu-2026-r/
- **B8** † Geoportal, „Nowe usługi w Geoportalu – Rejestr Urbanistyczny” — https://www.geoportal.gov.pl/aktualnosci/nowe-uslugi-w-geoportalu-rejestr-urbanistyczny/
- **B9** OnGeo, MPZP — https://www.blog.ongeo.pl/miejscowy-plan-zagospodarowania-przestrzennego
- **B10** † OnGeo, plan ogólny w raporcie — https://blog.ongeo.pl/plan-ogolny-gminy-w-raporcie-ongeo
- **B11** OnGeo, dane przestrzenne zastąpią rysunki — https://blog.ongeo.pl/dane-przestrzenne-zastapia-tradycyjne-rysunki-i-tresci-planow
- **B12** † OnGeo, dane CAD/GIS — https://www.blog.ongeo.pl/dane-cad-gis
- **B13** CenaDzialki.pl — https://cenadzialki.pl/
- **B14** Terenoskop — https://terenoskop.pl/
- **B15** Q Development — https://qdevelopment.pl/
- **B16** Certyfikatomat, raport o działce — https://certyfikatomat.pl/raport-o-dzialce/
- **B17** GdzieLezyProblem.pl — https://gdzielezyproblem.pl/ (HTTP 521)
- **B18** Lander — https://lander-phi.vercel.app/
- **B19** † Geo-System, wypisy z MPZP online — https://geo-system.blogspot.com/2018/01/wypisy-z-mpzp-dostepny-on-line.html
- **B20** † Geo-System, wypisy i wyrysy z POG — https://geo-system.blogspot.com/2026/07/wypisy-i-wyrysy-z-pog-na-e-mapie.html
- **B21** † iGeoPlan, instrukcja — https://igeoplan.pl/info/igeoplan_igeodecyzje_instrukcja.pdf
- **B22** † GISON, przewodnik SIP — https://rastry.gison.pl/mpzp-public/przewodniki/GISON_przewodnik_sip.pdf
- **B23** † Gridics — https://gridics.com/ ; https://prnewswire.com/news-releases/florida-cities-turn-to-gridics-to-digitize-parcel-level-zoning--housing-data-301245209.html
- **B24** † Zoneomics — https://www.zoneomics.com/blog/2025-recap-zoneomics-advancing-zoning-intelligence
- **B25** † Regrid, schemat danych strefowych — https://support.regrid.com/parcel-data/zoning-schema
- **B26** † Regrid, komunikat o produkcie — https://prnewswire.com/news-releases/regrid-releases-new-standardized-zoning-product-elevating-parcel-data-capabilities-for-comprehensive-land-use-insights-302066610.html
- **B27** † TestFit, dane strefowe — https://testfit.io/blog/zoning-data
- **B28** † Autodesk, integracje Forma — https://www.autodesk.com/blogs/construction/how-autodesk-forma-integrations-power-smarter-planning-and-better-builds/
- **B29** † Archistar — https://www.archistar.ai/ ; https://www.cbcity.nsw.gov.au/planning-and-building/development-and-building/planning-and-ai-cbcity
- **B30** † LandTech, źródła danych — https://land.tech/blog/where-does-landtech-get-its-data-landtech ; https://land.tech/landtech-datasets
- **B31** † National Zoning Atlas, badania — https://zoningatlas.org/research
- **B32** † Urban Institute, „Automating Zoning Data Collection” — https://www.urban.org/research/publication/automating-zoning-data-collection
- **B33** Buster i in., „Supporting Energy Policy Research with Large Language Models” — https://arxiv.org/abs/2403.12924
- **B34** † Esri Canada, ekstrakcja z regulaminów strefowych — https://resources.esri.ca/news-and-updates/part-1-can-ai-extract-planning-data-from-zoning-by-laws-accurately
- **B35** NYU AI-Zoning, repozytorium — https://github.com/dmilo75/ai-zoning
- **B36** † Bawaria, przewodnik XPlanung — https://digitale.planung.bayern.de/medien/dokumente/leitfaden_xplanung_2_auflage.pdf
- **B37** † Norymberga, XPlanung — https://www.nuernberg.de/internet/stadtplanung/xplanung.html
- **B38** † Bawaria, pismo ministerstwa z 29.12.2022 — https://digitale.planung.bayern.de/medien/dokumente/2022-12-29_schreiben_stmb_an_gem__lra__reg_wg._einführung_xplanung_.pdf
- **B39** † Ruimtelijkeplannen.nl, wygaszanie usług — https://www.ruimtelijkeplannen.nl/web-roo/docs/Uitfasering_services_en_diensten_RPnl_en_alternatieven_vanuit-DSO-LV.pdf
- **B40** † IPLO, cyfrowe kształtowanie planu — https://iplo.nl/regelgeving/instrumenten/omgevingsplan/digitaal-vormgeven-omgevingsplan/
- **B41** † Francja, materiały o GPU i standardzie CNIG — https://www.ariege.gouv.fr/contenu/telechargement/19833/122693/file/02%20-%20Plaquette%20élus%204%20pages%20-%20diffuser%20des%20docs%20d'urbanisme%20sur%20le%20GPU.pdf
- **B42** † Paryż, PLU w GPU — https://opendata.paris.fr/api/datasets/1.0/plu-dans-le-geoportail-de-lurbanisme-zonage/attachments/plu_gpu_zonage_pdf
- **B43** † Dania, rozporządzenie o Plandata.dk — https://www.retsinformation.dk/eli/lta/2025/508/pdf
- **B44** † Geoforum Perspektiv, artykuł o prawie zabudowy w planach lokalnych — https://journals.aau.dk/index.php/gfp/article/download/8421/8141/33008
- **B45** † Plandata, przewodniki — https://plandata.gopublic.dk/vejledning-til-andre-plantyper
- **B46** † PaddleOCR-VL — https://arxiv.org/pdf/2510.14528
- **B47** † PaddleOCR-VL-1.6 — https://arxiv.org/pdf/2606.03264
- **B48** † CodeSOTA, polski OCR (źródło o niskiej wiarygodności) — https://codesota.com/polish-ocr
- **B49** † PUMA, polski benchmark multimodalny — https://arxiv.org/pdf/2608.21853
- **B50** † LangExtract, opisy biblioteki — https://wandb.ai/wandb_fc/genai-research/reports/LangExtract-Transform-text-into-structured-data-with-AI--VmlldzoxNDI1OTMyNw
- **B51** † Sejm, dokumentacja API ELI — https://api.sejm.gov.pl/eli_pl.html ; https://api.sejm.gov.pl/implementing_eli_pl.html
- **B52** † RIO Łódź, materiały o Legislatorze — https://www.lodz.rio.gov.pl/dokumenty/upload/Legislator_modul_wysylki_wnioskow.pdf
- **B53** † MDPI, Urban Science 10(5):267 — https://www.mdpi.com/2413-8851/10/5/267 (HTTP 403, treści nie znam)

Źródła w repozytorium: `docs/evaluation/results/mpzp-ai-live-2026-11-10/` (v3, hybrid, comparison), `docs/evaluation/results/live-smoke/2026-10-13.md`, `docs/evaluation/au-102-zone-section-causes.md`, `docs/evaluation/results/parser-v3/gate_report.md`, `docs/evaluation/mpzp_corpus_v2_source_plan.md`, `backend/tests/fixtures/mpzp_evaluation/{README.md,manifest.json}`, `backend/tests/fixtures/mpzp_live/`, `backend/tests/fixtures/ru/planowaniePrzestrzenne_3_0.xsd`, `backend/tests/fixtures/source_contracts/mpzp/`, `docs/data_sources/{mpzp_contracts,ru_contracts}.md`, `docs/adr/ADR-012`, `ADR-021`, `backend/app/core/mpzp_parser_rollout.json`, `backend/app/services/{mpzp_parser_hybrid,analysis_orchestrator}.py`, `backend/app/modules/planning/{application/llm_pipeline.py,application/llm_extraction.py,domain/prompts/mpzp_extraction_v1.md}`, `backend/scripts/evaluate_mpzp_parser.py`.
