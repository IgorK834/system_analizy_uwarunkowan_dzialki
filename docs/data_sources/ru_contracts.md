# Kontrakty usług Rejestru Urbanistycznego

## Zakres i źródło prawdy

Fixtury w `backend/tests/fixtures/ru/` zamrażają zweryfikowany 23 września
2026 r. kontrakt oficjalnych usług Rejestru Urbanistycznego:

- WMS POG 1.3.0 do podglądu i discovery;
- WFS POG 2.0.0 / GML 3.2 do importu wektorowego;
- CSW 2.0.2 do discovery metadanych;
- małą odpowiedź WFS GetFeature dla aktu Bielska-Białej (`246101`);
- wynik `DescribeFeatureType`, importowany schemat APP 3.0 i po jednej pełnej,
  nieprzyciętej próbce każdego z sześciu typów POG.

Stroną wejściową jest
`https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe`. Dokładny URL żądania,
czas pobrania UTC, SHA-256, wersja usługi, `Fees`, `AccessConstraints` i podstawa
dostępu są zapisane osobno dla każdego pliku w `manifest.json`. Runtime i CLI
nie przechowują kopii endpointów w ustawieniach: pobierają je z wpisu
`pog_app` w `docs/data_sources/catalog.yaml`.

## Kontrolowane odświeżenie poza CI

Najpierw należy pobrać kandydat do katalogu tymczasowego i przejrzeć różnicę:

```bash
python backend/scripts/fetch_ru_contracts.py \
  --output-dir /tmp/ru-contract-review --timeout 60
diff -ru backend/tests/fixtures/ru /tmp/ru-contract-review
```

Po zaakceptowaniu zmiany kontraktu to samo polecenie bez `--output-dir`
atomowo zastępuje komplet fixtur i manifest:

```bash
python backend/scripts/fetch_ru_contracts.py --timeout 60
```

Skrypt wymaga HTTP 200, XML-owego MIME, niepustej treści i przejścia parserów
kontraktowych. Najpierw waliduje cały zestaw w pamięci, a dopiero później
wykonuje `os.replace`. Błąd nie pozostawia częściowo odświeżonego korpusu.
Zwykłe testy i CI wyłącznie czytają fixtury; nie importują ani nie uruchamiają
skryptu sieciowego.

## Wynik ponownej weryfikacji 23.09.2026

Pierwsza próba odświeżenia zatrzymała się na asercji historycznego
`CountDefault=100`. Ręczny odczyt trzech GetCapabilities potwierdził zmianę
wartości domyślnej WFS na 10. Druga kontrolowana próba wykazała zmianę
przestrzeni nazw APP z `.../app/2.0` na `.../app/3.0`; stary filtr GetFeature
zwrócił HTTP 400 `Unknown namespace [app-pog]`. Po aktualizacji przestrzeni
nazw cały zestaw, w tym próbka Bielska-Białej, przeszedł walidację i został
zamrożony. Jest to jawnie przejrzana ewolucja kontraktu, a nie automatyczna
aktualizacja fixtur.

### WMS POG

- wersja `1.3.0`;
- 51 nazwanych warstw `APP.POG.*`;
- formaty GetMap zapisane w katalogu dokładnie jak w XML;
- CRS: `EPSG:2180`, `EPSG:4326`, `CRS:84`;
- `EPSG:2180` pochodzi także z dziedziczenia po warstwie nadrzędnej;
- brak deklaracji `EPSG:3857`.

Klient ma jawną tabelę osi WMS 1.3.0: `EPSG:4326` i `EPSG:2180` używają kolejności
północ,wschód (Y,X w zapisie x = wschód, y = północ), a `CRS:84` kolejności X,Y. Pierwotny wpis
`EPSG:2180 → X,Y` był błędny (zob. „Ustalenia z żywej usługi 2026-10-12” na końcu dokumentu). WMS pozostaje kanałem prezentacji i
discovery. Nie jest źródłem obliczeń powierzchni ani odległości.

### WFS POG

