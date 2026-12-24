# Korpus 2.0 na żywych usługach: 2026-12-23 wobec 2026-12-24

Ten sam manifest, te same wartości oczekiwane i progi. Wartości 34 działek rozszerzenia wyznaczył model, nie na ślepo,
bez przeglądu człowieka: **liczby nie dowodzą poprawności aplikacji**. Poprzedni przebieg:
[`../live-2026-12-23/comparison.md`](../live-2026-12-23/comparison.md).

**To są dwa pojedyncze przebiegi w różnych dniach. Różnica między nimi nie dowodzi związku przyczynowego.** „Ustalona”
oznacza niżej, że w logu dzisiejszego przebiegu widać użycie nowej ścieżki kodu, bez której dzisiejsza odpowiedź nie
dałaby wyniku. „Prawdopodobna” i „nieustalona” nie są ustaleniem przyczyny.

## Jak wykonano przebieg 2026-12-24

- Commit `0ae759358117193314d5cb614cc8006392a100ce`; obrazy i skrypty z czystego klonu tego commita. Osobny projekt
  compose, nowe wolumeny, bez `.env`, `RATE_LIMIT_ENABLED=false`. Przed pomiarem `pog-enqueue` i
  `pog-sync --once --no-schedule` dla tych samych dziesięciu gmin (026201, 246101, 306401, 206101, 326201, 161101,
  221101, 143202, 026401, 141801), 01:55–02:01 UTC. BDOT10k nie importowano, tak jak poprzednio.
- **Jedna analiza naraz** (`--concurrency 1`). Równoległe zapytania wewnątrz analizy wykonuje sama aplikacja.
- Limit czasu klienta **450 s** (poprzednio 300 s), bo sama sekcja ISOK może trwać 180 s. Najdłuższa analiza: 163 s.
- Pierwsze przejście: 64 działki, 02:01:31–02:52:48 UTC.
- Jedno przejście ponowne z `force_refresh=true`: 03:00:42–03:08:30 UTC, 15 działek, kryterium jak poprzednio
  (odpowiedź inna niż 200 albo sekcja powodzi, przyrody lub terenu o statusie innym niż `available`): 034, 036, 041,
  042, 045, 047, 048, 054, 055, 056, 057, 058, 061, 063, 064. Wcześniejsza próba uruchomienia ponowienia przerwała się na
  błędnym formacie pliku z listą działek i nie wykonała żadnej analizy.
- Skrypty `live_smoke_corpus.py` i `evaluate_reference_corpus.py --mode live` czytały te same odpowiedzi przez lokalny
  pośrednik. Czasy w `report.md` to czasy pośrednika; czasy analiz są w `live-smoke*.md`. Czasy to obserwacja z jednego
  dnia i jednej maszyny, **nie pomiar wydajności**.
- „Po ponowieniu” to **ostatnia** odpowiedź każdej działki. HTTP 429 nie wystąpiło.

## Metryki

| Metryka (liczniki/mianowniki) | 12-23, pierwsze przejście | 12-23, po ponowieniu | 12-24, pierwsze przejście | 12-24, po ponowieniu |
|---|---:|---:|---:|---:|
| odpowiedzi HTTP (64 działki, ostatnie) | 63 × 200, 1 × 500 | 64 × 200 | 63 × 200, 1 × 503 | 63 × 200, 1 × 503 |
| odpowiedzi w samym ponowieniu | — | 58 × 200 | — | 14 × 200, 1 × 503 |
| identyfikacja działki | 63/64 | 64/64 | 63/64 | 63/64 |
| klasa strefy (próg 0,95: **niespełniony** we wszystkich) | 28/32 = 0,875 | 29/33 = 0,879 | 28/32 = 0,875 | 29/33 = 0,879 |
| klasa strefy, korpus 1.0 | 9/10 | 9/10 | 9/10 | 9/10 |
| klasa strefy, rozszerzenie | 19/22 | 20/23 | 19/22 | 20/23 |
| MAE udziałów [p.p.] | 0,0023 | 0,0023 | 0,0023 | 0,0023 |
| największy błąd udziału [p.p.] | 0,037 | 0,037 | 0,037 | 0,037 |
| MAE pola ryzyka [m²] (liczba porównań) | 0 (34) | 0 (36) | 0,401 (66), zob. defekt 2 | 0,384 (69), zob. defekt 2 |
| powódź tp/fp/fn/tn | 14/0/0/34 | 15/0/0/35 | 22/0/0/40 | 23/0/0/39 |
| przyroda tp/fp/fn/tn | 6/0/0/8 | 3/0/0/9 | 27/0/0/34 | 26/0/0/35 |
| OUZ tp/fp/fn/tn | 10/0/1/16 | 10/0/1/17 | 10/0/1/16 | 10/0/1/17 |
| kompletność pól | 688/1152 = 0,597 | 703/1152 = 0,610 | 826/1152 = 0,717 | 835/1152 = 0,725 |
| przypadki z `unknown` | 63/64 | 62/64 | 56/64 | 56/64 |
| przypadki `manual_review` | 22/64 | 22/64 | 21/64 | 21/64 |
| analizy `complete` | 0/63 | 0/64 | 0/63 | 0/63 |

