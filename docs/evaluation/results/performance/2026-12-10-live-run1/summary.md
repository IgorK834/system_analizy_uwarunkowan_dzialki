# Wyniki pomiaru wydajności — live, demo seed, macOS arm64 Docker

Tryb: **live**, ziarno: 353, data: 2026-12-10T17:15:26Z, obserwacji: 91 (udanych 77, błędów 14).

Czasy w ms z perspektywy klienta (do ostatniego bajtu odpowiedzi). `ok` = tylko obserwacje udane; `n_err` = błędy i przekroczenia czasu, liczone osobno (nie są usuwane). p95 przy n < 20 jest oszacowaniem ograniczonym przez max.

## Statystyki per scenariusz

| scenariusz | stan cache | zakres | grupa | n | n_ok | n_err | p50 | p95 | max | żądania upstream (min/p50/max) | w tym poza identyfikacją (max) | bajty p50 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| address | local_index | all | all | 10 | 10 | 0 | 18 | 117 | 121 | 0/0/0 | 0 | 3 526 |
| cold | force_refresh | all | all | 20 | 17 | 3 | 52 323 | 140 108 | 195 223 | 1/34/56 | 55 | 167 551 |
| cold | force_refresh | process | restarted_first_sample | 4 | 4 | 0 | 70 521 | 179 296 | 195 223 | 35/44/56 | 55 | 157 558 |
| cold | force_refresh | process | repeated_samples | 16 | 13 | 3 | 52 323 | 113 647 | 126 330 | 1/33/47 | 46 | 178 555 |
| cold | force_refresh | stratum | external | 10 | 7 | 3 | 98 610 | 174 555 | 195 223 | 1/46/56 | 55 | 167 532 |
| cold | force_refresh | stratum | local_pog | 10 | 10 | 0 | 51 759 | 59 765 | 61 289 | 29/32.5/36 | 35 | 401 935 |
| pdf | snapshot | all | all | 20 | 20 | 0 | 2 391 | 3 012 | 3 571 | 0/0/0 | 0 | 231 556 |
| pdf | snapshot | stratum | external | 10 | 10 | 0 | 2 554 | 3 306 | 3 571 | 0/0/0 | 0 | 227 956 |
| pdf | snapshot | stratum | local_pog | 10 | 10 | 0 | 2 311 | 2 748 | 2 802 | 0/0/0 | 0 | 233 074 |
| setup | populate | all | all | 8 | 6 | 2 | 516 | 186 137 | 230 343 | 1/1/56 | 55 | 110 561 |
| setup | populate | stratum | external | 4 | 3 | 1 | 683 | 48 236 | 53 519 | 1/1/56 | 55 | 183 050 |
| setup | populate | stratum | local_pog | 4 | 3 | 1 | 348 | 207 344 | 230 343 | 1/1/44 | 41 | 99 921 |
| setup | state | all | all | 1 | 1 | 0 | 232 | 232 | 232 | 0/0/0 | 0 | 2 362 |
| single_flight | singleflight_off | all | all | 6 | 6 | 0 | 161 416 | 198 047 | 204 460 | 33/36/40 | 39 | 251 790 |
| single_flight | singleflight_off | stratum | local_pog | 6 | 6 | 0 | 161 416 | 198 047 | 204 460 | 33/36/40 | 39 | 251 790 |
| single_flight | singleflight_on | all | all | 6 | 4 | 2 | 47 490 | 146 222 | 163 644 | 0/17/35 | 35 | 111 751 |
| single_flight | singleflight_on | stratum | local_pog | 6 | 4 | 2 | 47 490 | 146 222 | 163 644 | 0/17/35 | 35 | 111 751 |
| warm | cache_hit | all | all | 19 | 12 | 7 | 930 | 8 444 | 12 567 | 1/1/2 | 0 | 120 057 |
| warm | cache_hit | stratum | external | 10 | 10 | 0 | 843 | 3 430 | 5 071 | 1/1/1 | 0 | 152 335 |
| warm | cache_hit | stratum | local_pog | 9 | 2 | 7 | 8 313 | 12 142 | 12 567 | 1/1.5/2 | 0 | 100 493 |
| warm | cache_miss_unexpected | all | all | 1 | 1 | 0 | 20 468 | 20 468 | 20 468 | 0/0/0 | 0 | 98 837 |
| warm | cache_miss_unexpected | stratum | local_pog | 1 | 1 | 0 | 20 468 | 20 468 | 20 468 | 0/0/0 | 0 | 98 837 |

