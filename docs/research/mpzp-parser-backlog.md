# Backlog poprawy silnika parsera MPZP

Data: 2026-11-11. Uzasadnienie i dowody: [`mpzp-parser-improvement-report.md`](mpzp-parser-improvement-report.md), część D.
Rozmiar: S ≤ 3 dni, M ≤ 2 tygodnie, L > 2 tygodnie (praca jednej osoby). „Zbiór ślepy” oznacza zbiór z MP-01; kryterium liczone na zbiorze rozwojowym nie jest akceptacją.

Kolejność: MP-01 → MP-02 → MP-03 (równolegle MP-04, MP-10, MP-15, MP-17) → MP-05 → MP-13 → MP-06 → MP-07, MP-08, MP-09 → MP-11, MP-12, MP-16; MP-14 biegnie niezależnie (czas kalendarzowy). MP-18 po MP-06 (dopisane 2026-12-04).

| ID | Tytuł | Rozmiar | Zależności |
|---|---|---|---|
| MP-01 | Zbiór ślepy v2 z anotacją dwóch osób | L | decyzje właściciela 1–3 |
| MP-02 | Ewaluator „od działki” bez podpowiedzi symboli (lejek etapów) | M | MP-01 |
| MP-03 | Kontrakt API: brak wartości z powodem, ustalenia opisowe, wiele wartości z warunkami | M | — |
| MP-04 | Słownik symboli aktu i dopasowanie symboli odporne na OCR | M | — |
| MP-05 | RU jako podstawowy kanał aktu i dokumentu; łańcuch aktów zamiast braku wyniku | M | — |
| MP-06 | Indeks offline aktów z wersjonowaniem i kolejką przeglądu | L | MP-03, MP-05 |
| MP-07 | Model jako rozjemca zakresu i ekstraktor karty strefy (wsadowo, offline) | M | MP-01, MP-06 |
| MP-08 | OCR: bramka jakości, drugi odczyt słabych stron, dowód obrazowy | M | MP-01 |
| MP-09 | Klauzule resztowe i listy „w terenie X – …” | M | MP-04 |
| MP-10 | Dowód z własnego bloku przy identycznych zapisach w sąsiednich § | S | — |
| MP-11 | Graf odwołań §/ust./pkt/lit. | M | MP-03 |
| MP-12 | Tabele parametrów (karty terenu) | M | MP-01 |
| MP-13 | Przełączenie domyślnego trybu `legacy` → `v3` | S | MP-01, MP-02 |
| MP-14 | Polityka pozyskania danych od gmin i dostawców systemów | M | decyzja właściciela 8 |
| MP-15 | Strażnik schematu RU/APP | S | — |
| MP-16 | Luki leksykonu z ponowną kalibracją | S | MP-01 |
| MP-17 | Rozpoznanie: XML aktów w dziennikach wojewódzkich | S | — |
| MP-18 | Teksty uchwał zmieniających w indeksie offline | M | MP-05, MP-06 |

Decyzje właściciela z 2026-12-04 zmieniające zakres (MP-01, MP-07, MP-08, MP-12, MP-13, MP-18): rejestr
[`mpzp-owner-decisions-2026-11-25.md`](mpzp-owner-decisions-2026-11-25.md), część 4. Przy zadaniach poniżej — dopiski „Decyzja 2026-12-04”.

---

## MP-01 — Zbiór ślepy v2 z anotacją dwóch osób

**Opis.** Zbudować niezależny zbiór oceny: dobór losowy warstwowy z operatu (akty w RU + dolosowanie gmin spoza RU z listy usług KIMPZP), warstwy: PDF tekstowy / tabela / prawdziwy skan / HTML-wypis × wielkość gminy × okres uchwały. Jednostka: działka → uchwała → symbol → wartości (9 parametrów katalogu + ustalenia opisowe + powód braku). Anotacja niezależna przez dwie osoby na 100 % zbioru, rozstrzyganie przez trzecią. Etap 1: 20 dokumentów / ≥ 10 nowych gmin (zbiór diagnostyczny wg `docs/evaluation/mpzp_corpus_v2_source_plan.md`); etap 2: do ≥ 60 dokumentów / ≥ 40 gmin / ≥ 10 województw, w tym ≥ 10 prawdziwych skanów i ≥ 5 tabel. Osoby zmieniające parser nie oglądają dokumentów ani pojedynczych błędów; liczba „otwarć” zbioru jest rejestrowana. Co kwartał rotacja 10–15 dokumentów.

