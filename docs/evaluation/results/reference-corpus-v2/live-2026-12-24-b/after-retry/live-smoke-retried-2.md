# Live smoke korpusu referencyjnego — 2026-12-24

Przebieg korpusu referencyjnego (2 działek) na żywych usługach (`POST /analyze`), bez zamrożonych obserwacji — różnica względem ewaluacji offline (`evaluate_reference_corpus.py`, tryb `offline`) jest wynikiem tej pracy. W raporcie nie ma tokenów dostępu ani pełnych odpowiedzi.

**Wynik: PASS** — próg: 0 odpowiedzi 5xx i 0 braków odpowiedzi. 5xx: **0**, brak odpowiedzi: **0**, `complete`: **0** z 2 udanych analiz (HTTP 2xx).

## Metadane

| Pole | Wartość |
|---|---|
| Adres API | `http://dzialki-t410-proxy:9000` |
| Korpus | `bk-002-reference` (`sha256:6e8e3c52b81b892e…`) |
| Commit | `5971100239dc0d7572f18a2f8e651d6f36183990` |
| Start / koniec (UTC) | 2026-12-24T07:47:14Z / 2026-12-24T07:48:40Z (85.4 s) |
| Równoległość / limit czasu żądania | 1 / 600 s |
| `force_refresh` | true |
| Ponowienia po HTTP 429 (`Retry-After`) | 0 |

## Podsumowanie

### Statusy HTTP

| HTTP | Przypadki |
|---|---:|
| `200` | 2 |

### Status analizy (`status`, tylko HTTP 2xx)

| status | Przypadki |
|---|---:|
| `partial` | 2 |

### Kody błędów (`ErrorResponse.error`)

_brak danych_

### Czasy odpowiedzi

| Miara | ms |
|---|---:|
| p50 | 42 647 |
| p95 | 72 393 |
| maksimum | 75 698 |

### Strefy planistyczne

| Sekcja | Działki z ≥ 1 strefą | Suma stref | HTTP 2xx bez sekcji (`null`) |
|---|---:|---:|---:|
| MPZP (`mpzp_zones`) | 0 | 0 | 0 |
| POG (`pog.zones`) | 2 | 19 | 0 |

Brak sekcji (`null`) nie jest zerem stref, a brak stref nie dowodzi braku ograniczenia — zob. statusy źródeł w odpowiedzi API.

### Kompletność analizy (`completeness`, HTTP 2xx; AU-104)

Liczba sprawdzonych sekcji w zakresie analizy (status `complete` ⇔ wszystkie):

| sprawdzono | Przypadki |
|---|---:|
| `11 z 18` | 1 |
| `8 z 18` | 1 |

Sekcje, których brakowało (liczba analiz):

| sekcja | Przypadki |
|---|---:|
| `buildings` | 2 |
| `land_cover` | 2 |
| `landslides` | 2 |
| `mpzp` | 2 |
| `mpzp_pog_relation` | 2 |
| `terrain` | 2 |
| `transport` | 2 |
| `geology` | 1 |
| `pog` | 1 |
| `pog_overlays` | 1 |

Podstawa ustalenia MPZP (analizy ze sprawdzoną sekcją MPZP):

_brak danych_

### Droga i zabudowa sąsiednia (`road_context`, `neighbour_buildings`; BDOT10k, HTTP 2xx)

Statusy rozłączne: `available`, `no_match` (pusty ograniczony zasięg — nie dowód braku drogi), `no_coverage` (powiat bez zaimportowanego wydania — nie brak drogi ani budynków) i `unavailable` (awaria zapytania).

Droga (`road_context.status`):

| status | Przypadki |
|---|---:|
| `available` | 1 |
| `unavailable (QUERY_TIMEOUT)` | 1 |

Zabudowa sąsiednia (`neighbour_buildings.status`):

| status | Przypadki |
|---|---:|
| `available` | 2 |

### Zagrożenie powodziowe i formy ochrony przyrody (`risk_sections`; ISOK, GDOŚ, HTTP 2xx; AU-205/206)

Etykieta: `available (relacja)` — sprawdzono w ograniczonym promieniu (`intersection`, `near`, `none_within_radius`; brak obiektu w promieniu nie jest brakiem ograniczenia poza nim) albo status awarii z powodem (`unavailable`/`error` — nigdy brak ograniczenia).

Zagrożenie powodziowe (`risk_sections[flood]`):

| status | Przypadki |
|---|---:|
| `available (intersection)` | 2 |

Formy ochrony przyrody (`risk_sections[nature]`):

| status | Przypadki |
|---|---:|
| `available (intersection)` | 2 |

Wstępna ocena WORP (`risk_sections[flood].preliminary_assessment`; `contract_required` do potwierdzenia kontraktu):

