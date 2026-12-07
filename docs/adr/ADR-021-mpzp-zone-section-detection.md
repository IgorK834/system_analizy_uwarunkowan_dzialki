# ADR-021 — Wykrywanie sekcji strefy MPZP: zakresy symboli, wprowadzenia, powody braku

Status: przyjęta 2026-10-11 (AU-102, Task 22.2). Powiązane: [ADR-012](ADR-012-mpzp-llm-extraction.md) (parser v3, bloki stref),
[ADR-020](ADR-020-mpzp-acts-ru-channel-precedence-and-state.md) (akty i stan MPZP, AU-101/AU-103),
analiza przyczyn: [au-102-zone-section-causes.md](../evaluation/au-102-zone-section-causes.md).

## Kontekst

Dla działki w Krakowie (strefa `MW/U.4`) parser zwracał 0 parametrów w trybach `legacy` i `v3`, a użytkownik widział ogólne
`ZONE_SECTION_NOT_FOUND`. Badanie na 9 realnych uchwałach (41 stref) pokazało pięć niezależnych przyczyn (C1–C5 w raporcie): symbol nazwany
tylko zakresem (`1KDZ-11KDZ`), nierozpoznane wprowadzenie sekcji, zapisy opisowe poza słownikiem silnika, oraz dwa różne stany pod jednym kodem
błędu — symbol nieobecny w czytelnym tekście i skan bez warstwy tekstowej. Dodatkowo dowód opisowy wskazywał stronę cudzej sekcji.
Ograniczenie z zadania: poprawić rdzeń deterministyczny **bez dostrajania do 21 próbek BK-603** — próbki służą wyłącznie do wykrycia regresji.

## Decyzje

1. **Jeden rozwijacz zakresów symboli** (`app/shared/zone_symbol.py`: `find_zone_symbol_range_mentions`, `split_symbol_range_token`) używany przez oba
   tryby parsera i silnik ilości. Reguły: ten sam przedrostek i przyrostek, rosnące numery, końce włącznie, skrót „1-13MWU”, myślnik z odstępami i bez,
   łamanie wiersza po myślniku, limit 200 numerów, brak liter w przedrostku i przyrostku = nie zakres symboli (`10-12`). Wielkość liter nie rozstrzyga,
   chyba że jest czym: gdy jakiś zakres pasuje co do wielkości liter, zakresy różniące się tylko nią są pomijane (Pisz: rodziny `MNu` i `MNU`).
   Zakres w `legacy` jest kandydatem o niższej pewności (0,55, jak „sekcja wspólna”), nie literalnym dopasowaniem.
2. **Wprowadzenia sekcji** (`zone_scope.py`): „Ustalenia szczegółowe dla terenu(ów) …”; dla listy symboli liczy się OSTATNIE słowo kluczowe przed symbolem
   („oznaczone **symbolami** …”); zdanie wyznaczające kończące ustęp („Wyznacza się/Określa się … symbolem X.”) jest wprowadzeniem, a odwołanie („Ustala się … zgodnie
   z ustaleniami określonymi dla terenów 1Up i 2Up.”) — nie; punkt-liść wewnątrz wspólnego § („e) dla terenu 2Up dopuszcza się dachy płaskie;”) jest wyjątkiem w tej
   samej sekcji, a własną sekcją strefy (przez co wspólny § staje się klauzulą ogólną) jest dopiero punkt z podpunktami.
3. **Silnik opisowy `descriptive/2`:** etykiety i zwroty przeznaczenia (`przeznaczenie podstawowe terenu:`, `1) przeznaczenie: …`, `z podstawowym przeznaczeniem na …`),
   uprawnienia `możliwość lokalizacji …` i `dopuszcza się …`, tolerancja skrótów („ust.”, „pkt”) i wierszy przełamanych; wprowadzenie listy (`…:`) nie jest ustaleniem.
   Zwrot opisujący przeznaczenie nie trafia do strefy, gdy zdanie przed nim nazywa symbol INNEJ strefy (wykazy rodzajów terenów w przepisach ogólnych).
