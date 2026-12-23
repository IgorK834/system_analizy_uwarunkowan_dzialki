# Protokół anotacji korpusu parsera MPZP (BK-603, PV3-02)

Protokół opisuje, jak powstaje i jak jest zamrażany niezależny zbiór końcowy do oceny
silników ekstrakcji parametrów MPZP. Obowiązuje dla każdej nowej wersji korpusu
(`backend/tests/fixtures/mpzp_evaluation/manifest.json`, nowy `corpus_id`). Walidator
(`python3 backend/scripts/evaluate_mpzp_parser.py --validate-only --profile final-v2`) sprawdza
programowo wszystko, co da się sprawdzić maszynowo; ocena trafności interpretacji pozostaje
po stronie ludzi.

## 1. Zasady, których nie wolno łamić

1. **Anotują ludzie.** Pierwszy i drugi anotator to osoby; zbioru końcowego nie anotuje
   automat. Anotacje BK-603 (`independent_human_review: pending`)
   pozostają w korpusie jako **zbiór rozwojowy**.
2. **Żaden silnik nie widzi zbioru końcowego przed zamrożeniem.** Dotyczy parsera `legacy`, `v3`,
   `hybrid` i modelu językowego, także w trybie „na próbę”. Ewaluator odmawia pracy na korpusie bez
   zapisu zamrożenia, a `--validate-only` niczego nie uruchamia. Wyjątek: narzędzie ręczne
   `llm_spike.py` używa wyłącznie bloków **zbioru rozwojowego** (ADR-012).
3. **Anotacje powstają z tekstu źródłowego**, nie z wyników silnika, i nie są poprawiane po
   obejrzeniu wyników. Zmiana po zamrożeniu = nowy `corpus_id`, nowy skrót, ponowna ocena
   wszystkich wyników.
4. **Drugi anotator pracuje niezależnie**: nie widzi anotacji pierwszego, nie konsultuje się z nim
   przed oddaniem, używa tej samej wersji tekstu migawki. Rozmowa jest dopuszczalna dopiero na
   etapie rozstrzygania (pkt 7).
5. **Pobrania tylko z publicznych źródeł** (BIP, dzienniki urzędowe, jawne wypisy), za zgodą
   właściciela na konkretną listę, **bez wyłączania weryfikacji TLS**. Przy błędzie certyfikatu
   dokument się odrzuca i zapisuje przyczynę; nie obchodzi się błędu.
6. **W repozytorium tylko tekst stron** (`pages.json`), metadane (`source.json`), ewentualne
   tabele (`tables.json`); surowych PDF nie przechowuje się (opcja `--keep-pdf` zapisuje je poza
   repozytorium, wyłącznie do ręcznej anotacji skanów).

## 2. Skład zbioru końcowego (minimum)

| Wymaganie | Minimum | Jak sprawdzane |
|---|---|---|
| nowe próbki | 20 | profil `final-v2`: `split: final` |
| gminy niewykorzystane wcześniej | 10 | `previous_corpus.gminas` |
| województwa | 4 | `documents[*].voivodeship` |
| tabela parametrów w PDF (`pdf_table`) | 5 | format próbki |
| prawdziwe skany (`ocr_real`, bez symulacji) | 4 | format próbki; symulacje są odrzucane |
| dokumenty HTML lub wypisy (`html`) | 4 | format próbki |
| strategie zakresu strefy 1–6 | każda co najmniej raz | `zones[*].scope_strategy` |
| drugi anotator | co najmniej 20% próbek | `second_annotation.sample_ids` |

Cel (nie wymóg walidatora): co najmniej dwie próbki na każdą strategię i co najmniej jedna próbka
ujemna (dokument bez parametrów katalogu, z oczekiwanym brakiem wartości).

**Strategie zakresu** (Task 20.6; anotator wpisuje strategię, którą naprawdę widzi w tekście):

| Nr | Układ | Wskazówka |
|---|---|---|
| 1 | osobny § na strefę | jedna strefa, jeden paragraf ustaleń |
| 2 | wspólny § dla listy lub zakresu symboli | „dla terenów oznaczonych symbolami A, B i C” |
| 3 | numerowane podpunkty „N) dla terenu X:” | strefy jako punkty jednego ustępu |
| 4 | wartości przypisane symbolom listą w akapicie | „w terenie X – …; w terenie Y – …” |
| 5 | klauzula ogólna per symbol | wskaźnik podany w klauzuli ogólnej, nie w sekcji strefy |
| 6 | tabela | wiersze tabeli przypisane do strefy |

Skan OCR nie jest strategią, lecz formatem (`ocr_real`); ma własną strategię zakresu jak każdy tekst.

## 3. Lista dokumentów i źródeł (przed pobraniem)

Przed jakimkolwiek pobraniem powstaje lista kandydatów w osobnym pliku, zatwierdzana przez
właściciela. Wpis: gmina, województwo, tytuł aktu, URL, format spodziewany, powód wyboru
(strategia zakresu, format), znana wielkość. Pobranie „przesiewowe” (żeby ocenić układ) też
wymaga zgody, bo jest pobraniem. Limity: tylko dokumenty z listy; każdy dodatkowy dokument
wymaga odrębnej zgody; dokumenty odrzucone po przesiewie są wpisywane do README korpusu z powodem.

Wykluczenia: gminy z poprzedniego korpusu; dokumenty już użyte (URL w `previous_corpus.document_urls`);
projekty uchwał bez uchwalenia; wykazy i obwieszczenia, które nie są aktem; dokumenty, których nie
da się pobrać z prawidłowym TLS.

## 4. Przygotowanie migawki

Z katalogu `backend/`, w obrazie backendu (jest w nim Tesseract):

```bash
python -m scripts.build_mpzp_text_fixture --url <URL> --output-dir <katalog> --note "<opis>" \
  --voivodeship "<województwo>"
# prawdziwy skan: fragment stron i OCR produkcyjnym Tesseractem
python -m scripts.build_mpzp_text_fixture --url <URL> --output-dir <katalog> --ocr --pages 1-4 \
  --voivodeship "<województwo>"
```

