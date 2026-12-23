# Wynik ewaluacji korpusu referencyjnego

## Metadane eksperymentu

| Pole | Wartość |
|---|---|
| `schema_version` | `1.0.0` |
| `commit_sha` | `unknown` |
| `corpus_sha256` | `5b44b64696d6e329f3a7d2dcfff79c2878a475b969c6e2d607d571e70964fc0c` |
| `seed` | `20260923` |
| `mode` | `live` |
| `base_url` | `http://backend:8000` |
| `source_release_ids` | `{"gdos": "gdos@2026-09-23", "gdos_v2": "gdos_v2@2026-12-22", "isok": "isok@2026-09-23", "isok_v2": "isok_v2@2026-12-22", "kimpzp": "kimpzp@2026-09-23", "kimpzp_v2": "kimpzp_v2@2026-12-22", "krakow_mpzp": "krakow_mpzp@2026-09-23", "nmt": "nmt@2026-09-23", "nmt_v2": "nmt_v2@2026-12-22", "ru_pog": "ru_pog@2026-09-23", "ru_pog_v2": "ru_pog_v2@2026-12-22", "uldk": "uldk@2026-09-23", "uldk_v2": "uldk_v2@2026-12-22"}` |
| `timestamps` | `{"finished_at": "2026-12-22T21:45:04.161164Z", "started_at": "2026-12-22T21:44:24.053770Z"}` |

## Metryki

| Metryka | Wartość | Jednostka | Mianownik |
|---|---:|---|---:|
| `case_count` | 64 | case |  |
| `failed_cases` | 0 | case |  |
| `parcel_identification_accuracy` | 1.000000 | ratio | 64 |
| `zone_class_accuracy` | 0.848485 | ratio | 33 |
| `zone_share_mae` | 0.002337 | percentage_point | 42 |
| `zone_share_max_absolute_error` | 0.036635 | percentage_point | 42 |
| `risk_area_mae` | 0.000000 | square_metre | 36 |
| `risk_area_max_absolute_error` | 0.000000 | square_metre | 36 |
| `risk_share_mae` | 0.000022 | percentage_point | 36 |
| `unknown_case_share` | 0.953125 | ratio | 64 |
| `partial_case_share` | 1.000000 | ratio | 64 |
| `manual_review_case_share` | 0.359375 | ratio | 64 |
| `field_completeness` | 0.632812 | ratio | 1152 |
| `duration_p50` | 202.816854 | millisecond |  |
| `duration_p95` | 979.784209 | millisecond |  |
| `cache_hits` | 0 | case |  |
| `cache_misses` | 0 | case |  |

### Warunki binarne

| Warunek | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `flood_intersection` | 15 | 0 | 0 | 35 | 1.000000 | 1.000000 | 1.000000 |
| `nature_intersection` | 9 | 0 | 0 | 13 | 1.000000 | 1.000000 | 1.000000 |
| `ouz_presence` | 10 | 0 | 1 | 16 | 1.000000 | 0.909091 | 0.952381 |
| `aggregate` | 34 | 0 | 1 | 64 | 1.000000 | 0.971429 | 0.985507 |

## Przypadki