4. **Jawne powody braku sekcji** (`mpzp_parser_reasons.py`), zamiast jednego `ZONE_SECTION_NOT_FOUND`:
   `SCANNED_NO_OCR` (dokument wymaga OCR, a OCR nie został użyty albo nie dał tekstu — symbolu nie da się wyszukać; ma pierwszeństwo, bo brak symbolu w tekście
   skanu niczego nie dowodzi), `ZONE_NOT_IN_DOCUMENT` (czytelny tekst, symbol nie występuje wprost, w zakresie ani z pomyłką OCR). `ZONE_SECTION_NOT_FOUND` zostaje wyłącznie
   dla symbolu, który w tekście jest, a sekcji nie wyznaczono. Brak sekcji nigdy nie oznacza „brak ograniczeń” (komunikat mówi to wprost).
5. **Dowód ze swojego miejsca:** w `v3` ustalenia opisowe niosą stronę i zakres znaków z bloku strefy (jak wartości liczbowe); w `legacy` fragment jest lokalizowany najpierw wśród
   segmentów-kandydatów tej strefy, a dopiero potem w całym dokumencie.
6. **Pozyskiwanie dokumentu:** `mpzp_fetch` idzie za linkami stron BIP (strona dokumentu → karta załącznika → plik) przez najwyżej `MPZP_MAX_HTML_HOPS = 2` skoki, tylko w obrębie
   tej samej witryny, z pełną walidacją SSRF na każdym skoku; wybór linku „Tekst planu/uchwały” z pominięciem rysunku, prognozy, GML i innych załączników, na karcie — jedyny plik.
7. **Pomiar:** zamrożony zbiór `tests/fixtures/mpzp_live` (tekst stron, skróty SHA-256, adnotacje z cytatami i stronami; bez PDF-ów), ewaluator `scripts/evaluate_mpzp_live.py` z
   metryką zadania i metryką surową (parametr tylko z sekcji strefy), test spójności adnotacji i progów `tests/test_mpzp_live_corpus.py`.

## Rozważone alternatywy

- **Rozwijanie zakresów w każdym module osobno** — odrzucone: trzy kopie (lokalizator `legacy`, resolver `v3`, silnik ilości) już się rozjeżdżały (zakres z myślnikiem bez odstępów
  był jednym tokenem tylko w silniku ilości).
- **Fuzzy matching symboli** — odrzucone: ryzyko przypisania wartości sąsiedniej strefie; pomyłki OCR zostają tylko w istniejącej, oznaczonej ścieżce tolerancji.
- **Model językowy do wskazywania sekcji** — poza zakresem (rdzeń deterministyczny); ścieżka modelu i jej bramka są w ADR-012.
- **Pomijanie `ZONE_SECTION_NOT_FOUND` w UI** — odrzucone: użytkownik potrzebuje powodu (skan vs inny plan), bo wymagają innej reakcji.
- **Podwyższenie `ENGINE_VERSION` silnika ilości** — nie zrobiono: zmiana dotyczy rozpoznania zakresu stref w nagłówku (zasięg klauzuli), nie cech dowodu ani wartości; kalibrację
  powtórzono i artefakt odtwarza się z danych. Jeśli właściciel woli ścisłą politykę „każda zmiana silnika = nowa wersja”, to osobna, mała zmiana.

## Konsekwencje

- Wersje: parser `mpzp-parser/3.2-det` (blokowy `3.2-det+scope.2`), `descriptive/2`; `MPZP_RESULT_SCHEMA_VERSION` 3.0 (wspólny kontrakt AU-101–AU-103; w historii wersji jako 2.9 — zapis z
  `ZONE_SECTION_NOT_FOUND` nie jest trafieniem cache). Migawka BK-603 ponownie zamrożona po przeglądzie (same dodatki), kalibracja pewności powtórzona, złote odpowiedzi modelu odtworzone (identyczne).