`source.json` zapisuje URL, czas pobrania, rozmiar (`content_length`), SHA-256 pobranych bajtów
(`document_sha256`), metodę ekstrakcji, wersję OCR, numery stron źródła i `tls_verification`.
Do manifestu przenosi się: `url`, `fetched_at`, `content_length`, `document_sha256`, `pages_sha256`
(skrót zapisanego `pages.json`), `legal_basis`, `gmina`, `voivodeship`, `tls_verification: "enabled"`.

Dla **prawdziwego skanu** anotator czyta tekst z **obrazu strony**, a nie z wyniku OCR; różnice
między obrazem a OCR zapisuje w `ambiguity` (rodzaj `extraction_artifact`). Surowy PDF skanu
anotator otwiera z kopii poza repozytorium (`--keep-pdf`).

## 5. Schemat anotacji

Próbka: `sample_id`, `document_id`, `split`, `format` (`pdf_text`, `pdf_table`, `html`, `ocr_real`),
`multi_zone` (prawda, gdy zon > 1), `zones`, `annotator` (`{"id", "kind": "human"}`), `annotated_at`,
`notes`. Strefa: `symbol` (dokładnie jak w tekście, np. `1.4U,MN`), `scope_strategy` (1–6),
`annotations`.

Anotacja (jedna wartość jednego parametru w jednej strefie):

| Pole | Znaczenie |
|---|---|
| `parameter` | jeden z 9 parametrów katalogu (niżej) |
| `operator` | `max`, `min`, `range_lower`, `range_upper`, `exact` — dozwolony dla parametru |
| `raw_value` | fragment tekstu z wartością, **dosłownie** |
| `normalized_value` | liczba po jawnej regule normalizacji |
| `unit` | jednostka katalogu (`m`, `ratio`, `percent`, `deg`, `count`) |
| `normalization` | `identity`, `ratio_to_percent`, `range_lower`, `range_upper`, `word_number`, `manual` |
| `evidence` | dosłowny cytat zawierający `raw_value` (białe znaki są normalizowane) |
| `anchor` | dosłowny tekst oznaczający początek sekcji strefy; cytat leży do 5000 znaków za kotwicą |
| `page` | numer strony źródła, na której zaczyna się cytat |
| `status` | `required` (ma być znalezione) albo `acceptable` (dopuszczalne, ale nie błąd) |
| `applicability` | `zone_section` albo `general_clause` (klauzula ogólna nazywająca symbol) |
| `ambiguity` | `{kind, note}`, gdy wartość jest warunkowa, niejednoznaczna lub zniekształcona |

Katalog (9): `max_building_height_m` (m, `max`), `min_intensity` / `max_intensity` (ratio),
`max_building_coverage_percent` (percent, `max`), `min_biologically_active_percent` (percent, `min`),
`roof_angle_min_deg` / `roof_angle_max_deg` (deg), `max_storeys` (count, `max`), `setback_m`
(m, `exact`). Parametry opisowe (przeznaczenie, zakazy, forma dachu, parkowanie) są poza katalogiem.

Zasady:

- **Jedna wartość = jedna anotacja.** Wartości warunkowe (inna dla dachu płaskiego i stromego)
  są osobnymi anotacjami z `ambiguity.kind = conditional_value`.
- **Nie liczymy i nie domyślamy się.** Ułamek bez `%` zapisuje się regułą `ratio_to_percent`
  (`0,35` → 35) z `ambiguity.kind = implicit_percent`; liczba słowna regułą `word_number`;
  artefakt ekstrakcji (np. „300” w miejscu „30°”) wartością z `manual` i notą.
- **Wartość spoza katalogu nie jest anotowana** (np. wysokość urządzeń sportowych w strefie
  z zakazem zabudowy: `ambiguity.kind = contradiction_in_source`, jeśli dotyczy katalogu).
- **Klauzula ogólna** (`applicability: general_clause`) nie liczy się do recall silnika, który
  czyta sekcję strefy; jest raportowana osobno. **Klauzula resztowa** („w pozostałych terenach”)
  to `ambiguity.kind = residual_clause`.
- **Strefa bez wartości katalogu** (próbka ujemna) ma pustą listę `annotations`; oczekiwany brak
  jest wynikiem anotacji, nie jej pominięciem.
- Rodzaje niejednoznaczności używane dotąd: `conditional_value`, `implicit_percent`,
  `general_clause`, `extraction_artifact`, `shared_section`, `applicability_unresolved`,
  `residual_clause`, `number_word`, `building_line_not_setback_phrase`, `degenerate_limit`,
  `contradiction_in_source`, `symbol_typo_in_source`. Nowy rodzaj dopisuje się tutaj.

Walidator sprawdza programowo: istnienie cytatu w tekście źródłowym (po kotwicy), zgodność strony,
`raw_value` ⊂ `evidence`, jednostki i operatora z katalogiem, reguły normalizacji, brak duplikatów,
zgodność skrótu `pages.json`.

## 6. Podział rozwojowy i końcowy

- **Rozwojowy 1:** dokumenty używane do rozwoju i regresji parsera (BK-603).
- **Rozwojowy 2:** poprzedni zbiór końcowy BK-603 (14 próbek). Został użyty do analizy błędów,
  więc nie jest już niezależny; `development_round: 2`.
- **Końcowy (nowy):** dokumenty z pkt 3, anotowane wg tego protokołu, zamrożone przed
  uruchomieniem jakiegokolwiek silnika. Strojenie i analiza błędów wolno prowadzić wyłącznie na
  zbiorach rozwojowych.

Szkielet nowej wersji powstaje poleceniem (nie modyfikuje istniejącego manifestu):

```bash
python3 backend/scripts/mpzp_corpus_tools.py skeleton --corpus-id PV3-02-mpzp-parser-evaluation-<data> \
  --output backend/tests/fixtures/mpzp_evaluation/manifest.v2-draft.json
```

## 7. Drugi anotator, zgodność i rozstrzyganie

1. Losowanie próbek do podwójnej anotacji: co najmniej 20% próbek końcowych (zaokrąglone w górę),
   losowane przed anotacją, ziarno zapisane w README korpusu; przynajmniej po jednej próbce z formatu
   `pdf_table`, `ocr_real` i `html`, jeśli to możliwe.
2. Pierwszy anotator zapisuje swoje anotacje tych próbek w `first_annotation.json`
   (`{"annotator": {...}, "samples": [...]}`) **przed** otrzymaniem anotacji drugiego; drugi — w
   `second_annotation.json`. Oba pliki mają schemat próbek z pkt 5.