- wersja `2.0.0`;
- typy: `AktPlanowaniaPrzestrzennego`, `DokumentFormalny`,
  `ObszarStandardowDostepnosciInfrastrukturySpolecznej`,
  `ObszarUzupelnieniaZabudowy`, `ObszarZabudowySrodmiejskiej`,
  `StrefaPlanistyczna`;
- domyślny CRS `EPSG:2180`;
- wspierane CRS: `EPSG:2176`, `2177`, `2178`, `2179`, `2180`, `4258`, `4326`;
- format `application/gml+xml; version=3.2` i aliasy wykazane w XML;
- `CountDefault=10` w snapshotcie z 23.09.2026;
- przestrzeń nazw APP `.../schemas/app/3.0`.

Klient nie polega na wartości domyślnej. Każda strona ma jawne `count=100` i
`startIndex=0,100,...`. Import CLI dodaje filtr FES po przestrzeni nazw
identyfikatora JPT, więc nie pobiera całego zasobu krajowego. Próbka
GetFeature ma `numberMatched=1`, `numberReturned=1` i identyfikator zawierający
`246101`. Przycięcie dotyczy wyłącznie tej starszej próbki. Sześć fixtur
`wfs_pog_getfeature_{act,document,osdis,ouz,ozs,zone}.xml` zachowuje pełną
odpowiedź, w tym geometrię i relacje `xlink`. Razem ze schematami XSD służą
one do offline'owego testu mapowania wszystkich obiektów domenowych.

### CSW

Endpoint negocjuje jawnie `version=2.0.2`. Snapshot potwierdza operacje
`GetCapabilities`, `GetRecords`, `GetRecordById`, `DescribeRecord`, `GetDomain`
i `GetRepositoryItem`. Klient kontynuuje strony wyłącznie według
`SearchResults@nextRecord`.

## Warunki dostępu i status produkcyjny

Wszystkie trzy GetCapabilities deklarują:

- `Fees`: „Brak ograniczeń w publicznym dostępie”;
- `AccessConstraints`: „Brak warunków dostępu i użytkowania”.

Te pola są udokumentowaną podstawą bezpośredniego używania publicznych usług i
dlatego kanały RU w katalogu mają potwierdzony kontrakt oraz mogą przejść guard
`ensure_source_runnable`. Nie są interpretowane jako osobna licencja na
publikowanie kopii surowego zbioru. Aplikacja zachowuje atrybucję i provenance.

## Ograniczenia klienta i semantyka błędów

`OgcClient` stosuje HTTPS i allowlistę hostów, sprawdza DNS/IP przy każdym
żądaniu i przekierowaniu, nie śledzi automatycznie redirectów, ma osobne
timeouty połączenia, odczytu i całej operacji, ograniczone retry z backoff,
limity bajtów, stron, cech, głębokości XML i liczby węzłów. DTD i deklaracje
encji są odrzucane. `ExceptionReport` przy HTTP 200 jest błędem kontraktu.

Powtórzona strona, powtórzony zestaw identyfikatorów albo pusty rekord przed
zadeklarowanym końcem zwraca `complete=false`. Przekroczenie limitu zgłasza
`OgcLimitError` z niekompletnym wynikiem. Importer nie publikuje takiego
artefaktu. Każdy sukces i błąd niesie `Provenance` z identyfikatorem źródła,
czasem, URL-em, operacją, kompletnością i kodem błędu.

## Polecenia odbiorowe

```bash
cd backend
pytest tests/test_ru_contracts.py tests/test_data_sources.py tests/test_ogc_client.py -q
pytest tests/test_ogc_client.py --cov=app.modules.imports.infrastructure.ogc_client \
  --cov-report=term-missing --cov-fail-under=80
```

Scenariusz importu z URL pobranym z katalogu (wymaga sieci i bazy operatora):

```bash
cd backend
python -m app.modules.imports pog --source pog_app --dry-run \
  --act-id 246101-POG --teryt 246101
```

