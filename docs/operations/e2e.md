# Operacje: E2E w przeglądarce i regresja wizualna (BK-701, AU-310)

Playwright steruje prawdziwym frontendem (build produkcyjny Next.js), który rozmawia z prawdziwym backendem na PostGIS. Wszystkie usługi zewnętrzne
(ULDK, UUG, KIMPZP, Rejestr Urbanistyczny, ISOK, GDOŚ, NMT REST/WCS, KIUT, WMS podglądu, dokumenty uchwał) odpowiadają zamrożonymi odpowiedziami,
a kafle mapy podstawowej są lokalne. Stos nie ma dostępu do internetu.

```bash
cd frontend && npm run e2e                      # wszystkie scenariusze (to samo: scripts/e2e.sh z katalogu głównego)
E2E_ARGS='-g adres' scripts/e2e.sh              # wybrane scenariusze
E2E_ARGS='--repeat-each=3' scripts/e2e.sh       # sprawdzenie powtarzalności
E2E_ARGS=--update-snapshots scripts/e2e.sh      # odnowienie wzorców zrzutów (npm run e2e:update)
docker compose -p dzialki-e2e --env-file /dev/null -f docker-compose.e2e.yml up -d --build --wait frontend   # sam stos
docker compose -p dzialki-e2e --env-file /dev/null -f docker-compose.e2e.yml run --rm e2e                    # sam runner
```

Wymaga tylko Dockera (obraz Playwright jest przypięty skrótem). Skrypt nie czyta `.env`, a sprząta **wyłącznie własny projekt Compose**
(`dzialki-e2e`, nadpisywalny przez `E2E_PROJECT`): `down -v` na starcie, po przebiegu i przy przerwaniu. Stos deweloperski i jego wolumeny
(w tym dane POG) pozostają nietknięte. Ślady, zrzuty, raport HTML i JUnit oraz `stack.log` trafiają do `frontend/e2e-artifacts/` (poza gitem).

## Architektura

* `docker-compose.e2e.yml` — samodzielny plik (nazwa `dzialki-e2e`): `db` (PostGIS na tmpfs), `backend`, `frontend`, `e2e`. Sieć `e2e` ma
  `internal: true`, więc żaden kontener nie wychodzi do internetu. Frontend jest budowany z `NEXT_PUBLIC_API_BASE_URL=http://backend:8000`.
* `backend/tests/e2e_server.py` — uruchamia niezmienioną aplikację `app.main:app` (port 8000) oraz API sterujące (port 9000, tylko w sieci E2E).
  Proces podmienia warstwę HTTP (`respx`), a źródła odpowiadają zamrożonymi odpowiedziami z `backend/tests/fixtures` — tymi samymi, na których stoi macierz
  failure injection (`failure_matrix.py`, BK-604). API sterujące: reset bazy i pamięci podręcznych, wstrzyknięcie awarii źródła (`/__e2e/faults`),
  lista naruszeń, próba żądania spoza zbioru, tekst PDF i odczyt wiersza analizy wprost z bazy (niezależnie od API).
* `frontend/e2e/` — scenariusze, `support/` (fixtures, klient API sterującego, czytnik ZIP, pomiar zasłonięć), `__screenshots__/` (wzorce).

## Blokada egressu (dwie warstwy i dowód)

1. **Przeglądarka** — automatyczny fixture `egress` przechwytuje każde żądanie: przepuszcza tylko frontend i API stosu, kafle `tile.openstreetmap.org`
   zastępuje lokalnym PNG 1×1, a resztę blokuje i zapisuje. Po każdym teście sprawdza brak nieoczekiwanych blokad
   (oczekiwane deklaruje się jawnie przez `expectBlocked`).
2. **Backend** — każde żądanie `httpx` spoza zamrożonego katalogu (host, ścieżka albo parametry, np. niezamrożony identyfikator działki) dostaje HTTP 599, trafia
   na listę naruszeń, a test kończy się porażką (`expectBackendViolations` dla oczekiwanych). Dodatkowo sieć Compose jest `internal`.

Dowód: `egress-guard.spec.ts` — żądanie z przeglądarki do obcego adresu jest zablokowane i zapisane, a próba z backendu (`/__e2e/probe`) dostaje 599 i
pojawia się w `/__e2e/violations`.

## Katalog zamrożonych danych

| Działka (stała w `e2e_server.py`) | Źródło odpowiedzi | Scenariusze |
|---|---|---|
| `126105_9.0001.580/4` Kraków, Stare Miasto | realne ULDK, KIMPZP (HTML z aktem rastrowym), NMT REST, RU, ISOK, GDOŚ | po identyfikatorze, po adresie, klik na mapie, PDF/ZIP, częściowy wynik |
| `146510_8.0502.1/3` Warszawa, Śródmieście | realna geometria ULDK; strefy `1MN` (ok. 40%) i `2U` (ok. 60%) z lokalnego wydania MPZP zasianego przy starcie | wielostrefowość |
| `141801_4.0701.23/8` Góra Kalwaria | realne KIMPZP z wieloma aktami | listy aktów |
| `141801_4.0701.23/7` | **jedyna odpowiedź zbudowana ręcznie**: KIMPZP JSON `{"features":[],"vector_available":false}` (kontrakt jak w `tests/test_mpzp.py`) | ręczny symbol strefy |
| `141801_4.0701.9999/9` | realna odpowiedź ULDK „brak wyników” | 404 |
| `246101_1.0056.503/1` | ULDK HTTP 503 (jak w macierzy awarii) | 5xx z `request_id` |

