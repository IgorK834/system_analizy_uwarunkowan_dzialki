# Wyniki pomiaru wydajności — live run 2, demo seed, macOS arm64 Docker

Tryb: **live**, ziarno: 353, data: 2026-12-10T18:11:45Z, obserwacji: 339 (udanych 323, błędów 16).

Czasy w ms z perspektywy klienta (do ostatniego bajtu odpowiedzi). `ok` = tylko obserwacje udane; `n_err` = błędy i przekroczenia czasu, liczone osobno (nie są usuwane). p95 przy n < 20 jest oszacowaniem ograniczonym przez max.

## Statystyki per scenariusz

| scenariusz | stan cache | zakres | grupa | n | n_ok | n_err | p50 | p95 | max | żądania upstream (min/p50/max) | w tym poza identyfikacją (max) | bajty p50 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| address | local_index | all | all | 10 | 10 | 0 | 12 | 79 | 93 | 0/0/0 | 0 | 3 526 |
| cold | force_refresh | all | all | 20 | 11 | 9 | 47 677 | 137 613 | 204 439 | 29/32/48 | 47 | 138 177 |
| cold | force_refresh | process | restarted_first_sample | 4 | 3 | 1 | 65 942 | 190 589 | 204 439 | 35/36/48 | 47 | 138 177 |
| cold | force_refresh | process | repeated_samples | 16 | 8 | 8 | 44 061 | 65 940 | 70 787 | 29/32/35 | 34 | 263 314 |
| cold | force_refresh | stratum | external | 10 | 1 | 9 | 204 439 | 204 439 | 204 439 | 48/48/48 | 47 | 138 177 |
| cold | force_refresh | stratum | local_pog | 10 | 10 | 0 | 45 935 | 68 606 | 70 787 | 29/32/36 | 35 | 263 314 |
| mvt | first_request | all | all | 36 | 36 | 0 | 4 | 24 | 66 | 0/0/0 | 0 | 0 |
| mvt | first_request | stratum | external | 18 | 18 | 0 | 4 | 5 | 5 | 0/0/0 | 0 | 0 |
| mvt | first_request | stratum | local_pog | 18 | 18 | 0 | 7 | 36 | 66 | 0/0/0 | 0 | 12 321 |
| mvt | repeat_request | all | all | 180 | 180 | 0 | 2 | 3 | 5 | 0/0/0 | 0 | 0 |
| mvt | repeat_request | stratum | external | 90 | 90 | 0 | 2 | 2 | 3 | 0/0/0 | 0 | 0 |
| mvt | repeat_request | stratum | local_pog | 90 | 90 | 0 | 2 | 3 | 5 | 0/0/0 | 0 | 12 321 |
| mvt | revalidate_304 | all | all | 36 | 36 | 0 | 2 | 2 | 3 | 0/0/0 | 0 | 0 |
| mvt | revalidate_304 | stratum | external | 18 | 18 | 0 | 2 | 2 | 2 | 0/0/0 | 0 | 0 |
| mvt | revalidate_304 | stratum | local_pog | 18 | 18 | 0 | 2 | 3 | 3 | 0/0/0 | 0 | 0 |
| pdf | snapshot | all | all | 20 | 20 | 0 | 5 027 | 7 636 | 8 127 | 0/0/0 | 0 | 240 902 |
| pdf | snapshot | stratum | external | 10 | 10 | 0 | 4 200 | 5 610 | 5 694 | 0/0/0 | 0 | 232 124 |
| pdf | snapshot | stratum | local_pog | 10 | 10 | 0 | 5 621 | 7 895 | 8 127 | 0/0/0 | 0 | 245 290 |
| setup | populate | all | all | 4 | 3 | 1 | 17 442 | 106 705 | 116 623 | 1/2/58 | 57 | 140 477 |
| setup | populate | stratum | external | 2 | 2 | 0 | 58 749 | 110 836 | 116 623 | 1/29.5/58 | 57 | 161 274 |
| setup | populate | stratum | local_pog | 2 | 1 | 1 | 17 442 | 17 442 | 17 442 | 2/2/2 | 0 | 130 285 |
| setup | state | all | all | 1 | 1 | 0 | 192 | 192 | 192 | 0/0/0 | 0 | 2 362 |
| single_flight | singleflight_off | all | all | 6 | 6 | 0 | 44 144 | 53 962 | 57 175 | 34/35.5/36 | 35 | 115 560 |
| single_flight | singleflight_off | stratum | local_pog | 6 | 6 | 0 | 44 144 | 53 962 | 57 175 | 34/35.5/36 | 35 | 115 560 |
| single_flight | singleflight_on | all | all | 6 | 4 | 2 | 43 732 | 87 228 | 94 904 | 0/16/37 | 36 | 404 900 |
| single_flight | singleflight_on | stratum | local_pog | 6 | 4 | 2 | 43 732 | 87 228 | 94 904 | 0/16/37 | 36 | 404 900 |
| warm | cache_hit | all | all | 20 | 16 | 4 | 912 | 17 748 | 26 726 | 1/1/3 | 0 | 140 477 |
| warm | cache_hit | stratum | external | 10 | 10 | 0 | 825 | 1 278 | 1 568 | 1/1/1 | 0 | 162 053 |
| warm | cache_hit | stratum | local_pog | 10 | 6 | 4 | 9 340 | 23 733 | 26 726 | 1/1/3 | 0 | 130 285 |

