# Live smoke korpusu referencyjnego — 2026-11-25

Przebieg korpusu referencyjnego (30 działek) na żywych usługach (`POST /analyze`), bez zamrożonych obserwacji — różnica względem ewaluacji offline (`evaluate_reference_corpus.py`, tryb `offline`) jest wynikiem tej pracy. W raporcie nie ma tokenów dostępu ani pełnych odpowiedzi.

**Wynik: PASS** — próg: 0 odpowiedzi 5xx i 0 braków odpowiedzi. 5xx: **0**, brak odpowiedzi: **0**, `complete`: **0** z 30 udanych analiz (HTTP 2xx).

## Metadane

| Pole | Wartość |
|---|---|
| Adres API | `http://127.0.0.1:18100` |
| Korpus | `BK-002-real-parcels-2026-09-23` (`sha256:65f16dc25c4fcde8…`) |
| Commit | `9b7a92065b9626148e3457ea92d9ddada782a5a0` + niezacommitowane zmiany |
| Start / koniec (UTC) | 2026-11-25T21:57:57Z / 2026-11-25T22:09:16Z (679.6 s) |
| Równoległość / limit czasu żądania | 3 / 180 s |
| `force_refresh` | false |
| Ponowienia po HTTP 429 (`Retry-After`) | 0 |

## Podsumowanie

### Statusy HTTP

| HTTP | Przypadki |
|---|---:|
| `200` | 30 |

### Status analizy (`status`, tylko HTTP 2xx)

| status | Przypadki |
|---|---:|
| `partial` | 30 |

### Kody błędów (`ErrorResponse.error`)

_brak danych_

### Czasy odpowiedzi

| Miara | ms |
|---|---:|
| p50 | 61 630 |
| p95 | 88 189 |
| maksimum | 108 895 |

### Strefy planistyczne

| Sekcja | Działki z ≥ 1 strefą | Suma stref | HTTP 2xx bez sekcji (`null`) |
|---|---:|---:|---:|
| MPZP (`mpzp_zones`) | 4 | 5 | 0 |
| POG (`pog.zones`) | 0 | 0 | 0 |

Brak sekcji (`null`) nie jest zerem stref, a brak stref nie dowodzi braku ograniczenia — zob. statusy źródeł w odpowiedzi API.

### Kompletność analizy (`completeness`, HTTP 2xx; AU-104)

Liczba sprawdzonych sekcji w zakresie analizy (status `complete` ⇔ wszystkie):

| sprawdzono | Przypadki |
|---|---:|
| `2 z 11` | 14 |
| `1 z 11` | 10 |
| `3 z 11` | 5 |
| `4 z 11` | 1 |

Sekcje, których brakowało (liczba analiz):

| sekcja | Przypadki |
|---|---:|
| `buildings` | 30 |
| `land_cover` | 30 |
| `mpzp_pog_relation` | 30 |
| `pog` | 30 |
| `pog_overlays` | 30 |
| `transport` | 30 |
| `terrain` | 29 |
| `mpzp` | 26 |
| `flood` | 21 |
| `nature` | 17 |

Podstawa ustalenia MPZP (analizy ze sprawdzoną sekcją MPZP):

| podstawa | Przypadki |
|---|---:|
| `document_candidate` | 3 |
| `no_match` | 1 |

### Droga i zabudowa sąsiednia (`road_context`, `neighbour_buildings`; BDOT10k, HTTP 2xx)

Statusy rozłączne: `available`, `no_match` (pusty ograniczony zasięg — nie dowód braku drogi), `no_coverage` (powiat bez zaimportowanego wydania — nie brak drogi ani budynków) i `unavailable` (awaria zapytania).