`complete` nie mogło być większe od zera w żadnym przebiegu: bez importu BDOT10k sekcje `buildings`, `land_cover` i
`transport` są brakujące we wszystkich udanych analizach. Liczba ta nic więc nie mówi o dostępności usług.

Mianownik klasy strefy 32 w pierwszych przejściach wynika z braku odpowiedzi dla jednej działki (12-23: `real-037`,
12-24: `real-055`), która wypada z metryki; liczona jako błąd dałaby 28/33.

## Sekcje ze statusem `unknown` i kody przyczyn

| Sekcja | 12-23, pierwsze | 12-23, po ponowieniu | 12-24, pierwsze | 12-24, po ponowieniu |
|---|---|---|---|---|
| powódź: `available` / `unknown` | 48 / 15 | 51 / 13 | **63 / 0** | **63 / 0** |
| powódź, kody | `INVALID_RESPONSE` 11, `SERVICE_HTTP_ERROR` 4 | `INVALID_RESPONSE` 12, `SERVICE_HTTP_ERROR` 1 | — | — |
| przyroda: `available` / `unknown` | 15 / 48 | 12 / 52 | **63 / 0** | **63 / 0** |
| przyroda, kody | `INVALID_RESPONSE` 48 | `INVALID_RESPONSE` 52 | — | — |
| teren: `available` / `unknown` | 46 / 17 | 48 / 16 | 49 / 14 | 50 / 13 |
| teren, kody | `SERVICE_REPORTED_ERROR` 14, `SERVICE_HTTP_ERROR` 2, `UNEXPECTED_ERROR` 1 | 13, 2, 1 | 11, 2, 1 | 10, 2, 1 |
| bez odpowiedzi (nie liczone wyżej) | `real-037` (500) | — | `real-055` (503) | `real-063` (503) |

Oba dzisiejsze 503 to `UPSTREAM_UNAVAILABLE` z `UldkServiceUnavailableError` po ok. 33 s (usługa ULDK nie dała
odpowiedzi). `real-063` w pierwszym przejściu miała 200 z dostępnymi sekcjami powodzi i przyrody; reguła „ostatniej
odpowiedzi” te wyniki zastępuje brakiem.

Brak `unknown` oznacza tylko, że usługa odpowiedziała; nie jest dowodem braku zagrożenia ani ograniczenia. Relacje po
pierwszym przejściu: powódź 23 przecięcia, 18 „blisko”, 22 brak w promieniu; przyroda 27 przecięć, 1 sam styk,
20 „blisko”, 15 brak w promieniu.

## Co da się przypisać poprawkom, a co nie

- **ISOK ponad limit (`0ae7593`), ustalone:** dla 13 działek (005, 006, 007, 008, 041, 042, 043, 053, 054, 055, 059, 060,
  061) log zawiera „Odpowiedź ISOK dla bbox nie mieści się w limicie”; wszystkie dostały wynik ze stron
  `fes:Intersects`. Poprzedni kod zwróciłby dla takiej odpowiedzi `INVALID_RESPONSE`. Najdłuższa sekcja ISOK trwała
  134 s (termin 180 s), mediana 4,8 s.
- **ISOK HTTP 500:** w pierwszym przejściu 21 odpowiedzi 500 dla 17 działek, w ponowieniu 1; żadna nie skończyła się
  brakiem sekcji. Poprzedni kod HTTP 500 nie ponawiał. Częstość błędów usługi w obu dniach nie jest porównywalna.
- **Powódź 030 i 046** (12-23 pierwsze przejście: `SERVICE_HTTP_ERROR`): przyczyna poprawy nieustalona.
- **GDOŚ (`4c258e9`), prawdopodobne, nie udowodnione:** `unknown` spadło z 48/63 i 52/64 do 0. W logu 27 ponowień po
  przejściowym raporcie wyjątku (25 w pierwszym przejściu, 2 w ponowieniu) i 4 odpowiedzi 500; poprzedni kod raportu nie
  ponawiał. Spośród 48 działek poprawionych w pierwszym przejściu ponowienie było dziś potrzebne przy 18; pozostałe mógł
  poprawić limit 2 równoległych warstw albo lepszy stan usługi i tego nie rozdzielono. Najdłuższa sekcja GDOŚ: 4,9 s
  (termin 45 s).
