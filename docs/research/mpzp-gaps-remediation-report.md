# Jak usunąć luki i słabe miejsca parsera MPZP — raport (2026-12-06)

Zakres: luki i słabe miejsca z opisu stanu parsera z 2026-12-06 (rozmowa z właścicielem) po wykonaniu zadań MP-08, MP-12, MP-16, MP-18 i wykazu gmin RU
([ADR-038](../adr/ADR-038-tabele-skany-zmiany-planu-i-wykaz-gmin-ru.md)). Dla każdej pozycji: co to jest, czym jest mierzone, co już zrobiono, jak to
domknąć (kolejne kroki z wysiłkiem i warunkiem), czego nie da się domknąć po naszej stronie. Oznaczenia: **[zmierzone]** — liczba z korpusu albo
żywego zapytania z tej daty; **[wniosek]** — rozumowanie bez pomiaru; **[decyzja]** — wymaga właściciela.

## Podsumowanie

| # | Luka / słabe miejsce | Gdzie leży przyczyna | Stan po 2026-12-06 | Główny następny krok | Kto |
|---|---|---|---|---|---|
| L1 | Brak niezależnego pomiaru jakości | proces | bez zmian — wszystkie liczby z korpusów rozwojowych | etap 1 zbioru ślepego (20 dok.) z drugą osobą | właściciel + 1 osoba |
| L2 | „Szukanie” planu ograniczone źródłami | KIMPZP, RU, gminy | wykaz gmin RU (1 042 z 2 479) rozróżnia „gmina nie zasila RU”; obejście uszkodzonych rekordów RU | lista usług KIMPZP do naprawy + pisma do gmin | zespół + gminy |
| L3 | Wartości ze skanów zawsze czekają na człowieka | OCR, decyzja pkt 1 | jakość strony, flagi, wycinek obrazu dla recenzenta | ludzie do kolejki + progi jakości na zbiorze ślepym | recenzenci |
| L4 | Tabele parametrów | układ PDF | macierze w PDF tekstowych czytane (v3), zawsze do przeglądu | pomiar na ≥ 5 tabelach zbioru ślepego; zdjęcie flagi przeglądu | MP-01 |
| L5 | Uchwały zmieniające nieczytane | brak tekstów jednolitych | indeks czyta teksty zmian, oznacza strefy, nowe brzmienie | włączyć indeks (pkt 19) i przejrzeć wyniki na aktach ze zmianami | operator |
| L6 | Brakujące sformułowania w leksykonie | długi ogon języka planów | leksykon 1.1 (3 frazy; `mpzp_live` recall v3 0,936 → 0,973) | zbieranie braków z kolejki przeglądu, nie z korpusu oceny | recenzenci → zespół |
| L7 | Niski recall symboli bez podpowiedzi z mapy | słownik symboli, OCR | bez zmian (0,234 na korpusie rozwojowym) | wektor stref z RU/gmin; symbole z tabel macierzowych do słownika | zespół + MSIP |
| L8 | Indeks offline nie działa produkcyjnie | eksploatacja | szablon crona i instalator gotowe; brak instalacji i przeglądu | instalacja crona, indeksowanie gmin z ruchem, przegląd ≥ 100 wartości | właściciel/operator |

## L1. Brak niezależnego pomiaru jakości

**Problem.** Każda liczba jakości (precision 1,000, recall 1,000 dla `v3` na BK-603; 0,973 na `mpzp_live`) pochodzi z korpusów, na których parser był strojony.
To mówi o regresjach, nie o jakości na nowych gminach **[wniosek]**. Bez tego nie wolno przełączyć `legacy` → `v3` (pkt 30), zdjąć flag przeglądu z tabel (L4) ani
ustalić progów skanów (L3).