## Statystyki per działka

| scenariusz | stan cache | działka | n | n_ok | n_err | p50 | p95 | max | upstream p50 | bajty p50 |
|---|---|---|---|---|---|---|---|---|---|---|
| cold | force_refresh | 026201_1.0009.1319/4 | 5 | 5 | 0 | 56 295 | 60 611 | 61 289 | 30 | 654 182 |
| cold | force_refresh | 126105_9.0001.580/4 | 5 | 5 | 0 | 98 610 | 122 102 | 126 330 | 46 | 167 537 |
| cold | force_refresh | 146510_8.0502.1/3 | 5 | 2 | 3 | 106 696 | 186 370 | 195 223 | 28.5 | 122 270 |
| cold | force_refresh | 246101_1.0056.155/3 | 5 | 5 | 0 | 46 186 | 50 498 | 51 518 | 34 | 398 974 |
| pdf | snapshot | 026201_1.0009.1319/4 | 5 | 5 | 0 | 2 250 | 2 620 | 2 682 | 0 | 221 576 |
| pdf | snapshot | 126105_9.0001.580/4 | 5 | 5 | 0 | 2 277 | 2 526 | 2 577 | 0 | 214 384 |
| pdf | snapshot | 146510_8.0502.1/3 | 5 | 5 | 0 | 2 731 | 3 453 | 3 571 | 0 | 241 533 |
| pdf | snapshot | 246101_1.0056.155/3 | 5 | 5 | 0 | 2 410 | 2 754 | 2 802 | 0 | 244 566 |
| setup | populate | 026201_1.0009.1319/4 | 2 | 2 | 0 | 115 266 | 218 836 | 230 343 | 22.5 | 98 805 |
| setup | populate | 126105_9.0001.580/4 | 2 | 1 | 1 | 683 | 683 | 683 | 1 | 120 057 |
| setup | populate | 146510_8.0502.1/3 | 2 | 2 | 0 | 26 887 | 50 856 | 53 519 | 28.5 | 183 832 |
| setup | populate | 246101_1.0056.155/3 | 2 | 1 | 1 | 348 | 348 | 348 | 1 | 101 065 |
| single_flight | singleflight_off | 246101_1.0056.155/3 | 6 | 6 | 0 | 161 416 | 198 047 | 204 460 | 36 | 251 790 |
| single_flight | singleflight_on | 246101_1.0056.155/3 | 6 | 4 | 2 | 47 490 | 146 222 | 163 644 | 17 | 111 751 |
| warm | cache_hit | 026201_1.0009.1319/4 | 5 | 1 | 4 | 4 058 | 4 058 | 4 058 | 1 | 99 921 |
| warm | cache_hit | 126105_9.0001.580/4 | 5 | 5 | 0 | 871 | 4 254 | 5 071 | 1 | 120 057 |
| warm | cache_hit | 146510_8.0502.1/3 | 5 | 5 | 0 | 311 | 1 409 | 1 425 | 1 | 184 613 |
| warm | cache_hit | 246101_1.0056.155/3 | 4 | 1 | 3 | 12 567 | 12 567 | 12 567 | 2 | 101 065 |
| warm | cache_miss_unexpected | 246101_1.0056.155/3 | 1 | 1 | 0 | 20 468 | 20 468 | 20 468 | 0 | 98 837 |

## Błędy i przekroczenia czasu (osobna statystyka)

| scenariusz | stan cache | n | n_err | klasy |
|---|---|---|---|---|
| cold | force_refresh | 20 | 3 | {'http_5xx': 2, 'timeout': 1} |
| setup | populate | 8 | 2 | {'http_5xx': 1, 'timeout': 1} |
| single_flight | singleflight_on | 6 | 2 | {'http_5xx': 2} |
| warm | cache_hit | 19 | 7 | {'http_5xx': 6, 'timeout': 1} |

## Rozbicie na etapy (mediana ms; etapy mogą się nakładać)