**Kryterium akceptacji.**
- `evaluate_mpzp_parser.py --validate-only --profile final-v2` bez braków;
- zgodność anotatorów przed rozstrzyganiem: obecność parametru κ ≥ 0,8; wartość — zgodność dokładna ≥ 0,95; zakres/warunek α ≥ 0,8 (przy niższej zgodności poprawka protokołu i ponowna anotacja próbki);
- skrót zamrożenia zapisany przed pierwszym uruchomieniem jakiegokolwiek silnika na zbiorze;
- raport pierwszego uruchomienia `legacy` i `v3` z przedziałami bootstrap po gminach.

**Decyzja 2026-12-04 (pkt 25–27).** Anotują dwie osoby: A = właściciel, B = druga osoba (do wskazania); rozstrzyga właściciel (C = A) — odstępstwo
z zabezpieczeniami w protokole, pkt 19.3. `both_acceptable`: A wymagane, B dopuszczalne. Właściciel nie ogląda wyników parsera na zbiorze ślepym.

## MP-02 — Ewaluator „od działki” bez podpowiedzi symboli

**Opis.** Nowy tryb ewaluacji na zamrożonych odpowiedziach usług (KIMPZP GetFeatureInfo, RU WFS, strony BIP, dokument), który przechodzi cały tor produkcyjny i raportuje lejek: (a) akt wskazany poprawnie, (b) dokument właściwy i pobrany, (c) symbol strefy poprawny, (d) sekcja strefy poprawna, (e) wartość poprawna z właściwym cytatem. Dla każdego odpadnięcia — kod przyczyny. Obecny tryb z symbolami z anotacji zostaje jako test jednostkowy odczytu.

**Kryterium akceptacji.**
- raport lejka dla zbioru ślepego: licznik/mianownik i przedział dla każdego z 5 etapów oraz iloczyn (skuteczność całego toru);
- dwa kolejne biegi dają identyczny wynik (skrót determinizmu);
- test kontrolny z ręcznie policzonym lejkiem (analogicznie do `control.json`).

## MP-03 — Kontrakt API: brak wartości z powodem, ustalenia opisowe, wiele wartości

**Opis.** Każda para (strefa, parametr) ma status: `stated`, `not_stated_in_text` (sekcja strefy i przepisy, do których odsyła, przeczytane — wartości nie ma), `on_drawing` (tekst odsyła do rysunku), `unresolved` (wartość jest, ale nie wiadomo, czy dotyczy strefy), `not_checked` (brak dokumentu, skan bez OCR). Ustalenia opisowe (przeznaczenie, zakaz, dopuszczenie, nakaz) jako lista z cytatem i stroną zamiast ostrzeżenia `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT`. Parametr może mieć kilka wartości, każda z warunkiem (warunek ≠ konflikt). Wersja kontraktu z okresem przejściowym; frontend i PDF pokazują powód braku.

**Kryterium akceptacji.**
- na zbiorze ślepym: dla par bez wartości w anotacji odsetek z poprawnym powodem ≥ 0,90;
- 0 przypadków `not_stated_in_text`, gdy anotacja zawiera wartość;
- strefy planu „Stare Miasto” (MW/U.4, KP.1, ZP.4, U.9) zwracają ustalenia opisowe z cytatami i jawny powód braku wskaźników (test regresji na `backend/tests/fixtures/mpzp_live`);
- ostrzeżenie `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT` nie występuje w smoke.

## MP-04 — Słownik symboli aktu i dopasowanie odporne na OCR

**Opis.** Z każdego dokumentu budować słownik symboli (lista przeznaczeń w przepisach ogólnych, nagłówki sekcji, zakresy rozwinięte wg ADR-021). Dopasowanie symbolu z mapy do symbolu w tekście po normalizacji (spacje, kropki, ukośniki, wielkość liter tam, gdzie nie rozróżnia rodzin). Dla tekstu z OCR — klasy pomyłek I/1/l, O/0, S/5, B/8 dopuszczone **tylko**, gdy dają dokładnie jeden symbol ze słownika; inaczej `unresolved`. Tokeny niebędące symbolami (`na`, `symbolami`, `w`, `UNKNOWN`) nie mogą trafić do wyniku odkrywania.

