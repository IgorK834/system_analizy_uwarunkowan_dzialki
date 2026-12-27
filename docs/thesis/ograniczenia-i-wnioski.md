# Ograniczenia i wnioski

> **Status: WERSJA ROBOCZA** (issue #360), stan na 2026-12-24. Najnowsze liczby live korpusu 64 działek: 2026-12-24, commit `5971100` (drugi przebieg tego dnia).
>
> Brakuje następujących dowodów. Bez nich część wniosków pozostaje otwarta.
>
> | Czego brakuje | Zadanie | Skutek dla rozdziału |
> |---|---|---|
> | Przegląd anotacji parsera przez człowieka, niezależny zbiór końcowy (ślepy), rozstrzygnięcie bramki jakości i decyzja o włączeniu modelu językowego | #358, #370, #371 | brak wniosku o jakości parsera na nowych dokumentach |
> | Badanie użyteczności | #355 | brak wniosków o zrozumiałości interfejsu i raportu |
> | Druga sesja wartości wzorcowych i przegląd 34 działek opisanych przez model | #359 | brak wniosku o poprawności na korpusie rozszerzonym |
>
> Liczby pochodzą z plików w repozytorium. Mapę plików zawiera [indeks dowodów](../evidence/INDEX.md).

## 1. Jak czytać liczby

Używane są cztery określenia trybu pomiaru.

- **Offline**: pomiar na zamrożonych odpowiedziach usług, bez sieci. Wynik można powtórzyć.
- **Live**: pomiar na działających usługach publicznych w danym dniu. Wyniku nie da się odtworzyć.
- **Rozwojowy**: kod był poprawiany na tych samych danych, na których go mierzono. Wynik zawyża jakość oczekiwaną na nowych danych.
- **Ślepy**: dane niewidziane przez autora kodu. **Takiego zbioru dla całego systemu ani dla obecnego parsera jeszcze nie ma.**

Ważne skróty: miejscowy plan zagospodarowania przestrzennego (MPZP), plan ogólny gminy (POG), Rejestr Urbanistyczny (RU), Krajowa Integracja MPZP (KIMPZP), Ewidencja Gruntów i Budynków (EGiB), Baza Danych Obiektów Topograficznych (BDOT10k).

## 2. Główne wnioski

1. Na zamrożonych danych potwierdzono dwie własności: w przetestowanych scenariuszach awarie źródeł nie dawały fałszywego „brak ograniczeń” (sekcja 4.1, wyjątki w 3.7), a raport można odtworzyć bajt w bajt z zapisanej analizy (sekcja 4.2).
2. Wyniki na żywych usługach są słabsze niż offline. Na korpusie 64 działek zgodność klasy strefy wyniosła 2026-12-24 (commit `5971100`) 0,879 (29/33, w obu przejściach) wobec wymaganego 0,95; wcześniej tego dnia (`0ae7593`) i 2026-12-23 po ponowieniu tyle samo, 2026-12-22 0,848 (28/33) ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-24-b/comparison.md)). **Próg nie został spełniony.**
3. Kompletnych analiz live jest mało: w najnowszym przebiegu (2026-12-24, `5971100`) status `complete` miało 8 z 64, po raz pierwszy po imporcie BDOT10k dla 17 powiatów; bez tego importu (wcześniejsze przebiegi, 0/63) trzech sekcji brakowało w każdej analizie. Najczęściej blokowały MPZP (46 z 56 niekompletnych) i POG (30) ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-24-b/comparison.md)). `complete` nie oznacza, że wynik jest poprawny. System zwracał wyniki częściowe i wskazywał braki.
4. Parser MPZP czyta wartości dobrze na zbiorze rozwojowym, ale cały tor „od działki do wartości” jest słaby (sekcja 3.5).
5. System nie dorównuje szerokością serwisom komercyjnym. Jego przewagą, której u porównywanych serwisów nie zweryfikowano, jest możliwość sprawdzenia pochodzenia wyniku (sekcja 6).

## 3. Ograniczenia

### 3.1. Zależność od publicznych usług

Większość analiz wymaga zapytań do usług państwowych i gminnych. Ich awaria zmniejsza zakres wyniku.

