# Badanie wydajności analizy (BK-605 / RQ6, Task 27.2, #353; kryteria z #244)

Pomiar `POST /analyze`, raportu PDF i kafli MVT POG skryptem `backend/scripts/benchmark_analyze.py`. Wszystkie liczby poniżej pochodzą z
`summary.md` / `results.json` w katalogach przebiegów; tabele i wykresy odtwarza z CSV/JSON polecenie

```bash
python3 backend/scripts/benchmark_analyze.py report --input-dir docs/evaluation/results/performance/2026-12-10-live-run2
```

| Katalog | Co to jest | Obserwacji (ok / błędów) |
|---|---|---|
| `2026-12-10-live-run1/` | na żądanie żywe usługi, demo seed; w trakcie przebiegu **incydent ULDK** (503 po 3 próbach, przekroczenia czasu) | 91 (77 / 14) |
| `2026-12-10-live-run2/` | drugi przebieg żywy, ten sam zestaw; ULDK znów odmawiał w części prób | 339 (323 / 16) |
| `2026-12-10-frozen/` | zamrożone odpowiedzi źródeł (`tests/e2e_server.py`, respx w procesie API): koszt własny aplikacji bez sieci | 93 (93 / 0) |

W każdym katalogu: `observations.csv` (jeden wiersz = jedno żądanie, także błędy), `results.json` (warunki, statystyki), `summary.csv`, `stages.csv`,
`summary.md`, `chart-*.svg`. Sprzęt, obrazy (id), commit i ziarno są w `results.json` → `meta.environment`.

## Jak powtórzyć

1. Izolowany projekt Compose (nie stos deweloperski), bez `.env`, z `REQUEST_TIMING_ENABLED=true`, `RATE_LIMIT_ENABLED=false` (limit `force_refresh` to 5/min),
   `ADMIN_API_KEYS` i stałym `ACCESS_TOKEN_SECRET`; port backendu opublikowany na `127.0.0.1`; zasilenie `scripts/demo_seed.sh` (adaptowane do projektu),
   [docs/operations/demo.md](../../../operations/demo.md). Drugi backend z `ANALYSIS_SINGLEFLIGHT_ENABLED=false` (wariant porównawczy).
2. `python3 backend/scripts/benchmark_analyze.py run --base-url http://127.0.0.1:PORT --output-dir <katalog> --seed 353 --samples 5 --timeout 240 --admin-key <klucz>
   --ru-pog-budget 6 --no-singleflight-url http://127.0.0.1:PORT2 --restart-command "docker compose -p <projekt> … restart backend"`.
3. Wariant zamrożony: `python -m tests.e2e_server` (obraz testowy), `--mode frozen --scenarios cold,warm,pdf --parcels 126105_9.0001.580/4,146510_8.0502.1/3,141801_4.0701.23/8`.

Reprodukowalność: stała lista działek (`DEFAULT_PARCELS`: Bielsko-Biała `246101_1.0056.155/3`, Legnica `026201_1.0009.1319/4` — lokalny POG; Kraków
`126105_9.0001.580/4`, Warszawa `146510_8.0502.1/3` — bez lokalnego POG), ziarno `--seed` (kolejność działek przy `--shuffle`, `--random-parcels N` z korpusu,
wybór sąsiednich kafli), zapis środowiska. Wyniki **na żywo są z natury zaszumione** (usługi państwowe, pora dnia, ich awarie) — powtórzenie da inne liczby;
deterministyczny jest tylko wariant zamrożony (z dokładnością do szumu maszyny).

## Warunki i ograniczenia pomiaru

* macOS arm64 (12 CPU, 24 GB, Docker 29.9.3, VM 12 CPU / 7,7 GB), Python 3.13, PostGIS 16-3.4; obrazy z 2026-12-08, kod aplikacji z roboczego drzewa
  (commit `a5c43a1` + zmiany niezacommitowane). **Parser LLM wyłączony** (brak `.env`): pomiar nie obejmuje czasu modelu.
* Czas klienta = do ostatniego bajtu odpowiedzi, z lokalnego hosta. Czas upstream per żądanie = do nagłówków odpowiedzi (bez pobierania ciała).
* **Zimny stan cache** (`cold`): `POST /analyze?force_refresh=true` omija wiersz cache w `analyses` (`should_refresh_analysis`). Inne warstwy zostają:
  pamięć procesu (cache odkrywania POG RU 24 h, siatka NMT, warstwy hałasu, kafle MVT), połączenia HTTP i cache po stronie usług źródłowych.
  Dlatego pierwsza próba każdej działki następuje **po restarcie backendu** (`process_cold`), a kolejne to „force_refresh w rozgrzanym procesie”.
  Tego, co leży po stronie usług zewnętrznych, nie da się wyczyścić.