**Kryterium akceptacji.**
- recall symboli bez podpowiedzi na zbiorze ślepym ≥ 0,80 (dziś 0,234 na korpusie rozwojowym);
- 0 zwróconych „symboli”, które nie są symbolami stref;
- 0 pomyłek przypisania strefy na skanach zbioru ślepego;
- próbka `F12-falenica-sim-ocr` nie zwraca wartości innych stref (test regresji, nie akceptacja).

## MP-05 — RU jako podstawowy kanał aktu i dokumentu; łańcuch aktów

**Opis.** Kolejność odkrywania: (1) RU — przecięcie działki z `zasiegPrzestrzenny`, `dokumentUchwalajacy` → `lacze`; (2) KIMPZP, gdy RU nie ma aktu. Przy kilku aktach budować łańcuch (plan + `dokumentZmieniajacy` + status + `obowiazujeOd/Do`) i wskazać tekst właściwy dla daty analizy, zamiast zwracać pusty wynik; gdy łańcucha nie da się zbudować — lista aktów z powodem. Rozróżniać „gmina nie zasiliła RU” od „brak planu”.

**Kryterium akceptacji.**
- w lejku MP-02 dla gmin obecnych w RU: etap „akt wskazany” ≥ 0,85, „dokument właściwy” ≥ 0,80;
- przy kilku aktach w punkcie wynik zawiera łańcuch albo jawny powód (0 pustych wyników bez kodu);
- smoke na korpusie referencyjnym: spadek liczby `MPZP_DOCUMENT_OR_SYMBOL_MISSING` i `MPZP_DISCOVERY_UNAVAILABLE` względem 14 i 11 z 2026-10-13 (liczba docelowa po MP-02).

## MP-06 — Indeks offline aktów z wersjonowaniem i kolejką przeglądu

**Opis.** Model danych: akt → wersja (skrót dokumentu, daty z RU) → strefa → parametr/ustalenie → dowód → status (`auto`, `auto_agreed`, `needs_review`, `reviewed`). Zadanie wsadowe indeksuje akty gmin wg ruchu i kolejki; analiza czyta z indeksu, a dla aktu spoza indeksu działa tylko tor deterministyczny i akt trafia do kolejki. Kolejka przeglądu: wartości sporne (rozbieżność odczytów, niska pewność, skan) z podglądem cytatu lub wycinka strony. Zmiana skrótu dokumentu lub nowy `dokumentZmieniajacy` unieważnia wersję.

**Kryterium akceptacji.**
- p95 czasu sekcji MPZP < 2 s dla aktów w indeksie;
- każda wartość w odpowiedzi ma identyfikator wersji aktu, datę odczytu i status przeglądu;
- zmiana dokumentu źródłowego wykrywana i odzwierciedlona w ≤ 24 h (test na zamrożonej zmianie);
- jakość z indeksu na zbiorze ślepym nie niższa niż z toru w żądaniu (test sparowany).

## MP-07 — Model jako rozjemca zakresu i ekstraktor karty strefy

**Opis.** Wyłącznie offline, wsadowo. Trzy zadania: (a) rozjemca — gdy rdzeń ma > 1 wartość dla pary albo zakres `unresolved`: pytanie zamknięte z listą wartości, odpowiedź = podzbiór + warunek + cytaty; (b) karta strefy — cały § strefy z przepisami, do których odsyła, i słownikiem symboli; wynik: parametry liczbowe, ustalenia opisowe i „nie ustala”; (c) drugi odczyt dla par, w których rdzeń nic nie znalazł. Bramki G1–G8 zostają; wynik zawsze `ai_candidate`. Nowa wersja promptu i schematu, nowe przypięcie. Model nie działa w żądaniu użytkownika.

**Kryterium akceptacji.**
- test sparowany `v3` → `v3+model` na zbiorze ślepym: dokładność wartości wyższa o ≥ 3 p.p. przy precision nie niższej (McNemar, p < 0,05); w przeciwnym razie decyzja „nie wdrażać” zapisana w ADR;
- 0 przyjętych wartości bez zweryfikowanego cytatu;
- ≥ 100 wartości `ai_candidate` ocenionych ręcznie, odsetek błędnych ≤ 5 %;
- koszt na akt i na strefę zaraportowany; brak wywołań modelu w ścieżce żądania.

