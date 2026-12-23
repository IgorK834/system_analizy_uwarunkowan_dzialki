# Bramka jakości parsera MPZP v3 (PV3-17)

Decyzja: **NOT_DECIDABLE** · kryteria zamrożone 2026-10-05 (ADR-012) · mpzp-quality-gate/1 · 2026-12-23

> Wynik jest rekomendacją opartą na pomiarze z jawnymi ograniczeniami (liczba gmin, formaty, zmienność modelu, anotacje), a nie gwarancją jakości.

## Braki uniemożliwiające decyzję

- zbiór nie jest niezależnym zbiorem końcowym (profil final-v2): 89 problemów, np. 14 final samples < 20
- brak przeglądu ręcznego (arkusz review-sheet wypełniony przez człowieka)
- brak badania zmienności (3 biegi na żywo)

## Kryteria

| Kryterium | Próg | Wynik | Licznik / mianownik | Źródło | Na obecnych danych | Dla bramki | Czego brakuje |
|---|---|---|---|---|---|---|---|
| precision | >= 0.95 | 1 | 248/248 | hybrid: metrics.json | spełnione | nierozstrzygalne | niezależny zbiór końcowy (final-v2) i bieg --live na nim |
| recall | >= 0.8 | 0.992 | 248/250 | hybrid: metrics.json | spełnione | nierozstrzygalne | niezależny zbiór końcowy (final-v2) i bieg --live na nim |
| source_consistent (Task 20.3) | >= 0.98 | 0.9764 | 373/382 | hybrid: metrics.json | **niespełnione** | nierozstrzygalne | niezależny zbiór końcowy (final-v2) i bieg --live na nim; próg niespełniony także na obecnych danych |
| przyjęte wartości bez zweryfikowanego cytatu | == 0 | 0 | 0/40 | hybrid: parameter_results.json + teksty korpusu | spełnione | nierozstrzygalne | niezależny zbiór końcowy (final-v2) i bieg --live na nim |
| błędy przypisania do strefy / znalezione | <= 0.02 | 0 | 0/248 | hybrid: metrics.json | spełnione | nierozstrzygalne | niezależny zbiór końcowy (final-v2) i bieg --live na nim |
| ECE (kalibracja pewności) | <= 0.1 | 0.02857 | n=404 | hybrid: metrics.json | spełnione | nierozstrzygalne | niezależny zbiór końcowy (final-v2) i bieg --live na nim |
| koszt na analizę, cena od 2027 [USD] | <= 0.05 | 0.03629 | 0.7621 USD/21 próbek, 69 wywołań | hybrid: observations.json (na próbkę korpusu) | spełnione | nierozstrzygalne | niezależny zbiór końcowy (final-v2) i bieg --live na nim |
| dodatkowe opóźnienie p95 względem v3 [s] | <= 30 | 58.69 | n=21 | hybrid i v3: observations.json (wall_ms) | **niespełnione** | nierozstrzygalne | niezależny zbiór końcowy (final-v2) i bieg --live na nim; próg niespełniony także na obecnych danych |
| ocenione ręcznie wartości ai_candidate | >= 100 | — | — | arkusz przeglądu (--review) | nie zmierzono | nierozstrzygalne | przegląd wykonany przez człowieka; bieg ma tylko 40 przyjętych wartości ai_candidate (< 100); niezależny zbiór końcowy (final-v2) i bieg --live na nim |

## Silniki (całość)

| Silnik | Precision | Recall | source_consistent | ECE |
|---|---|---|---|---|
| legacy | 1 [0.982; 1.000] | 0.832 [0.781; 0.873] | 0.7684 | 0.04902 |
| v3 | 1 [0.985; 1.000] | 0.992 [0.971; 0.998] | 0.9753 | 0.02461 |
| hybrid | 1 [0.985; 1.000] | 0.992 [0.971; 0.998] | 0.9764 | 0.02857 |

## Odrzucenia według bramek (hybrid)

