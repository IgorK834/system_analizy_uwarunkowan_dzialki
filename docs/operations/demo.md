# Operacje: zasilenie danymi demonstracyjnymi (AU-014, Task 21.14)

Po `docker compose up` aplikacja jest pusta: brak lokalnego stanu POG i brak lokalnego indeksu adresowego. Jedna komenda zasila ją
danymi pięciu gmin (w tym Warszawy) i **sprawdza przez publiczne API**, że efekt jest widoczny dla użytkownika.

```bash
scripts/demo_seed.sh                 # baza + backend (jeśli trzeba) + import + kontrola
scripts/demo_seed.sh --verify-only   # tylko kontrola przez API, bez importu
# albo, przy już działającym `docker compose up`:
docker compose --profile demo run --rm demo-seed
```

Opcje `python -m app.demo_seed`: `--verify-only`, `--skip-pog`, `--skip-address`, `--api-base-url` (domyślnie `DEMO_API_BASE_URL`,
a w Compose `http://backend:8000`). Postęp idzie na stderr, wynik to **jedna linia JSON** na stdout (kroki, czasy, lista kontroli).

## Co robi

1. **POG** — `python -m app.modules.imports pog-national --terc …` dla gmin demo ([runbook](pog-import.md)). Import jest przyrostowy:
   akt bez zmian w Rejestrze Urbanistycznym nie jest pobierany ponownie.
2. **Indeks adresowy** — `dictionary_import sync --mode full --scope <TERYT 7 cyfr>` dla gmin demo. Pełna synchronizacja publikuje wydanie zawierające
   *wyłącznie* podane zakresy, więc skrypt **nie zawęża istniejącego indeksu**: dotychczasowe zakresy aktywnego wydania są dołączane do polecenia,
   a gdy wydanie już obejmuje gminy demo (np. indeks województw), krok jest pomijany (`skipped`).
3. **Kontrola przez API** (`/api/v1/map/pog/state`, `/api/v1/coverage/pog…`, `/api/v1/search/addresses…`): stan mapy `map_ready`, każda gmina demo
   ma stan `imported`, strefy w tabelach mapy i obszar w stanie mapy; indeks adresowy gotowy i obejmuje TERYT gmin; dla każdej gminy próbka
   adresu z indeksu (ulica + numer) jest znajdowana w pierwszych 5 wynikach w obu formatach: „Miasto, Ulica N” i „Ulica N Miasto”, **z lokalnego
   indeksu** (`prg_address_dictionary`), a nie z awaryjnego UUG.

Kody wyjścia: `0` — dane gotowe i zweryfikowane; `1` — błąd importu albo niespełniona kontrola (np. niedostępne API); `2` — błąd użycia;
`3` — import niepełny (przerwany, usługa niedostępna): ponów to samo polecenie, zapisany postęp i zakończone etapy są zachowane.
Błąd źródła nigdy nie jest raportowany jako sukces ani jako „brak planu”.

## Wybór gmin i uzasadnienie

