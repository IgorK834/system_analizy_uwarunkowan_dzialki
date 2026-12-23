# Offline vs live — korpus referencyjny

Adres API: `http://dzialki-t402-proxy:9000`, commit `4b5f82ee9e77e83b31fc70c1a2d2bf2e72fba86e`, korpus `sha256:5b44b64696d6e329…`. Tryb offline czyta zamrożone obserwacje źródeł; tryb live czyta odpowiedź działającego `POST /analyze`. `null` oznacza brak wartości (np. brak mianownika), nie zero.

## Metryki

| Metryka | Jednostka | Offline | Live | Różnica (live − offline) |
|---|---|---:|---:|---:|
| `case_count` | case | 64 | 64 | 0.000000 |
| `failed_cases` | case | 0 | 1 | 1.000000 |
| `parcel_identification_accuracy` | ratio | 1.000000 | 0.984375 | -0.015625 |
| `zone_class_accuracy` | ratio | 1.000000 | 0.875000 | -0.125000 |
| `zone_share_mae` | percentage_point | 0.000000 | 0.002288 | 0.002288 |
| `zone_share_max_absolute_error` | percentage_point | 0.000000 | 0.036635 | 0.036635 |
| `risk_area_mae` | square_metre | 0.000000 | 0.000000 | 0.000000 |
| `risk_area_max_absolute_error` | square_metre | 0.000000 | 0.000000 | 0.000000 |
| `risk_share_mae` | percentage_point | 0.000000 | 0.000022 | 0.000022 |
| `unknown_case_share` | ratio | 0.921875 | 0.984375 | 0.062500 |
| `partial_case_share` | ratio | 1.000000 | 0.984375 | -0.015625 |
| `manual_review_case_share` | ratio | 0.390625 | 0.343750 | -0.046875 |
| `field_completeness` | ratio | 0.654514 | 0.597222 | -0.057292 |
| `duration_p50` | millisecond | 0.121688 | 2.284709 | 2.163021 |
| `duration_p95` | millisecond | 0.297636 | 5.386156 | 5.088521 |
| `cache_hits` | case | 61 | 0 | -61.000000 |
| `cache_misses` | case | 3 | 1 | -2.000000 |
| `binary_conditions.aggregate.precision` | ratio | 1.000000 | 1.000000 | 0.000000 |
| `binary_conditions.aggregate.recall` | ratio | 1.000000 | 0.967742 | -0.032258 |
| `binary_conditions.aggregate.f1` | ratio | 1.000000 | 0.983607 | -0.016393 |

## Statusy sekcji per działka (różnice: 58 z 64)