## Statystyki per działka

| scenariusz | stan cache | działka | n | n_ok | n_err | p50 | p95 | max | upstream p50 | bajty p50 |
|---|---|---|---|---|---|---|---|---|---|---|
| cold | force_refresh | 026201_1.0009.1319/4 | 5 | 5 | 0 | 56 939 | 69 818 | 70 787 | 31 | 654 030 |
| cold | force_refresh | 126105_9.0001.580/4 | 5 | 1 | 4 | 204 439 | 204 439 | 204 439 | 48 | 138 177 |
| cold | force_refresh | 146510_8.0502.1/3 | 5 | 0 | 5 | — | — | — | — | — |
| cold | force_refresh | 246101_1.0056.155/3 | 5 | 5 | 0 | 43 929 | 46 980 | 47 677 | 32 | 116 401 |
| mvt | first_request | 026201_1.0009.1319/4 | 9 | 9 | 0 | 6 | 17 | 22 | 0 | 10 908 |
| mvt | first_request | 126105_9.0001.580/4 | 9 | 9 | 0 | 4 | 5 | 5 | 0 | 0 |
| mvt | first_request | 146510_8.0502.1/3 | 9 | 9 | 0 | 4 | 4 | 4 | 0 | 0 |
| mvt | first_request | 246101_1.0056.155/3 | 9 | 9 | 0 | 9 | 52 | 66 | 0 | 17 066 |
| mvt | repeat_request | 026201_1.0009.1319/4 | 45 | 45 | 0 | 2 | 3 | 4 | 0 | 10 908 |
| mvt | repeat_request | 126105_9.0001.580/4 | 45 | 45 | 0 | 2 | 3 | 3 | 0 | 0 |
| mvt | repeat_request | 146510_8.0502.1/3 | 45 | 45 | 0 | 2 | 2 | 3 | 0 | 0 |
| mvt | repeat_request | 246101_1.0056.155/3 | 45 | 45 | 0 | 2 | 3 | 5 | 0 | 17 066 |
| mvt | revalidate_304 | 026201_1.0009.1319/4 | 9 | 9 | 0 | 1 | 2 | 3 | 0 | 0 |
| mvt | revalidate_304 | 126105_9.0001.580/4 | 9 | 9 | 0 | 2 | 2 | 2 | 0 | 0 |
| mvt | revalidate_304 | 146510_8.0502.1/3 | 9 | 9 | 0 | 2 | 2 | 2 | 0 | 0 |
| mvt | revalidate_304 | 246101_1.0056.155/3 | 9 | 9 | 0 | 2 | 2 | 3 | 0 | 0 |
| pdf | snapshot | 026201_1.0009.1319/4 | 5 | 5 | 0 | 4 043 | 6 991 | 7 216 | 0 | 239 761 |
| pdf | snapshot | 126105_9.0001.580/4 | 5 | 5 | 0 | 5 074 | 5 639 | 5 694 | 0 | 222 206 |
| pdf | snapshot | 146510_8.0502.1/3 | 5 | 5 | 0 | 2 968 | 5 178 | 5 508 | 0 | 242 047 |
| pdf | snapshot | 246101_1.0056.155/3 | 5 | 5 | 0 | 6 953 | 8 024 | 8 127 | 0 | 250 817 |
| setup | populate | 026201_1.0009.1319/4 | 1 | 1 | 0 | 17 442 | 17 442 | 17 442 | 2 | 130 285 |
| setup | populate | 126105_9.0001.580/4 | 1 | 1 | 0 | 874 | 874 | 874 | 1 | 140 477 |
| setup | populate | 146510_8.0502.1/3 | 1 | 1 | 0 | 116 623 | 116 623 | 116 623 | 58 | 182 070 |
| setup | populate | 246101_1.0056.155/3 | 1 | 0 | 1 | — | — | — | — | — |
| single_flight | singleflight_off | 246101_1.0056.155/3 | 6 | 6 | 0 | 44 144 | 53 962 | 57 175 | 35.5 | 115 560 |
| single_flight | singleflight_on | 246101_1.0056.155/3 | 6 | 4 | 2 | 43 732 | 87 228 | 94 904 | 16 | 404 900 |
| warm | cache_hit | 026201_1.0009.1319/4 | 5 | 4 | 1 | 9 340 | 14 220 | 14 755 | 1 | 130 285 |
| warm | cache_hit | 126105_9.0001.580/4 | 5 | 5 | 0 | 904 | 923 | 924 | 1 | 140 477 |
| warm | cache_hit | 146510_8.0502.1/3 | 5 | 5 | 0 | 369 | 1 357 | 1 568 | 1 | 183 629 |
| warm | cache_hit | 246101_1.0056.155/3 | 5 | 2 | 3 | 15 553 | 25 609 | 26 726 | 2 | 399 495 |