| Gmina | TERC / TERYT (adresy) | Powód | POG w RU (2026-12-08) |
|---|---|---|---|
| Bielsko-Biała | 246101 / 2461011 | gmina z przewodnika dla recenzenta; 7 działek korpusu; obszar widoku 3D (ADR-032) | obowiązujący, 1 168 stref |
| Legnica | 026201 / 0262011 | 5 działek korpusu; obszar widoku 3D | obowiązujący, 930 stref |
| Warszawa | 146501 / 1465011 | 4 działki korpusu; badanie wydajności (#353); obszar widoku 3D; największy słownik adresowy (D-19, #389) | **w opracowaniu (`in_progress`)**, 16 014 stref (patrz niżej) |
| Cieszyn | 240301 / 2403011 | sąsiad Bielska-Białej, poza korpusem; obowiązujący POG | obowiązujący, 803 strefy |
| Sejny | 200901 / 2009011 | mała gmina miejska, poza korpusem; obowiązujący POG | obowiązujący, 144 strefy |

Korpus referencyjny ma tylko 7 gmin (Bielsko-Biała, Legnica, Kraków, Warszawa, Pisz, Ruciane-Nida, Czarny Bór) i dokładnie to są gminy obszaru widoku 3D.
Sprawdzenie na żywym wykazie RU (`pog-national --terc …`, 2026-12-08, powtórzone 2026-12-17) dało: **Kraków, Pisz, Ruciane-Nida i Czarny Bór nie mają aktu POG** — nie są
gminami demo (nie udajemy ich danych; analiza tam zwraca stan „brak aktu w RU”, nie „brak planu”). Cieszyn i Sejny to dwie gminy spoza korpusu z obowiązującym POG
(decyzja właściciela D-19: zostają w planie obok Warszawy). Lista jest w `backend/app/demo_seed/plan.py` (`DEMO_COMMUNES`).

### Warszawa: wyższy limit rozpakowania tylko dla `demo-seed` (D-19, #389)

* **Powód.** Paczka słownika adresowego gminy 1465011 (`…-1465011-adr-f--157.zip`, wydanie 2026-11-02) ma **213,2 MiB po pobraniu** i **3,37 GiB (3 621 871 055 B) po rozpakowaniu**
  w jednym pliku XML — ponad domyślne 2 GiB (`ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES`), więc na domyślnym limicie import kończył się błędem „Rozpakowana paczka przekracza limit bezpieczeństwa”.
* **Limit.** `docker-compose.yml`, usługa `demo-seed`: `ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES` = **4 GiB** (`4294967296`), z własnej zmiennej `DEMO_ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES`.
  Pozostałe usługi (`backend`, `address-index-sync`, `pog-sync` itd.) i domyślna wartość w `Settings` zostają przy 2 GiB; test `test_only_demo_seed_has_the_raised_uncompressed_address_limit`
  pilnuje, że jedynie `demo-seed` ma wyższy limit. Zapas: 4 GiB to ok. 1,19 × rozmiaru paczki Warszawy; gdyby GUGiK urósł paczkę ponad to, zmienna pozwala podnieść limit bez zmiany kodu.
* **Limit stopnia kompresji (`ARCHIVE_MAX_COMPRESSION_RATIO`, #382) — bez zmiany.** Zmierzony stopień kompresji paczki Warszawy to **16,2** (3 621 871 055 / 223 497 866), przy limicie 200
  (próg `ARCHIVE_COMPRESSION_RATIO_FLOOR_BYTES` nie ma znaczenia przy takiej paczce). Pozostałe paczki 1465011: `ul` 27,4 i `m` 15,3. Import Warszawy przeszedł z domyślnym 200, więc nie ma powodu, by go podnosić.
* **Pamięć i dysk importu (pomiar 2026-12-17, Docker Desktop 7,7 GiB RAM, próbkowanie co 3 s).** Cała paczka (213 MiB) jest trzymana w pamięci i strumieniowo parsowana:
  szczyt `demo-seed` ok. **1,2 GiB RSS** (wartość z próbkowania — krótszy pik mógł zostać pominięty), szczyt bazy ok. 0,5 GiB. Dysk: **rozpakowany XML nie trafia na dysk** (strumień z pamięci);
  po całym zasileniu baza ma ok. 270 MB (`pg_database_size`), wolumen `postgres_data` ok. 760 MB (z WAL), wolumen artefaktów importu 107 MB (GML POG). Pobranie paczki Warszawy z serwera GUGiK trwało ok. 73 s.
* **POG Warszawy.** W Rejestrze Urbanistycznym istnieje akt „Plan ogólny m.st. Warszawy” (TERC 146501), ale ma status prawny **`in_progress`** (etap opracowania, nie uchwalony). Został zaimportowany
  (16 014 stref, 19 059 stref w tabeli mapy po wszystkich gminach) i jest widoczny na mapie jako plan w opracowaniu. Analiza działki korpusu (`146510_8.0502.1/3`, `POST /analyze`) zwróciła `HTTP 200`, wynik `partial`,
  a w sekcji POG: `legal_status = in_progress`, brak aktu i stref przypisanych do działki, `manual_review_required = true` — czyli **nie** ma tu wiążącego POG dla działki, ale sekcja **nie** jest
  `no_coverage`: pokazuje status „w opracowaniu”. Sekcja miałaby status `no_coverage` tylko dla gminy bez aktu POG w RU (Kraków, Pisz, Ruciane-Nida, Czarny Bór).

## Pomiary bez Warszawy (2026-12-08, 4 gminy, żywe usługi, czysta baza, `docker compose -p demoseed`, macOS arm64, obrazy z cache)

| Przebieg | Krok | Czas |
|---|---|---|
| 1. (pusta baza) | start db + backend (z budowaniem obrazu z cache), migracje | ok. 17 s |
| | POG: 4 akty, 18,1 MB GML, 0 błędów | 29,6 s (w tym ok. 10–20 s wykazu RU) |
| | indeks adresowy: 4 paczki, 44 911 rekordów (4 miejscowości, 2 010 ulic, 40 712 numerów), 42 726 wpisów w wydaniu | 28,1 s |
| | kontrola przez API (4 × POG, indeks, 8 zapytań adresowych) | 0,6 s |
| | **razem w skrypcie (`demo_seed.sh`)** | **1 min 15 s** (58,2 s samego `demo-seed`) |
| 2. (idempotentność) | POG: 4 akty `unchanged`, 0 do pobrania (wykaz RU 1 240 wierszy) | 29,6 s |
| | indeks adresowy: wydanie już obejmuje gminy demo — pominięty | 0,1 s |
| | **razem** | **32 s**, kod wyjścia 0, brak nowych danych |

Kryterium „≤ 15 min”: **spełnione z dużym zapasem** (ok. 1,3 min). Dominuje wykaz RU (pobierany za każdym razem, aby sprawdzić zmiany). Czas zależy od
usług rządowych, nie od komputera; pierwszy build obrazów bez cache dodaje kilka minut (nie mierzono w tym przebiegu). Warszawę dodano później (#389) — pomiar niżej.

Sprawdzenie ręczne po przebiegu (port backendu 127.0.0.1:18100): `GET /api/v1/map/pog/state` → stan #4, 4 akty, `map_ready: true`;
`GET /api/v1/search/addresses?q=Sejny, Powstańców Sejneńskich 23` → „Sejny, Powstańców Sejneńskich 23” (`prg_address_dictionary`);
`q=Bierna 4 Bielsko-Biała` → „Bielsko-Biała, Bierna 4”.

### Pełne zasilenie z Warszawą (2026-12-17, czysta baza, `docker compose -p dzialki-t389`, macOS arm64, obrazy z cache, żywe usługi)

| Krok | Czas |
|---|---|
| start db + backend (obrazy zbudowane wcześniej), migracje | poza pomiarem (kilka sekund) |
| POG: 5 aktów, 106,7 MB GML, 0 błędów (wykaz RU 1 304 wierszy) | 135,1 s |
| indeks adresowy: 5 zakresów (2461011, 0262011, 1465011, 2403011, 2009011), 171 915 rekordów (6 848 ulic, 162 993 numerów, 5 miejscowości), 169 846 wpisów w wydaniu | 286,4 s |
| kontrola przez API (5 × POG, indeks, 10 zapytań adresowych w dwóch formatach, w tym „Warszawa, ulica Mazowiecka 4”) | 3,1 s |
| **razem `demo-seed`** | **424,6 s (7 min 5 s)**; wywołanie `docker compose run` 426 s, kod wyjścia 0 |

Kryterium „≤ 15 min” (#293): **spełnione** z zapasem ok. 8 min (z Warszawą ok. 5,5 razy dłużej niż bez niej: 75 s → ok. 7 min). Dominuje import adresów (z czego sama Warszawa to pobranie 213 MiB,
ok. 73 s, i parsowanie 3,4 GiB XML) oraz POG Warszawy (16 014 stref). Czas zależy od usług rządowych i od maszyny; pierwszy build obrazów bez cache dodaje kilka minut (nie mierzono). Propozycja: kryterium zostaje 15 min.

Poprzedni pomiar bez Warszawy (2026-12-08, 4 gminy): 58,2 s samego `demo-seed`, 1 min 15 s z `demo_seed.sh`; drugi przebieg (idempotentność) 32 s. Pierwszy przebieg próbny z Warszawą na domyślnym
limicie 2 GiB kończył się kodem 1 i czytelnym komunikatem (POG 258 s, adresy: błąd po 87 s) — skrypt nie uznaje częściowego zasilenia za gotowe.

## Ograniczenia i decyzje właściciela

* **Rozgrzewanie cache analiz działek korpusu (opcjonalne w zadaniu): nie zrobione.** Analiza korpusu to wywołania ULDK, KIMPZP i innych usług na żywo
  (rząd minut na działkę przy pierwszym wywołaniu) — nie jest „tanie”. Do tego służy `backend/scripts/live_smoke_corpus.py`.
* Zasilenie nie obejmuje BDOT10k, MPZP ani NMT; analiza działki w gminie demo ma POG i adresy, a pozostałe sekcje korzystają z usług na żywo.
* Indeks adresowy: gdy aktywne wydanie ma inne, węższe zakresy, krok je **poszerza** (re-import zakresów dotychczasowych i demo) — czas rośnie z ich rozmiarem.
* Warszawa i limity: patrz wyżej (D-19). Na maszynie z mniej niż ok. 2 GiB wolnej pamięci dla kontenera `demo-seed` import Warszawy może zostać zabity przez OOM — wtedy `--skip-address`
  albo większa pamięć Dockera. Cieszyn i Sejny (spoza korpusu) zostają w planie.
