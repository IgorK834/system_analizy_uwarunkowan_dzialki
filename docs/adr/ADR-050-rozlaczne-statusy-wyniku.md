# ADR-050 — Rozłączne statusy wyniku: `available` / `no_match` / `no_coverage` / `unavailable` / `unknown`, brak danych różny od braku ograniczenia, `null` różny od `0`

Status: **Zaakceptowany** 2026-12-20 (Task 8.4, issue #250). Zbiera w jednym miejscu regułę rozproszoną w ADR-002, ADR-011, ADR-016, ADR-020, ADR-022, ADR-025 i ADR-044; nie zmienia kontraktu.
Powiązane: [ADR-002](ADR-002-pog-legal-status-and-coverage.md), [ADR-011](ADR-011-section-quality-matrix-and-audit-package.md), [ADR-020](ADR-020-mpzp-acts-ru-channel-precedence-and-state.md),
[ADR-022](ADR-022-definicja-complete-i-status-naglowkowy.md), [ADR-035](ADR-035-kontrakt-stanu-parametrow-i-ustalen-opisowych-mpzp.md), [ADR-055](ADR-055-fakt-heurystyka-przyblizenie-techniczne.md).

## Kontekst

Pusta lista z usługi może znaczyć: „sprawdzono i nic tam nie ma”, „usługa nie obejmuje tego obszaru”, „usługa nie odpowiedziała” albo „odpowiedź była niezgodna z kontraktem”. Pokazanie któregokolwiek
z trzech ostatnich przypadków jako „brak ograniczeń” jest błędem merytorycznym i prawnym. Podobnie `0` (zmierzone zero) i `null` (nie ustalono) muszą być rozróżnialne od API po PDF.

## Decyzje

1. **Pięć rozłącznych statusów wyniku źródła** używanych przez discovery MPZP, kanały RU/KIMPZP i konteksty dodatkowe: `available`, `no_match`, `no_coverage`, `unavailable`, `unknown`
   (`MpzpDiscoveryStatus` w `backend/app/schemas/analyze.py`; kontrakt kontekstów w `backend/app/modules/analysis/application/additional.py`, `egib.py`, `market.py`, `permits.py`, `powerlines.py`).
   * `available` — źródło zwróciło wynik zgodny z kontraktem; pusty wynik w pokrytym obszarze jest sprawdzonym zerem (np. brak budynków: `backend/app/modules/analysis/application/buildings.py`).
   * `no_match` — **wszystkie** wymagane warstwy zostały sprawdzone i nic nie znaleziono; nigdy przy błędzie źródła. Gdy zasięg wyszukiwania jest ograniczony (promień linii energetycznych, bufor poza wydaniem BDOT10k),
     wynik nie jest dowodem braku obiektów i ma to w kodzie powodu (`SEARCH_RADIUS_EXHAUSTED`, ADR-044).
   * `no_coverage` — źródło potwierdziło brak danych dla obszaru (poza zasięgiem NMT, powiat bez GESUT); to nie błąd i nie dowód braku ograniczeń.
   * `unavailable` — próba nie powiodła się (limit czasu, HTTP, odpowiedź niezgodna z kontraktem); wynik nieznany.
   * `unknown` — brak zapisanego wyniku albo niemożliwe rozstrzygnięcie.
2. **Status sekcji w macierzy jakości** ma osiem wartości (`available`, `partial`, `no_coverage`, `unavailable`, `error`, `unknown`, `out_of_scope`, `awaiting_input`) i niezależną od niego świeżość
   (`fresh`/`stale`/`unknown`) oraz redystrybucję (`backend/app/shared/data_quality.py`, ADR-011). Opis każdej wartości po polsku jest w `QUALITY_STATUS_DESCRIPTIONS_PL`; etykiety UI/PDF pochodzą ze wspólnego słownika (`backend/app/shared/labels.py`).
3. **POG ma trzy niezależne osie**: status prawny, pokrycie danymi i dostępność (`LegalStatus`, `CoverageStatus`, `DataAvailability` w `backend/app/shared/planning_status.py`, ADR-002). Awaria źródła daje `unknown`
   albo ostatnią potwierdzoną wartość z datą i dostępnością `stale`; dostępność nie zastępuje statusu prawnego.
4. **`complete` oznacza „wszystkie sekcje w zakresie sprawdzone”**, a nie „nie znaleziono ograniczeń” (ADR-022, `backend/app/services/completeness.py`).
5. **`null` ≠ `0`.** Parametry MPZP, pola raportu i statystyki niosą `null` dla „nie określono”; `0` jest wartością. Raport pokazuje „nie określono”, nie `0` (`backend/app/services/report.py`, ADR-035 dla stanu każdego parametru).
6. **Provenance także dla wyniku niepełnego i nieudanego.** Próba pobrania zapisuje się w rejestrze źródeł nawet przy `unavailable` (ADR-051; `backend/app/services/persistence.py`, `collect_source_records`).
7. **Awaria nigdy nie jest utrwalana jako poprawny pusty wynik**: po powrocie usługi `force_refresh` daje dane, a trafienie w cache nie „leczy” błędu (macierz wstrzykiwania awarii).

## Alternatywy

* **Jeden status „brak” albo `null`/pusta lista.** Odrzucone: gubi różnicę między sprawdzonym zerem a brakiem wiedzy; użytkownik mógłby uznać obszar za wolny od ograniczeń.
* **Wyjątki zamiast statusów.** Odrzucone: analiza ma być częściowo użyteczna (pozostałe sekcje odpowiadają), a wynik niepełny musi zostać zapisany z provenance.

## Konsekwencje i ograniczenia

* Każda nowa sekcja musi zdefiniować wszystkie pięć stanów i ich mapowanie na status macierzy; test macierzy awarii (`backend/tests/failure_matrix.py`) wymusza, by awaria nie dawała `no_match`/`available`.
* Aliasy historyczne (`adopted`, `not_available`, `complete` dla pokrycia) są obsługiwane tylko dla odczytu starych snapshotów (`backend/app/shared/planning_status.py`).
* Nie wszystkie sekcje używają dokładnie tego samego zbioru: sekcje statyczne (np. geometria) nie mają `no_match`. Zakres pól pokazuje `docs/report/field-mapping.md`.

## Dowody (kod i testy)

* Kod: `backend/app/shared/data_quality.py`, `backend/app/shared/planning_status.py`, `backend/app/services/section_quality.py`, `backend/app/services/completeness.py`, `backend/app/schemas/analyze.py`.
* Testy: `backend/tests/test_failure_injection_analyze.py` (awaria źródła nigdy nie daje `no_match`/`available`; kontrole: pusta odpowiedź daje `no_match`), `backend/tests/failure_matrix.py`,
  `backend/tests/test_data_quality.py`, `backend/tests/test_section_quality.py`, `backend/tests/test_planning_status.py`, `backend/tests/test_completeness.py`, `backend/tests/test_mpzp_status_contract.py`,
  `backend/tests/test_report_model_reading.py` (zero i `null` rozdzielone w tabelach i PDF), `backend/tests/test_report_bdot.py`, `backend/tests/test_power_lines_context.py`.
