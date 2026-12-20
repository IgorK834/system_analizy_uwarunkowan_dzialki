# Operacje: indeks offline aktów MPZP i kolejka przeglądu (MP-06)

Decyzja architektoniczna i model danych: [ADR-037](../adr/ADR-037-indeks-offline-aktow-mpzp-wersje-i-kolejka-przegladu.md) (aneks „Przyrost 2”:
dzierżawy, stan „niezweryfikowana”, lister RU, przenoszenie przeglądów, odsiew fragmentów symboli). Odczyt w analizie
jest **domyślnie wyłączony** (`MPZP_INDEX_ENABLED=false`, decyzja właściciela pkt 19); wsad i kolejka przeglądu działają niezależnie od flagi.

## Przepływ

1. **Analiza** (flaga włączona): dla aktu z aktywną wersją w indeksie sekcja MPZP pochodzi z indeksu (bez pobierania dokumentu i parsowania),
   a każda wartość ma `index_ref` (wersja aktu, data odczytu, status przeglądu, oznaczenie dla użytkownika). Akt spoza indeksu — dotychczasowy tor
   w żądaniu bez zmian, a akt trafia do kolejki (`not_in_index`, `invalidated`, `symbol_not_in_index`); powtórne prośby zwiększają licznik ruchu.
2. **Wsad** zaindeksuje akty z kolejki: najpierw największy ruch.
3. **Cykliczne `recheck`** (co 24 h) pobiera dokumenty znanych aktów i porównuje odcisk; zmiana skrótu dokumentu albo nowy akt zmieniający
   unieważnia wersję (analiza przestaje ją serwować od razu), nowy odczyt tworzy wersję i zaczyna od `auto`/`needs_review`.
   **Dokument niedostępny nie unieważnia wersji** (decyzja właściciela pkt 11): każda nieudana próba zwiększa licznik w bazie, a po 3 kolejnych
   wersja jest „niezweryfikowana od <data ostatniego udanego sprawdzenia>” — widać to w `index_ref` (`unverified_since`, `verification_label`)
   i w ostrzeżeniu `MPZP_INDEX_UNVERIFIED`; udany odczyt zdejmuje stan i zeruje licznik. Nieudana próba liczy się jak próba: `recheck`
   nie ponawia aktu wcześniej niż po 24 h od ostatniej próby, więc „3 kolejne próby” to co najmniej 3 doby.
4. **Przegląd**: wartości `needs_review` (sprzeczne kandydatury, niska pewność, skan, zakres nierozstrzygnięty, wartość z modelu) czekają w kolejce;
   decyzja `approve` / `reject` / `correct` / `reopen` z obowiązkowym uzasadnieniem trafia do dziennika (`mpzp_index_review_events`).
   Gdy akt dostaje nową wersję, decyzja `reviewed` **przechodzi** na wartość o tej samej strefie, wartości, jednostce, warunku i tym samym cytacie
   (po normalizacji spacji): wartość jest `reviewed` z odnośnikiem `carried_from_value_id` do decyzji źródłowej (w odpowiedzi
   `index_ref.review_carried_from`) i wpisem `carry` w dzienniku. Gdy ta sama para strefa–parametr ma inny odczyt, wartość wraca do kolejki
   (`needs_review`, flaga `review_not_carried`, wpis `carry_denied` z listą różnic).
5. **Lister aktów gminy** (`index --teryt`) zasila kolejkę aktami obowiązującymi z RU (patrz niżej).

## Polecenia (CLI)

Z kontenera backendu (`docker compose run --rm backend python -m app.modules.planning mpzp-index …`; baza z `DATABASE_URL`).
Kod wyjścia `0` — bez błędów, `1` — co najmniej jeden akt się nie powiódł albo decyzja odrzucona, `2` — błąd użycia; stdout to jedna linia JSON.

