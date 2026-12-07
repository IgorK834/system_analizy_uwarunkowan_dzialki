# Pozwolenia na budowę — pliki zbiorcze GUNB RWDZ (BK-804)

Rozpoznanie 2026-11-04, **ocena plików 2026-11-05** (pobranie za zgodą właściciela produktu). Wynik: **`production`** — źródło
`gunb_rwdz` jest włączone jako kanał **plików zbiorczych CSV** (GUNB nie udostępnia API). Dokumenty są importowane do bazy
(migracja 045) i czytane po numerze działki; sekcja `permits` ma status `available`, `no_match`, `no_coverage` albo `unavailable`
i **nigdy nie oznacza „brak pozwoleń”**. Wpis katalogu: `gunb_rwdz` (`production`, `redistribution: derived_only`).

## Organ i rejestr

Rejestr Wniosków, Decyzji i Zgłoszeń (RWDZ) prowadzi **Główny Urząd Nadzoru Budowlanego (GUNB)**; dane przekazują organy
administracji architektoniczno-budowlanej. Wg strony „O wyszukiwarce”: wnioski o pozwolenie, decyzje o pozwoleniu i zgłoszenia
budowy wolno stojących budynków mieszkalnych jednorodzinnych oraz niektórych obiektów (stacje transformatorowe do 35 m², sieci
≤ 1 kV, wodociągowe, kanalizacyjne, cieplne i telekomunikacyjne); tylko rozstrzygnięcia I instancji; od 01.01.2016 r.; bez
terenów zamkniętych; przekreślona informacja oznacza decyzję wyeliminowaną z obiegu prawnego.

## Kanały sprawdzone

| Kanał | Adres | Wynik |
| --- | --- | --- |
| Wyszukiwarka publiczna (formularz) | `https://wyszukiwarka.gunb.gov.pl/` | Interfejs HTML. `robots.txt` wyłącza dla robotów `/results/`, `/wniosek/`, `/zgloszenie/` — **nie scrapujemy**. |
| **Pliki zbiorcze CSV** | `https://wyszukiwarka.gunb.gov.pl/pobranie.html` → `pliki_pobranie/wynik_<województwo>.zip` (16), `wynik_zgloszenia_2016_2021.zip`, `wynik_zgloszenia_2022_up.zip` | **Wybrany kanał.** Publiczne, bez logowania, aktualizacja codzienna w nocy (`Last-Modified` 2026-11-04 22:35 UTC). Ocena poniżej. |
| dane.gov.pl (API 1.4) | `https://api.dane.gov.pl/1.4/datasets?q=…` | Zapytania „Rejestr Wniosków”, „RWDZ”, „pozwolenia na budowę”, „e-Budownictwo” nie zwróciły zbioru GUNB. |
| Geoportal / usługi przestrzenne | — | Nie znaleziono usługi WMS/WFS z pozwoleniami. |

## Ocena plików CSV (2026-11-05)

Pobrano i przeanalizowano `wynik_malopolskie.zip` (35 824 918 B → CSV 312 MB) oraz `wynik_zgloszenia_2022_up.zip`
(26 189 594 B → CSV 353 MB). Analiza w osobnym katalogu, wyłącznie agregaty (bez wypisywania wartości osobowych).

| Cecha | Decyzje (Małopolska) | Zgłoszenia 2022+ (cały kraj) |
| --- | --- | --- |
| Wiersze / dokumenty | 526 205 / 262 080 | 945 337 / 215 000 |
| Wiersz oznacza | dokument × działka (maks. 1 338 działek na dokument) | dokument × działka (maks. 817) |
| Powtórzone wiersze (ten sam dokument i działka) | 1 005 | 2 227 |
| Poprawny numer działki | 99,96% (525 971 + 1 niepoprawny + 233 bez numeru) | 99,96% (944 955 + 29 + 353) |
| Zakres dat | wpływ od 2012-11-21; decyzje 2016-01-04 … 2026-11-04 | wpływ 2022-01-03 … 2026-11-02 |
| Pole rozstrzygnięcia | **brak** (100% wierszy ma `data_wydania_decyzji`) | `stan` = „Brak sprzeciwu” (100%) |
| Dane osobowe | `nazwa_inwestor` 46% wierszy (ok. 13% prawdopodobnie osoby fizyczne); projektant (imię, nazwisko, nr uprawnień) 99% | projektant 100% |

**Rozbieżności z opisem GUNB (ważne dla parsera):**

1. Separator kolumn to **`;`**, nie `#` (strona podaje `#`). Kodowanie UTF-8 z BOM, cudzysłów `"`. Parser sprawdza nagłówek i przy braku
   wymaganej kolumny kończy się błędem `contract_columns` (partycja jest blokowana, nic nie jest zgadywane).
