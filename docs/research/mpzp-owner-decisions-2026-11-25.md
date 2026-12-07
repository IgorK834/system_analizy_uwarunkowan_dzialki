# Rejestr decyzji właściciela — parser MPZP (2026-11-25)

Właściciel 2026-11-25 polecił przyjąć rekomendacje z zadań MP-01…MP-17. Rejestr zapisuje, co przyjęto, co z tego wynika
i czego decyzja **nie** obejmuje, bo wymaga ludzi, pieniędzy, podstawy prawnej albo kontaktu z podmiotem zewnętrznym.
Zmiana decyzji = nowy wpis z datą (bez nadpisywania).

Oznaczenia: **przyjęte** — obowiązuje i jest (albo zostanie) odzwierciedlone w kodzie/dokumentacji; **przyjęte warunkowo** —
obowiązuje do czasu zdarzenia wskazanego w kolumnie „Warunek”; **otwarte** — nie da się rozstrzygnąć poleceniem, wymaga
działania właściciela.

## 1. Przyjęte

| # | Źródło | Decyzja | Konsekwencja | Stan wdrożenia |
|---|---|---|---|---|
| 1 | MP-09/MP-10 | Każda wartość odczytana z tekstu OCR wymaga ręcznej weryfikacji, niezależnie od pewności | skany nie są publikowane jako „odczyt automatyczny” bez przeglądu; kolejka przeglądu MP-06 dostaje wszystkie wartości ze skanów | wdrożone: `evidence_confidence.score`, test `test_mpzp_confidence_contract.py`, migawka freeze (5 flag skanu Starego Miasta False → True) |
| 2 | MP-10 | Blok adnotacji w ewaluatorze sięga do końca paragrafu z dowodem (nie dalej niż następna kotwica / paragraf) | `source_consistent` przestaje karać powtórzenia w tym samym §; poprzednie wyniki nie są porównywalne 1:1 (różnica opisana w aneksie ADR-021) | wdrożone w MP-10 |
| 3 | MP-09 | Korpus rozwojowy BK-603 zostaje **bez zmian** (D04: 3 × 21,0 m i 3 × 60 % pozostają błędami w miarach) | nie zmieniamy zamrożonych anotacji po obejrzeniu wyników; luka adnotacji D04 jest znana i opisana; ocena trafi do zbioru ślepego MP-01 | bez zmian w repo |
| 4 | MP-09 | Wartości ze „stref oznaczonych na rysunku” zostają w odpowiedzi jako nierozstrzygnięte (`fallback`, ręczna weryfikacja) | użytkownik widzi wszystkie możliwe wartości z ostrzeżeniem zamiast ich utraty | bez zmian (stan po MP-09) |
| 5 | MP-04, MP-09, MP-11 | Wersje: podbijamy tylko człon `scope.N`; `det` i `ENGINE_VERSION` silnika ilości tylko przy zmianie wartości w trybie `legacy` | mniejszy koszt ponownej kalibracji; reguła do stosowania w kolejnych zmianach | obowiązuje |
| 6 | MP-05 (ADR-036) | RU przed KIMPZP jako źródło adresu tekstu, także gdy adresy się różnią; rozbieżność zapisana w provenance | RU jest rejestrem urzędowym; KIMPZP to zlepek usług gmin | wdrożone w MP-05 |
| 7 | MP-05 (ADR-036) | Reguła pierwszeństwa 1.1 (jawne uchylenie wskazujące inny obowiązujący akt → `superseded`) | mniej pustych wyników przy kilku aktach; reguła nadal informacyjna, data „obowiązuje od” niczego nie rozstrzyga | wdrożone w MP-05 |
| 8 | MP-05 (ADR-036) | Dokument bez symbolu strefy wraca z kodem `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL`; analiza nie czeka na użytkownika | bez zmiany przepływu UI; wybór symbolu przez użytkownika to osobne zadanie UX, gdy będzie dane z użycia | wdrożone w MP-05 |
| 9 | MP-05 (ADR-036) | Tekst jednolity: parser czyta tekst bazowy i ostrzega `MPZP_ACT_TEXT_MAY_BE_AMENDED`; czytanie tekstów zmian to osobne zadanie | jawne ostrzeżenie zamiast cichego pominięcia zmian | wdrożone w MP-05 |
| 10 | MP-06 (ADR-037, D-1) | Publikacja: `reviewed` i `auto` z oznaczeniem „odczyt automatyczny”, `needs_review` z oznaczeniem „wymaga przeglądu”, `rejected` nigdy | zgodnie z domyślną konfiguracją (`MPZP_INDEX_SHOW_NEEDS_REVIEW=true`) | wdrożone w MP-06 |
| 11 | MP-06 (ADR-037, D-5) | `recheck` co 24 h; dokument niedostępny przy `recheck` nie unieważnia wersji, tylko oznacza ją „niezweryfikowana od <data>” po 3 nieudanych próbach | brak nagłego znikania danych przy awarii BIP | wdrożone w MP-06, przyrost 2 (migracja 048, ADR-037 aneks A; `recheck` co 24 h liczony po ostatniej próbie, 3 porażki → `unverified_since`); cron `recheck` instaluje właściciel (`docs/operations/mpzp-index.md`) |
| 12 | MP-15 | Strażnik schematu RU uruchamiany co tydzień z crona hosta (polecenie w `docs/operations/imports.md`); bez rozbudowy harmonogramu BK-806 | zero zmian w schemacie bazy; alert przy kodzie 2 lub 3 | polecenie opisane; **instalacja crona należy do właściciela** (to konfiguracja jego maszyny/serwera) |
| 13 | MP-15 | Kod 2 dla każdego nowego typu pochodnego w schemacie APP (wybór zachowawczy) | możliwe fałszywe alarmy przy zmianach POG; lepsze niż przegapienie danych MPZP | bez zmian |
| 14 | MP-17 | XML z dzienników urzędowych: **pilotaż dopiero po pisemnej zgodzie wydawcy / ABCPro** na pobieranie nielinkowanych plików `shadow_plik.zipx` | do zgody — tylko dokumenty linkowane publicznie (PDF) | projekt pisma: `mpzp-letter-drafts-2026-11-25.md` |
| 15 | MP-01 | Zbiór ślepy: etap 1 = 20 dokumentów z propozycji 34 kandydatów; pobieramy tylko z BIP/dziennika urzędowego, a z portali dostawców (e-mapa.net, gison, igeomap, inspire-hub) dopiero po sprawdzeniu regulaminu albo gdy tego samego aktu nie ma w BIP/dzienniku | ogranicza ryzyko naruszenia regulaminów; może wymagać dolosowania z rezerwy | reguła przyjęta; pobieranie **czeka na anotatorów** (pkt 3.1), bo bez nich dokumenty nie są potrzebne |
| 16 | MP-01 | Dolosować warstwę „sprzed 2004” (dziś 2 z 34) w etapie 2, nie w etapie 1 | etap 1 służy diagnozie, nie liczbie na bramkę | obowiązuje |
| 17 | MP-01 | Progi zgodności anotatorów zgodnie z protokołem (κ ≥ 0,8; wartość ≥ 0,95; α ≥ 0,8); ślepota: jedno „otwarcie” zbioru na wydanie | — | obowiązuje |
| 18 | MP-07, MP-13 | Model językowy pozostaje wyłączony w ścieżce żądania; domyślny tryb parsera zostaje `legacy` do czasu wyniku na zbiorze ślepym | brak kosztu i opóźnienia bez dowodu zysku | bez zmian (bramka `NOT_DECIDABLE`) |
| 18a | MP-06 (lister RU) | Zintegrowany plan inwestycyjny (ZPI) zostaje w indeksie jako akt MPZP; numer uchwały z tytułu wygrywa, gdy pole `numerIdentyfikacyjny` jest jego obciętym przedrostkiem (np. `XXIII/594/202` → `XXIII/594/2020`, Bielsko-Biała, stan RU 2026-11-25) | ZPI jest w ustawie szczególną formą planu miejscowego (`[niezweryfikowane]` — do potwierdzenia z prawnikiem razem z pkt 3.2); obcięty numer psułby dopasowanie aktu między RU i KIMPZP | wdrożone: `mpzp_acts.document_number`, test `test_document_number_prefers_title_when_number_field_is_truncated` |

