# Architektura systemu — dokumentacja do pracy

Stan: 2026-12-20 (Task 8.4, issue #250). Dokumenty opisują system **tak, jak działa w repozytorium**; każde twierdzenie wskazuje plik albo test. Rzeczy niezaimplementowane są nazwane wprost
jako „nie zaimplementowano”, a nie rysowane jako część architektury. Źródłem diagramów jest tekst Mermaid (renderowany przez GitHub i większość edytorów Markdown).

| Dokument | Zawartość |
|---|---|
| [`c4.md`](c4.md) | C4: kontekst systemu, kontenery (docker compose), komponenty backendu wraz z granicami modułów i świadomymi wyjątkami |
| [`sequences.md`](sequences.md) | Diagramy sekwencji: pełna analiza (ścieżka asynchroniczna i synchroniczna), błąd źródła, ręczne wznowienie, zapis i ponowny PDF, pakiet audytowy, import i publikacja wydania |
| Rejestr decyzji | [`docs/adr/`](../adr/ADR-001-modular-monolith.md) — ADR-001…ADR-056; tematy przekrojowe: [048](../adr/ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md), [049](../adr/ADR-049-kanoniczny-uklad-wspolrzednych-i-transformacje.md), [050](../adr/ADR-050-rozlaczne-statusy-wyniku.md), [051](../adr/ADR-051-wydania-danych-i-provenance.md), [052](../adr/ADR-052-pog-wiele-stref-w-dzialce.md), [053](../adr/ADR-053-mpzp-wektor-najpierw-i-dowod-z-dokumentu.md), [054](../adr/ADR-054-odtwarzalny-raport-pdf.md), [055](../adr/ADR-055-fakt-heurystyka-przyblizenie-techniczne.md), [056](../adr/ADR-056-wyjatki-services-i-plan-migracji-modulow.md) |
| Stan i wyniki | [`docs/current_state.md`](../current_state.md), kontrakty źródeł: [`docs/data_sources/`](../data_sources/catalog.yaml), mapowanie pól raportu: [`docs/report/field-mapping.md`](../report/field-mapping.md) |

## Legenda (obowiązuje we wszystkich diagramach)

### Rodzaj źródła: urzędowe a zapasowe

| Oznaczenie | Znaczenie | Przykłady (identyfikator w `docs/data_sources/catalog.yaml`) |
|---|---|---|
| **official** — pełna ramka | urzędowe źródło właściciela danych o potwierdzonym kontrakcie (`status: production`) | `uldk`, `kimpzp` (punkt/akt), `mpzp_ru` i `pog_app` (Rejestr Urbanistyczny), `bdot10k`, `isok`, `gdos`, `nmt` |
| **fallback / podgląd** — ramka przerywana | kanał zapasowy, podglądowy albo wynik pochodny: nie jest podstawą ustaleń (ADR-048) | WMS/WMTS (`pog_wms`, `kiut_wms`, `orto_wmts`), proxy kafli OSM, ostatnia potwierdzona wartość `stale`, symbol strefy podany ręcznie |
| **optional** — kolor szary | sekcja lub kanał opcjonalny, wyłączony domyślnie albo poza macierzą jakości | parser z modelem językowym (`MPZP_LLM_ENABLED=false` domyślnie), konteksty P2 |

### Sposób dostępu do danych: live, import, snapshot

| Strzałka | Znaczenie | Gdzie w kodzie |
|---|---|---|
| `-->` ciągła, etykieta **live** | zapytanie do usługi w czasie analizy; awaria daje `unavailable`, nie wynik (ADR-050) | adaptery w `backend/app/services/` (ULDK, ISOK, GDOŚ, KIMPZP, NMT) i `backend/app/modules/analysis/infrastructure/` |
| `-.->` kropkowana, etykieta **import** | dane zaimportowane wcześniej do PostGIS jako wydanie; analiza czyta lokalnie i przypina wydanie (ADR-051) | `backend/app/modules/imports/` (POG, BDOT10k, MPZP, GUNB, adresy) |
| `==>` gruba, etykieta **snapshot** | odczyt zapisanego snapshotu analizy; bez odpytywania źródeł (ADR-054) | `backend/app/services/persistence.py`, raport PDF, pakiet audytowy |

### Układy współrzędnych na krawędziach

Obliczenia wyłącznie w **EPSG:2180**; **EPSG:4326** to prezentacja (GeoJSON, mapa); **EPSG:3857** tylko kafle (ADR-049). Brak etykiety CRS oznacza dane atrybutowe.

## Jak zweryfikować dokumentację

```bash
# z katalogu backend/ w kontenerze testowym jak w CI (REPO_ROOT wskazuje repozytorium)
pytest tests/test_docs_references.py tests/test_architecture.py tests/test_readme_links.py
```

`test_docs_references.py` sprawdza, że numery ADR cytowane w kodzie i dokumentacji, lokalne linki Markdown w `docs/adr` i `docs/architecture` oraz ścieżki w odwrotnych apostrofach w tych dokumentach wskazują istniejące pliki.
`test_architecture.py` egzekwuje granice modułów (ADR-001), a `test_readme_links.py` — linki w README i `docs/current_state.md`.
Test nie sprawdza **treści** diagramów (to byłby sztuczny test tekstu); poprawność diagramów jest utrzymywana przeglądem i odniesieniami do kodu w przypisach.
