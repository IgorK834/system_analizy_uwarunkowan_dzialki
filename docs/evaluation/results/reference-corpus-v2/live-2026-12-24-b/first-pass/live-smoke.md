# Live smoke korpusu referencyjnego — 2026-12-24

Przebieg korpusu referencyjnego (64 działek) na żywych usługach (`POST /analyze`), bez zamrożonych obserwacji — różnica względem ewaluacji offline (`evaluate_reference_corpus.py`, tryb `offline`) jest wynikiem tej pracy. W raporcie nie ma tokenów dostępu ani pełnych odpowiedzi.

**Wynik: PASS** — próg: 0 odpowiedzi 5xx i 0 braków odpowiedzi. 5xx: **0**, brak odpowiedzi: **0**, `complete`: **8** z 64 udanych analiz (HTTP 2xx).

## Metadane

| Pole | Wartość |
|---|---|
| Adres API | `http://dzialki-t410-proxy:9000` |
| Korpus | `bk-002-reference` (`sha256:00b1ffb337bc6834…`) |
| Commit | `5971100239dc0d7572f18a2f8e651d6f36183990` |
| Start / koniec (UTC) | 2026-12-24T06:55:48Z / 2026-12-24T07:47:00Z (2124.9 s) |
| Równoległość / limit czasu żądania | 1 / 600 s |
| `force_refresh` | false |
| Ponowienia po HTTP 429 (`Retry-After`) | 0 |

## Podsumowanie

### Statusy HTTP

| HTTP | Przypadki |
|---|---:|
| `200` | 64 |

### Status analizy (`status`, tylko HTTP 2xx)

| status | Przypadki |
|---|---:|
| `partial` | 56 |
| `complete` | 8 |

### Kody błędów (`ErrorResponse.error`)

_brak danych_

### Czasy odpowiedzi

| Miara | ms |
|---|---:|
| p50 | 19 660 |
| p95 | 89 998 |
| maksimum | 152 315 |

### Strefy planistyczne

| Sekcja | Działki z ≥ 1 strefą | Suma stref | HTTP 2xx bez sekcji (`null`) |
|---|---:|---:|---:|
| MPZP (`mpzp_zones`) | 8 | 10 | 0 |
| POG (`pog.zones`) | 37 | 85 | 0 |

Brak sekcji (`null`) nie jest zerem stref, a brak stref nie dowodzi braku ograniczenia — zob. statusy źródeł w odpowiedzi API.

### Kompletność analizy (`completeness`, HTTP 2xx; AU-104)

Liczba sprawdzonych sekcji w zakresie analizy (status `complete` ⇔ wszystkie):

| sprawdzono | Przypadki |
|---|---:|
| `15 z 18` | 11 |
| `14 z 18` | 10 |
| `13 z 17` | 8 |
| `16 z 18` | 8 |
| `13 z 18` | 5 |
| `15 z 17` | 4 |
| `16 z 16` | 4 |
| `17 z 17` | 4 |
| `17 z 18` | 3 |
| `16 z 17` | 2 |
| `10 z 17` | 1 |
| `11 z 18` | 1 |
| `14 z 17` | 1 |
| `8 z 18` | 1 |
| `9 z 18` | 1 |

Sekcje, których brakowało (liczba analiz):

| sekcja | Przypadki |
|---|---:|
| `mpzp` | 46 |
| `mpzp_pog_relation` | 44 |
| `pog` | 30 |
| `pog_overlays` | 30 |
| `terrain` | 14 |
| `land_cover` | 10 |
| `buildings` | 7 |
| `landslides` | 7 |
| `transport` | 5 |
| `geology` | 2 |

Podstawa ustalenia MPZP (analizy ze sprawdzoną sekcją MPZP):

| podstawa | Przypadki |
|---|---:|
| `no_match` | 11 |
| `document_candidate` | 7 |

### Droga i zabudowa sąsiednia (`road_context`, `neighbour_buildings`; BDOT10k, HTTP 2xx)

Statusy rozłączne: `available`, `no_match` (pusty ograniczony zasięg — nie dowód braku drogi), `no_coverage` (powiat bez zaimportowanego wydania — nie brak drogi ani budynków) i `unavailable` (awaria zapytania).

Droga (`road_context.status`):

| status | Przypadki |
|---|---:|
| `available` | 63 |
| `unavailable (QUERY_TIMEOUT)` | 1 |