## 2. Przyjęte warunkowo

| # | Źródło | Decyzja | Warunek zmiany |
|---|---|---|---|
| 19 | MP-06 (D-3) | Odczyt z indeksu (`MPZP_INDEX_ENABLED`) **wyłączony** na produkcji | po zaindeksowaniu aktów z ruchem, wdrożeniu pkt 11 i przeglądzie co najmniej 100 wartości |
| 20 | MP-06 (D-2) | Do czasu wydzielenia ról recenzenci używają kluczy operatorów (`ADMIN_API_KEYS`), każdy recenzent **własny klucz** (operator w dzienniku decyzji = klucz) | gdy recenzentów będzie > 2 albo spoza zespołu — osobna rola i osobne zadanie |

## 3. Otwarte — wymagają działania właściciela

| # | Sprawa | Co trzeba zrobić | Rekomendacja |
|---|---|---|---|
| 3.1 | Anotatorzy zbioru ślepego (A, B, rozstrzygający C) i budżet | ~~wskazać osoby~~ skład rozstrzygnięty 2026-12-04 (pkt 25–26); zostaje **wskazać drugą osobę z imienia** i termin etapu 1 | dwie osoby z praktyką czytania planów (urbanista, architekt, geodeta), rozstrzyga trzecia; 15–25 osobodni na etap 2 |
| 3.2 | Podstawa prawna przechowywania cytatów uchwał w indeksie (D-4) i kopii tekstów w korpusie | konsultacja prawna | akty prawa miejscowego co do zasady nie są przedmiotem prawa autorskiego (`[niezweryfikowane]`), ale regulaminy serwisów dostawców są osobną sprawą — przechowywać cytaty i skróty, nie całe pliki z portali dostawców |
| 3.3 | Zgoda MSIP Kraków na użycie WFS wydzieleń (MP-14) | wysłać pismo | projekt w `mpzp-letter-drafts-2026-11-25.md` |
| 3.4 | Zgoda wydawcy dzienników / ABCPro na pobieranie XML (MP-17) | wysłać pismo | jak wyżej |
| 3.5 | Instalacja crona strażnika RU (pkt 12) | dodać wpis na serwerze — **2026-12-06: gotowy szablon `deploy/cron/dzialki-mpzp.cron` i instalator `scripts/install_mpzp_cron.sh` (domyślnie podgląd, `--apply` wpisuje do crontab); niezainstalowane** | tygodniowo, alert e-mail przy kodzie 2/3 |
| 3.6 | Wykaz gmin zasilających RU (ADR-036) | ~~wskazać źródło~~ **rozwiązane 2026-12-06**: publiczny wykaz RU (`published/query`, typ MPZP) — 18 526 aktów w 1 042 gminach; kod `MPZP_RU_FEED_ABSENT` (ADR-038 § 5) | odświeżać co tydzień (cron); wykaz starszy niż 45 dni nie daje stwierdzenia „gmina nie zasila RU” |

