# Wyniki pomiaru wydajności — frozen upstream (tests/e2e_server.py), macOS arm64 Docker

Tryb: **frozen**, ziarno: 353, data: 2026-12-10T22:45:35Z, obserwacji: 93 (udanych 93, błędów 0).

Czasy w ms z perspektywy klienta (do ostatniego bajtu odpowiedzi). `ok` = tylko obserwacje udane; `n_err` = błędy i przekroczenia czasu, liczone osobno (nie są usuwane). p95 przy n < 20 jest oszacowaniem ograniczonym przez max.

## Statystyki per scenariusz

| scenariusz | stan cache | zakres | grupa | n | n_ok | n_err | p50 | p95 | max | żądania upstream (min/p50/max) | w tym poza identyfikacją (max) | bajty p50 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cold | force_refresh | all | all | 30 | 30 | 0 | 213 | 931 | 2 980 | 21/25/32 | 31 | 108 531 |
| cold | force_refresh | stratum | external | 30 | 30 | 0 | 213 | 931 | 2 980 | 21/25/32 | 31 | 108 531 |
| pdf | snapshot | all | all | 30 | 30 | 0 | 2 268 | 2 835 | 3 090 | 0/0/0 | 0 | 231 678 |
| pdf | snapshot | stratum | external | 30 | 30 | 0 | 2 268 | 2 835 | 3 090 | 0/0/0 | 0 | 231 678 |
| setup | populate | all | all | 3 | 3 | 0 | 19 | 28 | 29 | 1/1/1 | 0 | 109 393 |
| setup | populate | stratum | external | 3 | 3 | 0 | 19 | 28 | 29 | 1/1/1 | 0 | 109 393 |
| warm | cache_hit | all | all | 30 | 30 | 0 | 17 | 20 | 36 | 1/1/1 | 0 | 109 393 |
| warm | cache_hit | stratum | external | 30 | 30 | 0 | 17 | 20 | 36 | 1/1/1 | 0 | 109 393 |

## Statystyki per działka

| scenariusz | stan cache | działka | n | n_ok | n_err | p50 | p95 | max | upstream p50 | bajty p50 |
|---|---|---|---|---|---|---|---|---|---|---|
| cold | force_refresh | 126105_9.0001.580/4 | 10 | 10 | 0 | 587 | 2 139 | 2 980 | 26 | 124 936 |
| cold | force_refresh | 141801_4.0701.23/8 | 10 | 10 | 0 | 167 | 246 | 252 | 21 | 82 472 |
| cold | force_refresh | 146510_8.0502.1/3 | 10 | 10 | 0 | 176 | 247 | 268 | 25 | 108 531 |
| pdf | snapshot | 126105_9.0001.580/4 | 10 | 10 | 0 | 2 416 | 3 082 | 3 090 | 0 | 231 678 |
| pdf | snapshot | 141801_4.0701.23/8 | 10 | 10 | 0 | 2 177 | 2 372 | 2 372 | 0 | 219 336 |
| pdf | snapshot | 146510_8.0502.1/3 | 10 | 10 | 0 | 2 253 | 2 507 | 2 531 | 0 | 236 104 |
| setup | populate | 126105_9.0001.580/4 | 1 | 1 | 0 | 29 | 29 | 29 | 1 | 125 799 |
| setup | populate | 141801_4.0701.23/8 | 1 | 1 | 0 | 14 | 14 | 14 | 1 | 83 334 |
| setup | populate | 146510_8.0502.1/3 | 1 | 1 | 0 | 19 | 19 | 19 | 1 | 109 393 |
| warm | cache_hit | 126105_9.0001.580/4 | 10 | 10 | 0 | 19 | 29 | 36 | 1 | 125 799 |
| warm | cache_hit | 141801_4.0701.23/8 | 10 | 10 | 0 | 15 | 16 | 16 | 1 | 83 334 |
| warm | cache_hit | 146510_8.0502.1/3 | 10 | 10 | 0 | 18 | 19 | 19 | 1 | 109 393 |

## Błędy i przekroczenia czasu (osobna statystyka)

Brak błędów ani przekroczeń czasu w tym przebiegu.

## Rozbicie na etapy (mediana ms; etapy mogą się nakładać)

