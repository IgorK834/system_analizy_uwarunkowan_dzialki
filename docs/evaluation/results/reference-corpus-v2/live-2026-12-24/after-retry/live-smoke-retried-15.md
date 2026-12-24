# Live smoke korpusu referencyjnego — 2026-12-24

Przebieg korpusu referencyjnego (15 działek) na żywych usługach (`POST /analyze`), bez zamrożonych obserwacji — różnica względem ewaluacji offline (`evaluate_reference_corpus.py`, tryb `offline`) jest wynikiem tej pracy. W raporcie nie ma tokenów dostępu ani pełnych odpowiedzi.

**Wynik: FAIL** — próg: 0 odpowiedzi 5xx i 0 braków odpowiedzi. 5xx: **1**, brak odpowiedzi: **0**, `complete`: **0** z 14 udanych analiz (HTTP 2xx).

## Metadane

| Pole | Wartość |
|---|---|
| Adres API | `http://dzialki-t407-proxy:9000` |
| Korpus | `bk-002-reference` (`sha256:9a210660e51f16e9…`) |
| Commit | `0ae759358117193314d5cb614cc8006392a100ce` |
| Start / koniec (UTC) | 2026-12-24T03:00:42Z / 2026-12-24T03:08:28Z (466.2 s) |
| Równoległość / limit czasu żądania | 1 / 450 s |
| `force_refresh` | true |
| Ponowienia po HTTP 429 (`Retry-After`) | 0 |

## Podsumowanie

### Statusy HTTP

| HTTP | Przypadki |
|---|---:|
| `200` | 14 |
| `503` | 1 |

### Status analizy (`status`, tylko HTTP 2xx)

| status | Przypadki |
|---|---:|
| `partial` | 14 |

### Kody błędów (`ErrorResponse.error`)

| kod | Przypadki |
|---|---:|
| `UPSTREAM_UNAVAILABLE` | 1 |

### Czasy odpowiedzi

| Miara | ms |
|---|---:|
| p50 | 21 879 |
| p95 | 77 505 |
| maksimum | 83 723 |

### Strefy planistyczne

| Sekcja | Działki z ≥ 1 strefą | Suma stref | HTTP 2xx bez sekcji (`null`) |
|---|---:|---:|---:|
| MPZP (`mpzp_zones`) | 0 | 0 | 0 |
| POG (`pog.zones`) | 9 | 46 | 0 |

Brak sekcji (`null`) nie jest zerem stref, a brak stref nie dowodzi braku ograniczenia — zob. statusy źródeł w odpowiedzi API.

### Kompletność analizy (`completeness`, HTTP 2xx; AU-104)

Liczba sprawdzonych sekcji w zakresie analizy (status `complete` ⇔ wszystkie):

| sprawdzono | Przypadki |
|---|---:|
| `9 z 16` | 4 |
| `10 z 17` | 2 |
| `11 z 17` | 2 |
| `11 z 16` | 1 |
| `12 z 16` | 1 |
| `12 z 17` | 1 |
| `7 z 17` | 1 |
| `8 z 17` | 1 |
| `9 z 17` | 1 |

Sekcje, których brakowało (liczba analiz):

| sekcja | Przypadki |
|---|---:|
| `buildings` | 14 |
| `land_cover` | 14 |
| `transport` | 14 |
| `terrain` | 13 |
| `mpzp_pog_relation` | 10 |
| `mpzp` | 8 |
| `pog` | 8 |
| `pog_overlays` | 8 |
| `landslides` | 5 |
| `geology` | 1 |

Podstawa ustalenia MPZP (analizy ze sprawdzoną sekcją MPZP):

| podstawa | Przypadki |
|---|---:|
| `no_match` | 6 |

### Droga i zabudowa sąsiednia (`road_context`, `neighbour_buildings`; BDOT10k, HTTP 2xx)

Statusy rozłączne: `available`, `no_match` (pusty ograniczony zasięg — nie dowód braku drogi), `no_coverage` (powiat bez zaimportowanego wydania — nie brak drogi ani budynków) i `unavailable` (awaria zapytania).

