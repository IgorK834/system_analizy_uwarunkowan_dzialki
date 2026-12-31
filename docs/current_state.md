# Stan początkowy projektu — BK-001

Data audytu: **2026-09-23**. Baseline rozwoju w `main` to commit
`8418bddc73bc76f590e021af122262f0a44bcaa4` (dodanie `backlog.md`).
Wskazany w zadaniu wcześniejszy punkt odniesienia backlogu to
`64ca3e85ab74ae811280fda01e485e89cdf4f29e`. Różnica między tymi
commitami to wyłącznie `backlog.md`; żaden z nich nie zawiera lokalnych zmian
wymienionych niżej. SHA identyfikuje kod, nie stan usług zewnętrznych ani
lokalnej bazy danych.

## Granica między commitem a drzewem roboczym

Na wejściu do BK-001 `git status --short` wskazywał dwie zmiany śledzone:
`backend/tests/fixtures/source_contracts/README.md` i
`docs/data_sources/catalog.yaml`, oraz nieśledzone:
`backend/_imp.py`, `docs/data_sources/ru_contracts.md`, `docs/progress/`.
Lokalny ignorowany `.env` był obecny. Żadnemu z tych plików ani ich zawartości
nie przypisujemy statusu commita `8418bdd`. Nie były modyfikowane ani usuwane
przez BK-001. Aktualny stan roboczy zawiera ponadto zmiany BK-001 opisane w
tym dokumencie i katalogu `docs/evaluation/results/baseline/`.

Szczególnie istotny jest katalog źródeł: w **commicie** GDOŚ, ISOK i NMT mają
status `research`, a w zastanych zmianach roboczych ich wpisy zostały zmienione
na `production` i dodano m.in. podglądowe WMS POG/KIUT. Poniższa tabela
dotyczy wyłącznie commita `8418bdd`, a nie niezacommitowanego katalogu.

## Architektura i działający przepływ

System jest jednym wdrożeniem Compose: Next.js 16/React 19 z MapLibre,
FastAPI i PostgreSQL 16/PostGIS 3.4. Backend zachowuje starszą ścieżkę
`router → services → ORM` obok stopniowo rozwijanych modułów `app/modules`
(`location`, `documents`, `imports`, `planning` itd.). Granice nowych modułów
opisuje i sprawdza [ADR-001](adr/ADR-001-modular-monolith.md); obecność
szkieletu modułu nie oznacza ukończenia jego funkcji. Alembic ma migracje
`001`–`030` (027–030: symbol strefy, warunki wartości, cache i rejestr zużycia modelu językowego). Importy przestrzenne mają model źródeł, artefaktów i aktywnego
`data_release`, lecz utworzenie tabel nie dowodzi, że baza jest zasilona.

1. `POST /analyze` przyjmuje `map`, `address` z wybraną sugestią albo
   `parcel_id`. `initiation.resolve_parcel` sprowadza je do ULDK
   (`GetParcelByXY` lub `GetParcelById`); adres nie jest po cichu geokodowany
   ponownie. Osobno działa `GET /api/v1/search/addresses`.
2. Orkiestrator sprawdza cache po identyfikatorze działki. Przy odświeżeniu
   parsuje geometrię ULDK w `EPSG:2180`, oblicza pole, obwód i techniczne
   odsunięcie od granic. GeoJSON dla odpowiedzi jest w `EPSG:4326`.
3. Równolegle pobiera kontekst KIUT, ISOK, GDOŚ i NMT oraz wskaźnik pokrycia
   podglądu KIUT. ISOK i GDOŚ obliczają przecięcia przestrzenne; NMT zwraca
   wysokości minimalną, maksymalną i deniwelację. Braki i błędy sekcji mają
   statusy i provenance. Istnieje jednak błąd semantyczny KIUT: adapter może
   zamienić błąd transportu na pustą listę sieci.
4. Discovery MPZP odpytuje KIMPZP. Ścieżka korzysta z kandydatów symboli
   wywnioskowanych także z WMS GetFeatureInfo i z pobranego dokumentu MPZP
   z ekstrakcją PDF/HTML/OCR; nie ma jeszcze deterministycznego przypisania
   lokalnej geometrii wszystkich stref MPZP. To użycie WMS do discovery jest
   ograniczeniem stanu bazowego wobec docelowej zasady „WMS tylko podgląd”.
   Przy braku wektora wynik jest zapisywany jako `waiting_for_user_input`
   (`waiting_for_zone_symbol` w bazie) razem z przypiętą kopią uchwały, planem i
   kandydatami (`manual_zone_context`). `POST /analyze/resume` (od AU-005 wymaga tokenu dostępu analizy) przyjmuje ręczny
   symbol, parsuje wyłącznie przypiętą kopię (bez ponownego pobrania) i zapisuje
   wynik `partial` z nieustalonym udziałem strefy oraz flagami weryfikacji
   (BK-204, ADR-005). Symbol (do 40 znaków, także ze spacją, przecinkiem i
   plusem) jest sprowadzany do formy kanonicznej jedną regułą dla API i UI
   (`shared/zone-symbol-rules.json`, aneks PV3-04 w ADR-005).
5. POG/OUZ ma discovery, pobieranie wektorów i realne
   przecięcia. Discovery w Rejestrze Urbanistycznym idzie od AU-105 przez **WFS `app-pog`** (cztery zapytania z `bbox` kafla, budżet 6 żądań HTTP na
   analizę, cache 24 h i deduplikacja — [ADR-023](adr/ADR-023-discovery-pog-ru-wfs-budzet-zadan.md)); WMS RU służy wyłącznie podglądowi mapy. Discovery nie zastępuje geometrii analitycznej. Wewnętrzny
   `PogAnalysisResult` potrafi zachować listę stref, ale obecny `PogResult`
   przekazuje do API/bazy/UI/PDF głównie strefę dominującą. Relacja MPZP–POG
   jest informacyjną oceną `compatibility_assessment` par stref
   zidentyfikowanych przestrzennie, z jawną regułą, datą stanu prawnego i
   uzasadnieniem (BK-205, ADR-005) — nie urzędową wykładnią prawa.
6. `save_analysis` utrwala działkę, analizę, sekcje, ostrzeżenia, statusy oraz
   `SourceRecord` także dla częściowego wyniku. Odpowiedź może mieć status
   `complete`, `partial` albo wymagać uzupełnienia; od AU-104 status wynika z **kompletności sekcji** (`completeness`, `headline`, [ADR-022](adr/ADR-022-definicja-complete-i-status-naglowkowy.md)). Brak danych źródłowych nie
   jest dowodem braku ograniczenia; `null` nie oznacza zera.
7. `GET /report/{analysis_id}` odtwarza raport z **zapisanego snapshotu** przez
   Jinja2/WeasyPrint, bez ponownej analizy. ~~Opcjonalna miniatura mapy może
   pobierać bieżący OSM WMS oraz nakładki KIMPZP/KIUT~~ — domknięte w BK-501–503
   (2026-09-29): raport v2 ma 10 sekcji i tabelę mapowania pól API, pełne tabele
   stref MPZP/POG z evidence, a mapy są zamrażane przy zapisie analizy
   (`analyses.report_map_snapshot`, migracja 025, EPSG:2180, hash semantyczny) i
   renderowane lokalnie bez WMS (ADR-010,
   `docs/evaluation/results/bk-501-503-verification.md`).

8. Macierz kompletności i świeżości sekcji (BK-504, 2026-09-29): `save_analysis`
   wystawia raz `SectionQualityMatrix` (10 sekcji, status wg kontraktu źródła,
   `source_id`, `fetched_at`, wydanie, manual review, świeżość per źródło względem
   `analyzed_at`, `policy_version`, `reason_codes`, `matrix_sha256`) i zapisuje ją w
   `analyses.section_quality` (migracja `026`); API, UI, PDF i cache ją czytają.
   Reguły świeżości są w katalogu źródeł (tylko `isok`, `gdos`, `nmt`, `nmt_wcs`,
   7 dni, decyzja projektowa); pozostałe źródła mają świeżość `unknown` — nie ma
   globalnego TTL. Wiek na dzień eksportu jest osobnym ostrzeżeniem (ADR-011).
9. Pakiet audytowy (BK-505): `GET /report/{analysis_id}/audit.zip` — deterministyczny
   ZIP ze snapshotu (`analysis.json`, `sources.json`, GeoJSON EPSG:4326, README,
   `manifest.json` z SHA-256), hash paczki w nagłówku, weryfikacja offline; warstwy
   i surowe atrybuty źródeł bez zgody katalogu (`redistribution`) nie są kopiowane.

`GET /api/v1/map/preview-sources` i
`GET /api/v1/map/tiles/{mpzp|pog|kiut}/{z}/{x}/{y}.png` podają wyłącznie
podglądowe WMS z walidacją i cache kafli. Warstwy te nie służą do obliczania
przecięć ani odległości sieci. Lokalny indeks adresowy PRG/EMUiA ma import
pełny/przyrostowy i endpoint statusu, ale wymaga pierwszego zasilenia;
ograniczony fallback UUG nie zapewnia pełnych sugestii krótkich prefiksów.

## Źródła na commicie `8418bdd`

Statusy są dosłownie z `docs/data_sources/catalog.yaml` w tym commicie.
`production` opisuje deklarację katalogu, a nie zmierzoną dostępność lub
kompletność danych na danej działce. Kanał oznacza protokół źródłowy.

| ID | Status katalogu | Kanał | Rola lub ograniczenie |
| --- | --- | --- | --- |
| `uldk` | production | REST | Identyfikacja i geometria działki. |
| `emuia_uug` | production | REST | Geokodowanie/fallback adresów. |
| `prg_address_dictionary` | production | SOAP → lokalny PostGIS | Słowniki do indeksu adresowego; wymagają importu. |
| `kimpzp` | production | WMS | Discovery MPZP i podgląd, nie pełna geometria stref. |
| `egib_geometry_warsaw` | production | WFS | Pilotażowy import geometrii działek Warszawy; nie zastępuje ULDK w `/analyze`. |
| `egib` | no_redistribution | WFS | Pełne atrybuty EGiB bez prawa redystrybucji. |
| `kiut_gesut` | contract_required | WFS | Kontrakt wektorowy niepotwierdzony; odrębny od podglądu WMS. |
| `mpzp_pilot_krakow` | contract_required | WFS | Techniczny kontrakt jest w fixture, zgoda na redystrybucję niepotwierdzona. |
| `pog_app` | research | WMS w katalogu | Badawcza deklaracja POG/APP; kod obsługuje też inne ścieżki discovery/GML. |
| `gdos` | research | WFS | Adapter realnych przecięć istnieje; status katalogu nie odzwierciedla jego ścieżki runtime. |
| `isok` | research | WFS | Adapter realnych przecięć istnieje; status katalogu nie odzwierciedla jego ścieżki runtime. |
| `nmt` | research | file w katalogu | Kod używa usługi REST NMT; deklaracja katalogu jest niespójna z runtime. |
| `planned_restrictions` | placeholder | WFS | Przyszłe warstwy; brak działającej analizy. |

Katalog jest bramką dla części importów i adapterów, ale serwisy kontekstu
GDOŚ/ISOK/NMT korzystają z własnej konfiguracji. Nie należy z samego statusu
`research` w commicie wywodzić, że te serwisy nie istnieją. Zastane zmiany
katalogu wymagają osobnego przeglądu kontraktów; nie są wynikiem BK-001.

## Rzeczywiste braki względem backlogu

- Brak realnego, ręcznie zweryfikowanego korpusu działek i ilościowej oceny
  poprawności. `backend/tests/fixtures/parcels/cases.json` jest syntetyczny,
  a większość odpowiedzi zewnętrznych ma `null`; walidator sprawdza strukturę.
- Brak pełnego przekazania listy stref POG oraz rozdzielenia statusu prawnego
  od kompletności danych w kontrakcie wyniku.
- Brak domyślnego przypisania MPZP przez przecięcie lokalnej geometrii stref;
  fallback rastrowy wymaga ręcznego symbolu.
- ~~NMT nie jest osobną sekcją `AnalyzeResponse`/UI/PDF~~ — domknięte w
  BK-301/BK-302 (2026-09-28): `AnalyzeResponse.terrain` z czterema statusami,
  snapshot `analyses.terrain` (migracja 022), cache `terrain-v1.0`, panel UI,
  sekcja PDF oraz spadek/ekspozycja/profil z WCS NMT 1 m (ADR-006,
  `docs/evaluation/results/bk-301-302-verification.md`).
- KIUT/GESUT nie daje wiarygodnych odległości ani pewnego rozróżnienia błędu
  pobrania od braku sieci.
- ~~Brak trwałej macierzy jakości sekcji i pakietu audytowego~~ — domknięte w
  BK-504/BK-505 (2026-09-29, ADR-011,
  `docs/evaluation/results/bk-504-505-verification.md`). Zostaje: reguły świeżości
  dla źródeł bez publikowanej częstotliwości aktualizacji (`unknown` do czasu
  decyzji właściciela danych) i potwierdzenie wartości `redistribution` przez
  właścicieli danych.
- Brak deterministycznego przeglądarkowego E2E (BK-701). ~~Brak zamrożonego
  podkładu mapy PDF~~ — mapy PDF są zamrożone w snapshocie (BK-503); podkład
  wyłącznie jako zapisany artefakt z SHA-256, domyślnie neutralne tło.

## Wersje i powtarzalność

Obrazy zadeklarowane w repozytorium: `postgis/postgis:16-3.4`,
`python:3.13-slim`, `node:22-slim`. Nie są przypięte digestem. Backend
`requirements.txt` podaje dolne granice, m.in. FastAPI `>=0.115`, Pydantic
`>=2.9`, SQLAlchemy `>=2.0`, GeoAlchemy2 `>=0.15`, Alembic `>=1.13`,
Shapely `>=2.0`, WeasyPrint `>=62`, Jinja2 `>=3.1`; dokładny lock backendu
jest zadaniem BK-705. Frontendowy lock wskazuje Next.js `16.2.10`, React
`19.2.7`, TypeScript `5.9.3`, MapLibre `5.24.0`, Vitest `4.1.10`.

W odtworzonym obrazie baseline 2026-09-23 działały: Python 3.13.15,
PostgreSQL 16.4/PostGIS 3.4.3, Node 22.23.2 i npm 10.9.8. `pip freeze`
potwierdził m.in. FastAPI 0.141.1, Pydantic 2.13.5, SQLAlchemy 2.0.54,
GeoAlchemy2 0.20.0, Alembic 1.20.0, Shapely 2.1.2, WeasyPrint 70.0 oraz
Jinja2 3.1.6. Są to wyniki konkretnej budowy z nieprzypiętych deklaracji,
a nie gwarantowane wersje dla przyszłej reprodukcji.

`backend/pyproject.toml` przed BK-001 miał `coverage.run.source = ["tests"]`,
podczas gdy CI wymuszał `--cov=app`. BK-001 ustawia domyślne źródło na `app`
bez zmiany progu 80%. Instrukcja uruchomienia, logi, kody wyjścia, coverage
i ograniczenia aktualnego środowiska są w
[wynikach baseline](evaluation/results/baseline/README.md). Skrypt
`scripts/capture_baseline.sh` archiwizuje dokładny commit, uruchamia kroki
CI w osobnym projekcie Compose i nie kopiuje lokalnego `.env`.

## Badania ilościowe BK-601–BK-603 (2026-09-30)

- BK-601: badanie poprawności na zamrożonym korpusie (`evaluate_reference_corpus.py
  --study`): pola i statusy sekcji, rejestr 107 błędów i ograniczeń z kategorią przyczyny
  i dowodem, zamrożony manifest, determinizm. Metryki nagłówkowe są 1,0/0 pp, bo runner
  odczytuje zamrożone obserwacje; poziom pól ujawnia m.in. literał `NULL` z KIMPZP jako
  symbol strefy.
- BK-602: eksperyment centroid vs przecięcie: kontrole ręczne, dolne granice z udziałów
  korpusu (3 z 11 przypadków musi stracić strefę) i symulacja na 30 rzeczywistych
  działkach. Wynik dokładny na realnych strefach niezmierzony (RU WFS nieosiągalny).
- BK-603: korpus 21 anotowanych próbek parsera MPZP; precision 1,00, recall 0,25 (0,20 na
  zbiorze końcowym), confidence informacyjne, ale niedoszacowane.
- Ustalenia poza zakresem: odrzucenie legacy `srsName` RU w `pog_fetch` oraz `NULL` jako
  symbol strefy w `mpzp.py`.

Szczegóły: [odbiór BK-601–603](evaluation/bk-601-603-verification.md).

## Parser MPZP v3 — przygotowanie (Epic 20, 2026-10-01)

Wykonane: **PV3-03** — ewaluator wielosilnikowy (`legacy` działa, `v3` i `hybrid` zarejestrowane i
niedostępne), metryka `source_consistent` (na korpusie BK-603 legacy: 51/75 poprawnych wartości ze
spójnym źródłem; 9 z 72 wartości zgodnych z wymaganą pochodzi z innej strony), porównanie sparowane,
odtwarzanie odpowiedzi modelu (`--llm-replay`), `--live` zablokowany bez flagi, klucza i dostawcy.
**PV3-02 częściowo** — protokół anotacji, profil walidatora `final-v2`, narzędzia drugiego anotatora,
zamrożenia i logu pobrań; **korpus nie został zbudowany** (lista źródeł czeka na zatwierdzenie
właściciela, anotację muszą wykonać ludzie). **PV3-01** — spike’iem (`backend/scripts/llm_spike.py`) zmierzono 2026-10-02 model
`gemini-3.8-flash` na 10 blokach (schemat 30/30, cytaty 261/261, p95 8,3 s, ok. 0,04 USD na analizę od 2027;
wynik mechaniczny GO); **decyzja właściciela GO z 2026-10-05 wpisana w ADR-012** (z progami, warunkami i zamrożoną bramką jakości dla Task 20.17). Stan i polecenia:
[odbiór PV3-01–03](evaluation/pv3-01-03-verification.md).

## Parser MPZP v3 — fundament (PV3-04–06, 2026-10-02)

Zacommitowane w `main` (stan zweryfikowany w AU-009, 2026-10-08): **PV3-04** — wspólna reguła symbolu strefy (forma kanoniczna
NFKC + przycięcie + zwinięcie odstępów, ≤ 40 znaków, jeden plik przypadków dla backendu i UI),
tolerancyjne na odstępy dopasowanie symbolu w tekście bez scalania `MN` z `MN.1`, migracja `027`
(`analyses.resolved_zone_symbol` 20 → 50), `MPZP_RESULT_SCHEMA_VERSION` 2.2. **PV3-05** — drzewo
struktury dokumentu z warstwą normalizacji (liście dzielą znormalizowany tekst bez luk, strony
monotoniczne) i `ZoneBlock` z zakresem znaków, stronami i ścieżką. **PV3-06** — resolver zakresu strefy
(strategie 1–6 i 0) i silnik `v3` w ewaluatorze: na korpusie BK-603 `source_consistent` 88/88 (legacy
51/75), zasięg zakresu 294/294 (każdy układ 1–6 = 1,0), zanieczyszczenie `zone_section` 0/428.
**Wyniki są rozwojowe** (resolver rozwijano na tych 21 próbkach, a etykiety układów nadał asystent AI);
niezależna ocena wymaga zbioru końcowego z PV3-02. Produkcja nadal używa trybu `legacy`; przełączenie
na bloki to Task 20.14 (z podniesieniem wersji kontraktu). Stan i polecenia:
[odbiór PV3-04–06](evaluation/pv3-04-06-verification.md).

## Parser MPZP v3 — silnik wartości, warunki, pewność (PV3-07–09, 2026-10-03)

Zacommitowane w `main` (stan zweryfikowany w AU-009, 2026-10-08): **PV3-07** — jeden deterministyczny silnik wartości liczbowych
oparty o leksykon (`quantity_engine`/`quantity_lexicon`/`quantity_normalization`), współdzielony przez
aplikację i ewaluator (ewaluator nie ma już własnej normalizacji); wersja parsera `mpzp-parser/3.0-det`.
Na korpusie BK-603 (anotacje AI, wynik rozwojowy): silnik `v3` precision 1,000 (248/248), recall 0,992
(248/250; rozwojowy 89/89, końcowy 159/161), `legacy` (to, co działa na produkcji) recall 0,832, precision
1,000 — wcześniej 0,248. Poprawność **wartości** wśród znalezionych jest niższa niż detekcja (v3: 0,940;
skan symulowany 0,43 — pozostałe błędy w raporcie odbioru). **PV3-08** — wartość z warunkiem (typ dachu,
podstrefa, typ budynku, położenie) to `conditional`, nie `conflict`; pole płaskie API jest `null`, gdy nie
ma jednej wartości bezwarunkowej; warunki widać w UI, PDF i paczce audytowej (`audit-exporter/1.1.0`);
migracja `028` (JSONB `conditions`, `value_kind`). **PV3-09** — pewność jako skalibrowane
prawdopodobieństwo z cech dowodu zamiast stałych mnożników; artefakt
`backend/app/core/mpzp_confidence_calibration.json`, pasma i próg ręcznej weryfikacji z pomiaru;
na podziale `final` ECE 0,059, pasmo wysokie 0/297 błędów, niskie 23/137, pasmo średnie puste.
`MPZP_RESULT_SCHEMA_VERSION` 2.2 → 2.5 (stare snapshoty nie są trafieniem cache). Tryb zakresu
pozostaje `legacy` (Task 20.14). Stan, liczby i ograniczenia:
[odbiór PV3-07–09](evaluation/pv3-07-09-verification.md), [ADR-013](adr/ADR-013-mpzp-quantity-engine-conditions-calibration.md).

## Parser MPZP v3 — ścieżka modelu językowego (PV3-10/11, 2026-10-03/05)

Zacommitowane w `main` (stan zweryfikowany w AU-009, 2026-10-08): **PV3-10** — port `StructuredExtractionProvider` w warstwie
`application` i adapter Gemini (REST, `httpx`) w `infrastructure/llm`: stały host, HTTPS, bez przekierowań,
limity rozmiaru i czasu, ponowienia z `Retry-After`, wyłącznik awaryjny, wykrywanie innego modelu niż
skonfigurowany, brak klucza i treści żądania w logach i wyjątkach; **wyłączony domyślnie**
(`mpzp_llm_enabled=false`, klucz `SecretStr` z `GEMINI_API_KEY`), bez ruchu sieciowego. **PV3-11** — kontrakt
wyjścia (dosłowny cytat, surowa wartość, cytat zakresu, jawne „nie znaleziono”), wersjonowana instrukcja i
schemat ze skrótami w provenance, usługa jednego żądania na blok z podziałem dużych bloków bez gubienia i
dublowania cytatów oraz złote odpowiedzi dla układów 1–6. Testy offline (305), pokrycie nowych modułów
98–100%. **Nic nie zmierzono na żywo**, a złote odpowiedzi to nie nagrania modelu; ścieżka nie jest
podłączona do analizy (Task 20.12–20.14), więc zachowanie aplikacji i kontrakt API bez zmian. Stan i
ograniczenia: [odbiór PV3-10/11](evaluation/pv3-10-11-verification.md), aneks w
[ADR-012](adr/ADR-012-mpzp-llm-extraction.md).


## Parser MPZP v3 — bramki, cache i tryby parsera (PV3-12–14, 2026-10-05)

Zacommitowane w `main` (stan zweryfikowany w AU-009, 2026-10-08): **PV3-12** — weryfikator kandydatów modelu
(`planning/domain/candidate_verifier.py`) z bramkami G1–G8 względem tekstu bloku strefy; jedyna droga
wartości z modelu do wyniku; przyjęty kandydat ma status `ai_candidate` (nigdy `verified`) i
`extraction_method=llm_verified`, strona i zakres znaków pochodzą z dopasowania w bloku. **PV3-13** — tabela
`mpzp_llm_extractions` (migracja **029** po head `028`) z wyjściem modelu i skrótami wejścia (bez treści
żądania i danych użytkownika), idempotentny zapis, retencja i `python -m app.modules.planning purge-llm-cache`;
evidence parametru niesie `model_id`, `prompt_version`, `response_sha256`. **PV3-14** — `MPZP_PARSER_MODE`
(`legacy` domyślny i bajtowo bez zmian, `v3`, `hybrid_shadow`, `hybrid`), model tylko dla par bez wartości,
z konfliktem albo niskim zakresem, scalanie z pierwszeństwem rdzenia, `MPZP_LLM_UNAVAILABLE` + `partial` przy
niedostępności, ten sam potok we wznowieniu po ręcznym symbolu, sygnatura cache z trybem, wersją parsera,
promptu i modelem; silnik `hybrid` w ewaluatorze. **Nic nie zmierzono na żywo** i nie ma nagranych odpowiedzi
modelu; domyślne zachowanie się nie zmienia (tryb `legacy`, `mpzp_llm_enabled=false`). Stan, testy i
ograniczenia: [odbiór PV3-12–14](evaluation/pv3-12-14-verification.md), aneks w
[ADR-012](adr/ADR-012-mpzp-llm-extraction.md).

## Parser MPZP v3 — limity, dane, bramka jakości (PV3-15–17, 2026-10-05)

Zacommitowane w `main` (stan zweryfikowany w AU-009, 2026-10-08): **PV3-15** — limity ścieżki modelu w analizie (żądania, tokeny na
analizę/dokument/żądanie, termin propagowany od startu analizy) i między analizami (adapter
`infrastructure/llm/budget.py`: częstotliwość, współbieżność, twarde limity doby i miesiąca w rejestrze
`mpzp_llm_usage`, migracja **030**), wspólny wyłącznik awaryjny, 10 scenariuszy wstrzykiwania błędów przez
prawdziwy adapter (także w pełnej analizie na PostGIS) — zawsze wynik deterministyczny, `partial`, kod
ostrzeżenia i licznik. **PV3-16** — [ADR-014](adr/ADR-014-llm-data-handling.md): lista dozwolonych pól
żądania, redakcja sekretów w logach, skaner sekretów w CI, korpus prompt injection (14 przypadków), kill
switch plikowy; korpus ujawnił i naprawiono kwadratowy koszt rdzenia dla długiego tokenu. **PV3-17** —
**zablokowane**: brak zbioru końcowego (Task 20.2), biegu hybrydy na żywo i przeglądu ręcznego przez
człowieka; narzędzie bramki i bieg `legacy`/`v3` są w `evaluation/results/parser-v3/` (decyzja
`NOT_DECIDABLE`). Stan i ograniczenia: [odbiór PV3-15–17](evaluation/pv3-15-17-verification.md).

## Parser MPZP v3 — oznaczenie, monitoring i dokumentacja (PV3-18–20, 2026-10-05)

Zacommitowane w `main` (stan zweryfikowany w AU-009, 2026-10-08): **PV3-18** — wartość z modelu językowego jest w UI, PDF i pakiecie audytowym zawsze
oznaczona („odczyt automatyczny (model językowy), zweryfikowany z cytatem — wymaga potwierdzenia”) wraz z cytatem, stroną,
warunkami i provenance (model, wersja instrukcji, skrót odpowiedzi); wartość deterministyczna nigdy nie jest tak oznaczana;
UI ma filtr „do ręcznej weryfikacji”, a brak danych (`null`) jest różny od 0 i od braku ograniczenia; odczyt nie jest
przedstawiany jako interpretacja prawna. Pakiet audytowy `audit-exporter/1.2.0` niesie blok `model_provenance` — z odpowiedzi
modelu tylko skrót i zweryfikowany cytat, a cytat zgodnie z polem `redistribution` źródła. **PV3-19** — metryki ścieżki
(opóźnienie, tokeny, koszt szacowany, odrzucenia per bramka, cache, degradacje), komponent `components.llm` w `GET /health`
(`ok`/`degraded`/`disabled`, nigdy „failed”, bez wpływu na gotowość), przypięcie modelu i promptu (`model_pin.json`,
kontrola w czasie działania, w CI i skryptem) oraz skrypt kontroli dryfu. **PV3-20** — [runbook](operations/mpzp-llm.md) z
próbą (kontener i proces), ADR-012/ADR-014 z tabelami artefaktów i skrótów. **Nie ma** biegu `--live` na zbiorze złotym,
więc przypięta para (`gemini-3.8-flash`, `mpzp-extraction/1`) jest nieoceniona; progi alarmów to propozycja bez kalibracji na
ruchu; bramka z Task 20.17 pozostaje `NOT_DECIDABLE`, a domyślny stan to `legacy` i `mpzp_llm_enabled=false`.
Zbiór ewaluacyjny BK-603 ma anotacje asystenta AI bez niezależnego przeglądu człowieka i jest rozwojowy dla silnika v3.
Stan i ograniczenia: [odbiór PV3-18–20](evaluation/pv3-18-20-verification.md).

## Parser MPZP v3 — jeden silnik, regresja, bramka przełączenia (PV3-21, 2026-10-05)

Zacommitowane w `main` (stan zweryfikowany w AU-009, 2026-10-08), **częściowo**: domyślny tryb **nie** został przełączony, bo bramka z Task 20.17 jest
`NOT_DECIDABLE` i nie było okresu cienia — zamiast tego przełączenie blokuje zapis przesłanek
`backend/app/core/mpzp_parser_rollout.json` oceniany przez `scripts/check_parser_default_switch.py` (test CI). W repozytorium
jest jeden silnik ekstrakcji: liczby z `quantity_engine`, zapisy opisowe z nowego `planning/domain/descriptive_engine.py` —
parser MPZP i reguły planistyczne nie mają już własnych wzorców. Wersje: `mpzp-parser/3.1-det`, kontrakt 2.6, `mpzp-rules/2.0`.
Regresja parsera działa w trybach `legacy` i `v3`, opisuje stan faktyczny (dopisane luki zamknięte przez silnik; zostały tylko
dwa prawdziwe braki wartości). Wycofanie do `legacy` opisane w [runbooku §10](operations/mpzp-llm.md) i sprawdzone próbą
(17/17 kroków). Progi okresu cienia to propozycja do potwierdzenia przez właściciela. Stan i ograniczenia:
[odbiór PV3-21](evaluation/pv3-21-verification.md).

### Kontrakt wyniku MPZP, cache i migracje po PV3 (opis zbiorczy, stan 2026-10-05)

- **Wersja kontraktu:** `MPZP_RESULT_SCHEMA_VERSION` = **2.6** (2.2 symbol strefy, 2.3 silnik ilości, 2.4 warunki, 2.5 skalibrowana
  pewność, 2.6 jeden silnik zapisów opisowych — PV3-21); zapisy starsze nie są trafieniem cache. PV3-18–20 **nie zmieniły**
  wersji ani pól API; PV3-21 nie zmienił pól API.
- **`conditions` i `value_kind` (PV3-08):** każda wartość parametru niesie warunki (`kind`, `label`, `quote`) i rodzaj
  `unconditional` / `conditional` / `conflict`; pole płaskie strefy jest `null`, gdy nie ma jednej wartości bezwarunkowej
  (brak wartości ≠ 0). Migracja `028` (JSONB `conditions`, `value_kind`).
- **Provenance modelu (PV3-13/14):** wartość z modelu ma `review_status = ai_candidate`, `extraction_method = llm_verified`,
  `model_id`, `prompt_version`, `response_sha256` (pola emitowane **wyłącznie** dla wartości z modelu; wartość deterministyczna
  ich nie ma), nigdy nie wypełnia pól płaskich i zawsze wymaga ręcznej weryfikacji; więzy bazy `ck_mpzp_parameters_llm_candidate`.
- **Ostrzeżenia i status:** niedostępność modelu / limit / termin / błąd potoku → wynik deterministyczny, `MPZP_LLM_UNAVAILABLE`
  z kodem przyczyny i status `partial`; odrzucenia bramek G1–G8 → `MPZP_LLM_CANDIDATES_REJECTED` z licznikami per bramka i `partial`;
  provenance jest zapisane także dla wyniku niepełnego (snapshot, pakiet audytowy: `model_provenance.warnings`).
- **Cache i rejestr:** tabela `mpzp_llm_extractions` = migracja **029** (zadanie nazywało ją „027”, ale 027/028 zajęły PV3-04/08);
  klucz bloku = SHA-256 (dokument, blok, wersja promptu, wersja schematu, model, parametry), tylko `ok` w retencji
  (`MPZP_LLM_CACHE_RETENTION_DAYS`, 180 dni) jest trafieniem; zapis zawiera wyjście modelu i skróty wejścia, nigdy treść żądania.
  Rejestr zużycia `mpzp_llm_usage` = migracja **030**. Sygnatura cache analizy zawiera tryb parsera, wersję parsera oraz — w trybach
  z modelem — wersje promptu i schematu, model i stan flagi. Head migracji po PV3: `030_mpzp_llm_usage` (po AU-001: `031_source_url_text`, niżej).
- **Zdrowie i pakiet (PV3-18/19):** `GET /health` → `components.llm`; pakiet audytowy `audit-exporter/1.2.0` (`model_provenance`).

## Stan repozytorium po audycie 2026-10-05 (AU-009, 2026-10-08)

- **Punkt odniesienia audytu:** tag `audit-2026-10-05` wskazuje commit `178f70b` (2026-10-05, ostatni commit przed audytem).
- **Dokumenty w historii git:** `docs/adr`, `docs/evaluation` (≈ 28 MB), `docs/progress` (≈ 16 MB) i `backlog.md` są śledzone;
  `.gitignore` nie wyklucza już żadnego z nich (wcześniej 43 pliki pod `docs/` były ignorowane, a README i ten dokument linkowały do
  nich martwymi odnośnikami po `git clone`). Prywatne pozostają wyłącznie `context.md` i `ANALIZA_ARCHITEKTURY_I_PLAN.md`.
  `git status --ignored --short docs` nie wymienia żadnych ignorowanych plików.
- **Status PV3:** prace PV3-04…21 są w historii `main` (wcześniejsze sekcje tego dokumentu opisywały je jako „niezacommitowane”;
  etykiety poprawiono). Domyślny tryb parsera nadal `legacy` — bramka przełączenia (Task 20.17) pozostaje zablokowana.
- **Rozmiar artefaktów:** żaden plik w `docs/evaluation/results/**` nie przekracza 5 MB, więc Git LFS nie jest używany (`git lfs`
  nie jest zainstalowany); `.gitattributes` oznacza dokumenty binarne i zawiera regułę LFS do włączenia, gdy pojawi się większy
  artefakt; `test_large_binary_artifacts_are_tracked_by_lfs_or_stay_under_the_limit` pilnuje progu.
- **Odnośniki:** `backend/tests/test_readme_links.py` sprawdza, że każdy lokalny link w `README.md` i tym dokumencie wskazuje plik
  śledzony przez git (`git ls-files`); działa w CI i w świeżym `git clone`.
- **Sprzątanie:** usunięto roboczy skrypt `backend/_imp.py` i przypadkowy `docs/progress/.DS_Store` (`.DS_Store` jest w `.gitignore`).
- **Praca po audycie (AU-001–AU-010):** AU-001–004 (zapis, ULDK, błędy API, KIMPZP), AU-005–007 (token resume, limiter,
  single-flight), AU-008 (lista podpowiedzi adresowych), AU-010 (podatności, lockfile, lint) opisano w kolejnych sekcjach.
  Zadania bez numeru w tym wykazie (AU-101 i dalsze) są poza zakresem.

## Audyt 2026-10-05 — naprawy P0: zapis, ULDK, błędy API (AU-001–AU-003, 2026-10-06)

Zacommitowane w `main` (AU-009, 2026-10-08). Decyzje: [ADR-015](adr/ADR-015-api-errors-request-id-and-text-column-policy.md); odbiór:
[AU-001–003](evaluation/au-001-003-verification.md). Dokumenty wskazane w zadaniach (`docs/audit/2026-10-05-raport-audytu.md`,
`docs/audit/2026-10-06-backlog-po-audycie.md`) **nie istnieją w repozytorium** — źródłem były treści zadań.

- **AU-001 (zapis analizy):** adres zapytania NMT zawierał cały wielokąt działki, a `source_records.source_url` było `VARCHAR(1000)`
  → `StringDataRightTruncation` i HTTP 500 po 10–36 s pracy. Dokładnie 8 z 30 działek korpusu przekracza 1000 znaków przy starym
  adresie (Warszawa 1, Kraków 2, Legnica 3, Pisz 2 — zgodnie z audytem). Teraz `terrain.source.source_url` =
  adres bazowy + `polygon_sha256` + `vertex_count` (ok. 157 znaków), pełny adres tylko w logu `DEBUG`. Migracja
  **`031_source_url_text`** (head) zmienia 18 kolumn adresów i odnośników na `TEXT`; rollback przycina do poprzedniego limitu ze
  znacznikiem `…`. Pozostałe kolumny `String(n)` mają jawną decyzję w `tests/column_length_policy.py` (174 kolumny: 18 `text`, 40
  `clipped` = `ClippedString(n)` przycina z `…`, 116 `strict` = nadmiar to jawny błąd, nie cicha zmiana skrótu/klucza). Błąd
  `DataError`/`IntegrityError` przy zapisie to `PersistenceError` → **503 `PERSISTENCE_FAILED`** z pełnym kontekstem w logu
  (bez parametrów instrukcji). Znaleziona przy okazji ta sama klasa błędu: identyfikator aktu `mpzp-document:<url>` (klucz
  unikalny `VARCHAR(200)`) — `bounded_act_identifier` skraca go skrótem SHA-256 (wartości ≤ 200 znaków bez zmian).
- **AU-002 (ULDK):** kod statusu to pierwszy token pierwszej linii. `-1 brak wyników` ponawiane raz po 300 ms, drugie `-1` →
  **404 `PARCEL_NOT_FOUND`** z komunikatem „ULDK nie zwróciło działki dla tej lokalizacji (brak działki albo chwilowy błąd
  źródła)”; inne `-1 …` → 503; pusta odpowiedź, brak kodu i nieznany kod → **502 `UPSTREAM_INVALID_RESPONSE`**; błędy transportu
  (połączenie, DNS) → 503 zamiast surowego wyjątku `httpx`. Liczniki per kod odpowiedzi: `GET /health/upstream` (`X-Admin-Key`).
  Zamrożone, rzeczywiste odpowiedzi ULDK: `tests/fixtures/source_contracts/uldk/` (jedyny plik skonstruowany ręcznie jest opisany
  w README katalogu).
- **AU-003 (błędy z `request_id`):** `X-Request-ID` (przyjmuje poprawny, inaczej UUID4) w każdej odpowiedzi i w logu (`[request_id]`);
  każdy błąd ma ciało `ErrorResponse` (`error`, `detail`, `request_id`) — `detail` bez zmian dla dotychczasowych klientów;
  nieobsłużony wyjątek → JSON `INTERNAL_ERROR` **z nagłówkami CORS** (handler `Exception` działa poza `CORSMiddleware`), bez stack
  trace. Mapowanie wyjątków domenowych na kody jest w jednym miejscu (`app/routers/error_handlers.py`). Frontend: osobne komunikaty
  dla 422, 429 (z odliczaniem z `Retry-After`), 5xx („Błąd po stronie serwera. Kod zgłoszenia: …”, bez zachęty do ponawiania),
  502/503 i 0 (tylko prawdziwy brak sieci).
- **Kontrakt wyniku:** pola `AnalyzeResponse` **bez zmian** — `*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION` i
  `docs/report/field-mapping.md` nie wymagały aktualizacji. Zmieniła się wartość `terrain.source.source_url`; zapisy sprzed zmiany
  mają dawny, pełny adres.
- **Obserwacja z danych rzeczywistych (nie naprawiana tutaj):** NMT `GetMinMaxByPolygon` odrzuca poligony > 100 000 m² błędem w
  treści ze statusem HTTP 200 — sekcja terenu działki 23,7 ha (`281603_4.0001.431/66`) jest `unavailable` (`SERVICE_REPORTED_ERROR`),
  analiza kończy się 200.
- **Weryfikacja:** kontener jak w CI: **3784 passed**, pokrycie **94,35%**; frontend: 513 testów, pokrycie 97,39%, `typecheck` i `next build` zielone. Test na żywych
  usługach: 8/8 działek z audytu → HTTP 200, brak `StringDataRightTruncation` w logu; wymuszony błąd (baza wyłączona) → JSON z `request_id` i nagłówkami
  CORS; w przeglądarce 404 / 429 z odliczaniem / 5xx z kodem zgłoszenia (nie „brak sieci”). Szczegóły i ograniczenia: [odbiór AU-001–003](evaluation/au-001-003-verification.md).


## Audyt 2026-10-05 — parser KIMPZP: akty w punkcie, zmiany, „brak serwisu” (AU-004, 2026-10-06)

Zacommitowane w `main` (AU-009, 2026-10-08). Decyzje: [ADR-016](adr/ADR-016-kimpzp-discovery-acts-and-source-status.md); odbiór:
[AU-004](evaluation/au-004-verification.md).

- **Stan zastany:** dla `141801_4.0701.23/8` (Góra Kalwaria, raport OnGeo) parser zakładał pary `<th>`/`<td>`, a gmina zwraca
  `<td><b>Klucz</b></td><td>…</td>`; rekordem zostawała tabela „Zmiany tekstowe” → `plan_id='LIV/467/2021'`, `uchwala_url=None`,
  ostrzeżenie `MPZP_DOCUMENT_OR_SYMBOL_MISSING` bez planu. Błędy usług gminnych z HTTP 200 (Warszawa `<oms_error>`,
  Bielsko-Biała `ServiceExceptionReport`) i „brak serwisu dla wskazanego obszaru” kończyły się „nie znaleziono MPZP”.
- **Teraz:** port `KimpzpFeatureInfoParser` (`modules/planning/application`), adapter BeautifulSoup
  `modules/planning/infrastructure/kimpzp_feature_info.py`, typy i agregacja w `modules/planning/domain/kimpzp_discovery.py`.
  Wynik punktu to lista aktów (numer uchwały, data, nazwa, „obowiązuje od”, „utracił moc”, status, linki tekstu/legendy/rysunku/
  BIP/WWW, dziennik, symbole, zmiany) malejąco wg „obowiązuje od”; tabele zmian są wyłącznie `amendments`. Statusy rozłączne
  `available|no_match|no_coverage|unavailable|unknown`; „brak serwisu” → `no_coverage` + `KIMPZP_NO_SERVICE_FOR_AREA`; błąd usługi →
  `MPZP_DISCOVERY_UNAVAILABLE` (`error`). Kilka aktów → `MPZP_MULTIPLE_ACTS_AT_POINT` (różne akty w punktach →
  `MPZP_MULTIPLE_ACTS_ON_PARCEL`), bez wyboru dokumentu i bez parsowania (rozstrzygnięcie: AU-101 / Task 22.1).
- **Kontrakt:** nowe pole `AnalyzeResponse.mpzp_discovery` (`MpzpDiscoverySection` 1.0); `MPZP_RESULT_SCHEMA_VERSION` **2.7**
  (wyniki 2.6 nie są serwowane z cache); snapshot `analyses.mpzp_discovery` — migracja **`032_mpzp_discovery`** (head, kolumna
  nullable bez uzupełniania wstecz). Macierz jakości: MPZP bez stref z rozpoznanym aktem → `partial` (`MPZP_ACT_WITHOUT_ZONE`),
  `no_coverage`/`unavailable` z discovery. Raport PDF: Tabela 3.5; `docs/report/field-mapping.md` odświeżony. UI: karta
  „Akty wskazane przez KIMPZP” w sekcji MPZP (klikalne tylko linki HTTPS).
- **Fixtures:** 10 nieprzetworzonych odpowiedzi KIMPZP z manifestem SHA-256 w `backend/tests/fixtures/source_contracts/kimpzp/`
  (skrypt odświeżania `backend/scripts/capture_kimpzp_fixtures.py`); test własności (tabela zagnieżdżona) i fuzz (600 mutacji).
- **Skutek uboczny:** literał `NULL` nie jest już symbolem strefy (defekt RC-01 badania korpusu usunięty w kodzie; sonda badania
  zwraca `None`).
- **Weryfikacja:** kontener jak w CI: **3902 passed**, pokrycie **94,50%**; frontend 522 testy, pokrycie 97,43%, `typecheck` i
  `next build` zielone. Żywe usługi: działka z audytu zwraca `IV/30/2024` (`…/uch/IV_30_2024.pdf`) i `576/XLVII/2010`,
  `LIV/467/2021` tylko jako zmiana; smoke korpusu 31/31 HTTP 200, 0 × 5xx (Warszawa i Bielsko-Biała: `unavailable`, nie „brak planu”).

## Audyt 2026-10-05 — dostęp i obciążenie: token resume, limiter, single-flight (AU-005–AU-007, 2026-10-08)

Zacommitowane w `main` (AU-009, 2026-10-08). Decyzje: [ADR-017](adr/ADR-017-resume-token-rate-limit-and-single-flight.md); odbiór:
[AU-005–007](evaluation/au-005-007-verification.md). Dokumenty `docs/audit/…` wskazane w zadaniach nadal **nie istnieją** w repozytorium.
Pola `AnalyzeResponse` **bez zmian** — `*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION` i `docs/report/field-mapping.md` nie wymagały
aktualizacji; brak nowej migracji (head nadal `032_mpzp_discovery`).

- **AU-005 (token resume):** `POST /analyze/resume` przyjmuje `access_token` (pole body) albo nagłówek `X-Analysis-Token`. Zależność
  `authorized_resume_request` działa przed `get_db`, więc brak/zły/cudzy token to `403` o identycznej treści dla analizy istniejącej i
  nieistniejącej, bez odczytu bazy; `404`/`409` tylko po poprawnym tokenie. Wspólna `ensure_analysis_access` (też raport i dokument).
  Frontend (`useResumeAnalysis`, `resumeAnalysis`, `app/page.tsx`) wysyła token z wyniku i nie wysyła żądania, gdy wynik go nie ma;
  osobny komunikat dla 403.
- **AU-006 (jeden limiter):** `client_key()` ignoruje `X-Forwarded-For`, dopóki `RATE_LIMIT_TRUST_FORWARDED_FOR=true` **i** adres połączenia
  nie jest w `RATE_LIMIT_TRUSTED_PROXIES`; wtedy klientem jest wpis liczony od końca o `TRUSTED_PROXY_COUNT`. Domyślnie `false`
  (`.env.example`, Compose, `Settings`; lokalny `.env` poprawiony). Usunięto limiter i `_client_key()` z `modules/location/api/router.py`.
  Każda trasa publiczna ma limiter (progi: kafle WMS/MVT 1200, geokodowanie 60, wyszukiwarka adresów 30, pozostałe odczyty i sondy 300
  na minutę na klienta) i zwraca 429 z `Retry-After`; pokrycie tras pilnuje test oparty na OpenAPI. Pomiar z audytu (50 żądań,
  limit 5/min, rotowany `X-Forwarded-For`) przepuszcza 5, także przy `TRUST=true` bez zaufanego peera. Limiter nadal działa w procesie
  (N workerów = N × limit); port 8000 w Compose nadal jest publikowany na wszystkich interfejsach.
- **AU-007 (single-flight):** `app/services/singleflight.py` — rejestr lotów w procesie + sesyjna blokada doradcza PostgreSQL
  (`pg_try_advisory_lock(hashtextextended(parcel_identifier, 0))`, osobne połączenie `NullPool`/`AUTOCOMMIT`, limit oczekiwania 90 s).
  `run_analysis`: trafienie w cache bez blokady; chybienie i `force_refresh` przez blokadę, lider po jej zdobyciu ponownie sprawdza cache;
  `force_refresh` przyjmuje wynik nie starszy niż jego żądanie. Identyfikacja ULDK jest współdzielona przez identyczne żądania. Awaria
  lidera → jeden czekający przejmuje rolę (po drugiej awarii błąd jest propagowany); timeout → `503 ANALYSIS_IN_PROGRESS` +
  `Retry-After`. Metryki: `analysis_singleflight_waiters` i liczniki w `GET /health/upstream`, log `singleflight=leader|wait`.
  Wyłącznik `ANALYSIS_SINGLEFLIGHT_ENABLED`. Przy okazji: `get_or_create_parcel` znosi wyścig pierwszego zapisu tej samej działki
  (savepoint + ponowny odczyt) — wcześniej drugi zapis kończył się 503 `PERSISTENCE_FAILED`.
- **Weryfikacja:** kontener jak w CI: **4057 passed**, pokrycie **94,59%** (`rate_limit.py` 100%, `access_control.py` 100%, `singleflight.py` 94%);
  frontend: 524 testy, pokrycie 97,49%, `typecheck` i `next build` zielone. Żywy stos (prawdziwe usługi): 50 żądań z rotowanym
  `X-Forwarded-For` przeszło 5 (reszta 429); 6 równoległych `POST /analyze` → 1 analiza, 1 wiersz, 1 lider i 5 czekających; UI
  wznawia analizę tokenem z wyniku (200), ponowne wznowienie → 409. `live_smoke_corpus.py` (Task 21.11) nadal nie istnieje. Szczegóły i
  decyzje do potwierdzenia: [odbiór AU-005–007](evaluation/au-005-007-verification.md).

## Audyt 2026-10-05 — lista podpowiedzi adresowych (AU-008, 2026-10-08)

Zacommitowane w `main` (AU-009, 2026-10-08). Odbiór: [AU-008](evaluation/au-008-verification.md); nowy ADR nie był potrzebny (zmiana
lokalna: CSS i jeden komponent).

- **Stan zastany:** `ul.suggestions` był elementem przepływu w `.search-panel` (`z-index: 5`), a `.map-controls` (`z-index: 6`) leży
  nad nim — przy 1440×900 lista (y 339–599) była pod panelem POG (od y 358), `document.elementFromPoint` w środku każdej z 5
  pozycji zwracał panel POG (przy 375×812 — 3 z 5).
- **Teraz:** lista to popover (`position: absolute` pod polem w `.address-field`), więc nie przesuwa panelu POG; panel z otwartą
  listą dostaje `search-panel-suggesting` (`z-index: 8`, nad `.map-controls` i `.result-stack`); lista przewija się
  (`max-height: clamp(8rem, calc(100dvh - 20rem), 24rem)`, `overflow-y: auto`). Klawiatura i `aria-activedescendant` bez zmian;
  doszedł Escape i zamykanie klikiem poza panelem.
- **Weryfikacja:** pomiar `elementFromPoint` w przeglądarce: 5/5 pozycji w liście przy 1440×900 i 375×812 (przed zmianą 0/5 i 2/5),
  panel POG nieprzesunięty, przewijanie przy 1440×520, prawdziwe kliknięcie 5. pozycji uruchamia analizę tej pozycji; testy:
  SearchPanel (6 nowych) i kontrakt CSS (4 nowe).

## Audyt 2026-10-05 — podatności, lockfile, lint i typy w CI (AU-010, 2026-10-08)

Zacommitowane i wypchnięte do `main` (AU-009, 2026-10-08). Decyzje: [ADR-018](adr/ADR-018-dependency-lockfiles-multistage-images-and-ci-gates.md);
odbiór: [AU-010](evaluation/au-010-verification.md).

- **Stan zastany:** `npm audit --omit=dev` — 7 podatności (2 krytyczne: `next 16.2.10`, `maplibre-gl 5.24.0`; wysokie: `nanoid`, `sharp`,
  `source-map-js`); `backend/requirements.txt` z samymi dolnymi granicami, bez lockfile'a, z `pytest`/`respx`/`pytest-cov` w
  zależnościach produkcyjnych; obraz produkcyjny kopiował `tests/` i `scripts/`; CI bez `ruff`, `mypy`, `eslint`; obrazy bazowe na ruchomych tagach.
- **Frontend:** `next 16.3.8`, `maplibre-gl 6.13.0` (migracja major: tylko nazwane eksporty oraz jawny adres workera w `lib/maplibreWorker.ts` — bez niego mapa po `next build` nie ładuje kafli; wykryte ręcznie w przeglądarce, nie przez testy jednostkowe), poprawione `postcss`, `nanoid`, `sharp`,
  `source-map-js`, `vitest 4.1.11`, `undici`; `npm audit` (także pełny) = 0 podatności. Nowy `npm run lint` (ESLint 9, flat config
  bez `eslint-config-next`, z powodu podatnego `braces` bez poprawki).
- **Backend:** `requirements.in` + `requirements.lock` (58 pakietów z SHA-256) i `requirements-dev.txt` (47, `ruff`, `mypy`, `pip-audit`,
  `pytest`…); `Dockerfile` wieloetapowy — `runtime` (domyślny) bez `pytest`, `tests/`, `scripts/`, `test` z narzędziami; Compose: `backend-test`
  (profil `test`); obrazy bazowe przypięte digestem; `ruff` (`E4,E7,E9,F`; naprawiono 33 zgłoszenia), `mypy app/modules` z bazą 19 znanych
  zgłoszeń (`mypy-baseline.txt`, bramka na NOWE); `pip-audit` czysty. Dwa buildy `--no-cache` dają identyczną listę pakietów.
- **CI:** zadania `backend` (build `runtime`+`test`, kontrola zawartości runtime, `ruff`, `mypy`, `pip-audit`, testy z `--cov-fail-under=80`),
  `backend-reproducible`, `frontend` (`npm audit --omit=dev --audit-level=high`, ESLint, `tsc`, testy, build).
  Przebieg na `main` w GitHub Actions: wszystkie 3 zadania zielone; test negatywny na jednorazowej gałęzi z podatnym `next` — zadanie Frontend
  czerwone na `npm audit` (PR #369 zamknięty bez scalenia).
- **Zmiana poleceń:** testy backendu uruchamia się w usłudze `backend-test` (`docker compose --profile test run --rm backend-test pytest …`),
  a nie w `backend` (obraz produkcyjny nie zawiera `pytest`); skrypty operacyjne z README działają z hosta (`python3 backend/scripts/…`).
- **Weryfikacja:** backend w kontenerze `backend-test` jak w CI: **4088 passed**, pokrycie **94,59%**; frontend: `npm audit` 0, ESLint, `tsc`, **537 testów**,
  pokrycie 97,72%, `next build` zielone; przebieg w przeglądarce na buildzie produkcyjnym (mapa z kaflami, worker, popover AU-008 5/5).

## Audyt 2026-10-05 — akty MPZP z Rejestru Urbanistycznego, scalenie kanałów (AU-101, Task 22.1, 2026-10-10)

**W historii `main`** (commity `ecbcbb7`…`fcf6a9b`; w chwili odbioru były to zmiany niezacommitowane nad `61f26da`). Decyzje:
[ADR-020](adr/ADR-020-mpzp-acts-ru-channel-precedence-and-state.md); odbiór: [AU-101–103](evaluation/au-101-103-verification.md).

- **Stan zastany:** brak adaptera RU, `mpzp_acts` i `mpzp_status` (zadanie nie było wykonane). KIMPZP wskazywał akty w punktach bez geometrii (AU-004),
  więc działka na styku dwóch planów (Góra Kalwaria `141801_4.0701.23/8`: `IV/30/2024` oraz cz. II) nie miała rozstrzygnięcia, które akty ją naprawdę obejmują.
- **Teraz:** adapter `modules/planning/infrastructure/ru_mpzp_acts.py` na `OgcClient` (WFS 2.0 `app-mpzp`, osie `bbox` północ–wschód dla `urn:ogc:def:crs:EPSG::2180`,
  stronicowanie po 10, pobranie dokumentów po `resourceId` w paczkach po 8, kontrola zamienionych osi po obwiedniach); logika domenowa w
  `modules/planning/domain/mpzp_acts.py` (przecięcie granicy aktu z działką w EPSG:2180 z `make_valid`, minimalne pole 0,5 m²; odrzucenie aktów tylko dotykających obwiedni
  z diagnostyką; status prawny INSPIRE `legalForce/obsolete`; numer uchwały z dokumentu, a nie z dokumentu „przystąpienie”; scalenie z KIMPZP po numerze i po linkach; zgodność kanałów
  `agree|mismatch|single_channel|none`; reguła pierwszeństwa **informacyjna** `mpzp-act-precedence/1.0` — sama data „obowiązuje od” nie rozstrzyga, nierozstrzygnięte akty wracają oba
  z `manual_review_required`); serwis `services/mpzp_acts.py` (kanał RU nigdy nie zgłasza wyjątku; `RU_MPZP_ACTS_ENABLED=false` → kanał nieodpytany).
- **Kontrakt:** `AnalyzeResponse.mpzp_acts[]` (numer, tytuł, daty, status, link, `intersection_area_sqm`/`intersection_pct`, `sources`, zgodność kanałów, granica w WGS84 z
  przycięciem okna i limitem 4000 wierzchołków — `MPZP_ACT_BOUNDARY_OMITTED`), ostrzeżenie `MPZP_CHANNEL_MISMATCH`; `MPZP_RESULT_SCHEMA_VERSION` 2.8 → (3.0 po AU-103); migracja
  **`033_analysis_mpzp_acts`** (JSONB nullable). Akty nie są strefami; RU nie zasila `vector_zones`.
- **UI / PDF / ZIP:** lista aktów z linkiem do uchwały i mapa granic aktów (`MpzpActsList`), raport — Tabele 3.6/3.7 i „Mapa 3a” (tylko gdy są akty), pakiet audytowy — `layers/mpzp_acts.geojson`
  (RU `redistribution: allowed` wg katalogu; eksporter **1.3.0**).
- **Fixtures:** realne odpowiedzi RU (Góra Kalwaria, Kraków — szkic planu zwracany dla obwiedni, Bielsko-Biała, Dygowo) w `backend/tests/fixtures/source_contracts/ru_mpzp_acts/`
  (skrypt `scripts/capture_ru_mpzp_fixtures.py`); test odrzuca fałszywe „zamienione osie” na prawdziwym szkicu krakowskim.
- **Żywe usługi (2026-10-10):** działka z audytu → `IV/30/2024` i `576/XLVII/2010`, stan `ambiguous`, cz. II odrzucona (5,994 m styku); Bielsko-Biała: akt tylko z RU (`available`, 11,84% działki);
  Dygowo: `no_coverage`; Warszawa: `unavailable` (nie „brak planu”).
- **Do decyzji właściciela:** minimalne pole przecięcia 0,5 m²; reguła pierwszeństwa jest tylko informacyjna; reguła świeżości dla kanału `mpzp_ru` nie została wprowadzona (zostaje `unknown`, jak dotąd; to samo `source_id` opisuje wektorowe strefy z importu);
  `redistribution: allowed` dla RU wymaga potwierdzenia prawnego.

## Audyt 2026-10-05 — jawny stan MPZP (AU-103, Task 22.3, 2026-10-10)

Decyzje: [ADR-020](adr/ADR-020-mpzp-acts-ru-channel-precedence-and-state.md); odbiór: [AU-101–103](evaluation/au-101-103-verification.md).

- **Stan zastany:** brak aktów, błąd źródła i „nie znaleziono” zlewały się w jeden komunikat „Nie sprawdzono albo nie znaleziono stref MPZP przecinających działkę”; w macierzy jakości wiersz `mpzp`
  miał „brak źródła”.
- **Teraz:** `AnalyzeResponse.mpzp_status` — `available | ambiguous | no_match | no_coverage | unavailable | unknown` z `reason_code`, kanałami (`kimpzp`, `mpzp_ru`) i źródłem rozstrzygającym;
  tabela decyzyjna w `modules/planning/domain/mpzp_status.py`: „brak serwisu” → `no_coverage`, pusta odpowiedź działającej usługi → `no_match`, timeout/5xx → `unavailable`, dwa nierozstrzygnięte
  akty → `ambiguous`; **`no_match` nigdy przy błędzie żadnego odpytanego kanału**. Komunikaty z jednego modułu `shared/mpzp_status_text.py` (UI, PDF, pakiet audytowy); wiersz `mpzp` macierzy
  jakości dostaje właściwe `source_id`. Po ręcznym wskazaniu strefy (resume) stan jest przeliczany (`_status_after_manual_zone`).
- **Kontrakt:** `MPZP_RESULT_SCHEMA_VERSION` **3.0** (`RESULT_CONTRACT_VERSION` pochodzi z niego; wyniki 2.x nie są serwowane z cache); migracja **`034_mpzp_status`** (head; JSONB nullable);
  test na każdy z 6 stanów w backendzie (`test_mpzp_status_contract.py`) i frontendzie (`MpzpStatusBanner`, fixtures generowane z backendu); moduły frontendu dodane do `coverage.include`.

## Audyt 2026-10-05 — sekcje stref w uchwale: zakresy, wprowadzenia, powody braku (AU-102, Task 22.2, 2026-10-11)

Decyzje: [ADR-021](adr/ADR-021-mpzp-zone-section-detection.md); przyczyny i pomiar: [au-102-zone-section-causes](evaluation/au-102-zone-section-causes.md); odbiór: [AU-101–103](evaluation/au-101-103-verification.md).

- **Stan zastany:** Kraków `MW/U.4` — 0 parametrów w `legacy` i `v3`; na 9 realnych uchwałach (41 stref) tylko 23 strefy miały parametr lub poprawny powód (56%), metryka surowa (parametr z sekcji strefy) 46%/49%.
- **Teraz:** wspólny rozwijacz zakresów symboli (`shared/zone_symbol.py`) w obu trybach i w silniku ilości; wprowadzenia „Ustalenia szczegółowe dla terenu…”, lista po „oznaczone symbolami”, zdanie wyznaczające strefę, wyjątek-liść
  we wspólnym § (`planning/domain/zone_scope.py`); silnik opisowy `descriptive/2` (przeznaczenie z etykiet i zwrotów, `możliwość lokalizacji`, `dopuszcza się`); dowód opisowy z miejsca w bloku (`v3`) albo z segmentów strefy (`legacy`);
  jawne `ZONE_NOT_IN_DOCUMENT` / `SCANNED_NO_OCR` (`services/mpzp_parser_reasons.py`); fetcher idzie za stronami BIP (dokument → karta → plik, do 2 skoków, ta sama witryna, SSRF) — na żywo trzy plany krakowskie
  dały pliki o SHA-256 zgodnym z korpusem.
- **Zbiór i pomiar:** `backend/tests/fixtures/mpzp_live` (9 uchwał z 7 gmin, 41 stref, 110 oczekiwanych parametrów, bez PDF-ów), `scripts/evaluate_mpzp_live.py`, `tests/test_mpzp_live_corpus.py`. Po zmianach **41/41 (100%)** w obu trybach
  (próg 70%), metryka surowa 100%/100%, odtworzenie oczekiwanych parametrów `v3` 94% (103/110), `legacy` 78%; `legacy` nadal zwraca 224 wartości spoza sekcji strefy (`v3`: 0).
  **Adnotacje przygotował asystent AI bez przeglądu człowieka; zbiór nie jest ślepy; brak Warszawy (dziennik nie odpowiada).**
- **Wersje:** parser `mpzp-parser/3.2-det` (blokowy `3.2-det+scope.2`), `descriptive/2`; kontrakt 3.0 (historia: 2.9); migawka BK-603 zamrożona ponownie po przeglądzie (same dodatki), kalibracja pewności powtórzona
  (ECE finalnego zbioru 0,0588), złote odpowiedzi modelu odtworzone (identyczne).
- **Weryfikacja (AU-101–AU-103):** backend w kontenerze jak w CI: **4491 passed**, w tym przebiegu 1 niezwiązany błąd (`test_readme_links`: martwy link do nieistniejącej noty `au-011-013-verification.md` w README — naprawiony 2026-10-12), pokrycie **94,59%**; `ruff` czysto, `mypy` bez nowych zgłoszeń; frontend 573 testy, pokrycie 97,78%, `eslint`/`tsc`/`next build` zielone; live smoke korpusu 30/30 HTTP 200, 0 × 5xx; UI/PDF/ZIP sprawdzone na żywo (zob. [odbiór](evaluation/au-101-103-verification.md)).

## Audyt 2026-10-05 — kompletność analizy i status nagłówkowy (AU-104, Task 22.4, 2026-10-12)

Decyzje: [ADR-022](adr/ADR-022-definicja-complete-i-status-naglowkowy.md); odbiór: [AU-104–106](evaluation/au-104-106-verification.md).

- **Stan zastany:** `complete` wymagał wektora MPZP z lokalnego importu (`vector_intersection`), więc w konfiguracji domyślnej status był zawsze `partial` (0 z 22 analiz audytu, 0 z 30 w live smoke) i nie niósł informacji.
- **Teraz:** `AnalyzeResponse.completeness {checked, total, complete, headline, notes, sections[]}` i `headline` („5 z 8 sekcji sprawdzono; brak: strefy POG, OUZ, OZS, OSDIS, relacja MPZP–POG. Poza zakresem: uzbrojenie terenu, droga i dostęp.”).
  `complete` ⇔ wszystkie sekcje w zakresie są sprawdzone (`available` albo potwierdzone `no_match`); MPZP może być ustalone z aktu i dokumentu (`assignment_method=document_candidate`), a lokalny wektor jest wyższą jakością,
  nie warunkiem. Poza zakresem (jawnie wymienione): transport (brak kontraktu źródła — **od Task 23.2–23.3 transport i zabudowa sąsiednia są w zakresie**, reguła `completeness/1.1`, zob. sekcja BDOT10k niżej), uzbrojenie terenu (tylko podgląd KIUT), relacja MPZP–POG przy `no_match`. Status prawny POG, ręczna weryfikacja i świeżość nie obniżają
  kompletności (są w `notes` i komunikacie). `status` zostaje dla zgodności i wynika z kompletności. Reguła `completeness/1.0` w jednym miejscu (`services/completeness.py`).
- **Zapis i wersje:** migracja **`035_completeness`** (head; `analyses.completeness` JSONB nullable, bez uzupełniania wstecz; odczyt starego zapisu → `origin=reconstructed`, zapisany `status` bez zmian; **`result_contract_version` poszerzone z 64 do 128 znaków**
  — kontrakt `…+completeness-v1.0` miał 71 znaków i bez tego każda analiza kończyła się 503; wykryte dopiero w live smoke). `COMPLETENESS_RESULT_SCHEMA_VERSION` 1.0 w `RESULT_CONTRACT_VERSION`; raport `report-v2/2026.10.12-1`; pakiet audytowy
  `audit-exporter/1.4.0`; `docs/report/field-mapping.md` odświeżony (693 ścieżki).
- **Prezentacja:** UI — pasek kompletności (`CompletenessBar`) zamiast plakietki `partial`; PDF strona 1 — ten sam komunikat, tabela sekcji i zastrzeżenia; ZIP — `analysis.json: completeness` i wiersz README.
- **Wynik na korpusie (live smoke 2026-10-12, 30 działek, 0 × 5xx):** `complete` = **0/30**; sprawdzone sekcje: 2 z 8 (1 analiza), 3 z 8 (17), 4 z 8 (10), 5 z 8 (2). Brakowało: strefy POG i OUZ/OZS/OSDIS (30/30: 12 działek ma
  POG `binding`, ale pokrycie `partial` — discovery bez analizy powierzchniowej; 18 nie ma obiektów POG w RU), relacji MPZP–POG (30/30), MPZP (26/30: błąd KIMPZP albo brak ustalonej strefy), terenu (20/30: WCS NMT „Server disconnected” — w przebiegu godzinę wcześniej 12/30, usługa jest zmienna)
  i ochrony przyrody (1/30). MPZP sprawdzone w 4 analizach (3 × akt i dokument — Kraków, 1 × `no_match`); lokalnego wektora na korpusie nie ma. **Blokuje POG** (ADR-022). Od końca do końca (`tests/test_completeness_e2e.py`: orkiestrator → PostGIS → API →
  cache → PDF) `complete` jest osiągalny bez wektora MPZP — strefa z aktu i dokumentu + POG z wektorami + ISOK, GDOŚ i NMT.

## Audyt 2026-10-05 — discovery POG w RU przez WFS, budżet żądań (AU-105, Task 22.5, 2026-10-12)

Decyzje: [ADR-023](adr/ADR-023-discovery-pog-ru-wfs-budzet-zadan.md); odbiór: [AU-104–106](evaluation/au-104-106-verification.md).

- **Stan zastany:** 46–288 żądań `GetFeatureInfo` WMS RU na analizę (4 967 na 30 działek korpusu) **oraz błąd poprawności**: RU czyta `bbox` dla `EPSG:2180` w kolejności północ,wschód (WMS 1.3.0 i WFS), a klient wysyłał wschód,północ — odpytywał
  lustrzane współrzędne. Z 16 działek korpusu z `binding` w poprzednim silniku 9 (Kraków, gmina 281603) było fałszywych, a 5 działek (Legnica) z obowiązującym POG dostało `unknown`.
- **Teraz:** `services/pog._discover_from_catalog` pobiera cztery typy (akt, OZS, OUZ, strefy) po jednym zapytaniu WFS z `bbox` kafla 50 m (**4–5 żądań**, 123 na 30 działek, 0,13 s mediana), przynależność do działki rozstrzyga przecięcie w EPSG:2180;
  port `RuPogFeaturesSource` + adapter `ru_pog_features` + `CachedRuPogFeaturesSource` (cache (typ, kafel) 24 h, deduplikacja równoległych analiz, błąd zapamiętywany 60 s); budżet `RU_POG_REQUEST_BUDGET` = 6 z alarmem `ru_pog.budget_exceeded`
  w `/health/upstream`; poprawiona tabela osi WMS (`EPSG:2180 → yx`). `POG_RESULT_SCHEMA_VERSION` 2.5 (cache unieważniony).
- **Porównanie z poprzednim silnikiem:** 7 działek `binding` (Bielsko-Biała) identyczne w polach kontraktu POG; 9 fałszywych `binding` → `unknown`; 5 przeoczonych → `binding` — [test porównawczy](../backend/tests/test_pog_discovery_baseline.py) z zamrożonym stanem „przed” i niezależnym parserem prawdy terenowej.
  **Kryterium „identyczne jak przed zmianą” nie jest spełnione dla 9 działek, dla których wynik „przed” był błędny — decyzja do potwierdzenia przez właściciela.**

## Audyt 2026-10-05 — import POG: równolegle, z postępem i wznawianiem (AU-106, Task 22.6, 2026-10-12)

Decyzje: [ADR-024](adr/ADR-024-import-pog-rownolegly-wznawianie-postep.md); runbook i pomiary: [operations/pog-import.md](operations/pog-import.md); odbiór: [AU-104–106](evaluation/au-104-106-verification.md).

- **Stan zastany:** import Bielska-Białej (1397 cech) 359 s (zmierzone 2026-10-12; w audycie 5,5 min), strony po 10 pobierane sekwencyjnie, brak wyjścia w tle, brak wznawiania, artefakt z `timeStamp` (inny skrót przy każdym imporcie).
- **Teraz:** równoległe strony WFS (`--concurrency`, domyślnie 4), postęp z ETA na stderr co ≤ 10 s i jeden JSON na stdout, kody wyjścia 0/1/2/**3** (import niepełny), magazyn stron z SHA-256 i checkpoint w `import_runs.checkpoint`
  (`pog-download-v1`: `running|interrupted|failed|fetched|succeeded|abandoned`), wznowienie po przerwaniu daje ten sam artefakt i to samo wydanie, artefakt bez `timeStamp`/`next`. RU ignoruje `count` > 10, więc większa strona nie jest dostępna.
- **Pomiar (żywy RU, `--dry-run`, stary i nowy kod naprzemiennie):** Bielsko-Biała 359 s → 187 s / 123 s (52% / 34%), Legnica 213 s → 105 s (49%), Sopot 205 s → 68 s (33%).

- **Weryfikacja (AU-104–AU-106):** backend w kontenerze jak w CI: **4744 passed**, 0 failed, pokrycie **94,76%**; `ruff` czysto, `mypy` bez nowych zgłoszeń; frontend 51 plików / 597 testów, pokrycie 97,8%, `eslint`/`tsc`/`next build` zielone; live smoke korpusu 30/30 HTTP 200, 0 × 5xx, 123 żądania WFS do RU na 30 analiz (maks. 5 na analizę), `complete` 0/30 (blokuje POG, ADR-022). Zastrzeżenia i punkty do decyzji właściciela: [odbiór](evaluation/au-104-106-verification.md).

## Droga i zabudowa sąsiednia z BDOT10k (Task 23.1–23.3, BK-304/BK-305; #226, #227, #307, #308, #309; 2026-10-13)

**Niezacommitowane** (drzewo robocze nad `fcf6a9b`, razem z AU-104–106). Decyzje i pozycje „Proponowany”: [ADR-025](adr/ADR-025-bdot10k-droga-i-zabudowa-sasiednia.md); kontrakty: [road_contracts.md](data_sources/road_contracts.md),
[building_contracts.md](data_sources/building_contracts.md); odbiór: [bdot10k-road-buildings-verification.md](evaluation/bdot10k-road-buildings-verification.md).

- **Stan zastany:** issues #226 i #227 były zamknięte, a w kodzie istniał tylko model i przypadek użycia drogi (`find_road_context` na jednym fixture Krakowa) — bez importu, infrastruktury, integracji z analizą, UI, PDF i eksportu; zabudowy sąsiedniej nie było wcale.
  `transport` był „poza zakresem” w kompletności (brak kontraktu źródła).
- **Kanał danych:** WFS `PobieranieBDOT10k` wydaje tylko katalog paczek, więc źródłem są paczki powiatowe (GML 3.2, EPSG:2180) z `opendata.geoportal.gov.pl`. EGiB/KIEG dla budynków **nie istnieje** jako kanał wektorowy (odpowiada WMS, warstwa niepytalna, zakaz
  automatycznego pobierania); budynki pochodzą z `OT_BUBD_A` (85–97% obiektów w korpusie ma geometrię z EGiB). Wpisy katalogu: `bdot10k` (`production`, `contract_confirmed`, `redistribution: derived_only`, świeżość 365 dni od importu) i `kieg_wms` (`research`).
- **Import:** `python -m app.modules.imports bdot10k --powiat <TERYT> [--package <ZIP|https>] [--dry-run]` → artefakt z SHA-256 → wydanie powiatu (`data_releases.scope_key = powiat:<TERYT>`; po jednym aktywnym wydaniu **na powiat**) → `bdot_roads` (`OT_SKJZ_L`, osie jezdni),
  `bdot_buildings` (`OT_BUBD_A`), `bdot_releases` (granica powiatu z `OT_ADJA_A` jako zasięg). Migracja **`036_bdot10k_context`** (head w chwili wdrożenia; obecny head to `037_pog_registry`, zob. sekcja o krajowym stanie POG). Sześć powiatów korpusu: 156 tys. osi i 350 tys. budynków, 0 odrzuceń; czasy 2–25 s (emulacja amd64).
- **Wynik w analizie:** `road_context` (najbliższa oś jezdni: odległość od poligonu działki, relacja, kategoria zarządzania, klasa, promień wyszukiwania 25→500 m) i `neighbour_buildings` (na działce i w buforach 50/100/200 m: liczba, pola, pokrycie, odległości, kondygnacje; do 100 obiektów na liście).
  Statusy rozłączne: `available`, `no_match`, `no_coverage`, `unavailable`, `unknown`; brak wydania to `no_coverage`, **nigdy „brak drogi” ani „brak budynków”**. Wynik nie zawiera pola prawnego dostępu do drogi publicznej — UI, PDF i pakiet audytowy niosą zdanie, że bliskość geometryczna nie jest potwierdzeniem takiego dostępu.
- **Kompletność i jakość:** `completeness/1.1` — transport i zabudowa wchodzą do zakresu (poza zakresem zostaje domyślnie tylko uzbrojenie terenu); macierz jakości ma 11 sekcji (`transport`, `buildings`, `source_id=bdot10k`); `no_coverage` nie ma czasu pobrania, więc świeżość jest „nieustalona”.
- **Wersje i cache:** `road-v1.0`, `buildings-v1.0` w `RESULT_CONTRACT_VERSION`, `quality-v1.1`, raport `report-v2/2026.10.13-1`, `audit-exporter/1.5.0`; `analyses.result_contract_version` poszerzone do 256 znaków; `docs/report/field-mapping.md` odtworzony.
- **Weryfikacja:** pomiar niezależny (Shapely z `gml:posList` oraz GDAL `ogr2ogr`, **nie QGIS**) 30/30 działek; backend w kontenerze jak w CI: **5011 passed, pokrycie 95,29%**; frontend **54 pliki / 621 testów, pokrycie 97,81%, `eslint`/`tsc`/`next build`/`npm audit` zielone**; `ruff` czysto, `mypy` bez nowych zgłoszeń (17 w bazie).
  Live smoke 2026-10-13 (30 działek, 0 × 5xx): droga i zabudowa `available` 30/30, zgodność z pomiarem niezależnym 30/30, `complete` nadal 0/30 (POG). Przeglądarka 1440×900 i 375×812, PDF (30 s.) i ZIP zweryfikowane dla działki z wydaniem i poza pokryciem.
- **Niespełnione / do decyzji:** #226 zakładał EGiB WFS (kanał nie istnieje); porównanie w QGIS wykonano w GDAL; #309 „11 budynków dla `141801_4.0701.23/8`” niesprawdzone (działka poza korpusem, powiat 1418 niepobrany); wartości D1–D8 w ADR-025 czekają na właściciela.

## POG dla całej Polski: krajowy stan, import z GML RU, mapa i analiza (ADR-026; #300, #258, #301, #335, #303; 2026-10-13/14)

- **Błąd i model.** Dotychczas jedno aktywne wydanie POG na źródło: import gminy B ukrywał gminę A w analizie, kafelkach i inspektorze (test `test_pog_multi_commune.py`, czerwony przebieg w `results/pog-national/regression-before-fix.txt`).
  Teraz **temporalny rejestr aktywnych wersji aktów** (`pog_registry_entries` nad rosnącymi `pog_registry_states`, najwyżej jeden otwarty wpis na akt, numery stanów pod globalną blokadą doradczą); wydanie jest rekordem audytowym i dla `pog_app`
  zostaje nieaktywne, brak kopii „przeniesionych” aktów. Migracja **`037_pog_registry`** (obecny head): 7 tabel (stany, wpisy, katalog RU `pog_ru_catalog`, kolejka `import_jobs`, `pog_map_acts/zones/overlays`), zamiana dotychczasowego aktywnego wydania w stan
  `migration`, przywrócenie aktów ukrytych przez dawny model (test danych `test_migration_037_data.py`). ADR-008 dla POG zastąpiony (aneks), ADR-007/009/024 uzupełnione aneksami.
- **Kanał danych.** Publiczne API RU (wykaz bieżących wersji i plik GML całego aktu w PL-2000; kontrakt, BOM, limit 429, układy: `ru_contracts.md`), zamrożone fixtury `backend/tests/fixtures/ru_national/` (5 stron wykazu i 4 realne akty), skrypt
  `backend/scripts/capture_ru_pog_national.py`; WFS (ADR-024) zostaje zapasem. **Import:** `pog-national` (równolegle 1–6, wznawialnie, przyrostowo po tokenie `publishedActId` i `content_hash`, wycofania tylko z kompletnego wykazu z blokadą masową, kody wyjścia 0/1/3),
  `pog-sync` (profil Compose `sync`, blokada doradcza, kolejka, import na żądanie z jawną informacją w odpowiedzi analizy), `pog-withdraw`, `pog-rollback`, `pog-map-rebuild`, `pog-enqueue`, `pog-status`; `GET /health/imports`.
- **Pomiar (2026-10-13):** pełny import krajowy 434 z 435 aktów w **23,2 min**, **3,0 GB** pobrane, baza **3,96 GB** (+3,0 GB artefaktów), 440 żądań do RU, 0 × HTTP 429; przyrostowy bez zmian 10 s; stan #464: 464 akty w 461 gminach (327 `binding`, 112 `in_progress`, 25 `project`),
  518 338 obiektów. Jeden akt odrzucony przez kontrolę jakości: Bolków (udział biologicznie czynny 150% w źródle).
- **Kafle i mapa.** `GET /api/v1/map/pog/state`, `…/states/{state_id}/{z}/{x}/{y}.mvt?edition=binding|project`, `…/features/{id}`, `…/summary`; progi zoomu z serwera (granice aktów od z0, strefy z11, OUZ z12, etykiety z13/z14/z16), osobne źródła obowiązujących i projektów,
  przegląd krajowy w kolorze statusu (`overview_color`, styl `2026.10.14-1`). **Zimne p95 niepustych kafli: z6 13 ms, z11 57 ms, z14 30 ms; największy kafel 199 KB; 0 kafli > 500 KB.** Silnik: `ST_AsMVT` w backendzie (bez kontenera kafli — wyniki uzasadniają).
- **Analiza i cache.** `pog.registry_state_id`, `pog.pinned_act_versions`, cache unieważniany zmianą aktów **gminy działki**; krok lokalnej analizy POG p50 51 ms / p95 83 ms; `POG_RESULT_SCHEMA_VERSION` 2.7 (2.6: przypięcie, 2.7: okruchy stref — issue 303); `docs/report/field-mapping.md` odtworzony (834 ścieżki).
- **UI.** Nowe: panel pokrycia importu (462 gminy w RU / 461 zaimportowanych / 1 czeka, cztery rozłączne stany gminy, ostatnia nieudana próba), inspektor z akt/uchwałą/Dziennikiem/datami/odnośnikami i **profilami jako etykietami (bez `KPT-*`)**, granica aktu na przeglądzie krajowym,
  komunikaty zależne od zoomu („od przybliżenia 12” zamiast „brak obszarów”), nota o pominiętych okruchach. Glify etykiet hostowane lokalnie (`frontend/public/map-fonts`). Zachowane: wybór i analiza działki, panel wyniku.
- **Weryfikacja:** backend w kontenerze jak w CI **5233 passed, pokrycie 95,29%** (moduły nowe ≥ 86%), `ruff` czysto, `mypy` bez nowych zgłoszeń (baza 17); frontend **56 plików / 661 testów, pokrycie 97,97%**, `eslint`/`tsc`/`next build`/`npm audit` czysto;
  live smoke 30 działek: 0 × 5xx, **12/12 działek w gminach z wiążącym POG w RU ma strefy POG (`available`)**, `complete` nadal 0/30 (blokują MPZP i BDOT10k, nie POG); przeglądarka 1440×900 i 375×812. Odbiór: [pog-national-verification.md](evaluation/pog-national-verification.md).
- **Niespełnione / do decyzji:** brak widoku 3D (z13), kafli granic gmin/powiatów, ortofotomapy i wyszukiwarki działek na mapie POG; Warszawa i Kraków bez aktu w wykazie RU; brak zewnętrznego dashboardu i alertów (jest `/health/imports` i flaga `stale`); wartości „Proponowany”
  (redystrybucja kafli, parametry odświeżania, akt z wadą danych) w ADR-026.

## Task 22.8–22.11 (AU-108–111), 2026-10-16

Stan zastany zawierał kolejkę importu POG na żądanie i harmonogram (Task 22.7,
ADR-026), panel importów gmin oraz osobne endpointy `/api/v1/coverage/pog`
i `/api/v1/coverage/bdot10k`. **AU-110 było już zaimplementowane**: dwa ścisłe progi
(< 0,5% i < 1 m²), `topological_slivers` w snapshocie, flaga, pominięcie w tabeli,
nota w UI/PDF, zachowanie pola w bilansie; ADR-026 pkt 11. Uzupełniono testy
równości progów oraz regresję na zamrożonej rzeczywistej geometrii Bielska-Białej.
Dane RU zmieniły się od audytu: zapis wersji 20260901T095300 ma jeden okruch SW
0,1081 m²; historyczny przypadek SW+SU 0,18 m² pozostaje testem kontrolnym.

Uzupełniono AU-108: wspólny `GET /api/v1/coverage`, warstwa „Pokrycie” z granicami
PRG 2479 gmin (wyłącznie wizualizacja), statusy uchwalony/projekt/brak aktu w RU/
brak lokalnych danych/nieustalony, wydania i daty w istniejącej liście gmin,
powiaty BDOT10k z datami, `NO_LOCAL_RELEASE` i akcja „poproś o import” korzystająca
z istniejącej kolejki. Błąd odczytu pokrycia daje kontrolowane 503, bez pozornego
braku planów. Granice PRG są migawką pobraną 16.10.2026, z parametrami i skrótami
odpowiedzi; data pobrania nie jest datą danych planistycznych.

AU-109: jeden nadrzędny zakres Hmin/Hmax z WCS 1 m, także gdy kontrola usługowa
jest niedostępna. GetMinMaxByPolygon jest kontrolą krzyżową w snapshocie;
`NMT_CROSSCHECK_DIFF` pojawia się ściśle powyżej 0,5 m. Bez rastra wartości pochodzą
z usługi z rzeczywistą rozdzielczością siatki i adnotacją o mniejszej dokładności.
PDF ma jeden zakres w tabeli 6.1; starsze wyniki z dwiema seriami są sprowadzane
do nadrzędnego rastra podczas odczytu, bez nadpisania zapisu. Zamrożona odpowiedź
`141801_4.0701.23/8` daje w prezentacji 118,269–118,959 m (deniwelacja 0,69 m).

AU-111: `SourceMetadata.data_as_of`, podstawa daty, jawny status known/unknown
i powód braku; pobranie pozostaje osobnym `fetched_at`. Obsługa dat ISO 19139,
Last-Modified, dat uchwał KIMPZP/RU oraz lokalnych metadanych POG; przy niepełnej
dacie jawny powód, nigdy czas pobrania w jej zastępstwie. „Stan na” jest w macierzy
UI i PDF. Reguły świeżości mogą wskazywać datę zestawu; UI i eksport stosują tę samą
podstawę. Metadane przechodzą do snapshotów i rejestru źródeł. Migracja **038** po
zastanym head **037**, bez zmian migracji historycznych. `terrain` 1.1, `quality`
1.2, nowa sygnatura cache i odświeżone mapowanie pól raportu. Zasady i ograniczenia:
[ADR-027](adr/ADR-027-pokrycie-wysokosci-i-daty-danych.md).

Weryfikacja i ograniczenia odbioru: [notatka AU-108–111](evaluation/au108-111-verification.md).

Końcowa weryfikacja 17.10.2026: backend **5266 passed, 0 failed**, pokrycie **95,31%**;
frontend **672 testy**, typecheck/lint/build zaliczone, pokrycie linii **99,05%**;
dodatkowy odbiór komponentu NMT na rzeczywistym snapshocie działki audytowej — zaliczony.
Pełny live smoke **30/30 HTTP 200, 0 × 5xx API, 0 błędów transportu klienta**, wszystkie
analizy `partial` (lokalne wydania POG trzech gmin poza korpusem, brak paczek BDOT10k
w bazie odbiorowej i niepełne wyniki usług). NMT WCS dostępny 30/30, **7 ostrzeżeń
`NMT_CROSSCHECK_DIFF`**, macierze jakości z poprawnymi odciskami 30/30, zero sekcji bez
daty i bez powodu jej braku. Niepotwierdzony dosłowny historyczny komunikat AU-110
„2 artefakty, 0,18 m²”; dostępna rzeczywista wersja ma jeden okruch 0,1081 m².
Smoke ujawnił także obsłużony wyścig pierwszej rejestracji źródła KIMPZP (1 ostrzeżenie
`MPZP_DOCUMENT_PERSISTENCE_FAILED`), pierwotnie opisany jako otwarta usterka w notatce odbioru.

## KIMPZP: współbieżna rejestracja dokumentów i trwałość cytowań (2026-10-17)

Naprawiono wyścig `SELECT → INSERT` w adapterze dokumentów: źródło, artefakt, wydanie
i akt są rejestrowane atomowo (`ON CONFLICT DO NOTHING`), z zachowaniem metadanych
istniejącego źródła. Blokady wierszy aktu i wersji synchronizują zapis do granicy
transakcji wywołującego. Identyczna ekstrakcja zachowuje ID jednostek prawnych,
do których odwołują się wcześniejsze analizy; zmieniona ekstrakcja nadal jest zapisywana.
Sześć regresji na pełnych 99 stronach rzeczywistej uchwały Kraków Stare Miasto obejmuje
niezależne połączenia PostgreSQL, zimne/istniejące źródło, ten sam/różne akty, powtórzenie
zapisu, metadane i rollback. Opis poprawki i ponownej weryfikacji:
[odbiór KIMPZP](evaluation/kimpzp-concurrency-verification.md).

Ponowna pełna weryfikacja: backend **5272 passed**, pokrycie **95,30%**, Ruff i kontrola
mypy zaliczone; frontend **672 passed**, pokrycie linii **99,05%**, typowanie/lint/build
zaliczone. Końcowy live smoke 30 działek: **30/30 HTTP 200, 0 × 5xx API, 0 błędów
transportu, 0 × `MPZP_DOCUMENT_PERSISTENCE_FAILED`** (poprzednio 1). Kontrola bazy:
jeden rekord `kimpzp`, 39/39 odwołań parametrów prowadzi do istniejących jednostek
właściwej wersji dokumentu; dwie wersje mają komplet 99/95 stron i 1550/1885 jednostek.
Wszystkie analizy nadal `partial` z powodu lokalnego pokrycia i braków usług opisanych
w odbiorze. Bazy testów i smoke były świeże i odseparowane; nie zmieniano zapisanych
wyników analizy w środowisku użytkownika.


## AU-202–204 / Task 23.2–23.4 — droga, zabudowa i pokrycie terenu (2026-10-17)

Przy rozpoczęciu tej pracy droga i zabudowa miały już ścieżkę API–UI–PDF–ZIP (ADR-025 i wcześniejszy protokół
`docs/evaluation/bdot10k-road-buildings-verification.md`). Potwierdzono to ponownymi testami. Uzupełniono brakujący
pomiar działki 141801_4.0701.23/8 na realnym wydaniu powiatu 1418: 10 budynków do 50 m (OnGeo: 11, inna migawka),
odległości zgodne z niezależnym odczytem geometrii w tolerancji 0,05 m. Brak pola prawnego dostępu do drogi pozostaje
chroniony testami; UI/API/PDF zawierają zastrzeżenie. Wskaźniki sąsiednich działek są jawnie unknown.

Dodano klasę `bdot_landcover`, import dwunastu klas PT, port i adapter PostGIS, obliczenia pól przecięć i udziałów
na działce oraz w pierścieniu 200 m, pomiar lasu i orientacyjne bufory 8/12/16 m. Dwanaście klas i kompletność importu
są w class_stats wydania; starszy import samych dróg/budynków daje no_coverage/LAND_COVER_NOT_IMPORTED.
Wynik jest zapisany w analyses.land_cover (migracja 039 po 038), macierz jakości ma sekcję land_cover ze źródłem bdot10k.
API, karta UI z warstwą i legendą, tabela i mapa PDF oraz warstwy ZIP używają tego samego snapshotu.
Luki/nałożenia geometrii powodują unknown; awaria źródła unavailable; braki danych nie dają zer.

Kontrakt land_cover/1.0, buildings/1.1, quality/1.3, completeness/1.2; RESULT_CONTRACT_VERSION unieważnia poprzedni cache.
Konfiguracja cache uwzględnia włączenie sekcji, promień lasu i limit kandydatów. Kontrakt i rzeczywiste zamrożone geometrie:
`docs/data_sources/land_cover_contracts.md`, `backend/tests/fixtures/source_contracts/bdot_land_cover/`.
Decyzja: `docs/adr/ADR-028-pokrycie-terenu-bdot10k.md`. Dokładne wyniki odbioru i ograniczenia:
`docs/evaluation/au202-204-acceptance.md`.

Wdrożenie wymaga migracji oraz ponownego importu pełnych paczek BDOT10k przez operatora. Mini-paczki fixtures są
wyłącznie do testów. Ta praca nie uzupełnia ani nie modyfikuje użytkowej bazy danych; weryfikacja działa na osobnym
PostGIS. Nie tworzono commitów.

Odbiór 2026-10-19: QGIS 4.2.3 niezależnie odczytał GML i potwierdził odległości/relacje dróg oraz
budynki, lasy, udziały i bufory dla 11 działek (tolerancja 0,05 m / 0,05 m²; sumy 100% ±0,01 pp).
Świeży live smoke po unieważnieniu cache tylko w izolowanej bazie: 30/30 HTTP 200, bez 5xx i błędów połączenia.
Wyniki i powtarzalne polecenia są w protokole AU-202–204.
Końcowa bramka: backend **5351 testów, 95,33% pokrycia**; frontend **683 testy, 98,98% linii**,
lint, typecheck i build produkcyjny. Ruff i mypy bez regresji.

## AU-112 / Task 22.12 — dokładny BK-602 (2026-10-17)

Wykonane w drzewie roboczym. [Odbiór BK-601–603](evaluation/bk-601-603-verification.md)
ma teraz wynik dokładny POG: **13 działek, 3 gminy** (Bielsko-Biała 7,
Legnica 5, Sopot 1), dwa identyczne przebiegi offline. Zamrożono surowe strony
WFS i geometrie EPSG:2180 z SHA-256. Wszystkie 30 działek pierwotnego korpusu
odpytano; 18 pustych odpowiedzi zachowano jawnie. Osobne rozszerzenie korpusu
zawiera działkę `226401_1.0002.2/66` z rzeczywistą odpowiedzią ULDK; pierwotne
etykiety i geometrie pozostają bez zmian. Centroid pomija strefę w **5/13**,
wskazuje inną niż dominująca w **1/13** (Legnica: centroid poza działką,
pominięcie 100%). Ograniczenie „RU nieosiągalny” zdjęto. Żądania: URN bbox
północ,wschód; krótki `srsName=EPSG:2180` dla odpowiedzi wschód,północ;
stronicowanie po 10 i `--resume` tylko dla nieudanych odczytów.

Produkcja `_canonical_crs` obsługuje legacy `gml/srs/epsg.xml#2180`; test
parsuje niezmienioną rzeczywistą odpowiedź RU. `NULL` był już odfiltrowywany
przez obecny adapter KIMPZP (`clean_value` zamiast usuniętej funkcji starego
`mpzp.py`); jawny test na odpowiedzi Pisza zamyka ten punkt audytu.
Nie zmienia się `AnalyzeResponse`, schemat bazy ani decyzja architektoniczna.

## AU-113 / Task 22.13 — adresy przed importem PRG (2026-10-17)

Wykonane w drzewie roboczym: **20/20** rzeczywistych zapisów adresu daje wynik
z fallbacku UUG, w tym **6/6** z audytu. Potwierdzono też 20/20 przez endpoint
API na bazie z pustym indeksem. Normalizacja NFC, odstępów, `ul.`/`ulica`,
`al.`, kolejności miejscowość–ulica i ulicy–numeru–miejscowości działa przed
żądaniem UUG. Nazwy gmin z zamrożonego PRG przywracają polskie znaki nazw
miejscowości (także wielowyrazowych). To pomocniczy słownik nazw, nie import
punktów adresowych; dla nieznanej nazwy są najwyżej 6 wariantów, bez
usuwania numeru. Nie gwarantuje to obsługi wszystkich wsi w Polsce.

`SearchPanel` czyta `/api/v1/search/addresses/status`; pusty indeks (także
aktywne wydanie bez rekordów) pokazuje „Wyszukiwanie ograniczone: indeks
adresowy niezaimportowany”. Błąd statusu nie jest utożsamiany z pustym indeksem.
Zmiana schematu JSON UUG, brak słownika lub niefinitywne współrzędne są błędem
dostawcy, nie sukcesem z pustą listą. Zamrożone surowe odpowiedzi z SHA-256:
`backend/tests/fixtures/uug/au113/`. Odtwarzalna sonda:
`backend/scripts/freeze_uug_address_cases.py`. Bez zmiany `AnalyzeResponse`
i bez nowej migracji.

## AU-201 / Task 23.1 — podstawa czterech grup BDOT10k (2026-10-17)

Dotychczasowy import dróg i budynków był już wdrożony. Zachowano równolegle
rozwijany import pokrycia terenu AU-204 (migracja 039) i uzupełniono
**`OT_SULN_L` → `bdot_powerlines`** (migracja **040**, po 039; EPSG:2180,
GiST, FK do wydania, walidacja kontraktu). Powiatowe wydanie obejmuje teraz
osie jezdni, budynki, 12 klas pokrycia terenu i linie energetyczne.
`bdot10k-import/3`, etykieta `-v3` umożliwiają uzupełnienie tego samego hash
paczki wcześniej zaimportowanego bez PT/SULN, zachowując stare wydania.

Pełne oficjalne paczki **1261, 0262, 2461** zaimportowano i powtórzono na
osobnej bazie: 52 138 osi, 140 456 budynków, 30 050 obiektów pokrycia i 1 052
linie. Import 23,70 / 2,39 / 6,97 s; ponowienie zwraca te same wydania
i liczności. Pomiary rozmiarów oraz decyzje opisuje
`docs/adr/ADR-029-bdot10k-import-czterech-warstw.md`; kontrakt dopisano do
[road_contracts.md](data_sources/road_contracts.md). Katalog `bdot10k` pozostaje
`contract_confirmed`, weryfikacja 17.10.2026. Mini-paczki kontraktowe trzech
powiatów zawierają niezmienione pełne klasy SULN i niezależny pomiar długości.

Kolejka z Task 22.7 obsługuje `bdot_county`; POST
`/api/v1/coverage/bdot10k/county/{powiat}/import` i formularz na ekranie pokrycia
zlecają import. Worker: `python -m app.modules.imports pog-sync --no-schedule`
(kolejka bez cyklicznego importu kraju). Pokrycie pokazuje liczności czterech
grup; brak klasy to `null`, potwierdzona pusta klasa to 0. Timeout podlega
ponowieniu, nieznany schemat zatrzymuje publikację. Sam import linii nie
wyprowadza napięcia w kV, stref prawnych ani nowej sekcji analizy uzbrojenia;
to podstawa wektorowa dla dalszej analizy. Istniejące sekcje dróg, budynków
i pokrycia terenu zapewniają ścieżkę API/UI/PDF/audyt. Weryfikacja zbiorcza
i artefakty tej sesji są w `docs/evaluation/results/au112-113/`.

### Ponowny odbiór AU-112, AU-113 i AU-201 — 2026-10-19

[Notatka odbioru](evaluation/au112-113-au201-verification.md) zawiera dowody,
manifesty testowanego kodu i instrukcje odtworzenia. Świeże wyszukiwanie przez
API przy pustym indeksie: **20/20**, w tym **6/6** zapytań audytu. Live smoke
30 działek z `--force-refresh`: **30/30 HTTP 200, 0 × 5xx, 0 braków odpowiedzi**.
Drogi, zabudowa i pokrycie są `available` na 16 działkach w trzech
zaimportowanych powiatach; pozostałe 14 ma `no_coverage`. Analizy pozostają
`partial` z jawnymi brakami innych źródeł i nieustalonymi pomiarami.

Powtórzono podpisane pobranie PDF i ZIP z API; manifest ZIP zgodny **11/11**,
kontrola renderu 38 stron PDF bez problemów z układem. Dowody nie zawierają
tokenów analizy ani podpisanych URL. Skan sekretów: **0 trafień**.
Weryfikacja korzystała z odizolowanej bazy i kopii repozytorium bez `.env`,
montowanej tylko do odczytu. Zachowano zmiany pokrycia terenu z drugiego czatu.

Pełny backend: **5351 passed**, pokrycie **95,33%**; po sześciu ostatnich zmianach
pokrycia terenu dodatkowo **81 passed** na końcowym snapshotcie. Frontend ponownie
w całości: **683 passed**, 97,99% instrukcji / 98,98% linii, lint, typy i build
zaliczone. Ruff bez zgłoszeń, mypy bez nowych zgłoszeń (17 w bazie / 17 bieżących).
Końcowy smoke po tych zmianach ponownie **30/30 HTTP 200, 0 × 5xx**.
Pełne logi i oba manifesty hashy wskazuje notatka odbioru. Zmiany pozostają
w drzewie roboczym; nie tworzono commitów ani nie wdrażano migracji na bazie użytkownika.

## Lokalne wdrożenie BDOT10k i AU-202–204 — 2026-10-19

Na późniejsze polecenie użytkownika zaktualizowano **główną lokalną bazę `dzialki`**:
037 → 038 → 039 → **040_bdot_powerlines**, po wykonaniu prywatnej kopii `pg_dump`.
Wcześniejsze dziewięć analiz zachowano bez zmian (identyczny skrót uporządkowanego JSON rekordów).
Siedem pełnych oficjalnych paczek (0221, 0262, 1261, 1418, 1465, 2461, 2816) daje
181 761 osi jezdni, 437 789 budynków, 115 968 obiektów pokrycia i 5 334 linie energetyczne.
Wszystkie 740 852 geometrie są poprawne, niepuste i w EPSG:2180. Ponowny import 1418 nie tworzy duplikatów.

Lokalny korpus: **30/30 HTTP 200, 0 × 5xx**; drogi, budynki i udziały pokrycia `available` na 30 działkach.
Pomiar lasu: 27 `available`, 3 `no_coverage/null` z powodu wyjścia obszaru wyszukiwania poza pokrycie powiatowe;
macierz jakości tych trzech sekcji jest `partial`. Pozostałe braki źródeł nadal utrzymują nagłówkowy status analiz
`partial`. Nie jest to potwierdzenie kompletności MPZP/POG/ISOK ani pokrycia kraju.

Po restarcie API/UI, snapshot/cache, PDF i ZIP zweryfikowano ponownie dla Góry Kalwarii oraz częściowego
zasięgu lasu w Bielsku-Białej. Poprawiono mylący opis `no_coverage` w PDF i dodano regresję na zamrożonej
rzeczywistej odpowiedzi. Aplikacja: <http://localhost:13000/>, API: <http://localhost:8000>;
lokalny plik override ustawia port i CORS, nie trafia do Git. Kontenery pozostawiono uruchomione.
[Protokół, polecenia i artefakty](evaluation/au202-204-local-deployment-2026-10-19.md).
Wszystkie zmiany nadal bez commitów. Powyższe wcześniejsze wpisy o izolowanych bazach opisują historyczny odbiór,
przed tym poleceniem wdrożenia.

## AU-205 / AU-206 — odległości powodziowe i obiekty GDOŚ (2026-10-21)

Sekcja powodziowa nie ogranicza się już do przecięcia. WFS HazardArea jest
sprawdzany w promieniu 1 km, a API zwraca osobny wynik Q10/Q100/Q500 ze stanem
`intersection|near|none_within_radius`, odległością od poligonu działki w
EPSG:2180 i promieniem wyszukiwania. Dla `141801_4.0701.23/8` niezależny pomiar
na żywej odpowiedzi z 20.10.2026 dał **163,395 m do Q10** (OnGeo: 164 m ± 5 m).
Ocena WORP nie jest zgadywana: RiskZone/ExposedElement potwierdzono w kontrakcie
INSPIRE, lecz nie potwierdzono równoważności produktu, więc wynik jawnie ma
`contract_required`.

GDOŚ obejmuje 14 warstw, w tym punktowe i powierzchniowe pomniki przyrody,
parki, rezerwaty, użytki, stanowiska, zespoły, Ramsar, korytarze ekologiczne i
elektrownie wiatrowe. Pomniki są sprawdzane w 200 m, pozostałe w 1 km. Ramsar,
korytarze i turbiny są wyłącznie informacją geometryczną, bez wyprowadzania
strefy prawnej. Jedna pozycja źródła „GDOŚ” trafia do wyniku i jakości.

Wywołania obu źródeł przechodzą przez wspólny port application
`EnvironmentalSectionPort` oraz adaptery infrastruktury `IsokWfsAdapter` i
`GdosWfsAdapter`. Geometria przekracza granicę modułu jako `GeometryPayload`, a
adapter odrzuca CRS inny niż EPSG:2180 przed I/O.

Kontrakt ryzyka ma wersję 2.0 i unieważnia starszy cache. Nowe pola są zapisane
w istniejących snapshotach JSON, więc nie dodano migracji po aktualnym head
`040_bdot_powerlines`. API, panel wyniku, warstwa punktowa MapLibre, PDF,
mapowanie pól i ZIP audytowy zachowują nowe pomiary. Decyzję i ograniczenia
opisuje [ADR-030](adr/ADR-030-odleglosci-srodowiskowe-i-kontrakt-worp.md), a
dowody odbiorowe: [AU-205/206](evaluation/au205-206-verification.md).

## Odświeżenie zależności po bramce `pip-audit` (2026-10-22)

Po opublikowaniu nowych wpisów bezpieczeństwa lock backendu został odświeżony
wyłącznie dla `certifi` (**2026.7.22 → 2026.10.19**) i `Pillow`
(**12.3.0 → 13.0.0**), razem z hashami wszystkich artefaktów. Obrazy `runtime`
i `test` budują się z `--require-hashes`; audyt obu locków nie zgłasza znanych
podatności, a `pip check` nie wykrywa konfliktów. Testy OCR, rastrów i map:
**81/81**, pełny backend: **5367 passed**, 3 deselected, 0 failed, pokrycie
**95,27%**. Zmiana nie modyfikuje kontraktu API ani danych analiz.

## AU-205 / AU-206 — powtórna weryfikacja na żywych usługach (2026-10-27)

Odbiór z 21–22.10 powtórzono na działce `141801_4.0701.23/8` i `281604_5.0011.107`
w izolowanym stosie z żywymi ISOK i GDOŚ. Kryteria akceptacji potwierdzono:
Q10/Q100/Q500 = **163,395 / 150,741 / 144,385 m**, OChK „Warszawski” **100%**
(1199,011 m²), brak pomników przyrody w 200 m, po jednym wpisie `isok` i `gdos`
w rejestrze źródeł i macierzy jakości, a WORP jawnie `contract_required`.

Powtórka ujawniła cztery luki, które domknięto bez zmiany kontraktu API (wersja
ryzyka nadal 2.0):

- **Live smoke** (`backend/scripts/live_smoke_corpus.py`) nie streszczał sekcji
  ryzyka. Raport ma teraz rozkłady `flood`, `nature` i `WORP` (status + relacja albo
  powód awarii), więc awaria źródła jest widoczna osobno od `none_within_radius`.
  Korpus 30 działek **nie zawiera** działki odbiorowej Góra Kalwaria, więc przebieg
  30/30 nie sprawdzał kryterium 164 m; do tego służy manifest z dwoma przypadkami.
- **ISOK** zwraca dla BBOX-u działki odbiorowej wewnętrzny `NullPointerException`
  jako HTTP 400 przy ok. połowie pierwszych prób (5 z 11). Adapter ponawia ten
  przypadek, `ISOK_MAX_ATTEMPTS` = 3 (wcześniej 2: ok. 1/4 analiz traciła sekcję).
- **GDOŚ**: pojedyncze przejściowe HTTP 500 jednej z 14 warstw unieważniało atomową
  sekcję; 500 jest teraz ponawiane.
- **UI**: lista odległości używała klucza React zbudowanego z `layer_name`, który
  powtarza się dla Q10/Q100/Q500 (`flood-nz-core:HazardArea`). Klucz zawiera teraz
  także kategorię; dodano test regresyjny (pada na starym kodzie).

Wynik po poprawkach: 6 z 6 kolejnych analiz działki odbiorowej na żywo z ISOK
`available`; HTTP 200 dla PDF (33 strony, odległości, nota WORP, pisownia „GDOŚ”) i
ZIP (9/9 plików zgodnych z manifestem). Live smoke 30 działek: 30/30 HTTP 200, 5xx = 0,
powódź `available` dla 26, przyroda dla 28; cztery działki z Krakowa nie mają sekcji
powodziowej, bo ISOK zwraca ok. 59 MiB przy limicie 32 MiB (ograniczenie źródła obecne
już przy buforze 0 m, otwarta decyzja w protokole). Backend: **5376 passed**, 3 deselected, 0 failed, pokrycie **95,27%**;
frontend: typecheck, lint, **685 testów w 59 plikach**, pokrycie 97,96% / 91,22% /
98,97% / 98,99% i `next build`. Szczegóły i otwarte decyzje:
[AU-205/206](evaluation/au205-206-verification.md), [ADR-030](adr/ADR-030-odleglosci-srodowiskowe-i-kontrakt-worp.md).


## AU-210, AU-211, AU-212 — parametry i pliki obrysu, teren złożony, EGiB nieosobowe (Task 23.10–23.12, 2026-10-28)

Stan na drzewie roboczym nad `e261f95` (niezacommitowany). Decyzje: [ADR-031](adr/ADR-031-teren-zlozony-pliki-obrysu-i-egib-nieosobowe.md),
protokół odbioru: [AU-210–212](evaluation/au210-212-verification.md), kontrakt EGiB: [`egib_contracts.md`](data_sources/egib_contracts.md).

**AU-210 — parametry geometrii, wierzchołki, pliki.** `GeometryMetrics` ma dodatkowo długość, szerokość (z `minimum_rotated_rectangle`) i
współczynnik kształtu `4πP/O²`; odpowiedź zawiera numerowaną tabelę wierzchołków (nr, X/Y w 4326 i 2180, długość odcinka, adnotacja
o źródle). `GET /analyze/{id}/export/{gpx|csv|txt|kml|geojson}?crs=2180|4326&access_token=…` generuje pliki wyłącznie z zapisanego
snapshotu (bajty deterministyczne). GPX 1.1 i KML 2.2 istnieją tylko w WGS84 (`crs=2180` → 422); CSV, TXT i GeoJSON w obu układach.
Pliki trafiają do paczki audytowej (`exports/`, sumy SHA-256 w manifeście, eksporter `audit-exporter/1.8.0`) i podlegają
`redistribution` źródła geometrii; tabela wierzchołków w `analysis.json` jest wtedy zastąpiona liczbą. Sekcja w UI (tabela, przyciski
pobierania) i w PDF. Dla `23/8`: pierścień 6 pozycji (5 punktów), obwód 137,848 m, pole 1199,011 m².

**AU-211 — teren z kilku działek albo wielokąt.** Nowe metody żądania `parcels` (2–20 działek) i `polygon` (≤500 wierzchołków, ≤100 ha),
naruszenie limitu lub nieprawidłowy wielokąt → 422 z powodem (wielokąt użytkownika nie jest naprawiany automatycznie, działki z ULDK
tak). Analiza działa na sumie w EPSG:2180, a wynik ma rozbicie na działki składowe dla stref MPZP i POG (pozostałe sekcje liczone są na całej sumie). Klucz cache i
single-flight: SHA-256 znormalizowanej geometrii (`MULTI-…` / `POLY-…`, siatka 0,01 m), zapisywany w `parcels.parcel_identifier`
(poszerzone do 80 znaków, migracja `041_area_analysis`). Etykieta terenu jest wyłącznie prezentacją. UI: zakładka „Teren” w panelu
wyszukiwania (lista działek, rysowanie wielokąta na mapie), sekcja „Skład terenu” w wyniku i w PDF. `23/7 + 23/8` = 2398,116 m²
(kryterium 2399 ± 1 m²).

**AU-212 — nieosobowe dane EGiB.** Sekcja `egib` z listy dozwolonych atrybutów (powierzchnia urzędowa, użytki/klasy gleby), osobno dla
każdej działki, ze statusami rozłącznymi; status sekcji to najgorszy status działki. Atrybuty osobowe (grupa rejestrowa, właściciele,
księgi wieczyste) nie są żądane (`PROPERTYNAME`), zapisywane ani pokazywane, także gdy usługa zwróci je mimo ograniczenia; chroni to
test własności po schemacie OpenAPI i test e2e z „niesforną” usługą. **Spike SW1 zakończył się warunkiem stopu**: żaden zbadany powiat
(Warszawa 1465, Legnica 0262) nie publikuje wartości, tylko puste kolumny, więc `egib_powiat_wfs` ma w katalogu `contract_required` i
`resources: []`, a analiza zwraca `no_coverage` / `EGIB_CONTRACT_REQUIRED` bez żądania sieciowego. Pełna ścieżka (adapter WFS z
`sortBy`, kontrakt jednostek, zapis, jakość, raport, UI, ZIP) działa po dopisaniu zasobu do katalogu; parser był sprawdzany na
rekordach **syntetycznych** w rzeczywistej strukturze odpowiedzi. Migracja `042_egib_section`.

**Wersje i kontrakt.** `geometry-v1.1`, `area-v1.0`, `egib-v1.0`, `quality-v1.4` (13 sekcji macierzy jakości), `completeness-v1.3`
(sekcja `egib` jest „poza zakresem” dla `EGIB_CONTRACT_REQUIRED` i `EGIB_NOT_RECORDED`, żeby nie blokowała statusu `complete`) w
`RESULT_CONTRACT_VERSION`; cache sprzed zmian nie jest trafieniem. Head Alembic: `042_egib_section` (po `040_bdot_powerlines`).

**Weryfikacja (2026-10-28).** Backend: **5498 passed**, 3 deselected, pokrycie **95,32%**, ruff i mypy bez nowych uwag. Frontend: lint,
typecheck, **749 testów w 67 plikach**, pokrycie 98,02% / 91,47% / 98,95% / 99,02%, `next build`. Walidacja XSD plików GPX i KML w
testach (nowa zależność dev `lxml`), pliki otwarte przez OGR/GDAL; QGIS i aplikacja GPS nie były uruchamiane. Live smoke korpusu 30
działek: 30/30 HTTP 200, 5xx = 0; teren złożony i wielokąt na żywych usługach bez 5xx. Powiaty 0221, 1261, 2461 i 2816 nie zostały
zbadane pod kątem EGiB.

**Uwagi niezwiązane z tym zadaniem (nie naprawiane).** `pip-audit` na `requirements-dev.txt`: `filelock 4.0.12` (3 CVE, taki sam wynik
na locku sprzed zmian) — krok CI `pip-audit` zakończy się niepowodzeniem do czasu decyzji o podniesieniu zależności. Krytyczna
podatność `next` zgłoszona przez `npm audit` przy odbiorze została usunięta osobno (niżej). Otwarte decyzje właściciela: ADR-031,
sekcja „Do potwierdzenia”.

## Podniesienie `next` 16.3.8 → 16.4.3 (2026-10-28)

Na prośbę właściciela, po tym jak `npm audit --omit=dev --audit-level=high` zaczął zgłaszać krytyczną podatność `next 16.0.0–16.4.0`
(RCE w optymalizatorze obrazów z SVG, DoS w Server Actions, RCE w funkcjach `use cache`). `frontend/package.json` (wersja przypięta
dokładnie) i `package-lock.json` (generowany `npm@11`, zmienione tylko `next` i `@next/*` oraz metadane `libc`). Wynik: `npm audit
--omit=dev --audit-level=high` — **0 vulnerabilities**; lint, typecheck, **749 testów w 67 plikach**, pokrycie 98,02% / 91,47% /
98,95% / 99,02%, `next build` poprawny; obraz produkcyjny uruchomiony i sprawdzony w przeglądarce (worker MapLibre serwowany jako
`application/javascript`, kafle rysowane — to wada, której testy jednostkowe nie wykrywają, patrz AU-010). Pełny `npm audit` (z
zależnościami dev, informacyjny) zgłasza 5 uwag (`@vitest/mocker`, `undici`, `zod` i pochodne) — bez zmian w tym kroku. Zmiana nie
jest zacommitowana.


## BK-801–BK-806 — widok 3D, konteksty opcjonalne P2 i harmonogram importu krajowego (2026-11-05)

Stan na drzewie roboczym nad `e261f95` (niezacommitowany, niewypchnięty). Decyzje: [ADR-032](adr/ADR-032-widok-3d-i-konteksty-opcjonalne-p2.md)
(widok 3D i konteksty opcjonalne), [ADR-033](adr/ADR-033-harmonogram-importu-krajowego.md) (harmonogram importu); protokół odbioru:
[BK-801–806](evaluation/bk-801-806-verification.md); instrukcja operacyjna: [`operations/imports.md`](operations/imports.md).

**BK-801 — widok 3D.** Kafle `raster-dem` (Terrarium) z NMT GUGiK (REST `GetHByPointList`, bo WCS GRID1 nie działał 2026-11-04) serwuje
`/api/v1/map/terrain/{z}/{x}/{y}.png`; zakres demonstracji to 7 gmin korpusu, poza nim 404 i widok 2D. Ekstruzja stref wg
`max_building_height_m` (1:1), brak parametru ≠ 0 m. Kontrolki: 2D/3D, pochylenie, przewyższenie terenu, reset, panel źródeł.

**BK-802–BK-805 — konteksty opcjonalne.** Zapis w `analyses.optional_contexts` (migracja `043_optional_contexts`, wersja pakietu `ctx-v1.2`
w kluczu cache). Rynek (RCN, WFS GUGiK) działa: filtry okna/promienia/rodzaju, deduplikacja, mediana i kwartyle, próba < 5 ukrywa
statystyki, jednostka powierzchni wykrywana z geometrii (Legnica m², Kraków/Pisz ha). Dostępność (BK-803) i pozwolenia (BK-804) mają status
`research` — kod odmawia uruchomienia bez potwierdzonego dostawcy/API. Macierz BK-805: 3 z 8 klas włączone (hydrogeologia GZWP, lasy,
nasłonecznienie), 5 `research`. Sekcje są poza macierzą jakości i kompletnością; źródło RCN jest zapisywane tylko, gdy usługa była odpytana.

**BK-806 — import krajowy.** Migracja `044_import_scheduler` (partycje źródło+TERYT, manifesty wydań, pamięć alertów); kolejka z
dzierżawą, `SKIP LOCKED` i advisory lockiem, checkpointy, backoff, limity hosta i budżet pobierania, manifest atomowy z wycofaniem,
alerty bez spamu, CLI `python -m app.modules.imports scheduler …` (profil compose `scheduler`), panel `/operations` i API
`/api/v1/operations/imports` (tylko klucz administracyjny). Na żywo: 462 partycje z katalogu RU, 5 wykonanych, manifest pilotażowy.

**Weryfikacja (2026-11-05).** Backend: **5693 passed**, 1 flake czasowy w `test_analysis_singleflight` (niezwiązany z P2, po osobnym uruchomieniu 13 passed), 3 deselected, pokrycie **95,26%**; ruff i bramka mypy bez nowych uwag. Frontend: typecheck, lint, **835 testów w 80 plikach**, pokrycie 98,01% / 91,52% / 98,65% / 98,94%, `next build`. Żywa weryfikacja w osobnym projekcie compose na klonie bazy po imporcie krajowym POG (żywe ULDK, NMT, RCN, GZWP, KIMPZP, RU); head Alembic `044_import_scheduler`. Nie uruchamiano pełnego importu krajowego ani live smoke korpusu 30 działek.

**Otwarte decyzje właściciela:** licencja i redystrybucja RCN (`derived_only`), dostawca tras/POI, zgoda na pobranie plików GUNB, źródła dla
5 klas BK-805 w statusie `research`, bramka BK-705, zakres i budżet pełnego importu krajowego — szczegóły w protokole odbioru.

### BK-801–806, iteracja 2 (2026-11-05): dostawcy rządowi zamiast `research`

Decyzje: [ADR-034](adr/ADR-034-dostawcy-p2-zrodla-rzadowe.md); protokół: [BK-801–806](evaluation/bk-801-806-verification.md), sekcja „Iteracja 2”.

* **BK-802 — m².** Jedna jednostka powierzchni w całym wyniku RCN (obserwacje, mianownik, mediana powierzchni próby `median_area_sqm`, API, raport PDF, widok);
  jednostka źródła (ha/m2) tylko jako ślad (`source_area_units`). Schemat `market` 1.1 czyta snapshoty 1.0.
* **BK-804 — pliki CSV GUNB (`production`).** Pobrano i oceniono dwa pliki (Małopolska 526 205 wierszy, zgłoszenia 2022+ 945 337); import do PostgreSQL
  (migracja `045_building_permits`), partycje `woj-02…32`, `zgl-2016-2021`, `zgl-2022-up`, atomowa wymiana, 0 B przy niezmienionym pliku; status decyzji
  `registered` (plik nie rozróżnia pozwolenia/odmowy/uchylenia); inwestor, projektant i tekst wolny nie są czytane. Na żywo: Małopolska 524 974 rekordy w 23 s,
  zgłoszenia 2022+ 942 949 w 32 s; działka w centrum Krakowa miała 11 dokumentów.
* **BK-803 — BDOT10k (`production`).** Graf z osi jezdni, punkty usług z funkcji budynków (szkoły, zdrowie, handel); izochrony 5/10/15 min osobno pieszo i
  samochodem, odcinki dojścia do sieci w czasie i długości, izochrony obcinane granicą sieci oznaczane. Przystanki (`OT_OIKM_P`) i ścieżki piesze (`OT_SKRP_L`) są
  w paczce, ale nie są importowane (kategoria `stop` jawnie niepoliczona).
* **BK-805 — 6 z 8 klas.** Włączone: hałas (Ekoportal, mapy 2017), geologia (atlas PIG-PIB), jakość powietrza (stacje GIOŚ, kontekst punktowy) oraz wcześniejsze
  hydrogeologia, lasy, nasłonecznienie. `research`: osuwiska (SOPO tylko WMS) i gleby (EGiB bez wartości).
* **Iteracja 3 (rekomendacje przyjęte przez właściciela):** import `OT_OIKM_P` (przystanki) i `OT_SKRP_L` (ścieżki piesze) z BDOT10k (migracja `046_bdot_network`, wydania
  sprzed zmiany uzupełniane w miejscu); dostępność liczy przystanki i korzysta ze ścieżek pieszych (T-skrzyżowania dzielą odcinki); harmonogram dla `gunb_rwdz` i `bdot10k` z osobnymi
  okresami odświeżania (usługi compose `import-scheduler-gunb`, `import-scheduler-bdot`); cache warstw hałasu z dokańczaniem w tle; szkice wniosków o dane SOPO i EGiB
  (plik `docs/data_sources/wnioski-o-dane.md` nie trafił do repozytorium i zaginął — szkice do ponownego przygotowania; nic nie wysłano).
* **Skrypty i migracje:** migracje 045 i 046; `capture_gunb_fixtures.py`, `capture_environment_fixtures.py`; harmonogram: `scheduler seed --source gunb_rwdz`.

## MP-06 — indeks offline aktów MPZP z wersjonowaniem i kolejką przeglądu (2026-11-24, pierwszy przyrost)

Decyzje i model: [ADR-037](adr/ADR-037-indeks-offline-aktow-mpzp-wersje-i-kolejka-przegladu.md); operacje: [mpzp-index.md](operations/mpzp-index.md).

* **Dane:** migracja `047_mpzp_index` (akt → wersja → strefa → wartość z dowodem → status przeglądu `auto|auto_agreed|needs_review|reviewed|rejected`,
  dziennik decyzji, kolejka indeksowania wg ruchu). Wersja = skrót SHA-256 dokumentu + zbiór aktów zmieniających + wersja parsera; jedna aktywna na akt.
* **Wsad:** `python -m app.modules.planning mpzp-index index|drain-queue|recheck` (wstrzykiwany `fetcher`, parser `v3` bez modelu, wszystkie strefy aktu,
  idempotentny); zmiana skrótu albo nowy akt zmieniający unieważnia wersję przed nowym odczytem.
* **Odczyt w analizie** (`MPZP_INDEX_ENABLED`, domyślnie `false`): sekcja MPZP z indeksu bez pobierania i parsowania; `index_ref` (wersja, data odczytu, status
  przeglądu, oznaczenie) przy każdej wartości; akt spoza indeksu — tor w żądaniu bez zmian + wpis do kolejki. `MPZP_RESULT_SCHEMA_VERSION` 3.2 → **3.3**.
* **Przegląd:** CLI i API `/api/v1/operations/mpzp-review/*` (klucz `X-Admin-Key`, fail closed); UI poza zakresem.
* **Decyzje właściciela (ADR-037):** D-1, D-5…D-10 rozstrzygnięte (2026-11-25 i 2026-12-04: publikacja `auto` + `needs_review`, bez wygaszania wersji
  niezweryfikowanych, odsiew symboli zachowawczy); D-2, D-3 przyjęte warunkowo; **otwarta tylko D-4** (prawnik). Rejestr: `research/mpzp-owner-decisions-2026-11-25.md`.
* **Przyrost 2 (2026-11-25, migracja `048_mpzp_index_ops`, `MPZP_RESULT_SCHEMA_VERSION` **3.4**):** `recheck` co 24 h liczony po ostatniej próbie; dokument niedostępny nie unieważnia wersji, po 3 kolejnych
  porażkach wersja jest „niezweryfikowana od <data ostatniego udanego sprawdzenia>” (`index_ref.unverified_since`/`verification_label`, ostrzeżenie `MPZP_INDEX_UNVERIFIED`); dzierżawy kolejki i aktów
  (`FOR UPDATE SKIP LOCKED`); lister aktów gminy z RU (`mpzp-index index --teryt <6 cyfr>`, adapter `ru_mpzp_acts`, kolejka z powodem `ru_listing`); przenoszenie przeglądów na nową wersję
  przy identycznej strefie, wartości, jednostce, warunku i cytacie (`index_ref.review_carried_from`, dziennik `carry`/`carry_denied`); odsiew fragmentów symboli złożonych (Legnica `1KD` + `L1/2`)
  ze statystyką pominiętych; przykładowy cron w `operations/mpzp-index.md`. Szczegóły i nowe decyzje D-6…D-10: ADR-037, aneks „Przyrost 2”.
* **Kolejne kroki:** harmonogram BK-806 zamiast crona hosta (partycje, backoff, alert o starzeniu), UI przeglądu, test sparowany jakości na zbiorze ślepym (MP-01), `auto_agreed` z MP-07/MP-08.

## Pytania projektowe MP — decyzje właściciela (2026-12-04)

Właściciel odpowiedział na 12 pytań projektowych dla zadań MP-01…MP-17 (rejestr `research/mpzp-owner-decisions-2026-11-25.md`, część 4;
zmiany zakresu w `research/mpzp-parser-backlog.md`). Bez zmian w kodzie.

* **Potwierdzone bez zmian:** dokument bez symbolu strefy — kod bez wstrzymania analizy; publikacja z indeksu `auto` + `needs_review`; wersje
  „niezweryfikowane od” nie wygasają; odsiew fragmentów symboli zachowawczy; `both_acceptable` = A wymagane, B dopuszczalne.
* **Zbiór ślepy (MP-01):** anotuje właściciel (A) i druga osoba (B, do wskazania), rozstrzyga właściciel — odstępstwo z zabezpieczeniami w
  `evaluation/mpzp_annotation_protocol.md` pkt 19.3 (w okresie anotacji brak zmian parsera; asystent nie widzi treści zbioru).
* **Zawężenia:** MP-08 bez drugiego odczytu OCR (skany zawsze do przeglądu, zostaje miara jakości strony i wycinek obrazu); MP-12 w pierwszym
  przyroście tylko tabele w PDF tekstowych; MP-13 przełączenie na `v3` wyłącznie po pełnej bramce na etapie 2 (≥ 60 dokumentów); MP-07 dopiero po
  zbiorze ślepym, offline, z limitem kosztów.
* **Nowe zadanie MP-18:** teksty uchwał zmieniających w indeksie offline (w żądaniu zostaje `MPZP_ACT_TEXT_MAY_BE_AMENDED`).
* **Nadal otwarte:** druga osoba do anotacji; opinia prawna (cytaty, ZPI); pisma do MSIP Kraków i wydawcy dzienników; cron strażnika RU i indeksu;
  wykaz gmin zasilających RU.


## Zadania MP wykonane 2026-12-06 (MP-08, MP-12, MP-16, MP-18, wykaz gmin RU)

Decyzje i szczegóły: [ADR-038](adr/ADR-038-tabele-skany-zmiany-planu-i-wykaz-gmin-ru.md); jak domknąć pozostałe luki:
[mpzp-gaps-remediation-report.md](research/mpzp-gaps-remediation-report.md). Akceptacja jakości każdego zadania czeka na zbiór ślepy MP-01.

* **Wersje:** leksykon `quantity-lexicon/1.1`, parser `mpzp-parser/3.3-det` (blokowy `3.3-det+scope.6`), odczyt indeksu `…+amendment-scope/1`,
  `MPZP_RESULT_SCHEMA_VERSION` **3.5**; kalibracja, migawka trybów i złote odpowiedzi odświeżone.
* **MP-16:** „wysokość elewacji lub attyki budynku”, „wysokość kalenicy budynku”, wtrącenie „liczona do wysokości kalenicy…”; `mpzp_live` recall `v3` 0,936 → 0,973.
* **MP-12:** tabele macierzowe (strefa × parametr) w PDF tekstowych w trybie `v3`; wartości ze spłaszczonego tekstu tabeli usuwane; wartości z komórek zawsze do przeglądu.
* **MP-08:** jakość strony skanu (`good`/`weak`/`unreadable`, progi wstępne), `evidence_region`, wycinek `GET /api/v1/operations/mpzp-review/values/{id}/evidence.png`.
* **MP-18:** indeks czyta teksty uchwał zmieniających; strefy zmienione do przeglądu, nowe brzmienie jako wartość, niepewność → cały akt do przeglądu.
* **Wykaz gmin RU (pkt 3.6):** 18 526 aktów MPZP w 1 042 gminach (`backend/app/data/ru_mpzp_coverage.json`, `scripts/build_ru_mpzp_coverage.py`); kod `MPZP_RU_FEED_ABSENT`.
* **Cron (pkt 3.5):** szablon `deploy/cron/dzialki-mpzp.cron` i instalator `scripts/install_mpzp_cron.sh` (domyślnie podgląd) — **niezainstalowane**.
* **UI:** krótkie oznaczenie źródła wartości (tabela, zmiana planu, słaba strona skanu) w tabeli parametrów strefy.

## AU-014 / Task 21.14 — zasilenie danymi demonstracyjnymi (2026-12-08)

Jedna komenda `scripts/demo_seed.sh` (albo `docker compose --profile demo run --rm demo-seed`; pakiet `backend/app/demo_seed`, usługa `demo-seed` w Compose)
importuje POG czterech gmin (Bielsko-Biała, Legnica, Cieszyn, Sejny — `pog-national --terc`), buduje indeks adresowy ograniczony do ich TERYT bez zawężania
istniejącego wydania i weryfikuje wynik przez API (stan mapy POG, pokrycie, podpowiedzi „Miasto, Ulica N” i „Ulica N Miasto” z lokalnego indeksu).
Kody wyjścia 0/1/2/3 jak w `app.modules.imports`. Dokumentacja i pomiary: [operations/demo.md](operations/demo.md).

* **Stan faktyczny (żywe usługi, czysta baza):** pierwszy przebieg 58 s (POG 29,6 s, adresy 28,1 s, kontrola 0,6 s; 1 min 15 s ze startem kontenerów), drugi 32 s bez nowych danych (idempotentny).
* **Gminy:** tylko Bielsko-Biała i Legnica z korpusu mają POG i mieszczą się w limicie słownika; Kraków, Pisz, Ruciane-Nida i Czarny Bór nie mają aktu POG w RU,
  a paczka adresowa Warszawy przekracza limit 2 GiB po rozpakowaniu (przebieg próbny z Warszawą zakończył się kodem 1) — stąd Cieszyn i Sejny spoza korpusu.
* **Nie zrobione:** rozgrzewanie cache analiz korpusu (nie jest tanie). Testy: `backend/tests/test_demo_seed.py` (44, pokrycie `app.demo_seed` 99%). Bez migracji i bez ADR.


## BK-604 / Task 27.1 — wstrzykiwanie awarii w całym `/analyze` (#352, 2026-12-08)

Macierz źródło x scenariusz na pełnej ścieżce `POST /analyze` (`backend/tests/failure_matrix.py`, `backend/tests/test_failure_injection_analyze.py`; prawdziwa baza PostGIS,
sieć tylko przez `respx` z zamrożonych odpowiedzi `tests/fixtures`, host spoza allowlisty i niezamrożone żądania są liczone jako błąd). 16 źródeł (ULDK, KIMPZP, RU: akty i POG, ISOK, GDOŚ,
NMT REST i WCS, podgląd KIUT, dokument uchwały, KIUT wektor, POG/BDOT/pokrycie terenu/EGiB lokalne) x 15 scenariuszy = 240 komórek, z czego 114 N/A z uzasadnieniem i 126 zastosowanych.
Każda komórka sprawdza: HTTP 200 (ULDK: kontrolowany błąd z `request_id`, bez zapisu analizy), sekcja `unavailable`/`unknown` zamiast `no_match`, kod ostrzeżenia, nietknięte
niezależne źródła, snapshot = odpowiedź, awaria nie jest cache'owana jako pusty wynik, powrót do stanu zdrowego po `force_refresh`, treść PDF z `/report/{id}`. Do tego 8 kontroli
„poprawna pusta odpowiedź daje brak wyniku”. Wyniki (JSON/CSV/README, generowane z przebiegu testu przez `FAILURE_INJECTION_OUT`): [evaluation/results/failure-injection/](evaluation/results/failure-injection/README.md).

* **Poprawki produkcyjne znalezione przez macierz** (testy regresji: `backend/tests/test_failure_injection_regressions.py`): (1) KIMPZP — ucięta tabela i strona błędu bramy HTML nie są już „brakiem planu”;
  (2) KIMPZP/`mpzp.py` — limit rozmiaru odpowiedzi; (3) parser GML — poprawny XML niebędący kolekcją WFS (np. XHTML bramy) rzuca `GmlResponseError` zamiast zwracać 0 cech (ISOK/GDOŚ „brak obiektów”);
  (4) KIUT podgląd — przekierowanie, odpowiedź ponad limit i ucięty HTML dają `unknown`, nie `not_covered`; (5) ULDK — geometria w układzie innym niż `SRID=2180` jest odrzucana.
* **Decyzje świadome (komórki oznaczone w wynikach):** pusta odpowiedź KIUT 200 pozostaje `not_covered` (kontrakt `test_kiut_coverage`); ExtentError WCS = `no_coverage`. Awaria KIUT/POG jest w pamięci procesu tylko przez krótki ujemny TTL (5 min / `ru_pog_cache_negative_ttl_seconds`).
* **Nie objęte:** scenariusze UI z listy #243 należą do E2E w przeglądarce (#336). Bez migracji, bez zmiany pól `AnalyzeResponse`, bez ADR.

## BK-701 / Task 24.10 — E2E w przeglądarce i regresja wizualna (#336, 2026-12-08)

Playwright 1.65.2 (obraz `mcr.microsoft.com/playwright:v1.65.2-noble` przypięty skrótem) na pełnym stosie bez internetu: `docker-compose.e2e.yml` (PostGIS, backend, frontend, runner; sieć `internal`),
`backend/tests/e2e_server.py` (niezmieniona aplikacja + zamrożone odpowiedzi wszystkich usług zewnętrznych, API sterujące), `frontend/e2e/` (25 testów, w tym 10 zrzutów wzorcowych w `__screenshots__/`).
Jedno polecenie: `npm run e2e` w `frontend` (`scripts/e2e.sh`, projekt Compose `dzialki-e2e`, sprząta tylko siebie); w CI zadanie `e2e` z artefaktami awarii (ślady, zrzuty, logi). Egress blokują dwie warstwy
(przeglądarka: przechwycenie żądań; backend: odpowiedź 599 i lista naruszeń) oraz sieć `internal`; niezamrożone żądanie kończy test porażką. Opis, katalog danych i ograniczenia: [operations/e2e.md](operations/e2e.md).

* **Poprawka produkcyjna znaleziona przez E2E:** na 1280×800 panel POG przykrywał przycisk „Dodaj do terenu” (`.map-controls` `max-height`, `frontend/app/globals.css`).
* **Ograniczenia:** konteksty P2 (RCN, PGI/GIOŚ/ekoportal) wyłączone w stosie E2E; kafle WMS przezroczyste; tryb ręcznego symbolu osiągalny tylko z kontraktu JSON (żaden zapisany HTML KIMPZP go nie wywołuje);
  wielostrefowość z lokalnego wydania MPZP zasianego przy starcie. Na mobile stos wyniku nachodzi na górę panelu POG (nienaprawione, do decyzji właściciela). Bez migracji i bez ADR.

## BK-702 / BK-703 / Task 27.5 — testy bezpieczeństwa źródeł i monitor dryfu kontraktów (#356, 2026-12-09)

**Testy bezpieczeństwa** (`backend/tests/test_parser_security.py`, ok. 200 przypadków): złośliwe wejścia przechodzą przez prawdziwe ścieżki — klient OGC/RU (`OgcClient`), pobieranie dokumentów BIP i
POG (`mpzp_fetch`, `pog_fetch`), KIMPZP (`mpzp.py`, parser GetFeatureInfo), ULDK, słownik adresowy, pobieranie BDOT10k i plików GUNB, `safe_archive`, parsery GML/XML/GeoJSON, PDF i tekst parametrów
planu. Wektory: SSRF (loopback, sieci prywatne, link-local, 100.64.0.0/10, IPv6/IPv4-mapped, liczbowe zapisy IP, schematy `file:`/`ftp:`/`javascript:`/`data:`), host spoza allowlisty i obejścia
(`host.evil`, `user@host`, port), przekierowanie poza allowlistę i pętla przekierowań, XXE, DTD, billion laughs (także w UTF-16), nadmierne zagnieżdżenie XML/JSON/HTML, Zip Slip (w tym
backslash i dowiązanie), zip bomb (współczynnik, rozmiar, liczba wpisów), uszkodzony i zaszyfrowany ZIP, limity rozmiaru odpowiedzi (nagłówek i strumień), niedozwolony Content-Type, paginacja WFS
(limit stron i cech, powtórzona strona, absurdalne `numberMatched`), HTML z JS, PDF ze skryptem, obce jednostki i absurdalne wartości parametrów planu. Każdy kończy się kontrolowanym błędem domenowym
lub statusem `unavailable`/`unknown`, bez żądań poza atrapami (respx) i bez zapisu poza katalogiem roboczym; osobne testy dowodzą, że poprawne XML/GML/ZIP/PDF nadal przechodzą.

* **Poprawki produkcyjne znalezione przez testy (każda z testem regresji):** (1) `parse_xml_root` — kontrola DTD na bajtach omijana przez UTF-16/UTF-32, teraz odrzucane; (2) `OgcClient.fetch_wfs` — poprawny XML
  niebędący `FeatureCollection` (XHTML bramy z HTTP 200) dawał kompletny wynik „0 cech” (= brak ograniczenia), teraz błąd kontraktu; (3) parser KIMPZP — zagnieżdżone tabele (100 poziomów ok. 5 s, 200 ok.
  37 s) i bardzo głęboki JSON (`RecursionError`) — teraz `unknown`; (4) `gml.py` — głęboko zagnieżdżony GML dawał `RecursionError` (surowy 500), teraz `GmlResponseError`; ten sam `RecursionError` dla JSON
  w ścieżkach POG, KIUT, GeoJSON GML, RU i kontekstów GIOŚ/geologia; (5) strażnik IP w `OgcClient` i `mpzp_fetch` nie blokował 100.64.0.0/10 (CGNAT, metadane części chmur) — dodane `not is_global`;
  (6) `safe_archive` i słownik adresowy — uszkodzony strumień deflate, zaszyfrowany wpis (`zlib.error`/`RuntimeError`) wychodziły surowo, teraz `BadArchiveError`/`AddressIndexImportError`;
  (7) KIMPZP i ULDK — odpowiedź była buforowana w całości przed sprawdzeniem limitu; teraz strumień z limitem (ULDK: nowy limit 8 MiB, przekroczenie = `UldkServiceUnavailableError`, nie „brak działki”);
  (8) indeks aktów MPZP — uszkodzony PDF uchwały zmieniającej przerywał indeksowanie, teraz `no_text`.
* **Wektory bez odpowiednika (jawnie):** allowlista hostów dla dokumentów BIP (z założenia brak — obowiązuje blokada adresów niepublicznych na każdym skoku); Content-Type dla słownika adresowego, BDOT10k i GUNB
  (decyduje struktura ZIP/XML/CSV); adresy ULDK i KIMPZP są stałymi/ustawieniami (testowane tylko przekierowanie); PDF — tylko ekstrakcja tekstu, bez wykonywania akcji.
* **Znane ograniczenia (bez zmian):** DNS rebinding (TOCTOU między sprawdzeniem DNS a połączeniem) opisany w `mpzp_fetch.py`; parsery `ElementTree` poza `OgcClient` nie odrzucają DTD wprost (ochronę daje
  parser: encje zewnętrzne nie są rozwijane, limit amplifikacji expat 2.8.5, błąd jest kontrolowany); ścieżki ZIP w `mpzp_fetch`/`pog_fetch`/słowniku liczą rozmiar, ale nie współczynnik kompresji (limit 50 MiB).

**Monitor dryfu kontraktów** (`backend/scripts/check_contract_drift.py`, [data_sources/contract_drift.md](data_sources/contract_drift.md), `.github/workflows/contract-drift.yml`): cotygodniowe
(wtorek 04:23 UTC) i ręczne porównanie żywych GetCapabilities/DescribeFeatureType RU, KIMPZP oraz próbek KIMPZP i ULDK z zamrożonymi fixtures — semantycznie (wersje, CRS, typy, URL operacji, pola;
bez wpływu kolejności elementów) i skrótem SHA-256. Wyniki celu: `unchanged`/`cosmetic`/`drift`/`unavailable` (timeout z dowodem, nigdy „bez zmian”); raport JSON+Markdown z datą, starym i nowym SHA i zalecanym
zakresem przeglądu; przebieg nie modyfikuje fixtures, `catalog.yaml` ani aktywnego wydania (skróty przed i po w raporcie). Przy dryfie workflow otwiera albo aktualizuje jedno zgłoszenie
(`GITHUB_TOKEN`: `issues: write`, `contents: read`). Testy offline: `backend/tests/test_contract_drift.py`.

* **Stan faktyczny pierwszego przebiegu na żywo (2026-12-09, odczyt, 19 żądań GET):** 13 celów bez zmian, 4 kosmetyczne (RU: inny skrót, ta sama semantyka), 2 dryfy: `kimpzp.wms.capabilities` (żywa usługa zwraca
  WMS 1.3.0 `WMS_Capabilities`, a ręcznie przycięty fixture deklaruje WMT 1.1.1 i `queryable=1` dla warstw `wektor-*`) oraz próbka `kimpzp.sample.warszawa_146510_8.0502.1_3` (zamrożony błąd `<oms_error>`
  z HTTP 200 już się nie powtarza). Zatwierdzone fixtures nie zostały zmienione; do decyzji właściciela, czy je odświeżyć.
* Bez migracji i bez ADR (decyzja architektoniczna nie zmienia się: monitor jest narzędziem do odczytu poza ścieżką analizy).

## AU-408 / Task 25.8 — limity zasobów OCR i dużych dokumentów (#345, 2026-12-09)

Stan faktyczny w obrębie **synchronicznej** analizy (analiza asynchroniczna #338 nie jest wdrożona i nie była zakresem tego zadania):

* **Proces potomny z limitami** (`modules/documents/infrastructure/worker.py`): OCR (rasteryzacja PyMuPDF + Tesseract) oraz ekstrakcja warstwy tekstowej PDF większej niż `PDF_TEXT_CHILD_THRESHOLD_BYTES` (4 MiB)
  działają w osobnym procesie (`spawn`) z `RLIMIT_AS`/`RLIMIT_CPU` (tylko Linux, czyli kontener; na macOS zostają czas, strony i piksele), limitem czasu zegarowego i zabijaniem **całej grupy procesów**
  (dziecko jest liderem grupy, więc osierocony `tesseract` nie liczy dalej); anulowanie żądania też zabija dziecko. Mniejsze PDF-y są czytane w wątku (`asyncio.to_thread`), więc pętla zdarzeń nie wykonuje pracy CPU dokumentu.
* **Limity i ustawienia** (`core/settings.py`, `.env.example`): `OCR_MAX_PAGES=120`, `OCR_TIMEOUT_S=120`, `OCR_CPU_S=90`, `OCR_MEMORY_MB=1536`, `OCR_MAX_CONCURRENCY=2`, `OCR_QUEUE_TIMEOUT_S=60`,
  `OCR_MAX_PAGE_PIXELS=40000000`, `PDF_TEXT_MAX_PAGES=600`. Liczbę stron i piksele strony (MediaBox × DPI) sprawdza proces potomny **przed** rasteryzacją, więc mały plik z gigantyczną stroną nie alokuje obrazu.
  Współbieżność (semafor na pętlę zdarzeń, jeden współdzielony worker `shared_document_worker()`) jest per proces aplikacji — przy N procesach uvicorn limit globalny to N × `OCR_MAX_CONCURRENCY`.
  Pełna kolejka (po `OCR_QUEUE_TIMEOUT_S`) degraduje wynik zamiast czekać bez końca.
* **Degradacja:** każde przekroczenie limitu (czas, CPU, pamięć, strony, piksele, kolejka, nagły zgon procesu) to `DocumentLimitError` → wynik ekstrakcji z `limit_exceeded="DOCUMENT_TOO_EXPENSIVE"`,
  ostrzeżenie parsera `DOCUMENT_TOO_EXPENSIVE`, status parsera `partial`, `manual_review_required=true`, a parametry stref `not_checked` z `reason_code=DOCUMENT_TOO_EXPENSIVE` (`mpzp_contract.py`). Brak odczytanego
  tekstu nigdy nie daje `not_stated_in_text`. Kształt odpowiedzi `AnalyzeResponse` bez zmian (kod to nowa wartość istniejącego pola `reason_code`), więc bez podbicia wersji schematów.
* **Metryki** (`/health/upstream`, liczniki w pamięci procesu): `ocr.runs`, `ocr.duration_ms_total` (suma ms; średnia = suma / `ocr.runs`), `ocr.outcome.{ok,timeout,pages,pixels,memory,crashed,busy,error}`.
* Testy: `backend/tests/test_ocr_limits.py` (czas z zabiciem podprocesu, pamięć i CPU na Linuksie, kolejka, anulowanie, responsywność pętli, strony/piksele, syntetyczny skan ~49 MB w `tmp_path`, mapowanie na `partial`).
* **Ograniczenia:** limity pamięci/CPU nie działają na macOS (testy tych dwóch limitów są pomijane poza Linuksem); środowisko lokalne bez Dockera nie sprawdza ich więc w ogóle. Kolejka jest per proces,
  a czas oczekiwania w kolejce dodaje się do opóźnienia synchronicznego żądania (do `OCR_QUEUE_TIMEOUT_S` + `OCR_TIMEOUT_S`) — pełne odciążenie żądania wymaga analizy asynchronicznej (#338).
  Rozmiar skanów z realnych BIP i wartości domyślne limitów nie były kalibrowane na korpusie; do potwierdzenia przez właściciela. Bez ADR (decyzja architektoniczna nie zmienia się: worker procesowy istniał, dodano limity).

## BK-605 / Task 27.2 — badanie wydajności `/analyze`, PDF i kafli MVT (#353, #244, 2026-12-10)

* **Skrypt** `backend/scripts/benchmark_analyze.py` (`run` / `report`): scenariusze `cold` (`force_refresh`, pierwsza próba po restarcie backendu), `warm`, `pdf`, `mvt` (chybienie/trafienie/304), `address` (lokalny indeks),
  `single_flight` (N równoległych żądań, wariant z wyłączonym single-flight na drugim backendzie). Wynik: `observations.csv` (każda próba, także błędy i timeouty), `results.json`, `summary.csv/md`, `stages.csv`,
  wykresy SVG (czysty Python, bez matplotlib i bez nowych zależności); `report` odtwarza tabele i wykresy wyłącznie z CSV/JSON. Stała lista działek, `--seed`, zapis środowiska. Wyniki i wnioski:
  `docs/evaluation/results/performance/README.md` (przebiegi `2026-12-10-live-run1`, `-run2`, `-frozen`).
* **Instrumentacja (minimalna, nie jest to #341):** `app/core/timing.py` + `REQUEST_TIMING_ENABLED` (domyślnie `false`): ślad w `ContextVar`, `stage()` w orkiestratorze (`analysis_orchestrator.py`, `context.py`, `report.py`),
  opakowanie `httpx.send` zliczające żądania wychodzące per etap i host; wynik tylko w nagłówkach `Server-Timing`, `X-Upstream-Requests`, `X-Upstream-Trace`. **Kształt `AnalyzeResponse` bez zmian**, więc bez podbicia
  `*_SCHEMA_VERSION`/`RESULT_CONTRACT_VERSION` i bez odświeżania `field-mapping.md`; bez ADR (granice ADR-001 zachowane, moduł w `app/core`). Wyłączone: jeden odczyt `ContextVar` na etap, `httpx` nieopakowany.
* **Stan faktyczny (żywe usługi, demo seed, macOS arm64):** zimna analiza p50 ≈ 44–57 s (gminy z lokalnym POG), 99–195 s (Kraków, Warszawa), max 204 s; zamrożone źródła: p50 ≈ 170–590 ms, więc czas to oczekiwanie na usługi
  zewnętrzne (konteksty P2 ≈ 40 s, ISOK do 95 s, kanał RU do 125 s). Trafienie w cache: 0 żądań upstream poza identyfikacją działki, ale **zawsze 1 żądanie do ULDK** (identyfikacja przed cache), a awaria ULDK
  kończy 503 także trafienie. PDF p50 2–5 s, kafle MVT p50 2–4 ms (trafienie), single-flight: 1 zamiast N analiz. Wariant asynchroniczny (#338) niemierzalny — nie wdrożony.
* **Ograniczenia:** n = 5 na działkę (p95 to oszacowanie), incydenty ULDK/ISOK w obu przebiegach żywych (błędy zapisane osobno), parser LLM wyłączony, licznik żądań nie weryfikowany niezależnie. Decyzje właściciela:
  omijanie ULDK przy trafieniu w cache, skrócenie terminów usług i podniesienie `ANALYSIS_SINGLEFLIGHT_WAIT_SECONDS` (zob. README wyników).
* Testy offline: `backend/tests/test_timing.py`, `test_orchestrator_timing.py`, `test_benchmark_analyze.py`.

## AU-302 — terminologia i etykiety, koniec surowych kodów (#328, 2026-12-11)

* **Jeden słownik** `shared/labels.pl.json` (schemat `labels/1`: `terms`, `fallbacks`, `categories`): typ ryzyka, forma ochrony, klasy nachylenia i ekspozycji, profile `KPT-MPZP-*`, nazwy parametrów planu, statusy analizy i sekcji, świeżość, kody przyczyn (`reason`, ok. 270) i nazwy źródeł (`source`, ok. 70). Terminy stałe: „GDOŚ”, „Wydanie”, „Stan na”.
* **Konsumenci:** backend `app/shared/labels.py` (tylko stdlib, ścieżka `LABELS_PATH` albo `/app/shared`, `shared/` w repozytorium; fasada `app/core/labels.py`) zasila `data_quality` (`QUALITY_*_LABELS_PL`), `risks`, `mpzp_texts` i raport PDF (filtry Jinja `lbl`, `evidence_ref`, `plain_warning`); frontend `lib/labels.ts` importuje ten sam plik jak `shared/pog-presentation.json`. Plik jest kopiowany do obrazów (`backend/Dockerfile`, `frontend/Dockerfile`, kontekst `shared` jak dotąd).
* **Reguła:** kontrakt `AnalyzeResponse` pozostaje kodami (bez nowych pól, bez zmiany `*_SCHEMA_VERSION`/`RESULT_CONTRACT_VERSION`); etykiety są wyłącznie prezentacją. Nieznany kod daje etykietę zastępczą kategorii, nigdy surowy `snake_case`; tekst już czytelny przechodzi bez zmian. Prefiksy maszynowe ostrzeżeń (`boundary_touch: …`) są ukrywane w widoku.
* **Testy:** `backend/tests/test_no_raw_codes.py` (skan HTML i tekstu PDF fixture'ów i wariantów, kompletność słownika względem enumeracji/stałych/katalogu źródeł), `frontend/lib/labels.test.ts`, `frontend/components/noRawCodes.test.tsx` (skan DOM). Jawna lista dozwolonych tokenów: klasy BDOT10k `OT_*` i identyfikator pokrycia WCS `DTM_PL-KRON86-NH_TIFF` (cytaty źródłowe); Załącznik A raportu (mapowanie pól API) jest wyłączony ze skanu.
* **Ograniczenia:** kontekstowe mapy powodów w modułach frontendu (`terrain`, `bdot`, `market` …) nadal mogą brzmieć nieco inaczej niż słownik wspólny — wybór brzmienia do potwierdzenia przez właściciela. Bez ADR (decyzja nie zmienia architektury; to ten sam mechanizm pliku współdzielonego co ADR-007).

## AU-305 — podkład ortofotomapy i przełącznik OSM/ORTO (#331, 2026-12-11)

* **Źródło i kontrakt (zweryfikowane 2026-12-11):** WMTS Geoportalu `https://mapy.geoportal.gov.pl/wss/service/PZGIK/ORTO/WMTS/StandardResolution`, warstwa `ORTOFOTOMAPA`, styl `default`, `image/jpeg`. Zestaw macierzy `EPSG:3857` ma siatkę zgodną z XYZ (`TileMatrix` = zoom, `TileCol` = x, `TileRow` = y; ten sam róg i skala co Web Mercator), zoom 0–19, więc nie jest potrzebny `GetMap` WMS. `TileMatrixSetLimits` to prostokąty pokrycia Polski. Kafle REST z opisu zadania (`…/ORTO/REST/StandardResolution/tile/{z}/{y}/{x}`) zwróciły **404** — proxy używa trybu KVP. Pułapki usługi: błędy wracają jako **HTTP 200 `text/xml`** (`TileOutOfRange`), a kafel poza Polską (w prostokącie pokrycia) to **przezroczysty PNG z nagłówkiem `image/jpeg`** — typ rozstrzyga sygnatura bajtów. GetCapabilities bez ścieżki `…/guest/wmts/ORTO` zwraca 401; właściwy adres jest w katalogu źródeł.
* **Backend:** źródło `orto` (`kind: basemap`, `protocol: wmts`) w `wms_preview_sources.json`, obsługiwane przez ten sam `WmsTileProxy` (`services/wms_tiles.py`): cache plikowy `…/orto/<wersja>/z/x/y.jpg` w wolumenie `map_tile_cache`, single-flight, stale-if-error, ETag/304, `X-Tile-Cache`. Do cache trafia wyłącznie obraz o sygnaturze JPEG/PNG — wyjątki usługi i odpowiedzi HTML nigdy. Kafel poza `tile_limits` jest odrzucany lokalnie (404, bez żądania upstream), `TileOutOfRange` z usługi też daje 404; awaria usługi to 503 z `Cache-Control: no-store`. Trasa `GET /api/v1/map/tiles/orto/{z}/{x}/{y}.jpg` (rozszerzenie wynika z rejestru; `.png` dla `orto` i `.jpg` dla WMS to 404). `/preview-sources` zwraca `kind` (`overlay`/`basemap`); frontend odfiltrowuje podkład z listy nakładek.
* **Ochrona SSRF:** adres upstreamu tylko w rejestrze JSON; loader wymaga HTTPS i hosta `*.gugik.gov.pl` / `*.geoportal.gov.pl`; przekierowania dla `orto` są wyłączone (`max_redirects: 0`); parametry żądania powstają z liczb całkowitych z/x/y i zaufanej konfiguracji.
* **Ustawienia (`.env.example`, `docker-compose.yml`):** `ORTO_TILE_CACHE_TTL_SECONDS` (7 dni), `ORTO_TILE_STALE_TTL_SECONDS` (30 dni), `ORTO_TILE_BROWSER_TTL_SECONDS` (1 dzień), `ORTO_TILE_CACHE_MAX_BYTES` (2 GiB; osobny limit na źródło, przycinanie najstarszych `*.jpg`).
* **Licencja i atrybucja:** katalog `docs/data_sources/catalog.yaml` — `orto_wmts` (GetCapabilities: `AccessConstraints: brak ograniczeń`, `Fees` odsyła do regulaminu Geoportalu; wymagane wskazanie źródła). Atrybucja na mapie: „Ortofotomapa: GUGiK, Geoportal.gov.pl” (link do geoportal.gov.pl), widoczna tylko przy aktywnej ortofotomapie. Etykieta źródła w `shared/labels.pl.json`. Bez ADR: nie zmienia się architektura (ten sam proxy i katalog źródeł), a licencja jest zapisana w katalogu.
* **Frontend:** `lib/basemap.ts` (stan, `localStorage` z obsługą braku/uszkodzenia magazynu i zdarzenia `storage`, `applyBasemap`), `hooks/useBasemap.ts` (`useSyncExternalStore`, bez rozjazdu hydracji), `components/BasemapSwitcher.tsx` (grupa przycisków radio „Podkład mapy”, pierwszy element kolumny kontrolek), `lib/mapStyle.ts` (oba podkłady jako warstwy rastrowe stylu początkowego). Przełączenie zmienia tylko `layout.visibility` — bez `setStyle`, więc nakładki WMS, POG, działka, inspektor i pozycja mapy zostają; ukryty podkład nie pobiera kafli i nie pokazuje atrybucji. Powyżej zoomu 19 MapLibre powiększa kafle (`maxzoom: 19`). Domyślnie OSM; zapamiętany wybór jest w stylu początkowym (brak żądań do OSM po odświeżeniu z ORTO).
* **Testy:** backend `tests/test_orto_tiles.py` (kontrakt względem zamrożonego GetCapabilities, realne kafle JPEG/PNG, `TileOutOfRange`, awarie, stale, prune, endpoint, SSRF), frontend `basemap`, `mapStyle`, `BasemapSwitcher`, `MapView`, `api`; E2E `frontend/e2e/basemap.spec.ts` (+ zamrożone kafle w `e2e_server.py`, trasa `orto_tile`). Fixtures: `backend/tests/fixtures/source_contracts/orto_wmts_*`.
* **Dla #334 (PDF):** `services/report_map_basemap.py` nie został zmieniony. Źródło `orto` jest gotowe do ponownego użycia: `WmsTileProxy(...).get_tile(z, x, y)` zwraca JPEG/PNG z cache (siatka XYZ, EPSG:3857), a raport wymaga artefaktu w EPSG:2180 z SHA-256, licencją i `allowed_for_report` — trzeba złożyć kafle w obraz, przeliczyć do 2180 i zapisać jako artefakt. Warunki użycia ortofotomapy w druku nie są potwierdzone (`orto_wmts.license`) — decyzja właściciela przed ustawieniem `allowed_for_report: true`.
* **Ograniczenia / do decyzji:** TTL i limit cache to wartości proponowane (nieskalibrowane na ruchu); `tile_limits` są zamrożoną kopią GetCapabilities (zmiana zasięgu usługi wymaga aktualizacji); kolumna kontrolek rośnie o jeden wiersz (wszystkie 10 wzorców zrzutów odnowiono); brak komunikatu w UI przy awarii kafli ortofotomapy (mapa zostaje bez tła); brak limitu żądań specyficznego dla ortofotomapy (wspólny próg kafli).

## AU-301 / Task 24.1 — karta podsumowania wyniku i zwijane sekcje (#327, 2026-12-13)

* **Karta „Podsumowanie”** (`components/ResultSummary.tsx`, logika w `lib/resultSummary.ts`) jest na górze panelu wyniku, pod paskiem kompletności (status nagłówkowy AU-104 pozostaje źródłem prawdy) i jako jedyna sekcja jest domyślnie rozwinięta. Powstaje wyłącznie z istniejącej `AnalyzeResponse` — **kontrakt API bez zmian**
  (bez nowych pól i bez podbicia `*_SCHEMA_VERSION`/`RESULT_CONTRACT_VERSION`); etykiety ze wspólnego słownika (`lib/labels.ts`, `shared/labels.pl.json`), więc test „koniec surowych kodów” obejmuje także kartę.
* **„Co wiemy”** (≤ 6 linii, po jednej na temat): MPZP (symbole i udział stref z `mpzp_zones`; udział `null` = „udział nieustalony”; symbol ręczny oznaczony; `no_match` z zastrzeżeniem „nie dowodzi, że plan nie istnieje”; sam akt bez stref = wiedza o akcie + osobna niewiadoma o strefie),
  POG (dominująca strefa, status prawny, niepełne dane; potwierdzony brak aktu to wynik), powódź i przyroda (`risk_sections`: brak obiektów w promieniach / przecięcie z udziałem / styk / odległość), teren (`terrain`: deniwelacja i zakres wysokości, nachylenie; zmierzone 0 m ≠ brak pomiaru),
  droga (`road_context`: najbliższa droga i odległość albo `no_match` w promieniu; zawsze z zastrzeżeniem, że geometria BDOT10k nie potwierdza dostępu prawnego).
* **„Czego nie wiemy”** (każda pozycja z powodem): `no_coverage`, `unavailable`, `unknown`, brak pola w zapisie, `ambiguous`/wstrzymanie do podania symbolu oraz POG bez lokalnych danych — z etykietą powodu ze słownika (nieznany kod → etykieta zastępcza, nie kod) i dopiskiem „brak wyniku nie oznacza braku ograniczeń” / „nie oznacza terenu płaskiego”.
  **Status nagłówkowy ma pierwszeństwo:** sekcja, którą `completeness` uznaje za brakującą, nie może być „co wiemy” nawet gdy odpowiedź niesie jej dane (np. POG przy `partial_pog`); brakujące sekcje spoza pięciu tematów (OUZ/OZS/OSDIS, uzbrojenie, zabudowa, pokrycie, EGiB, relacja MPZP–POG) są wymienione z powodami z kompletności.
* **„Co sprawdzić ręcznie”:** dwie zbiorcze pozycje (sekcje bez wyniku; sekcje z flagą weryfikacji z kompletności, macierzy jakości i flag wyników) zamiast powtarzania „wymaga weryfikacji” dla każdego źródła, ostrzeżenia o weryfikacji zbite po znormalizowanym tekście
  (prefiks reguły i wielkość liter ignorowane), uwaga o dostępie prawnym do drogi i odnośniki do dokumentów planu z danych (akty MPZP/KIMPZP, karta aktu POG) — **klikalne tylko, gdy zweryfikowane jako HTTPS** (`verifiedHttpsHref`). Lista pokazuje do 8 pozycji; pełna lista ostrzeżeń zostaje w sekcji „Ostrzeżenia”.
* **Podział `ResultPanel`** (1266 → ~100 linii): `hooks/useResultMapLayers.ts` (warstwy i przełączniki mapy), `lib/resultMapLayers.ts` (pomocnicze funkcje GeoJSON/MapLibre), `ResultGeometrySection`, `ResultMpzpSection`, `ResultPogSection`, `ResultInfrastructureSection`, `ResultRisksSection`,
  `ResultSourcesSection`, `ResultWarningsSection`, `ConfidenceBadge`, `ResultDownloads`, `CollapsibleSection`, `ResultSummary`. Treść sekcji bez zmian poza przeniesieniem; nic nie usunięto.
* **Zwijane sekcje** (`CollapsibleSection`): przycisk w nagłówku z `aria-expanded` i `aria-controls`, treść w elemencie `hidden`, pozostaje zamontowana (stan wewnątrz nie ginie), obsługa Tab/Enter/spacja. Domyślnie zwinięte: Geometria, Kompletność i świeżość danych (macierz jakości), Źródła, Ostrzeżenia
  (z liczbą pozycji); sekcje tematyczne (MPZP, POG, infrastruktura, ryzyka, teren, droga, …) pozostają rozwinięte. **Grupa pobierania** (`ResultDownloads`): dwa przyciski (raport PDF, pakiet audytowy) w jednym wierszu, opisy plików za przełącznikiem „Co zawierają raport i pakiet”,
  pliki z obrysem (GPX/KML/CSV/TXT/GeoJSON) za przełącznikiem „Pliki z obrysem” — przeniesione z sekcji Geometria.
* **Testy:** `components/ResultSummary.test.tsx` (pełny wynik, wynik częściowy, błąd, stany MPZP, null ≠ 0, deduplikacja, linki, układ panelu), `components/CollapsibleSection.test.tsx` (dostępność i klawiatura); fixture'y z korpusu `test/corpus/multizone.json`, `COMPLETENESS_CASES`, `MPZP_ACTS_CASES`, `ROAD_CASES`, `terrainFixtures`
  (`test/summaryFixtures.ts`). Istniejące testy, które czytały treść zwiniętych sekcji, rozwijają je (`test/sections.ts`). Nowe moduły w `coverage.include`. E2E: `e2e/result-summary.spec.ts` (układ domyślny i klawiatura), asercje karty w `partial-result.spec.ts`; specyfikacje czytające geometrię, źródła i ostrzeżenia rozwijają sekcje (`openSection`). Wzorce zrzutów wyniku odnowione (zob. `docs/operations/e2e.md`).
* **Ograniczenia / otwarte:** kryterium „test użyteczności ≤ 10 s u ≥ 4 z 5 osób” należy do badania z udziałem ludzi (Task 27.4, #355) i **pozostaje otwarte**; stopniowanie ostrzeżeń to osobne zadanie (#329); nakładanie panelu wyniku na panel POG na mobile to #333; pełny redesign interfejsu planowany na koniec projektu.
  Do decyzji właściciela: czy zwijać także sekcje tematyczne (dziś tylko dane techniczne), limit 8 pozycji listy ręcznej weryfikacji, brzmienie zastrzeżeń. Bez ADR (brak zmiany architektury).

## Task 24.x — Raport PDF v3: podkład ortofotomapy, wykresy, streszczenie, Załącznik techniczny (#334, 2026-12-13)

Decyzje i uzasadnienie: [ADR-039](adr/ADR-039-raport-pdf-v3-zalacznik-techniczny-i-podklad-map.md). Decyzje właściciela: D-01 (ortofotomapa w PDF z atrybucją „Ortofotomapa: GUGiK, Geoportal.gov.pl”), D-14 (etykiety #328 bez zmian).

* **Podkład w snapshocie:** `services/report_basemap_fetch.py` (kafle przez `WmsTileProxy.get_tile`, zszycie i reprojekcja do EPSG:2180, PNG + SHA-256, referencja w `render_config.basemap`), kolumna `analyses.report_basemap_png` (migracja 049), pobranie w async orkiestratorze przed zapisem,
  ponowne użycie przy wznowieniu. Flaga `REPORT_MAP_BASEMAP_ENABLED` (domyślnie `false` w kodzie, `true` w `docker-compose.yml`, `false` w stosie E2E), `REPORT_MAP_BASEMAP_TIMEOUT_SECONDS`, `REPORT_MAP_BASEMAP_MAX_TILES`. Katalog: `orto_wmts` ma `allowed_for_report: true` z podstawą D-01.
  Awaria pobrania = mapa bez podkładu i jawna informacja pod mapą (powód z etykiety). Render PDF nie używa sieci.
* **Mapy:** podkład lub jawny brak, legenda, podziałka, strzałka północy, układ, „Stan na” i źródła warstw w podpisie; atrybucja podkładu wrysowana w obraz; skróty techniczne przeniesione do załącznika.
* **Wykresy** (`report_charts.py`): profil terenu (luki dla NoData), histogram klas nachylenia, róża ekspozycji — lokalne SVG; brak danych = jawna notatka (null ≠ 0).
* **Streszczenie** na stronie 1 (`report_summary.py`, port `resultSummary.ts`): Co wiemy / Czego nie wiemy / Co sprawdzić ręcznie.
* **Załącznik techniczny:** `GET /report/{id}/annex` (`zalacznik_techniczny_{id}.pdf`): rejestr źródeł, wydania, wersje kontraktów, provenance map z podkładem, mapowanie pól API (dawny Załącznik A). Frontend: przycisk „Pobierz załącznik techniczny (PDF)” w `ReportDownloadButton`; `GET /report/{id}` bez zmian adresu.
* **Układ:** `report-v3/2026.12.13-1`; sekcje bez wymuszonych podziałów stron; podział `report.py` na `services/report_sections/*`. Raport główny ≤ 18 stron (test; wielostrefowy fixture 18 str., wynik częściowy dla 23/8 — 11 str.).
* **Determinizm:** identyczne bajty PDF dla tego samego snapshotu i `export_at` (ustawienie `SOURCE_DATE_EPOCH` dla podzbiorów fontów); źródła niedeterminizmu w ADR-039.
* **Bez zmiany kontraktu API** (`*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian).
* **Testy:** `test_report_v3.py`, `test_report_charts.py`, `test_report_summary.py`, `test_report_basemap_fetch.py`, `test_migration_049.py`, rozszerzenia `test_data_sources.py`, `test_report_pdf.py` (podkład w bazie, wznowienie), `ReportDownloadButton.test.tsx`, `api.test.ts`, E2E `downloads.spec.ts`.
* **Ograniczenia / do decyzji:** OSM nie jest podkładem w PDF (brak serwerowej ścieżki i zgody); pakiet audytowy nie zawiera PNG podkładu ani załącznika; brak mapy BDOT (droga/budynki) dla kadrów większych niż działka; retencja kolumny z PNG; #329 poza zakresem.

## Task 25.10 — cache przed ULDK i limit czekania single-flight 240 s (#380, 2026-12-13)

* **Kolejność w `run_analysis` (D-02):** żądanie `method=parcel_id` bez `force_refresh` najpierw szuka ważnego wyniku w cache (`get_cached_analysis`, ten sam klucz, podpis cache i wersje kontraktu co dotąd); trafienie wraca **bez zapytania do ULDK** i bez blokady single-flight, także przy awarii ULDK. Chybienie i `force_refresh` identyfikują działkę w ULDK jak dotąd (awaria ULDK przy chybieniu = kontrolowane `503 UPSTREAM_UNAVAILABLE`; `force_refresh` przy awarii ULDK nie podaje starego wyniku jako odświeżonego). Gdy ULDK zwróci identyfikator w innej postaci niż w żądaniu, cache jest sprawdzany jeszcze raz po identyfikacji.
* **Żądania po współrzędnych (mapa, adres), teren złożony i obrys nadal wymagają identyfikacji w ULDK** — bez osobnego klucza punktu. Powód: punkt nie ma stabilnego klucza (podział/scalenie działek zmienia, która działka go zawiera; wynik z klucza punktu mógłby dotyczyć działki, której już nie ma), a lokalna geometria w bazie bywa nieaktualna. Złagodzenie: równoległe identyczne żądania i tak dzielą jedno zapytanie ULDK (`lookup_single_flight`). Awaria ULDK przy żądaniu po punkcie to nadal 503, nie „brak ograniczeń” ani wynik z cache.
* **„Stan na” i ważność:** trafienie w cache zwraca wiersz z własnym `analyzed_at`; nic nie przedłuża ważności (TTL `complete` 30 dni, `partial` krótki, bez zmian). Brak zmian w `AnalyzeResponse`, więc bez podbicia `*_SCHEMA_VERSION`/`RESULT_CONTRACT_VERSION` i `docs/report/field-mapping.md`.
* **`ANALYSIS_SINGLEFLIGHT_WAIT_SECONDS` = 240 (D-03)** w `settings.py`, `docker-compose.yml`, `.env.example`, README i ADR-017 (zimna analiza z #353: p50 44–99 s, max ~200 s). Spójność z timeoutami: uvicorn (`backend/Dockerfile`) nie ma limitu czasu żądania; w repozytorium nie ma konfiguracji reverse proxy (nginx/Caddy; `deploy/` to tylko cron), a frontend woła API bezpośrednio z `fetch` bez `AbortSignal`/timeoutu (`lib/api.ts`). Niezgodności w repozytorium: brak. **Poza repozytorium:** proxy/CDN przed backendem musi mieć limit odpowiedzi ≥ 240 s (domyślne `proxy_read_timeout` nginx to 60 s, a część CDN ucina po ~100 s), inaczej klient zobaczy 502/504 zanim backend zwróci wynik lub 503 `ANALYSIS_IN_PROGRESS`; docelowo problem usunie analiza asynchroniczna (#338).
* **Test niestabilny `test_six_parallel_requests_for_a_new_parcel_run_one_analysis`:** przyczyna to błąd testu, nie generowania tokenu. Token dostępu jest polem wyliczanym przy serializacji każdej odpowiedzi (`exp = int(now) + TTL`), więc równoległe odpowiedzi serializowane po obu stronach przełomu sekundy legalnie mają różne `exp`; test porównywał tokeny jako równe (i z tokenem wygenerowanym później). Test sprawdza teraz, że każdy token jest ważny dla tej analizy, a `exp` mieszczą się w oknie kilku sekund wokół `teraz + TTL`. Token nie jest zmieniany (zamrożenie `exp` wymagałoby stanu).
* **Testy:** `tests/test_analysis_singleflight.py` (trafienie po id = 0 zapytań do dowolnego źródła, trafienie przy awarii ULDK z własnym `analyzed_at`, chybienie przy awarii ULDK = 503, `force_refresh` nadal woła ULDK, żądanie po punkcie nadal woła ULDK i przy awarii daje 503), `tests/test_singleflight.py` (domyślny limit 240 s, czekający dostaje budżet > 90 s i wynik lidera).

## #382 / Task 25.12 — luki po testach bezpieczeństwa: ZIP, DTD, znak minus, DNS rebinding (D-12, 2026-12-13)

* **ZIP (strumieniowo):** `app/shared/safe_archive.py` ma `ZipBudget` (łączny budżet bajtów po dekompresji na archiwum) i `BoundedMemberReader`/`read_member_bounded`: rozmiar wpisu, rozmiar łączny i stopień kompresji są liczone na **faktycznie rozpakowanych bajtach**, a mianownikiem stopnia są bajty faktycznie pobrane z archiwum (nie `compress_size` z nagłówka, który atakujący może zawyżyć). Przerwanie następuje po fragmencie 16 KiB (przy limicie 200 bomba zdąży wyprodukować rzędu 3 MiB). Używają tego `extract_zip`/`read_zip_members` (readery parcel/MPZP/POG/BDOT10k), `mpzp_fetch._extract_best_pdf_from_zip`, `pog_fetch._extract_vector_entries_from_zip` i `iter_address_records_from_zip` (słownik adresowy: wspólny budżet dla całej paczki, strumień do `iterparse`). Stopień kompresji jest konfigurowalny: `ARCHIVE_MAX_COMPRESSION_RATIO` (domyślnie 200) i `ARCHIVE_COMPRESSION_RATIO_FLOOR_BYTES` (4096) przez `app/core/archive_limits.py`; rozmiary ma każda ścieżka osobno (dokument 50 MiB, słownik `ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES`). Błąd: `MpzpDocumentSecurityError` / `PogVectorSecurityError` / `AddressIndexImportError` / `UnsafeArchiveError`.
* **XML:** jedna funkcja `app/shared/safe_xml.py` (`parse_xml_root`, `fromstring_safe`, `iterparse_safe`) odrzuca `<!DOCTYPE`/`<!ENTITY` (także rozcięte granicą fragmentu strumienia) i kodowania UTF-16/UTF-32; dla `fromstring` dodatkowo `TreeBuilder.doctype` jako druga linia obrony. `UnsafeXmlError` dziedziczy po `ParseError`, więc dotychczasowe obsługi traktują dokument hostylny jak uszkodzony. `core.ru_contracts.parse_xml_root` deleguje do niej (wyjątek `RuContractError` bez zmian). Przepięte: `gml`, `kiut`, `kiut_coverage`, `pog_fetch`, `dataset_dates`, `dictionary_import` (manifest SOAP i rekordy), `bdot10k/reader` oraz skrypty pobierające dane z sieci. Test architektoniczny `tests/test_safe_xml.py` skanuje AST `app/` i `scripts/` i zabrania bezpośredniego `fromstring/iterparse/parse/XMLParser`, importu `lxml`/`xml.dom`/`xml.sax` poza `app/shared/safe_xml.py`; wyjątek tylko dla jawnej listy 5 skryptów budujących fixtures z plików lokalnych. Ograniczenie: GDAL/pyogrio (GML wczytywany z dysku przez `readery`) parsuje XML własnym parserem poza tą funkcją.
* **Znak minus w ekstraktorze liczb (parser MPZP):** `shared.numbers.negative_sign_start` rozpoznaje minus liczby (`-5 m`, `−20%` U+2212, `od -2 do 3`, `(-0,5 m)`), a nie myślnik zakresu (`5-10`, `5 - 10`, `5–10`, `5−10`), łącznik symbolu (`A-5`), datę (`2017-05`) ani myślnik po liczbie z jednostką (`5 m -3 m`). `quantity_engine.find_atoms` zachowuje znak (także dolnej i górnej granicy zakresu), ramki odsunięcia/miejsc/biologicznie czynnej pomijają liczby ujemne, a `candidate_verifier.derive_value` odrzuca ujemny zapis modelu. **Skutek na wynik:** żadna rodzina parametrów planu nie dopuszcza wartości ujemnej, więc `-5 m` i zakres z ujemną granicą dają teraz **brak parametru** (do ręcznej weryfikacji), a nie cichą wartość dodatnią (wcześniej `-5 m` → 5 m, `od -2 do 3` → zakres 2–3). Bramki parsera po zmianie: `freeze_mpzp_parser_modes.py --check` — aktualny; `calibrate_mpzp_confidence.py --check` — artefakt odtwarza się; ewaluator offline `legacy`/`v3` na zamrożonym korpusie (21 próbek, 423 wierszy) — metryki identyczne z biegiem na kodzie sprzed zmiany (legacy 208/208 precyzja, 208/250 pokrycie; v3 250/250 i 250/250). Brak realnego cytatu z liczbą ujemną w korpusie uchwał w repo: testy minusa to jawnie syntetyczne zdania, testy zakresów używają realnych cytatów z uchwały Bielska-Białej.
* **DNS rebinding:** `app/core/pinned_dns.py` — backend sieciowy `httpcore` (`PinnedSyncBackend`/`PinnedAsyncBackend`) rozwiązuje nazwę raz przy połączeniu, sprawdza **wszystkie** adresy (`is_global` plus multicast/prywatne/loopback/link-local/zarezerwowane, adresy IPv4 odwzorowane w IPv6; jeden zły adres odrzuca całą odpowiedź) i łączy się z konkretnym sprawdzonym IP; `Host`, SNI i weryfikacja certyfikatu pozostają po nazwie (test z prawdziwym serwerem TLS). `mpzp_fetch.fetch_mpzp_document` (a przez niego POG) i domyślny klient `OgcClient` używają tego transportu; zablokowany adres to `MpzpDocumentSecurityError` / `OgcTransportError` bez ponowień. Liczniki `PinningStats` (`blocked`, `connected`) pokazują, że niedozwolonych połączeń było 0. Pozostałe klienty HTTP (BDOT10k, GUNB, słowniki, alerty) nie zostały przepięte: łączą się z hostami z allowlisty; gdy środowisko ma proxy (`trust_env`), nazwę rozwiązuje proxy i przypięcie nie ma zastosowania.
* **Testy:** `tests/test_archive_streaming_limits.py`, `tests/test_safe_xml.py`, `tests/test_mpzp_numeric_minus.py`, `tests/test_dns_pinning.py`. Do decyzji właściciela: czy przepiąć pozostałe klienty HTTP na transport z przypiętym adresem; czy limit 200 stopnia kompresji jest właściwy dla słownika adresowego (na realnych paczkach niezmierzony). Bez ADR (brak zmiany architektury).

## Task 27.10 — failure injection: awaria bazy dla źródeł lokalnych (#387, D-17, 2026-12-13)

* **Macierz (`backend/tests/failure_matrix.py`, `test_failure_injection_analyze.py`):** źródła lokalne PostGIS — POG (krajowy stan), BDOT10k (droga, zabudowa, pokrycie terenu, rejestr wydań), dostępność, pozwolenia GUNB, wektory MPZP — dostały zamiast komórek N/A scenariusze `db_connection_lost` (`pg_terminate_backend` w trakcie zapytania), `db_table_missing` (SQLSTATE 42P01), `db_query_timeout` (`statement_timeout`, także jako `stale_cache`), `empty_partition` (aktywne wydanie bez wierszy) i istniejący `no_local_data` (brak aktywnego wydania). Błąd jest prawdziwym błędem PostgreSQL: zdarzenie `before_cursor_execute` przepisuje instrukcje dotyczące tabel źródła (`DbInjector`).
* **Punkt odniesienia lokalnych źródeł jest zasiany realnymi danymi:** wydanie BDOT10k powiatu 1465 (zamrożona paczka) i krajowy stan POG z realnym aktem (zamrożone odpowiedzi RU Sopotu przesunięte na działkę kontrolną); komórki sieciowe mają bazę bez zasiewu. Oczekiwanie: `unavailable`/`unknown` z kodem przyczyny, nigdy `no_match`/`no_coverage`/`available`.
* **Znalezione i naprawione błędy (z testami regresyjnymi w `test_failure_injection_regressions.py`):** (1) wydanie z zadeklarowanymi drogami/budynkami (`bdot_releases.road_count/building_count`), ale z pustą tabelą, dawało `no_match`/`available` z zerem — teraz `unavailable` z kodem `EMPTY_PARTITION` (`bdot_repository.py`; etykieta w `shared/labels.pl.json` i `frontend/lib/bdot.ts`); (2) sieć dostępności przy aktywnym wydaniu bez wierszy dróg dawała `no_coverage` — teraz `unavailable`; (3) awaria bazy poza sekcjami degradującymi się samodzielnie (cache/zapis analizy) kończyła się 500 `INTERNAL_ERROR` — teraz 503 `DATABASE_UNAVAILABLE` z `request_id` (`error_handlers.py`).
* **Wyniki:** `docs/evaluation/results/failure-injection/` (regenerowane przez `FAILURE_INJECTION_OUT`, patrz README wyników).
* **Ograniczenia / do decyzji:** komórki protokołowe (XML/HTML/ZIP/CRS/rozmiar/przekierowania) pozostają N/A dla źródeł lokalnych (brak odpowiednika w bazie); `pog_local/empty_partition` daje `unknown` z tabeli decyzyjnej bez osobnego kodu przyczyny; pokrycie terenu dla działki kontrolnej nie ma zamrożonego pakietu (baza `no_coverage`), więc jego awarie są sprawdzane na zapytaniu gotowości wydania; indeks adresowy (`address_search_entries`) i indeks MPZP (`mpzp_index_enabled`) nie leżą na ścieżce `/analyze` i nie są w macierzy.

## Task 24.12 — przełącznik podkładu w rogu mapy i awaria ortofotomapy (#385, D-06/D-07, 2026-12-16)

* **Przełącznik (D-07):** `BasemapSwitcher` to jeden przycisk-miniatura „Ortofoto” w prawym dolnym rogu mapy, nad atrybucją MapLibre (`.basemap-corner`, poza kolumną `.map-controls`). Natywny `<button aria-pressed>` w grupie „Podkład mapy” daje Tab/Enter/Spację i czytelny stan dla czytników ekranu; miniatura jest stylem CSS (bez nowych zasobów). Kolumna kontrolek wraca do układu sprzed #331 (panel POG od dołu, bez przełącznika). Na desktopie `.result-stack` i `.analysis-card` kończą się 104 px nad dołem okna (wcześniej 20 px), żeby nie zasłaniać rogu; na mobile (≤ 680 px) kolumna `.map-controls` ma prawy margines 94 px dla przycisku. Zrzuty E2E zmieniły się wyłącznie z tego powodu (pozycja kolumny, miniatura w rogu, krótszy stos wyniku; przy okazji odsłonięta atrybucja, którą wcześniej zakrywał stos).
* **Awaria ORTO (D-06):** `MapView` liczy zdarzenia `error` źródła `orto` (tylko gdy ORTO jest pokazywane); `lib/basemapFailure.ts` — próg 4 błędów w oknie 15 s (`ORTO_ERROR_THRESHOLD`, `ORTO_ERROR_WINDOW_MS`). Po progu `markOrtoUnavailable()` ustawia stan awarii **tylko w pamięci strony**; `getEffectiveBasemap()` zwraca OSM, więc mapa automatycznie wraca do OSM (ukryte źródło nie pobiera kafli, więc nie ma pętli żądań ani osobnego limitu). Przy przycisku pojawia się komunikat `role="status"`: „Ortofotomapa niedostępna” z informacją i przyciskiem „Spróbuj ponownie”. `localStorage` nie jest zapisywany przy awarii — zapamiętany wybór pozostaje „orto” (po odświeżeniu strona znów próbuje ORTO). Jawny klik użytkownika (przycisk lub „Spróbuj ponownie”) zdejmuje stan awarii.
* **Testy:** Vitest `basemapFailure.test.ts` (nowy moduł w `coverage.include`), `basemap.test.ts`, `BasemapSwitcher.test.tsx`, `MapView.test.tsx` (seria błędów ORTO, błędy innych źródeł ignorowane); E2E `basemap.spec.ts`: przełącznik i klawiatura na nowym przycisku oraz nowy scenariusz „kafle ORTO 503” (komunikat, powrót do OSM, `localStorage` bez zmiany, brak dalszych żądań, ponowienie po przywróceniu usługi) ze zrzutem `basemap-orto-unavailable-desktop.png`.
* **Poza zakresem / do decyzji:** nakładanie się panelu POG i karty podsumowania na mobile nadal należy do #333; komunikat awarii (z-index 8) może na desktopie krótko zasłonić dolną część stosu wyniku; próg 4 błędów/15 s dobrany bez pomiaru na produkcji; automatyczny powrót do OSM zamiast samego przycisku — do potwierdzenia przez właściciela.


## #384 / Task 22.15 — odświeżenie zamrożonych odpowiedzi KIMPZP po dryfie (#390, D-11, 2026-12-16)

* **Przegląd na żywo (tylko odczyt):** `GetCapabilities` (z `version=1.1.1`, `1.3.0` i bez wersji) zwraca zawsze WMS 1.3.0; warstwy `wektor-lin/-lzb/-pkt/-pow` mają `queryable=0`, a `plany_granice` — warstwa,
  którą pyta kod (`_build_get_feature_info_params`) — nadal `queryable=1`. Zbiorcza usługa **ignoruje parametr `layers`** (nieistniejąca, nie-queryable i queryable warstwa dają bajt w bajt tę samą odpowiedź),
  więc zmiana `queryable` nie może zamienić odpowiedzi w fałszywy „brak planu”. Zapytanie 1.3.0 z `crs`/`i`/`j` i osiami northing-first daje to samo co 1.1.1 (`srs`/`x`/`y`, easting-first); kolejność x/y w 1.3.0
  daje inny punkt (Legnica: `ServiceExceptionReport`), więc kod zostaje przy 1.1.1. 33 próbki z manifestów (Bielsko-Biała, Czarny Bór, Kraków, Legnica, Pisz, Warszawa, Góra Kalwaria, Inowrocław, Kalety, Ruciane-Nida, Dygowo) odpowiada jak w
  zamrożonych plikach (różnice tylko w danych albo domenie komunikatu błędu Bielska).
* **Nowe `no_match` Warszawy nie było wiarygodne.** „m. Warszawa: brak wyniku dla wskazanego obszaru” zwraca się dla 45/45 punktów siatki 3 km × 3 km na Warszawie i na każdej warstwie, także dla punktu wewnątrz planu
  w mocy z RU (zamrożone odpowiedzi RU parceli `146510_8.0504.1`: akt `PL.ZIPPZP.4021/146501-MPZP/3035037505`, `legalForce`, punkt w poligonie). Gminy poza Warszawą zwracają tabele aktów. To byłby fałszywy „brak planu”
  (zasada: brak danych ≠ brak ograniczenia), więc parser mapuje „brak wyniku” usług z `KIMPZP_UNVERIFIED_NO_RESULT_SERVICES` (obecnie „m. Warszawa”) na `unknown` z nowym kodem `KIMPZP_NO_RESULT_UNVERIFIED`
  (etykieta w `shared/labels.pl.json`; wspólny kod problemu `MPZP_DISCOVERY_UNKNOWN` z osobnym komunikatem; ścieżka produkcyjna: `MPZP_NOT_DETERMINED`). „Brak wyniku” innych gmin (Ruciane-Nida) nadal `no_match`.
* **Fixtures (D-11):** `kimpzp_getcapabilities.xml` = WMS 1.3.0 z 2026-12-16 (SHA-256 pełnej odpowiedzi `59c224c9…d840`, bez bloku kontaktowego), `kimpzp/warszawa_146510_8.0502.1_3.html` = nowa odpowiedź
  (SHA-256 `bd23162e…0273`). Stare pliki (`<oms_error>`, SHA-256 `886e62a9…1f3b`, 2026-10-06; Capabilities WMT 1.1.1, `08527d42…214b`) w `kimpzp/regression/` z osobnym manifestem; testy używające błędu usługi
  gminnej przeniesiono na ten przypadek regresyjny. `municipality_matrix.json` ma nowy SHA Capabilities. Skrót nowej próbki Warszawy jest zgodny ze zgłoszeniem #390.
* **Testy:** `test_kimpzp_feature_info.py` (regresja `<oms_error>` → `unavailable`, Warszawa → `unknown`, Ruciane-Nida → `no_match`, brak ukrycia aktu innej usługi, `plany_granice` queryable w Capabilities 1.3.0), `test_mpzp.py` (discovery),
  dostosowane `test_contract_drift.py` i `test_mpzp_parcel_funnel.py`. Bez zmiany pól `AnalyzeResponse`, więc bez podnoszenia `*_SCHEMA_VERSION`/`RESULT_CONTRACT_VERSION`.
* **Do decyzji właściciela / ograniczenia:** (1) lista `KIMPZP_UNVERIFIED_NO_RESULT_SERVICES` jest ręczna — inne duże miasta mogą kiedyś zachować się tak samo (monitor dryfu wykryje to tylko dla próbek w manifeście,
  więc kolejne miasto trzeba dodać ręcznie); (2) zgłoszenie do GUGiK/Warszawy, że usługa Warszawy zwraca „brak wyniku” dla całego miasta; (3) pozostałe próbki KIMPZP różnią się od zamrożonych tylko danymi i nie zostały odświeżone.

## Task 27.3 — eksperyment odtwarzalności raportu i pakietu audytowego (#354, BK-606, RQ5, 2026-12-16)

* **Skrypt:** `backend/scripts/reproducibility_experiment.py` (`run`, `compare`); offline na zamrożonych fixtures (strażnik gniazd: 0 prób), jednorazowa baza z migracjami do `head`, zapis analiz przez `save_analysis`, render raportu, Załącznika technicznego i pakietu audytowego. Wyniki i metoda: `docs/evaluation/results/reproducibility/` (README, `results.json`, `results.csv`, `environments/*.json`).
* **Wynik:** 2 przypadki x 3 artefakty. SHA-256 identyczne (a) przy powtórzeniu w procesie i w świeżym procesie, (b) między obrazem z cache, obrazem `--no-cache` i obrazem `linux/amd64` w emulacji (18 / 18 porównań), (c) po aktywacji nowego wydania danych i po rollbacku (stare analizy bez zmian, nowe wskazują nowe wydanie, historia wydań zachowana). Kontrole negatywne (`SOURCE_DATE_EPOCH`, `export_at`) zmieniają bajty PDF, więc porównanie jest czułe; pakiet ZIP od `export_at` nie zależy.
* **Pakiet ZIP był już deterministyczny** (kolejność nazw, stały znacznik 1980-01-01, stałe atrybuty i poziom kompresji; testy w `test_audit_export.py`), więc bez zmiany kodu aplikacji. Zależność od implementacji zlib jest opisana w README wyników i zapisana w odcisku środowiska.
* **Ostrzeżenie:** `_html_to_pdf` używa `os.environ.setdefault("SOURCE_DATE_EPOCH", ...)`, więc zmienna ustawiona w środowisku (np. w CI) ma pierwszeństwo i zmieni skrót PDF bez zmiany treści (po rozpakowaniu fonty różnią się o najwyżej 12 bajtów).
* **CI:** nowy krok w jobie `backend` (`.github/workflows/ci.yml`) uruchamia skrypt, drukuje skróty do logu i podsumowania zadania i wysyła artefakt `reproducibility-ci`. **Porównanie hashy z CI z lokalnymi czeka na pierwszy przebieg CI** (nie uruchomiony przy wdrożeniu).
* **Testy:** `tests/test_reproducibility_experiment.py` (jednostkowe + `integration` na prawdziwej bazie). Bez ADR (brak zmiany architektury).
* **Ograniczenia:** dwa przypadki fixture, nie korpus 30 działek; brak testu przez HTTP w skrypcie; PDF z bazy dla pełnego fixture ma 22 strony wobec 18 w teście renderowanym z pamięci (nie badane).

## Task 22.14 — pusta odpowiedź KIUT jako `unknown`, `force_refresh` omija ujemny cache (#383, D-15, D-16, 2026-12-16)

* **Pusta odpowiedź KIUT (D-15):** w tym repozytorium „KIUT” z odpowiedzią 200 to publiczny podgląd WMS `GetFeatureInfo` (`kiut_coverage.py`); wektor GESUT (`kiut.py`) jest zablokowany w katalogu (`contract_required`) i nie wykonuje żądań. Odpowiedź bez treści, pusty szkielet HTML, tabela bez wierszy i pusta kolekcja cech (`msGMLOutput`/`FeatureCollection`) dają teraz `coverage_status="unknown"` z nowym polem `reason_code="KIUT_EMPTY_RESPONSE"` (wcześniej `not_covered`). Jeśli jeden format (`text/xml`) jest pusty, a drugi (`text/html`) zwraca cechy, wynik to `covered`. Wyraźne zdanie usługi „brak wyników/no features” nadal daje `not_covered` (jawne stwierdzenie, nie pusta treść). Walidator schematu dopuszcza `reason_code` tylko dla `unknown`.
* **Brzmienie:** nota, status w UI (`PreviewOverlays`: „Pokrycie powiatu: brak danych z usługi.”), etykieta w PDF („brak danych z usługi (pusta odpowiedź KIUT) — pokrycie powiatu nieustalone”, akapit tabeli 7.1 bez zdania o „braku sieci”) i etykieta kodu w `shared/labels.pl.json` (`reason.KIUT_EMPTY_RESPONSE`) nie zawierają „brak sieci/ograniczenia”. Macierz jakości sekcji dostaje kody `KIUT_COVERAGE_UNKNOWN` + `KIUT_EMPTY_RESPONSE`.
* **Realna odpowiedź (zamrożona 2026-12-16):** `backend/tests/fixtures/source_contracts/kiut_wms/` (`empty_html_shell.html`, `source_returned_no_results.txt`, `no_source_service.txt`, `manifest.json` z SHA-256, adresem i punktem EPSG:2180). Pusta odpowiedź 200 to szkielet HTML bez obiektów; usługa odpowiada też zwykłym tekstem z `Content-Type: text/xml`. Dodatkowo bezpośrednio z usługi: dla ~360 zapytań siatką punktów żadne nie zwróciło cechy z danymi (nie udało się zamrozić „zdrowej” odpowiedzi z pokryciem — pozostaje wyprowadzona w macierzy, patrz README fixtures).
* **`force_refresh` a ujemny cache (D-16):** nowy `app/shared/refresh_policy.py` (`ContextVar`, propaguje się do zadań `asyncio` i `asyncio.to_thread`); `run_analysis` ustawia go na czas żądania z `force_refresh=true`. Pomijane są wyłącznie wpisy ujemne: `unknown` pokrycia KIUT (TTL 5 min, `kiut_coverage._get_cached`) i błąd RU POG (`negative_ttl`, `TtlQueryCache.get_or_fetch(is_negative=…)`). Wpisy dodatnie, limit zapytań `force_refresh` na routerze i single-flight (analiza i deduplikacja pobrań RU) działają bez zmian; zwykłe żądanie w TTL nadal jest chronione. Cache analiz po #380 bez zmian. Przegląd kodu (wyszukiwanie TTL/negative w `app/`) nie wykazał innych ujemnych wpisów cache źródeł: błędy ULDK są współdzielone tylko w locie (`lookup_single_flight`), a cache geokodera i kafli WMS nie zapamiętuje porażek.
* **Kontrakt:** zmiana pola `utilities_preview.reason_code` — `QUALITY_RESULT_SCHEMA_VERSION` 1.4 → 1.5 (zmienia się `RESULT_CONTRACT_VERSION`: `+quality-v1.5`; snapshoty sprzed zmiany nie są trafieniem cache), `docs/report/field-mapping.md` odświeżony (1483 ścieżki), typ `UtilitiesPreviewResult` w `frontend/lib/types.ts`.
* **Macierz failure injection:** `kiut_preview/empty_body` używa realnej odpowiedzi i oczekuje `unknown` + `KIUT_EMPTY_RESPONSE` (dawny wyjątek projektowy `not_covered` usunięty), a PDF — „brak danych z usługi” bez „brak sieci/ograniczeń”. Odzyskiwanie po awarii nie czyści już cache procesu przed `force_refresh`, więc cała macierz dowodzi, że `force_refresh` omija zapamiętaną awarię. Wyniki: `docs/evaluation/results/failure-injection/`.
* **Testy:** `test_kiut_coverage.py` (zamrożone odpowiedzi, warianty pustych treści, brak „brak sieci/ograniczenia”, `force_refresh` vs. zwykłe żądanie w TTL, wpis dodatni chroniony), `test_ru_pog_cache.py`, `test_failure_injection_analyze.py`, `PreviewOverlays.test.tsx`; test `test_county_teryt_cache_is_shared_inside_county` używa teraz odpowiedzi z pokryciem (pusta treść nie jest już cache'owana 24 h).
* **Znaleziona luka (poza zakresem):** odpowiedź RU POG w złym układzie współrzędnych (`ru_pog/wrong_crs`) jest przyjmowana jako poprawna i zapamiętywana jako wpis dodatni, którego `force_refresh` (D-16: tylko wpisy ujemne) nie omija; macierz czyści cache RU ręcznie tylko dla tej komórki.
* **Do decyzji właściciela:** czy wyraźne „brak wyników” w treści usługi ma pozostać `not_covered` (obecnie tak) czy też być `unknown`; czy `reason_code` rozszerzyć na pozostałe przyczyny `unknown` pokrycia KIUT (timeout/HTTP/nierozpoznana treść — dziś bez kodu).

## Task 24.13 — jedno brzmienie powodów w UI i PDF (#386, D-13/D-14, 2026-12-16)

* **Zakres:** lokalne mapy kod → etykieta dla kategorii `reason` zniknęły z `frontend/lib/{accessibility,additional,bdot,egib,market,permits,terrain,area,mpzpChain,mpzpReference}.ts` oraz `components/PogAreaSummary.tsx`. Wszystkie czytają `label("reason", kod)` z `shared/labels.pl.json` — tego samego pliku, z którego korzysta backend (PDF, eksporty). W backendzie `REASON_CODE_NOTES`/`REASON_HINTS` (`reporting/domain/mpzp_texts.py`) są budowane ze słownika zamiast trzymać kopie tekstów.
* **Brzmienie (D-14):** przy rozbieżności obowiązuje brzmienie słownika z #328 (zawierające wersje bardziej ogólne, bo kody są współdzielone, np. `SEARCH_RADIUS_EXHAUSTED` dotyczy dróg i lasu, `INVALID_RESPONSE` NMT/ISOK/GDOŚ). Wyjątek: trzy wpisy słownika miały nieaktualne brzmienie względem kodu (BDOT10k/GUNB zamiast „dostawcy routingu”/„publicznego API”) — przyjęto brzmienie interfejsu: `ACCESSIBILITY_CONTRACT_NOT_CONFIRMED`, `ACCESSIBILITY_PROVIDER_ERROR`, `PERMITS_CONTRACT_NOT_CONFIRMED`. Zmiana dotyczy też PDF.
* **Nowe klucze `reason`:** sześć przyczyn niekompletności agregatu POG (`no_boundary`, `no_zones`, `missing_area`, `overlapping_zones`, `zones_outside_boundary`, `share_sum_out_of_tolerance`), dotąd tylko w komponencie. Nieznany kod w `partLayerText` (teren złożony) i `exclusionLabel` (rynek) daje teraz etykietę zastępczą kategorii `reason`, nie surowy kod ani etykietę „default”.
* **Klucze kontekstowe `reason.<sekcja>.<kod>`:** żaden nie był potrzebny — przeanalizowane rozbieżne pary (m.in. `OUTSIDE_COVERAGE`, `SOURCE_NOT_RUNNABLE`, `FEATURE_DISABLED`, `SECTION_NOT_RECORDED`, `UNEXPECTED_ERROR`, `SERVICE_TIMEOUT`) mają to samo znaczenie w każdej sekcji. Gdy znaczenie się rozejdzie, dodaj klucz kontekstowy do słownika i opisz wybór tutaj.
* **Strażnik:** `frontend/lib/reasonLabelsSingleSource.test.ts` skanuje `lib`, `components`, `hooks`, `app` i kończy się błędem, gdy jakiś moduł definiuje własną mapę dla kodu kategorii `reason`. `backend/tests/test_report_mpzp_texts.py` sprawdza, że notki PDF równają się wpisom słownika, a moduły frontendu ich nie powielają.
* **Poza zakresem (nie są kodami `reason`):** statusy i stany interfejsu (`UNAVAILABLE_MESSAGES` widoku 3D, etykiety statusów sekcji, relacje drogi/budynków, powody odrzucenia aktu w `mpzpActs`), skróty kategorii POI i kody rodzajów transakcji spoza wolnego rynku (RCN).
* **Bez zmiany kontraktu API** (`*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian).

## Task 25.11 — globalny limit równoległości OCR i cache wyniku częściowego (#381, D-09, D-10, 2026-12-16)

* **Globalne sloty OCR (D-10):** `OCR_MAX_CONCURRENCY` obowiązuje teraz we wszystkich procesach aplikacji połączonych z jedną bazą (wcześniej N workerów uvicorna = N × limit). K = `OCR_MAX_CONCURRENCY` slotów to K sesyjnych blokad `pg_try_advisory_lock(hashtextextended('ocr-slot:<i>', 0))`, `i = 0…K-1` (`modules/documents/infrastructure/ocr_slots.py`, wzorzec z `services/singleflight.py`: dedykowane połączenie `NullPool`/`AUTOCOMMIT` z `advisory_lock_engine()`, odpytywanie co 0,25 s na jednym połączeniu czekającego). `ProcessDocumentWorker.run` zajmuje najpierw semafor lokalny (żeby w procesie nie czekało więcej niż K połączeń), potem slot globalny; oba czekają łącznie najwyżej `OCR_QUEUE_TIMEOUT_S`. Brak wolnego slotu = `DocumentWorkerBusyError` → `partial` + `DOCUMENT_TOO_EXPENSIVE` (jak dotąd).
* **Zwolnienie slotu:** zamknięcie połączenia w `finally` menedżera kontekstu, więc slot wraca także po anulowaniu żądania, po awarii procesu potomnego (`DocumentWorkerCrashedError`), po wyjątku zadania i po timeoutcie; anulowanie w trakcie oczekiwania na slot zamyka połączenie otwarte w wątku (`_Attempt.abandon`). Gdy umrze cały proces aplikacji, PostgreSQL zwalnia blokadę przy zamknięciu gniazda (zob. ograniczenia: martwe połączenie bez RST trzyma slot do wykrycia przez keepalive serwera).
* **Baza niedostępna:** kontrolowana degradacja do samego semafora lokalnego z ostrzeżeniem w logu i licznikiem `ocr.slots.degraded` (brak połączenia, błąd zapytania, dialekt inny niż PostgreSQL); nigdy 500 ani `Busy` z tego powodu. Metryki: `ocr.slots.{acquired,released,full,degraded}` obok dotychczasowych `ocr.outcome.*`.
* **Ustawienie:** `OCR_GLOBAL_LIMIT_ENABLED` (domyślnie `true`; w `settings.py` i `.env.example`; `docker-compose.yml` nie zawiera pozostałych `OCR_*`, więc bez zmian). `WorkerLimits.global_limit` domyślnie `false` w samym obiekcie (testy workera bez bazy zostają hermetyczne); produkcyjny worker bierze wartość z ustawień.
* **Cache wyniku z `DOCUMENT_TOO_EXPENSIVE` (D-09):** bez zmiany polityki w kodzie — wynik `partial` (a takim jest zawsze, gdy dokument przekroczył limit) już podlega TTL 15 min (`DEFAULT_PARTIAL_CACHE_MAX_AGE_MINUTES` w `services/cache.py`, liczony od `analyzed_at`), po którym jest liczony od nowa; `force_refresh` omija cache; trafienie nie woła ULDK (#380). Dotąd nie było to potwierdzone testem dla tego kodu przyczyny — teraz jest (poniżej). **Bez zmiany pól `AnalyzeResponse`:** `*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION` i `docs/report/field-mapping.md` bez zmian.
* **Testy:** `tests/test_ocr_global_slots.py` (dwa prawdziwe procesy `spawn`, każdy z własnym workerem i `OCR_MAX_CONCURRENCY=1`, zadania nigdy się nie nakładają; kontrola bez limitu globalnego nakłada się; K=2; pełna kolejka; zwolnienie po anulowaniu, awarii dziecka, wyjątku zadania i anulowaniu oczekującego; baza niedostępna i dialekt SQLite = degradacja; wyłączenie), `tests/test_ocr_partial_cache.py` (pełna globalna kolejka w prawdziwym workerze → `partial` + `DOCUMENT_TOO_EXPENSIVE`; ten sam wynik z cache w 14 min bez OCR i bez ULDK; `force_refresh` omija; po 16 min liczony od nowa).
* **Ograniczenia / do decyzji:** (1) limit jest na bazę, nie na hosta — dwie instancje z jedną bazą dzielą sloty, dwie bazy nie; (2) OCR i parsowanie dużych PDF dzielą te same sloty (jeden worker, jak w #345); (3) wszystkie procesy muszą mieć tę samą wartość `OCR_MAX_CONCURRENCY` — przy różnych wartościach limit jest najmniej restrykcyjny z nich; (4) każdy trzymany slot to jedno połączenie z bazą na czas OCR (do `OCR_MAX_CONCURRENCY` na proces), poza pulą żądań — `max_connections` PostgreSQL powinien to uwzględniać; (5) sloty nie są kalibrowane na skanach BIP (#358, D-08); (6) TTL 15 min jest stałą w kodzie, bez osobnego ustawienia.

## Task 27.12 — dane demo: Warszawa z wyższym limitem rozpakowania (#389, D-19, 2026-12-17)

* **Plan:** `backend/app/demo_seed/plan.py` ma teraz 5 gmin (Bielsko-Biała, Legnica, **Warszawa 146501 / 1465011**, Cieszyn, Sejny); Cieszyn i Sejny zostają (D-19).
* **Limit rozpakowania tylko dla demo:** w `docker-compose.yml` usługa `demo-seed` ma `ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES` = 4 GiB z własnej zmiennej `DEMO_ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES`; `backend`, `address-index-sync`, `pog-sync` i `Settings` zostają przy 2 GiB. Stopnia kompresji (`ARCHIVE_MAX_COMPRESSION_RATIO`, #382) **nie** podnoszono: paczka adresowa Warszawy (wydanie 2026-11-02) ma 213,2 MiB po pobraniu i 3,37 GiB (3 621 871 055 B) po rozpakowaniu, czyli stopień **16,2** przy limicie 200 (pozostałe paczki 1465011: 27,4 i 15,3).
* **Pomiar pełnego zasilenia (czysta baza, żywe usługi, projekt `dzialki-t389`):** `demo-seed` 424,6 s (POG 135,1 s, adresy 286,4 s, kontrola 3,1 s), kod 0, wszystkie kontrole OK — cel ≤ 15 min z #293 spełniony. Pamięć importu: szczyt `demo-seed` ok. 1,2 GiB, baza ok. 0,5 GiB (próbkowanie co 3 s); dysk: baza 270 MB, wolumen ok. 760 MB, artefakty 107 MB, rozpakowany XML nie trafia na dysk.
* **POG Warszawy:** akt „Plan ogólny m.st. Warszawy” istnieje w RU, ale `in_progress` (16 014 stref zaimportowanych). Analiza działki korpusu `146510_8.0502.1/3` daje `200`/`partial`, POG `in_progress` bez aktu i stref dla działki, `manual_review_required` — nie `no_coverage`. Opisane w `docs/operations/demo.md`.
* **Testy:** `test_demo_seed.py` (Warszawa w planie, zakres adresowy), `test_docker_compose_db.py` (tylko `demo-seed` ma wyższy limit, własna zmienna, 4 GiB > paczka Warszawy, brak zmiany limitu kompresji), `test_address_dictionary_import.py` (ta sama paczka odrzucona przy limicie rozmiaru, przyjęta po jego podniesieniu; stopień < 200).
* **Ograniczenia / do decyzji:** import trzyma całą paczkę w pamięci (213 MiB) i potrzebuje ok. 1,2 GiB RAM kontenera; brak pomiaru na maszynie z mniejszą pamięcią i bez cache obrazów. Analiza działek korpusu w Warszawie pozostaje `partial` (KIMPZP bez odpowiedzi, POG w opracowaniu) — poza zakresem tego zadania.

## Task 27.11 — E2E: konteksty P2 w przeglądarce bez dostępu do sieci (#388, D-18, 2026-12-17)

* **Włączone w stosie E2E:** `MARKET_CONTEXT_ENABLED`, `ADDITIONAL_CONSTRAINTS_ENABLED`, `PERMITS_CONTEXT_ENABLED`, `ACCESSIBILITY_CONTEXT_ENABLED` w `docker-compose.e2e.yml` (poprzednio dwa pierwsze były `false`). Ręczny wybór strefy MPZP poza zakresem (D-18).
* **Zamrożone źródła sieciowe:** realne odpowiedzi RCN, GZWP, hałasu (Ekoportal), atlasu geologicznego PIG-PIB i GIOŚ dla działki `126105_9.0001.580/4` w `backend/tests/fixtures/e2e_p2/krakow_126105_9.0001.580_4/` (29 odpowiedzi, `manifest.json` z czasem pobrania 2026-12-17, adresem, statusem i SHA-256 odpowiedzi surowej), pobrane skryptem `backend/scripts/capture_e2e_p2_fixtures.py` (tylko odczyt; z RCN usunięto atrybuty osobowe i adresowe). Dopasowanie po warstwie i obszarze działki (`backend/tests/e2e_p2.py`), nieznane żądanie dla działki z zestawem → HTTP 599 i naruszenie jak dotąd.
* **Dane lokalne zasiane przy starcie serwera E2E:** BDOT10k powiat Kraków (wycinek realnej paczki, produkcyjny import) dla drogi, zabudowy sąsiedniej i dostępności; realne próbki plików GUNB (3 partycje, produkcyjny `import_partition`). **Jedyna modyfikacja danych:** numer działki jednej realnej decyzji GUNB (570/2016) przestawiono na działkę E2E (próbka nie ma decyzji dla niej) — opisane w `docs/operations/e2e.md`.
* **Działki bez zestawu P2 (Warszawa, Góra Kalwaria):** źródła sieciowe P2 odpowiadają HTTP 503 (sekcja „usługa niedostępna”, nigdy „brak przecięcia”), bez naruszenia. Awarie P2 wstrzykuje `POST /__e2e/faults` (`rcn|gzwp|noise|geology|air`, `http_5xx`). Zegar kontekstów P2 jest w procesie E2E zamrożony na dzień pobrania (okno RCN 24 mies. nie przesuwa się z kalendarzem).
* **Scenariusze (`frontend/e2e/p2-contexts.spec.ts`):** wszystkie sekcje P2 dostępne (rynek 7 obserwacji, statystyki ukryte; dostępność po sieci; decyzja GUNB; hałas i GZWP „brak przecięcia”; geologia i jakość powietrza odczytane); RCN, potem GZWP niedostępne (sekcja „usługa niedostępna”, pozostałe sekcje i strefy MPZP bez zmian); działka bez zestawu P2; 3 nowe zrzuty (`result-p2-krakow|permits|additional-desktop`). Testy backendu: `tests/test_e2e_server.py` (+7).
* **Zmienione wzorce (zamierzone, obejrzane):** `result-krakow-desktop`, `result-krakow-mobile`, `result-partial-desktop`, `basemap-orto-desktop` — dane BDOT Krakowa zwiększają liczbę sprawdzonych sekcji (4→6 z 11; 3→5) i rysują budynki sąsiednie na mapie; pozostałe bez zmian.
* **Obserwacje z pobrania:** usługa hałasu Ekoportalu była przeciążona (HTTP 400 `ExceptionReport` po ok. minucie dla warstw dróg, potem odpowiadała); warstwa nocna głównych dróg dla tego obszaru ma ok. 270 MB (ponad limit adaptera 8 MB), więc nie ma jej w zestawie. Wynik hałasu dla działki zależy od chwili pobrania — przy ponownym pobraniu mogą pojawić się warstwy `unavailable`.
* **Do decyzji właściciela:** (1) czy zamrażać zestawy P2 także dla Warszawy i Góry Kalwarii (dziś 503 = „niedostępne”); (2) czy przypisanie realnej decyzji GUNB do działki E2E jest akceptowalne, czy szukać działki z realną decyzją w próbce; (3) zamrożony zegar P2 oznacza, że zestaw nie starzeje się z kalendarzem, ale zmiana kontraktu usług wymaga ponownego pobrania (skrypt `capture_e2e_p2_fixtures.py`).
* **Bez zmiany kontraktu API** (`*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian).

## Task 24.3 — poziomy komunikatów, deduplikacja ostrzeżeń i źródeł (#329, AU-303, 2026-12-17)

* **Semantyka poziomów:** `info` — stan do wiadomości (także brak danych w źródle, który nie jest awarią), `warning` — wynik częściowy albo wymagający uwagi, `error` — wyłącznie awaria źródła lub systemu. `OUZ_DATA_UNAVAILABLE` → `info`; `OUZ_GEOMETRY_UNAVAILABLE`, `POG_SCENARIO_UNKNOWN`, `POG_VECTOR_DATA_REQUIRED` → `warning` (u źródła i w tabeli `SEVERITY_CAPS`, która obniża je także w zapisach sprzed zmiany). Błędne wejście analizy (`OUZ_INVALID_*`, `POG_INVALID_PARCEL_GEOMETRY`) i awarie źródeł (`POG_SOURCE_UNAVAILABLE`, `MPZP_DISCOVERY_UNAVAILABLE`…) zostają `error`. Statusy sekcji bez zmian (rozłączne), awaria źródła nadal nigdy nie jest „brakiem ograniczeń”.
* **Grupowanie:** `app/schemas/warning_consolidation.py` (`consolidate_warnings`) — ta sama treść po usunięciu prefiksu reguły/wielkości liter/kropki = jeden wpis z `codes` (wszystkie kody) i `sections`; poziom najwyższy z grupy. Działa w walidatorze `AnalyzeResponse`, więc obejmuje analizę, wznowienie i odczyt zapisu. Kod, który szuka kodu ostrzeżenia (`completeness`, `report_summary`, filtr wznowienia, `ResultPogSection`/`resultSummary`), sprawdza `codes`.
* **Źródła:** `unique_sources` po `source_id` (bez niego po nazwie) + `data_release_id` + wersja aktu; poprzednio klucz bez `source_id` zawierał `fetched_at`, więc ta sama usługa pobrana dwa razy była dwoma wpisami. Wspólny wpis bierze najniższą pewność i flagę weryfikacji (OR).
* **Metryka pewności:** jedna — „Pewność danych źródła” z opisem; pasma w kategorii `confidence_band` słownika `shared/labels.pl.json` (wersja 2026-12-17.1), `describe_confidence` (PDF) i `lib/confidence.ts` (UI) dają to samo; przy fladze weryfikacji etykieta to „wymaga weryfikacji”, nigdy „wysoka”. PDF: tabele 8.4 (kody, sekcje) i 9.1, załącznik B bez osobnej kolumny „wymaga/nie wymaga weryfikacji”, opis metryki pod tabelą źródeł.
* **Kontrakt:** `WarningMessage.codes`, `WarningMessage.sections`; `WARNINGS_RESULT_SCHEMA_VERSION` 1.0 w `RESULT_CONTRACT_VERSION` (`…+warnings-v1.0`, przed `quality`); `docs/report/field-mapping.md` odświeżony; ADR-040.
* **Testy:** wspólne przypadki `shared/warnings-parity.json` (backend `tests/test_warning_consolidation.py`, frontend `lib/warnings.test.ts`); przypadek `23_8_audit` = 9 ostrzeżeń → 4 (MPZP wiele aktów, OUZ `info`, POG `warning`, jedno zgrupowane „Wynik wymaga ręcznej weryfikacji.” z 6 sekcjami), 6 źródeł → 4; migawka widoku PDF (`tests/fixtures/snapshots/warnings_23_8_report.txt`) i UI (inline snapshot w `components/ResultWarningsSection.test.tsx`); zgodność karty podsumowania (TS i Python) z zgrupowaną listą.
* **Ograniczenie:** oryginalnej odpowiedzi audytu `23/8` (9 ostrzeżeń) nie ma w repozytorium — przypadek jest odtworzeniem z tekstów produkcyjnych kodów, nie zamrożoną odpowiedzią usług; nie wykonano przebiegu `--live`. Zgrupowany wpis ma `source_name` pierwszej sekcji.

## Task 25.2 — wspólny limiter, wielu workerów, migracje jako osobny krok (#339, AU-402, 2026-12-18)

* **Wspólny limiter:** liczniki okna stałego (60 s) są w tabeli `rate_limit_counters` (migracja `050_rate_limit_counters`, `UNLOGGED`); zliczenie to jedno atomowe `INSERT … ON CONFLICT DO UPDATE` z czasem z zegara bazy (`app/core/rate_limit_store.py`, `app/core/rate_limit.py`). Limit obowiązuje łącznie wszystkie workery i kontenery z jedną bazą; `RATE_LIMIT_BACKEND=memory` wraca do licznika procesu. PostgreSQL zamiast Redisa (bez nowej zależności), zgodnie z blokadami single-flight i slotami OCR. Kontrakt 429 bez zmian (`ErrorResponse`, `request_id`, `Retry-After`, CORS). Polityka = `moduł:linia` wywołania `rate_limit(...)` albo jawny `name=`.
* **Awaria bazy (decyzja fail-soft dla wszystkich klas endpointów):** limit przechodzi na licznik lokalny procesu (timeout 1 s, obwód 5 s, ostrzeżenie w logu, metryka `rate_limit.degraded`); nigdy 500 ani „bez limitu”. Do potwierdzenia przez właściciela (ADR-041).
* **Migracje:** `python -m app.db.migrate` = `alembic upgrade head` pod `pg_try_advisory_lock`; usługa `migrate` w `docker-compose.yml`, usługi aplikacyjne czekają na `service_completed_successfully` i mają `RUN_MIGRATIONS=false`. Entrypoint domyślnie nadal migruje (tym samym modułem, pod blokadą), więc `backend-test`, stos E2E i `docker run` działają bez zmian.
* **Start:** `app.main` odmawia startu bez `ACCESS_TOKEN_SECRET(S)` przy `WEB_CONCURRENCY` > 1, `--workers N`/`-w N` lub `APP_ENV=production`. Pula SQLAlchemy wymiarowana: `procesy × (pool + overflow + 4) ≤ DB_CONNECTION_BUDGET` (80); 1 proces = 5 + 10 jak dotąd.
* **Dokumentacja:** `docs/operations/deployment.md`, ADR-041; ADR-017 oznaczony jako zastąpiony w części o limiterze. `.env.example` i README zaktualizowane.
* **Testy:** `backend/tests/test_rate_limit_shared.py` (dwa procesy `spawn`: 16 żądań, limit 10 → dokładnie 10 × 200, kontrola z `memory` daje 16 × 200; awaria bazy bez 500 z kontraktem 429; start odmawiany; 3 równoległe migracje na pustej bazie; blokada i kod wyjścia 2), rozszerzone `test_docker_compose_db.py`, `test_alembic.py`, `test_supply_chain.py`.
* **Ograniczenia:** limity LLM (`MPZP_LLM_MAX_*`) i `MAP_TILE_UPSTREAM_MAX_CONCURRENCY` nadal w procesie; port `8000:8000` stały (replikacja wymaga proxy); kroczące wdrożenie między wydaniami o innych numerach linii ma chwilowo rozłączne liczniki; nie zmieniono `AnalyzeResponse` (wersje schematu bez zmian).

## Task 24.7 — układ mobilny z arkuszami dolnymi (#333, AU-307, D-20, 2026-12-18)

* **Przełom układu:** 768 px. Poniżej (`useIsMobile`, `matchMedia('(max-width: 767px)')`, `hooks/useMediaQuery.ts`) strona renderuje inne drzewo; od 768 px układ pulpitowy bez zmian (wzorce `*-desktop.png` nietknięte). Mapa (`MapViewLoader`) stoi w tym samym miejscu drzewa w obu układach, więc zmiana rozmiaru okna jej nie przebudowuje.
* **Mobile:** mapa zajmuje całą wysokość pod nagłówkiem 48 px (`100dvh`). Kompaktowy pasek („Znajdź działkę” + „Warstwy”, `aria-expanded`) zastępuje stałą kartę wyszukiwania: panel wyszukiwania (ten sam `SearchPanel`, stan pól zachowany — wrapper `hidden`) otwiera się pod paskiem, zamyka po analizie i zwija wynik, żeby nie nachodzić na arkusz. Wynik i inspektor POG leżą w arkuszu „Wynik analizy”, a panel POG, widok 3D, pokrycie, podglądy WMS i uwaga prawna (stopka pulpitowa) w osobnym arkuszu „Warstwy mapy i panel POG” (zamykany, zawsze zamontowany, więc stan warstw nie ginie).
* **`components/BottomSheet.tsx`:** trzy stany (zwinięty 60 px / połowa 40% / pełny pod paskiem). Uchwyt = natywny przycisk (`aria-expanded`, `aria-controls`), strzałki góra/dół, Escape cofa o stopień (z połowy zamyka arkusz warstw), przycisk połowa/pełny, przeciągnięcie uchwytu o >= 28 px zmienia stan o stopień (przyciągnięcie po puszczeniu, bez śledzenia palca), `setPointerCapture` dla myszy. Zwinięta treść `inert`; arkusz przykryty innym (`suppressed`) jest `inert` i ukryty ze stanem zachowanym; zmiany stanu ogłasza `role="status"`. To region, nie `dialog` (mapa nad arkuszem pozostaje używalna). Po otwarciu warstw fokus na uchwycie, po zamknięciu wraca na „Warstwy”.
* **Mapa >= 50% wysokości:** w stanie domyślnym (bez arkusza) mapa ma ok. 764 z 812 px, przy arkuszu w połowie nad nim zostaje 60% obszaru mapy (>= 50% ekranu — test sprawdza `sheet.y >= 406`). Atrybucja MapLibre jedzie nad widocznym arkuszem (`--sheet-inset`), przełącznik podkładu (#385) przeniesiony w lewy górny róg pod paskiem, bo prawy dolny róg zajmuje zawinięta atrybucja; kontrolki zoomu pod paskiem.
* **Cele dotykowe:** na mobile przyciski, podsumowania, zakładki, pola i etykiety pól wyboru >= 44 px (reguły z prefiksem `.workspace`, bo klasy komponentów mają wyższą specyficzność), przyciski MapLibre 44 px. Linki w treści akapitu wyłączone (WCAG 2.5.8). Test `smallTouchTargets` sprawdza stan domyślny, wyszukiwanie, arkusz wyniku (połowa/pełny/zwinięty), warstwy i inspektor.
* **Tablet 768–1023 px:** panel wyszukiwania i stos wyniku (430 + 440 px) nachodziły na siebie w 768 px; szerokości ograniczone do 360 px (`min(360px, 50% - 30px)`). Stos wyniku nadal częściowo zasłania kontrolkę zoomu w prawym górnym rogu (jak na pulpicie).
* **D-20:** stos wyniku nie nachodzi na panel POG (osobne arkusze; w danym momencie widoczny jeden, a w arkuszu wyniku inspektor i karta układają się w kolumnie). Testy: `e2e/mobile-sheet.spec.ts` (9: 7 mobile, 2 tablet), `app/pageMobile.test.tsx` (6), `components/BottomSheet.test.tsx` (10), `hooks/useMediaQuery.test.tsx` (2); nowe moduły w `coverage.include`.
* **E2E:** helper `openSearch`; `analyzeParcelId` otwiera pasek sam. Zmienione wzorce (zamierzone, obejrzane): `initial-mobile`, `address-suggestions-mobile`, `result-krakow-mobile`. Nowe: `search-open-mobile`, `result-sheet-collapsed-mobile`, `result-sheet-full-mobile`, `layers-sheet-mobile`, `initial-tablet`, `result-krakow-tablet`.
* **Ograniczenia / do decyzji:** (1) przeciąganie nie podąża za palcem (stan zmienia się po puszczeniu); (2) pierwszy render po hydratacji jest pulpitowy, potem przełącza się na mobilny (krótki błysk układu; `getServerSnapshot` = `false`); (3) przejście przez próg 768 px (obrót tabletu) przebudowuje panele warstw (przełączniki WMS wracają do domyślnych); (4) atrybucja MapLibre na mobile jest rozwinięta i zawinięta na 3–4 linie (jak wcześniej) — do rozważenia tryb kompaktowy; (5) wysokości stanów (60 px / 40% / pełny) i próg 28 px przeciągania to wartości robocze; (6) testy nie obejmują fizycznego urządzenia ani czytnika ekranu — dostępność sprawdzona RTL i drzewem ARIA Playwrighta.
* **Bez zmiany kontraktu API** (`*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian).

## Task 28.9 — rejestr awarii usług KIMPZP z live smoke (#378, 2026-12-18)

* **Skrypt:** `backend/scripts/kimpzp_outage_register.py` (tylko biblioteka standardowa) czyta raport JSON live smoke i poprzedni rejestr, zapisuje nowy rejestr i podsumowanie Markdown. Gmina = TERC z identyfikatora działki (`146510_8.…` -> `1465108`). Awaria gminy w przebiegu = którakolwiek jej działka ma kod kanału `kimpzp` z listy awarii (`KIMPZP_SERVICE_ERROR`, `KIMPZP_NO_RESULT_UNVERIFIED`, `…PARTIAL_SERVICE_ERROR`, `…UNRECOGNIZED_RESPONSE`, `…EMPTY_RESPONSE`, `MPZP_DISCOVERY_UNAVAILABLE`) albo status `unavailable`/`unknown` bez kodu. `KIMPZP_NO_RESULT_UNVERIFIED` (Warszawa, lista `KIMPZP_UNVERIFIED_NO_RESULT_SERVICES`) liczy się jako awaria. Udany odczyt (`available`/`no_match`) zeruje licznik; działki bez odpowiedzi i `no_coverage` niczego nie zmieniają.
* **Rejestr:** `docs/operations/kimpzp-outages.json` — TERC, kod, `first_seen`, `last_seen`, `consecutive_runs`, `last_success`, ostatni przebieg; bez identyfikatorów działek i treści odpowiedzi. Lista „do zgłoszenia” = seria trwa > 14 dni (14 nie, 15 tak). Idempotencja po `run_id`, odrzucenie przebiegu starszego od ostatniego.
* **Workflow:** krok „Rejestr awarii KIMPZP” w `live-smoke.yml` (`continue-on-error`, po artefakcie wyniku): pobiera poprzedni rejestr z artefaktu `kimpzp-outage-register` ostatniego przebiegu, który go zapisał (`gh run list`/`gh run download`, domyślny token, nowe uprawnienie `actions: read`), z pliku w repozytorium jako wartością początkową; dopisuje podsumowanie do `GITHUB_STEP_SUMMARY` i wysyła nowy artefakt (90 dni). Bez sekretów i bez pushy.
* **Awaria rejestru:** uszkodzony plik, zmiana schematu rejestru lub raportu smoke, pusty wynik, brak obserwacji KIMPZP, nieoczekiwany wyjątek => kod 2, `::error::`, w podsumowaniu „NIEDOSTĘPNY … to NIE oznacza braku awarii”, nowy rejestr nie jest zapisywany; wynik smoke bez zmian.
* **Zasilenie rzeczywistymi przebiegami:** rejestr w repozytorium zbudowano z raportów JSON 5 rzeczywistych przebiegów GitHub Actions (pobranych `gh run download`, tylko odczyt): 43857513887 (2026-11-16), 45178018506 (11-23), 46431573616 (11-30), 47831615023 (12-07), 49371658302 (12-14). Wynik: Bielsko-Biała (`2461011`) — `KIMPZP_SERVICE_ERROR` od 2026-11-16, 5 kolejnych przebiegów, 28 dni => na liście do zgłoszenia; Warszawa (`1465108`) była awarią do 11-23, potem w korpusie `no_match` (przebiegi sprzed poprawki `KIMPZP_NO_RESULT_UNVERIFIED`), więc jej awaria od 2026-12 pojawi się dopiero w pierwszym przebiegu z obecnym kodem.
* **Procedura:** `docs/operations/kimpzp-outages.md` (kto: właściciel, nigdy automat; kanał z Task 28.5 pkt 4; szablon tymczasowy do czasu #374).
* **Testy:** `backend/tests/test_kimpzp_outage_register.py` (3 zamrożone przebiegi, próg 13/14/15 dni, Warszawa, failure injection: uszkodzony plik, zmiana schematu, pusty wynik, brak pliku, wyjątek), rozszerzony `test_live_smoke_workflow.py`.
* **Ograniczenia:** rejestr obejmuje tylko 7 gmin korpusu; nie wykonano przebiegu workflow (kroku `gh run download` w Actions nie zweryfikowano na żywo; ścieżkę rejestru sprawdzono lokalnie na artefaktach); bez zmiany kontraktu API.

## Task 25.5 — retencja danych i czyszczenie (#342, AU-405, 2026-12-18)

* **Polecenie:** `python -m app.maintenance purge [--dry-run] [--only …]` (`backend/app/maintenance/`): jedna linia JSON z `found`/`deleted` per kategoria (`analyses`, `rate_limit_counters`, `llm_cache`, `tile_cache`, `import_artifacts`), kody wyjścia 0/1/2/3. Progi w ustawieniach (`RETENTION_*`, `.env.example`; domyślnie analizy 365 dni, kafle 45 dni, zachowane wydania importu: aktywne + 2, liczniki 24 h, partia 200). Usługa Compose `retention-purge` (profil `maintenance`) i linia cron w `docs/operations/retention.md`; nie dodano do `import-scheduler`.
* **Analizy:** migracja `051_analysis_retention` — `analyses.last_accessed_at` (ustawiane co najwyżej raz na dobę przy odczycie wyniku i trafieniu w cache analizy) oraz `analysis_tombstones`. Po usunięciu raport, załącznik, pakiet audytowy, eksport, linki, dokument przypięty i wznowienie zwracają `404 ANALYSIS_EXPIRED` z `request_id`. Blokada doradcza wyklucza nakładanie się czyszczeń; analizy usuwane partiami (`SKIP LOCKED`).
* **Pliki importu:** kasowane są tylko pliki oryginałów (wiersze `source_artifacts` zostają jako dowód pochodzenia), wyłącznie dla wydań spoza „aktywne + N”, starszych niż 30 dni i niewskazywanych przez rastry, dokumenty ani słownik adresów. Katalog kafli NMT jest pomijany.
* **Nie zrobiono:** deduplikacji analiz o tej samej sygnaturze (unieważniłaby linki użytkowników; ADR-042 pkt 7); oceny DPIA. Nota o danych osobowych: ADR-042 (adres z formularza nie jest zapisywany w analizie).
* **Dokumentacja:** ADR-042, `docs/operations/retention.md`. `AnalyzeResponse` bez zmian.

## Task 25.4 — obserwowalność i SLO (#341, AU-404, 2026-12-19)

* **Metryki:** `backend/app/core/metrics.py` (nowa zależność `prometheus-client` 0.27.0, przypięta w `requirements.in`/`requirements.lock` z hashami; czysty Python, bez zależności tranzytywnych; wybrana zamiast własnego formatu tekstowego, bo obsługuje histogramy, escapowanie etykiet i tryb wieloprocesowy). Rejestr: żądania HTTP per szablon trasy i klasa statusu (`MetricsMiddleware`), analizy (`cache` hit/miss × status) i ich czas, czas etapów orkiestratora (`stage()` zapisuje teraz histogram także bez `REQUEST_TIMING_ENABLED`), żądania wychodzące per źródło i wynik (owijka `httpx.send` instalowana zawsze; host spoza katalogu = `other`), status każdej sekcji per źródło (`section_quality`), przekroczenia budżetu RU, degradacja limitera oraz wszystkie liczniki `upstream_metrics` (`dzialki_events_total`).
* **`GET /metrics`:** za tokenem `METRICS_TOKEN` (min. 16 znaków, nagłówek Bearer, porównanie w stałym czasie); bez tokenu 404, zły/brak 401; limit zapytań jak dla `/health`. Nie jest publiczny i nie liczy samego siebie.
* **Logi:** `LOG_FORMAT=json` (domyślnie) — jedna linia JSON z `ts`, `level`, `logger`, `request_id`, `message`, dla zdarzeń analizy `event` + `fields`; redakcja sekretów jak wcześniej (dodano `metrics_token`). `LOG_FORMAT=text` przywraca stary format. Zmiana domyślnego formatu logów jest widoczna dla operatorów parsujących stdout.
* **Deploy:** `deploy/prometheus/{prometheus.yml,alerts.yml,alerts.test.yml}`, `deploy/grafana/` (provisioning + dashboard `dzialki-slo.json`), `deploy/docker-compose.observability.yml` (opcjonalny Prometheus + Grafana, obrazy przypięte skrótem, porty tylko 127.0.0.1; poza domyślnym stosem). Alarmy: skok 5xx, wypalanie budżetu błędu 99%, p95 > 20 s, niedostępność źródła (żądania i sekcje), przekroczenie budżetu RU, degradacja limitera, brak scrape'u. Opis: `docs/operations/slo.md`.
* **Weryfikacja:** metryki z lokalnego przebiegu `POST /analyze` na zamrożonych odpowiedziach (respx, harness BK-604) widać w `/metrics` z tokenem (`tests/test_metrics_analysis_run.py`), także awarię wstrzykniętą w ISOK (5xx źródła + sekcje `unavailable`, analiza nadal 200) i przekroczenie budżetu RU. Reguły alarmów sprawdza `promtool test rules` w kontenerze `prom/prometheus:v3.17.0` (11 przypadków, w tym wstrzyknięta awaria źródła i przebieg zdrowy bez alarmów); test w pytest ma znacznik `docker_cli` (poza CI), a spójność reguł/dashboardu z rejestrem metryk sprawdzają testy bez Dockera.
* **Nie zrobiono / do decyzji:** przebieg live smoke nie był uruchamiany (dashboard nie był zasilony przebiegiem live smoke; opcjonalny stos uruchomiono lokalnie w izolowanym projekcie Compose: Prometheus zescrapował `/metrics` z tokenem (`up=1`, 401 bez tokenu), wszystkie 11 reguł załadowanych bez błędu, Grafana wgrała dashboard, a 16 zapytań paneli wykonało się bez błędu składni — na seriach z kilku żądań `/health`, bez ruchu analiz); brak SLO „3 s do pierwszej sekcji” (API jest synchroniczne); tryb `PROMETHEUS_MULTIPROC_DIR` dla wielu workerów nietestowany na żywo; brak Alertmanagera/kanału (#374); progi alarmów do potwierdzenia przez właściciela. `AnalyzeResponse` bez zmian (wersje schematów bez zmian).

## Task 24.11 — warstwy wyniku na mapie i legendy (#337, AU-311, 2026-12-19)

* **Jedno źródło stylu:** `frontend/lib/layerStyles.ts` — `RESULT_LAYER_IDS` (10 warstw wyniku), `LAYER_COLORS` (kolor znacznika legendy i paintu), `RESULT_MAP_LAYER_IDS` (które warstwy MapLibre ukrywa dany przełącznik) i `LAYER_LEGEND` (etykiety z `shared/labels.pl.json`, kategoria `map_layer`; noty „brak geometrii” w kategorii `map_layer_note`, termin `no_geometry`; wersja słownika 2026-12-19.1, nowe `fallbacks`). Hook `useResultMapLayers` generuje przełączniki i widoczność z tych struktur (jeden efekt zamiast osobnego na każdą warstwę; wyłączona warstwa nie wraca po odświeżeniu geometrii).
* **Zmiana:** zbiorcza warstwa „Ryzyka i formy ochrony” (`risks`) rozdzielona na `risk_flood` (strefy zalewowe, turkus `#00677a`) i `risk_nature` (formy ochrony przyrody, fiolet). Każda ma etykiety na mapie (warstwa `symbol`, glify „Open Sans Semibold” z `public/map-fonts`): typ i nazwa formy oraz odległość od działki albo „przecina działkę” (`lib/riskLayers.ts`; tekst z pól strukturalnych i słownika, `null` odległości nie jest 0 m). Przypisanie pozycji do sekcji: pole `section`, a dla zapisów sprzed BK-303 typ ryzyka.
* **Geometria w API (stan faktyczny):** droga (`road_context.nearest.road_geojson`, `link_geojson`), budynki (`neighbour_buildings.buildings[].geometry_geojson`, pierścień 50 m), ryzyka (`risks[].geometry_geojson` — także obiekty „w pobliżu”, z `distance_m`) — warstwy istnieją. **Linie energetyczne: `AnalyzeResponse` nie niesie ich geometrii ani wyniku** (BDOT10k ma tabelę `bdot_powerline` i liczy je w `/coverage`, ale analiza ich nie zwraca), więc nie ma warstwy ani przełącznika; nie dodano pola do API (to osobne zadanie z kontraktem, nie „mała zmiana”). `risk_sections[].proximities` nie ma geometrii (tylko odległości).
* **Stan „brak geometrii”:** przełącznik wyłączony, chip „brak geometrii”, nota z przyczyny (`aria-describedby`). Statusy rozłączne: sekcja `unavailable`/`error` => nota „nie oznacza braku ograniczeń” + stan warstwy „awaria warstwy”; `unknown` => „dane niepełne”; `available` bez obiektów => „źródło odpowiedziało, ale nie wykryto obiektów”; brak sekcji => „nie sprawdzono”.
* **Kontrast:** `lib/layerStyles.test.ts` (helper `test/contrast.ts`): znaczniki legendy >= 3:1 względem tła panelu, linie stref >= 3:1, tekst etykiety do halo >= 4,5:1; kolor legendy pokrycia terenu ściemniony (`#4d7a2a`, wcześniej `#739b43` < 3:1). Kolory warstw wyniku unikalne (strefy zalewowe nie dublują błękitu aktów MPZP).
* **Testy:** `lib/riskLayers.test.ts`, `lib/layerStyles.test.ts`, rozszerzony `components/ResultPanel.test.tsx` (warstwy i etykiety, nazwy dostępnościowe, nieudostępniona sekcja), `e2e/result-layers.spec.ts` (4 scenariusze; test z dopisanymi dwiema pozycjami `risks[]` służy wyłącznie kontroli renderowania etykiet — zamrożone dane E2E nie mają obiektów ISOK/GDOŚ przecinających działkę Kraków). Nowe wzorce: `layers-legend-desktop`, `layers-risks-desktop`, `layers-legend-mobile`.
* **Miejsce legendy:** przełączniki warstw wyniku zostają w karcie wyniku (na mobile w arkuszu „Wynik analizy”); arkusz „Warstwy mapy i panel POG” zawiera nakładki WMS/POG/3D (bez zmiany).
* **Bez zmiany kontraktu API** (`*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian).

## Task 25.3 — utwardzony profil produkcyjny (#340, AU-403, 2026-12-19)

* **Nakładka** `docker-compose.prod.yml` (ADR-043) na `docker-compose.yml`: usługa `caddy` (obraz przypięty digestem, `deploy/Caddyfile`) jako jedyny wlot 80/443; `db`, `backend`, `frontend` bez portów hosta (`ports: !reset []`). Jedna domena: `/api/*`, `/analyze*`, `/report/*`, `/geocode*`, `/health`, `/health/live`, `/health/ready` do backendu, reszta do frontendu; `NEXT_PUBLIC_API_BASE_URL` = `PUBLIC_ORIGIN`, CORS = ta sama domena. Wymagane `PUBLIC_HOST`, `PUBLIC_ORIGIN`; TLS: `CADDY_TLS=internal` (domyślnie, samopodpisany) albo e-mail (Let's Encrypt).
* **Aplikacja:** `API_DOCS_ENABLED` (`Settings.api_docs_enabled`/`docs_enabled`; domyślnie wyłączona przy `APP_ENV=production`) — w `app/main.py` trzy argumenty `FastAPI(...)`; `/docs`, `/redoc`, `/openapi.json` = 404. Ostrzeżenia startowe w produkcji (`production_warnings`: CORS spoza `https://`, zaufane proxy bez listy sieci), bez odmowy startu. `docker-entrypoint.sh`: `NAZWA_FILE` dla `DATABASE_URL`, `ACCESS_TOKEN_SECRET(S)`, `ADMIN_API_KEYS`, `GEMINI_API_KEY`.
* **Nagłówki** (Caddy, każda odpowiedź): HSTS 2 lata + includeSubDomains + preload, nosniff, Referrer-Policy (raporty zostają `no-referrer`), X-Frame-Options, Permissions-Policy, COOP, CSP (`worker-src blob:`, OSM jako jedyne zewnętrzne źródło, `frame-ancestors 'none'`); `'unsafe-inline'` w script-src/style-src to udokumentowane ograniczenie. Zamiast `next.config.ts` (zmieniłoby dev i E2E).
* **Limiter:** `RATE_LIMIT_TRUST_FORWARDED_FOR=true`, `RATE_LIMIT_TRUSTED_PROXIES`, `TRUSTED_PROXY_COUNT=1` tylko w nakładce; sfałszowany `X-Forwarded-For` nie omija limitu (sprawdzone na działającym stosie).
* **Sekrety:** pliki z `SECRETS_DIR` (generator `scripts/prod-secrets-init.sh`) jako `/run/secrets/*`; baza z `POSTGRES_PASSWORD_FILE`; logi Caddy bez `access_token`, `X-Analysis-Token`, `X-Admin-Key`.
* **Kontrola:** `scripts/check_security_headers.sh` (nagłówki, 404 dokumentacji przez proxy i wprost z backendu, przekierowanie HTTP, porty hosta, zamknięte porty; ostrzeżenie = błąd) i zadanie CI `production-profile`. Instrukcja: `docs/operations/deployment.md`, „Profil produkcyjny”.
* **Nie zrobiono / nieweryfikowane:** zadanie CI nie było uruchomione na GitHub Actions (logikę sprawdzono lokalnie tą samą sekwencją poleceń); Let's Encrypt (ACME) nie sprawdzano; CSP sprawdzono w Chromium na stronie głównej z mapą OSM/ortofoto, przełączeniem podkładu i zoomem, bez pełnego przebiegu analizy działki; brak nonce w CSP; `/operations` i endpointy administracyjne bez allowlisty IP. Bez zmiany kontraktu API.

## Task 24.9 — inspektor POG: etykiety profili, uchwała i daty (#335, AU-309, 2026-12-19)

* **Kontrakt `GET /api/v1/map/pog/states/{state}/features/{id}`:** schemat `pog-inspector/3`; `act.ru_publish_date` (data publikacji aktu w Rejestrze Urbanistycznym) z `pog_ru_catalog.publish_date` przez `pog_registry_entries.ru_published_act_id` (`LEFT JOIN` w `_FEATURE_SQL`; `null`, gdy wykaz nie zna wersji). Nie jest to `AnalyzeResponse`, więc `*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION` i `field-mapping.md` bez zmian.
* **Karta strefy:** linia nagłówka „Uchwała XXV/529/2026 z dnia 25.06.2026 · obowiązuje od 15.08.2026 · opublikowano 01.09.2026” (`pog-inspector-act-line`); brakujący element to „brak danych” (np. „opublikowano: brak danych”). Wiersze „Daty” zawierają teraz tylko wejście w życie i początek wersji aktu. Brak profili, brak wartości wskaźnika i brak daty mają w inspektorze jedno sformułowanie „brak danych” (stała w `PogFeatureInspector.tsx`). Etykieta `null_style.label` w `shared/pog-presentation.json` („brak wartości w danych”, legenda mapy i raport) celowo nie została zmieniona: jej zmiana zmienia `semantic_sha256` referencyjnych map raportu (`tests/test_report_map.py`, 7 testów) i wymaga decyzji o ponownym zamrożeniu referencji — do decyzji właściciela.
* **Profile:** `shared/labels.pl.json` kategoria `profile` ma 42 kody `KPT-MPZP-*` (było 7); etykiety to dosłowne `xlink:title` z zamrożonych odpowiedzi WFS RU (źródło w kluczu `sources`; brzmienie urzędowe bez poprawek, także rażące: „teren drogi głównej ruchu przyspieszonego”, „usług kultu religijnego”). Test sprawdza, że każdy kod w zamrożonych odpowiedziach RU ma etykietę równą urzędowemu tytułowi.
* **Parytet z kartą strefy wg RU (5 punktów, Bielsko-Biała, JPT 246101):** `backend/tests/fixtures/ru_inspector_parity/` — WFS `StrefaPlanistyczna` (BBOX 2 m wokół 5 punktów), `AktPlanowaniaPrzestrzennego`, `DokumentFormalny` oraz nagłówki HEAD pliku GML aktu 1175, nagrane 2026-12-19 przez `scripts/capture_ru_inspector_parity.py` (adres, czas UTC, SHA-256 w `manifest.json`; wyłącznie `rejestr-urbanistyczny.gov.pl`). `tests/ru_inspector_parity_support.py` czyta wartości wprost z XML i buduje odpowiedź inspektora produkcyjnymi ścieżkami; `tests/test_ru_inspector_parity.py` porównuje oba; ta sama fixtura (`frontend/test/fixtures/ru-inspector-parity-bielsko.json`, regeneracja `python -m tests.ru_inspector_parity_support`) zasila `components/PogFeatureInspector.parity.test.tsx` (oznaczenie i nazwa, cztery wskaźniki z jednostkami, profile podstawowe i dodatkowe, uchwała z odnośnikiem, dziennik, data publikacji, „obowiązuje od”) oraz testy braku `KPT-*` dla wszystkich 42 kodów.
* **Wynik porównania:** uchwała XXV/529/2026 z 25.06.2026, obowiązuje od 15.08.2026 (zgodnie z opisem w zgłoszeniu), publikacja w RU 01.09.2026; strefa komunikacyjna 24SK nie ma wskaźników w źródle (pokazane jako „brak danych”, nie 0). Karta serwisu zewnętrznego rejestrplanowogolnych.pl / e-mapa nie była odpytywana (porównanie dotyczy urzędowych danych RU).
* **Nie zrobiono / ograniczenia:** (1) publiczne API wykazu RU (`POST /api/public/published/query`) 2026-12-19 odpowiada HTTP 400 (kod 3000) także dla ciała żądania z `capture_ru_pog_national.py` — data publikacji pochodzi z zamrożonego wykazu `ru_national` (nagranie 2026-10-13, akt 1175, `publishDate` 2026-09-01); skrypt `capture_ru_pog_national.py` wymaga sprawdzenia. (2) Stos E2E nie ma danych POG (pusta baza), więc żaden scenariusz E2E nie otwiera karty strefy i nie dodano zrzutu ekranu. (3) Pole `obowiazujeOd` strefy (np. 2025-04-03) różni się od daty obowiązywania aktu (2026-08-15); inspektor pokazuje datę aktu.

## Task 24.6 — permalink i udostępnianie (#332, AU-306, 2026-12-19)

* **Backend:** nowy `GET /analyze/{id}` (`app/routers/analyze.py`, `app/services/analysis_snapshot.py`) odtwarza `AnalyzeResponse` wyłącznie z zapisanego snapshotu (`build_analyze_response_from_analysis`) — bez ponownej analizy i bez sieci. Token w nagłówku `X-Analysis-Token` (albo `access_token`); brak/zły/wygasły/cudzy token to jednolite 403 (przed odczytem bazy, więc nie zdradza istnienia analizy); poprawny token dla analizy usuniętej retencją to 404 `ANALYSIS_EXPIRED` (#342), dla nieistniejącej zwykłe 404. Pole `access_token` w odpowiedzi jest ucięte do terminu tokenu użytego do odczytu (`issue_link_token(..., "share", presented_expires_at=...)`), więc krótki link nie daje 30-dniowego dostępu. Nagłówek `X-Snapshot-SHA256` (wystawiony w CORS) = SHA-256 kanonicznego JSON-u bez `access_token`; ten sam snapshot daje ten sam skrót przy każdym odczycie. Odpowiedź ma `Referrer-Policy: no-referrer` i `Cache-Control: private, no-store` (middleware AU-012 już obejmuje `/analyze/…`). Limit: ten sam co raport (`RATE_LIMIT_REPORT_PER_MINUTE`).
* **Link:** „Udostępnij” (`components/ShareButton.tsx`) woła `POST /analyze/{id}/links` z `purpose=share` (30 dni, nigdy dłużej niż token użytkownika), buduje `/a/{id}?t=<token>` i kopiuje do schowka; gdy schowek odmówi, link jest w polu do ręcznego skopiowania. Komunikat przypomina, że link daje wgląd w wynik i raport. QR pominięto (wymagałby nowej zależności).
* **Frontend:** `app/a/[id]/page.tsx` (trasa dynamiczna) renderuje `components/AnalysisWorkspace.tsx` (wnętrze dawnej strony głównej, `app/page.tsx` jest teraz cienką otoczką) w trybie zapisanej analizy: `hooks/useSavedAnalysis.ts` czyta token z adresu po zamontowaniu i robi jeden `GET /analyze/{id}`; błędy dają kartę z komunikatem i linkiem „Uruchom nową analizę” (403: „link nieprawidłowy albo wygasł”, 404 `ANALYSIS_EXPIRED`: komunikat o retencji, brak tokenu: „link niepełny”, bez żądania do API). Na tej stronie adres nie jest przepisywany (niesie token). `next.config.ts`: dla `/a/:path*` `Referrer-Policy: no-referrer`, `Cache-Control: private, no-store`, `X-Robots-Tag: noindex`; Caddy (`?Referrer-Policy`) nie nadpisuje wartości aplikacji, a log Caddy maskuje także parametr `t`. Open Graph: tylko ogólny tytuł i opis (layout `app/a/[id]/layout.tsx` i główny), bez parcely, wyniku i tokenu; `robots: noindex`. Trasa `/a/*` trafia przez Caddy do frontendu (listy ścieżek backendu nie zmieniono).
* **Stan w URL:** `lib/urlState.ts` + `hooks/useUrlState.ts`: `/?parcel=…&layer=osm|orto&theme=<tryb POG>&view=lon,lat,z`. `parcel` — identyfikator działki wyniku pojedynczej działki (teren złożony/wielokąt nie ma identyfikatora, który odtworzy wynik — udostępnia się go linkiem `/a/…`); `layer` — podkład mapy; `theme` — tryb tematyczny POG (istnieje); wartości domyślne nie trafiają do adresu. Nowy wynik, zmiana podkładu i motywu dopisują wpis historii (`pushState`), ruch mapy tylko zapisuje `view` (`replaceState`, 500 ms); `popstate` odtwarza stan (brak klucza = wartość domyślna; wynik jest odtwarzany ponowną analizą parcela→cache, nie snapshotem). Otwarcie adresu z `parcel` uruchamia analizę tej działki, a `view` jest nakładany po dopasowaniu kadru do wyniku (`moveend` albo po 2,5 s). Nieprawidłowe wartości są ignorowane.
* **Nie objęto:** przełączniki warstw wyniku i nakładek WMS (`PreviewOverlays`, `useResultMapLayers`) nie są w URL (stan w komponentach/`localStorage`; pliki zajęte przez #335/#391) — `layer` oznacza podkład mapy; `?parcel=` nie przenosi ręcznie wpisanego symbolu strefy ani wyniku analizy innej niż „po identyfikatorze”. Link udostępnienia pozostaje ważny do końca terminu tokenu; unieważnienie przed terminem wymaga rotacji klucza (`kid`).
* **Testy:** backend `tests/test_analysis_permalink.py` (odczyt ze snapshotu, stabilny skrót, ucięcie tokenu, jednolite 403, 404, link share), rozszerzone `test_retention_purge.py` (`GET /analyze/{id}` po purge = `ANALYSIS_EXPIRED`) i `test_production_profile_config.py` (maskowanie `t`); frontend `lib/urlState.test.ts`, `lib/savedAnalysis.test.ts`, `hooks/useUrlState.test.tsx`, `hooks/useSavedAnalysis.test.tsx`, `components/ShareButton.test.tsx`, `app/permalink.test.tsx`; E2E `e2e/permalink.spec.ts` (nawigacja wstecz/dalej, świeży kontekst z tym samym skrótem snapshotu i bez `POST /analyze`, wygasły/błędny/cudzy token, zrzuty `share-desktop`, `share-mobile`). `test/setup.ts` czyści adres po każdym teście. Przycisk „Udostępnij” zmienia układ panelu wyniku — zaktualizowane wzorce zrzutów, w których panel jest widoczny.
* **Bez zmiany kontraktu `AnalyzeResponse`** (`*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian); brak nowej zależności i migracji; ADR nie jest potrzebny (decyzje mieszczą się w ADR-017/019).

## Task 24.14 — linie energetyczne z BDOT10k w wyniku i na mapie (#391, 2026-12-19)

* **Sekcja `power_lines`** w `AnalyzeResponse` (ADR-044): najbliższe linie `OT_SULN_L` w promieniu 200 m od obrysu działki, odległość do osi (EPSG:2180), klasa napięcia (średnie/wysokie/najwyższe/nieustalona), długość w promieniu, pas orientacyjny (±7,5/18/32 m) z zastrzeżeniem „orientacyjne, nie zastępują uzgodnień z operatorem sieci”. Statusy rozłączne; `no_match` nie dowodzi braku linii; brak wydania/klasy to `no_coverage`; `null` ≠ 0 m. Linie nieeksploatowane wyłączone.
* **Warstwy:** `domain/powerlines.py`, `application/powerlines.py` (port + przypadek użycia), adapter w `PostgisBdotIndex`, `analyze_power_lines` w `composition.py`, `services/power_lines.py`, `schemas/power_lines.py`; flaga `POWER_LINES_ENABLED`. Zapis w `optional_contexts` (bez migracji).
* **Kontrakt:** `OPTIONAL_CONTEXTS_SCHEMA_VERSION` 1.3, `POWER_LINES_RESULT_SCHEMA_VERSION` 1.0, `+powerlines-v1.0` w `RESULT_CONTRACT_VERSION`, `AUDIT_EXPORTER_VERSION` 1.9.0 (`layers/power_lines.geojson`), `field-mapping.md` odświeżony, etykiety w `shared/labels.pl.json`.
* **Raport/PDF/mapa/UI:** tabele 7.6–7.7, warstwa na mapie 5, `PowerLinesCard`, przełącznik warstwy (`power_lines`) z jednego źródła stylu; fixtures frontendu z `scripts/export_bdot_fixtures.py`.
* **E2E:** seed Krakowa przełączony na paczkę `source_contracts/bdot10k_base/1261` (607 linii; drogi/budynki bez zmian). Działka E2E leży ponad 1 km od linii (pomiar niezależny), więc rzeczywisty wynik to `no_match`; rendering linii sprawdza jawnie oznaczony przypadek wstrzyknięty.
* **Decyzje właściciela (otwarte):** promień 200 m, szerokości pasów, wyłączenie linii nieeksploatowanych, pozostawienie poza macierzą jakości i kompletnością.

## Task 25.1 — analiza asynchroniczna: zadanie, postęp, anulowanie (#338, 2026-12-20)

* **Kontrakt:** `POST /analyze` zwraca **202** z `job_id`, `access_token`, `status_url`, `events_url` (`Location`, `Retry-After: 1`, `no-store`) albo **200** z gotowym wynikiem przy świeżym trafieniu w cache (bez zadania). `?wait=true` zachowuje odpowiedź synchroniczną (live-smoke, benchmark, korpus referencyjny, testy iniekcji awarii i odtwarzalności używają go; ~13 plików testów backendu przełączono na `?wait=true`). `ANALYSIS_ASYNC_ENABLED=false` przywraca tryb synchroniczny. `QueueFullError` → 503 `QUEUE_FULL` (limit `ANALYSIS_JOB_QUEUE_MAX_DEPTH` = 200). **`AnalyzeResponse` bez zmian** (brak podniesienia `*_SCHEMA_VERSION` i `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian).
* **Zadanie:** `GET /analyze/jobs/{id}` (6 sekcji: `parcel`, `environment`, `local_context`, `mpzp`, `pog`, `finalize`; status per sekcja, wyniki cząstkowe, ETag/304), `DELETE /analyze/jobs/{id}` (anulowanie, idempotentne), `GET /analyze/jobs/{id}/events` (SSE; Caddy: osobna trasa z `flush_interval -1`). Wynik końcowy jest odtwarzany ze zapisanego snapshotu (`build_analyze_response_from_analysis`), geometria wyniku cząstkowego `parcel` to Polygon, końcowa MultiPolygon.
* **Dostęp:** token zadania ma format i klucze tokenu analizy, ale podpis z kontekstem `analysis-job:v1` związanym z UUID zadania; token zadania nie otwiera analiz i odwrotnie; brak/zły token = jednolite 403; `RATE_LIMIT_JOB_POLL_PER_MINUTE` = 240.
* **Kolejka i proces roboczy:** migracja **052** (`analysis_jobs`), pobieranie `FOR UPDATE SKIP LOCKED`, dzierżawa 60 s + fencing (`worker_id`, `attempts`); wygasła dzierżawa wraca do kolejki, po `ANALYSIS_JOB_MAX_ATTEMPTS` = 2 zadanie jest `failed`/`WORKER_LOST`; łagodne zatrzymanie zwalnia zadanie bez zużycia próby; zadanie czekające > 300 s = `failed`/`QUEUE_TIMEOUT`. Usługa compose `worker` (`python -m app.modules.analysis worker`; także w `docker-compose.prod.yml`), własny `/metrics` na porcie 9101. `ANALYSIS_EMBEDDED_WORKER=true` (E2E, dev, testy) uruchamia pętlę w procesie API. Kod: `modules/analysis/{application/jobs.py, infrastructure/job_store.py, worker.py, worker_runtime.py}`, `core/progress.py` (ujście postępu przez `ContextVar`, zasilane z `stage()`), `routers/analyze_jobs.py`, `services/analysis_jobs.py`.
* **Metryki i SLO:** `dzialki_analysis_first_response_seconds{result}` (p95 <= 1 s, alarm `AnalysisFirstResponseSlow` + test promtool), `dzialki_analysis_first_section_seconds` (cel 3 s, bez alarmu), `dzialki_analysis_jobs_total{outcome}`, `dzialki_analysis_job_queue_wait_seconds`; zadanie scrape `dzialki-worker`; `docs/operations/slo.md` zaktualizowany (wcześniej „niemierzalne”). Retencja: kategoria `analysis_jobs` (`RETENTION_ANALYSIS_JOB_HOURS` = 24).
* **Frontend:** `lib/api.ts` (`analyzeParcel` obsługuje 200 i 202; polling z ETag/304, tolerancja błędów przejściowych, `Retry-After` przy 429, `DELETE` po przerwaniu), `hooks/useAnalyzeParcel.ts` (`progress`), `components/AnalysisProgress.tsx` (lista sekcji, identyfikator i powierzchnia działki z wyniku cząstkowego, przycisk „Anuluj”). Polling zamiast SSE, bo `EventSource` nie ustawia nagłówka tokenu, a token nie może trafiać do adresu.
* **Testy:** `tests/test_analysis_jobs_worker.py` (kolejka, dzierżawa, restart w trakcie zadania — wznowienie i `WORKER_LOST`, zwolnienie przy zatrzymaniu, tokeny), `tests/test_analysis_jobs_api.py` (202/200, tokeny, ETag, SSE, anulowanie, wynik identyczny z synchronicznym, p95 pierwszej odpowiedzi), retencja `analysis_jobs`; frontend `lib/analysisJob.test.ts`, `components/AnalysisProgress.test.tsx`, rozszerzony hook; E2E `frontend/e2e/async-progress.spec.ts`.
* **Decyzje właściciela (otwarte):** domyślne włączenie trybu asynchronicznego i los `?wait=true`, TTL tokenu zadania (1 h), retencja zadań (24 h), próg alarmu 1 s i zasadność celu 3 s do pierwszej sekcji, liczba prób (2). ADR-045.
* **Ograniczenia:** anulowanie jest kooperacyjne (trwające żądanie do źródła kończy się własnym limitem); proces roboczy w produkcji bez embedded workera wymaga uruchomionej usługi `worker` (inaczej zadania wygasają jako `QUEUE_TIMEOUT` — wtedy `ANALYSIS_ASYNC_ENABLED=false`); Caddy (trasa SSE) nie był uruchamiany na żywo.
* **Wyniki bramek (2026-12-20):** backend `pytest -m 'not docker_cli' --cov=app` w 4 odcinkach (shardy; łącznie 1649 + 1511 + 2155 + 2317 testów), pokrycie po połączeniu **95%** (próg 80%); po poprawkach testów (rozjazdy po zmianie kontraktu: live-smoke, compose klucza LLM dla `worker`, metryka pierwszej odpowiedzi, odporność testu przejęcia dzierżawy) ponowiono dotknięte pliki: wszystkie zielone; `ruff check` czysto; `check_mypy_baseline.py` bez nowych zgłoszeń (zakres mypy: `follow_imports = "silent"` dla `app.services.*`, `app.routers.*`, `app.core.timing`, bo proces roboczy wciąga je do grafu importów); `promtool test rules` zielony; Caddyfile przechodzi `caddy validate`. Frontend: lint, typecheck, `test:coverage` (110 plików, wszystkie zielone; pokrycie 97,8% instrukcji), `npm run build`. E2E (Playwright, pełny stos): 52 testy, w tym nowy `async-progress.spec.ts`; `errors.spec.ts`, `power-lines.spec.ts` i `result-layers.spec.ts` dostosowano do zadania (błąd analizy w odczycie zadania; wstrzykiwanie odpowiedzi przez `wait=true`); zrzuty wzorcowe bez zmian.
* **Nie zweryfikowano:** restart prawdziwego procesu `worker` (kill -9) na żywym stosie compose — wznowienie i `WORKER_LOST` sprawdzają testy na PostgreSQL (wygasła dzierżawa, fencing, łagodne zwolnienie), nie zabicie kontenera; SSE za działającym Caddy (konfiguracja tylko zwalidowana); `--live` smoke z internetem.

## Task 25.7 — licencje i redystrybucja (#344, AU-407, 2026-12-20)

* **`pymupdf` (AGPL-3.0):** użycia produkcyjne to trzy miejsca rasteryzacji PDF (OCR skanów, wycinek dowodu recenzenta, render strony przed georeferencją); ekstrakcja tekstu/tabel używa `pdfplumber` (MIT). Dostęp zamknięty za adapterem `app/shared/pdf_raster.py`; silnik wybiera `PDF_RENDER_BACKEND=pymupdf` (domyślny) albo `pdfium` (`pypdfium2`, Apache-2.0/BSD-3, już w `requirements.lock` jako zależność `pdfplumber`; nowej zależności nie dodano). `pypdf` i `pdfminer.six` nie rasteryzują, więc nie zastępują tej roli.
* **Pomiar** (`backend/scripts/compare_pdf_backends.py`, 13 syntetycznych skanów z zamrożonych stron korpusu ewaluacyjnego, OCR 300 dpi): odzysk liczb 0,9137 vs 0,9097, podobieństwo słów 0,9196 vs 0,9191, rasteryzacja +17% czasu; przy 200 dpi (bez przeskalowania) teksty identyczne na 13/13; ewaluator parsera na zamrożonym korpusie identyczny (precyzja 1,000, pełność 0,832). Różnica niezerowa, więc **`pymupdf` pozostaje domyślny**; wyniki w `docs/evaluation/results/au-407-pdf-backends*.json`. Pomiar nie obejmuje rzeczywistych skanów (PDF-y nie są w repozytorium).
* **ADR-046** (`decyzja właściciela`, otwarta): opcje A (akceptacja AGPL i otwarcie kodu usługi), B (licencja komercyjna Artifex), C (przełączenie na `pdfium` i usunięcie `pymupdf` z runtime, z krokami), konsekwencje dla wdrożenia publicznego.
* **`THIRD_PARTY_NOTICES.md`** generuje `scripts/generate_third_party_notices.py` (tylko stdlib; licencje Pythona z metadanych obrazu, JS z `package-lock.json`); test `backend/tests/test_third_party_notices.py` sprawdza spójność z blokadami i że AGPL jest omówione w ADR-046.
* **Katalog źródeł:** nowe pola `redistribution_evidence` (adres, data odczytu 2026-12-20, podstawa `official_terms`/`service_metadata`), `redistribution_owner_confirmed` (wszędzie `false` — zapytania nie wysłane), `redistribution_note`; test `tests/test_redistribution_evidence.py`. Zmiany wartości: `gunb_rwdz`, `gios_api`, `gzwp_wfs`, `pig_geoinz_atlas` → `unconfirmed` (brak dowodu); `kimpzp`, `pog_wms`, `kiut_wms`, `orto_wmts` → `derived_only` (Regulamin Geoportalu § 3 + metadane usług). `emuia_uug`, `prg_address_dictionary`, `egib_geometry_warsaw` pozostają `unconfirmed` z uzasadnieniem. Regulamin Rejestru Urbanistycznego i strony PIG-PIB nie dały się odczytać (SPA / ochrona antybotowa, nie obchodzono).
* **Zapytania do właścicieli** (do wysłania przez właściciela, nic nie jest wysyłane automatycznie): `docs/data_sources/redistribution-queries/` (GUGiK, Rejestr Urbanistyczny, GDOŚ/MKiŚ, Wody Polskie, PIG-PIB, Warszawa, GUNB/GIOŚ). Zasady buforowania kafli rządowych WMS/WMTS: `docs/data_sources/wms-tile-caching.md`.
* **Bez zmiany kontraktu API** (`*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian). Pakiet audytowy zmienia zawartość zależnie od wartości `redistribution` (patrz wyżej).
* **Decyzje właściciela 2026-12-20:** zostaje `pymupdf` (ADR-046, opcja A — akceptacja AGPL; przed publicznym wdrożeniem udostępnić kod backendu); `mpzp_ru` i `isok` obniżone z `allowed` do `derived_only`.

## Task 25.6 — własny dostawca kafli podkładowych i polityka OSM (#343, AU-406, 2026-12-20)

* **Stan faktyczny:** w profilu produkcyjnym przeglądarka nie łączy się z `tile.openstreetmap.org`. `docker-compose.prod.yml` buduje frontend z `NEXT_PUBLIC_BASEMAP_MODE=proxy`; kafle podkładu „Mapa” idą z `GET /api/v1/map/tiles/osm/{z}/{x}/{y}.png` (zoom 0–19), a CSP w `deploy/Caddyfile` nie ma już żadnego źródła zewnętrznego (`img-src 'self' data: blob:`, `connect-src 'self'`). Dev i stos E2E działają w trybie `direct` (kafle bezpośrednio z OSM); w dev widać notatkę „Tryb deweloperski…” (`data-testid="basemap-dev-note"`), w E2E notatka jest wyłączona (`NEXT_PUBLIC_BASEMAP_DEV_NOTE=false`), żeby wzorce zrzutów się nie zmieniły. Atrybucja jest zawsze pokazana (własny tekst dostawcy w `NEXT_PUBLIC_BASEMAP_ATTRIBUTION` zastępuje domyślny, pusty go nie wyłącza).
* **Proxy** (`app/services/basemap_tiles.py`, trasa w `routers/map_tiles.py`, zamknięcie klienta w `lifespan`): `User-Agent` `BASEMAP_USER_AGENT/<wersja> (+BASEMAP_CONTACT_URL)` bez danych osobowych; cache na dysku w `MAP_TILE_CACHE_DIR/osm/<skrót dostawcy>/…` (czyszczony przez retencję #342) z ważnością z `Cache-Control: max-age` upstreamu (w przedziale `BASEMAP_CACHE_MIN/MAX_TTL_SECONDS`), odświeżaniem warunkowym `If-None-Match` i podawaniem przeterminowanego kafla przy awarii (`stale-if-error`); brak prefetchu, single-flight na kafel, maks. 2 równoległe pobrania, budżet `BASEMAP_UPSTREAM_MAX_PER_MINUTE` (300), limit klienta jak dla innych kafli. Odpowiedzi nie-obrazowe, 403/429, 5xx i przekierowania nie trafiają do cache; 404 upstreamu = brak kafla; zła konfiguracja = 503 (nie 500). Dostawca komercyjny/własny: `BASEMAP_UPSTREAM_URL_TEMPLATE` (HTTPS, `{z}/{x}/{y}`, `{key}`), klucz z `BASEMAP_UPSTREAM_API_KEY` albo `BASEMAP_UPSTREAM_API_KEY_FILE` — brak kluczy w repozytorium (test), klucz nie trafia do logów (test).
* **Kontrola:** `scripts/check_security_headers.sh` kończy się błędem, gdy CSP zawiera jakikolwiek host zewnętrzny (testowane na lokalnym serwerze z trzema wariantami CSP); testy konfiguracji w `test_production_profile_config.py` (CSP bez hostów, tryb `proxy` w profilu, domyślny `direct` w Dockerfile). Rzeczywisty kafel i nagłówki OSM zamrożone 2026-12-20 w `tests/fixtures/source_contracts/osm_tile_krakow_z14.*` (jedno żądanie z identyfikującym `User-Agent`; `max-age=19792, stale-while-revalidate=604800, stale-if-error=604800`).
* **ADR-047** (zgłoszenie wskazywało ADR-019, ale ten numer jest zajęty; 045 i 046 zajęły #338 i #344): opcje A (proxy do OSM, tylko niski ruch; wdrożone, domyślne), B (płatny dostawca: MapTiler/Stadia/Thunderforest), C (własne kafle OpenMapTiles/Protomaps); rekomendacja A na pilotaż → B przy wzroście ruchu; **wybór docelowy to decyzja właściciela**.
* **Bez zmiany kontraktu `AnalyzeResponse`** (`*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian); brak nowej zależności i migracji.
* **Wyniki bramek (2026-12-20):** backend `pytest -m 'not docker_cli' --cov=app` 7615 passed, 3 skipped (w kontenerze bez `curl`; testy skryptu nagłówków uruchomione osobno na hoście: 28 passed w `test_production_profile_config.py`), pokrycie 95,50% (próg 80%), `basemap_tiles.py` 98%; `ruff check` czysto, baza mypy bez nowych zgłoszeń; frontend lint, `tsc`, `test:coverage` 1089 passed (`lib/basemap.ts` 98,9%, `lib/mapStyle.ts` 100%), `npm run build` OK; E2E 55 passed, żaden wzorzec zrzutu nie zmieniony. Uwaga: zmiana `maxzoom: 19` źródła OSM także w trybie `direct` destabilizowała zrzut `mobile-sheet` (tablet), dlatego limit zoomu jest ustawiany tylko w trybie `proxy`.
* **Nie zweryfikowano:** zadanie CI `production-profile` (budowa stosu produkcyjnego z `tls internal` i wywołanie skryptu na żywym stosie) nie było uruchomione na GitHub Actions ani lokalnie z pełnym stosem produkcyjnym; tryb `proxy` sprawdzono testami jednostkowymi/konfiguracji i backendem z zamrożonym kaflem, nie w przeglądarce na stosie produkcyjnym. Aktualne brzmienie polityki OSM nie było pobierane w tej sesji (ADR wskazuje adres do weryfikacji).
* **Decyzja właściciela 2026-12-20:** start z opcją A (proxy do OSM), docelowo własne kafle wektorowe — #392 na koniec developmentu.

## Task 28.8 — UI kolejki przeglądu wartości MPZP (#377, 2026-12-20)

* **Stan faktyczny:** trasa `/operations/mpzp-review` (link z `/operations`) pozwala recenzentowi przejść pętlę: lista kolejki (akt i strefa, parametr, wartość z jednostką, cytat jako tekst, strona, powody przeglądu, jakość strony, ruch aktu) → szczegół (cytat, miejsce w dokumencie, pewność, obraz dowodu) → decyzja `approve`/`reject`/`correct`/`reopen` z obowiązkowym uzasadnieniem (min. 3 znaki) i, dla `correct`, poprawioną wartością tego samego typu co odczyt oraz jednostką. Po zapisie kolejka jest odświeżana, a komunikat podaje przejście statusu. Wartość ze skanu jest oznaczona jako wymagająca przeglądu niezależnie od pewności.
* **Klucz administracyjny:** wzorzec jak w panelu importów — pole `password` w stanie komponentu, tylko nagłówek `X-Admin-Key`, bez zapisu w przeglądarce, w adresie i w konsoli (test). Obraz dowodu jest pobierany `fetch`-em z nagłówkiem i pokazywany przez adres `blob:` (zwalniany przy zmianie wartości), bo `<img src>` nie wyśle nagłówka, a klucza nie wolno dawać do adresu. Wspólne funkcje `adminFetch`/`assertAdminResponse` w `lib/operations.ts` (żądania mają `cache: "no-store"`).
* **Błędy rozróżnione komunikatem:** pusta kolejka (status), brak sieci, 401/403 (zły klucz albo panel wyłączony), 404 obrazu (wartość nie ze skanu, brak obszaru dowodu), 409 (wersja aktu nieaktywna), 422 (odrzucona treść), 5xx i inne kody — zawsze z kodem i treścią serwera; błąd ładowania nigdy nie jest pokazany jako pusta kolejka.
* **Zmiana kontraktu API (tylko wyświetlanie i sortowanie):** `GET …/queue` przyjmuje `sort` (`default|page_quality|act_traffic`, sortowanie w SQL, więc stronicowanie jest spójne) i zwraca dodatkowo `extraction_method`, `has_evidence`, `page_quality` (`good|weak|unreadable`, tylko dla skanów; z flag `ocr_page_*`) oraz `act_request_count` (suma `request_count` aktu w `mpzp_index_queue` — „ruch” aktu). Pola są dodatkowe; `AnalyzeResponse` bez zmian (`*_SCHEMA_VERSION`, `RESULT_CONTRACT_VERSION`, `field-mapping.md` bez zmian), bez migracji.
* **Testy:** backend `tests/test_mpzp_review_api.py` (sortowanie po jakości strony i ruchu, pola dowodu, 422 dla nieznanego `sort`); frontend `lib/mpzpReview.test.ts`, `app/operations/mpzp-review/page.test.tsx` (atrapa API: lista, filtr TERYT, sortowanie, stronicowanie, pusta kolejka, 401/403/5xx/sieć, obraz dowodu i jego 404, decyzje, korekta, odmowy 409/422/500/403, brak klucza w adresie, magazynach i konsoli); E2E `frontend/e2e/mpzp-review.spec.ts` na zasianej kolejce (`seed_mpzp_review` w `backend/tests/e2e_server.py`, klucz `ADMIN_API_KEYS` tylko w `docker-compose.e2e.yml`): lista → szczegół z prawdziwym wycinkiem PDF → decyzja i wpis w `mpzp_index_review_events`.
* **Nie zweryfikowano:** przegląd ≥ 10 wartości na żywej bazie w przeglądarce (kryterium odbioru zgłoszenia) — wymaga bazy z odczytanymi skanami i kluczem recenzenta; obraz dowodu sprawdzono na PDF-ie tekstowym z zamrożonego zbioru E2E, nie na prawdziwym skanie.
* **Wyniki bramek (2026-12-20):** backend `pytest -m 'not docker_cli' --cov=app` w 4 odcinkach (shardy, osobne bazy; 2029 + 1660 + 2171 + 1835 passed), pokrycie po połączeniu **95%** (próg 80%); jedyna porażka odcinka (`test_cache.py::test_recent_partial_is_short_lived_cache_hit`) wynikała ze stałej `_NOW` z początku długiego przebiegu (22 min > TTL 15 min) — w osobnym uruchomieniu pliku 12 passed; `ruff check` czysto, baza mypy bez nowych zgłoszeń; frontend lint, `tsc`, `test:coverage` 1142 passed w 112 plikach (`lib/mpzpReview.ts` 100%), `npm run build` OK (trasa `/operations/mpzp-review`); E2E pełny stos 59 passed (w tym 2 nowe), żaden wzorzec zrzutu nie zmieniony.

## Task 8.4 — ADR i dokumentacja architektury do pracy (#250, BK-704, 2026-12-20)

* **Zakres:** dokumentacja stanu faktycznego (bez zmian kontraktu API, schematów, migracji i zależności). Nowe ADR-048…056: hierarchia źródeł i fallbacków, kanoniczny CRS, rozłączne statusy wyniku, wydania danych i provenance, POG multi-zone, MPZP wektor + dowód z dokumentu, odtwarzalny PDF, granica fakt/przybliżenie, wyjątki od granic modułów (`app/services`, routery, korzenie kompozycji). Numery 057–059 zostały wolne; 060 należy do #330.
* **Diagramy:** `docs/architecture/` (`README.md` z legendą official/fallback i live/import/snapshot, `c4.md` — kontekst, kontenery, komponenty, `sequences.md` — pełna analiza w ścieżce asynchronicznej, błąd źródła, ręczne wznowienie, zapis i ponowny PDF, pakiet audytowy, import i publikacja wydania), Mermaid jako tekst.
* **Martwe odwołania:** jedyne realne — docstring `backend/app/services/kiut.py` wskazywał nieistniejący `docs/data_sources/kiut_contracts.md` (teraz `catalog.yaml`). Pozostałe nieistniejące ścieżki (`docs/audit/…`, `wnioski-o-dane.md`, `backend/_imp.py`) występują wyłącznie w zdaniach stwierdzających ich brak.
* **Test:** `backend/tests/test_docs_references.py` — numery ADR cytowane w kodzie i dokumentach mają plik, lokalne linki w `docs/adr` i `docs/architecture` działają, ścieżki i `plik::funkcja` w dokumentach architektury oraz ADR-048…056 istnieją, diagramy Mermaid są domknięte i mają znany typ.
* **Wyniki bramek:** `ruff` bez uwag dla zmienionych plików, baseline mypy bez nowych zgłoszeń (17/17), `pytest -m 'not docker_cli' --cov=app` w 4 odcinkach (1707 + 2219 + 1609 + 2166 = 7701 passed, 3 skipped, 4 deselected), pokrycie po połączeniu **95%** (próg 80%).
* **Nie zweryfikowano:** diagramy Mermaid nie były renderowane (tylko ręczna kontrola składni); test odniesień nie sprawdza poprawności treści diagramów.

## Task 24.4 — wyszukiwanie gmina → obręb → numer działki i położenie (#330, AU-304, 2026-12-20)

* **Stan:** zrobione. Lokalny rejestr jednostek PRG (migracja `053_prg_admin_units`: `prg_admin_units`, `prg_admin_unit_imports`, bez geometrii) zasilany importerem `python -m app.modules.location.infrastructure.prg_units sync|status` z oficjalnego PRG WFS (A01/A02/A05/A06, stronicowanie po 1000, podmiana w jednej transakcji — nieudany import zostawia poprzednie dane). Liczności z 2026-12-20: 16 / 380 / 3227 / 54317. Prefiks ULDK to kod A05 (np. `141801_4`), więc A03 nie jest importowane. ADR-060.
* **API** (`/api/v1/search`): `GET /units/status`, `GET /units?q=`, `GET /units/{code}/obreby`, `GET /parcels/by-unit?obreb=&number=` (weryfikacja w ULDK; `available`/`no_match`, awaria ULDK = 503, nigdy `no_match`; przy `no_match` podpowiedzi numerów potwierdzonych w ULDK), `POST /parcels/locate` (współrzędne w treści żądania, nielogowane; poza Polską `no_coverage`).
* **Frontend:** zakładka „Gmina i obręb” (`ParcelByUnitForm.tsx`, obsługa klawiaturą) i przycisk „Znajdź działkę w moim położeniu” w zakładce „Mapa” (`LocateParcelControl.tsx`; zgoda przeglądarki dopiero po kliknięciu, położenie nie jest zapisywane, analiza po potwierdzeniu). Przy dodaniu zakładki naprawiono zasłanianie przycisku „Analizuj działkę” przez panel POG.
* **Testy:** `test_units_search.py` (m.in. 10 działek korpusu referencyjnego i Góra Kalwaria 0701 23/8 na realnych odpowiedziach ULDK, brak współrzędnych w logach), `test_units_directory_db.py`, testy komponentów i `frontend/e2e/unit-search.spec.ts`; zrzuty E2E zaktualizowane po dodaniu piątej zakładki.
* **Nie zweryfikowano:** importu z żywego PRG do bazy (importer uruchamiany na zamrożonych realnych odpowiedziach).
* **Decyzje właściciela (otwarte):** kto i jak często uruchamia import PRG (dziś ręcznie, poza harmonogramem BK-806); próg niskiej dokładności położenia 50 m; nazwa „gmina” vs „jednostka ewidencyjna” w UI (miasto i obszar wiejski to osobne pozycje); wspólny limit z geokodowaniem (60/min).

## Task 27.6 — release candidate i pakiet dowodowy (#357, BK-705/706, 2026-12-21)

* **Stan faktyczny przed zadaniem:** lockfile'e (`backend/requirements.lock` ze skrótami, `frontend/package-lock.json`), obrazy bazowe przypięte `@sha256:`, bramki CI i ADR-001…060 już istniały; brakowało indeksu „wynik → polecenie” i kontroli skrótów wyników (626 plików, ok. 42 MB w `docs/evaluation/results/`). Żaden tag wersji ani wydanie na GitHubie nie zostały utworzone.
* **Dodane:** `docs/evidence/INDEX.md` (wykaz 49 grup wyników z poleceniem i trybem `offline`/`live`/`test`/`ręczny`), `docs/evidence/MANIFEST.sha256` (generowany, format `sha256sum`), `RELEASE_PROCEDURE.md`, `RELEASE_NOTES_DRAFT.md` (szkic do uzupełnienia przez właściciela), `backend/scripts/evidence_pack.py` (`generate`, `verify [--strict]`, `bundle`, `reproduce`; tylko biblioteka standardowa), `scripts/release_candidate.sh` (weryfikacja + raport wydania; drukuje, ale nie wykonuje poleceń tagu i `gh release`), ADR-061, sekcja README „Reprodukcja wyników pracy”.
* **Podział odpowiedzialności (ADR-061):** w gicie tylko to, co zmienia się wraz z wynikami (manifest). Commit, skróty lockfile'i, Dockerfile'i, Compose, workflow i migracji, ID obrazów i skróty logów CI są w raporcie wydania generowanym poza gitem (`bundle`).
* **Test:** `backend/tests/test_evidence_index.py` — każdy plik wyników objęty wierszem indeksu, ścieżki i skrypty z indeksu istnieją, skróty wpisów manifestu zgodne z plikami, obrazy zewnętrzne przypięte skrótem; zachowanie narzędzia na syntetycznym drzewie. Nie zawiera wartości zależnych od commita. Brak wpisu manifestu dla nowego pliku w istniejącej grupie wykrywa `verify --strict` (procedura wydania), nie test w CI; nowa grupa wyników bez wiersza indeksu psuje test.
* **Odtwarzanie (`reproduce`, obraz testowy, 2026-12-20):** metryki korpusu referencyjnego zgodne z zamrożonymi (pomijane czasy i cache; 3 metryki dodane później tylko wykazane), centroid/przecięcie (AU-112) zgodne co do skrótu, **parser MPZP legacy (BK-603) różni się** od zamrożonego (silnik zmieniony po zamrożeniu — m.in. kalibracja pewności). Liczby BK-603 w pracy muszą więc wskazywać commit z `run_manifest.json`; że z tego commita się odtwarzają — nie sprawdzono.
* **Nie zweryfikowano:** czysty klon + `docker compose up --build` + `demo_seed.sh` (wymaga sieci), uruchomienia zadania w GitHub Actions, odtworzenia tabel BK-603 na commicie zamrożenia, kontroli wizualnej zrzutów i PDF z grup `ręczny`. Zgłoszenie wymienia kopię zapasową poza dyskiem lokalnym i test E2E w CI — pozostają poza zakresem. Nie zmieniono CI.
* **Decyzje właściciela (otwarte):** numer i nazwa wersji (zgłoszenie mówi `v1.0-rc`), termin tagu, miejsce kopii zapasowej, czy dodać do CI krok `evidence_pack.py verify --strict`.

## 2026-12-21 — #315 (AU-209) osuwiska i ruchy masowe (SOPO10k)

- **Spike:** SOPO10k PIG-PIB, usługa ArcGIS `geozagrozenia/sopo_obszary` ma kanał wektorowy tylko przez operację `identify` (EPSG:2180, pierścienie ESRI); `query`/`find` odpowiadają HTTP 400, WFS i FeatureServer nie istnieją. Zasięg opracowania daje `geozagrozenia/sopo_stan` (491 gmin, `query` działa). Źródło `sopo_rest` w katalogu: `contract_confirmed`, `redistribution: unconfirmed` (strona zasad PIG-PIB za ochroną antybotową, nie obchodzona). ADR-064.
- **Zweryfikowano:** `141801_4.0701.23/8` — strefy nieaktywne 32,5 i 34,6 m, aktywna okresowo 71,0 m (OnGeo: 33–71 m), niezależny pomiar Shapely; Mogilany 151/6 — przecięcie ze strefą aktywną. Zamrożone odpowiedzi: `backend/tests/fixtures/source_contracts/sopo/` (README, skrypt `backend/scripts/freeze_sopo_fixtures.py`).
- **Zrobione:** sekcja `landslides` w `AnalyzeResponse` (sufiks `+landslides-v1.0`, schemat sekcji 1.0), ustawienia `LANDSLIDES_ENABLED`/`LANDSLIDES_RADIUS_M` (500 m — domyślna wartość projektu, nie wymóg źródła), konteksty opcjonalne (wersja schematu **1.3.1** — odrębny numer, do uzgodnienia z #314), migawka bez migracji, macierz jakości 1.6 (`partial` przy gminie spoza wykazu lub promieniu poza zasięgiem), kompletność 1.4 (`no_coverage` i zapis sprzed sekcji = `out_of_scope`), raport PDF (tabele 5.5–5.6, ustalenie, ograniczenia, wiersz wersji), pakiet audytowy 1.10.0 (plik warstwy pomijany przy `unconfirmed`, fakty pochodne w `analysis.json`), field-mapping, etykiety (słownik 2026-12-21.1), karta `LandslidesCard` i warstwa mapy z legendą. Klasa „Osuwiska” macierzy dodatkowej (`additional-matrix/1.2`) jest teraz odwołaniem do sekcji `landslides`, więc nie może się z nią sprzeczać.
- **Testy:** `test_landslides_contract.py` (11), `test_landslides_integration.py`, zaktualizowane liczniki sekcji (14), `LandslidesCard.test.tsx`, `e2e/landslides.spec.ts`, pozycja legendy w `result-layers.spec.ts`; E2E serwuje zamrożone odpowiedzi SOPO dla Góry Kalwarii 23/8 (`e2e_server.py`), a macierz awarii ma trasę `sopo` ze zdrową odpowiedzią „gmina poza wykazem”.
- **Nie zweryfikowano / luki:** brak komórek macierzy awarii dla źródła `sopo_rest` (awarie pokrywa `test_landslides_contract.py`); brak przebiegu `--live`/smoke na produkcyjnej usłudze po zmianie; budżet stron raportu podniesiony z 18 do 19.
- **Decyzje właściciela (otwarte):** czy zestawienie SOPO10k z danymi EGiB jest dopuszczalne w produkcie (opis usługi uznaje je za niewskazane; ADR-064 pkt 8); licencja redystrybucji geometrii SOPO (`unconfirmed`, wniosek do PIG-PIB); promień 500 m i 7-dniowa reguła świeżości (decyzje projektu).

## Task 26.3 — publiczny weryfikator paczki audytowej (#349, AU-503, 2026-12-21)

* **Stan faktyczny przed zadaniem:** paczkę audytową (`audit-exporter/1.9.0`, manifest `audit-package/1`) sprawdzał wyłącznie skrypt CLI `backend/scripts/verify_audit_package.py`.
* **Dodane:** strona `/verify` (`frontend/app/verify/page.tsx`) i moduł `frontend/lib/verifyAudit.ts` — port logiki CLI. Plik ZIP jest czytany i sprawdzany w całości w przeglądarce (Web Crypto `crypto.subtle.digest('SHA-256')`, własny czytnik centralnego katalogu ZIP, metody stored i deflate przez `DecompressionStream`); żadne żądanie sieciowe nie jest wysyłane (test E2E to sprawdza). Bez nowych zależności.
* **Semantyka jak w CLI:** bezpieczne nazwy wpisów, brak/nadmiar plików względem manifestu, rozmiar, SHA-256, schemat manifestu, opcjonalna suma całej paczki (odpowiednik `--package-sha256`; oczekiwana wartość z nagłówka `X-Audit-Package-SHA256`). Komunikaty niezgodności są identyczne z CLI (w tym `repr` nazw), a niezgodność wskazuje nazwę pliku. Paczka nie niesie podpisu kryptograficznego, więc „podpisana/niepodpisana” oznacza: z podaną sumą całej paczki albo bez niej — bez niej UI zastrzega, że zgodność z manifestem nie dowodzi, że paczka jest oryginałem.
* **Różnice względem CLI (celowe):** zduplikowane wpisy ZIP są zgłaszane jako problem (Python bierze ostatni); uszkodzone wpisy manifestu (`files`) dają komunikat zamiast wyjątku; treść pliku spoza manifestu nie jest rozpakowywana; CRC-32 wpisów nie jest sprawdzane (o zgodności decyduje SHA-256).
* **Limity (zgodne z `AUDIT_EXPORT_MAX_*`):** plik ≤ 64 MiB, ≤ 256 wpisów, plik ≤ 32 MiB po rozpakowaniu, suma ≤ 64 MiB; rozpakowywanie jest przerywane po przekroczeniu zadeklarowanego rozmiaru (bomba ZIP); ZIP64, szyfrowanie i wielodyskowość są odrzucane. Treść paczki nigdy nie jest renderowana jako HTML (nazwy plików trafiają do tekstu React). Web Crypto wymaga bezpiecznego kontekstu (HTTPS lub localhost) — inaczej strona pokazuje komunikat.
* **Testy:** `frontend/test/fixtures/audit-packages/` — 10 paczek wygenerowanych prawdziwym eksporterem (`backend/tests/generate_audit_verifier_fixtures.py`: 3 zgodne, 7 zmienionych: bajt w warstwie/`analysis.json`/`README.md`, brak pliku, plik spoza manifestu, zły schemat, zmieniony rozmiar + niebezpieczna nazwa) wraz z `expected.json` (kod wyjścia i problemy z uruchomienia prawdziwego CLI). `lib/verifyAudit.test.ts` porównuje z nim werdykt logiki przeglądarkowej, `backend/tests/test_audit_verifier_fixtures.py` pilnuje, by `expected.json` zgadzał się z żywym skryptem CLI. E2E `frontend/e2e/verify.spec.ts` (prawdziwa paczka z backendu E2E, potem wariant ze zmienionym bajtem w `README.md`).
* **Nie zweryfikowano:** przeglądarek innych niż Chromium; paczek większych niż kilka MiB (limity sprawdzone testami syntetycznymi); linku z głównej aplikacji do `/verify` (nie dodano — panel wyniku jest poza zakresem zadania).
* **Decyzje właściciela (otwarte):** czy dodać link do `/verify` w panelu pobrań paczki i w nagłówku odpowiedzi/README paczki; adres dokumentacji (dziś ADR-011 w repozytorium GitHub); czy paczka ma w przyszłości dostać prawdziwy podpis (np. Ed25519) — wtedy „podpisana” zyska sens kryptograficzny.

## Task 23.8 — zabytki i ochrona archeologiczna z rejestrów NID (#314, 2026-12-21)

* **Stan faktyczny:** sekcja informacyjna `heritage` w wyniku analizy (jak `power_lines`, ADR-063): Pomniki Historii i Światowe Dziedzictwo UNESCO z oficjalnych usług WFS NID (`usluga.zabytek.gov.pl`, geometria EPSG:2180, przecięcie, udział działki i odległość w promieniu 500 m), a rejestr zabytków nieruchomych i archeologicznych z usług WMS (`GetFeatureInfo` w do 12 punktach działki — usługi nie mają geometrii ani kanału wektorowego). Trafienie jest faktem, brak trafienia to `no_match` z kodem `REGISTER_WMS_POINT_PROBE_ONLY`; awaria rejestru to `unavailable`, nigdy „brak zabytków”; `null ≠ 0` (obiekt z WMS ma odległość `null`). Sekcja jest poza macierzą jakości i kompletnością (jak linie energetyczne).
* **Spike SW1:** potwierdzono kontrakt realnymi zapytaniami (fixtures `backend/tests/fixtures/source_contracts/nid_heritage/`, skrypt `backend/scripts/capture_nid_heritage_fixtures.py`): filtr BBOX WFS jest ignorowany (BBOX z URN daje wyjątek w odpowiedzi HTTP 200), więc warstwa jest pobierana w całości (pamięć procesu, TTL `HERITAGE_LAYER_CACHE_TTL_SECONDS`, błędy nie są zapamiętywane); kolejność osi to (northing, easting); geometria mieszana, w tym pierścień i łuk. Licencja i podstawy redystrybucji: wpisy `nid_heritage_wfs`/`nid_heritage_wms` w `docs/data_sources/catalog.yaml` i zapytanie `redistribution-queries/08-nid-zabytki.md` (dla warstw WFS brak oświadczenia o licencji — `derived_only`).
* **Kontrakty:** `AnalyzeResponse.heritage` (`HERITAGE_RESULT_SCHEMA_VERSION` 1.0), `RESULT_CONTRACT_VERSION` z przyrostkiem `+heritage-v1.0`, `OPTIONAL_CONTEXTS_SCHEMA_VERSION` 1.4 (zapis w pakiecie `optional_contexts`, bez migracji), `audit-exporter/1.10.0` (warstwa `layers/heritage.geojson`), `docs/report/field-mapping.md` odświeżony, ustawienia `HERITAGE_*` w `.env.example` i `docker-compose.yml`.
* **Raport PDF:** podsekcja „Zabytki i ochrona archeologiczna” w sekcji 7 (tabele 7.8–7.10, uwaga interpretacyjna, zastrzeżenie o punktowym sprawdzaniu WMS, źródła) oraz zastrzeżenia w sekcji 10; mapa 5 z warstwą zabytków. Dla zapisu sprzed sekcji (`unknown`) raport nie dodaje wiersza, bo budżet 18 stron (`test_report_v3`) jest wyczerpany — informacja „brak informacji” jest w API, UI i pakiecie audytowym.
* **Frontend:** `HeritageCard`, warstwa mapy „Zabytki” z legendą (`#827717`, wypełnienie 10%), `lib/heritage.ts`; etykiety w `shared/labels.pl.json` (wersja 2026-12-21.1). E2E `frontend/e2e/heritage.spec.ts` na zamrożonych odpowiedziach NID (`backend/tests/e2e_heritage.py`, trasa `nid` w API awarii) oraz zaktualizowane wzorce `share-desktop.png`, `share-mobile.png`, `result-p2-permits-desktop.png` (przesunięcie zawartości panelu wyniku) i nowy `heritage-desktop.png`.
* **Testy:** `test_heritage_context.py` (parsery na realnych odpowiedziach, wartości działek korpusu policzone niezależnie, macierz awarii: timeout, HTTP 5xx, wyjątek usługi, pusta/uszkodzona odpowiedź, zmiana schematu, awaria częściowa, cache), `test_heritage_integration.py` (API → PostGIS → odczyt → PDF → ZIP, awaria NID).
* **Nie zweryfikowano:** żywego przebiegu na usługach NID po zakończeniu pracy (kontrakt potwierdzono w spike, potem testy na zamrożonych bajtach); działek spoza czterech działek korpusu na odpowiedziach WMS (E2E: okno spoza zbioru daje HTTP 503, czyli „niedostępne”); odwrócenia kolejności osi przez usługę wykrywalnego tylko poza obwiednią Polski.
* **Decyzje właściciela (otwarte):** promień 500 m; czy zabytki mają wejść do macierzy jakości i kompletności (dziś sekcja informacyjna); redystrybucja warstwy `heritage.geojson` w pakiecie audytowym; kanał geometryczny dla rejestru nieruchomych i archeologicznego (wymaga NID); wspólna wersja `OPTIONAL_CONTEXTS_SCHEMA_VERSION` i `RESULT_CONTRACT_VERSION` z równoległymi zadaniami; Gminna Ewidencja Zabytków i strefy konserwatorskie z MPZP poza zakresem.

## Task 26.4 — porównanie dwóch działek (#350, AU-504, 2026-12-21)

* **Stan faktyczny przed zadaniem:** wybór między działkami wymagał ręcznego zestawiania dwóch osobnych wyników; istniały zapisane analizy czytane z linku udostępnienia (`/a/{id}?t=…`, #332) i token dostępu AU-005.
* **Dodane (tylko frontend, bez zmiany kontraktu API, schematu wyniku, migracji i raportu PDF):** strona `/compare` (`frontend/app/compare/page.tsx`), moduł `frontend/lib/compare.ts` (model porównania) i `frontend/components/CompareView.tsx` (tabele obok siebie). Użytkownik wkleja 2 (opcjonalnie 3) linki udostępnienia; każda analiza jest czytana własnym tokenem przez istniejące `GET /analyze/{id}` (nagłówek `X-Analysis-Token`), bez ponownej analizy i bez wydawania linków. Link bez tokenu jest odrzucany przed żądaniem; odmowa dostępu do jednej analizy (jednolite 403) daje komunikat przy jej polu i brak porównania. Tokeny nie trafiają do adresu strony; strona ma `noindex` i `referrer: no-referrer`.
* **Zakres wierszy:** działka (powierzchnia, obwód, wymiary obrysu, kompletność), MPZP (ustalenie, strefa dominująca, liczba i udział stref, parametry strefy dominującej), POG, ryzyka (powódź i przyroda: tekst, udział przecięcia, odległość; osuwiska), teren (różnica wysokości, min/max, nachylenie), droga (odległość, nazwa), otoczenie (linie energetyczne, zabytki: liczba i najbliższy obiekt). Wiersze tekstowe używają tej samej logiki statusów co karta podsumowania (`buildResultSummary`, AU-301), więc status nagłówkowy kompletności ma pierwszeństwo.
* **Semantyka (bez oceny punktowej, bez rankingu):** komórka ma stan `value`/`partial`/`none`/`missing`. `unknown`/`unavailable`/`no_coverage`/brak sekcji w zapisie/sekcja uznana za brakującą to „brak danych” z powodem (nigdy „brak ograniczeń”); `null` nie jest zerem; różnica między wartością a brakiem danych (albo wynikiem „nie znaleziono”) jest pokazana jako „brak danych”, a różnica liczbowa („względem pierwszej: +X”) powstaje wyłącznie między dwiema wartościami ze źródeł. Przy kilku strefach MPZP bez ustalonych udziałów strefa dominująca nie jest zgadywana. Licznik „wierszy z różnicami lub brakiem danych” jest pomocą w nawigacji; filtr „Pokaż tylko różnice”.
* **PDF:** zamiast nowego endpointu backendu (zgłoszenie wymieniało `routers/compare.py` i `templates/compare.html`) widok ma arkusz `@media print` i przycisk „Drukuj / zapisz jako PDF” (drukowanie przeglądarki). Nie jest to raport z podpisem, sumą ani pakietem audytowym.
* **Testy:** `lib/compare.test.ts` (14: różnice liczbowe, zero ze źródła, wartość kontra brak, oba brak, niedostępne ryzyko, parametry MPZP z `null`, strefa dominująca bez udziałów, sekcje BDOT/NID, droga, trzy działki, parser linku), `components/CompareView.test.tsx`, `app/compare/page.test.tsx`; E2E `frontend/e2e/compare.spec.ts` (dwie prawdziwe analizy z linków, awaria ISOK = „brak danych” dla powodzi, brak POST-ów, sfałszowany token) i zrzut `compare-desktop.png`. Moduły dopisane do `coverage.include`.
* **Nie zweryfikowano:** porównania na działkach spoza korpusu E2E i korpusu referencyjnego; drukowania do PDF w przeglądarce (testowane wywołanie `window.print`, nie wynik); układu mobilnego; weryfikacji, że wynik porównania jest zgodny z `--live` na produkcyjnych źródłach.
* **Decyzje właściciela (otwarte):** czy dodać link do `/compare` w nagłówku aplikacji i w panelu „Udostępnij” (nie dodano, by nie zmieniać zrzutów głównego ekranu); czy potrzebny jest PDF generowany po stronie serwera (z sumą i wersją), a nie wydruk przeglądarki; czy dopuszczać porównanie analiz z różnych wersji schematu wyniku (dziś brakujące pola to „brak danych”); wymagane zależności zadań 24.1 (AU-301, karta podsumowania — wykorzystana) i 23.11 (teren wielodziałkowy — porównanie traktuje wynik wielodziałkowy jak jedną działkę, bez rozbicia na składowe).

## Task 26.2 — publiczne API i analiza wsadowa (#348, AU-502, 2026-12-21)

* **Stan faktyczny:** `/api/v1/analyses`, `/api/v1/batches` (JSON i CSV) i `/api/v1/usage` dla klientów z kluczem API (`Authorization: Bearer dzk_…` albo `X-API-Key`); klucze wydaje i odwołuje operator przez `/api/v1/admin/api-keys` (`X-Admin-Key`). Dokumentacja z przykładami `curl`: `docs/api.md`; decyzje: ADR-066. Kontrakt `AnalyzeResponse`/`AnalysisJobStatus` bez zmian (brak bumpu `*_SCHEMA_VERSION`/`RESULT_CONTRACT_VERSION`).
* **Klucze:** format `dzk_<key_id>_<sekret>`, w bazie wyłącznie SHA-256 (`api_keys`), pełny klucz tylko w odpowiedzi na wydanie; zakresy `analyses|batches:read|write`, termin ważności, odwołanie natychmiastowe. Klucz w adresie URL jest odrzucany (400); wartość klucza nie trafia do logów ani błędów (logowany jest `key_id`). Jeden komunikat 401 dla braku/błędnego/wygasłego/odwołanego klucza.
* **Limity per klucz** (kolumny `api_keys`, zmienne w locie): żądania/min (ten sam limiter co reszta — licznik PostgreSQL, polityka `api_key`; przed kluczem działa limit per IP z zaufanym proxy), dobowy budżet analiz (okno 24 h), aktywne zadania, rozmiar partii (z sufitem `API_BATCH_MAX_ITEMS`). Sprawdzenie i wstawienie to jedna transakcja z blokadą wiersza klucza — test 8 równoległych zleceń przy budżecie 3 daje 3 przyjęte.
* **Partia:** element = wiersz `api_jobs`; dyspozytor w pętli workera wstawia elementy do `analysis_jobs` z `priority = 1` w granicach limitu aktywnych zadań klucza i głębokości kolejki (odbiór `ORDER BY priority, created_at`, więc partia nie wypycha analiz interaktywnych; nadmiar czeka jako `pending`, nie wygasa jako `QUEUE_TIMEOUT`). Statusy elementów rozłączne (`pending|queued|running|succeeded|failed|cancelled|rejected|expired`), zły element nie psuje partii, błąd analizy to `failed` z kodem jak w odpowiedzi synchronicznej — nigdy „brak ograniczeń”. Idempotencja: `Idempotency-Key` + skrót treści (powtórzenie = ta sama partia/zlecenie bez zużycia budżetu, inna treść = 409), duplikat w partii odrzucany. Wynik: `summary.csv` (odporny na wstrzyknięcie formuły) i `results.zip` (`manifest.json` z SHA-256, `analysis.json` bez tokenu, `report.pdf`).
* **Migracja `057_public_api`:** `api_keys`, `api_batches`, `api_jobs`, `analysis_jobs.priority` (down_revision to `053_prg_admin_units`, bo w tym drzewie nie ma jeszcze `054`–`056` — przy scaleniu z równoległymi migracjami trzeba ustawić `down_revision` na ich wspólny head). Retencja: kategoria `api_jobs` (`RETENTION_API_JOB_DAYS`, 30 dni), klucze nie są usuwane.
* **Ustawienia (`.env.example`, `docker-compose.yml`):** `RATE_LIMIT_API_V1_PER_MINUTE`, `API_KEY_DEFAULT_{RATE_LIMIT_PER_MINUTE,DAILY_QUOTA,MAX_ACTIVE_JOBS,MAX_BATCH_ITEMS}`, `API_BATCH_{MAX_ITEMS,CSV_MAX_BYTES,DISPATCH_INTERVAL_SECONDS,ZIP_MAX_ITEMS_WITH_REPORTS}`, `RETENTION_API_JOB_DAYS`.
* **Testy:** `test_public_api_unit.py` (klucze, CSV, walidacja, statusy) i `test_public_api.py` na PostgreSQL (wydanie/odwołanie, zakresy, limity per klucz, budżet, współbieżność, idempotencja także równoległa, priorytet w kolejce, dyspozytor, anulowanie, retencja, partia 30 działek przez prawdziwą pętlę workera z atrapą analizy, przepływ z prawdziwym workerem na zamrożonych ULDK/KIMPZP/NMT: element udany, nieistniejący i odrzucony, raport PDF w ZIP, OpenAPI).
* **Nie zweryfikowano:** partii 30 **rzeczywistych** działek korpusu na żywych źródłach (kryterium „partia 30 działek korpusu” sprawdzono przepływem na atrapie analizy i na jednej działce z zamrożonych odpowiedzi; brak przebiegu `live_smoke_corpus.py` z kluczem API); zachowania pod wieloma workerami równocześnie (dyspozytor używa `SKIP LOCKED`, ale nie było testu z dwoma procesami); wydajności ZIP z 50 raportami PDF (generowanie synchroniczne w żądaniu, ograniczone `API_BATCH_ZIP_MAX_ITEMS_WITH_REPORTS`).
* **Decyzje właściciela (otwarte):** domyślne limity nowych kluczy (60/min, 500/dobę, 4 aktywne, partia 50, sufit 100 — propozycje), proces wydawania/odwoływania kluczy i odpowiedzialność, cennik i rozliczanie ponad budżet, limity per organizacja zamiast per klucz, priorytet partii względem analiz interaktywnych dla płatnych klientów, czas przechowywania wyników (zadania 24 h, partie 30 dni), warunki dalszej redystrybucji danych źródłowych w raportach przekazywanych klientom.

## 2026-12-21 — trzy decyzje właściciela: SOPO10k bez precyzji EGiB, redystrybucja SOPO/NID, brak podpisu paczki (#315, #314, #349)

* **Decyzja 1 — nie łączymy SOPO10k z precyzją EGiB (ADR-064 pkt 8, rozstrzygnięty).** Obrys działki (ULDK/EGiB, cm–dm) nie jest zestawiany z mapą 1:10 000 (ok. 10 m w terenie). Kontrakt sekcji `landslides` 1.0 → **1.1** (`+landslides-v1.1`): usunięte `intersection_area_sqm`, `intersection_pct`, `summary.intersecting_count`; `relation` ∈ `within_or_near` (strefa obejmuje działkę albo leży do 10 m od obrysu — „w zasięgu lub w pasie niepewności mapy ±10 m”) i `outside`; `distance_m` tylko dla `outside`, zaokrąglona do 10 m, nigdy 0, `null` w pasie; `summary.within_or_near_count`; `nearest_*_distance_m` = `null`, gdy brak stref grupy albo jej najbliższa jest w pasie. Stała `POSITIONAL_TOLERANCE_M = 10` w `analysis/domain/landslides.py` (uzasadnienie w ADR-064). Statusy i pokrycie bez zmian. Zastrzeżenie skali podaje powód (inna dokładność SOPO10k niż obrysu z EGiB, opis usługi) na karcie, w raporcie 5.5–5.6 (bez kolumny przecięcia), w ograniczeniach i w opisie pola API. Etykiety `landslide_relation` zmienione (słownik `2026-12-21.3`), `docs/report/field-mapping.md` odświeżony (1650 ścieżek). Zapis w kontrakcie 1.0 nadal się wczytuje (migracja przy odczycie: odrzucone pole/udział, relacja i odległość przeliczone, zestawienie przeliczone z listy, ostrzeżenie o migracji; test regresyjny). Zamrożone fixtures: Góra Kalwaria 23/8 — 32,5 m → 30 m, aktywna 71,05 m → 70 m; Mogilany 151/6 — `within_or_near`, bez pola i udziału.
* **Decyzja 2 — redystrybucja SOPO (PIG-PIB) i NID dopuszczona w pracy niekomercyjnej.** `sopo_rest`, `nid_heritage_wfs`, `nid_heritage_wms`: `redistribution: allowed` (NID było `derived_only`, SOPO `unconfirmed`). `redistribution_owner_confirmed` zostaje `false` — pisemnej odpowiedzi właścicieli danych nie ma. Nowe, jawne pole katalogu `redistribution_decision` (`project_owner_decision`, `non_commercial`, atrybucja obowiązkowa, 2026-12-21; walidator: wymaga `allowed`/`derived_only` i notatki o użyciu niekomercyjnym) obok dotychczasowych dowodów oficjalnych (dane.gov.pl, CC BY 4.0, metadane usług); `redistribution_note` mówi wprost, że to decyzja właściciela projektu, a nie potwierdzenie właściciela danych, i że użycie komercyjne wymaga ponownego sprawdzenia (wskaźnik do `redistribution-queries/`, README i pisma 05/08 zaktualizowane). Skutek: `layers/landslides.geojson` trafia do pakietu audytowego (obok `layers/heritage.geojson`); README pakietu ma sekcję „Atrybucja źródeł” (z katalogu; przy decyzji — jej zakres), `sources.json` niesie `catalog.redistribution_decision`.
* **Decyzja 3 — brak podpisu kryptograficznego pakietu audytowego.** ADR-011 (nowa sekcja): wystarczą SHA-256; zgodność dowodzi integralności względem przypadkowego uszkodzenia, nie autentyczności względem celowego fałszerstwa. Tekst w README paczki, w manifeście (`integrity_note`) i na stronie `/verify` (`verify-integrity-note`).
* **Wersje:** `AUDIT_EXPORTER_VERSION` 1.11.0 → **1.11.1** (nie 1.12.0 — ten numer zajmuje równoległe zadanie geologii/wód podziemnych), `LANDSLIDES_RESULT_SCHEMA_VERSION` 1.1, etykiety `2026-12-21.3`.
* **Nie zweryfikowano:** żywego zapytania do usługi SOPO po zmianie (kontrakt sprawdzony na zamrożonych odpowiedziach); migracji prawdziwych zapisów 1.0 z bazy deweloperskiej (test na zapisie zsyntetyzowanym z pól kontraktu 1.0); wpływu komercyjnego użycia (celowo poza zakresem).
* **Decyzje właściciela (otwarte):** pisma do PIG-PIB i NID (wysyłka wymagana przed użyciem komercyjnym); czy dla `/verify` i paczki wprowadzić kiedyś podpis lub zewnętrzny znacznik czasu przy użyciu dowodowym wobec osób trzecich.

## Task 23.14 — geologia i wody podziemne z PIG-PIB (#320, AU-214, 2026-12-21)

* **Stan faktyczny:** sekcja `geology` w wyniku analizy (ADR-067), zapisywana w snapshocie `optional_contexts` (wersja schematu **1.5**, sufiks `+geology-v1.0`, jakość 1.7, kompletność 1.5, eksporter `audit-exporter/1.12.0`). Dwie części: warunki budowlane pod działką z Przeglądowej mapy geologiczno-inżynierskiej Polski 1:300 000 (opis ze źródła, pole i udział przecięcia, arkusz/rok) oraz obiekty hydrogeologiczne CBDH i otwory CBDG w promieniu 200 m (odległość od obrysu w EPSG:2180, głębokość obiektu, przeznaczenie, stratygrafia, likwidacja). Statusy rozłączne; brak poligonu mapy to `no_coverage`, nie „dobre warunki”.
* **Spike SW1:** publiczne usługi ArcGIS `cbdgmapa.pgi.gov.pl` (`geoinz/pmgip300k`/4, `hydrogeologia/cbdh_otwory`/0, `cbdg_otwory`/0) obsługują `query` z obwiednią w EPSG:2180; zamrożone odpowiedzi 3 działek (Góra Kalwaria 23/8, Mogilany 151/6, Łódź 38/25) w `backend/tests/fixtures/source_contracts/pig_geology/` (skrypt `backend/scripts/freeze_geology_fixtures.py`, manifest z SHA-256). Źródło `pig_geology_rest`: `contract_confirmed`, `redistribution: allowed` — decyzja właściciela projektu 2026-12-21 (praca niekomercyjna, atrybucja PIG-PIB; brak pisemnego potwierdzenia PIG-PIB, strona zasad za ochroną antybotową, nie obchodzona; dane.gov.pl nr 460 i 677: CC BY 4.0, ale bez wskazania usług).
* **AC 23/8:** OnGeo podaje warunki „dostateczne lub złe” i wodę 5–10 m p.p.t.; publiczne źródło 1:300 000 daje „Warunki budowlane dobre; pogarszają się w miarę wzrostu zawodnienia” (seria 18, arkusz Radom, 1955) i jeden obiekt CBDH w 200 m (głębokość 92 m — głębokość obiektu, nie zwierciadła). **Rozbieżność jest opisana, nie zatuszowana** (test `test_issue_values_for_23_8_are_documented_discrepancy_not_reproduced`): wartości OnGeo pochodzą z opracowań większej skali bez publicznego kanału wektorowego (MgiP50k: 4 arkusze; SMGIP50k: brak wydzieleń; MWP: brak wartości).
* **Poza zakresem sekcji (jawnie, pole `not_covered`):** Szczegółowa Mapa Geologiczna Polski, głębokość zwierciadła wody, profil litologiczny, mapy dużej skali. GZWP zostaje w klasie `hydrogeology` macierzy dodatkowej, atlasy miast w klasie `geology`.
* **Migracja `058_contract_version_512`** (jedyna): `RESULT_CONTRACT_VERSION` ma teraz 228 znaków, a testy migracji wymagają zapasu 32 znaków przy kolumnie `String(256)`; kolumnę poszerzono do 512 (bez przepisywania tabeli, rollback przycina do 256). Łańcuch: `053_prg_admin_units` → `058_contract_version_512` (numery 054–057 zarezerwowane dla równoległych zadań; przy scalaniu z gałęzią, która doda migrację po 053, trzeba ustawić `down_revision` na jej głowę).
* **Backend:** `analysis/{domain,application,infrastructure}/geology.py`, `schemas/geology.py`, `services/geology.py`, `services/report_sections/geology.py`, sekcja `geology` w macierzy jakości i kompletności, warstwy `layers/geology_conditions.geojson` i `layers/geology_objects.geojson` w paczce audytowej (dołączane: `redistribution: allowed`), punkty na mapie 5 raportu, tabele 5.7–5.9, mapowanie pól (`docs/report/field-mapping.md` odświeżone), ustawienia `GEOLOGY_ENABLED`/`GEOLOGY_RADIUS_M`.
* **Frontend:** `GeologyCard`, `lib/geology.ts`, warstwa mapy „Obiekty hydrogeologiczne CBDH i otwory CBDG” (punkty, legenda), etykiety w `shared/labels.pl.json` (wersja 2026-12-21.3).
* **Testy:** `test_geology_contract.py` (22: zamrożone odpowiedzi, niezależny pomiar Shapely, awarie: timeout, HTTP, zmiana schematu, obcięcie, pusta odpowiedź), `test_geology_integration.py`, `GeologyCard.test.tsx`, `e2e/geology.spec.ts`; E2E serwuje zamrożone odpowiedzi dla Góry Kalwarii 23/8 (trasa `pig_geology`).
* **Decyzje właściciela (otwarte):** dane dużej skali (SMGP 1:50 000, głębokość zwierciadła) od PIG-PIB — bez nich AC 23/8 nie jest odtwarzalne; licencja redystrybucji; promień 200 m; reguła świeżości 7 dni; czy sekcja wchodzi do wniosków raportu (ADR-067 pkt 8).

## Task 26.1 — obserwowanie działek (#347, AU-501, 2026-12-22)

* **Stan faktyczny:** użytkownik może obserwować działkę z zapisanej analizy (przycisk „Obserwuj działkę”, strona `/watch`). Worker okresowo, po zmianie wydania danych (POG/MPZP/ISOK… dla powiatu działki) i na żądanie zleca ponowną analizę (`force_refresh`, priorytet 2), porównuje ją sekcja po sekcji z zapisanym stanem odniesienia i zapisuje dziennik zmian z polskim opisem (ADR-068). Powiadomienia to wyłącznie lista w aplikacji; poczty i webhooków **nie ma** (świadomie).
* **Zasady diffu:** brak odpowiedzi źródła (`unavailable|unknown|error`) to „niesprawdzone”, nie zmiana; `null` ≠ `0`; tolerancja liczb; kolejność list bez znaczenia; sekcja nowo rozstrzygalna to „ustalona”, nie zmiana. Kontrakt `AnalyzeResponse` bez zmian (bez bumpu wersji).
* **Backend:** moduł `app/modules/watch/{domain,application,infrastructure,composition}`, `routers/watches.py`, `schemas/watch.py`, migracja `059_watch_parcels` (`watches`, `analysis_diffs`), pętla obserwacji w `housekeeping` workera, kategoria retencji `watches`, ustawienia `WATCH_*`/`RETENTION_WATCH_DIFF_DAYS`, `docs/api.md` (sekcja `/watches`), ADR-068.
* **Frontend:** `lib/watch.ts` (klient, lista lokalna w `localStorage`), `WatchButton`, strona `/watch` (stan, niesprawdzone sekcje osobno od zmian, dziennik, „Sprawdź teraz”, wstrzymanie, oznaczanie jako przeczytane, usunięcie).
* **Testy:** `test_watch_diff.py` (25, w tym zamrożona prawdziwa analiza Warszawa 146510_8.0502.1/3 i zmiana parametru strefy), `test_watch_service.py` (19, prawdziwy PostgreSQL; zmiana wydania POG przez prawdziwy import → sprawdzenie → diff z opisem), `test_watch_api.py` (7, prawdziwy worker i dwie prawdziwe analizy, awaria źródła ≠ zmiana), testy frontendu (`watch.test.ts`, `WatchButton.test.tsx`, `app/watch/page.test.tsx`).
* **Nie zweryfikowano / ograniczenia:** zachowania na żywych źródłach przez wiele dni (testy na zamrożonych odpowiedziach i prawdziwej bazie); pętla obserwacji działa w procesie workera (bez workera obserwacje czekają); tereny złożone nie są obserwowalne; dziennik nie trafia do paczki audytowej.
* **Decyzje właściciela (otwarte):** interwały, dobowy budżet i limity (obciążenie źródeł), zestaw sekcji, ważność i retencja, webhook/e-mail (podstawa przetwarzania danych kontaktowych), dziennik w paczce audytowej, obserwowanie terenów złożonych, przechowywanie tokenu w `localStorage` (szczegóły: ADR-068 pkt 11).

## Task 23.16 — strefy ochronne i ograniczenia specjalne (#322, AU-216, 2026-12-22)

* **Stan faktyczny:** sekcja `special_zones` w wyniku analizy (ADR-069) z podwarstwami `cpk` (obszary Portu Polska: prawo pierwokupu, zakazy inwestycyjne, prawo wykonywania badań, plany rezerwacji terenu — WFS GUGiK), `cemeteries` (cmentarze dla ludzi z BDOT10k `OT_KUSC_A`, progi 50 m i 300 m), `spa` (gmina w rejestrze uzdrowisk Ministra Zdrowia) i `closed_areas` (stałe `no_coverage`: brak publicznego źródła). Zapis w snapshocie `optional_contexts` (schemat **1.6**, sufiks `+zones-v1.0`, jakość 1.8, kompletność 1.6, `audit-exporter/1.13.0`, etykiety `2026-12-22.2`).
* **Spike SW1 (2026-12-22, tylko oficjalne usługi publiczne):** CPK ma publiczny WFS 2.0.0 (`Fees/AccessConstraints = NONE`) → `cpk_wfs` `contract_confirmed`, zamrożone odpowiedzi 7 działek (w obszarze, na krawędzi, 7 m, 34 m, 114 m, bez obszaru, zakaz inwestycyjny, plan rezerwacji) w `backend/tests/fixtures/source_contracts/cpk_wfs/` (`backend/scripts/freeze_cpk_fixtures.py`); adapter przetestowany także na żywej usłudze podczas zamrażania. **Tereny zamknięte** — warstwa wycofana z Geoportalu w 2022 r., brak publicznej usługi → `closed_areas_geoportal` `contract_required`, podwarstwa `no_coverage` z komunikatem „nie sprawdzono”. **Uzdrowiska** — rejestr MZ (wersja 17.0 z 2026-12-17) jest niespacjalny, więc wynik dotyczy gminy, a strefy A/B/C pozostają nieustalone. **Strefy lotniskowe** — brak publicznej usługi, wymienione w `not_covered`.
* **Cmentarze:** import `OT_KUSC_A` do `bdot_network_features` (migracja `060_bdot_cemeteries`, jedyna), tylko cmentarz komunalny/wojenny/wyznaniowy, bez nazwy; kompletność klasy w `class_stats.cemeteries`; wydanie sprzed zmiany to `no_coverage` (`SPECIAL_ZONES_CEMETERIES_CLASS_NOT_IMPORTED`) do uzupełnienia ponownym importem. Zamrożone paczki 0262 (Legnica) i 1261 (Kraków) z pełną klasą w `bdot10k_cemeteries/`.
* **Reguła skali (ADR-064) obowiązuje także tu:** `within_or_near`/`outside`, odległość zaokrąglona do 10 m, nigdy 0, `null` w pasie ±10 m, brak pola i udziału przecięcia; stan progu uwzględnia pas tolerancji po obu stronach progu.
* **Awarie nigdy nie są „brakiem ograniczenia”:** timeout, HTTP 5xx, `ExceptionReport`, zmiana schematu, ucięty XML i obcięcie limitem bajtów dają `unavailable` z osobnym kodem; awaria części warstw CPK przy znalezionych obiektach to `available` z `SPECIAL_ZONES_CPK_PARTIAL`; brak trafień przy nieudanej warstwie to `unavailable`.
* **Backend:** `analysis/{domain,application,infrastructure}/special_zones.py`, `infrastructure/cpk_wfs.py`, `infrastructure/spa_register.py`, `schemas/special_zones.py`, `services/special_zones.py`, `services/report_sections/special_zones.py`, `app/data/spa_register.json` + `scripts/build_spa_register.py`, sekcje w macierzy jakości (`special_zones_cpk/cemeteries/spa`) i kompletności (`checked`/`out_of_scope`), warstwy `layers/special_zones_cpk.geojson` i `layers/special_zones_cemeteries.geojson` w paczce audytowej, tabele 5.10–5.13 i punkty na mapie raportu, ustawienia `SPECIAL_ZONES_*`.
* **Frontend:** `SpecialZonesCard`, `lib/specialZones.ts`, dwie warstwy mapy (obszary CPK, cmentarze) z legendą, etykiety w `shared/labels.pl.json`.
* **Redystrybucja:** `cpk_wfs` `derived_only` (dowód: metadane usługi; poza decyzją właściciela z 2026-12-21), `mz_spa_register` `unconfirmed`; pismo do GUGiK `redistribution-queries/01-gugik.md` pkt 6.
* **Decyzje właściciela (otwarte):** ADR-069 pkt 9 — potwierdzenia GUGiK/MZ, granice stref uzdrowisk, źródło terenów zamkniętych i stref lotniskowych, promienie i progi, cmentarze zwierząt, agregat statusu sekcji, uzdrowiska dla terenu złożonego.

## Task 28.10 — szukanie uchwały po numerze w RU i dzienniku urzędowym (#379, 2026-12-22)

* **Stan faktyczny:** gdy KIMPZP daje numer uchwały bez linku, analiza szuka dokumentu w RU (`ru_by_number`, ADR-070). RU nie ma wyszukiwania po numerze (zmierzone: wykaz
  bez numerów, `query` po nazwie gminy), więc to skan dokumentów (GML) aktów gminy z limitem 12 pobrań i 45 s, rankingiem po podpowiedzi `parcelIdentifier`, tytule i dacie
  oraz pamięcią podręczną w procesie. Wynik w `document_selection.document_lookup` (kanał, `publishedActId`, dokument, rola, SHA-256 GML, liczniki, pewność, kody);
  znaleziony adres przechodzi te same bramki co adres z KIMPZP. Kanał `gazette_by_number` zarejestrowany jako `unavailable` (`MPZP_GAZETTE_LOOKUP_NOT_PERMITTED`, brak zgody wydawców 28.6).
* **Statusy:** `found | ambiguous | no_match | no_coverage | unavailable | unknown | not_applicable`; `no_match` tylko po pełnym przeglądzie kompletnego wykazu; dwa akty z tym samym numerem → `ambiguous`;
  błędy źródła (504, timeout, 429, HTML zamiast JSON, pusta odpowiedź, zmiana schematu) → `unavailable`/`unknown`, nigdy „brak aktu”. `MPZP_RESULT_SCHEMA_VERSION` 3.6.
* **Korpus (zamrożone, 2026-12-22):** Czarny Bór XXVIII/139/2026 → found (high, link do PDF); Pisz XXI/232/20 → `no_match` (RU ma tylko Wąglik 2014); Legnica XLI/366/09 → found w akcie 22612 (uchwała jest też jako
  `uchyla` w 22651 — nie liczona); przy limicie 12 Legnica bywa `unknown` (168 aktów), po zbieżności cache 9/14 found, 5 no_match. Wyniki: `docs/evaluation/results/ru-resolution-lookup/`.
* **Kontrakt:** nowa sekcja w `docs/data_sources/ru_contracts.md` (strona aktu, `lacze` do `/repository/<uuid>` to powłoka SPA, nie dokument); zamrożone odpowiedzi `backend/tests/fixtures/ru_resolution_lookup/` (2,9 MB, manifest SHA-256, skrypt `capture_ru_resolution_lookup.py`); katalog: zasób `ru_published` w `mpzp_ru`.
* **Ustawienia:** `RU_RESOLUTION_LOOKUP_{ENABLED,MAX_DOWNLOADS,BUDGET_SECONDS,CACHE_TTL_SECONDS,MAX_GML_BYTES}` (domyślne, bez wpisu w `.env.example`).
* **Nie zweryfikowano:** przebiegu `--live`; GML w przestrzeni APP 2.0 z żywego RU; pobrania dokumentu spod `rejestr-urbanistyczny.gov.pl/repository/…`; dziennika urzędowego; pamięci podręcznej pod wieloma procesami.
* **Decyzje właściciela (otwarte):** zgoda wydawców 28.6; limity pobrań/czasu; trwały indeks dokumentów (migracja 061); polityka dla identycznego numeru w wielu aktach RU; koordynacja wersji kontraktu z #322.

## Task 23.7 — KIUT/GESUT: wektor wyłączony (spike SW1) i najbliższa podstacja BDOT10k (#313, ADR-071, 2026-12-22)

* **Stan zastany:** część „linie energetyczne w 200 m” była już zrobiona (#391, ADR-044, sekcja `power_lines`). Zostały: rozstrzygnięcie kontraktu wektorowego KIUT/GESUT, najbliższa podstacja i niezależny pomiar dla `141801_4.0701.23/8`.
* **KIUT/GESUT wektor — decyzja: jawnie wyłączony.** Publiczna usługa GUGiK `KrajowaIntegracjaUzbrojeniaTerenu` jest wyłącznie WMS (żądanie WFS zwraca `WMS_Capabilities`, `DescribeFeatureType` stronę HTML, `GetFeatureInfo` tylko `text/xml`/`text/html` i w trzech gminach korpusu — Góra Kalwaria, Wołów, Kraków — „brak wyników” albo wyjątek `LayerNotDefined`, nigdy geometrię; sieci tylko do skali 1:1000, składane z WMS-ów powiatów). `kiut_gesut` zostaje `contract_required` (uzasadnienie i `last_manual_verification` w katalogu), podgląd WMS nadal „nie służy do obliczania odległości”. Zamrożone odpowiedzi: `backend/tests/fixtures/source_contracts/kiut_vector_spike/` (manifest SHA-256), testy `tests/test_kiut_vector_spike.py`. Nie użyto kanałów prywatnych ani spoza listy GUGiK; powiatowe adresy z przekierowań nie zostały użyte.
* **Najbliższa podstacja** (`power_lines.nearest_substation`): BDOT10k `OT_KUPG_A`/`OT_KUPG_P` o rodzaju *podstacja elektroenergetyczna* (importowane do `bdot_network_features`, migracja `061_bdot_substations`, klucz `class_stats.substations`, uzupełnianie starszych wydań w miejscu przy ponownym imporcie tej samej paczki). Status rozłączny, odległość zaokrąglona do 10 m z tolerancją ±10 m, bez powierzchni i udziałów; wydanie bez klasy to `no_coverage` + `SUBSTATIONS_NOT_IMPORTED` (nie „brak podstacji”); promień poza zasięgiem powiatu daje wynik częściowy z ostrzeżeniem. Transformatory słupowe (`OT_BUIT_P`) i stacje transformatorowe w budynkach nie są podstacjami i nie są importowane. Ustawienie `POWER_LINES_SUBSTATION_RADIUS_M` (domyślnie 5000 m).
* **Kontrakt:** `POWER_LINES_RESULT_SCHEMA_VERSION` 1.1, `OPTIONAL_CONTEXTS_SCHEMA_VERSION` 1.7 (sufiksy w `RESULT_CONTRACT_VERSION` z konstant), `AUDIT_EXPORTER_VERSION` bez zmiany (nowe pole tylko w `analysis.json`), etykiety `2026-12-22.3`, `docs/report/field-mapping.md` odświeżony; karta `PowerLinesCard` i tabela PDF „Najbliższa podstacja”.
* **Pomiar niezależny `141801_4.0701.23/8` (oficjalna paczka 1418, Shapely, bez kodu aplikacji):** 4 istniejące linie SN w 200 m (4,16; 91,18; 196,74; 196,74 m); najbliższa podstacja 1412,27 m (→ 1410 m ±10 m), 4 obiekty w 5 km. Zamrożony wycinek: `tests/fixtures/source_contracts/bdot10k_substations/1418/` (KUPG w całości, SULN do 3 km od działki). **OnGeo nie było odpytywane** — zgodność z OnGeo (AC #313) niezweryfikowana.
* **Poza macierzą jakości:** sekcja pozostaje informacyjna (zatwierdzenie właściciela 2026-12-20); AC #313 pkt 3 wymaga wpisu w macierzy — rozbieżność opisana w ADR-071 pkt 5.
* **Do decyzji właściciela:** promień 5 km, osobne obiekty poligon/punkt tej samej podstacji, mapa/GeoJSON podstacji, umowa ze starostwem na WFS GESUT, wpis w macierzy zamiast wyjątku. Istniejące wydania w bazie deweloperskiej wymagają ponownego importu paczek, by podstacje się pojawiły (do tego czasu `no_coverage`).

## Task 23.13 — zagrożenia i uciążliwości (#319, AU-213, 2026-12-22)

* **Stan faktyczny:** sekcja `nuisances` w wyniku analizy (ADR-072) z sześcioma podsekcjami o osobnych, rozłącznych statusach: `noise` i `air_quality` (odnotowane z klas `additional_constraints` BK-805 — bez ponownych zapytań; opis zadania „aplikacja żadnej z nich nie ma” był nieaktualny),
  `asbestos` (Baza Azbestowa, WFS GeoAzbest — jedyna podsekcja z własnym zapytaniem) oraz `nuisance_objects`, `subsidence`, `water_stagnation` (`contract_required`: stałe `no_coverage` z kodem `NUISANCES_*_CONTRACT_REQUIRED`).
* **Spike SW1 (2026-12-22, tylko oficjalne usługi publiczne, bez kont):** Baza Azbestowa ma publiczny WFS pod `esip.bazaazbestowa.gov.pl/geoserver/wfs/ows` (nie `…/wfs/wfs`), format odpowiedzi `text/xml; subtype=gml/3.2` (`application/gml+xml` daje HTTP 400), osie EPSG:2180 northing/easting;
  warstwy `wyroby_dzialki` (ok. 2,08 mln) i `budynki_z_azbestem` (ok. 1,84 mln); pokrycie gminy przez `cql_filter=teryt` + `numberMatched` (Kraków 126101 i 146501: 0). Roczny model stężeń GIOŚ (`getDistributionsOfConcentrationsMap`) działa dla lat 2019–2022 (PM10 2022: 66,6 MB) — kontrakt potwierdzony, import niewykonany.
* **Azbest:** odległość liczona w EPSG:2180 na rzeczywistej geometrii kadastralnej i zaokrąglana do **1 m** (nie 10 m — obrysy nie są drobnoskalowe; ADR-072 pkt 4); relacja `on_parcel` (ten sam identyfikator albo ≥ 1 m² wspólnego pola) / `nearby`; pola o podmiocie, REGON i ilościach nie są czytane. Awaria warstwy
  przy braku trafień to `unavailable`; gmina bez żadnej działki w bazie to `no_coverage`; brak wpisu przy pokryciu to `no_match` z ostrzeżeniem „nie dowodzi braku azbestu”.
* **Kontrakt:** `NUISANCES_SCHEMA_VERSION` 1.0 (sufiks `+nuis-v1.0`), kontekst opcjonalny 1.7, jakość 1.9 (jedna nowa sekcja `nuisances_asbestos`), kompletność 1.7, eksporter audytu 1.14.0 (warstwa `layers/nuisances_asbestos.geojson`), etykiety `2026-12-22.3`. Bez migracji bazy.
* **Backend:** `analysis/{domain,application,infrastructure}/{nuisances,asbestos_wfs}.py`, `schemas/nuisances.py`, `services/nuisances.py`, `services/report_sections/nuisances.py`, composition `analyze_asbestos_section`, raport PDF (tabele 5.14–5.15), mapa raportu, paczka audytowa, mapowanie pól raportu, ustawienia `NUISANCES_*`.
* **Frontend:** `NuisancesCard`, `lib/nuisances.ts`, warstwa mapy „Azbest” z legendą, etykiety w `shared/labels.pl.json`.
* **Dane zamrożone:** `backend/tests/fixtures/source_contracts/bazaazbestowa_wfs/` (4 działki + gmina bez wpisów, SHA-256, REGON zerowany; skrypt `freeze_asbestos_fixtures.py`), `gios_concentration_map/pm10_2022_excerpt.json` (PM10 2022: Góra Kalwaria 23/8 = 21,9 µg/m³ wobec 20 µg/m³ OnGeo).
* **Redystrybucja:** `bazaazbestowa_wfs` `derived_only` (dowód: metadane usługi; poza decyzją właściciela), `gios_concentration_map` `unconfirmed`; szkic pisma `docs/data_sources/redistribution-queries/10-mrit-baza-azbestowa.md`.
* **Nie zweryfikowano:** udziału powierzchni działki w klasach hałasu (mapa strategiczna przecina działkę 23/8 klasami 50–69 dB Lden wobec 40–45 dB OnGeo — rozbieżność bez zbadanej przyczyny); zachowania na żywym WFS pod obciążeniem; importu rocznego modelu GIOŚ; EGMS (wymaga konta EU Login).
* **Decyzje właściciela (otwarte):** ADR-072 pkt 10 — potwierdzenia MRiT/GIOŚ, promień 100 m, import modelu rocznego, klasy BDOT10k dla obiektów uciążliwych, konto EU Login dla EGMS, reguła świeżości, progi heurystyki stagnacji, odczyt warstwy `wyroby_rury`, agregat statusu.

## Task 23.17 — planowane drogi i koleje, światłowód (#323, AU-217, 2026-12-22)

* **Stan faktyczny:** spike SW1 zakończony wynikiem **`contract_required` dla obu podsekcji** (warunek stopu SW1). Nie dodano sekcji do analizy, API, UI, PDF ani paczki audytowej; nie zmieniono wersji schematu, `RESULT_CONTRACT_VERSION`, optional contexts, jakości, kompletności ani eksportera audytu; etykiety źródeł dostały nową wersję `2026-12-22.3` (trzy nowe `source_id`). Brak sekcji znaczy „nie sprawdzono”, nigdy „brak inwestycji / brak światłowodu” (ADR-073).
* **Sprawdzone oficjalne źródła (tylko publiczne, udokumentowane):** Geoportal „Sieć drogowa (GDDKiA)” — tylko WMS, sieć istniejąca, WFS wyłączony; dane.gov.pl „Stan budowy dróg” (CC0, XLSX) — tabela bez geometrii; UKE „Rejestr inwestycji planowanych” — tekst, stan 2020-04-30; PKP PLK — tylko interaktywna mapa, brak zbioru/usługi; usługa CPK `cpk_wfs` — bez linii kolejowych (adapter nie rozszerzany); UKE `internet.gov.pl` — dane przez mapę SPA, REST API wymaga uwierzytelnienia (403/401) i jest za ochroną antybotową (nie obchodzono, bez kont), SIIS wyłączony.
* **Katalog:** `gddkia_planned_roads`, `plk_planned_rail`, `uke_fibre_access` (`contract_required`, `redistribution: unconfirmed`). Zamrożone dowody: `backend/tests/fixtures/source_contracts/planned_transport_fibre/`; test `backend/tests/test_planned_transport_fibre_contracts.py` (źródła niedozwolone do uruchomienia + treść dowodów).
* **Decyzje właściciela (otwarte):** ADR-073 pkt 5 — pisma do GDDKiA/PLK/UKE o dane wektorowe, odrzucenie danych tekstowych bez geometrii, statyczna informacja „nie sprawdzono” w UI, redystrybucja.

## Task 23.15 — fizjografia rozszerzona: nasłonecznienie, objętość ziemi, gleby, klimat (#321, AU-215, 2026-12-22)

* **Stan faktyczny:** (1) `terrain.relief.sunlight` — sezonowe godziny bezpośredniego Słońca (4 daty) liczone piksel po pikselu z rastra NMT BK-302, z zacienieniem reliefem, na geometrii Słońca z modelu BK-805 (rozszerzenie, nie duplikat; `terrain-sunlight-direct-horizon/1.0`);
  (2) `terrain.relief.earthworks` — wykop/nasyp dla dwóch scenariuszy (poziom średni, najlepsza płaszczyzna; `earthworks-pixel-columns/1.0`); (3) nowa sekcja `soils` z Mapy glebowo-rolniczej GUGiK (WMS GetFeatureInfo w punktach działki, kody bez interpretacji, bez m²/%/odległości);
  (4) klimat — spike SW1 z wynikiem `contract_required` (`imgw_climate_normals`), bez sekcji. ADR-074.
* **Wartości 23/8 (niezależny NumPy, GDAL, OnGeo nie odpytywano):** godziny Słońca 11,61 / 16,14 / 11,80 / 7,05 (niezależnie 11,66 / 16,07 / 11,73 / 6,92); poziom średni 72,0 m³ (niezależnie 72,011); płaszczyzna 21,5 m³. Raster: `backend/tests/fixtures/terrain/parcel_23_8/`.
* **Kontrakt:** `TERRAIN_RESULT_SCHEMA_VERSION` 1.2 (`terrain-v1.2`), `SOILS_RESULT_SCHEMA_VERSION` 1.0 (`+soils-v1.0`), kontekst opcjonalny 1.9, jakość 1.10 (sekcja `soils`), kompletność 1.8, eksporter audytu 1.15.0, etykiety `2026-12-22.5`. Bez migracji bazy.
* **Źródła:** nowe `geoportal_soil_agri_wms` (produkcja, `redistribution: unconfirmed`) i `imgw_climate_normals` (`contract_required`). Fixtures: `soil_agri_wms/` (4 działki + 2 punkty poza zasięgiem), `climate_imgw/evidence.json`; skrypt `backend/scripts/freeze_soils_fixtures.py`.
* **Pułapki:** `ESRI_OID` w odpowiedzi WMS gleb zmienia się przy każdym zapytaniu (identyfikator to `LOKALNYID`); `BBOX` WMS 1.3.0 w EPSG:2180 to (northing, easting); `QUERY_LAYERS=0,1` zwraca kontur i znacznik zasięgu w jednej odpowiedzi; test kompletności miał limit 256 znaków `RESULT_CONTRACT_VERSION`, a kolumna ma 512 (migracja 058) — limit testu zaktualizowano.
* **Nie zweryfikowano:** pełnego pokrycia kraju przez mapę glebowo-rolniczą; zachowania usługi pod obciążeniem; nasłonecznienia z zabudową i roślinnością (NMT jej nie zawiera); kodów kompleksu/typu (usługa nie ma słownika).
* **Decyzje właściciela (otwarte):** ADR-074 pkt 9 — bufor okna NMT dla cienia sąsiednich wzniesień, scenariusz z zabudową, redystrybucja gleb i słownik kodów (pismo do GUGiK), klimat przez IMGW-PIB.

## Task 27.4 — materiały do badania użyteczności (#355, AU-604, BK-607, 2026-12-22)

* **Stan faktyczny:** gotowe są materiały (`docs/evaluation/usability/`: protokół, zadania z kluczem, karty, zgoda, ankieta z SUS, puste arkusze) i skrypt `backend/scripts/usability_results.py`. **Badania nie przeprowadzono, wyników nie ma**; #355 pozostaje otwarte.
* **Zadania:** 6 zadań z #246 na działce `246101_1.0055.68/13`, brak danych na `281603_4.0001.358`, projekt planu na `141801_4.0701.23/8` oraz porównanie PDF z raportem OnGeo dla `23/8`. Klucz odczytano z działającej aplikacji na żywych danych; wymaga sprawdzenia w dniu sesji.
* **Znaleziony i poprawiony błąd:** gdy planu ogólnego nie ustalono, `PogResult.in_ouz` ma wartość `False`, więc sekcja POG na ekranie pokazywała „OUZ: Nie” zamiast „nie ustalono” (to samo dotyczy obszaru śródmiejskiego), a tabela 4.4 raportu PDF pisała „nie” i zaraz potem „Nie ustalono”. Teraz „nie” pojawia się tylko przy `coverage_status` `available` lub `no_act_confirmed`, w innym razie „nie ustalono”. Reguła działa przy wyświetlaniu, więc obejmuje też analizy zapisane wcześniej; pole API pozostaje `bool` (opis w schemacie).
* **Nie zweryfikowano:** odpowiedzi w raporcie OnGeo (egzemplarz ma właściciel) i zwalidowanego polskiego brzmienia SUS (użyto roboczego tłumaczenia).

## Task 27.8 — rozszerzenie korpusu referencyjnego (#359, AU-608, 2026-12-22)

* **Stan faktyczny:** korpus 2.0 ma 64 działki, 18 gmin, 12 województw (`manifest_v2.json` dziedziczy niezmieniony `manifest.json`). **Wartości 34 nowych działek wyznaczył model, nie na ślepo; czekają na przegląd człowieka.** Zgłoszenie #359 pozostaje otwarte: druga sesja (13 przypadków) nie została wykonana.
* **Narzędzia:** `sample_`/`capture_`/`build_reference_corpus_extension.py`, `reference_corpus_derive.py`, `reference_corpus_matrix.py` (macierz `docs/evaluation/corpus_coverage_matrix.md`), `reference_corpus_second_session.py` (arkusz `docs/evaluation/second_session/`). Ewaluator: metryki osobno dla obu części, udziały sumowane po symbolu, obiekty `near` nie są przecięciami; `live_smoke_corpus.py` obsługuje `extends`.
* **Wyniki:** `docs/evaluation/results/reference-corpus-v2/`; live smoke 64 × 200, zero 5xx; live zgodność klas stref 0,848 (próg 0,95 niespełniony).
* **Znalezione błędy aplikacji (1 i 2 naprawiono 2026-12-23, sekcja niżej; 3 otwarte):** (1) `PogZoneResult.area_pct` 100,00000000000003 odrzuca lokalne wydanie POG (działka `143202_2.0022.726`: plan wiążący, zero stref); (2) `python -m app.modules.imports pog-national --help` kończy się `ValueError: incomplete format` (nieeskejpowany `%` w pomocy); (3) w logach `section_error`: `mpzp_acts_contract` `KeyError` (przypadek 045), `mpzp_document_persistence` `PlanningRuleValidationError` (022–024).
* **Decyzje właściciela (otwarte):** próg zgodności drugiej sesji, przegląd adnotacji modelu.
* **Surowe odpowiedzi źródeł nie są publikowane** (decyzja właściciela 2026-12-23: źródła `derived_only`, repo publiczne). `artifacts/excerpts/` jest w `.gitignore`; w repozytorium są wyniki, SHA-256 w manifeście oraz adresy, czasy i skróty odpowiedzi w `raw_excerpts_index.json`. Skutek: test odtwarzający wartości oczekiwane z odpowiedzi działa tylko tam, gdzie są te pliki, a **w CI jest pomijany**.

## Poprawka — udział strefy POG minimalnie ponad 100% (2026-12-23)

* **Błąd:** iloraz pola przecięcia i pola działki bywał minimalnie większy od 1 (np. 100,00000000000003%). Kontrakt `PogZoneResult.area_pct` (`le=100`) odrzucał taki wynik, a analiza pomijała całe lokalne wydanie POG i pokazywała wiążący plan z pokryciem `partial` i **bez stref**. Dotyczyło to działek leżących w całości w jednej strefie.
* **Poprawka:** udział liczy jedna funkcja `app/shared/area_share.py::area_share`. Przekroczenie do 1e-6 (0,0001% działki) jest sprowadzane do dokładnie 100%; większe przechodzi bez zmian i nadal jest odrzucane przez kontrakt, więc nie udaje prawidłowego wyniku.
* **Zakres:** strefy, OUZ, obszar śródmiejski i obszary standardów infrastruktury społecznej (`pog_analyzer.py`), `services/ouz.py`, odczyt zapisów w formacie v1 (`persistence.py`) i wznowienie analizy (`analysis_resume.py`).
* **Bez zmian:** pozostałe udziały powierzchni w wyniku analizy mają już ograniczenie do 100% albo tolerancję w schemacie. Miejsca z bezwarunkowym `min(100.0, …)` (m.in. MPZP, ryzyka, geologia, hałas) nie zgłaszają istotnego przekroczenia.
* **CLI importów:** `python -m app.modules.imports pog-national --help` kończyło się `ValueError: incomplete format` przez nieucieczony `%`; poprawiono oba teksty pomocy, a test sprawdza `--help` każdego polecenia.
* **Sprawdzenie na żywo (izolowana baza, gmina 1432022):** działka `143202_2.0022.726` przed poprawką — `binding`/`partial`, brak stref; po poprawce — `binding`/`available`, strefa SO 100%.
* **Testy:** `backend/tests/test_area_share.py`, `backend/tests/test_imports_cli_help.py`.
* **Zapisane wcześniej analizy** nie są przeliczane: wynik zapisany bez stref wymaga ponownej analizy działki.

## Task 27.9 — szkic rozdziału „Ograniczenia i wnioski” (#360, AU-609, 2026-12-23)

* **Stan faktyczny:** powstał szkic `docs/thesis/ograniczenia-i-wnioski.md` z odnośnikami do plików wyników i z nową tabelą parytetu (stan 2026-12-23, commit `94e883a`; pierwotna tabela z audytu zaginęła z `docs/audit/`). Komórki OnGeo i RPOG opierają się wyłącznie na publicznych opisach stron albo są oznaczone „niezweryfikowane”. #360 pozostaje otwarte.
* **Braki oznaczone w tekście:** #355 (badanie użyteczności), #358 i #371 (jakość parsera na zbiorze ślepym, lejek, decyzja o modelu), #359 (druga sesja i przegląd adnotacji).
* **Zauważone przy pisaniu:** opis przebiegu live korpusu 2.0 nie wymienia przypadku `real-007` (inny zestaw symboli MPZP w Krakowie), który jest jedną z pięciu różnic klas stref; przyczyna nie jest zbadana. Raport bramki parsera z 2026-10-05 jest starszy niż przebieg live modelu z 2026-11-10.
* **Zmiany w kodzie:** brak. Nie dodano grupy dowodów.

## 2026-12-23 — Lejek „od działki” przygotowany pod zbiór ślepy (issue 371, MP-02)

* **Stan:** raportu lejka dla zbioru ślepego **nie ma** — prawda podstawowa powstanie z anotacji ludzi (issue 370). Gotowe jest wszystko, co od niej nie zależy; wyniki na `control.json` i `truth_live.json` to dane rozwojowe.
* **Raport (`schema_version` 1.1.0):** licznik, mianownik i Wilson 95% dla 5 etapów; iloczyn z czynnikami, `path_decided` i `end_to_end`; pusty mianownik to `null` z `null_reason`; `reason_summary` z kodem oceny i kodem `MPZP_*`/`KIMPZP_*` zgłoszonym przez tor (`null` = cicha pomyłka); kod spoza rejestru przerywa bieg; `determinism`.
* **Zbiór ślepy (`--blind`):** odmowa niekompletnej lub nieprzejrzanej prawdy, ekran i raport tylko zbiorcze, szczegóły poza repozytorium, `freeze.json` ze skrótami, bez nadpisywania. Instrukcja: `docs/evaluation/mpzp_parcel_funnel_blind_run.md`.
* **Narzędzia:** `capture_mpzp_funnel_fixtures.py --parcels` nagrywa dowolne działki i pisze `frozen.json`; konwerter prawdy oznacza plik `"dataset": "mpzp-blind"` i uznaje „brak planu” z dwóch zgodnych arkuszy za przejrzany (dotąd zawsze `pending`, więc żaden zbiór z takim przypadkiem nie przeszedłby bramki).
* **Parsera i toru produkcyjnego nie zmieniono;** architektura bez zmian (bez nowego ADR).

## Poprawki po testach na żywo — kafle, akty MPZP, reguły, etykiety (2026-12-23)

* **Zawieszające się kafle (produkcja):** `_load_tile_until_disconnect` kończyło odpytywanie o rozłączenie przez `cancel()`. `Request.is_disconnected()` czyta ASGI w anulowanym zakresie anyio, który potrafił to anulowanie pochłonąć: gotowy kafel (podkład i nakładki WMS) nie był odsyłany, dopóki klient się nie rozłączył. Zadanie kończy się teraz przez flagę, a anulowanie obsługi nie zostawia osieroconych zadań. Test limitu zapytań nie łączy się już z dostawcą kafli.
* **Pusta tabela aktów MPZP:** granica aktu z Rejestru Urbanistycznego bywa po `make_valid` kolekcją z luźnymi odcinkami (`KeyError: 'coordinates'`), co usuwało **wszystkie** akty z odpowiedzi przy stanie „ustalono akt”. Pokazywana jest część powierzchniowa; gdyby budowanie kontraktu zawiodło z innego powodu, stan MPZP to teraz `unknown`.
* **Zapis dokumentu MPZP:** reguła `min_intensity` = 0 („intensywność zabudowy 0,00 - 0,30”) była odrzucana jako niedodatnia i wycofywała zapis całego dokumentu. Zero jest dozwolone dla intensywności, linii zabudowy i miejsc parkingowych (także w bramce G6 kandydatów modelu językowego); wartości ujemne nadal są odrzucane.
* **Etykiety:** 5 kodów `KIMPZP_*` i 31 kodów `MPZP_*` nie miały etykiet („przyczyna bez opisu w słowniku”); słownik `2026-12-23.1`, pilnuje tego `test_reason_code_labels.py`.
* **Strefy 1–3 m² w korpusie:** nie jest to błąd aplikacji (przesunięcie ok. 4 mm między przeliczeniem układu przez serwer RU i przez PROJ); opis w `docs/evaluation/results/reference-corpus-v2/README.md`.
* **Zapisane wcześniej analizy** nie są przeliczane: brakujące akty MPZP albo brak cytowalnej struktury dokumentu poprawia ponowna analiza działki.

## 2026-12-23 — Bramka jakości parsera przeliczona na zapisanym biegu z modelem (przygotowanie #358, #373)

* **Stan:** `NOT_DECIDABLE`. Nowy raport: `docs/evaluation/results/parser-v3/gate_report_2026-12-23.md`; raport z 2026-10-05 zachowany. Issues #358 i #373 pozostają otwarte.
* **Dane rozwojowe** (anotacje asystenta AI bez przeglądu człowieka, podzbiór `final` nie jest niezależny): hybryda precision 248/248, recall 248/250, `source_consistent` 373/382 (< 0,98), dodatkowe p95 58,7 s (> 30 s), 40 wartości `ai_candidate` (< 100 wymaganych do przeglądu); żadnej dodatkowej poprawnej wartości względem `v3`.
* **Weryfikator w wersji 2:** w zapisanym biegu znika 6 odrzuceń G6, wartości i metryki bez zmian. Bieżący kod nie odtwarza 3 z 21 próbek z zapisanych odpowiedzi (brak 8 odpowiedzi).
* **Narzędzie:** `mpzp_quality_gate.py gate` przyjmuje `--engine-dir`, `--name`, `--generated-on`, `--commit`, `--annex` (raport odtwarzalny ze skrótami wejść). Parsera, progów, anotacji, trybu domyślnego i `mpzp_parser_rollout.json` nie zmieniono; bez wywołań modelu i sieci.

## Powtórny pomiar live korpusu 2.0 (64 działki, 2026-12-23)

* **Stan faktyczny:** commit `4b5f82e`, ten sam manifest, wartości oczekiwane i progi, jedna analiza naraz. Wyniki obok starych w `docs/evaluation/results/reference-corpus-v2/live-2026-12-23/` ([porównanie](evaluation/results/reference-corpus-v2/live-2026-12-23/comparison.md)). Kodu aplikacji nie zmieniano.
* **Klasa strefy:** 28/32 w pierwszym przejściu, 29/33 po jednym ponowieniu (22.12: 28/33); próg 0,95 nadal niespełniony. `real-051` naprawione; różnice `real-007`, `045`, `048`, `049` bez zmian.
* **Braki:** `complete` 0/64; przyroda `unknown` 48/63 (pierwsze) i 52/64 (po ponowieniu), powódź 15/63 i 13/64. Mniejsza równoległość korpusu nie pomogła.
* **Znalezione błędy aplikacji (nienaprawione):** (1) HTTP 500 dla `306401_1.0061.AR_26.2/1`: odległość `4,8e-11` m do użytku ekologicznego zaokrąglona do 0 przy statusie `near` (`services/risks.py`, walidator w `schemas/analyze.py`); (2) GDOŚ zwraca `ows:ExceptionReport` (`ConcurrentModificationException`) z HTTP 200 przy równoległych zapytaniach, klient tego nie ponawia, a jedna warstwa unieważnia sekcję.
* **Niezweryfikowane:** udział defektu (2) w brakach przyrody; przyczyny błędów ISOK i NMT; wartości rozszerzenia bez przeglądu człowieka.

## 2026-12-23 — Styk z formą ochrony/strefą powodziową i raporty wyjątku GDOŚ (naprawa dwóch defektów z pomiaru korpusu)

* **Styk a bliskość:** szczelina mniejsza niż 1 mm (`CONTACT_TOLERANCE_M`, `modules/analysis/domain/environment.py`) to styk: `intersection`, `touches_boundary=true`, pole 0, odległość 0 (ISOK i GDOŚ). `near` ma odległość co najmniej 1 mm, więc zaokrąglenie nie daje `near` z 0 i nie kończy analizy błędem 500. Walidatora nie poluzowano. Dodatnia odległość poniżej 5 cm jest w opisie, raporcie i interfejsie pisana „mniej niż 0,1 m” zamiast „0,0 m”.
* **GDOŚ:** raport z `java.util.ConcurrentModificationException` (HTTP 200) jest ponawiany; inne raporty wyjątku nie. Próby: 3 (było 2), dotyczy też 5xx, timeoutów i błędów połączenia. Najwyżej 2 warstwy naraz (było 14), termin sekcji 45 s (`SERVICE_TIMEOUT`), po pierwszej niesprawdzonej warstwie pozostałe żądania są anulowane. Sekcja nadal jest atomowa, nowych kodów przyczyny nie ma. Przyczyna odrzucenia odpowiedzi trafia do logu.
* **Pomiar (2026-12-23, pojedyncze próby bez ponowień):** przy 14 i 4 równoległych zapytaniach 9 ze 112 żądań zakończyło się błędem (500 albo raport wyjątku), przy 2 równoległych 0 z 70. Próbka jest mała i z jednego dnia. Po zmianie 4 sekcje z 4 kompletne (59 żądań, 2 raporty i 1 błąd 500 pochłonięte przez ponowienia).
* **ISOK (nie zmieniano):** dla pięciu adresów z analiz zakończonych `INVALID_RESPONSE` udane odpowiedzi miały 40–63 MB, czyli ponad limit klienta 32 MB; część prób kończyła się zerwaniem połączenia. Raportu wyjątku z HTTP 200 nie zaobserwowano. HTTP 500 z ISOK nie jest ponawiany.
* **Niesprawdzone i otwarte:** udział poszczególnych przyczyn w 48–52 `unknown` z korpusu (log nie zapisywał treści odrzuconej odpowiedzi; 100 z 122 analiz z zapytaniami GDOŚ miało `INVALID_RESPONSE`); korpusu nie mierzono ponownie. Limit 2 dotyczy jednej analizy, nie całego procesu. Zabytki i pomiary BDOT10k/geologii mogą zapisać 0,0 m dla dodatniej odległości (bez błędu walidacji).

## 2026-12-24 — Sekcja powodziowa `unknown` przez rozmiar odpowiedzi ISOK

* **Przyczyny (zapis z pomiaru korpusu 2026-12-23):** w dwóch przejściach sekcja była niedostępna dla 15 różnych działek (15 w pierwszym, 13 po ponowieniu). Pierwsze przejście: 11 × `INVALID_RESPONSE`, 3 × HTTP 500, 1 × błąd połączenia. Po ponowieniu: 12 × `INVALID_RESPONSE`, 1 × HTTP 500. Ponowne pobranie 14 z 15 adresów (piętnasty: HTTP 500) dało 6,6–89,4 MB po dekompresji; każda działka z `INVALID_RESPONSE` miała odpowiedź ponad limit 32 MB.
* **Dlaczego tak duże:** 99% treści to współrzędne. Filtr `bbox` usługi zwraca też strefy, których tylko prostokąt ograniczający nachodzi na okno (w pomiarze 18 km od działki). Jedna taka cecha ma 33,8 MB, więc samo stronicowanie po jednym obiekcie nie wystarczało (3 działki).
* **Poprawka (`services/isok.py`):** zapytanie `bbox` bez zmian; gdy nie mieści się w limicie albo jest ucięte (`CountDefault` = 100), adapter pobiera stronami wynik `fes:Intersects` dla tego samego okna (+10 m). Kompletność: stałe `numberMatched` i tyle różnych `gml:id`; inaczej sekcja jest niedostępna. Limit 32 MB bez zmian, teraz sprawdzany w trakcie pobierania (po dekompresji). HTTP 500 jest ponawiany (nadal 3 próby). Cała sekcja ma termin 180 s (`SERVICE_TIMEOUT`).
* **Provenance przy stronach:** `artifact_sha256` to skrót treści przyjętych stron sklejonych w kolejności, `source_url` to zapytanie z filtrem bez `count`/`startIndex`, `source_version` ma dopisek `; fes:Intersects, stron: N`.
* **Zgodność:** wynik (strefy, pola, udziały, klasy, odległości, geometrie) identyczny z dotychczasowym algorytmem na pełnej odpowiedzi dla 6 działek z dużą odpowiedzią i 8 z mieszczącą się w limicie (w tym z zagrożeniem i bez).
* **Na żywo (własny stos):** 5 z 5 działek z wcześniejszym `unknown` ma sekcję `available`; sekcja trwała 24–127 s. Nie mierzono ponownie całego korpusu.
* **Pamięć i czas:** szczyt procesu przy parsowaniu z zapisanych danych: 451 MB (strony, największa cecha 24 MB) wobec 442 MB dla dotychczasowego kodu z odpowiedzią tuż pod limitem; drugi przypadek 215 wobec 385 MB. Najgorszy czas sekcji: 180 s (dotąd ok. 90 s przy trzech timeoutach).
* **Otwarte dla właściciela:** termin 180 s; czy od razu pytać filtrem `Intersects` zamiast `bbox` (oszczędza 15–25 s przy dużych strefach, zmienia zapytanie dla wszystkich działek); pojedyncza cecha przecinająca okno i większa niż 32 MB nadal da `unknown`.

## 2026-12-24 — Trzeci pomiar live korpusu 2.0 (64 działki, issue 359)

* **Stan faktyczny:** commit `0ae7593`, ten sam manifest, wartości oczekiwane i progi, ten sam import POG dziesięciu gmin, jedna analiza naraz, limit klienta 450 s, jedno ponowienie 15 działek. Wyniki w `docs/evaluation/results/reference-corpus-v2/live-2026-12-24/` ([porównanie](evaluation/results/reference-corpus-v2/live-2026-12-24/comparison.md)). Kodu, wartości oczekiwanych, anotacji i progów nie zmieniano; stare wyniki zachowane.
* **Powódź i przyroda:** `unknown` 0/63 udanych analiz w obu przejściach (2026-12-23: 15/63 i 48/63 w pierwszym przejściu). Dla 13 działek odpowiedź ISOK przekraczała limit i przeszła stronicowaną ścieżką (ustalone z logu); poprawa przyrody jest tylko prawdopodobnie skutkiem zmian w GDOŚ.
* **Bez zmian:** klasa strefy 29/33 po ponowieniu (28/32 w pierwszym przejściu), próg 0,95 niespełniony, te same różnice `real-007`, `045`, `048`, `049`; `complete` 0/63 (bez importu BDOT10k nie może być inaczej).
* **Braki:** jedna analiza na przejście bez odpowiedzi (503, ULDK: `real-055`, potem `real-063`); teren `unknown` 14/63 i 13/63 (NMT).
* **Zauważone błędy (nienaprawione):** (1) zapytanie NMT z całym WKT w adresie GET dla działki o 4436 punktach (`real-041`) kończy się `httpx.InvalidURL` i `UNEXPECTED_ERROR`; (2) `evaluate_reference_corpus.py` paruje cechy ryzyka po `class`, więc dla `real-039` rezerwat bez `class` trafia na bezimienny pomnik przyrody i MAE pola ryzyka rośnie z 0 do 0,4 m².
* **Niezweryfikowane:** przyczyny błędów NMT i ULDK oraz różnic MPZP; wartości rozszerzenia bez przeglądu człowieka; wpływ pojedynczego dnia na usługi.

## 2026-12-24 — Ucięte odpowiedzi i limit rozmiaru GDOŚ/KIUT oraz parowanie obiektów ryzyka w ewaluatorze (issue 359)

* **GDOŚ, limit serwera:** GetCapabilities deklaruje `CountDefault` = 1 000 000; liczniki są dokładne (3188 z 3188, 5891 z 5891; przy `count=3`: 3 z 3188). Ucięcia przy normalnych oknach nie zaobserwowano.
* **Kompletność:** warstwa z mniejszą liczbą cech niż `numberMatched`/`numberReturned` albo z atrybutem `next` unieważnia sekcję (`INCOMPLETE_RESPONSE`, bez ponawiania). Stron nie dopytujemy (`gml:id` GDOŚ zmienia się między zapytaniami). Bez liczników i bez `next` ucięcia poprawnego XML nie da się wykryć.
* **Limit rozmiaru:** GDOŚ (16 MiB) i KIUT (1 MiB) przerywają pobieranie po przekroczeniu limitu, liczonego po dekompresji (`services/bounded_get.py`); wartości limitów, ponowienia, współbieżność i terminy bez zmian. KIUT pyta o jeden obiekt w punkcie, więc ucięcie listy nie dotyczy statusu pokrycia.
* **Zgodność na żywo:** 11 działek, sekcja GDOŚ przed i po zmianie identyczna (z pominięciem zmiennych `gml:id`); 4 punkty KIUT identyczne.
* **Ewaluator:** obiekty ryzyka parowane po klasie albo nazwie i rodzaju, nigdy po najbliższym polu; kilku kandydatów to para `ambiguous` (styk granicy nie konkuruje z obiektem przecinającym). Dotąd nazwane formy ochrony przyrody nie trafiały do MAE pola i udziału. Liczby przed i po: `docs/evaluation/results/reference-corpus-v2/README.md`; wartości oczekiwanych, progów i starych wyników nie zmieniano.
* **Otwarte dla właściciela:** wartość oczekiwana ma jeden obiekt na parę (rodzaj, nazwa), a aplikacja osobno obszar ptasi i siedliskowy Natura 2000 o tej samej nazwie — czy rozróżniać je w korpusie (warstwą), czy scalać w porównaniu; czy odnowić wyniki w `results/accuracy/`; nienazwany nadmiarowy obiekt ma w porównaniu pól werdykt `both_unknown` (zachowanie sprzed zmiany).

## 2026-12-24 — Rzeźba terenu zawodząca stale dla tych samych działek (t408, issue 359)

* **Przyczyny (13 działek, potwierdzone zapytaniami na żywo):** usługa `GetMinMaxByPolygon` przyjmuje najwyżej 100 000 m² pola netto na zapytanie (10 × `SERVICE_REPORTED_ERROR`, „Powierzchnia poligonu (X) większa niż 100000 m2”, także dla 5 wierzchołków); dwa `SERVICE_HTTP_ERROR` to HTTP 414 (adresy 14 491 i 13 403 znaków), a `UNEXPECTED_ERROR` to `httpx.InvalidURL` (4443 współrzędne). Wszystkie 13 przekracza też limit 10 ha. Raster WCS nie ratował ich, bo okno przekraczało nasz limit 1 mln pikseli (11 działek) albo pokrycie KRON86 nie ma tam danych (2 działki `200502_2.0002`).
* **Zmiana:** gdy raster nie dał wysokości, a obrys przekracza 10 ha, adapter dzieli go na części ≤ 100 000 m² (suma części równa obrysowi; bez upraszczania) i bierze minimum z minimów i maksimum z maksimów. Limit 100 części (ok. 990 ha), 3 zapytania naraz, termin 90 s, jedno ponowienie przy błędzie przejściowym. Każda nieudana część oznacza brak sekcji. Wszystkie części bez danych: `no_coverage`; część bez danych obok części z danymi: `unavailable` z kodem `PARTIAL_COVERAGE` (okruch < 1 m² bez punktu siatki jest pomijany). Długie zapytanie idzie metodą POST (adres > 8000 znaków; POST działa, choć strona usługi pokazuje tylko GET).
* **Dokładność:** usługa próbkuje teren siatką (tu 10–11 m), więc wynik z części to skrajne wartości próbek, a nie ciągłej powierzchni; mówi o tym nota pomiaru w API, UI i PDF. Dla 7 działek, które mają też raster 1 m, wynik z części różnił się od rastra o najwyżej 0,8 m; to obserwacja, nie gwarantowana granica.
* **Trwałe przypadki:** `221101_1.0002.1/6` (ok. 7200 ha) i `326201_1.4001.1/60` (ok. 5550 ha) dostają `PARCEL_AREA_EXCEEDS_SERVICE_LIMIT` bez wysyłania zapytań; tekst nie mówi o chwilowej niedostępności.
* **Gdy raster jest dostępny:** wartości bez zmian; dla działek > 10 ha kontrola krzyżowa nadal nie istnieje, ale ostrzeżenie mówi o limicie (poziom `warning`), a nie o „tymczasowej” niedostępności (`error`).
* **Sprawdzone na żywo (funkcje sekcji terenu w kontenerze, bez pełnej analizy):** 11 z 13 działek `available` (2–39 s), 2 trwałe; 13 wcześniej działających z identycznymi min/max/deniwelacją przed i po. Inne adaptery nie wysyłają pełnej geometrii działki w adresie GET (obwiednie albo okna), sprawdzone przeglądem kodu.
* **Pamięć podręczna:** `RESULT_CONTRACT_VERSION` bez zmian (pola odpowiedzi te same), więc wcześniejsze wyniki `unavailable` wygasają dopiero po zwykłym wieku cache.
* **Otwarte dla właściciela:** czy dzielenie obrysu ponad limit jednego zapytania usługi jest dopuszczalne (do ok. 100 zapytań na analizę); czy zamiast siatki usługi liczyć skrajne wysokości z kafli rastra WCS 1 m (dokładniej, ale dziesiątki MB i nie pomaga tam, gdzie raster nie ma danych); czy podnosić limit części dla działek rzędu tysięcy hektarów.

## 2026-12-24 — Czwarty pomiar live korpusu 2.0 (commit `5971100`, z BDOT10k, issue 359)

* **Stan faktyczny:** ten sam manifest, wartości oczekiwane i progi, ten sam import POG dziesięciu gmin, jedna analiza naraz, limit klienta 600 s, jedno ponowienie 2 działek. Dodatkowo zaimportowano BDOT10k dla 17 powiatów (660,6 MB paczek, 20 min, baza 1,2 GB). Wyniki w `docs/evaluation/results/reference-corpus-v2/live-2026-12-24-b/` ([porównanie](evaluation/results/reference-corpus-v2/live-2026-12-24-b/comparison.md)). Kodu, wartości oczekiwanych, anotacji i progów nie zmieniano; stare wyniki zachowane.
* **Wynik:** 64 × HTTP 200; klasa strefy 29/33, próg 0,95 niespełniony, te same różnice; powódź i przyroda `unknown` w 0/64; teren `unknown` w 2/64 (ponad limit usługi), 11 z 13 wcześniej zawodzących działek ma wysokości, ale rzeźby nadal nie ma, więc sekcja nie jest kompletna.
* **`complete`:** 8/64 (wcześniej 0, bo bez BDOT10k było niemożliwe). Najczęstsze blokady: MPZP 46, POG 30, teren 14, pokrycie terenu 10 (powiaty sąsiednie nie były importowane).
* **Na gorsze:** strefa MPZP (`mpzp_zones`) dla 8 działek zamiast 13; przez inne odpowiedzi KIMPZP `real-017`–`025` nie mają symboli stref, `017`–`020`, `025` i `062`–`064` mają MPZP `unknown` (przy `021`–`024` `unknown` dotyczy tylko kanału KIMPZP) (`Layer(s) not valid`, pusta strona GeoServera). Kod MPZP bez zmian.
* **Zauważone błędy (nienaprawione):** (1) `ServerException` w odpowiedzi KIMPZP klasyfikowany jako nierozpoznany format, nie błąd usługi; (2) pusta strona „GeoServer GetFeatureInfo output” nierozpoznana; (3) zapytanie o najbliższe drogi przekracza 3000 ms dla działki ok. 5554 ha (`real-041`).
* **Zakłócenie:** komputer uśpił się 07:08:46–07:24:35 UTC (zamknięta pokrywa) podczas analizy `real-012`; wynik tej działki nie odbiega od poprzedniego poza sekcjami BDOT10k.
* **Otwarte dla właściciela:** czy pusta odpowiedź GeoServera ma oznaczać brak wyniku; czy w kolejnym pomiarze importować także powiaty sąsiednie; czy brak rzeźby z rastra ma blokować kompletność terenu, gdy wysokości pochodzą z usługi po częściach.
* **Niezweryfikowane:** przyczyny zmian po stronie KIMPZP i różnicy `real-014`; poprawność sekcji opartych na BDOT10k; wartości rozszerzenia bez przeglądu człowieka.

## 2026-12-24 — Błąd usługi KIMPZP, utracone strefy MPZP i limit zapytania o drogi (t411, issue 359)

* **`ServerException`:** odpowiedź HTTP 200 `<ServerException>Layer(s) not valid</ServerException>` jest teraz błędem usługi (`unavailable`, `KIMPZP_SERVICE_ERROR`, z regułą błędu częściowego), a nie nierozpoznanym formatem. Rozpoznawany jest tylko znacznik. Pusta strona GeoServera nadal jest `unknown` (decyzja właściciela otwarta).
* **Utracone strefy (`real-017`–`025`):** po południu stan się utrzymywał (9 z 9 punktów zwraca ten sam błąd; `062`–`064` pustą stronę; działka kontrolna `035` zwraca akt). Wysyłamy jedną warstwę `plany_granice`, obecną i `queryable` w bieżącym GetCapabilities; ta sama odpowiedź przychodzi dla `wektor-str`, `text/plain`, GML i WMS 1.3.0. To błąd usługi za KIMPZP, nie nasza lista warstw; obejścia po naszej stronie nie ma, kodu zapytań nie zmieniano. 24 zapytania na żywo.
* **`real-014`:** w porannym przebiegu kanał Rejestru Urbanistycznego był niedostępny (`MPZP_RU_TRANSPORT_ERROR`), więc jedynym aktem był wskazany przez KIMPZP i jego dokument dał kandydata `MU9.9`. W drugim przebiegu RU odpowiedział: dwa akty, akt z KIMPZP oznaczony jako zastąpiony przez uchylenie, więc kandydata z jego dokumentu nie ma. Różnica wynika z dostępności RU, nie z kodu.
* **Rejestr awarii:** nie zmieniano. Buduje go skrypt z przebiegów tygodniowego live smoke; przebiegi pomiarowe korpusu nie są jego wejściem. Po zmianie klasyfikacji kolejny smoke zapisze `KIMPZP_SERVICE_ERROR`.
* **Drogi:** `ST_DWithin` pełnego obrysu (4443 wierzchołki) przeciw ok. 1600 osiom z prostokąta otaczającego kosztował ok. 0,9 s z ok. 1,0 s zapytania na nieobciążonej maszynie (w przebiegu ponad 3 s). Dodano odsiew po częściach obrysu (ADR-025); ta działka: ok. 1,0 s → 0,10 s (promień 25 m), 1,26 s → 0,30 s (500 m). Limit 3000 ms i wyniki bez zmian: 210 porównań (43 działki rzeczywiste i syntetyczne, 5 promieni, dane BDOT10k 3262, 2461, 2211) identycznych ze starym zapytaniem. W skrajnie gęstym przypadku syntetycznym (ok. 7900 osi w promieniu 500 m) zapytanie jest wolniejsze (1,2 → 1,7 s), nadal w limicie; ten promień jest pytany tylko, gdy w 250 m nie ma drogi.
* **Niezweryfikowane:** przyczyna błędu po stronie usług powiatów 2816 i 0221 i czy minie; pełna analiza `real-041` na żywych usługach; zapytanie o zabudowę dla tej działki trwa ok. 1,4 s (limit 5 s), nie zmieniano go.

## 2026-12-24 — Awaria Rejestru Urbanistycznego nie przedstawia planu jako obowiązującego (t412, issue 359)

* **Przed zmianą (przypadek `real-014`, przebieg z `MPZP_RU_TRANSPORT_ERROR`):** stan „Ustalono akt MPZP”, akt „obowiązuje na działce”, „Dokument i symbol strefy ustalone”, strefa z 12 parametrami. O awarii mówiła tylko lista kanałów i kody przyczyn; żadne ostrzeżenie jej nie wymieniało, a w następnym przebiegu RU oznaczył ten akt jako zastąpiony.
* **Po zmianie:** kod `MPZP_RU_IN_FORCE_UNCONFIRMED` w stanie, aktach i ostrzeżeniach; etykieta i komunikat stanu, zastrzeżenie przy akcie, wyborze dokumentu, strefie, akcie z KIMPZP i w podsumowaniu (UI i PDF). Dane i reguła pierwszeństwa bez zmian (ADR-020, aneks). Odpowiedź RU bez aktu dla działki zachowuje się jak dotąd.
* **Zakres „awarii”:** także odpowiedź niepełna (`MPZP_RU_PARTIAL_RESPONSE`, np. uszkodzony rekord) i błąd pobrania dokumentów, bo uchylenia mogły nie zostać odczytane.
* **Pamięć podręczna:** pola odpowiedzi bez zmian, `RESULT_CONTRACT_VERSION` bez zmian; zapisy sprzed zmiany nie mają zastrzeżenia do końca zwykłego wieku cache. Osobnej krótkiej ścieżki dla awarii źródła nie ma: wynik `partial` żyje 15 minut, `complete` 7 dni (`force_refresh` omija cache), a strefa z dokumentu przy awarii RU może dać `complete`.
* **Otwarte dla właściciela:** czy przy tym kodzie sekcja MPZP ma nie być „sprawdzona” (wtedy wynik jest `partial` i działa istniejące 15 minut); czy podnieść wersję kontraktu, by unieważnić wcześniejsze zapisy; czy wektor stref bez żadnego aktu przy awarii RU ma mieć to samo zastrzeżenie (obecnie ma).

## 2026-12-25 — BDOT10k przy granicy powiatów (t414, issue 359)

* Droga, zabudowa, linie, podstacje, pokrycie terenu z lasem i cmentarze korzystają ze wszystkich aktywnych wydań w zasięgu zapytania; bez podwójnego liczenia; `releases` w API, UI i PDF (ADR-025, aneks 2026-12-25).
* Działka z obszarem wyszukiwania w jednym powiecie: wyniki identyczne ze starym kodem (150 działek na paczkach testowych i 600 na danych syntetycznych).
* Sprawdzone na rzeczywistej paczce 1418 razem z fragmentem 1465 (19 punktów na wspólnej granicy), a 2026-12-27 na dwóch pełnych powiatach z oficjalnego źródła (1418 i 1417, działka `141801_5.0035.292/6`): przed importem sąsiada droga, zabudowa i linie miały pokrycie częściowe, a pokrycie terenu `no_coverage`; po imporcie wszystkie cztery sekcje mają pełne pokrycie, a udziały pokrycia terenu sumują się do 1,0 (działka i otoczenie).
* Znaleziony przy tej próbie błąd importera (nienaprawiony): paczka powiatu 2402 jest odrzucana, bo granica powiatu ma w `OT_ADJA_A` trzy obiekty, a `select_extent` wymaga dokładnie jednego.

## 2026-12-25 — Rzeźba terenu z rastra dla okien ponad 1 mln pikseli (t415, issue 359)

* **Zmiana:** okno ponad limit jednego zapytania WCS jest pobierane w częściach (limity pojedynczego zapytania bez zmian, najwyżej 2 naraz), składane na dysku i liczone pasami; wynik jest identyczny z liczonym z jednego rastra (testy na rastrach syntetycznych). Limity łączne: 10 mln pikseli okna, 24 części, 90 s. Brak którejkolwiek części = brak statystyk. Działki mieszczące się w jednym zapytaniu: bez zmian. Szczegóły: ADR-006, uzupełnienie 2026-12-25.
* **Raster w całości bez danych** (dwie działki powiatu hajnowskiego): luka pokrycia `DTM_PL-KRON86-NH_TIFF` po stronie źródła (EVRF2007 i REST mają tam wysokości); nie zmieniano zachowania. `docs/data_sources/nmt_contracts.md`, punkt 5.
* **Pamięć podręczna:** `RESULT_CONTRACT_VERSION` bez zmian (pola odpowiedzi te same), więc zapisane wyniki `RASTER_TOO_LARGE` wygasają dopiero po zwykłym wieku cache albo przy `force_refresh`.
* **Ponowienia i bok części (2026-12-27):** część po błędzie przejściowym (timeout, zerwanie, 5xx) jest ponawiana do 2 razy, najwyżej 4 razy na działkę, w ramach 90 s; 429 i pozostałe błędy bez ponowień. Bok części 700 px (z pomiarów; 500 px przekraczałby limit 24 części dla dwóch działek korpusu).
* **Na żywej usłudze:** okna 1,11 / 3,43 / 7,94 mln pikseli — `available` w 11,7 / 30,6 / 44,6 s (4 / 9 / 20 części, jedno ponowienie). Usługa bywa niestabilna; przy części ok. 8 s okno 20 części nie zmieści się w 90 s.
* **Sprawdzone:** testy terenu, NMT, architektury, długich geometrii, raportu i ustawień, `ruff`, baza mypy, `evidence_pack.py verify --strict`, skan sekretów. Syntetyczny raster: okno 8,0 mln pikseli — 14 s czasu procesora, szczyt pamięci 294 MB (bez pobierania).
* **Niezweryfikowane w tym zadaniu:** pełny zestaw backendu i E2E (do wykonania po scaleniu); pozostałe 7 działek korpusu z oknem ponad limit na żywej usłudze.

## 2026-12-27 — Powiaty z kilkuczęściową granicą w BDOT10k (t416, issue 359)

* Błąd z 2026-12-25 (paczka 2402 odrzucana z powodu trzech obiektów w `OT_ADJA_A`) jest naprawiony: rozłączne obiekty tej samej nazwy i wersji tworzą jeden zasięg `MultiPolygon`; zestaw niejednoznaczny nadal odrzuca paczkę (ADR-025, aneks 2026-12-27). Powiat z jednym obiektem działa bez zmian.
* Sprawdzone na oficjalnych paczkach w izolowanym projekcie: 2461, 2402, 2410, 2404, 1423 i 3203 importują się; zasięgi mają odpowiednio 1, 3, 2, 4, 4 i 1 część.
* Siedem działek korpusu w Bielsku-Białej przed i po imporcie 2402: droga, zabudowa i linie bez zmian; dla trzech (`246101_1.0004.737/26`, `.0004.741/132`, `.0056.110/1`) las w promieniu 5 km zmienił się z `no_coverage` na `available` (ok. 2414, 2444 i 2975 m). Import 2410 niczego tam nie zmienił.
* Według PRG wieloczęściową granicę ma 17 z 380 powiatów (oszacowanie, lista w aneksie). Nie importowano pozostałych.

## 2026-12-27 — Uchylenie częściowe nie usuwa planu z działki (t419, issue 359)

* **Przed zmianą:** `026201_1.0010.410_1` — `XLI/366/09` (98,26% działki) `superseded` przez `XV/151/11` (1,74%), więc wskazywany był tekst planu skrawka.
* **Po zmianie (`mpzp-act-precedence/1.2`, ADR-036 aneks):** uchylenie działa tylko w granicach aktu uchylającego. Oba akty są `complementary`, tekst nie jest wybierany automatycznie, kod `MPZP_ACT_REPEAL_PARTIAL`. Całe pokrycie nadal daje `superseded`; brak geometrii — `unresolved` z `MPZP_ACT_REPEAL_SCOPE_UNKNOWN`.
* **Kontrakt:** pola bez zmian, `MPZP_RESULT_SCHEMA_VERSION` 3.7 (zapisy 3.6 nie są trafieniem cache); udział aktu częściowo uchylonego nie zawiera obszaru następcy. `completeness.py` bez zmian.
* **Dowód:** tekst `XV/151/11` (Dz. Urz. Woj. Dolnośląskiego 2012 poz. 1690) nie zawiera klauzuli uchylającej. Zakresu skutku z art. 34 ust. 1 u.p.z.p. w odniesieniu do tej działki nie potwierdzono rysunkiem planu.
* **Korpus:** z zapisanych odpowiedzi (64 działki, 36 z aktami) zmienia się tylko ta jedna; na żywych usługach nie mierzono ponownie.
* **Sprawdzone:** testy celowane backendu (akty, pierwszeństwo, raport, kontrakt, cache, etykiety), `ruff`, baza mypy, frontend (lint, typy, testy, build). Pełny zestaw backendu i E2E do wykonania po scaleniu.

## 2026-12-27 — POG: częściowe pokrycie 0–2% działki (t418, issue 359)

* **Przyczyna:** luka w źródle. Dla `026401_1.0046.1124`, `221101_1.0002.1/6` i `326201_1.3005.24/1` granica samego aktu obejmuje 0,0%, 0,006% i 2,1% działki. Niezależny odczyt tych samych plików GML (SHA-256 równe artefaktom aplikacji) daje te same strefy i udziały co aplikacja; wewnątrz granicy aktu żadna część działki nie jest bez strefy.
* **Zmiana (tylko treść):** ostrzeżenie `POG_COVERAGE_PARTIAL`, „Co wiemy” (UI i PDF) i wniosek POG w raporcie podają udział stref i nazywają resztę nieustaloną. Logika, pola odpowiedzi i `RESULT_CONTRACT_VERSION` bez zmian; zapisy w cache mają stary tekst ostrzeżenia do wygaśnięcia.
* **Rejestr Urbanistyczny (`MPZP_RU_RECORD_UNREADABLE`):** serwer RU odrzuca jeden z 13 rekordów; to nie nasz kontrakt, zachowanie bez zmian (`docs/data_sources/ru_contracts.md`).
* **Otwarte dla właściciela:** gdy jedyne przecięcia działki to styki (Wrocław: 0,0002 m²), strefa nadal jest pokazywana jako dominująca (reguła AU-110 „nie odrzucaj jedynych danych”).

## 2026-12-27 — Tekst aktu dominującego, gdy drugi plan obejmuje tylko skrawek działki (t420, issue 359)

* **Reguła `mpzp-dominant-act/1.0`** (`mpzp-act-chain/1.1`, ADR-036 aneks, decyzja właściciela): przy aktach w rozłącznych częściach działki czytany jest tekst aktu obejmującego co najmniej 95% (próg roboczy, **do potwierdzenia**), tylko gdy znane są geometrie, status i zakres uchyleń, a RU odczytano w całości. Zastrzeżenie o reszcie działki i nazwa drugiego aktu są w API, ostrzeżeniu `MPZP_DOMINANT_ACT_PARTIAL_COVERAGE`, UI (wybór dokumentu, strefy, podsumowanie, porównanie), PDF i CSV analizy wsadowej. `MPZP_RESULT_SCHEMA_VERSION` 3.8, etykiety `2026-12-27.2`; `completeness.py` bez zmian.
* **Korpus (odtworzenie zapisanych odpowiedzi, 64 działki, 36 z aktami):** tekst wybierany dla dwóch: `026201_1.0010.410/1` (`XLI/366/09`, 98,26%, symbol `MU9.9`) i `161101_2.0073.457` (`XII/52/2011`, 95,51%, bez symbolu).
* **Na żywych usługach (Legnica):** wybór i zastrzeżenie działają, ale **parametrów `MU9.9` nie odczytano** — adres tekstu z RU (`/repository/<uuid>`) zwraca powłokę HTML aplikacji, a nie uchwałę (`ZONE_NOT_IN_DOCUMENT`), a KIMPZP nie podaje linku do tekstu. Istniejące ograniczenie toru dokumentu, niezmienione w tym zadaniu.
* **Skutek dla kompletności (właściciel zdecydował 2026-12-27: reguła bez zmian):** według niezmienionych reguł strefa z dokumentu — także bez odczytanych parametrów — daje sekcji MPZP stan `checked` zamiast `missing`, więc analiza, której brakowało tylko MPZP, staje się `complete`.
* **Sprawdzone:** testy celowane backendu, `ruff`, baza mypy, frontend (lint, typy, 1316 testów, build). Pełny zestaw backendu i E2E do wykonania po scaleniu.

## 2026-12-27 — Symbol strefy MPZP z usług planów Wrocławia i Poznania (t422)

* **Zmiana (ADR-076):** dla gmin 026401 i 306401 symbol strefy jest czytany z WFS miasta (udział z przecięcia wielokąta działki); gdy numer uchwały planu z usługi jest numerem aktu z RU/KIMPZP, parametry czyta istniejący tor dokumentu. W innym przypadku symbol jest tylko informacją z zastrzeżeniem. Wynik: `mpzp_status.municipal_symbols`, UI, PDF (tabela 3.9), CSV (`mpzp_municipal_symbols`). `MPZP_RESULT_SCHEMA_VERSION` 3.9, bez migracji. Wyłącznik `MUNICIPAL_ZONE_SYMBOLS_ENABLED`.
* **Na żywo (działki korpusu):** Poznań 3/3 — plan zgodny, parametry odczytane (wybrane wartości porównano z uchwałami; błędy parsera poprawiono w wersji 3.4). Wrocław: `026401_1.0051.46` plan zgodny (`WS`), ale link z RU zwraca HTML, więc parametrów brak; dwie pozostałe działki bez wydzieleń i aktu.
* **Do decyzji właściciela:** punkty „Do potwierdzenia” w ADR-076.
* **Sprawdzone:** testy celowane backendu, `ruff`, baza mypy, frontend (lint, typy, testy, build). Pełny zestaw backendu i E2E niewykonane.

## 2026-12-27 — Tekst uchwały, gdy `lacze` wskazuje repozytorium RU (t423, ADR-077)

* Z kilku `lacze` wybierany jest plik PDF przed stroną `/repository/<uuid>`; sama strona repozytorium jest pobierana z publicznego API repozytorium RU
  (bez logowania) z kontrolą numeru uchwały. Strona aplikacji RU nie jest czytana jako tekst.
* Sprawdzone na żywo (działka `026201_1.0010.410/1`): kandydat `ready`, XLI/366/09, parametry MU9.9 odczytane. Jakość odczytu do poprawy:
  `setback_m` 1,5 m pochodzi z ustalenia o stacjach transformatorowych, nie z linii zabudowy; jedna wartość przeznaczenia jest urwana
  (`ZONE_SECTION_AMBIGUOUS`). To zachowanie parsera, niezmieniane w tym zadaniu.
* **Nie zweryfikowano:** pełnej analizy przez API/UI z bazą; dokumentu dostępnego wyłącznie w repozytorium i uchwalającego (w korpusie takiego nie ma);
  zgody na automatyczne korzystanie z API repozytorium.

## 2026-12-28 — Repozytorium RU domyślnie wyłączone i parser MPZP 3.4 (t423)

* Pobieranie z nieudokumentowanego API repozytorium RU ma wyłącznik `RU_REPOSITORY_DOWNLOAD_ENABLED` (domyślnie `false`, ADR-077); zastępuje
  opis domyślnego zachowania z sekcji 2026-12-27.
* Parser `mpzp-parser/3.4-det` (`MPZP_RESULT_SCHEMA_VERSION` 3.9, `quantity-engine/1.1`, `descriptive/3`): odległość urządzeń i sieci nie jest
  odsunięciem zabudowy; definicja ze słowniczka nie jest przeznaczeniem; przeznaczenie czytane przez przełamania wierszy; załącznik
  z rozstrzygnięciem o uwagach nie jest czytany; jednostka parkingowa wynika z podstawy wskaźnika; z listy `- X% na terenach: …` obowiązuje
  tylko pozycja wymieniająca strefę; przy niepewnym wyborze sekcji każda wartość wymaga weryfikacji.
* Bramki parsera: ewaluacja, korpus żywy, lejek działek, fixtures LLM bez zmiany metryk; zapis trybów zamrożony na nowo (wersja, oznaczenia
  weryfikacji, jednostka parkingowa w `torun_bielawy`); artefakt kalibracji różni się tylko wersjami.
* Sprawdzone na żywo (`026201_1.0010.410/1`): `MU9.9` — biologicznie czynna 15%, przeznaczenie podstawowe i uzupełniające w całości, bez
  odsunięcia 1,5 m; wszystkie wartości z oznaczeniem weryfikacji.
* **Nie zrobione:** wskaźniki z rozdziału o ładzie przestrzennym tej uchwały (np. intensywność 1,0) nadal nie są czytane (tryb `legacy` bierze
  tylko strony z symbolem strefy). Pełny zestaw backendu i E2E do wykonania po scaleniu.

## 2026-12-28 — szybsze testy backendu i krok odtwarzalności w CI

- Pokrycie: `[tool.coverage.run] core = "sysmon"` (Python 3.13, coverage 7.16.2). Pomiar linii bez gałęzi i kontekstów;
  na próbie 8 plików (169 testów) zbiór pominiętych linii jest taki sam jak z tracerem C (różnica jednej zależnej od
  wątków linii w pierwszym przebiegu, zero w drugim). Próg 80% bez zmian.
- Macierz wstrzykiwania awarii: prawdziwy PDF powstaje dla jednej komórki na źródło (`kiut_preview` ma dwie) i dla
  raportów odniesienia; pozostałe komórki sprawdzają te same reguły na HTML, który zasila PDF (ten sam endpoint,
  podmieniony tylko `_html_to_pdf`). Pomiar lokalny całego pliku: 4037 s / 3233 s CPU -> 1211 s / 1074 s CPU
  (maszyna mocno obciążona). Zamrożonych `results.json`/`results.csv` nie regenerowano.
- CI: krok eksperymentu odtwarzalności ma `set -o pipefail` — wcześniej kod wyjścia potoku pochodził z `tee`.

## 2026-12-28 — równoległe testy backendu (pytest-xdist)

- Nowa zależność deweloperska `pytest-xdist` (z `execnet`), zaakceptowana przez właściciela; obraz `runtime` jej nie zawiera.
- CI uruchamia te same testy w 4 procesach (`PYTEST_WORKERS`, `--dist loadfile`); próg pokrycia 80% i `-m 'not docker_cli'` bez zmian.
  Bez `-n` zachowanie jak dotąd.
- `backend/tests/xdist_support.py`: baza-szablon (klon `template_postgis` + migracje) i jej klon na proces, usuwane po przebiegu;
  własne katalogi kafli, artefaktów importu i stanu LLM. Jednostką podziału jest plik, macierz awarii dzieli się po źródle,
  testy czasowe tworzą jedną grupę, długie pliki są zlecane na początku. Przebieg zawodzi, gdy zebrany test nie dostał raportu.
- `test_singleflight` liczy blokady tylko bieżącej bazy; `FAILURE_INJECTION_OUT` z `-n` jest odrzucane (wyniki byłyby częściowe).
- **Sprawdzone:** zbiory identyfikatorów zebranych szeregowo i rozdanych 4 procesom są identyczne (bez wykonywania testów);
  na próbie 816 testów `-n 4`: 816 passed, braki pokrycia tych samych plików (różnica 4 linii pokrytych tylko równolegle).
  Czasy lokalne (maszyna mocno obciążona, baza emulowana): szeregowo 2419 s, `-n 2` 1084 s, `-n 4` 977 s.
- **Nie wyjaśnione:** w jednym przebiegu `-n 2` proces serwera PostgreSQL (emulowany amd64) zakończył się kodem 2 bez komunikatu;
  odzyskiwanie bazy dało 31 błędów przygotowania testów. Przy `-n 4` się nie powtórzyło. Przejście bazy w odzyskiwanie
  zdarzyło się też tej samej nocy lokalnie bez `-n` (`cbafe5f`), a w CI (natywny amd64) nie wystąpiło. W przebiegu szeregowym raz przekroczony
  `lock_timeout` 10 s w `test_document_concurrency` pod obciążeniem maszyny.
- Drugi przebieg `-n 2` nie został dokończony: lokalny demon Dockera przestał odpowiadać (load average ponad 100).
  `ruff`, baza mypy i testy CI/łańcucha dostaw/dowodów/struktury repozytorium (204) uruchomiono na hoście w środowisku z lockfile,
  nie w obrazie `test`.
- **Pełny zestaw w 4 procesach (lokalnie):** 1105 s, 8853 testy z raportem, pokrycie 95%. Pierwszy przebieg wykrył 6 błędów zależnych od
  kolejności i obciążenia: odniesienie macierzy awarii korzystało z wyniku KIUT zapamiętanego przez poprzedni test (teraz pamięci są
  czyszczone przed jego obliczeniem), a test pobierania POG mierzył czas przy obciążonym procesorze (teraz odniesieniem jest czas samej
  sieci, próg 60% bez zmian). Komunikat macierzy podaje, które sekcje różnią się od odniesienia.
- **Pierwszy przebieg w CI (`3239171`):** 838 s samych testów i 1 błąd na 8853: `alembic/env.py` wyłączał istniejące loggery procesu, więc po teście
  migracji dziennik `uvicorn.access` był pusty (token nie wyciekł). Migracje już ich nie wyłączają, a testy maskowania wymagają niepustego wpisu.
- **Klucz dostawcy podkładu w logach:** `httpx` loguje pełny adres żądania. Handler aplikacji redaguje typowe nazwy parametrów, ale nie klucz w ścieżce
  adresu; loggery klienta dostają teraz filtr konkretnej wartości klucza (`hide_secret_in_http_client_logs`). Domyślny podkład OSM nie ma klucza.
- Decyzja bez ADR (narzędzie testowe, bez wpływu na architekturę).

## 2026-12-28 — adres `baw.um.wroc.pl` (uchwały Wrocławia): bez odczytu; strona bez treści to dokument niedostępny

- Sprawdzenie dla `026401_1.0051.46` (plan `XIX/398/11`): dokument formalny w RU ma jedno `lacze`,
  `https://baw.um.wroc.pl/UrzadMiastaWroclawia/document/11524/`.
- `baw.um.wroc.pl` to aplikacja działająca w przeglądarce: adresy dwóch dokumentów i `/robots.txt` zwracają tę samą powłokę
  HTML (78 683 bajty, `text/html`) bez treści uchwały i bez linku do pliku (po oczyszczeniu 39 znaków tekstu, 0 odnośników).
  Plik można wskazać tylko przez wykonanie skryptów albo nieudokumentowane API, więc odczytu nie zaimplementowano.
  Regulaminu pobierania automatycznego nie znaleziono.
- Inne kanały: WFS planów Wrocławia (`obowiazujace_plany_miejscowe`) nie ma pola z linkiem; szukanie po numerze (ADR-070) nie
  daje innego adresu niż `lacze`; dziennik urzędowy pozostaje niewykonywany (brak zgody wydawców).
- `bip.um.wroc.pl/robots.txt` zabrania automatom ścieżek `/*download*` i `/*pdf*`, więc załączniki BIP nie są kanałem do
  automatycznego pobierania. Przy sprawdzeniu wysłano jedno żądanie nagłówków pod taką ścieżkę (przekierowania nie śledzono,
  pliku nie pobrano).
- **Poprawka (ten sam dzień):** strona HTML bez treści dokumentu nie jest już tekstem uchwały. Reguła
  (`is_page_without_document_text`): brak widocznego tekstu albo zewnętrzne skrypty, mniej niż 200 znaków i żadnego „§”
  (bez `script`, `style`, `noscript`, `template`, `title`); link do pliku ma pierwszeństwo. Wynik: `MPZP_DOCUMENT_UNAVAILABLE`
  z powodem i adresem (UI, PDF), parser nie jest wołany. Kontrakt, kody i `completeness/1.8` bez zmian.
- Skutek dla takiej działki (sprawdzone w teście): wcześniej parser zwracał pustą strefę z podanym symbolem i kompletność
  liczyła MPZP jako sprawdzone (`document_candidate`); teraz stref nie ma, MPZP to brak (`missing`). Przy sprawdzonym POG
  relacja MPZP–POG przestaje wtedy być „poza zakresem” i też jest brakiem (wynika z istniejących reguł).
- Zapisane analizy nie są przeliczane (z pamięci wyników mogą wracać do wygaśnięcia; `force_refresh` daje nowy wynik).
  Strona przypięta przy wstrzymaniu nie jest parsowana przy wznowieniu. Wersja w indeksie aktów (domyślnie wyłączonym)
  utworzona z powłoki nie jest wykrywana; kolejne sprawdzenie zapisze nieudane pobranie i zostawi wersję.
- **Ograniczenie:** powłoka z co najmniej 200 znakami napisów albo bez zewnętrznego skryptu (i z jakimkolwiek tekstem)
  przechodzi jak dotąd.

## Stronicowanie obciętych odpowiedzi usług geologicznych (2026-12-28)

- **Geologia (`pig_geology_rest`):** odpowiedź z `exceededTransferLimit` nie kończy już części błędem, tylko uruchamia pobranie
  `returnIdsOnly` i stron po `OBJECTID` (`resultOffset`, `resultRecordCount`). Wynik jest przyjmowany, gdy strony dają dokładnie listę
  identyfikatorów bez powtórzeń. Limity na warstwę: `GEOLOGY_MAX_PAGES=5`, `GEOLOGY_MAX_RECORDS=5000`,
  `GEOLOGY_PAGING_TIMEOUT_SECONDS=30`, łącznie bajtów czterokrotność `GEOLOGY_MAX_RESPONSE_BYTES`. Nowe przyczyny:
  `GEOLOGY_PAGING_LIMIT_EXCEEDED`, `GEOLOGY_PAGING_INCONSISTENT`; błąd na dalszej stronie daje dotychczasowe kody usługi.
  Odpowiedź jednostronicowa ma te same żądania, skrót i wynik co wcześniej; kształt wyniku się nie zmienił (bez nowej wersji).
- **Sprawdzone na żywo (17 żądań):** CBDH, CBDG, PmgiP300K 4 i `sopo_stan` deklarują `supportsPagination` i `supportsOrderBy`,
  `maxRecordCount` 1000. CBDG, obwiednia 10×10 km w Katowicach: 2409 rekordów w 3 stronach, bez powtórzeń i luk, powtórzona strona
  identyczna. CBDH: jedna strona z przesunięciem zgodna z listą identyfikatorów; PmgiP300K: jedna strona z przesunięciem.
- **SOPO bez zmian:** `identify` nie ma przesunięcia, a `query` usługi `sopo_obszary` nadal odpowiada HTTP 400, więc obcięta
  odpowiedź kończy się `SOPO_RESPONSE_TRUNCATED`. `sopo_stan` (491 gmin) mieści się w limicie 1000.
- **Nie sprawdzone:** stronicowanie na żywo przez adapter aplikacji (testy używają usługi syntetycznej).
- Zapisane w pamięci analiz wyniki z `GEOLOGY_RESPONSE_TRUNCATED` są używane do upływu `ANALYSIS_CACHE_MAX_AGE_DAYS` (albo do
  wymuszonego odświeżenia).

## 2026-12-28 — zapisy opisowe podane dla innych stref (parser MPZP 3.5, t427)

- Parser `mpzp-parser/3.5-det` (bloki `3.5-det+scope.6`), silnik opisowy `descriptive/4`. Silnik ilości (`quantity-engine/1.1`) daje te same
  wartości liczbowe (przebudowana tylko wspólna reguła dopasowania strefy). `MPZP_RESULT_SCHEMA_VERSION` bez zmian (3.9): wersja parsera
  jest częścią sygnatury pamięci podręcznej.
- Dach, zakaz, dopuszczenie, parkowanie, ochrona środowiska, przeznaczenie i limit handlu podane jednoznacznie dla innych stref nie trafiają
  do wyniku strefy (lista przed albo za wartością, w nagłówku, przedziały, „pozostałe tereny”), w obu trybach (`legacy` i `v3`).
- Przy wątpliwym zapisie (przecinek między wartością a listą, teren jako sąsiad, dojazd albo wyjątek, symbol bez czytelnej listy, symbol
  jednoliterowy albo złożony) wartość zostaje z `manual_review_required`.
- Zbiór adnotowany (21 próbek): wartości, precision i recall bez zmian (legacy 1,000 / 0,832; v3 1,000 / 1,000). Zbiór realnych uchwał
  (41 stref): recall oczekiwanych parametrów bez zmian (legacy 0,8091; v3 0,9727), zwrócone parametry legacy 506 → 492, v3 342 → 340.
  Usunięte ustalenia sprawdzono z tekstem: pochodziły z punktów dla innych stref.
- **Ograniczenie:** w trybie `legacy` strefa 7U (Pisz) nie ma już rodzaju dachu, a 3MW dachu dwuspadowego. Jej własny punkt je wymienia, ale
  nie wchodzi w fragmenty wybrane przez ten tryb; wcześniej wartości pochodziły z punktów innych stref. Tryb `v3` je zachowuje.
- **Nie sprawdzone:** uchwała z Poznania z 35MN (nie ma jej w repozytorium); testy używają własnych zdań. Zapis „dach: a) płaski” (bez słowa
  „dach” przy rodzaju) nadal nie jest rozpoznawany.

## 2026-12-28 — przyczyna braku odpowiedzi KIMPZP (t430)

- Nowe kody obok dotychczasowych: `KIMPZP_NATIONAL_SERVICE_ERROR` (usługa krajowa nie odpowiedziała: czas, sieć, HTTP, limit
  rozmiaru) i `KIMPZP_MUNICIPAL_SERVICE_ERROR` (błąd usługi gminnej w segmencie za `<hr/>`). Błąd bez separatora zostaje przy samym
  `KIMPZP_SERVICE_ERROR` i komunikacie, że strony nie da się ustalić.
- Komunikaty ostrzeżeń, karta aktów KIMPZP w interfejsie i Tabela 3.5 raportu mówią, która strona zawiodła i co zrobić. Nazwa usługi
  gminnej w ostrzeżeniu to tylko nazwa serwera z adresu DTD błędu albo gmina z „brak wyniku” usługi zbiorczej (oczyszczone, do 60 znaków).
- Ostrzeżenie o nieudanym zapytaniu nie zawiera już treści wyjątku, w której był pełny adres zapytania ze współrzędnymi działki.
- Częściowy błąd bez wskazanego aktu nie twierdzi już, że nie odpowiedział żaden punkt. Nierozpoznana albo pusta odpowiedź obok
  znalezionego aktu dostaje teraz kod i ostrzeżenie o możliwie niepełnej liście (wcześniej żadnego śladu).
- Stany MPZP, ich komunikaty, kontrakt API i `completeness/1.8` bez zmian; `MPZP_RESULT_SCHEMA_VERSION` 3.9. Zapisane analizy nie są
  przeliczane i zachowują dawne komunikaty (także te z adresem zapytania).
- **Do decyzji:** analiza z awarią KIMPZP zwykle ma status `partial` (pamięć 15 min), ale gdy MPZP ustalono z aktu z Rejestru
  Urbanistycznego, może wyjść `complete` i zostać w pamięci 7 dni. Propozycja: krótki czas dla wyników z kanałem KIMPZP
  `unavailable` albo z kodem częściowego błędu; czasów nie zmieniono.
- Rejestr awarii (`kimpzp_outage_register.py`) nie przypisuje już gminie awarii samej usługi krajowej: taka działka nie zmienia
  licznika gminy (nie jest awarią ani udanym odczytem). Sprawdzone wyłącznie na syntetycznych i zamrożonych odpowiedziach, bez zapytań na żywo.

## 2026-12-28 — wartości liczbowe dla list stref łączonych spójnikiem (parser MPZP 3.6, t429)

- Parser `mpzp-parser/3.6-det` (bloki `3.6-det+scope.6`), `quantity-engine/1.2`, `descriptive/5`. `MPZP_RESULT_SCHEMA_VERSION` bez zmian (3.9).
- W „dla terenu 22MN i terenu 35MN … 9 m” wartość liczbową dostaje też 35MN (również „oraz terenów”, „a także terenu”, przecinek
  i „terenu”, „i dla terenu”, lista za wartością). Listę czyta ten sam kod co przy zapisach opisowych (`_join_list`). Przy
  „odpowiednio” lista nie jest dopinana: nie wiadomo, która liczba należy do dopisanej strefy.
- Na zbiorze adnotowanym, zbiorze realnych uchwał i próbkach regresji nie zmieniła się żadna wartość (w zamrożonym zapisie trybów
  tylko wersja parsera). Żaden z tych dokumentów nie pokazuje więc skutku poprawki; sprawdzają go zdania testowe.
- Zbiory: legacy precision 1,000, recall 0,832, realne uchwały 0,8091; v3 1,000 / 1,000, realne uchwały 0,9727 (przed i po).

### Tryb `legacy` gubi dalsze części sekcji strefy — nie naprawiono

- Pomiar: tekst sekcji strefy (według bloków `v3`) częściowo poza wybranymi fragmentami ma 16 z 45 stref zbioru adnotowanego
  i 15 z 34 stref realnych uchwał, które mają taką sekcję. Wartości obecne w `v3`, a nieobecne w `legacy`: 96 (15 stref) i 58 (12 stref).
- Próba: dołączenie dalszych segmentów tego samego paragrafu w granicach bloku `v3`. Recall legacy 0,832 → 0,952 i 0,809 → 0,900, ale:
  Kraków Bieńczyce MW.2, MW.7 i U.9 dostały wartości z wierszy innych stref („dla MW.14:” bez słowa „teren” nie jest listą stref,
  a blok obejmuje cały paragraf); cztery istniejące wartości strefy 7U (Pisz) dostały błędną stronę (strona dowodu w `legacy` jest
  szukana po tekście, a zdania się powtarzają). Zmiany nie wprowadzono.
- Wariant z odmową przy wierszu innej strefy („SYMBOL:”) daje ten sam recall bez wartości Krakowa, ale nie obejmuje strefy 7U i 3MW
  (Pisz) i pogarsza zgodność źródła (0,838 → 0,793); też go nie wprowadzono.
- **Błąd istniejący wcześniej (w obu trybach):** w tej uchwale Krakowa strefy MW.* i U.* dostają wartości wszystkich wierszy
  „dla SYMBOL:” jako sprzeczne (np. MW.2: 38 m z wiersza MW.1).

## 2026-12-28 — wiersze zaadresowane samym symbolem (parser MPZP 3.7, t431)

- Parser `mpzp-parser/3.7-det` (bloki `3.7-det+scope.6`), `quantity-engine/1.3`, `descriptive/6`. W artefakcie kalibracji zmieniły
  się tylko napisy wersji; progi, wagi, liczności i skrót danych są takie jak dla 3.6. `MPZP_RESULT_SCHEMA_VERSION` bez zmian (3.9).
- Wiersz zaadresowany samym symbolem („dla MW.14: 18 m”, „MW.2, MW.3: …”) jest listą stref, także w podpunktach pod nim. Symbolem
  jest tylko zapis o tej samej budowie co symbol szukany. Przy wątpliwym adresie wartość zostaje z `manual_review_required`,
  ale taka wątpliwość nie przywraca wartości, którą bez tego wiersza przypisano innym strefom.
- Kraków Bieńczyce, 57 stref MW i U względem wierszy uchwały: `v3` 0 → 57 stref z dokładnie swoimi wartościami (cudzych 570 → 0);
  `legacy` 0 → 53 (cudzych 425 → 0).
- Przegląd wszystkich symboli wszystkich dokumentów zbiorów: wartości zmieniły się tylko w tej uchwale Krakowa (same usunięcia).
- Zbiory: `legacy` precision 1,000, recall 0,832, realne uchwały 0,8091; `v3` 1,000 / 1,000, 0,9727 (przed i po).
- **Koszt w `legacy`:** MW.8 traci swoje 21 m. Wiersz „b) … 21 m” stoi na następnej stronie, której `legacy` nie czyta; wartość
  pojawiała się wcześniej tylko z wiersza innej strefy. `v3` ją zwraca.
- Czytanie dalszych części sekcji strefy w `legacy` wymagało przeliczenia kalibracji i decyzji właściciela o progu
  (ADR-053, ADR-013); włączone w 3.8, sekcja niżej.

## 2026-12-28 — dalsze części sekcji strefy w trybie `legacy` (parser MPZP 3.8, t431, włączone decyzją właściciela)

- Parser `mpzp-parser/3.8-det` (bloki `3.8-det+scope.6`). Tryb `legacy` dołącza dalsze segmenty własnej sekcji strefy
  (`mpzp_parser_continuation`, `domain/continuation_scope`): tylko w bloku strefy, bez nowego „§”, za własnym adresem i przed
  cudzym; bez dołączania, gdy plan ma symbole różniące się samą wielkością liter. Stronę dowodu daje położenie dopasowania,
  nie wyszukiwanie cytatu. Tryb domyślny bez zmian (`legacy`).
- Zbiór adnotowany, `legacy`: precision 1,000 (bez zmian), recall 0,832 → 0,932; `source_consistent` 0,838 → 0,791, bo nowe
  powtórzenia tych samych wartości stoją na innych stronach własnej sekcji niż zapisana w adnotacji (Krzemieniewo, Szczytno).
  Realne uchwały, `legacy`: recall 0,8091 → 0,9091. `v3` bez zmian. Kraków Bieńczyce w `legacy`: 57 z 57 stref.
- Kalibracja przeliczona: próg `high` 0,93255 → 0,93376; zbiór `final` ECE 0,0358 → 0,0406, Brier 0,0089 → 0,0087.
  Nowy próg zatwierdził właściciel 2026-12-28.
- Skutek progu: jedna wartość liczbowa zmienia pasmo. Czarny Bór 1MN, `roof_angle_min_deg` 35° w torze indeksu spada do `low`
  i trafia do kolejki przeglądu, w analizie bez indeksu zostaje `high`. Testy indeksu i przeglądu wymieniają ją wprost.
- **Błąd istniejący wcześniej:** wybór segmentów nie rozróżnia wielkości liter, więc w Piszu 5MNu i 12MNU dostają w `legacy`
  także wartości drugiej grupy stref (MNu / MNU). Nie naprawiono w 3.8; naprawione w 3.9 (sekcja niżej).

## 2026-12-28 — data wykazu RU przy stanie „brak aktu POG”

- Sprawdzenie gminy (`GET /api/v1/coverage/pog/commune/{terc}`), panel pokrycia i legenda mapy pokrycia podają dzień wykazu
  Rejestru Urbanistycznego (strefa Europe/Warsaw): „W wykazie … z dnia DD.MM.RRRR nie ma planu ogólnego tej gminy. Nie dowodzi
  to, że gmina go nie uchwaliła.” Bez znanej daty zdanie jest bez daty.
- Poprawiony błąd: niekompletna synchronizacja przesuwała `last_seen_at`, więc wykaz uchodził za świeży. Teraz `no_act_in_ru`
  i `catalog_fresh` wymagają, żeby ostatnia synchronizacja była kompletna (`import_runs.checkpoint.catalog.complete`, zapisywane
  od razu po synchronizacji; dla starszych przebiegów `stats.catalog.complete`). Kompletność nieznana to `unknown`.
- Bez zmian: kontrakt API, wersje schematów, migracje, `completeness/1.8`. Wynik analizy działki nie zawiera stanu „brak aktu w
  wykazie RU”, więc PDF i zapisane analizy się nie zmieniają.

## 2026-12-28 — krótki czas pamięci wyniku przy awarii KIMPZP (t432, ADR-078)

- Wynik `complete` z kodem błędu KIMPZP (krajowego, gminnego, także częściowego) w `mpzp_discovery.reason_codes` jest
  w pamięci podręcznej 15 minut zamiast 7 dni. Status, `completeness/1.8`, parser i kontrakt API bez zmian; bez nowych ustawień.
- Zapisane analizy: reguła działa przy odczycie, więc starsze zapisy z tymi kodami i tą samą sygnaturą przestają być
  trafieniem 15 minut po `analyzed_at`. Danych nie migrowano; zapis nadal jest dostępny po identyfikatorze analizy.
- Nadal 7 dni przy `complete`: awaria Rejestru Urbanistycznego, usługi planów miasta (ADR-076), szukania uchwały albo
  pobrania dokumentu (gdy strefy są z innego źródła) oraz sekcji poza macierzą kompletności (zabytki, linie
  energetyczne, KIUT, konteksty opcjonalne). Do decyzji właściciela.

## 2026-12-28 — symbole różniące się tylko wielkością liter (parser MPZP 3.9)

- Parser `mpzp-parser/3.9-det` (bloki `3.9-det+scope.6`). Przyczyna: wybór segmentów, zakresy symboli i porównania list
  stref nie rozróżniały wielkości liter.
- Reguła: gdy dokument (albo lista żądanych stref) ma dla tych samych liter różne wielkości (`MNu` i `MNU`, `MWu` i `MWU`),
  dla tej rodziny każde dopasowanie jest dokładne (`shared/zone_symbol.case_sensitive_families`). Żądana postać, której
  dokument nie ma, nie dostaje wartości (`ZONE_SYMBOL_AMBIGUOUS`). W pozostałych dokumentach tolerancja bez zmian
  (mapa `mn`, uchwała `MN`). Obejmuje tryby `legacy` i `v3`; nie obejmuje weryfikacji kandydatów modelu (`hybrid`).
- Zniesiona blokada dołączania dalszych części sekcji przy takich symbolach (3.8): przy dokładnym dopasowaniu dołącza
  w Piszu wartości z własnych punktów (np. 13MNu–29MNu), a w Krakowie całą sekcję Uk.8.
- Zbiory: `legacy` precision 1,000, recall 0,932 (bez zmian), realne uchwały 0,9091 → 0,9182; `v3` 1,000 / 1,000,
  0,9727 (bez zmian). Kalibracja: te same dane, progi i wagi; w artefakcie i zamrożonym zapisie trybów zmieniły się tylko
  wersje parsera.
- **Koszt:** literówka w wielkości liter w uchwale też rozdziela symbole. Kraków: „UK.8” obok „Uk.8” i „Zpz.21” obok
  „ZPz.21” — zapis z literówką przestaje dostawać ustalenia właściwej strefy, a symbol z mapy pisany inaczej niż w uchwale
  (np. `ZPZ.21`) nie dostaje w takim dokumencie żadnych wartości z tej rodziny.
- **Nie naprawione (błędy wcześniejsze, niezależne od wielkości liter, tryb `legacy`, Pisz):** 30MNu dostaje także 70 %,
  0,75 i 20 % z punktu 13MNu–29MNu, 3MWU 50 % z sąsiedniego punktu, a strefy z list ogólnych (§ o działkach) wszystkie
  trzy minimalne powierzchnie (400, 1000 i 15 m²). `v3` ich nie zwraca.

## 2026-12-29 — cudze wartości w trybie `legacy` i listy z powtórzonym przyimkiem (parser MPZP 3.10)

- Parser `mpzp-parser/3.10-det` (bloki `3.10-det+scope.6`), `quantity-engine/1.4`, `descriptive/7`; leksykon
  `quantity-lexicon/1.1` i `MPZP_RESULT_SCHEMA_VERSION` (3.9) bez zmian. W artefakcie kalibracji i zamrożonym zapisie
  trybów zmieniły się tylko wersje; progi, wagi, liczności i skrót danych są takie jak dla 3.9.
- Tiret `᠆` jest znacznikiem pozycji listy, a przedział przełamany po łączniku (`1PU-` / `6PU`) jest przedziałem. Pisz,
  § o działkach: każda strefa dostaje tylko swoją minimalną powierzchnię (15, 400 albo 1000 m²), nie wszystkie trzy.
  Kraków Kleparz w `legacy` odzyskuje zapisy z list przełamanych po łączniku (m.in. 15 m dla `KDD.*`).
- „dla terenu 22MN, dla terenu 35MN:” (także „na terenie X, na terenie Y”) to jedna lista, gdy przyimek się powtarza,
  po ostatnim członie jest dwukropek, myślnik, średnik, kropka, „ustala się” albo koniec pozycji, a przed pierwszym
  członem nie stoi wartość. Na zbiorach nie zmienia to żadnej wartości.
- Zbiory: `legacy` precision 1,000, recall 0,932, `source_consistent` 0,791, realne uchwały 0,9182; `v3` 1,000 / 1,000,
  0,9727 (wszystko bez zmian). `v3` zyskuje w Piszu 6 m dla 7MW i 8MW („dla pozostałych obiektów budowlanych”).

### Pozostałe ograniczenie

- Cudze wartości 30MNu, 3MWU i 7MWu w Piszu naprawiono w 3.11 (sekcja niżej).
- Wartości stref będących tylko punktem odniesienia naprawiono w 3.13 (sekcja niżej).

## 2026-12-29 — rodzaj dachu w podpunktach pod nagłówkiem (`descriptive/7`)

- Przyczyna: rodzaj dachu był czytany tylko tuż po słowie „dach” (`ROOF_GEOMETRY_PATTERN`), więc „dach: a) płaski, b) …”,
  „forma dachu: - płaski”, „geometria dachów: płaskie” i dalsze przymiotniki („dachy płaskie, jednospadowe”) nie dawały wartości.
- Reguła (`domain/roof_lists`, oba tryby): nagłówek mówi o dachu albo jego kształcie (nie o kolorze, pokryciu, lukarnach,
  elewacji); pozycja zaczyna się od rodzaju dachu (po ewentualnym adresacie i słowie „dach”); lista kończy się na pozycji innej
  treści, przy innym znaczniku albo przerwanej kolejności; pozycja z przeczeniem nic nie daje; strefy przypisuje ten sam kod
  co dotąd. W `legacy` fragment, który wymienia strefę wyłącznie jako dojazd albo drogę obsługi, nie daje jej wartości z listy.
- `descriptive/7`; wersja parsera i kalibracja bez zmian, zamrożony zapis trybów bez zmian.
- Przegląd stref wszystkich tekstów w repozytorium: zmieniły się tylko `roof_geometry` (wyłącznie dodane) w Górze Kalwarii,
  Piszu, Raszkowie i Warszawie Falenicy; w Piszu to „wielospadowe” z zapisu „dachy dwuspadowe i wielospadowe”.
- Zbiory: `legacy` precision 1,000, recall 0,932, realne uchwały 0,9182; `v3` 1,000 / 1,000, 0,9727 (przed i po).
- Przeczenie przy zapisie „dach + przymiotnik” (wcześniej „zakaz dachów płaskich” dawał `roof_geometry` „płaski”): rodzaj
  dachu jest pomijany, gdy zakaz albo wyłączenie dotyczy go w tym samym członie zdania, stoi za nim („… są zakazane”) albo
  w pozycji nadrzędnej zakończonej dwukropkiem. Zostaje, gdy zakaz dotyczy czegoś innego (reklam, blachy, lukarn; „na
  dachach płaskich”) albo innego członu; zakaz z wyjątkiem daje wartość do ręcznej weryfikacji. W razie wątpliwości wartości
  nie ma. Ustalenie `prohibition` bez zmian.
- Na tekstach w repozytorium żadna zwracana wartość nie zniknęła: jedyny zakazany zapis (Kraków Morelowa, „zakaz stosowania:
  dachów mansardowych”) nie trafiał do żadnej strefy.
- **Nie obsłużone:** kąt z zapisu o zakazanym dachu („zakaz dachów płaskich o kącie do 12°”) nadal jest zwracany jako kąt;
  „geometrię dachów: dopuszcza się dachy płaskie …, dwuspadowe” (dalsze przymiotniki po czasowniku) i „dachy łukowe” (spoza
  słownika).

## 2026-12-30 — czytanie sekcji strefy w kolejności dokumentu (parser MPZP 3.11)

- Parser `mpzp-parser/3.11-det` (bloki `3.11-det+scope.6`). Przyczyna: `legacy` sklejał tekst wybranych segmentów w kolejności
  rankingu i bez segmentów pośrednich, więc punkty z następnej strony traciły nagłówek z listą stref.
- Reguła: tekst jest czytany w kolejności dokumentu od początku „§”, a wartości pochodzą tylko z segmentów wybranych; ranking
  decyduje już tylko o tym, które z powtórzeń wartości jest dowodem.
- Naprawione w Piszu: 30MNu nie dostaje 70 %, 0,75 i 20 %, 3MWU 50 %, 7MWu 4 kondygnacji; poprawione też 22U–24U oraz
  2KR w Górze Kalwarii. W Krakowie MN.11 traci błędne intensywności 0,9 i 0,01.
- Kalibracja przeliczona, zatwierdzona przez właściciela 2026-12-30: próg `high` 0,93376 → 0,93265, próba 242 → 240 (błędy
  16 → 14); zbiór `final` ECE 0,0406 → 0,0387, Brier 0,0087 → 0,0083.
- Zbiory: `legacy` precision 1,000, recall 0,932 (bez zmian), `source_consistent` 0,791 → 0,797.
- **Koszt:** kąt dachu w 11 strefach (Bielsko-Biała, Krzemieniewo, Ostrów, Warszawa, Kraków Kleparz) ma pasmo `high` zamiast
  `low`, bo jego pewność (0,924 → 0,939) przekracza nowy próg. Te wartości nadal są oznaczone do ręcznej weryfikacji.

## 2026-12-30 — kąt z zakazu o dachu i strefy o symbolu jednoliterowym (parser MPZP 3.12)

- Parser `mpzp-parser/3.12-det` (bloki `3.12-det+scope.6`), `quantity-engine/1.5`.
- **Kąt dachu zakazanego** (`roof_lists.roof_angle_polarity`, filtr w `quantity_engine`, oba tryby): „zakaz dachów płaskich
  o kącie do 12°” nie daje `roof_angle_*`. Zakaz musi dotyczyć dachu albo jego kąta w tym samym członie zdania, stać za
  wartością („… są zakazane”) albo w pozycji nadrzędnej zakończonej dwukropkiem. Wartość zostaje, gdy zakaz dotyczy czegoś
  innego (reklam, blachy, lukarn, „na dachach”) albo innego członu; „nie może przekraczać …” to zwykła granica; zakaz
  z wyjątkiem daje wartość do ręcznej weryfikacji (flaga `roof_prohibition_exception`). Przeciwnej granicy z zakazu
  („poniżej 30°” → minimum) się nie tworzy.
- **Symbol jednoliterowy** (`quantity_engine._is_one_letter_member`): litera jest członem listy stref tylko, gdy to żądana
  strefa, stoi wielką literą po „symbol…” albo po innym członie (przecinek, „i”, „oraz”, „lub”) i sama domyka człon.
- Porównanie wszystkich stref tekstów w repozytorium (przed i po): w `legacy` Pisz W dostaje minimalną powierzchnię
  działki 15 m², a C 400 m² (zgodnie z § o działkach; do ręcznej weryfikacji); żadna inna wartość się nie zmieniła.
  Tryb `blocks`/`v3` tych list w Piszu strefom nie przypisuje (bez zmian, także dla innych stref). Kątów dachu z zakazu
  na tekstach w repozytorium nie ma.
- Zbiory: `legacy` precision 1,000, recall 0,932, realne uchwały 0,9182; `v3` 1,000 / 1,000, 0,9727 (bez zmian).
  Kalibracja przeliczona do pliku roboczego jest identyczna z artefaktem; zamrożony zapis trybów bez zmian.
- Strefy W i C w Piszu miały w `legacy` także wartości wielu innych stref (błąd wcześniejszy); naprawione w 3.14.
- Ograniczenia: inna litera niż żądana nadal ucina listę (w liście „W, C” strefa C nie jest czytana); przedziały
  liter („A–C”) nie są rozpoznawane; lista złożona z samej cudzej litery nie ogranicza wartości dla innych stref (jak dotąd);
  kandydaci modelu (`hybrid`) nie przechodzą przez filtr kąta. Dopowiedzenie po przecinku („zakaz dachów mansardowych,
  o kącie 30–45°”) jest czytane jako część zakazu, więc taki kąt nie powstanie.

## 2026-12-30 — strefa wymieniona tylko jako punkt odniesienia (parser MPZP 3.13)

- Parser `mpzp-parser/3.13-det` (bloki `3.13-det+scope.6`).
- Przyczyna: `legacy` czytał dla strefy każdy segment, który ją wymienia, także jako punkt odniesienia („6 m od drogi
  1KDW”, „od strony terenu Uk.1”, „obsługa terenu z dróg 1KDD”, „do obsługi działek w terenach MN.3”).
- Reguła (`domain/reference_mentions`, `without_reference_sections`): „§”, w którym każda wzmianka strefy jest punktem
  odniesienia, nie daje jej wartości. Strefa wymieniona w tym „§” także jako adres zachowuje wartości jak dotąd;
  nierozpoznany zapis uchodzi za adres, a niepewny („od 1KDW”, „wzdłuż drogi”, „poprzez drogi”) zostawia wartość
  z `manual_review_required`. Jednostką jest „§” (także przez kilka stron, dwa „§” na stronie osobno). `v3` bez zmian.
- Przegląd stref wszystkich tekstów w repozytorium: 476 usuniętych wartości w 45 strefach `legacy` (Kraków Bieńczyce
  i Morelowa, Łódź, Warszawa Falenica, Legnica, Góra Kalwaria, Libertów, Kleparz), nic nie dodano ani nie zmieniono.
  Test trybu blokowego dla MN.11 oczekuje teraz tej samej strony w obu trybach.
- Zbiory: `legacy` precision 1,000, recall 0,932, realne uchwały 0,9182 (parametry poza sekcją strefy 152 → 119);
  `v3` 1,000 / 1,000, 0,9727.
- Kalibracja przeliczona, zatwierdzona przez właściciela 2026-12-30: próg `high` 0,93265 → 0,94713, próba 240 → 232 (błędy
  14 → 6), nowe wagi; zbiór `final` ECE 0,0387 → 0,0244, Brier 0,0083 → 0,0088.
- Skutek progu na tekstach w repozytorium: w `legacy` 73 wartości `low` → `high`, oznaczenie do ręcznej weryfikacji zostaje;
  w `v3` 73 `low` → `high` i 28 kątów dachu `high` → `low`, z czego 20 (Pisz) dopiero teraz wymaga ręcznej weryfikacji.
- Gdy symbole stref są odkryte w tekście (bez mapy), żadna wartość z tekstów w repozytorium nie traci oznaczenia. W indeksie
  aktów (`v3`) do kolejki przeglądu trafia 58 wartości więcej, a jedna mniej (Czarny Bór, 1MN, minimum 35°).
- **Uwaga o kalibracji:** z danych zniknęły przykłady błędnych wartości sprzecznych, więc wagi sprzeczności i wielu kandydatów
  wróciły do wartości wstępnych; 6 błędów to mała próba. Ręczna weryfikacja wartości sprzecznych jest stała i od progu nie zależy.
  Najpewniejsze zapisy dochodzą do ograniczenia 0,99, więc niejednoznaczna strefa nie obniża ich pewności; ręczna
  weryfikacja takich wartości też jest stała (`mpzp_parser_validate`).
- **Nie obsłużone:** wartości z „§”, który strefy nie wymienia albo wymienia ją też jako adres (Libertów: droga KDW
  nadal dostaje 7 m i dach zabudowy gospodarczej z „§ 6”); zwroty spoza listy.

## 2026-12-30 — symbol jednoliterowy w tekście: tylko zapis adresujący teren (parser MPZP 3.14)

- Parser `mpzp-parser/3.14-det` (bloki `3.14-det+scope.6`).
- Przyczyna: dopasowanie symbolu nie rozróżnia wielkości liter, a token `W` albo `C` to także przyimek „w” i znacznik listy
  „c)”. Pisz: prawie każda strona była „sekcją” stref W i C, więc dostawały wysokości i wskaźniki innych terenów.
- Reguła (`shared/zone_symbol.one_letter_role`, tylko symbole z jednej litery): wzmianką jest zapis adresujący teren
  („symbolem W”, „dla terenu W”, lista stref, wiersz legendy lub tabeli „W – …”, „(W)”), a mała litera tylko po
  „symbolem/literą”. Wielka litera w nierozpoznanym otoczeniu, po której nie biegnie zdanie (oraz samotny śródtytuł
  „Dla terenów U” na końcu paragrafu), zostawia wartość z `manual_review_required`. Symbol z mapy pisany małą literą
  nadal znajduje strefę zapisaną wielką. Symbole z dwóch i więcej znaków bez zmian.
- Porównanie stref wszystkich tekstów (przed i po, `legacy` i `blocks`): przy żądanych strefach zmieniły się tylko
  Pisz (W, C, E, U tracą cudze wartości; W i C zachowują własne § 33/34 i minimalne działki 400 i 15 m²), skan
  Pisz–Wiartel (W bez sekcji) i Kraków Kleparz (U traci 9 wartości z parkingów i innej strefy). Przy odkrywaniu symboli
  w tekście bez zmian (symbole jednoliterowe nie są odkrywane).
- Zbiory: `legacy` precision 1,000, recall 0,932, realne uchwały 0,9182; `v3` 1,000 / 1,000, 0,9727 (bez zmian).
  Kalibracja przeliczona do pliku roboczego jest identyczna z artefaktem.
- **Skutek uboczny:** bez fałszywych sprzeczności część wartości W i C w Piszu oraz U w Kleparzu ma w `legacy` pasmo
  `high` i status `auto` zamiast `low`/`needs_review`; oznaczenie do ręcznej weryfikacji zostaje. Indeks aktów używa `v3`,
  gdzie dla stref z tekstów w repozytorium nic poza skanem Pisz–Wiartel się nie zmieniło.
- W i C w Piszu nie dostają już też zapisów wyglądających na ogólne dla planu (parkingi, 1,5 m od granicy), bo te
  paragrafy ich nie wymieniają; tak samo jest z większością pozostałych stref tego planu.
- Wartości strefy „U” ze śródtytułu „Dla terenów U” (Kleparz) naprawiono w 3.15. Oznaczenia kolorów („żółtego – Y”) są zapisem niepewnym. Przedziały liter („A–C”)
  nie są rozpoznawane.

## 2026-12-30 — kilka stref z własnymi wartościami w jednym zdaniu (parser MPZP 3.15)

- Parser `mpzp-parser/3.15-det` (bloki `3.15-det+scope.6`), `quantity-engine/1.6`, `quantity-lexicon/1.2`, `descriptive/8`.
- Przyczyna: w „dla terenu 22MN 9 m, dla terenu 35MN 12 m” zakres klauzuli brał pierwszą listę, więc strefa 22MN dostawała
  9 i 12 m, a 35MN żadnej; w zapisie z wartością przed adresem obie strefy dostawały obie wartości.
- Reguła (`quantity_engine._paired_values`): w zdaniu z co najmniej dwoma adresami i dwiema wartościami, ułożonymi w jednej
  kolejności (adres → wartości albo wartość tuż przed adresem), każda strefa dostaje tylko swoje. Układ mieszany
  („9 m dla terenu 22MN, dla terenu 35MN: 12 m”) zostawia wartości obu strefom z `manual_review_required`; wartość przed
  pierwszym adresem, oddzielona średnikiem, i lista „dla terenu 22MN, dla terenu 35MN:” działają jak dotąd.
- Kleparz, 60 % ze „stref zieleni” (§ 8 ust. 3 pkt 1, strona 12): parser już zwraca tę wartość jako warunkową
  (`subzone`, „strefa zieleni”, `legacy`), a `blocks` jej nie zwraca; 60 % w terenach ZPb.12, ZPb.13 i ZPb.15 (strona 91)
  jest bezwarunkowe i takie zostaje. Kodu warunków nie zmieniono, dodano tylko test.
- Porównanie stref wszystkich tekstów w repozytorium (przed i po, `legacy` i `blocks`, symbole żądane i odkryte): bez
  żadnej różnicy.
- Ograniczenia: reguła działa w obrębie jednego zdania (dwa zdania z osobnymi adresami w jednym punkcie czytane są jak
  dotąd); zdania z „odpowiednio” i z adresem po „od”, „jak”, „wzdłuż”, „poza” nie są parowane; zapisy opisowe (dach, zakazy)
  nie korzystają z tej reguły.

## 2026-12-30 — śródtytuł na końcu paragrafu i przymiotniki dachu po czasowniku (parser MPZP 3.15)

- **Śródtytuł „Dla terenów X” na końcu „§”** (`domain/reference_mentions`, tryb `legacy`): wzmianka strefy w takim
  śródtytule nie adresuje tekstu nad nim, także dla symboli dłuższych niż jedna litera. Warunek: osobny wiersz po
  zdaniu zakończonym kropką albo średnikiem (albo sam w jednostce), po nim tylko następny „§”. Strefa wymieniona w tym
  „§” także jako adres zachowuje wartości; tekst po śródtytule jest przypisywany jak dotąd.
- **Dalsze przymiotniki dachu** (`domain/roof_lists`, oba tryby): po „dopuszcza się / nakazuje / ustala się / zezwala
  dachy …” czytany jest cały ciąg przymiotników. Przeczenie, zakaz (także w pozycji nadrzędnej albo za wartością) oraz
  inny rzeczownik po przymiotnikach pomijają cały ciąg.
- **Dach łukowy** dodany do słownika (`łukowy`). Kontrakt się nie zmienia: `roof_geometry` to dowolny napis, a UI nie
  ma osobnych etykiet rodzajów dachu.
- Porównanie stref wszystkich tekstów w repozytorium: usunięte 27 wartości w `legacy` (Kraków Kleparz, symbole
  rodzin MW, MW/U, U, US, ZP, KP, KD), wszystkie z paragrafu nad śródtytułem. Dodane: US w Raszkowie
  (dwuspadowy, wielospadowy), U.7 i Uk.1 w Bieńczycach (dwuspadowy lub wielospadowy), 7U w Piszu (łukowy).
- Zbiory i kalibracja bez zmian (artefakt identyczny).
- **Ograniczenie:** wśród usuniętych jest ogólne dopuszczenie usług w kondygnacjach podziemnych budynków
  wielorodzinnych (Kleparz, „§ 15”), przypisane strefie „MW” wyłącznie przez śródtytuł. Śródtytuł po wierszu bez
  kropki, średnika albo przedzielony stopką strony jest czytany jak dotąd.

## 2026-12-30 — wiersze „wartość → lista stref” w przepisach ogólnych w `v3` (parser MPZP 3.16)

- Parser `mpzp-parser/3.16-det` (bloki `3.16-det+scope.7`).
- **Przyczyna:** lista stref była czytana tylko w układzie „lista → wartość” („w terenie X – …”). Układ odwrotny
  („15 m2 dla terenów oznaczonych symbolami …”, „1) 15 m w terenach …;”) nie dawał w `blocks` wartości żadnej strefie,
  choć `legacy` ją zwracał (Pisz, „§ 12”: minimalna powierzchnia działki; Kraków Kleparz, „§ 179 ust. 8”: wysokość
  w terenach komunikacji).
- **Reguła** (`domain/zone_scope.value_row_clauses`): wiersz z własnym znacznikiem (myślnik, „a)”, „1)”), złożony
  wyłącznie z wartości, adresu „dla/w terenów” i listy symboli, pod zdaniem zakończonym dwukropkiem, trafia jako
  klauzula ogólna (strategia 5, ręczna weryfikacja) tylko do stref, które wymienia. Dopisek po liście, własna liczba
  w zdaniu wprowadzającym albo mowa w nim o strefach wyłączają odczyt. Sekcja strefy i `legacy` bez zmian.
- **Porównanie stref wszystkich tekstów** (`legacy` i `blocks`, symbole żądane i odkryte): `legacy` bez zmian; `v3`
  tylko dodaje wartości: przy żądanych symbolach 189 (Pisz 142, Kleparz 47), przy odkrywaniu 187 (Pisz 140, Kleparz 47).
  Nic nie zniknęło i nic się nie zmieniło.
- **Zbiory i kalibracja:** `legacy` 1,000 / 0,932 / realne uchwały 0,9182, `v3` 1,000 / 1,000 / 0,9727 (bez zmian).
  Artefakt kalibracji przeliczony do pliku roboczego jest identyczny. Nowe wartości mają pasmo `high` i w indeksie
  aktów status `auto` (nie trafiają do kolejki przeglądu).
- **Test realnych uchwał:** `v3` ma teraz 6 parametrów spoza sekcji strefy (Pisz, strona 6, strefy wymienione w liście);
  asercja „zero” została zastąpiona jawną listą tych stref.
- **Nie obsłużone:** wiersze z opisem terenu przed symbolami i dopiskiem po wartości (Morelowa, „§ 6 ust. 5”),
  symbol zapisany w liście bez kropki (Łódź, `6.8MW/U`), ustalenie § dla terenów komunikacji przy strefie z własnym
  ustępem (Morelowa, `KDZ.1`), przepisy całego planu bez listy stref (parkingi, handel, odległość od granicy).
  Warunek zapisany wyżej niż bezpośrednie zdanie wprowadzające listę nie jest przenoszony na wartość.
- 60 % ze „stref zieleni” (Kleparz, „§ 8 ust. 3”) `v3` nadal pomija: przepis nie wymienia terenów, a strefy są tylko na
  rysunku planu.

## 2026-12-31 — przepisy ogólne planu jako osobna grupa (parser MPZP 3.17)

- Parser `mpzp-parser/3.17-det` (bloki `3.17-det+scope.8`), kontrakt wyniku `3.10` (zapis 3.9 nie jest trafieniem cache).
- **Przyczyna:** zapisy dla całego planu (głównie normy parkingowe) nie były w `v3` zwracane wcale, a `legacy` przypisuje
  je strefie z tej samej strony, często niewłaściwej (np. drogom).
- **Reguła** (`domain/general_provisions`): trzy rodzaje zapisów — miejsca parkingowe, powierzchnia sprzedaży
  (dopuszczalne maksimum), odległość od granicy lub linii. Zapis wchodzi tylko spod „§”, bez wymienionych stref, poza
  sekcją strefy, poza załącznikami i definicjami i bez zdania nadrzędnego ograniczającego go do obszaru. Norma
  parkingowa wymaga czytelnej podstawy („na 1 lokal…”, „na 1000 m2…”). W razie wątpliwości zapis jest pomijany.
  Powtórzenia są scalane.
- **Kontrakt:** `AnalyzeResponse.mpzp_general_provisions[]` — grupa per akt z pozycjami (wartość, rodzaj granicy,
  jednostka, przeznaczenie, podstawa, zdania nadrzędne, cytat, strona, zakres znaków, przepis). Domyślnie pusta lista;
  `legacy` zawsze zwraca pustą. Zapis w `analyses.mpzp_general_provisions` (migracja `062_mpzp_general_provisions`).
  Pozycje nie zasilają parametrów stref, kompletności, sprzeczności, obliczeń, indeksu parametrów ani kolejki przeglądu.
  Przy akcie ze zmianami (uchwały zmieniające w indeksie) lista jest czyszczona, bo zmian nie da się na nią nanieść.
- **UI i PDF:** osobny blok „Przepisy ogólne planu” w sekcji MPZP i Tabela 3.10, tylko gdy lista niepusta.
- **Porównanie z 3.16** (35 tekstów w repozytorium, `legacy` i `v3`, symbole żądane i odkryte): strefy, ostrzeżenia i
  status bez żadnej różnicy.
- **Na tekstach z repozytorium (`v3`):** 135 pozycji (parkingi 125, odległość 6, handel 4); pominięto 29 kandydatów
  (19 z nazwaną strefą, 4 ograniczone do obszaru, 2 bez „§”, 2 w sekcji strefy, po 1: niejasny cytat, definicja).
  Ręczny przegląd wykrył 3 błędne zakresy („w pkt 2 – 20 miejsc”, „2 000 m 2 – 25 miejsc”) — poprawione.
- **Zbiory i kalibracja:** `legacy` 1,000 / 0,932 / realne uchwały 0,9182, `v3` 1,000 / 1,000 / 0,9727 (bez zmian).
  Artefakt kalibracji przeliczony do pliku roboczego różni się od poprzedniego tylko ciągami wersji. Zamrożone wyniki:
  nowe pole i wersja parsera.
- **Ograniczenia:** lista może być niepełna (np. „2 miejsca dla każdego mieszkania” nie jest rozpoznawane, inne rodzaje
  zapisów nie są czytane). Czarny Bór „§ 12 pkt 4” („w obrębie zainwestowanych terenów”) pomijany jako ograniczony do
  obszaru, choć można go uznać za ogólny. Zapis o odległości bywa dopuszczeniem, nie wymogiem — rozstrzyga cytat.
  Pozycje nie mają skalibrowanej pewności i wymagają weryfikacji. Analizy zapisane wcześniej nie są uzupełniane.

## 2026-12-31 — czego dotyczy norma parkingowa i dalsze zapisy norm (parser MPZP 3.18)

- Parser `mpzp-parser/3.18-det` (bloki `3.18-det+scope.9`), kontrakt wyniku `3.11` (zapis 3.10 nie jest trafieniem cache).
- **Przyczyna:** normy dla samochodów, rowerów i pojazdów z kartą parkingową były wszystkie podpisane „Miejsca
  parkingowe”, a część zapisów bez postaci „N miejsc na …” nie była czytana.
- **Kontrakt:** `mpzp_general_provisions[].provisions[].parking_for` = `car` / `bicycle` / `parking_card` /
  `not_stated`; `null` dla innych rodzajów i dla analiz zapisanych przed 3.18 (UI i PDF pokazują wtedy sam rodzaj).
  Bez migracji (JSONB). UI i Tabela 3.10 grupują i podpisują pozycje według tego pola.
- **Reguła:** rodzaj czytany jest z pozycji, a gdy milczy — z najbliższego zdania nadrzędnego, które go nazywa. Liczy
  się zwrot przy miejscu postojowym („stanowisk dla rowerów”) albo na początku pozycji. „w tym … z kartą parkingową”
  nie zmienia rodzaju. Dwa rodzaje naraz, autobusy, motocykle i pojazdy ciężarowe dają `not_stated`; nigdy nie
  przyjmuje się samochodów domyślnie.
- **Nowe zapisy** (tylko w `domain/general_provisions`, silnik ilości bez zmian): „dla każdego mieszkania / lokalu /
  budynku”, „/1 mieszkanie”, „/50 m2”, „– na każde 200 m²”, dopisek w nawiasie przed albo po podstawie, „dla rowerów /
  pojazdów z kartą na …”, „przypadające na …”, „na100”, „w liczbie nie mniejszej niż 1 na każde 5 miejsc”; „po 2
  miejsca” nie daje już przeznaczenia „po”.
- **Porównanie z 3.17** (35 tekstów w repozytorium, `legacy` i `v3`, symbole żądane, wszystkie i odkryte): strefy,
  ostrzeżenia i status bez różnic. Pozycje: 135 → 156, żadna nie zniknęła ani się nie zmieniła (dodane: 21, wszystkie
  parkingowe — Kraków Morelowa 6, Bieńczyce 6, Kleparz 6, Legnica 2, Warszawa 1). Wśród 146 pozycji parkingowych:
  samochody 52, rowery 47, karta parkingowa 1, nie podano 46.
- **Zbiory i kalibracja:** `legacy` 1,000 / 0,932 / realne uchwały 0,9182, `v3` 1,000 / 1,000 / 0,9727 (bez zmian).
  Artefakt kalibracji różni się tylko ciągami wersji. Zamrożone wyniki: wersja parsera, `parking_for` i nowe pozycje.
- **Nie czytane:** udziały i proporcje („4 % liczby miejsc”, „1 stanowisko na 5 stanowisk” w Czarnym Borze jest w
  części ograniczonej do obszaru), normy w tabelach, „10 m. p.”, liczba miejsc bez podstawy („nie mniej niż 5 miejsc”),
  nowe zapisy jako druga norma tego samego zdania, „dla każdego obiektu”, „dla działki budowlanej”.
- **Ograniczenia:** `not_stated` bywa oczywiste dla czytelnika (Kleparz pkt 1, Pisz — „z uwzględnieniem miejsc w
  garażach”), ale tekst nie nazywa pojazdu. Normy Czarnego Boru („w obrębie zainwestowanych terenów”) pozostają
  pominięte jako ograniczone do obszaru. Pozycje wymagają weryfikacji; analizy zapisane wcześniej nie są uzupełniane.

## 2026-12-31 — 13 wartości z `legacy` pominiętych przez `v3` (parser MPZP 3.18)

- Parser `mpzp-parser/3.18-det` (bloki `3.18-det+scope.9`). `legacy`, progi i kalibracja bez zmian, domyślny tryb bez zmian.
- **Symbol bez jednej kropki** (Łódź, `6.8MW/U` przy strefie `6.8.MW/U`; 7 wartości): żądany symbol dostaje wartości
  strefy dokumentu tylko, gdy w słowniku aktu jest dokładnie jeden inny symbol o tej samej formie bez kropek, różni się
  jedną kropką na styku cyfry i litery, zapis nigdzie nie jest wprowadzany jako strefa i występuje wyłącznie w sekcji tamtej
  strefy. Dołożone wartości mają ręczną weryfikację, pewność × 0,9 i ostrzeżenie `ZONE_SYMBOL_NEAR_MATCH`; to, co
  symbol miał dotąd (10 % powierzchni biologicznie czynnej z listy), zostaje bez zmian. Dostaje też wartości warunkowe
  strefy (SWZ, 60 % ze strefy zieleni) i opisy przeznaczenia.
- **Wiersze z opisem terenów przed symbolami** (Morelowa „§ 6 ust. 5”; 800 m² dla MN.1 i 700 m² dla MN.2, MN.11, MN/U.1,
  MN/U.3 oraz pozostałych symboli z tych zakresów): po wartości przyjmowany jest tylko dopisek o rodzaju zabudowy („- dla
  zabudowy jednorodzinnej wolnostojącej i bliźniaczej”), który staje się warunkiem wartości i częścią cytatu. Każdy inny
  dopisek, wyjątek albo opis zawężający teren wyłącza wiersz.
- **Jedna wartość dla całego „§”** (Morelowa `KDZ.1`, 5 m): tylko gdy „§” zaczyna się od „Wyznacza się Tereny …,
  z podziałem na:”, a ustęp to dokładnie „W zakresie kształtowania zabudowy i zagospodarowania terenu ustala się …:
  wartość.”. Dotyczy wszystkich stref wyznaczonych w tym „§” i tylko tych, które nie mają tego parametru skądinąd.
  5 m dostają więc też `KDZ.2`, `KDL.1–3`, `KDD.1–6`, `KDW.1–8` i `KDX.1` (razem z `KDZ.1` 20 stref; `legacy` daje je
  tylko `KDZ.1`). Ustęp stoi po ustępie o ciągu pieszym i mówi o „terenie” w liczbie pojedynczej; przyjęto, że to zwrot
  szablonowy dotyczący całego „§” (tak samo pisane są „§” dla wielu stref MN).
- **Porównanie stref wszystkich tekstów w repozytorium** (35 tekstów, `legacy` i `blocks`, symbole żądane i odkryte):
  `legacy` bez różnic; `v3` wyłącznie dodane wartości: 34 w Krakowie Morelowej (14 powierzchni działki, 20 wysokości)
  i 16 dla `6.8MW/U` w Łodzi (11 liczbowych, 5 opisów); żadna istniejąca pozycja nie zniknęła ani się nie zmieniła.
  Nowe są też ostrzeżenie `ZONE_SYMBOL_NEAR_MATCH` i `reference_check` dla `6.8MW/U`. Przepisy ogólne planu bez zmian.
- **Zbiory i kalibracja:** `legacy` 1,000 / 0,932 / realne uchwały 0,9182, `v3` 1,000 / 1,000 / 0,9727 (bez zmian).
  Artefakt przeliczony do pliku roboczego różni się tylko ciągami wersji.
- **Ograniczenia:** w indeksie aktów nowe wartości o wysokiej pewności mają status `auto`, mimo ręcznej weryfikacji
  w analizie (jak wiersze z 3.16). Symbol ze środka zakresu poprzedzonego myślnikiem po opisie („… - QE.2 - QE.6”) może
  nie zostać rozpoznany, jeśli nie występuje nigdzie indziej (rozpoznawanie zakresów bez zmian). Wiersze z dopiskiem
  zakończone przecinkiem („§ 12 ust. 2”, scalanie i podział) nie są czytane. Tryb `hybrid` nie pokazuje modelowi bloków
  strefy, której symbol jest literówką. Reguła dla „§” zna jeden szablon zdania.
- **Zmienione oczekiwania testów:** w regresji Morelowej strefa MN.1 wymaga w `v3` ręcznej weryfikacji (nowa wartość z
  klauzuli ogólnej; usunięto wyjątek dla trybu) i ma oczekiwaną powierzchnię działki 800 m². Złote odpowiedzi ekstrakcji
  modelem dostały jeden rekord dla nowego bloku przypadku L3 (14 → 15; tak samo zestaw kontrolny dryfu). Zamrożone wyniki: wersja parsera i ta wartość.

## 2026-12-31 — jednostka parkingu i warunki z kontekstu wartości (parser MPZP 3.20)

- Parser `mpzp-parser/3.20-det` (bloki `3.20-det+scope.11`; numer 3.19 nie został użyty).
  Kontrakt wyniku bez zmian (`3.11`), `legacy` i domyślny tryb bez zmian, przepisy ogólne planu bez zmian.
- Reguły działają tylko w trybie blokowym (`modules/planning/domain/value_context.py`, użyte w `mpzp_parser_blocks.py`), silnik ilości bez zmian.
- **Jednostka parkingu** (Białystok, Falenica, Szczytno, Toruń): `v3` zwraca podstawę z tekstu (np. `miejsca/1000 m2`)
  zamiast `miejsca/lokal`, a niepewna podstawa wymaga weryfikacji. Jednostka wchodzi do kluczy deduplikacji i konfliktu,
  więc 12 norm Białegostoku o tej samej liczbie, a innej podstawie, nie jest już sklejanych (dodane pozycje).
- **Dach mansardowy** (Pisz): „w przypadku dachu mansardowego do 60” — warunek „dach mansardowy”.
- **Kondygnacje:** jednokondygnacyjne garaże na liście istniejących obiektów (Bieńczyce) nie są limitem strefy i nie są
  zwracane; pozycja pod nagłówkiem „c) obiekty …:” (Krzemieniewo) dostaje warunek z nagłówka.
- **Łódź VI:** przyrost „nadbudowy o maksimum 1,0 m” nie jest zwracany jako wysokość; intensywność kondygnacji
  podziemnych ma warunek „kondygnacje podziemne”.
- **Wyjątki dla obiektu** (Kraków Kleparz, Stare Miasto): „z tym, że dla istniejącego budynku …, … wynosi”, „9 m dla
  budowli …”, „na działce nr 480/1, dla której ustala się”, dach przy nadbudowie narożnika — wartość z warunkiem
  nazywającym obiekt. Ogólna wartość strefy przestaje być przez to sprzeczna z wyjątkiem (Kleparz: ostrzeżenia
  `PARAMETER_CONFLICT` znikają tam, gdzie nie ma innej sprzeczności, i te wartości nie wymagają już weryfikacji).
- **Dopuszczenie przy granicy** (Ostrów): „1,5 m od granicy lub bezpośrednio przy granicy” — warunek dopuszczenia i ręczna
  weryfikacja; wartość zostaje.
- **Porównanie z 3.18** (teksty w repozytorium; symbole żądane, odkryte i razem): `legacy` bez różnic. `v3` (wartości
  liczone raz dla dokumentu i strefy): jednostka parkingu 92, dodane normy 12, mansarda 36, warunek obiektu 72, warunek
  działki 3, podziemie 19, granica 21, kondygnacje z warunkiem 2, usunięte przyrosty 19, usunięte kondygnacje 34.
- **Zbiory:** `legacy` 1,000 / 0,932 / realne uchwały 0,9182, `v3` 1,000 / 1,000 / 0,9727 (bez zmian).
- **Kalibracja przeliczona i przyjęta (decyzja właściciela).** Próg 0,947134511, n=232 i 6 błędów bez zmian; na zbiorze
  oceny jedna wartość przechodzi poniżej progu (372/103 zamiast 373/102), ECE 0,02436 → 0,02456, Brier 0,008794 →
  0,008813. Na wszystkich tekstach pasmo `high` → `low` zmienia 37 wartości (36 mansard Pisza, 1 Krzemieniewo).
- **Ograniczenia:** reguły znają tylko zapisy występujące w sprawdzonych tekstach. Ogólne normy parkingowe nadal są
  przypinane do stref bez dopasowania funkcji (Falenica: oświata dostaje też normę „pozostałych usług”). Nie zmieniono
  wysokości krawędzi elewacji czytanych jako wysokość zabudowy, „35° do 45°” bez „od” ani wartości dla działek
  wymienionych tylko w sąsiednim zdaniu (Stare Miasto MW/U.21). Nowe brzmienia z uchwał zmieniających w indeksie aktów
  nadal gubią jednostkę parkingu, a warstwa walidacji nadal uznaje różne podstawy tej samej normy za sprzeczne.
  Analizy zapisane wcześniej nie są uzupełniane.

## 2026-12-31 — dalsze normy zdania, udziały i tabela w przepisach ogólnych planu (parser MPZP 3.21)

- Parser `mpzp-parser/3.21-det` (bloki `3.21-det+scope.12`), kontrakt wyniku `3.12` (zapis 3.11 nie jest trafieniem
  cache). `legacy`, wartości stref, progi, kalibracja i domyślny tryb bez zmian. Bez migracji (JSONB).
- **Kontrakt:** `mpzp_general_provisions[].provisions[]` ma dodatkowo `share_of` (czego częścią jest udział albo
  proporcja) i `alternative_group` (warianty „lub”/„albo” o tym samym numerze się nie sumują); oba domyślnie `null`,
  więc analizy zapisane wcześniej wczytują się bez zmian.
- **Kolejne normy zdania:** każda ma własną wartość, podstawę, przeznaczenie i `parking_for`, a cytatem jest całe
  zdanie. Rozdzielane są tylko człony z własną podstawą („nie mniej niż 2 stanowiska” zostaje przy poprzedniej normie).
  Gdy drugiego wariantu nie da się odczytać, numer wariantu i tak oznacza pierwszy. Rodzaj pojazdu nie przechodzi
  z poprzedniej normy.
- **Udziały i proporcje:** udział („min. 4 % liczby miejsc”, „3-5 % ogólnej liczby miejsc”) ma jednostkę `%` i jest
  czytany tylko dla miejsc na kartę parkingową; minimum liczbowe i warunek („jeżeli…”, „na parkingach liczących…”)
  trafiają do `basis`. Proporcja miejsc na kartę („1 na 20 miejsc”) zachowuje jednostkę, ale ma `share_of` i nie jest
  pokazywana jako liczba miejsc. Dla udziałów „stref zamieszkania i stref ruchu” po „dróg publicznych” (kategorie
  z przepisów o ruchu drogowym) nie jest ograniczeniem do obszaru planu.
- **Tabele:** czytany jest tylko układ „tytuł zakończony «tabela:», nagłówek z «Lp.», jedną kolumną liczby miejsc
  i «Jednostką odniesienia», wiersz = numer, kategoria, liczba, jednostka”. Wiersz zawinięty, dwie liczby albo dalszy
  numer po ostatnim odczytanym wierszu odrzucają całą tabelę.
- **Występowanie w tekstach z repozytorium (35):** dalsza norma w przepisach całego planu — 1 (Białystok; w Ostrowie
  Wielkopolskim są trzy w sekcjach stref, pomijane); udziały — 5 (Kraków Morelowa i Kleparz, Łódź w dwóch tekstach,
  Bielsko-Biała); proporcje — 2 (Pisz, czytana już wcześniej; Czarny Bór, ograniczona do obszaru, pomijana); tabele
  z normami — 2, obie w Legnicy (rowerowa dla planu, 2 wiersze; karta terenów 1UZ i 2UZ pomijana).
- **Porównanie z 3.18** (zmiana mierzona osobno, przed połączeniem z 3.20; 35 tekstów, `legacy` i `blocks`, symbole żądane, wszystkie i odkryte): strefy, ostrzeżenia
  i status bez różnic. Pozycje 156 → 164 (dodane 8, sprawdzone ręcznie z tekstem, błędów 0), żadna nie zniknęła.
  Zmienione 2: Białystok — `basis` pierwszej normy to teraz „na 10 łóżek” (zawierał drugą normę) i ma numer wariantu;
  Pisz — proporcja dla kart parkingowych dostała `share_of`.
- **Zbiory i kalibracja:** `legacy` 1,000 / 0,932 / realne uchwały 0,9182, `v3` 1,000 / 1,000 / 0,9727 (bez zmian).
  Artefakt kalibracji różni się tylko ciągami wersji. Zamrożone wyniki: wersja parsera, nowe pola i pozycje.
- **Nie czytane:** udziały dla innych celów niż miejsca na kartę, liczby miejsc bez podstawy (Bielsko „1-3 miejsca —
  jeżeli liczba miejsc wynosi od 10 do 100”, więc widać tylko próg powyżej 100), tabele spłaszczone albo o innym
  nagłówku, warianty rozdzielone na osobne punkty listy.
- **Ograniczenia:** „nie mniej niż N” po normie nie jest osobnym polem (widać je w cytacie, przy udziałach także
  w `basis`). Zapisy „min. 2 miejsca i max. 4 miejsca na lokal” i „2 miejsca lub 3 miejsca na lokal” są czytane jak
  w 3.18, czyli niepełnie (jedna wartość, przeznaczenie z początku zapisu). Test `test_a_later_norm_…` i test dalszych
  zapisów w tym samym zdaniu oczekują teraz dwóch pozycji; udział z kartą parkingową usunięto z listy zapisów
  pomijanych.