- W przebiegu live 2026-12-23 (jedna analiza naraz) sekcja ochrony przyrody miała status `unknown` w 48 z 63 udanych analiz w pierwszym przejściu i w 52 z 64 po jednym ponowieniu, a sekcja powodziowa odpowiednio w 15 z 63 i 13 z 64 ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-23/comparison.md)). Po zmianach w obsłudze GDOŚ i ISOK, 2026-12-24, obie sekcje były `unknown` w 0 z 63 udanych analiz w obu przejściach ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-24/comparison.md)). Część poprawy sekcji powodziowej da się przypisać zmianie kodu (13 działek przeszło nową ścieżką dla odpowiedzi ponad limit); dla przyrody przypisanie jest tylko prawdopodobne, bo dwa pojedyncze przebiegi w różnych dniach nie dowodzą przyczyny. W tym samym przebiegu 2026-12-24 status terenu był `unknown` w 14 z 63 analiz. W powtórzeniu na `5971100` powódź i przyroda były `unknown` w 0 z 64, a teren w 2 z 64 (działki ponad 5500 ha, limit usługi NMT); dla większości dużych działek nadal nie ma rzeźby terenu ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-24-b/comparison.md)).
- W drugim pomiarze wydajności 2026-12-10 analiza bez pamięci podręcznej nie powiodła się w 9 z 20 prób, z błędami serwera wynikającymi z niedostępności źródeł. Czas udanych prób: mediana 47,7 s, maksimum 204 s ([wyniki](../evaluation/results/performance/2026-12-10-live-run2/summary.md), [opis warunków](../evaluation/results/performance/README.md)).
- Ten sam kod bez sieci, na zamrożonych odpowiedziach: mediana 213 ms (30/30 udanych; [wyniki](../evaluation/results/performance/2026-12-10-frozen/summary.md)). Czas analizy zależy więc głównie od usług zewnętrznych. Pomiar wykonano na jednym komputerze, bez modelu językowego.
- Usługa gminna za KIMPZP dla Bielska-Białej zwracała błąd w 5 kolejnych cotygodniowych przebiegach od 2026-11-16 do 2026-12-14 ([rejestr awarii](../operations/kimpzp-outages.json)).
- Zachowanie usług potrafi się zmienić. Od grudnia 2026 usługa Warszawy odpowiada „brak wyniku” także tam, gdzie RU pokazuje obowiązujący plan. System zwraca wtedy `unknown`, na podstawie ręcznie utrzymywanej listy takich usług ([kontrakty MPZP](../data_sources/mpzp_contracts.md)). Lista nie wykryje nowego przypadku sama.

### 3.2. Nierówne pokrycie gmin

**MPZP.** Nie ma krajowego, urzędowego zbioru parametrów stref MPZP.

- W próbce 120 aktów MPZP z RU żaden nie miał atrybutów parametrów ani wydzieleń ([badanie z 2026-11-11](../research/mpzp-parser-improvement-report.md), próbka mała i skupiona, nie jest oszacowaniem dla kraju).
- Na 30 działkach korpusu 1.0 (nagrania z 2026-11-25) KIMPZP wskazał akt dla 18, łącze do uchwały dla 4, a błąd usługi zwrócił dla 11. RU pokazywał akt przecinający działkę dla 3 ([tabela](../data_sources/mpzp_contracts.md)).
- W przebiegu live 2026-12-24 strefę MPZP dostało 13 z 64 działek (2026-12-23: 12; 2026-12-22: 11; [porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-24/comparison.md)). Nie wiadomo, ile z pozostałych działek jest objętych planem. Liczba 13/64 nie jest więc miarą czułości. W powtórzeniu 2026-12-24 (`5971100`) strefę dostało 8 z 64 działek, bez zmiany kodu MPZP: dla sprawdzonych działek usługa powiatowa odpowiadała przez KIMPZP wyjątkiem „Layer(s) not valid” albo pustą stroną, a system zwracał `unknown` ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-24-b/comparison.md)).

**POG.** Plan ogólny istnieje tylko dla części gmin.

- Import krajowy z 2026-10-13/14 objął 464 aktywne akty w 461 gminach: 327 wiążących, 112 w opracowaniu, 25 projektów. Jeden akt odrzuciła kontrola jakości z powodu błędnej wartości w źródle ([odbiór](../evaluation/pog-national-verification.md)). Liczby opisują stan z tego dnia.
- Brak aktu w RU nie dowodzi braku planu. System pokazuje wtedy „nieustalony”.
- W przebiegach live 2026-12-22, 2026-12-23 i 2026-12-24 strefy POG dostało 36 z 64 działek (w powtórzeniu na `5971100` 37, bo wszystkie 64 miały odpowiedź), po imporcie POG dla dziesięciu gmin (w pierwszym przejściu 12-23, [live smoke](../evaluation/results/reference-corpus-v2/live-2026-12-23/first-pass/live-smoke.md); [opis](../evaluation/results/reference-corpus-v2/README.md)).