Dla obiektów APP 3.0 z RU status prawny pochodzi z pola `status` aktu
(kod INSPIRE, np. `legalForce`). Parametr `--legal-status` dotyczy wyłącznie
warstw lokalnych bez tego pola i przyjmuje tylko urzędowy kod statusu
(`legalForce`, `adoption`, `elaboration`, `obsolete`); inne wartości dają
`unknown` (ADR-002).

Brak potwierdzenia w dowolnym innym wpisie katalogu nadal blokuje publikację;
`--dry-run` pozostaje jawnym trybem weryfikacji takiego źródła.

## Provenance aktu i dokumentów (BK-107)

Import `pog --source pog_app` (bez `--resource`) po złożeniu aktów z WFS
pobiera metadane CSW zasobu `ru_csw` wspólnym klientem OGC i wiąże je z aktem
wyłącznie po `MD_Identifier` równym URI przestrzeni nazw aktu. Dokumenty
`DokumentFormalny` są wiązane z wersją aktu po idIIP i wersji
(`resolved | unresolved | unavailable`), a każdy rekord ma SHA-256 postaci
kanonicznej C14N. Odpowiedź CSW trafia do artefaktu ZIP importu
(`90-csw-{TERYT}.xml`). Awaria CSW daje ostrzeżenie `csw_unavailable:{TERYT}`
w wyniku importu, bez blokowania publikacji. Zasady opisuje
`docs/adr/ADR-003-pog-act-provenance-chain.md`.

Oficjalny URL GML dokładnej wersji obiektu to `GetFeature` usługi, z której
obiekt pobrano, z filtrem FES po `przestrzenNazw`, `lokalnyId` i `wersjaId`
(zweryfikowane 24 września 2026 r. dla aktu Sopotu). Identyfikator URI
`https://www.gov.pl/zagospodarowanieprzestrzenne/app/...` nie jest
rozwiązywalną kartą aktu (przekierowuje poza RU), dlatego jako „kartę”
prezentujemy rekord CSW `GetRecordById` w schemacie ISO 19139.

```bash
cd backend
pytest tests/test_pog_ru_mapping.py tests/test_pog_csw_metadata.py \
  tests/test_pog_provenance_chain.py tests/test_pog_provenance_report.py -q
```

## Ustalenia z żywej usługi 2026-10-12 (AU-105, AU-106)

Zmierzone na `rejestr-urbanistyczny.gov.pl`; decyzje: [ADR-023](../adr/ADR-023-discovery-pog-ru-wfs-budzet-zadan.md) (discovery) i
[ADR-024](../adr/ADR-024-import-pog-rownolegly-wznawianie-postep.md) (import).

- **Kolejność osi dla `EPSG:2180` to północ, wschód** — w WMS 1.3.0 (`bbox`), w WFS (`bbox=N_min,E_min,N_max,E_max,urn:ogc:def:crs:EPSG::2180`)
  i w `gml:posList` odpowiedzi. Wcześniejsze zdanie powyżej („`EPSG:2180` kolejności X,Y”) dotyczy tabeli osi klienta i okazało się błędne dla RU:
  zapytanie WMS `GetFeatureInfo` w kolejności `x,y` trafia w lustrzany punkt (dla Bielska-Białej zwróciło POG gminy Rzepin). Tabela osi w `OgcClient` (`_WMS_AXIS_ORDER`) została
  poprawiona (`EPSG:2180 → yx`); discovery POG w RU nie używa już WMS.
- **WFS zwraca jeden typ na żądanie.** `typeNames=a,b,c` daje wyłącznie pierwszy typ. **Strona ma 10 obiektów** niezależnie od `count` (sprawdzone dla 5, 10, 50, 100 i 1000), więc
  „większy `count`” nie przyspiesza importu; klient liczy `startIndex` z faktycznej liczby obiektów, a równoległość stron jest jedyną dźwignią czasu.
