# Korpus 2.0 na żywych usługach: 2026-12-22 wobec 2026-12-23

Ten sam manifest, te same wartości oczekiwane i progi. Wartości 34 działek rozszerzenia wyznaczył model, nie na ślepo,
bez przeglądu człowieka: **liczby nie dowodzą poprawności aplikacji**. Poprzedni przebieg: [`../live/`](../live/report.md).

## Jak wykonano przebieg 2026-12-23

- Commit `4b5f82ee9e77e83b31fc70c1a2d2bf2e72fba86e`; obrazy i skrypty z czystego klonu tego commita. Osobny projekt
  compose, bez `.env`, `RATE_LIMIT_ENABLED=false`. Przed pomiarem `pog-enqueue` i `pog-sync --once --no-schedule` dla
  tych samych dziesięciu gmin (026201, 246101, 306401, 206101, 326201, 161101, 221101, 143202, 026401, 141801),
  2026-12-23 19:51–19:58 UTC.
- **Jedna analiza naraz** (`--concurrency 1`; poprzednio 3). Równoległe zapytania wewnątrz jednej analizy wykonuje
  sama aplikacja i nie były ograniczane.
- Pierwsze przejście: 64 działki, 20:00:44–20:31:47 UTC.
- Jedno przejście ponowne z `force_refresh=true`: 20:32:21–20:55:14 UTC, 58 działek. Kryterium (przyjęte po pierwszym
  przejściu): odpowiedź inna niż 200 albo sekcja powodzi, przyrody lub terenu o statusie innym niż `available`.
  Nie ponawiano działek 001, 009, 014, 027, 040, 044.
- `live_smoke_corpus.py` i `evaluate_reference_corpus.py --mode live` czytały **te same odpowiedzi**: między skryptami a
  backendem stał lokalny pośrednik, który zapisywał pierwszą odpowiedź dla działki i ją powtarzał. Powód: częściowy
  wynik żyje w pamięci podręcznej 15 minut, a przejście trwało ponad 30. Czasy w `report.md` to czasy pośrednika,
  nie aplikacji; czasy analiz są w `live-smoke*.md`.
- „Po ponowieniu” to **ostatnia** odpowiedź każdej działki, nie najlepsza z dwóch. Ponowienie potrafiło pogorszyć
  sekcję, która za pierwszym razem się udała.

## Metryki

| Metryka (liczniki/mianowniki) | 2026-12-22 (równoległość 3) | 12-23, pierwsze przejście | 12-23, po ponowieniu |
|---|---:|---:|---:|
| odpowiedzi HTTP 5xx | 0/64 | **1/64** | 0/58 ponowionych |
| identyfikacja działki | 64/64 | 63/64 (błąd 500) | 64/64 |
| klasa strefy (próg 0,95: **niespełniony** we wszystkich) | 28/33 = 0,848 | 28/32 = 0,875 | 29/33 = 0,879 |
| klasa strefy, korpus 1.0 | 0,900 | 0,900 | 0,900 |
| klasa strefy, rozszerzenie | 0,826 | 0,864 | 0,870 |
| MAE udziałów [p.p.] | 0,0023 | 0,0023 | 0,0023 |
| największy błąd udziału [p.p.] | 0,037 | 0,037 | 0,037 |
| MAE pola ryzyka [m²] (liczba porównań) | 0 (36) | 0 (34) | 0 (36) |
| powódź tp/fp/fn/tn | 15/0/0/35 | 14/0/0/34 | 15/0/0/35 |
| przyroda tp/fp/fn/tn | 9/0/0/13 | 6/0/0/8 | 3/0/0/9 |
| OUZ tp/fp/fn/tn | 10/0/1/16 | 10/0/1/16 | 10/0/1/17 |
| kompletność pól | 729/1152 = 0,633 | 688/1152 = 0,597 | 703/1152 = 0,610 |
| przypadki z `unknown` | 61/64 | 63/64 | 62/64 |
| przypadki `manual_review` | 23/64 | 22/64 | 22/64 |
| analizy `complete` | 0/64 | 0/63 | 0/64 |

Mianownik klasy strefy 32 w pierwszym przejściu wynika z błędu 500 przy `real-037`, a nie z poprawy: przypadek bez
odpowiedzi wypada z metryki. Liczony jako błąd dałby 28/33.

## Sekcje ze statusem `unknown`