Inne dane lokalne (BDOT10k) są dostępne tylko dla zaimportowanych powiatów ([ADR-025](../adr/ADR-025-bdot10k-droga-i-zabudowa-sasiednia.md)).

### 3.3. Brak danych osobowych i niepełne dane ewidencyjne

System świadomie nie pobiera danych osobowych z EGiB, czyli danych właścicieli i władających ([katalog źródeł](../data_sources/catalog.yaml), źródło `egib`). Nie nadaje się więc do ustalenia stanu prawnego nieruchomości.

Także nieosobowe atrybuty EGiB (pole ewidencyjne, klasoużytki) są niedostępne. Dwie zbadane usługi powiatowe (Warszawa, Legnica) publikowały kolumny bez wartości (badanie z 2026-10-28; [ADR-031](../adr/ADR-031-teren-zlozony-pliki-obrysu-i-egib-nieosobowe.md)). Dwa powiaty nie pozwalają uogólniać tego na kraj.

### 3.4. Różnica między offline a live

| Metryka (korpus 2.0, 64 działki) | Offline | Live 2026-12-22 | Live 2026-12-23, pierwsze przejście | Live 2026-12-23, po ponowieniu | Live 2026-12-24, pierwsze przejście | Live 2026-12-24, po ponowieniu | Live 2026-12-24 b (`5971100`), pierwsze przejście | Live 2026-12-24 b, po ponowieniu |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| identyfikacja działki | 64/64 | 64/64 | 63/64 (błąd 500) | 64/64 | 63/64 (błąd 503) | 63/64 (błąd 503) | 64/64 | 64/64 |
| klasa strefy (próg 0,95) | 33/33 | **28/33** | **28/32** | **29/33** | **28/32** | **29/33** | **29/33** | **29/33** |
| warunki binarne (powódź, przyroda, obszar uzupełnienia zabudowy): czułość | 1,000 | 34/35 | 30/31 | 28/29 | 59/60 | 59/60 | 60/61 | 60/61 |
| kompletność pól (mianownik 1152) | 0,655 | 0,633 | 0,597 | 0,610 | 0,717 | 0,725 | 0,748 | 0,748 |

Źródło: [porównanie przebiegów 2026-12-24](../evaluation/results/reference-corpus-v2/live-2026-12-24-b/comparison.md), [raport 2026-12-24 b po ponowieniu](../evaluation/results/reference-corpus-v2/live-2026-12-24-b/after-retry/report.md), [porównanie 2026-12-23 z 2026-12-24](../evaluation/results/reference-corpus-v2/live-2026-12-24/comparison.md), [raport 2026-12-24 po ponowieniu](../evaluation/results/reference-corpus-v2/live-2026-12-24/after-retry/report.md), [porównanie z 2026-12-22](../evaluation/results/reference-corpus-v2/live-2026-12-23/comparison.md), [raport po ponowieniu](../evaluation/results/reference-corpus-v2/live-2026-12-23/after-retry/report.md), [offline i live po ponowieniu](../evaluation/results/reference-corpus-v2/live-2026-12-23/after-retry/offline-vs-live.md), [raport z 2026-12-22](../evaluation/results/reference-corpus-v2/live/report.md). „Po ponowieniu” to ostatnia odpowiedź każdej działki; ponowienie poprawiło część sekcji, a część pogorszyło.

**Wyniki offline nie dowodzą poprawności.** Dla 34 nowych działek te same reguły wyznaczyły zamrożone obserwacje i wartości oczekiwane, więc zgodność jest w dużej mierze tautologiczna ([opis](../evaluation/results/reference-corpus-v2/README.md)). Także w korpusie 1.0 udziały stref są w narzędziu oceny odczytem zapisanych obserwacji, a nie ponownym przecięciem ([raport poprawności](../evaluation/results/accuracy/report.md)).

W przebiegach 2026-12-23 i obu z 2026-12-24 (po ponowieniu) klasy stref różnią się od wartości oczekiwanych w czterech przypadkach ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-23/comparison.md)):

- `real-045`, `real-048`, `real-049`: w tabeli stref brak pasków poniżej 1–3 m², obecnych w wartościach oczekiwanych. Przyczyną jest przesunięcie o około 4 mm między przeliczeniem układu w aplikacji i na serwerze źródła; aplikacja zachowuje te paski osobno jako resztki topologiczne ([opis](../evaluation/results/reference-corpus-v2/README.md)).
- `real-007`: inny zestaw symboli MPZP w Krakowie (oczekiwano `KD/L+T`, `U.11`, `ZP.4`; otrzymano `U.9`, `ZP.4`). Aplikacja pobrała symbole z KIMPZP w 6 punktach działki, a wartość oczekiwana pochodzi z pełnego przecięcia geometrii: `U.11` i `KD/L+T` leżą ponad 12 m od tych punktów, a `U.9` (0,063 m² na działce) wynika z tolerancji zapytania.