* Próby: 5 na działkę i scenariusz (live), 10 (zamrożony); 4 działki. **p95 przy n < 20 jest oszacowaniem ograniczonym przez max** — traktować jako rząd wielkości.
* Błędy i przekroczenia czasu są osobną statystyką (`n_error`, klasy `http_5xx`, `timeout`…); opóźnienia `ok` liczone bez nich, `all` z nimi.
* W przebiegu 1 jedno ręczne żądanie `curl` (ok. 17:46Z) dołączyło jako oczekujący do trwającej analizy fazy `warm/setup`; nie zmienia pomiarów lidera.
* Nie mierzono: wariantu **asynchronicznego** (analiza asynchroniczna #338 / Task 25.1 **nie jest wdrożona**, więc porównanie sync/async jest niemierzalne), kafli WMS (PNG),
  kafli terenu 3D, wielu workerów uvicorn, obciążenia (to nie test obciążeniowy). Żądania upstream liczy opakowanie `httpx.send` (redirecty w jednym `send` = 1);
  zgodność licznika z liczbą odpowiedzi serwera zamrożonego nie została zweryfikowana niezależnie.

## Wyniki (mediany/p95/max w ms; szczegóły w `summary.md`)

### Zimny start — `cold` (żywe usługi)

| Działka (warstwa) | Przebieg 1: n ok/n, p50 / max | Przebieg 2: n ok/n, p50 / max | Żądań upstream (min–max) |
|---|---|---|---|
| Bielsko-Biała (lokalny POG) | 5/5, 46 186 / 51 518 | 5/5, 43 929 / 47 677 | 29–36 |
| Legnica (lokalny POG) | 5/5, 56 295 / 61 289 | 5/5, 56 939 / 70 787 | 29–35 |
| Kraków (bez lokalnego POG; dokument uchwały) | 5/5, 98 610 / 126 330 | 1/5, 204 439 | 44–52 |
| Warszawa (bez lokalnego POG) | 2/5, 106 696 / 195 223 | 0/5 | 56 |

Zbiorczo: przebieg 1 — 20 prób, 3 błędy (2× 503, 1× timeout 240 s); przebieg 2 — 20 prób, 9 błędów (`503 UPSTREAM_UNAVAILABLE`: ULDK odmawia już na etapie
identyfikacji działki, ~3 s po 3 próbach). Warstwa `local_pog` p50 ≈ 45–52 s, `external` p50 ≈ 99–204 s przy bardzo małej liczbie udanych prób.

**Zamrożone źródła** (koszt własny aplikacji, 30 prób, 0 błędów): Kraków p50 587 / p95 2 139 / max 2 980 (parsowanie dokumentu uchwały ≈ 370 ms), Warszawa i Góra Kalwaria
p50 ≈ 170 ms. Czyli **praktycznie cały czas żywej analizy to oczekiwanie na usługi zewnętrzne**.

### Dekompozycja czasu (mediana etapu, ms; etapy równoległe nakładają się)

| Etap (rodzaj) | Bielsko-Biała | Legnica | Kraków | Warszawa |
|---|---|---|---|---|
| konteksty P2 (sieć, `optional_contexts_network`) | 40 010 | 40 011 | 40 026 | 40 016 |
| ISOK (`isok_flood`, w `context_gather`) | 2 266 | 13 475 | 44 852 | 5 819 |
| rzeźba terenu WCS (`terrain_relief`) | 3 306 | 2 656 | 4 213 | 4 401 |
| NMT (`nmt_extremes`) | 1 639 | 837 | 1 432 | 1 139 |
| KIMPZP discovery | 460 | 598 | 960 | – |
| kanał RU MPZP (`mpzp_ru_channel`) | 643 | 243 | – | 125 313 |
| POG z RU (`pog_ru_discovery`) / lokalny (`pog_local_release`) | lokalny ≈ 30–60 | lokalny 30 | – | 23 241 |
| dokument MPZP: pobranie / parsowanie (OCR nie wystąpił) | – | – | parsowanie 8 024 (przebieg 1) | – |
| lokalny PostGIS (BDOT, pokrycie, wektor MPZP, zapis) | ≈ 150 łącznie | ≈ 140 | – | – |

(przebieg 1; pełne tabele z `n` i max w `stages.csv`). Wniosek: **etapy lokalne (PostGIS, zapis) to rząd 10–150 ms**, a całość określają usługi zewnętrzne.
Stała ≈ 40 s etapu `optional_contexts_network` to czas wspólnego terminu konsolidacji kontekstów P2 (najwolniejszy: PGI `cbdgmapa.pgi.gov.pl`, ≈ 22 s) —
to główny kandydat do skrócenia lub przeniesienia poza ścieżkę krytyczną. Żądań upstream per analiza: 29–56; najwięcej: `sdi.gdos.gov.pl` (14, GDOŚ),
`mapy.geoportal.gov.pl` (5–12), `api.gios.gov.pl` (3–4), `cbdgmapa.pgi.gov.pl` (4).

### Trafienie w cache — `warm` (zero żądań upstream?)

Warunek „warm cache nie pobiera danych upstream” jest spełniony **dla wszystkich źródeł poza identyfikacją działki**: w każdej udanej próbie
`upstream_excluding_lookup` = 0 (live 1. i 2. przebieg, zamrożony). Ale **dokładnie 1 żądanie** do ULDK (`GetParcelById`) wykonuje każde trafienie, bo
`run_analysis` identyfikuje działkę przed sprawdzeniem cache (`parcel_lookup` to większość czasu trafienia). Zamrożony: p50 17 ms, p95 20 ms (30/30 ok, 1 żądanie).
Live (przebieg 2): Kraków p50 904, Warszawa 369, ale gdy ULDK zawodzi (`503`, 3 próby), **trafienie w cache też kończy się 503** (4/20 w przebiegu 2, 7/20 w 1.);
Legnica/Bielsko miały próby po 9–26 s. Próby bez trafienia (wygasły TTL `partial` = 15 min lub oczekiwanie na lidera) są oznaczone
`cache_state=cache_miss_unexpected`, nie wliczane do trafień. **Decyzja właściciela:** czy trafienie w cache ma omijać ULDK (cache jest kluczowany
identyfikatorem, geometria przy trafieniu nie jest potrzebna) — zmiana zachowania, nie wykonana w tym zadaniu.

### Lokalny PostGIS a usługi zewnętrzne

* Endpointy w pełni lokalne: podpowiedzi adresowe z lokalnego indeksu (10 prób, 0 błędów): p50 12–18 ms, p95 79–117 ms, 0 żądań upstream;
  kafle MVT POG: patrz niżej (rząd 2–66 ms).
* W analizie: lokalne etapy (`pog_local_release`, `mpzp_vector_local`, `bdot_context_local`, `land_cover_local`, `save_analysis`) ≤ ok. 150 ms razem; analiza w gminie z
  lokalnym POG omija odkrywanie POG w RU (0 żądań w etapach POG RU, Bielsko/Legnica) — w Warszawie ten etap kosztuje ok. 23 s i do 4 żądań.
* **Budżet zapytań POG (RU_POG_REQUEST_BUDGET=6, #298):** w próbach bez lokalnego POG etapy `pog_ru_discovery`+`pog_vector_fetch` użyły max 4 żądań (przebieg 1: Kraków, Warszawa) i 6 (Kraków, przebieg 2, 1 próba) — w budżecie, ale w drugim przypadku na granicy;
  tabela `pog_budget` w `results.json`.

### Kafle MVT POG (przebieg 2; 252 żądania, 36 kafli: 3 zoomy × 3 sąsiednie kafle × 4 działki; 0 błędów)

| Stan | n | p50 | p95 | max | rozmiar kafla |
|---|---|---|---|---|---|
| chybienie (`X-Tile-Cache: MISS`, pierwsze żądanie) | 36 | 4 | 24 | 66 | 0–17 kB (kafle bez stref = 0 B) |
| trafienie (`HIT`, powtórzenie) | 180 | 2 | 3 | 5 | j.w. |
| 304 (If-None-Match) | 36 | 2 | 2 | 3 | 0 B |

Kafle są w pamięci procesu (restart = zimny cache); chybienie to kodowanie z PostGIS (kafle gęstych stref ≈ 12–17 kB: 7–66 ms).
Rozmiary kafla mierzone nagłówkiem odpowiedzi; część kafli wokół działek poza zasilonymi gminami jest pusta.

### PDF (raport z zapisanego snapshotu; 0 żądań upstream)

Przebieg 1: 20/20 ok, p50 2 391, p95 3 012, max 3 571 ms; przebieg 2: p50 5 027, p95 7 636, max 8 127 (ta sama maszyna, wolniej — szum/obciążenie hosta); zamrożony: p50 2 268,
p95 2 835. Rozmiar 214–251 kB. Dominuje render WeasyPrint (`report_pdf_render` ≈ 2–3,8 s mediany), wczytanie snapshotu ≈ 40 ms, mapy ≈ 26 ms.

### Single-flight (3 równoległe identyczne żądania `force_refresh=true`, Bielsko-Biała, 2 powtórzenia na wariant)

| Wariant | Żądania upstream łącznie (powt. 1 / 2) | Różnych `analysis_id` | Uwagi |
|---|---|---|---|
| single-flight włączony | przebieg 1: 36 / 33; przebieg 2: 37 / 32 (przy 1 z 3 żądań ok w jednym powtórzeniu: pozostałe 503) | 1 | lider ≈ 32–37 żądań, reszta 0–1 (jedynie ULDK) |
| wyłączony | przebieg 1: 119 / 99; przebieg 2: 108 / 103 | 3 | ≈ N× pracy; czas p50 44 s (przebieg 2) do 179 s (przebieg 1, wolne usługi) |

Czyli single-flight redukuje żądania upstream ≈ N-krotnie (3 → 1 analiza). Obserwowane koszty: gdy lider trwa dłużej niż `ANALYSIS_SINGLEFLIGHT_WAIT_SECONDS` (90 s),
oczekujący dostają `503 ANALYSIS_IN_PROGRESS` (4 takie błędy w obu przebiegach) — przy wolnych usługach żywych analiza (do 261 s w logach) przekracza próg oczekiwania.

### Sync vs async

Niemierzalne: analiza asynchroniczna (#338) nie istnieje. Zmierzone opóźnienia synchroniczne (do ok. 200 s) wskazują, że wariant asynchroniczny jest tu uzasadniony.

## Rekomendacje budżetu czasu

Formuła skryptu: max(1,5 × p95, max), zaokrąglenie w górę do 5 s (`time_budget_recommendations`). Zalecenia na podstawie żywych przebiegów (ostrożnie: n małe):

| Operacja | Obserwowane | Zalecenie |
|---|---|---|
| analiza z lokalnym POG (świeża) | p50 44–57 s, max 71 s | budżet klienta/proxy ≥ **90 s** |
| analiza bez lokalnego POG / z dokumentem MPZP | p50 99–195 s, max 204 s | **210 s** albo analiza asynchroniczna; bieżące 90 s oczekiwania single-flight jest za krótkie |
| trafienie w cache | zamrożony 17–20 ms; live 0,3–1,5 s gdy ULDK działa | **10 s** (limit ULDK) — i rozważyć pominięcie ULDK przy trafieniu |
| PDF | p95 3–8 s | **15 s** |
| kafel MVT / adres z indeksu | p95 ≤ 100 ms | **2 s** |
| `ANALYSIS_SINGLEFLIGHT_WAIT_SECONDS` | – | podnieść do ≥ 210 s albo skrócić najwolniejsze etapy (P2 40 s, ISOK 13–95 s, RU 125 s) |

Przy tych wartościach 30 s (Kraków) i 5–15 s (pozostałe), cytowane w audycie, **nie są osiągalne na żywych usługach**: zmierzone p50 to 44–99 s.

## Otwarte decyzje i niezweryfikowane

* Czy skracać terminy usług (kontekst P2 40 s, RU 30 s × próby, ISOK) oraz czy trafienie w cache ma omijać ULDK — zmiany zachowania poza zakresem.
* Wyniki żywe zawierają incydenty ULDK/ISOK; nie mamy „czystego” przebiegu bez błędów. Warszawa/Kraków mają mało udanych prób (n 0–2 z 5) — ich p50/p95 to anegdota, nie estymata.
* Jednego przebiegu na maszynie i jednej pory dnia nie uogólniać; CI nie uruchamia pomiaru (wymaga sieci).
* Nie mierzono analizy z włączonym parserem LLM ani z indeksem MPZP offline (`MPZP_INDEX_ENABLED`); w żywych próbach OCR nie wystąpił (brak skanów).