Zabudowa sąsiednia (`neighbour_buildings.status`):

| status | Przypadki |
|---|---:|
| `available` | 63 |
| `no_match (SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE)` | 1 |

### Zagrożenie powodziowe i formy ochrony przyrody (`risk_sections`; ISOK, GDOŚ, HTTP 2xx; AU-205/206)

Etykieta: `available (relacja)` — sprawdzono w ograniczonym promieniu (`intersection`, `near`, `none_within_radius`; brak obiektu w promieniu nie jest brakiem ograniczenia poza nim) albo status awarii z powodem (`unavailable`/`error` — nigdy brak ograniczenia).

Zagrożenie powodziowe (`risk_sections[flood]`):

| status | Przypadki |
|---|---:|
| `available (intersection)` | 24 |
| `available (none_within_radius)` | 22 |
| `available (near)` | 18 |

Formy ochrony przyrody (`risk_sections[nature]`):

| status | Przypadki |
|---|---:|
| `available (intersection)` | 27 |
| `available (near)` | 20 |
| `available (none_within_radius)` | 16 |
| `available (boundary_only)` | 1 |

Wstępna ocena WORP (`risk_sections[flood].preliminary_assessment`; `contract_required` do potwierdzenia kontraktu):

| status | Przypadki |
|---|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 64 |

Dane ewidencyjne EGiB (`egib`; `contract_required` do potwierdzenia kontraktu powiatu — AU-212):

| status | Przypadki |
|---|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 64 |

Parametry geometrii (długość, szerokość, współczynnik kształtu) obecne w 64 z 64 odpowiedzi; przypadki terenu złożonego (parcels/polygon): 0.

### Ostrzeżenia (`warnings[].code`, HTTP 2xx)