- Nowe kody ostrzeżeń parsera: `ZONE_NOT_IN_DOCUMENT`, `SCANNED_NO_OCR` (pole `code` jest otwartym napisem, bez zmiany schematu).
- `legacy` zwraca więcej wartości (większe pokrycie), w tym wartości spoza sekcji (224 na 41 stref wg metryki surowej; oznaczane jako niejednoznaczne). Naprawa tej klasy to przełączenie na `v3`,
  które nadal blokuje bramka PV3-17/21 (`NOT_DECIDABLE`); ten ADR nie zmienia domyślnego trybu.
- Wynik pomiaru (100% / metryka surowa 100% w obu trybach) opisuje pokrycie przyczyn na znanym zbiorze, nie uogólnienie: zbiór nie jest ślepy, adnotacje przygotował asystent AI bez przeglądu człowieka.

## Następne kroki (decyzje właściciela)

1. Niezależny przegląd adnotacji `mpzp_live` przez człowieka (≥ 20% stref + parametry sporne) i zmiana `independent_human_review`.
2. Ślepy zestaw: kilka nowych uchwał (m.in. Warszawa — dziennik nie odpowiada) ocenionych raz bez zmiany kodu.
3. Luka leksykonu wielkości (np. „wysokość elewacji lub attyki budynku”, „… liczona do wysokości kalenicy”) jako osobne zadanie z ponowną kalibracją.
4. Decyzja o `ENGINE_VERSION` (j.w.).

## Aneks MP-04 (2026-11-24): słownik symboli aktu i dopasowanie odporne na OCR

Zmienia punkt „Fuzzy matching symboli — odrzucone” tylko w jednym miejscu: wcześniejsza ścieżka „pomyłki OCR jako zapas” (`ocr_tolerant`, kara pewności, `ZONE_SYMBOL_OCR_MATCH`)
zostaje zastąpiona jednoznacznym dopasowaniem przez słownik aktu. Rozmytego dopasowania poza klasami pomyłek nadal nie ma.

**Słownik symboli aktu** (`app/shared/zone_symbol.py::ZoneSymbolDictionary`) jest budowany z dokumentu: symbole z list po „symbolem/symbolami”, „oznaczone” i „teren/terenie/terenach”, z zakresów
(`1KDZ-11KDZ`, `od 2.1MN do 2.5MN`, `1MN-U – 5MN-U`, rozwiniętych wspólnym `expand_symbol_range`) oraz z kluczy pozycji list („w terenie X – …”) widzianych w strukturze dokumentu. Filtr kształtu
(`is_zone_symbol_token`) odrzuca słowa pospolite, liczby, rzymskie numery, znacznik `UNKNOWN` i tytuły wielkimi literami; symbole obiektów (zabytki: „obiekt …, oznaczony symbolem E1”) są w słowniku,
ale nie są zwracane przy odkrywaniu stref; hasło rodziny z legendy („oznaczone symbolem MN”) nie jest osobną strefą, gdy dokument ma symbole numerowane zawierające te litery (`A1MN`, `2.1MN`).

**Dopasowanie symbolu z mapy do symbolu w dokumencie** (`ZoneSymbolDictionary.lookup`): (1) wprost, z pominięciem odstępów; wielkość liter rozstrzyga, gdy słownik ma rodziny `MNu`/`MNU`
(reguła z AU-102 bez zmian); (2) ta sama wielkość liter po złożeniu, gdy jest jedna taka postać; (3) różnica w kropkach (po ujednoliceniu ukośników i myślników typograficznych) —
`ZONE_SYMBOL_NEAR_MATCH`, mnożnik pewności 0,9; (4) klasy pomyłek OCR `1/I/l`, `0/O`, `5/S`, `8/B` — `ZONE_SYMBOL_OCR_MATCH`, mnożnik 0,75, **tylko dla tekstu z OCR**
(`resolve_zone_scope(..., ocr_confusions=…)`; parser ustawia flagę z metody ekstrakcji). Kroki (2)–(4) obowiązują wyłącznie, gdy wskazują DOKŁADNIE JEDEN symbol słownika; gdy pasuje kilka —
symbol jest nierozstrzygnięty (`ZONE_SYMBOL_AMBIGUOUS` obok `ZONE_SECTION_NOT_FOUND`), bez bloków i bez wartości. Symbol obecny wprost nigdy nie jest zastępowany bliźniakiem OCR.
Tolerancja OCR we wzorcu tekstowym (`zone_symbol_text_pattern(ocr_tolerant=True)`, używana przez `reasons` i weryfikator kandydatów) i klucz słownika mają jedną tablicę klas (`OCR_CONFUSION_CLASSES`);
`ZONE_SYMBOL_NEAR_MATCH` na poziomie pozycji list używa tej samej normalizacji (`zone_symbol_loose_key`).

