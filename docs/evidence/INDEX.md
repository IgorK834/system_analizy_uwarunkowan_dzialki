# Indeks dowodów wydania (release candidate, BK-705/BK-706, #357)

Ten katalog odpowiada na pytanie „skąd wzięła się ta liczba i czy plik jest ten sam co w chwili zamrożenia”. Składa się z trzech rzeczy:

| Element | Gdzie | Kto utrzymuje |
|---|---|---|
| Wykaz grup wyników (poniżej): co dowodzą i jakim poleceniem powstały | ten plik | ręcznie |
| Skróty SHA-256 każdego pliku w `docs/evaluation/results/` | [`MANIFEST.sha256`](MANIFEST.sha256) (format `sha256sum`) | generowany: `python3 backend/scripts/evidence_pack.py generate` |
| Raport wydania: commit, skróty lockfile'i, Dockerfile'i, Compose i workflow, przypięte obrazy, identyfikatory zbudowanych obrazów, skróty logów testów | poza gitem, tworzony poleceniem `bundle` | generowany przy każdym wydaniu |

Rzeczy zmieniające się z każdym commitem (SHA commita, skróty lockfile'i, ID zbudowanych obrazów, wyniki bieżącego CI) **nie są** wpisane do plików w gicie,
bo byłyby nieaktualne od następnego commita. Generuje je `bundle` ([procedura](RELEASE_PROCEDURE.md), [szkic notatki wydania](RELEASE_NOTES_DRAFT.md)).

## Jak to sprawdzić

```bash
# z czystego klonu, bez sieci i bez Dockera (tylko Python 3.11+):
python3 backend/scripts/evidence_pack.py verify            # skróty z manifestu, kompletność indeksu, przypięcie obrazów
python3 backend/scripts/evidence_pack.py verify --strict   # dodatkowo: każdy plik wyników ma wpis w manifeście
sha256sum -c docs/evidence/MANIFEST.sha256 --quiet         # to samo niezależnym narzędziem (macOS: shasum -a 256 -c)

# odtworzenie kluczowych tabel offline (wymaga środowiska backendu: shapely i kodu aplikacji — najprościej obraz testowy):
docker compose --profile test run --rm -v "$PWD:/repo:ro" -e REPO_ROOT=/repo -e PYTHONPATH=/repo/backend \
  --entrypoint python backend-test /repo/backend/scripts/evidence_pack.py reproduce
```

`backend/tests/test_evidence_index.py` pilnuje, że: każdy plik z `docs/evaluation/results/` jest objęty wierszem poniższego wykazu, ścieżki i skrypty z wykazu istnieją,
wpisy manifestu wskazują istniejące pliki o zgodnym skrócie, a obrazy zewnętrzne w Dockerfile'ach i Compose mają przypięty skrót `@sha256:`.
Test nie zależy od commita; po zmianie lub dodaniu pliku wyników trzeba uruchomić `generate` i (dla nowej grupy) dopisać wiersz.

## Znaczenie kolumny „Tryb”

* `offline` — polecenie działa na zamrożonych danych z repozytorium, bez sieci; wynik powinien się odtwarzać.
* `live` — wynik pochodzi z żywych usług w danym dniu; **nie da się go odtworzyć**, można tylko sprawdzić skrót i opis przebiegu.
* `test` — plik jest zapisem uruchomienia testów/bramek (log, pokrycie); odtwarza go polecenie testowe z opisu, ale ze skrótem zależnym od czasu i maszyny.
* `ręczny` — zrzuty ekranu, PDF-y i protokoły odbioru sporządzone przy odbiorze zadania; skrót potwierdza tylko niezmienność pliku.

## Wykaz wyników

| Grupa | Ścieżka | Co dowodzi | Polecenie / źródło | Tryb |
|---|---|---|---|---|
| Punkt odniesienia BK-001 | `docs/evaluation/results/baseline` | stan projektu i pokrycie na commicie `8418bdd` (2026-09-23) | `scripts/capture_baseline.sh`, [opis](../evaluation/results/baseline/README.md) | test |
| Korpus referencyjny, harness BK-004 | `docs/evaluation/results/reference-corpus` | metryki korpusu 30 działek: identyfikacja, klasa strefy, MAE udziałów, kompletność pól | `python3 backend/scripts/evaluate_reference_corpus.py --corpus backend/tests/fixtures/reference_corpus/manifest.json --output-dir docs/evaluation/results/reference-corpus --mode offline` | offline |
| Korpus referencyjny 2.0 (AU-608, 64 działki) | `docs/evaluation/results/reference-corpus-v2` | przebiegi offline i live na korpusie rozszerzonym; wartości 34 nowych działek to adnotacje modelu bez przeglądu człowieka | polecenia w [README](../evaluation/results/reference-corpus-v2/README.md) | offline+live |
| BK-601 poprawność | `docs/evaluation/results/accuracy` | zgodność pól i statusów, macierze pomyłek, rejestr błędów, determinizm trzech biegów | `python3 backend/scripts/evaluate_reference_corpus.py --study --repeat 3` | offline |
| BK-602 centroid a przecięcie (pierwszy przebieg) | `docs/evaluation/results/centroid` | różnice metody centroidu i przecięcia na pierwszym zbiorze | `python3 backend/scripts/compare_centroid_intersection.py --output-dir docs/evaluation/results/centroid --repeat 2` | offline |
| BK-603 parser MPZP (legacy, 2026-09/10) | `docs/evaluation/results/parser` | recall/precision parsera MPZP sprzed v3 na korpusie BK-603 | `python3 backend/scripts/evaluate_mpzp_parser.py --mode offline --output-dir docs/evaluation/results/parser --repeat 2` | offline |
| Parser v3 (bramka jakości) | `docs/evaluation/results/parser-v3` | porównanie legacy / v3 / hybrid, raport bramki jakości | `python3 backend/scripts/evaluate_mpzp_parser.py --engine legacy v3 hybrid --output-dir docs/evaluation/results/parser-v3` oraz `python3 backend/scripts/mpzp_quality_gate.py gate`; przeliczenie z 2026-12-23 ([raport](../evaluation/results/parser-v3/gate_report_2026-12-23.md), `NOT_DECIDABLE`, dane rozwojowe) z zapisanego biegu 2026-11-10, polecenie w sekcji „Pochodzenie” raportu | offline+live |
| Parser MPZP z modelem, bieg 2026-11-10 | `docs/evaluation/results/mpzp-ai-live-2026-11-10` | wynik hybrydy z modelem językowym i powtórka z zapisanych odpowiedzi | `python3 backend/scripts/evaluate_mpzp_parser.py --engine hybrid --live` | live |
| Badanie modeli językowych | `docs/evaluation/results/llm-spike` | pomiary modeli na wejściach MPZP przed wyborem silnika | `python3 backend/scripts/llm_spike.py prepare` | live |
| Centroid a przecięcie (AU-112/113) i adresy | `docs/evaluation/results/au112-113` | wynik dokładny na 13 działkach, 3 gminy; testy UI adresów; logi testów | `python3 backend/scripts/compare_centroid_intersection.py --corpus backend/tests/fixtures/centroid_corpus/manifest.json --zone-layers backend/tests/fixtures/centroid_zone_layers --repeat 2 --output-dir docs/evaluation/results/au112-113/centroid` | offline+test |
| Odtwarzalność raportu i pakietu audytowego (BK-606) | `docs/evaluation/results/reproducibility` | te same skróty raportu, załącznika i pakietu audytowego w kolejnych środowiskach | `python3 backend/scripts/reproducibility_experiment.py run` | offline |
| Wstrzykiwanie awarii w `/analyze` (BK-604) | `docs/evaluation/results/failure-injection` | 167/167 poprawnych degradacji; źródło nigdy nie daje „brak ograniczeń” | `pytest tests/test_failure_injection_analyze.py` ([opis](../evaluation/results/failure-injection/README.md)) | test |
| Badanie wydajności (BK-605) | `docs/evaluation/results/performance` | czasy analizy, PDF i kafli POG; trzy przebiegi (dwa żywe, jeden zamrożony) | `python3 backend/scripts/benchmark_analyze.py report --input-dir docs/evaluation/results/performance/2026-12-10-live-run2` | live+offline |
| Live smoke korpusu | `docs/evaluation/results/live-smoke` | brak odpowiedzi 5xx na 30 działkach w kolejnych dniach, status i czasy | `python3 backend/scripts/live_smoke_corpus.py --base-url http://localhost:8000` | live |
| POG krajowy | `docs/evaluation/results/pog-national` | import 465 aktów, czasy kafli, zrzuty UI | `python3 backend/scripts/measure_pog_tiles.py`, [opis](../evaluation/results/pog-national/README.md) | live |
| BDOT10k: droga i zabudowa | `docs/evaluation/results/bdot10k` | kontrola krzyżowa GDAL, przebiegi bez wydania i poza pokryciem | `python3 backend/scripts/verify_bdot10k_with_gdal.py` | live |
| Zakres P2 (3D, RCN, dostępność, harmonogram) | `docs/evaluation/results/bk-801-806` | pomiary na żywych danych w trzech iteracjach | [protokół](../evaluation/bk-801-806-verification.md) | live |
| AU-001–003: poprawki P0 | `docs/evaluation/results/au-001-003` | live smoke po poprawkach | [protokół](../evaluation/au-001-003-verification.md) | live |
| AU-004: parser KIMPZP | `docs/evaluation/results/au-004` | odpowiedź API, raport, UI i korpus dla aktów w punkcie | [protokół](../evaluation/au-004-verification.md) | ręczny |
| AU-005–007: dostęp, limity, single-flight | `docs/evaluation/results/au-005-007` | pomiary na żywo i dziennik single-flight | [protokół](../evaluation/au-005-007-verification.md) | live |
| AU-008: popover adresów | `docs/evaluation/results/au-008` | pomiary elementu pod kursorem i zrzuty 375x812 oraz 1440x900 | [protokół](../evaluation/au-008-verification.md) | ręczny |
| AU-010: łańcuch dostaw | `docs/evaluation/results/au-010` | log bramek (audyt zależności, lint, typy) i zrzut mapy po aktualizacji MapLibre | [protokół](../evaluation/au-010-verification.md) | test |
| AU-102: sekcje stref MPZP | `docs/evaluation/results/au-102` | porównanie przed i po zmianie sekcji stref | [opis](../evaluation/au-102-zone-section-causes.md) | offline |
| AU-104–106: kompletność i import POG | `docs/evaluation/results/au-104-106` | czasy importu POG | [protokół](../evaluation/au-104-106-verification.md) | live |
| AU-108–111: pokrycie, teren, interfejs | `docs/evaluation/results/au108-111` | pokrycie testami, odbiór UI terenu, metadane wydań trzech gmin | [protokół](../evaluation/au108-111-verification.md) | test+ręczny |
| AU-202–204: wdrożenie lokalne | `docs/evaluation/results/au202-204` | testy, live smoke i dowód z wdrożenia lokalnego 2026-10-19 | [odbiór](../evaluation/au202-204-acceptance.md) | live+test |
| AU-210–212: teren złożony, pliki obrysu, EGiB | `docs/evaluation/results/au210-212` | live smoke korpusu 30 działek i terenu złożonego | [protokół](../evaluation/au210-212-verification.md) | live |
| AU-407: silniki rasteryzacji PDF (72 dpi) | `docs/evaluation/results/au-407-pdf-backends.json` | porównanie silników PDF | `python3 backend/scripts/compare_pdf_backends.py` | offline |
| AU-407: silniki rasteryzacji PDF (200 dpi) | `docs/evaluation/results/au-407-pdf-backends-200dpi.json` | porównanie silników PDF przy 200 dpi | `python3 backend/scripts/compare_pdf_backends.py` | offline |
| BK-103–105: odbiór | `docs/evaluation/results/bk-103-105-verification.md` | protokół odbioru | opis w pliku | ręczny |
| BK-106–107: POG Sopot | `docs/evaluation/results/bk-106-107` | wynik importu i raportu POG dla Sopotu | [protokół](../evaluation/results/bk-106-107-verification.md) | live |
| BK-106–107: odbiór | `docs/evaluation/results/bk-106-107-verification.md` | protokół odbioru | opis w pliku | ręczny |
| BK-202–203: MPZP w dwóch strefach | `docs/evaluation/results/bk-202-203` | wynik i raport PDF dla działki w dwóch strefach | [protokół](../evaluation/results/bk-202-203-verification.md) | ręczny |
| BK-202–203: odbiór | `docs/evaluation/results/bk-202-203-verification.md` | protokół odbioru | opis w pliku | ręczny |
| BK-204: wznowienie analizy | `docs/evaluation/results/bk-204` | stany oczekiwania i wznowienia oraz raport | [protokół](../evaluation/results/bk-204-205-verification.md) | ręczny |
| BK-204–205: odbiór | `docs/evaluation/results/bk-204-205` | materiały odbioru | [protokół](../evaluation/results/bk-204-205-verification.md) | ręczny |
| BK-204–205: protokół | `docs/evaluation/results/bk-204-205-verification.md` | protokół odbioru | opis w pliku | ręczny |
| BK-205: raport i wynik | `docs/evaluation/results/bk-205` | wynik analizy i raport PDF | [protokół](../evaluation/results/bk-204-205-verification.md) | ręczny |
| BK-301–302: raport i statusy | `docs/evaluation/results/bk-301-302` | odpowiedź API i warianty raportu (płaski, legacy, brak pokrycia, przekroczenie czasu) | [protokół](../evaluation/results/bk-301-302-verification.md) | ręczny |
| BK-301–302: odbiór | `docs/evaluation/results/bk-301-302-verification.md` | protokół odbioru | opis w pliku | ręczny |
| BK-303: metryki ewaluatora i niedostępność | `docs/evaluation/results/bk-303` | metryki i raport przy niedostępnym źródle | opis w katalogu | ręczny |
| BK-401–403: mapa POG | `docs/evaluation/results/bk-401-403` | kontrakt HTTP, aktywne wydanie, zrzuty mapy i raportu, podsumowania testów | [protokół](../evaluation/results/bk-401-403-verification.md) | test+ręczny |
| BK-401–403: odbiór | `docs/evaluation/results/bk-401-403-verification.md` | protokół odbioru | opis w pliku | ręczny |
| BK-404–406: inspektor i agregaty POG | `docs/evaluation/results/bk-404-406` | import demonstracyjny, kontrakt HTTP, podsumowania testów | [protokół](../evaluation/results/bk-404-406-verification.md) | test+ręczny |
| BK-404–406: odbiór | `docs/evaluation/results/bk-404-406-verification.md` | protokół odbioru | opis w pliku | ręczny |
| BK-501–503: raport PDF v2 i mapy | `docs/evaluation/results/bk-501-503` | przykładowe PDF-y, mapy referencyjne, podsumowania testów | `python backend/scripts/export_report_field_mapping.py`, [protokół](../evaluation/results/bk-501-503-verification.md) | test+ręczny |
| BK-501–503: odbiór | `docs/evaluation/results/bk-501-503-verification.md` | protokół odbioru | opis w pliku | ręczny |
| BK-504–505: kompletność i pakiet audytowy | `docs/evaluation/results/bk-504-505` | odpowiedzi API, raporty, stany rozłączne, pakiet audytowy | `python backend/scripts/verify_audit_package.py`, [protokół](../evaluation/results/bk-504-505-verification.md) | ręczny |
| BK-504–505: odbiór | `docs/evaluation/results/bk-504-505-verification.md` | protokół odbioru | opis w pliku | ręczny |
| BK-601–603: logi testów | `docs/evaluation/results/bk-601-603` | pełny przebieg testów i pokrycie przy odbiorze badań | [protokół](../evaluation/bk-601-603-verification.md) | test |
| Task 28.10: szukanie uchwały po numerze w RU | `docs/evaluation/results/ru-resolution-lookup` | wynik wyszukiwania numerów uchwał bez linku na zamrożonych odpowiedziach RU (limity 12 i 500 pobrań) | `python backend/scripts/evaluate_ru_resolution_lookup.py`, [ADR-070](../adr/ADR-070-szukanie-uchwaly-po-numerze-w-ru-i-dzienniku-urzedowym.md) | offline |

## Wersje danych i ograniczenia odtwarzania

Stan z 2026-12-20 (komenda `reproduce` na commicie, w którym powstał ten indeks, w obrazie testowym backendu):

| Tabela | Wynik | Uwaga |
|---|---|---|
| Metryki korpusu referencyjnego | zgodne z zamrożonymi (pomijane są czasy i pamięć podręczna; metryki dodane później, np. ryzyka, są tylko wykazane) | ten sam korpus i zamrożone odpowiedzi źródeł |
| Centroid a przecięcie (AU-112) | zgodne, ten sam skrót wyniku | |
| Parser MPZP legacy (BK-603) | **różnica**: skrót istoty wyniku różni się od zamrożonego | silnik `legacy` zmienił się po zamrożeniu BK-603 (m.in. kalibracja pewności, stany braku wartości); tabela BK-603 jest wynikiem *tamtego* kodu; commit zapisany w jej `run_manifest.json` jest właściwym punktem odtworzenia (nie sprawdzano w tym zadaniu) |

Dlatego liczby w pracy muszą wskazywać zarówno plik wyniku, jak i commit z jego manifestu; sam `HEAD` nie odtwarza wszystkich tabel bit w bit.
Wyniki `live` są zapisem stanu usług zewnętrznych z danego dnia; nie powtarzają się na żądanie.
Zrzuty ekranu i PDF-y z trybu `ręczny` nie przeszły ponownej kontroli wizualnej w ramach tego zadania.