| status | Przypadki |
|---|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 2 |

Dane ewidencyjne EGiB (`egib`; `contract_required` do potwierdzenia kontraktu powiatu — AU-212):

| status | Przypadki |
|---|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 2 |

Parametry geometrii (długość, szerokość, współczynnik kształtu) obecne w 2 z 2 odpowiedzi; przypadki terenu złożonego (parcels/polygon): 0.

### Ostrzeżenia (`warnings[].code`, HTTP 2xx)

| kod | Przypadki |
|---|---:|
| `HERITAGE_REGISTER_WMS_POINT_PROBE_ONLY` | 2 |
| `KIUT_WARNING` | 2 |
| `LAND_COVER_SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE` | 2 |
| `MPZP_POG_INPUT_INCOMPLETE` | 2 |
| `MPZP_WARNING` | 2 |
| `NEIGHBOUR_BUILDINGS_WARNING` | 2 |
| `NMT_RELIEF_WARNING` | 2 |
| `NMT_WARNING` | 2 |
| `NUISANCES_NUISANCE_OBJECTS_NUISANCES_OBJECTS_CONTRACT_REQUIRED` | 2 |
| `NUISANCES_SUBSIDENCE_NUISANCES_SUBSIDENCE_CONTRACT_REQUIRED` | 2 |
| `NUISANCES_WATER_STAGNATION_NUISANCES_WATER_STAGNATION_CONTRACT_REQUIRED` | 2 |
| `POG_TOPOLOGICAL_SLIVERS_OMITTED` | 2 |
| `SOILS_WARNING` | 2 |
| `SPECIAL_ZONES_CEMETERIES_SPECIAL_ZONES_CEMETERIES_PARTIAL_COVERAGE` | 2 |
| `SPECIAL_ZONES_CLOSED_AREAS_SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE` | 2 |
| `GEOLOGY_GEOLOGY_CONDITIONS_PARTIALLY_MAPPED` | 1 |
| `KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` | 1 |
| `POG_COVERAGE_PARTIAL` | 1 |
| `POWER_LINES_SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE` | 1 |
| `POWER_LINES_WARNING` | 1 |
| `ROAD_CONTEXT_QUERY_TIMEOUT` | 1 |
| `ROAD_CONTEXT_WARNING` | 1 |


### Kody kanałów MPZP (`mpzp_status.channels[].reason_codes`, HTTP 2xx)

| kanał:kod | Przypadki |
|---|---:|
| `kimpzp:KIMPZP_NO_RESULT_FOR_AREA` | 1 |
| `kimpzp:KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `mpzp_ru:MPZP_RU_FEED_ABSENT` | 1 |
| `mpzp_ru:MPZP_RU_GEOMETRY_AXIS_SUSPECT` | 1 |
| `mpzp_ru:MPZP_RU_NO_ACT_AT_PARCEL` | 1 |

## Zmiany względem poprzedniego przebiegu

Poprzedni przebieg: 2026-12-24T07:47:00.105355Z (commit `5971100239dc0d7572f18a2f8e651d6f36183990`). Bez zmian: 2 przypadków.

| Wskaźnik | Poprzednio | Teraz |
|---|---:|---:|
| Odpowiedzi 5xx | 0 | 0 |
| Brak odpowiedzi | 0 | 0 |
| Udane analizy (2xx) | 64 | 2 |
| Analizy `complete` | 8 | 0 |
| Działki z ≥ 1 strefą MPZP | 8 | 0 |
| Działki z ≥ 1 strefą POG | 37 | 2 |
| Czas p50 [ms] | 19659.75 | 42646.99999999999 |
| Czas p95 [ms] | 89997.77999999993 | 72393.26 |

**Kompletność: liczba sprawdzonych sekcji (z liczby sekcji w zakresie)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `10 z 17` | 1 | 0 |
| `11 z 18` | 1 | 1 |
| `13 z 17` | 8 | 0 |
| `13 z 18` | 5 | 0 |
| `14 z 17` | 1 | 0 |
| `14 z 18` | 10 | 0 |
| `15 z 17` | 4 | 0 |
| `15 z 18` | 11 | 0 |
| `16 z 16` | 4 | 0 |
| `16 z 17` | 2 | 0 |
| `16 z 18` | 8 | 0 |
| `17 z 17` | 4 | 0 |
| `17 z 18` | 3 | 0 |
| `8 z 18` | 1 | 1 |
| `9 z 18` | 1 | 0 |

**Kompletność: sekcje, których brakowało**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `buildings` | 7 | 2 |
| `geology` | 2 | 1 |
| `land_cover` | 10 | 2 |
| `landslides` | 7 | 2 |
| `mpzp` | 46 | 2 |
| `mpzp_pog_relation` | 44 | 2 |
| `pog` | 30 | 1 |
| `pog_overlays` | 30 | 1 |
| `terrain` | 14 | 2 |
| `transport` | 5 | 2 |

**Droga (`road_context.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available` | 63 | 1 |
| `unavailable (QUERY_TIMEOUT)` | 1 | 1 |

**Zabudowa sąsiednia (`neighbour_buildings.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available` | 63 | 2 |
| `no_match (SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE)` | 1 | 0 |

**Zagrożenie powodziowe (`risk_sections[flood]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (intersection)` | 24 | 2 |
| `available (near)` | 18 | 0 |
| `available (none_within_radius)` | 22 | 0 |

**Formy ochrony przyrody (`risk_sections[nature]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (boundary_only)` | 1 | 0 |
| `available (intersection)` | 27 | 2 |
| `available (near)` | 20 | 0 |
| `available (none_within_radius)` | 16 | 0 |

**Wstępna ocena WORP (`preliminary_assessment.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 64 | 2 |

