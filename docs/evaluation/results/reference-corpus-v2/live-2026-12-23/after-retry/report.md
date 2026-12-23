# Wynik ewaluacji korpusu referencyjnego

## Metadane eksperymentu

| Pole | Wartość |
|---|---|
| `schema_version` | `1.0.0` |
| `commit_sha` | `4b5f82ee9e77e83b31fc70c1a2d2bf2e72fba86e` |
| `corpus_sha256` | `5b44b64696d6e329f3a7d2dcfff79c2878a475b969c6e2d607d571e70964fc0c` |
| `seed` | `20260923` |
| `mode` | `live` |
| `base_url` | `http://dzialki-t402-proxy:9000` |
| `source_release_ids` | `{"gdos": "gdos@2026-09-23", "gdos_v2": "gdos_v2@2026-12-22", "isok": "isok@2026-09-23", "isok_v2": "isok_v2@2026-12-22", "kimpzp": "kimpzp@2026-09-23", "kimpzp_v2": "kimpzp_v2@2026-12-22", "krakow_mpzp": "krakow_mpzp@2026-09-23", "nmt": "nmt@2026-09-23", "nmt_v2": "nmt_v2@2026-12-22", "ru_pog": "ru_pog@2026-09-23", "ru_pog_v2": "ru_pog_v2@2026-12-22", "uldk": "uldk@2026-09-23", "uldk_v2": "uldk_v2@2026-12-22"}` |
| `timestamps` | `{"finished_at": "2026-12-23T20:55:15.569091Z", "started_at": "2026-12-23T20:55:15.044105Z"}` |

## Metryki

| Metryka | Wartość | Jednostka | Mianownik |
|---|---:|---|---:|
| `case_count` | 64 | case |  |
| `failed_cases` | 0 | case |  |
| `parcel_identification_accuracy` | 1.000000 | ratio | 64 |
| `zone_class_accuracy` | 0.878788 | ratio | 33 |
| `zone_share_mae` | 0.002282 | percentage_point | 43 |
| `zone_share_max_absolute_error` | 0.036635 | percentage_point | 43 |
| `risk_area_mae` | 0.000000 | square_metre | 36 |
| `risk_area_max_absolute_error` | 0.000000 | square_metre | 36 |
| `risk_share_mae` | 0.000022 | percentage_point | 36 |
| `unknown_case_share` | 0.968750 | ratio | 64 |
| `partial_case_share` | 1.000000 | ratio | 64 |
| `manual_review_case_share` | 0.343750 | ratio | 64 |
| `field_completeness` | 0.610243 | ratio | 1152 |
| `duration_p50` | 2.543646 | millisecond |  |
| `duration_p95` | 9.533173 | millisecond |  |
| `cache_hits` | 0 | case |  |
| `cache_misses` | 0 | case |  |

### Warunki binarne

| Warunek | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `flood_intersection` | 15 | 0 | 0 | 35 | 1.000000 | 1.000000 | 1.000000 |
| `nature_intersection` | 3 | 0 | 0 | 9 | 1.000000 | 1.000000 | 1.000000 |
| `ouz_presence` | 10 | 0 | 1 | 17 | 1.000000 | 0.909091 | 0.952381 |
| `aggregate` | 28 | 0 | 1 | 61 | 1.000000 | 0.965517 | 0.982456 |

## Przypadki