| case_id | status offline | status live | sekcje o innym statusie (offline → live) | błąd live |
|---|---|---|---|---|
| `real-001-146510-8-0502-1-3` | partial | partial | pog: unknown → manual_review |  |
| `real-002-146510-8-0310-82-2` | partial | partial | nature: available → unknown, pog: unknown → manual_review |  |
| `real-003-146510-8-0504-1` | partial | partial | pog: unknown → manual_review |  |
| `real-004-146510-8-0309-1-4` | partial | partial | nature: available → unknown, pog: unknown → manual_review |  |
| `real-005-126105-9-0001-580-4` | partial | partial | flood: available → unknown, nature: available → unknown |  |
| `real-006-126105-9-0001-49-2` | partial | partial | flood: available → unknown, nature: available → unknown |  |
| `real-007-126105-9-0001-540-15` | partial | partial | flood: available → unknown, nature: available → unknown |  |
| `real-008-126105-9-0119-181-10` | partial | partial | flood: available → unknown, nature: unknown → available |  |
| `real-010-246101-1-0055-68-13` | partial | partial | nature: available → unknown |  |
| `real-011-246101-1-0081-7` | partial | partial | nature: available → unknown |  |
| `real-012-246101-1-0056-110-1` | partial | partial | nature: available → unknown |  |
| `real-013-026201-1-0009-1319-4` | partial | partial | mpzp: manual_review → available, nature: available → unknown, ouz: unknown → available, pog: unknown → available |  |
| `real-014-026201-1-0010-410-1` | partial | partial | ouz: unknown → available, pog: unknown → available |  |
| `real-015-026201-1-0015-530` | partial | partial | mpzp: manual_review → available, nature: available → unknown, ouz: unknown → available, pog: unknown → available |  |
| `real-016-026201-1-0009-579-9` | partial | partial | mpzp: manual_review → available, nature: available → unknown, ouz: unknown → available, pog: unknown → available |  |
| `real-017-281603-4-0001-496-5` | partial | partial | nature: available → unknown |  |
| `real-018-281603-4-0001-358` | partial | partial | nature: available → unknown |  |
| `real-019-281603-4-0001-740` | partial | partial | nature: available → unknown |  |
| `real-020-281603-4-0002-130` | partial | partial | nature: available → unknown |  |
| `real-021-022104-2-0002-352` | partial | partial | mpzp: manual_review → available, nature: available → unknown |  |
| `real-022-022104-2-0002-288-20` | partial | partial | mpzp: manual_review → available, nature: available → unknown |  |
| `real-023-022104-2-0002-776` | partial | partial | mpzp: manual_review → available, nature: available → unknown |  |
| `real-024-022104-2-0002-230-2` | partial | partial | mpzp: manual_review → available, nature: available → unknown |  |
| `real-025-281603-4-0001-431-66` | partial | partial | nature: available → unknown, terrain: unknown → available |  |
| `real-026-281604-5-0011-107` | partial | partial | nature: available → unknown |  |
| `real-028-246101-1-0004-737-26` | partial | partial | nature: available → unknown |  |
| `real-029-246101-1-0004-741-132` | partial | partial | nature: available → unknown |  |
| `real-030-026201-1-0009-578-2` | partial | partial | flood: available → unknown, mpzp: manual_review → available, nature: available → unknown, ouz: unknown → available, pog: unknown → available |  |
| `real-031-141801-4-0701-23-7` | partial | partial | nature: available → unknown |  |
| `real-032-141801-4-0701-23-8` | partial | partial | nature: available → unknown |  |
| `real-033-141801-5-0042-127-3` | partial | partial | nature: available → unknown |  |
| `real-034-141801-5-0035-292-6` | partial | partial | nature: available → unknown |  |
| `real-035-306401-1-0056-AR-08-67-1` | partial | partial | mpzp: manual_review → unknown, nature: available → unknown |  |
| `real-036-306401-1-0023-AR-01-56-36` | partial | partial | mpzp: manual_review → unknown, ouz: available → manual_review |  |
| `real-037-306401-1-0061-AR-26-2-1` | partial | failed | flood: available → None, geometry: available → None, mpzp: manual_review → None, nature: available → None, ouz: available → None, pog: available → None, terrain: available → None | EvaluationError: 306401_1.0061.AR_26.2/1: HTTP 500 INTERNAL_ERROR (request_id=live-smoke-20261223200044-037) |
| `real-038-206101-1-0003-172-33` | partial | partial | nature: available → unknown |  |
| `real-039-206101-1-0002-1714-17` | partial | partial | nature: available → unknown, terrain: unknown → available |  |
| `real-041-326201-1-4001-1-60` | partial | partial | flood: available → unknown, nature: available → unknown, ouz: manual_review → available |  |
| `real-042-326201-1-3005-24-1` | partial | partial | flood: available → unknown, nature: available → unknown, pog: available → manual_review |  |
| `real-043-326201-1-4304-7` | partial | partial | flood: available → unknown |  |
| `real-044-161101-2-0084-1223` | partial | partial | terrain: unknown → available |  |
| `real-046-161101-2-0043-417-9` | partial | partial | flood: available → unknown, nature: available → unknown |  |
| `real-047-221101-1-0002-1-6` | partial | partial | nature: available → unknown, pog: available → manual_review |  |
| `real-048-221101-1-0001-647-4` | partial | partial | nature: available → unknown, ouz: available → manual_review |  |
| `real-049-221101-1-0001-2-1` | partial | partial | nature: available → unknown, terrain: unknown → available |  |
| `real-050-143202-2-0025-1218` | partial | partial | nature: available → unknown |  |
| `real-052-143202-2-0022-712` | partial | partial | nature: available → unknown, terrain: unknown → available |  |
| `real-053-026401-1-0026-1544` | partial | partial | flood: available → unknown |  |
| `real-054-026401-1-0046-1124` | partial | partial | flood: available → unknown, nature: available → unknown, ouz: unknown → available, pog: unknown → manual_review |  |
| `real-055-026401-1-0051-46` | partial | partial | flood: available → unknown |  |
| `real-056-200502-2-0006-863` | partial | partial | nature: available → unknown |  |
| `real-057-200502-2-0002-599` | partial | partial | nature: available → unknown |  |
| `real-058-200502-2-0002-519` | partial | partial | nature: available → unknown |  |
| `real-059-061404-4-0005-170-1` | partial | partial | flood: available → unknown, nature: available → unknown |  |
| `real-060-061404-5-0002-102-1` | partial | partial | flood: available → unknown, nature: available → unknown |  |
| `real-061-061404-5-0002-927-1` | partial | partial | flood: available → unknown |  |
| `real-062-180105-2-0016-102` | partial | partial | nature: available → unknown |  |
| `real-064-180105-2-0013-135` | partial | partial | nature: available → unknown |  |
