# Fixtures lejka „od działki” (MP-02)

Zbiór dla ewaluatora `backend/scripts/evaluate_mpzp_parcel_funnel.py` (moduł `backend/scripts/mpzp_parcel_funnel.py`),
który przechodzi tor produkcyjny **bez podpowiedzi symboli stref** na zamrożonych odpowiedziach usług. Różni się od
`evaluate_mpzp_parser.py` (symbole stref pochodzą z anotacji — „wyrocznia”; zostaje jako test odczytu) i od
`evaluate_mpzp_live.py` (też zna symbole). Żadne żądanie nie opuszcza procesu, model nie jest wywoływany (tryby
`legacy` i `v3`). Odpowiedzi usług pochodzą z `source_contracts/` oraz z nagrań z 2026-11-25 w `recorded/` (sekcja
„Nagrania 2026-11-25”); dokumenty zestawu kontrolnego są syntetyczne (oznaczone `synthetic: true` w `source.json`).

## Zawartość

| Plik | Co to jest |
|---|---|
| `control.json` | Zestaw kontrolny z **ręcznie policzonym** lejkiem (`expected_funnel`; tabela przypadek × etap i przykład rachunku Wilsona w `hand_computation_per_case` i `hand_computation_wilson`): 13 przypadków kończących tor na różnych etapach, w tym luka fixtures, dwa przypadki „brak planu”, wpis z niepełną prawdą i dwa przypadki kanału RU (MP-05: `ctl-12`, `ctl-13` na zamrożonych odpowiedziach RU Bielska-Białej). Dokumenty `control/documents/ctl-doc-{a,b}` i odpowiedzi `control/kimpzp/*.html` są syntetyczne (format KIMPZP jak w `source_contracts/kimpzp`); dwa przypadki używają rzeczywistych zamrożonych odpowiedzi (`bielsko_biala…` błąd usługi, `ruciane_nida…` „brak wyniku”). |
| `recorded/{kimpzp,ru}/` | Nagrane odpowiedzi usług z 2026-11-25 z własnymi manifestami (URL, czas UTC, status HTTP, SHA-256, `status` nagrania); powstały skryptem `scripts/capture_mpzp_funnel_fixtures.py`. |
| `truth_live.json` | Wpisy dla działek zbioru `mpzp_live` (pole `corpus_parcel` w jego `manifest.json`) i obserwacyjne `obs-*` dla pozostałych działek korpusu referencyjnego (30), na odpowiedziach `source_contracts/kimpzp`, `source_contracts/ru_mpzp_acts` i `recorded/` oraz tekstach `mpzp_live/*`. **Prawda podstawowa jest `annotator: pending_human`, `independent_human_review: pending`** — zapożyczona z adnotacji asystenta AI, nie przeglądu człowieka. Wyniki nie są pomiarem jakości. |

Ludzka prawda podstawowa (zbiór ślepy v2) powstanie w MP-01; trafi do pliku w tym samym formacie
(`independent_human_review: completed` dopiero po przeglądzie) z polem `"dataset": "mpzp-blind"`. Taką prawdę
(także plik z `case_id` zaczynającym się od `blind-`) ewaluator przyjmuje wyłącznie z `--blind`: instrukcja w
`docs/evaluation/mpzp_parcel_funnel_blind_run.md`. **Wszystkie wyniki z plików w tym katalogu to dane rozwojowe.**

## Format prawdy podstawowej (`mpzp-parcel-funnel-truth/1`)

```text
documents      {id: {directory}}                  zamrożone teksty (pages.json, source.json, tables.json), ścieżka względem fixtures
document_urls  {adres: {document: id} | {error: kod}}   „pobranie” dokumentu: adres z odkrycia -> zamrożony dokument albo błąd
cases[]        case_id, parcel_identifier, municipality, annotation{annotator, independent_human_review, basis},
               frozen{as_of, parcel{point_epsg2180|wkt|ru_case}, kimpzp{file}, ru{case, dir}, channels_complete, gap},
               truth{status: complete|partial, plan_exists, resolution_number, document,
                     zones[{symbol, section{first_page,last_page} | expected_reason, expected[{name, normalized_value, page, quote}]}]}
```

- `truth.status: partial` — wpis tylko do obserwacji (np. znany akt, nieznany symbol); nie wchodzi do liczb.
- `plan_exists: false` — przypadek „brak planu”: poprawnie, gdy tor nie wskazuje aktu, a zamrożone kanały
  odpowiadają „brak wyniku” (błąd usługi albo „brak serwisu” to `NO_PLAN_INCONCLUSIVE`).