| kod | Przypadki |
|---|---:|
| `KIUT_WARNING` | 64 |
| `MPZP_WARNING` | 64 |
| `NUISANCES_NUISANCE_OBJECTS_NUISANCES_OBJECTS_CONTRACT_REQUIRED` | 64 |
| `NUISANCES_SUBSIDENCE_NUISANCES_SUBSIDENCE_CONTRACT_REQUIRED` | 64 |
| `NUISANCES_WATER_STAGNATION_NUISANCES_WATER_STAGNATION_CONTRACT_REQUIRED` | 64 |
| `SOILS_WARNING` | 64 |
| `SPECIAL_ZONES_CLOSED_AREAS_SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE` | 64 |
| `SPECIAL_ZONES_CEMETERIES_SPECIAL_ZONES_NO_FEATURES_IN_RADIUS` | 48 |
| `HERITAGE_REGISTER_WMS_POINT_PROBE_ONLY` | 45 |
| `POWER_LINES_SEARCH_RADIUS_EXHAUSTED` | 39 |
| `NUISANCES_ASBESTOS_NUISANCES_ASBESTOS_NO_RECORDS_IN_RADIUS` | 30 |
| `NO_LOCAL_RELEASE` | 27 |
| `OUZ_DATA_UNAVAILABLE` | 27 |
| `POG_DISCOVERY_ONLY` | 27 |
| `POG_RU_CATALOG_SOURCE` | 27 |
| `MPZP_POG_INPUT_INCOMPLETE` | 26 |
| `POG_EMPTY_RESPONSE_NOT_ABSENCE` | 23 |
| `POG_NOT_FOUND_IN_SOURCE` | 23 |
| `POG_SCENARIO_UNKNOWN` | 23 |
| `POG_TOPOLOGICAL_SLIVERS_OMITTED` | 22 |
| `HERITAGE_WARNING` | 19 |
| `MPZP_DISCOVERY_UNKNOWN` | 19 |
| `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` | 19 |
| `GDOS_WARNING` | 18 |
| `NMT_RELIEF_WARNING` | 15 |
| `MPZP_DISCOVERY_UNAVAILABLE` | 13 |
| `POG_TRANSITIONAL_STATUS` | 11 |
| `MPZP_NOT_FOUND` | 10 |
| `NMT_CROSSCHECK_DIFF` | 10 |
| `NMT_WARNING` | 10 |
| `SPECIAL_ZONES_CEMETERIES_SPECIAL_ZONES_CEMETERIES_PARTIAL_COVERAGE` | 9 |
| `MPZP_VECTOR_UNAVAILABLE` | 8 |
| `ISOK_WARNING` | 7 |
| `LAND_COVER_SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE` | 7 |
| `POG_COVERAGE_PARTIAL` | 7 |
| `NEIGHBOUR_BUILDINGS_WARNING` | 6 |
| `ADDITIONAL_NOISE_ADDITIONAL_SERVICE_ERROR` | 5 |
| `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` | 4 |
| `MPZP_POG_COMPATIBILITY_UNKNOWN` | 4 |
| `MPZP_POG_PAIRS_NOT_SPATIAL` | 4 |
| `POWER_LINES_WARNING` | 4 |
| `ROAD_CONTEXT_WARNING` | 4 |
| `ZONE_NOT_IN_DOCUMENT` | 4 |
| `LAND_COVER_WARNING` | 3 |
| `MPZP_ACT_TEXT_MAY_BE_AMENDED` | 3 |
| `POG_RU_LAYER_UNAVAILABLE` | 3 |
| `POWER_LINES_SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE` | 3 |
| `ZONE_SECTION_AMBIGUOUS` | 3 |
| `MPZP_ACT_CHAIN_UNRESOLVED` | 2 |
| `MPZP_MULTIPLE_ACTS_AT_POINT` | 2 |
| `GEOLOGY_GEOLOGY_CONDITIONS_PARTIALLY_MAPPED` | 1 |
| `GEOLOGY_GEOLOGY_RESPONSE_TRUNCATED` | 1 |
| `KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `MARKET_MARKET_RESULT_LIMIT_EXCEEDED` | 1 |
| `MPZP_CHANNEL_MISMATCH` | 1 |
| `MPZP_ONLY_NON_BINDING_ACTS` | 1 |
| `NEIGHBOUR_BUILDINGS_SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE` | 1 |
| `PARAMETER_CONFLICT` | 1 |
| `POG_IMPORT_PENDING` | 1 |
| `POG_IMPORT_QUEUED` | 1 |
| `POG_RU_GEOMETRY_AXIS_SUSPECT` | 1 |
| `ROAD_CONTEXT_QUERY_TIMEOUT` | 1 |


### Kody kanałów MPZP (`mpzp_status.channels[].reason_codes`, HTTP 2xx)

| kanał:kod | Przypadki |
|---|---:|
| `mpzp_ru:MPZP_RU_NO_ACT_AT_PARCEL` | 35 |
| `mpzp_ru:MPZP_RU_FEED_PRESENT` | 21 |
| `kimpzp:MPZP_DISCOVERY_UNKNOWN` | 19 |
| `kimpzp:KIMPZP_NO_RESULT_FOR_AREA` | 16 |
| `kimpzp:KIMPZP_UNRECOGNIZED_RESPONSE` | 15 |
| `mpzp_ru:MPZP_RU_FEED_ABSENT` | 14 |
| `kimpzp:KIMPZP_SERVICE_ERROR` | 13 |
| `kimpzp:MPZP_DISCOVERY_UNAVAILABLE` | 13 |
| `mpzp_ru:MPZP_RU_GEOMETRY_AXIS_SUSPECT` | 7 |
| `kimpzp:KIMPZP_NO_RESULT_UNVERIFIED` | 4 |
| `mpzp_ru:MPZP_RU_PARTIAL_RESPONSE` | 3 |
| `mpzp_ru:MPZP_RU_RECORD_UNREADABLE` | 3 |
| `kimpzp:MPZP_MULTIPLE_ACTS_AT_POINT` | 2 |
| `kimpzp:KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `mpzp_ru:MPZP_RU_GEOMETRY_UNUSABLE` | 1 |

## Zmiany względem poprzedniego przebiegu

Poprzedni przebieg: 2026-12-24T02:52:48.891026Z (commit `0ae759358117193314d5cb614cc8006392a100ce`). Bez zmian: 50 przypadków.

| Wskaźnik | Poprzednio | Teraz |
|---|---:|---:|
| Odpowiedzi 5xx | 1 | 0 |
| Brak odpowiedzi | 0 | 0 |
| Udane analizy (2xx) | 63 | 64 |
| Analizy `complete` | 0 | 8 |
| Działki z ≥ 1 strefą MPZP | 13 | 8 |
| Działki z ≥ 1 strefą POG | 36 | 37 |
| Czas p50 [ms] | 23517.0 | 19659.75 |
| Czas p95 [ms] | 151460.73499999996 | 89997.77999999993 |

