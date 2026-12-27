# Korpus referencyjny 2.0 (AU-608): przebiegi z 2026-12-22, 2026-12-23 i 2026-12-24 (dwa)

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

- `live-2026-12-23/` — powtórny przebieg na commicie `4b5f82e`, jedna analiza naraz, z osobnymi wynikami pierwszego
  przejścia i po jednym ponowieniu: [porównanie z 2026-12-22](live-2026-12-23/comparison.md). Próg nadal niespełniony
  (29/33 po ponowieniu), 1 × HTTP 500 w pierwszym przejściu, przyroda `unknown` w 52/64. Stare wyniki bez zmian.
- `live-2026-12-24/` — przebieg na commicie `0ae7593` (po poprawkach ISOK i GDOŚ), ta sama metoda, limit klienta 450 s:
  [porównanie z 2026-12-23](live-2026-12-24/comparison.md). Próg nadal niespełniony (29/33 po ponowieniu), powódź i
  przyroda `unknown` w 0/63 udanych analiz, 1 × HTTP 503 (ULDK) na przejście, `complete` 0/63 (bez importu BDOT10k nie
  może być inaczej). Dwa pojedyncze przebiegi nie dowodzą przyczyny poprawy.
- `live-2026-12-24-b/` — przebieg z tego samego dnia na commicie `5971100`, ta sama metoda, limit klienta 600 s, po
  imporcie BDOT10k dla 17 powiatów, jedno ponowienie 2 działek:
  [porównanie przebiegów 2026-12-24](live-2026-12-24-b/comparison.md). Próg nadal niespełniony (29/33), 64 × HTTP 200,
  powódź i przyroda `unknown` w 0/64, teren w 2/64 (limit usługi NMT), `complete` 8/64 (dzięki danym BDOT10k; bez nich
  niemożliwe), strefa MPZP dla 8 działek zamiast 13 (inne odpowiedzi KIMPZP).

Polecenia (przebieg 2026-12-22):

```bash
python3 backend/scripts/evaluate_reference_corpus.py --corpus backend/tests/fixtures/reference_corpus/manifest_v2.json \
    --output-dir docs/evaluation/results/reference-corpus-v2/offline
python backend/scripts/live_smoke_corpus.py --base-url http://backend:8000 \
    --manifest backend/tests/fixtures/reference_corpus/manifest_v2.json --concurrency 3 --timeout 300 --output live-smoke.md
python backend/scripts/evaluate_reference_corpus.py --corpus backend/tests/fixtures/reference_corpus/manifest_v2.json \
    --mode live --base-url http://backend:8000 --output-dir docs/evaluation/results/reference-corpus-v2/live
```

## Przyczyny różnic w trybie live (zbadane częściowo)

- `real-051`: błąd aplikacji — `PogZoneResult.area_pct` = 100,00000000000003 nie przechodził walidacji (`≤ 100`), lokalne
  wydanie POG było odrzucane i analiza pokazywała plan wiążący z zerem stref. Naprawiony w `94e883a`, potwierdzony
  przebiegiem 2026-12-23.
- `real-045`, `048`, `049` (strefy `SK` 1–3 m²) i `048` (OUZ 1,12 m² wobec 0,00001 m²): przyczyna ustalona 2026-12-23,
  **to nie jest błąd aplikacji** (kodu nie zmieniano, wartości oczekiwanych też nie). Aplikacja i korpus biorą te same
  obiekty z Rejestru Urbanistycznego, ale w różnych układach: aplikacja czyta plik GML aktu w układzie źródłowym
  (EPSG:2177) i sama przelicza go do EPSG:2180 (PROJ), a korpus pobierał z WFS geometrię przeliczoną przez serwer
  (`srsName` EPSG:2180). Zmierzone przesunięcie jest stałe w obrębie gminy: przy `048` i `049` wynik serwera leży 4,02 mm na północ od wyniku
  aplikacji (odchylenie standardowe 0,03 mm); PROJ zgadza się z niezależnym przeliczeniem szeregami Krügera do
  0,0001 mm. Po cofnięciu przesunięcia pola z aplikacji odtwarzają korpus (2SK: 2,645 wobec 2,635 m²; 2SK przy `048`:
  1,164 wobec 1,166 m²; reszta różnicy to zapis współrzędnych źródła z 2 miejscami po przecinku). Te „strefy” to paski o szerokości kilku
  milimetrów wzdłuż granicy działki. W aplikacji mają poniżej 1 m² i udział poniżej 0,5%, więc trafiają do
  `topological_slivers` (zachowane w wyniku, poza tabelą stref), zgodnie z AU-110. Przy `045` przesunięcie wynosi
  4,5 mm (10SK: po cofnięciu 1,089 wobec 1,079 m²).