| scenariusz | działka | etap | rodzaj | n | mediana | max | wejść/żądanie | żądań upstream (mediana) |
|---|---|---|---|---|---|---|---|---|
| cold | 026201_1.0009.1319/4 | analysis_singleflight | wrapper | 5/5 | 56 101 | 61 082 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | optional_contexts_network | external | 5/5 | 40 011 | 40 017 | 1 | 8 |
| cold | 026201_1.0009.1319/4 | context_gather | wrapper | 5/5 | 13 485 | 20 263 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | isok_flood | external | 5/5 | 13 475 | 20 258 | 1 | 2 |
| cold | 026201_1.0009.1319/4 | terrain_relief | external | 5/5 | 2 656 | 9 908 | 1 | 1 |
| cold | 026201_1.0009.1319/4 | nmt_extremes | external | 5/5 | 837 | 1 820 | 1 | 1 |
| cold | 026201_1.0009.1319/4 | mpzp_discovery_kimpzp | external | 5/5 | 598 | 3 503 | 1 | 2 |
| cold | 026201_1.0009.1319/4 | gdos_nature | external | 5/5 | 379 | 892 | 1 | 14 |
| cold | 026201_1.0009.1319/4 | mpzp_ru_channel | external | 5/5 | 243 | 3 891 | 1 | 1 |
| cold | 026201_1.0009.1319/4 | parcel_lookup | external | 5/5 | 179 | 1 192 | 1 | 1 |
| cold | 026201_1.0009.1319/4 | save_analysis | local_db | 5/5 | 103 | 116 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | pog_local_release | local_db | 5/5 | 30 | 56 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | pog_total | wrapper | 5/5 | 30 | 56 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | bdot_context_local | local_db | 5/5 | 24 | 64 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | land_cover_local | local_db | 5/5 | 12 | 14 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | cache_lookup | local_db | 5/5 | 11 | 46 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | mpzp_vector_local | local_db | 5/5 | 5 | 5 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | geometry | cpu | 5/5 | 2 | 4 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | quality_completeness | cpu | 5/5 | 1 | 2 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | egib | external | 5/5 | 0 | 1 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | kiut_network | external | 5/5 | 0 | 68 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | kiut_coverage | external | 5/5 | 0 | 416 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | mpzp_zones_total | wrapper | 5/5 | 0 | 0 | 1 | 0 |
| cold | 126105_9.0001.580/4 | analysis_singleflight | wrapper | 5/5 | 97 865 | 125 531 | 1 | 0 |
| cold | 126105_9.0001.580/4 | context_gather | wrapper | 5/5 | 44 859 | 64 086 | 1 | 0 |
| cold | 126105_9.0001.580/4 | isok_flood | external | 5/5 | 44 852 | 64 067 | 1 | 2 |
| cold | 126105_9.0001.580/4 | optional_contexts_network | external | 5/5 | 40 026 | 40 048 | 1 | 15 |
| cold | 126105_9.0001.580/4 | mpzp_zones_total | wrapper | 5/5 | 8 847 | 9 580 | 1 | 0 |
| cold | 126105_9.0001.580/4 | mpzp_parse | cpu | 5/5 | 8 024 | 8 464 | 1 | 0 |
| cold | 126105_9.0001.580/4 | terrain_relief | external | 5/5 | 4 213 | 6 532 | 1 | 1 |
| cold | 126105_9.0001.580/4 | nmt_extremes | external | 5/5 | 1 432 | 2 508 | 1 | 1 |
| cold | 126105_9.0001.580/4 | mpzp_discovery_kimpzp | external | 5/5 | 960 | 5 034 | 1 | 6 |
| cold | 126105_9.0001.580/4 | parcel_lookup | external | 5/5 | 723 | 796 | 1 | 1 |
| cold | 126105_9.0001.580/4 | mpzp_document_fetch | external | 5/5 | 580 | 774 | 1 | 4 |
| cold | 126105_9.0001.580/4 | gdos_nature | external | 5/5 | 359 | 572 | 1 | 14 |
| cold | 126105_9.0001.580/4 | mpzp_parser_audit_persist | local_db | 5/5 | 331 | 720 | 1 | 0 |
| cold | 126105_9.0001.580/4 | mpzp_ru_channel | external | 5/5 | 211 | 12 407 | 1 | 1 |
| cold | 126105_9.0001.580/4 | save_analysis | local_db | 5/5 | 39 | 64 | 1 | 0 |
| cold | 126105_9.0001.580/4 | bdot_context_local | local_db | 5/5 | 35 | 180 | 1 | 0 |
| cold | 126105_9.0001.580/4 | cache_lookup | local_db | 5/5 | 30 | 59 | 1 | 0 |
| cold | 126105_9.0001.580/4 | pog_total | wrapper | 5/5 | 20 | 220 | 1 | 0 |
| cold | 126105_9.0001.580/4 | pog_local_release | local_db | 5/5 | 13 | 21 | 1 | 0 |
| cold | 126105_9.0001.580/4 | mpzp_vector_local | local_db | 5/5 | 10 | 13 | 1 | 0 |
| cold | 126105_9.0001.580/4 | geometry | cpu | 5/5 | 5 | 8 | 1 | 0 |
| cold | 126105_9.0001.580/4 | land_cover_local | local_db | 5/5 | 3 | 58 | 1 | 0 |
| cold | 126105_9.0001.580/4 | pog_ru_discovery | external | 5/5 | 2 | 196 | 1 | 0 |
| cold | 126105_9.0001.580/4 | egib | external | 5/5 | 1 | 1 | 1 | 0 |
| cold | 126105_9.0001.580/4 | quality_completeness | cpu | 5/5 | 0 | 0 | 1 | 0 |
| cold | 126105_9.0001.580/4 | kiut_network | external | 5/5 | 0 | 89 | 1 | 0 |
| cold | 126105_9.0001.580/4 | kiut_coverage | external | 5/5 | 0 | 10 167 | 1 | 0 |
| cold | 146510_8.0502.1/3 | mpzp_ru_channel | external | 1/2 | 125 313 | 125 313 | 1 | 4 |
| cold | 146510_8.0502.1/3 | analysis_singleflight | wrapper | 2/2 | 105 807 | 194 884 | 1 | 0 |
| cold | 146510_8.0502.1/3 | optional_contexts_network | external | 1/2 | 40 016 | 40 016 | 1 | 8 |
| cold | 146510_8.0502.1/3 | pog_total | wrapper | 1/2 | 23 316 | 23 316 | 1 | 0 |
| cold | 146510_8.0502.1/3 | pog_ru_discovery | external | 1/2 | 23 241 | 23 241 | 1 | 2 |
| cold | 146510_8.0502.1/3 | context_gather | wrapper | 1/2 | 5 938 | 5 938 | 1 | 0 |
| cold | 146510_8.0502.1/3 | isok_flood | external | 1/2 | 5 819 | 5 819 | 1 | 1 |
| cold | 146510_8.0502.1/3 | terrain_relief | external | 1/2 | 4 401 | 4 401 | 1 | 1 |
| cold | 146510_8.0502.1/3 | nmt_extremes | external | 1/2 | 1 139 | 1 139 | 1 | 0.5 |
| cold | 146510_8.0502.1/3 | parcel_lookup | external | 2/2 | 807 | 1 396 | 1 | 1 |
| cold | 146510_8.0502.1/3 | kiut_coverage | external | 1/2 | 481 | 481 | 1 | 1 |
| cold | 146510_8.0502.1/3 | mpzp_discovery_kimpzp | external | 1/2 | 234 | 234 | 1 | 3 |
| cold | 146510_8.0502.1/3 | gdos_nature | external | 1/2 | 203 | 203 | 1 | 7 |
| cold | 146510_8.0502.1/3 | kiut_network | external | 1/2 | 107 | 107 | 1 | 0 |
| cold | 146510_8.0502.1/3 | save_analysis | local_db | 1/2 | 95 | 95 | 1 | 0 |
| cold | 146510_8.0502.1/3 | cache_lookup | local_db | 2/2 | 63 | 94 | 1 | 0 |
| cold | 146510_8.0502.1/3 | pog_local_release | local_db | 1/2 | 47 | 47 | 1 | 0 |
| cold | 146510_8.0502.1/3 | bdot_context_local | local_db | 1/2 | 39 | 39 | 1 | 0 |
| cold | 146510_8.0502.1/3 | mpzp_vector_local | local_db | 1/2 | 14 | 14 | 1 | 0 |
| cold | 146510_8.0502.1/3 | geometry | cpu | 1/2 | 5 | 5 | 1 | 0 |
| cold | 146510_8.0502.1/3 | land_cover_local | local_db | 1/2 | 4 | 4 | 1 | 0 |
| cold | 146510_8.0502.1/3 | quality_completeness | cpu | 1/2 | 3 | 3 | 1 | 0 |
| cold | 146510_8.0502.1/3 | egib | external | 1/2 | 2 | 2 | 1 | 0 |
| cold | 146510_8.0502.1/3 | mpzp_zones_total | wrapper | 1/2 | 0 | 0 | 1 | 0 |
| cold | 246101_1.0056.155/3 | analysis_singleflight | wrapper | 5/5 | 45 845 | 51 182 | 1 | 0 |
| cold | 246101_1.0056.155/3 | optional_contexts_network | external | 5/5 | 40 010 | 40 012 | 1 | 9 |
| cold | 246101_1.0056.155/3 | context_gather | wrapper | 5/5 | 3 310 | 10 390 | 1 | 0 |
| cold | 246101_1.0056.155/3 | terrain_relief | external | 5/5 | 3 306 | 10 386 | 1 | 1 |
| cold | 246101_1.0056.155/3 | isok_flood | external | 5/5 | 2 266 | 2 968 | 1 | 2 |
| cold | 246101_1.0056.155/3 | nmt_extremes | external | 5/5 | 1 639 | 1 688 | 1 | 1 |
| cold | 246101_1.0056.155/3 | mpzp_ru_channel | external | 5/5 | 643 | 2 284 | 1 | 3 |
| cold | 246101_1.0056.155/3 | mpzp_discovery_kimpzp | external | 5/5 | 460 | 604 | 1 | 2 |
| cold | 246101_1.0056.155/3 | gdos_nature | external | 5/5 | 429 | 537 | 1 | 14 |
| cold | 246101_1.0056.155/3 | parcel_lookup | external | 5/5 | 317 | 400 | 1 | 1 |
| cold | 246101_1.0056.155/3 | save_analysis | local_db | 5/5 | 83 | 139 | 1 | 0 |
| cold | 246101_1.0056.155/3 | pog_local_release | local_db | 5/5 | 20 | 50 | 1 | 0 |
| cold | 246101_1.0056.155/3 | pog_total | wrapper | 5/5 | 20 | 50 | 1 | 0 |
| cold | 246101_1.0056.155/3 | cache_lookup | local_db | 5/5 | 13 | 52 | 1 | 0 |
| cold | 246101_1.0056.155/3 | land_cover_local | local_db | 5/5 | 8 | 27 | 1 | 0 |
| cold | 246101_1.0056.155/3 | bdot_context_local | local_db | 5/5 | 7 | 94 | 1 | 0 |
| cold | 246101_1.0056.155/3 | mpzp_vector_local | local_db | 5/5 | 5 | 10 | 1 | 0 |
| cold | 246101_1.0056.155/3 | geometry | cpu | 5/5 | 1 | 2 | 1 | 0 |
| cold | 246101_1.0056.155/3 | quality_completeness | cpu | 5/5 | 1 | 1 | 1 | 0 |
| cold | 246101_1.0056.155/3 | egib | external | 5/5 | 0 | 6 | 1 | 0 |
| cold | 246101_1.0056.155/3 | kiut_coverage | external | 5/5 | 0 | 516 | 1 | 0 |
| cold | 246101_1.0056.155/3 | kiut_network | external | 5/5 | 0 | 68 | 1 | 0 |
| cold | 246101_1.0056.155/3 | mpzp_zones_total | wrapper | 5/5 | 0 | 0 | 1 | 0 |
| pdf | 026201_1.0009.1319/4 | report_pdf_render | cpu | 5/5 | 2 094 | 2 206 | 1 | 0 |
| pdf | 026201_1.0009.1319/4 | report_maps | cpu | 5/5 | 19 | 21 | 1 | 0 |
| pdf | 026201_1.0009.1319/4 | report_html | cpu | 5/5 | 12 | 14 | 1 | 0 |
| pdf | 026201_1.0009.1319/4 | report_snapshot_load | local_db | 5/5 | 11 | 14 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_pdf_render | cpu | 5/5 | 2 033 | 2 190 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_snapshot_load | local_db | 5/5 | 12 | 17 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_maps | cpu | 5/5 | 11 | 15 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_html | cpu | 5/5 | 10 | 13 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_pdf_render | cpu | 5/5 | 2 493 | 3 390 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_snapshot_load | local_db | 5/5 | 26 | 33 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_maps | cpu | 5/5 | 22 | 28 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_html | cpu | 5/5 | 15 | 18 | 1 | 0 |
| pdf | 246101_1.0056.155/3 | report_pdf_render | cpu | 5/5 | 2 217 | 2 441 | 1 | 0 |
| pdf | 246101_1.0056.155/3 | report_maps | cpu | 5/5 | 29 | 62 | 1 | 0 |
| pdf | 246101_1.0056.155/3 | report_html | cpu | 5/5 | 11 | 129 | 1 | 0 |
| pdf | 246101_1.0056.155/3 | report_snapshot_load | local_db | 5/5 | 10 | 25 | 1 | 0 |

