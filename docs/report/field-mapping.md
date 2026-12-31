# Mapowanie pól `AnalyzeResponse` na raport PDF v2

> Plik generowany: `python backend/scripts/export_report_field_mapping.py`.
> Źródło prawdy: `backend/app/modules/reporting/domain/field_mapping.py`;
> test `backend/tests/test_report_field_mapping.py` wymaga, aby każda ścieżka
> liścia kontraktu API pasowała do wzorca i aby ten plik był zgodny z kodem.

Wzorce: `[]` — element listy, `*` — dowolny ciąg znaków (także kropki).
Pierwszy pasujący wzorzec wygrywa. Ten sam wykaz jest załącznikiem A każdego PDF
(z liczbą wartości obecnych i null w danej analizie).

## Sekcje raportu

1. Identyfikacja i geometria działki
2. Podsumowanie wykrytych uwarunkowań
3. Miejscowy plan zagospodarowania przestrzennego (MPZP)
4. Plan ogólny gminy (POG) oraz OUZ, OZS i OSDIS
5. Środowisko: zagrożenie powodziowe i ochrona przyrody
6. Teren (NMT)
7. Infrastruktura i transport
8. Jakość i kompletność analizy
9. Źródła i provenance
10. Ograniczenia interpretacyjne

## Tabela mapowania