Droga (`road_context.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 14 |

Zabudowa sąsiednia (`neighbour_buildings.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 14 |

### Zagrożenie powodziowe i formy ochrony przyrody (`risk_sections`; ISOK, GDOŚ, HTTP 2xx; AU-205/206)

Etykieta: `available (relacja)` — sprawdzono w ograniczonym promieniu (`intersection`, `near`, `none_within_radius`; brak obiektu w promieniu nie jest brakiem ograniczenia poza nim) albo status awarii z powodem (`unavailable`/`error` — nigdy brak ograniczenia).

Zagrożenie powodziowe (`risk_sections[flood]`):

| status | Przypadki |
|---|---:|
| `available (intersection)` | 8 |
| `available (none_within_radius)` | 6 |

Formy ochrony przyrody (`risk_sections[nature]`):

| status | Przypadki |
|---|---:|
| `available (intersection)` | 11 |
| `available (none_within_radius)` | 2 |
| `available (near)` | 1 |

Wstępna ocena WORP (`risk_sections[flood].preliminary_assessment`; `contract_required` do potwierdzenia kontraktu):

| status | Przypadki |
|---|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 14 |

Dane ewidencyjne EGiB (`egib`; `contract_required` do potwierdzenia kontraktu powiatu — AU-212):

| status | Przypadki |
|---|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 14 |

Parametry geometrii (długość, szerokość, współczynnik kształtu) obecne w 14 z 14 odpowiedzi; przypadki terenu złożonego (parcels/polygon): 0.

### Ostrzeżenia (`warnings[].code`, HTTP 2xx)

| kod | Przypadki |
|---|---:|
| `KIUT_WARNING` | 14 |
| `LAND_COVER_NO_ACTIVE_RELEASE` | 14 |
| `MPZP_WARNING` | 14 |
| `NEIGHBOUR_BUILDINGS_NO_ACTIVE_RELEASE` | 14 |
| `NUISANCES_NUISANCE_OBJECTS_NUISANCES_OBJECTS_CONTRACT_REQUIRED` | 14 |
| `NUISANCES_SUBSIDENCE_NUISANCES_SUBSIDENCE_CONTRACT_REQUIRED` | 14 |
| `NUISANCES_WATER_STAGNATION_NUISANCES_WATER_STAGNATION_CONTRACT_REQUIRED` | 14 |
| `POWER_LINES_NO_ACTIVE_RELEASE` | 14 |
| `ROAD_CONTEXT_NO_ACTIVE_RELEASE` | 14 |
| `SOILS_WARNING` | 14 |
| `SPECIAL_ZONES_CEMETERIES_SPECIAL_ZONES_CEMETERIES_NO_BDOT_RELEASE` | 14 |
| `SPECIAL_ZONES_CLOSED_AREAS_SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE` | 14 |
| `NMT_RELIEF_WARNING` | 13 |
| `NMT_WARNING` | 13 |
| `HERITAGE_REGISTER_WMS_POINT_PROBE_ONLY` | 11 |
| `NUISANCES_ASBESTOS_NUISANCES_ASBESTOS_NO_RECORDS_IN_RADIUS` | 7 |
| `MPZP_NOT_FOUND` | 6 |
| `MPZP_POG_INPUT_INCOMPLETE` | 6 |
| `POG_TOPOLOGICAL_SLIVERS_OMITTED` | 6 |
| `GDOS_WARNING` | 5 |
| `NO_LOCAL_RELEASE` | 5 |
| `OUZ_DATA_UNAVAILABLE` | 5 |
| `POG_DISCOVERY_ONLY` | 5 |
| `POG_EMPTY_RESPONSE_NOT_ABSENCE` | 5 |
| `POG_NOT_FOUND_IN_SOURCE` | 5 |
| `POG_RU_CATALOG_SOURCE` | 5 |
| `POG_SCENARIO_UNKNOWN` | 5 |
| `HERITAGE_WARNING` | 3 |
| `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` | 3 |
| `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` | 3 |
| `POG_COVERAGE_PARTIAL` | 3 |
| `POG_TRANSITIONAL_STATUS` | 3 |
| `ADDITIONAL_NOISE_ADDITIONAL_SERVICE_ERROR` | 2 |
| `GEOLOGY_GEOLOGY_CONDITIONS_PARTIALLY_MAPPED` | 1 |
| `ISOK_WARNING` | 1 |
| `KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `MPZP_DISCOVERY_UNAVAILABLE` | 1 |
| `MPZP_DISCOVERY_UNKNOWN` | 1 |
| `NMT_CROSSCHECK_DIFF` | 1 |


### Kody kanałów MPZP (`mpzp_status.channels[].reason_codes`, HTTP 2xx)

| kanał:kod | Przypadki |
|---|---:|
| `kimpzp:KIMPZP_NO_RESULT_FOR_AREA` | 10 |
| `mpzp_ru:MPZP_RU_NO_ACT_AT_PARCEL` | 8 |
| `mpzp_ru:MPZP_RU_FEED_ABSENT` | 7 |
| `mpzp_ru:MPZP_RU_GEOMETRY_AXIS_SUSPECT` | 4 |
| `kimpzp:KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `kimpzp:KIMPZP_SERVICE_ERROR` | 1 |
| `kimpzp:KIMPZP_UNRECOGNIZED_RESPONSE` | 1 |
| `kimpzp:MPZP_DISCOVERY_UNAVAILABLE` | 1 |
| `kimpzp:MPZP_DISCOVERY_UNKNOWN` | 1 |
| `mpzp_ru:MPZP_RU_FEED_PRESENT` | 1 |
| `mpzp_ru:MPZP_RU_PARTIAL_RESPONSE` | 1 |
| `mpzp_ru:MPZP_RU_RECORD_UNREADABLE` | 1 |

## Zmiany względem poprzedniego przebiegu

Poprzedni przebieg: 2026-12-24T02:52:48.891026Z (commit `0ae759358117193314d5cb614cc8006392a100ce`). Bez zmian: 13 przypadków.

| Wskaźnik | Poprzednio | Teraz |
|---|---:|---:|
| Odpowiedzi 5xx | 1 | 1 |
| Brak odpowiedzi | 0 | 0 |
| Udane analizy (2xx) | 63 | 14 |
| Analizy `complete` | 0 | 0 |
| Działki z ≥ 1 strefą MPZP | 13 | 0 |
| Działki z ≥ 1 strefą POG | 36 | 9 |
| Czas p50 [ms] | 23517.0 | 21879.2 |
| Czas p95 [ms] | 151460.73499999996 | 77504.56999999999 |

**Kompletność: liczba sprawdzonych sekcji (z liczby sekcji w zakresie)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `10 z 16` | 3 | 0 |
| `10 z 17` | 12 | 2 |
| `11 z 16` | 4 | 1 |
| `11 z 17` | 10 | 2 |
| `12 z 15` | 5 | 0 |
| `12 z 16` | 1 | 1 |
| `12 z 17` | 12 | 1 |
| `13 z 16` | 4 | 0 |
| `13 z 17` | 3 | 0 |
| `7 z 17` | 1 | 1 |
| `8 z 17` | 1 | 1 |
| `9 z 16` | 6 | 4 |
| `9 z 17` | 1 | 1 |

**Kompletność: sekcje, których brakowało**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `buildings` | 63 | 14 |
| `geology` | 2 | 1 |
| `land_cover` | 63 | 14 |
| `landslides` | 7 | 5 |
| `mpzp` | 39 | 8 |
| `mpzp_pog_relation` | 43 | 10 |
| `pog` | 30 | 8 |
| `pog_overlays` | 30 | 8 |
| `terrain` | 14 | 13 |
| `transport` | 63 | 14 |

**Droga (`road_context.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 | 14 |

**Zabudowa sąsiednia (`neighbour_buildings.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 | 14 |

**Zagrożenie powodziowe (`risk_sections[flood]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (intersection)` | 23 | 8 |
| `available (near)` | 18 | 0 |
| `available (none_within_radius)` | 22 | 6 |

**Formy ochrony przyrody (`risk_sections[nature]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (boundary_only)` | 1 | 0 |
| `available (intersection)` | 27 | 11 |
| `available (near)` | 20 | 1 |
| `available (none_within_radius)` | 15 | 2 |

**Wstępna ocena WORP (`preliminary_assessment.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 63 | 14 |

**Dane ewidencyjne EGiB (`egib.status`: status i powód)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 63 | 14 |

### Nowe regresje (1)

| Przypadek | Pole | Poprzednio | Teraz |
|---|---|---|---|
| `real-063-180105-2-0024-227` | `http_status` | 200 | 503 |

### Naprawy (1)

| Przypadek | Pole | Poprzednio | Teraz |
|---|---|---|---|
| `real-055-026401-1-0051-46` | `http_status` | 503 | 200 |

Przypadki dodane do korpusu: —; usunięte: `real-001-146510-8-0502-1-3`, `real-002-146510-8-0310-82-2`, `real-003-146510-8-0504-1`, `real-004-146510-8-0309-1-4`, `real-005-126105-9-0001-580-4`, `real-006-126105-9-0001-49-2`, `real-007-126105-9-0001-540-15`, `real-008-126105-9-0119-181-10`, `real-009-246101-1-0056-155-3`, `real-010-246101-1-0055-68-13`, `real-011-246101-1-0081-7`, `real-012-246101-1-0056-110-1`, `real-013-026201-1-0009-1319-4`, `real-014-026201-1-0010-410-1`, `real-015-026201-1-0015-530`, `real-016-026201-1-0009-579-9`, `real-017-281603-4-0001-496-5`, `real-018-281603-4-0001-358`, `real-019-281603-4-0001-740`, `real-020-281603-4-0002-130`, `real-021-022104-2-0002-352`, `real-022-022104-2-0002-288-20`, `real-023-022104-2-0002-776`, `real-024-022104-2-0002-230-2`, `real-025-281603-4-0001-431-66`, `real-026-281604-5-0011-107`, `real-027-246101-1-0001-1043`, `real-028-246101-1-0004-737-26`, `real-029-246101-1-0004-741-132`, `real-030-026201-1-0009-578-2`, `real-031-141801-4-0701-23-7`, `real-032-141801-4-0701-23-8`, `real-033-141801-5-0042-127-3`, `real-035-306401-1-0056-AR-08-67-1`, `real-037-306401-1-0061-AR-26-2-1`, `real-038-206101-1-0003-172-33`, `real-039-206101-1-0002-1714-17`, `real-040-206101-1-0001-227-1`, `real-043-326201-1-4304-7`, `real-044-161101-2-0084-1223`, `real-046-161101-2-0043-417-9`, `real-049-221101-1-0001-2-1`, `real-050-143202-2-0025-1218`, `real-051-143202-2-0022-726`, `real-052-143202-2-0022-712`, `real-053-026401-1-0026-1544`, `real-059-061404-4-0005-170-1`, `real-060-061404-5-0002-102-1`, `real-062-180105-2-0016-102`.

## Wyniki per działka

| # | case_id | Identyfikator działki | HTTP | status | kod błędu | MPZP | POG | czas [ms] | próby | request_id |
|---:|---|---|---:|---|---|---:|---:|---:|---:|---|
| 1 | `real-034-141801-5-0035-292-6` | `141801_5.0035.292/6` | 200 | partial | — | 0 | 1 | 17 224 | 1 | `live-smoke-20261224030042-001` |
| 2 | `real-036-306401-1-0023-AR-01-56-36` | `306401_1.0023.AR_01.56/36` | 200 | partial | — | 0 | 3 | 20 636 | 1 | `live-smoke-20261224030042-002` |
| 3 | `real-041-326201-1-4001-1-60` | `326201_1.4001.1/60` | 200 | partial | — | 0 | 17 | 83 723 | 1 | `live-smoke-20261224030042-003` |
| 4 | `real-042-326201-1-3005-24-1` | `326201_1.3005.24/1` | 200 | partial | — | 0 | 15 | 74 839 | 1 | `live-smoke-20261224030042-004` |
| 5 | `real-045-161101-2-0073-457` | `161101_2.0073.457` | 200 | partial | — | 0 | 2 | 23 957 | 1 | `live-smoke-20261224030042-005` |
| 6 | `real-047-221101-1-0002-1-6` | `221101_1.0002.1/6` | 200 | partial | — | 0 | 2 | 4 984 | 1 | `live-smoke-20261224030042-006` |
| 7 | `real-048-221101-1-0001-647-4` | `221101_1.0001.647/4` | 200 | partial | — | 0 | 2 | 9 734 | 1 | `live-smoke-20261224030042-007` |
| 8 | `real-054-026401-1-0046-1124` | `026401_1.0046.1124` | 200 | partial | — | 0 | 1 | 40 058 | 1 | `live-smoke-20261224030042-008` |
| 9 | `real-055-026401-1-0051-46` | `026401_1.0051.46` | 200 | partial | — | 0 | 3 | 33 124 | 1 | `live-smoke-20261224030042-009` |
| 10 | `real-056-200502-2-0006-863` | `200502_2.0006.863` | 200 | partial | — | 0 | 0 | 8 683 | 1 | `live-smoke-20261224030042-010` |
| 11 | `real-057-200502-2-0002-599` | `200502_2.0002.599` | 200 | partial | — | 0 | 0 | 20 077 | 1 | `live-smoke-20261224030042-011` |
| 12 | `real-058-200502-2-0002-519` | `200502_2.0002.519` | 200 | partial | — | 0 | 0 | 20 270 | 1 | `live-smoke-20261224030042-012` |
| 13 | `real-061-061404-5-0002-927-1` | `061404_5.0002.927/1` | 200 | partial | — | 0 | 0 | 53 786 | 1 | `live-smoke-20261224030042-013` |
| 14 | `real-063-180105-2-0024-227` | `180105_2.0024.227` | 503 | — | UPSTREAM_UNAVAILABLE | — | — | 33 170 | 1 | `live-smoke-20261224030042-014` |
| 15 | `real-064-180105-2-0013-135` | `180105_2.0013.135` | 200 | partial | — | 0 | 0 | 21 879 | 1 | `live-smoke-20261224030042-015` |

`MPZP`/`POG` — liczba stref w odpowiedzi; `—` oznacza brak sekcji albo błąd (nie zero). Czas dotyczy ostatniej próby, bez oczekiwania na `Retry-After`.