3. Raport zgodności:

   ```bash
   python3 backend/scripts/mpzp_corpus_tools.py agreement --first first_annotation.json \
     --second second_annotation.json --output-dir <katalog korpusu>/second
   ```

   Jednostką jest para (próbka, strefa, parametr katalogu). Raport podaje (z licznikami):
   **obecność parametru** (zgodność obserwowana i kappa Cohena), **dokładną wartość** (zbiory wartości
   wymaganych równe, wśród par, w których obie osoby podały wartość) i **wszystkie wartości**. Typy
   rozbieżności: `zone_only_one`, `presence`, `value`, `status_or_scope`.
4. **Dziennik rozstrzygnięć** (`adjudication_log.csv`): jeden wiersz na rozbieżność, z `resolution`
   (`a`, `b`, `both_acceptable`, `other`), `resolved_by`, `rationale`, `resolved_at`. Rozstrzyga
   osoba trzecia albo obaj anotatorzy wspólnie, patrząc w **tekst źródłowy**, nie na wynik silnika.
   Rozstrzygnięcie `a` lub `b` musi być widoczne w zamrożonych anotacjach manifestu (walidator to
   sprawdza); `both_acceptable` i `other` wymagają uzasadnienia.
5. Raport zgodności i dziennik są plikami korpusu z zapisanymi SHA-256 (`second_annotation` w manifeście);
   walidator **przelicza** zgodność z dwóch niezależnych plików i odrzuca raport, który się nie zgadza.
   Kappa niższa niż 0,6 lub zgodność dokładnej wartości niższa niż 0,8 nie blokuje zamrożenia, ale
   wymaga opisu w README korpusu (co jest niejednoznaczne w protokole) i, jeśli to możliwe,
   uszczegółowienia tego protokołu przed anotacją kolejnych próbek.

## 8. Zamrożenie

Kolejność jest obowiązkowa:

1. migawki i anotacje pierwszego anotatora kompletne; drugi anotator oddał swoje;
2. raport zgodności, dziennik rozstrzygnięć i zastosowanie rozstrzygnięć w anotacjach;
3. `python3 backend/scripts/evaluate_mpzp_parser.py --corpus <manifest> --validate-only --profile final-v2`
   (poza brakiem zapisu zamrożenia musi nie zgłaszać problemów);
4. `python3 backend/scripts/mpzp_corpus_tools.py freeze --corpus <manifest>` — zapisuje
   `freeze.annotations_sha256`, `frozen_at`, `engines_run_before_freeze: []` i oświadczenie; odmawia
   zamrożenia, gdy cokolwiek z profilu nie jest spełnione;
5. dopiero teraz wolno uruchomić silnik na zbiorze (`evaluate_mpzp_parser.py --engine …`).

Po zamrożeniu zmiana jakiejkolwiek anotacji, strefy, dokumentu lub normalizacji zmienia
`annotations_sha256` i kończy się błędem ewaluatora (`annotations changed after freeze`).
Oświadczenie `engines_run_before_freeze: []` jest zapisem deklaracji osoby zamrażającej; technicznym
zabezpieczeniem jest odmowa pracy ewaluatora na korpusie niezamrożonym.

## 9. Log pobrań i podstawa prawna

Log pobrań: plik, źródło (URL), rozmiar, SHA-256, czas pobrania, weryfikacja TLS, podstawa prawna —
generowany z manifestu:

```bash
python3 backend/scripts/mpzp_corpus_tools.py download-log --corpus <manifest> --only-final \
  --output backend/tests/fixtures/mpzp_evaluation/download_log.csv
```

Podstawa wykorzystania: uchwały w sprawie MPZP są aktami prawa miejscowego, jawnymi (BIP, dzienniki
urzędowe). Akty normatywne nie są przedmiotem prawa autorskiego (art. 4 pkt 1 ustawy o prawie
autorskim i prawach pokrewnych), a dostęp do nich wynika także z ustawy o dostępie do informacji
publicznej. Zapisuje się to w `legal_basis` każdego dokumentu. To opis przyjętej podstawy, nie opinia
prawna; wątpliwości (np. dokument opublikowany z załącznikami objętymi odrębną ochroną, jak mapy
podkładowe) zgłasza się właścicielowi przed dodaniem dokumentu. Geometria stref MPZP objęta umową
(`contract_required`) nie jest redystrybuowana.

## 10. Raport pokrycia

Po zamrożeniu:

```bash
python3 backend/scripts/mpzp_corpus_tools.py coverage --corpus <manifest>
```

Wynik (formaty, gminy nowe, województwa, strategie zakresu, drugi anotator) wkleja się do README
korpusu jako raport pokrycia, razem z opisem podziału rozwojowego i końcowego oraz z listą
dokumentów odrzuconych po przesiewie.

## 11. Ograniczenia

- Jakość anotacji zależy od ludzi; zgodność dwóch anotatorów na ≥ 20% próbek szacuje, nie dowodzi
  poprawności pozostałych próbek.
- Zbiór jest mały (≥ 20 próbek, ≥ 10 gmin); przedziały ufności metryk pozostają szerokie, a wyniki
  per gmina i per format są ilustracją, nie oceną statystyczną.
- Teksty ze skanów zależą od wersji OCR; anotacja z obrazu odnosi się do treści dokumentu, a wynik
  OCR jest oceniany jako błąd potoku.
- Dokumenty mogą zostać zmienione lub usunięte ze źródła po pobraniu; wiarygodność zapewnia
  SHA-256 pobranych bajtów i zapisany tekst stron, nie dostępność URL.

---

# Część II. Zbiór ślepy v2 z anotacją dwóch osób (MP-01)

Pkt 1–11 opisują zbiór końcowy PV3-02 (≥ 20 próbek, 20% podwójnej anotacji). Zadanie MP-01 z
`docs/research/mpzp-parser-backlog.md` zaostrza te zasady dla zbioru, który ma służyć do liczb na bramkę
(wybór domyślnego trybu parsera, ocena toru od działki): **dobór losowy z operatu**, **podwójna anotacja
100% zbioru**, **statusy braku wartości**, **ustalenia opisowe**, **warunki**, **rejestr otwarć**.
Gdzie pkt 12–19 są ostrzejsze niż pkt 1–11, obowiązują pkt 12–19. Tło i uzasadnienie progów:
`docs/research/mpzp-parser-improvement-report.md`, sekcje A.4 i B.5 (progi zgodności są umowne i mogą
zostać zmienione wyłącznie poprawką tego protokołu przed anotacją, nie po niej).

