# Wynik ewaluacji korpusu referencyjnego

## Metadane eksperymentu

| Pole | Wartość |
|---|---|
| `schema_version` | `1.0.0` |
| `commit_sha` | `0ae759358117193314d5cb614cc8006392a100ce` |
| `corpus_sha256` | `5b44b64696d6e329f3a7d2dcfff79c2878a475b969c6e2d607d571e70964fc0c` |
| `seed` | `20260923` |
| `mode` | `live` |
| `base_url` | `http://dzialki-t407-proxy:9000` |
| `source_release_ids` | `{"gdos": "gdos@2026-09-23", "gdos_v2": "gdos_v2@2026-12-22", "isok": "isok@2026-09-23", "isok_v2": "isok_v2@2026-12-22", "kimpzp": "kimpzp@2026-09-23", "kimpzp_v2": "kimpzp_v2@2026-12-22", "krakow_mpzp": "krakow_mpzp@2026-09-23", "nmt": "nmt@2026-09-23", "nmt_v2": "nmt_v2@2026-12-22", "ru_pog": "ru_pog@2026-09-23", "ru_pog_v2": "ru_pog_v2@2026-12-22", "uldk": "uldk@2026-09-23", "uldk_v2": "uldk_v2@2026-12-22"}` |
| `timestamps` | `{"finished_at": "2026-12-24T02:52:51.815774Z", "started_at": "2026-12-24T02:52:51.324443Z"}` |

## Metryki

| Metryka | Wartość | Jednostka | Mianownik |
|---|---:|---|---:|
| `case_count` | 64 | case |  |
| `failed_cases` | 1 | case |  |
| `parcel_identification_accuracy` | 0.984375 | ratio | 64 |
| `zone_class_accuracy` | 0.875000 | ratio | 32 |
| `zone_share_mae` | 0.002337 | percentage_point | 42 |
| `zone_share_max_absolute_error` | 0.036635 | percentage_point | 42 |
| `risk_area_mae` | 0.401015 | square_metre | 66 |
| `risk_area_max_absolute_error` | 26.466000 | square_metre | 66 |
| `risk_share_mae` | 0.000144 | percentage_point | 66 |
| `unknown_case_share` | 0.875000 | ratio | 64 |
| `partial_case_share` | 0.984375 | ratio | 64 |
| `manual_review_case_share` | 0.328125 | ratio | 64 |
| `field_completeness` | 0.717014 | ratio | 1152 |
| `duration_p50` | 2.042604 | millisecond |  |
| `duration_p95` | 3.773714 | millisecond |  |
| `cache_hits` | 0 | case |  |
| `cache_misses` | 1 | case |  |

### Warunki binarne

| Warunek | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `flood_intersection` | 22 | 0 | 0 | 40 | 1.000000 | 1.000000 | 1.000000 |
| `nature_intersection` | 27 | 0 | 0 | 34 | 1.000000 | 1.000000 | 1.000000 |
| `ouz_presence` | 10 | 0 | 1 | 16 | 1.000000 | 0.909091 | 0.952381 |
| `aggregate` | 59 | 0 | 1 | 90 | 1.000000 | 0.983333 | 0.991597 |

## Przypadki

