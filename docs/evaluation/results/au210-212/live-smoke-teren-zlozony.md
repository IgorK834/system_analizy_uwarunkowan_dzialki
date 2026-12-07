# Live smoke korpusu referencyjnego — 2026-10-28

Przebieg korpusu referencyjnego (6 działek) na żywych usługach (`POST /analyze`), bez zamrożonych obserwacji — różnica względem ewaluacji offline (`evaluate_reference_corpus.py`, tryb `offline`) jest wynikiem tej pracy. W raporcie nie ma tokenów dostępu ani pełnych odpowiedzi.

**Wynik: PASS** — próg: 0 odpowiedzi 5xx i 0 braków odpowiedzi. 5xx: **0**, brak odpowiedzi: **0**, `complete`: **0** z 6 udanych analiz (HTTP 2xx).

## Metadane

| Pole | Wartość |
|---|---|
| Adres API | `http://backend:8000` |
| Korpus | `au210-212-area-smoke` (`sha256:2634fea7ac0dc88c…`) |
| Commit | `unknown` |
| Start / koniec (UTC) | 2026-10-28T11:33:10Z / 2026-10-28T11:33:45Z (35.0 s) |
| Równoległość / limit czasu żądania | 2 / 240 s |
| `force_refresh` | false |
| Ponowienia po HTTP 429 (`Retry-After`) | 0 |

## Podsumowanie

### Statusy HTTP

| HTTP | Przypadki |
|---|---:|
| `200` | 6 |

### Status analizy (`status`, tylko HTTP 2xx)

| status | Przypadki |
|---|---:|
| `partial` | 6 |

### Kody błędów (`ErrorResponse.error`)

_brak danych_

### Czasy odpowiedzi

| Miara | ms |
|---|---:|
| p50 | 11 178 |
| p95 | 13 171 |
| maksimum | 13 360 |

### Strefy planistyczne

| Sekcja | Działki z ≥ 1 strefą | Suma stref | HTTP 2xx bez sekcji (`null`) |
|---|---:|---:|---:|
| MPZP (`mpzp_zones`) | 0 | 0 | 0 |
| POG (`pog.zones`) | 0 | 0 | 0 |

Brak sekcji (`null`) nie jest zerem stref, a brak stref nie dowodzi braku ograniczenia — zob. statusy źródeł w odpowiedzi API.

### Kompletność analizy (`completeness`, HTTP 2xx; AU-104)

Liczba sprawdzonych sekcji w zakresie analizy (status `complete` ⇔ wszystkie):

| sprawdzono | Przypadki |
|---|---:|
| `4 z 11` | 6 |

Sekcje, których brakowało (liczba analiz):

| sekcja | Przypadki |
|---|---:|
| `buildings` | 6 |
| `land_cover` | 6 |
| `mpzp` | 6 |
| `mpzp_pog_relation` | 6 |
| `pog` | 6 |
| `pog_overlays` | 6 |
| `transport` | 6 |

Podstawa ustalenia MPZP (analizy ze sprawdzoną sekcją MPZP):

_brak danych_

### Droga i zabudowa sąsiednia (`road_context`, `neighbour_buildings`; BDOT10k, HTTP 2xx)

Statusy rozłączne: `available`, `no_match` (pusty ograniczony zasięg — nie dowód braku drogi), `no_coverage` (powiat bez zaimportowanego wydania — nie brak drogi ani budynków) i `unavailable` (awaria zapytania).