## Błędy i przekroczenia czasu (osobna statystyka)

| scenariusz | stan cache | n | n_err | klasy |
|---|---|---|---|---|
| cold | force_refresh | 20 | 9 | {'http_5xx': 9} |
| setup | populate | 4 | 1 | {'http_5xx': 1} |
| single_flight | singleflight_on | 6 | 2 | {'http_5xx': 2} |
| warm | cache_hit | 20 | 4 | {'http_5xx': 4} |

## Rozbicie na etapy (mediana ms; etapy mogą się nakładać)

| scenariusz | działka | etap | rodzaj | n | mediana | max | wejść/żądanie | żądań upstream (mediana) |
|---|---|---|---|---|---|---|---|---|
| cold | 026201_1.0009.1319/4 | analysis_singleflight | wrapper | 5/5 | 56 682 | 70 564 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | optional_contexts_network | external | 5/5 | 40 022 | 40 031 | 1 | 8 |
| cold | 026201_1.0009.1319/4 | context_gather | wrapper | 5/5 | 15 433 | 29 604 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | isok_flood | external | 5/5 | 15 421 | 29 597 | 1 | 3 |
| cold | 026201_1.0009.1319/4 | terrain_relief | external | 5/5 | 3 103 | 3 865 | 1 | 1 |
| cold | 026201_1.0009.1319/4 | nmt_extremes | external | 5/5 | 1 856 | 2 008 | 1 | 1 |
| cold | 026201_1.0009.1319/4 | mpzp_ru_channel | external | 5/5 | 944 | 18 509 | 1 | 1 |
| cold | 026201_1.0009.1319/4 | mpzp_discovery_kimpzp | external | 5/5 | 617 | 745 | 1 | 2 |
| cold | 026201_1.0009.1319/4 | gdos_nature | external | 5/5 | 370 | 614 | 1 | 14 |
| cold | 026201_1.0009.1319/4 | parcel_lookup | external | 5/5 | 206 | 246 | 1 | 1 |
| cold | 026201_1.0009.1319/4 | save_analysis | local_db | 5/5 | 148 | 208 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | pog_total | wrapper | 5/5 | 63 | 87 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | pog_local_release | local_db | 5/5 | 63 | 87 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | bdot_context_local | local_db | 5/5 | 56 | 253 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | land_cover_local | local_db | 5/5 | 16 | 184 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | cache_lookup | local_db | 5/5 | 11 | 49 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | mpzp_vector_local | local_db | 5/5 | 9 | 21 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | geometry | cpu | 5/5 | 2 | 3 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | quality_completeness | cpu | 5/5 | 2 | 4 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | kiut_network | external | 5/5 | 0 | 68 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | egib | external | 5/5 | 0 | 2 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | kiut_coverage | external | 5/5 | 0 | 379 | 1 | 0 |
| cold | 026201_1.0009.1319/4 | mpzp_zones_total | wrapper | 5/5 | 0 | 0 | 1 | 0 |
| cold | 126105_9.0001.580/4 | analysis_singleflight | wrapper | 1/1 | 203 524 | 203 524 | 1 | 0 |
| cold | 126105_9.0001.580/4 | context_gather | wrapper | 1/1 | 94 770 | 94 770 | 1 | 0 |
| cold | 126105_9.0001.580/4 | isok_flood | external | 1/1 | 94 690 | 94 690 | 1 | 3 |
| cold | 126105_9.0001.580/4 | optional_contexts_network | external | 1/1 | 45 383 | 45 383 | 1 | 10 |
| cold | 126105_9.0001.580/4 | mpzp_zones_total | wrapper | 1/1 | 35 069 | 35 069 | 1 | 0 |
| cold | 126105_9.0001.580/4 | mpzp_document_fetch | external | 1/1 | 35 068 | 35 068 | 1 | 2 |
| cold | 126105_9.0001.580/4 | pog_total | wrapper | 1/1 | 15 898 | 15 898 | 1 | 0 |
| cold | 126105_9.0001.580/4 | pog_ru_discovery | external | 1/1 | 15 867 | 15 867 | 1 | 6 |
| cold | 126105_9.0001.580/4 | mpzp_discovery_kimpzp | external | 1/1 | 12 155 | 12 155 | 1 | 6 |
| cold | 126105_9.0001.580/4 | mpzp_ru_channel | external | 1/1 | 6 152 | 6 152 | 1 | 1 |
| cold | 126105_9.0001.580/4 | terrain_relief | external | 1/1 | 5 546 | 5 546 | 1 | 2 |
| cold | 126105_9.0001.580/4 | nmt_extremes | external | 1/1 | 2 508 | 2 508 | 1 | 1 |
| cold | 126105_9.0001.580/4 | kiut_coverage | external | 1/1 | 1 036 | 1 036 | 1 | 2 |
| cold | 126105_9.0001.580/4 | parcel_lookup | external | 1/1 | 829 | 829 | 1 | 1 |
| cold | 126105_9.0001.580/4 | gdos_nature | external | 1/1 | 484 | 484 | 1 | 14 |
| cold | 126105_9.0001.580/4 | save_analysis | local_db | 1/1 | 91 | 91 | 1 | 0 |
| cold | 126105_9.0001.580/4 | cache_lookup | local_db | 1/1 | 74 | 74 | 1 | 0 |
| cold | 126105_9.0001.580/4 | kiut_network | external | 1/1 | 70 | 70 | 1 | 0 |
| cold | 126105_9.0001.580/4 | bdot_context_local | local_db | 1/1 | 48 | 48 | 1 | 0 |
| cold | 126105_9.0001.580/4 | pog_local_release | local_db | 1/1 | 22 | 22 | 1 | 0 |
| cold | 126105_9.0001.580/4 | mpzp_vector_local | local_db | 1/1 | 8 | 8 | 1 | 0 |
| cold | 126105_9.0001.580/4 | land_cover_local | local_db | 1/1 | 4 | 4 | 1 | 0 |
| cold | 126105_9.0001.580/4 | geometry | cpu | 1/1 | 4 | 4 | 1 | 0 |
| cold | 126105_9.0001.580/4 | quality_completeness | cpu | 1/1 | 2 | 2 | 1 | 0 |
| cold | 126105_9.0001.580/4 | egib | external | 1/1 | 0 | 0 | 1 | 0 |
| cold | 246101_1.0056.155/3 | analysis_singleflight | wrapper | 5/5 | 43 604 | 47 158 | 1 | 0 |
| cold | 246101_1.0056.155/3 | optional_contexts_network | external | 5/5 | 40 020 | 40 025 | 1 | 9 |
| cold | 246101_1.0056.155/3 | context_gather | wrapper | 5/5 | 2 678 | 4 236 | 1 | 0 |
| cold | 246101_1.0056.155/3 | terrain_relief | external | 5/5 | 2 674 | 4 229 | 1 | 1 |
| cold | 246101_1.0056.155/3 | nmt_extremes | external | 5/5 | 1 654 | 2 175 | 1 | 1 |
| cold | 246101_1.0056.155/3 | isok_flood | external | 5/5 | 1 043 | 1 728 | 1 | 1 |
| cold | 246101_1.0056.155/3 | mpzp_ru_channel | external | 5/5 | 683 | 2 631 | 1 | 3 |
| cold | 246101_1.0056.155/3 | mpzp_discovery_kimpzp | external | 5/5 | 618 | 702 | 1 | 2 |
| cold | 246101_1.0056.155/3 | gdos_nature | external | 5/5 | 412 | 522 | 1 | 14 |
| cold | 246101_1.0056.155/3 | parcel_lookup | external | 5/5 | 336 | 441 | 1 | 1 |
| cold | 246101_1.0056.155/3 | save_analysis | local_db | 5/5 | 87 | 261 | 1 | 0 |
| cold | 246101_1.0056.155/3 | pog_local_release | local_db | 5/5 | 36 | 58 | 1 | 0 |
| cold | 246101_1.0056.155/3 | pog_total | wrapper | 5/5 | 36 | 58 | 1 | 0 |
| cold | 246101_1.0056.155/3 | bdot_context_local | local_db | 5/5 | 29 | 66 | 1 | 0 |
| cold | 246101_1.0056.155/3 | cache_lookup | local_db | 5/5 | 22 | 68 | 1 | 0 |
| cold | 246101_1.0056.155/3 | mpzp_vector_local | local_db | 5/5 | 10 | 14 | 1 | 0 |
| cold | 246101_1.0056.155/3 | land_cover_local | local_db | 5/5 | 8 | 14 | 1 | 0 |
| cold | 246101_1.0056.155/3 | egib | external | 5/5 | 3 | 8 | 1 | 0 |
| cold | 246101_1.0056.155/3 | geometry | cpu | 5/5 | 2 | 5 | 1 | 0 |
| cold | 246101_1.0056.155/3 | quality_completeness | cpu | 5/5 | 1 | 2 | 1 | 0 |
| cold | 246101_1.0056.155/3 | kiut_coverage | external | 5/5 | 0 | 600 | 1 | 0 |
| cold | 246101_1.0056.155/3 | kiut_network | external | 5/5 | 0 | 71 | 1 | 0 |
| cold | 246101_1.0056.155/3 | mpzp_zones_total | wrapper | 5/5 | 0 | 0 | 1 | 0 |
| pdf | 026201_1.0009.1319/4 | report_pdf_render | cpu | 5/5 | 3 390 | 5 602 | 1 | 0 |
| pdf | 026201_1.0009.1319/4 | report_snapshot_load | local_db | 5/5 | 25 | 98 | 1 | 0 |
| pdf | 026201_1.0009.1319/4 | report_maps | cpu | 5/5 | 23 | 41 | 1 | 0 |
| pdf | 026201_1.0009.1319/4 | report_html | cpu | 5/5 | 18 | 92 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_pdf_render | cpu | 5/5 | 3 895 | 5 292 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_snapshot_load | local_db | 5/5 | 36 | 262 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_html | cpu | 5/5 | 17 | 27 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_maps | cpu | 5/5 | 13 | 39 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_pdf_render | cpu | 5/5 | 2 713 | 3 488 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_snapshot_load | local_db | 5/5 | 28 | 45 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_maps | cpu | 5/5 | 26 | 28 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_html | cpu | 5/5 | 14 | 16 | 1 | 0 |
| pdf | 246101_1.0056.155/3 | report_pdf_render | cpu | 5/5 | 6 558 | 7 040 | 1 | 0 |
| pdf | 246101_1.0056.155/3 | report_snapshot_load | local_db | 5/5 | 71 | 281 | 1 | 0 |
| pdf | 246101_1.0056.155/3 | report_maps | cpu | 5/5 | 63 | 180 | 1 | 0 |
| pdf | 246101_1.0056.155/3 | report_html | cpu | 5/5 | 43 | 306 | 1 | 0 |