- `PROPERTYNAME` na `AktPlanowaniaPrzestrzennego` kończy się `InvalidParameterValue` — nie da się pominąć geometrii granicy aktu (Bielsko-Biała: 303 kB).
- `resourceId` wymaga pełnego `gml:id` **z wersją** (`PL.ZIPPZP.9995_246101-POG_1POG_20260901T095300`); bez wersji zwraca 0 obiektów. Lista kilku identyfikatorów
  potrafiła zerwać połączenie.
- RU filtruje `bbox` po **obwiedni** obiektu — wielokąt zwróconego obiektu może nie dotykać `bbox`; przynależność do działki trzeba rozstrzygać lokalnie w EPSG:2180.
- Czas strony stref (10 obiektów): ok. 2,8 s sekwencyjnie; przy 4 równoległych żądaniach ok. 1,0–1,4 s efektywnie na stronę. Zwiększenie do 12 równoległych żądań nie pomogło
  (usługa kolejkuje), więc `IMPORT_WFS_CONCURRENCY` ma limit 8 i domyślnie 4.

## Publiczne API RU jako kanał importu krajowego (ADR-026, 2026-10-13)

Kanał podstawowy importu planów ogólnych dla całego kraju to publiczne API frontendu Rejestru Urbanistycznego (zasób `ru_published` źródła `pog_app` w
[`catalog.yaml`](catalog.yaml)). To **nie jest usługa OGC** (brak GetCapabilities), więc kontrakt jest przypięty zamrożonymi odpowiedziami, nagranymi skryptem
[`backend/scripts/capture_ru_pog_national.py`](../../backend/scripts/capture_ru_pog_national.py) i zapisanymi w
[`backend/tests/fixtures/ru_national/`](../../backend/tests/fixtures/ru_national/) (`manifest.json`: adres, czas pobrania UTC, SHA-256, rozmiar i nagłówki każdego pliku).
Testy i CI czytają te pliki i nie wykonują żądań sieciowych.

| Operacja | Żądanie | Odpowiedź |
|---|---|---|
| Wykaz bieżących wersji aktów POG | `POST /api/public/published/query` z ciałem `{"page": {"number": N, "size": 100, "sort": {...}}, "criteria": {"publishedActVersions": "CURRENT", "planTypeList": ["MUNICIPAL_GENERAL_PLAN"], "plansGroup": "MUNICIPAL_GENERAL_PLAN", ...}}` | JSON: `publishedActs[]` (`publishedActId`, `tercCode`, `commune`, `district`, `voivodeship`, `title`, `spatialPlanningActStatus`, `publishDate`, `validFrom`, `validTo`, `planType`) i `pageInfo` (`totalElements`, `totalPages`). Strony po **100** wierszy; 2026-10-13: **465 aktów w 462 gminach** (327 „prawnie wiążący lub realizowany”, 113 „w opracowaniu”, 25 „w trakcie przyjmowania”), 5 stron. |
| Plik GML całego aktu | `GET /api/public/published/{publishedActId}/download` (`HEAD` zwraca `content-length` bez pobierania) | Cały akt (granica, strefy, OUZ, OZS, OSDIS, dokumenty formalne) w jednym pliku GML, `content-type: application/octet-stream`, `content-disposition: attachment; filename="<identyfikator aktu>_<znacznik wersji>.gml"`. |

Ustalenia (zmierzone na żywej usłudze 2026-10-13):

- **`publishedActId` to identyfikator wersji aktu w katalogu RU i zmienia się przy każdej nowej wersji** — import przyrostowy używa go jako tokenu: akt z tym samym tokenem w rejestrze jest pomijany bez pobierania,
  nowy token z tą samą treścią pliku (`content_hash`) tylko aktualizuje token w miejscu, a nowa treść tworzy nową wersję i nowy numer stanu krajowego.
- **Układ współrzędnych pliku to PL-2000 strefy gminy** (EPSG:2176, 2177, 2178 lub 2179; Jejkowice → 2177, Sejny → 2179, Barczewo → 2178), nie EPSG:2180. Kolejność osi w `gml:posList` jest **północ, wschód**
  (jak w usługach OGC RU). Czytnik przelicza do EPSG:2180 z kolejnością osi odczytaną z rejestru EPSG (pyproj `axis_info`) i dopuszcza wyłącznie `{2176–2180, 4258, 4326, 3857}`; nieznany układ odrzuca akt.
