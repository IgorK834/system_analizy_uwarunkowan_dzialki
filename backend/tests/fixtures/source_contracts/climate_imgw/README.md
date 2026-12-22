# Dowody spike SW1: klimat (IMGW-PIB) — `contract_required` (#321, AU-215)

`evidence.json` zawiera zapis odczytu z 2026-12-22: strona norm klimatycznych 1991–2020 (`klimat.imgw.pl`) to tabele HTML dla stacji
synoptycznych (bez pliku maszynowego i bez współrzędnych stacji w kontrakcie publicznym), a regulamin danych publicznych IMGW-PIB wymaga
atrybucji i umowy dla użycia komercyjnego. Źródło `imgw_climate_normals` ma w katalogu status `contract_required`
(`tests/test_soils_contract.py`). Ponowna kontrola: plik normy ze współrzędnymi stacji albo umowa z IMGW.