| Pole API (wzorzec) | § | Element raportu / uzasadnienie pominięcia | Rodzaj |
|---|---|---|---|
| `analysis_id` | 1 | Tabela 1.1 — identyfikator analizy | metadane |
| `status` | 1 | Tabela 1.1 — status analizy; macierz 8.1 | metadane |
| `analyzed_at` | 1 | Tabela 1.1 — data analizy (stan danych) | metadane |
| `parcel.parcel_identifier` | 1 | Tabela 1.1 — identyfikator działki | fakt źródłowy |
| `parcel.geometry_geojson` | 1 | Mapa 1 — obrys działki zamrożony w EPSG:2180 (snapshot mapy) | fakt źródłowy |
| `parcel.metrics.*` | 1 | Tabela 1.2 — pole [m², ha], obwód [m], długość i szerokość minimalnego prostokąta obrysu [m], współczynnik kształtu 4·π·P/O², poprawność i naprawa geometrii | wynik obliczenia |
| `parcel.boundary.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `parcel.boundary.points[].*` | 1 | Tabela 1.3 — numer, część, kontur, współrzędne EPSG:2180 i WGS84, długość odcinka [m] (pełna lista: CSV/TXT/GPX/KML/GeoJSON i katalog exports/ pakietu audytowego) | wynik obliczenia |
| `parcel.boundary.*` | 1 | Tabela 1.3 — liczba wierzchołków i pierścieni, stan geometrii, źródło i adnotacja o pochodzeniu wierzchołków | metadane |
| `area_composition.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `area_composition.parts[].geometry_geojson` | 1 | Tabela 1.4 — pole i obwód części wynikają z tego obrysu; sam obrys jest w warstwie layers/area_parts.geojson pakietu audytowego (mapa 1 pokazuje obrys sumy) | wynik obliczenia |
| `area_composition.parts[].mpzp.*` | 1 | Tabela 1.4 — udział stref MPZP w części (pole przecięcia w EPSG:2180, stan rozbicia) | wynik obliczenia |
| `area_composition.parts[].pog.*` | 1 | Tabela 1.4 — udział stref POG w części (pole przecięcia w EPSG:2180, stan rozbicia) | wynik obliczenia |
| `area_composition.parts[].*` | 1 | Tabela 1.4 — działka składowa: identyfikator, TERYT, pole, obwód, udział w sumie pól, źródło | wynik obliczenia |
| `area_composition.limits.*` | 1 | Tabela 1.4 — obowiązujące limity (działki, hektary, wierzchołki) | metadane |
| `area_composition.*` | 1 | Tabela 1.4 — rodzaj terenu, nazwa, pole sumy i nakładanie, liczba płatów, klucz SHA-256 geometrii, uwagi | wynik obliczenia |
| `parcel.buildable_area_geojson` | 1 | Mapa 1 — obszar po technicznym odsunięciu od granic | przybliżenie |
| `parcel.source.*` | 9 | Tabela 1.1 — źródło geometrii; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `buildable_area_sqm` | 1 | Tabela 1.2 — szacowany obszar zabudowy [m²] | przybliżenie |
| `egib.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `egib.source.*` | 9 | Tabela 1.5 — źródło EGiB; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `egib.parcels[].area_difference_sqm` | 1 | Tabela 1.5 — różnica między polem geometrii a powierzchnią urzędową [m²] | wynik obliczenia |
| `egib.parcels[].geometric_area_sqm` | 1 | Tabela 1.5 — pole geometrii ULDK do porównania [m²] | wynik obliczenia |
| `egib.parcels[].*` | 1 | Tabela 1.5 — status działki, powierzchnia urzędowa, użytki i klasy gleby ze źródła (oryginał i rozbicie na człony) | fakt źródłowy |
| `egib.personal_data_policy` | 1 | Nota pod tabelą 1.5 — zakres pobieranych atrybutów | metadane |
| `egib.interpretation_note` | 1 | Nota pod tabelą 1.5 — znaczenie danych ewidencyjnych | metadane |
| `egib.*` | 1 | Tabela 1.5 — status sekcji, kod powodu i ostrzeżenia; macierz 8.1 | metadane |
| `market.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `market.source.*` | 9 | Tabela 1.6 — źródło rynku (RCN); Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `market.query.*` | 1 | Tabela 1.6 — jawne parametry zapytania: promień, okno czasu, rodzaj, waluta i jednostka | metadane |
| `market.groups[].statistics.*` | 1 | Tabela 1.6 — mediana, kwartyle i zakres cen jednostkowych [PLN/m²] | wynik obliczenia |
| `market.groups[].*` | 1 | Tabela 1.6 — liczności, okres obserwacji, wykluczenia i powód ukrycia statystyk | wynik obliczenia |
| `market.area_unit` | 1 | Tabela 1.6 — jedna jednostka powierzchni wyniku: m² | metadane |
| `market.source_area_units` | 1 | Tabela 1.6 — jednostka powierzchni gruntu w odpowiedzi usługi (ha/m2) — ślad pochodzenia przed przeliczeniem na m² | metadane |
| `market.personal_data_policy` | 1 | Nota pod tabelą 1.6 — zakres pobieranych atrybutów | metadane |
| `market.interpretation_note` | 1 | Nota pod tabelą 1.6 — to statystyka próby, nie wycena | metadane |
| `market.*` | 1 | Tabela 1.6 — status sekcji, kod powodu, liczności surowe i ostrzeżenia | metadane |
| `accessibility.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `accessibility.source.*` | 9 | Tabela 1.7 — źródło dostępności; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `accessibility.modes[].*` | 1 | Tabela 1.7 — izochrony, trasy do punktów usług i założenia per tryb | przybliżenie |
| `accessibility.interpretation_note` | 1 | Nota pod tabelą 1.7 — czas trasy nie jest odległością w linii prostej | metadane |
| `accessibility.*` | 1 | Tabela 1.7 — status, wersje silnika/sieci/profilu, progi i ostrzeżenia | metadane |
| `permits.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `permits.source.*` | 9 | Tabela 1.8 — źródło pozwoleń; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `permits.items[].*` | 1 | Tabela 1.8 — dokumenty: rodzaj, status, data, metoda dopasowania i pewność | fakt źródłowy |
| `permits.interpretation_note` | 1 | Nota pod tabelą 1.8 — znaczenie informacji o pozwoleniach | metadane |
| `permits.*` | 1 | Tabela 1.8 — status, link urzędowy, ograniczenia i ostrzeżenia | metadane |
| `additional_constraints.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `additional_constraints.categories[].source.*` | 9 | Tabela 1.9 — źródło klasy; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `additional_constraints.categories[].hydrogeology[].*` | 1 | Tabela 1.9 — przecięcie z GZWP: numer, nazwa, ranga, stan i rok udokumentowania, powierzchnia i udział | wynik obliczenia |
| `additional_constraints.categories[].forest.*` | 1 | Tabela 1.9 — las na działce i odległość do lasu (z sekcji pokrycia terenu) | wynik obliczenia |
| `additional_constraints.categories[].sunlight.*` | 1 | Tabela 1.9 — model nasłonecznienia: długość dnia, wysokość Słońca, współczynnik nachylenia i założenia | przybliżenie |
| `additional_constraints.categories[].*` | 1 | Tabela 1.9 — status klasy, źródło, jednostka, skala/czas, kontrakt, licencja i ograniczenia z macierzy | metadane |
| `additional_constraints.interpretation_note` | 1 | Nota pod tabelą 1.9 — znaczenie dodatkowych uwarunkowań | metadane |
| `additional_constraints.*` | 1 | Tabela 1.9 — wersja macierzy i ostrzeżenia sekcji | metadane |
| `mpzp_zones[].intersection_geojson` | 3 | Mapa 3 — przecięcia stref MPZP (zamrożone w EPSG:2180) | wynik obliczenia |
| `mpzp_zones[].intersection_area_sqm` | 3 | Tabela 3.1 — pole przecięcia [m²] | wynik obliczenia |
| `mpzp_zones[].intersection_pct` | 3 | Tabela 3.1 — udział w działce [%] | wynik obliczenia |
| `mpzp_zones[].touches_boundary` | 3 | Tabela 3.1 — oznaczenie „tylko styk granicy” | wynik obliczenia |
| `mpzp_zones[].is_dominant` | 3 | Tabela 3.1 — oznaczenie „największy udział” (pole pomocnicze) | wynik obliczenia |
| `mpzp_zones[].assignment_method` | 3 | Tabela 3.1 — sposób przypisania strefy | metadane |
| `mpzp_zones[].manual_review_required` | 8 | Tabela 3.1 — plakietka weryfikacji; macierz 8.1 | metadane |
| `mpzp_zones[].manual_selection.*` | 3 | Tabela 3.4 — decyzja użytkownika i przypięty dokument (tryb ręczny) | dane ręczne |
| `mpzp_zones[].parameters[].review_status` | 3 | Tabele 3.2 i 3.3 — znacznik odczytu automatycznego i status kandydata (tylko wartości z modelu) | odczyt automatyczny |
| `mpzp_zones[].parameters[].model_id` | 3 | Tabela 3.3 — provenance odczytu automatycznego: model | odczyt automatyczny |
| `mpzp_zones[].parameters[].prompt_version` | 3 | Tabela 3.3 — provenance odczytu automatycznego: wersja instrukcji | odczyt automatyczny |
| `mpzp_zones[].parameters[].response_sha256` | 3 | Tabela 3.3 — provenance odczytu automatycznego: skrót (SHA-256) odpowiedzi modelu | odczyt automatyczny |
| `mpzp_zones[].contract_version` | 3 | Tabela 3.2 — nota o wersji kontraktu stanu parametrów | metadane |
| `mpzp_zones[].parameter_statuses[].values[].index_ref.*` | 3 | Tabele 3.2 i 3.3 — ten sam odczyt z indeksu co w evidence (parameter_index): etykieta przeglądu, data odczytu, wersja aktu | fakt źródłowy |
| `mpzp_zones[].parameter_statuses[].values[].via_reference.*` | 3 | Tabele 3.2 i 3.3 — ten sam ślad odwołania co w evidence (parameter_index): znacznik „z § …” i oba cytaty | fakt źródłowy |
| `mpzp_zones[].parameter_statuses[].values[].*` | 3 | Tabela 3.2 — wartości z warunkami; Tabela 3.3 — cytat i strona w evidence | fakt źródłowy |
| `mpzp_zones[].parameter_statuses[].*` | 3 | Tabela 3.2 — status („podano w uchwale”, „do sprawdzenia na rysunku planu”, …), kod powodu, powód i cytat odwołania pod pustym polem parametru; parametr bez pola płaskiego (np. linia zabudowy) ma własny wiersz | fakt źródłowy |
| `mpzp_zones[].descriptive_provisions[].index_ref.*` | 3 | Tabele 3.2 i 3.3 — ten sam odczyt z indeksu co w evidence ustalenia opisowego (parameter_index) | fakt źródłowy |
| `mpzp_zones[].descriptive_provisions[].*` | 3 | Tabela 3.2 — wiersze „Ustalenie opisowe uchwały” z odsyłaczem [E#] do cytatu w Tabeli 3.3 | fakt źródłowy |
| `mpzp_zones[].parameters[].index_ref.*` | 3 | Tabela 3.2 — etykieta przeglądu („odczyt automatyczny”, „wymaga przeglądu”, „sprawdzone”) i „niezweryfikowana od …”; Tabela 3.3 — data odczytu dokumentu, wersja aktu i wartość w indeksie, SHA-256 dokumentu, objaśnienie etykiet | fakt źródłowy |
| `mpzp_zones[].parameters[].via_reference.*` | 3 | Tabela 3.2 — znacznik „z § …” przy wartości; Tabela 3.3 — miejsce odwołania i miejsce docelowe, oba cytaty ze stronami | fakt źródłowy |
| `mpzp_zones[].parameters[].*` | 3 | Tabela 3.3 — evidence parametrów (odsyłacze [E#]: strona, segment, SHA-256) | fakt źródłowy |
| `mpzp_zones[].source.*` | 9 | Tabela 3.1 — kolumna „źródło”; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `mpzp_zones[].*` | 3 | Tabela 3.1 (symbol, ID, akt, wersja, wydanie) i Tabela 3.2 (przeznaczenie, parametry z jednostkami) | fakt źródłowy |
| `manual_zone_required` | 3 | Tabela 3.4 — analiza wstrzymana do podania symbolu; macierz 8.1 | metadane |
| `manual_zone_context.document.preview_path` | 3 | *pominięte:* ścieżka endpointu podglądu dokumentu dla UI — w PDF nieaktywna; dokument opisuje SHA-256 | metadane |
| `manual_zone_context.raster_preview_source_key` | 3 | *pominięte:* klucz źródła podglądu rastrowego UI — WMS nie jest renderowany w PDF (BK-503) | metadane |
| `manual_zone_context.symbol_max_length` | 3 | *pominięte:* reguła walidacji formularza UI | metadane |
| `manual_zone_context.symbol_allowed_pattern` | 3 | *pominięte:* reguła walidacji formularza UI | metadane |
| `manual_zone_context.*` | 3 | Tabela 3.4 — plan, kandydaci, status i SHA-256 przypiętego dokumentu, komunikat | dane ręczne |
| `mpzp_acts[].intersection_geojson` | 3 | Mapa 3a — część działki objęta aktem (zamrożona w EPSG:2180) | wynik obliczenia |
| `mpzp_acts[].boundary_geojson` | 3 | Mapa 3a — granica aktu w oknie wokół działki (linia przerywana) | fakt źródłowy |
| `mpzp_acts[].intersection_area_sqm` | 3 | Tabela 3.6 — pole części działki objętej aktem [m²] | wynik obliczenia |
| `mpzp_acts[].intersection_pct` | 3 | Tabela 3.6 — udział działki objęty aktem [%]; po uchyleniu częściowym bez obszaru następcy | wynik obliczenia |
| `mpzp_acts[].precedence` | 3 | Tabela 3.6 — pierwszeństwo informacyjne (reguła mpzp-act-precedence) | wynik obliczenia |
| `mpzp_acts[].manual_review_required` | 8 | Tabela 3.6 — plakietka „wymaga weryfikacji”; macierz 8.1 | metadane |
| `mpzp_acts[].amendments[].*` | 3 | Tabela 3.6 — zmiany aktu (numer, data, nazwa, link do tekstu zmiany) | fakt źródłowy |
| `mpzp_acts[].document_channel` | 3 | Tabela 3.6 — wiersz „Adres tekstu: <kanał>” przy adresie dokumentu aktu (Rejestr Urbanistyczny / KIMPZP) | fakt źródłowy |
| `mpzp_acts[].*` | 3 | Tabela 3.6 — akt MPZP: numer, tytuł, daty, status prawny, dokument, legenda, rysunek, źródła, kody powodów | fakt źródłowy |
| `mpzp_status.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `mpzp_status.source.*` | 9 | Tabela 3.7 — źródło rozstrzygające stan; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `mpzp_status.channels[].source.*` | 9 | Tabela 3.7 — źródło kanału; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `mpzp_status.channels[].*` | 3 | Tabela 3.7 — stan kanału KIMPZP / Rejestru Urbanistycznego, liczba aktów i kody powodów | fakt źródłowy |
| `mpzp_status.rejected_acts[].*` | 3 | Tabela 3.7 — akty odrzucone z diagnostyką (powód, odległość od działki) | wynik obliczenia |
| `mpzp_status.document_selection.document_url` | 3 | Tabela 3.8 — adres tekstu uchwały wybranego aktu | fakt źródłowy |
| `mpzp_status.document_selection.document_channel` | 3 | Tabela 3.8 — „Źródło adresu tekstu” (Rejestr Urbanistyczny / KIMPZP) | fakt źródłowy |
| `mpzp_status.document_selection.zone_symbols[]` | 3 | Tabela 3.8 — „Symbole stref” (albo „nie ustalono”, gdy uchwała jest znana, a symbolu brak) | fakt źródłowy |
| `mpzp_status.document_selection.zone_symbols_channel` | 3 | Tabela 3.8 — kanał symboli stref w nawiasie przy symbolach | fakt źródłowy |
| `mpzp_status.document_selection.dominant_act.*` | 3 | Tabela 3.8 i tabela stref — zastrzeżenie aktu dominującego (reguła mpzp-dominant-act): wybrany akt, jego udział, reszta działki, której parametry nie dotyczą, i pozostałe akty | wynik obliczenia |
| `mpzp_status.municipal_symbols.source.*` | 9 | Tabela 3.9 — usługa planów miasta; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `mpzp_status.municipal_symbols.*` | 3 | Tabela 3.9 — symbole stref z usługi planów miasta (ADR-076): wynik i zastrzeżenie (ten sam tekst co w interfejsie), źródło z datami, numery uchwał i udziały symboli | fakt źródłowy |
| `mpzp_status.document_selection.*` | 3 | Tabela 3.8 — wybór dokumentu uchwały: wynik i komunikat (ten sam tekst co w interfejsie), akt z tekstem właściwym, stan na dzień, reguła i kody powodu, łańcuch aktów (plan, zmiany, uchylenia) ze stanem na dzień analizy i uwagą „MPZP_ACT_TEXT_MAY_BE_AMENDED” | wynik obliczenia |
| `mpzp_status.*` | 3 | Ramka „Stan ustalenia MPZP” na początku sekcji 3 (stan, etykieta, komunikat, kod powodu) i Tabela 3.7 (zgodność kanałów, wersja reguły pierwszeństwa) | metadane |
| `mpzp_general_provisions[].document_url_verified` | 3 | Tabela 3.10 — adres dokumentu aktu | metadane |
| `mpzp_general_provisions[].*` | 3 | Tabela 3.10 — przepisy ogólne planu per akt: wartość, czego dotyczy norma parkingowa, udział albo wariant, przeznaczenie i podstawa, kontekst, cytat, strona i przepis | fakt źródłowy |
| `mpzp_discovery.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `mpzp_discovery.source.*` | 9 | Tabela 3.5 — wiersz „Źródło”; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `mpzp_discovery.acts[].amendments[].*` | 3 | Tabela 3.5 — kolumna „Dokumenty i zmiany” (rodzaj, numer, daty, nazwa, opis, linki zmiany) | fakt źródłowy |
| `mpzp_discovery.acts[].*` | 3 | Tabela 3.5 — akty wskazane przez KIMPZP: uchwała, nazwa, status, daty, linki tekstu/legendy/BIP, format odpowiedzi gminnej | fakt źródłowy |
| `mpzp_discovery.*` | 3 | Tabela 3.5 — status źródła z kodami, akt użyty w analizie albo flaga wielu aktów, punkty próbki i kandydaci symboli; charakter discovery opisuje nota pod tabelą | metadane |
| `pog.schema_version` | 9 | Tabela 9.3 — wersje kontraktów snapshotu | metadane |
| `pog.status` | 4 | *pominięte:* historyczny alias statusu (ADR-002) — raport pokazuje kanoniczne legal_status | metadane |
| `pog.raw_attributes` | 4 | *pominięte:* surowe atrybuty rekordu źródłowego bez normalizacji — nie są ustaleniem; dostępne w API, a w pakiecie audytowym (BK-505) tylko gdy katalog źródeł zezwala na redystrybucję surowych danych | metadane |
| `pog.legal_status_evidence.*` | 4 | Tabela 4.1 — podstawa statusu prawnego | fakt źródłowy |
| `pog.coverage_evidence.*` | 4 | Tabela 4.1 — podstawa zakresu danych | fakt źródłowy |
| `pog.act.metadata.metadata_url_verified` | 4 | Tabela 4.7 — decyduje o klikalności odnośnika (tylko zweryfikowany HTTPS) | metadane |
| `pog.act.metadata.references[]` | 4 | *pominięte:* lista technicznych odnośników rekordu CSW — pakiet audytowy (BK-505); raport pokazuje identyfikator i SHA-256 rekordu | metadane |
| `pog.act.metadata.*` | 4 | Tabela 4.7 — rekord metadanych CSW (ID, daty, SHA-256) | fakt źródłowy |
| `pog.act.formal_documents[].link_verified` | 4 | Tabela 4.8 — decyduje o klikalności odnośnika | metadane |
| `pog.act.formal_documents[].*` | 4 | Tabela 4.8 — dokumenty formalne aktu | fakt źródłowy |
| `pog.act.*_verified` | 4 | Tabela 4.7 — decyduje o klikalności odnośnika | metadane |
| `pog.act.*` | 4 | Tabela 4.7 — provenance aktu (ID, wersja, publikacja, wydanie, SHA-256) | fakt źródłowy |
| `pog.zones[].geometry_geojson` | 4 | Mapa 4 — strefy w wybranym trybie tematycznym | wynik obliczenia |
| `pog.zones[].area_sqm` | 4 | Tabela 4.2 — pole przecięcia [m²] | wynik obliczenia |
| `pog.zones[].area_pct` | 4 | Tabela 4.2 — udział w działce [%] | wynik obliczenia |
| `pog.zones[].source.*` | 9 | Tabela 4.2 — kolumna „źródło”; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `pog.zones[].gml_url_verified` | 4 | Tabela 4.2 — decyduje o klikalności odnośnika GML | metadane |
| `pog.zones[].primary_profile[].*` | 4 | Tabela 4.3 — profil podstawowy (kod, etykieta, słownik) | fakt źródłowy |
| `pog.zones[].additional_profiles[].*` | 4 | Tabela 4.3 — profile dodatkowe | fakt źródłowy |
| `pog.zones[].max_*` | 4 | Tabela 4.3 — parametry z jednostkami (bez uśredniania stref) | fakt źródłowy |
| `pog.zones[].min_*` | 4 | Tabela 4.3 — parametry z jednostkami (bez uśredniania stref) | fakt źródłowy |
| `pog.zones[].*` | 4 | Tabela 4.2 — strefa (ID, symbol, rodzaj, etykieta, wersja obiektu, GML) | fakt źródłowy |
| `pog.topological_slivers[].*` | 4 | Nota pod tabelą 4.2 — liczba, pole i udział pominiętych artefaktów styku sąsiednich stref (AU-110); okruchy nie są wierszami tabeli | wynik obliczenia |
| `pog.dominant_zone_id` | 4 | Tabela 4.2 — oznaczenie „największy udział” (pole pomocnicze) | wynik obliczenia |
| `pog.ouz[].geometry_geojson` | 4 | Mapa 4 — OUZ (wzór i obrys przerywany) | wynik obliczenia |
| `pog.ouz[].area_*` | 4 | Tabela 4.4 — OUZ: pole [m²] i udział [%] | wynik obliczenia |
| `pog.ouz[].touches_boundary` | 4 | Tabela 4.4 — OUZ: styk granicy | wynik obliczenia |
| `pog.ouz[].source.*` | 9 | Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `pog.ouz[].*` | 4 | Tabela 4.4 — OUZ: ID, symbol, etykieta, wersja obiektu | fakt źródłowy |
| `pog.downtown_areas[].geometry_geojson` | 4 | Mapa 4 — OZS (wzór i obrys kropkowany) | wynik obliczenia |
| `pog.downtown_areas[].area_*` | 4 | Tabela 4.5 — OZS: pole [m²] i udział [%] | wynik obliczenia |
| `pog.downtown_areas[].touches_boundary` | 4 | Tabela 4.5 — OZS: styk granicy | wynik obliczenia |
| `pog.downtown_areas[].source.*` | 9 | Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `pog.downtown_areas[].*` | 4 | Tabela 4.5 — OZS: ID, symbol, etykieta, wersja obiektu | fakt źródłowy |
| `pog.social_infrastructure_standard_areas[].geometry_geojson` | 4 | Mapa 4 — OSDIS (wzór i obrys kreska-kropka) | wynik obliczenia |
| `pog.social_infrastructure_standard_areas[].area_*` | 4 | Tabela 4.6 — OSDIS: pole [m²] i udział [%] | wynik obliczenia |
| `pog.social_infrastructure_standard_areas[].touches_boundary` | 4 | Tabela 4.6 — OSDIS: styk granicy | wynik obliczenia |
| `pog.social_infrastructure_standard_areas[].source.*` | 9 | Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `pog.social_infrastructure_standard_areas[].*` | 4 | Tabela 4.6 — OSDIS: ID, symbol, etykieta, wersja obiektu | fakt źródłowy |
| `pog.in_ouz` | 4 | Tabela 4.4 — decyzja „działka w OUZ” wg jawnych progów | wynik obliczenia |
| `pog.ouz_intersection_*` | 4 | Tabela 4.4 — łączne pole [m²] i udział [%] OUZ | wynik obliczenia |
| `pog.touches_ouz_boundary` | 4 | Tabela 4.4 — styk z granicą OUZ | wynik obliczenia |
| `pog.in_downtown_area` | 4 | Tabela 4.5 — decyzja „działka w OZS” | wynik obliczenia |
| `pog.area_ratio` | 4 | Tabela 4.1 — udział strefy dominującej (pole zgodności v1) | wynik obliczenia |
| `pog.planning_zone` | 4 | Tabela 4.1 — strefa dominująca (pole zgodności v1) | fakt źródłowy |
| `pog.zone_type` | 4 | Tabela 4.1 — strefa dominująca (pole zgodności v1) | fakt źródłowy |
| `pog.manual_review_required` | 8 | Tabela 4.1 — plakietka weryfikacji; macierz 8.1 | metadane |
| `pog.compatibility_assessment.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `pog.compatibility_assessment.*` | 4 | Tabela 4.9 — relacja MPZP–POG: wynik, reguła, stan prawny, pary stref, źródła (analiza informacyjna) | wynik obliczenia |
| `pog.presentation_style.*` | 4 | Mapa 4 — legenda i wersja stylu POG (zamrożone) | metadane |
| `pog.source.*` | 9 | Tabela 4.1 — pewność; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `pog.*` | 4 | Tabela 4.1 — status prawny, zakres danych, aktualność, uchwała | fakt źródłowy |
| `risks[].geometry_geojson` | 5 | Mapa 5 — obiekty ISOK/GDOŚ (zamrożone, przycięte do kadru) | fakt źródłowy |
| `risks[].intersection_*` | 5 | Tabele 5.1/5.2 — pole [m²] i udział [%] przecięcia | wynik obliczenia |
| `risks[].touches_boundary` | 5 | Tabele 5.1/5.2 — styk granicy | wynik obliczenia |
| `risks[].distance_m` | 5 | Tabele 5.1/5.2 — odległość od poligonu działki w EPSG:2180 | wynik obliczenia |
| `risks[].proximity_status` | 5 | Tabele 5.1/5.2 — przecięcie albo najbliższy obiekt w promieniu | wynik obliczenia |
| `risks[].description` | 5 | Tabele 5.1/5.2 — opis prezentacyjny (pochodny z pól strukturalnych) | metadane |
| `risks[].source.*` | 9 | Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `risks[].*` | 5 | Tabele 5.1/5.2 — klasa, okres powtarzalności, poziom, forma ochrony, nazwa, ID, ostrzeżenia | fakt źródłowy |
| `risk_sections[].schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `risk_sections[].source.*` | 9 | Tabela 5.x — źródło sekcji; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `risk_sections[].union_*` | 5 | Tabela 5.x — łączne pokrycie (suma mnogościowa) | wynik obliczenia |
| `risk_sections[].proximities[].*` | 5 | Tabela 5.x — wynik per klasa Q10/Q100/Q500 albo warstwa GDOŚ: status, odległość i promień | wynik obliczenia |
| `risk_sections[].nearest_distance_m` | 5 | Tabela 5.x — najmniejsza odległość od poligonu działki w sekcji | wynik obliczenia |
| `risk_sections[].preliminary_assessment.*` | 5 | Nota Tabeli 5.1 — stan kontraktu wstępnej oceny WORP; bez wyliczania przed potwierdzeniem | metadane |
| `risk_sections[].*` | 5 | Tabela 5.x — status sekcji, relacja, liczność obiektów, powód, ostrzeżenia; macierz 8.1 | wynik obliczenia |
| `terrain.elevation_method` | 6 | Tabela 6.1 — nadrzędny produkt wysokościowy WCS lub usługa zastępcza | metadane |
| `terrain.elevation_note` | 6 | Nota tabeli 6.1 — siatka, produkty i układy wysokości | metadane |
| `terrain.crosscheck.*` | 6 | Kontrola krzyżowa w snapshocie; ostrzeżenie NMT_CROSSCHECK_DIFF powyżej 0,5 m; jeden zakres w tabeli 6.1 | metadane |
| `terrain.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `terrain.relief.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `terrain.relief.profile.line_geojson` | 6 | *pominięte:* linia profilu opisana współrzędnymi początku i końca w EPSG:2180 (Tabela 6.4) | metadane |
| `terrain.source.*` | 9 | Tabela 6.1 — źródło; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `terrain.relief.source.*` | 9 | Tabela 6.5 — źródło rastra; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `terrain.relief.raster.*` | 6 | Tabela 6.5 — okno rastra WCS, NoData, środowisko | metadane |
| `terrain.relief.profile.*` | 6 | Tabela 6.4 i wykres — profil wysokościowy | wynik obliczenia |
| `terrain.relief.sunlight.assumptions[]` | 6 | Nota pod tabelą 6.6 — założenia modelu nasłonecznienia | metadane |
| `terrain.relief.sunlight.relation_note` | 6 | Nota pod tabelą 6.6 — relacja do modelu BK-805 | metadane |
| `terrain.relief.sunlight.model_version` | 9 | Tabela 6.6 i 9.3 — wersja modelu nasłonecznienia | metadane |
| `terrain.relief.sunlight.*` | 6 | Tabela 6.6 — godziny bezpośredniego Słońca na dobę w 4 datach (średnia, minimum, maksimum po pikselach), szerokość, próbka, status | przybliżenie |
| `terrain.relief.earthworks.assumptions[]` | 6 | Nota pod tabelą 6.7 — założenia obliczenia objętości | metadane |
| `terrain.relief.earthworks.model_version` | 9 | Tabela 6.7 i 9.3 — wersja metody objętości | metadane |
| `terrain.relief.earthworks.method` | 6 | Nota pod tabelą 6.7 — metoda objętości | metadane |
| `terrain.relief.earthworks.*` | 6 | Tabela 6.7 — wykop, nasyp i bilans [m³] dla wyrównania do poziomu i płaszczyzny, pole zmierzonych pikseli, status | przybliżenie |
| `terrain.relief.*` | 6 | Tabele 6.2–6.3 — spadek, klasy nachylenia, ekspozycja | wynik obliczenia |
| `terrain.*` | 6 | Tabela 6.1 — Hmin, Hmax, deniwelacja, siatka, status | wynik obliczenia |
| `road_context.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `road_context.nearest.road_geojson` | 7 | *pominięte:* oś jezdni jest w warstwie layers/road_context.geojson pakietu audytowego; PDF podaje odległość w tabeli 7.3 (mapy raportu nie mają warstwy dróg) | wynik obliczenia |
| `road_context.nearest.link_geojson` | 7 | *pominięte:* najkrótszy odcinek działka → oś jezdni jest w warstwie layers/road_context.geojson pakietu audytowego | wynik obliczenia |
| `road_context.nearest.distance_m` | 7 | Tabela 7.3 — odległość od poligonu działki do osi jezdni [m] (EPSG:2180) | wynik obliczenia |
| `road_context.nearest.relation` | 7 | Tabela 7.3 — relacja geometryczna (przecina, styka się, poza działką) | wynik obliczenia |
| `road_context.nearest.*` | 7 | Tabela 7.3 — kategoria, klasa, numer, ulica, nawierzchnia, położenie ze źródła | fakt źródłowy |
| `road_context.source.*` | 9 | Tabela 7.3 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `road_context.releases[].*` | 7 | Sekcja 7 — wszystkie wydania powiatowe przy granicy (powiat, etykieta, stan danych, SHA-256 paczki) | metadane |
| `road_context.release.*` | 7 | Tabela 7.3 — wydanie danych: powiat, stan danych, import, SHA-256 paczki | metadane |
| `road_context.interpretation_note` | 7 | Uwaga interpretacyjna pod nagłówkiem „Transport i dostęp do drogi” i w sekcji 10 | metadane |
| `road_context.*` | 7 | Tabela 7.3 — status, promień i metadane wyszukiwania, liczba osi w kontakcie z działką | wynik obliczenia |
| `land_cover.schema_version` | 9 | Tabela 9.3 — wersja kontraktu pokrycia terenu | metadane |
| `land_cover.features_geojson[]` | 5 | Geometrie w mapie 5 i layers/land_cover.geojson w ZIP. | wynik obliczenia |
| `land_cover.forest.geometry_geojson` | 5 | Las w mapie 5 i layers/forest_context.geojson w ZIP. | wynik obliczenia |
| `land_cover.forest.buffers[].geometry_geojson` | 5 | Orientacyjne bufory w mapie 5 i layers/forest_context.geojson. | przybliżenie |
| `land_cover.releases[].*` | 5 | Sekcja 5 — wszystkie wydania powiatowe przy granicy (powiat, etykieta, stan danych, SHA-256 paczki) | metadane |
| `land_cover.source.*` | 9 | Sekcja 5 — źródło BDOT10k i stan danych | fakt źródłowy |
| `land_cover.*` | 5 | Sekcja 5 — udziały na działce i w 200 m, las i bufory orientacyjne | wynik obliczenia |
| `neighbour_buildings.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `neighbour_buildings.buildings[].geometry_geojson` | 7 | *pominięte:* obrysy budynków są w warstwie layers/neighbour_buildings.geojson pakietu audytowego; PDF podaje tabelę 7.5 (mapy raportu nie mają warstwy budynków) | fakt źródłowy |
| `neighbour_buildings.buildings[].distance_m` | 7 | Tabela 7.5 — odległość od działki do obrysu [m] | wynik obliczenia |
| `neighbour_buildings.buildings[].relation` | 7 | Tabela 7.5 — położenie względem działki | wynik obliczenia |
| `neighbour_buildings.buildings[].overlap_with_parcel_sqm` | 7 | Tabela 7.5 — pole części obrysu na działce (pośrednio: położenie) | wynik obliczenia |
| `neighbour_buildings.buildings[].*` | 7 | Tabela 7.5 — funkcja, kondygnacje, pole obrysu, źródło geometrii i wersja ze źródła | fakt źródłowy |
| `neighbour_buildings.on_parcel.*` | 7 | Tabela 7.4 — budynki na działce i pokrycie działki | wynik obliczenia |
| `neighbour_buildings.buffers[].*` | 7 | Tabela 7.4 — liczba, pola, udział pierścienia, odległość i wielkość obrysów w buforach | wynik obliczenia |
| `neighbour_buildings.source.*` | 9 | Tabela 7.4 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `neighbour_buildings.releases[].*` | 7 | Sekcja 7 — wszystkie wydania powiatowe przy granicy (powiat, etykieta, stan danych, SHA-256 paczki) | metadane |
| `neighbour_buildings.release.*` | 7 | Tabela 7.4 — wydanie danych: powiat, stan danych, SHA-256 paczki | metadane |
| `neighbour_buildings.interpretation_note` | 7 | Uwaga pod nagłówkiem „Zabudowa sąsiednia” i w sekcji 10 | metadane |
| `neighbour_buildings.*` | 7 | Tabele 7.4–7.5 — status, definicja pierścienia, bufory, pole działki i liczba kandydatów | wynik obliczenia |
| `power_lines.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `power_lines.lines[].geometry_geojson` | 7 | Mapa 5 (oś linii w promieniu wyszukiwania) i layers/power_lines.geojson w ZIP | fakt źródłowy |
| `power_lines.lines[].distance_m` | 7 | Tabela 7.7 — odległość od poligonu działki do osi linii [m] (EPSG:2180) | wynik obliczenia |
| `power_lines.lines[].relation` | 7 | Tabela 7.7 — położenie osi względem działki | wynik obliczenia |
| `power_lines.lines[].indicative_strip_half_width_m` | 7 | Tabela 7.7 — orientacyjna półszerokość pasa od osi dla klasy napięcia (przybliżenie, nie uzgodnienie z operatorem) | przybliżenie |
| `power_lines.lines[].within_indicative_strip` | 7 | Tabela 7.7 — czy działka leży w orientacyjnym pasie (przybliżenie) | przybliżenie |
| `power_lines.lines[].*` | 7 | Tabela 7.7 — klasa napięcia, rodzaj, kategoria istnienia, długość w promieniu i wersja ze źródła | fakt źródłowy |
| `power_lines.summary.*` | 7 | Tabela 7.6 — liczba linii wg klasy, linie w kontakcie z działką, najbliższa odległość | wynik obliczenia |
| `power_lines.source.*` | 9 | Tabela 7.6 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `power_lines.releases[].*` | 7 | Sekcja 7 — wszystkie wydania powiatowe przy granicy (powiat, etykieta, stan danych, SHA-256 paczki) | metadane |
| `power_lines.release.*` | 7 | Sekcja 7 — wydanie danych: powiat, stan danych, SHA-256 paczki | metadane |
| `power_lines.interpretation_note` | 7 | Uwaga pod nagłówkiem „Linie energetyczne” i w sekcji 10 | metadane |
| `power_lines.nearest_substation.distance_m` | 7 | Sekcja 7 — najbliższa podstacja BDOT10k: odległość zaokrąglona do 10 m, tolerancja ±10 m (dane topograficzne) | przybliżenie |
| `power_lines.nearest_substation.releases[].*` | 7 | Sekcja 7 — wszystkie wydania powiatowe przy granicy (powiat, etykieta, stan danych, SHA-256 paczki) | metadane |
| `power_lines.nearest_substation.*` | 7 | Sekcja 7 — najbliższa podstacja: status, powód, promień szukania, rodzaj obiektu, zasięg i zastrzeżenie | fakt źródłowy |
| `power_lines.strip_disclaimer` | 7 | Tabela 7.6 — zastrzeżenie do orientacyjnych pasów | metadane |
| `power_lines.*` | 7 | Tabele 7.6–7.7 — status, promień i metadane wyszukiwania, pokrycie zasięgu | wynik obliczenia |
| `landslides.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `landslides.items[].geometry_geojson` | 5 | Mapa 4 (strefy w promieniu wyszukiwania) i layers/landslides.geojson w ZIP (redystrybucja dozwolona — niekomercyjne użycie, ADR-064) | fakt źródłowy |
| `landslides.items[].distance_m` | 5 | Tabela 5.6 — odległość od obrysu działki do granicy strefy [m], tylko poza pasem ±10 m, zaokrąglona do 10 m (null w pasie) | wynik obliczenia |
| `landslides.items[].relation` | 5 | Tabela 5.6 — położenie strefy względem działki: pasmo tolerancji ±10 m (bez pola i udziału przecięcia) | wynik obliczenia |
| `landslides.items[].*` | 5 | Tabela 5.6 — rodzaj, klasa aktywności i numer osuwiska w SOPO | fakt źródłowy |
| `landslides.summary.*` | 5 | Tabela 5.5 — liczby stref wg klasy, w zasięgu/pasie ±10 m i najbliższe odległości (zaokrąglone do 10 m) | wynik obliczenia |
| `landslides.communes[].*` | 5 | Uwaga pod tabelą 5.6 — gmina opracowania SOPO, rok zakończenia i aktualność terenowa | fakt źródłowy |
| `landslides.source.*` | 9 | Tabela 5.5 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `landslides.interpretation_note` | 5 | Uwaga pod nagłówkiem „Osuwiska i ruchy masowe” i w sekcji 10 | metadane |
| `landslides.*` | 5 | Tabele 5.5–5.6 — status, promień, pokrycie opracowaniem SOPO i ostrzeżenia | wynik obliczenia |
| `geology.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `geology.conditions.items[].geometry_geojson` | 5 | layers/geology_conditions.geojson w ZIP (tylko przy dozwolonej redystrybucji) | fakt źródłowy |
| `geology.conditions.items[].overlap_*` | 5 | Tabela 5.7 — pole i udział przecięcia wydzielenia z działką | wynik obliczenia |
| `geology.conditions.items[].*` | 5 | Tabela 5.7 — seria, opis obszaru, warunki budowlane i opracowanie (skala, arkusz, rok) wg źródła | fakt źródłowy |
| `geology.conditions.covered_pct` | 5 | Tytuł tabeli 5.7 — udział działki objęty wydzieleniami mapy | wynik obliczenia |
| `geology.conditions.*` | 5 | Tabela 5.7 — status części warunków budowlanych, skala mapy i przyczyna | wynik obliczenia |
| `geology.objects.items[].geometry_geojson` | 5 | Mapa 5 (punkty CBDH i CBDG) i layers/geology_objects.geojson w ZIP (tylko przy dozwolonej redystrybucji) | fakt źródłowy |
| `geology.objects.items[].distance_m` | 5 | Tabela 5.9 — odległość od obrysu działki do punktu [m] (EPSG:2180) | wynik obliczenia |
| `geology.objects.items[].*` | 5 | Tabela 5.9 — rodzaj, nazwa, głębokość obiektu, przeznaczenie, stratygrafia, rok i likwidacja wg źródła | fakt źródłowy |
| `geology.objects.summary.*` | 5 | Tabela 5.8 — liczby obiektów, najbliższe odległości i największa głębokość | wynik obliczenia |
| `geology.objects.*` | 5 | Tabele 5.8–5.9 — status części obiektów, przyczyna i obcięcie listy | wynik obliczenia |
| `geology.not_covered[]` | 5 | Uwaga pod tabelami 5.7–5.9 i sekcja 10 — zagadnienia poza zakresem sekcji | metadane |
| `geology.source.*` | 9 | Tabela 5.8 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `geology.interpretation_note` | 5 | Uwaga pod nagłówkiem „Geologia i wody podziemne” i w sekcji 10 | metadane |
| `geology.*` | 5 | Tabele 5.7–5.9 — status sekcji, promień, kod przyczyny i ostrzeżenia | wynik obliczenia |
| `soils.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `soils.contours[].points_hit` | 5 | Tabela 5.16 — liczba punktów próbkowania, w których wskazano kontur | wynik obliczenia |
| `soils.contours[].*` | 5 | Tabela 5.16 — kompleks, typ/podtyp, podłoże, szkieletowość, gleba organiczna, opracowanie i stan wg źródła (bez interpretacji) | fakt źródłowy |
| `soils.not_covered[]` | 5 | Uwaga pod tabelą 5.16 i sekcja 10 — zagadnienia poza zakresem sekcji (w tym klimat) | metadane |
| `soils.source.*` | 9 | Tabela 5.16 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `soils.interpretation_note` | 5 | Uwaga pod nagłówkiem „Gleby” i w sekcji 10 | metadane |
| `soils.*` | 5 | Tabela 5.16 — status sekcji, liczba sprawdzonych punktów, kod przyczyny i ostrzeżenia | wynik obliczenia |
| `special_zones.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `special_zones.cpk.items[].geometry_geojson` | 5 | Mapa 5 (obszary CPK) i layers/special_zones_cpk.geojson w ZIP (dane pochodne: przycięte do promienia) | fakt źródłowy |
| `special_zones.cpk.items[].relation` | 5 | Tabela 5.11 — położenie jako pasmo tolerancji ±10 m (within_or_near/outside) | wynik obliczenia |
| `special_zones.cpk.items[].distance_m` | 5 | Tabela 5.11 — odległość poza pasem, zaokrąglona do 10 m (nigdy 0) | wynik obliczenia |
| `special_zones.cpk.items[].*` | 5 | Tabela 5.11 — rodzaj, opis ze źródła, podstawa prawna i załączniki (warstwy WFS GUGiK) | fakt źródłowy |
| `special_zones.cpk.summary.*` | 5 | Tabela 5.10 i wiersz ustalenia — liczby obszarów wg rodzaju oraz prawo pierwokupu w pasie ±10 m | wynik obliczenia |
| `special_zones.cpk.source.*` | 9 | Tabela 5.10 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `special_zones.cpk.*` | 5 | Tabele 5.10–5.11 — status podwarstwy CPK, promień, warstwy bez odpowiedzi i ostrzeżenia | wynik obliczenia |
| `special_zones.cemeteries.items[].geometry_geojson` | 5 | Mapa 5 (cmentarze) i layers/special_zones_cemeteries.geojson w ZIP (dane pochodne: przycięte do promienia) | fakt źródłowy |
| `special_zones.cemeteries.items[].*` | 5 | Tabela 5.12 — rodzaj cmentarza (BDOT10k), położenie, odległość zaokrąglona do 10 m i stany względem progów 50 m i 300 m | wynik obliczenia |
| `special_zones.cemeteries.summary.*` | 5 | Tabela 5.10 i wiersz ustalenia — liczba cmentarzy i najgorszy stan progu | wynik obliczenia |
| `special_zones.cemeteries.releases[].*` | 5 | Sekcja 5 — wszystkie wydania powiatowe przy granicy (powiat, etykieta, stan danych, SHA-256 paczki) | metadane |
| `special_zones.cemeteries.source.*` | 9 | Tabela 5.10 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `special_zones.cemeteries.*` | 5 | Tabele 5.10 i 5.12 — status podwarstwy cmentarzy, promień, pokrycie wydaniem BDOT10k i ostrzeżenia | wynik obliczenia |
| `special_zones.spa.items[].*` | 5 | Tabela 5.13 — wpis rejestru uzdrowisk (gmina, podstawa prawna, powierzchnie stref A, B, C w ha) | fakt źródłowy |
| `special_zones.spa.source.*` | 9 | Tabela 5.10 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `special_zones.spa.*` | 5 | Tabele 5.10 i 5.13 — status podwarstwy uzdrowisk, gmina, wersja rejestru i ostrzeżenia | wynik obliczenia |
| `special_zones.closed_areas.*` | 5 | Tabela 5.10 — tereny zamknięte: stała podwarstwa no_coverage (brak publicznego źródła) | metadane |
| `special_zones.not_covered[]` | 5 | Uwaga pod tabelami 5.10–5.13 i sekcja 10 — zagadnienia poza zakresem sekcji | metadane |
| `special_zones.interpretation_note` | 5 | Uwaga pod nagłówkiem „Strefy ochronne i ograniczenia specjalne” i w sekcji 10 | metadane |
| `special_zones.*` | 5 | Tabele 5.10–5.13 — status zbiorczy, tolerancja położenia, zaokrąglenie odległości i ostrzeżenia | wynik obliczenia |
| `nuisances.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `nuisances.asbestos.items[].geometry_geojson` | 5 | Mapa 5 (azbest) i layers/nuisances_asbestos.geojson w ZIP (dane pochodne: przycięte do promienia) | fakt źródłowy |
| `nuisances.asbestos.items[].relation` | 5 | Tabela 5.15 — położenie wpisu: na działce albo w sąsiedztwie | wynik obliczenia |
| `nuisances.asbestos.items[].distance_m` | 5 | Tabela 5.15 — odległość od obrysu działki zaokrąglona do 1 m (nigdy 0) | wynik obliczenia |
| `nuisances.asbestos.items[].overlap_sqm` | 5 | Tabela 5.15 — wiersz „na działce” (pole wspólne obrysów kadastralnych) | wynik obliczenia |
| `nuisances.asbestos.items[].*` | 5 | Tabela 5.15 — rodzaj wpisu, stopień pilności i lata unieszkodliwienia ze źródła (WFS GeoAzbest) | fakt źródłowy |
| `nuisances.asbestos.summary.*` | 5 | Tabela 5.14 i wiersz ustalenia — liczby wpisów wg rodzaju i na działce | wynik obliczenia |
| `nuisances.asbestos.source.*` | 9 | Tabela 5.14 — przypis źródła; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `nuisances.asbestos.*` | 5 | Tabele 5.14–5.15 — status podsekcji azbestu, promień, gmina, liczba wpisów gminy, warstwy bez odpowiedzi i ostrzeżenia | wynik obliczenia |
| `nuisances.noise.*` | 5 | Tabela 5.14 — hałas odnotowany z klasy sekcji dodatkowych uwarunkowań (status, najwyższa klasa Lden) | wynik obliczenia |
| `nuisances.air_quality.*` | 5 | Tabela 5.14 — jakość powietrza odnotowana z klasy sekcji dodatkowych uwarunkowań (najbliższa stacja) | wynik obliczenia |
| `nuisances.nuisance_objects.*` | 5 | Tabela 5.14 — obiekty uciążliwe: stała podsekcja no_coverage (brak potwierdzonego kontraktu) | metadane |
| `nuisances.subsidence.*` | 5 | Tabela 5.14 — osiadanie terenu: stała podsekcja no_coverage (brak potwierdzonego kontraktu) | metadane |
| `nuisances.water_stagnation.*` | 5 | Tabela 5.14 — stagnacja wody: stała podsekcja no_coverage (brak potwierdzonego kontraktu) | metadane |
| `nuisances.not_covered[]` | 5 | Uwaga pod tabelami 5.14–5.15 i sekcja 10 — zagadnienia poza zakresem sekcji | metadane |
| `nuisances.interpretation_note` | 5 | Uwaga pod nagłówkiem „Zagrożenia i uciążliwości” i w sekcji 10 | metadane |
| `nuisances.*` | 5 | Tabele 5.14–5.15 — status zbiorczy, odniesienie odległości, zaokrąglenie i ostrzeżenia | wynik obliczenia |
| `heritage.schema_version` | 9 | Tabela 9.3 — wersje kontraktów | metadane |
| `heritage.objects[].geometry_geojson` | 7 | Mapa 5 (geometria Pomników Historii i UNESCO w promieniu wyszukiwania) i layers/heritage.geojson w ZIP | fakt źródłowy |
| `heritage.objects[].distance_m` | 7 | Tabela 7.9 — odległość od poligonu działki do obiektu [m] (EPSG:2180); „nie określono” dla obiektów z WMS bez geometrii | wynik obliczenia |
| `heritage.objects[].relation` | 7 | Tabela 7.9 — położenie obiektu względem działki | wynik obliczenia |
| `heritage.objects[].overlap_share` | 7 | Tabela 7.9 — udział działki objęty obiektem powierzchniowym | wynik obliczenia |
| `heritage.objects[].method` | 7 | Tabela 7.9 — sposób sprawdzenia (geometria WFS albo próbkowanie WMS) | metadane |
| `heritage.objects[].*` | 7 | Tabela 7.9 — rejestr, nazwa, identyfikator, rodzaj ochrony, rodzaj obiektu i podstawa wpisu ze źródła | fakt źródłowy |
| `heritage.summary.*` | 7 | Tabela 7.8 — liczba obiektów wg rejestru, obiekty w kontakcie z działką, najbliższa odległość | wynik obliczenia |
| `heritage.registers[].*` | 7 | Tabela 7.10 — stan sprawdzenia każdego rejestru NID (sprawdzono / usługa niedostępna) i liczba sprawdzonych punktów | wynik obliczenia |
| `heritage.source.*` | 9 | Tabela 7.8 — przypis źródła (WFS); Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `heritage.probe_source.*` | 9 | Tabela 7.10 — przypis źródła (WMS); Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `heritage.interpretation_note` | 7 | Uwaga pod nagłówkiem „Zabytki i ochrona archeologiczna” i w sekcji 10 | metadane |
| `heritage.probe_note` | 7 | Uwaga pod tabelą 7.10 — zastrzeżenie do rejestrów sprawdzanych punktowo | metadane |
| `heritage.*` | 7 | Tabele 7.8–7.10 — status, promień wyszukiwania i kod przyczyny | wynik obliczenia |
| `utilities_preview.source.*` | 9 | Tabela 7.1 — źródło; Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `utilities_preview.*` | 7 | Tabela 7.1 — pokrycie powiatu danymi GESUT w KIUT (bez geometrii sieci) | fakt źródłowy |
| `infrastructure[].network_geometry_geojson` | 7 | Mapa 1 — przebieg sieci (warstwa przybliżenia, bez wniosków obliczeniowych) | przybliżenie |
| `infrastructure[].protection_zone_geojson` | 7 | Mapa 1 — techniczna strefa bufora (przybliżenie) | przybliżenie |
| `infrastructure[].source.*` | 9 | Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `infrastructure[].*` | 7 | Tabela 7.2 — bufor [m], pole [m²], podstawa i pewność reguły, wpływ na obszar zabudowy | przybliżenie |
| `section_quality.legend` | 8 | Tabela 8.2 — legenda statusów, świeżości i kodów powodów | metadane |
| `section_quality.sections[].*` | 8 | Tabela 8.1 — macierz sekcji: status, źródło, pobranie, Stan na (data lub jawny powód braku), wydanie, weryfikacja, świeżość, powody; tabela 8.3 — wiek na dzień eksportu | metadane |
| `section_quality.*` | 8 | Tabele 8.1 i 9.3 — wersja polityki, punkt odniesienia, pochodzenie i suma kontrolna macierzy | metadane |
| `completeness.sections[].*` | 1 | Strona 1 — tabela kompletności: sekcja, stan (sprawdzono/brak/poza zakresem), podstawa ustalenia MPZP, status źródła i znacznik weryfikacji | metadane |
| `completeness.notes[]` | 1 | Strona 1 — zastrzeżenia pod tabelą kompletności (MPZP bez lokalnego wektora, status prawny POG) | metadane |
| `completeness.headline` | 1 | Strona 1 — komunikat nagłówkowy kompletności | metadane |
| `completeness.*` | 1 | Strona 1 — liczba sprawdzonych sekcji, zakres, wersja reguły i pochodzenie kompletności; tabela 9.3 — wersja reguły | metadane |
| `headline` | 1 | Strona 1 — komunikat nagłówkowy kompletności (wiersz „Kompletność analizy”) | metadane |
| `warnings[].*` | 8 | Tabela 8.4 — ostrzeżenia analizy (kody, poziom, sekcje, treść; ostrzeżenia o tej samej treści zgrupowane) | metadane |
| `sources[].*` | 9 | Tabela 9.1 — rejestr źródeł (nazwa, ID, wersja, URL, data, HTTP, SHA-256, wydanie) | fakt źródłowy |
| `access_token` | 9 | *pominięte:* sekret dostępu do API — nigdy nie jest umieszczany w dokumencie PDF | metadane |

Liczba ścieżek liści kontraktu objętych mapowaniem: 2202.