| scenariusz | działka | etap | rodzaj | n | mediana | max | wejść/żądanie | żądań upstream (mediana) |
|---|---|---|---|---|---|---|---|---|
| cold | 126105_9.0001.580/4 | analysis_singleflight | wrapper | 10/10 | 576 | 2 919 | 1 | 0 |
| cold | 126105_9.0001.580/4 | mpzp_zones_total | wrapper | 10/10 | 395 | 1 924 | 1 | 0 |
| cold | 126105_9.0001.580/4 | mpzp_parse | cpu | 10/10 | 368 | 1 774 | 1 | 0 |
| cold | 126105_9.0001.580/4 | context_gather | wrapper | 10/10 | 108 | 651 | 1 | 0 |
| cold | 126105_9.0001.580/4 | terrain_relief | external | 10/10 | 104 | 638 | 1 | 1 |
| cold | 126105_9.0001.580/4 | mpzp_discovery_kimpzp | external | 10/10 | 31 | 43 | 1 | 6 |
| cold | 126105_9.0001.580/4 | mpzp_ru_channel | external | 10/10 | 28 | 42 | 1 | 1 |
| cold | 126105_9.0001.580/4 | mpzp_parser_audit_persist | local_db | 10/10 | 23 | 79 | 1 | 0 |
| cold | 126105_9.0001.580/4 | save_analysis | local_db | 10/10 | 18 | 111 | 1 | 0 |
| cold | 126105_9.0001.580/4 | gdos_nature | external | 10/10 | 12 | 26 | 1 | 14 |
| cold | 126105_9.0001.580/4 | isok_flood | external | 10/10 | 4 | 8 | 1 | 1 |
| cold | 126105_9.0001.580/4 | parcel_lookup | external | 10/10 | 4 | 19 | 1 | 1 |
| cold | 126105_9.0001.580/4 | cache_lookup | local_db | 10/10 | 4 | 31 | 1 | 0 |
| cold | 126105_9.0001.580/4 | mpzp_document_fetch | external | 10/10 | 4 | 70 | 1 | 1 |
| cold | 126105_9.0001.580/4 | bdot_context_local | local_db | 10/10 | 4 | 11 | 1 | 0 |
| cold | 126105_9.0001.580/4 | geometry | cpu | 10/10 | 2 | 15 | 1 | 0 |
| cold | 126105_9.0001.580/4 | nmt_extremes | external | 10/10 | 2 | 3 | 1 | 1 |
| cold | 126105_9.0001.580/4 | mpzp_vector_local | local_db | 10/10 | 2 | 4 | 1 | 0 |
| cold | 126105_9.0001.580/4 | pog_total | wrapper | 10/10 | 2 | 19 | 1 | 0 |
| cold | 126105_9.0001.580/4 | land_cover_local | local_db | 10/10 | 1 | 2 | 1 | 0 |
| cold | 126105_9.0001.580/4 | pog_local_release | local_db | 10/10 | 1 | 5 | 1 | 0 |
| cold | 126105_9.0001.580/4 | pog_ru_discovery | external | 10/10 | 1 | 14 | 1 | 0 |
| cold | 126105_9.0001.580/4 | optional_contexts_network | external | 10/10 | 0 | 1 | 1 | 0 |
| cold | 126105_9.0001.580/4 | quality_completeness | cpu | 10/10 | 0 | 1 | 1 | 0 |
| cold | 126105_9.0001.580/4 | egib | external | 10/10 | 0 | 0 | 1 | 0 |
| cold | 126105_9.0001.580/4 | kiut_network | external | 10/10 | 0 | 74 | 1 | 0 |
| cold | 126105_9.0001.580/4 | kiut_coverage | external | 10/10 | 0 | 9 | 1 | 0 |
| cold | 141801_4.0701.23/8 | analysis_singleflight | wrapper | 10/10 | 157 | 237 | 1 | 0 |
| cold | 141801_4.0701.23/8 | context_gather | wrapper | 10/10 | 90 | 152 | 1 | 0 |
| cold | 141801_4.0701.23/8 | terrain_relief | external | 10/10 | 87 | 145 | 1 | 1 |
| cold | 141801_4.0701.23/8 | mpzp_discovery_kimpzp | external | 10/10 | 13 | 18 | 1 | 2 |
| cold | 141801_4.0701.23/8 | mpzp_ru_channel | external | 10/10 | 12 | 15 | 1 | 1 |
| cold | 141801_4.0701.23/8 | gdos_nature | external | 10/10 | 11 | 26 | 1 | 14 |
| cold | 141801_4.0701.23/8 | save_analysis | local_db | 10/10 | 9 | 13 | 1 | 0 |
| cold | 141801_4.0701.23/8 | parcel_lookup | external | 10/10 | 4 | 6 | 1 | 1 |
| cold | 141801_4.0701.23/8 | cache_lookup | local_db | 10/10 | 3 | 6 | 1 | 0 |
| cold | 141801_4.0701.23/8 | bdot_context_local | local_db | 10/10 | 3 | 13 | 1 | 0 |
| cold | 141801_4.0701.23/8 | isok_flood | external | 10/10 | 2 | 5 | 1 | 1 |
| cold | 141801_4.0701.23/8 | pog_total | wrapper | 10/10 | 2 | 11 | 1 | 0 |
| cold | 141801_4.0701.23/8 | nmt_extremes | external | 10/10 | 1 | 4 | 1 | 1 |
| cold | 141801_4.0701.23/8 | mpzp_vector_local | local_db | 10/10 | 1 | 3 | 1 | 0 |
| cold | 141801_4.0701.23/8 | land_cover_local | local_db | 10/10 | 1 | 6 | 1 | 0 |
| cold | 141801_4.0701.23/8 | geometry | cpu | 10/10 | 1 | 2 | 1 | 0 |
| cold | 141801_4.0701.23/8 | pog_local_release | local_db | 10/10 | 1 | 1 | 1 | 0 |
| cold | 141801_4.0701.23/8 | pog_ru_discovery | external | 10/10 | 1 | 10 | 1 | 0 |
| cold | 141801_4.0701.23/8 | quality_completeness | cpu | 10/10 | 0 | 1 | 1 | 0 |
| cold | 141801_4.0701.23/8 | optional_contexts_network | external | 10/10 | 0 | 0 | 1 | 0 |
| cold | 141801_4.0701.23/8 | egib | external | 10/10 | 0 | 0 | 1 | 0 |
| cold | 141801_4.0701.23/8 | kiut_coverage | external | 10/10 | 0 | 4 | 1 | 0 |
| cold | 141801_4.0701.23/8 | kiut_network | external | 10/10 | 0 | 1 | 1 | 0 |
| cold | 141801_4.0701.23/8 | mpzp_zones_total | wrapper | 10/10 | 0 | 0 | 1 | 0 |
| cold | 146510_8.0502.1/3 | analysis_singleflight | wrapper | 10/10 | 167 | 257 | 1 | 0 |
| cold | 146510_8.0502.1/3 | context_gather | wrapper | 10/10 | 96 | 130 | 1 | 0 |
| cold | 146510_8.0502.1/3 | terrain_relief | external | 10/10 | 93 | 127 | 1 | 1 |
| cold | 146510_8.0502.1/3 | save_analysis | local_db | 10/10 | 15 | 117 | 1 | 0 |
| cold | 146510_8.0502.1/3 | gdos_nature | external | 10/10 | 11 | 16 | 1 | 14 |
| cold | 146510_8.0502.1/3 | mpzp_discovery_kimpzp | external | 10/10 | 7 | 13 | 1 | 6 |
| cold | 146510_8.0502.1/3 | mpzp_ru_channel | external | 10/10 | 6 | 10 | 1 | 1 |
| cold | 146510_8.0502.1/3 | parcel_lookup | external | 10/10 | 4 | 4 | 1 | 1 |
| cold | 146510_8.0502.1/3 | cache_lookup | local_db | 10/10 | 3 | 4 | 1 | 0 |
| cold | 146510_8.0502.1/3 | bdot_context_local | local_db | 10/10 | 3 | 4 | 1 | 0 |
| cold | 146510_8.0502.1/3 | mpzp_vector_local | local_db | 10/10 | 3 | 21 | 1 | 0 |
| cold | 146510_8.0502.1/3 | isok_flood | external | 10/10 | 2 | 5 | 1 | 1 |
| cold | 146510_8.0502.1/3 | pog_total | wrapper | 10/10 | 2 | 10 | 1 | 0 |
| cold | 146510_8.0502.1/3 | geometry | cpu | 10/10 | 1 | 1 | 1 | 0 |
| cold | 146510_8.0502.1/3 | land_cover_local | local_db | 10/10 | 1 | 2 | 1 | 0 |
| cold | 146510_8.0502.1/3 | nmt_extremes | external | 10/10 | 1 | 2 | 1 | 1 |
| cold | 146510_8.0502.1/3 | pog_local_release | local_db | 10/10 | 1 | 1 | 1 | 0 |
| cold | 146510_8.0502.1/3 | pog_ru_discovery | external | 10/10 | 1 | 9 | 1 | 0 |
| cold | 146510_8.0502.1/3 | optional_contexts_network | external | 10/10 | 0 | 0 | 1 | 0 |
| cold | 146510_8.0502.1/3 | quality_completeness | cpu | 10/10 | 0 | 0 | 1 | 0 |
| cold | 146510_8.0502.1/3 | egib | external | 10/10 | 0 | 0 | 1 | 0 |
| cold | 146510_8.0502.1/3 | kiut_coverage | external | 10/10 | 0 | 4 | 1 | 0 |
| cold | 146510_8.0502.1/3 | kiut_network | external | 10/10 | 0 | 0 | 1 | 0 |
| cold | 146510_8.0502.1/3 | mpzp_zones_total | wrapper | 10/10 | 0 | 0 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_pdf_render | cpu | 10/10 | 2 260 | 2 907 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_maps | cpu | 10/10 | 11 | 40 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_html | cpu | 10/10 | 10 | 121 | 1 | 0 |
| pdf | 126105_9.0001.580/4 | report_snapshot_load | local_db | 10/10 | 9 | 22 | 1 | 0 |
| pdf | 141801_4.0701.23/8 | report_pdf_render | cpu | 10/10 | 2 030 | 2 227 | 1 | 0 |
| pdf | 141801_4.0701.23/8 | report_html | cpu | 10/10 | 9 | 10 | 1 | 0 |
| pdf | 141801_4.0701.23/8 | report_maps | cpu | 10/10 | 8 | 9 | 1 | 0 |
| pdf | 141801_4.0701.23/8 | report_snapshot_load | local_db | 10/10 | 6 | 6 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_pdf_render | cpu | 10/10 | 2 082 | 2 329 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_maps | cpu | 10/10 | 15 | 16 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_html | cpu | 10/10 | 10 | 11 | 1 | 0 |
| pdf | 146510_8.0502.1/3 | report_snapshot_load | local_db | 10/10 | 8 | 10 | 1 | 0 |

