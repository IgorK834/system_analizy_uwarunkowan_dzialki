# Korpus referencyjny 2.0 (AU-608): przebiegi z 2026-12-22

Wartości oczekiwane 34 nowych działek wyznaczył model, nie na ślepo, bez przeglądu człowieka. **Żadna liczba z tego
katalogu nie dowodzi poprawności aplikacji ani ogólności**; obie części korpusu raportowane są osobno.

- `offline/` — zamrożone obserwacje (dla rozszerzenia w dużej mierze tautologiczne: te same reguły wyznaczyły
  obserwacje i wartości oczekiwane). Próg `zone_share_mae` i pozostałe: bez naruszeń.
- `live/` — działający backend na izolowanym stosie, po imporcie POG dziesięciu gmin poleceniem `pog-sync`. Limit
  żądań wyłączony. `live-smoke.md`: 64 × HTTP 200, 0 odpowiedzi 5xx, 0 z 64 `complete`. `report.md` i
  `offline-vs-live.md`: ewaluacja `--mode live` z analiz z pamięci podręcznej tego samego przebiegu, więc czasy nie są
  miarą wydajności. Próg `zone_class_accuracy` ≥ 0,95 **nie jest spełniony** (0,848).

Pole `commit_sha`/`Commit` w przebiegach live to `unknown` (przebieg w kontenerze bez `.git`, na drzewie z
niezatwierdzonymi zmianami AU-608 na bazie `ee5912f`). W przebiegu offline `commit_sha` to `ee5912f`.

Polecenia:

```bash
python3 backend/scripts/evaluate_reference_corpus.py --corpus backend/tests/fixtures/reference_corpus/manifest_v2.json \
    --output-dir docs/evaluation/results/reference-corpus-v2/offline
python backend/scripts/live_smoke_corpus.py --base-url http://backend:8000 \
    --manifest backend/tests/fixtures/reference_corpus/manifest_v2.json --concurrency 3 --timeout 300 --output live-smoke.md
python backend/scripts/evaluate_reference_corpus.py --corpus backend/tests/fixtures/reference_corpus/manifest_v2.json \
    --mode live --base-url http://backend:8000 --output-dir docs/evaluation/results/reference-corpus-v2/live
```

## Przyczyny różnic w trybie live (zbadane częściowo)

- `real-051`: błąd aplikacji — `PogZoneResult.area_pct` = 100,00000000000003 nie przechodzi walidacji (`≤ 100`), lokalne
  wydanie POG jest odrzucane i analiza pokazuje plan wiążący z zerem stref.
- `real-045`, `048`, `049`: strefy `SK` o polu 1–3 m² są w wartościach oczekiwanych (próg 1 m²), a nie ma ich w
  odpowiedzi; `048` także OUZ 1,12 m² wobec 0,00001 m². Przyczyna nie została ustalona.
- `flood`/`nature` `unknown` w live: usługi ISOK/GDOŚ nie odpowiedziały; to nie jest brak zagrożenia.
