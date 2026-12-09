# ADR-035 — Kontrakt API MPZP: stan każdego parametru, ustalenia opisowe, wiele wartości z warunkami

Status: przyjęta 2026-11-24 (MP-03). Powiązane: [ADR-004](ADR-004-mpzp-vector-zones-and-parameter-evidence.md) (strefy wektorowe i evidence parametrów),
[ADR-013](ADR-013-mpzp-quantity-engine-conditions-calibration.md) (silnik ilości, warunki wartości, katalog parametrów),
[ADR-021](ADR-021-mpzp-zone-section-detection.md) (sekcje stref, jawne powody braku sekcji),
badanie: [mpzp-parser-improvement-report.md](../research/mpzp-parser-improvement-report.md) (A.4, B.4), zadanie: [mpzp-parser-backlog.md](../research/mpzp-parser-backlog.md) (MP-03).

## Kontekst

Dla planów opisowych (Kraków „Stare Miasto”, uchwała XII/131/11: strefy `MW/U.4`, `KP.1`, `ZP.4`, `U.9`) użytkownik widział puste pola liczbowe bez wyjaśnienia, a ustalenia opisowe
(przeznaczenie, zakaz, dopuszczenie) trafiały do jednego ostrzeżenia `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT`. Badanie (A.4) obaliło hipotezę, że parser gubi liczby: plan reguluje zabudowę
opisowo, więc brak liczb jest cechą aktu. Wada produktu jest inna — kontrakt nie umie powiedzieć **dlaczego** wartości nie ma i **co** uchwała ustala zamiast liczb. Dodatkowo kontrakt płaski
(jedno pole na parametr) nie pokazuje więcej niż jednej wartości, a spłaszczenie do jednej liczby (min./maks.) byłoby błędem merytorycznym; warunek nie jest konfliktem (ADR-013).

## Decyzje

1. **Stan pary (strefa, parametr).** Strefa w odpowiedzi niesie `parameter_statuses[]`: dla każdego z dziewięciu parametrów katalogu (ADR-013: `max_building_height_m`, `max_storeys`,
   `max_building_coverage_percent`, `min_biologically_active_percent`, `min_intensity`, `max_intensity`, `roof_angle_min_deg`, `roof_angle_max_deg`, `setback_m`) oraz dla każdego innego parametru
   liczbowego, który parser zwrócił (np. `parking_minimum`). Pola wpisu: `parameter`, `api_field` (odpowiednik w polu płaskim), `status`, `reason_code`, `reason` (tekst po polsku),
   `values[]`, `basis_quote`/`basis_page_number`, `references_followed`, `manual_review_required`. Statusy:

   | Status | Znaczenie | Kiedy nadawany (z tego, co zwraca parser) |
   |---|---|---|
   | `stated` | uchwała podaje wartość | co najmniej jedna wartość deterministyczna o zakresie innym niż `fallback`, bez sprzeczności; gdy każda wartość ma warunek — `reason_code = CONDITIONAL_VALUES_ONLY` (jest ustalenie, nie ma jednej wartości dla strefy) |
   | `not_stated_in_text` | sekcja strefy znaleziona i przeczytana, parametru w niej nie ma | zob. warunki niżej; `reason_code = NOT_IN_ZONE_SECTION_TEXT`, `basis_quote` i `basis_page_number` = ustalenie z sekcji strefy dowodzące, że sekcję przeczytano |
   | `on_drawing` | tekst odsyła do rysunku planu | od MP-11: parametr bez wartości, którego rzeczownik stoi w klauzuli z odwołaniem do rysunku planu (`reason_code = ON_DRAWING_REFERENCE`, `basis_quote` = cytat odwołania); wymaga `reference_check` parsera (tryb `v3`/`hybrid`) |
   | `unresolved` | wartość albo sekcja jest, ale nie wiadomo, czy dotyczy strefy | sprzeczność (`VALUE_CONFLICT`), wartość wyłącznie z modelu językowego (`AI_CANDIDATE_UNVERIFIED`), wartość o zakresie `fallback` (`SCOPE_UNRESOLVED`), brak wartości przy niejednoznacznej sekcji (`SECTION_UNCERTAIN`: `ZONE_SECTION_AMBIGUOUS`, `ZONE_SCOPE_AMBIGUOUS`, `ZONE_SCOPE_MULTIPLE_SECTIONS`, `ZONE_SYMBOL_NEAR_MATCH`, `ZONE_SYMBOL_OCR_MATCH`) |
   | `not_checked` | sekcji nie przeczytano | `SCANNED_NO_OCR`, `ZONE_NOT_IN_DOCUMENT`, `ZONE_SECTION_NOT_FOUND`, `DOCUMENT_UNREADABLE` (OCR niedostępny/nieudany), `DOCUMENT_TOO_EXPENSIVE` (limit stron, pikseli, czasu, CPU lub pamięci albo pełna kolejka OCR — AU-408), `OCR_TEXT_UNVERIFIED` (tekst z OCR), `DOCUMENT_UNAVAILABLE` (dokument niepobrany lub nieprzypięty), `SECTION_NOT_READ` (parser nie zwrócił żadnego ustalenia z sekcji strefy) |

   **Reguła `not_stated_in_text`** (tylko gdy spełnione wszystkie): parser zwrócił co najmniej jedno deterministyczne ustalenie z sekcji strefy (zakres `zone_section`, w trybie `legacy` bez zakresu); strefa nie ma
   ostrzeżeń o braku albo niejednoznaczności sekcji; dokument nie ma ostrzeżeń o nieczytelności (`OCR_FAILED`, `NEEDS_OCR`, `DOCUMENT_TOO_EXPENSIVE`); tekst nie pochodzi z OCR. Przy każdej wątpliwości status to `not_checked` albo `unresolved`.
   Wartość z modelu językowego ani wartość spoza sekcji strefy nie dowodzą przeczytania sekcji.

   **Ograniczenie nazwy `not_stated_in_text`.** Backlog definiuje ten status także jako „przepisy, do których odsyła sekcja, przeczytane”. Parser nie rozwiązuje odwołań (§, ust., pkt, rysunek), więc kontrakt mówi to wprost:
   `references_followed = false`, a `reason` stwierdza, że uchwała może ustalać parametr gdzie indziej. Status znaczy „w przeczytanej sekcji strefy (i klauzulach przypisanych jej przez rozstrzyganie zakresu) wartości nie ma”,
   nie „uchwała jej nie ustala”.