**Strategia tekstu ciągłego.** Gdy struktura nie rozpoznała żadnego ustępu wprowadzającego strefę (skan, w którym OCR zamienił „§” na „$”), sekcją strefy jest tekst od zdania wprowadzającego
(„Dla terenu …, oznaczonego symbolem X, ustala się:”) do następnego zdania wprowadzającego inną strefę ze słownika: strategia 1 (jeden symbol) lub 2 (wspólna), pewność 0,7 / 0,6 (sekcja ze struktury: 0,9 / 0,8).
Bez tej strategii samo dopasowanie symbolu nie wystarcza: w próbce F12 także symbol zapisany poprawnie (`A2MN`) wracał jako blok zapasowy z wartościami wszystkich stref, więc klasa „R1” z raportu
badawczego miała dwie przyczyny — uszkodzony symbol i brak ustępów w strukturze skanu.

**Odkrywanie symboli bez podpowiedzi** (`discover_zone_symbols`) korzysta ze słownika (wcześniejszy wzorzec zwracał `na`, `symbolami`, `w`, `identyfikującym`); ewaluator nie liczy znacznika `UNKNOWN` jako symbolu.

**Wersje.** Parser blokowy `mpzp-parser/3.2-det+scope.3` (legacy `3.2-det` bez zmiany: zmienia się tylko odkrywanie symboli bez podpowiedzi); migawka BK-603 zamrożona ponownie — wyłącznie zmiana wersji w evidence,
żadna wartość nie zmieniła się; kalibracja pewności powtórzona.

**Ograniczenia i ryzyka.** Wynik na korpusie rozwojowym (recall odkrywania 11/47 → 45/47 po stronie dokumentu; F12 0 błędów wartości) jest diagnozą, nie akceptacją: korpus jest rozwojowy, a reguły nie były dostrajane do jego próbek.
Akceptacja (recall ≥ 0,80, 0 symboli niebędących strefami, 0 pomyłek przypisania na skanach) wymaga zbioru ślepego z MP-01. Dwa symbole F12 (`A1MN`, `A1U-O`) odkryte bez podpowiedzi wracają w zapisie dokumentu (`AIMN`, `A1U-0`),
bo odkrywanie nie zna czystego symbolu z mapy. Tryb `legacy` nie używa słownika przy dopasowaniu symbolu z mapy (poza odkrywaniem); tolerancja OCR w `legacy` zostaje tylko w ustaleniu powodu braku sekcji.

## Aneks MP-10/MP-09 (2026-11-24): dowód z własnego bloku, wiersze list i klauzule resztowe