**Decyzja 2026-12-04 (pkt 31).** Kierunek utrzymany; start dopiero po zbiorze ślepym, z limitem kosztów ustalonym przed biegiem. Bez pilotażu na korpusie
rozwojowym. Zadanie (c) nie obejmuje stron skanów (MP-08 bez drugiego odczytu).

## MP-08 — OCR: bramka jakości, drugi odczyt, dowód obrazowy

**Opis.** Miara jakości strony (pewność OCR, udział tokenów spoza słownika, gęstość cyfr). Strony poniżej progu dostają drugi, niezależny odczyt (inny silnik albo model wizyjny) — tylko offline. Wartość przyjęta, gdy oba odczyty zgadzają się co do liczby, jednostki i symbolu; inaczej `needs_review`. Dowodem dla wartości ze skanu jest wycinek obrazu strony. Własny benchmark: 30–50 stron prawdziwych skanów uchwał z transkrypcją człowieka; metryki: błąd znakowy, błąd w liczbach i jednostkach, błąd w symbolach.

**Kryterium akceptacji.**
- na skanach zbioru ślepego: błąd w liczbach i symbolach ≤ 2 %; end-to-end ze źródłem ≥ 0,80;
- każda wartość ze skanu ma wycinek obrazu;
- porównanie co najmniej dwóch silników na benchmarku własnym z wynikiem zapisanym w `docs/evaluation/`.

**Decyzja 2026-12-04 (pkt 28) — zakres zawężony.** Bez drugiego odczytu: każda wartość ze skanu trafia do kolejki przeglądu (decyzja 1). Zostaje:
miara jakości strony (do ustawienia priorytetu w kolejce i do kodu `not_checked` przy stronach nieczytelnych) i wycinek obrazu strony jako dowód
dla recenzenta. Kryteria po zmianie:
- każda wartość ze skanu ma wycinek obrazu i status `needs_review` (0 wyjątków);
- strony poniżej progu jakości oznaczone w wyniku; próg ustalony na skanach zbioru ślepego;
- na skanach zbioru ślepego raportowany błąd w liczbach i symbolach (informacyjnie, bez progu wdrożenia).
Odpadają: drugi silnik, porównanie dwóch silników, `auto_agreed` dla skanów.

**Stan 2026-12-06 — wdrożone, akceptacja czeka na MP-01** ([ADR-038](../adr/ADR-038-tabele-skany-zmiany-planu-i-wykaz-gmin-ru.md) § 3): miara jakości strony (`good`/`weak`/`unreadable`, progi wstępne), flagi `ocr_page_weak`/`ocr_page_unreadable`, ostrzeżenie `OCR_PAGE_WEAK`, `evidence_region` przy wartościach ze skanu i wycinek `GET …/mpzp-review/values/{id}/evidence.png`. Do zrobienia po MP-01: progi jakości na skanach zbioru ślepego, raport błędu w liczbach i symbolach.

## MP-09 — Klauzule resztowe i listy „w terenie X – …”

**Opis.** Wiersz listy jako jednostka zakresu (symbole wiersza → wartości wiersza). Klauzula resztowa („w pozostałych terenach”): zbiór = symbole objęte nagłówkiem listy minus symbole wymienione w innych wierszach, liczony ze słownika symboli (MP-04); przy niepełnym słowniku `unresolved`. Symbole z literówką w źródle dopasowywane po normalizacji z oznaczeniem.

**Kryterium akceptacji.**
- na dokumentach z listami w zbiorze ślepym: 0 wartości pochodzących z wiersza innej strefy; klauzula resztowa przypisana poprawnie ≥ 0,90;
- próbka `D04-lodz-html-multi`: bez nadmiarowej wartości 60 % dla PBC (test regresji).

## MP-10 — Dowód z własnego bloku przy identycznych zapisach

**Opis.** Gdy ten sam tekst ustalenia występuje w blokach kilku stref, wartość i cytat muszą pochodzić z bloku strefy, której dotyczy wynik (pozycja znaków z bloku, nie pierwsze wystąpienie w dokumencie); deduplikacja między blokami nie może przenosić dowodu.

