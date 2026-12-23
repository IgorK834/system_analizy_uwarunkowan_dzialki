# Live smoke korpusu referencyjnego — 2026-12-23

Przebieg korpusu referencyjnego (58 działek) na żywych usługach (`POST /analyze`), bez zamrożonych obserwacji — różnica względem ewaluacji offline (`evaluate_reference_corpus.py`, tryb `offline`) jest wynikiem tej pracy. W raporcie nie ma tokenów dostępu ani pełnych odpowiedzi.

**Wynik: PASS** — próg: 0 odpowiedzi 5xx i 0 braków odpowiedzi. 5xx: **0**, brak odpowiedzi: **0**, `complete`: **0** z 58 udanych analiz (HTTP 2xx).

## Metadane

| Pole | Wartość |
|---|---|
| Adres API | `http://dzialki-t402-proxy:9000` |
| Korpus | `bk-002-reference retry subset` (`sha256:ffc0508d77ff71c1…`) |
| Commit | `4b5f82ee9e77e83b31fc70c1a2d2bf2e72fba86e` |
| Start / koniec (UTC) | 2026-12-23T20:32:22Z / 2026-12-23T20:55:12Z (1370.4 s) |
| Równoległość / limit czasu żądania | 1 / 300 s |
| `force_refresh` | true |
| Ponowienia po HTTP 429 (`Retry-After`) | 0 |

## Podsumowanie

### Statusy HTTP

| HTTP | Przypadki |
|---|---:|
| `200` | 58 |

### Status analizy (`status`, tylko HTTP 2xx)

| status | Przypadki |
|---|---:|
| `partial` | 58 |

### Kody błędów (`ErrorResponse.error`)

_brak danych_

### Czasy odpowiedzi

| Miara | ms |
|---|---:|
| p50 | 19 802 |
| p95 | 50 979 |
| maksimum | 54 564 |

### Strefy planistyczne

| Sekcja | Działki z ≥ 1 strefą | Suma stref | HTTP 2xx bez sekcji (`null`) |
|---|---:|---:|---:|
| MPZP (`mpzp_zones`) | 12 | 15 | 0 |
| POG (`pog.zones`) | 32 | 77 | 0 |

Brak sekcji (`null`) nie jest zerem stref, a brak stref nie dowodzi braku ograniczenia — zob. statusy źródeł w odpowiedzi API.

### Kompletność analizy (`completeness`, HTTP 2xx; AU-104)

Liczba sprawdzonych sekcji w zakresie analizy (status `complete` ⇔ wszystkie):

| sprawdzono | Przypadki |
|---|---:|
| `9 z 17` | 10 |
| `11 z 17` | 8 |
| `8 z 17` | 8 |
| `8 z 16` | 5 |
| `10 z 16` | 4 |
| `10 z 17` | 4 |
| `12 z 17` | 4 |
| `11 z 15` | 3 |
| `11 z 16` | 3 |
| `9 z 16` | 3 |
| `12 z 16` | 2 |
| `6 z 17` | 2 |
| `12 z 15` | 1 |
| `7 z 16` | 1 |

Sekcje, których brakowało (liczba analiz):

| sekcja | Przypadki |
|---|---:|
| `buildings` | 58 |
| `land_cover` | 58 |
| `transport` | 58 |
| `nature` | 52 |
| `mpzp_pog_relation` | 39 |
| `mpzp` | 38 |
| `pog` | 29 |
| `pog_overlays` | 29 |
| `terrain` | 20 |
| `flood` | 13 |
| `landslides` | 6 |
| `geology` | 2 |

Podstawa ustalenia MPZP (analizy ze sprawdzoną sekcją MPZP):

| podstawa | Przypadki |
|---|---:|
| `no_match` | 11 |
| `document_candidate` | 9 |

### Droga i zabudowa sąsiednia (`road_context`, `neighbour_buildings`; BDOT10k, HTTP 2xx)

