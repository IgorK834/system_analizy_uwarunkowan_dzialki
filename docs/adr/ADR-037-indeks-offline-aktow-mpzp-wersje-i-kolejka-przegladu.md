# ADR-037 — Indeks offline aktów MPZP: wersje, status przeglądu, kolejka i odczyt w analizie

Status: przyjęta technicznie 2026-11-24 (MP-06, pierwszy przyrost); drugi przyrost 2026-11-25 — patrz [aneks „Przyrost 2”](#aneks-przyrost-2-2026-11-25). Decyzje D-1…D-5 rozstrzygnął właściciel 2026-11-25 ([rejestr decyzji](../research/mpzp-owner-decisions-2026-11-25.md): pkt 10, 11, 19, 20); nowe punkty do potwierdzenia: D-6…D-10 w aneksie.
Powiązane: [ADR-035](ADR-035-kontrakt-stanu-parametrow-i-ustalen-opisowych-mpzp.md) (stan pary strefa–parametr, ustalenia opisowe),
[ADR-036](ADR-036-ru-kanal-adresu-aktu-lancuch-aktow-i-provenance-dokumentu.md) (adres dokumentu z RU, łańcuch aktów, `select_document_candidate`),
[ADR-033](ADR-033-harmonogram-importu-krajowego.md) (harmonogram partycji źródło+TERYT), badanie
[mpzp-parser-improvement-report.md](../research/mpzp-parser-improvement-report.md) (B.6, D.1, D.3 pozycje 5, 6, 9), zadanie
[mpzp-parser-backlog.md](../research/mpzp-parser-backlog.md) (MP-06), operacje: [mpzp-index.md](../operations/mpzp-index.md).

## Kontekst

Sekcja MPZP kosztuje w żądaniu 90–113 s dla Krakowa (pobranie dokumentu, ekstrakcja tekstu, OCR, parsowanie), a błąd odczytu
powtarza się przy każdej analizie tego samego aktu i nie ma gdzie go naprawić. Raport B.6 rekomenduje tor dwutorowy: indeks offline
jako źródło podstawowe (akt → wersja → strefa → parametr → dowód → status przeglądu), a w żądaniu tylko tor deterministyczny dla
aktu spoza indeksu, z jednoczesnym wstawieniem aktu do kolejki. Model językowy działa wyłącznie offline (MP-07; tu go nie ma).

## Decyzje

### 1. Model danych (migracja `047_mpzp_index`)

```
mpzp_index_acts (act_key UNIQUE, teryt, ru_identifier, kimpzp_identifier, title, document_url, last_checked_at)
 └─ mpzp_index_versions (document_sha256, version_fingerprint UNIQUE per akt, parser_mode/version, parse_status, parse_warnings,
 │                       ru_dates, amending_documents, status active|superseded|invalidated, read_at, invalidation_reason)
 │   └─ mpzp_index_zones (zone_symbol, zone_evidence, parameter_statuses = migawka kontraktu ADR-035)
 │       └─ mpzp_index_values (parametr, wartość, jednostka, warunki, value_kind, contract_status, dowód: strona + cytat +
 │                             char_start/char_end + blok, zakres, pewność, payload = pełny MpzpParameter,
 │                             review_status, review_flags, reviewed_by/at, review_reason, correction)
 │           └─ mpzp_index_review_events (kto, kiedy, akcja, status przed/po, uzasadnienie, korekta)  — dziennik
mpzp_index_queue (act_key, spec, reason, request_count, state pending|done|failed)   — kolejka indeksowania wg ruchu
```

* **Klucz aktu** = `bounded_act_identifier(plan_id, url)` — ten sam, którego używa orkiestrator jako `planning_act_identifier`, więc wsad i analiza
  trafiają w ten sam wiersz bez tłumaczenia identyfikatorów. TERYT gminy (7 cyfr) pochodzi z identyfikatora działki; bywa `NULL` (ręczne
  wpisy).
* **Wersja** = (skrót SHA-256 bajtów dokumentu, zbiór `dokumentZmieniajacy`, wersja parsera). Odcisk (`version_fingerprint`) jest unikalny na akt;
  w danym momencie najwyżej jedna wersja jest `active` (częściowy indeks unikalny). Daty z RU (`obowiązuje od/do`, data uchwały, status
  surowy) są zapisane przy wersji jako migawka.
* **Wartość** niesie pełny `MpzpParameter` (`payload`), więc odczyt odtwarza wynik parsera bez utraty pól; kolumny relacyjne służą do
  zapytań (kolejka przeglądu, statystyki). **Przechowujemy cytaty i zakresy znaków, nie tekst dokumentu** — pełny tekst zostaje u źródła,
  indeks trzyma skrót (patrz D-4 o podstawie prawnej).
* **Status przeglądu** wartości: `auto` (odczyt deterministyczny bez przeglądu), `auto_agreed` (dwa niezależne odczyty zgodne — nadaje je
  dopiero MP-07/MP-08, w tym przyroście nie powstaje), `needs_review`, `reviewed`, `rejected`. Każda zmiana to wiersz dziennika
  z operatorem, czasem i uzasadnieniem (obowiązkowym).
* **Początkowy status** (`initial_review_status`): `needs_review`, gdy zachodzi co najmniej jedno z: `conflict` (sprzeczne kandydatury),
  `low_confidence` (pasmo `low` z kalibracji PV3-09), `scanned` (tekst z OCR), `scope_fallback` (zakres nierozstrzygnięty), `ai_candidate`
  (wartość z modelu). Powody są zapisane w `review_flags`. Pozostałe wartości to `auto`.

### 2. Reguły unieważnienia i idempotencja

`decide_reindex` (czysta funkcja) porównuje obserwację ze stanem indeksu:

| Obserwacja | Decyzja |
|---|---|
| ten sam skrót, te same zmiany aktu, ta sama wersja parsera | `unchanged` — **żadnej nowej wersji**, tylko `last_checked_at` |
| inny skrót dokumentu | wersja aktywna → `invalidated` (`document_changed`), nowy odczyt |
| nowy `dokumentZmieniajacy` (zbiór zmian się różni) | `invalidated` (`amendment_added`), nowy odczyt |
| inna wersja parsera | nowa wersja bez unieważniania powodu prawnego (`parser_changed`); stara przechodzi w `superseded` |
| odcisk znany z historii (dokument wrócił do dawnej treści) | reaktywacja tamtej wersji wraz z jej przeglądami |

Unieważnienie następuje **przed** nowym odczytem: jeśli odczyt się nie powiedzie, akt zostaje bez aktywnej wersji i analiza idzie torem w żądaniu
(oraz wpisuje akt do kolejki z powodem `invalidated`) — nigdy nie serwujemy tekstu, o którym wiemy, że się zmienił.
Wykrywanie zmiany to cykliczne `recheck` (domyślnie akty nieweryfikowane od ≥ 24 h): pobranie dokumentu i porównanie odcisku bez parsowania,
więc zmiana jest widoczna w indeksie najpóźniej przy następnym przebiegu; przy przebiegu co ≤ 24 h spełnia to kryterium „≤ 24 h”.
**Przeglądy nie przechodziły na nową wersję** w pierwszym przyroście (konserwatywnie): nowy odczyt zaczynał od `auto`/`needs_review`. Od przyrostu 2 decyzja
przechodzi przy identycznym odczycie (aneks, sekcja D).

### 3. Zadanie wsadowe

`python -m app.modules.planning mpzp-index index|drain-queue|recheck` (kod: `app/services/mpzp_index.py`, `app/modules/planning/api/mpzp_index_cli.py`).
Dla aktu: pobranie dokumentu wstrzykiwanym `fetcher` (domyślnie `fetch_mpzp_document` z walidacją SSRF), parsowanie `parse_mpzp_document(…, [], ocr, mode="v3")` — symbole
stref **odkrywane w dokumencie** (wszystkie strefy aktu), bez modelu; symbole z podpowiedzi (np. z KIMPZP), których nie odkryto, dopina
drugi przebieg. Wynik: strefy + wartości + migawka kontraktu stanu parametrów. Kolejka (`mpzp_index_queue`) liczy prośby (`request_count`), więc
najpierw indeksowane są akty o największym ruchu. Wpis kolejki jest `pending` → `done|failed`; powtórna prośba o akt `failed` tworzy nowy wpis.
Równoległe procesy mogłyby zaindeksować ten sam akt dwa razy — wynik jest idempotentny (odcisk), więc skutkiem jest tylko zmarnowana praca;
dzierżawy wpisów kolejki i aktów wprowadził przyrost 2 (aneks, sekcja B); podłączenie źródła `mpzp_index` do harmonogramu BK-806 pozostaje otwarte.

### 4. Odczyt w analizie (flaga `MPZP_INDEX_ENABLED`, domyślnie wyłączona)

W `_parse_document_with_audit` (jedno miejsce dla toru wektorowego i toru kandydata dokumentu): gdy flaga jest włączona i akt ma aktywną wersję,
a indeks zna **wszystkie** symbole, o które pyta analiza — wynik parsera jest odtwarzany z indeksu (bez pobierania i parsowania) i przechodzi dokładnie
ten sam kod mapowania na strefy API i kontraktu stanu (ADR-035) co wynik z toru w żądaniu. Inaczej (akt nieznany, wersja unieważniona, brak symbolu
w indeksie) działa dotychczasowy tor w żądaniu bez zmian, a akt trafia do kolejki z powodem `not_in_index` / `invalidated` / `symbol_not_in_index`.
Symbol nieznany indeksowi to pudło całości, bo parser w żądaniu z podanym symbolem szuka go aktywnie, a indeks odkrył tylko symbole rozpoznane
samodzielnie — nie wolno twierdzić „brak w dokumencie”. Błąd indeksu (baza) nigdy nie psuje analizy: wraca tor w żądaniu.

### 5. Kontrakt odpowiedzi (`MPZP_RESULT_SCHEMA_VERSION` 3.2 → 3.3)

Nowy, opcjonalny model `MpzpIndexRef` (`version_id`, `value_id`, `read_at`, `review_status`, `review_label`, `document_sha256`) w polu `index_ref`:
`parameters[]`, `parameter_statuses[].values[]`, `descriptive_provisions[]`. Wartość z toru w żądaniu nie ma `index_ref` (pole pomijane w JSON dla
`parameters[]`). Ostrzeżenie informacyjne `MPZP_INDEX_SERVED` mówi, że sekcja pochodzi z indeksu. Zapis 3.2 nie jest trafieniem cache. (Wersja 3.3
obejmuje też opcjonalne pola odwołań z MP-11.)

### 6. Polityka publikacji (domyślna, do potwierdzenia — D-1)

| Status | Pokazujemy w analizie | Oznaczenie (`review_label`) |
|---|---|---|
| `reviewed` (zatwierdzona lub poprawiona) | tak; flaga `manual_review_required` wartości zdjęta | „przeglądnięte” |
| `auto`, `auto_agreed` | tak | „odczyt automatyczny” |
| `needs_review` | tak (`MPZP_INDEX_SHOW_NEEDS_REVIEW=true`) albo ukryta (`false`) | „wymaga przeglądu” |
| `rejected` | nigdy | — |

Para strefa–parametr, której jedyna wartość jest ukryta lub odrzucona, jest pokazywana wg kontraktu ADR-035 (brak wartości z powodem), nie jako
puste pole. Poprawka (`correct`) zmienia wartość i jednostkę, **zachowuje dowód** (cytat, strona, zakres znaków) i wymaga typu zgodnego z odczytem:
recenzent poprawia odczyt z tego samego cytatu, nie wpisuje wartości bez dowodu.

### 7. Kolejka przeglądu i dostęp

API: `GET /api/v1/operations/mpzp-review/queue` (wartości `needs_review` aktywnych wersji z cytatem, stroną, zakresem znaków i adresem dokumentu)
oraz `POST /api/v1/operations/mpzp-review/values/{id}/decision` (`approve|reject|correct|reopen` + uzasadnienie). Oba wymagają klucza
`X-Admin-Key` (ten sam mechanizm i fail-closed co panel importów BK-806), operator w dzienniku pochodzi z klucza, limit zapytań działa przed
sprawdzeniem klucza. Wartość z wersji nieaktywnej (po zmianie dokumentu) nie podlega przeglądowi (409). CLI `mpzp-index review-list|review` robi to samo
z powłoki. UI przeglądu (podgląd wycinka strony, praca zespołowa) poza zakresem tego przyrostu.

## Konsekwencje

* Dla aktów w indeksie sekcja MPZP to dwa zapytania SQL i odtworzenie modeli (pomiar w `docs/operations/mpzp-index.md`), zamiast dziesiątek sekund.
* Błąd odczytu jest naprawialny raz (korekta/odrzucenie) i audytowalny (dziennik), ale też **powielany**: do czasu przeglądu wartości `auto`
  z indeksu są pokazywane wszystkim użytkownikom aktu — stąd oznaczenie i decyzja D-1.
* Odczyt z indeksu nie zapisuje audytu stron/jednostek redakcyjnych (`persist_parser_audit`): dowodem jest cytat i zakres znaków w indeksie oraz
  skrót dokumentu; odczyt historyczny analizy nadal korzysta z jej snapshotu.
* Indeks jest zawsze v3 (deterministyczny); tor w żądaniu używa trybu z `MPZP_PARSER_MODE` (domyślnie `legacy`) — „wynik ten sam co do wartości” jest
  testowany przy `v3` po obu stronach. Po MP-13 (przełączenie domyślne) różnica zniknie.

## Do potwierdzenia przez właściciela

> **Rozstrzygnięcia** (rejestr `docs/research/mpzp-owner-decisions-2026-11-25.md`): D-1 — 2026-12-04 publikowane `auto` i
> `needs_review` z etykietami, `rejected` nigdy (pkt 22; wariant `auto_agreed` odpada, bo MP-08 nie ma drugiego odczytu, pkt 28);
> D-2 — przyjęte warunkowo 2026-11-25 (pkt 20, własny klucz operatora na recenzenta); D-3 — przyjęte warunkowo (pkt 19, flaga
> wyłączona); D-4 — **nadal otwarte** (prawnik, rejestr 3.2); D-5 — 24 h i bez wygaszania wersji (pkt 11 i 23).
> Przyrost 2: D-6 — 2026-12-04 potwierdzone (pkt 23); D-7, D-9, D-10 — przyjęte wg rekomendacji (pkt 33); D-8 — 2026-12-04
> wariant zachowawczy (pkt 24).


* **D-1 Polityka publikacji bez przeglądu.** Domyślnie: `reviewed` i `auto` z oznaczeniem „odczyt automatyczny”, `needs_review` z oznaczeniem „wymaga
  przeglądu” (przełącznik `MPZP_INDEX_SHOW_NEEDS_REVIEW`). Alternatywa (rekomendacja raportu D.3-6 dla pełnego modelu): publikować jako „odczyt
  automatyczny” tylko wartości zgodne w dwóch odczytach (`auto_agreed`), resztę po przeglądzie — wymaga MP-07/MP-08 i ludzi do kolejki.
* **D-2 Kto przegląda i jakim kanałem.** Klucze `ADMIN_API_KEYS` są kluczami operatorów; czy recenzenci dostają osobne klucze (rola), czy wystarczy
  obecny model „operator”? Czy dziennik decyzji ma być wymieniany z audytem (pakiet `verify_audit_package`)?
* **D-3 Włączenie odczytu z indeksu.** Flaga jest domyślnie wyłączona; włączenie na środowisku produkcyjnym po zaindeksowaniu aktów z największym ruchem i
  po przeglądzie wstępnym kolejki (kryterium jakości „sparowane” z MP-01 wymaga zbioru ślepego, którego nie ma).
* **D-4 Podstawa prawna przechowywania cytatów i skrótów** (raport D.3-9, `[niezweryfikowane]`): indeks przechowuje cytaty (fragmenty uchwał), zakresy znaków i
  SHA-256, nie całe dokumenty. Do potwierdzenia z prawnikiem, zwłaszcza dla dokumentów z serwisów komercyjnych (np. wydawcy aktów) — adres z RU/BIP
  jest preferowany.
* **D-5 Częstotliwość ponownego sprawdzenia** (domyślnie 24 h) i polityka dla aktu, którego dokument jest niedostępny: dziś `failed` w kolejce i
  ostatnia wersja aktywna zostaje, dopóki nie wykryjemy zmiany; czy po N dniach niedostępności wygaszać wersję?

## Kolejne kroki (poza pierwszym przyrostem)

1. Podłączenie źródła `mpzp_index` do harmonogramu BK-806 (partycje źródło+TERYT, backoff, alert o starzeniu). **Dzierżawy i lister aktów gminy z RU zrobione w przyroście 2**; harmonogram BK-806 zastąpił cron hosta (`docs/operations/mpzp-index.md`).
2. ~~Przenoszenie przeglądów między wersjami~~ — zrobione w przyroście 2 (reguła: ta sama strefa, wartość, jednostka, warunek i cytat po normalizacji spacji; zakres znaków nie jest porównywany, bo przesuwa się przy każdej zmianie tekstu).
3. UI przeglądu z podglądem wycinka strony (MP-08 dostarcza obraz dla skanów) i pracą zespołową.
4. Test sparowany „jakość z indeksu ≥ jakość z toru w żądaniu” na zbiorze ślepym (MP-01); na zamrożonym `mpzp_live` test równości wartości jest w repozytorium.
5. `auto_agreed` z MP-07/MP-08; przeniesienie wartości z modelu jako `ai_candidate` → `needs_review`.

## Aneks „Przyrost 2” (2026-11-25)

Zakres: eksploatacja cykliczna indeksu (decyzja właściciela pkt 11), dzierżawy kolejki, lister aktów gminy z RU, przenoszenie przeglądów na nową wersję
aktu, odsiew fragmentów symboli. Model danych: migracja `048_mpzp_index_ops` (tylko kolumny; nic nie ginie przy `downgrade` poza nowymi danymi).
Kod: `domain/mpzp_index.py` (reguły czyste), `domain/mpzp_index_symbols.py` (filtr symboli), `infrastructure/mpzp_index_repository.py` (SQL),
`services/mpzp_index.py` (wsad, dzierżawy, przenoszenie), `services/mpzp_index_lister.py` (lister RU), `infrastructure/ru_mpzp_acts.py`
(`fetch_municipality_acts`), CLI `mpzp_index_cli.py`. Testy: `test_mpzp_index_ops.py`, `test_mpzp_index_ops_domain.py`, `test_migration_048.py`.

### A. Dokument niedostępny: „niezweryfikowana od <data>” (pkt 11)

* `recheck` uruchamia się co 24 h. Jest liczony po **ostatniej próbie** (udanej albo nie), nie po ostatnim sukcesie: akt, którego dokument padł, nie jest ponawiany
  częściej niż co 24 h, więc „3 kolejne próby” to co najmniej trzy doby (a nie trzy próby w godzinę przy częstym cronie).
* Kolumny `mpzp_index_acts`: `consecutive_failures`, `last_failure_at`, `last_failure_error`, `unverified_since`. Porażka pobrania **nie unieważnia wersji**
  i nie zmienia `last_checked_at` (to data ostatniego UDANEGO sprawdzenia). Trzecia kolejna porażka ustawia `unverified_since` = `last_checked_at`
  (a gdy go nie było — data odczytu aktywnej wersji); kolejne porażki nie przesuwają daty. Udany odczyt (także `unchanged`, `reactivated` i nowa wersja)
  zeruje licznik i zdejmuje stan.
* Stan jest widoczny w odpowiedzi: opcjonalne `index_ref.unverified_since` i `index_ref.verification_label` („niezweryfikowana od 2026-11-20”) przy każdej
  wartości z tej wersji oraz ostrzeżenie `MPZP_INDEX_UNVERIFIED` (severity `warning`) obok `MPZP_INDEX_SERVED`. Wartości nadal są serwowane — to
  oznaczenie, nie wygaszenie (decyzja pkt 11: „brak nagłego znikania danych przy awarii BIP”). Wygaszanie po N dniach pozostaje poza zakresem.
* Licznik rośnie przy każdej nieudanej próbie pobrania w `index_act` (także z `drain-queue` i `index`), nie tylko w `recheck`. Awaria parsera nie jest porażką
  pobrania: wyjątek w jednym akcie zatrzymuje ten akt (`failed`, `error:<typ>`), nie cały przebieg.

### B. Dzierżawy

Kolumny `lease_owner`/`lease_expires_at` w `mpzp_index_queue` i `mpzp_index_acts`. `claim_queue` i `claim_acts_for_recheck` to jedno `UPDATE … FROM (CTE MATERIALIZED
… ORDER BY … LIMIT n FOR UPDATE SKIP LOCKED)`: wiersze zablokowane przez inną transakcję są pomijane, nie czekane, a wygasła dzierżawa pozwala przejąć wpis po padniętym
procesie. `drain-queue` bierze wpis kolejki, a potem dzierżawę **aktu** (wspólną z `recheck`); akt dzierżawiony przez inny proces wraca do kolejki bez zmian
(`skipped_leased`). `finish_queue` z `owner` jest no-opem, gdy dzierżawę przejął ktoś inny. Pierwsza wersja zapytania (`WHERE id IN (SELECT … LIMIT … FOR UPDATE SKIP LOCKED)`)
oddawała czasem więcej wierszy niż limit — planista wykonuje podzapytanie z `LIMIT` wielokrotnie; stąd `MATERIALIZED` i test na limit. Dzierżawa (domyślnie 1800 s) nie jest odnawiana
w trakcie pracy.

### C. Lister aktów gminy z RU

`mpzp-index index --teryt <6 cyfr>`: `RuMpzpActsAdapter.fetch_municipality_acts` (ten sam adapter i `OgcClient` co analiza; nowy port `RuMunicipalityActsSource`, żeby nie zmieniać
`RuMpzpActsSource`) z filtrem FES `PropertyIsLike` po `idIIP/Identyfikator/przestrzenNazw` (`%/<TERYT>-MPZP`) i **drugim filtrem po stronie adaptera** (`namespace_matches_teryt`;
obce akty → `MPZP_RU_NAMESPACE_FILTER_IGNORED`). Dalej: najnowsze wersje aktów, tylko `binding`/`unknown`, dokumenty po `resourceId`, rekord przechodzi przez
`ru_candidates` → `resolve_mpzp_acts` → `select_document_candidate` (jak w analizie), klucz aktu `bounded_act_identifier(plan_id, url)`. Wpis do kolejki z powodem `ru_listing`,
bez wpisu dla aktu już zaindeksowanego pod tym samym adresem i zbiorem aktów zmieniających. `ActIndexSpec.teryt` dostaje kod 6-cyfrowy (kolumna ma 7 znaków); `upsert_act` nie
nadpisuje dłuższego kodu (7-cyfrowego z analizy) krótszym. Błąd albo niepełna odpowiedź RU to wynik z `error`/`complete: false` i kod wyjścia 1 — nigdy „gmina bez aktów”.

### D. Przenoszenie przeglądów na nową wersję

Przy zapisie nowej wersji (nie przy reaktywacji — tam przeglądy już są) `apply_review_carry` porównuje wartości `reviewed` poprzedniej wersji z nowymi. Para (strefa bez względu na
wielkość liter i odstępy, nazwa parametru) jest dopasowana jeden do jednego: najpierw odczyty identyczne, potem zgodne z korektą. **Identyczny** = wartość, jednostka, warunki (zbiór, bez
znaczenia kolejności i krotności spacji) i cytat po normalizacji spacji; porównywany jest odczyt parsera (`payload`), a nie wartość po korekcie, bo decyzja „zgodne z cytatem” i korekta recenzenta
dotyczą odczytu. Skutki:

| Sytuacja | Nowa wartość | Dziennik (`mpzp_index_review_events`) |
|---|---|---|
| ten sam odczyt, decyzja `approve` | `reviewed`, `carried_from_value_id` = wartość źródłowa, recenzent i uzasadnienie źródłowe | `carry` (aktor `system`, w uzasadnieniu: wartość źródłowa, kto, kiedy, dlaczego) |
| ten sam odczyt, decyzja `correct` | jak wyżej + ta sama korekta (`correction`, kolumny wartości i jednostki) | `carry` z korektą |
| nowy odczyt = wartość po korekcie recenzenta | `reviewed`, bez powielania korekty | `carry` |
| ta sama strefa i parametr były przejrzane, odczyt inny | `needs_review`, flaga `review_not_carried` | `carry_denied` z różnicami (wartość / jednostka / warunki / cytat) |
| wartość `rejected` w poprzedniej wersji | status początkowy (odrzucenie nie przechodzi) | brak |
| strefa albo parametr bez przejrzanego poprzednika | status początkowy | brak |

W odpowiedzi: opcjonalne `index_ref.review_carried_from` (= `value_id` decyzji źródłowej). `carried_from_value_id` ma `ON DELETE SET NULL`. Zakres znaków i numer strony nie są porównywane — przesuwają
się przy każdej zmianie tekstu przed wartością (pierwszy przyrost proponował je jako kryterium; w praktyce dawałoby to prawie same odmowy).

### E. Fragmenty symboli

Filtr w warstwie indeksu (`select_index_symbols`; słownik symboli i parser bez zmian): symbol odkryty w całym akcie jest pomijany, gdy jest fragmentem innego symbolu słownika
(`T` = ten symbol + inny symbol słownika: `1KDL1/2` = `1KD` + `L1/2`) **i** nie ma własnej sekcji ani jawnego wpisu w liście (wprowadzenie „… symbolem X ustala się”, wiersz „w terenie X –
…”, nagłówek „Teren X”). Symbole z `symbols_hint` są chronione. Sprawdzenie na ośmiu aktach korpusu `mpzp_live`: pomija dokładnie pięć symboli Legnicy (`1KD`, `2KD`, `3KD`, `L1/2`, `D1/2`), w pozostałych
siedmiu aktach nic. Pominięte symbole są zapisane w `mpzp_index_versions.skipped_symbols` (symbol, powód `fragment_of_compound_symbol`, symbol nadrzędny), zwracane w wyniku wsadu i sumowane w `stats`.
Tekst do filtra pochodzi ze śladu dokumentu parsera (`document_audit.pages`); bez niego (parser podstawiony bez śladu) filtr nie działa.

### F. Kontrakt odpowiedzi 3.3 → 3.4

`MpzpIndexRef` dostaje opcjonalne `unverified_since`, `verification_label` i `review_carried_from` (domyślnie `null`); `MPZP_RESULT_SCHEMA_VERSION` 3.4 — zapis 3.3 nie jest trafieniem cache. Frontend: tylko typ `MpzpIndexRef` w `frontend/lib/types.ts`
(wyświetlanie oznaczeń należy do pracy nad UI). Dokumentacja pól raportu (`docs/report/field-mapping.md`) przeliczona (+9 ścieżek: trzy pola w trzech miejscach odpowiedzi).

### Do potwierdzenia przez właściciela (przyrost 2)

* **D-6 Znaczenie daty „niezweryfikowana od”.** Przyjęto datę ostatniego udanego sprawdzenia dokumentu (nie datę pierwszej porażki) i liczenie porażek ze wszystkich ścieżek pobrania, a nie tylko z `recheck`.
* **D-7 Filtr listera po przestrzeni nazw RU.** Kształt `…/<TERYT 6 cyfr>-MPZP` pochodzi z zamrożonych odpowiedzi; samo zapytanie z filtrem FES nie było sprawdzone na żywej usłudze. Kraków pokazuje, że kod
  z identyfikatora działki (`126105`) może różnić się od kodu w przestrzeni nazw (`126101`) — operator podaje kod z przestrzeni nazw. Pierwszy przebieg z `--dry-run`.
* **D-8 Surowość odsiewu symboli.** Polecenie brzmiało „tylko te, które mają własną sekcję lub jawny wpis w liście”. Wdrożono wariant zachowawczy (fragment **i** brak własnej sekcji), bo błędne pominięcie prawdziwej strefy
  kończy się torem w żądaniu (`symbol_not_in_index`), a zbędny symbol tylko zajmuje kolejkę przeglądu; wariant ścisły (zachowuj wyłącznie symbole z sekcją/wpisem) odciąłby też symbole pospolite, ale ryzykuje utratę stref w planach
  o nietypowej budowie. Zmiana na wariant ścisły to jedna funkcja (`select_index_symbols`).
* **D-9 Przeniesienie przeglądu.** Kryterium bez zakresu znaków i strony (wyżej), odrzucenia (`rejected`) nie przechodzą, a para strefa–parametr z inną wartością wraca do kolejki nawet wtedy, gdy nowy odczyt był wcześniej `auto`.
* **D-10 Dzierżawy.** Domyślnie 30 minut, bez odnawiania; brak harmonogramu BK-806 (cron hosta).