## 4. Decyzje z 2026-12-04 (pytania projektowe do wszystkich zadań MP)

Właściciel odpowiedział 2026-12-04 na 12 pytań projektowych (trzy rundy). Pkt 21–24 potwierdzają stan już wdrożony
(bez zmian w kodzie); pkt 25–32 zmieniają zakres zadań zablokowanych i są odzwierciedlone w backlogu, protokole anotacji
i ADR-036/037. Kod nie był zmieniany.

| # | Źródło | Pytanie | Decyzja | Konsekwencja |
|---|---|---|---|---|
| 21 | MP-05 (ADR-036 pkt 4) | Dokument bez symbolu strefy z mapy | **zostaje kod** `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL`, analiza nie czeka na użytkownika | potwierdza pkt 8; wybór symbolu przez użytkownika wraca jako zadanie UX dopiero z danymi z użycia |
| 22 | MP-06 (ADR-037 D-1) | Co publikować z indeksu bez przeglądu | **`auto` i `needs_review`** z etykietami („odczyt automatyczny”, „wymaga przeglądu”), `rejected` nigdy | potwierdza pkt 10; `MPZP_INDEX_SHOW_NEEDS_REVIEW=true` zostaje domyślne; wariant „tylko `auto_agreed`” odpada razem z drugim odczytem (pkt 28) |
| 23 | MP-06 (D-5, D-6) | Wygaszanie wersji z niedostępnym dokumentem | **nie wygaszać**; etykieta „niezweryfikowana od <data ostatniego udanego sprawdzenia>” bezterminowo; porażki liczone ze wszystkich ścieżek pobrania | potwierdza pkt 11 i aneks A ADR-037; nie powstaje zadanie wygaszania po N dniach |
| 24 | MP-06 (D-8) | Surowość odsiewu fragmentów symboli | **wariant zachowawczy** (pomijany tylko fragment bez własnej sekcji i wpisu w liście) | bez zmian w `select_index_symbols` |
| 25 | MP-01 | Kto anotuje | **właściciel + jedna osoba** (dwie osoby zamiast trzech) | skład: A = właściciel, B = druga osoba (do wskazania z imienia, pkt 3.1); koszt zewnętrzny 0 zł, czas właściciela ok. 5–7 osobodni na etap 1 |
| 26 | MP-01 | Rozstrzyganie przy dwóch osobach | **właściciel jako C** (rozstrzyga spory, w których sam jest stroną A) | odstępstwo od protokołu (pkt 17 i 19.2.5) opisane w `docs/evaluation/mpzp_annotation_protocol.md` pkt 19.3 z zabezpieczeniami: raport zgodności zamrożony przed rozstrzyganiem, uzasadnienie przy **każdym** rozstrzygnięciu (także `a`), udział rozstrzygnięć na korzyść A raportowany; właściciel nie ogląda wyników parsera na zbiorze ślepym (pkt 17) |
| 27 | MP-01 | Semantyka `both_acceptable` | **A wymagane, B dopuszczalne** (stan konwertera) | wartości A liczą się do recall, różne wartości B nie są błędem precyzji |
| 28 | MP-08 | Drugi odczyt słabych stron skanów | **bez drugiego odczytu**; wszystkie wartości ze skanów idą do kolejki przeglądu (jak pkt 1) | MP-08 zawężone: miara jakości strony i wycinek obrazu jako dowód dla recenzenta zostają; drugi silnik, benchmark dwóch silników i `auto_agreed` dla skanów odpadają |
| 29 | MP-12 | Zakres pierwszego przyrostu tabel | **tylko PDF z warstwą tekstu** (komórki scalone, tabele łamane między stronami) | tabele w skanach → kolejka przeglądu; bez narzędzia układu dla skanów (spójne z pkt 28) |
| 30 | MP-13 | Podstawa przełączenia `legacy` → `v3` | **pełna bramka na etapie 2** (≥ 60 dokumentów) + test sparowany bez regresji | po etapie 1 nie przełączamy, nawet przy braku regresji; potwierdza pkt 18 |
| 31 | MP-07 | Model jako rozjemca i drugi odczyt | **kontynuować po zbiorze ślepym**, wyłącznie offline, z limitem kosztów i testem sparowanym | bez pilotażu na korpusie rozwojowym; zadanie (c) „drugi odczyt” nie obejmuje skanów (pkt 28) |
| 32 | MP-05 (ADR-036 pkt 5) | Teksty uchwał zmieniających | **nowe zadanie MP-18** w backlogu: indeks offline czyta teksty zmian i oznacza strefy zmienione | w żądaniu zostaje ostrzeżenie `MPZP_ACT_TEXT_MAY_BE_AMENDED` |
| 33 | MP-06 (D-7, D-9, D-10) | Filtr listera po przestrzeni nazw RU, kryterium przeniesienia przeglądu, dzierżawy 30 min | **przyjęte wg rekomendacji** z 2026-11-25 (polecenie „I rely on your recommendations”); nie były zadane jako osobne pytania | operator podaje kod gminy z przestrzeni nazw (Kraków `126101`), pierwszy przebieg `--dry-run`; reguły bez zmian |