Droga (`road_context.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 30 |

Zabudowa sąsiednia (`neighbour_buildings.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 30 |

### Zagrożenie powodziowe i formy ochrony przyrody (`risk_sections`; ISOK, GDOŚ, HTTP 2xx; AU-205/206)

Etykieta: `available (relacja)` — sprawdzono w ograniczonym promieniu (`intersection`, `near`, `none_within_radius`; brak obiektu w promieniu nie jest brakiem ograniczenia poza nim) albo status awarii z powodem (`unavailable`/`error` — nigdy brak ograniczenia).

Zagrożenie powodziowe (`risk_sections[flood]`):

| status | Przypadki |
|---|---:|
| `unavailable (SERVICE_HTTP_ERROR)` | 18 |
| `available (near)` | 4 |
| `available (intersection)` | 3 |
| `unavailable (INVALID_RESPONSE)` | 3 |
| `available (none_within_radius)` | 2 |

Formy ochrony przyrody (`risk_sections[nature]`):

| status | Przypadki |
|---|---:|
| `unavailable (INVALID_RESPONSE)` | 17 |
| `available (near)` | 9 |
| `available (none_within_radius)` | 3 |
| `available (intersection)` | 1 |

Wstępna ocena WORP (`risk_sections[flood].preliminary_assessment`; `contract_required` do potwierdzenia kontraktu):

| status | Przypadki |
|---|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 30 |

Dane ewidencyjne EGiB (`egib`; `contract_required` do potwierdzenia kontraktu powiatu — AU-212):

| status | Przypadki |
|---|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 30 |

Parametry geometrii (długość, szerokość, współczynnik kształtu) obecne w 30 z 30 odpowiedzi; przypadki terenu złożonego (parcels/polygon): 0.

### Ostrzeżenia (`warnings[].code`, HTTP 2xx)

| kod | Przypadki |
|---|---:|
| `ADDITIONAL_GEOLOGY_ADDITIONAL_SERVICE_ERROR` | 30 |
| `ADDITIONAL_HYDROGEOLOGY_ADDITIONAL_SERVICE_ERROR` | 30 |
| `KIUT_WARNING` | 30 |
| `LAND_COVER_NO_ACTIVE_RELEASE` | 30 |
| `MPZP_WARNING` | 30 |
| `NEIGHBOUR_BUILDINGS_NO_ACTIVE_RELEASE` | 30 |
| `NO_LOCAL_RELEASE` | 30 |
| `OUZ_DATA_UNAVAILABLE` | 30 |
| `POG_DISCOVERY_ONLY` | 30 |
| `POG_RU_CATALOG_SOURCE` | 30 |
| `ROAD_CONTEXT_NO_ACTIVE_RELEASE` | 30 |
| `NMT_RELIEF_WARNING` | 29 |
| `ISOK_WARNING` | 23 |
| `GDOS_WARNING` | 19 |
| `POG_EMPTY_RESPONSE_NOT_ABSENCE` | 18 |
| `POG_NOT_FOUND_IN_SOURCE` | 18 |
| `POG_SCENARIO_UNKNOWN` | 18 |
| `MPZP_DOCUMENT_OR_SYMBOL_MISSING` | 14 |
| `MPZP_POG_INPUT_INCOMPLETE` | 12 |
| `POG_COVERAGE_PARTIAL` | 12 |
| `POG_VECTOR_LINK_MISSING` | 12 |
| `ADDITIONAL_NOISE_ADDITIONAL_SERVICE_TIMEOUT` | 11 |
| `MPZP_DISCOVERY_UNAVAILABLE` | 11 |
| `POG_IMPORT_PENDING` | 10 |
| `MPZP_VECTOR_UNAVAILABLE` | 4 |
| `NMT_WARNING` | 3 |
| `ADDITIONAL_NOISE_ADDITIONAL_SERVICE_ERROR` | 2 |
| `POG_IMPORT_QUEUED` | 2 |
| `KIMPZP_PARTIAL_SERVICE_ERROR` | 1 |
| `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS` | 1 |
| `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` | 1 |
| `MPZP_NOT_FOUND` | 1 |
| `PARAMETER_CONFLICT` | 1 |

## Zmiany względem poprzedniego przebiegu

Poprzedni przebieg: 2026-11-25T17:45:22.770811Z (commit `9b7a92065b9626148e3457ea92d9ddada782a5a0`). Bez zmian: 30 przypadków.

| Wskaźnik | Poprzednio | Teraz |
|---|---:|---:|
| Odpowiedzi 5xx | 0 | 0 |
| Brak odpowiedzi | 0 | 0 |
| Udane analizy (2xx) | 30 | 30 |
| Analizy `complete` | 0 | 0 |
| Działki z ≥ 1 strefą MPZP | 4 | 4 |
| Działki z ≥ 1 strefą POG | 0 | 0 |
| Czas p50 [ms] | 62166.55 | 61629.75 |
| Czas p95 [ms] | 100400.59499999997 | 88188.74499999992 |

**Kompletność: liczba sprawdzonych sekcji (z liczby sekcji w zakresie)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `1 z 11` | 3 | 10 |
| `2 z 11` | 17 | 14 |
| `3 z 11` | 10 | 5 |
| `4 z 11` | 0 | 1 |

**Kompletność: sekcje, których brakowało**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `buildings` | 30 | 30 |
| `flood` | 18 | 21 |
| `land_cover` | 30 | 30 |
| `mpzp` | 26 | 26 |
| `mpzp_pog_relation` | 30 | 30 |
| `nature` | 9 | 17 |
| `pog` | 30 | 30 |
| `pog_overlays` | 30 | 30 |
| `terrain` | 30 | 29 |
| `transport` | 30 | 30 |

**Droga (`road_context.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 30 | 30 |

**Zabudowa sąsiednia (`neighbour_buildings.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 30 | 30 |

**Zagrożenie powodziowe (`risk_sections[flood]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (intersection)` | 6 | 3 |
| `available (near)` | 6 | 4 |
| `available (none_within_radius)` | 0 | 2 |
| `unavailable (INVALID_RESPONSE)` | 2 | 3 |
| `unavailable (SERVICE_HTTP_ERROR)` | 16 | 18 |

**Formy ochrony przyrody (`risk_sections[nature]`: status i relacja)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `available (intersection)` | 1 | 1 |
| `available (near)` | 13 | 9 |
| `available (none_within_radius)` | 7 | 3 |
| `unavailable (INVALID_RESPONSE)` | 9 | 17 |

**Wstępna ocena WORP (`preliminary_assessment.status`)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 30 | 30 |

**Dane ewidencyjne EGiB (`egib.status`: status i powód)**

| wartość | Poprzednio | Teraz |
|---|---:|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 30 | 30 |

### Nowe regresje (0)

_brak_

### Naprawy (0)

_brak_

## Wyniki per działka

| # | case_id | Identyfikator działki | HTTP | status | kod błędu | MPZP | POG | czas [ms] | próby | request_id |
|---:|---|---|---:|---|---|---:|---:|---:|---:|---|
| 1 | `real-001-146510-8-0502-1-3` | `146510_8.0502.1/3` | 200 | partial | — | 0 | 0 | 61 591 | 1 | `live-smoke-20261125215757-001` |
| 2 | `real-002-146510-8-0310-82-2` | `146510_8.0310.82/2` | 200 | partial | — | 0 | 0 | 48 884 | 1 | `live-smoke-20261125215757-002` |
| 3 | `real-003-146510-8-0504-1` | `146510_8.0504.1` | 200 | partial | — | 0 | 0 | 48 886 | 1 | `live-smoke-20261125215757-003` |
| 4 | `real-004-146510-8-0309-1-4` | `146510_8.0309.1/4` | 200 | partial | — | 0 | 0 | 54 802 | 1 | `live-smoke-20261125215757-004` |
| 5 | `real-005-126105-9-0001-580-4` | `126105_9.0001.580/4` | 200 | partial | — | 1 | 0 | 53 690 | 1 | `live-smoke-20261125215757-005` |
| 6 | `real-006-126105-9-0001-49-2` | `126105_9.0001.49/2` | 200 | partial | — | 1 | 0 | 108 895 | 1 | `live-smoke-20261125215757-006` |
| 7 | `real-007-126105-9-0001-540-15` | `126105_9.0001.540/15` | 200 | partial | — | 2 | 0 | 74 627 | 1 | `live-smoke-20261125215757-007` |
| 8 | `real-008-126105-9-0119-181-10` | `126105_9.0119.181/10` | 200 | partial | — | 1 | 0 | 99 285 | 1 | `live-smoke-20261125215757-008` |
| 9 | `real-009-246101-1-0056-155-3` | `246101_1.0056.155/3` | 200 | partial | — | 0 | 0 | 72 676 | 1 | `live-smoke-20261125215757-009` |
| 10 | `real-010-246101-1-0055-68-13` | `246101_1.0055.68/13` | 200 | partial | — | 0 | 0 | 65 908 | 1 | `live-smoke-20261125215757-010` |
| 11 | `real-011-246101-1-0081-7` | `246101_1.0081.7` | 200 | partial | — | 0 | 0 | 61 623 | 1 | `live-smoke-20261125215757-011` |
| 12 | `real-012-246101-1-0056-110-1` | `246101_1.0056.110/1` | 200 | partial | — | 0 | 0 | 61 717 | 1 | `live-smoke-20261125215757-012` |
| 13 | `real-013-026201-1-0009-1319-4` | `026201_1.0009.1319/4` | 200 | partial | — | 0 | 0 | 61 161 | 1 | `live-smoke-20261125215757-013` |
| 14 | `real-014-026201-1-0010-410-1` | `026201_1.0010.410/1` | 200 | partial | — | 0 | 0 | 61 573 | 1 | `live-smoke-20261125215757-014` |
| 15 | `real-015-026201-1-0015-530` | `026201_1.0015.530` | 200 | partial | — | 0 | 0 | 61 613 | 1 | `live-smoke-20261125215757-015` |
| 16 | `real-016-026201-1-0009-579-9` | `026201_1.0009.579/9` | 200 | partial | — | 0 | 0 | 61 486 | 1 | `live-smoke-20261125215757-016` |
| 17 | `real-017-281603-4-0001-496-5` | `281603_4.0001.496/5` | 200 | partial | — | 0 | 0 | 65 250 | 1 | `live-smoke-20261125215757-017` |
| 18 | `real-018-281603-4-0001-358` | `281603_4.0001.358` | 200 | partial | — | 0 | 0 | 61 280 | 1 | `live-smoke-20261125215757-018` |
| 19 | `real-019-281603-4-0001-740` | `281603_4.0001.740` | 200 | partial | — | 0 | 0 | 61 252 | 1 | `live-smoke-20261125215757-019` |
| 20 | `real-020-281603-4-0002-130` | `281603_4.0002.130` | 200 | partial | — | 0 | 0 | 62 878 | 1 | `live-smoke-20261125215757-020` |
| 21 | `real-021-022104-2-0002-352` | `022104_2.0002.352` | 200 | partial | — | 0 | 0 | 66 718 | 1 | `live-smoke-20261125215757-021` |
| 22 | `real-022-022104-2-0002-288-20` | `022104_2.0002.288/20` | 200 | partial | — | 0 | 0 | 66 328 | 1 | `live-smoke-20261125215757-022` |
| 23 | `real-023-022104-2-0002-776` | `022104_2.0002.776` | 200 | partial | — | 0 | 0 | 58 470 | 1 | `live-smoke-20261125215757-023` |
| 24 | `real-024-022104-2-0002-230-2` | `022104_2.0002.230/2` | 200 | partial | — | 0 | 0 | 62 327 | 1 | `live-smoke-20261125215757-024` |
| 25 | `real-025-281603-4-0001-431-66` | `281603_4.0001.431/66` | 200 | partial | — | 0 | 0 | 62 485 | 1 | `live-smoke-20261125215757-025` |
| 26 | `real-026-281604-5-0011-107` | `281604_5.0011.107` | 200 | partial | — | 0 | 0 | 60 814 | 1 | `live-smoke-20261125215757-026` |
| 27 | `real-027-246101-1-0001-1043` | `246101_1.0001.1043` | 200 | partial | — | 0 | 0 | 61 792 | 1 | `live-smoke-20261125215757-027` |
| 28 | `real-028-246101-1-0004-737-26` | `246101_1.0004.737/26` | 200 | partial | — | 0 | 0 | 61 636 | 1 | `live-smoke-20261125215757-028` |
| 29 | `real-029-246101-1-0004-741-132` | `246101_1.0004.741/132` | 200 | partial | — | 0 | 0 | 61 859 | 1 | `live-smoke-20261125215757-029` |
| 30 | `real-030-026201-1-0009-578-2` | `026201_1.0009.578/2` | 200 | partial | — | 0 | 0 | 61 452 | 1 | `live-smoke-20261125215757-030` |

`MPZP`/`POG` — liczba stref w odpowiedzi; `—` oznacza brak sekcji albo błąd (nie zero). Czas dotyczy ostatniej próby, bez oczekiwania na `Retry-After`.