**Anotują ludzie.** Żadnego wiersza arkusza anotacji nie wolno wypełniać, podpowiadać ani „wstępnie
wypełniać” narzędziem automatycznym (silnik, model językowy, asystent kodujący). Dotyczy to także
rozstrzygania. Narzędzia pomocnicze (wyszukiwanie w tekście, podgląd strony, liczenie zgodności) są
dopuszczone, o ile niczego nie proponują anotatorowi.

## 12. Jednostka anotacji: działka → uchwała → symbol → wartości

Łańcuch, który mierzy tor produkcyjny, ma cztery ogniwa i każde jest anotowane osobno:

| Ogniwo | Co anotator ustala | Gdzie zapisuje | Źródło prawdy |
|---|---|---|---|
| działka | wskazana przez koordynatora z zatwierdzonej listy (identyfikator ewidencyjny w układzie `TERYT_obręb.numer`), niezależnie od wyników silników | `parcel_id` | lista koordynatora |
| uchwała | który akt (z łańcucha zmian) obowiązuje na działce; przy kilku aktach — uzasadnienie wyboru | arkusz działek: `document_id`, `act_id`, `act_choice_rationale` | Rejestr Urbanistyczny, KIMPZP, BIP, tekst uchwały |
| symbol | symbol strefy obejmującej działkę, dosłownie jak w tekście aktu (np. `1.4U,MN`), oraz skąd go odczytano (`kimpzp_map`, `ru_drawing`, `text`) | arkusz działek: `zone_symbol`, `symbol_source` | rysunek planu i legenda; tekst uchwały |
| wartości | dla każdej pary (strefa, parametr katalogu) status i wartość lub powód braku | arkusz anotacji | tekst uchwały (dla skanu — obraz strony) |

Zasady:

- Dla każdej wskazanej działki anotator zapisuje **wszystkie** strefy, które ją przecinają, a dla każdej strefy
  **wszystkie 9 parametrów katalogu** (pkt 5). Brak wiersza oznacza `not_checked` i jest raportowany jako
  osobna liczba, więc nie wolno go używać jako skrótu „nie dotyczy”.
- Nie ma limitu liczby działek na dokument, ale zbiór liczy się dokumentami i gminami (B.5): koordynator wskazuje
  1–3 działki na dokument, tak aby w sumie 2–3 strefy na dokument weszły do anotacji.
- Działkę wskazuje się przed anotacją i nie zmienia po jej rozpoczęciu. Ogniwa „uchwała” i „symbol” anotuje
  każdy z dwóch anotatorów niezależnie; ich zgodność sprawdza się ręcznie (dokładne porównanie symboli i
  identyfikatorów aktów) i wpisuje do dziennika rozstrzygnięć. Skrypt `mpzp_blind_agreement.py` liczy tylko ogniwo „wartości”.
- Strefa jest identyfikowana parą (`document_id`, `zone_symbol`); gdy ten sam symbol występuje w dokumencie w
  więcej niż jednym miejscu (np. strefy rozłączne o tym samym oznaczeniu), anotator dopisuje do symbolu
  przyrostek jawnie opisany w `note` (np. `MN.1#2`) i używa go identycznie we wszystkich wierszach strefy.

## 13. Statusy braku wartości

Dla pary (strefa, parametr) anotator wpisuje **dokładnie jeden status** w kolumnie `value_status`:

| Status | Znaczenie | Wymagane pola |
|---|---|---|
| `stated` | w tekście jest wartość, która dotyczy tej strefy | `operator`, `raw_value`, `normalized_value`, `unit`, `normalization`, `evidence`, `anchor`, `page` (jak w pkt 5) |
| `not_stated_in_text` | sekcja strefy **oraz przepisy, do których ona odsyła i przepisy ogólne dla symbolu** przeczytano — wartości nie ma | `anchor` (początek sekcji strefy), `page`, w `note` zakres przeczytanych stron i odesłań (np. „s. 12–14, § 7 ust. 2, § 3 pkt 4”) |
| `on_drawing` | tekst odsyła do rysunku planu albo tabeli graficznej jako miejsca ustalenia (np. „wysokość zgodnie z rysunkiem planu”) | `evidence` z odesłaniem, `page` |
| `unresolved` | w tekście jest wartość, ale nie da się rozstrzygnąć, czy dotyczy tej strefy (wspólny § bez jednoznacznego zakresu, klauzula resztowa, sprzeczne zapisy) | `raw_value` (dosłownie), `evidence`, `ambiguity_kind`, `note` z opisem wątpliwości; `normalized_value` pusty |
| `not_checked` | para nie została oceniona z przyczyny od anotatora niezależnej (dokument niepobrany, skan nieczytelny, strona zniszczona) | `note` z przyczyną; używać oszczędnie — odsetek `not_checked` przekraczający 5% par w próbce jest zgłaszany właścicielowi |

Kolejność rozstrzygania statusu (od góry; pierwsza spełniona reguła wygrywa):

1. Czy jest wartość dla tej strefy, której zakres jest jednoznaczny? → `stated`.
2. Czy jest wartość, ale zakres jest niejednoznaczny? → `unresolved` (nie zgadywać, nie liczyć).
3. Czy tekst odsyła do rysunku jako miejsca ustalenia tego parametru? → `on_drawing`.
4. Czy przeczytano sekcję strefy i wszystkie odesłania i przepisy ogólne, a wartości nie ma? → `not_stated_in_text`.
5. W pozostałych przypadkach (nie dało się przeczytać) → `not_checked`.

Uwagi:

- `not_stated_in_text` jest twierdzeniem o całym tekście strefy, nie o jednym akapicie. Anotator, który nie
  przeczytał odesłanych przepisów, wpisuje `not_checked`, nie `not_stated_in_text`.
- Parametr katalogu podany w tekście tylko jako **ustalenie opisowe bez liczby** (np. „wysokość zabudowy
  nawiązująca do istniejącej”) to `not_stated_in_text` dla parametru i osobny wiersz ustalenia opisowego (pkt 14).