**Jak domknąć.**
1. Wskazać drugą osobę (rejestr pkt 3.1); pilotaż na 3–5 dokumentach **rozwojowych** (protokół pkt 19.2.1).
2. Etap 1: 20 dokumentów z propozycji 34 kandydatów (`docs/evaluation/mpzp_blind_stage1_candidates_proposal.csv`), pobranie wyłącznie z BIP/dziennika (pkt 15),
   anotacja niezależna A i B, raport zgodności (`mpzp_blind_agreement.py --check`), rozstrzygnięcie przez właściciela z uzasadnieniem przy każdym wierszu (protokół 19.3).
3. Zamrożenie (`mpzp_corpus_tools.py freeze --profile blind-stage1`) **przed** pierwszym biegiem silnika; bieg `legacy` i `v3` poza sesją asystenta; asystent dostaje
   wyłącznie wynik zbiorczy.
4. Etap 2 do ≥ 60 dokumentów / ≥ 40 gmin / ≥ 10 województw / ≥ 10 skanów / ≥ 5 tabel.

**Wysiłek.** Etap 1: ok. 5–7 osobodni na osobę **[wniosek]**; etap 2: 15–25 osobodni łącznie. **Ryzyko:** skład dwuosobowy z właścicielem jako rozstrzygającym — kompensuje
to raport stronniczości (protokół 19.3 pkt 3).

**Co odblokowuje:** MP-13 (przełączenie), MP-07 (model offline), akceptację MP-08/12/16/18, liczby do raportu dla użytkowników.

## L2. Źródła ograniczają „szukanie” planu

**Problem [zmierzone 2026-11-25, smoke 30 działek].** 14 działek bez dokumentu lub symbolu i 11 bez rozpoznania planu wynika ze źródeł:
KIMPZP zwraca błąd (Warszawa, Bielsko-Biała), KIMPZP nie daje linku do uchwały (Legnica, Pisz, Czarny Bór), RU ma uszkodzony rekord (Warszawa),
nie każda gmina zasila RU. **2026-12-06 [zmierzone]:** RU ma bieżące wersje 18 526 aktów MPZP w **1 042 z 2 479 gmin**; tego dnia zapytania WFS `GetFeature`
kończyły się HTTP 504 (bramka 60 s), a wykaz JSON działał.

**Co zrobiono.** Wykaz gmin RU (`MPZP_RU_FEED_ABSENT`, ADR-038 § 5) — „RU nie wskazał aktu” w gminie spoza wykazu nie jest już niejednoznaczne;
odczyt rekordów RU pojedynczo przy uszkodzonym rekordzie (obejście z 2026-11-25).

**Jak domknąć (po naszej stronie).**
1. **Rejestr awarii usług KIMPZP** — stały raport z live smoke (`mpzp_channel_codes`, `MPZP_DISCOVERY_UNAVAILABLE`) per gmina; gminy z błędem dłużej niż 2 tygodnie →
   zgłoszenie do GUGiK/gminy (kanał zgłoszeń z MP-14 pkt 4). Wysiłek: S. **[wniosek]**
2. **Brak linku do uchwały w KIMPZP** → szukanie dokumentu po numerze uchwały w RU (wykaz JSON ma tytuł i datę; `publishedActId` prowadzi do strony aktu) i w
   dzienniku urzędowym województwa (adresy linkowane publicznie — pkt 14 rejestru). Wysiłek: M. Warunek: kontrakt strony aktu RU (do sprawdzenia).
3. **Gminy spoza RU** (1 437) — dla gmin z ruchem: KIMPZP + BIP; lista priorytetowa = gminy z analiz bez aktu w RU (kod `MPZP_RU_FEED_ABSENT` w logach).
4. **WFS RU niedostępny** — przy 504 kanał RU jest `unavailable` (poprawnie); warto dodać ponowienie z dłuższym odstępem w indeksie offline (nie w żądaniu). Wysiłek: S.

**Czego nie domkniemy sami:** naprawy usług gmin, zasilenia RU przez gminy, danych wydzieleń MPZP w RU (zgodnie z prawem do 2029 r. RU nie ma parametrów stref —
raport z 2026-11-11). Tu pomagają wyłącznie pisma (pkt 3.3, 3.4) i współpraca z gminami (MP-14).