Dopasowanie działki do żądania KIMPZP/NMT wynika z jej obrysu (`region`), więc klik na mapie i wybór adresu trafiają w tę samą zamrożoną działkę.
Adresy pochodzą z fixtures UUG (AU-113). Dokumenty uchwał to PDF zbudowane z realnych stron (`mpzp_live`).

## Zakres i ograniczenia (stan faktyczny)

* Konteksty P2 (rynek RCN, dodatkowe ograniczenia PGI/GIOŚ/ekoportal) są w stosie E2E **wyłączone** zmiennymi środowiskowymi — nie mają zamrożonych odpowiedzi,
  a ich żądania byłyby naruszeniami. Scenariusze ich nie dotyczą.
* Podgląd WMS planów zwraca przezroczysty kafel — mapa podstawowa i podkłady nie są sprawdzane pikselowo.
* Panel wyniku (AU-301): karta „Podsumowanie” jest domyślnie rozwinięta, a Geometria, Kompletność i świeżość danych, Źródła i Ostrzeżenia są zwinięte (przyciski `aria-expanded`). Scenariusze czytające te sekcje rozwijają je helperem `openSection` (`e2e/support/fixtures.ts`); `result-summary.spec.ts` sprawdza układ domyślny i obsługę klawiaturą. Wzorce `result-krakow-desktop/mobile`, `result-multi-zone-desktop`, `result-partial-desktop`, `manual-zone-desktop` i `basemap-orto-desktop` odnowiono (zmienił się układ panelu wyniku).
* Podkład ortofotomapy (AU-305): backend dostaje zamrożone realne kafle JPEG GetTile (trasa `orto_tile`: z14 i z19 z Krakowa dla pozostałych zoomów); przeglądarka pobiera je przez proxy backendu, a kafle OSM nadal podstawia Playwright. Scenariusz `basemap.spec.ts` sprawdza przełączenie bez przeładowania, atrybucję, brak żądań do Geoportalu, ten sam kadr, zapamiętany wybór i uszkodzony zapis w localStorage; wzorzec `basemap-orto-desktop.png`.
* Tryb ręcznego symbolu (`manual_zone_required`, `/analyze/resume`) **nie jest osiągalny z żadnego zapisanego HTML-a KIMPZP**: realne odpowiedzi z aktem rastrowym dają
  status „dostępny” (z dokumentem), a dokument bez symbolu — `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL`. Scenariusz używa więc kontraktu JSON z testów jednostkowych
  (patrz tabela). Do rozstrzygnięcia przez właściciela: czy to zamierzone zachowanie produkcyjne.
* Warszawa jest wielostrefowa tylko dzięki lokalnemu wydaniu MPZP zasianemu przy starcie serwera (realny obrys działki, udziały zadane); żadne realne źródło nie
  zwraca wielu stref dla zamrożonej działki.

## Regresja wizualna

Zrzuty w `frontend/e2e/__screenshots__/` (11 wzorców, w tym `basemap-orto-desktop.png`; pozostałe 10: desktop 1280×800 — stan początkowy, podpowiedzi, wynik, wielostrefowość, wynik częściowy, 404, formularz ręczny;
mobile 375×812 — stan początkowy, podpowiedzi, wynik). Próg: `maxDiffPixelRatio` 0,002 i `threshold` 0,2 na piksel (`playwright.config.ts`). Deterministyczność:
obraz Playwright z przypiętą wersją i zestawem czcionek, Chromium z programowym WebGL (SwiftShader), czas zamrożony na 2026-12-08 10:00 (strefa Europe/Warsaw, język pl-PL),
`reducedMotion`, wstrzyknięty CSS wyłączający animacje i przejścia, kafle podstawowe lokalne. Wzorce odnawia się wyłącznie w tym samym obrazie
(`E2E_ARGS=--update-snapshots`); zrzuty z innego systemu lub czcionek nie będą zgodne.

## Scenariusze (27 testów)

Po identyfikatorze; po adresie (lista podpowiedzi widoczna i niezasłonięta wg `document.elementFromPoint`); klik na mapie; 404 oraz 5xx z kodem zgłoszenia równym `X-Request-ID`;
ręczny symbol strefy; wielostrefowość; wynik częściowy (ISOK niedostępny — sekcja powodziowa to „brak danych”, nie „brak ograniczenia”); pobranie PDF i pakietu audytowego
(SHA-256 z nagłówka, manifestu ZIP i obliczony; treść PDF zgodna z panelem i bazą); mobile 375×812; dwa testy blokady egressu; dwa testy zasłonięć kontrolek; determinizm; podkład ortofotomapy (2 testy); 10 testów wizualnych.

## Znane uwagi

* Test zasłonięć znalazł błąd produkcyjny: na pulpicie 1280×800 przycisk „Dodaj do terenu” w panelu wyszukiwania był przykryty przez panel POG. Poprawiono
  `max-height` kontrolek mapy (`frontend/app/globals.css`).
* Na mobile stos wyniku (z-index 7) nachodzi na górę panelu POG: `max-height` kontrolek mapy (45vh) przekracza rezerwę 160 px. Niezmienione — decyzja o układzie należy do właściciela.
* Dla Krakowa NMT zwraca `NMT_RELIEF_WARNING` (siatka WCS nie zgadza się z zamrożonym REST) — to znane zachowanie zamrożonych danych, nie błąd.
