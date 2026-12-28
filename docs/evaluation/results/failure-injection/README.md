# Wstrzykiwanie awarii w pełnej ścieżce `/analyze` (BK-604, #352, #387, #383)

Plik jest **generowany** przez test; nie edytuj go ręcznie.

Regeneracja (z katalogu repozytorium, w obrazie testowym backendu):

```sh
docker compose --profile test run --rm -e FAILURE_INJECTION_OUT=/out/results -v "$PWD/docs/evaluation/results/failure-injection:/out/results" \
  backend-test pytest tests/test_failure_injection_analyze.py -q
```

Bez zmiennej `FAILURE_INJECTION_OUT` testy niczego nie zapisują (poza `tmp_path`).

## Wynik

* macierz: 20 źródeł x 19 scenariuszy = 380 komórek, w tym 213 N/A i 167 zastosowanych,
* poprawne degradacje: **167 / 167 (100.0%)**, niepoprawne: 0,
* kontrole „poprawna pusta odpowiedź daje brak wyniku, nie awarię”: 8 / 8.

Pliki: `results.json` (wiersz na komórkę: źródło, scenariusz, oczekiwanie, status sekcji, status analizy, HTTP, kody ostrzeżeń, pass/fail),
`results.csv` (te same kolumny), `summary.json`.

Kryteria komórki: HTTP 200 (dla ULDK — kontrolowany błąd `ErrorResponse` z `request_id`, bez zapisu analizy), sekcja nie jest `no_match`/`available`,
analiza nie jest `complete`, kod przyczyny/ostrzeżenie obecne, niezależne źródła nietknięte, snapshot z bazy równy odpowiedzi, drugie żądanie z cache
(awaria nie jest ważnym pustym wynikiem), po powrocie usługi i `force_refresh` wynik wraca do zdrowego, a raport z `/report/{id}` nie twierdzi „brak ograniczeń” (prawdziwy PDF dla jednej komórki na źródło, w pozostałych HTML, który zasila PDF).

## Awarie bazy dla źródeł lokalnych (#387, D-17)

Źródła lokalne (PostGIS: POG, BDOT10k — droga, zabudowa, pokrycie terenu, rejestr wydań, dostępność, pozwolenia GUNB, wektory MPZP)
mają zamiast komórek N/A prawdziwe scenariusze bazy. Błąd powstaje w serwerze PostgreSQL (zdarzenie `before_cursor_execute`
przepisuje instrukcje dotyczące tabel źródła): `db_connection_lost` = `pg_terminate_backend` w trakcie zapytania,
`db_table_missing` = SQLSTATE 42P01, `db_query_timeout` = `statement_timeout` (SQLSTATE 57014; także jako wariant `stale_cache`),
`empty_partition` = aktywne wydanie bez wierszy w tabeli obiektów, `no_local_data` = brak aktywnego wydania.
Zdrowy punkt odniesienia lokalnych źródeł jest zasiany realnymi danymi: wydanie BDOT10k powiatu 1465 (zamrożona paczka) i krajowy stan POG
z realnym aktem (zamrożone odpowiedzi RU Sopotu, przesunięty na działkę kontrolną). Oczekiwanie: `unavailable`/`unknown` z kodem przyczyny,
nigdy `no_match`/`no_coverage`/`available`; pozostałe źródła nietknięte; po powrocie bazy `force_refresh` wraca do stanu zdrowego.
Wyjątki: `pog_local/empty_partition` dostaje status `unknown` z tabeli decyzyjnej POG bez osobnego kodu przyczyny; komórki sieciowe
scenariuszy protokołowych (XML/HTML/ZIP/CRS/rozmiar/przekierowania) pozostają N/A dla źródeł lokalnych — nie mają odpowiednika w bazie.
Dodatkowo test `test_database_failure_of_the_analysis_store_is_a_controlled_503_not_a_raw_500` sprawdza awarię magazynu analiz (503 `DATABASE_UNAVAILABLE`).

## Pusta odpowiedź KIUT i `force_refresh` a ujemny cache (#383, D-15, D-16)