Statusy rozłączne: `available`, `no_match` (pusty ograniczony zasięg — nie dowód braku drogi), `no_coverage` (powiat bez zaimportowanego wydania — nie brak drogi ani budynków) i `unavailable` (awaria zapytania).

Droga (`road_context.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 58 |

Zabudowa sąsiednia (`neighbour_buildings.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 58 |

### Zagrożenie powodziowe i formy ochrony przyrody (`risk_sections`; ISOK, GDOŚ, HTTP 2xx; AU-205/206)

Etykieta: `available (relacja)` — sprawdzono w ograniczonym promieniu (`intersection`, `near`, `none_within_radius`; brak obiektu w promieniu nie jest brakiem ograniczenia poza nim) albo status awarii z powodem (`unavailable`/`error` — nigdy brak ograniczenia).

Zagrożenie powodziowe (`risk_sections[flood]`):

| status | Przypadki |
|---|---:|
| `available (none_within_radius)` | 18 |
| `available (intersection)` | 14 |
| `available (near)` | 13 |
| `unavailable (INVALID_RESPONSE)` | 12 |
| `unavailable (SERVICE_HTTP_ERROR)` | 1 |

Formy ochrony przyrody (`risk_sections[nature]`):

| status | Przypadki |
|---|---:|
| `unavailable (INVALID_RESPONSE)` | 52 |
| `available (near)` | 3 |
| `available (intersection)` | 2 |
| `available (none_within_radius)` | 1 |

Wstępna ocena WORP (`risk_sections[flood].preliminary_assessment`; `contract_required` do potwierdzenia kontraktu):

| status | Przypadki |
|---|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 58 |

Dane ewidencyjne EGiB (`egib`; `contract_required` do potwierdzenia kontraktu powiatu — AU-212):

| status | Przypadki |
|---|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 58 |

Parametry geometrii (długość, szerokość, współczynnik kształtu) obecne w 58 z 58 odpowiedzi; przypadki terenu złożonego (parcels/polygon): 0.

### Ostrzeżenia (`warnings[].code`, HTTP 2xx)

| kod | Przypadki |
|---|---:|
| `KIUT_WARNING` | 58 |
| `LAND_COVER_NO_ACTIVE_RELEASE` | 58 |
| `MPZP_WARNING` | 58 |
| `NEIGHBOUR_BUILDINGS_NO_ACTIVE_RELEASE` | 58 |
| `NUISANCES_NUISANCE_OBJECTS_NUISANCES_OBJECTS_CONTRACT_REQUIRED` | 58 |
| `NUISANCES_SUBSIDENCE_NUISANCES_SUBSIDENCE_CONTRACT_REQUIRED` | 58 |
| `NUISANCES_WATER_STAGNATION_NUISANCES_WATER_STAGNATION_CONTRACT_REQUIRED` | 58 |
| `POWER_LINES_NO_ACTIVE_RELEASE` | 58 |
| `ROAD_CONTEXT_NO_ACTIVE_RELEASE` | 58 |
| `SOILS_WARNING` | 58 |
| `SPECIAL_ZONES_CEMETERIES_SPECIAL_ZONES_CEMETERIES_NO_BDOT_RELEASE` | 58 |
| `SPECIAL_ZONES_CLOSED_AREAS_SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE` | 58 |
| `GDOS_WARNING` | 54 |
| `HERITAGE_REGISTER_WMS_POINT_PROBE_ONLY` | 42 |
| `NUISANCES_ASBESTOS_NUISANCES_ASBESTOS_NO_RECORDS_IN_RADIUS` | 27 |
| `NO_LOCAL_RELEASE` | 26 |
| `OUZ_DATA_UNAVAILABLE` | 26 |
| `POG_DISCOVERY_ONLY` | 26 |
| `POG_RU_CATALOG_SOURCE` | 26 |
| `POG_EMPTY_RESPONSE_NOT_ABSENCE` | 23 |
| `POG_NOT_FOUND_IN_SOURCE` | 23 |
| `POG_SCENARIO_UNKNOWN` | 23 |
| `MPZP_POG_INPUT_INCOMPLETE` | 21 |
| `NMT_RELIEF_WARNING` | 21 |
| `NMT_WARNING` | 21 |
| `POG_TOPOLOGICAL_SLIVERS_OMITTED` | 19 |
| `ISOK_WARNING` | 17 |
| `HERITAGE_WARNING` | 16 |
| `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` | 12 |
| `MPZP_VECTOR_UNAVAILABLE` | 12 |
| `MPZP_NOT_FOUND` | 10 |
| `POG_TRANSITIONAL_STATUS` | 10 |
| `MPZP_DISCOVERY_UNAVAILABLE` | 9 |
| `MPZP_DISCOVERY_UNKNOWN` | 9 |
| `NMT_CROSSCHECK_DIFF` | 8 |
| `POG_COVERAGE_PARTIAL` | 6 |
| `ADDITIONAL_NOISE_ADDITIONAL_SERVICE_ERROR` | 5 |
| `MPZP_DOCUMENT_OR_SYMBOL_MISSING` | 5 |
| `MPZP_LOOKUP_NUMBER_NOT_IN_RU` | 5 |
| `MPZP_POG_COMPATIBILITY_UNKNOWN` | 4 |
| `MPZP_POG_PAIRS_NOT_SPATIAL` | 4 |
| `ZONE_NOT_IN_DOCUMENT` | 4 |
| `ZONE_SECTION_AMBIGUOUS` | 4 |
| `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` | 3 |
| `PARAMETER_CONFLICT` | 3 |
| `POG_RU_LAYER_UNAVAILABLE` | 3 |
| `MPZP_ACT_CHAIN_UNRESOLVED` | 2 |
| `MPZP_ACT_TEXT_MAY_BE_AMENDED` | 2 |
| `MPZP_MULTIPLE_ACTS_AT_POINT` | 2 |
| `GEOLOGY_GEOLOGY_CONDITIONS_PARTIALLY_MAPPED` | 1 |
| `GEOLOGY_GEOLOGY_RESPONSE_TRUNCATED` | 1 |
| `KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `KIMPZP_PARTIAL_SERVICE_ERROR` | 1 |
| `MARKET_MARKET_RESULT_LIMIT_EXCEEDED` | 1 |
| `MPZP_ONLY_NON_BINDING_ACTS` | 1 |
| `POG_RU_GEOMETRY_AXIS_SUSPECT` | 1 |


### Kody kanałów MPZP (`mpzp_status.channels[].reason_codes`, HTTP 2xx)

| kanał:kod | Przypadki |
|---|---:|
| `mpzp_ru:MPZP_RU_NO_ACT_AT_PARCEL` | 34 |
| `mpzp_ru:MPZP_RU_FEED_PRESENT` | 20 |
| `kimpzp:KIMPZP_NO_RESULT_FOR_AREA` | 16 |
| `mpzp_ru:MPZP_RU_FEED_ABSENT` | 14 |
| `kimpzp:KIMPZP_SERVICE_ERROR` | 9 |
| `kimpzp:MPZP_DISCOVERY_UNAVAILABLE` | 9 |
| `kimpzp:MPZP_DISCOVERY_UNKNOWN` | 9 |
| `kimpzp:KIMPZP_UNRECOGNIZED_RESPONSE` | 6 |
| `mpzp_ru:MPZP_RU_GEOMETRY_AXIS_SUSPECT` | 6 |
| `kimpzp:KIMPZP_NO_RESULT_UNVERIFIED` | 3 |
| `kimpzp:MPZP_MULTIPLE_ACTS_AT_POINT` | 2 |
| `mpzp_ru:MPZP_RU_PARTIAL_RESPONSE` | 2 |
| `mpzp_ru:MPZP_RU_RECORD_UNREADABLE` | 2 |
| `kimpzp:KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `kimpzp:KIMPZP_PARTIAL_SERVICE_ERROR` | 1 |
| `mpzp_ru:MPZP_RU_GEOMETRY_UNUSABLE` | 1 |

## Zmiany względem poprzedniego przebiegu

Poprzedni przebieg: 2026-12-23T20:31:47.358599Z (commit `4b5f82ee9e77e83b31fc70c1a2d2bf2e72fba86e`). Bez zmian: 57 przypadków.

| Wskaźnik | Poprzednio | Teraz |
|---|---:|---:|
| Odpowiedzi 5xx | 1 | 0 |
| Brak odpowiedzi | 0 | 0 |
| Udane analizy (2xx) | 63 | 58 |
| Analizy `complete` | 0 | 0 |
| Działki z ≥ 1 strefą MPZP | 12 | 12 |
| Działki z ≥ 1 strefą POG | 36 | 32 |
| Czas p50 [ms] | 28764.6 | 19802.4 |
| Czas p95 [ms] | 51382.954999999994 | 50978.719999999994 |

**Kompletność: liczba sprawdzonych sekcji (z liczby sekcji w zakresie)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `10 z 15` | 1 | 0 |
| `10 z 16` | 2 | 4 |
| `10 z 17` | 3 | 4 |
| `11 z 15` | 2 | 3 |
| `11 z 16` | 5 | 3 |
| `11 z 17` | 13 | 8 |
| `12 z 15` | 0 | 1 |
| `12 z 16` | 3 | 2 |
| `12 z 17` | 2 | 4 |
| `6 z 17` | 2 | 2 |
| `7 z 16` | 2 | 1 |
| `7 z 17` | 2 | 0 |
| `8 z 16` | 5 | 5 |
| `8 z 17` | 7 | 8 |
| `9 z 15` | 1 | 0 |
| `9 z 16` | 3 | 3 |
| `9 z 17` | 10 | 10 |

**Kompletność: sekcje, których brakowało**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `buildings` | 63 | 58 |
| `flood` | 15 | 13 |
| `geology` | 3 | 2 |
| `land_cover` | 63 | 58 |
| `landslides` | 7 | 6 |
| `mpzp` | 43 | 38 |
| `mpzp_pog_relation` | 43 | 39 |
| `nature` | 48 | 52 |
| `pog` | 30 | 29 |
| `pog_overlays` | 30 | 29 |
| `terrain` | 33 | 20 |
| `transport` | 63 | 58 |

**Droga (`road_context.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 | 58 |

**Zabudowa sąsiednia (`neighbour_buildings.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 63 | 58 |

**Zagrożenie powodziowe (`risk_sections[flood]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (intersection)` | 14 | 14 |
| `available (near)` | 15 | 13 |
| `available (none_within_radius)` | 19 | 18 |
| `unavailable (INVALID_RESPONSE)` | 11 | 12 |
| `unavailable (SERVICE_HTTP_ERROR)` | 4 | 1 |

**Formy ochrony przyrody (`risk_sections[nature]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (intersection)` | 6 | 2 |
| `available (near)` | 3 | 3 |
| `available (none_within_radius)` | 6 | 1 |
| `unavailable (INVALID_RESPONSE)` | 48 | 52 |

**Wstępna ocena WORP (`preliminary_assessment.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 63 | 58 |

**Dane ewidencyjne EGiB (`egib.status`: status i powód)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 63 | 58 |

### Nowe regresje (0)

_brak_

### Naprawy (1)

| Przypadek | Pole | Poprzednio | Teraz |
|---|---|---|---|
| `real-037-306401-1-0061-AR-26-2-1` | `http_status` | 500 | 200 |

Przypadki dodane do korpusu: —; usunięte: `real-001-146510-8-0502-1-3`, `real-009-246101-1-0056-155-3`, `real-014-026201-1-0010-410-1`, `real-027-246101-1-0001-1043`, `real-040-206101-1-0001-227-1`, `real-044-161101-2-0084-1223`.

## Wyniki per działka

| # | case_id | Identyfikator działki | HTTP | status | kod błędu | MPZP | POG | czas [ms] | próby | request_id |
|---:|---|---|---:|---|---|---:|---:|---:|---:|---|
| 1 | `real-002-146510-8-0310-82-2` | `146510_8.0310.82/2` | 200 | partial | — | 0 | 0 | 36 371 | 1 | `live-smoke-20261223203222-001` |
| 2 | `real-003-146510-8-0504-1` | `146510_8.0504.1` | 200 | partial | — | 0 | 0 | 49 449 | 1 | `live-smoke-20261223203222-002` |
| 3 | `real-004-146510-8-0309-1-4` | `146510_8.0309.1/4` | 200 | partial | — | 0 | 0 | 49 931 | 1 | `live-smoke-20261223203222-003` |
| 4 | `real-005-126105-9-0001-580-4` | `126105_9.0001.580/4` | 200 | partial | — | 1 | 0 | 54 564 | 1 | `live-smoke-20261223203222-004` |
| 5 | `real-006-126105-9-0001-49-2` | `126105_9.0001.49/2` | 200 | partial | — | 1 | 0 | 51 070 | 1 | `live-smoke-20261223203222-005` |
| 6 | `real-007-126105-9-0001-540-15` | `126105_9.0001.540/15` | 200 | partial | — | 2 | 0 | 52 834 | 1 | `live-smoke-20261223203222-006` |
| 7 | `real-008-126105-9-0119-181-10` | `126105_9.0119.181/10` | 200 | partial | — | 1 | 0 | 50 963 | 1 | `live-smoke-20261223203222-007` |
| 8 | `real-010-246101-1-0055-68-13` | `246101_1.0055.68/13` | 200 | partial | — | 0 | 1 | 12 951 | 1 | `live-smoke-20261223203222-008` |
| 9 | `real-011-246101-1-0081-7` | `246101_1.0081.7` | 200 | partial | — | 0 | 1 | 9 962 | 1 | `live-smoke-20261223203222-009` |
| 10 | `real-012-246101-1-0056-110-1` | `246101_1.0056.110/1` | 200 | partial | — | 0 | 1 | 10 794 | 1 | `live-smoke-20261223203222-010` |
| 11 | `real-013-026201-1-0009-1319-4` | `026201_1.0009.1319/4` | 200 | partial | — | 2 | 1 | 20 198 | 1 | `live-smoke-20261223203222-011` |
| 12 | `real-015-026201-1-0015-530` | `026201_1.0015.530` | 200 | partial | — | 1 | 2 | 22 094 | 1 | `live-smoke-20261223203222-012` |
| 13 | `real-016-026201-1-0009-579-9` | `026201_1.0009.579/9` | 200 | partial | — | 1 | 1 | 26 230 | 1 | `live-smoke-20261223203222-013` |
| 14 | `real-017-281603-4-0001-496-5` | `281603_4.0001.496/5` | 200 | partial | — | 0 | 0 | 14 826 | 1 | `live-smoke-20261223203222-014` |
| 15 | `real-018-281603-4-0001-358` | `281603_4.0001.358` | 200 | partial | — | 0 | 0 | 10 463 | 1 | `live-smoke-20261223203222-015` |
| 16 | `real-019-281603-4-0001-740` | `281603_4.0001.740` | 200 | partial | — | 0 | 0 | 12 046 | 1 | `live-smoke-20261223203222-016` |
| 17 | `real-020-281603-4-0002-130` | `281603_4.0002.130` | 200 | partial | — | 0 | 0 | 13 024 | 1 | `live-smoke-20261223203222-017` |
| 18 | `real-021-022104-2-0002-352` | `022104_2.0002.352` | 200 | partial | — | 1 | 0 | 23 049 | 1 | `live-smoke-20261223203222-018` |
| 19 | `real-022-022104-2-0002-288-20` | `022104_2.0002.288/20` | 200 | partial | — | 1 | 0 | 38 102 | 1 | `live-smoke-20261223203222-019` |
| 20 | `real-023-022104-2-0002-776` | `022104_2.0002.776` | 200 | partial | — | 1 | 0 | 32 867 | 1 | `live-smoke-20261223203222-020` |
| 21 | `real-024-022104-2-0002-230-2` | `022104_2.0002.230/2` | 200 | partial | — | 2 | 0 | 37 630 | 1 | `live-smoke-20261223203222-021` |
| 22 | `real-025-281603-4-0001-431-66` | `281603_4.0001.431/66` | 200 | partial | — | 0 | 0 | 15 602 | 1 | `live-smoke-20261223203222-022` |
| 23 | `real-026-281604-5-0011-107` | `281604_5.0011.107` | 200 | partial | — | 0 | 0 | 16 335 | 1 | `live-smoke-20261223203222-023` |
| 24 | `real-028-246101-1-0004-737-26` | `246101_1.0004.737/26` | 200 | partial | — | 0 | 2 | 11 564 | 1 | `live-smoke-20261223203222-024` |
| 25 | `real-029-246101-1-0004-741-132` | `246101_1.0004.741/132` | 200 | partial | — | 0 | 2 | 27 838 | 1 | `live-smoke-20261223203222-025` |
| 26 | `real-030-026201-1-0009-578-2` | `026201_1.0009.578/2` | 200 | partial | — | 1 | 1 | 21 652 | 1 | `live-smoke-20261223203222-026` |
| 27 | `real-031-141801-4-0701-23-7` | `141801_4.0701.23/7` | 200 | partial | — | 0 | 1 | 26 417 | 1 | `live-smoke-20261223203222-027` |
| 28 | `real-032-141801-4-0701-23-8` | `141801_4.0701.23/8` | 200 | partial | — | 0 | 1 | 15 793 | 1 | `live-smoke-20261223203222-028` |
| 29 | `real-033-141801-5-0042-127-3` | `141801_5.0042.127/3` | 200 | partial | — | 0 | 1 | 19 171 | 1 | `live-smoke-20261223203222-029` |
| 30 | `real-034-141801-5-0035-292-6` | `141801_5.0035.292/6` | 200 | partial | — | 0 | 1 | 19 407 | 1 | `live-smoke-20261223203222-030` |
| 31 | `real-035-306401-1-0056-AR-08-67-1` | `306401_1.0056.AR_08.67/1` | 200 | partial | — | 0 | 1 | 11 496 | 1 | `live-smoke-20261223203222-031` |
| 32 | `real-036-306401-1-0023-AR-01-56-36` | `306401_1.0023.AR_01.56/36` | 200 | partial | — | 0 | 3 | 11 145 | 1 | `live-smoke-20261223203222-032` |
| 33 | `real-037-306401-1-0061-AR-26-2-1` | `306401_1.0061.AR_26.2/1` | 200 | partial | — | 0 | 1 | 11 809 | 1 | `live-smoke-20261223203222-033` |
| 34 | `real-038-206101-1-0003-172-33` | `206101_1.0003.172/33` | 200 | partial | — | 0 | 1 | 9 277 | 1 | `live-smoke-20261223203222-034` |
| 35 | `real-039-206101-1-0002-1714-17` | `206101_1.0002.1714/17` | 200 | partial | — | 0 | 3 | 15 686 | 1 | `live-smoke-20261223203222-035` |
| 36 | `real-041-326201-1-4001-1-60` | `326201_1.4001.1/60` | 200 | partial | — | 0 | 17 | 31 670 | 1 | `live-smoke-20261223203222-036` |
| 37 | `real-042-326201-1-3005-24-1` | `326201_1.3005.24/1` | 200 | partial | — | 0 | 15 | 27 354 | 1 | `live-smoke-20261223203222-037` |
| 38 | `real-043-326201-1-4304-7` | `326201_1.4304.7` | 200 | partial | — | 0 | 2 | 27 084 | 1 | `live-smoke-20261223203222-038` |
| 39 | `real-045-161101-2-0073-457` | `161101_2.0073.457` | 200 | partial | — | 0 | 2 | 11 766 | 1 | `live-smoke-20261223203222-039` |
| 40 | `real-046-161101-2-0043-417-9` | `161101_2.0043.417/9` | 200 | partial | — | 0 | 3 | 13 050 | 1 | `live-smoke-20261223203222-040` |
| 41 | `real-047-221101-1-0002-1-6` | `221101_1.0002.1/6` | 200 | partial | — | 0 | 2 | 4 132 | 1 | `live-smoke-20261223203222-041` |
| 42 | `real-048-221101-1-0001-647-4` | `221101_1.0001.647/4` | 200 | partial | — | 0 | 2 | 8 429 | 1 | `live-smoke-20261223203222-042` |
| 43 | `real-049-221101-1-0001-2-1` | `221101_1.0001.2/1` | 200 | partial | — | 0 | 1 | 15 637 | 1 | `live-smoke-20261223203222-043` |
| 44 | `real-050-143202-2-0025-1218` | `143202_2.0025.1218` | 200 | partial | — | 0 | 1 | 18 773 | 1 | `live-smoke-20261223203222-044` |
| 45 | `real-051-143202-2-0022-726` | `143202_2.0022.726` | 200 | partial | — | 0 | 1 | 27 948 | 1 | `live-smoke-20261223203222-045` |
| 46 | `real-052-143202-2-0022-712` | `143202_2.0022.712` | 200 | partial | — | 0 | 1 | 18 826 | 1 | `live-smoke-20261223203222-046` |
| 47 | `real-053-026401-1-0026-1544` | `026401_1.0026.1544` | 200 | partial | — | 0 | 1 | 33 953 | 1 | `live-smoke-20261223203222-047` |
| 48 | `real-054-026401-1-0046-1124` | `026401_1.0046.1124` | 200 | partial | — | 0 | 1 | 35 517 | 1 | `live-smoke-20261223203222-048` |
| 49 | `real-055-026401-1-0051-46` | `026401_1.0051.46` | 200 | partial | — | 0 | 3 | 29 466 | 1 | `live-smoke-20261223203222-049` |
| 50 | `real-056-200502-2-0006-863` | `200502_2.0006.863` | 200 | partial | — | 0 | 0 | 9 023 | 1 | `live-smoke-20261223203222-050` |
| 51 | `real-057-200502-2-0002-599` | `200502_2.0002.599` | 200 | partial | — | 0 | 0 | 27 637 | 1 | `live-smoke-20261223203222-051` |
| 52 | `real-058-200502-2-0002-519` | `200502_2.0002.519` | 200 | partial | — | 0 | 0 | 9 487 | 1 | `live-smoke-20261223203222-052` |
| 53 | `real-059-061404-4-0005-170-1` | `061404_4.0005.170/1` | 200 | partial | — | 0 | 0 | 26 141 | 1 | `live-smoke-20261223203222-053` |
| 54 | `real-060-061404-5-0002-102-1` | `061404_5.0002.102/1` | 200 | partial | — | 0 | 0 | 43 540 | 1 | `live-smoke-20261223203222-054` |
| 55 | `real-061-061404-5-0002-927-1` | `061404_5.0002.927/1` | 200 | partial | — | 0 | 0 | 42 006 | 1 | `live-smoke-20261223203222-055` |
| 56 | `real-062-180105-2-0016-102` | `180105_2.0016.102` | 200 | partial | — | 0 | 0 | 27 864 | 1 | `live-smoke-20261223203222-056` |
| 57 | `real-063-180105-2-0024-227` | `180105_2.0024.227` | 200 | partial | — | 0 | 0 | 8 279 | 1 | `live-smoke-20261223203222-057` |
| 58 | `real-064-180105-2-0013-135` | `180105_2.0013.135` | 200 | partial | — | 0 | 0 | 9 907 | 1 | `live-smoke-20261223203222-058` |

`MPZP`/`POG` — liczba stref w odpowiedzi; `—` oznacza brak sekcji albo błąd (nie zero). Czas dotyczy ostatniej próby, bez oczekiwania na `Retry-After`.
