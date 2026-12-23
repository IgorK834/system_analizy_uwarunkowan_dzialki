# Wynik ewaluacji korpusu referencyjnego

## Metadane eksperymentu

| Pole | Wartość |
|---|---|
| `schema_version` | `1.0.0` |
| `commit_sha` | `ee5912f08ba489d3fbd77f0c5f81259a83755577` |
| `corpus_sha256` | `5b44b64696d6e329f3a7d2dcfff79c2878a475b969c6e2d607d571e70964fc0c` |
| `seed` | `20260923` |
| `source_release_ids` | `{"gdos": "gdos@2026-09-23", "gdos_v2": "gdos_v2@2026-12-22", "isok": "isok@2026-09-23", "isok_v2": "isok_v2@2026-12-22", "kimpzp": "kimpzp@2026-09-23", "kimpzp_v2": "kimpzp_v2@2026-12-22", "krakow_mpzp": "krakow_mpzp@2026-09-23", "nmt": "nmt@2026-09-23", "nmt_v2": "nmt_v2@2026-12-22", "ru_pog": "ru_pog@2026-09-23", "ru_pog_v2": "ru_pog_v2@2026-12-22", "uldk": "uldk@2026-09-23", "uldk_v2": "uldk_v2@2026-12-22"}` |
| `timestamps` | `{"finished_at": "2026-12-22T21:45:32.512328Z", "started_at": "2026-12-22T21:45:32.445307Z"}` |

## Metryki

| Metryka | Wartość | Jednostka | Mianownik |
|---|---:|---|---:|
| `case_count` | 64 | case |  |
| `failed_cases` | 0 | case |  |
| `parcel_identification_accuracy` | 1.000000 | ratio | 64 |
| `zone_class_accuracy` | 1.000000 | ratio | 33 |
| `zone_share_mae` | 0.000000 | percentage_point | 51 |
| `zone_share_max_absolute_error` | 0.000000 | percentage_point | 51 |
| `risk_area_mae` | 0.000000 | square_metre | 68 |
| `risk_area_max_absolute_error` | 0.000000 | square_metre | 68 |
| `risk_share_mae` | 0.000000 | percentage_point | 68 |
| `unknown_case_share` | 0.921875 | ratio | 64 |
| `partial_case_share` | 1.000000 | ratio | 64 |
| `manual_review_case_share` | 0.390625 | ratio | 64 |
| `field_completeness` | 0.654514 | ratio | 1152 |
| `duration_p50` | 0.078896 | millisecond |  |
| `duration_p95` | 0.471538 | millisecond |  |
| `cache_hits` | 61 | case |  |
| `cache_misses` | 3 | case |  |

### Warunki binarne

| Warunek | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `flood_intersection` | 23 | 0 | 0 | 40 | 1.000000 | 1.000000 | 1.000000 |
| `nature_intersection` | 27 | 0 | 0 | 35 | 1.000000 | 1.000000 | 1.000000 |
| `ouz_presence` | 11 | 0 | 0 | 17 | 1.000000 | 1.000000 | 1.000000 |
| `aggregate` | 61 | 0 | 0 | 92 | 1.000000 | 1.000000 | 1.000000 |

## Przypadki

