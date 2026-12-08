# Wstrzykiwanie awarii w pełnej ścieżce `/analyze` (BK-604, #352)

Plik jest **generowany** przez test; nie edytuj go ręcznie.

Regeneracja (z katalogu repozytorium, w obrazie testowym backendu):

```sh
docker compose --profile test run --rm -e FAILURE_INJECTION_OUT=/out/results -v "$PWD/docs/evaluation/results/failure-injection:/out/results" \
  backend-test pytest tests/test_failure_injection_analyze.py -q
```

Bez zmiennej `FAILURE_INJECTION_OUT` testy niczego nie zapisują (poza `tmp_path`).

## Wynik

* macierz: 16 źródeł x 15 scenariuszy = 240 komórek, w tym 114 N/A i 126 zastosowanych,
* poprawne degradacje: **126 / 126 (100.0%)**, niepoprawne: 0,
* kontrole „poprawna pusta odpowiedź daje brak wyniku, nie awarię”: 8 / 8.

Pliki: `results.json` (wiersz na komórkę: źródło, scenariusz, oczekiwanie, status sekcji, status analizy, HTTP, kody ostrzeżeń, pass/fail),
`results.csv` (te same kolumny), `summary.json`.

Kryteria komórki: HTTP 200 (dla ULDK — kontrolowany błąd `ErrorResponse` z `request_id`, bez zapisu analizy), sekcja nie jest `no_match`/`available`,
analiza nie jest `complete`, kod przyczyny/ostrzeżenie obecne, niezależne źródła nietknięte, snapshot z bazy równy odpowiedzi, drugie żądanie z cache
(awaria nie jest ważnym pustym wynikiem), po powrocie usługi i `force_refresh` wynik wraca do zdrowego, a PDF z `/report/{id}` nie twierdzi „brak ograniczeń”.

## Komórki N/A

* ULDK jest usługą REST bez warstw ani typeName (parametr ``request`` jest stały) — 1: uldk/missing_layer
* dokument (PDF/HTML/ZIP) nie ma protokołu wyjątków usługi — 1: mpzp_document/service_exception_200
* dokument jest pojedynczym plikiem — brak warstw/typeName — 1: mpzp_document/missing_layer
* odpowiedź nie niesie geometrii ani deklaracji układu współrzędnych — 1: mpzp_document/wrong_crs
* scenariusz dotyczy wyłącznie źródeł lokalnych (PostGIS) — 10: uldk/no_local_data, kimpzp/no_local_data, ru_mpzp/no_local_data, ru_pog/no_local_data, isok/no_local_data, gdos/no_local_data, …
* źródło lokalne albo zablokowane w katalogu — brak zapytania sieciowego do awarii — 83: kiut_vector/timeout, kiut_vector/connection_reset, kiut_vector/http_5xx, kiut_vector/empty_body, kiut_vector/malformed_body, kiut_vector/html_instead_of_xml, …
* źródło nie dostarcza archiwów ZIP na ścieżce /analyze (odpowiedź to XML/HTML/tekst/GeoTIFF) — 9: uldk/corrupted_zip, kimpzp/corrupted_zip, ru_mpzp/corrupted_zip, ru_pog/corrupted_zip, isok/corrupted_zip, gdos/corrupted_zip, …
* źródło nie przechodzi przez guard katalogu (adres stały w kodzie albo w ustawieniach) — 7: uldk/catalog_guard, kimpzp/catalog_guard, isok/catalog_guard, gdos/catalog_guard, nmt_rest/catalog_guard, kiut_preview/catalog_guard, …
* żądanie nie ma parametru CRS (zawsze EPSG:2180); odpowiedź tekstowa nie deklaruje układu — 1: nmt_rest/wrong_crs

## Komórki niepoprawne

Brak.