## Żądania wychodzące per host (mediana na żądanie)

| scenariusz | host | żądań (mediana) | żądań (max) | czas do nagłówków, ms (mediana) |
|---|---|---|---|---|
| cold | integracja.gugik.gov.pl | 0 | 1 | 0 |
| cold | mapy.geoportal.gov.pl | 7 | 8 | 4 |
| cold | rejestr-urbanistyczny.gov.pl | 1 | 5 | 1 |
| cold | sdi.gdos.gov.pl | 14 | 14 | 6 |
| cold | services.gugik.gov.pl | 1 | 1 | 1 |
| cold | uldk.gugik.gov.pl | 1 | 1 | 0 |
| cold | wody.isok.gov.pl | 1 | 1 | 2 |
| cold | www.bip.krakow.pl | 0 | 1 | 0 |
| warm | uldk.gugik.gov.pl | 1 | 1 | 0 |

## Budżet zapytań POG RU (żądania w etapach `pog_ru_discovery` + `pog_vector_fetch`, scenariusz cold)

| działka | n | min | mediana | max | budżet | w budżecie |
|---|---|---|---|---|---|---|
| 126105_9.0001.580/4 | 10 | 0 | 0 | 4 | — | — |
| 141801_4.0701.23/8 | 10 | 0 | 0 | 4 | — | — |
| 146510_8.0502.1/3 | 10 | 0 | 0 | 4 | — | — |

## Zalecany budżet czasu (max z 1,5 × p95 i max; zaokrąglenie w górę do 5 s)

| scenariusz:stan | p95 ms | max ms | zalecany budżet s |
|---|---|---|---|
| cold:force_refresh | 931 | 2 980 | 5 |
| pdf:snapshot | 2 835 | 3 090 | 5 |
| warm:cache_hit | 20 | 36 | 5 |

## Niemierzalne

* **async_analysis** — Analiza asynchroniczna (#338, Task 25.1) nie jest wdrożona — porównanie wariantu synchronicznego i asynchronicznego jest niemierzalne.
