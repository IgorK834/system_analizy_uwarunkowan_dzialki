# Korpus 2.0 na żywych usługach: 2026-12-24 (`0ae7593`) wobec powtórzenia 2026-12-24 (`5971100`)

Ten sam manifest, te same wartości oczekiwane i progi. Wartości 34 działek rozszerzenia wyznaczył model, nie na ślepo,
bez przeglądu człowieka: **liczby nie dowodzą poprawności aplikacji**. Poprzedni przebieg:
[`../live-2026-12-24/comparison.md`](../live-2026-12-24/comparison.md). Oba przebiegi wykonano tego samego dnia
(poprzedni 02:01–03:08 UTC, ten 06:55–07:49 UTC); katalog ma przyrostek `-b`.

**To są dwa pojedyncze przebiegi. Różnica między nimi nie dowodzi związku przyczynowego.** Nakładają się na siebie trzy
rzeczy: zmiany w kodzie (`09d0dc8`, `5971100`), **zaimportowane dane BDOT10k (poprzednio ich nie było)** i zmienność
usług zewnętrznych.

## Jak wykonano przebieg

- Commit `5971100239dc0d7572f18a2f8e651d6f36183990`; obrazy i skrypty z czystego klonu. Osobny projekt compose, nowe
  wolumeny, bez `.env`, `RATE_LIMIT_ENABLED=false`, ustawienia domyślne (parser MPZP `legacy`, bez modelu językowego).
- `pog-enqueue` i `pog-sync --once --no-schedule` dla tych samych dziesięciu gmin co poprzednio, 06:29–06:35 UTC.
- **BDOT10k (nowe względem poprzedniego przebiegu):** `python -m app.modules.imports bdot10k --powiat <TERYT>`,
  kolejno dla 17 powiatów działek korpusu (0221, 0262, 0264, 0614, 1261, 1418, 1432, 1465, 1611, 1801, 2005, 2061,
  2211, 2461, 2816, 3064, 3262), z oficjalnego adresu z katalogu źródeł. 660,6 MB paczek, 06:35–06:55 UTC (20 min),
  wszystkie `succeeded` bez ostrzeżeń; baza po imporcie 1,2 GB (wolumen 2,0 GB), oryginały paczek 0,85 GB. Daty stanu
  danych (`data_as_of`) od 2023-12-31 do 2026-12-09. Powiatów sąsiednich nie importowano.
- **Jedna analiza naraz** (`--concurrency 1`), limit czasu klienta **600 s** (poprzednio 450 s), bo sekcja ISOK może
  trwać 180 s, a teren z części 90 s.
- Pierwsze przejście: 64 działki, 06:55:48–07:47:00 UTC. Jedno ponowienie z `force_refresh=true` tym samym kryterium
  (odpowiedź inna niż 200 albo powódź, przyroda lub teren inne niż `available`): tylko `real-041` i `real-047`
  (07:47:14–07:48:40 UTC). HTTP 429 nie wystąpiło.
- **Przerwa w trakcie:** komputer z zamkniętą pokrywą uśpił się 07:08:46–07:24:35 UTC, w pierwszym przejściu. Przerwa
  przypadła na analizę `real-012` (czas monotoniczny 19,5 s, HTTP 200, powódź, przyroda i teren `available`, ten sam
  stan sekcji co poprzednio poza pokryciem terenu z BDOT10k). Nie powtarzano jej poza regułą.
- Czasy to obserwacja z jednej maszyny, **nie pomiar wydajności**.

## Metryki

Kolumny 12-24 to zapisane odpowiedzi tamtego przebiegu **przeliczone obecnym ewaluatorem** (`5971100`), bez nowych
zapytań. Jedyna różnica względem opublikowanych tam liczb to MAE pola i udziału ryzyka (parowanie po klasie albo nazwie
i rodzaju, [README](../README.md)). Kolumny 12-24 b liczy ten sam ewaluator.