- `flood`/`nature` `unknown` w live: usługi ISOK/GDOŚ nie dały użytecznej odpowiedzi; to nie jest brak zagrożenia. Dla
  GDOŚ zobacz defekt 2 w [porównaniu](live-2026-12-23/comparison.md); stan po poprawce: [porównanie z 2026-12-24](live-2026-12-24/comparison.md).

## Przeliczenie 2026-12-24: parowanie obiektów ryzyka (issue 359)

Katalogów wyników nie przepisano. Dotychczas `risk_area_mae` i `risk_share_mae` parowały obiekty tylko po `class`,
a oczekiwane formy ochrony przyrody mają `name` i `type`. Nazwane formy nie trafiały więc do tych metryk, a para
powstawała jedynie z obiektami bez nazwy (`real-039`: rezerwat z bezimiennym pomnikiem, błąd 26,466 m²). Teraz parę
wyznacza klasa albo nazwa i rodzaj; kilku kandydatów o tej samej tożsamości to para `ambiguous`, poza MAE (styk granicy
bez wspólnej powierzchni nie konkuruje z jedynym obiektem przecinającym). Wartości
oczekiwanych i progów nie zmieniono; przeliczono zapisane odpowiedzi przebiegów, bez nowych zapytań.

| Zbiór | liczba par | `risk_area_mae` [m²] | maksimum [m²] | `risk_share_mae` [pp] |
|---|---|---|---|---|
| offline | 68 → 112 | 0 → 0 | 0 → 0 | 6,1e-16 → 8,8e-16 |
| 2026-12-23, pierwsze przejście | 34 → 38 | 0 → 0 | 0 → 0 | 2,2e-5 → 2,1e-5 |
| 2026-12-23, po ponowieniu | 36 → 33 | 0 → 0 | 0 → 0 | 2,2e-5 → 1,9e-5 |
| 2026-12-24, pierwsze przejście | 66 → 101 | 0,401 → 0,00001 | 26,466 → 0,001 | 0,00014 → 0,000019 |
| 2026-12-24, po ponowieniu | 69 → 101 | 0,384 → 0,00001 | 26,466 → 0,001 | 0,00014 → 0,000019 |

Część `base_1.0`: offline i 2026-12-24 20 → 21 par, w 2026-12-23 liczba par bez zmiany. Rozszerzenie: offline 48 → 91, 2026-12-23 17 → 21 i 19 → 16,
2026-12-24 46 → 80 i 49 → 80. Pozostałe metryki `report.md`/`metrics.csv` (w tym `zone_class_accuracy`, macierze
pomyłek i kompletność) bez zmian.

W porównaniu pól pojawiają się wiersze `ambiguous` i `count`: aplikacja podaje osobno obszar ptasi i siedliskowy
Natura 2000 o tej samej nazwie, a wartość oczekiwana ma jeden obiekt. To różnica liczności (`mismatch`), której nie
rozstrzygnięto. Badanie offline (`--study`) na korpusie 1.0: `real-007` ma dwie strefy tej samej klasy, więc zgodność
pól zmienia się z 0,973631 (480/493) na 0,973415 (476/489), a liczba porównań udziałów z 49 na 47; skrót
`substantive_sha256` jest inny. Wyników w `reproducibility/` nie przepisano.

## Przyczyna różnicy w `real-007`

`real-007` (Kraków): oczekiwane strefy `KD/L+T`, `U.11`, `ZP.4`; aplikacja zwróciła `U.9` i `ZP.4`. To nie jest błąd korpusu ani zmiana planu:
ponowny odczyt WFS z 2026-12-23 odtwarza powierzchnie. Bez lokalnego wektora stref aplikacja pobiera symbole z KIMPZP GetFeatureInfo w 6 punktach
działki, a korpus powstał z pełnego przecięcia geometrii. `U.11` i `KD/L+T` leżą ponad 12 m od każdego z tych punktów, więc nie zostały odpytane.
`U.9` (0,063 m² na działce) pochodzi z tolerancji zapytania: leży 1,63 m od jednego z punktów. Lista stref z punktów może być więc niepełna.
Wartości oczekiwanych nie zmieniono.
