# Rejestr uzdrowisk i obszarów ochrony uzdrowiskowej (Minister Zdrowia), wersja 17.0 z 2026-12-17

Pliki XLSX pobrane 2026-12-22 bez zmian ze strony Ministerstwa Zdrowia (gov.pl):

* `rejestr_uzdrowisk_v17.xlsx` — https://www.gov.pl/attachment/356e78df-6127-4ab7-b394-8a98e6f88b46
* `rejestr_obszarow_ochrony_v17.xlsx` — https://www.gov.pl/attachment/456d37d8-ad03-46d7-95cb-a4294d91f836

Z tych plików `scripts/build_spa_register.py` buduje migawkę `app/data/spa_register.json` (patrz katalog źródeł, `mz_spa_register`).
Rejestr jest wykazem gmin; nie ma kodów TERYT ani granic stref A, B, C.