| case_id | status | cache | czas [ms] | unknown | manual review | błąd |
|---|---|---|---:|---|---|---|
| `real-001-146510-8-0502-1-3` | partial | miss | 0.596 | true | false |  |
| `real-002-146510-8-0310-82-2` | partial | hit | 0.104 | true | false |  |
| `real-003-146510-8-0504-1` | partial | hit | 0.085 | true | false |  |
| `real-004-146510-8-0309-1-4` | partial | hit | 0.072 | true | false |  |
| `real-005-126105-9-0001-580-4` | partial | miss | 0.175 | true | false |  |
| `real-006-126105-9-0001-49-2` | partial | hit | 0.072 | true | false |  |
| `real-007-126105-9-0001-540-15` | partial | hit | 0.178 | true | false |  |
| `real-008-126105-9-0119-181-10` | partial | hit | 0.069 | true | false |  |
| `real-009-246101-1-0056-155-3` | partial | miss | 0.069 | true | false |  |
| `real-010-246101-1-0055-68-13` | partial | hit | 0.081 | true | false |  |
| `real-011-246101-1-0081-7` | partial | hit | 0.065 | true | false |  |
| `real-012-246101-1-0056-110-1` | partial | hit | 0.065 | true | false |  |
| `real-013-026201-1-0009-1319-4` | partial | hit | 0.080 | true | true |  |
| `real-014-026201-1-0010-410-1` | partial | hit | 0.080 | true | true |  |
| `real-015-026201-1-0015-530` | partial | hit | 0.069 | true | true |  |
| `real-016-026201-1-0009-579-9` | partial | hit | 0.066 | true | true |  |
| `real-017-281603-4-0001-496-5` | partial | hit | 0.097 | true | true |  |
| `real-018-281603-4-0001-358` | partial | hit | 0.062 | true | true |  |
| `real-019-281603-4-0001-740` | partial | hit | 0.060 | true | true |  |
| `real-020-281603-4-0002-130` | partial | hit | 0.064 | true | true |  |
| `real-021-022104-2-0002-352` | partial | hit | 0.061 | true | true |  |
| `real-022-022104-2-0002-288-20` | partial | hit | 0.071 | true | true |  |
| `real-023-022104-2-0002-776` | partial | hit | 0.062 | true | true |  |
| `real-024-022104-2-0002-230-2` | partial | hit | 0.058 | true | true |  |
| `real-025-281603-4-0001-431-66` | partial | hit | 0.106 | true | true |  |
| `real-026-281604-5-0011-107` | partial | hit | 0.063 | true | false |  |
| `real-027-246101-1-0001-1043` | partial | hit | 0.069 | true | true |  |
| `real-028-246101-1-0004-737-26` | partial | hit | 0.063 | true | false |  |
| `real-029-246101-1-0004-741-132` | partial | hit | 0.070 | true | false |  |
| `real-030-026201-1-0009-578-2` | partial | hit | 0.079 | true | true |  |
| `real-031-141801-4-0701-23-7` | partial | hit | 0.063 | false | true |  |
| `real-032-141801-4-0701-23-8` | partial | hit | 0.061 | false | true |  |
| `real-033-141801-5-0042-127-3` | partial | hit | 0.058 | false | true |  |
| `real-034-141801-5-0035-292-6` | partial | hit | 0.126 | true | false |  |
| `real-035-306401-1-0056-AR-08-67-1` | partial | hit | 0.064 | false | true |  |
| `real-036-306401-1-0023-AR-01-56-36` | partial | hit | 0.157 | true | true |  |
| `real-037-306401-1-0061-AR-26-2-1` | partial | hit | 0.078 | false | true |  |
| `real-038-206101-1-0003-172-33` | partial | hit | 0.060 | true | false |  |
| `real-039-206101-1-0002-1714-17` | partial | hit | 0.111 | true | false |  |
| `real-040-206101-1-0001-227-1` | partial | hit | 0.067 | true | false |  |
| `real-041-326201-1-4001-1-60` | partial | hit | 2.104 | true | true |  |
| `real-042-326201-1-3005-24-1` | partial | hit | 0.300 | true | false |  |
| `real-043-326201-1-4304-7` | partial | hit | 0.110 | true | false |  |
| `real-044-161101-2-0084-1223` | partial | hit | 0.088 | true | false |  |
| `real-045-161101-2-0073-457` | partial | hit | 0.076 | true | false |  |
| `real-046-161101-2-0043-417-9` | partial | hit | 0.079 | true | false |  |
| `real-047-221101-1-0002-1-6` | partial | hit | 0.540 | true | false |  |
| `real-048-221101-1-0001-647-4` | partial | hit | 0.502 | true | false |  |
| `real-049-221101-1-0001-2-1` | partial | hit | 0.098 | true | false |  |
| `real-050-143202-2-0025-1218` | partial | hit | 0.069 | true | false |  |
| `real-051-143202-2-0022-726` | partial | hit | 0.173 | true | false |  |
| `real-052-143202-2-0022-712` | partial | hit | 0.096 | true | false |  |
| `real-053-026401-1-0026-1544` | partial | hit | 0.079 | true | false |  |
| `real-054-026401-1-0046-1124` | partial | hit | 0.210 | true | false |  |
| `real-055-026401-1-0051-46` | partial | hit | 0.117 | true | false |  |
| `real-056-200502-2-0006-863` | partial | hit | 0.123 | true | false |  |
| `real-057-200502-2-0002-599` | partial | hit | 0.068 | true | false |  |
| `real-058-200502-2-0002-519` | partial | hit | 0.066 | true | false |  |
| `real-059-061404-4-0005-170-1` | partial | hit | 0.066 | true | true |  |
| `real-060-061404-5-0002-102-1` | partial | hit | 0.107 | true | true |  |
| `real-061-061404-5-0002-927-1` | partial | hit | 0.100 | true | true |  |
| `real-062-180105-2-0016-102` | partial | hit | 0.084 | true | false |  |
| `real-063-180105-2-0024-227` | partial | hit | 0.122 | true | false |  |
| `real-064-180105-2-0013-135` | partial | hit | 0.101 | true | false |  |

## Próg regresji

Wszystkie zadeklarowane progi zostały spełnione.

`ambiguous` usuwa wyłącznie wskazaną metrykę z jej accuracy/MAE. 
Przypadek nadal występuje w tabeli i mianowniku kompletności.

## Osobno: korpus 1.0 i rozszerzenie

Rozszerzenie: wartości oczekiwane wyznaczył model (nie na ślepo, bez przeglądu człowieka). Nie są podstawą twierdzeń o ogólności.

| metryka | base_1.0 | extension_model_annotated_pending_review |
|---|---:|---:|
| parcel_identification_accuracy | 1.000000 | 1.000000 |
| zone_class_accuracy | 1.000000 | 1.000000 |
| zone_share_mae | 0.000000 | 0.000000 |
| field_completeness | 0.675926 | 0.635621 |
| unknown_case_share | 1.000000 | 0.852941 |
| manual_review_case_share | 0.500000 | 0.294118 |
| failed_cases | 0 | 0 |
| flood_intersection (tp/fp/fn/tn) | 8/0/0/21 | 15/0/0/19 |
| nature_intersection (tp/fp/fn/tn) | 2/0/0/26 | 25/0/0/9 |
| ouz_presence (tp/fp/fn/tn) | 4/0/0/2 | 7/0/0/15 |