Piąta różnica z 2026-12-22, `real-051` (odrzucone całe wydanie POG przez zaokrąglenie udziału ponad 100%), po poprawce `94e883a` nie występuje.

Przebieg 2026-12-23 ujawnił też błąd aplikacji: dla działki stykającej się z użytkiem ekologicznym zaokrąglenie odległości do zera kończyło całą analizę błędem HTTP 500 (`real-037`; [porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-23/comparison.md)). Kodu w ramach pomiaru nie zmieniano. Błąd naprawiono w commicie `4c258e9`; 2026-12-24 ta działka zwróciła HTTP 200 ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-24/comparison.md)).

Przebieg 2026-12-24 ujawnił dwie inne usterki: dla działki o 4436 punktach granicznych zapytanie o wysokości nie mieści się w adresie żądania i sekcja terenu jest `unknown`, a narzędzie ewaluacji paruje jedną cechę przyrodniczą błędnie, co zawyża średni błąd pola ryzyka ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-24/comparison.md), defekty 1 i 2). Obie usterki poprawiono przed powtórzeniem na `5971100`, w którym ujawniły się inne: nierozpoznane komunikaty wyjątku i puste odpowiedzi KIMPZP oraz przekroczenie limitu czasu zapytania o drogi dla działki ok. 5554 ha ([porównanie](../evaluation/results/reference-corpus-v2/live-2026-12-24-b/comparison.md)).

### 3.5. Jakość parsera MPZP

#### Wyniki na zbiorze dokumentów

Zbiór: 21 próbek, 17 dokumentów z 13 gmin, 47 stref. **Anotacje sporządził asystent AI; człowiek ich nie przejrzał** ([odbiór BK-603](../evaluation/bk-601-603-verification.md)).

| Silnik i data | Precyzja | Czułość | Wartość poprawna i z właściwego miejsca |
|---|---:|---:|---:|
| `legacy` w wersji 2.0, 2026-09-30 | 62/62 | 62/250 | — |
| `v3` (3.2), 2026-11-10 | 248/248 | 248/250 | 224/250 |
| `hybrid` (z modelem językowym), 2026-11-10, live | 248/248 | 248/250 | 224/250 |

Źródła: [wynik z 2026-09-30](../evaluation/results/parser/bk-603-flat-2026-09-30/report.md), [porównanie z 2026-11-10](../evaluation/results/mpzp-ai-live-2026-11-10/comparison/comparison.md), [raport hybrydy](../evaluation/results/mpzp-ai-live-2026-11-10/hybrid/report.md).

Interpretacja wymaga zastrzeżeń.

