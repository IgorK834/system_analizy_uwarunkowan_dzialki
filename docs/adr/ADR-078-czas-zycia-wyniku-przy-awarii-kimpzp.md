# ADR-078 — Czas życia wyniku w pamięci podręcznej przy awarii KIMPZP

Status: przyjęta 2026-12-28 (decyzja właściciela). Powiązane: [ADR-022](ADR-022-definicja-complete-i-status-naglowkowy.md),
[ADR-050](ADR-050-rozlaczne-statusy-wyniku.md).

## Problem

Czas życia wyniku zależał wyłącznie od statusu: `complete` przez `ANALYSIS_CACHE_MAX_AGE_DAYS` dni (domyślnie 7),
`partial` przez 15 minut. `complete` jest możliwy mimo awarii KIMPZP, gdy MPZP ustalono innym kanałem (akt z Rejestru
Urbanistycznego, wektor lokalny). Wynik z niepełną listą aktów był wtedy podawany przez 7 dni po powrocie usługi.

## Decyzja

* Wynik `complete`, którego sekcja `mpzp_discovery` ma w `reason_codes` któryś z kodów
  `KIMPZP_OUTAGE_REASON_CODES` (`KIMPZP_SERVICE_ERROR`, `KIMPZP_PARTIAL_SERVICE_ERROR`,
  `KIMPZP_NATIONAL_SERVICE_ERROR`, `KIMPZP_MUNICIPAL_SERVICE_ERROR`), żyje tak krótko jak `partial` (ta sama stała,
  15 minut, liczona od `analyzed_at`). Obejmuje to błąd części punktów albo jednej z kilku usług gminnych.
* Decydują wyłącznie kody powodów, nigdy treść ostrzeżeń. Odpowiedź pusta albo nierozpoznana, „brak wyniku” i brak
  usługi dla obszaru nie są awarią i nie skracają czasu.
* Status, reguła kompletności (`completeness/1.8`), kontrakt odpowiedzi i sygnatura cache bez zmian. Czas jest liczony
  przy odczycie, więc migracja danych nie jest potrzebna: reguła obejmuje także zapisane wcześniej analizy.

## Konsekwencje

* Po wygaśnięciu wyniku z awarią może zostać podany starszy, jeszcze świeży wynik `complete` bez awarii (tak jak dotąd
  przy nowszym `partial`).
* Działka w gminie z trwale zepsutą usługą jest liczona od nowa najwyżej co 15 minut.
* Awarie innych źródeł, które nie zmieniają statusu na `partial` (np. Rejestr Urbanistyczny przy strefie z innego
  kanału, usługa planów miasta z ADR-076, sekcje poza macierzą kompletności), nadal dają zwykły czas. To osobna decyzja.