- **HTTP 500 dla `real-037` (`4c258e9`), ustalone:** ta sama działka zwraca 200, przyroda `boundary_only`.
- **Teren (NMT), MPZP, POG, geologia:** kodu tych sekcji nie zmieniano (commity między przebiegami dotyczą ISOK, GDOŚ i
  klasyfikacji styku), więc różnice to najpewniej zmienność usług; przyczyn nie badano. Dotyczy to m.in.: 16 działek,
  którym 12-23 brakowało w kompletności terenu tylko rzeźby z NMT WCS (`SERVICE_TIMEOUT`/`SERVICE_ERROR`), a dziś żadnej;
  MPZP `KIMPZP_UNRECOGNIZED_RESPONSE` przy 062–064 (dziś brak); `real-014` (12-23 akt bez strefy, dziś ta sama strefa
  `MU9.9` z kandydata dokumentowego, więc działek ze strefą MPZP jest 13 zamiast 12).

## Strefy planistyczne wobec wartości oczekiwanych

Te same cztery różnice co 12-23, w obu przejściach: `real-007` (MPZP: oczekiwano `KD/L+T`, `U.11`, `ZP.4`, jest `U.9`,
`ZP.4`) oraz `real-045`, `048`, `049` (brak pasków `SK` poniżej 1 m², przyczyna opisana w [README](../README.md)).
OUZ `real-048` bez zmian. Regresji klas stref nie stwierdzono.

## Defekty zauważone w tym przebiegu (kodu nie zmieniano)

1. **NMT dla działki o bardzo wielu wierzchołkach: `UNEXPECTED_ERROR`.** `fetch_terrain_extremes`
   (`backend/app/services/nmt.py`) wysyła cały wielokąt WKT w adresie żądania GET. Dla `real-041` (4436 punktów
   granicznych) httpx odrzuca adres, zanim cokolwiek wyśle: `InvalidURL: URL component 'query' too long` (odtworzone bez
   sieci na syntetycznym wielokącie o tej liczbie wierzchołków). `InvalidURL` nie dziedziczy po `httpx.HTTPError`, więc
   adapter go nie obsługuje; sekcja terenu jest `unknown` z kodem `UNEXPECTED_ERROR` i tak było też 12-23 w obu
   przejściach. Ponowienie nie pomaga.
2. **Ewaluator: fałszywy błąd pola ryzyka.** Dla `real-039` oczekiwana cecha przyrodnicza nie ma pola `class`, a
   `evaluate_reference_corpus.py` paruje cechy po `class`. Para trafia na bezimienny pomnik przyrody (0 m²) zamiast na
   rezerwat o polu 26,466 m², które zgadza się z oczekiwanym co do wartości. To jedyna różnica pola ryzyka powyżej
   0,01 m²; stąd MAE 0,401/0,384 m² i maksimum 26,466 m². 12-23 sekcja przyrody tej działki była `unknown`, więc się nie
   ujawniło.

## Czego nie sprawdzono

Wartości oczekiwanych rozszerzenia nie przejrzał człowiek. Jeden przebieg dziennie nie mierzy zmienności usług. Nie
badano przyczyn błędów NMT (`SERVICE_REPORTED_ERROR`, `SERVICE_HTTP_ERROR`), ULDK ani różnic MPZP. Poprawności nowych
przecięć ISOK i GDOŚ poza porównaniem z wartościami oczekiwanymi nie weryfikowano. Surowe odpowiedzi nie są
publikowane (źródła `derived_only`).

## Zmiany per działka

Bez zmian w obu porównaniach: `real-027`, `real-040`, `real-044`. „Inaczej” to zmiana zawartości bez oceny, czy na lepsze.
Czas to pojedyncza obserwacja czasu odpowiedzi `POST /analyze` (czasy 12-23 są w tamtych plikach `live-smoke*.md`).