**Dane ewidencyjne EGiB (`egib.status`: status i powód)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 64 | 2 |

### Nowe regresje (0)

_brak_

### Naprawy (0)

_brak_

Przypadki dodane do korpusu: —; usunięte: `real-001-146510-8-0502-1-3`, `real-002-146510-8-0310-82-2`, `real-003-146510-8-0504-1`, `real-004-146510-8-0309-1-4`, `real-005-126105-9-0001-580-4`, `real-006-126105-9-0001-49-2`, `real-007-126105-9-0001-540-15`, `real-008-126105-9-0119-181-10`, `real-009-246101-1-0056-155-3`, `real-010-246101-1-0055-68-13`, `real-011-246101-1-0081-7`, `real-012-246101-1-0056-110-1`, `real-013-026201-1-0009-1319-4`, `real-014-026201-1-0010-410-1`, `real-015-026201-1-0015-530`, `real-016-026201-1-0009-579-9`, `real-017-281603-4-0001-496-5`, `real-018-281603-4-0001-358`, `real-019-281603-4-0001-740`, `real-020-281603-4-0002-130`, `real-021-022104-2-0002-352`, `real-022-022104-2-0002-288-20`, `real-023-022104-2-0002-776`, `real-024-022104-2-0002-230-2`, `real-025-281603-4-0001-431-66`, `real-026-281604-5-0011-107`, `real-027-246101-1-0001-1043`, `real-028-246101-1-0004-737-26`, `real-029-246101-1-0004-741-132`, `real-030-026201-1-0009-578-2`, `real-031-141801-4-0701-23-7`, `real-032-141801-4-0701-23-8`, `real-033-141801-5-0042-127-3`, `real-034-141801-5-0035-292-6`, `real-035-306401-1-0056-AR-08-67-1`, `real-036-306401-1-0023-AR-01-56-36`, `real-037-306401-1-0061-AR-26-2-1`, `real-038-206101-1-0003-172-33`, `real-039-206101-1-0002-1714-17`, `real-040-206101-1-0001-227-1`, `real-042-326201-1-3005-24-1`, `real-043-326201-1-4304-7`, `real-044-161101-2-0084-1223`, `real-045-161101-2-0073-457`, `real-046-161101-2-0043-417-9`, `real-048-221101-1-0001-647-4`, `real-049-221101-1-0001-2-1`, `real-050-143202-2-0025-1218`, `real-051-143202-2-0022-726`, `real-052-143202-2-0022-712`, `real-053-026401-1-0026-1544`, `real-054-026401-1-0046-1124`, `real-055-026401-1-0051-46`, `real-056-200502-2-0006-863`, `real-057-200502-2-0002-599`, `real-058-200502-2-0002-519`, `real-059-061404-4-0005-170-1`, `real-060-061404-5-0002-102-1`, `real-061-061404-5-0002-927-1`, `real-062-180105-2-0016-102`, `real-063-180105-2-0024-227`, `real-064-180105-2-0013-135`.

## Wyniki per działka

| # | case_id | Identyfikator działki | HTTP | status | kod błędu | MPZP | POG | czas [ms] | próby | request_id |
|---:|---|---|---:|---|---|---:|---:|---:|---:|---|
| 1 | `real-041-326201-1-4001-1-60` | `326201_1.4001.1/60` | 200 | partial | — | 0 | 17 | 75 698 | 1 | `live-smoke-20261224074714-001` |
| 2 | `real-047-221101-1-0002-1-6` | `221101_1.0002.1/6` | 200 | partial | — | 0 | 2 | 9 596 | 1 | `live-smoke-20261224074714-002` |

`MPZP`/`POG` — liczba stref w odpowiedzi; `—` oznacza brak sekcji albo błąd (nie zero). Czas dotyczy ostatniej próby, bez oczekiwania na `Retry-After`.