## L3. Skany

**Problem.** Każda wartość ze skanu wymaga przeglądu (decyzja pkt 1), a bez drugiego odczytu (pkt 28) automatyzacja na skanach nie wzrośnie **[decyzja]**.
Słabe miejsce to więc **przepustowość kolejki**, nie silnik.

**Co zrobiono.** Jakość strony i flagi, `evidence_region`, wycinek strony w API przeglądu (ADR-038 § 3) — recenzent porównuje wartość z obrazem bez otwierania PDF.

**Jak domknąć.**
1. **UI przeglądu** (dziś tylko API): lista kolejki z wycinkiem obrazu i przyciskami decyzji; sortowanie po jakości strony i ruchu aktu. Wysiłek: M. To największy zysk czasu
   recenzenta **[wniosek]**.
2. **Progi jakości** (`WEAK_BELOW`, `UNREADABLE_BELOW`) ustalić na skanach zbioru ślepego: strona `unreadable` → zamiast wartości kod `not_checked` z powodem.
3. **Lepszy OCR bez drugiego silnika**: przetwarzanie obrazu przed Tesseractem (prostowanie, binaryzacja, 400 dpi dla stron `weak`) — to wciąż jeden odczyt, więc zgodne z
   pkt 28. Wysiłek: S–M. Pomiar: błąd w liczbach i symbolach na skanach zbioru ślepego (kryterium informacyjne MP-08).
4. Jeśli kolejka okaże się za długa — wrócić do decyzji pkt 28 z danymi (liczba wartości ze skanów / tydzień, czas przeglądu) **[decyzja]**.

## L4. Tabele parametrów

**Problem.** Spłaszczony tekst tabeli macierzowej dawał wartości z cudzych kolumn i wierszy (zmierzone na syntetycznych PDF-ach: wysokość czytana jako intensywność,
wiersz 1U w strefie 1MN).

**Co zrobiono.** Czytanie macierzy w `v3` (PDF tekstowe), usuwanie wartości ze spłaszczonej tabeli, flaga przeglądu (ADR-038 § 2).

**Jak domknąć.**
1. Pomiar na tabelach zbioru ślepego (≥ 5 dokumentów): dokładność ≥ 0,95 i 0 pomyłek stref → wtedy zdjąć `manual_review_required` z `table_matrix` **[decyzja]**.
2. Tabele z nagłówkiem wielopoziomowym (np. „Wskaźniki” nad „min.” i „maks.”) — dziś nagłówek dolny bez górnego może nie nazwać parametru; rozszerzenie: łączenie
   nagłówków kolumny z kilku pierwszych wierszy. Wysiłek: S, po zobaczeniu takich tabel w kolejce (nie w zbiorze ślepym).
3. Symbole z tabel macierzowych do słownika symboli aktu (pomoże L7). Wysiłek: S.
4. Tabele w skanach — zgodnie z pkt 29 do przeglądu; ewentualny odczyt układu tylko po zmianie decyzji.

## L5. Uchwały zmieniające

**Problem.** Plan z obowiązującymi zmianami bez tekstu jednolitego — wartości z tekstu bazowego mogą być nieaktualne.

**Co zrobiono.** Indeks czyta teksty zmian (ADR-038 § 4): strefy objęte zmianą do przeglądu, nowe brzmienie jako wartość, niepewność → cały akt do przeglądu.

**Jak domknąć.**
1. Włączyć indeks (pkt 19) i przejrzeć akty ze zmianami jako pierwsze (kolejka: powody `amended_zone`, `amendment_*`). Pomiar: odsetek zmian przypisanych bez
   `amendment_scope_unresolved`.
2. Skany uchwał zmieniających — OCR jak dla dokumentu bazowego (dziś `no_text` → cały akt do przeglądu). Wysiłek: S.
3. Zmiany rysunku planu (nowe granice stref) — tekst tego nie niesie; potrzebny wektor zmienionego obszaru (`zasiegPrzestrzenny` aktu zmieniającego w RU) przecięty
   z działką: strefa w obszarze zmiany → przegląd. Wysiłek: M.