- Wartość i brak wartości w tej samej parze to błąd arkusza (skrypt zgłasza „wartość i brak wartości w tej samej
  parze”). Wartość obowiązująca tylko przy jednym warunku i brak wartości przy innym to jedna wartość z warunkiem,
  nie brak.
- Skan: status ustala się z obrazu strony; różnicę względem odczytu OCR zapisuje się w `ambiguity_kind = extraction_artifact`.

## 14. Ustalenia opisowe

Ustalenia opisowe (przeznaczenie, zakaz, dopuszczenie, nakaz) anotuje się jako wiersze o parametrze
`descriptive:primary_use`, `descriptive:prohibition`, `descriptive:permission`, `descriptive:requirement`,
ze `value_status = stated`, dosłownym `evidence`, `anchor` i `page`. Jeden wiersz = jedno samodzielne ustalenie
(jeden zakaz, jedno dopuszczenie). Jeżeli w strefie nie ma ustaleń danego rodzaju, wiersza nie dodaje się
(odmiennie niż przy parametrach katalogu, gdzie brak jest też stwierdzeniem).

Ustalenia opisowe nie mają wartości liczbowej, więc nie wchodzą do miar wartościowych. Zgodność anotatorów liczona
jest dla nich jako **obecność rodzaju ustalenia w strefie** (informacyjnie, bez progu). Dobór dosłownych cytatów
rozstrzyga się w dzienniku, jeżeli któryś z anotatorów uznaje cytat drugiego za niepełny. Przykład z backlogu:
strefy planu „Stare Miasto” (MW/U.4, KP.1, ZP.4, U.9) mają ustalenia opisowe, a parametry katalogu mogą dostać
`not_stated_in_text` lub `on_drawing` — oba przypadki są poprawnymi anotacjami, o ile spełniają pkt 13.

## 15. Warunki i wiele wartości

- Parametr może mieć **kilka wartości w jednej strefie**, każda w osobnym wierszu z własnym warunkiem. Warunek
  nie jest konfliktem. Konfliktem jest dopiero para różnych wartości **bez** rozróżniających je warunków (wtedy
  oba wiersze mają `ambiguity_kind = contradiction_in_source`).
- Kolumna `condition_type` przyjmuje wartość zamkniętą: `none`, `roof_type`, `building_type`, `plot_area`,
  `part_of_zone`, `existing_vs_new`, `distance`, `other`. `condition_text` zawiera dosłowne sformułowanie warunku.
  Wartość bez warunku ma `none` (lub puste pole). Nowy rodzaj dodaje się wyłącznie poprawką protokołu.
- Zakres wartości: operator (`max`, `min`, `range_lower`, `range_upper`, `exact`), `applicability` (`zone_section`
  albo `general_clause`) i `status` (`required` albo `acceptable`) razem tworzą „zakres” wartości w miarach zgodności.
- Dwie wartości w tej samej parze nie mogą mieć identycznej `normalized_value` (skrypt zgodności to odrzuca).
  Jeżeli ta sama liczba obowiązuje w dwóch warunkach, anotuje się ją jednym wierszem z warunkiem bardziej ogólnym,
  a rozróżnienie opisuje w `note`.

## 16. Arkusz anotacji i zgodność z walidatorem

Szablony (same nagłówki): `docs/evaluation/templates/mpzp_blind_annotation_sheet.csv` (arkusz anotacji),
`mpzp_blind_parcels_sheet.csv` (arkusz działek: ogniwa „działka”, „uchwała”, „symbol”),
`mpzp_blind_openings_register.csv` (rejestr otwarć, pkt 17). Jeden anotator = jeden arkusz = jedno `annotator_id`
(`A`, `B`; osoba rozstrzygająca ma własny identyfikator w dzienniku).

Walidator `evaluate_mpzp_parser.py --validate-only` pracuje na manifeście JSON (`samples[*].zones[*]`). Od MP-01
manifest przyjmuje — opcjonalnie i wstecznie zgodnie (korpus BK-603 i jego `annotations_sha256` nie zmieniły się) —
statusy braku, warunki i ustalenia opisowe, więc konwersja arkuszy do manifestu **nie traci informacji**.
Konwersję robi `backend/scripts/mpzp_blind_sheets_to_manifest.py` (arkusze A, B, dziennik rozstrzygnięć, opcjonalnie
arkusz osoby C), a walidator profili `blind-stage1` / `blind-stage2` przelicza ją od nowa z zapisanych arkuszy.

| Kolumna arkusza | Odpowiednik w manifeście | Uwagi |
|---|---|---|
| `document_id`, `sample_id` | `documents`, `samples[*].sample_id` | `sample_id` łączy dokument z próbką (szkielet manifestu); jedna próbka = jeden dokument |
| `zone_symbol`, `scope_strategy` | `zones[*].symbol`, `zones[*].scope_strategy` | strategia 1–6 (pkt 2) w każdym wierszu strefy; rozbieżna między A i B wymaga wiersza dziennika `parameter = scope_strategy` (`a` albo `b`) |
| `parameter`, `operator`, `raw_value`, `normalized_value`, `unit`, `normalization`, `evidence`, `anchor`, `page`, `status`, `applicability` | pola anotacji (pkt 5) o tych samych nazwach | wiersze `value_status = stated` i parametry katalogu; sprawdzane w tekście jak dotąd |
| `ambiguity_kind`, `note` | `ambiguity.kind`, `ambiguity.note` (bez rodzaju: `note` anotacji) | rodzaj spoza listy z pkt 5 odrzuca konwerter |
| `condition_type`, `condition_text` | `annotations[*].condition {type, text}` | `none` i puste pole nie tworzą warunku; typ spoza listy z pkt 15 odrzuca walidator |
| `applicability`, `ambiguity_kind` | `annotations[*].scope_kind` | `zone_section` / `general_clause`; `residual_clause`, gdy `ambiguity_kind = residual_clause` (jak `scope_kind` w kontrakcie ADR-035) |
| `value_status` ≠ `stated` | `zones[*].absences[]` `{parameter, status, anchor, page, evidence, raw_value, ambiguity, note, scope_kind, acceptable_statuses}` | para z wartością nie ma wpisu `absences`; wymagane pola wg pkt 13 sprawdza walidator (kotwica na wskazanej stronie, cytat w tekście) |
| `descriptive:*` | `zones[*].descriptive[]` `{kind, evidence, anchor, page, scope_kind, found_by}` | suma ustaleń A i B bez powtórzeń; `found_by` wskazuje, kto je zapisał |
| `parcel_id` | `zones[*].parcel_ids` | suma z wierszy strefy; arkusz działek łączy się z nią przez konwerter prawdy lejka |
| (metadane arkusza) | `samples[*].annotator`, `annotated_at`, `annotation_meta`, `second_annotation` | `independent_human_review: done` dopiero, gdy obie anotacje są kompletne (9 parametrów w każdej strefie obu arkuszy), anotatorzy to różni ludzie z datą anotacji, a każda rozbieżność ma rozstrzygnięcie |

