# ADR-052 — POG multi-zone: wszystkie strefy działki jako dane pierwszoklasowe, bez agregacji parametrów

Status: **Zaakceptowany** 2026-12-20 (Task 8.4, issue #250). Utrwala kontrakt POG v2 (BK-105) wraz z korektą okruchów styku (AU-110); bez zmian w kodzie.
Powiązane: [ADR-002](ADR-002-pog-legal-status-and-coverage.md), [ADR-007](ADR-007-pog-vector-tiles-and-shared-presentation.md) (jeden artefakt prezentacji), [ADR-009](ADR-009-pog-inspector-area-summaries-layer-state.md),
[ADR-026](ADR-026-krajowy-stan-pog-rejestr-wersji-aktow.md), [ADR-049](ADR-049-kanoniczny-uklad-wspolrzednych-i-transformacje.md), [ADR-055](ADR-055-fakt-heurystyka-przyblizenie-techniczne.md).

## Kontekst

Działka bywa przecinana przez kilka stref Planu Ogólnego, z różnymi dopuszczalnymi wskaźnikami (np. maks. wysokość, powierzchnia biologicznie czynna). Wcześniejszy kontrakt POG v1 niósł jedną strefę
(`planning_zone`, `zone_type`, `area_ratio`), więc działka w dwóch strefach była opisywana jedną z nich — to uproszczenie ukrywałoby część ograniczeń. Jednocześnie styk sąsiednich stref daje przy
niedokładnej geometrii mikroskopijne „okruchy”, które nie są realnym podziałem działki.

## Decyzje

1. **Strefy są listą, nie polem.** `PogResult.zones` zawiera każdą strefę z przecięciem powierzchniowym: `id`, `symbol`, `type`, `area_sqm`, `area_pct`, parametry (`max_building_height_m`,
   `max_overground_floor_area_ratio`, `max_building_coverage_pct`, `min_biologically_active_pct`), profile przeznaczenia, `source`, `feature_version` i `gml_url` (`PogZoneResult` w `backend/app/schemas/analyze.py`).
   Pola v1 pozostają jako lustro strefy dominującej dla zgodności wstecznej (`dominant_zone_id`, `planning_zone`, `zone_type`, `area_ratio`); `status` jest przestarzałym lustrem `legal_status`.
2. **Udział liczy pole przecięcia, nie predykat.** Przecięcia są liczone w EPSG:2180 jako pola w m² i udziały względem pełnego obrysu działki (`analyze_pog_vectors`, `backend/app/services/pog_analyzer.py`);
   styczność z granicą jest osobną informacją i nie oznacza położenia w strefie. Nakładające się obiekty nie są liczone podwójnie, a niepełne pokrycie działki daje ostrzeżenie i `coverage_status = partial`.
3. **Strefa dominująca to wygoda prezentacji, nie wartość prawna.** Pierwsza strefa wg powierzchni (`dominant_zone`) służy do skrótu i koloru; żaden parametr nie jest uśredniany, sumowany ani „przenoszony” między strefami.
   Raport nie zawiera uśredniania parametrów różnych stref (`backend/app/services/report.py`, fixture `backend/tests/fixtures/reports/multizone.json`).
4. **Okruchy styku są zachowane, ale poza tabelą główną.** Strefa z udziałem poniżej `POG_SLIVER_MIN_PCT` (0,5%) **i** polem poniżej `POG_SLIVER_MIN_SQM` (1 m²) trafia do `topological_slivers` z flagą `topological_sliver`;
   obie zależności muszą zachodzić jednocześnie, a gdy każde przecięcie jest okruchem, żadne nie jest odrzucane (`is_topological_sliver`, `split_topological_slivers`, `backend/app/core/settings.py`). Suma `zones` + okruchy odpowiada pokryciu działki.
   Zmiana wprowadziła wersję schematu POG 2.7 (komentarz przy `POG_RESULT_SCHEMA_VERSION` w `backend/app/schemas/analyze.py`); starsze snapshoty mają okruchy w `zones`.
5. **Geometria prezentacyjna jest osobna od obliczeń.** `geometry_geojson` strefy to przecięcie w EPSG:4326 wyłącznie do mapy i wykresu udziałów; styl strefy pochodzi z jednego, współdzielonego artefaktu prezentacji
   (`shared/pog-presentation.json`, `backend/app/core/pog_presentation.py`; ADR-007), więc mapa, legenda, raport i kafle MVT mają te same kolory.
6. **Parametry z PDF/uzasadnienia są informacyjne.** Parametry niepochodzące z atrybutów obiektu strefy obniżają `confidence` i wymagają ręcznej weryfikacji (`parameters_are_informational`,
   `backend/app/modules/planning/domain/pog_features.py`); wynik niewiążący albo niepełny zawsze ma `status_needs_review`.
7. **Nie wnioskuje się o zgodności z MPZP.** POG i MPZP są pokazywane osobno; relacja jest informacyjna, a ocena zależy od jawnej reguły z wersją (ADR-005, `backend/app/core/planning_compatibility.py`).

## Alternatywy

* **Jedna strefa „wiodąca” z parametrami.** Odrzucone: ukrywa ograniczenia pozostałych stref (kontrakt v1).
* **Uśrednianie parametrów ważone polem.** Odrzucone: sztuczna wartość bez podstawy prawnej.
* **Wyrzucanie małych stref po jednym progu.** Odrzucone: pojedynczy próg mógłby odrzucić realną, wąską strefę; stąd wymóg obu progów i zachowanie okruchów w zapisie.

## Konsekwencje i ograniczenia

* UI i raport muszą być gotowe na dowolną liczbę stref; tabele pokazują wszystkie, a wykresy udziałów — strefy z `zones`.
* Progi okruchów to decyzja projektowa (nie przepis); są konfigurowalne i zapisane w testach. Zmiana progów zmienia `zones` bez zmiany surowych danych.
* Kafle MVT i analiza korzystają z tego samego stanu krajowego (`state_id`), ale geometria kafla jest uproszczona do wizualizacji (ADR-007) i nie służy do liczenia udziałów.

## Dowody (kod i testy)

* Kod: `backend/app/services/pog_analyzer.py`, `backend/app/schemas/analyze.py`, `backend/app/modules/planning/domain/pog_features.py`, `backend/app/core/pog_presentation.py`.
* Testy: `backend/tests/test_pog_analyzer.py` (wiele stref, udziały, okruchy z progami, rzeczywiste okruchy z zamrożonej geometrii), `backend/tests/test_pog_presentation_contract.py`, `backend/tests/test_pog_tiles.py`,
  `backend/tests/test_report_v2.py`, `backend/tests/test_pog_national_analysis_e2e.py`.
