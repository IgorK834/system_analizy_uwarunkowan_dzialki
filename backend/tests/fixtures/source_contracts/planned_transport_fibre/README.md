# planned_transport_fibre — dowody spike'u SW1 (#323, AU-217, 2026-12-22)

Zamrożone odpowiedzi publicznych, oficjalnie opisanych źródeł sprawdzonych dla podsekcji „planowane drogi i koleje” oraz „światłowód”.
Wynik: żadne źródło nie spełnia kontraktu (geometria + status inwestycji + publiczny, udokumentowany dostęp) → `contract_required`
(katalog: `gddkia_planned_roads`, `plk_planned_rail`, `uke_fibre_access`). Brak kodu sekcji, brak wersji schematu.

* `gddkia_siecdrogowa_wms_getcapabilities.xml` — Geoportal, „Sieć drogowa (GDDKiA)”: tylko WMS, 5 warstw sieci istniejącej (bez statusu inwestycji).
* `gddkia_siecdrogowa_wfs_not_enabled.xml` — ten sam adres: WFS wyłączony (`WFS request not enabled`).
* `dane_gov_dataset_2753.json`, `dane_gov_stan_budowy_drog_2026-07-03_structure.json` — GDDKiA „Stan budowy dróg” (CC0, XLSX): cztery kolumny tekstowe, bez geometrii i współrzędnych.
* `dane_gov_dataset_3284.json`, `uke_internet_gov_pl_*` — UKE `internet.gov.pl`: zbiór dane.gov.pl wskazuje interaktywną mapę (zasób HTML); REST API serwisu wymaga uwierzytelnienia (403/401) i nie ma publicznej dokumentacji.
* `dane_gov_dataset_588.json` — SIIS API: zbiór zamknięty, system wyłączony.
* `dane_gov_dataset_731.json`, `uke_rejestr_inwestycji_planowanych_2020-04-30_head.csv` — UKE „Rejestr inwestycji planowanych”: CSV z opisem tekstowym (bez współrzędnych), ostatnia aktualizacja 2020-04-30.