**Diagnoza przed zmianą (nie zgadza się z raportem badawczym).** Z 12 błędów ewaluatora v3 po MP-04: (a) 6 w F13 (`wrong_source`) nie było cytatem z bloku sąsiedniej strefy — pozycje znaków wartości
leżą w paragrafie własnej strefy (1MNW: 19497–22990, wartości na 21868, 22411; 1ML-U: 23185–27511), a „blok adnotacji” ewaluatora kończył się 300 znaków za ostatnim zaadnotowanym dowodem
(22187 / 26638), więc kolejne punkty tego samego § z tym samym zapisem („wiaty, altany: … 6,0 m”) wypadały „poza blokiem”. Był to artefakt miary (już opisany w teście z PV3-07), nie błąd silnika;
(b) 3 wartości 21,0 m w D04 to drugie, równoległe zdanie listy („dla pozostałej zabudowy – maksimum 21,0 m”), którego adnotacja bez kotwicy nie wskazuje jako dowodu (luka adnotacji, wartość i strefa są poprawne);
(c) 3 wartości 60 % (PBC) w D04 pochodziły z listy „wprowadza się strefy zwiększonego udziału … oznaczone na rysunku planu, dla których ustala się:” — to zakres zależny od rysunku, a był zwracany jako
`zone_section` z pewnością 0,93 (udawanie rozstrzygnięcia).

**MP-10 — dowód.** (1) Silnik v3 i tak liczył wartość i pozycję znaków w bloku strefy (`char_start/char_end` z `block.locate`); deduplikacja w `extract_zone_from_blocks` działa wewnątrz jednej strefy i zachowuje
dowód z bloku, z którego wartość pochodzi (test: cytat każdej wartości F13 zawiera się w tekście bloku jej strefy, bloki 1MNW i 1ML-U rozłączne). (2) **Cytat przycięty do segmentu bloku**: margines ±40 znaków
nie wychodzi poza segment, w którym leży wartość; w liście „w terenie X – …” cytat nie zawiera już sąsiednich wierszy innych stref (zmiana widoczna w migawce: 7 cytatów skróconych, wartości bez zmian).
(3) **Miara**: blok adnotacji w ewaluatorze sięga co najmniej do końca paragrafu `§ N.` z dowodem (nigdy za następną kotwicę): F13 6 → 0 statusów `wrong_block`.
Tryb `legacy` nie zmienia dowodu (szuka fragmentu najpierw w segmentach strefy, potem w całym dokumencie); jego `source_consistent` wzrosło 0,812 → 0,838 wyłącznie przez zmianę miary.

**MP-09 — wiersze list i klauzule resztowe** (`zone_scope.py`, `quantity_engine.py`). Wiersz listy „w terenie/terenach X – …” jest jednostką zakresu (wartości wiersza → symbole wiersza). Stosunek wiersza do symbolu
(`row_status`): `named` (także zakres „od 1.4.MW/U do 1.9.MW/U” rozwinięty przez `expand_symbol_list`), `loose` (literówka w kropkach, `ZONE_SYMBOL_NEAR_MATCH`), `other`, `unresolved_symbols`
(token obok symboli, którego nie da się odczytać, zakres bez rozwinięcia, albo zapis równy symbolowi dopiero po klasach pomyłek OCR — tylko tekst z OCR) i `unresolved_words` (klucz to opis terenu bez symboli).
Klauzula resztowa („w pozostałych terenach / terenie / obszarach / zakresie”) ma zbiór = symbole objęte nagłówkiem sekcji minus symbole nazwane w innych wierszach; gdy któryś wiersz jest `unresolved_*`,
zbioru nie znamy: wiersz i klauzula trafiają do bloku `fallback` z `ZONE_SCOPE_AMBIGUOUS` + `ZONE_LIST_ROW_UNRESOLVED`, nie do `residual_clause` (nie zgadujemy). Opis terenu bez symboli (`unresolved_words`)
nigdy nie jest przypisywany strefie i sam nie tworzy bloku, ale blokuje zgadnięcie klauzuli resztowej. W silniku wartości `_range_contains` rozkłada symbol na przedrostek, numer i przyrostek
(rodziny typu `1.4.MW/U` są porównywalne; cel z innym przedrostkiem jest poza przedziałem), a klauzula „pozostałe” przy nieporównywalnym rodzeństwie jest odrzucana (`residual_unresolved`), nie zachowywana.
Nagłówek listy „… strefy … oznaczone na rysunku planu, dla których ustala się:” (bez słowa „symbol…”) wycina cały węzeł z sekcji strefy i oddaje go jako blok `fallback` (zakres zależny od rysunku),
tak jak wcześniej pozycje „w strefie SWZ …”.