| case_id | status | cache | czas [ms] | unknown | manual review | błąd |
|---|---|---|---:|---|---|---|
| `real-001-146510-8-0502-1-3` | partial | unknown | 6.571 | true | true |  |
| `real-002-146510-8-0310-82-2` | partial | unknown | 3.233 | true | true |  |
| `real-003-146510-8-0504-1` | partial | unknown | 2.897 | true | true |  |
| `real-004-146510-8-0309-1-4` | partial | unknown | 2.146 | true | true |  |
| `real-005-126105-9-0001-580-4` | partial | unknown | 2.557 | true | false |  |
| `real-006-126105-9-0001-49-2` | partial | unknown | 2.149 | true | false |  |
| `real-007-126105-9-0001-540-15` | partial | unknown | 2.514 | true | false |  |
| `real-008-126105-9-0119-181-10` | partial | unknown | 2.048 | true | false |  |
| `real-009-246101-1-0056-155-3` | partial | unknown | 3.721 | true | false |  |
| `real-010-246101-1-0055-68-13` | partial | unknown | 2.823 | true | false |  |
| `real-011-246101-1-0081-7` | partial | unknown | 2.538 | true | false |  |
| `real-012-246101-1-0056-110-1` | partial | unknown | 2.564 | true | false |  |
| `real-013-026201-1-0009-1319-4` | partial | unknown | 11.532 | true | false |  |
| `real-014-026201-1-0010-410-1` | partial | unknown | 2.959 | false | true |  |
| `real-015-026201-1-0015-530` | partial | unknown | 3.537 | true | false |  |
| `real-016-026201-1-0009-579-9` | partial | unknown | 2.871 | false | false |  |
| `real-017-281603-4-0001-496-5` | partial | unknown | 2.549 | true | true |  |
| `real-018-281603-4-0001-358` | partial | unknown | 1.894 | true | true |  |
| `real-019-281603-4-0001-740` | partial | unknown | 2.128 | true | true |  |
| `real-020-281603-4-0002-130` | partial | unknown | 2.029 | true | true |  |
| `real-021-022104-2-0002-352` | partial | unknown | 2.051 | true | false |  |
| `real-022-022104-2-0002-288-20` | partial | unknown | 12.094 | true | false |  |
| `real-023-022104-2-0002-776` | partial | unknown | 3.930 | true | false |  |
| `real-024-022104-2-0002-230-2` | partial | unknown | 2.739 | true | false |  |
| `real-025-281603-4-0001-431-66` | partial | unknown | 2.724 | true | true |  |
| `real-026-281604-5-0011-107` | partial | unknown | 2.847 | true | false |  |
| `real-027-246101-1-0001-1043` | partial | unknown | 2.174 | true | true |  |
| `real-028-246101-1-0004-737-26` | partial | unknown | 2.322 | true | false |  |
| `real-029-246101-1-0004-741-132` | partial | unknown | 2.009 | true | false |  |
| `real-030-026201-1-0009-578-2` | partial | unknown | 2.649 | true | false |  |
| `real-031-141801-4-0701-23-7` | partial | unknown | 2.382 | true | true |  |
| `real-032-141801-4-0701-23-8` | partial | unknown | 4.032 | true | true |  |
| `real-033-141801-5-0042-127-3` | partial | unknown | 3.792 | true | true |  |
| `real-034-141801-5-0035-292-6` | partial | unknown | 3.826 | true | false |  |
| `real-035-306401-1-0056-AR-08-67-1` | partial | unknown | 2.886 | true | false |  |
| `real-036-306401-1-0023-AR-01-56-36` | partial | unknown | 3.335 | true | true |  |
| `real-037-306401-1-0061-AR-26-2-1` | partial | unknown | 2.811 | true | false |  |
| `real-038-206101-1-0003-172-33` | partial | unknown | 2.353 | true | false |  |
| `real-039-206101-1-0002-1714-17` | partial | unknown | 2.099 | true | false |  |
| `real-040-206101-1-0001-227-1` | partial | unknown | 1.920 | true | false |  |
| `real-041-326201-1-4001-1-60` | partial | unknown | 13.621 | true | false |  |
| `real-042-326201-1-3005-24-1` | partial | unknown | 2.882 | true | true |  |
| `real-043-326201-1-4304-7` | partial | unknown | 2.119 | true | false |  |
| `real-044-161101-2-0084-1223` | partial | unknown | 2.526 | true | false |  |
| `real-045-161101-2-0073-457` | partial | unknown | 9.652 | true | false |  |
| `real-046-161101-2-0043-417-9` | partial | unknown | 5.389 | true | false |  |
| `real-047-221101-1-0002-1-6` | partial | unknown | 8.554 | true | true |  |
| `real-048-221101-1-0001-647-4` | partial | unknown | 7.547 | true | true |  |
| `real-049-221101-1-0001-2-1` | partial | unknown | 8.860 | true | false |  |
| `real-050-143202-2-0025-1218` | partial | unknown | 4.916 | true | false |  |
| `real-051-143202-2-0022-726` | partial | unknown | 1.737 | true | false |  |
| `real-052-143202-2-0022-712` | partial | unknown | 1.930 | true | false |  |
| `real-053-026401-1-0026-1544` | partial | unknown | 2.351 | true | false |  |
| `real-054-026401-1-0046-1124` | partial | unknown | 1.908 | true | true |  |
| `real-055-026401-1-0051-46` | partial | unknown | 2.000 | true | false |  |
| `real-056-200502-2-0006-863` | partial | unknown | 1.690 | true | false |  |
| `real-057-200502-2-0002-599` | partial | unknown | 1.721 | true | false |  |
| `real-058-200502-2-0002-519` | partial | unknown | 1.497 | true | false |  |
| `real-059-061404-4-0005-170-1` | partial | unknown | 1.405 | true | true |  |
| `real-060-061404-5-0002-102-1` | partial | unknown | 1.790 | true | true |  |
| `real-061-061404-5-0002-927-1` | partial | unknown | 2.174 | true | true |  |
| `real-062-180105-2-0016-102` | partial | unknown | 1.495 | true | false |  |
| `real-063-180105-2-0024-227` | partial | unknown | 1.769 | true | false |  |
| `real-064-180105-2-0013-135` | partial | unknown | 1.542 | true | false |  |

## Próg regresji

- FAIL: zone_class_accuracy=0.878788 < 0.95

`ambiguous` usuwa wyłącznie wskazaną metrykę z jej accuracy/MAE. 
Przypadek nadal występuje w tabeli i mianowniku kompletności.

## Osobno: korpus 1.0 i rozszerzenie

Rozszerzenie: wartości oczekiwane wyznaczył model (nie na ślepo, bez przeglądu człowieka). Nie są podstawą twierdzeń o ogólności.

| metryka | base_1.0 | extension_model_annotated_pending_review |
|---|---:|---:|
| parcel_identification_accuracy | 1.000000 | 1.000000 |
| zone_class_accuracy | 0.900000 | 0.869565 |
| zone_share_mae | 0.004651 | 0.001655 |
| field_completeness | 0.685185 | 0.544118 |
| unknown_case_share | 0.933333 | 1.000000 |
| manual_review_case_share | 0.366667 | 0.323529 |
| failed_cases | 0 | 0 |
| flood_intersection (tp/fp/fn/tn) | 7/0/0/18 | 8/0/0/17 |
| nature_intersection (tp/fp/fn/tn) | 0/0/0/8 | 3/0/0/1 |
| ouz_presence (tp/fp/fn/tn) | 4/0/0/2 | 6/0/1/15 |