## Żądania wychodzące per host (mediana na żądanie)

| scenariusz | host | żądań (mediana) | żądań (max) | czas do nagłówków, ms (mediana) |
|---|---|---|---|---|
| cold | api.gios.gov.pl | 3 | 4 | 317 |
| cold | cbdgmapa.pgi.gov.pl | 4 | 4 | 1 094 |
| cold | integracja.gugik.gov.pl | 0 | 2 | 0 |
| cold | mapy.geoportal.gov.pl | 5 | 12 | 4 274 |
| cold | rejestr-urbanistyczny.gov.pl | 3 | 7 | 672 |
| cold | sdi.gdos.gov.pl | 14 | 16 | 5 539 |
| cold | services.gugik.gov.pl | 1 | 1 | 1 661 |
| cold | uldk.gugik.gov.pl | 1 | 1 | 298 |
| cold | wody.isok.gov.pl | 1 | 3 | 6 808 |
| cold | www.bip.krakow.pl | 0 | 2 | 0 |
| warm | uldk.gugik.gov.pl | 1 | 3 | 849 |

## Budżet zapytań POG RU (żądania w etapach `pog_ru_discovery` + `pog_vector_fetch`, scenariusz cold)

| działka | n | min | mediana | max | budżet | w budżecie |
|---|---|---|---|---|---|---|
| 026201_1.0009.1319/4 | 5 | 0 | 0 | 0 | 6 | tak |
| 126105_9.0001.580/4 | 1 | 6 | 6 | 6 | 6 | tak |
| 246101_1.0056.155/3 | 5 | 0 | 0 | 0 | 6 | tak |

