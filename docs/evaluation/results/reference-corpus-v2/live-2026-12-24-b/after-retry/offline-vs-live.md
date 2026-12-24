# Offline vs live — korpus referencyjny

Adres API: `http://dzialki-t410-proxy:9000`, commit `5971100239dc0d7572f18a2f8e651d6f36183990`, korpus `sha256:5b44b64696d6e329…`. Tryb offline czyta zamrożone obserwacje źródeł; tryb live czyta odpowiedź działającego `POST /analyze`. `null` oznacza brak wartości (np. brak mianownika), nie zero.

## Metryki

| Metryka | Jednostka | Offline | Live | Różnica (live − offline) |
|---|---|---:|---:|---:|
| `case_count` | case | 64 | 64 | 0.000000 |
| `failed_cases` | case | 0 | 0 | 0.000000 |
| `parcel_identification_accuracy` | ratio | 1.000000 | 1.000000 | 0.000000 |
| `zone_class_accuracy` | ratio | 1.000000 | 0.878788 | -0.121212 |
| `zone_share_mae` | percentage_point | 0.000000 | 0.002282 | 0.002282 |
| `zone_share_max_absolute_error` | percentage_point | 0.000000 | 0.036635 | 0.036635 |
| `risk_area_mae` | square_metre | 0.000000 | 0.000000 | 0.000000 |
| `risk_area_max_absolute_error` | square_metre | 0.000000 | 0.000000 | 0.000000 |
| `risk_share_mae` | percentage_point | 0.000000 | 0.000019 | 0.000019 |
| `unknown_case_share` | ratio | 0.921875 | 0.875000 | -0.046875 |
| `partial_case_share` | ratio | 1.000000 | 0.875000 | -0.125000 |
| `manual_review_case_share` | ratio | 0.390625 | 0.265625 | -0.125000 |
| `field_completeness` | ratio | 0.654514 | 0.748264 | 0.093750 |
| `duration_p50` | millisecond | 0.116583 | 2.238375 | 2.121792 |
| `duration_p95` | millisecond | 0.290888 | 3.694639 | 3.403752 |
| `cache_hits` | case | 61 | 0 | -61.000000 |
| `cache_misses` | case | 3 | 0 | -3.000000 |
| `binary_conditions.aggregate.precision` | ratio | 1.000000 | 1.000000 | 0.000000 |
| `binary_conditions.aggregate.recall` | ratio | 1.000000 | 0.983607 | -0.016393 |
| `binary_conditions.aggregate.f1` | ratio | 1.000000 | 0.991736 | -0.008264 |

## Statusy sekcji per działka (różnice: 44 z 64)

| case_id | status offline | status live | sekcje o innym statusie (offline → live) | błąd live |
|---|---|---|---|---|
| `real-001-146510-8-0502-1-3` | partial | partial | pog: unknown → manual_review |  |
| `real-002-146510-8-0310-82-2` | partial | partial | pog: unknown → manual_review |  |
| `real-003-146510-8-0504-1` | partial | partial | nature: unknown → available, pog: unknown → manual_review |  |
| `real-004-146510-8-0309-1-4` | partial | partial | pog: unknown → manual_review |  |
| `real-008-126105-9-0119-181-10` | partial | partial | nature: unknown → available |  |
| `real-013-026201-1-0009-1319-4` | partial | complete | mpzp: manual_review → available, ouz: unknown → available, pog: unknown → available |  |
| `real-014-026201-1-0010-410-1` | partial | partial | ouz: unknown → available, pog: unknown → available |  |
| `real-015-026201-1-0015-530` | partial | complete | mpzp: manual_review → available, ouz: unknown → available, pog: unknown → available |  |
| `real-016-026201-1-0009-579-9` | partial | complete | mpzp: manual_review → available, ouz: unknown → available, pog: unknown → available |  |
| `real-017-281603-4-0001-496-5` | partial | partial | mpzp: manual_review → unknown |  |
| `real-018-281603-4-0001-358` | partial | partial | mpzp: manual_review → unknown |  |
| `real-019-281603-4-0001-740` | partial | partial | mpzp: manual_review → unknown |  |
| `real-020-281603-4-0002-130` | partial | partial | mpzp: manual_review → unknown |  |
| `real-021-022104-2-0002-352` | partial | partial | mpzp: manual_review → unknown |  |
| `real-022-022104-2-0002-288-20` | partial | partial | mpzp: manual_review → unknown |  |
| `real-023-022104-2-0002-776` | partial | partial | mpzp: manual_review → unknown |  |
| `real-024-022104-2-0002-230-2` | partial | partial | mpzp: manual_review → unknown |  |
| `real-025-281603-4-0001-431-66` | partial | partial | mpzp: manual_review → unknown, terrain: unknown → available |  |
| `real-026-281604-5-0011-107` | partial | partial | terrain: unknown → available |  |
| `real-030-026201-1-0009-578-2` | partial | complete | mpzp: manual_review → available, ouz: unknown → available, pog: unknown → available |  |
| `real-034-141801-5-0035-292-6` | partial | partial | terrain: unknown → available |  |
| `real-035-306401-1-0056-AR-08-67-1` | partial | partial | mpzp: manual_review → unknown |  |
| `real-036-306401-1-0023-AR-01-56-36` | partial | partial | mpzp: manual_review → unknown, ouz: available → manual_review, terrain: unknown → available |  |
| `real-037-306401-1-0061-AR-26-2-1` | partial | partial | mpzp: manual_review → unknown |  |
| `real-039-206101-1-0002-1714-17` | partial | partial | terrain: unknown → available |  |
| `real-041-326201-1-4001-1-60` | partial | partial | ouz: manual_review → available |  |
| `real-042-326201-1-3005-24-1` | partial | partial | pog: available → manual_review, terrain: unknown → available |  |
| `real-044-161101-2-0084-1223` | partial | partial | terrain: unknown → available |  |
| `real-045-161101-2-0073-457` | partial | partial | terrain: unknown → available |  |
| `real-047-221101-1-0002-1-6` | partial | partial | pog: available → manual_review |  |
| `real-048-221101-1-0001-647-4` | partial | partial | ouz: available → manual_review, terrain: unknown → available |  |
| `real-049-221101-1-0001-2-1` | partial | partial | terrain: unknown → available |  |
| `real-050-143202-2-0025-1218` | partial | complete | — |  |
| `real-051-143202-2-0022-726` | partial | complete | terrain: unknown → available |  |
| `real-052-143202-2-0022-712` | partial | complete | terrain: unknown → available |  |
| `real-053-026401-1-0026-1544` | partial | complete | — |  |
| `real-054-026401-1-0046-1124` | partial | partial | ouz: unknown → available, pog: unknown → manual_review, terrain: unknown → available |  |
| `real-056-200502-2-0006-863` | partial | partial | terrain: unknown → available |  |
| `real-057-200502-2-0002-599` | partial | partial | terrain: unknown → available |  |
| `real-058-200502-2-0002-519` | partial | partial | terrain: unknown → available |  |
| `real-061-061404-5-0002-927-1` | partial | partial | terrain: unknown → available |  |
| `real-062-180105-2-0016-102` | partial | partial | terrain: unknown → available |  |
| `real-063-180105-2-0024-227` | partial | partial | terrain: unknown → available |  |
| `real-064-180105-2-0013-135` | partial | partial | terrain: unknown → available |  |
