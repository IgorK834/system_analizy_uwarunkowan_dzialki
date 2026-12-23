# Zestaw kontrolny narzędzi zbioru ślepego (MP-01)

Syntetyczne dane do testów `backend/tests/test_mpzp_blind_sheets.py`: konwerter arkuszy → manifest
(`backend/scripts/mpzp_blind_sheets_to_manifest.py`), konwerter arkusza działek → prawda lejka
(`backend/scripts/mpzp_blind_parcels_to_funnel_truth.py`), profile `blind-stage1` / `blind-stage2` walidatora i miara
„poprawny powód braku” (`evaluate_mpzp_parser.py`). **Dokumenty nie są uchwałami** (teksty wymyślone, `synthetic: true`),
a „anotatorzy” nie istnieją: arkusze napisano ręcznie tak, by wywołać każdą ścieżkę (zgodność, każdy rodzaj rozstrzygnięcia,
każdy status braku). Nie są wynikiem pomiaru niczego.

| Plik | Zawartość |
|---|---|
| `documents/blind-ctl-{a,b}` | dwa dokumenty (3 strony tekstu), 4 strefy: `1MN`, `2U` (Gmina Alfa), `3ZP`, `4ZP` (Gmina Beta) |
| `skeleton.json`, `meta.json` | szkielet manifestu i metadane anotatorów (`A` = `ann-a`, `B` = `ann-b`, obaj `human`) |
| `sheet_a.csv`, `sheet_b.csv` | arkusze anotacji (układ: `docs/evaluation/templates/mpzp_blind_annotation_sheet.csv`) |
| `adjudication_log.csv`, `resolution_sheet.csv` | 5 rozstrzygnięć osoby `ann-c` (`a`, `b`, `other`, `both_acceptable`) i jej arkusz dla `other` |
| `parcels_a.csv`, `parcels_b.csv`, `act_numbers.json` | arkusze działek (4 działki, jedna bez planu) i numery uchwał |
| `expected_samples.json` | **ręcznie napisany** oczekiwany wynik konwersji (próbki rozstrzygnięte) |
| `expected_funnel_truth.json` | **ręcznie napisana** oczekiwana prawda lejka |

Liczby oczekiwane (policzone ręcznie, w komentarzu testu): zgodność obecności 35/36, κ = 12/13; wartość dokładna 7/8; zakres 8/8;
warunek α ≈ 0,805; ustalenia opisowe 14/16; 5 rozbieżności. „Poprawny powód braku” dla zdefiniowanych w teście stanów
„silnika”: 23/28, błędne `not_stated_in_text`: 2.

## Format lejka a arkusz działek — różnice (konwerter nie zmienia kodu lejka)

Prawda lejka (`mpzp-parcel-funnel-truth/1`, patrz `../mpzp_parcel_funnel/README.md`) przyjmuje mniej, niż niesie arkusz, i wymaga
więcej, niż arkusz zawiera:

1. **Zamrożone odpowiedzi usług** (`frozen.kimpzp`, `frozen.ru`, geometria działki) nie są w arkuszu. Bez `--frozen` przypadek ma tylko
   `as_of` i `gap`, więc lejek zalicza go do „nie do oceny” (`FROZEN_RESPONSE_MISSING`) — poprawny wynik, dopóki nie nagrano odpowiedzi.
2. **Numer uchwały** (`truth.resolution_number`): arkusz ma `act_id`. Konwerter bierze numer z `--act-numbers`, z pola `resolution_number`
   dokumentu manifestu albo — z ostrzeżeniem — sam `act_id`.
3. **Sekcja strefy** (`section.first_page`/`last_page`) nie jest anotowana; konwerter przyjmuje zakres stron cytatów anotacji, kotwic i
   ustaleń opisowych strefy. To dolne oszacowanie sekcji, nie jej granica.
4. **Status braku** (`not_stated_in_text`, `on_drawing`, `unresolved`) nie ma pola w prawdzie lejka (strefa ma tylko `expected_reason` dla
   braku całej sekcji). Nie wchodzi do lejka; mierzy go `metrics.absence_reason` ewaluatora parsera.
5. **Wartości z kwalifikatorami:** do `expected` trafiają wyłącznie `required` w zakresie `zone_section`; `acceptable`, klauzule ogólne i
   `requirement` (parser nie zwraca takiej nazwy) są pomijane — liczy je wynik konwertera (`pominięto … × n`). Wartość warunkowa (kilka wartości
   parametru z warunkami) to kilka wpisów o tej samej nazwie; lejek nie zna warunku.
6. **`symbol_source`, `act_choice_rationale`** nie mają pola w lejku; zapisane jako dodatkowe pola (`zones[*].symbol_source`, `truth.act_choice_rationale`),
   które kod lejka ignoruje. Etap „symbol” porównuje symbole z KIMPZP niezależnie od tego, skąd anotator odczytał symbol.
7. **Brak planu:** arkusz nie ma takiego pola; konwerter przyjmuje `act_id = BRAK_PLANU` (protokół, pkt 16).
8. **`independent_human_review`** w lejku to `pending` / `completed`: `completed` tylko przy dwóch zgodnych arkuszach działek i oznaczeniu `done` w manifeście. Przypadek „brak planu” nie ma próbki w manifeście: `completed` przy dwóch zgodnych arkuszach. Konwerter oznacza plik `"dataset": "mpzp-blind"`, więc ewaluator przyjmuje go tylko z `--blind`.