**Wynik na korpusie rozwojowym (diagnoza, nie akceptacja).** Błędy v3: F13 6 → 0; D04 6 → 6 (3 × 21,0 m — luka adnotacji; 3 × 60 % — wartość nadal zwracana, ale już jako `fallback` z ręczną weryfikacją,
a nie jako wartość strefy; adnotacja nie wymienia jej jako dopuszczalnej, mimo że wartości SWZ 22/25,5/27 m z tej samej listy są dopuszczalne). Razem 12 → 6. `source_consistent` v3 0,975 (353/362) → 0,992 (359/362).
Kryteria MP-09/MP-10 na zbiorze ślepym pozostają do oceny po MP-01; zmiany miary i reguł nie były dostrajane do pojedynczej próbki (testy: realne fragmenty D04/F13 oraz warianty syntetyczne).

**Wersje i artefakty.** Parser blokowy `mpzp-parser/3.2-det+scope.4`; `legacy` (`3.2-det`) bez zmiany wartości, cytatów i źródeł (w migawce zmieniła się tylko pewność po ponownej kalibracji). Kalibracja pewności
powtórzona (próg ręcznej weryfikacji 0,943 → 0,933, część wartości przestała wymagać weryfikacji), migawka BK-603 zamrożona ponownie, złote odpowiedzi L4 przebudowane (blok `fallback` z listy stref
z rysunku zmienia żądanie).

**Ryzyka.** Wartości z list „stref z rysunku” znikają z `zone_section` (także opisy); ewaluator nadal liczy je jako zwrócone. Nowy kod `ZONE_LIST_ROW_UNRESOLVED` pojawia się razem z `ZONE_SCOPE_AMBIGUOUS`, więc
kontrakt stanu (`SECTION_UNCERTAIN`) traktuje go jak dotychczasowe nierozstrzygnięcie zakresu. Reguła `unresolved_words` może zwiększyć liczbę klauzul resztowych oddanych do ręcznej weryfikacji w planach
z listami opisanymi słowami zamiast symboli.

## Aneks MP-11 — graf odwołań §/ust./pkt/lit. i rysunek planu (2026-11-24)

**Decyzja.** Tryb blokowy (`v3`, `hybrid`) rozwiązuje odwołania z sekcji strefy na drzewie struktury aktu (`planning/domain/reference_graph.py`, `services/mpzp_parser_references.py`); tryb `legacy` nie zmienia się.

- **Adresy.** Bezwzględne (`§ 9 ust. 1 pkt 1 lit. a`, także `§ 9a`, `$5` z OCR) i względne (`w ust. 2`, `o którym mowa w pkt 3`, `w pkt 1 lit. b`): brakujące poziomy bierze się z najbliższego przodka miejsca odwołania, w obrębie jednego aktu.
  Listy (`pkt 1 i 2`, `lit. b, c, d`) i zakresy bez spacji (`pkt 1-3`) są rozwijane; myślnik ze spacjami (`pkt 2 – 20 miejsc`) to wartość, nie zakres. Numeracja `§` liczona od nowa w rozdziałach rozstrzyga się rozdziałem,
  inaczej `ambiguous_target`. Adres bez jednoznacznego celu to `target_not_found`/`ambiguous_target` — nie zgadujemy. Znacznik własnego paragrafu (`§ 58.` na początku sekcji) nie jest odwołaniem.
- **Przepisy odrębne ignorowane** (liczone tylko diagnostycznie, `external_ignored`): adres po `art.`, przed `ustawy/rozporządzenia/kodeksu/uchwały nr …`; `niniejszej uchwały` jest wewnętrzne.
- **Głębokość ≤ 2, bez pętli.** Odwołanie w sekcji (głębokość 1) i w jego celu (2); głębokość 3 jest odrzucana (`depth_exceeded`, ślad bez rozwijania). Cel zawierający miejsce odwołania to `cycle`; cel leżący w sekcji strefy nie jest czytany
  ponownie. Limit pracy: 60 rozwinięć na strefę (`limit_exceeded`).