| Przypadek | Pierwsze przejście: 12-23 → 12-24 | Ostatnia odpowiedź: 12-23 → 12-24 | Czas 12-24 [s]: I / ponowienie |
|---|---|---|---:|
| `real-001` | lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | jak w pierwszym przejściu | 36 / — |
| `real-002` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: geologia: missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 37 / — |
| `real-003` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | 35 / — |
| `real-004` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | 61 / — |
| `real-005` | lepiej: powódź: unknown (SERVICE_HTTP_ERROR) → available — nieustalona<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 80 / — |
| `real-006` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 140 / — |
| `real-007` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | jak w pierwszym przejściu | 147 / — |
| `real-008` | lepiej: powódź: unknown (SERVICE_HTTP_ERROR) → available — prawdopodobna: ponowienie HTTP 500 `0ae7593` (dziś było potrzebne)<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | 152 / — |
| `real-009` | lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | jak w pierwszym przejściu | 26 / — |
| `real-010` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne)<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | bez zmian | 70 / — |
| `real-011` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | jak w pierwszym przejściu | 10 / — |
| `real-012` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | jak w pierwszym przejściu | 11 / — |
| `real-013` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | jak w pierwszym przejściu | 67 / — |
| `real-014` | inaczej: MPZP: manual_review {MU9.9} → available {MU9.9} — nieustalona (kod tej sekcji bez zmian)<br>lepiej: kompletność MPZP: missing → checked — nieustalona (kod tej sekcji bez zmian) | jak w pierwszym przejściu | 163 / — |
| `real-015` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | jak w pierwszym przejściu | 130 / — |
| `real-016` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne)<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | bez zmian | 159 / — |
| `real-017` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 144 / — |
| `real-018` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 130 / — |
| `real-019` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | jak w pierwszym przejściu | 122 / — |
| `real-020` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 162 / — |
| `real-021` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne)<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | 116 / — |
| `real-022` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | bez zmian | 20 / — |
| `real-023` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 18 / — |
| `real-024` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | 47 / — |
| `real-025` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 13 / — |
| `real-026` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available — nieustalona (NMT; kod bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 17 / — |
| `real-028` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 10 / — |
| `real-029` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | jak w pierwszym przejściu | 21 / — |
| `real-030` | lepiej: powódź: unknown (SERVICE_HTTP_ERROR) → available — nieustalona<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 20 / — |
| `real-031` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 18 / — |
| `real-032` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 15 / — |
| `real-033` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 17 / — |
| `real-034` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | 20 / 17 |
| `real-035` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 11 / — |
| `real-036` | bez zmian | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 11 / 21 |
| `real-037` | lepiej: HTTP 500 → 200 — ustalona: poprawka styku `4c258e9` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | 12 / — |
| `real-038` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 9 / — |
| `real-039` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 14 / — |
| `real-041` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 84 / 84 |
| `real-042` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 75 / 75 |
| `real-043` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | 82 / — |
| `real-045` | bez zmian | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 12 / 24 |
| `real-046` | lepiej: powódź: unknown (SERVICE_HTTP_ERROR) → available — nieustalona<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne)<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | 11 / — |
| `real-047` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 5 / 5 |
| `real-048` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 20 / 10 |
| `real-049` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 25 / — |
| `real-050` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 22 / — |
| `real-051` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available — nieustalona (NMT; kod bez zmian) | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne)<br>lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available — nieustalona (NMT; kod bez zmian) | 20 / — |
| `real-052` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | jak w pierwszym przejściu | 16 / — |
| `real-053` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | 45 / — |
| `real-054` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 47 / 40 |
| `real-055` | gorzej: HTTP 200 → 503 — nieustalona (ULDK; kod bez zmian) | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne)<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | 33 / 33 |
| `real-056` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 9 / 9 |
| `real-057` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 9 / 20 |
| `real-058` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | jak w pierwszym przejściu | 9 / 20 |
| `real-059` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: powódź: unknown (SERVICE_HTTP_ERROR) → available — prawdopodobna: ponowienie HTTP 500 `0ae7593` (dziś było potrzebne)<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone | 40 / — |
| `real-060` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne)<br>lepiej: kompletność terenu (NMT WCS): missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593`<br>lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne) | 67 / — |
| `real-061` | lepiej: powódź: unknown (INVALID_RESPONSE) → available — ustalona: ścieżka stronicowana `0ae7593` | jak w pierwszym przejściu | 51 / 54 |
| `real-062` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (limit 2 warstw) lub usługa; nierozdzielone<br>lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available — nieustalona (NMT; kod bez zmian)<br>lepiej: kompletność MPZP: missing → checked — nieustalona (kod tej sekcji bez zmian) | jak w pierwszym przejściu | 13 / — |
| `real-063` | lepiej: kompletność MPZP: missing → checked — nieustalona (kod tej sekcji bez zmian) | gorzej: HTTP 200 → 503 — nieustalona (ULDK; kod bez zmian) | 9 / 33 |
| `real-064` | lepiej: przyroda: unknown (INVALID_RESPONSE) → available — prawdopodobna: `4c258e9` (dziś ponowienie było potrzebne)<br>lepiej: kompletność MPZP: missing → checked — nieustalona (kod tej sekcji bez zmian) | lepiej: kompletność MPZP: missing → checked — nieustalona (kod tej sekcji bez zmian) | 34 / 22 |