| case_id | status | cache | czas [ms] | unknown | manual review | błąd |
|---|---|---|---:|---|---|---|
| `real-001-146510-8-0502-1-3` | partial | unknown | 3852.022 | true | true |  |
| `real-002-146510-8-0310-82-2` | partial | unknown | 784.695 | true | true |  |
| `real-003-146510-8-0504-1` | partial | unknown | 734.806 | true | true |  |
| `real-004-146510-8-0309-1-4` | partial | unknown | 744.409 | true | true |  |
| `real-005-126105-9-0001-580-4` | partial | unknown | 700.645 | true | false |  |
| `real-006-126105-9-0001-49-2` | partial | unknown | 523.059 | true | false |  |
| `real-007-126105-9-0001-540-15` | partial | unknown | 330.810 | true | false |  |
| `real-008-126105-9-0119-181-10` | partial | unknown | 319.330 | true | false |  |
| `real-009-246101-1-0056-155-3` | partial | unknown | 605.956 | true | false |  |
| `real-010-246101-1-0055-68-13` | partial | unknown | 81.062 | true | false |  |
| `real-011-246101-1-0081-7` | partial | unknown | 233.211 | true | false |  |
| `real-012-246101-1-0056-110-1` | partial | unknown | 626.807 | true | false |  |
| `real-013-026201-1-0009-1319-4` | partial | unknown | 1627.023 | true | false |  |
| `real-014-026201-1-0010-410-1` | partial | unknown | 746.352 | false | true |  |
| `real-015-026201-1-0015-530` | partial | unknown | 597.210 | false | false |  |
| `real-016-026201-1-0009-579-9` | partial | unknown | 415.327 | true | false |  |
| `real-017-281603-4-0001-496-5` | partial | unknown | 1006.018 | true | true |  |
| `real-018-281603-4-0001-358` | partial | unknown | 831.128 | true | true |  |
| `real-019-281603-4-0001-740` | partial | unknown | 401.185 | true | true |  |
| `real-020-281603-4-0002-130` | partial | unknown | 272.634 | true | true |  |
| `real-021-022104-2-0002-352` | partial | unknown | 280.351 | true | false |  |
| `real-022-022104-2-0002-288-20` | partial | unknown | 364.673 | true | false |  |
| `real-023-022104-2-0002-776` | partial | unknown | 456.946 | true | false |  |
| `real-024-022104-2-0002-230-2` | partial | unknown | 228.226 | true | false |  |
| `real-025-281603-4-0001-431-66` | partial | unknown | 164.137 | true | true |  |
| `real-026-281604-5-0011-107` | partial | unknown | 97.443 | true | false |  |
| `real-027-246101-1-0001-1043` | partial | unknown | 253.802 | true | true |  |
| `real-028-246101-1-0004-737-26` | partial | unknown | 271.912 | true | false |  |
| `real-029-246101-1-0004-741-132` | partial | unknown | 247.754 | true | false |  |
| `real-030-026201-1-0009-578-2` | partial | unknown | 199.064 | true | false |  |
| `real-031-141801-4-0701-23-7` | partial | unknown | 74.291 | true | true |  |
| `real-032-141801-4-0701-23-8` | partial | unknown | 143.448 | false | true |  |
| `real-033-141801-5-0042-127-3` | partial | unknown | 153.048 | true | true |  |
| `real-034-141801-5-0035-292-6` | partial | unknown | 179.998 | true | false |  |
| `real-035-306401-1-0056-AR-08-67-1` | partial | unknown | 363.425 | true | false |  |
| `real-036-306401-1-0023-AR-01-56-36` | partial | unknown | 333.464 | true | true |  |
| `real-037-306401-1-0061-AR-26-2-1` | partial | unknown | 197.957 | true | false |  |
| `real-038-206101-1-0003-172-33` | partial | unknown | 144.230 | true | false |  |
| `real-039-206101-1-0002-1714-17` | partial | unknown | 61.430 | true | false |  |
| `real-040-206101-1-0001-227-1` | partial | unknown | 198.700 | true | false |  |
| `real-041-326201-1-4001-1-60` | partial | unknown | 1836.746 | true | false |  |
| `real-042-326201-1-3005-24-1` | partial | unknown | 151.168 | true | true |  |
| `real-043-326201-1-4304-7` | partial | unknown | 44.433 | true | false |  |
| `real-044-161101-2-0084-1223` | partial | unknown | 53.394 | true | false |  |
| `real-045-161101-2-0073-457` | partial | unknown | 48.192 | true | false |  |
| `real-046-161101-2-0043-417-9` | partial | unknown | 64.676 | true | false |  |
| `real-047-221101-1-0002-1-6` | partial | unknown | 215.939 | true | true |  |
| `real-048-221101-1-0001-647-4` | partial | unknown | 125.473 | true | true |  |
| `real-049-221101-1-0001-2-1` | partial | unknown | 113.313 | true | false |  |
| `real-050-143202-2-0025-1218` | partial | unknown | 218.725 | true | false |  |
| `real-051-143202-2-0022-726` | partial | unknown | 91.544 | true | true |  |
| `real-052-143202-2-0022-712` | partial | unknown | 159.027 | true | false |  |
| `real-053-026401-1-0026-1544` | partial | unknown | 135.309 | true | false |  |
| `real-054-026401-1-0046-1124` | partial | unknown | 153.561 | true | true |  |
| `real-055-026401-1-0051-46` | partial | unknown | 206.569 | true | false |  |
| `real-056-200502-2-0006-863` | partial | unknown | 77.781 | true | false |  |
| `real-057-200502-2-0002-599` | partial | unknown | 110.674 | true | false |  |
| `real-058-200502-2-0002-519` | partial | unknown | 72.741 | true | false |  |
| `real-059-061404-4-0005-170-1` | partial | unknown | 49.886 | true | true |  |
| `real-060-061404-5-0002-102-1` | partial | unknown | 92.662 | true | true |  |
| `real-061-061404-5-0002-927-1` | partial | unknown | 70.644 | true | true |  |
| `real-062-180105-2-0016-102` | partial | unknown | 94.447 | true | false |  |
| `real-063-180105-2-0024-227` | partial | unknown | 95.731 | true | false |  |
| `real-064-180105-2-0013-135` | partial | unknown | 182.837 | true | false |  |

## Próg regresji

- FAIL: zone_class_accuracy=0.848485 < 0.95

`ambiguous` usuwa wyłącznie wskazaną metrykę z jej accuracy/MAE. 
Przypadek nadal występuje w tabeli i mianowniku kompletności.

## Osobno: korpus 1.0 i rozszerzenie

Rozszerzenie: wartości oczekiwane wyznaczył model (nie na ślepo, bez przeglądu człowieka). Nie są podstawą twierdzeń o ogólności.

| metryka | base_1.0 | extension_model_annotated_pending_review |
|---|---:|---:|
| parcel_identification_accuracy | 1.000000 | 1.000000 |
| zone_class_accuracy | 0.900000 | 0.826087 |
| zone_share_mae | 0.004651 | 0.001705 |
| field_completeness | 0.701852 | 0.571895 |
| unknown_case_share | 0.933333 | 0.970588 |
| manual_review_case_share | 0.366667 | 0.352941 |
| failed_cases | 0 | 0 |
| flood_intersection (tp/fp/fn/tn) | 7/0/0/18 | 8/0/0/17 |
| nature_intersection (tp/fp/fn/tn) | 1/0/0/11 | 8/0/0/2 |
| ouz_presence (tp/fp/fn/tn) | 4/0/0/2 | 6/0/1/14 |