```bash
# lista obowiązujących aktów gminy z RU WFS app-mpzp → kolejka (powód ru_listing); TERYT = 6 cyfr, jak w przestrzeni nazw aktu RU
python -m app.modules.planning mpzp-index index --teryt 246101
python -m app.modules.planning mpzp-index index --teryt 246101 --dry-run   # tylko pokaż, nic nie wstawiaj
# jeden akt (act-key = identyfikator jak w analizie; --symbol dopina symbole, których odkrywanie nie znalazło)
python -m app.modules.planning mpzp-index index --act-key 'mpzp-document:https://…/uchwala.pdf' --url https://…/uchwala.pdf --teryt 1261059
# lista aktów z pliku JSON (lista obiektów ActIndexSpec: act_key, document_url, teryt, title, ru_dates, amending_documents, symbols_hint)
python -m app.modules.planning mpzp-index index --spec-file akty.json
python -m app.modules.planning mpzp-index drain-queue --limit 50 --teryt-prefix 1261 --lease-seconds 1800
python -m app.modules.planning mpzp-index recheck --older-than-hours 24 --limit 500
python -m app.modules.planning mpzp-index review-list --limit 50
python -m app.modules.planning mpzp-index review approve 123 --actor anna --reason "zgodne z cytatem na s. 8"
python -m app.modules.planning mpzp-index review correct 124 --actor anna --reason "OCR: 40 zamiast 4O" --value 40 --unit deg
python -m app.modules.planning mpzp-index stats
```

`--no-ocr` pomija OCR (skan zostaje bez odczytu). Parser jest zawsze deterministyczny (`v3`), bez modelu językowego.

`stats` zwraca oprócz liczb przeglądu: `queue` (wpisy wg stanu), `queue_leased`, `acts_leased`, `acts_failing` (akty z niezerowym licznikiem porażek),
`versions_unverified` (aktywne wersje „niezweryfikowane od …”), `skipped_symbols` (symbole pominięte jako fragmenty, patrz niżej)
i `reviews_carried` (wartości z przeniesioną decyzją).

### Lister aktów gminy z RU

`index --teryt <6 cyfr>` używa adaptera RU (`ru_mpzp_acts`, ten sam klient `OgcClient` co analiza; nie powstał nowy klient) z filtrem FES po przestrzeni nazw
identyfikatora aktu (`…/<TERYT>-MPZP`, np. `PL.ZIPPZP.2617/246101-MPZP`). Dla aktów obowiązujących (`binding`/`unknown` na dziś; projekty i akty
uchylone są pomijane z licznikiem `skipped_*`) adres dokumentu wyznacza `select_document_candidate` — ta sama funkcja i ten sam klucz aktu
(`bounded_act_identifier`) co w analizie. Do kolejki trafiają akty z adresem tekstu planu (nie uchwały o przystąpieniu), niezaindeksowane pod tym samym adresem i tym
samym zbiorem aktów zmieniających. Wynik JSON zawiera `stats` (znalezione, obowiązujące, wpisane, pominięte wg powodu, duplikaty), `issues` i `queue`
(`queued`/`already_queued`/`already_indexed`). Odpowiedź RU z błędem albo niepełna **nie jest „gminą bez aktów”**: kod wyjścia `1` i `error`/`complete: false`.

Uwagi: (1) TERYT w przestrzeni nazw RU to kod gminy z 6 cyfr (Bielsko-Biała `246101`), a w identyfikatorze działki bywa kod dzielnicy
(Kraków: działka `126105_9…`, ale akt Wzgórza Wawelskiego ma przestrzeń nazw `126101-MPZP`) — do listowania podaje się kod z przestrzeni nazw aktu.
(2) Zapytanie z filtrem nie było sprawdzone na żywej usłudze (praca bez sieci, testy na zamrożonych odpowiedziach z 2026-10-10); gdyby serwer
filtr zignorował, adapter odrzuci obce akty i zgłosi `MPZP_RU_NAMESPACE_FILTER_IGNORED`, a zbyt duża odpowiedź skończy się `MPZP_RU_LIMIT_EXCEEDED`.
Pierwsze uruchomienie warto zrobić z `--dry-run` i sprawdzić licznik `found`.

