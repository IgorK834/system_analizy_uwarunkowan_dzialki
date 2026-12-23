## Jak czytać ten raport

**To są dane rozwojowe, a nie pomiar jakości na nowych dokumentach.** Anotacje korpusu BK-603 wykonał asystent AI i nie
sprawdził ich człowiek. Podzbiór nazwany `final` nie jest już niezależny: parser rozwijano na tych samych próbkach.
Wpis „spełnione” w kolumnie „Na obecnych danych” nie jest wynikiem bramki. Dopóki zbiór nie spełnia profilu `final-v2`,
decyzji `GO` ani `NO_GO` z tych liczb nie ma, także dla kryteriów wypadających źle.

Liczby hybrydy pochodzą z zapisanego biegu na żywo z 2026-11-10 (parser `mpzp-parser/3.2-det+scope.2+llm`, model
`gemini-3.8-flash`, weryfikator `llm-candidate-verifier/1`), nie z kodu bieżącego. Silnik `legacy` w tabeli „Silniki”
pochodzi z biegu z 2026-10-05 (`mpzp-parser/3.0-det`); bramka nie czyta z niego żadnego kryterium. Ten raport nie
wywołał modelu ani sieci. Poprzedni raport (`gate_report.*`, 2026-10-05) zostaje jako historia.

## Co pokazują obecne dane

- **Model nie dodał ani jednej poprawnej wartości** względem `v3`: w obu silnikach 248/250 znalezionych i 233/250
  dokładnych (porównanie sparowane: 0 par niezgodnych). Przy recall `v3` 0,992 ten zbiór prawie nie ma miejsca na poprawę.
- **Przyjętych wartości `ai_candidate` jest 40** (18 różnych par próbka/strefa/parametr/wartość, 3 próbki). Próg przeglądu
  ręcznego (≥ 100) jest na tym biegu nieosiągalny.
- `source_consistent` 373/382 = 0,9764 jest poniżej progu 0,98.
- Dodatkowe opóźnienie p95 to 58,7 s przy progu 30 s. Jest to czas ścienny próbki w ewaluatorze (wszystkie żądania
  próbki, budżet ewaluacji bez limitu czasu analizy), a nie czas odpowiedzi aplikacji; produkcyjna ścieżka ma osobny
  budżet 30 s i degradację, których skutków dla jakości ten bieg nie mierzy.
- Koszt 0,0363 USD jest liczony na próbkę korpusu, nie na analizę działki.

## Deterministyczny `v3` (#373)

Próg przełączenia `legacy` → `v3` jest liczony dopiero na etapie 2 zbioru ślepego (≥ 60 dokumentów) z testem sparowanym.
Tego zbioru nie ma, więc **dla #373 nic nie jest dziś rozstrzygalne**. Informacyjnie, na danych rozwojowych: zapisany
`v3` z 2026-11-10 ma precision 248/248, `source_consistent` 355/364 = 0,975 (poniżej 0,98), 0 błędów przypisania do
strefy i ECE 0,025. Kod z `4b5f82e` (`mpzp-parser/3.3-det+scope.6`), uruchomiony offline 2026-12-23
(`python3 scripts/evaluate_mpzp_parser.py --engine legacy v3 --output-dir <katalog>`), daje precision 250/250, recall
250/250, `source_consistent` 359/362 = 0,992 i ECE 0,032. Parser poprawiano na tych samych próbkach, więc ten wzrost nie
mówi nic o nowych dokumentach; tych wyników nie zapisano w repozytorium.

## Weryfikator w wersji 2 (commit `4b5f82e`)

Zmiana: bramka G6 przyjmuje zero dla intensywności zabudowy, linii zabudowy i miejsc postojowych. W zapisanym biegu
G6 odrzuciła 6 kandydatów, wszystkie to `min_intensity` z kodem `domain_invalid` (`hybrid/rejections.csv`): Białystok
`1.4U,MN` (3) i `2.1MN` (1), Raszków `US` (1) i `US/WS` (1). Dla wszystkich czterech par zapisany wynik
(`hybrid/parameter_results.json`) ma już wartość 0,0 z rdzenia deterministycznego (`review_status` puste), więc przyjęty
kandydat o zgodnej wartości nie dodaje kopii.

Sprawdzenie (2026-12-23, offline, jednorazowy skrypt poza repozytorium): hybryda na kodzie z `4b5f82e` z zapisanymi
odpowiedziami, raz z regułą G6 sprzed zmiany i raz z obecną. Na próbkach z Białegostoku i Raszkowa zniknęło 6 odrzuceń
G6 (4 + 2), nie doszła ani nie zniknęła żadna wartość, nie pojawiło się inne odrzucenie. Żadna metryka kryterium nie
zależy więc od tej zmiany; liczba odrzuceń spadłaby z 23 do 17.

Ograniczenie: **bieżącego kodu nie da się w całości odtworzyć z zapisanych odpowiedzi.** Dla 3 z 21 próbek brakuje
8 odpowiedzi (`D04-lodz-html-multi` 4, `F11-libertow-sim-ocr` 1, `F12-falenica-sim-ocr` 3), bo żądania parsera
zmieniły się od 2026-11-10. W zapisanym biegu te próbki nie miały odrzuceń G6. Metryk hybrydy dla bieżącego parsera
nie da się policzyć bez nowego biegu na żywo.

## Co musi zrobić człowiek przed GO / NO-GO

1. Zbudować niezależny zbiór końcowy (profil `final-v2`; dla #373 etap 2 zbioru ślepego, ≥ 60 dokumentów): anotują
   ludzie, drugi anotator sprawdza część zbioru, podać κ Cohena, zamrozić skrót przed pierwszym biegiem silnika (#370).
2. Zgodzić się na płatne biegi `--live` na tym zbiorze na bieżącym kodzie: jeden `legacy`/`v3`/`hybrid` i dwa dodatkowe
   do osobnych katalogów odpowiedzi (zmienność).
3. Ręcznie ocenić ≥ 100 przyjętych wartości `ai_candidate` (`review-sheet` / `review-score`). Jeśli bieg da ich mniej
   niż 100, kryterium zostaje niezmierzone; zmiana progu wymaga nowego wpisu w ADR-012.
4. Potwierdzić, co mierzy kryterium opóźnienia (czas próbki w ewaluatorze czy dodatkowy czas analizy w aplikacji).
5. Przeliczyć bramkę i zapisać decyzję w ADR-012. Przełączenie domyślnego trybu wymaga dodatkowo okresu cienia i wpisu
   właściciela w `mpzp_parser_rollout.json`; dla `legacy` → `v3` także testu sparowanego (#373).