| Metryka (liczniki/mianowniki) | 12-24, pierwsze przejście | 12-24, po ponowieniu | 12-24 b, pierwsze przejście | 12-24 b, po ponowieniu |
|---|---:|---:|---:|---:|
| odpowiedzi HTTP (64 działki, ostatnie) | 63 × 200, 1 × 503 | 63 × 200, 1 × 503 | 64 × 200 | 64 × 200 |
| odpowiedzi w samym ponowieniu | — | 14 × 200, 1 × 503 | — | 2 × 200 |
| identyfikacja działki | 63/64 | 63/64 | 64/64 | 64/64 |
| klasa strefy (próg 0,95: **niespełniony** we wszystkich) | 28/32 = 0,875 | 29/33 = 0,879 | 29/33 = 0,879 | 29/33 = 0,879 |
| klasa strefy, korpus 1.0 / rozszerzenie | 9/10, 19/22 | 9/10, 20/23 | 9/10, 20/23 | 9/10, 20/23 |
| MAE udziałów stref [p.p.] / największy błąd | 0,0023 / 0,037 | 0,0023 / 0,037 | 0,0023 / 0,037 | 0,0023 / 0,037 |
| MAE pola ryzyka [m²] (liczba par), maksimum | 0,00001 (101), 0,001 | 0,00001 (101), 0,001 | 0 (104), 0 | 0 (104), 0 |
| powódź tp/fp/fn/tn | 22/0/0/40 | 23/0/0/39 | 23/0/0/40 | 23/0/0/40 |
| przyroda tp/fp/fn/tn | 27/0/0/34 | 26/0/0/35 | 27/0/0/35 | 27/0/0/35 |
| OUZ tp/fp/fn/tn | 10/0/1/16 | 10/0/1/17 | 10/0/1/17 | 10/0/1/17 |
| kompletność pól | 826/1152 = 0,717 | 835/1152 = 0,725 | 862/1152 = 0,748 | 862/1152 = 0,748 |
| przypadki z `unknown` | 56/64 | 56/64 | 56/64 | 56/64 |
| przypadki `manual_review` | 21/64 | 21/64 | 17/64 | 17/64 |
| analizy `complete` | 0/63 | 0/63 | **8/64** | **8/64** |
| działki ze strefą MPZP | 13 | 13 | **8** | **8** |
| działki ze strefami POG | 36 | 37 | 37 | 37 |
| czas analizy p50 / p95 / maks. [s] | 24 / 151 / 163 | — | 20 / 90 / 152 | — |

Próg `zone_share_mae` i progi pozostałych metryk bez nowych naruszeń; niespełniony pozostaje `zone_class_accuracy`.

## Powódź, przyroda, teren

| Sekcja | 12-24, pierwsze | 12-24, po ponowieniu | 12-24 b, pierwsze | 12-24 b, po ponowieniu |
|---|---|---|---|---|
| powódź: `available` / `unknown` | 63 / 0 | 63 / 0 | 64 / 0 | 64 / 0 |
| przyroda: `available` / `unknown` | 63 / 0 | 63 / 0 | 64 / 0 | 64 / 0 |
| teren: `available` / `unknown` | 49 / 14 | 50 / 13 | 62 / 2 | 62 / 2 |
| teren, kody | `SERVICE_REPORTED_ERROR` 11, `SERVICE_HTTP_ERROR` 2, `UNEXPECTED_ERROR` 1 | 10, 2, 1 | `PARCEL_AREA_EXCEEDS_SERVICE_LIMIT` 2 | `PARCEL_AREA_EXCEEDS_SERVICE_LIMIT` 2 |

- Status, kod i relacja powodzi i przyrody są identyczne dla każdej działki, która miała odpowiedź w obu przebiegach.
  `INCOMPLETE_RESPONSE` z GDOŚ (`09d0dc8`) ani przekroczenia limitów rozmiaru nie wystąpiły.
- W logu: stronicowana ścieżka ISOK przy 14 analizach, 7 odpowiedzi HTTP 500 ISOK (6 analiz), 6 odpowiedzi HTTP 500
  GDOŚ i 29 ponowień po przejściowym raporcie wyjątku GDOŚ (24 analizy). Żadna nie skończyła się brakiem sekcji.
- Dwa `unknown` terenu (`real-041`, `real-047`): działki ponad 5500 ha przekraczają limit 100 części; zapytań do usługi
  nie wysłano. To przyczyna trwała, ponowienie jej nie zmienia.

### Teren: działki, które wcześniej nie miały wysokości

