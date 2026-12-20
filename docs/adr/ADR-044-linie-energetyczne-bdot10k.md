# ADR-044 — Linie energetyczne z BDOT10k: kontekst informacyjny z pasami orientacyjnymi, poza macierzą jakości

Status: przyjęta. Decyzje techniczne 2026-12-19 (Task 24.14, issue #391); wartości wcześniej oznaczone „Proponowany” (promień 200 m, pasy orientacyjne 7,5/18/32 m, tylko linie eksploatowane, sekcja poza macierzą jakości, ostrzeżenie także przy braku linii w promieniu) zatwierdzone przez właściciela produktu 2026-12-20.
Powiązane: [ADR-025](ADR-025-bdot10k-droga-i-zabudowa-sasiednia.md) (wydania powiatowe, statusy rozłączne), [ADR-011](ADR-011-section-quality-matrix-and-audit-package.md) (macierz jakości, pakiet audytowy).

## Decyzje

1. **Źródło:** klasa `OT_SULN_L`/`bdot_powerlines` z wydania powiatowego BDOT10k (ta sama paczka co droga i budynki; bez nowych zależności i bez migracji bazy). Wynik jest zapisywany w `analyses.optional_contexts` (JSONB).
2. **Pomiar:** odległość od poligonu działki do **osi linii** (EPSG:2180, `ST_Distance`), promień **200 m** (Proponowany), limit kandydatów 100 (przekroczenie = `lines_truncated`). Oś jest przycinana do bufora promienia, a lista jest sortowana odległością, potem identyfikatorem.
3. **Statusy rozłączne:** `available | no_match | no_coverage | unavailable | unknown`. `no_match` nie dowodzi braku linii; brak pokrycia BDOT lub wydanie bez klasy linii (`POWER_LINES_NOT_IMPORTED`) to `no_coverage`, nigdy „brak linii”. `null` ≠ 0 m.
4. **Linie nieeksploatowane** (kategoria istnienia inna niż „eksploatowany”) są wyłączone, jak w przypadku dróg (Proponowany).
5. **Pas orientacyjny** na klasę napięcia (BDOT10k nie podaje napięcia znamionowego): średnie ±7,5 m, wysokie ±18 m, najwyższe ±32 m od osi; klasa nieustalona nie ma pasa (`null`). Każda postać wyniku niesie zastrzeżenie „orientacyjne, nie zastępują uzgodnień z operatorem sieci” (Proponowany: wartości pasów).
6. **Poza macierzą jakości i miarą kompletności** (jak konteksty P2): sekcja informacyjna; pozostawienie poza macierzą zatwierdzone przez właściciela 2026-12-20.
7. **Kontrakt:** `OPTIONAL_CONTEXTS_SCHEMA_VERSION` 1.3, `POWER_LINES_RESULT_SCHEMA_VERSION` 1.0, segment `+powerlines-v1.0` w `RESULT_CONTRACT_VERSION`, `AUDIT_EXPORTER_VERSION` 1.9.0 (warstwa `layers/power_lines.geojson`), nowe etykiety w `shared/labels.pl.json`. Flaga `POWER_LINES_ENABLED` (domyślnie włączona).
8. **Raport i mapa:** sekcja „Linie energetyczne” (tabele 7.6–7.7) w PDF, warstwa na mapie 5, przełącznik warstwy w UI (wyłączony z przyczyną, gdy brak geometrii).

## Ograniczenia

Rzeczywiste działki korpusu i E2E (Kraków) leżą ponad kilometr od linii, więc rendering linii w E2E sprawdza jawnie oznaczony przypadek wstrzyknięty; dane źródłowe testuje niezależny pomiar w `backend/tests/test_power_lines_integration.py`.
