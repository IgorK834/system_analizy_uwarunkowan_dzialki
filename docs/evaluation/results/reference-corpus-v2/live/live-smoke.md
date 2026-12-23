# Live smoke korpusu referencyjnego — 2026-12-22

Przebieg korpusu referencyjnego (64 działek) na żywych usługach (`POST /analyze`), bez zamrożonych obserwacji — różnica względem ewaluacji offline (`evaluate_reference_corpus.py`, tryb `offline`) jest wynikiem tej pracy. W raporcie nie ma tokenów dostępu ani pełnych odpowiedzi.

**Wynik: PASS** — próg: 0 odpowiedzi 5xx i 0 braków odpowiedzi. 5xx: **0**, brak odpowiedzi: **0**, `complete`: **0** z 64 udanych analiz (HTTP 2xx).

## Metadane

| Pole | Wartość |
|---|---|
| Adres API | `http://backend:8000` |
| Korpus | `bk-002-reference` (`sha256:00b1ffb337bc6834…`) |
| Commit | `unknown` |
| Start / koniec (UTC) | 2026-12-22T21:29:08Z / 2026-12-22T21:40:39Z (690.4 s) |
| Równoległość / limit czasu żądania | 3 / 300 s |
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
| `partial` | 64 |

### Kody błędów (`ErrorResponse.error`)

_brak danych_

### Czasy odpowiedzi

| Miara | ms |
|---|---:|
| p50 | 24 937 |
| p95 | 59 846 |
| maksimum | 166 051 |

### Strefy planistyczne

| Sekcja | Działki z ≥ 1 strefą | Suma stref | HTTP 2xx bez sekcji (`null`) |
|---|---:|---:|---:|
| MPZP (`mpzp_zones`) | 11 | 14 | 0 |
| POG (`pog.zones`) | 36 | 84 | 0 |

Brak sekcji (`null`) nie jest zerem stref, a brak stref nie dowodzi braku ograniczenia — zob. statusy źródeł w odpowiedzi API.

### Kompletność analizy (`completeness`, HTTP 2xx; AU-104)

Liczba sprawdzonych sekcji w zakresie analizy (status `complete` ⇔ wszystkie):

| sprawdzono | Przypadki |
|---|---:|
| `11 z 17` | 12 |
| `9 z 17` | 10 |
| `10 z 17` | 7 |
| `12 z 17` | 6 |
| `10 z 16` | 5 |
| `9 z 16` | 4 |
| `11 z 15` | 3 |
| `11 z 16` | 3 |
| `12 z 16` | 3 |
| `8 z 16` | 3 |
| `8 z 17` | 3 |
| `12 z 15` | 1 |
| `13 z 17` | 1 |
| `6 z 17` | 1 |
| `7 z 16` | 1 |
| `7 z 17` | 1 |

Sekcje, których brakowało (liczba analiz):

| sekcja | Przypadki |
|---|---:|
| `buildings` | 64 |
| `land_cover` | 64 |
| `transport` | 64 |
| `mpzp_pog_relation` | 45 |
| `mpzp` | 41 |
| `nature` | 40 |
| `pog` | 31 |
| `pog_overlays` | 31 |
| `terrain` | 14 |
| `flood` | 13 |
| `landslides` | 7 |
| `geology` | 2 |

Podstawa ustalenia MPZP (analizy ze sprawdzoną sekcją MPZP):

| podstawa | Przypadki |
|---|---:|
| `no_match` | 14 |
| `document_candidate` | 9 |

### Droga i zabudowa sąsiednia (`road_context`, `neighbour_buildings`; BDOT10k, HTTP 2xx)

Statusy rozłączne: `available`, `no_match` (pusty ograniczony zasięg — nie dowód braku drogi), `no_coverage` (powiat bez zaimportowanego wydania — nie brak drogi ani budynków) i `unavailable` (awaria zapytania).