- `v3` rozwijano na tych samych próbkach, więc jego wynik jest **rozwojowy** (#358). Nazwa podzbioru `final` w raportach nie oznacza już zbioru niezależnego.
- Domyślnym trybem aplikacji nadal jest `legacy`, a nie `v3` ([konfiguracja przełączenia](../../backend/app/core/mpzp_parser_rollout.json)). Obecny `legacy` zmienił się po zamrożeniu i nie odtwarza już wyniku z 2026-09-30 ([indeks dowodów](../evidence/INDEX.md)).
- Na symulowanych skanach `v3` dał poprawną wartość z właściwym źródłem tylko w 9 z 23 przypadków ([porównanie](../evaluation/results/mpzp-ai-live-2026-11-10/comparison/comparison.md)). Z prawdziwych skanów pochodzą tylko 2 wartości wzorcowe.

#### Cały tor od działki

Ocena parsera podaje mu dokument i symbol strefy z anotacji. W praktyce trzeba je najpierw znaleźć.

- Bez podpowiedzi `v3` znalazł 11 z 47 symboli stref ([raport v3](../evaluation/results/mpzp-ai-live-2026-11-10/v3/report.md)).
- W przebiegu z 2026-10-13 tylko 4 z 30 działek dostały strefę MPZP ([live smoke](../evaluation/results/live-smoke/2026-10-13.md), [analiza](../research/mpzp-parser-improvement-report.md)). To dolne ograniczenie, bo nie ustalono, które działki mają plan.

> **DO UZUPEŁNIENIA po #371:** skuteczność pięciu etapów (akt, dokument, symbol, sekcja, wartość) i ich iloczyn na zbiorze ślepym. Potrzebne: prawda wzorcowa „działka → uchwała → symbol → wartości” ustalona przez człowieka, liczniki i mianowniki dla każdego etapu.

#### Model językowy

Hybryda nie poprawiła liczby poprawnych wartości względem `v3` (233/250 w obu; [porównanie](../evaluation/results/mpzp-ai-live-2026-11-10/comparison/comparison.md)). Przebieg wykonał 69 wywołań, kosztował 0,76 USD, a 95. percentyl czasu odpowiedzi modelu wyniósł 58,6 s. Zbiór był rozwojowy i prawie wyczerpany przez `v3`, więc nie dowodzi to braku korzyści na nowych dokumentach.

Właściciel zaakceptował 2026-10-05 budowę ścieżki z modelem po pomiarze technicznym (schemat, cytaty, koszt). To nie jest decyzja o włączeniu. Ścieżka jest domyślnie wyłączona, a bramka jakości ma status `NOT_DECIDABLE` ([ADR-012](../adr/ADR-012-mpzp-llm-extraction.md), [raport bramki z 2026-10-05](../evaluation/results/parser-v3/gate_report.md)). Bramkę przeliczono 2026-12-23 na zapisanym przebiegu z 2026-11-10 ([raport](../evaluation/results/parser-v3/gate_report_2026-12-23.md)); nadal ma status `NOT_DECIDABLE`, ponieważ dane są rozwojowe (anotacje asystenta AI bez przeglądu człowieka), brakuje badania zmienności i przeglądu ręcznego, a na samych danych rozwojowych udział wartości zgodnych ze źródłem (373/382) i dodatkowe opóźnienie p95 (58,7 s) nie spełniają progów, przy czym model nie dodał ani jednej poprawnej wartości względem parsera deterministycznego.

> **DO UZUPEŁNIENIA po #358:** jakość parsera na niezależnym zbiorze końcowym i decyzja GO/NO-GO dla modelu. Potrzebne: przegląd co najmniej 20% anotacji przez człowieka ze zgodnością (κ Cohena), zbiór końcowy z zamrożonym skrótem, przebieg `legacy`/`v3`/`hybrid`, trzy przebiegi dla zmienności, ręczna ocena co najmniej 100 wartości od modelu, przeliczony raport bramki.

### 3.6. Ograniczenia prawne i redystrybucja

Poniższe punkty opisują decyzje projektu. Nie są opinią prawną.

- Z 31 źródeł o statusie produkcyjnym 8 ma redystrybucję `allowed`, 14 `derived_only` (tylko dane pochodne), a 9 `unconfirmed` (traktowane jak zakaz). Żaden właściciel danych nie potwierdził warunków pisemnie, bo zapytań nie wysłano ([katalog źródeł](../data_sources/catalog.yaml)).
- Dla danych o osuwiskach i zabytkach status `allowed` wynika z decyzji właściciela projektu i dotyczy tylko użycia niekomercyjnego ([katalog](../data_sources/catalog.yaml), [ADR-064](../adr/ADR-064-osuwiska-i-ruchy-masowe-sopo10k.md)).
- Biblioteka PyMuPDF ma licencję AGPL-3.0. Przed publicznym udostępnieniem usługi trzeba udostępnić kod na zgodnej licencji ([ADR-046](../adr/ADR-046-licencja-pymupdf-agpl.md)).
- Surowych odpowiedzi źródeł dla 34 nowych działek nie ma w repozytorium. Test odtwarzający ich wartości oczekiwane jest w ciągłej integracji pomijany ([opis](../current_state.md)).

### 3.7. Inne znane luki

- Odpowiedź RU w złym układzie współrzędnych jest przyjmowana i zapamiętywana jako poprawna ([wstrzykiwanie awarii](../evaluation/results/failure-injection/README.md)).
- Do 2026-12-22 ekran pokazywał „OUZ: Nie”, gdy planu ogólnego nie ustalono, a więc fałszywy brak. Błąd poprawiono w warstwie prezentacji, a pole interfejsu programistycznego pozostaje logiczne (prawda/fałsz) ([opis](../current_state.md), zadanie 27.4). Znaleziono go przy przygotowaniu badania, nie testami awarii.
- Planowane drogi i koleje oraz światłowód nie są sprawdzane, bo nie ma potwierdzonego źródła ([ADR-073](../adr/ADR-073-planowane-drogi-koleje-i-swiatlowod-contract-required.md)). Wektorowe dane o sieciach uzbrojenia są wyłączone ([ADR-071](../adr/ADR-071-kiut-gesut-wektor-wylaczony-i-najblizsza-podstacja-bdot10k.md)).

## 4. Co zrobiono lepiej, a czego nie

### 4.1. Odporność na braki danych

W teście wstrzykiwania awarii wszystkie 167 zastosowanych komórek (20 źródeł × 19 scenariuszy, 213 nie dotyczy) dało poprawną degradację: nigdy „brak ograniczeń” w miejsce awarii ([wyniki](../evaluation/results/failure-injection/README.md)). Jest to test na zamrożonych i symulowanych odpowiedziach. Obejmuje scenariusze przewidziane przez autora. Wyjątek opisano w sekcji 3.7.

### 4.2. Odtwarzalność i audytowalność

- Raport PDF, załącznik i pakiet audytowy dały identyczne skróty w trzech środowiskach, po zmianie i po wycofaniu wydania danych: 123/123 kontroli zgodnych z oczekiwaniem (2026-12-16; [eksperyment](../evaluation/results/reproducibility/README.md)). Zakres to dwa przypadki z zamrożonych danych. Porównania z serwerem ciągłej integracji w chwili pomiaru nie wykonano.
- Ocena korpusu offline dała ten sam skrót w trzech powtórzeniach ([determinizm](../evaluation/results/accuracy/determinism.json), 2026-09-30).
- Paczkę audytową można sprawdzić w przeglądarce bez wysyłania jej na serwer. Nie ma podpisu kryptograficznego, więc sama zgodność skrótów nie dowodzi pochodzenia ([opis](../current_state.md), zadanie 26.3).
- Odtwarzalność dotyczy zapisanej analizy. Ponowne zapytanie usług w innym dniu może dać inny wynik.

### 4.3. Metoda przecięcia zamiast centroidu

Na 13 działkach z trzech gmin z zamrożonymi geometriami stref przypisanie po centroidzie pominęło co najmniej jedną strefę w 5 przypadkach, w tym we wszystkich 4 działkach wielostrefowych ([eksperyment](../evaluation/results/au112-113/centroid/report.md), offline). Dla działek wielostrefowych pominięcie wynika z definicji jednego przypisania. Próba jest mała i celowo dobrana, więc nie określa częstości w kraju.

### 4.4. Czego nie osiągnięto

- Szerokości zakresu porównywalnej z serwisami komercyjnymi (sekcja 6).
- Pełnej analizy dla żadnej działki korpusu w przebiegu live.
- Zweryfikowanej jakości dla nowych gmin.
- Dowodu użyteczności dla odbiorców.

> **DO UZUPEŁNIENIA po #355:** wyniki badania użyteczności. Potrzebne: sesje z 5–8 uczestnikami, czasy, błędy, ankieta SUS (System Usability Scale) i porównanie z raportem OnGeo dla jednej działki. Gotowe są tylko [materiały](../evaluation/usability/README.md).

## 5. Zagrożenia dla trafności wniosków

- **Korpus tworzył autor systemu.** Rdzeń 24 działek korpusu 1.0 dobrano przed odczytem wyników domenowych; 6 działek dodano celowo pod brakujące klasy ([opis korpusu](../evaluation/corpus.md)). Nie jest to próba losowa Polski.
- **Małe próby.** 64 działki z 18 gmin ([macierz pokrycia](../evaluation/corpus_coverage_matrix.md)); klasę strefy oceniono na 33 przypadkach; wydajność na 4 działkach; centroid na 13.
- **Wartości wzorcowe z modelu.** Wartości 34 nowych działek i anotacje parsera wyznaczył model lub asystent AI. Model mógł popełnić te same błędy co kod.
- **Druga sesja nie została wykonana.** Nie ma miary zgodności między oceniającymi ([instrukcja](../evaluation/second_session/README.md)).

  > **DO UZUPEŁNIENIA po #359:** zgodność drugiej sesji (13 przypadków) z pierwszą, próg zgodności przyjęty przed pomiarem, wynik przeglądu 34 działek.

- **Cztery przebiegi live (dwa z nich 2026-12-24).** Nie mierzą zmienności usług. Przebieg z 2026-12-22 nie ma zapisanego identyfikatora commita, przebieg z 2026-12-23 wykonano na `4b5f82e`, przebiegi z 2026-12-24 na `0ae7593` i `5971100` ([opis](../evaluation/results/reference-corpus-v2/README.md)).
- **Zmiany kodu po pomiarach.** Każda liczba dotyczy wersji z daty pomiaru, nie obecnego commita.

## 6. Tabela parytetu

Stan na **2026-12-23**, aplikacja: commit `94e883a`. Pierwotna tabela z audytu 2026-10-05 zaginęła razem z katalogiem `docs/audit/`. Poniższą zbudowano od nowa i nie jest jej kontynuacją.

Porównywane serwisy: **OnGeo** (raport o terenie) i **RPOG** (`rejestrplanowogolnych.pl`, opracowanie Geo-System). Dla obu sprawdzono wyłącznie publiczne opisy. Nie zakładano konta i nie kupowano raportu. „Deklaruje” oznacza treść strony dostawcy, a nie sprawdzone działanie ani pokrycie.

Źródła kolumn konkurencji (dostęp 2026-12-23):
- **[O1]** <https://ongeo.pl/raporty>
- **[O2]** <https://blog.ongeo.pl/plan-ogolny-gminy-w-raporcie-ongeo> (artykuł datowany 2026-09-01)
- **[R1]** <https://rejestrplanowogolnych.pl/> (tylko opis strony i napisy w kodzie HTML; mapy nie sprawdzano)

„Niezweryfikowane” nie oznacza, że serwis tej funkcji nie ma.

| Obszar | Ta aplikacja (dowód) | OnGeo | RPOG |
|---|---|---|---|
| MPZP: objęcie planem, akt | tak, nierówne pokrycie (sekcja 3.2) | deklaruje [O1] | niezweryfikowane |
| MPZP: parametry z tekstu uchwały | kandydaci z cytatem do weryfikacji ([ADR-053](../adr/ADR-053-mpzp-wektor-najpierw-i-dowod-z-dokumentu.md)); jakość: sekcja 3.5 | niezweryfikowane | niezweryfikowane |
| POG: strefy i parametry | tak, dla zaimportowanych gmin ([odbiór](../evaluation/pog-national-verification.md)) | deklaruje [O2] | deklaruje wyszukiwanie planu, jego statusu i przeznaczenia działki [R1]; parametry stref niezweryfikowane |
| POG: obszary uzupełnienia zabudowy, śródmiejski, standardy | tak ([ADR-052](../adr/ADR-052-pog-wiele-stref-w-dzialce.md), [odbiór](../evaluation/pog-national-verification.md)) | deklaruje [O2] | niezweryfikowane |
| Mapa POG: warstwy, widok wysokości | mapa tematyczna i widok 3D ([ADR-032](../adr/ADR-032-widok-3d-i-konteksty-opcjonalne-p2.md)) | niezweryfikowane | w kodzie strony są „Porównaj warstwy” i „Mnożnik wysokości” [R1] |
| Powódź, obszary chronione | tak, zależne od usług (sekcja 3.1) | deklaruje [O1] | niezweryfikowane |
| Rzeźba terenu, fizjografia | tak ([ADR-074](../adr/ADR-074-fizjografia-rozszerzona-nasloneczni-ziemia-gleby-klimat.md)) | deklaruje [O1] | niezweryfikowane |
| Uzbrojenie i media | częściowo: podgląd sieci i linie z BDOT10k, bez wektorów sieci ([ADR-071](../adr/ADR-071-kiut-gesut-wektor-wylaczony-i-najblizsza-podstacja-bdot10k.md)) | deklaruje media [O1] | niezweryfikowane |
| Dostęp do drogi | tak, z BDOT10k ([ADR-025](../adr/ADR-025-bdot10k-droga-i-zabudowa-sasiednia.md)) | deklaruje [O1] | niezweryfikowane |
| Zabudowa sąsiednia | tak, z BDOT10k ([ADR-025](../adr/ADR-025-bdot10k-droga-i-zabudowa-sasiednia.md)) | niezweryfikowane | niezweryfikowane |
| Zabytki | tak, rejestry NID ([ADR-063](../adr/ADR-063-zabytki-i-ochrona-archeologiczna-z-rejestrow-nid.md)) | niezweryfikowane | niezweryfikowane |
| Strefy ochronne (np. cmentarze, uzdrowiska) | częściowo ([ADR-069](../adr/ADR-069-strefy-ochronne-i-ograniczenia-specjalne.md)) | niezweryfikowane | niezweryfikowane |
| Geologia | częściowo, skala przeglądowa; danych dużej skali brak ([ADR-067](../adr/ADR-067-geologia-i-wody-podziemne-pig-pib.md)) | deklaruje [O1] | niezweryfikowane |
| Hałas i powietrze | częściowo, dane historyczne lub punktowe ([ADR-072](../adr/ADR-072-zagrozenia-i-uciazliwosci.md)) | deklaruje [O1] | niezweryfikowane |
| Ceny nieruchomości | statystyki z Rejestru Cen Nieruchomości ([ADR-034](../adr/ADR-034-dostawcy-p2-zrodla-rzadowe.md)); bez cen ofertowych i stawek podatku (#324) | deklaruje średnie ceny [O1] | niezweryfikowane |
| Pozwolenia na budowę | dokumenty z plików GUNB, bez rozróżnienia pozwolenia i odmowy ([ADR-034](../adr/ADR-034-dostawcy-p2-zrodla-rzadowe.md)) | deklaruje [O1] | niezweryfikowane |
| Punkty usług w okolicy | częściowo, z BDOT10k ([ADR-034](../adr/ADR-034-dostawcy-p2-zrodla-rzadowe.md)) | deklaruje obiekty użyteczności publicznej [O1] | niezweryfikowane |
| Planowane drogi, koleje, światłowód | nie ([ADR-073](../adr/ADR-073-planowane-drogi-koleje-i-swiatlowod-contract-required.md)) | niezweryfikowane | niezweryfikowane |
| Status i pochodzenie każdej sekcji | tak ([ADR-050](../adr/ADR-050-rozlaczne-statusy-wyniku.md), [ADR-051](../adr/ADR-051-wydania-danych-i-provenance.md)) | niezweryfikowane | niezweryfikowane |
| Odtwarzalny raport i pakiet audytowy | tak (sekcja 4.2) | niezweryfikowane | niezweryfikowane |

## 7. Odpowiedzi na pytania badawcze

Pytania pochodzą z [planu pracy](../../backlog.md) (sekcja 4).

| Pytanie | Odpowiedź na obecnych dowodach | Stan |
|---|---|---|
| RQ1. Poprawność przestrzenna | pole i obwód działki zgodne (największy błąd pola poniżej 0,001 m², 30 działek, offline); klasa strefy live 29/33 po ponowieniu, 2026-12-24 ([raport](../evaluation/results/accuracy/report.md), [live](../evaluation/results/reference-corpus-v2/live-2026-12-24-b/comparison.md)) | częściowa; czeka na #359 |
| RQ2. Centroid a pełne przecięcie | centroid pomija strefę w 5/13 ([eksperyment](../evaluation/results/au112-113/centroid/report.md)) | odpowiedź dla małej próby |
| RQ3. Niepełne źródła | 167/167 poprawnych degradacji ([wyniki](../evaluation/results/failure-injection/README.md)) | odpowiedź dla przewidzianych awarii |
| RQ4. Ekstrakcja z dokumentów | wynik rozwojowy 248/250 czułości; symbole bez podpowiedzi 11/47 ([raport](../evaluation/results/mpzp-ai-live-2026-11-10/v3/report.md)) | **otwarta**; czeka na #358 |
| RQ5. Odtwarzalność | 123/123 kontroli ([eksperyment](../evaluation/results/reproducibility/README.md)) | odpowiedź dla zapisanej analizy |
| RQ6. Koszt wydajnościowy | live bez pamięci podręcznej: mediana 47,7 s (11 udanych z 20); z pamięcią: 0,9 s (16 z 20); zamrożone źródła: 213 ms i 17 ms ([live](../evaluation/results/performance/2026-12-10-live-run2/summary.md), [zamrożone](../evaluation/results/performance/2026-12-10-frozen/summary.md)) | odpowiedź dla 4 działek i jednej maszyny |

## 8. Dalsze prace

W kolejności wynikającej z ograniczeń:

1. Domknięcie dowodów: #358, #359, #355.
2. Zbiór ślepy i ewaluacja „od działki” (#370, #371), potem przełączenie domyślnego parsera tylko po spełnieniu bramki (#373).
3. Indeks offline aktów MPZP i przegląd wartości przed włączeniem (#376).
4. Zgody i licencje danych gmin i dostawców (#374); pilotaż strukturalnego tekstu z dzienników urzędowych (#375).
5. Model językowy offline jako rozjemca (#372), jeżeli #358 uzasadni dalsze prace nad modelem.
6. Zakres dodatkowy: rynek i podatki (#324), punkty usług (#325), pozwolenia (#326), własne kafle podkładu (#392).

## 9. Wniosek końcowy

W badanym zakresie system pokazuje, że wynik analizy działki można powiązać ze źródłem, odtworzyć i uczciwie oznaczyć jako niepełny. Nie pokazuje, że wynik jest kompletny ani że jest poprawny dla dowolnej gminy. Ograniczają go dostępność usług publicznych, brak danych strefowych MPZP w postaci ustrukturyzowanej i brak niezależnej oceny. System może wspierać wstępne rozpoznanie. Nie zastępuje wypisu i wyrysu z planu, decyzji organu ani analizy prawnej.

> **DO UZUPEŁNIENIA po #355, #358 i #359:** ostateczne sformułowanie wniosku o poprawności, o roli modelu językowego i o przydatności dla odbiorcy.