`kiut_preview/empty_body` używa REALNEJ odpowiedzi KIUT z 2026-12-16 (`fixtures/source_contracts/kiut_wms/empty_html_shell.html`, HTTP 200,
SHA-256 w `manifest.json`): pusty szkielet HTML bez obiektów. Oczekiwanie: status `unknown` z kodem `KIUT_EMPTY_RESPONSE` (nigdy `not_covered`),
a tabela KIUT w PDF mówi „brak danych z usługi” i nie zawiera sformułowań o braku sieci/ograniczeń. Wcześniej ta komórka była wyjątkiem projektowym
(`not_covered`). Odzyskiwanie po awarii NIE czyści już pamięci podręcznej procesu: zapamiętana awaria (KIUT `unknown` 5 min, błąd RU POG `negative_ttl`)
jest omijana wyłącznie przez `force_refresh=true`, a zwykłe żądanie w oknie TTL pozostaje chronione (testy `test_kiut_coverage`, `test_ru_pog_cache`).
Jedyny wyjątek to `ru_pog/wrong_crs`: odpowiedź RU w złym układzie jest przyjmowana jako poprawna i zapamiętywana jako wpis DODATNI
(`force_refresh` omija tylko wpisy ujemne), więc test czyści cache RU ręcznie. To osobna luka walidacji CRS odpowiedzi RU POG — do decyzji właściciela.

## Komórki N/A

* ULDK jest usługą REST bez warstw ani typeName (parametr ``request`` jest stały) — 1: uldk/missing_layer
* baza testowa nie zawiera wydzieleń wektorowych MPZP — pusta partycja jest stanem bazowym (``no_local_data``) — 1: mpzp_vector/empty_partition
* dokument (PDF/HTML/ZIP) nie ma protokołu wyjątków usługi — 1: mpzp_document/service_exception_200
* dokument jest pojedynczym plikiem — brak warstw/typeName — 1: mpzp_document/missing_layer
* odpowiedź nie niesie geometrii ani deklaracji układu współrzędnych — 1: mpzp_document/wrong_crs
* partycja GUNB bez wierszy jest poprawnym importem (``rows_stored=0``) i daje ``no_match`` z pokryciem — 1: permits/empty_partition
* rejestr wydań bez wiersza to brak aktywnego wydania (scenariusz ``no_local_data``) — 1: bdot_release/empty_partition
* scenariusz dotyczy wyłącznie źródeł lokalnych (PostGIS) — 10: uldk/no_local_data, kimpzp/no_local_data, ru_mpzp/no_local_data, ru_pog/no_local_data, isok/no_local_data, gdos/no_local_data, …
* źródło lokalne albo zablokowane w katalogu — brak zapytania sieciowego do awarii — 131: kiut_vector/timeout, kiut_vector/connection_reset, kiut_vector/http_5xx, kiut_vector/empty_body, kiut_vector/malformed_body, kiut_vector/html_instead_of_xml, …
* źródło nie dostarcza archiwów ZIP na ścieżce /analyze (odpowiedź to XML/HTML/tekst/GeoTIFF) — 9: uldk/corrupted_zip, kimpzp/corrupted_zip, ru_mpzp/corrupted_zip, ru_pog/corrupted_zip, isok/corrupted_zip, gdos/corrupted_zip, …
* źródło nie leży w PostGIS (sieciowe albo zablokowane w katalogu) — brak zapytań do bazy — 48: uldk/db_connection_lost, uldk/db_table_missing, uldk/db_query_timeout, uldk/empty_partition, kimpzp/db_connection_lost, kimpzp/db_table_missing, …
* źródło nie przechodzi przez guard katalogu (adres stały w kodzie albo w ustawieniach) — 7: uldk/catalog_guard, kimpzp/catalog_guard, isok/catalog_guard, gdos/catalog_guard, nmt_rest/catalog_guard, kiut_preview/catalog_guard, …
* żądanie nie ma parametru CRS (zawsze EPSG:2180); odpowiedź tekstowa nie deklaruje układu — 1: nmt_rest/wrong_crs

## Komórki niepoprawne

Brak.
