# Live smoke korpusu referencyjnego — 2026-12-24

Przebieg korpusu referencyjnego (64 działek) na żywych usługach (`POST /analyze`), bez zamrożonych obserwacji — różnica względem ewaluacji offline (`evaluate_reference_corpus.py`, tryb `offline`) jest wynikiem tej pracy. W raporcie nie ma tokenów dostępu ani pełnych odpowiedzi.

**Wynik: FAIL** — próg: 0 odpowiedzi 5xx i 0 braków odpowiedzi. 5xx: **1**, brak odpowiedzi: **0**, `complete`: **0** z 63 udanych analiz (HTTP 2xx).

## Metadane

| Pole | Wartość |
|---|---|
| Adres API | `http://dzialki-t407-proxy:9000` |
| Korpus | `bk-002-reference` (`sha256:00b1ffb337bc6834…`) |
| Commit | `0ae759358117193314d5cb614cc8006392a100ce` |
| Start / koniec (UTC) | 2026-12-24T02:01:31Z / 2026-12-24T02:52:48Z (3077.7 s) |
| Równoległość / limit czasu żądania | 1 / 450 s |
| `force_refresh` | false |
| Ponowienia po HTTP 429 (`Retry-After`) | 0 |

## Podsumowanie

### Statusy HTTP

| HTTP | Przypadki |
|---|---:|
| `200` | 63 |
| `503` | 1 |

### Status analizy (`status`, tylko HTTP 2xx)

| status | Przypadki |
|---|---:|
| `partial` | 63 |

### Kody błędów (`ErrorResponse.error`)

| kod | Przypadki |
|---|---:|
| `UPSTREAM_UNAVAILABLE` | 1 |

### Czasy odpowiedzi

| Miara | ms |
|---|---:|
| p50 | 23 517 |
| p95 | 151 461 |
| maksimum | 162 859 |

### Strefy planistyczne

| Sekcja | Działki z ≥ 1 strefą | Suma stref | HTTP 2xx bez sekcji (`null`) |
|---|---:|---:|---:|
| MPZP (`mpzp_zones`) | 13 | 16 | 0 |
| POG (`pog.zones`) | 36 | 82 | 0 |

Brak sekcji (`null`) nie jest zerem stref, a brak stref nie dowodzi braku ograniczenia — zob. statusy źródeł w odpowiedzi API.

### Kompletność analizy (`completeness`, HTTP 2xx; AU-104)

Liczba sprawdzonych sekcji w zakresie analizy (status `complete` ⇔ wszystkie):

| sprawdzono | Przypadki |
|---|---:|
| `10 z 17` | 12 |
| `12 z 17` | 12 |
| `11 z 17` | 10 |
| `9 z 16` | 6 |
| `12 z 15` | 5 |
| `11 z 16` | 4 |
| `13 z 16` | 4 |
| `10 z 16` | 3 |
| `13 z 17` | 3 |
| `12 z 16` | 1 |
| `7 z 17` | 1 |
| `8 z 17` | 1 |
| `9 z 17` | 1 |

Sekcje, których brakowało (liczba analiz):

| sekcja | Przypadki |
|---|---:|
| `buildings` | 63 |
| `land_cover` | 63 |
| `transport` | 63 |
| `mpzp_pog_relation` | 43 |
| `mpzp` | 39 |
| `pog` | 30 |
| `pog_overlays` | 30 |
| `terrain` | 14 |
| `landslides` | 7 |
| `geology` | 2 |

Podstawa ustalenia MPZP (analizy ze sprawdzoną sekcją MPZP):

| podstawa | Przypadki |
|---|---:|
| `no_match` | 14 |
| `document_candidate` | 10 |

### Droga i zabudowa sąsiednia (`road_context`, `neighbour_buildings`; BDOT10k, HTTP 2xx)

Statusy rozłączne: `available`, `no_match` (pusty ograniczony zasięg — nie dowód braku drogi), `no_coverage` (powiat bez zaimportowanego wydania — nie brak drogi ani budynków) i `unavailable` (awaria zapytania).