## Żądania wychodzące per host (mediana na żądanie)

| scenariusz | host | żądań (mediana) | żądań (max) | czas do nagłówków, ms (mediana) |
|---|---|---|---|---|
| cold | api.gios.gov.pl | 3 | 4 | 329 |
| cold | cbdgmapa.pgi.gov.pl | 4 | 10 | 1 067 |
| cold | integracja.gugik.gov.pl | 0 | 2 | 0 |
| cold | mapy.geoportal.gov.pl | 5 | 10 | 6 090 |
| cold | rejestr-urbanistyczny.gov.pl | 1 | 12 | 611 |
| cold | sdi.gdos.gov.pl | 14 | 15 | 5 277 |
| cold | services.gugik.gov.pl | 1 | 1 | 1 311 |
| cold | uldk.gugik.gov.pl | 1 | 1 | 359 |
| cold | wody.isok.gov.pl | 2 | 3 | 10 861 |
| cold | www.bip.krakow.pl | 0 | 4 | 0 |
| warm | uldk.gugik.gov.pl | 1 | 2 | 785 |

## Budżet zapytań POG RU (żądania w etapach `pog_ru_discovery` + `pog_vector_fetch`, scenariusz cold)

| działka | n | min | mediana | max | budżet | w budżecie |
|---|---|---|---|---|---|---|
| 026201_1.0009.1319/4 | 5 | 0 | 0 | 0 | 6 | tak |
| 126105_9.0001.580/4 | 5 | 0 | 0 | 4 | 6 | tak |
| 146510_8.0502.1/3 | 2 | 0 | 2 | 4 | 6 | tak |
| 246101_1.0056.155/3 | 5 | 0 | 0 | 0 | 6 | tak |