Bez zmian pozostają otwarte: 3.2 (prawnik — cytaty, ZPI), 3.3 i 3.4 (pisma), 3.5 (cron), 3.6 (wykaz gmin zasilających RU)
oraz wskazanie drugiej osoby z pkt 25.

## 5. Wykonanie 2026-12-06 („zrób wszystkie zadania z todo”)

Polecenie właściciela z 2026-12-06 obejmowało zadania z listy „do zrobienia”. Wykonane bez udziału ludzi: MP-16, MP-12 (PDF tekstowe), MP-08 (zakres z pkt 28),
MP-18, wykaz gmin RU (pkt 3.6), szablon i instalator crona (pkt 3.5 — bez instalacji). Szczegóły: [ADR-038](../adr/ADR-038-tabele-skany-zmiany-planu-i-wykaz-gmin-ru.md).
Raport, jak usunąć pozostałe luki: [mpzp-gaps-remediation-report.md](mpzp-gaps-remediation-report.md).

Nie wykonane, bo wymagają ludzi albo zgody: anotacja zbioru ślepego (MP-01; druga osoba), MP-13 i MP-07 (zależą od MP-01), wysłanie pism (3.3, 3.4),
opinia prawna (3.2), instalacja crona na serwerze (3.5), przegląd ≥ 100 wartości przed włączeniem indeksu (pkt 19).