- Strefa ma **albo** `section` (strony sekcji), **albo** `expected_reason` (np. `ZONE_NOT_IN_DOCUMENT`,
  `SCANNED_NO_OCR`) — wtedy nie może mieć oczekiwanych wartości.
- `expected[].quote` jest wymagany i musi występować na wskazanej stronie dokumentu (walidacja `--validate-only`);
  `normalized_value: null` oznacza ustalenie opisowe porównywane z cytatem.
- `frozen.as_of` — stała data oceny statusu prawnego aktów (bez niej wynik zależałby od dnia uruchomienia).
- `channels_complete: true` deklaruje, że zamrożone kanały wyczerpują scenariusz (zestaw kontrolny). W pozostałych
  przypadkach brak zamrożonego kanału (KIMPZP albo RU) zamienia porażkę etapu „akt” w `not_evaluable`, bo brakujący
  kanał mógł wskazać właściwy akt.
- `frozen.gap` — opis luki; przypadek bez żadnej zamrożonej odpowiedzi jest `not_evaluable` (`FROZEN_RESPONSE_MISSING`).

## Uruchomienie

Z katalogu `backend` (w kontenerze `backend-test`, bez sieci):

```bash
python -m scripts.evaluate_mpzp_parcel_funnel --validate-only                    # spójność prawdy i cytatów
python -m scripts.evaluate_mpzp_parcel_funnel                                    # control + live, legacy i v3, 2 biegi
python -m scripts.evaluate_mpzp_parcel_funnel --truth tests/fixtures/mpzp_parcel_funnel/control.json \
    --mode v3 --json /tmp/lejek.json --markdown /tmp/lejek.md
python -m pytest tests/test_mpzp_parcel_funnel.py
```

Kod wyjścia: 0 — dobrze; 1 — niespójna prawda; 2 — skróty determinizmu dwóch biegów różne. Raport JSON ma
`determinism_digest` (SHA-256 z kanonicznego JSON bez pól zależnych od czasu; wchodzą w niego skróty odczytanych
plików, więc zmiana fixtures zmienia skrót) oraz `determinism` (liczba porównanych biegów i ich skróty, poza skrótem).

## Etapy lejka i kody przyczyn

Każdy etap zakłada poprzednie. Statusy: `pass`, `fail`, `not_evaluable` (luka danych — poza mianownikiem), `not_reached`.
Raport podaje dla etapu k/n (n = przypadki, które doszły i mają zamrożoną odpowiedź), Wilson 95 %, bootstrap po gminach
(2000 losowań, stałe ziarno; przy < 2 gminach brak), skumulowane k/N oraz **iloczyn odsetków** i „cały tor” k/N z
przypadkami nie do oceny liczonymi jako porażka (dolne ograniczenie).

| Etap | Co sprawdza | Kody porażki |
|---|---|---|
| `act` — akt wskazany | numer uchwały aktu z tekstem właściwym wskazanego przez `select_document_candidate` (RU + KIMPZP, łańcuch aktów) = prawda | `DISCOVERY_UNAVAILABLE`, `DISCOVERY_NO_COVERAGE`, `DISCOVERY_UNKNOWN`, `RU_UNAVAILABLE`, `NO_ACT_FOUND`, `ACT_ONLY_NOT_BINDING`, `ACT_AMBIGUOUS` (kilka aktów, produkcja nie wybiera), `ACT_AMBIGUOUS_TRUTH_LISTED` (właściwy akt jest na liście), `ACT_WRONG` |
| `document` — dokument właściwy | adres dokumentu wyznaczony przez `select_document_candidate` (RU: dokument uchwalający → łącze, potem KIMPZP; kanał w `document_channel` obserwacji) prowadzi do właściwego dokumentu | `DOCUMENT_URL_MISSING` (w szczegółach `production_code` i `ru_link_available`), `DOCUMENT_FETCH_FAILED`, `DOCUMENT_WRONG`; `not_evaluable`: `FROZEN_DOCUMENT_MISSING` |
| `symbol` — symbol strefy | symbole kandydata (z KIMPZP; RU symboli nie podaje) = symbole stref z prawdy (porównanie bez spacji, kropek, `/` i wielkości liter) | `SYMBOL_NOT_PROVIDED`, `SYMBOL_MISMATCH`, `SYMBOL_EXTRA`, `SYMBOL_INCOMPLETE` |
| `section` — sekcja strefy | parser (`parse_mpzp_document` z symbolami z odkrycia) zwraca strefę, której dowód i wartości leżą w sekcji z prawdy; dla stref z powodem — brak wartości i oczekiwane ostrzeżenie | `PARSER_FAILED`, `ZONE_NOT_FOUND_IN_RESULT`, `ZONE_EVIDENCE_OUTSIDE_SECTION`, `VALUES_OUTSIDE_SECTION`, `ZONE_VALUES_RETURNED_FOR_ABSENT_ZONE`, `ZONE_REASON_NOT_REPORTED` |
| `value` — wartość z cytatem | każda oczekiwana wartość: zwrócona, równa (tolerancja 0,1 %), ze stroną w sekcji i tekstem dowodu zgodnym z cytatem (≥ 60 % słów albo zawieranie) | `VALUE_NOT_RETURNED`, `VALUE_WRONG`, `CITATION_PAGE_OUTSIDE_SECTION`, `CITATION_TEXT_MISMATCH`, `VALUE_UNEXPECTED` |