4. Teksty jednolite z dziennika urzędowego, gdy zostały ogłoszone — pierwszeństwo przed składaniem zmian. Wysiłek: S (wyszukanie), zależne od kanału dziennika (pkt 14).

## L6. Leksykon

**Problem.** Każda gmina wnosi własne sformułowania; dopisywanie fraz z korpusu oceny to przeuczenie (raport 2026-11-11, D.4).

**Co zrobiono.** Leksykon 1.1 — trzy znane braki z `mpzp_live`.

**Jak domknąć.**
1. **Źródłem nowych fraz ma być kolejka przeglądu**, nie korpus oceny: recenzent przy `correct` albo przy parze `not_stated_in_text` z wartością w tekście zaznacza
   „brak frazy” — powstaje lista do zbiorczej aktualizacji leksykonu co kwartał, z ponowną kalibracją i testem sparowanym na zbiorze ślepym. Wysiłek: S (pole w decyzji).
2. MP-07 zadanie (c) — model jako drugi odczyt par bez wartości (offline, po zbiorze ślepym, pkt 31) — właściwe narzędzie na długi ogon **[wniosek]**.

## L7. Symbole bez podpowiedzi z mapy

**Problem [zmierzone, korpus rozwojowy].** Recall odkrywania symboli bez podpowiedzi 0,234; kryterium MP-04 ≥ 0,80. Gdy mapa (KIMPZP/wektor) nie poda symbolu,
parser często nie wie, którą strefę czytać.

**Jak domknąć.**
1. Wektor wydzieleń z gmin, które go udostępniają (MP-14; Kraków MSIP — pismo pkt 3.3): symbol z przecięcia zamiast z tekstu. Największy efekt **[wniosek]**.
2. Indeks offline odkrywa symbole z całego dokumentu bez presji czasu (wszystkie strefy aktu) — działka dostaje strefę z indeksu, gdy mapa podała choćby
   symbol. Warunek: włączony indeks (L8).
3. Słownik symboli z tabel macierzowych i list przeznaczeń (L4 pkt 3).
4. Wybór symbolu przez użytkownika z listy słownika aktu — odłożone decyzją pkt 21 do czasu danych z użycia.

## L8. Indeks offline poza produkcją

**Problem.** Kod gotowy (wersje, kolejka, przegląd, lister, zmiany planu), ale flaga wyłączona, cron niezainstalowany, przegląd nie ruszył.

**Jak domknąć (kolejność).**
1. `scripts/install_mpzp_cron.sh` (podgląd) → `--apply --log-dir /var/log/dzialki` na serwerze **[decyzja: właściciel]**; uzupełnić
   `deploy/cron/mpzp-lister-teryt.txt` o gminy z ruchem.
2. Pierwszy przebieg listera z `--dry-run` (D-7) dla 2–3 gmin, potem `index`.
3. Przegląd ≥ 100 wartości (kryterium pkt 19) przez API (albo UI z L3 pkt 1).
4. `MPZP_INDEX_ENABLED=true` na produkcji; obserwacja `stats` (wersje niezweryfikowane) i czasu sekcji (kryterium p95 < 2 s).

## Kolejność rekomendowana

1. L1 etap 1 (odblokowuje najwięcej) i równolegle L8 pkt 1–2 (bez ludzi do anotacji).
2. UI przeglądu (L3 pkt 1) — bez niego kolejka z L3/L4/L5/L8 nie ruszy w praktyce.
3. Po etapie 1: progi skanów (L3), decyzja o tabelach (L4), test sparowany leksykonu (L6).
4. Po etapie 2: MP-13 (przełączenie na `v3`), potem MP-07.
5. Ciągle: rejestr awarii KIMPZP i pisma (L2), wektor z gmin (L7).