2. **Ustalenia opisowe.** Strefa niesie `descriptive_provisions[]` zamiast ostrzeżenia `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT`: `kind` (`primary_use`, `supplementary_use`, `prohibition`, `permission`, `environmental_restriction`,
   `parking_requirement_descriptive`, `roof_geometry`, `large_retail_restriction`), `text`, `quote` (cytat z uchwały), `page_number`, `legal_unit_id`, `conditions`, `scope_kind`, `manual_review_required`, `review_status`, `parameter_index`
   (wskazuje pełny dowód w `parameters`). Nakaz nie ma osobnego rodzaju — parser zwraca go dziś tylko jako `environmental_restriction`. Ostrzeżenie `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT` **nie jest już emitowane** (ścieżki: orchestrator, wznowienie
   analizy); parametry bez płaskiego odpowiednika zostają w `parameters` jak dotąd.

3. **Wiele wartości z warunkami.** `values[]` zawiera każdą wartość osobno: `value`, `unit`, `raw_value`, `quote`, `page_number`, `conditions[]` (rodzaj, etykieta, cytat), `value_kind` (`unconditional`/`conditional`/`conflict`), `scope_kind`,
   `manual_review_required`, `review_status`, `parameter_index`. **Warunek ≠ konflikt**: wartości z różnymi warunkami są równorzędne (status `stated`); konflikt (ta sama przesłanka, różne wartości) daje `unresolved` ze wszystkimi kandydatami.
   Nigdzie nie wybieramy minimum/maksimum ani pierwszej wartości.

4. **Zgodność wsteczna i wersjonowanie.** Pola płaskie (`max_building_height_m`, `max_floors`, …) i `parameters[]` zostają bez zmian co do nazw, znaczenia i reguł wypełniania (ADR-004, ADR-013: pole płaskie tylko przy jednej wartości
   bezwarunkowej). Nowe pola (`contract_version`, `parameter_statuses`, `descriptive_provisions`) są **dodatkowe** i pomijane w JSON, gdy strefa ich nie niesie; zamrożone artefakty regresji parsera
   (strefy zmapowane wprost z parsera) pozostają bajtowo takie same. `contract_version` strefy = `1.0`; `MPZP_RESULT_SCHEMA_VERSION` 3.0 → **3.1** (zapis 3.0 nie jest trafieniem cache; migawki zapisane przed zmianą
   nie mają nowych pól i klient traktuje ich brak jak „odpowiedź sprzed kontraktu”). **Okres przejściowy:** klienci mogą przez co najmniej jedno wydanie korzystać wyłącznie z pól płaskich i `parameters`; usunięcie lub zmiana znaczenia pól
   płaskich wymaga nowej wersji głównej schematu wyniku i osobnej decyzji. Frontend i raport PDF pokazują nowe pola, gdy są, i działają jak dotąd, gdy ich brak.