## Single-flight (N równoległych identycznych żądań `force_refresh=true`)

| wariant | powtórzenie | działka | N | n_ok | żądania upstream łącznie | per żądanie | różnych analiz | czas p50 | czas max |
|---|---|---|---|---|---|---|---|---|---|
| singleflight_off | r1 | 246101_1.0056.155/3 | 3 | 3 | 108 | [36, 36, 36] | 3 | 44 323 | 57 175 |
| singleflight_off | r2 | 246101_1.0056.155/3 | 3 | 3 | 103 | [34, 34, 35] | 3 | 43 870 | 43 972 |
| singleflight_on | r1 | 246101_1.0056.155/3 | 3 | 1 | 37 | [37] | 1 | 94 904 | 94 904 |
| singleflight_on | r2 | 246101_1.0056.155/3 | 3 | 3 | 32 | [31, 1, 0] | 1 | 43 730 | 43 734 |

## Zalecany budżet czasu (max z 1,5 × p95 i max; zaokrąglenie w górę do 5 s)

| scenariusz:stan | p95 ms | max ms | zalecany budżet s |
|---|---|---|---|
| cold:force_refresh | 137 613 | 204 439 | 210 |
| pdf:snapshot | 7 636 | 8 127 | 15 |
| warm:cache_hit | 17 748 | 26 726 | 30 |

## Niemierzalne

* **async_analysis** — Analiza asynchroniczna (#338, Task 25.1) nie jest wdrożona — porównanie wariantu synchronicznego i asynchronicznego jest niemierzalne.