- **Wartości.** (1) `value_at_target`: cel poza sekcją jest czytany tym samym silnikiem ilości z symbolem strefy; wartość dostaje `scope_kind = general_clause`, ręczną weryfikację i ślad `via_reference` (`hops[]`: adres, cytat i strona miejsca odwołania
  oraz cytat i strona miejsca docelowego) i dziedziczy warunki miejsca odwołania (klauzula przed odwołaniem i nagłówki przodków). Własna, bezwarunkowa wartość strefy ma pierwszeństwo: wartość z odwołania dostaje warunek
  „ustalenie ogólne… strefa podaje własną wartość” (pole płaskie strefy się nie zmienia), a identyczna wartość nie jest dublowana. (2) `scope_of_value`: `dla obiektu, o którym mowa w pkt 3 ustala się: … max. 6 m` — wartość z sekcji
  dostaje warunek „wskazane w § … pkt 3” i ślad do pkt 3. (3) `exception`: wartość w celu krawędzi ujemnej (`z zastrzeżeniem …`) albo po `z wyjątkiem …` (także bez adresu) jest zawsze warunkowa. Wartość przez odwołanie bez obu cytatów nie powstaje.
- **Rysunek.** `na/zgodnie z/według rysunku (planu)`; zwrot zaprzeczony (`nie wyznaczone na Rysunku Planu`) pomijany. Odwołanie do rysunku wskazuje parametry, których rzeczownik stoi w jego zdaniu albo w zdaniu nagłówka przodka (rodziny leksykonu + `linie zabudowy`);
  kontrakt nadaje `on_drawing` tylko parametrowi bez wartości.
- **Wynik parsera.** `MpzpZoneResult.reference_check` (`reference-graph/1.0`: liczniki `internal/followed/unresolved/cycles/depth_exceeded/exceptions/drawing/external_ignored` i lista odwołań z wynikiem; pole pomijane w JSON, gdy `None`) i `MpzpParameter.via_reference` (pomijane, gdy `None`).

**Wynik na korpusach (diagnoza, nie akceptacja; bez dostrajania).** `mpzp_live` + `mpzp_evaluation`, 79 stref z sekcją: 587 odwołań wewnętrznych na zakresach stref, 424 rozwiązane, 32 nierozwiązane (wszystkie w skanach OCR bez drzewa `§`: `$5`, płaski tekst), 129 głębokości 3,
143 wyjątki, 118 rysunków (34 z parametrem w klauzuli). Wartości przez odwołanie: 37 (wyłącznie parking i najmniejsza działka — Falenica, Białystok, Szczytno). Żadna wcześniej zwrócona wartość nie zniknęła ani nie zmieniła się.
Ewaluator `legacy`/`v3`: bez zmian (v3: precision 1,000, recall 1,000, source_consistent 0,992; te same 6 błędów D04). Kryterium „≥ 0,85 poprawnych rozwinięć” czeka na zbiór ślepy z anotacją „przez odwołanie” (MP-01).

**Wersje i artefakty.** `mpzp-parser/3.2-det+scope.5` (`det` bez zmiany: `legacy` nie zmienia wartości). Kalibracja: zmienił się tylko ciąg wersji; migawka BK-603: tylko wersja w evidence i `reference_check` w strefach trybu blokowego; złote odpowiedzi L4 (14) bez zmian.

**Ryzyka.** Odwołania do całych paragrafów (`§ 8`) mogą wnieść wartości niezwiązane z parametrem klauzuli (wszystkie z ręczną weryfikacją i śladem); wartość z odwołania `parking_minimum` bywa `conflict` (tabele parkowania). Odwołanie nierozwiązane z głębokości 1 zamienia
`not_stated_in_text` w `unresolved`. Wyjątki przy ustaleniach opisowych (`zakaz …, z zastrzeżeniem …`) są w `reference_check`, nie na liście `descriptive_provisions`.