Rejestry kodów (`FAIL_REASONS`, `NOT_EVALUABLE_REASONS`, `PRODUCTION_CODES` w `mpzp_parcel_funnel.py`) są
zamknięte: kod spoza rejestru przerywa bieg. Obok kodu oceny porażka ma `mpzp_code` — kod `MPZP_*`/`KIMPZP_*`,
którym tor sam zgłosił zatrzymanie na tym etapie; `null` to cicha pomyłka. `reason_summary` zbiera wszystkie
odpadnięcia. Iloczyn odsetków ma przedział Wilsona tylko, gdy nie ma przypadków nie do oceny; obok jest
`path_decided` (cały tor wśród rozstrzygniętych). Pusty mianownik to `null` z `null_reason`.

Przypadek z kilkoma kodami dostaje ten o najwyższym priorytecie (kolejność jak w tabeli); wszystkie kody wartości są w
`cases[].stages.value.checks`. Poza lejkiem raport podaje odsetek poprawnych wartości oczekiwanych w przypadkach, które
doszły do etapu „wartość”, oraz wyniki przypadków „brak planu”.

## Co dokładnie jest wywoływane (a co nie)

Kod produkcyjny: `discover_mpzp` (z `httpx.MockTransport` odtwarzającym zamrożoną odpowiedź KIMPZP — ta sama odpowiedź
dla każdego punktu próbki), `fetch_ru_channel` z prawdziwym `RuMpzpActsAdapter` i `OgcClient` na `MockTransport`
(zamrożone `…__acts.xml`, `…__documents.xml`, `…__drawings.xml`), `resolve_mpzp_acts`, `parse_mpzp_document` z
wstrzykniętą ekstrakcją zamrożonego tekstu stron. Wybór aktu, adresu dokumentu i symboli oraz kod zatrzymania toru
wyznacza publiczna, czysta funkcja produkcyjna `app.services.mpzp_document_candidate.select_document_candidate` (MP-05, ADR-036) —
ewaluator ją wywołuje i nie trzyma kopii bramki; test `test_candidate_gate_matches_orchestrator` pilnuje, że orkiestrator
zwraca ostrzeżenia zgodne z kodem kandydata.

## Nagrania 2026-11-25 (MP-02, uzupełnienie luk)

Skrypt `backend/scripts/capture_mpzp_funnel_fixtures.py` (obraz `dzialki-backend-test`, TLS zawsze weryfikowany, allowlista hostów
`mapy.geoportal.gov.pl` i `rejestr-urbanistyczny.gov.pl`, limit 2 MB na odpowiedź, 2 s przerwy, najwyżej 4 żądania na działkę, jedno
ponowienie tylko po błędzie transportu/HTTP ≥ 500 — nie było potrzebne) nagrał dla działek korpusu referencyjnego, którym brakowało
odpowiedzi: KIMPZP `GetFeatureInfo` w `representative_point` (24 działki) i RU `app-mpzp` (27 działek: akty przecinające obrys, a dla
znalezionych — dokumenty formalne i rysunki; tylko odpowiedzi usług, bez PDF-ów). Geometria działki pochodzi z korpusu
(`reference_corpus/artifacts/parcels`), ULDK nie był odpytywany. Razem 58 żądań i 10 błędów usług (9 × KIMPZP `ServiceExceptionReport`/`oms_error`
z HTTP 200 — Bielsko-Biała ×6, Warszawa ×3; 1 × RU HTTP 400 `ExceptionReport` „Invalid request” dla Warszawy 8.0309.1/4, zapisany jako porażka,
`frozen.ru.acts_http_status: 400`, i niepowtarzany). Istniejące pliki w `source_contracts/` nie zostały zmienione.

Uzupełniono:

