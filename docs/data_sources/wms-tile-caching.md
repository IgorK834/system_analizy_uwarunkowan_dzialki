# Zasady buforowania kafli rządowych usług WMS/WMTS (AU-407)

Stan na 2026-12-20. Dotyczy proxy `app/services/wms_tiles.py` (`/api/v1/map/tiles/{źródło}/{z}/{x}/{y}`), podkładu ortofotomapy
w raporcie PDF (`report_basemap_fetch.py`, ADR-039) oraz katalogu `MAP_TILE_CACHE_DIR`. **To zasady projektu oparte na
dowodach z katalogu źródeł, nie zgoda właściciela danych**: zgoda na buforowanie jest przedmiotem zapytania
`redistribution-queries/01-gugik.md`, pkt 3.

## Co wiadomo (dowody)

* Regulamin Geoportal.gov.pl (w mocy od 2024-07-08, § 3 ust. 1–2): informacje publikowane w Serwisie nie podlegają ochronie
  prawnoautorskiej; publikacja materiałów jest dozwolona pod warunkiem podania źródła. Regulamin **nie opisuje** buforowania kafli,
  limitów zapytań ani zakazu pobierania hurtowego. Strona „Usługi przeglądania WMS i WMTS” też o tym milczy (odczyt 2026-12-20);
  podaje tylko, że kafle WMTS są generowane z góry po aktualizacji danych, a obrazy WMS przy każdym żądaniu.
* GetCapabilities usług `KrajowaIntegracjaMiejscowychPlanowZagospodarowaniaPrzestrzennego`, `PlanyOgolneGmin`,
  `KrajowaIntegracjaUzbrojeniaTerenu` i ortofotomapy WMTS deklaruje brak opłat i brak ograniczeń dostępu (szczegóły:
  `redistribution_evidence` w `catalog.yaml`).
* Przeciwny przykład: usługa `KrajowaIntegracjaEwidencjiGruntow` (KIEG, `kieg_wms`, status `research`) zakazuje wprost
  „automatycznego pobierania i kolekcjonowania” (harvesting) funkcją GetFeatureInfo. Nie jest używana produkcyjnie.

## Zasady (obowiązują w kodzie i przeglądzie zmian)

1. **Bufor to optymalizacja, nie kopia zbioru.** Kafle są trzymane tylko po to, by nie powtarzać zapytań o ten sam kafel w krótkim
   czasie. Obowiązuje TTL: kafle WMS (MPZP, POG, KIUT) 24 h świeże i do 7 dni jako zapas na awarię usługi (`MAP_TILE_CACHE_TTL_SECONDS`,
   `MAP_TILE_STALE_TTL_SECONDS`); ortofotomapa 7 dni i do 30 dni (`ORTO_TILE_*`); do tego ogólny limit rozmiaru dysku
   (`*_CACHE_MAX_BYTES`) i czyszczenie przez retencję (`RETENTION_TILE_CACHE_DAYS`, ADR-042). Wydłużenie TTL albo usunięcie limitu
   wymaga decyzji właściciela.
2. **Tylko kafle żądane przez użytkownika lub analizę.** Zakaz wstępnego pobierania („seedowania”) obszarów, skryptów
   przechodzących siatkę kafli i funkcji GetFeatureInfo w pętli. Zoom ograniczony (`MAP_TILE_MIN_ZOOM`–`MAP_TILE_MAX_ZOOM`),
   współbieżność do upstreamu ograniczona (`MAP_TILE_UPSTREAM_MAX_CONCURRENCY`, scalanie równoczesnych braków w cache), kafle poza
   zasięgiem `tile_limits` z GetCapabilities nie są pobierane.
3. **Tylko hosty rządowe z listy dozwolonych** (`UPSTREAM_HOST_SUFFIXES`: `.gugik.gov.pl`, `.geoportal.gov.pl`); rejestr źródeł nie
   może wskazać innego serwera.
4. **Bez zmiany treści.** Kafel nie jest przetwarzany (poza ponownym zapisem bajtów); na mapie i w raporcie pokazujemy atrybucję
   źródła (`attribution` z katalogu: „GUGiK / Geoportal.gov.pl”, w raporcie `report_attribution`) oraz datę pobrania.
5. **Odpowiedź błędna nie trafia do bufora.** Wyjątki usługi (`ExceptionReport` z HTTP 200), puste obrazy poza zasięgiem i odpowiedzi
   o nieoczekiwanym typie są odrzucane. Brak kafla jest „brak danych”, a nie „brak ograniczenia”.
6. **Nagłówki dla przeglądarki**: krótkie `Cache-Control` (1 h; ortofotomapa 24 h), bez `immutable`; nie dodajemy publicznego CDN
   przed proxy bez zgody właściciela danych (kafle w CDN byłyby redystrybucją).
7. **Raport PDF**: osadzamy kafle ortofotomapy tylko dla działki analizy (zestaw kafli wokół obrysu), na podstawie decyzji właściciela
   D-01 (`allowed_for_report`), z atrybucją; kafel nie trafia do pakietu audytowego jako surowa warstwa
   (`redistribution: derived_only`).
8. **Nowe źródło WMS/WMTS** wchodzi do proxy dopiero po wpisie w katalogu z `redistribution_evidence` albo jawnym
   `unconfirmed` i uzasadnieniem oraz po sprawdzeniu GetCapabilities (Fees/AccessConstraints) i regulaminu właściciela pod kątem
   zakazu automatycznego pobierania.
9. **Zmiana warunków właściciela** (nowy regulamin, limity, zakaz) → wyłączenie źródła w katalogu (`production_ready: false`) i
   opróżnienie bufora (`tile_cache` w retencji), zanim sprawa zostanie wyjaśniona.

## Do uzgodnienia z właścicielem danych

Zapytanie `01-gugik.md` pkt 3: zgoda na proxy i buforowanie (24 h/7 dni), osadzanie kafli w raporcie, limity zapytań i definicja
„masowego pobierania”. Do czasu odpowiedzi obowiązują powyższe zasady, a wartości `redistribution` źródeł WMS/WMTS to ostrożne
`derived_only` z `redistribution_owner_confirmed: false`.