```json
{
 "by_gate": {
  "G5": {
   "rejected": 8,
   "value_unknown": 8
  },
  "G6": {
   "rejected": 6,
   "value_unknown": 6
  },
  "G7": {
   "rejected": 9,
   "value_unknown": 9
  }
 },
 "total": 23
}
```

## Pochodzenie

Data: 2026-12-23; commit: `4b5f82ee9e77e83b31fc70c1a2d2bf2e72fba86e`. Polecenie (z katalogu `backend`):

```bash
python3 scripts/mpzp_quality_gate.py gate --results ../docs/evaluation/results/mpzp-ai-live-2026-11-10 --engine-dir legacy=../docs/evaluation/results/parser-v3/legacy --output-dir ../docs/evaluation/results/parser-v3 --name gate_report_2026-12-23 --generated-on 2026-12-23 --commit 4b5f82ee9e77e83b31fc70c1a2d2bf2e72fba86e --annex ../docs/evaluation/results/parser-v3/gate_annex_2026-12-23.md
```

| Plik wejściowy | SHA-256 |
|---|---|
| `backend/scripts/mpzp_quality_gate.py` | `f0f9553741f89e03e7906e2302b660b249de2da97c879533448b0658de99d70e` |
| `backend/tests/fixtures/mpzp_evaluation/manifest.json` | `d32dd895374bdef98e65ba01a9eb890243124f708a686ad9e64db9b460ccd186` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/hybrid/determinism.json` | `b98c04aae2f12606bd8e200fa6ae5ad534ed664bc3e0ab47bea3c6d47dd255d1` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/hybrid/metrics.json` | `2f323110b29ab52b56939c98367ebfb787cf61b72abd2ab495c06d2b15055102` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/hybrid/observations.json` | `4f2c695efe2c9455af30b96df6a78759fd06d38c759698ace04c2d4cfe0a8964` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/hybrid/parameter_results.json` | `6705dce2d9312b34aaa05ebe6cb5d2a3870d78dd33a4fde0dc0f082de6f35cd9` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/hybrid/run_manifest.json` | `0cb8200cfbf99a9d579d0cd0ee0a0f4757b0e2f48851788043eb556505371ec5` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/v3/determinism.json` | `8ce31c4a2629ee66e6d9f7eb17a35c15acb49f4155f8eeeea863861e27175a2d` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/v3/metrics.json` | `97d99da79b193281e4a2d4130c7ee665ad6846645017b31ac92833e5c0aff188` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/v3/observations.json` | `03063e1e2a8dba39c6b01b67f0dae03fecec4cc57bde3b75bdff0f855f37983a` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/v3/parameter_results.json` | `5b0d325964e3d7145ac94a5dd9940ca3a58b623b2e152386819e59d488be0524` |
| `docs/evaluation/results/mpzp-ai-live-2026-11-10/v3/run_manifest.json` | `8c7dd65128309db2262d1ff804182648d639eb276b26bb4bba9aa4a08e6dde81` |
| `docs/evaluation/results/parser-v3/gate_annex_2026-12-23.md` | `30abc679a043477b2347d1f03a941d43f6b2812fe718158994620c7bd5d52d8b` |
| `docs/evaluation/results/parser-v3/legacy/determinism.json` | `dd7523bb1785b0859575f1400f983fb851976bfd8bf5ca57797880452bfc21b9` |
| `docs/evaluation/results/parser-v3/legacy/metrics.json` | `6adda6522ac06621b2901ef549064c75d62c3caaf0d53a1ca53b9839558a13c5` |
| `docs/evaluation/results/parser-v3/legacy/observations.json` | `152c732d5373498e223b8598047eb2e906efbd2d6d7d34a33c4d951f058735ba` |
| `docs/evaluation/results/parser-v3/legacy/parameter_results.json` | `dd500a105d2c6fb9d85f0dd7eb26762450729e2a4cc9f41b0cbef48e07c71e5a` |
| `docs/evaluation/results/parser-v3/legacy/run_manifest.json` | `ba2424bd4251c2bc6d33c4d093e08ede90973d6a5a843621e6be112829dbda86` |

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