2. Są **dwie kolumny o nazwie `cecha`** (prefiks ulicy) — parser bierze pierwszą i i tak ich nie używa.
3. Nagłówki plików decyzji i zgłoszeń różnią się (`jednosta_numer_ew` vs `jednostki_numer`, `data_wplywu_wniosku` vs
   `data_wplywu_wniosku_do_urzedu`); `nazwa_zam_budowlanego` to tekst wolny w decyzjach (166 078 różnych wartości), a słownik
   zakresu (6 wartości) leży w `nazwa_zamierzenia_bud` (decyzje) i `rodzaj_zam_budowlanego` (zgłoszenia).

**Wnioski dla kontraktu:**

* Plik decyzji **nie rozróżnia** pozwolenia, odmowy i uchylenia, a wniosków w toku w nim nie ma. Dlatego status rekordu to
  **`registered`** („decyzja zarejestrowana w pliku”), a nie „pozwolenie”; uchylenie widać tylko w wyszukiwarce GUNB (przekreślenie).
* Pewne powiązanie z działką jest **wyłącznie po numerze działki** w bieżącej numeracji (`<jednostka>.<obręb>.<numer>`, np.
  `121801_5.0007.1552/32` — ten sam format co ULDK); stara numeracja z wniosku (1,4% wierszy) nie jest używana.
* **Pokrycie** to zbiór zaimportowanych plików. Brak pliku województwa → `no_coverage` (`PERMITS_PARTITION_NOT_IMPORTED`), brak dokumentów
  w zaimportowanych plikach → `no_match` (`PERMITS_NO_DOCUMENTS_FOR_PARCEL`) — to **nie** jest „brak pozwoleń”.

## Minimalizacja danych osobowych

Parser (`modules/imports/domain/gunb_permits.py`) kopiuje tylko kolumny z listy dozwolonej: numer dokumentu i urzędu, organ, daty,
numer decyzji, identyfikator działki, kategorię obiektu (liczba rzymska I–XXX), słownikowy zakres i rodzaj inwestycji oraz kubaturę.
**Inwestor, projektant, adresy i tekst wolny nie są czytane do wyniku, zapisywane ani eksponowane** (test z wartościami-wartownikami
oraz test własności po schemacie). Surowy ZIP jest usuwany po imporcie; CSV nie jest rozpakowywany na dysk (odczyt strumieniowy).
Zamrożone próbki testowe (`tests/fixtures/source_contracts/gunb/`, 164 + 152 wiersze) mają **opróżnione wszystkie kolumny spoza listy
dozwolonej** (`scripts/capture_gunb_fixtures.py`). Etykiet kategorii obiektów (I–XXX) nie wymyślamy — wynik niesie numer kategorii;
opis jest w załączniku do ustawy Prawo budowlane.

## Import i odświeżanie

* Tabele: `permit_partitions` (opis pliku: SHA-256, `Last-Modified`, ETag, liczności, odrzucenia, wersja parsera, najnowszy dokument)
  i `building_permits` (rekordy dokument × działka; indeks po numerze działki; unikalność partycja × dokument × działka).
* Wymiana partycji to **jedna transakcja** (COPY do tabeli tymczasowej → usunięcie starych → wstawienie scalonych): czytelnik widzi
  starą albo nową wersję, nigdy połowę; błąd w środku strumienia zostawia poprzednią wersję (test).
* `HEAD` przed pobraniem: te same `ETag`/`Last-Modified` i ta sama wersja parsera → **0 B pobrane**; zmienione nagłówki, ale ta sama
  treść (SHA-256) → pobranie bez ponownego zapisu.
* Ręcznie: `python -m app.modules.imports permits --partition woj-12` (także `--all`, `--list`, `--force`). W harmonogramie (BK-806,
  ADR-033): źródło `gunb_rwdz`, 18 partycji (`woj-02`…`woj-32`, `zgl-2016-2021`, `zgl-2022-up`), host `wyszukiwarka.gunb.gov.pl`.
* Szacunek całości: 18 plików ≈ 0,5 GB do pobrania i ok. 9 mln rekordów w bazie (Małopolska 526 tys.; zgłoszenia 2022+ 945 tys.).

## Co wynik mówi, a czego nie

Dokumenty z plików nie są informacją o prawie do zabudowy działki ani o aktualnym stanie prawnym decyzji (uchylenie widać tylko w
wyszukiwarce). Wynik zawsze niesie urzędowy link do wyszukiwarki, listę użytych plików z datą stanu (`Last-Modified` najstarszego z nich)
i ograniczenia. GUNB nie podaje nazwanej licencji ponownego wykorzystania — katalog ma `redistribution: derived_only`, a system publikuje
fakty pochodne, nie surowe pliki; ocena prawna należy do właściciela produktu.