- **Kraków 126105_9.0001.49/2, 9.0119.181/10:** KIMPZP i RU (RU puste); **540/15:** KIMPZP (symbol tylko `ZP.4`, więc etap „symbol” to
  `SYMBOL_INCOMPLETE` wobec `ZP.4` i `U.9`); **580/4, Pisz 496/5, Legnica 1319/4, Ruciane-Nida 107:** RU (puste). Trzy przypadki
  `live-*` z prawdą `pending_human` (49/2, 181/10, 540/15) przeszły do lejka (wcześniej `not_evaluable`); Pisz 496/5 nadal kończy się na `DOCUMENT_URL_MISSING`.
- **21 nowych wpisów `obs-*`** (pozostałe działki korpusu: Warszawa ×3, Bielsko-Biała ×6, Legnica ×4, Pisz ×4, Czarny Bór ×4). Bez prawdy
  podstawowej, więc bez wpływu na liczby lejka; test pilnuje kodów toru dla całego zbioru.
- Dla przypadków z zamrożonym RU obrys działki to prawdziwy wielokąt z korpusu (zamiast bufora 5 m wokół punktu); `frozen.as_of`
  przypadków uzupełnianych ustawiono na 2026-11-25.

Co nadal brakuje i dlaczego:

- **Dokumenty (teksty stron):** w repozytorium są teksty tylko dla dziewięciu uchwał `mpzp_live` i syntetycznych dokumentów kontrolnych. Dla aktów
  wskazanych w nowych `obs-*` (np. Legnica XLI/366/09, Pisz XLVII/602/10, Czarny Bór XXVIII/139/2026) nie ma tekstów ani rejestru adresów, a nagrywanie
  uchwał (PDF) było poza zakresem — przypadki nie mają prawdy, więc kończą się obserwacją (`MPZP_DOCUMENT_OR_SYMBOL_MISSING`).
- **Prawda podstawowa:** korpus 30 działek nie ma prawdy o planie (to zbiór MP-01); `pending_human` z `mpzp_live` obejmuje 5 działek, z czego
  Pisz 496/5 nie ma łącza do uchwały w KIMPZP, a Kraków 540/15 — symbolu `U.9` w KIMPZP.
- **Błędy usług:** KIMPZP nie odpowiada merytorycznie dla Bielska-Białej (7/7) i Warszawy (4/4) — tor kończy się `MPZP_SOURCE_UNAVAILABLE`, a RU nie
  rozstrzyga (puste), więc brak aktu nie jest „brakiem planu”. RU dla Warszawy 8.0309.1/4 jest nagrane tylko jako porażka (HTTP 400).
- **Pobranie dokumentu:** `fetch_mpzp_document` (SSRF, limity, ZIP, następowanie za linkami HTML) nie jest wykonywane; „pobrany” znaczy: adres jest w
  rejestrze `document_urls`. Adres spoza rejestru to `not_evaluable` (`FROZEN_DOCUMENT_MISSING`).
- **OCR:** skan Bielska-Białej (`bielsko_biala_liii_749_1998`) ma pusty tekst — OCR całego dokumentu i jego koszt nie są mierzone (A.4 pkt 4).
- **Symbol z wektora gminy** (ścieżka `has_vector_zones`, dane z bazy) nie jest odtwarzany; symbole pochodzą wyłącznie z odkrycia KIMPZP. Przypadki RU-only
  (Bielsko-Biała) nie mają źródła symbolu (`MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL`, etap „symbol”: `SYMBOL_NOT_PROVIDED`).
- **Geometria działki:** Inowrocław i Kalety to punkty bez działki (bufor 5 m); pozostałe przypadki mają obrys z RU/korpusu. Odpowiedź KIMPZP jest jedna na przypadek (jeden punkt `representative_point`), a odkrywanie produkcyjne odpytuje kilka punktów próbki — przy działkach
  przecinanych przez kilka planów lejek może pominąć akt widoczny tylko w innym punkcie.
- **Przypadki `obs-*` ze starszych nagrań** (Góra Kalwaria, Bielsko-Biała 155/3, Legnica 1319/4, Dygowo, Ruciane-Nida, Warszawa 8.0502.1/3, Inowrocław,
  Kalety) — jak wyżej: tylko obserwacja toru (np. Bielsko: RU wybiera akt `LIII/749/1998`, `document_channel: mpzp_ru`; Góra Kalwaria: dwa akty bez jawnego
  sygnału → `MPZP_ACT_CHAIN_UNRESOLVED`).

### Lejek `truth_live.json` przed i po nagraniach (5 przypadków z prawdą `pending_human`)

