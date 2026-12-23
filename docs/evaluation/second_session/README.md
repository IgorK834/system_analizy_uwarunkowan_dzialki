# Druga sesja ground truth korpusu 2.0 (AU-608) — instrukcja dla człowieka

**Status: NIEWYKONANA.** Wartości pierwszej sesji dla 34 nowych działek wyznaczył model, nie na ślepo. Drugą sesję musi
wykonać **człowiek, który nie widział wartości oczekiwanych**. Nie może jej wykonać ani symulować model.

## Czego nie otwierać przed zakończeniem odczytów

- `backend/tests/fixtures/reference_corpus/manifest.json` i `manifest_v2.json`,
- `backend/tests/fixtures/reference_corpus/artifacts/evidence/`,
- `docs/evaluation/corpus_coverage_matrix.md`, `docs/evaluation/results/`, `docs/evaluation/error_analysis.md`,
- wyników aplikacji (UI, API, raport PDF) dla działek z arkusza.

## Co wolno

- obrys działki: `backend/tests/fixtures/reference_corpus/artifacts/parcels/<case_id>.geojson` (EPSG:2180) albo ULDK,
- oficjalne usługi w QGIS (lub innym narzędziu) z `docs/data_sources/catalog.yaml`: WFS `app-pog` Rejestru
  Urbanistycznego, WFS MZP/MRP ISOK, WFS GDOŚ, KIMPZP (discovery), NMT GUGiK,
- dla nowych działek (031–064) także zamrożone surowe odpowiedzi w `artifacts/excerpts/<case_id>.json.gz` (tylko lokalnie
  u właściciela, nie ma ich w repozytorium; bez wartości oczekiwanych; geometrie przycięte do okna 50 m wokół działki).

Usługi żywe mogły się zmienić po dacie zamrożenia (2026-09-23 dla 001–030, 2026-12-22 dla 031–064). Jeśli to
widać, opisz to w kolumnie `notes`.

## Jak wypełnić `sheet.csv`

1. Wypełnij kolumnę `value` w **każdym** wierszu. Cztery pierwsze wiersze: kto, kiedy, czym i czy nie widział wartości
   oczekiwanych (`tak`).
2. Gdy nie da się ustalić wartości z oficjalnego źródła, wpisz `unknown`. Puste pole nie jest odpowiedzią. Awaria usługi
   to `unknown`, nie `none` ani `0`.
3. Reguły (protokół [`ground_truth_protocol.md`](../ground_truth_protocol.md), obliczenia w EPSG:2180):
   - `geometry.area`, `geometry.perimeter` — z wielokąta działki;
   - `pog.legal_status` — status aktu, którego strefy przecinają działkę; kilka różnych statusów → `unknown`;
   - `pog.zone_symbols` — symbole stref z przecięciem co najmniej 1 m²;
   - `ouz.relation` — `inside` (≥ 99,99% pola), `partial`, `boundary` (przecięcie < 1 m²), `outside`;
   - `mpzp.plan_numbers` — numery uchwał wymienionych planów; brak odpowiedzi o planie to `unknown`;
   - `flood.relation`, `nature.relation` — `intersection` (≥ 1 m²), `boundary` (tylko styk), `none`,
     `intersection_and_boundary` (przecięcie jednej cechy i styk innej);
   - `terrain.relief` — Hmax − Hmin z NMT; powyżej 100 000 m² usługa nie obsługuje działki → `unknown`.

## Obliczenie zgodności

```bash
python backend/scripts/reference_corpus_second_session.py agreement
```

Wymaga zależności backendu (Shapely). Skrypt odmawia (kod 2), gdy arkusz jest pusty lub niepełny. Próbę (13 z 64,
ziarno 20261222, warstwy w `STRATA` skryptu) można odtworzyć poleceniem `... sample --sheet <nowy plik>`.
Tolerancje liczbowe: pole 1 m², obwód 0,5 m, deniwelacja 0,1 m.

## Próg akceptacji — OTWARTA DECYZJA WŁAŚCICIELA

Propozycja: zgodność ogółem ≥ 0,90 i 1,00 dla `flood.relation` oraz `nature.relation`; każda rozbieżność opisana i
rozstrzygnięta przy źródle (protokół §7). Skrypt nie przyjmuje progu domyślnie (`--threshold` podaje właściciel) i
sprawdza tylko próg ogólny.