Droga (`road_context.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 6 |

Zabudowa sąsiednia (`neighbour_buildings.status`):

| status | Przypadki |
|---|---:|
| `no_coverage (NO_ACTIVE_RELEASE)` | 6 |

### Zagrożenie powodziowe i formy ochrony przyrody (`risk_sections`; ISOK, GDOŚ, HTTP 2xx; AU-205/206)

Etykieta: `available (relacja)` — sprawdzono w ograniczonym promieniu (`intersection`, `near`, `none_within_radius`; brak obiektu w promieniu nie jest brakiem ograniczenia poza nim) albo status awarii z powodem (`unavailable`/`error` — nigdy brak ograniczenia).

Zagrożenie powodziowe (`risk_sections[flood]`):

| status | Przypadki |
|---|---:|
| `available (near)` | 4 |
| `available (intersection)` | 2 |

Formy ochrony przyrody (`risk_sections[nature]`):

| status | Przypadki |
|---|---:|
| `available (intersection)` | 4 |
| `available (near)` | 1 |
| `available (none_within_radius)` | 1 |

Wstępna ocena WORP (`risk_sections[flood].preliminary_assessment`; `contract_required` do potwierdzenia kontraktu):

| status | Przypadki |
|---|---:|
| `contract_required (WORP_CONTRACT_NOT_CONFIRMED)` | 6 |

Dane ewidencyjne EGiB (`egib`; `contract_required` do potwierdzenia kontraktu powiatu — AU-212):

| status | Przypadki |
|---|---:|
| `no_coverage (EGIB_CONTRACT_REQUIRED)` | 4 |
| `no_coverage (EGIB_POLYGON_NOT_A_PARCEL)` | 2 |

Parametry geometrii (długość, szerokość, współczynnik kształtu) obecne w 6 z 6 odpowiedzi; przypadki terenu złożonego (parcels/polygon): 4.

### Ostrzeżenia (`warnings[].code`, HTTP 2xx)

| kod | Przypadki |
|---|---:|
| `KIUT_WARNING` | 6 |
| `LAND_COVER_NO_ACTIVE_RELEASE` | 6 |
| `MPZP_WARNING` | 6 |
| `NEIGHBOUR_BUILDINGS_NO_ACTIVE_RELEASE` | 6 |
| `NO_LOCAL_RELEASE` | 6 |
| `OUZ_DATA_UNAVAILABLE` | 6 |
| `POG_DISCOVERY_ONLY` | 6 |
| `POG_RU_CATALOG_SOURCE` | 6 |
| `ROAD_CONTEXT_NO_ACTIVE_RELEASE` | 6 |
| `POG_EMPTY_RESPONSE_NOT_ABSENCE` | 5 |
| `POG_NOT_FOUND_IN_SOURCE` | 5 |
| `POG_SCENARIO_UNKNOWN` | 5 |
| `MPZP_MULTIPLE_ACTS_AT_POINT` | 4 |
| `AREA_COMPOSITION` | 3 |
| `ISOK_WARNING` | 1 |
| `MPZP_DISCOVERY_UNAVAILABLE` | 1 |
| `MPZP_DOCUMENT_OR_SYMBOL_MISSING` | 1 |
| `MPZP_POG_INPUT_INCOMPLETE` | 1 |
| `NMT_CROSSCHECK_DIFF` | 1 |
| `POG_COVERAGE_PARTIAL` | 1 |
| `POG_IMPORT_QUEUED` | 1 |
| `POG_VECTOR_LINK_MISSING` | 1 |

## Zmiany względem poprzedniego przebiegu

Brak poprzedniego przebiegu do porównania — ten raport jest punktem odniesienia.

## Wyniki per działka

| # | case_id | Identyfikator działki | HTTP | status | kod błędu | MPZP | POG | czas [ms] | próby | request_id |
|---:|---|---|---:|---|---|---:|---:|---:|---:|---|
| 1 | `parcel-gora-kalwaria-23-8` | `141801_4.0701.23/8` | 200 | partial | — | 0 | 0 | 10 412 | 1 | `live-smoke-20261028113310-001` |
| 2 | `parcels-gora-kalwaria-23-7-23-8` | `parcels-gora-kalwaria-23-7-23-8` | 200 | partial | — | 0 | 0 | 972 | 1 | `live-smoke-20261028113310-002` |
| 3 | `polygon-gora-kalwaria-23-8-outline` | `polygon-gora-kalwaria-23-8-outline` | 200 | partial | — | 0 | 0 | 13 360 | 1 | `live-smoke-20261028113310-003` |
| 4 | `polygon-gora-kalwaria-5-6-ha` | `polygon-gora-kalwaria-5-6-ha` | 200 | partial | — | 0 | 0 | 11 944 | 1 | `live-smoke-20261028113310-004` |
| 5 | `parcels-warszawa-disjoint` | `parcels-warszawa-disjoint` | 200 | partial | — | 0 | 0 | 8 484 | 1 | `live-smoke-20261028113310-005` |
| 6 | `parcel-legnica-egib-powiat-0262` | `026201_1.0009.1319/4` | 200 | partial | — | 0 | 0 | 12 605 | 1 | `live-smoke-20261028113310-006` |

`MPZP`/`POG` — liczba stref w odpowiedzi; `—` oznacza brak sekcji albo błąd (nie zero). Czas dotyczy ostatniej próby, bez oczekiwania na `Retry-After`.