5. **Gdzie liczony jest stan.** Moduł `app/services/mpzp_contract.py` (warstwa mapowania, nie parser) wyprowadza stan z wyniku parsera: parametrów strefy (`scope_kind`, wartości, warunki, `review_status`, `extraction_method`)
   i ostrzeżeń z kodem strefy lub dokumentu. Wywołują go orchestrator (strefy wektorowe i kandydaci discovery), wznowienie analizy (strefa ręczna) i — przez zapisany snapshot strefy — odczyt historyczny. Strefy bez odczytu uchwały
   (dokument niepobrany: `MPZP_ACT_DOCUMENT_MISSING`, `MPZP_DOCUMENT_UNAVAILABLE`, brak przypiętej kopii) dostają `not_checked` z powodem zamiast samych `null`. Dla stref z kandydata discovery i z symbolu ręcznego każdy stan jest dodatkowo
   oznaczony `manual_review_required` (symbol nie ma potwierdzenia wektorem).

6. **Frontend i PDF.** Karta strefy pokazuje listę ustaleń opisowych (rodzaj, treść, cytat, strona, oznaczenie „spoza sekcji strefy” i „wymaga weryfikacji”) oraz tabelę stanu parametrów z powodem i — dla `not_stated_in_text` —
   cytatem dowodzącym przeczytania sekcji; kilka wartości z warunkami to osobne pozycje. Raport PDF: pod pustym polem parametru w Tabeli 3.2 stoi status i powód, ustalenia opisowe mają wiersze „Ustalenie opisowe uchwały: …” z odsyłaczem
   `[E#]` do cytatu w Tabeli 3.3, a nota pod tabelą wyjaśnia, że „nie podano w tekście sekcji” nie jest brakiem ustalenia w całej uchwale. Nowe pola mają wpisy w `docs/report/field-mapping.md` (generowany).

## Rozważone alternatywy

- **Jeden status zbiorczy strefy zamiast stanu per parametr** — odrzucone: nie odróżnia „nie ma liczb” od „nie przeczytano sekcji”, a kryterium MP-03 liczy poprawny powód per para.
- **Zastąpienie pól płaskich listą wartości** — odrzucone: łamie klientów; kontrakt addytywny z okresem przejściowym jest tańszy i odwracalny.
- **Wnioskowanie `on_drawing` z fraz w cytatach (np. „zgodnie z rysunkiem planu”) w warstwie mapowania** — odrzucone: to parsowanie poza parserem, bez miary jakości i bez zbioru ślepego; ryzyko udawania rozstrzygnięcia (B.4).
- **`not_stated_in_text` przy dowolnej strefie z pustym wynikiem** — odrzucone: pusta lista może znaczyć zarówno brak zapisu, jak i niewykrytą sekcję; bez dowodu przeczytania sekcji status to `not_checked` (`SECTION_NOT_READ`).
- **Status `unresolved` dla każdej strefy z `ZONE_SECTION_AMBIGUOUS` także przy obecnej wartości** — odrzucone: wartość z niejednoznacznej sekcji zachowuje dotychczasowe oznaczenie ręcznej weryfikacji; `unresolved` dotyczy braku wartości przy niejednoznacznej sekcji.

## Konsekwencje

- Dla czterech stref planu „Stare Miasto” (`MW/U.4`, `KP.1`, `ZP.4`, `U.9`) tryb `v3` zwraca ustalenia opisowe z cytatami i stronami oraz dla wszystkich dziewięciu parametrów katalogu `not_stated_in_text` z dowodem przeczytania sekcji;
  tryb `legacy` (dziś domyślny) zwraca `unresolved`/`SECTION_UNCERTAIN` dla `KP.1` i `U.9` (parser zgłasza `ZONE_SECTION_AMBIGUOUS` i dołącza ustalenia z innych stron), a `not_stated_in_text` dla `MW/U.4` i `ZP.4`.
  Test regresji: `backend/tests/test_mpzp_contract.py`, `backend/tests/test_analysis_orchestrator.py` (przebieg przez `run_analysis`).