**Kompletność: liczba sprawdzonych sekcji (z liczby sekcji w zakresie)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `10 z 16` | 3 | 0 |
| `10 z 17` | 12 | 1 |
| `11 z 16` | 4 | 0 |
| `11 z 17` | 10 | 0 |
| `11 z 18` | 0 | 1 |
| `12 z 15` | 5 | 0 |
| `12 z 16` | 1 | 0 |
| `12 z 17` | 12 | 0 |
| `13 z 16` | 4 | 0 |
| `13 z 17` | 3 | 8 |
| `13 z 18` | 0 | 5 |
| `14 z 17` | 0 | 1 |
| `14 z 18` | 0 | 10 |
| `15 z 17` | 0 | 4 |
| `15 z 18` | 0 | 11 |
| `16 z 16` | 0 | 4 |
| `16 z 17` | 0 | 2 |
| `16 z 18` | 0 | 8 |
| `17 z 17` | 0 | 4 |
| `17 z 18` | 0 | 3 |
| `7 z 17` | 1 | 0 |
| `8 z 17` | 1 | 0 |
| `8 z 18` | 0 | 1 |
| `9 z 16` | 6 | 0 |
| `9 z 17` | 1 | 0 |
| `9 z 18` | 0 | 1 |

**Kompletność: sekcje, których brakowało**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `buildings` | 63 | 7 |
| `geology` | 2 | 2 |
| `land_cover` | 63 | 10 |
| `landslides` | 7 | 7 |
| `mpzp` | 39 | 46 |
| `mpzp_pog_relation` | 43 | 44 |
| `pog` | 30 | 30 |
| `pog_overlays` | 30 | 30 |
| `terrain` | 14 | 14 |
| `transport` | 63 | 5 |