13 działek nie miało terenu we wszystkich czterech wcześniejszych przejściach (2026-12-23 i 2026-12-24). 11 z nich ma
teraz `available`, 2 mają trwały kod limitu. (*) `real-063` zawodziła tak samo w trzech przejściach, a w czwartym nie
miała odpowiedzi (503); teraz też ma teren. „Części” to liczba części obrysu z adresu źródła (0: zapytań nie było).

| Przypadek | Powierzchnia [ha] | 12-24 (kod) | 12-24 b | Przyczyna 12-24 b | Części | Rzeźba / `complete` | Czas analizy [s] |
|---|---:|---|---|---|---:|---|---:|
| `real-034` | 167,2 | SERVICE_REPORTED_ERROR | available | — | 18 | RASTER_TOO_LARGE | 27 |
| `real-036` | 151,1 | SERVICE_REPORTED_ERROR | available | — | 18 | RASTER_TOO_LARGE | 20 |
| `real-041` | 5554,0 | UNEXPECTED_ERROR | unavailable | PARCEL_AREA_EXCEEDS_SERVICE_LIMIT | 0 | RASTER_TOO_LARGE | 77 |
| `real-042` | 99,2 | SERVICE_HTTP_ERROR | available | — | 11 | RASTER_TOO_LARGE | 69 |
| `real-045` | 53,8 | SERVICE_REPORTED_ERROR | available | — | 6 | RASTER_TOO_LARGE | 16 |
| `real-047` | 7218,7 | SERVICE_HTTP_ERROR | unavailable | PARCEL_AREA_EXCEEDS_SERVICE_LIMIT | 0 | RASTER_TOO_LARGE | 5 |
| `real-048` | 414,8 | SERVICE_REPORTED_ERROR | available | — | 44 | RASTER_TOO_LARGE | 41 |
| `real-054` | 237,2 | SERVICE_REPORTED_ERROR | available | — | 26 | RASTER_TOO_LARGE | 62 |
| `real-056` | 486,4 | SERVICE_REPORTED_ERROR | available | — | 50 | RASTER_TOO_LARGE | 43 |
| `real-057` | 27,7 | SERVICE_REPORTED_ERROR | available | — | 3 | NO_DATA_IN_PARCEL | 12 |
| `real-058` | 29,0 | SERVICE_REPORTED_ERROR | available | — | 3 | NO_DATA_IN_PARCEL | 12 |
| `real-061` | 29,5 | SERVICE_REPORTED_ERROR | available | — | 3 | RASTER_TOO_LARGE | 61 |
| `real-063` (*) | 47,7 | SERVICE_REPORTED_ERROR | available | — | 5 | RASTER_TOO_LARGE | 40 |
| `real-064` | 18,3 | SERVICE_REPORTED_ERROR | available | — | 2 | RASTER_TOO_LARGE | 14 |

Skrajne wysokości z części pochodzą z siatki próbek usługi, nie z ciągłej powierzchni. **Żadna z tych 14 działek nie ma
przez to kompletnej sekcji terenu:** rzeźby (spadków) z rastra WCS nadal nie ma (`RASTER_TOO_LARGE` albo
`NO_DATA_IN_PARCEL`), więc kompletność oznacza sekcję jako brakującą (`TERRAIN_RELIEF_NOT_AVAILABLE`, a przy dwóch
trwałych `PARCEL_AREA_EXCEEDS_SERVICE_LIMIT`).

## Wpływ BDOT10k (dane, nie poprawki kodu)

Poprzedni przebieg nie miał BDOT10k. **Zmian w poniższych sekcjach nie wolno przypisywać commitom `09d0dc8` i
`5971100`:**

| Sekcja odpowiedzi | 12-24 (63 analizy) | 12-24 b (64 analizy) |
|---|---|---|
| droga (`road_context`) | `no_coverage` 63 | `available` 63, `unavailable` 1 |
| zabudowa sąsiednia | `no_coverage` 63 | `available` 63, `no_match` 1 |
| pokrycie terenu | `no_coverage` 63 | `available` 57, `no_coverage` 7 |
| linie energetyczne | `no_coverage` 63 | `available` 22, `no_match` 42 |
| dostępność (przystanki, ścieżki) | `no_coverage` 63 | `available` 47, `no_coverage` 17 |
| strefy ochronne (cmentarze w kompletności) | poza zakresem 63 | sprawdzone 64 |
| nagłówek, liczba sekcji w zakresie i `complete` | — | zależą od powyższych |