| Sekcja | 2026-12-22 | pierwsze przejście | po ponowieniu | `unknown` w obu przejściach 12-23 |
|---|---:|---:|---:|---:|
| przyroda | 40/64 | 48/63 (+1 błąd 500) | 52/64 | 44/64 |
| powódź | 13/64 | 15/63 (+1) | 13/64 | 13/64 |
| teren | 14/64 | 17/63 (+1) | 16/64 | 16/64 |
| MPZP (bez `manual_review`) | 41/64 | 39/63 (+1) | 40/64 | — |
| POG | 23/64 | 23/63 (+1) | 23/64 | — |

Mniejsza równoległość korpusu **nie zmniejszyła** liczby sekcji `unknown`. Jeden przebieg na dzień nie rozdziela stanu
usług w danym dniu od innych przyczyn. `unknown` nie oznacza braku zagrożenia ani ograniczenia.

Ponowienie nie jest monotoniczne. Przyroda: 5 działek zyskała wynik (010, 016, 022, 024, 064), 8 go straciło (008, 036,
043, 045, 051, 053, 055, 063).

## Strefy planistyczne: różnice per przypadek

| Przypadek | Oczekiwane | 12-22 | 12-23 | Uwagi |
|---|---|---|---|---|
| `real-007` (MPZP) | KD/L+T, U.11, ZP.4 | U.9, ZP.4 | U.9, ZP.4 (oba przejścia) | tylko obserwacja; badane osobno |
| `real-045` (POG) | SK, SN, SO | SN, SO | SN, SO | pasek SK poniżej 1 m²: przesunięcie ok. 4 mm po przeliczeniu układu, opisane w [README](../README.md) |
| `real-048` (POG) | SK, SN, SO | SN, SO | SN, SO | jak wyżej; OUZ 1,12 m² wobec 0,00001 m² (jedyny `fn` OUZ, bez zmian) |
| `real-049` (POG) | SK, SO | SO | SO | jak wyżej |
| `real-051` (POG) | SO 100% | 0 stref, OUZ `unknown` | SO 100%, OUZ poza | **naprawione** (`94e883a`) |
| `real-037` (POG) | SK | SK | pierwsze: HTTP 500; po ponowieniu: SK | błąd opisany niżej |
| `real-021` (MPZP, `manual_review`, poza metryką) | — | `unknown` | 1.13MN-MW-U | zmiana zaobserwowana, przyczyny nie ustalono |

Pozostałe porównywane przypadki mają te same zbiory symboli co oczekiwane.

## Zauważone defekty (kodu nie zmieniano)

1. **HTTP 500 dla całej analizy przy styku z formą ochrony przyrody.** Działka `306401_1.0061.AR_26.2/1` dotyka użytku
   ekologicznego „Dębina I”: odległość `4,8e-11` m, pole przecięcia 0, więc cecha ma status `near`.
   `nature_risk_result` (`backend/app/services/risks.py:117`) zaokrągla odległość do `0.0`, a `RiskResult`
   (`backend/app/schemas/analyze.py:2275`) wymaga dla `near` wartości dodatniej. `flood_risk_result` ma to samo
   zaokrąglenie (linia 67; tej ścieżki nie odtworzono). Błąd występuje, gdy GDOŚ odpowie; 2026-12-22 i w przejściu
   ponownym sekcja przyrody tej działki była `unknown`, więc się nie ujawnił.
2. **GDOŚ zwraca `ows:ExceptionReport` z HTTP 200** (`java.util.ConcurrentModificationException`). Po pomiarze
   odtworzono to przy 14 równoległych zapytaniach jednej działki (1 błędna odpowiedź w trzech rundach po 14) i raz w
   pojedynczym wywołaniu klienta aplikacji (warstwa `ElektrownieWiatrowe`); 15 zapytań kolejnych co 2 s się udało.
   Klient nie ponawia takiej odpowiedzi, a błąd jednej warstwy unieważnia całą sekcję. To prawdopodobna, ale
   **niezmierzona** przyczyna większości z 48–52 `unknown`: ta próba sama nie tłumaczy tak wysokiego odsetka.

Przyczyn błędów ISOK (`INVALID_RESPONSE`, `SERVICE_HTTP_ERROR`) i NMT (`SERVICE_REPORTED_ERROR`) nie badano.

## Czego nie sprawdzono

Wartości oczekiwanych rozszerzenia nie przejrzał człowiek. Jeden przebieg dziennie nie mierzy zmienności usług.
Surowe odpowiedzi nie są publikowane (źródła `derived_only`).