- **Przestrzeń nazw APP bywa 2.0 albo 3.0** zależnie od aktu (pliki z 2026-10-13: 1152, 1735, 1894, 295 używają 2.0); czytnik przyjmuje obie. Numer uchwały bywa odwołaniem do Dziennika Urzędowego, nie samym numerem.
- **Część plików zaczyna się od BOM UTF-8** (Jejkowice, `publishedActId` 1152, 565 596 B). Sprawdzenie „czy to XML” musi je ignorować — pierwszy przebieg próbny odrzucił ten akt kodem `not_xml`, poprawione i objęte testem.
- **Limit żądań:** RU odpowiada HTTP 429 powyżej kilku żądań na sekundę (przy pętli stron wykazu bez przerw). Klient rozstawia żądania (`RU_PUBLISHED_MIN_INTERVAL_SECONDS` = 1,2 s, wspólny rozstawiacz dla wszystkich wątków),
  ponawia 429 z narastającym odczekaniem i po wyczerpaniu zgłasza `rate_limited`. Przebieg próbny 28 gmin (30 aktów) wykonał 35 żądań w 154 s bez ani jednego 429.
- **Tylko HTTPS i host `rejestr-urbanistyczny.gov.pl`** (przekierowania nie są śledzone), limit rozmiaru pliku `RU_PUBLISHED_MAX_GML_BYTES` (160 MB) i węzłów XML (`POG_NATIONAL_XML_MAX_NODES`); pobrany plik jest niezaufany —
  parser odrzuca DTD i encje zewnętrzne (XXE) i nie wykonuje żadnego kodu z pliku.
- **Wykaz nie zawiera wszystkich gmin:** Warszawa (146501) i Kraków (126101) nie mają bieżącego aktu POG w wykazie RU z 2026-10-13 — to „brak aktu w wykazie RU”, nie dowód braku planu w gminie
  (stan `no_act_in_ru` w `GET /api/v1/coverage/pog/commune/{terc}`).
- **Wycofanie aktu** wynika wyłącznie z nieobecności tokenu w *kompletnym* wykazie (`totalElements` zgodne z liczbą wierszy, wszystkie strony, brak powtórzonych identyfikatorów). Niekompletny wykaz nie wycofuje niczego,
  a wycofanie więcej aktów niż większa z wartości 5 i 10% aktów z tokenem RU wymaga `--allow-mass-withdrawal` (przy 465 aktach: ponad 46 naraz).

WFS (`ru_wfs`) zostaje zapasem: strony po 10 obiektów, jeden typ na żądanie (zob. wyżej) — import największej gminy tą drogą trwałby godziny i bywa blokowany limitem 5 000 obiektów typu.

## Strażnik schematu RU/APP — pomiar 2026-11-24 (MP-15)