Te sekcje nie były porównywane z wartościami oczekiwanymi: **ich poprawności nie sprawdzono**.

## Kompletność (`complete`)

8 z 64 (`real-013`, `015`, `016`, `030`, `050`, `051`, `052`, `053`); poprzednio 0, co bez BDOT10k było nieuniknione.
`complete` oznacza tylko, że wszystkie sekcje w zakresie mają stan „sprawdzono”, nie że wynik jest poprawny: te osiem
analiz nadal wymaga ręcznej weryfikacji części sekcji, w czterech MPZP opiera się na kandydacie dokumentowym, w czterech
na „nie wskazano aktu”.

Częstość blokad w 56 pozostałych analizach (jedna analiza może mieć kilka):

| Blokująca sekcja | Analizy | Najczęstsze kody |
|---|---:|---|
| MPZP | 46 | `SOURCE_REVIEW_REQUIRED` 26, `MPZP_ACT_WITHOUT_ZONE` 25, `MPZP_RU_NO_ACT_AT_PARCEL` 21, `MPZP_DISCOVERY_UNKNOWN` 19, `KIMPZP_UNRECOGNIZED_RESPONSE` 15, `KIMPZP_SERVICE_ERROR` 13 |
| relacja MPZP–POG | 44 | pochodna: `POG_STATUS_UNKNOWN` 23, `MPZP_ZONES_MISSING` 21 |
| POG — strefy | 30 | `POG_REVIEW_REQUIRED` 30 (`POG_COVERAGE_UNKNOWN` 23, `POG_COVERAGE_PARTIAL` 7) |
| POG — OUZ, OZS, OSDIS | 30 | jak wyżej |
| teren | 14 | `TERRAIN_RELIEF_NOT_AVAILABLE` 12, `RASTER_TOO_LARGE` 10, `PARCEL_AREA_EXCEEDS_SERVICE_LIMIT` 2, `NO_DATA_IN_PARCEL` 2 |
| pokrycie terenu | 10 | `SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE` 10 (otoczenie wychodzi poza zaimportowane powiaty) |
| zabudowa sąsiednia | 7 | `BDOT_AREA_PARTIALLY_COVERED` 7 |
| osuwiska | 7 | `LANDSLIDES_COVERAGE_PARTIAL` 7 |
| droga | 5 | `BDOT_AREA_PARTIALLY_COVERED` 4, `QUERY_TIMEOUT` 1 |
| geologia | 2 | `GEOLOGY_PARTIAL` 2 |

## Strefy planistyczne wobec wartości oczekiwanych

Te same cztery różnice co poprzednio: `real-007` (MPZP: oczekiwano `KD/L+T`, `U.11`, `ZP.4`, jest `U.9`, `ZP.4`) oraz
`real-045`, `048`, `049` (brak pasków `SK` poniżej 1 m², [README](../README.md)). OUZ `real-048` bez zmian. Metryka
klasy strefy nie obejmuje działek rozszerzenia z wartością `unknown`, więc utrata symboli MPZP opisana niżej jej nie zmienia.

## Zmiany na gorsze: MPZP

- **Dziewięć działek powiatów 2816 i 0221 (`real-017`–`025`) nie ma teraz żadnego symbolu strefy MPZP (także jako
  kandydata z rozpoznania), a poprzednio miało.** Liczba działek z niepustym `mpzp_zones` spadła z 13 do 8: to
  `real-021`–`024` oraz `real-014` (utraciła kandydata dokumentowego, przyczyna nieustalona). Po przebiegu powtórzono
  zapytania z logu dla `real-017`, `021`, `022`, `025`: warstwa planów usługi powiatowej odpowiada przez KIMPZP
  `<ServerException>Layer(s) not valid</ServerException>`. Dla pozostałych pięciu przyjęto tę samą przyczynę z kodu
  `KIMPZP_UNRECOGNIZED_RESPONSE`, bez powtarzania zapytań. Kod MPZP nie zmieniał się między commitami.