**Rozstrzyganie przy konwersji** (para dokument × strefa × parametr): brak rozbieżności — wiersze A; `a` / `b` — wiersze
wskazanego anotatora (brak wierszy = `not_checked`); `both_acceptable` — wartości A pozostają wymagane, różne wartości B
dostają `status: acceptable`, a przy samych brakach status B trafia do `acceptable_statuses`; `other` — wiersze z arkusza
osoby C (`--resolution-sheet`); `parameter = *` (strefa tylko u jednej osoby) rozstrzyga całą strefę. Konwerter **odmawia**
(kod 1, lista), gdy rozbieżność nie ma rozstrzygnięcia albo wiersz dziennika jest niepełny lub sprzeczny, gdy cytat,
kotwica lub strona wiersza nie zgadza się z tekstem źródłowym albo arkusz łamie pkt 13–15.

**Arkusz działek.** Wiersz = para (działka, strefa) w układzie `mpzp_blind_parcels_sheet.csv`; działka bez planu ma
`act_id = BRAK_PLANU` (pusta strefa) i trafia do prawdy lejka jako `plan_exists: false`. Konwerter
`mpzp_blind_parcels_to_funnel_truth.py` zamienia arkusz(e) i rozstrzygnięty manifest w plik prawdy lejka
(`mpzp-parcel-funnel-truth/1`); czego format lejka nie przyjmuje, opisuje
`backend/tests/fixtures/mpzp_blind_control/README.md`.
Pomiar lejka na zbiorze ślepym (nagranie odpowiedzi, odmowy, zamrożenie raportu) opisuje
`docs/evaluation/mpzp_parcel_funnel_blind_run.md`.

Stan różnic zgłoszonych w pierwszej wersji protokołu (decyzja właściciela 13 z 2026-11-25 zleciła osobne zadanie):

1. **Rozwiązano (MP-01, 2026-11-25).** Manifest przechowuje powód braku (`absences`), warunek (`condition`) i ustalenia
   opisowe (`descriptive`); osobny plik zamrożony razem z manifestem nie jest już potrzebny. MP-03 liczy „poprawny powód
   braku” z tych pól (`metrics.absence_reason` ewaluatora: kryterium ≥ 0,90 i 0 błędnych `not_stated_in_text`).
2. **Rozwiązano.** Dla zbioru ślepego walidator (profile `blind-stage1`, `blind-stage2`) nie używa plików JSON drugiej
   anotacji, tylko arkuszy CSV: `second_annotation.format = blind_sheets/1` zapisuje arkusze A i B, dziennik, opcjonalny arkusz
   osoby C i raport zgodności z `mpzp_blind_agreement.py` (z skrótami SHA-256). Walidator przelicza raport i **całe strefy
   manifestu** z arkuszy i dziennika; manifest, który nie jest ich wynikiem, jest odrzucany.
3. **Rozwiązano.** Profile blind wymagają `second_annotation.sample_ids` = wszystkie próbki (100 %).
4. **Rozwiązano.** `blind-stage1`: ≥ 20 dokumentów, ≥ 10 gmin spoza `previous_corpus.gminas` (lista wykluczeń), 100 % podwójnej
   anotacji, rozstrzygnięcia kompletne i zastosowane. `blind-stage2`: ≥ 60 dokumentów, ≥ 40 gmin, ≥ 10 województw, ≥ 10
   prawdziwych skanów (`ocr_real`), ≥ 5 tabel (`pdf_table`), 100 % podwójnej anotacji. Profile blind nie wymagają kwot formatów
   etapu 1 ani wszystkich sześciu strategii zakresu (dobór losowy). Zamrożenie: `mpzp_corpus_tools.py freeze --profile blind-stage1`.
   **Nadal otwarte:** profile nie sprawdzają progów zgodności z pkt 19.1 (liczy je `mpzp_blind_agreement.py --check` przed
   rozstrzyganiem; wynik jest w zapisanym raporcie), a ślepotę i rejestr otwarć (pkt 17) pilnuje człowiek, nie walidator.

## 17. Zasady ślepoty i rejestr otwarć

Role:

- **koordynator zbioru** — losuje dokumenty, przechowuje zbiór, prowadzi rejestr otwarć; nie zmienia parsera;
- **anotatorzy A i B** — niezależnie anotują 100% zbioru; **osoba rozstrzygająca C** — trzecia osoba;
- **osoby zmieniające silnik** — każdy, kto w okresie obowiązywania zbioru zmienia kod parsera (`legacy`, `v3`,
  `hybrid`), leksykon, prompty modelu, kalibrację lub progi; **także narzędzia automatyczne, które to robią w
  imieniu człowieka** (asystent kodujący, agent) — traktowane tak samo jak ich operator.

Zasady:

1. **Osoby zmieniające silnik nie oglądają dokumentów zbioru ślepego, jego anotacji, raportu zgodności, dziennika
   rozstrzygnięć ani pojedynczych błędów silnika** na tym zbiorze. Wolno im widzieć wyłącznie wyniki zbiorcze
   (liczniki i przedziały po gminach, bez wskazania próbki), i tylko w punktach wydania (pkt 3).
2. **Anotatorzy i osoba rozstrzygająca nie zmieniają silnika** w okresie anotacji i nie oglądają wyników silnika
   na zbiorze. Anotatorzy nie powinni znać tych dokumentów z wcześniejszych prac rozwojowych.
3. **Punkty wydania:** wyniki zbiorcze zbioru ślepego wolno otworzyć najwyżej raz na wydanie parsera (limit ustala
   właściciel; propozycja: 1 otwarcie na wydanie, nie częściej niż co miesiąc).
