# ADR-034: Dostawcy źródeł P2 — dane rządowe zamiast „research” (BK-802–805)

- Status: Zaakceptowany
- Data: 2026-11-05
- Dotyczy: BK-802, BK-803, BK-804, BK-805
- Powiązane: ADR-025, ADR-026, ADR-032, ADR-033

## Kontekst

Pierwsza iteracja P2 (ADR-032) zostawiła BK-803 i BK-804 w statusie `research`, a pięć klas BK-805 bez źródła. Właściciel produktu zlecił znalezienie
dostawców, najlepiej rządowych i publicznych, i wypełnienie zadań e2e oraz zgodził się na pobranie i ocenę plików CSV.

## Decyzje

1. **BK-802: jedna jednostka powierzchni — m².** Jednostka źródła RCN (ha albo m², zależna od powiatu) jest krokiem wejściowym ustalanym z geometrii; od
   tego momentu każda powierzchnia (obserwacje, mianownik, mediana powierzchni próby, wynik API, raport, widok) jest w m². Jednostka źródła zostaje tylko
   jako ślad pochodzenia. Schemat `market` 1.1 czyta snapshoty 1.0.
2. **BK-804: pliki zbiorcze CSV GUNB są kanałem produkcyjnym** (nie ma API). Pobranie i ocena dwóch plików (Małopolska, zgłoszenia 2022+) potwierdziła
   kontrakt: separator `;` (strona podaje `#`), wiersz = dokument × działka, 99,96% poprawnych numerów działek, brak rozróżnienia pozwolenia/odmowy/uchylenia
   (status `registered`), wnioski w toku nieobecne. Import do PostgreSQL (migracja 045) z listą dozwolonych kolumn — inwestor, projektant i tekst wolny nie są
   czytane. Wymiana partycji w jednej transakcji; harmonogram BK-806 obsługuje 18 partycji (`gunb_rwdz`).
3. **BK-803: dostawcą sieci i punktów usług jest BDOT10k** (rządowy, otwarty, już lokalnie zaimportowany): graf z osi jezdni (92,7% końców to wspólne węzły),
   punkty usług z funkcji budynków. Prędkości są modelowe i jawne w wyniku. Przystanki (`OT_OIKM_P`) i ścieżki piesze (`OT_SKRP_L`) są w paczce, ale nie są
   importowane — kategoria `stop` jest jawnie niepoliczona. RSPO/GTFS pozostają `research` (API RSPO niezweryfikowane z tego środowiska).
4. **BK-805: sześć klas `enabled`, dwie `research`.** Hałas — mapy akustyczne 2017 (Ekoportal MKiŚ, WFS); geologia — Atlas geologiczno-inżynierski PIG-PIB (REST
   `query`, filtr obwiednią); jakość powietrza — stacje GIOŚ jako kontekst punktowy. Osuwiska (SOPO — wyłącznie WMS, `query` wyłączone) i gleby (EGiB bez wartości;
   KIEG tylko WMS) pozostają `research` z zweryfikowanym powodem i warunkiem odblokowania.
5. **Wspólny termin dla wolnych usług.** Hałas ma wspólny termin 40 s dla obu faz (Lden 75%, potem Lnight); warstwa po terminie jest „nie sprawdzona”, a nie „brak przecięcia”. Pomiar: warstwa głównych dróg (138 tys. cech) ma zimny start 35 s, a po rozgrzaniu 8–9 s — zimne zapytania mogą więc kończyć się `unavailable`; filtr CQL `BBOX` nie jest szybszy od `bbox`.

6. **Iteracja 3 (2026-11-05, rekomendacje przyjęte przez właściciela):** import `OT_OIKM_P` (przystanki) i `OT_SKRP_L` (ścieżki piesze) z paczki BDOT10k do tabeli
   `bdot_network_features` (migracja 046; nazwa przystanku nie jest czytana); wydanie sprzed zmiany uzupełniane w miejscu przy ponownym imporcie tej samej paczki (bez nowej
   etykiety wydania); harmonogram dostaje źródła `gunb_rwdz` (18 partycji, codziennie HEAD) i `bdot10k` (380 powiatów z katalogu paczek, co 30 dni) z osobnymi usługami
   compose i okresami odświeżania; cache warstw hałasu (siatka 250 m, TTL 7 dni), do którego dokańcza się w tle zapytanie, które nie zdążyło przed terminem.
   Szkice wniosków o dane (SOPO, klasoużytki EGiB) powstały w pliku `docs/data_sources/wnioski-o-dane.md`, który nie trafił do repozytorium i zaginął — do ponownego przygotowania; nic nie zostało wysłane.

## Konsekwencje

Nowe źródła mają wpisy `production` w katalogu (`gunb_rwdz`, `ekoportal_noise_wfs`, `pig_geoinz_atlas`, `gios_api`; `bdot10k` obsługuje też dostępność), a
`redistribution: derived_only` — system publikuje fakty pochodne. Licencje GUNB, Ekoportalu, PIG-PIB i GIOŚ nie są nazwane, więc ocena prawna ponownego
wykorzystania pozostaje decyzją właściciela produktu.