## Single-flight (N równoległych identycznych żądań `force_refresh=true`)

| wariant | powtórzenie | działka | N | n_ok | żądania upstream łącznie | per żądanie | różnych analiz | czas p50 | czas max |
|---|---|---|---|---|---|---|---|---|---|
| singleflight_off | r1 | 246101_1.0056.155/3 | 3 | 3 | 119 | [40, 39, 40] | 3 | 178 805 | 204 460 |
| singleflight_off | r2 | 246101_1.0056.155/3 | 3 | 3 | 99 | [33, 33, 33] | 3 | 153 641 | 154 154 |
| singleflight_on | r1 | 246101_1.0056.155/3 | 3 | 3 | 36 | [35, 0, 1] | 1 | 47 487 | 47 492 |
| singleflight_on | r2 | 246101_1.0056.155/3 | 3 | 1 | 33 | [33] | 1 | 163 644 | 163 644 |

## Zalecany budżet czasu (max z 1,5 × p95 i max; zaokrąglenie w górę do 5 s)

| scenariusz:stan | p95 ms | max ms | zalecany budżet s |
|---|---|---|---|
| cold:force_refresh | 140 108 | 195 223 | 215 |
| pdf:snapshot | 3 012 | 3 571 | 5 |
| warm:cache_hit | 8 444 | 12 567 | 15 |
| warm:cache_miss_unexpected | 20 468 | 20 468 | 35 |

## Niemierzalne

* **async_analysis** — Analiza asynchroniczna (#338, Task 25.1) nie jest wdrożona — porównanie wariantu synchronicznego i asynchronicznego jest niemierzalne.
