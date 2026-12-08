# Operacje: zasilenie danymi demonstracyjnymi (AU-014, Task 21.14)

Po `docker compose up` aplikacja jest pusta: brak lokalnego stanu POG i brak lokalnego indeksu adresowego. Jedna komenda zasila ją
danymi czterech gmin i **sprawdza przez publiczne API**, że efekt jest widoczny dla użytkownika.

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
| Cieszyn | 240301 / 2403011 | sąsiad Bielska-Białej, poza korpusem; obowiązujący POG | obowiązujący, 803 strefy |
| Sejny | 200901 / 2009011 | mała gmina miejska, poza korpusem; obowiązujący POG | obowiązujący, 144 strefy |

Korpus referencyjny ma tylko 7 gmin (Bielsko-Biała, Legnica, Kraków, Warszawa, Pisz, Ruciane-Nida, Czarny Bór) i dokładnie to są gminy obszaru widoku 3D.
Sprawdzenie na żywym wykazie RU (`pog-national --terc …`, 2026-12-08) dało: **Kraków, Pisz, Ruciane-Nida i Czarny Bór nie mają aktu POG** — nie są gminami
demo (nie udajemy ich danych; analiza tam zwraca stan „brak aktu w RU”, nie „brak planu”). **Warszawa ma POG** (`in_progress`, 16 014 stref, ok. 4 min importu
i 100 MB GML), ale jej paczka słownika adresowego przekracza limit bezpieczeństwa rozpakowania (`ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES`, 2 GiB; import kończy się
błędem „Rozpakowana paczka przekracza limit bezpieczeństwa” po ok. 65 s), więc nie zmieściłaby się w zestawie bez podniesienia limitu — decyzja właściciela.
Dlatego dwie gminy korpusu uzupełniono dwiema gminami spoza korpusu z obowiązującym POG. Lista jest w `backend/app/demo_seed/plan.py` (`DEMO_COMMUNES`).

## Pomiary (2026-12-08, żywe usługi, czysta baza, `docker compose -p demoseed`, macOS arm64, obrazy z cache)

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
usług rządowych, nie od komputera; pierwszy build obrazów bez cache dodaje kilka minut (nie mierzono w tym przebiegu). Dodanie Warszawy kosztowałoby
dodatkowe ok. 4 min POG (nie dodano, patrz wyżej).

Sprawdzenie ręczne po przebiegu (port backendu 127.0.0.1:18100): `GET /api/v1/map/pog/state` → stan #4, 4 akty, `map_ready: true`;
`GET /api/v1/search/addresses?q=Sejny, Powstańców Sejneńskich 23` → „Sejny, Powstańców Sejneńskich 23” (`prg_address_dictionary`);
`q=Bierna 4 Bielsko-Biała` → „Bielsko-Biała, Bierna 4”.

Pierwszy, nieudany przebieg próbny z Warszawą (3 gminy) pokazał, że skrypt kończy się kodem 1 i czytelnym komunikatem, gdy import adresów się nie powiedzie
(POG 258 s, adresy: błąd po 87 s, kontrole adresowe: BŁĄD, razem 345 s) — nie uznaje częściowego zasilenia za gotowe.

## Ograniczenia i decyzje właściciela

* **Rozgrzewanie cache analiz działek korpusu (opcjonalne w zadaniu): nie zrobione.** Analiza korpusu to wywołania ULDK, KIMPZP i innych usług na żywo
  (rząd minut na działkę przy pierwszym wywołaniu) — nie jest „tanie”. Do tego służy `backend/scripts/live_smoke_corpus.py`.
* Zasilenie nie obejmuje BDOT10k, MPZP ani NMT; analiza działki w gminie demo ma POG i adresy, a pozostałe sekcje korzystają z usług na żywo.
* Indeks adresowy: gdy aktywne wydanie ma inne, węższe zakresy, krok je **poszerza** (re-import zakresów dotychczasowych i demo) — czas rośnie z ich rozmiarem.
* Do decyzji właściciela: czy podnieść `ADDRESS_INDEX_MAX_UNCOMPRESSED_BYTES` i dodać Warszawę (większy wolumen, ok. +4 min POG i duży słownik),
  oraz czy gminy spoza korpusu (Cieszyn, Sejny) są akceptowalne w demo.