4. **Rejestr otwarć** (`mpzp_blind_openings_register.csv`): każde otwarcie wpisuje się w chwili otwarcia — data,
   osoba, rola, co zostało otwarte (zbiór dokumentów, pojedyncze dokumenty, anotacje, wyniki zbiorcze, wyniki
   per próbka, lista błędów), zakres, cel, kto zatwierdził, czy wyłącznie zbiorczo oraz które dokumenty przeniesiono
   do rozwojowych. **Otwarcie = każde ujawnienie osobie zmieniającej silnik jakiejkolwiek treści zbioru lub wyniku
   per próbka;** wyniki zbiorcze też są wpisywane (rodzaj „zbiorcze”). Raport z oceny podaje łączną liczbę otwarć.
5. **Każde otwarcie niezbiorcze zmienia status ujawnionych dokumentów na rozwojowe** (`development_round`), a ich
   miejsce zajmuje rotacja (pkt 18). Zbiór, w którym liczba otwarć niezbiorczych przekroczyła limit właściciela,
   przestaje być zbiorem ślepym; raport musi to wprost stwierdzić.
6. **Przechowywanie:** do pierwszego otwarcia tekst dokumentów, arkusze i anotacje zbioru ślepego nie leżą w
   drzewie roboczym osób zmieniających silnik; w repozytorium mogą być tylko skróty (SHA-256 anotacji, dokumentów
   i stron) zapisane przed zamrożeniem. Miejsce przechowania i osobę uruchamiającą ewaluację ustala właściciel
   (pkt 7 checklisty w planie źródeł). Ewaluator uruchamia osoba spoza kręgu zmieniających silnik albo zadanie w
   środowisku, do którego ci ostatni nie mają dostępu do wyników per próbka.
7. **Skrót zamrożenia** zapisuje się przed pierwszym uruchomieniem jakiegokolwiek silnika (pkt 8); kolejność jest
   niezmienna od PV3-02.

## 18. Rotacja zbioru

Co kwartał koordynator losuje 10–15 nowych dokumentów (nowe ziarno zapisane w README korpusu, te same warstwy i
wykluczenia plus dokumenty już użyte), anotuje je tym samym procesem i dołącza do zbioru; równocześnie 10–15
najstarszych (lub ujawnionych w otwarciach) przenosi się do zbiorów rozwojowych. Po rotacji wyniki ze starego
składu nie są porównywalne z nowymi bez ponownego przeliczenia obu wersji silnika na obu składach; raport podaje
wyniki dla składu bieżącego i dla części wspólnej.

## 19. Miary zgodności anotatorów i rozstrzyganie

### 19.1 Miary (przed rozstrzyganiem)

Liczy je `backend/scripts/mpzp_blind_agreement.py` z dwóch niezależnych arkuszy. Jednostką jest para (dokument,
strefa, parametr katalogu); wszystkie liczby raportu mają liczniki i mianowniki.

| Miara | Definicja | Próg MP-01 |
|---|---|---|
| obecność parametru | para „ma wartość” = status `stated`; kappa Cohena z dwóch anotacji | κ ≥ 0,8 |
| wartość | wśród par, w których obaj podali wartość, równe zbiory `normalized_value` (zgodność dokładna) | ≥ 0,95 |
| zakres | alfa Krippendorffa (nominalna) na jednostkach (para, wartość) obecnych u obu; etykieta = operator + zastosowanie + status wymagalności | α ≥ 0,8 |
| warunek | alfa Krippendorffa (nominalna) na tych samych jednostkach; etykieta = `condition_type` | α ≥ 0,8 |
| status (informacyjnie) | kappa Cohena na pięciu statusach — czy zgadzają się co do POWODU braku | brak progu |
| ustalenia opisowe (informacyjnie) | obecność rodzaju ustalenia w strefie | brak progu |

Zasady liczenia:

- Wartość podana tylko przez jedną osobę to rozbieżność **obecności**, nie wchodzi do alfa.
- Brak wiersza oznacza `not_checked`; liczba takich par jest raportowana oddzielnie, bo zawyża zgodność obecności,
  gdy obaj anotatorzy pominęli tę samą parę. Przed liczeniem miar kompletność obu arkuszy (wszystkie 9 parametrów
  dla każdej strefy) sprawdza koordynator.
- Gdy kappa lub alfa jest nieokreślona (brak zmienności w danych), próg uznaje się za spełniony wyłącznie wtedy,
  gdy obserwowana zgodność wynosi 1,0; w pozostałych przypadkach próg jest „nie do oceny” i nie jest zaliczony.
- Miary są liczone na całym zbiorze i raportowane także per format dokumentu i per anotowany etap; przedziały
  (bootstrap po dokumentach) podaje raport pierwszego uruchomienia silników, nie skrypt zgodności.

### 19.2 Procedura

1. **Pilotaż.** Zanim anotatorzy zaczną zbiór właściwy, oboje anotują niezależnie 3–5 dokumentów z **zbioru
   rozwojowego** (bez ujawniania zbioru ślepego); omawiają różnice i, jeśli trzeba, poprawiają protokół. Pilotaż nie
   wchodzi do miar.
2. **Anotacja niezależna** 100% zbioru: A i B pracują na tej samej wersji tekstu (SHA-256 `pages.json`, dla skanów
   ta sama kopia PDF), nie konsultują się i oddają arkusze koordynatorowi, który zapisuje ich skróty SHA-256 w
   README korpusu **przed** liczeniem zgodności.
3. **Zgodność:** `python3 backend/scripts/mpzp_blind_agreement.py --first A.csv --second B.csv --report agreement.json
   --adjudication adjudication_log.csv --check`. Kod wyjścia 1 oznacza, że któryś próg nie został spełniony.
4. **Próg niespełniony:** zgodnie z backlogiem następuje **poprawka protokołu i ponowna anotacja próbki**. Koordynator
   zapisuje przyczynę (które typy rozbieżności dominują), osoba rozstrzygająca proponuje uszczegółowienie
   protokołu (nowa reguła, nowy rodzaj niejednoznaczności, doprecyzowanie statusu), właściciel zatwierdza. Następnie
   oboje anotatorzy anotują ponownie próbkę co najmniej 10 dokumentów (w tym wszystkie z rozbieżnościami
   dominującego typu) bez wglądu we własne wcześniejsze arkusze i miary liczy się od nowa. Wyniki pierwszej i
   kolejnych prób są oba zapisane w README korpusu; nie wolno raportować tylko ostatniej.
