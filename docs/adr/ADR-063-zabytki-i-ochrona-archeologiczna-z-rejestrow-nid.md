# ADR-063 — Zabytki i ochrona archeologiczna z rejestrów NID: wynik punktowy, nigdy „brak ochrony”

Status: decyzje techniczne przyjęte 2026-12-21 (Task 23.8, issue #314). **Wartości oznaczone „Proponowany” wymagają potwierdzenia właściciela produktu.**
Powiązane: [ADR-048](ADR-048-hierarchia-zrodel-urzedowych-i-fallbackow.md) (hierarchia źródeł), [ADR-050](ADR-050-rozlaczne-statusy-wyniku.md) (rozłączne statusy), [ADR-051](ADR-051-wydania-danych-i-provenance.md) (provenance), [ADR-055](ADR-055-fakt-heurystyka-przyblizenie-techniczne.md) (fakt a przybliżenie).

## Kontekst (spike SW1, 2026-12-21)

Narodowy Instytut Dziedzictwa (NID) publikuje usługi INSPIRE na `usluga.zabytek.gov.pl` (host rządowy, `.gov.pl`). Sprawdzono wyłącznie oficjalne publiczne punkty końcowe (bez agregatorów, bez obchodzenia ograniczeń):

| Rejestr | Usługa | Co zwraca |
| --- | --- | --- |
| Pomniki Historii | WFS 2.0.0 `INSPIRE_WFS_MHD` | geometria (EPSG:2180: poligon, linia, punkt, także pierścień i łuk), nazwa, identyfikator, klasyfikacja ochrony, rodzaj obiektu, data aktu wpisu |
| Światowe Dziedzictwo UNESCO | WFS 2.0.0 `INSPIRE_WFS_WHD` | j.w. |
| Rejestr zabytków nieruchomych | WMS 1.3.0 `INSPIRE_IMD` | wyłącznie `GetFeatureInfo` w punkcie, **bez geometrii** |
| Rejestr zabytków archeologicznych | WMS 1.3.0 `INSPIRE_AMD` | j.w. |

Właściwości usług, które wymusiły projekt: filtr BBOX WFS jest ignorowany (a wariant z URN kończy się wyjątkiem w odpowiedzi HTTP 200), więc warstwa jest pobierana w całości; kolejność osi to (northing, easting) także przy krótkim `srsName`; WMS dla rejestrów nieruchomych i archeologicznych nie udostępnia geometrii ani żadnego kanału wektorowego.

## Decyzje

1. **Dwie metody, jeden status.** Pomniki Historii i UNESCO: przecięcie, udział powierzchni działki i odległość liczone z geometrii w EPSG:2180 (promień Proponowany 500 m). Rejestr nieruchomych i archeologicznych: próbkowanie do 12 punktów działki przez `GetFeatureInfo`. **Trafienie jest faktem; brak trafienia niczego nie dowodzi**, więc `no_match` zawsze niesie kod `REGISTER_WMS_POINT_PROBE_ONLY` i zastrzeżenie w API, UI, PDF oraz pakiecie audytowym.
2. **Statusy rozłączne (ADR-050).** `available | no_match | no_coverage | unavailable | unknown`. Awaria któregokolwiek rejestru daje `unavailable` (gdy nie ma obiektów z pozostałych) albo `available` z listą niesprawdzonych rejestrów — nigdy „brak ograniczeń”. `null ≠ 0`: obiekt z WMS ma `distance_m = null`, nie 0.
3. **Parser dedykowany.** Wspólny parser GML nie obsługuje łuków i pierścieni ani kolejności osi tej usługi. Kolejność osi jest zawsze zamieniana, a współrzędne spoza Polski unieważniają warstwę (`CONTRACT_VIOLATION`). Rezydualne ryzyko: odwrócenie kolejności przez usługę zostanie wykryte tylko jeśli wynik wypadnie poza Polską — pilnują tego zamrożone fixture'y.
4. **Pamięć podręczna warstw WFS w procesie (TTL, `HERITAGE_LAYER_CACHE_TTL_SECONDS`).** Błędy nie są zapamiętywane. Warstwy mają kilka MB, więc pobieranie przy każdej analizie byłoby nieuzasadnione.
5. **Sekcja informacyjna jak linie energetyczne (#391).** Pole `heritage` w `AnalyzeResponse`, zapis w pakiecie `optional_contexts` (bez migracji; `OPTIONAL_CONTEXTS_SCHEMA_VERSION` 1.4), przyrostek `+heritage-v1.0` w `RESULT_CONTRACT_VERSION`, **poza macierzą jakości i kompletnością analizy** (decyzja właściciela z 2026-12-21: sekcja pozostaje wyłącznie informacyjna), warstwa mapy, tabele 7.8–7.10 w raporcie, `layers/heritage.geojson` w pakiecie audytowym (`audit-exporter/1.11.0`).
6. **Redystrybucja.** Katalog źródeł (`nid_heritage_wfs`, `nid_heritage_wms`) ma `redistribution_evidence` z zapytaniem `redistribution-queries/08-nid-zabytki.md`; warstwa w ZIP jest pochodna i podlega regule `derived_only` (**Proponowany**: wymaga potwierdzenia właściciela/prawnika).
7. **Wyłączenie.** `HERITAGE_ENABLED=false` daje `unavailable/FEATURE_DISABLED`, nie brak sekcji.

## Konsekwencje i ograniczenia

* Obiekt z rejestru nieruchomych lub archeologicznego leżący na działce poza punktami próbkowania może nie zostać znaleziony. Brak kanału geometrycznego wymaga od NID udostępnienia WFS/pliku (otwarta sprawa do właściciela).
* Nie obejmujemy Gminnej Ewidencji Zabytków ani stref ochrony konserwatorskiej z MPZP — interpretacja w UI i PDF odsyła do konserwatora.
* Zmiana kontraktu usług NID (schemat atrybutów, kolejność osi) kończy się `unavailable/CONTRACT_VIOLATION`, nie błędnym wynikiem.
* Rozstrzygnięte 2026-12-21: zabytki **nie** wchodzą do macierzy jakości ani do kompletności analizy — sekcja jest wyłącznie informacyjna (jak linie energetyczne), mimo że kryterium zgłoszenia #314 o tym wspominało. Powód: rejestry nieruchomych i archeologiczny są sprawdzane tylko punktowo (WMS bez geometrii), a Gminna Ewidencja Zabytków i strefy konserwatorskie z MPZP nie są objęte, więc status sekcji nie może świadczyć o kompletności analizy działki. Wersja kontekstów opcjonalnych po scaleniu z #315: 1.4.
* Otwarte decyzje właściciela: (a) promień 500 m; (b) redystrybucja warstwy w ZIP; (c) kanał geometryczny dla rejestru nieruchomych i archeologicznego.