| Tryb | Etap | Przed (k/n) | Po (k/n) |
|---|---|---:|---:|
| `v3` | akt | 2/2 | 5/5 |
| | dokument | 1/2 | 4/5 |
| | symbol | 1/1 | 3/4 |
| | sekcja | 1/1 | 3/3 |
| | wartość | 1/1 | 2/3 |
| | cały tor | 1/5 | 2/5 |
| `legacy` | akt / dokument | 2/2, 1/2 | 5/5, 4/5 |
| | symbol / sekcja / wartość | 1/1, 0/1, 0/0 | 3/4, 1/3, 0/1 |
| | cały tor | 0/5 | 0/5 |

Przed: trzy przypadki (Kraków 49/2, 181/10 i 540/15) były poza mianownikiem (`not_evaluable`). Teraz mianownikiem jest pięć przypadków z dwóch gmin
(Kraków, Pisz) — zwiększa to liczbę przypadków, ale nie zmienia istoty ograniczeń poniżej; prawda wciąż nie jest zweryfikowana przez człowieka.
`control.json` bez zmian (3/10 w `v3`, 2/10 w `legacy`).

## Pomiar MP-05: RU jako kanał adresu tekstu (przed/po)

Tryb `v3`, zamrożone odpowiedzi, bez sieci. „Przed” = bramka i wybór adresu wyłącznie z KIMPZP (kopia z MP-02, uruchomiona na tych samych
fixtures); „po” = `select_document_candidate` (RU przed KIMPZP, łańcuch aktów). Zestaw kontrolny ma od MP-05 13 przypadków (`ctl-12`, `ctl-13`
na rzeczywistych odpowiedziach RU Bielska-Białej); liczby z ręcznej kalkulacji są w `control.json` (`expected_funnel`).

| Zbiór | Etap | Przed (k/n) | Po (k/n) |
|---|---|---:|---:|
| `control.json` (10 przypadków w lejku) | akt | 8/9 | 8/9 |
| | dokument | 4/8 | 6/8 |
| | symbol | 3/4 | 4/6 |
| | sekcja | 3/3 | 4/4 |
| | wartość | 2/3 | 3/4 |
| | cały tor | 2/10 | 3/10 |
| `truth_live.json` (`mpzp_live`, stan z MP-05, przed nagraniami z 2026-11-25) | akt / dokument / symbol / sekcja / wartość | 2/2, 1/2, 1/1, 1/1, 1/1 | bez zmian |
| | cały tor | 1/5 | 1/5 |

Wyniki `truth_live.json` się nie zmieniają: żaden z jego przypadków z prawdą podstawową nie ma jednocześnie zamrożonego kanału RU z aktem i łączem (RU jest
zamrożone dla Krakowa 540/15 — tylko projekt — i dla przypadków `obs-*` bez prawdy). Zmiana jest widoczna w obserwacjach `obs-*`:

| Przypadek | Przed | Po |
|---|---|---|
| Bielsko-Biała | akt z RU, adresu brak (`DOCUMENT_URL_MISSING`, `ru_link_available`) | adres z RU (`document_channel: mpzp_ru`), brak symbolu → `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` |
| Góra Kalwaria, Kalety (kilka aktów) | tor bez wyniku i bez kodu (`MPZP_MULTIPLE_ACTS`) | `MPZP_ACT_CHAIN_UNRESOLVED` z listą aktów |
| Warszawa, Dygowo, Ruciane-Nida | kody lejka `DISCOVERY_*`/`MPZP_NOT_FOUND` | kody stanu MPZP: `MPZP_SOURCE_UNAVAILABLE`, `KIMPZP_NO_SERVICE_FOR_AREA`, `MPZP_NO_ACT_AT_PARCEL` |

Kryteria MP-05 z backlogu (akt ≥ 0,85 i dokument ≥ 0,80 dla gmin w RU; spadek 14 → ? i 11 → ? w smoke) wymagają zbioru ślepego MP-01 i żywego smoke’a — poza tym
pomiarem (n = 10 i 5 przypadków, część syntetyczna, prawda `truth_live.json` niezweryfikowana).

## Ograniczenia interpretacji

1. Przy kilku przypadkach bootstrap po gminach jest zdegenerowany (przy 2 gminach przedział to głównie sama zmienność
   doboru gmin); pełna interpretacja wymaga zbioru MP-01 (≥ 40 gmin).
2. Wyniki na `truth_live.json` dotyczą 5 przypadków z niezweryfikowaną prawdą — sprawdzają działanie ewaluatora, nie jakość
   parsera ani odkrywania.
3. Zestaw kontrolny jest syntetyczny: pilnuje arytmetyki lejka i kodów przyczyn, nie jakości odczytu prawdziwych uchwał.
