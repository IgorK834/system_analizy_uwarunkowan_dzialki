# Rzeczywisty korpus referencyjny działek (BK-002)

> Poniższy opis dotyczy korpusu 1.0 (30 działek). Rozszerzenie 2.0 (64 działki) opisuje
> [osobny rozdział](#korpus-20-au-608-rozszerzenie-do-64-działek).

## Wynik

Korpus znajduje się w
`backend/tests/fixtures/reference_corpus/manifest.json`. Zawiera 30 unikalnych
działek z 7 jednostek TERYT gmin, 5 województw oraz środowisk miejskich i
wiejskich. Zakres wielkości wynosi od około 192 m² do 266 tys. m². Zachowano
działki zwarte i działki o złożonym obrysie.

| Wymiar | Pokrycie |
|---|---:|
| działki | 30 |
| jednostki TERYT gmin | 7 |
| województwa | 5 |
| miejskie / wiejskie | 25 / 5 |
| POG: jedna / wiele stref | 5 / 2 |
| OUZ: wewnątrz / poza / granica / częściowo | 2 / 2 / 1 / 2 |
| MPZP: wektor / dokument / raster-manual | 3 / 1 / 8 |
| powódź: brak / przecięcie / granica | 21 / 8 / 1 |
| ochrona przyrody: brak / przecięcie | 26 / 2 |
| teren: płaski / wyraźna deniwelacja | 16 / 2 |

Pozostałe przypadki zachowują status `unknown` albo `manual_review`. Nie są
zamieniane na brak ograniczenia.

## Protokół wyboru bez dopasowania do algorytmu

Rdzeń 24 działek wybrano przed odczytem wyników domenowych: po cztery pierwsze
unikalne wyniki ULDK z ustalonej siatki punktów w Warszawie, Krakowie,
Bielsku-Białej, Legnicy, Piszu i Czarnym Borze. Wyniki NMT, ISOK, GDOŚ, MPZP,
POG i OUZ nie wpływały na wejście do rdzenia.

Sześć dalszych działek dobrano warstwowo do brakujących klas macierzy badawczej:
dwie rzeczywiście wielostrefowe POG, granica OUZ, przecięcie formy ochrony,
duża działka oraz granica jednej cechy powodziowej. To rozszerzenie opisuje
zakres badania, a nie zachowanie analizatora aplikacji. Oczekiwane wartości
powstały z urzędowych geometrii i niezależnych przecięć w `EPSG:2180`.

Dwie działki wielostrefowe mają ręcznie sprawdzone udziały:

- `246101_1.0004.737/26`: `SO` 19,65934% i `SJ` 80,34066%;
- `246101_1.0004.741/132`: `SO` 50,070792% i `SJ` 49,929208%.

## Źródła i redystrybucja

- Geometrie działek: [ULDK GUGiK](https://uldk.gugik.gov.pl/) oraz oficjalny
  opis [EGiB i ULDK](https://www.geoportal.gov.pl/pl/dane/ewidencja-gruntow-i-budynkow-egib/).
- Podstawa ponownego wykorzystania danych GUGiK:
  [informacja sektora publicznego](https://www.gov.pl/web/gugik/ponowne-wykorzystanie-informacji-sektora-publicznego).
- POG i OUZ: publiczny WFS
  [Rejestru Urbanistycznego](https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-pog/wfs).
- Powódź: WFS MZP/MRP ISOK; warunki udostępniania publikuje
  [PGW Wody Polskie](https://www.gov.pl/web/wody-polskie/udostepnianie-danych-z-systemu-informacyjnego-gospodarowania-wodami).
- Ochrona przyrody: publiczny WFS GDOŚ. Jego GetCapabilities deklaruje brak
  opłat i ograniczeń dostępu.
- Rzeźba terenu: publiczna usługa NMT GUGiK.
- MPZP discovery: KIMPZP GUGiK. WMS służy wyłącznie do wykrycia planu i trybu
  danych, bez obliczeń powierzchniowych.

Wektor MPZP Krakowa posłużył do własnego pomiaru symboli i udziałów. Katalog
źródeł projektu oznacza ten WFS jako `contract_required`, dlatego korpus nie
redystrybuuje surowych odpowiedzi ani geometrii. Zachowuje wynik faktograficzny,
identyfikator aktu, link BIP i SHA-256 odpowiedzi użytej podczas pomiaru.

Nie zapisano nazw właścicieli, numerów ksiąg wieczystych, adresów osób ani
innych danych podmiotowych EGiB.

## Znaczenie statusów

- `available`: źródło i oczekiwana wartość zostały sprawdzone;
- `manual_review`: wynik istnieje, ale przypadek graniczny, raster albo tekst
  aktu wymaga kontroli człowieka;
- `unknown`: nie ma wystarczającego dowodu. `unknown` nie oznacza `none`.

Przypadek OUZ z przecięciem 0,158 m² zachowuje `manual_review` i tolerancję
1 m². Przypadek granicy powodzi opisuje jednocześnie styczność z jedną cechą
Q0,2% i powierzchniowe przecięcie innych stref. Dwa chwilowe błędy GDOŚ oraz
limit NMT dla poligonów powyżej 100 tys. m² pozostały jako `unknown`.

## Odtwarzanie offline

Walidator `tests.parcel_fixtures_config.load_reference_corpus` używa wyłącznie
`pathlib`, `json` i `hashlib`. Sprawdza:

- duplikaty `case_id` i `parcel_identifier`;
- co najmniej 24 działki, 5 jednostek TERYT i 3 województwa;
- pełną macierz scenariuszy i minimum dwie działki wielostrefowe;
- istnienie źródła dla każdego artefaktu;
- bezpieczne ścieżki lokalne, CRS i SHA-256;
- status, metodę, wartość z jednostką i tolerancje każdej sekcji.

Polecenie odbiorowe:

```bash
cd backend
pytest tests/test_reference_corpus.py tests/test_parcel_fixtures.py -q
```

Test `test_loader_replays_with_egress_blocked` blokuje `socket.connect` i
`socket.create_connection`, po czym ładuje oraz weryfikuje wszystkie 61 plików
korpusu. Zwykłe testy i CI nie uruchamiają procedury pobierania.

## Aktualizacja

Odświeżenie jest świadomą czynnością badawczą poza CI:

1. zachować poprzedni manifest do porównania;
2. ponownie pobrać geometrię po identyfikatorze ULDK;
3. zweryfikować datę, CRS, identyfikator i brak danych osobowych;
4. wykonać pomiary w `EPSG:2180` i ręcznie sprawdzić przypadki graniczne;
5. zaktualizować artefakty, SHA-256, `verified_at`, metodę i notatki;
6. przejrzeć różnicę expected przed akceptacją.

Zmiana źródła albo geometrii nie może automatycznie nadpisać expected w CI.

## Badania oparte na korpusie (BK-601, BK-602)

Korpus jest wejściem badania poprawności (`evaluate_reference_corpus.py --study`, wyniki w
`results/accuracy/`, analiza w `error_analysis.md`) i eksperymentu centroid vs przecięcie
(`compare_centroid_intersection.py`, `results/centroid/`). Korpus nie zawiera geometrii
stref POG/MPZP, tylko ich udziały, więc dokładną część eksperymentu wykonuje się na
warstwach zamrożonych osobno narzędziem `freeze_pog_zone_layers.py`. Opis wyników i
ograniczeń: [odbiór BK-601–603](bk-601-603-verification.md).


## Korpus 2.0 (AU-608): rozszerzenie do 64 działek

**Wartości oczekiwane nowych 34 działek wyznaczył model, nie na ślepo; czekają na przegląd człowieka.** Nie są ground
truth człowieka i nie są podstawą żadnego twierdzenia o ogólności. Druga sesja (20%) **nie została wykonana**.

| Wymiar | 1.0 | 2.0 |
|---|---:|---:|
| działki | 30 | 64 |
| gminy | 7 | 18 |
| województwa | 5 | 12 |

Macierz pokrycia (typ przypadku × działki): [`corpus_coverage_matrix.md`](corpus_coverage_matrix.md), generowana przez
`backend/scripts/reference_corpus_matrix.py` (test pilnuje aktualności). Protokół doboru spisany przed wynikami:
[`corpus_selection_protocol.md`](corpus_selection_protocol.md); odrzuceni kandydaci z powodami (46) w
`selection_log.json`.

### Wersjonowanie

`manifest.json` zostaje bajt w bajt, a `manifest_v2.json` zawiera tylko nowe przypadki i dziedziczy bazę przez
`extends` z przypiętym SHA-256. Domyślne zachowanie skryptów (ewaluacja, smoke, benchmark, centroid, paczka dowodów)
się nie zmienia, więc opublikowane wyniki z korpusu 1.0 są odtwarzalne; korpus 2.0 włącza się jawnie
(`--corpus …/manifest_v2.json`, `--manifest …/manifest_v2.json`). Ewaluator przy korpusie scalonym dodatkowo raportuje
obie części osobno. To wersjonowanie danych testowych, nie decyzja architektoniczna, więc bez ADR.

Dwie zmiany ewaluatora wpływają tylko na korpus 2.0 (wyniki 1.0 porównane: identyczne): błąd udziałów porównuje sumę
udziałów symbolu (plan może mieć kilka stref o tym samym symbolu), a status prawny i tryb MPZP są brane z obserwacji.

### Co wyznaczono niezależnie, a co jest `unknown`

Wartości liczy `backend/scripts/reference_corpus_derive.py` (Shapely/GEOS, EPSG:2180, bez kodu aplikacji) z
zamrożonych wycinków `artifacts/excerpts/*.json.gz`. Wycinków **nie ma w repozytorium** (niżej), więc test odtwarzający
wartości działa tylko tam, gdzie leżą lokalnie, a w CI jest pomijany. Ten sam autor napisał reguły i
obserwacje, więc **ewaluacja offline na nowych przypadkach jest w dużej mierze tautologiczna**; realnym porównaniem z
aplikacją jest tryb `--mode live`.

- wyznaczone: geometria; strefy POG i OUZ tam, gdzie WFS zwrócił strefę; przecięcia ISOK i 11 warstw GDOŚ; NMT dla
  działek do 100 000 m²; numery uchwał i adresy dokumentów z odpowiedzi KIMPZP;
- zawsze `unknown`: udziały stref MPZP z KIMPZP (discovery), `severity` ryzyk;
- `unknown` z powodem: POG/OUZ bez strefy w WFS (to nie jest brak aktu), MPZP bez wymienionego aktu („brak wyniku”,
  „brak serwisu”, błąd serwera gminy w HTTP 200), NMT powyżej limitu albo przy HTTP 414;
- `manual_review`: MPZP z odpowiedzi KIMPZP, strefy o różnych statusach, styk poniżej 1 m².

### Ograniczenia

- Próba jest celowa (listy gmin, sloty kształtu i warstw), więc udziały typów nie opisują kraju.
- Gmina „bez POG” oznacza brak aktu w wykazie RU w dniu zamrożenia, nie dowód braku planu.
- Audyt wymienia cztery identyfikatory, choć zadanie mówi o pięciu; piątego nie dopisano.
- Legnica ma w wykazie RU wiążący POG (od 2026-06-25), a korpus 1.0 zapisuje dla niej `unknown`; wartości 1.0 nie
  zmieniono.
- Działki 042 i 047 mają strefy POG tylko na 2,14% i 0,01% pola; przyczyny (np. wody) nie zweryfikowano.
- Surowe odpowiedzi źródeł (HTML KIMPZP, geometrie RU, ISOK i GDOŚ) nie są publikowane: mają w katalogu status
  `derived_only`, a repozytorium jest publiczne (decyzja właściciela 2026-12-23). Publikowane są wyniki pochodne,
  SHA-256 wycinków w `manifest_v2.json` oraz adres, czas, status i SHA-256 każdej odpowiedzi w
  `raw_excerpts_index.json`. Kto nie ma wycinków, może ponowić zapytania, ale usługi żywe mogły się już zmienić.

### Wyniki z 2026-12-22

Szczegóły i polecenia: [`results/reference-corpus-v2/`](results/reference-corpus-v2/README.md). Liczby rozszerzenia
nie dowodzą poprawności aplikacji.

| metryka (offline / live) | korpus 1.0 | rozszerzenie |
|---|---|---|
| identyfikacja działki | 1,000 / 1,000 | 1,000 / 1,000 |
| zgodność klas stref | 1,000 / 0,900 | 1,000 / 0,826 |
| MAE udziałów [p.p.] | 0,000 / 0,005 | 0,000 / 0,002 |
| kompletność pól | 0,676 / 0,702 | 0,636 / 0,572 |
| udział przypadków z `unknown` | 1,000 / 0,933 | 0,853 / 0,971 |
| powódź live (tp/fp/fn/tn) | 7/0/0/18 | 8/0/0/17 |
| przyroda live (tp/fp/fn/tn) | 1/0/0/11 | 8/0/0/2 |
| OUZ live (tp/fp/fn/tn) | 4/0/0/2 | 6/0/1/14 |

Liczby live w tabeli pochodzą z 2026-12-22; powtórny przebieg z 2026-12-23 opisuje
[porównanie](results/reference-corpus-v2/live-2026-12-23/comparison.md), przebieg z 2026-12-24 na commicie `0ae7593`
[porównanie z 2026-12-23](results/reference-corpus-v2/live-2026-12-24/comparison.md), a najnowszy, z tego samego dnia na
commicie `5971100`, po imporcie BDOT10k dla 17 powiatów,
[porównanie przebiegów 2026-12-24](results/reference-corpus-v2/live-2026-12-24-b/comparison.md): klasa strefy 29/33
(próg 0,95 niespełniony), powódź i przyroda `unknown` w 0/64, teren w 2/64, 64 × HTTP 200, `complete` 8/64 (bez
BDOT10k było to niemożliwe), strefa MPZP dla 8 działek zamiast 13 (inne odpowiedzi KIMPZP).

Przypadki `unknown` w live (awarie ISOK/GDOŚ) nie wchodzą do macierzy. Live smoke: 64 × HTTP 200, zero 5xx, 0
analiz `complete`. Ewaluator w trybie live liczył dotąd obiekty „w pobliżu” (AU-205/206, `proximity_status=near`) jako
przecięcia; poprawiono to w adapterze i dodano test.

### Druga sesja

Próba 13 z 64 (ziarno 20261222, warstwowa), pusty arkusz i instrukcja:
[`second_session/`](second_session/README.md); zgodność liczy
`python backend/scripts/reference_corpus_second_session.py agreement`. Próg akceptacji jest otwartą decyzją właściciela.