| case_id | status | cache | czas [ms] | unknown | manual review | błąd |
|---|---|---|---:|---|---|---|
| `real-001-146510-8-0502-1-3` | partial | unknown | 8.225 | true | true |  |
| `real-002-146510-8-0310-82-2` | partial | unknown | 2.396 | true | true |  |
| `real-003-146510-8-0504-1` | partial | unknown | 2.288 | true | true |  |
| `real-004-146510-8-0309-1-4` | partial | unknown | 1.931 | true | true |  |
| `real-005-126105-9-0001-580-4` | partial | unknown | 3.470 | true | false |  |
| `real-006-126105-9-0001-49-2` | partial | unknown | 2.228 | true | false |  |
| `real-007-126105-9-0001-540-15` | partial | unknown | 2.425 | true | false |  |
| `real-008-126105-9-0119-181-10` | partial | unknown | 2.067 | true | false |  |
| `real-009-246101-1-0056-155-3` | partial | unknown | 2.492 | true | false |  |
| `real-010-246101-1-0055-68-13` | partial | unknown | 2.478 | true | false |  |
| `real-011-246101-1-0081-7` | partial | unknown | 2.533 | true | false |  |
| `real-012-246101-1-0056-110-1` | partial | unknown | 2.264 | true | false |  |
| `real-013-026201-1-0009-1319-4` | partial | unknown | 3.827 | false | false |  |
| `real-014-026201-1-0010-410-1` | partial | unknown | 2.110 | false | false |  |
| `real-015-026201-1-0015-530` | partial | unknown | 3.000 | false | false |  |
| `real-016-026201-1-0009-579-9` | partial | unknown | 2.272 | false | false |  |
| `real-017-281603-4-0001-496-5` | partial | unknown | 2.768 | true | true |  |
| `real-018-281603-4-0001-358` | partial | unknown | 1.975 | true | true |  |
| `real-019-281603-4-0001-740` | partial | unknown | 2.066 | true | true |  |
| `real-020-281603-4-0002-130` | partial | unknown | 1.749 | true | true |  |
| `real-021-022104-2-0002-352` | partial | unknown | 2.659 | true | false |  |
| `real-022-022104-2-0002-288-20` | partial | unknown | 2.234 | true | false |  |
| `real-023-022104-2-0002-776` | partial | unknown | 1.920 | true | false |  |
| `real-024-022104-2-0002-230-2` | partial | unknown | 2.070 | true | false |  |
| `real-025-281603-4-0001-431-66` | partial | unknown | 2.571 | true | true |  |
| `real-026-281604-5-0011-107` | partial | unknown | 1.914 | true | false |  |
| `real-027-246101-1-0001-1043` | partial | unknown | 1.726 | true | true |  |
| `real-028-246101-1-0004-737-26` | partial | unknown | 1.669 | true | false |  |
| `real-029-246101-1-0004-741-132` | partial | unknown | 1.606 | true | false |  |
| `real-030-026201-1-0009-578-2` | partial | unknown | 2.061 | false | false |  |
| `real-031-141801-4-0701-23-7` | partial | unknown | 2.148 | false | true |  |
| `real-032-141801-4-0701-23-8` | partial | unknown | 1.894 | false | true |  |
| `real-033-141801-5-0042-127-3` | partial | unknown | 1.581 | false | true |  |
| `real-034-141801-5-0035-292-6` | partial | unknown | 1.874 | true | false |  |
| `real-035-306401-1-0056-AR-08-67-1` | partial | unknown | 1.562 | true | false |  |
| `real-036-306401-1-0023-AR-01-56-36` | partial | unknown | 2.064 | true | true |  |
| `real-037-306401-1-0061-AR-26-2-1` | partial | unknown | 2.264 | true | false |  |
| `real-038-206101-1-0003-172-33` | partial | unknown | 2.017 | true | false |  |
| `real-039-206101-1-0002-1714-17` | partial | unknown | 2.024 | true | false |  |
| `real-040-206101-1-0001-227-1` | partial | unknown | 1.676 | true | false |  |
| `real-041-326201-1-4001-1-60` | partial | unknown | 29.476 | true | false |  |
| `real-042-326201-1-3005-24-1` | partial | unknown | 5.900 | true | true |  |
| `real-043-326201-1-4304-7` | partial | unknown | 2.454 | true | false |  |
| `real-044-161101-2-0084-1223` | partial | unknown | 2.065 | true | false |  |
| `real-045-161101-2-0073-457` | partial | unknown | 2.364 | true | false |  |
| `real-046-161101-2-0043-417-9` | partial | unknown | 1.887 | true | false |  |
| `real-047-221101-1-0002-1-6` | partial | unknown | 2.481 | true | true |  |
| `real-048-221101-1-0001-647-4` | partial | unknown | 2.236 | true | true |  |
| `real-049-221101-1-0001-2-1` | partial | unknown | 1.871 | true | false |  |
| `real-050-143202-2-0025-1218` | partial | unknown | 1.404 | true | false |  |
| `real-051-143202-2-0022-726` | partial | unknown | 1.481 | true | false |  |
| `real-052-143202-2-0022-712` | partial | unknown | 1.367 | true | false |  |
| `real-053-026401-1-0026-1544` | partial | unknown | 1.378 | true | false |  |
| `real-054-026401-1-0046-1124` | partial | unknown | 1.759 | true | true |  |
| `real-055-026401-1-0051-46` | failed | miss | 0.000 | true | false | EvaluationError: 026401_1.0051.46: HTTP 503 UPSTREAM_UNAVAILABLE (request_id=live-smoke-20261224020131-055) |
| `real-056-200502-2-0006-863` | partial | unknown | 1.704 | true | false |  |
| `real-057-200502-2-0002-599` | partial | unknown | 1.400 | true | false |  |
| `real-058-200502-2-0002-519` | partial | unknown | 1.332 | true | false |  |
| `real-059-061404-4-0005-170-1` | partial | unknown | 1.349 | true | true |  |
| `real-060-061404-5-0002-102-1` | partial | unknown | 1.633 | true | true |  |
| `real-061-061404-5-0002-927-1` | partial | unknown | 1.460 | true | true |  |
| `real-062-180105-2-0016-102` | partial | unknown | 1.475 | true | false |  |
| `real-063-180105-2-0024-227` | partial | unknown | 1.527 | true | false |  |
| `real-064-180105-2-0013-135` | partial | unknown | 1.403 | true | false |  |

## Próg regresji

- FAIL: parcel_identification_accuracy=0.984375 < 1.0
- FAIL: zone_class_accuracy=0.875 < 0.95
- FAIL: failed_cases=1 > 0

`ambiguous` usuwa wyłącznie wskazaną metrykę z jej accuracy/MAE. 
Przypadek nadal występuje w tabeli i mianowniku kompletności.

## Osobno: korpus 1.0 i rozszerzenie

Rozszerzenie: wartości oczekiwane wyznaczył model (nie na ślepo, bez przeglądu człowieka). Nie są podstawą twierdzeń o ogólności.

| metryka | base_1.0 | extension_model_annotated_pending_review |
|---|---:|---:|
| parcel_identification_accuracy | 1.000000 | 0.970588 |
| zone_class_accuracy | 0.900000 | 0.863636 |
| zone_share_mae | 0.004651 | 0.001705 |
| field_completeness | 0.781481 | 0.660131 |
| unknown_case_share | 0.833333 | 0.911765 |
| manual_review_case_share | 0.333333 | 0.323529 |
| failed_cases | 0 | 1 |
| flood_intersection (tp/fp/fn/tn) | 8/0/0/21 | 14/0/0/19 |
| nature_intersection (tp/fp/fn/tn) | 2/0/0/26 | 25/0/0/8 |
| ouz_presence (tp/fp/fn/tn) | 4/0/0/2 | 6/0/1/14 |
