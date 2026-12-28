# Zapytania do właścicieli danych o redystrybucję i buforowanie (AU-407)

Projekty pism do uzupełnienia danymi nadawcy (pola w nawiasach kwadratowych) i **wysłania przez właściciela produktu**.
System niczego nie wysyła automatycznie. Adresy: wyłącznie publiczne, wskazane na oficjalnych stronach właściciela
danych; tam, gdzie nie ma adresu zweryfikowanego 2026-12-20, jest wskazówka, gdzie go znaleźć (nie zgadujemy adresów).

| Plik | Adresat | Źródła katalogu | Wartość `redistribution` do czasu odpowiedzi |
|---|---|---|---|
| [01-gugik.md](01-gugik.md) | GUGiK (Geoportal) | `prg_commune_boundaries`, `uldk`, `emuia_uug`, `prg_address_dictionary`, `kimpzp`, `pog_wms`, `kiut_wms`, `orto_wmts`, `nmt`, `nmt_wcs`, `bdot10k`, `rcn_wfs`, `cpk_wfs`, `geoportal_soil_agri_wms` | wg katalogu |
| [02-rejestr-urbanistyczny.md](02-rejestr-urbanistyczny.md) | Rejestr Urbanistyczny | `mpzp_ru`, `pog_app` | `allowed` / `derived_only` |
| [03-gdos.md](03-gdos.md) | GDOŚ, Ministerstwo Klimatu i Środowiska | `gdos`, `ekoportal_noise_wfs` | `derived_only` |
| [04-wody-polskie-isok.md](04-wody-polskie-isok.md) | PGW Wody Polskie (ISOK) | `isok` | `allowed` |
| [05-pig-pib.md](05-pig-pib.md) | PIG-PIB | `gzwp_wfs`, `pig_geoinz_atlas`, `sopo_rest`, `pig_geology_rest` | `unconfirmed`; `sopo_rest`, `pig_geology_rest`: `allowed` (decyzja właściciela projektu 2026-12-21, użycie niekomercyjne) |
| [06-warszawa-egib.md](06-warszawa-egib.md) | Urząd m.st. Warszawy | `egib_geometry_warsaw` | `unconfirmed` |
| [07-gunb-gios.md](07-gunb-gios.md) | GUNB, GIOŚ | `gunb_rwdz`, `gios_api`, `gios_concentration_map` | `unconfirmed` |
| [08-nid-zabytki.md](08-nid-zabytki.md) | Narodowy Instytut Dziedzictwa | `nid_heritage_wfs`, `nid_heritage_wms` | `allowed` (decyzja właściciela projektu 2026-12-21, użycie niekomercyjne) |
| [09-ministerstwo-zdrowia.md](09-ministerstwo-zdrowia.md) | Ministerstwo Zdrowia | `mz_spa_register` | `unconfirmed` |
| [10-mrit-baza-azbestowa.md](10-mrit-baza-azbestowa.md) | Ministerstwo Rozwoju i Technologii | `bazaazbestowa_wfs` | `derived_only` |
| [11-wroclaw-plany-miejscowe.md](11-wroclaw-plany-miejscowe.md) | Urząd Miejski Wrocławia | `mpzp_symbols_wroclaw` | `derived_only` |
| [12-poznan-plany-miejscowe.md](12-poznan-plany-miejscowe.md) | Miejska Pracownia Urbanistyczna w Poznaniu | `mpzp_symbols_poznan` | `derived_only` |

Po otrzymaniu odpowiedzi: dołącz ją do repozytorium (albo zapisz sygnaturę i datę), zmień
`redistribution_owner_confirmed: true` i dopisz dowód (`basis: official_terms`) w `docs/data_sources/catalog.yaml`.
Brak odpowiedzi nie zmienia wartości katalogu: `unconfirmed` jest traktowane jak zakaz w pakiecie audytowym.

**Decyzja właściciela projektu z 2026-12-21:** dla `sopo_rest`, `nid_heritage_wfs` i `nid_heritage_wms` redystrybucja (w tym warstwy
`layers/landslides.geojson` i `layers/heritage.geojson` w pakiecie audytowym) jest dopuszczona, bo praca jest niekomercyjna, z obowiązkową
atrybucją. W katalogu jest to `redistribution: allowed` z polem `redistribution_decision` (`project_owner_decision`); `redistribution_owner_confirmed`
pozostaje `false`, bo pisemnej odpowiedzi właściciela danych nie ma. Pisma poniżej pozostają aktualne: wysyłka jest wymagana przed jakimkolwiek
użyciem komercyjnym.
Zasady buforowania kafli rządowych usług WMS/WMTS: [../wms-tile-caching.md](../wms-tile-caching.md).