Droga (`road_context.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 |

Zabudowa sąsiednia (`neighbour_buildings.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 |

### Zagrożenie powodziowe i formy ochrony przyrody (`risk_sections`; ISOK, GDOŚ, HTTP 2xx; AU-205/206)

Etykieta: `available (relacja)` — sprawdzono w ograniczonym promieniu (`intersection`, `near`, `none_within_radius`; brak obiektu w promieniu nie jest brakiem ograniczenia poza nim) albo status awarii z powodem (`unavailable`/`error` — nigdy brak ograniczenia).

Zagrożenie powodziowe (`risk_sections[flood]`):

| status | Przypadki |
|---|---:|
| `available (intersection)` | 23 |
| `available (none_within_radius)` | 22 |
| `available (near)` | 18 |

Formy ochrony przyrody (`risk_sections[nature]`):

| status | Przypadki |
|---|---:|
| `available (intersection)` | 27 |
| `available (near)` | 20 |
| `available (none_within_radius)` | 15 |
| `available (boundary_only)` | 1 |

Wstępna ocena WORP (`risk_sections[flood].preliminary_assessment`; `contract_required` do potwierdzenia kontraktu):

| status | Przypadki |
|---|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 63 |

Dane ewidencyjne EGiB (`egib`; `contract_required` do potwierdzenia kontraktu powiatu — AU-212):

| status | Przypadki |
|---|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 63 |

Parametry geometrii (długość, szerokość, współczynnik kształtu) obecne w 63 z 63 odpowiedzi; przypadki terenu złożonego (parcels/polygon): 0.

### Ostrzeżenia (`warnings[].code`, HTTP 2xx)

| kod | Przypadki |
|---|---:|
| `KIUT_WARNING` | 63 |
| `LAND_COVER_NO_ACTIVE_RELEASE` | 63 |
| `MPZP_WARNING` | 63 |
| `NEIGHBOUR_BUILDINGS_NO_ACTIVE_RELEASE` | 63 |
| `NUISANCES_NUISANCE_OBJECTS_NUISANCES_OBJECTS_CONTRACT_REQUIRED` | 63 |
| `NUISANCES_SUBSIDENCE_NUISANCES_SUBSIDENCE_CONTRACT_REQUIRED` | 63 |
| `NUISANCES_WATER_STAGNATION_NUISANCES_WATER_STAGNATION_CONTRACT_REQUIRED` | 63 |
| `POWER_LINES_NO_ACTIVE_RELEASE` | 63 |
| `ROAD_CONTEXT_NO_ACTIVE_RELEASE` | 63 |
| `SOILS_WARNING` | 63 |
| `SPECIAL_ZONES_CEMETERIES_SPECIAL_ZONES_CEMETERIES_NO_BDOT_RELEASE` | 63 |
| `SPECIAL_ZONES_CLOSED_AREAS_SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE` | 63 |
| `HERITAGE_REGISTER_WMS_POINT_PROBE_ONLY` | 44 |
| `NUISANCES_ASBESTOS_NUISANCES_ASBESTOS_NO_RECORDS_IN_RADIUS` | 30 |
| `NO_LOCAL_RELEASE` | 27 |
| `OUZ_DATA_UNAVAILABLE` | 27 |
| `POG_DISCOVERY_ONLY` | 27 |
| `POG_RU_CATALOG_SOURCE` | 27 |
| `MPZP_POG_INPUT_INCOMPLETE` | 25 |
| `POG_SCENARIO_UNKNOWN` | 23 |
| `NMT_WARNING` | 22 |
| `POG_TOPOLOGICAL_SLIVERS_OMITTED` | 22 |
| `HERITAGE_WARNING` | 19 |
| `GDOS_WARNING` | 18 |
| `POG_EMPTY_RESPONSE_NOT_ABSENCE` | 18 |
| `POG_NOT_FOUND_IN_SOURCE` | 18 |
| `NMT_RELIEF_WARNING` | 15 |
| `MPZP_DISCOVERY_UNAVAILABLE` | 13 |
| `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` | 13 |
| `MPZP_NOT_FOUND` | 13 |
| `MPZP_VECTOR_UNAVAILABLE` | 13 |
| `POG_TRANSITIONAL_STATUS` | 10 |
| `NMT_CROSSCHECK_DIFF` | 9 |
| `ISOK_WARNING` | 7 |
| `MPZP_DISCOVERY_UNKNOWN` | 7 |
| `POG_COVERAGE_PARTIAL` | 7 |
| `ZONE_SECTION_AMBIGUOUS` | 6 |
| `MPZP_DOCUMENT_OR_SYMBOL_MISSING` | 5 |
| `MPZP_LOOKUP_NUMBER_NOT_IN_RU` | 5 |
| `MPZP_POG_COMPATIBILITY_UNKNOWN` | 5 |
| `MPZP_POG_PAIRS_NOT_SPATIAL` | 5 |
| `POG_SOURCE_UNAVAILABLE` | 5 |
| `ADDITIONAL_NOISE_ADDITIONAL_SERVICE_ERROR` | 4 |
| `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` | 4 |
| `POG_RU_LAYER_UNAVAILABLE` | 4 |
| `MPZP_ACT_TEXT_MAY_BE_AMENDED` | 3 |
| `MPZP_LOOKUP_MATCHED` | 3 |
| `PARAMETER_CONFLICT` | 3 |
| `ZONE_NOT_IN_DOCUMENT` | 3 |
| `MPZP_ACT_CHAIN_UNRESOLVED` | 2 |
| `MPZP_MULTIPLE_ACTS_AT_POINT` | 2 |
| `GEOLOGY_GEOLOGY_CONDITIONS_PARTIALLY_MAPPED` | 1 |
| `GEOLOGY_GEOLOGY_RESPONSE_TRUNCATED` | 1 |
| `KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `MARKET_MARKET_RESULT_LIMIT_EXCEEDED` | 1 |
| `MPZP_ONLY_NON_BINDING_ACTS` | 1 |
| `POG_RU_GEOMETRY_AXIS_SUSPECT` | 1 |


### Kody kanałów MPZP (`mpzp_status.channels[].reason_codes`, HTTP 2xx)

| kanał:kod | Przypadki |
|---|---:|
| `mpzp_ru:MPZP_RU_NO_ACT_AT_PARCEL` | 31 |
| `kimpzp:KIMPZP_NO_RESULT_FOR_AREA` | 18 |
| `mpzp_ru:MPZP_RU_FEED_PRESENT` | 17 |
| `mpzp_ru:MPZP_RU_FEED_ABSENT` | 14 |
| `kimpzp:KIMPZP_SERVICE_ERROR` | 13 |
| `kimpzp:MPZP_DISCOVERY_UNAVAILABLE` | 13 |
| `kimpzp:MPZP_DISCOVERY_UNKNOWN` | 7 |
| `mpzp_ru:MPZP_RU_TRANSPORT_ERROR` | 7 |
| `mpzp_ru:MPZP_RU_UNAVAILABLE` | 7 |
| `mpzp_ru:MPZP_RU_GEOMETRY_AXIS_SUSPECT` | 6 |
| `mpzp_ru:MPZP_RU_PARTIAL_RESPONSE` | 5 |
| `kimpzp:KIMPZP_NO_RESULT_UNVERIFIED` | 4 |
| `kimpzp:KIMPZP_UNRECOGNIZED_RESPONSE` | 3 |
| `mpzp_ru:MPZP_RU_RECORD_UNREADABLE` | 3 |
| `kimpzp:MPZP_MULTIPLE_ACTS_AT_POINT` | 2 |
| `kimpzp:KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `mpzp_ru:MPZP_RU_GEOMETRY_UNUSABLE` | 1 |

## Zmiany względem poprzedniego przebiegu

Poprzedni przebieg: 2026-12-23T20:31:47.358599Z (commit `4b5f82ee9e77e83b31fc70c1a2d2bf2e72fba86e`). Bez zmian: 61 przypadków.

| Wskaźnik | Poprzednio | Teraz |
|---|---:|---:|
| Odpowiedzi 5xx | 1 | 1 |
| Brak odpowiedzi | 0 | 0 |
| Udane analizy (2xx) | 63 | 63 |
| Analizy `complete` | 0 | 0 |
| Działki z ≥ 1 strefą MPZP | 12 | 13 |
| Działki z ≥ 1 strefą POG | 36 | 36 |
| Czas p50 [ms] | 28764.6 | 23517.0 |
| Czas p95 [ms] | 51382.954999999994 | 151460.73499999996 |

**Kompletność: liczba sprawdzonych sekcji (z liczby sekcji w zakresie)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `10 z 15` | 1 | 0 |
| `10 z 16` | 2 | 3 |
| `10 z 17` | 3 | 12 |
| `11 z 15` | 2 | 0 |
| `11 z 16` | 5 | 4 |
| `11 z 17` | 13 | 10 |
| `12 z 15` | 0 | 5 |
| `12 z 16` | 3 | 1 |
| `12 z 17` | 2 | 12 |
| `13 z 16` | 0 | 4 |
| `13 z 17` | 0 | 3 |
| `6 z 17` | 2 | 0 |
| `7 z 16` | 2 | 0 |
| `7 z 17` | 2 | 1 |
| `8 z 16` | 5 | 0 |
| `8 z 17` | 7 | 1 |
| `9 z 15` | 1 | 0 |
| `9 z 16` | 3 | 6 |
| `9 z 17` | 10 | 1 |

**Kompletność: sekcje, których brakowało**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `buildings` | 63 | 63 |
| `flood` | 15 | 0 |
| `geology` | 3 | 2 |
| `land_cover` | 63 | 63 |
| `landslides` | 7 | 7 |
| `mpzp` | 43 | 39 |
| `mpzp_pog_relation` | 43 | 43 |
| `nature` | 48 | 0 |
| `pog` | 30 | 30 |
| `pog_overlays` | 30 | 30 |
| `terrain` | 33 | 14 |
| `transport` | 63 | 63 |

**Droga (`road_context.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 | 63 |

**Zabudowa sąsiednia (`neighbour_buildings.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 | 63 |

**Zagrożenie powodziowe (`risk_sections[flood]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (intersection)` | 14 | 23 |
| `available (near)` | 15 | 18 |
| `available (none_within_radius)` | 19 | 22 |
| `unavailable (INVALID_RESPONSE)` | 11 | 0 |
| `unavailable (SERVICE_HTTP_ERROR)` | 4 | 0 |

**Formy ochrony przyrody (`risk_sections[nature]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (boundary_only)` | 0 | 1 |
| `available (intersection)` | 6 | 27 |
| `available (near)` | 3 | 20 |
| `available (none_within_radius)` | 6 | 15 |
| `unavailable (INVALID_RESPONSE)` | 48 | 0 |

**Wstępna ocena WORP (`preliminary_assessment.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 63 | 63 |

**Dane ewidencyjne EGiB (`egib.status`: status i powód)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 63 | 63 |

### Nowe regresje (1)

| Przypadek | Pole | Poprzednio | Teraz |
|---|---|---|---|
| `real-055-026401-1-0051-46` | `http_status` | 200 | 503 |

### Naprawy (2)

| Przypadek | Pole | Poprzednio | Teraz |
|---|---|---|---|
| `real-014-026201-1-0010-410-1` | `mpzp_zone_count` | 0 | 1 |
| `real-037-306401-1-0061-AR-26-2-1` | `http_status` | 500 | 200 |

## Wyniki per działka

| # | case_id | Identyfikator działki | HTTP | status | kod błędu | MPZP | POG | czas [ms] | próby | request_id |
|---:|---|---|---:|---|---|---:|---:|---:|---:|---|
| 1 | `real-001-146510-8-0502-1-3` | `146510_8.0502.1/3` | 200 | partial | — | 0 | 0 | 36 458 | 1 | `live-smoke-20261224020131-001` |
| 2 | `real-002-146510-8-0310-82-2` | `146510_8.0310.82/2` | 200 | partial | — | 0 | 0 | 36 558 | 1 | `live-smoke-20261224020131-002` |
| 3 | `real-003-146510-8-0504-1` | `146510_8.0504.1` | 200 | partial | — | 0 | 0 | 35 377 | 1 | `live-smoke-20261224020131-003` |
| 4 | `real-004-146510-8-0309-1-4` | `146510_8.0309.1/4` | 200 | partial | — | 0 | 0 | 60 906 | 1 | `live-smoke-20261224020131-004` |
| 5 | `real-005-126105-9-0001-580-4` | `126105_9.0001.580/4` | 200 | partial | — | 1 | 0 | 80 280 | 1 | `live-smoke-20261224020131-005` |
| 6 | `real-006-126105-9-0001-49-2` | `126105_9.0001.49/2` | 200 | partial | — | 1 | 0 | 140 374 | 1 | `live-smoke-20261224020131-006` |
| 7 | `real-007-126105-9-0001-540-15` | `126105_9.0001.540/15` | 200 | partial | — | 2 | 0 | 146 564 | 1 | `live-smoke-20261224020131-007` |
| 8 | `real-008-126105-9-0119-181-10` | `126105_9.0119.181/10` | 200 | partial | — | 1 | 0 | 152 325 | 1 | `live-smoke-20261224020131-008` |
| 9 | `real-009-246101-1-0056-155-3` | `246101_1.0056.155/3` | 200 | partial | — | 0 | 1 | 25 665 | 1 | `live-smoke-20261224020131-009` |
| 10 | `real-010-246101-1-0055-68-13` | `246101_1.0055.68/13` | 200 | partial | — | 0 | 1 | 69 997 | 1 | `live-smoke-20261224020131-010` |
| 11 | `real-011-246101-1-0081-7` | `246101_1.0081.7` | 200 | partial | — | 0 | 1 | 10 424 | 1 | `live-smoke-20261224020131-011` |
| 12 | `real-012-246101-1-0056-110-1` | `246101_1.0056.110/1` | 200 | partial | — | 0 | 1 | 10 553 | 1 | `live-smoke-20261224020131-012` |
| 13 | `real-013-026201-1-0009-1319-4` | `026201_1.0009.1319/4` | 200 | partial | — | 2 | 1 | 66 758 | 1 | `live-smoke-20261224020131-013` |
| 14 | `real-014-026201-1-0010-410-1` | `026201_1.0010.410/1` | 200 | partial | — | 1 | 1 | 162 859 | 1 | `live-smoke-20261224020131-014` |
| 15 | `real-015-026201-1-0015-530` | `026201_1.0015.530` | 200 | partial | — | 1 | 2 | 129 635 | 1 | `live-smoke-20261224020131-015` |
| 16 | `real-016-026201-1-0009-579-9` | `026201_1.0009.579/9` | 200 | partial | — | 1 | 1 | 158 862 | 1 | `live-smoke-20261224020131-016` |
| 17 | `real-017-281603-4-0001-496-5` | `281603_4.0001.496/5` | 200 | partial | — | 0 | 0 | 144 482 | 1 | `live-smoke-20261224020131-017` |
| 18 | `real-018-281603-4-0001-358` | `281603_4.0001.358` | 200 | partial | — | 0 | 0 | 129 852 | 1 | `live-smoke-20261224020131-018` |
| 19 | `real-019-281603-4-0001-740` | `281603_4.0001.740` | 200 | partial | — | 0 | 0 | 122 281 | 1 | `live-smoke-20261224020131-019` |
| 20 | `real-020-281603-4-0002-130` | `281603_4.0002.130` | 200 | partial | — | 0 | 0 | 162 041 | 1 | `live-smoke-20261224020131-020` |
| 21 | `real-021-022104-2-0002-352` | `022104_2.0002.352` | 200 | partial | — | 1 | 0 | 115 577 | 1 | `live-smoke-20261224020131-021` |
| 22 | `real-022-022104-2-0002-288-20` | `022104_2.0002.288/20` | 200 | partial | — | 1 | 0 | 19 850 | 1 | `live-smoke-20261224020131-022` |
| 23 | `real-023-022104-2-0002-776` | `022104_2.0002.776` | 200 | partial | — | 1 | 0 | 17 556 | 1 | `live-smoke-20261224020131-023` |
| 24 | `real-024-022104-2-0002-230-2` | `022104_2.0002.230/2` | 200 | partial | — | 2 | 0 | 46 969 | 1 | `live-smoke-20261224020131-024` |
| 25 | `real-025-281603-4-0001-431-66` | `281603_4.0001.431/66` | 200 | partial | — | 0 | 0 | 12 524 | 1 | `live-smoke-20261224020131-025` |
| 26 | `real-026-281604-5-0011-107` | `281604_5.0011.107` | 200 | partial | — | 0 | 0 | 16 553 | 1 | `live-smoke-20261224020131-026` |
| 27 | `real-027-246101-1-0001-1043` | `246101_1.0001.1043` | 200 | partial | — | 0 | 1 | 13 636 | 1 | `live-smoke-20261224020131-027` |
| 28 | `real-028-246101-1-0004-737-26` | `246101_1.0004.737/26` | 200 | partial | — | 0 | 2 | 10 391 | 1 | `live-smoke-20261224020131-028` |
| 29 | `real-029-246101-1-0004-741-132` | `246101_1.0004.741/132` | 200 | partial | — | 0 | 2 | 21 124 | 1 | `live-smoke-20261224020131-029` |
| 30 | `real-030-026201-1-0009-578-2` | `026201_1.0009.578/2` | 200 | partial | — | 1 | 1 | 19 870 | 1 | `live-smoke-20261224020131-030` |
| 31 | `real-031-141801-4-0701-23-7` | `141801_4.0701.23/7` | 200 | partial | — | 0 | 1 | 17 828 | 1 | `live-smoke-20261224020131-031` |
| 32 | `real-032-141801-4-0701-23-8` | `141801_4.0701.23/8` | 200 | partial | — | 0 | 1 | 15 363 | 1 | `live-smoke-20261224020131-032` |
| 33 | `real-033-141801-5-0042-127-3` | `141801_5.0042.127/3` | 200 | partial | — | 0 | 1 | 16 658 | 1 | `live-smoke-20261224020131-033` |
| 34 | `real-034-141801-5-0035-292-6` | `141801_5.0035.292/6` | 200 | partial | — | 0 | 1 | 20 421 | 1 | `live-smoke-20261224020131-034` |
| 35 | `real-035-306401-1-0056-AR-08-67-1` | `306401_1.0056.AR_08.67/1` | 200 | partial | — | 0 | 1 | 10 519 | 1 | `live-smoke-20261224020131-035` |
| 36 | `real-036-306401-1-0023-AR-01-56-36` | `306401_1.0023.AR_01.56/36` | 200 | partial | — | 0 | 3 | 11 218 | 1 | `live-smoke-20261224020131-036` |
| 37 | `real-037-306401-1-0061-AR-26-2-1` | `306401_1.0061.AR_26.2/1` | 200 | partial | — | 0 | 1 | 11 988 | 1 | `live-smoke-20261224020131-037` |
| 38 | `real-038-206101-1-0003-172-33` | `206101_1.0003.172/33` | 200 | partial | — | 0 | 1 | 8 931 | 1 | `live-smoke-20261224020131-038` |
| 39 | `real-039-206101-1-0002-1714-17` | `206101_1.0002.1714/17` | 200 | partial | — | 0 | 3 | 14 346 | 1 | `live-smoke-20261224020131-039` |
| 40 | `real-040-206101-1-0001-227-1` | `206101_1.0001.227/1` | 200 | partial | — | 0 | 2 | 11 131 | 1 | `live-smoke-20261224020131-040` |
| 41 | `real-041-326201-1-4001-1-60` | `326201_1.4001.1/60` | 200 | partial | — | 0 | 17 | 83 606 | 1 | `live-smoke-20261224020131-041` |
| 42 | `real-042-326201-1-3005-24-1` | `326201_1.3005.24/1` | 200 | partial | — | 0 | 15 | 75 149 | 1 | `live-smoke-20261224020131-042` |
| 43 | `real-043-326201-1-4304-7` | `326201_1.4304.7` | 200 | partial | — | 0 | 2 | 81 684 | 1 | `live-smoke-20261224020131-043` |
| 44 | `real-044-161101-2-0084-1223` | `161101_2.0084.1223` | 200 | partial | — | 0 | 3 | 25 691 | 1 | `live-smoke-20261224020131-044` |
| 45 | `real-045-161101-2-0073-457` | `161101_2.0073.457` | 200 | partial | — | 0 | 2 | 11 528 | 1 | `live-smoke-20261224020131-045` |
| 46 | `real-046-161101-2-0043-417-9` | `161101_2.0043.417/9` | 200 | partial | — | 0 | 3 | 11 210 | 1 | `live-smoke-20261224020131-046` |
| 47 | `real-047-221101-1-0002-1-6` | `221101_1.0002.1/6` | 200 | partial | — | 0 | 2 | 5 202 | 1 | `live-smoke-20261224020131-047` |
| 48 | `real-048-221101-1-0001-647-4` | `221101_1.0001.647/4` | 200 | partial | — | 0 | 2 | 20 449 | 1 | `live-smoke-20261224020131-048` |
| 49 | `real-049-221101-1-0001-2-1` | `221101_1.0001.2/1` | 200 | partial | — | 0 | 1 | 24 563 | 1 | `live-smoke-20261224020131-049` |
| 50 | `real-050-143202-2-0025-1218` | `143202_2.0025.1218` | 200 | partial | — | 0 | 1 | 22 471 | 1 | `live-smoke-20261224020131-050` |
| 51 | `real-051-143202-2-0022-726` | `143202_2.0022.726` | 200 | partial | — | 0 | 1 | 20 065 | 1 | `live-smoke-20261224020131-051` |
| 52 | `real-052-143202-2-0022-712` | `143202_2.0022.712` | 200 | partial | — | 0 | 1 | 15 976 | 1 | `live-smoke-20261224020131-052` |
| 53 | `real-053-026401-1-0026-1544` | `026401_1.0026.1544` | 200 | partial | — | 0 | 1 | 45 148 | 1 | `live-smoke-20261224020131-053` |
| 54 | `real-054-026401-1-0046-1124` | `026401_1.0046.1124` | 200 | partial | — | 0 | 1 | 46 716 | 1 | `live-smoke-20261224020131-054` |
| 55 | `real-055-026401-1-0051-46` | `026401_1.0051.46` | 503 | — | UPSTREAM_UNAVAILABLE | — | — | 33 143 | 1 | `live-smoke-20261224020131-055` |
| 56 | `real-056-200502-2-0006-863` | `200502_2.0006.863` | 200 | partial | — | 0 | 0 | 8 757 | 1 | `live-smoke-20261224020131-056` |
| 57 | `real-057-200502-2-0002-599` | `200502_2.0002.599` | 200 | partial | — | 0 | 0 | 8 952 | 1 | `live-smoke-20261224020131-057` |
| 58 | `real-058-200502-2-0002-519` | `200502_2.0002.519` | 200 | partial | — | 0 | 0 | 8 943 | 1 | `live-smoke-20261224020131-058` |
| 59 | `real-059-061404-4-0005-170-1` | `061404_4.0005.170/1` | 200 | partial | — | 0 | 0 | 40 160 | 1 | `live-smoke-20261224020131-059` |
| 60 | `real-060-061404-5-0002-102-1` | `061404_5.0002.102/1` | 200 | partial | — | 0 | 0 | 66 544 | 1 | `live-smoke-20261224020131-060` |
| 61 | `real-061-061404-5-0002-927-1` | `061404_5.0002.927/1` | 200 | partial | — | 0 | 0 | 50 793 | 1 | `live-smoke-20261224020131-061` |
| 62 | `real-062-180105-2-0016-102` | `180105_2.0016.102` | 200 | partial | — | 0 | 0 | 13 158 | 1 | `live-smoke-20261224020131-062` |
| 63 | `real-063-180105-2-0024-227` | `180105_2.0024.227` | 200 | partial | — | 0 | 0 | 9 247 | 1 | `live-smoke-20261224020131-063` |
| 64 | `real-064-180105-2-0013-135` | `180105_2.0013.135` | 200 | partial | — | 0 | 0 | 33 552 | 1 | `live-smoke-20261224020131-064` |

`MPZP`/`POG` — liczba stref w odpowiedzi; `—` oznacza brak sekcji albo błąd (nie zero). Czas dotyczy ostatniej próby, bez oczekiwania na `Retry-After`.