- Ostrzeżenie `MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT` znika z odpowiedzi; archiwalne raporty smoke w `docs/evaluation/results/` go zawierają i nie są przepisywane.
- Mierzalność kryteriów MP-03 na zbiorze ślepym (≥ 0,90 poprawnych powodów; 0 przypadków `not_stated_in_text`, gdy anotacja zawiera wartość) wymaga adnotacji „powodu braku” z MP-01. Do tego czasu pokrycie jest sprawdzone na korpusie
  `mpzp_live` (adnotacje przygotowane przez asystenta AI, bez niezależnego przeglądu człowieka) i testach jednostkowych każdego statusu.

## Zależności od parsera (poza zakresem MP-03)

Parser nie zwraca informacji, które kontrakt chciałby wykorzystać; nie dodano ich do parsera (obszar MP-04 i dalszych zadań):

1. **Flaga „sekcja strefy znaleziona i przeczytana”** — dziś wnioskowana pośrednio (istnieje ustalenie z sekcji strefy i brak ostrzeżeń). Strefa z sekcją, w której parser nic nie rozpoznał, dostaje `not_checked`/`SECTION_NOT_READ`, nie `not_stated_in_text`.
   Jawna flaga (z zakresem stron sekcji) pozwoliłaby poprawnie nadawać `not_stated_in_text` także takim strefom i podawać cytat nagłówka sekcji jako dowód.
2. **Odwołania i rysunek** (MP-09 klauzule resztowe, MP-11 graf odwołań §/ust./pkt/lit.): bez nich `references_followed` jest zawsze `false`, a `on_drawing` nie jest nadawany.
3. **Rodzaj „nakaz”** jako osobne ustalenie opisowe (dziś tylko `environmental_restriction`).
4. **Zakres wartości w trybie `legacy`** — brak `scope_kind` uniemożliwia odróżnienie wartości z sekcji od wartości z listy ogólnej; stąd ostrożne `unresolved` przy `ZONE_SECTION_AMBIGUOUS`. Przełączenie domyślnego trybu na `v3` (MP-13) usunie to ograniczenie.
5. **Przypisanie ostrzeżeń do strefy** — ostrzeżenia całego dokumentu (OCR) i ostrzeżenia strefy są rozróżniane po `zone_symbol`; symbol `UNKNOWN` traktowany jest jako ostrzeżenie dokumentu.

## Dopisek MP-11 (2026-11-24): `on_drawing` i `references_followed`

Parser trybu blokowego zwraca `reference_check` strefy (ADR-021, aneks MP-11), a kontrakt nadaje stany dokładnie według niego (bez `reference_check` — tryb `legacy`, strefa bez sekcji — stan jak przed MP-11):

- `references_followed = true` tylko gdy `reference_check` istnieje i `unresolved = 0` (brak celu, kilka kandydatów, limit pracy). Pętla i głębokość 3 nie unieważniają stwierdzenia (cel zawiera już przeczytany tekst; głębokość 2 jest granicą z założenia).
- `not_stated_in_text` przy `references_followed = true` ma `reason_code = NOT_IN_SECTION_OR_REFERENCED_TEXT`: „nie ma w sekcji ani w przepisach, do których odsyła”; przy `false` zostaje `NOT_IN_ZONE_SECTION_TEXT` z zastrzeżeniem.
- `on_drawing`: patrz tabela. Wartość podana w tekście ma pierwszeństwo (`stated`).
- Odwołanie nierozwiązane z głębokości 1 (z głębszej — gdy jego klauzula nazywa parametr) zamienia brak wartości w `unresolved` / `REFERENCE_NOT_RESOLVED` z cytatem odwołania.
- Wartości przez odwołanie niosą `values[].via_reference` (rola `value_at_target` / `scope_of_value` / `exception`, cytaty i strony obu miejsc). Pole opcjonalne, pomijane w JSON, gdy puste; `MPZP_RESULT_SCHEMA_VERSION` nie zmieniono w tym zadaniu.

Punkt 2 listy „Zależności od parsera” jest zrealizowany dla odwołań §/ust./pkt/lit. i rysunku; klauzule resztowe — MP-09.