5. **Rozstrzyganie** (osoba C; opcjonalnie A i B wspólnie, gdy C zgłosi niemożność rozstrzygnięcia): każdy wiersz
   dziennika dostaje `resolution` (`a`, `b`, `both_acceptable`, `other`), `resolved_by`, `rationale`, `resolved_at`.
   Rozstrzygający widzi oba arkusze i **tekst źródłowy** (dla skanu — obraz strony); nie widzi wyników silnika.
   `both_acceptable` i `other` wymagają uzasadnienia; rozstrzygnięcia `a` i `b` muszą być widoczne w zamrożonych
   anotacjach.
6. **Protokół wzbogacony po rozstrzygnięciu.** Jeżeli co najmniej trzy rozbieżności mają tę samą przyczynę, osoba C
   zapisuje ją jako regułę w tym dokumencie (z datą) i zamyka sprawę ponowną anotacją dotkniętych dokumentów.
7. **Anotacja końcowa** = arkusz po rozstrzygnięciach, jedna wersja na dokument; powstaje poleceniem
   `mpzp_blind_sheets_to_manifest.py` (pkt 16). Zamrożenie wg pkt 8; przed nim
   `evaluate_mpzp_parser.py --validate-only --profile blind-stage1` (etap 2: `blind-stage2`) bez zgłoszonych problemów,
   a zamrożenie: `mpzp_corpus_tools.py freeze --profile blind-stage1`.
8. **Raport pierwszego uruchomienia** (po zamrożeniu): wynik `legacy` i `v3` z przedziałami bootstrap po gminach,
   liczba otwarć zbioru (pkt 17), miary zgodności z pkt 19.1 i wszystkie próby z pkt 19.2.4.

### 19.3 Skład dwuosobowy (decyzja właściciela 2026-12-04, rejestr pkt 25–27)

Zbiór anotują dwie osoby: **A = właściciel**, **B = druga osoba** (wskazana z imienia przed pilotażem, wpis w README
korpusu). **Osobą rozstrzygającą C jest właściciel**, więc rozstrzyga spory, w których sam jest stroną. To odstępstwo
od pkt 17 („C — trzecia osoba”) i od pkt 19.2.5. Raport pierwszego uruchomienia i każdy raport ze zbioru ślepego
podaje je wprost w pierwszym akapicie. Zabezpieczenia (obowiązkowe):

1. **Miary przed rozstrzyganiem bez zmian.** Raport zgodności (pkt 19.2.3) i skróty obu arkuszy są zapisane w README
   korpusu, zanim właściciel zacznie rozstrzygać; progi 19.1 i procedura 19.2.4 obowiązują jak przy trzech osobach.
2. **Uzasadnienie przy każdym rozstrzygnięciu**, także `a` i `b` (nie tylko `both_acceptable` i `other`), z
   odwołaniem do tekstu źródłowego (strona, kotwica). Wiersz bez uzasadnienia konwerter powinien odrzucić — do czasu
   zmiany konwertera sprawdza to koordynator przed zamrożeniem.
3. **Raport stronniczości:** udział rozstrzygnięć `a` / `b` / `both_acceptable` / `other` (licznik i mianownik) w
   raporcie pierwszego uruchomienia. Udział `a` powyżej 0,70 wśród rozbieżności co do wartości jest sygnałem do
   przejrzenia próbki 10 rozstrzygnięć przez osobę B; jej sprzeciw zapisuje się w dzienniku jako `rationale` z
   dopiskiem „sprzeciw B” i sprawa przechodzi na `both_acceptable` albo ponowną anotację.
4. **`both_acceptable`:** wartości A pozostają wymagane, różne wartości B są dopuszczalne (pkt 16, konwersja) —
   bez zmian; przy składzie dwuosobowym oznacza to, że A (właściciel) wyznacza wartość wymaganą. Raport podaje
   liczbę takich rozstrzygnięć.
5. **Ślepota właściciela jako zleceniodawcy zmian.** Pkt 17 zalicza do osób zmieniających silnik także narzędzia
   automatyczne działające w imieniu operatora (asystent kodujący). Właściciel, który zleca asystentowi zmiany parsera,
   jest więc w jednym kręgu z „osobami zmieniającymi silnik”. Dlatego: (a) w okresie anotacji (od pilotażu do
   zamrożenia) nie zleca się zmian parsera, leksykonu, kalibracji ani progów; (b) po zamrożeniu właściciel nie
   przekazuje asystentowi treści dokumentów, anotacji ani pojedynczych błędów zbioru ślepego, a dokumenty i arkusze nie
   trafiają do drzewa roboczego repozytorium (pkt 17.6); (c) ewaluator na zbiorze ślepym uruchamia właściciel poza
   sesją asystenta, a asystent dostaje wyłącznie wyniki zbiorcze w punkcie wydania (pkt 17.3). Właściciel zna
   dokumenty jako anotator — zmiana zlecona „z pamięci” konkretnego dokumentu jest otwarciem niezbiorczym (pkt 17.5)
   i wpisuje się ją do rejestru.
6. **Koordynator** — właściciel albo B; nie może nim być asystent kodujący.

## 20. Ograniczenia części II

- Losowanie operatu opisuje `docs/evaluation/mpzp_corpus_v2_source_plan.md` (pkt 6): wielkość gminy z TERYT jest
  przybliżona, format dokumentu (skan, tabela, HTML) jest znany dopiero po pobraniu, więc kwoty formatów spełnia
  się przesiewem i dolosowaniem, nie samym losowaniem.
- Dwie osoby zgodne ze sobą mogą się mylić tak samo; wysoka zgodność mierzy jednoznaczność protokołu, nie
  poprawność. Dlatego rozstrzyga trzecia osoba i dlatego raport podaje także wartości bez progu (status, opisowe).
- Progi (κ ≥ 0,8, zgodność wartości ≥ 0,95, α ≥ 0,8) są umowne. Przy kilkudziesięciu dokumentach i kilkuset
  parach przedziały ufności samych miar zgodności są szerokie; ich spełnienie nie dowodzi jakości na poziomie progu.
- Skan anotuje się z obrazu strony; wynik zależy od czytelności źródła i wersji OCR używanej w potoku.