### Dzierżawy (równoległe uruchomienia)

`drain-queue` i `recheck` biorą wpisy atomowo (`SELECT … FOR UPDATE SKIP LOCKED`) i zapisują dzierżawę z terminem wygaśnięcia (domyślnie 1800 s,
`--lease-seconds`): wpis kolejki oraz akt są dzierżawione, więc dwa procesy (także `drain-queue` razem z `recheck`) nie biorą tego samego aktu. Akt, który
dzierżawi inny proces, wraca do kolejki bez zmian (`skipped_leased` w wyniku, licznik `skipped_leased`). Proces, który padł, nie blokuje aktu na zawsze —
dzierżawa wygasa. Brak odnawiania dzierżawy w trakcie pracy: akt, którego odczyt trwa dłużej niż `--lease-seconds`, może zostać przejęty (wynik jest
idempotentny — kosztem zmarnowanej pracy), więc dla dużych skanów z OCR warto podnieść `--lease-seconds`.

### Fragmenty symboli w indeksie

Przy indeksowaniu całego aktu symbole odkryte przez parser (słownik symboli aktu) są filtrowane w warstwie indeksu (słownik i parser bez zmian): symbol jest
pomijany, gdy jest fragmentem innego symbolu słownika (`1KD` + `L1/2` obok `1KDL1/2`, Legnica) **i** nie ma własnej sekcji ani jawnego wpisu w liście
(„… symbolem X ustala się”, „w terenie X – …”, „Teren X”). Symbole z podpowiedzi analizy są chronione. Pominięte symbole (z powodem
`fragment_of_compound_symbol` i symbolem nadrzędnym) są zapisane przy wersji (`skipped_symbols`), zwracane w wyniku wsadu i sumowane w `stats`.
Analiza pytająca o fragment dostaje „symbol spoza indeksu”, czyli tor w żądaniu — jak dotąd.

## Uruchamianie cykliczne (do skopiowania przez właściciela)

**2026-12-06:** wpisy są w szablonie [`deploy/cron/dzialki-mpzp.cron`](../../deploy/cron/dzialki-mpzp.cron) razem ze strażnikiem schematu RU (pkt 12) i
odświeżaniem wykazu gmin RU (pkt 3.6); lista gmin listera — `deploy/cron/mpzp-lister-teryt.txt`. Instalator `scripts/install_mpzp_cron.sh` domyślnie tylko
pokazuje blok, `--apply` wpisuje go do crontab bieżącego użytkownika (idempotentnie, między znacznikami `BEGIN/END dzialki-mpzp`), `--remove` usuwa.
Na serwerze uruchomić jako użytkownik z dostępem do dockera, z `--log-dir /var/log/dzialki`.

Zadania nie są instalowane przez repozytorium (bez workflow GitHub i bez crona w obrazie) — wpisy poniżej to propozycja do crona hosta (decyzja
właściciela pkt 11: `recheck` co 24 h). Ścieżka repozytorium i polecenie `docker compose` zależą od serwera; `-T` wyłącza TTY. Uruchomienia mogą się
nakładać — dzierżawy chronią przed podwójną pracą.

| Polecenie | Częstotliwość | Po co |
|---|---|---|
| `recheck` | raz na dobę (np. 03:15) | wykrycie zmiany dokumentu w ≤ 24 h, liczniki porażek i stan „niezweryfikowana” |
| `drain-queue` | co godzinę (np. :20) | indeksowanie aktów zgłoszonych przez analizę i listerów |
| `index --teryt …` | raz w tygodniu dla gmin z ruchem | nowe akty gminy z RU trafiają do kolejki |
| `stats` | po `recheck` (do alertu) | `versions_unverified` > 0 oznacza dokument niedostępny od ≥ 3 prób |

