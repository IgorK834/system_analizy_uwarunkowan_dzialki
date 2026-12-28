# ADR-076 — symbol strefy MPZP z otwartych usług planów Wrocławia i Poznania

Status: przyjęta technicznie 2026-12-27; punkty z sekcji „Do potwierdzenia” czekają na właściciela.
Powiązane: [ADR-036](ADR-036-ru-kanal-adresu-aktu-lancuch-aktow-i-provenance-dokumentu.md) (wybór aktu i tekstu), kontrakty: [mpzp_contracts.md](../data_sources/mpzp_contracts.md).

## Kontekst

Dla wielu działek wiadomo, który plan obowiązuje, ale nie ma symbolu strefy, więc parametrów nie da się odczytać. Wrocław i
Poznań publikują w WFS wydzielenia z symbolami i numery uchwał planów.

## Decyzje

1. Port `MunicipalZoneSymbolsSource`, adapter `modules/planning/infrastructure/municipal_zone_symbols.py` (przez `OgcClient`:
   HTTPS, host z katalogu, limit bajtów i czasu, brak przekierowań na inne hosty). Gminę włącza wpis `mpzp_symbols_*` w
   katalogu z `teryt_scope` (026401, 306401); wyłącznik `MUNICIPAL_ZONE_SYMBOLS_ENABLED`. Inne gminy nie dostają żądań.
2. Udział symbolu to przecięcie pełnego wielokąta działki z wydzieleniami (EPSG:2180). Obie usługi mają WFS, więc trybu
   punktowego (GetFeatureInfo) nie ma.
3. Parametry czyta się tylko, gdy numer uchwały planu z usługi jest numerem aktu ustalonego z RU/KIMPZP. Inny numer, brak
   numeru, brak jednego aktu albo inny plan na ponad 5% działki (próg reguły aktu dominującego) — symbol jest informacją
   z zastrzeżeniem. Udział poniżej 0,5% to styk z granicą: wypisany, nieczytany.
4. Przy kilku strefach wypisane są wszystkie z udziałami i dla wszystkich czyta się parametry (osobne strefy, bez wyboru
   jednej). `intersection_pct` strefy zostaje pusty, jak w innych strefach z dokumentu; udziały są w `municipal_symbols`.
5. Symbol z KIMPZP ma pierwszeństwo: usługa miasta uzupełnia tylko brakujący symbol, w innym razie jest porównaniem.
   Odczyt idzie istniejącym torem dokumentu (`_analyze_mpzp_best_effort`), kanał symboli `municipal_wfs`.
6. Lokalny wektor gminy wyłącza tę ścieżkę. Błąd, limit, raport wyjątku albo pusta odpowiedź nigdy nie znaczą „brak
   planu” i nie zmieniają reszty wyniku (dochodzi ostrzeżenie i wpis źródła).
7. Wynik jest w `mpzp_status.municipal_symbols` (kolumna JSONB, bez migracji); `MPZP_RESULT_SCHEMA_VERSION` 3.9, status 1.1.

## Warunki wykorzystania (odczyt 2026-12-27)

- Wrocław: <https://geoportal.wroclaw.pl/zasoby/> — usługi WMS i WFS ustaleń planów (OGC_mpzp): „brak ograniczeń”.
- Poznań: <https://www.mpu.pl/mim/wortals/mpu/-,p,56995,58171,64222.html> — MPU zezwala na bezpłatne ponowne
  wykorzystywanie pod warunkami: pełna nazwa MPU, daty wytworzenia i pozyskania, adnotacja o przetworzeniu, wyłączenie
  odpowiedzialności MPU. Wszystkie cztery są w polu `notice` (UI, PDF, CSV). Data wytworzenia to `wersjaId` aktu.
  Same usługi opisuje strona <https://www.mpu.pl/mim/wortals/mpu/-,p,57013,66975.html>; GetCapabilities nie podaje warunków.

## Do potwierdzenia

1. Czy warunki strony MPU o ponownym wykorzystywaniu obejmują usługi WFS (strona mówi ogólnie o informacjach MPU).
2. Progi 0,5% (styk z granicą) i 5% (inny plan) są robocze.
3. Czy przy akcie dominującym czytać symbole z usługi (przyjęto: tak, z zastrzeżeniem aktu dominującego).
4. Czy przy kilku strefach czytać parametry wszystkich (przyjęto: tak).
5. Zarządzenie Prezydenta Wrocławia nr 4746/08 o SIP nie dało się odczytać maszynowo.

## Sprawdzenie na żywych usługach (2026-12-27, działki korpusu)

Poznań: trzy działki, numer uchwały zgodny, parametry odczytane z tekstu (część stref bez parametrów liczbowych). Dla
`306401_1.0023.AR_01.56_36` wydzielenia obejmują około 40% działki — komunikat podaje ten udział. Wrocław: dla
`026401_1.0051.46` symbol `WS` i zgodny plan `XIX/398/11`, ale adres tekstu z RU (`baw.um.wroc.pl`) zwraca stronę HTML,
nie tekst uchwały — parametrów nie odczytano. Uzupełnienie 2026-12-28: to powłoka aplikacji bez treści i bez linku do
pliku; od tego dnia wynik to „dokument niedostępny” z adresem strony (wcześniej powłoka trafiała do parsera). Dla dwóch pozostałych działek Wrocławia nie ma wydzieleń ani aktu.
Wartości odczytanych parametrów nie porównano ręcznie z uchwałami.
