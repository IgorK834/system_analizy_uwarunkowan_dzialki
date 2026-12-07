# Kontrakt usługi RCN (Rejestr Cen Nieruchomości) — GUGiK (BK-802)

Zweryfikowany **2026-11-04** realnymi zapytaniami; zamrożone odpowiedzi: `backend/tests/fixtures/source_contracts/rcn/`
(skrypt `backend/scripts/capture_rcn_fixtures.py`, SHA-256 odpowiedzi surowych w `metadata.json`). Wpis katalogu: `rcn_wfs`
(`production`, `redistribution: derived_only`). Adapter: `app/modules/analysis/infrastructure/market.py`.

## Podstawa prawna i licencja

- Ustawa z 26 września 2025 r. o zmianie ustawy Prawo geodezyjne i kartograficzne (Dz. U. 2025 poz. 1542): dane z RCN udostępniane
  **nieodpłatnie**; strona Geoportalu opisuje usługę jako „rozwiązanie tymczasowe”.
- Specyfikacja usług sieciowych: rozporządzenie Ministra Finansów i Gospodarki z 6 sierpnia 2026 r. (Dz. U. 2026 poz. 1094), zał. 2:
  WMS i WFS z warstwami `dzialki`, `budynki`, `lokale`; organ dostosuje sposób udostępniania do **30 września 2026 r.**
- GetCapabilities: `Fees = none`, `AccessConstraints = None`. **Nazwana licencja ponownego wykorzystania nie została wskazana** w żadnym
  zbadanym dokumencie — dlatego system publikuje wyłącznie statystyki pochodne (`derived_only`), nigdy wierszy rejestru. Decyzja o
  potwierdzeniu warunków redystrybucji należy do właściciela danych (otwarte).

## Usługa

`https://mapy.geoportal.gov.pl/wss/service/rcn` — MapServer, WFS 2.0.0 (KVP), układ domyślny `urn:ogc:def:crs:EPSG::2180`
(osie **northing, easting** także w `bbox` i `gml:Envelope`), GML 3.2, stronicowanie (`count`, `startIndex`, `sortBy=gid`).
Warstwy: `ms:dzialki` (poligon), `ms:budynki` (multipoligon), `ms:lokale` (punkt), `ms:powiaty` (poligony powiatów).
Rozmiar (2026-11-04): 15 668 431 wierszy `dzialki`, 10 082 032 `budynki`, 4 663 630 `lokale`.

## Atrybuty (po jednym wierszu na obiekt przedmiotu transakcji)

Wspólne: `TERYT` (powiat, 4 cyfry), `TRAN_LOKALNY_ID_IIP`, `TRAN_WERSJA_ID`, `TRAN_RODZAJ_TRANS`, `TRAN_RODZAJ_RYNKU`,
`TRAN_CENA_BRUTTO`, `DOK_DATA`, `NIER_RODZAJ`, `NIER_PRAWO`, `NIER_UDZIAL`, `NIER_POW_GRUNTU`, `NIER_CENA_BRUTTO`; dla działek
`DZI_ID_DZIALKI`, `DZI_POW_EWID`; dla lokali `LOK_POW_UZYT`, `LOK_POW_PRZYN`, `LOK_CENA_BRUTTO`; dla budynków `BUD_POW_UZYT`,
`BUD_CENA_BRUTTO`. Dane osobowe lub opisowe, **zwracane mimo `PROPERTYNAME`** i odrzucane przez parser: `DOK_TWORCA` (notariusz),
`DOK_OZNACZENIE`, `TRAN_SPRZEDAJACY`, `TRAN_KUPUJACY`, `NIER_OPIS`, `DZI_ADRES`, `*_INFO`, `*_ADRES`.

## Ustalenia z żywych danych (wpływ na obliczenia)

| Ustalenie | Zmierzone | Skutek |
| --- | --- | --- |
| Jednostka powierzchni gruntu **zależy od powiatu** | Kraków i Pisz: hektary (`DZI_POW_EWID = 0,0893` przy geometrii 886 m²); **Legnica (0262): metry kwadratowe** (`883` przy geometrii 882,2 m²) | jednostka jest **ustalana z geometrii każdej odpowiedzi** (`ha` albo `m2`, ≥ 80% poparcia i dokładnie jedna jednostka); katalog (`ha`) to tylko wartość domyślna; brak jednoznacznej jednostki = `unknown`, nie ceny; jednostka źródła to tylko krok wejściowy: **po jego ustaleniu wszystkie powierzchnie w obserwacjach, mianowniku ceny i wyniku są w m²** (`area_unit: "m2"`, mediana powierzchni próby `median_area_sqm`), a jednostka źródła zostaje wyłącznie jako ślad pochodzenia (`source_area_units`) i ostrzeżenie „przeliczono na m²” (schemat 1.1; zapisane snapshoty 1.0 nadal się wczytują) |
| Powierzchnia użytkowa lokalu w m² | `LOK_POW_UZYT = 34,9` | `LOK_POW_UZYT: m2` |
| `NIER_POW_GRUNTU` puste w powiatach bez tej wartości | Legnica: 27 z 27 próbki | brak powierzchni właściwej → obserwacja bez ceny za m² (bez podstawiania powierzchni działki) |
| `BUD_POW_UZYT` puste w badanych budynkach | 9 z 9 rekordów | jednostka niepotwierdzona → brak cen jednostkowych dla budynków |
| Jedna nieruchomość w wielu wierszach | 11 działek tej samej nieruchomości 1,07 ha / 61,5 mln zł | deduplikacja po sygnaturze nieruchomości |
| Wiele wersji transakcji | `TRAN_WERSJA_ID` | zostaje najnowsza wersja |
| Udziały ułamkowe | `1/5`, `1/24`, `2419/11843` | brak ceny za m² (cena nie dotyczy całości) |
| Użytkowanie wieczyste w budynkach | wszystkie 9 badanych | wykluczone z cen (prawo ≠ własność) |
| Lokale w warstwie `dzialki` | większość wierszy okolicy Krakowa to lokale | rodzaj nieruchomości filtrowany po stronie serwera (`NIER_RODZAJ`) |
| Brak daty dokumentu | budynki w okolicy Krakowa | wykluczone z okna czasu |
| `ms:powiaty` nie jest wskaźnikiem pokrycia | poligon każdego powiatu | pokrycie = liczba wierszy z `TERYT` powiatu (380 z 380 kodów PRG miało dane) |
| Filtr FES po stronie serwera | `BBOX ∧ DOK_DATA ≥ ∧ NIER_RODZAJ =` | 199 wierszy bbox 1 km → 70 po filtrach (Kraków) |

## Wynik analizy (kontrakt)

Wyłącznie obserwacje z jawnego okna czasu (domyślnie 24 mies.), promienia (1 km) i rodzaju (grunt niezabudowany): mediana,
kwartyle (typ 7), zakres, liczność próby, okres, ceny brutto w PLN. **Próba < 5 ukrywa statystyki** z kodem powodu. Statusy:
`available`, `no_match` (sprawdzone, brak transakcji), `no_coverage`, `unavailable` (timeout/HTTP/limit wyniku — nigdy cena 0),
`unknown` (niezgodność jednostek/błąd). Limit wyniku (`MARKET_MAX_FEATURES`, 3000) daje `unavailable`, nie statystykę z uciętej próby.

## Ponowna kontrola

```bash
python backend/scripts/capture_rcn_fixtures.py     # nadpisuje fixtures; porównaj SHA w metadata.json
```