- **`real-017`–`020`, `025` i `062`–`064` mają MPZP `unknown`** (przy `021`–`024` `unknown` dotyczy kanału KIMPZP, a akt
  nadal jest wskazany). `real-062`–`064` (1801) poprzednio miały „nie wskazano aktu”. Powtórzone zapytania dla `real-062`
  i `064` zwracają
  pustą stronę „GeoServer GetFeatureInfo output” bez obiektów.
- Skutek jest ostrożny (`unknown`, nie fałszywy brak planu). Czy zmiana po stronie usług jest trwała, nie wiadomo.
- Diagnoza wymagała około 80 dodatkowych, kolejnych zapytań `GetFeatureInfo` do KIMPZP po pomiarze; nie zmieniły one
  zapisanych wyników.

## Defekty i uwagi (kodu nie zmieniano)

1. Odpowiedź `<ServerException>…</ServerException>` z HTTP 200 dostaje `KIMPZP_UNRECOGNIZED_RESPONSE`, a nie
   `KIMPZP_SERVICE_ERROR`: lista znaczników błędu w `kimpzp_feature_info.py` jej nie obejmuje.
2. Pusta strona GeoServera (sam tytuł, bez obiektów) nie jest rozpoznawana: gałąź „pusty dokument HTML” wymaga braku
   jakiegokolwiek tekstu, a tytuł jest tekstem. Czy taka odpowiedź ma oznaczać brak wyniku, wymaga decyzji.
3. Dla `real-041` (ok. 5554 ha) zapytanie o najbliższe drogi przekracza limit 3000 ms (`bdot_query_timeout
   operation=roads_nearest`), w obu przejściach; droga jest niedostępna z `QUERY_TIMEOUT`.
4. Naprawa terenu daje Hmin/Hmax, ale nie zmienia kompletności dużych działek (patrz wyżej).

## Czego nie sprawdzono

Wartości oczekiwanych rozszerzenia nie przejrzał człowiek. Poprawności danych BDOT10k w odpowiedziach nie porównywano z
niezależnym źródłem. Skrajnych wysokości z części obrysu nie porównano w tym przebiegu z rastrem. Przyczyn zmian po
stronie KIMPZP i różnicy `real-014` nie ustalono. Surowe odpowiedzi nie są publikowane (źródła `derived_only`).

## Zmiany per działka

Tabela pomija sekcje zależne od BDOT10k (droga, zabudowa, pokrycie terenu, cmentarze), opisane wyżej. Bez innych zmian
(30): `real-001`, `real-002`, `real-003`, `real-004`, `real-005`, `real-006`, `real-007`, `real-008`, `real-009`, `real-010`, `real-011`, `real-012`, `real-026`, `real-027`, `real-028`, `real-029`, `real-031`, `real-032`, `real-033`, `real-035`, `real-037`, `real-038`, `real-039`, `real-040`, `real-043`, `real-044`, `real-046`, `real-049`, `real-059`, `real-060`.

