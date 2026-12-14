# ADR-039 — Raport PDF v3: raport główny + Załącznik techniczny, podkład ortofotomapy w snapshocie analizy

Status: przyjęta technicznie 2026-12-13 (#334). Zakres zgodny z decyzjami właściciela D-01 (podkład ortofotomapy w PDF i pakietach audytowych,
atrybucja „Ortofotomapa: GUGiK, Geoportal.gov.pl”) i D-14 (etykiety wspólnego słownika z #328 — zatwierdzone prowizorycznie, bez zmian brzmienia).
Powiązane: [ADR-010](ADR-010-report-v2-and-deterministic-maps.md) (raport v2, snapshot map), [ADR-001](ADR-001-modular-monolith.md) (testy architektury).
Nie obejmuje #329 (stopniowanie i deduplikacja ostrzeżeń) — w PDF zbito tylko powtórzenia w streszczeniu.

## Decyzje

1. **Dwa dokumenty z jednego snapshotu.** Raport główny (`GET /report/{id}`, bez zmian adresu i nagłówków) jest zwarty: streszczenie na pierwszej stronie, 10 sekcji,
   sekcje płyną bez wymuszonych podziałów stron. Rejestr źródeł (adresy, wydania, sumy SHA-256), wersje kontraktów, provenance map (z podkładem i skrótami kafli)
   oraz mapowanie pól API (dawny Załącznik A) przeniesiono do **Załącznika technicznego** (`GET /report/{id}/annex`, plik `zalacznik_techniczny_{id}.pdf`;
   ten sam token, limit i nagłówki prywatności). Zgodność wsteczna: `GET /report/{id}` działa tak samo, ale PDF nie zawiera już Załącznika A ani tabel 9.2–9.4 — to zmiana
   treści, a nie kontraktu API. Układ raportu `report-v3/2026.12.13-1` (stare snapshoty map nadal się renderują; analizy sprzed zmiany mają w raporcie jawną informację o braku podkładu).
2. **Podkład jest artefaktem snapshotu, nie wynikiem sieci w czasie renderu.** Przy zapisie analizy (async orkiestrator, przed `asyncio.to_thread(save_analysis)`)
   `report_basemap_fetch.fetch_report_basemap` pobiera kafle ortofotomapy przez `WmsTileProxy.get_tile`, zszywa je i przelicza (siatka 16×16, interpolacja dwuliniowa)
   do EPSG:2180 w kadrze map raportu. PNG trafia do `analyses.report_basemap_png` (migracja 049, kolumna `deferred`), a referencja (SHA-256, bbox, CRS, zoom, kafle z SHA-256,
   licencja, atrybucja, data pobrania) do `report_map_snapshot.render_config.basemap` — wchodzi więc do skrótu semantycznego snapshotu. Wznowienie analizy (np. symbol MPZP) używa
   zapisanego artefaktu i nie pobiera kafli ponownie. Render PDF nie otwiera sieci (test z zablokowanym gniazdem).
3. **Brak podkładu jest jawny.** Powód (`disabled`, `not_allowed`, `no_coverage`, `source_unavailable`, `invalid_tiles`, `frame_not_covered`) jest zapisany w referencji i wypisany pod każdą mapą
   („Podkład: brak — …”) oraz w Załączniku; nigdy nie przerywa analizy ani raportu (`fetch_report_basemap` nie zgłasza wyjątków).
4. **Zgoda właściciela w katalogu źródeł.** `DataSourceEntry` ma nowe pola `allowed_for_report`, `report_basis`, `report_attribution`; `allowed_for_report=true` wymaga podstawy, atrybucji i statusu `production`.
   Zgoda D-01 dotyczy wyłącznie `orto_wmts` (test). OSM nie ma serwerowej ścieżki ani zgody — nie jest podkładem w PDF. Pole `redistribution` pozostaje bez zmian (`unconfirmed`).
5. **Każda mapa** ma podkład lub jawny brak, legendę, podziałkę liniową, strzałkę północy, układ współrzędnych, „Stan na” (daty pobrania warstw) i źródła warstw; atrybucja podkładu jest wrysowana w obraz.
6. **Wykresy** (profil terenu, histogram nachyleń, róża ekspozycji) to lokalne SVG w czystym Pythonie (`report_charts.py`), deterministyczne, z jawnym „brak danych” (null ≠ 0: luka w profilu, klasa bez danych jako przerywane pole „brak”).
7. **Streszczenie** (`report_summary.py`) jest portem `frontend/lib/resultSummary.ts` (te same reguły, pierwszeństwo statusu nagłówkowego, deduplikacja, linki tylko HTTPS).
8. **Podział `report.py`** na moduły `services/report_sections/` (acykliczne, bez importów frameworków domenowych); `report.py` zostaje orkiestracją i warstwą renderowania.

## Determinizm

Dwa renderowania tego samego snapshotu z tym samym `export_at` dają identyczne bajty PDF (testy dla raportu i załącznika). Znane źródła niedeterminizmu: (a) fontTools wpisuje bieżący czas do podzbiorów fontów
(`head.modified`) — `_html_to_pdf` ustawia `SOURCE_DATE_EPOCH` (jeśli nie jest ustawione); (b) znacznik „wygenerowano” pochodzi z `export_at`, a nie z zegara (wywołanie bez `export_at` używa „teraz”);
(c) WeasyPrint ostrzega, że wymaga HarfBuzz-Subset w przyszłych wersjach — zmiana biblioteki podzbiorów może zmienić bajty (ale nie ich powtarzalność w jednym środowisku); (d) bajty zależą od wersji
WeasyPrint/Pillow/fontów w obrazie, więc skrót PDF nie jest stały między obrazami. Skróty PNG podkładu i map są deterministyczne dla tych samych kafli.

## Konsekwencje i otwarte

* Kontrakt `AnalyzeResponse` bez zmian — `*_SCHEMA_VERSION` i `RESULT_CONTRACT_VERSION` nie były zmieniane; `docs/report/field-mapping.md` nie wymaga odświeżenia.
* Nowa kolumna zwiększa wiersz analizy o PNG (rząd 100–500 kB na analizę); retencja i ewentualny cleanup do decyzji właściciela.
* Pakiet audytowy nie zawiera PNG podkładu ani załącznika (D-01 na to zezwala) — do decyzji, czy dodać.
* Podkład jest tylko dla kadru map (wspólny kadr parceli); mapa BDOT/drogi/budynków dla dużych kadrów nie została dodana.
* Włączenie pobierania w środowisku (`REPORT_MAP_BASEMAP_ENABLED`) obciąża usługę Geoportalu jednym zestawem ≤ 16 kafli na nową analizę (współdzielony cache `map_tile_cache`).
