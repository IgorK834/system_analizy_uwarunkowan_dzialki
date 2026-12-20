# ADR-047: Dostawca kafli podkładowych i polityka OSM

- Status: **Przyjęty (2026-12-20)**. Decyzja właściciela 2026-12-20: na start opcja A (proxy z cache do OSM, tylko niski ruch); docelowo opcja C — własne kafle wektorowe, zadanie #392 na koniec developmentu. Opcja B nie jest planowana.
- Zakres: #343 (Task 25.6, AU-406, audyt R3). W zgłoszeniu wskazano `ADR-019-dostawca-kafli.md`, ale numer 019 jest zajęty (tokeny dostępu); ten dokument go zastępuje.
- Powiązane: ADR-043 (profil produkcyjny, CSP), ADR-042 (retencja cache kafli), AU-305/#385 (przełącznik podkładu, powrót do OSM przy awarii ortofotomapy).

## Kontekst

Podkład „Mapa” był pobierany przez przeglądarki użytkowników bezpośrednio z `tile.openstreetmap.org` (`frontend/lib/mapStyle.ts`), a CSP profilu produkcyjnego dopuszczała ten host jako jedyne źródło zewnętrzne. Polityka użycia kafli OSM (Tile Usage Policy) nie przewiduje takiego użycia jako podstawy usługi produkcyjnej: serwery są utrzymywane przez wolontariuszy, nie ma gwarancji dostępności, a nadmierny ruch może zostać zablokowany bez ostrzeżenia. Polityka wymaga m.in. wiarygodnego `User-Agent` identyfikującego aplikację (nie domyślnego z biblioteki), stosowania się do nagłówków cache, atrybucji „© OpenStreetMap contributors”, niewykonywania masowego pobierania (prefetch) i ograniczenia liczby połączeń. (Szczegółowe progi i brzmienie należy zweryfikować przed uruchomieniem produkcji: <https://operations.osmfoundation.org/policies/tiles/>; w tej sesji nie sprawdzano aktualnej treści.)

## Decyzje

1. **Jedna ścieżka dla przeglądarki w produkcji: własna domena.** Kafle podkładu „Mapa” serwuje backend: `GET /api/v1/map/tiles/osm/{z}/{x}/{y}.png` (zoom 0–19, siatka XYZ EPSG:3857). Profil produkcyjny buduje frontend z `NEXT_PUBLIC_BASEMAP_MODE=proxy`; CSP w `deploy/Caddyfile` nie ma żadnego źródła zewnętrznego (`img-src 'self' data: blob:`, `connect-src 'self'`). Ten sam mechanizm obsługuje każdego dostawcę: zmienia się tylko konfiguracja backendu, przeglądarka i CSP pozostają bez zmian, a klucz komercyjnego dostawcy nigdy nie trafia do przeglądarki.
2. **Proxy z cache zgodne z polityką OSM** (`app/services/basemap_tiles.py`):
   * `User-Agent`: `BASEMAP_USER_AGENT/<wersja aplikacji> (+BASEMAP_CONTACT_URL)`; w profilu produkcyjnym adres kontaktowy to publiczny adres aplikacji (`PUBLIC_ORIGIN`), nie e-mail ani dane osoby;
   * cache na dysku (`MAP_TILE_CACHE_DIR/osm/<wersja dostawcy>/z/x/y.png` + metadane): ważność = `Cache-Control: max-age` upstreamu w przedziale `BASEMAP_CACHE_MIN/MAX_TTL_SECONDS` (rzeczywista odpowiedź OSM z 2026-12-20: `max-age=19792, stale-while-revalidate=604800, stale-if-error=604800`); po wygaśnięciu odświeżanie warunkowe `If-None-Match` (304 przedłuża ważność); przy awarii upstreamu podawany jest przeterminowany kafel do `stale-if-error` (nie więcej niż `BASEMAP_STALE_IF_ERROR_SECONDS`);
   * brak masowego pobierania: kafle są pobierane wyłącznie na żądanie przeglądarki (żadnego prefetchu ani kafli sąsiednich), jedno pobranie na kafel (single-flight), maks. `BASEMAP_UPSTREAM_MAX_CONCURRENCY` (domyślnie 2) równoległych połączeń i budżet `BASEMAP_UPSTREAM_MAX_PER_MINUTE` (domyślnie 300) pobrań na minutę — po wyczerpaniu kafle z cache są nadal podawane, a brakujące dają 503 (nie ma raportów 5xx z „cichym” pustym kaflem);
   * limit na klienta: ten sam co dla pozostałych kafli (`RATE_LIMIT_TILES_PER_MINUTE`, wspólny limiter, ADR-041);
   * odpowiedzi niebędące obrazem, błędy, 403/429 i przekierowania nie trafiają do cache (żadnych przekierowań — adres powstaje wyłącznie z zaufanego szablonu i trzech liczb); 404 upstreamu = brak kafla poza zasięgiem; błąd konfiguracji (np. adres `http://`) = 503, nigdy 500;
   * retencja: cache leży w `MAP_TILE_CACHE_DIR`, więc czyści go `retention-purge` (#342).
3. **Konfiguracja `BASEMAP_*`** (backend, `.env.example`): `BASEMAP_UPSTREAM_URL_TEMPLATE` (HTTPS, `{z}/{x}/{y}`, opcjonalnie `{key}`; puste = OSM), `BASEMAP_UPSTREAM_API_KEY` albo `BASEMAP_UPSTREAM_API_KEY_FILE`, `BASEMAP_USER_AGENT`, `BASEMAP_CONTACT_URL`, TTL i limity. Frontend (czas budowy): `NEXT_PUBLIC_BASEMAP_MODE` (`direct`|`proxy`), `NEXT_PUBLIC_BASEMAP_ATTRIBUTION` (atrybucja dostawcy), `NEXT_PUBLIC_BASEMAP_DEV_NOTE`. **Żadnych kluczy API w repozytorium** (test `test_no_basemap_api_key_is_committed`).
4. **Dev i E2E bez zmian funkcjonalnych:** domyślnie `direct` (kafle z OSM) z widoczną notatką „Tryb deweloperski…” w rogu mapy. Stos E2E używa `direct` z wyłączoną notatką (żeby wzorce zrzutów nie zależały od napisu) i dalej podmienia kafle OSM w przeglądarce na PNG 1×1.
5. **Atrybucja zawsze widoczna:** domyślnie „© OpenStreetMap contributors”; własny tekst dostawcy zastępuje domyślny, pusty nie wyłącza atrybucji. Dostawca komercyjny wymaga zwykle własnej atrybucji (np. „© MapTiler © OpenStreetMap contributors”) — ustawia się ją w `BASEMAP_ATTRIBUTION` (czas budowy frontendu).
6. **Kontrola:** testy konfiguracji (`test_production_profile_config.py`: CSP bez hostów zewnętrznych, tryb `proxy` w budowie frontendu, brak klucza w repozytorium), `scripts/check_security_headers.sh` (w CI na działającym stosie produkcyjnym) kończy się błędem, gdy CSP zawiera jakikolwiek host zewnętrzny, oraz testy proxy (`test_basemap_tiles.py`) na zamrożonym rzeczywistym kaflu i nagłówkach OSM.

## Opcje kosztowe (rekomendacja i decyzja właściciela)

| Opcja | Koszt / ryzyko | Uwagi |
|---|---|---|
| A. **Proxy do OSM z cache** (stan po tym zadaniu, domyślny) | 0 zł; ryzyko blokady przy wzroście ruchu, brak SLA | Zgodne z polityką tylko przy **niskim ruchu** (rząd tysięcy kafli dziennie po rozgrzaniu cache; polityka OSM nie podaje liczby, przy jej przekroczeniu ryzykujemy blokadę). Dobre na pilotaż. |
| B. **Płatny dostawca rastrowy** (MapTiler Cloud, Stadia Maps, Thunderforest) | abonament miesięczny (progi zależne od liczby żądań/MAU; ceny i warunki do sprawdzenia u dostawcy w dniu decyzji) | Zmiana jednej zmiennej (`BASEMAP_UPSTREAM_URL_TEMPLATE` + klucz) i atrybucji; SLA; część dostawców zabrania cache na dysku poza krótkim — **sprawdzić licencję przed włączeniem cache** (w razie zakazu: `BASEMAP_CACHE_MAX_TTL_SECONDS` krótko albo przekazywanie bez cache). |
| C. **Własne kafle wektorowe / rastrowe** (OpenMapTiles lub Protomaps z ekstraktu OSM dla Polski, PMTiles na własnym storage/CDN) | brak opłat za żądania; koszt utrzymania: ekstrakt Polski ~1–2 GB (PMTiles), miesięczne odświeżanie, hosting plików, styl | Pełna kontrola, brak limitów i zewnętrznej zależności; wymaga zmiany frontendu na źródło `vector` (MapLibre je obsługuje, lecz to większe zadanie: styl, glify, ikony) i potoku aktualizacji. |

**Rekomendowany domyślny wybór:** A na pilotaż i niski ruch (jest wdrożone), **B (MapTiler lub Stadia) jako następny krok** przy pierwszych sygnałach rosnącego ruchu (zmiana wyłącznie konfiguracji), **C** jeśli liczy się niezależność i koszt przy dużej skali. Decyzja wymaga wyboru dostawcy, zaakceptowania abonamentu i warunków licencji (cache, atrybucja, domena).

## Konsekwencje

* Zmiana adresu kafli/atrybucji/trybu wymaga przebudowy obrazu frontendu (`NEXT_PUBLIC_*` są wbudowywane); zmiana dostawcy backendu (`BASEMAP_UPSTREAM_*`) — tylko restartu backendu. Cache jest rozdzielony per dostawca (skrót szablonu).
* Brak zmiany kontraktu `AnalyzeResponse` (wersje schematu i kontraktu wyniku bez zmian); brak nowej zależności i migracji.
* Dodatkowy ruch przez backend: kafle „Mapa” zużywają limit `RATE_LIMIT_TILES_PER_MINUTE` klienta razem z innymi kafelkami.
* Mapy raportu PDF używają ortofotomapy GUGiK (ADR-039), nie podkładu OSM — bez zmian.

## Decyzje do właściciela

* Docelowy dostawca (A/B/C), budżet i data przełączenia; do tego czasu produkcja używa A, dopuszczalnego tylko przy niskim ruchu.
* Wartość `BASEMAP_CONTACT_URL`/`User-Agent` (domyślnie `PUBLIC_ORIGIN`) i treść atrybucji dostawcy.
* Czy po wyborze dostawcy płatnego wyłączyć domyślny powrót do OSM przy awarii ortofotomapy (#385: mapa wraca do podkładu „Mapa”, który wtedy też idzie przez proxy).
* Progi `BASEMAP_UPSTREAM_MAX_PER_MINUTE` i TTL po zapoznaniu się z aktualną polityką OSM / licencją dostawcy.