| Przypadek | Pierwsze przejście: 12-24 (`0ae7593`) → 12-24 b (`5971100`) | Ostatnia odpowiedź: 12-24 → 12-24 b | Czas 12-24 b [s]: I / ponowienie |
|---|---|---|---:|
| `real-013` | lepiej: status: partial → complete — dane BDOT10k (bez nich niemożliwe) | jak w pierwszym przejściu | 25 / — |
| `real-014` | gorzej: kompletność MPZP: checked → missing — nieustalona (kod tej sekcji bez zmian) | jak w pierwszym przejściu | 21 / — |
| `real-015` | lepiej: status: partial → complete — dane BDOT10k (bez nich niemożliwe) | jak w pierwszym przejściu | 20 / — |
| `real-016` | lepiej: status: partial → complete — dane BDOT10k (bez nich niemożliwe) | jak w pierwszym przejściu | 18 / — |
| `real-017` | gorzej: MPZP: {2KDZ, 7MW} → brak stref — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana) | jak w pierwszym przejściu | 14 / — |
| `real-018` | gorzej: MPZP: {3MNu} → brak stref — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana) | jak w pierwszym przejściu | 12 / — |
| `real-019` | gorzej: MPZP: {5MWU} → brak stref — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana) | jak w pierwszym przejściu | 14 / — |
| `real-020` | gorzej: MPZP: {B-18UT} → brak stref — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana) | jak w pierwszym przejściu | 16 / — |
| `real-021` | gorzej: MPZP: {1.13MN-MW-U} → brak stref — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana) | jak w pierwszym przejściu | 22 / — |
| `real-022` | gorzej: MPZP: {2KDZ} → brak stref — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana)<br>gorzej: kompletność MPZP: checked → missing — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana) | jak w pierwszym przejściu | 12 / — |
| `real-023` | gorzej: MPZP: {1.13MN} → brak stref — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana) | jak w pierwszym przejściu | 12 / — |
| `real-024` | gorzej: MPZP: {1.13RN, 1.7MN-U-RZM} → brak stref — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana)<br>gorzej: kompletność MPZP: checked → missing — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana) | jak w pierwszym przejściu | 12 / — |
| `real-025` | gorzej: MPZP: {15.U, 16.U/US} → brak stref — ustalona dla dzisiejszej odpowiedzi: warstwa planów zwraca `Layer(s) not valid` (kod MPZP bez zmian; przyczyna po stronie usługi nieznana) | jak w pierwszym przejściu | 15 / — |
| `real-030` | lepiej: status: partial → complete — dane BDOT10k (bez nich niemożliwe) | jak w pierwszym przejściu | 24 / — |
| `real-034` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 18; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 27 / — |
| `real-036` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 18; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 20 / — |
| `real-041` | inaczej: teren: UNEXPECTED_ERROR → PARCEL_AREA_EXCEEDS_SERVICE_LIMIT — ustalona: `5971100` (stały limit, bez zapytań) | jak w pierwszym przejściu | 77 / 76 |
| `real-042` | lepiej: teren: unknown (SERVICE_HTTP_ERROR) → available (części: 11; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 69 / — |
| `real-045` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 6; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 16 / — |
| `real-047` | inaczej: teren: SERVICE_HTTP_ERROR → PARCEL_AREA_EXCEEDS_SERVICE_LIMIT — ustalona: `5971100` (stały limit, bez zapytań) | jak w pierwszym przejściu | 5 / 10 |
| `real-048` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 44; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 41 / — |
| `real-050` | lepiej: status: partial → complete — dane BDOT10k (bez nich niemożliwe) | jak w pierwszym przejściu | 35 / — |
| `real-051` | lepiej: status: partial → complete — dane BDOT10k (bez nich niemożliwe) | jak w pierwszym przejściu | 18 / — |
| `real-052` | lepiej: status: partial → complete — dane BDOT10k (bez nich niemożliwe) | jak w pierwszym przejściu | 18 / — |
| `real-053` | lepiej: status: partial → complete — dane BDOT10k (bez nich niemożliwe) | jak w pierwszym przejściu | 31 / — |
| `real-054` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 26; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 62 / — |
| `real-055` | lepiej: HTTP 503 → 200 — nieustalona (ULDK; kod bez zmian) | bez zmian | 47 / — |
| `real-056` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 50; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 43 / — |
| `real-057` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 3; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 12 / — |
| `real-058` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 3; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 12 / — |
| `real-061` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 3; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100` | jak w pierwszym przejściu | 61 / — |
| `real-062` | gorzej: kompletność MPZP: checked → missing — ustalona dla dzisiejszej odpowiedzi: pusta strona GeoServera, której parser nie rozpoznaje (przyczyna zmiany po stronie usługi nieznana) | jak w pierwszym przejściu | 18 / — |
| `real-063` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 5; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100`<br>gorzej: kompletność MPZP: checked → missing — ustalona dla dzisiejszej odpowiedzi: pusta strona GeoServera, której parser nie rozpoznaje (przyczyna zmiany po stronie usługi nieznana) | lepiej: HTTP 503 → 200 — nieustalona (ULDK; kod bez zmian) | 40 / — |
| `real-064` | lepiej: teren: unknown (SERVICE_REPORTED_ERROR) → available (części: 2; rzeźba nadal niedostępna, sekcja nie liczy się do `complete`) — ustalona: podział obrysu `5971100`<br>gorzej: kompletność MPZP: checked → missing — ustalona dla dzisiejszej odpowiedzi: pusta strona GeoServera, której parser nie rozpoznaje (przyczyna zmiany po stronie usługi nieznana) | jak w pierwszym przejściu | 14 / — |