Ręczne uruchomienie `scripts/check_ru_schema_drift.py --pog` na żywej usłudze (5 żądań GET, TLS zweryfikowany, w obrazie `dzialki-backend-test`): kod wyjścia 0, brak różnic względem zamrożonych kopii.
`app-mpzp` oferuje nadal 3 typy (`AktPlanowaniaPrzestrzennego`, `DokumentFormalny`, `RysunekAktuPlanowaniaPrzestrzennego`), `app-pog` — 6; wszystkie w przestrzeni nazw
`https://www.gov.pl/static/zagospodarowanieprzestrzenne/schemas/app/3.0`. Typy pochodne `WydzieleniePlanistyczne`/`Regulacja` w schemacie (22 typy złożone) to wyłącznie obiekty POG:
`StrefaPlanistyczna`, `ObszarZabudowySrodmiejskiej`, `ObszarUzupelnieniaZabudowy`, `ObszarStandardowDostepnosciInfrastrukturySpolecznej`. Dane wydzieleń/parametrów stref MPZP nadal nie są oferowane.
Polecenie, kody wyjścia i rekomendowana częstotliwość (tygodniowo): [operacje importów](../operations/imports.md#strażnik-schematu-ruapp-mp-15).

## Uszkodzony rekord w odpowiedzi RU (2026-11-25)

Zapytanie `GetFeature` o akty MPZP w obszarze działki `146510_8.0309.1/4` (Warszawa) zwraca HTTP 400 `Invalid request`
dla każdej strony, która zawiera pierwszy z czterech pasujących rekordów; `resultType=hits` działa (`numberMatched=4`), a rekordy
o `startIndex` 1–3 czytane pojedynczo (`count=1`) są poprawne. To błąd danych po stronie RU, nie zapytania. Adapter
(`RuMpzpActsAdapter`) po niepowodzeniu zapytania o `bbox` czyta rekordy pojedynczo (najwyżej 25), pomija nieczytelne i zwraca
czytelne akty z `complete=false` oraz kodami `MPZP_RU_RECORD_UNREADABLE` i `MPZP_RU_PARTIAL_RESPONSE` — wynik nigdy nie udaje
pełnej listy ani „braku aktów”. Gdy nie da się odczytać żadnego rekordu, zgłaszany jest pierwotny błąd. Sprawdzone na żywej usłudze
2026-11-25: dla tej działki odczytano 3 akty (plac Grzybowski, Ściana Wschodnia – część C w opracowaniu, zmiana planu w rejonie
Pałacu Kultury). Test: `tests/test_ru_mpzp_acts.py::test_unreadable_record_is_skipped_by_reading_records_one_by_one`.

Ponownie 2026-12-27, działka `026401_1.0046.1124` (Wrocław): `numberMatched=13`, rekord `startIndex=11` zwraca HTTP 400
`Invalid request` także jako GML 3.1.1, w EPSG:4326 i bez `srsName`; pozostałe 12 czyta się poprawnie. Odrzuca serwer, nie
nasz kontrakt. Wykaz publiczny MPZP z `parcelIdentifier` tej działki nie zwraca żadnego aktu (to nie dowodzi, czym jest
nieczytelny rekord).

## Wykaz opublikowanych aktów MPZP (zweryfikowane 2026-12-06)

Ten sam endpoint co wykaz POG (`POST /api/public/published/query`) przyjmuje `"planTypeList": ["LOCAL_SPATIAL_DEVELOPMENT_PLAN"], "plansGroup":
"LOCAL_SPATIAL_DEVELOPMENT_PLAN"` (pusta lista typów z `plansGroup: null` daje błąd `code 3000`). Odpowiedź ma te same pola co dla POG (`publishedActId`,
`tercCode`, `commune`, `spatialPlanningActStatus`, `publishDate`, `validFrom`, `validTo`, `planType`, `levelDescription`, `planTypeDescription`) i `pageInfo`
z `totalUnfilteredElements`. 2026-12-06: `totalElements` 18 526 (bieżące wersje), `totalUnfilteredElements` 19 881, 186 stron po 100; **1 042 gminy**.
Statusy na pierwszej stronie: „prawnie wiążący lub realizowany”, „w opracowaniu”, „w trakcie przyjmowania”, „nieaktualny”. Miasta z dzielnicami/delegaturami
publikują pod kodem miasta (`146501`, `126101`, `106101`, `306401`, `026401`), nie dzielnicy. Wykaz czytany rosnąco po `publishDate`, żeby akt opublikowany w
trakcie odczytu trafił na koniec, a nie przesuwał stron.

Tego samego dnia zapytania `GetFeature` usługi WFS `app-mpzp` bez filtra i z filtrem przestrzeni nazw kończyły się HTTP 504 po 60 s (bramka), a
`GetCapabilities` działało — wykaz JSON jest więc także zapasowym źródłem „czy gmina zasila RU”, gdy WFS nie odpowiada.


## Strona aktu RU i szukanie uchwały po numerze (Task 28.10, ADR-070, zmierzone 2026-12-22)

Pytanie: czy RU ma publiczną „stronę aktu” z numerem uchwały, którą można odpytać po numerze, gdy KIMPZP podaje numer bez linku? **Nie.** Kontrakt,
na którym działa szukanie (`ru_by_number`), składa się z dwóch publicznych wywołań `ru_published`:

| Wywołanie | Co zawiera | Czego brakuje |
|---|---|---|
| `POST …/api/public/published/query` (kryteria: `tercCodeList`, `planTypeList:["LOCAL_SPATIAL_DEVELOPMENT_PLAN"]`, `plansGroup`, `publishedActVersions`, `size` ≤ 100; opcjonalnie `parcelIdentifier`) | `publishedActId`, `tercCode`, `commune`, `title`, `spatialPlanningActStatus`, `publishDate`, `validFrom`, `validTo` | **numeru uchwały**; swobodne `query` szuka po nazwie gminy, nie po numerze (0 trafień dla numerów) |
| `GET …/api/public/published/{publishedActId}/download` | GML całego aktu (APP 3.0, w starszych aktach przestrzeń 2.0), w tym `DokumentFormalny` | jest ciężki (do kilkudziesięciu KB na akt, 2,25 MB dla 168 aktów Legnicy), bez filtra po numerze |

Numer uchwały jest więc tylko w `DokumentFormalny` w GML aktu: tytuł („UCHWAŁA NR XXVIII/139/2026 … z dnia 31 marca 2026 r.”), `numerIdentyfikacyjny`
(często odwołanie do dziennika urzędowego, nie numer uchwały), `lacze` (adres pliku), `dziennikUrzedowy` i relacje do aktu (`uchwala`, `przystapienie`,
`zmienia`, `uchyla`, `uniewaznia`). Szukanie po numerze to dlatego **skan dokumentów aktów gminy** z kolejnością od najbardziej prawdopodobnych, limitem
pobrań (`RU_RESOLUTION_LOOKUP_MAX_DOWNLOADS`, 12) i budżetem czasu (45 s), z pamięcią podręczną wykazu i dokumentów w procesie.

Ustalenia, na których opiera się reguła:

* **Rola relacji ma znaczenie.** Ten sam numer występuje jako dokument `uchyla` w innym akcie (Legnica XLI/366/09: akt 22612 uchwala, akt 22651 uchyla) —
  dopasowaniem jest tylko `uchwala` (rola `adopting`) i `zmienia` (`amending`); `przystapienie`, `uchyla`, `uniewaznia` nie są dopasowaniem.
* **`lacze` nie zawsze jest plikiem.** Adres `https://rejestr-urbanistyczny.gov.pl/repository/<uuid>` zwraca powłokę aplikacji Angular (HTML, 22 530 B,
  `text/html`), a nie dokument. Sam dokument pobiera się z publicznego API repozytorium (niżej, „Dokument z repozytorium RU”). Próba z 2026-12-22 zgadywała
  `/api/public/repository/…` (HTTP 500) — właściwa ścieżka to `repo/document`. Jeden `DokumentFormalny` ma zwykle kilka `lacze`: w korpusie trzech gmin
  wszystkie 117 dokumentów uchwalających miało obok strony repozytorium plik gminy; tylko repozytorium miało 6 dokumentów (wszystkie `przystapienie`).
* **`parcelIdentifier` jest tylko podpowiedzią kolejności.** RU odpytuje ULDK po stronie serwera i bywa, że zwraca `{"code":1024,…}` — błąd traktowany jako brak
  podpowiedzi, nie jako brak aktu.
* **Gdy RU nie ma aktu gminy**, wykaz jest pusty (`totalElements = 0`, `totalUnfilteredElements` może być > 0): `no_coverage`, nie „brak planu”. Pisz (281603)
  ma w RU jeden akt MPZP (Wąglik, 2014) — uchwały XXI/232/20 tam nie ma (`no_match` po pełnym przeglądzie, z komunikatem, że to nie dowód braku planu).
* **Limit żądań:** powyżej kilku żądań na sekundę RU odpowiada 429; klient rozstawia żądania (1,2 s) i traktuje 429/5xx/timeout jako `unavailable`.

Zamrożone odpowiedzi: `backend/tests/fixtures/ru_resolution_lookup/` (Czarny Bór 022104 — 9 aktów, Pisz 281603 — 1, Legnica 026201 — 168; manifest z SHA-256,
adresem i rozmiarem każdego pliku; nagrane 2026-12-22 przez `backend/scripts/capture_ru_resolution_lookup.py`, 1,5 s między żądaniami). Jedna odpowiedź
zamrożona ma status 500 (`parcel_listing.json` Czarnego Boru — błąd ULDK po stronie RU) i służy jako przypadek awarii. Testy: `test_ru_act_catalog.py`,
`test_mpzp_resolution_lookup.py`, `test_resolution_lookup_domain.py`; ewaluacja: `scripts/evaluate_ru_resolution_lookup.py`
(wyniki w `docs/evaluation/results/ru-resolution-lookup/`).

Kanał `gazette_by_number` (dziennik urzędowy) jest zarejestrowany, ale nie wykonuje żądań: [dzienniki_urzedowe_xml.md](dzienniki_urzedowe_xml.md) dopuszcza
pobieranie wyłącznie publicznie podlinkowanych dokumentów, bez przeglądania list, do czasu zgody wydawców (Task 28.6). Wynik: `unavailable` z kodem
`MPZP_GAZETTE_LOOKUP_NOT_PERMITTED`.

## Dokument z repozytorium RU (zmierzone 2026-12-27, ADR-077)

Pobieranie jest domyślnie wyłączone (`RU_REPOSITORY_DOWNLOAD_ENABLED=false`) do czasu akceptacji właściciela.

Ustalone z publicznie serwowanych plików JS strony `/repository/<uuid>` (moduł `repo-fe`; dla odbiorcy niezalogowanego baza to `/api/public`), potem
sprawdzone na dokumencie uchwały Legnicy XLI/366/09. Bez logowania, tokenu, ciasteczek i nagłówków przeglądarki.

| Żądanie | Odpowiedź |
|---|---|
| `GET /api/public/repo/document/{uuid}` | JSON: `identificationNumber` (numer uchwały), `name`, `documentType`, `attachments[]` (`id`, `name`, `fileType` = `PUBLIC`/`PRIVATE`/`GML`), `legalActDetails` (data uchwalenia, publikacja w dzienniku) |
| `GET /api/public/repo/document/{uuid}/attachment/{id}/download` | plik (`application/octet-stream`, `content-disposition` z nazwą); Legnica: `XLI_366_09.pdf`, 746 316 B, SHA-256 identyczny z plikiem gminy na `mapy.legnica.eu` |

* `GET …/repo/document/{uuid}/download?fileType=PUBLIC` to wariant dla plików GML i dla tej uchwały daje HTTP 500 (`code 5000`) — nie jest używany.
* **To nie jest udokumentowany kontrakt** (jak `published/query`, ADR-026): może się zmienić bez zapowiedzi; wtedy wynik to komunikat z powodem i adresem strony.
* **Warunki:** `robots.txt` nie istnieje (serwer zwraca powłokę). Strona gov.pl i „instrukcja dla obywatela” mówią, że Rejestr jest bezpłatny, dokumenty
  z repozytorium można pobrać, a dane usług sieciowych ponownie używać; **regulaminu API ani zapisu o pobieraniu automatycznym nie znaleziono** (ani zgody,
  ani zakazu). Odpowiedzi pozostają `derived_only` — do repozytorium kodu nie trafiają.
* **Dziennik urzędowy:** opis dokumentu podaje dla tej uchwały pozycję Dz. Urz. Woj. Dolnośląskiego 2009 nr 137 poz. 2783 i odnośnik do BIP gminy (RTF),
  nie bezpośredni adres w dzienniku. Kanał dziennika pozostaje niewykonywany.