**Kryterium akceptacji.**
- `source_consistent` ≥ 0,98 na PDF tekstowych zbioru ślepego;
- próbka `F13-szczytno-2023-multi`: 0 statusów `wrong_block` (test regresji).

## MP-11 — Graf odwołań §/ust./pkt/lit.

**Opis.** Rozpoznawanie adresów odwołań (bezwzględnych i względnych) na drzewie struktury; rozwinięcie do głębokości ≤ 2; wartość z miejsca docelowego dziedziczy warunek z miejsca odwołania; wyjątki („z zastrzeżeniem”, „z wyjątkiem”) jako krawędzie ujemne. Dowód zawiera oba cytaty. Odwołanie do rysunku → `on_drawing`.

**Kryterium akceptacji.**
- na parach anotowanych jako „przez odwołanie” w zbiorze ślepym: poprawne rozwinięcie ≥ 0,85;
- 0 wartości przypisanych przez odwołanie bez cytatu miejsca odwołania i miejsca docelowego.

## MP-12 — Tabele parametrów

**Opis.** Rozpoznanie tabeli-karty (wiersz = strefa albo parametr), mapowanie nagłówków kolumn na katalog parametrów, obsługa komórek scalonych i tabel łamanych między stronami. Drugi odczyt narzędziem układu dla tabel w skanach; przyjęcie przy zgodności.

**Kryterium akceptacji.**
- na tabelach zbioru ślepego (≥ 5 dokumentów): dokładność wartości ≥ 0,95; 0 pomyłek stref (przesunięcie wiersza/kolumny).

**Decyzja 2026-12-04 (pkt 29).** Pierwszy przyrost: tylko tabele w PDF z warstwą tekstu. Tabele w skanach nie są odczytywane narzędziem układu —
trafiają do kolejki przeglądu. Kryterium liczone na tabelach tekstowych zbioru ślepego.

**Stan 2026-12-06 — wdrożone w `v3`, akceptacja czeka na MP-01** (ADR-038 § 2): układy `zone_rows`/`zone_columns`, komórki scalone, tabele łamane między stronami, usuwanie wartości ze spłaszczonego tekstu tabeli; wartości z tabel zawsze `manual_review_required` do pomiaru (≥ 5 dokumentów z tabelami w zbiorze ślepym).

## MP-13 — Przełączenie domyślnego trybu `legacy` → `v3`

**Opis.** Policzyć bramkę PV3-17 na zbiorze ślepym dla trybu deterministycznego `v3` (bez modelu) i zmienić `default_mode` w `backend/app/core/mpzp_parser_rollout.json` z zachowaniem trybu wycofania.

**Kryterium akceptacji.**
- precision ≥ 0,95; `source_consistent` ≥ 0,98; błędy przypisania do strefy ≤ 0,02; ECE ≤ 0,10 — na zbiorze ślepym;
- test sparowany `legacy` → `v3`: brak istotnej regresji;
- decyzja właściciela zapisana w pliku wdrożenia.

**Decyzja 2026-12-04 (pkt 30).** Bramka liczona dopiero na etapie 2 (≥ 60 dokumentów). Wynik etapu 1 (20 dokumentów) nie jest podstawą przełączenia,
nawet bez regresji w teście sparowanym.

## MP-14 — Polityka pozyskania danych od gmin i dostawców

**Opis.** (1) Wniosek o zgodę administratora MSIP Kraków na użycie WFS wydzieleń; (2) wzór prośby do gmin o wektor wydzieleń i teksty jednolite; (3) rozmowy z dostawcami systemów gminnych o warunkach dostępu; (4) kanał zgłaszania korekt do gminy; (5) rejestr warunków licencyjnych per źródło w `docs/data_sources/catalog.yaml`.

**Kryterium akceptacji.**
- ≥ 1 pisemna zgoda lub odmowa z uzasadnieniem;
- każde źródło wektora stref w katalogu ma status licencji i dowód;
- dla gminy ze zgodą: w lejku MP-02 etap „symbol poprawny” ≥ 0,95.

## MP-15 — Strażnik schematu RU/APP

**Opis.** Cykliczne (np. tygodniowe) porównanie GetCapabilities usługi `app-mpzp` i schematu APP z zamrożonymi kopiami: lista typów, przestrzeń nazw, nowe elementy w typach wydzieleń. Alert, gdy pojawi się typ wydzielenia lub regulacji dla MPZP.