**Droga (`road_context.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available` | 0 | 63 |
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 | 0 |
| `unavailable (QUERY_TIMEOUT)` | 0 | 1 |

**Zabudowa sąsiednia (`neighbour_buildings.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available` | 0 | 63 |
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 | 0 |
| `no_match (SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE)` | 0 | 1 |

**Zagrożenie powodziowe (`risk_sections[flood]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (intersection)` | 23 | 24 |
| `available (near)` | 18 | 18 |
| `available (none_within_radius)` | 22 | 22 |

**Formy ochrony przyrody (`risk_sections[nature]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (boundary_only)` | 1 | 1 |
| `available (intersection)` | 27 | 27 |
| `available (near)` | 20 | 20 |
| `available (none_within_radius)` | 15 | 16 |

**Wstępna ocena WORP (`preliminary_assessment.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 63 | 64 |

**Dane ewidencyjne EGiB (`egib.status`: status i powód)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 63 | 64 |

### Nowe regresje (5)

| Przypadek | Pole | Poprzednio | Teraz |
|---|---|---|---|
| `real-014-026201-1-0010-410-1` | `mpzp_zone_count` | 1 | 0 |
| `real-021-022104-2-0002-352` | `mpzp_zone_count` | 1 | 0 |
| `real-022-022104-2-0002-288-20` | `mpzp_zone_count` | 1 | 0 |
| `real-023-022104-2-0002-776` | `mpzp_zone_count` | 1 | 0 |
| `real-024-022104-2-0002-230-2` | `mpzp_zone_count` | 2 | 0 |

### Naprawy (9)

| Przypadek | Pole | Poprzednio | Teraz |
|---|---|---|---|
| `real-013-026201-1-0009-1319-4` | `analysis_status` | partial | complete |
| `real-015-026201-1-0015-530` | `analysis_status` | partial | complete |
| `real-016-026201-1-0009-579-9` | `analysis_status` | partial | complete |
| `real-030-026201-1-0009-578-2` | `analysis_status` | partial | complete |
| `real-050-143202-2-0025-1218` | `analysis_status` | partial | complete |
| `real-051-143202-2-0022-726` | `analysis_status` | partial | complete |
| `real-052-143202-2-0022-712` | `analysis_status` | partial | complete |
| `real-053-026401-1-0026-1544` | `analysis_status` | partial | complete |
| `real-055-026401-1-0051-46` | `http_status` | 503 | 200 |

## Wyniki per działka

| # | case_id | Identyfikator działki | HTTP | status | kod błędu | MPZP | POG | czas [ms] | próby | request_id |
|---:|---|---|---:|---|---|---:|---:|---:|---:|---|
| 1 | `real-001-146510-8-0502-1-3` | `146510_8.0502.1/3` | 200 | partial | — | 0 | 0 | 50 414 | 1 | `live-smoke-20261224065548-001` |
| 2 | `real-002-146510-8-0310-82-2` | `146510_8.0310.82/2` | 200 | partial | — | 0 | 0 | 50 944 | 1 | `live-smoke-20261224065548-002` |
| 3 | `real-003-146510-8-0504-1` | `146510_8.0504.1` | 200 | partial | — | 0 | 0 | 50 143 | 1 | `live-smoke-20261224065548-003` |
| 4 | `real-004-146510-8-0309-1-4` | `146510_8.0309.1/4` | 200 | partial | — | 0 | 0 | 45 360 | 1 | `live-smoke-20261224065548-004` |
| 5 | `real-005-126105-9-0001-580-4` | `126105_9.0001.580/4` | 200 | partial | — | 1 | 0 | 92 249 | 1 | `live-smoke-20261224065548-005` |
| 6 | `real-006-126105-9-0001-49-2` | `126105_9.0001.49/2` | 200 | partial | — | 1 | 0 | 143 631 | 1 | `live-smoke-20261224065548-006` |
| 7 | `real-007-126105-9-0001-540-15` | `126105_9.0001.540/15` | 200 | partial | — | 2 | 0 | 152 315 | 1 | `live-smoke-20261224065548-007` |
| 8 | `real-008-126105-9-0119-181-10` | `126105_9.0119.181/10` | 200 | partial | — | 1 | 0 | 137 313 | 1 | `live-smoke-20261224065548-008` |
| 9 | `real-009-246101-1-0056-155-3` | `246101_1.0056.155/3` | 200 | partial | — | 0 | 1 | 31 752 | 1 | `live-smoke-20261224065548-009` |
| 10 | `real-010-246101-1-0055-68-13` | `246101_1.0055.68/13` | 200 | partial | — | 0 | 1 | 15 490 | 1 | `live-smoke-20261224065548-010` |
| 11 | `real-011-246101-1-0081-7` | `246101_1.0081.7` | 200 | partial | — | 0 | 1 | 30 291 | 1 | `live-smoke-20261224065548-011` |
| 12 | `real-012-246101-1-0056-110-1` | `246101_1.0056.110/1` | 200 | partial | — | 0 | 1 | 19 508 | 1 | `live-smoke-20261224065548-012` |
| 13 | `real-013-026201-1-0009-1319-4` | `026201_1.0009.1319/4` | 200 | complete | — | 2 | 1 | 24 963 | 1 | `live-smoke-20261224065548-013` |
| 14 | `real-014-026201-1-0010-410-1` | `026201_1.0010.410/1` | 200 | partial | — | 0 | 1 | 20 708 | 1 | `live-smoke-20261224065548-014` |
| 15 | `real-015-026201-1-0015-530` | `026201_1.0015.530` | 200 | complete | — | 1 | 2 | 20 113 | 1 | `live-smoke-20261224065548-015` |
| 16 | `real-016-026201-1-0009-579-9` | `026201_1.0009.579/9` | 200 | complete | — | 1 | 1 | 17 867 | 1 | `live-smoke-20261224065548-016` |
| 17 | `real-017-281603-4-0001-496-5` | `281603_4.0001.496/5` | 200 | partial | — | 0 | 0 | 13 813 | 1 | `live-smoke-20261224065548-017` |
| 18 | `real-018-281603-4-0001-358` | `281603_4.0001.358` | 200 | partial | — | 0 | 0 | 12 186 | 1 | `live-smoke-20261224065548-018` |
| 19 | `real-019-281603-4-0001-740` | `281603_4.0001.740` | 200 | partial | — | 0 | 0 | 14 368 | 1 | `live-smoke-20261224065548-019` |
| 20 | `real-020-281603-4-0002-130` | `281603_4.0002.130` | 200 | partial | — | 0 | 0 | 16 295 | 1 | `live-smoke-20261224065548-020` |
| 21 | `real-021-022104-2-0002-352` | `022104_2.0002.352` | 200 | partial | — | 0 | 0 | 21 942 | 1 | `live-smoke-20261224065548-021` |
| 22 | `real-022-022104-2-0002-288-20` | `022104_2.0002.288/20` | 200 | partial | — | 0 | 0 | 12 437 | 1 | `live-smoke-20261224065548-022` |
| 23 | `real-023-022104-2-0002-776` | `022104_2.0002.776` | 200 | partial | — | 0 | 0 | 11 854 | 1 | `live-smoke-20261224065548-023` |
| 24 | `real-024-022104-2-0002-230-2` | `022104_2.0002.230/2` | 200 | partial | — | 0 | 0 | 12 206 | 1 | `live-smoke-20261224065548-024` |
| 25 | `real-025-281603-4-0001-431-66` | `281603_4.0001.431/66` | 200 | partial | — | 0 | 0 | 15 316 | 1 | `live-smoke-20261224065548-025` |
| 26 | `real-026-281604-5-0011-107` | `281604_5.0011.107` | 200 | partial | — | 0 | 0 | 16 340 | 1 | `live-smoke-20261224065548-026` |
| 27 | `real-027-246101-1-0001-1043` | `246101_1.0001.1043` | 200 | partial | — | 0 | 1 | 14 694 | 1 | `live-smoke-20261224065548-027` |
| 28 | `real-028-246101-1-0004-737-26` | `246101_1.0004.737/26` | 200 | partial | — | 0 | 2 | 15 830 | 1 | `live-smoke-20261224065548-028` |
| 29 | `real-029-246101-1-0004-741-132` | `246101_1.0004.741/132` | 200 | partial | — | 0 | 2 | 13 575 | 1 | `live-smoke-20261224065548-029` |
| 30 | `real-030-026201-1-0009-578-2` | `026201_1.0009.578/2` | 200 | complete | — | 1 | 1 | 23 779 | 1 | `live-smoke-20261224065548-030` |
| 31 | `real-031-141801-4-0701-23-7` | `141801_4.0701.23/7` | 200 | partial | — | 0 | 1 | 18 149 | 1 | `live-smoke-20261224065548-031` |
| 32 | `real-032-141801-4-0701-23-8` | `141801_4.0701.23/8` | 200 | partial | — | 0 | 1 | 16 235 | 1 | `live-smoke-20261224065548-032` |
| 33 | `real-033-141801-5-0042-127-3` | `141801_5.0042.127/3` | 200 | partial | — | 0 | 1 | 18 564 | 1 | `live-smoke-20261224065548-033` |
| 34 | `real-034-141801-5-0035-292-6` | `141801_5.0035.292/6` | 200 | partial | — | 0 | 1 | 26 965 | 1 | `live-smoke-20261224065548-034` |
| 35 | `real-035-306401-1-0056-AR-08-67-1` | `306401_1.0056.AR_08.67/1` | 200 | partial | — | 0 | 1 | 13 974 | 1 | `live-smoke-20261224065548-035` |
| 36 | `real-036-306401-1-0023-AR-01-56-36` | `306401_1.0023.AR_01.56/36` | 200 | partial | — | 0 | 3 | 19 811 | 1 | `live-smoke-20261224065548-036` |
| 37 | `real-037-306401-1-0061-AR-26-2-1` | `306401_1.0061.AR_26.2/1` | 200 | partial | — | 0 | 1 | 16 515 | 1 | `live-smoke-20261224065548-037` |
| 38 | `real-038-206101-1-0003-172-33` | `206101_1.0003.172/33` | 200 | partial | — | 0 | 1 | 13 855 | 1 | `live-smoke-20261224065548-038` |
| 39 | `real-039-206101-1-0002-1714-17` | `206101_1.0002.1714/17` | 200 | partial | — | 0 | 3 | 29 458 | 1 | `live-smoke-20261224065548-039` |
| 40 | `real-040-206101-1-0001-227-1` | `206101_1.0001.227/1` | 200 | partial | — | 0 | 2 | 11 434 | 1 | `live-smoke-20261224065548-040` |
| 41 | `real-041-326201-1-4001-1-60` | `326201_1.4001.1/60` | 200 | partial | — | 0 | 17 | 77 240 | 1 | `live-smoke-20261224065548-041` |
| 42 | `real-042-326201-1-3005-24-1` | `326201_1.3005.24/1` | 200 | partial | — | 0 | 15 | 69 401 | 1 | `live-smoke-20261224065548-042` |
| 43 | `real-043-326201-1-4304-7` | `326201_1.4304.7` | 200 | partial | — | 0 | 2 | 59 976 | 1 | `live-smoke-20261224065548-043` |
| 44 | `real-044-161101-2-0084-1223` | `161101_2.0084.1223` | 200 | partial | — | 0 | 3 | 12 644 | 1 | `live-smoke-20261224065548-044` |
| 45 | `real-045-161101-2-0073-457` | `161101_2.0073.457` | 200 | partial | — | 0 | 2 | 16 433 | 1 | `live-smoke-20261224065548-045` |
| 46 | `real-046-161101-2-0043-417-9` | `161101_2.0043.417/9` | 200 | partial | — | 0 | 3 | 13 319 | 1 | `live-smoke-20261224065548-046` |
| 47 | `real-047-221101-1-0002-1-6` | `221101_1.0002.1/6` | 200 | partial | — | 0 | 2 | 5 482 | 1 | `live-smoke-20261224065548-047` |
| 48 | `real-048-221101-1-0001-647-4` | `221101_1.0001.647/4` | 200 | partial | — | 0 | 2 | 41 085 | 1 | `live-smoke-20261224065548-048` |
| 49 | `real-049-221101-1-0001-2-1` | `221101_1.0001.2/1` | 200 | partial | — | 0 | 1 | 26 563 | 1 | `live-smoke-20261224065548-049` |
| 50 | `real-050-143202-2-0025-1218` | `143202_2.0025.1218` | 200 | complete | — | 0 | 1 | 34 891 | 1 | `live-smoke-20261224065548-050` |
| 51 | `real-051-143202-2-0022-726` | `143202_2.0022.726` | 200 | complete | — | 0 | 1 | 17 781 | 1 | `live-smoke-20261224065548-051` |
| 52 | `real-052-143202-2-0022-712` | `143202_2.0022.712` | 200 | complete | — | 0 | 1 | 18 481 | 1 | `live-smoke-20261224065548-052` |
| 53 | `real-053-026401-1-0026-1544` | `026401_1.0026.1544` | 200 | complete | — | 0 | 1 | 31 368 | 1 | `live-smoke-20261224065548-053` |
| 54 | `real-054-026401-1-0046-1124` | `026401_1.0046.1124` | 200 | partial | — | 0 | 1 | 61 522 | 1 | `live-smoke-20261224065548-054` |
| 55 | `real-055-026401-1-0051-46` | `026401_1.0051.46` | 200 | partial | — | 0 | 3 | 47 147 | 1 | `live-smoke-20261224065548-055` |
| 56 | `real-056-200502-2-0006-863` | `200502_2.0006.863` | 200 | partial | — | 0 | 0 | 42 769 | 1 | `live-smoke-20261224065548-056` |
| 57 | `real-057-200502-2-0002-599` | `200502_2.0002.599` | 200 | partial | — | 0 | 0 | 11 747 | 1 | `live-smoke-20261224065548-057` |
| 58 | `real-058-200502-2-0002-519` | `200502_2.0002.519` | 200 | partial | — | 0 | 0 | 11 693 | 1 | `live-smoke-20261224065548-058` |
| 59 | `real-059-061404-4-0005-170-1` | `061404_4.0005.170/1` | 200 | partial | — | 0 | 0 | 36 872 | 1 | `live-smoke-20261224065548-059` |
| 60 | `real-060-061404-5-0002-102-1` | `061404_5.0002.102/1` | 200 | partial | — | 0 | 0 | 52 406 | 1 | `live-smoke-20261224065548-060` |
| 61 | `real-061-061404-5-0002-927-1` | `061404_5.0002.927/1` | 200 | partial | — | 0 | 0 | 60 696 | 1 | `live-smoke-20261224065548-061` |
| 62 | `real-062-180105-2-0016-102` | `180105_2.0016.102` | 200 | partial | — | 0 | 0 | 17 929 | 1 | `live-smoke-20261224065548-062` |
| 63 | `real-063-180105-2-0024-227` | `180105_2.0024.227` | 200 | partial | — | 0 | 0 | 40 280 | 1 | `live-smoke-20261224065548-063` |
| 64 | `real-064-180105-2-0013-135` | `180105_2.0013.135` | 200 | partial | — | 0 | 0 | 13 930 | 1 | `live-smoke-20261224065548-064` |

`MPZP`/`POG` — liczba stref w odpowiedzi; `—` oznacza brak sekcji albo błąd (nie zero). Czas dotyczy ostatniej próby, bez oczekiwania na `Retry-After`.