Droga (`road_context.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 64 |

Zabudowa sąsiednia (`neighbour_buildings.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 64 |

### Zagrożenie powodziowe i formy ochrony przyrody (`risk_sections`; ISOK, GDOŚ, HTTP 2xx; AU-205/206)

Etykieta: `available (relacja)` — sprawdzono w ograniczonym promieniu (`intersection`, `near`, `none_within_radius`; brak obiektu w promieniu nie jest brakiem ograniczenia poza nim) albo status awarii z powodem (`unavailable`/`error` — nigdy brak ograniczenia).

Zagrożenie powodziowe (`risk_sections[flood]`):

| status | Przypadki |
|---|---:|
| `available (none_within_radius)` | 20 |
| `available (intersection)` | 16 |
| `available (near)` | 15 |
| `unavailable (INVALID_RESPONSE)` | 13 |

Formy ochrony przyrody (`risk_sections[nature]`):

| status | Przypadki |
|---|---:|
| `unavailable (INVALID_RESPONSE)` | 40 |
| `available (intersection)` | 9 |
| `available (none_within_radius)` | 8 |
| `available (near)` | 7 |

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
| `LAND_COVER_NO_ACTIVE_RELEASE` | 64 |
| `MPZP_WARNING` | 64 |
| `NEIGHBOUR_BUILDINGS_NO_ACTIVE_RELEASE` | 64 |
| `NUISANCES_NUISANCE_OBJECTS_NUISANCES_OBJECTS_CONTRACT_REQUIRED` | 64 |
| `NUISANCES_SUBSIDENCE_NUISANCES_SUBSIDENCE_CONTRACT_REQUIRED` | 64 |
| `NUISANCES_WATER_STAGNATION_NUISANCES_WATER_STAGNATION_CONTRACT_REQUIRED` | 64 |
| `POWER_LINES_NO_ACTIVE_RELEASE` | 64 |
| `ROAD_CONTEXT_NO_ACTIVE_RELEASE` | 64 |
| `SOILS_WARNING` | 64 |
| `SPECIAL_ZONES_CEMETERIES_SPECIAL_ZONES_CEMETERIES_NO_BDOT_RELEASE` | 64 |
| `SPECIAL_ZONES_CLOSED_AREAS_SPECIAL_ZONES_CLOSED_AREAS_NO_PUBLIC_SOURCE` | 64 |
| `GDOS_WARNING` | 45 |
| `HERITAGE_REGISTER_WMS_POINT_PROBE_ONLY` | 45 |
| `NUISANCES_ASBESTOS_NUISANCES_ASBESTOS_NO_RECORDS_IN_RADIUS` | 30 |
| `OUZ_DATA_UNAVAILABLE` | 28 |
| `POG_DISCOVERY_ONLY` | 28 |
| `POG_RU_CATALOG_SOURCE` | 28 |
| `NO_LOCAL_RELEASE` | 27 |
| `MPZP_POG_INPUT_INCOMPLETE` | 26 |
| `POG_EMPTY_RESPONSE_NOT_ABSENCE` | 23 |
| `POG_NOT_FOUND_IN_SOURCE` | 23 |
| `POG_SCENARIO_UNKNOWN` | 23 |
| `NMT_WARNING` | 22 |
| `POG_TOPOLOGICAL_SLIVERS_OMITTED` | 22 |
| `HERITAGE_WARNING` | 19 |
| `ISOK_WARNING` | 18 |
| `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` | 16 |
| `MPZP_DISCOVERY_UNAVAILABLE` | 15 |
| `NMT_RELIEF_WARNING` | 15 |
| `MPZP_NOT_FOUND` | 13 |
| `MPZP_VECTOR_UNAVAILABLE` | 11 |
| `POG_TRANSITIONAL_STATUS` | 11 |
| `NMT_CROSSCHECK_DIFF` | 10 |
| `POG_COVERAGE_PARTIAL` | 8 |
| `MPZP_DISCOVERY_UNKNOWN` | 7 |
| `ADDITIONAL_NOISE_ADDITIONAL_SERVICE_ERROR` | 5 |
| `MPZP_DOCUMENT_OR_SYMBOL_MISSING` | 5 |
| `MPZP_LOOKUP_NUMBER_NOT_IN_RU` | 5 |
| `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` | 4 |
| `MPZP_POG_COMPATIBILITY_UNKNOWN` | 4 |
| `MPZP_POG_PAIRS_NOT_SPATIAL` | 4 |
| `POG_RU_LAYER_UNAVAILABLE` | 4 |
| `ZONE_NOT_IN_DOCUMENT` | 4 |
| `ZONE_SECTION_AMBIGUOUS` | 4 |
| `MPZP_ACT_TEXT_MAY_BE_AMENDED` | 3 |
| `MPZP_DOCUMENT_PERSISTENCE_FAILED` | 3 |
| `MPZP_ACT_CHAIN_UNRESOLVED` | 2 |
| `MPZP_MULTIPLE_ACTS_AT_POINT` | 2 |
| `PARAMETER_CONFLICT` | 2 |
| `ADDITIONAL_GEOLOGY_ADDITIONAL_SERVICE_TIMEOUT` | 1 |
| `GEOLOGY_GEOLOGY_CONDITIONS_PARTIALLY_MAPPED` | 1 |
| `GEOLOGY_GEOLOGY_RESPONSE_TRUNCATED` | 1 |
| `KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `KIMPZP_PARTIAL_SERVICE_ERROR` | 1 |
| `MARKET_MARKET_RESULT_LIMIT_EXCEEDED` | 1 |
| `MPZP_CHANNEL_MISMATCH` | 1 |
| `MPZP_ONLY_NON_BINDING_ACTS` | 1 |
| `POG_LOCAL_RELEASE_UNAVAILABLE` | 1 |
| `POG_RU_GEOMETRY_AXIS_SUSPECT` | 1 |
| `POG_VECTOR_LINK_MISSING` | 1 |


### Kody kanałów MPZP (`mpzp_status.channels[].reason_codes`, HTTP 2xx)

| kanał:kod | Przypadki |
|---|---:|
| `mpzp_ru:MPZP_RU_NO_ACT_AT_PARCEL` | 35 |
| `mpzp_ru:MPZP_RU_FEED_PRESENT` | 21 |
| `kimpzp:KIMPZP_NO_RESULT_FOR_AREA` | 18 |
| `kimpzp:KIMPZP_SERVICE_ERROR` | 15 |
| `kimpzp:MPZP_DISCOVERY_UNAVAILABLE` | 15 |
| `mpzp_ru:MPZP_RU_FEED_ABSENT` | 14 |
| `kimpzp:MPZP_DISCOVERY_UNKNOWN` | 7 |
| `mpzp_ru:MPZP_RU_GEOMETRY_AXIS_SUSPECT` | 7 |
| `kimpzp:KIMPZP_NO_RESULT_UNVERIFIED` | 4 |
| `kimpzp:KIMPZP_UNRECOGNIZED_RESPONSE` | 3 |
| `mpzp_ru:MPZP_RU_PARTIAL_RESPONSE` | 3 |
| `mpzp_ru:MPZP_RU_RECORD_UNREADABLE` | 3 |
| `kimpzp:MPZP_MULTIPLE_ACTS_AT_POINT` | 2 |
| `kimpzp:KIMPZP_NO_SERVICE_FOR_AREA` | 1 |
| `kimpzp:KIMPZP_PARTIAL_SERVICE_ERROR` | 1 |
| `mpzp_ru:MPZP_RU_GEOMETRY_UNUSABLE` | 1 |

## Zmiany względem poprzedniego przebiegu

Brak poprzedniego przebiegu do porównania — ten raport jest punktem odniesienia.

## Wyniki per działka

| # | case_id | Identyfikator działki | HTTP | status | kod błędu | MPZP | POG | czas [ms] | próby | request_id |
|---:|---|---|---:|---|---|---:|---:|---:|---:|---|
| 1 | `real-001-146510-8-0502-1-3` | `146510_8.0502.1/3` | 200 | partial | — | 0 | 0 | 94 356 | 1 | `live-smoke-20261222212908-001` |
| 2 | `real-002-146510-8-0310-82-2` | `146510_8.0310.82/2` | 200 | partial | — | 0 | 0 | 37 654 | 1 | `live-smoke-20261222212908-002` |
| 3 | `real-003-146510-8-0504-1` | `146510_8.0504.1` | 200 | partial | — | 0 | 0 | 38 072 | 1 | `live-smoke-20261222212908-003` |
| 4 | `real-004-146510-8-0309-1-4` | `146510_8.0309.1/4` | 200 | partial | — | 0 | 0 | 57 133 | 1 | `live-smoke-20261222212908-004` |
| 5 | `real-005-126105-9-0001-580-4` | `126105_9.0001.580/4` | 200 | partial | — | 1 | 0 | 60 324 | 1 | `live-smoke-20261222212908-005` |
| 6 | `real-006-126105-9-0001-49-2` | `126105_9.0001.49/2` | 200 | partial | — | 1 | 0 | 166 051 | 1 | `live-smoke-20261222212908-006` |
| 7 | `real-007-126105-9-0001-540-15` | `126105_9.0001.540/15` | 200 | partial | — | 2 | 0 | 104 489 | 1 | `live-smoke-20261222212908-007` |
| 8 | `real-008-126105-9-0119-181-10` | `126105_9.0119.181/10` | 200 | partial | — | 1 | 0 | 49 585 | 1 | `live-smoke-20261222212908-008` |
| 9 | `real-009-246101-1-0056-155-3` | `246101_1.0056.155/3` | 200 | partial | — | 0 | 1 | 20 304 | 1 | `live-smoke-20261222212908-009` |
| 10 | `real-010-246101-1-0055-68-13` | `246101_1.0055.68/13` | 200 | partial | — | 0 | 1 | 15 724 | 1 | `live-smoke-20261222212908-010` |
| 11 | `real-011-246101-1-0081-7` | `246101_1.0081.7` | 200 | partial | — | 0 | 1 | 18 414 | 1 | `live-smoke-20261222212908-011` |
| 12 | `real-012-246101-1-0056-110-1` | `246101_1.0056.110/1` | 200 | partial | — | 0 | 1 | 18 688 | 1 | `live-smoke-20261222212908-012` |
| 13 | `real-013-026201-1-0009-1319-4` | `026201_1.0009.1319/4` | 200 | partial | — | 2 | 1 | 30 309 | 1 | `live-smoke-20261222212908-013` |
| 14 | `real-014-026201-1-0010-410-1` | `026201_1.0010.410/1` | 200 | partial | — | 0 | 1 | 47 609 | 1 | `live-smoke-20261222212908-014` |
| 15 | `real-015-026201-1-0015-530` | `026201_1.0015.530` | 200 | partial | — | 1 | 2 | 37 826 | 1 | `live-smoke-20261222212908-015` |
| 16 | `real-016-026201-1-0009-579-9` | `026201_1.0009.579/9` | 200 | partial | — | 1 | 1 | 27 766 | 1 | `live-smoke-20261222212908-016` |
| 17 | `real-017-281603-4-0001-496-5` | `281603_4.0001.496/5` | 200 | partial | — | 0 | 0 | 24 555 | 1 | `live-smoke-20261222212908-017` |
| 18 | `real-018-281603-4-0001-358` | `281603_4.0001.358` | 200 | partial | — | 0 | 0 | 23 973 | 1 | `live-smoke-20261222212908-018` |
| 19 | `real-019-281603-4-0001-740` | `281603_4.0001.740` | 200 | partial | — | 0 | 0 | 16 843 | 1 | `live-smoke-20261222212908-019` |
| 20 | `real-020-281603-4-0002-130` | `281603_4.0002.130` | 200 | partial | — | 0 | 0 | 25 776 | 1 | `live-smoke-20261222212908-020` |
| 21 | `real-021-022104-2-0002-352` | `022104_2.0002.352` | 200 | partial | — | 0 | 0 | 22 442 | 1 | `live-smoke-20261222212908-021` |
| 22 | `real-022-022104-2-0002-288-20` | `022104_2.0002.288/20` | 200 | partial | — | 1 | 0 | 32 851 | 1 | `live-smoke-20261222212908-022` |
| 23 | `real-023-022104-2-0002-776` | `022104_2.0002.776` | 200 | partial | — | 1 | 0 | 33 369 | 1 | `live-smoke-20261222212908-023` |
| 24 | `real-024-022104-2-0002-230-2` | `022104_2.0002.230/2` | 200 | partial | — | 2 | 0 | 31 513 | 1 | `live-smoke-20261222212908-024` |
| 25 | `real-025-281603-4-0001-431-66` | `281603_4.0001.431/66` | 200 | partial | — | 0 | 0 | 25 872 | 1 | `live-smoke-20261222212908-025` |
| 26 | `real-026-281604-5-0011-107` | `281604_5.0011.107` | 200 | partial | — | 0 | 0 | 25 199 | 1 | `live-smoke-20261222212908-026` |
| 27 | `real-027-246101-1-0001-1043` | `246101_1.0001.1043` | 200 | partial | — | 0 | 1 | 15 310 | 1 | `live-smoke-20261222212908-027` |
| 28 | `real-028-246101-1-0004-737-26` | `246101_1.0004.737/26` | 200 | partial | — | 0 | 2 | 17 881 | 1 | `live-smoke-20261222212908-028` |
| 29 | `real-029-246101-1-0004-741-132` | `246101_1.0004.741/132` | 200 | partial | — | 0 | 2 | 17 029 | 1 | `live-smoke-20261222212908-029` |
| 30 | `real-030-026201-1-0009-578-2` | `026201_1.0009.578/2` | 200 | partial | — | 1 | 1 | 27 269 | 1 | `live-smoke-20261222212908-030` |
| 31 | `real-031-141801-4-0701-23-7` | `141801_4.0701.23/7` | 200 | partial | — | 0 | 1 | 23 415 | 1 | `live-smoke-20261222212908-031` |
| 32 | `real-032-141801-4-0701-23-8` | `141801_4.0701.23/8` | 200 | partial | — | 0 | 1 | 44 966 | 1 | `live-smoke-20261222212908-032` |
| 33 | `real-033-141801-5-0042-127-3` | `141801_5.0042.127/3` | 200 | partial | — | 0 | 1 | 18 788 | 1 | `live-smoke-20261222212908-033` |
| 34 | `real-034-141801-5-0035-292-6` | `141801_5.0035.292/6` | 200 | partial | — | 0 | 1 | 20 262 | 1 | `live-smoke-20261222212908-034` |
| 35 | `real-035-306401-1-0056-AR-08-67-1` | `306401_1.0056.AR_08.67/1` | 200 | partial | — | 0 | 1 | 14 715 | 1 | `live-smoke-20261222212908-035` |
| 36 | `real-036-306401-1-0023-AR-01-56-36` | `306401_1.0023.AR_01.56/36` | 200 | partial | — | 0 | 3 | 13 291 | 1 | `live-smoke-20261222212908-036` |
| 37 | `real-037-306401-1-0061-AR-26-2-1` | `306401_1.0061.AR_26.2/1` | 200 | partial | — | 0 | 1 | 44 392 | 1 | `live-smoke-20261222212908-037` |
| 38 | `real-038-206101-1-0003-172-33` | `206101_1.0003.172/33` | 200 | partial | — | 0 | 1 | 14 946 | 1 | `live-smoke-20261222212908-038` |
| 39 | `real-039-206101-1-0002-1714-17` | `206101_1.0002.1714/17` | 200 | partial | — | 0 | 3 | 19 554 | 1 | `live-smoke-20261222212908-039` |
| 40 | `real-040-206101-1-0001-227-1` | `206101_1.0001.227/1` | 200 | partial | — | 0 | 2 | 13 663 | 1 | `live-smoke-20261222212908-040` |
| 41 | `real-041-326201-1-4001-1-60` | `326201_1.4001.1/60` | 200 | partial | — | 0 | 17 | 43 522 | 1 | `live-smoke-20261222212908-041` |
| 42 | `real-042-326201-1-3005-24-1` | `326201_1.3005.24/1` | 200 | partial | — | 0 | 15 | 41 026 | 1 | `live-smoke-20261222212908-042` |
| 43 | `real-043-326201-1-4304-7` | `326201_1.4304.7` | 200 | partial | — | 0 | 2 | 31 493 | 1 | `live-smoke-20261222212908-043` |
| 44 | `real-044-161101-2-0084-1223` | `161101_2.0084.1223` | 200 | partial | — | 0 | 3 | 17 411 | 1 | `live-smoke-20261222212908-044` |
| 45 | `real-045-161101-2-0073-457` | `161101_2.0073.457` | 200 | partial | — | 0 | 2 | 17 624 | 1 | `live-smoke-20261222212908-045` |
| 46 | `real-046-161101-2-0043-417-9` | `161101_2.0043.417/9` | 200 | partial | — | 0 | 3 | 17 166 | 1 | `live-smoke-20261222212908-046` |
| 47 | `real-047-221101-1-0002-1-6` | `221101_1.0002.1/6` | 200 | partial | — | 0 | 2 | 5 579 | 1 | `live-smoke-20261222212908-047` |
| 48 | `real-048-221101-1-0001-647-4` | `221101_1.0001.647/4` | 200 | partial | — | 0 | 2 | 13 883 | 1 | `live-smoke-20261222212908-048` |
| 49 | `real-049-221101-1-0001-2-1` | `221101_1.0001.2/1` | 200 | partial | — | 0 | 1 | 20 797 | 1 | `live-smoke-20261222212908-049` |
| 50 | `real-050-143202-2-0025-1218` | `143202_2.0025.1218` | 200 | partial | — | 0 | 1 | 33 426 | 1 | `live-smoke-20261222212908-050` |
| 51 | `real-051-143202-2-0022-726` | `143202_2.0022.726` | 200 | partial | — | 0 | 0 | 32 169 | 1 | `live-smoke-20261222212908-051` |
| 52 | `real-052-143202-2-0022-712` | `143202_2.0022.712` | 200 | partial | — | 0 | 1 | 24 674 | 1 | `live-smoke-20261222212908-052` |
| 53 | `real-053-026401-1-0026-1544` | `026401_1.0026.1544` | 200 | partial | — | 0 | 1 | 34 353 | 1 | `live-smoke-20261222212908-053` |
| 54 | `real-054-026401-1-0046-1124` | `026401_1.0046.1124` | 200 | partial | — | 0 | 1 | 54 512 | 1 | `live-smoke-20261222212908-054` |
| 55 | `real-055-026401-1-0051-46` | `026401_1.0051.46` | 200 | partial | — | 0 | 3 | 36 858 | 1 | `live-smoke-20261222212908-055` |
| 56 | `real-056-200502-2-0006-863` | `200502_2.0006.863` | 200 | partial | — | 0 | 0 | 15 193 | 1 | `live-smoke-20261222212908-056` |
| 57 | `real-057-200502-2-0002-599` | `200502_2.0002.599` | 200 | partial | — | 0 | 0 | 14 447 | 1 | `live-smoke-20261222212908-057` |
| 58 | `real-058-200502-2-0002-519` | `200502_2.0002.519` | 200 | partial | — | 0 | 0 | 13 108 | 1 | `live-smoke-20261222212908-058` |
| 59 | `real-059-061404-4-0005-170-1` | `061404_4.0005.170/1` | 200 | partial | — | 0 | 0 | 51 847 | 1 | `live-smoke-20261222212908-059` |
| 60 | `real-060-061404-5-0002-102-1` | `061404_5.0002.102/1` | 200 | partial | — | 0 | 0 | 52 161 | 1 | `live-smoke-20261222212908-060` |
| 61 | `real-061-061404-5-0002-927-1` | `061404_5.0002.927/1` | 200 | partial | — | 0 | 0 | 53 312 | 1 | `live-smoke-20261222212908-061` |
| 62 | `real-062-180105-2-0016-102` | `180105_2.0016.102` | 200 | partial | — | 0 | 0 | 20 174 | 1 | `live-smoke-20261222212908-062` |
| 63 | `real-063-180105-2-0024-227` | `180105_2.0024.227` | 200 | partial | — | 0 | 0 | 11 288 | 1 | `live-smoke-20261222212908-063` |
| 64 | `real-064-180105-2-0013-135` | `180105_2.0013.135` | 200 | partial | — | 0 | 0 | 12 020 | 1 | `live-smoke-20261222212908-064` |

`MPZP`/`POG` — liczba stref w odpowiedzi; `—` oznacza brak sekcji albo błąd (nie zero). Czas dotyczy ostatniej próby, bez oczekiwania na `Retry-After`.