```cron
# /etc/cron.d/dzialki-mpzp-index  (użytkownik z dostępem do dockera; ścieżkę /opt/dzialki zmienić na właściwą)
15 3 * * *   deploy  cd /opt/dzialki && docker compose run --rm -T backend python -m app.modules.planning mpzp-index recheck --limit 500 >> /var/log/dzialki/mpzp-recheck.log 2>&1
20 * * * *   deploy  cd /opt/dzialki && docker compose run --rm -T backend python -m app.modules.planning mpzp-index drain-queue --limit 50 >> /var/log/dzialki/mpzp-drain.log 2>&1
30 4 * * 1   deploy  cd /opt/dzialki && docker compose run --rm -T backend python -m app.modules.planning mpzp-index index --teryt 246101 >> /var/log/dzialki/mpzp-lister.log 2>&1
45 3 * * *   deploy  cd /opt/dzialki && docker compose run --rm -T backend python -m app.modules.planning mpzp-index stats >> /var/log/dzialki/mpzp-stats.log 2>&1
```

Kody wyjścia: `0` — bez błędów; `1` — co najmniej jeden akt się nie powiódł (przy niedostępnym dokumencie to normalne do czasu naprawy źródła — nie traktować jako
awarii zadania); `2` — błąd użycia (to alarmować). Alert o starzeniu: `versions_unverified` w wyniku `stats`. Dziennik `stats` z jednego dnia wystarcza
do wykresu liczby aktów niezweryfikowanych. Katalog `/var/log/dzialki` trzeba założyć; rotację logów zapewnia `logrotate` hosta.

## API przeglądu (klucz `X-Admin-Key`, jak panel importów)

| Metoda | Ścieżka | Opis |
|---|---|---|
| `GET` | `/api/v1/operations/mpzp-review/queue?limit&offset&teryt_prefix&sort` | wartości `needs_review` aktywnych wersji: cytat, strona, zakres znaków, adres dokumentu, powody, `page_quality`, `has_evidence`, `act_request_count`; `sort` = `default` (akt/strefa) \| `page_quality` (najsłabsza strona najpierw) \| `act_traffic` (najczęściej zgłaszany akt najpierw); `counts` wg statusu |
| `POST` | `/api/v1/operations/mpzp-review/values/{id}/decision` | `{"action": "approve\|reject\|correct\|reopen", "reason": "…", "normalized_value"?, "unit"?}`; operator z klucza; 422 — brak uzasadnienia/zła korekta, 409 — wartość nieistnieje albo wersja nieaktywna |
| `GET` | `/api/v1/operations/mpzp-review/values/{id}/evidence.png` | MP-08: wycinek strony skanu z wartością (pas pełnej szerokości wokół `evidence_region`); dokument pobierany ponownie i sprawdzany skrótem wersji — 404 wartość nie ze skanu / bez obszaru, 409 dokument zmieniony, 502 dokument niedostępny; obraz nie jest zapisywany |

Bez skonfigurowanego `ADMIN_API_KEYS` endpointy są wyłączone (403, fail closed). Limit zapytań działa przed sprawdzeniem klucza.

## Konfiguracja

| Zmienna | Domyślnie | Znaczenie |
|---|---|---|
| `MPZP_INDEX_ENABLED` | `false` | odczyt sekcji MPZP z indeksu i wpisywanie aktów spoza indeksu do kolejki |
| `MPZP_INDEX_SHOW_NEEDS_REVIEW` | `true` | polityka publikacji (decyzja D-1): `false` ukrywa wartości `needs_review` do czasu przeglądu |

## Pomiar czasu sekcji z indeksu (kryterium p95 < 2 s)

Test `tests/test_mpzp_index.py::test_index_section_latency_p95_is_below_two_seconds` indeksuje 8 aktów korpusu `mpzp_live` (w tym Kraków: 99 stron,
6 stref), a potem 120 razy mierzy ścieżkę odczytu analizy: `_parse_document_with_audit` z indeksu + mapowanie stref na API z kontraktem stanu
i `index_ref`, przy bazie PostGIS w tym samym kontenerze. Wynik pomiaru z 2026-11-24 i warunki są w raporcie zadania (MP-06); liczbę można odtworzyć
poleceniem `pytest -s -k latency tests/test_mpzp_index.py`. To pomiar lokalny na zamrożonych danych, nie na ruchu produkcyjnym (sieć do bazy, równoległość).

