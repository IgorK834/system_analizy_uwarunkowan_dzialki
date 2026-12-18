# ADR-040: Poziomy komunikatów, grupowanie ostrzeżeń i deduplikacja źródeł

Status: przyjęty (#329, AU-303, 2026-12-17)

## Kontekst

Audyt działki `23/8` pokazał dziewięć ostrzeżeń (sześć o tej samej treści „wymaga ręcznej weryfikacji”), poziom „BŁĄD” dla
stanów informacyjnych (`OUZ_DATA_UNAVAILABLE`, `POG_SCENARIO_UNKNOWN`), to samo źródło dwa razy i „Pewność 100% (wysoka)”
obok wymogu weryfikacji.

## Decyzja

1. **Semantyka poziomów** (`WarningMessage.severity`): `info` — stan do wiadomości (w tym brak danych w źródle, który nie
   jest awarią); `warning` — wynik częściowy albo wymagający uwagi; `error` — wyłącznie awaria źródła lub systemu (wynik
   sekcji nieustalony). Brak danych nie jest `error` i nie oznacza braku ograniczeń; status sekcji (`available|no_match|
   no_coverage|unavailable|unknown`) pozostaje rozłączny i nie zależy od poziomu komunikatu. Opis jest w słowniku
   (`warning_severity_help`), a etykiety poziomów w kategorii `warning_severity` („Błąd źródła lub systemu”).
2. **Przemapowanie:** `OUZ_DATA_UNAVAILABLE` → `info`, `OUZ_GEOMETRY_UNAVAILABLE`, `POG_SCENARIO_UNKNOWN`,
   `POG_VECTOR_DATA_REQUIRED` → `warning`. Błędne progi/geometria działki (`OUZ_INVALID_*`, `POG_INVALID_PARCEL_GEOMETRY`)
   zostają `error`. Tabela `SEVERITY_CAPS` obniża te kody także przy odczycie zapisów sprzed zmiany.
3. **Grupowanie:** ostrzeżenia o tej samej treści (po usunięciu prefiksu reguły, wielkości liter, nadmiarowych spacji i
   kropki końcowej) są jednym wpisem; `codes` niesie wszystkie kody (logika sprawdza `codes`, nie tylko `code`),
   `sections` — sekcje w kolejności pierwszego wystąpienia, a poziom to najwyższy z grupy. Reguła działa w konstruktorze
   `AnalyzeResponse` (nowa analiza, wznowienie, odczyt zapisu), więc UI, PDF, eksport i podsumowanie widzą tę samą listę.
4. **Źródła:** deduplikacja po `source_id` (bez niego po nazwie) + `data_release_id` (+ wersja aktu). Wspólny wpis przyjmuje
   gorszą ocenę (najniższa pewność, flaga weryfikacji, gdy ustawiona choć raz).
5. **Jedna metryka pewności:** „Pewność danych źródła” (0–100%) ocenia wiarygodność odpowiedzi źródła, nie wniosku
   prawnego. Opis słowny pochodzi z kategorii `confidence_band`; gdy wynik wymaga weryfikacji, zamiast pasma pokazujemy
   „wymaga weryfikacji”, więc „wysoka” nigdy nie stoi obok wymogu weryfikacji. Opis metryki jest w UI (podpowiedź i sekcja
   „Źródła”) oraz w PDF (pod tabelą źródeł).
6. **Dwie implementacje, jedna reguła:** `app/schemas/warning_consolidation.py` i `frontend/lib/warnings.ts` są sprawdzane
   na tych samych przypadkach z `shared/warnings-parity.json`; podsumowanie (karta i PDF) używa tego samego grupowania.

## Konsekwencje

* `WarningMessage` ma nowe pola `codes` i `sections`; `WARNINGS_RESULT_SCHEMA_VERSION` 1.0 wchodzi do
  `RESULT_CONTRACT_VERSION` (`…+warnings-v1.0`), więc cache sprzed zmiany jest chybieniem.
* Kod w warstwie aplikacji nie może zakładać, że `code` jest jedynym kodem wpisu.
* Zgrupowany wpis ma `source_name` pierwszej sekcji; pełna lista jest w `sections`.
