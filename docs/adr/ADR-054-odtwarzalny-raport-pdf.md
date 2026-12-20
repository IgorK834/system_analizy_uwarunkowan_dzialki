# ADR-054 — Odtwarzalny raport PDF: z zapisanego snapshotu, offline, deterministyczny, z oznaczeniem pochodzenia wartości

Status: **Zaakceptowany** 2026-12-20 (Task 8.4, issue #250). Zbiera zasady z ADR-010, ADR-011, ADR-039, ADR-046 i ADR-047 w jedną regułę odtwarzalności; bez zmian kodu.
Powiązane: [ADR-010](ADR-010-report-v2-and-deterministic-maps.md), [ADR-011](ADR-011-section-quality-matrix-and-audit-package.md), [ADR-039](ADR-039-raport-pdf-v3-zalacznik-techniczny-i-podklad-map.md),
[ADR-046](ADR-046-licencja-pymupdf-agpl.md), [ADR-047](ADR-047-dostawca-kafli-podkladowych-i-polityka-osm.md), [ADR-051](ADR-051-wydania-danych-i-provenance.md), [ADR-055](ADR-055-fakt-heurystyka-przyblizenie-techniczne.md).

## Kontekst

Raport PDF jest dokumentem, do którego użytkownik wraca i który może posłużyć jako załącznik do pracy. Jeśli ponowne pobranie „tego samego” raportu odpytywałoby usługi zewnętrzne, zmieniało mapy albo
wartości, nie byłby dowodem. PDF generowany z danych „na żywo” byłby też zależny od dostępności sieci i od zegara.

## Decyzje

1. **Raport jest funkcją zapisanego snapshotu.** `GET /report/{id}` i `GET /report/{id}/annex` budują dokument wyłącznie z `build_analyze_response_from_analysis` i zamrożonego snapshotu map
   (`analyses.report_map_snapshot`); nie uruchamiają analizy ani nie odpytują usług domenowych (`backend/app/routers/report.py`, `backend/app/services/report.py`). Ten sam token dostępu co przy permalinku,
   `Cache-Control: private, no-store`.
2. **Mapy powstają lokalnie, ze snapshotu.** Specyfikacja map (kadr metryczny EPSG:2180, tryb, style, wydania) jest zamrażana przy zapisie analizy (`freeze_report_map_snapshot`, `backend/app/services/persistence.py`);
   błąd zamrożenia nie cofa zapisu analizy — raport jawnie oznacza brak map (`backend/tests/test_report_pdf.py`). Podkład ortofotomapy jest artefaktem snapshotu pobranym raz przy zapisie, razem z SHA-256 kafli,
   licencją i atrybucją (ADR-039; `backend/app/services/report_basemap_fetch.py`), a nie pobraniem w czasie renderowania.
3. **Renderowanie jest offline.** WeasyPrint dostaje `url_fetcher` dopuszczający wyłącznie `data:`; każdy zasób spoza raportu to błąd (`_offline_url_fetcher` w `backend/app/services/report.py`).
   Szablony HTML (`backend/app/templates/report.html`, `report_annex.html`) są renderowane przez Jinja2 z `autoescape` i `StrictUndefined`.
4. **Wyjście jest deterministyczne.** Czas wygenerowania pochodzi z parametru `export_at` (domyślnie bieżący czas, więc dwa pobrania w różnych chwilach różnią się tylko tą wartością); `SOURCE_DATE_EPOCH` przypina znacznik czasu podzbiorów fontów (`PDF_FONT_TIMESTAMP_EPOCH`),
   wykresy i mozaika podkładu są deterministyczne. Dwa renderingi tego samego wejścia (z tym samym `export_at`) dają identyczne bajty (`backend/tests/test_report_v3.py::test_pdf_bytes_are_identical_for_identical_input`,
   `backend/tests/test_report_map.py::test_render_is_byte_identical_for_identical_snapshot`, `backend/tests/test_report_charts.py`, `backend/tests/test_report_basemap_fetch.py`).
5. **Struktura jest stała: dziesięć sekcji i Załącznik techniczny.** Sekcje i kolejność definiuje domena (`backend/app/modules/reporting/domain/sections.py`); Załącznik niesie mapowanie pól API, rejestr źródeł z SHA-256
   i wersje kontraktów (`docs/report/field-mapping.md` jest generowany z kodu przez `backend/scripts/export_report_field_mapping.py`). Raport nie zawiera syntetycznego scoringu.
6. **Każda wartość ma oznaczone pochodzenie** (fakt źródłowy, wynik obliczenia, przybliżenie, dane ręczne, kandydat modelu) i jawnie pokazuje brak danych z powodem (`null` ≠ 0; ADR-050, ADR-055).
7. **Pakiet audytowy to ten sam snapshot w formie maszynowej.** `GET /report/{id}/audit.zip` zawiera `analysis.json`, `sources.json`, `parcel.geojson`, dozwolone warstwy pochodne, `README.md` i `manifest.json` (SHA-256 plików);
   zawartość zależy od `redistribution` w katalogu źródeł, a nie od chwili eksportu — dwa eksporty tego samego snapshotu są identyczne i da się je zweryfikować offline
   (`backend/app/modules/reporting/application/audit_export.py`, `backend/tests/test_audit_e2e.py`).
8. **Silnik rasteryzacji PDF jest wymienny.** Rasteryzacja stron do OCR i dowodów idzie przez adapter `backend/app/shared/pdf_raster.py` (`PDF_RENDER_BACKEND`); licencja `pymupdf` (AGPL-3.0) i warianty są w ADR-046.
   Kafle podkładu w trybie `proxy` w profilu produkcyjnym przechodzą przez własne proxy z cache (ADR-047).

## Alternatywy

* **Render „na żywo” z ponownym odpytaniem źródeł.** Odrzucone: raport zależałby od dostępności usług i zmienianych danych.
* **Mapy z WMS w czasie renderu.** Odrzucone: brak deterministyczności, zależność od sieci; WMS to podgląd (ADR-048).
* **Generowanie PDF po stronie przeglądarki.** Odrzucone: brak kontroli nad czcionkami, offline i bajtami.

## Konsekwencje i ograniczenia

* Raport nie „leczy” starego snapshotu: analiza sprzed zmiany układu raportu renderuje się starą konfiguracją map albo z jawną informacją o braku podkładu.
* Identyczność bajtów gwarantują testy w obrazie projektu (te same wersje WeasyPrint, Pango, czcionek); inna wersja biblioteki może dać inne bajty przy tej samej treści.
* Podkład w snapshocie to obraz o rozdzielczości zależnej od kadru; nie jest to dokument prawny (atrybucja i data pobrania są w Załączniku).
* Brak zapisu analizy po retencji (ADR-042) oznacza brak możliwości ponownego wygenerowania raportu (`ANALYSIS_EXPIRED`).

## Dowody (kod i testy)

* Kod: `backend/app/services/report.py`, `backend/app/routers/report.py`, `backend/app/services/report_map_snapshot.py`, `backend/app/services/report_basemap_fetch.py`, `backend/app/services/persistence.py`,
  `backend/app/modules/reporting/domain/sections.py`, `backend/app/modules/reporting/application/audit_export.py`.
* Testy: `backend/tests/test_report_v3.py`, `backend/tests/test_report_pdf.py`, `backend/tests/test_report_map.py`, `backend/tests/test_report_e2e.py`, `backend/tests/test_report_field_mapping.py`,
  `backend/tests/test_audit_export.py`, `backend/tests/test_audit_e2e.py`, `backend/tests/test_pdf_raster.py`.
