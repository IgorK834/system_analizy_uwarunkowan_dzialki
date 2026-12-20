# ADR-055 — Granica między faktem, wynikiem obliczenia, heurystyką i przybliżeniem technicznym

Status: **Zaakceptowany** 2026-12-20 (Task 8.4, issue #250). Utrwala klasyfikację już używaną w mapowaniu pól raportu i w kontraktach sekcji; nie zmienia kodu.
Powiązane: [ADR-005](ADR-005-manual-mpzp-zone-and-mpzp-pog-compatibility.md) (reguła zgodności MPZP–POG), [ADR-013](ADR-013-mpzp-quantity-engine-conditions-calibration.md) (pewność skalibrowana),
[ADR-032](ADR-032-widok-3d-i-konteksty-opcjonalne-p2.md), [ADR-044](ADR-044-linie-energetyczne-bdot10k.md), [ADR-050](ADR-050-rozlaczne-statusy-wyniku.md), [ADR-054](ADR-054-odtwarzalny-raport-pdf.md).

## Kontekst

Raport wygląda na pewny dokument. Czytelnik odruchowo traktuje każdą liczbę jak ustalenie prawne. W systemie obok danych urzędowych istnieją wyniki obliczeń (pola, odległości), techniczne przybliżenia
(odsunięcie od granicy, bufor sieci, pas linii energetycznej), reguły heurystyczne (zgodność MPZP–POG, kandydaci z parsera lub modelu) i dane wpisane ręcznie. Bez jawnej klasyfikacji przybliżenie łatwo
wziąć za linię zabudowy albo uzgodnienie z operatorem sieci.

## Decyzje

1. **Sześć klas pochodzenia wartości** w kodzie i dokumentacji: `source_fact` (fakt źródłowy), `computed` (wynik obliczenia), `approximation` (przybliżenie), `manual` (dane ręczne), `metadata`
   oraz `model_reading` (odczyt automatyczny) — `MappingKind` w `backend/app/modules/reporting/domain/field_mapping.py`. Każde pole raportu ma w tym mapowaniu klasę; `docs/report/field-mapping.md` jest generowany
   z kodu (`backend/scripts/export_report_field_mapping.py`), a `backend/tests/test_report_field_mapping.py` wymaga, by każde pole liściowe API miało odpowiednik w raporcie albo jawny powód braku.
2. **Fakt** to wartość odczytana ze źródła razem z provenance (ADR-051); **obliczenie** to deterministyczna funkcja faktów w EPSG:2180 (pola, udziały, odległości — ADR-049), powtarzalna i testowana na przykładach
   o znanym wyniku.
3. **Przybliżenie techniczne jest oznaczone na każdym poziomie:** w kodzie (`is_technical_approximation = True` w `TechnicalSetbackResult`, `backend/app/services/geometry.py`), w GeoJSON (`properties.is_technical_approximation`,
   opis w `backend/app/schemas/analyze.py`), w UI i w raporcie („przybliżenie”). Dotyczy m.in. odsunięcia od granicy działki (`default_technical_setback_m` = 4,0 m w `backend/app/core/settings.py`, „nie ostateczna linia zabudowy z MPZP”), buforów sieci uzbrojenia
   (reguła konfiguracyjna, `backend/app/services/report_sections/provenance.py`) i orientacyjnych pasów od osi linii energetycznych (`STRIP_DISCLAIMER`: „orientacyjne, nie zastępują uzgodnień z operatorem sieci”,
   `backend/app/modules/analysis/domain/powerlines.py`, ADR-044). Model nasłonecznienia (`backend/app/modules/analysis/domain/sunlight.py`) zapisuje swoje założenia w wyniku i nie jest dokumentacją w rozumieniu
   przepisów techniczno-budowlanych.
4. **Heurystyka nigdy nie przechodzi cicho w fakt.** Zgodność MPZP–POG to ocena informacyjna z identyfikatorem i wersją reguły (`rule_id`, `rule_version`, `rule_source` w `backend/app/core/planning_compatibility.py`;
   ADR-005); brak reguły daje brak oceny, nie „zgodne”. Kandydat z parsera lub modelu ma pewność z artefaktu kalibracji, a nie stałą (ADR-013); wartość z modelu jest `ai_candidate` i oznaczona w tabelach (ADR-053).
5. **Dane ręczne są jawne.** Symbol strefy podany przez użytkownika ma `assignment_method = manual_user_input`, udział nieustalony i wynik `partial` (ADR-053); w raporcie ma klasę `manual`.
6. **Raport nie syntetyzuje.** Nie ma łącznego scoringu, uśredniania parametrów różnych stref (ADR-052) ani wniosku „można budować”; zastrzeżenie o charakterze informacyjnym jest w treści raportu
   (`backend/tests/test_report_pdf.py::test_full_analysis_pdf_contains_disclaimer_clause`).
7. **Każde nowe pole API musi trafić do mapowania.** Test kompletności (`test_every_api_leaf_field_has_a_report_counterpart_or_reason`) nie przepuści pola bez wpisu, a wpis niesie klasę pochodzenia.

## Alternatywy

* **Jedna skala „pewności” dla wszystkich wartości.** Odrzucone: pewność parsera nie opisuje błędu przybliżenia geometrycznego ani mocy prawnej źródła.
* **Ukrywanie przybliżeń w przypisach.** Odrzucone: przybliżenie jest częścią znaczenia liczby; oznaczenie musi być przy wartości.
* **Zastąpienie przybliżeń „pewnymi” obliczeniami.** Niemożliwe bez danych (linia zabudowy wynika z MPZP, nie z geometrii działki).

## Konsekwencje i ograniczenia

* Klasyfikacja jest ręczna (autor pola wybiera klasę); test pilnuje obecności wpisu, nie trafności klasy. Trafność weryfikuje przegląd.
* Wartości progowe przybliżeń (odsunięcie, szerokość pasów) są konfiguracją i decyzją projektową, nie przepisem; wymagają potwierdzenia właściciela produktu przy zmianie (zob. ADR-044).
* UI i PDF mogą różnić się układem, ale muszą zachować klasę pochodzenia (wspólny słownik etykiet `backend/app/shared/labels.py`).

## Dowody (kod i testy)

* Kod: `backend/app/modules/reporting/domain/field_mapping.py`, `backend/app/modules/reporting/domain/sections.py`, `backend/app/services/geometry.py`, `backend/app/core/planning_compatibility.py`,
  `backend/app/modules/analysis/domain/powerlines.py`, `backend/app/modules/analysis/domain/sunlight.py`.
* Testy: `backend/tests/test_report_field_mapping.py`, `backend/tests/test_geometry.py` (przybliżenie techniczne), `backend/tests/test_planning_compatibility.py`, `backend/tests/test_power_lines_context.py`,
  `backend/tests/test_report_pdf.py`, `backend/tests/test_report_model_reading.py`, `backend/tests/test_no_raw_codes.py`.