## Zmiana źródła w ≤ 24 h

Test `test_changed_source_document_invalidates_the_version_and_the_new_value_is_served` i `test_recheck_finds_only_stale_acts_and_detects_the_change`
na zamrożonej zmianie dokumentu pokazują: po zmianie skrótu stara wersja jest `invalidated` (powód `document_changed`), a analiza serwuje nową wartość.
Gwarancja „≤ 24 h” zależy od uruchamiania `recheck` co najwyżej co 24 h; harmonogram BK-806 nie jest podłączony — `recheck` i `drain-queue` uruchamia
cron hosta (sekcja „Uruchamianie cykliczne” wyżej).

## Ograniczenia (stan po przyroście 2)

- Odsiew fragmentów symboli jest zachowawczy (ADR-037, aneks): usuwa tylko symbole będące częścią innego symbolu słownika i bez własnej sekcji; inne fałszywe symbole
  (np. słowo pospolite uznane za symbol) zostają, dopóki nie poprawi ich słownik symboli (MP-04).
- Harmonogram BK-806 (partycje źródło+TERYT, backoff, alert o starzeniu) nie jest podłączony; w zamian cron hosta i `stats`.
- Lister nie sprawdza żywej usługi RU w testach (zamrożone odpowiedzi); filtr po przestrzeni nazw wymaga potwierdzenia przy pierwszym uruchomieniu (`--dry-run`).
- Dzierżawy nie są odnawiane w trakcie pracy (patrz wyżej).
- Brak UI przeglądu; frontend dostał tylko typy `index_ref` (bez wyświetlania oznaczeń).

## Uchwały zmieniające (MP-18, od 2026-12-06)

Gdy akt ma zmiany (`amending_documents` z adresem tekstu z RU/KIMPZP), `index_act` pobiera ich teksty tym samym klientem co dokument bazowy i ustala strefy
objęte zmianą ([ADR-038](../adr/ADR-038-tabele-skany-zmiany-planu-i-wykaz-gmin-ru.md) § 4). W kolejce przeglądu powody `amended_zone` (strefa zmieniona),
`from_amendment` (wartość z nowego brzmienia przepisu), `amendment_scope_unresolved` i `amendment_text_unavailable` (cały akt do przeglądu). Znacznik strefy:
`mpzp_index_zones.zone_payload -> 'amendment'`. Niedostępny tekst zmiany nie przerywa indeksowania — przy następnym `recheck` (inna wersja odczytu albo nowy
skrót) akt jest czytany ponownie.


## Próbny wsad na żywo (2026-12-06, izolowany stos testowy)

* `index --teryt 246101 --dry-run` (lister RU): **niepowodzenie** — WFS `app-mpzp` przekraczał limit czasu (`MPZP_RU_TRANSPORT_ERROR`), jak cały dzień
  (`GetFeature` 504 przy działającym `GetCapabilities`); wynik `complete: false`, kod 1 — lister nie udaje „gminy bez aktów”.
* `index --act-key … --url …` (adres z BIP i dziennika urzędowego, bez OCR): Pisz XXI/232/20 — 230 stref, 2 707 wartości, 920 `needs_review`;
  Ruciane-Nida LXXIV/686/2023 — 5 stref, 16 wartości, 0 do przeglądu. `stats`: 2 akty, 0 niezweryfikowanych, kolejka pusta.
* Wniosek: wsad i zapis działają na prawdziwych dokumentach; kolejka przeglądu dużego planu (920 wartości jednego aktu) pokazuje, że przed włączeniem
  indeksu (pkt 19) potrzebny jest UI przeglądu albo zawężenie przeglądu do gmin z ruchem (raport `research/mpzp-gaps-remediation-report.md`, L3 i L8).