**Kryterium akceptacji.**
- test na zamrożonych odpowiedziach wykrywa dodanie typu i zmianę przestrzeni nazw;
- alert trafia do logu operacyjnego z różnicą.

## MP-16 — Luki leksykonu z ponowną kalibracją

**Opis.** Dodać znane brakujące sformułowania („wysokość elewacji lub attyki budynku”, „… liczona do wysokości kalenicy”, linia zabudowy z podaną odległością), podnieść wersję leksykonu, powtórzyć kalibrację pewności. Wykonywać dopiero po MP-01, żeby zmianę ocenić niezależnie.

**Kryterium akceptacji.**
- brak regresji na zbiorze ślepym (test sparowany);
- kalibracja odtwarza się z danych (`calibrate_mpzp_confidence.py --check`).

**Stan 2026-12-06 — wdrożone** (ADR-038 § 1; polecenie właściciela „zrób wszystkie zadania” z 2026-12-06 przesunęło wykonanie przed MP-01): leksykon 1.1, parser `3.3-det`, kalibracja odtwarza się z danych. `mpzp_live`: recall `v3` 0,936 → 0,973. Kryterium „brak regresji na zbiorze ślepym” — test sparowany `3.2-det` vs `3.3-det` po MP-01 (stara wersja jest w historii repozytorium).

## MP-17 — Rozpoznanie: XML aktów w dziennikach wojewódzkich

**Opis.** Sprawdzić dla ≥ 5 dzienników urzędowych województw, czy akt jest dostępny publicznie w postaci XML (lub innej strukturalnej) i na jakich warunkach; jeśli tak — ocenić pokrycie czasowe i przydatność do drzewa struktury.

**Kryterium akceptacji.**
- notatka w `docs/data_sources/` z wynikiem dla każdego sprawdzonego dziennika (adres, format, warunki, od którego roku) i rekomendacją „wdrażać / nie wdrażać”.

## MP-18 — Teksty uchwał zmieniających w indeksie offline

Dodane 2026-12-04 (decyzja właściciela pkt 32; ADR-036 pkt 5).

**Opis.** Dziś, gdy plan ma obowiązujące zmiany i nie ma tekstu jednolitego, parser czyta tekst bazowy i zwraca ostrzeżenie
`MPZP_ACT_TEXT_MAY_BE_AMENDED`. W indeksie offline (MP-06): dla aktu z łańcuchem zmian (ADR-036) pobrać teksty uchwał zmieniających z RU
(`dokumentZmieniajacy` → `lacze`), rozpoznać zakres zmiany (zmienione §/ust., strefy, rysunek) i oznaczyć strefy objęte zmianą. Wartości
strefy zmienionej: wartość z uchwały zmieniającej, jeśli zmiana podaje nowe brzmienie przepisu; w przeciwnym razie `needs_review` z cytatem
zmiany. Strefy niezmienione zachowują wartości z tekstu bazowego bez ostrzeżenia. W żądaniu (poza indeksem) zostaje ostrzeżenie — tor
deterministyczny nie pobiera dodatkowych dokumentów.

**Kryterium akceptacji.**
- na zamrożonych aktach ze zmianami: każda strefa ma znacznik `amended: true/false` z wersją aktu zmieniającego i cytatem zakresu zmiany;
- 0 wartości z tekstu bazowego dla strefy, którą zmiana obejmuje, bez `needs_review`;
- zmiana zakresu, której nie da się przypisać strefom, daje kod i `needs_review` dla wszystkich stref aktu (nigdy ciche pominięcie);
- ostrzeżenie `MPZP_ACT_TEXT_MAY_BE_AMENDED` znika z wartości serwowanych z indeksu, gdy wszystkie zmiany zostały przeczytane.

**Stan 2026-12-06 — wdrożone** (ADR-038 § 4): `amendment_scope.py`, `mpzp_index_amendments.py`, flagi `amended_zone`/`from_amendment`/`amendment_scope_unresolved`/`amendment_text_unavailable`, znacznik `zone_payload.amendment`, ostrzeżenia `MPZP_AMENDMENTS_READ`/`MPZP_INDEX_AMENDMENTS_APPLIED`. Ograniczenia: zmiany rysunku i skany uchwał zmieniających → przegląd całego aktu.
