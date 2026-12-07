# Plan doboru źródeł dla nowego zbioru końcowego (PV3-02) — do zatwierdzenia przez właściciela

Stan: **nic nie zostało pobrane.** Dokument jest listą do zatwierdzenia przed pobraniem
(wymóg Task 20.2) i planem przesiewu. Nie zawiera ocen układu żadnego dokumentu, bo bez pobrania
nie da się ich uczciwie wydać.

## 1. Czego potrzebuje zbiór

Minimum z `docs/evaluation/mpzp_annotation_protocol.md`, pkt 2: ≥ 20 próbek, ≥ 10 gmin
niewykorzystanych wcześniej (wykluczone: Kraków, Legnica, Łódź, Bielsko-Biała, Stare Miasto,
Warszawa, Białystok, Szczytno, Ostrów Wielkopolski, Raszków, Krzemieniewo, Mogilany, Pisz),
≥ 4 województwa, ≥ 5 tabel parametrów w PDF, 4 prawdziwe skany, 4 dokumenty HTML lub wypisy oraz
każda ze strategii zakresu 1–6.

Dwie luki z BK-603 wyznaczają priorytet przesiewu: w pobranych dokumentach końcowych **nie
znaleziono tabeli parametrów** (jedyna tabela to Legnica, rozwojowa), a prawdziwych skanów były
dwa. Są to formaty najrzadsze, więc przesiew zaczyna się od nich.

## 2. Kwoty przesiewu (kandydatów więcej niż potrzeba)

Przesiew zakłada, że część dokumentów odpadnie (układ okaże się tekstowy, projekt zamiast aktu,
błąd TLS). Proponowane ilości do **pobrania przesiewowego**:

| Stratum | Potrzeba w zbiorze | Do przesiewu |
|---|---:|---:|
| tabela parametrów w PDF | 5 | 10 |
| prawdziwy skan (PDF bez warstwy tekstowej) | 4 | 8 |
| HTML / wypis | 4 | 6 |
| tekst PDF, strategie 1–6 (reszta próbek) | 7 | 12 |
| razem | 20 | 36 |

Z jednego dokumentu można wziąć kilka próbek (różne strefy, różne układy), więc 20 próbek nie
wymaga 20 dokumentów, ale **10 nowych gmin** wymaga dokumentów z co najmniej 10 różnych gmin.
Przesiew należy rozłożyć na co najmniej 6 województw, żeby po odpadnięciu zostało ≥ 4.

## 3. Ziarna kandydatów (nieweryfikowane)

Poniższe adresy zwróciło wyszukiwanie 2026-10-01; **nie otwierano ich ani nie pobierano**, nie
wiadomo, czy są aktami (a nie projektami), jaki mają układ i czy mają warstwę tekstową. Służą jako
punkt startu do przesiewu, nie jako lista zatwierdzona.

| Gmina (województwo) | Źródło (z wyszukiwania) | Uwaga |
|---|---|---|
| Będzino (zachodniopomorskie) | https://bip.bedzino.pl/userfiles/file/uchwaly/2010/2010_357_XXXVIII.pdf | uchwała XXXVIII/357/10, 2010 |
| Swarzędz (wielkopolskie) | https://bip.swarzedz.pl/fileadmin/BIP/Zagospodarowanie_przestrzenne/Plany/2023/211_-_Keplera_Zalasewo/694-2023_2114353.pdf | uchwała LXVI/694/2023 |
| Gdańsk (pomorskie) | https://baw.bip.gdansk.pl/UrzadMiejskiwGdansku/document/548514/Uchwa%C5%82a-V_24_15 | uchwała V/24/15 |
| Gdańsk (pomorskie) | https://baw.bip.gdansk.pl/UrzadMiejskiwGdansku/document/551553/Uchwa%C5%82a-LII_1282_22 | uchwała LII/1282/22 |
| Sopot (pomorskie) | https://bip.sopot.pl/m,74,plany-zagospodarowania-przestrzennego-obowiazujace.html | wykaz planów, nie akt |
| Piaseczno (mazowieckie) | https://bip.piaseczno.eu/uchwaly/429 | rejestr planów, nie akt |

Wykluczone z wyszukiwania: dokumenty oznaczone jako **projekt** uchwały (Zatory, Poddębice) —
projekt bez uchwalenia nie jest aktem prawa miejscowego i nie wchodzi do zbioru.

Brakujące ziarna (do uzupełnienia w kolejnej iteracji wyszukiwania, najlepiej przez właściciela,
który zna gminy użytkowników): gminy z województw dolnośląskiego, lubelskiego, podkarpackiego,
kujawsko-pomorskiego, opolskiego, świętokrzyskiego i lubuskiego; tabele (plany o „kartach terenu”
lub tabelarycznych ustaleniach wskaźników); skany (plany sprzed ok. 2005 r., zwykle w BIP jako
obrazy); wypisy i uchwały w HTML (serwisy planistyczne miast).

## 4. Procedura przesiewu po zatwierdzeniu

1. Pobranie wyłącznie dokumentów z zatwierdzonej listy, produkcyjnym fetcherem (limit 50 MB,
   `follow_redirects=False`, weryfikacja TLS włączona), z zapisem URL, rozmiaru i SHA-256.
2. Klasyfikacja: akt czy projekt, warstwa tekstowa czy skan, tabela parametrów czy tekst, strategia
   zakresu strefy 1–6, liczba stref. Wynik trafia do tabeli przesiewu w README korpusu — **bez uruchamiania
   żadnego silnika**.
3. Wybór próbek do zbioru wg kwot; dokumenty odrzucone zapisuje się z powodem w README korpusu.
4. Migawki (`build_mpzp_text_fixture.py`), potem anotacja przez ludzi wg protokołu.

## 5. Zatwierdzenie

- [ ] Właściciel zatwierdza kwoty przesiewu (pkt 2) i limit pobrań (liczba dokumentów, łączny rozmiar).
- [ ] Właściciel zatwierdza listę adresów do przesiewu (pkt 3 po uzupełnieniu).
- [ ] Właściciel wskazuje pierwszego i drugiego anotatora (osoby) oraz osobę rozstrzygającą.
- [ ] Właściciel potwierdza podstawę prawną wykorzystania tekstów (protokół, pkt 9).

Dopóki te punkty nie są odhaczone, żaden dokument nie jest pobierany. Pełna lista decyzji, także dla MP-01
(anotatorzy, budżet, ślepota, magazyn zbioru), jest w pkt 7.

## 6. Losowanie warstwowe z operatu (MP-01, propozycja do zatwierdzenia)

Pkt 3 zawiera ziarna znalezione wyszukiwaniem; MP-01 wymaga doboru **losowego** (nie „ciekawych przypadków”) z
operatu aktów MPZP. Skrypt `backend/scripts/sample_mpzp_blind_corpus.py` losuje akty z publicznej usługi WFS
Rejestru Urbanistycznego (`https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-mpzp/wfs`, typy
`app-mpzp:AktPlanowaniaPrzestrzennego` i `app-mpzp:DokumentFormalny`) i **nie pobiera uchwał**: czyta tylko metadane
(tytuł, status, data wejścia w życie, numer, organ, łącze do dokumentu).

**Metoda.** Warstwa = województwo (TERYT z przestrzeni nazw aktu). Liczebności warstw z `resultType=hits`; liczba
losowań na województwo ∝ pierwiastek z liczebności; pozycje (`startIndex`, `count=1`) losowane z jawnym ziarnem.
Z puli odpadają: gminy z pkt 1, akty nieobowiązujące, inne niż miejscowy plan, bez dokumentu uchwalającego lub bez
łącza. Wybór zachłanny w kolejności losowania z limitami: do 2 aktów na gminę, ≤ 20% kandydatów na województwo,
≤ 40% na przedział roku uchwały (przed 2004 / 2004–2015 / po 2015), ≤ 40% miast na prawach powiatu. Skrypt zapisuje
ziarno, parametry, liczebności warstw, wagę projektową kandydata i dziennik żądań; polecenie:

```bash
python3 backend/scripts/sample_mpzp_blind_corpus.py --seed 20261124 --candidates 40 \
  --output-prefix docs/evaluation/mpzp_blind_stage1_candidates_proposal
```

(Z hosta macOS z Pythonem z python.org połączenie TLS z RU nie przechodzi weryfikacji — brak certyfikatu
pośredniego w pakiecie Pythona; skrypt nie obchodzi błędu certyfikatu, więc uruchomiono go w obrazie testowym
backendu. Weryfikacji TLS nie wyłączano.)

**Ograniczenia** (powtórzone w polu `limitations` pliku wynikowego):

- *Wielkość gminy* nie wynika z TERYT. Skrypt rozróżnia tylko miasta na prawach powiatu (kod powiatu ≥ 61) i gminy w
  powiatach ziemskich. Pełna warstwa „wielkość gminy” wymaga pliku ludności (np. wykaz GUS; kolumny `teryt,population`
  do opcji `--population-csv`); skrypt wpisuje wtedy zaludnienie do wyniku, ale nie stratyfikuje po nim automatycznie
  — to wymaga decyzji właściciela o progach (pkt 7).
- *Format dokumentu* (tekst PDF, tabela, prawdziwy skan, HTML) jest znany dopiero po pobraniu; losowanie nie
  gwarantuje kwot z pkt 2 (≥ 5 tabel, ≥ 4 skany, ≥ 4 HTML). Kwoty formatów spełnia przesiew po zatwierdzeniu
  (pkt 4), z dolosowaniem tej samej metodą, gdy któryś format się nie zmieści.
- *Liczebność* warstwy liczy wersje aktów w rejestrze (usługa zwracała 10 136 rekordów typu akt w dniu losowania, nie
  ok. 7 240 podanych w raporcie; różnicę, najpewniej wersje aktów, trzeba potwierdzić); waga projektowa jest przybliżona.
- Pozycja w wynikach bez sortowania zależy od stanu rejestru; sortowanie po identyfikatorze przekraczało 90 s, więc
  go nie użyto. Powtórzenie po zmianie danych w RU może dać inne akty przy tym samym ziarnie.
- Usługa bywa niestabilna (w przebiegu z 24.11.2026: 8 odpowiedzi HTTP z błędem i 2 zerwane połączenia na 89
  żądań). Skrypt ponawia żądania, a każda próba liczy się do limitu `--max-requests`.
- Gminy bez aktów w RU nie są objęte; dolosowanie z listy usług KIMPZP (druga część operatu w MP-01) jest osobnym
  krokiem i wymaga innego źródła listy.

**Wynik pierwszego przebiegu (etap 1)** — pliki `docs/evaluation/mpzp_blind_stage1_candidates_proposal.csv` i
`.json`: **propozycja do zatwierdzenia, nic nie pobrano.** Stan z 2026-11-24, ziarno 20261124, 89 żądań (metadane):
34 kandydatów wybranych (`selection = selected`), 12 rezerwowych (`reserve`), 14 odrzuconych z powodem (`rejected`;
w tym 3 gminy użyte wcześniej, 10 aktów nieobowiązujących, 1 bez łącza). Wybrani: 33 różne gminy, 15 województw
(brak zachodniopomorskiego), 27 gmin w powiecie ziemskim i 7 miast na prawach powiatu, 26 łączy z rozszerzeniem
`.pdf` i 8 bez rozszerzenia (format nieznany). Rozkład po roku uchwały: 16 w latach 2004–2015, 16 po 2015, tylko 2
przed 2004 — akty sprzed 2004 prawie nie wchodzą do puli (rzadko mają status obowiązujący z dokumentem w RU),
więc warstwa „przed 2004” jest niedoreprezentowana. Skany i tabele (stare plany) mogą wymagać celowego dolosowania
tej warstwy (np. filtr na datę wejścia w życie); wymaga to zgody na dodatkowe żądania. Kandydaci to 34 akty, nie
„40”: pula ważnych losowań po odrzuceniach i limitach wyczerpała się przed osiągnięciem 40; rezerwa (12) jest w pliku.
Wymóg etapu 1 (20 dokumentów, ≥ 10 nowych gmin) spełnia z zapasem już sama lista wybranych, nawet po odpadnięciu
części dokumentów w przesiewie.

Uwagi do przeglądu listy przez właściciela:

- Wykluczenie gmin z pkt 1 działa po kodzie TERYT (tylko miasta na prawach powiatu z listy) i po nazwie w tytule lub
  organie; nazwy odmienione („w Ostrowie Wielkopolskim”) mogą umknąć. Lista nie zawiera żadnej z wykluczonych gmin
  z rozpoznanych nazw, ale ostateczne sprawdzenie należy do właściciela (pkt 7, poz. 3).
- Wielu kandydatów to dokumenty z serwisów dostawców (`e-mapa.net`, `rastry.gison.pl`, `mpzp.igeomap.pl`,
  `mapa.inspire-hub.pl`): przed pobraniem trzeba sprawdzić warunki korzystania i TLS (pkt 4); odrzucone zapisuje się
  w README korpusu.
- Łącza prowadzą do dokumentów wskazanych przez rejestr; część to dzienniki urzędowe (`edzienniki`, `legalact`),
  część BIP. Rodzaj dokumentu (uchwała, wypis, załącznik) i jego kompletność rozstrzyga przesiew.

## 7. Checklista decyzji właściciela (MP-01)

Dopóki pozycje oznaczone jako blokujące nie są odhaczone, żaden dokument nie jest pobierany ani anotowany.
Pozycje 1–2 (kto i za ile), 10 (rozmiar) i 3 (operat losowania i lista) odpowiadają „decyzjom właściciela 1–3” z backlogu
(`docs/research/mpzp-parser-improvement-report.md`, D.3), pozycja 4 decyzji 9; pozostałe wynikają z protokołu (część II).

**A. Osoby i budżet**

- [ ] 1. *(blokuje start)* **Kto anotuje:** wskazanie dwóch niezależnych anotatorów (A, B) i osoby rozstrzygającej (C), trzech
  różnych osób. Warunki: żadna nie zmienia parsera ani nie ma dostępu do wyników silników na zbiorze; anotatorzy mają
  wiedzę planistyczną wystarczającą do czytania uchwał MPZP; C nie jest A ani B. Sam właściciel może być anotatorem
  tylko wtedy, gdy w okresie anotacji nie zmienia silnika. Osoby anotujące mogą być pracownikami, zleceniobiorcami
  lub zewnętrznym wykonawcą (umowa, poufność zbioru).
- [ ] 2. *(blokuje start)* **Budżet i czas:** liczba godzin na dokument (szacunek do ustalenia na pilotażu 3–5 dokumentów:
  czytanie uchwały, 2–3 strefy, 9 parametrów, ustalenia opisowe, uzasadnienie braków; skan wymaga czytania z obrazu),
  limit kosztu na etap 1 (20 dokumentów) i etap 2 (≥ 60 dokumentów), termin; kto płaci i z jakiego budżetu.
  Etap 2 nie startuje bez wyniku pilotażu etapu 1.
- [ ] 3. *(blokuje pobranie)* **Zatwierdzenie listy:** zatwierdzenie (lub korekta) listy kandydatów z pkt 6
  (`mpzp_blind_stage1_candidates_proposal.csv`), w tym limit pobrań (liczba dokumentów, łączny rozmiar), decyzja o
  dolosowaniu warstwy sprzed 2004 i warstw formatów (skany, tabele, HTML), o rezerwie (12) i o gminach z odmienionymi
  nazwami z listy wykluczeń; potwierdzenie ziarna i samej metody losowania.
- [ ] 4. *(blokuje pobranie)* **Podstawa prawna:** potwierdzenie podstawy wykorzystania tekstów (protokół, pkt 9: akty
  prawa miejscowego, art. 4 pkt 1 ustawy o prawie autorskim; dostęp informacji publicznej), ze wskazaniem, czy
  dokumenty z serwisów dostawców (pkt 6) i załączniki z mapami podkładowymi wymagają osobnej zgody; opinia prawna,
  jeśli właściciel jej potrzebuje (protokół jej nie zastępuje).

**B. Ślepota i przechowywanie**

- [ ] 5. **Kto zmienia silnik** w okresie zbioru ślepego (lista osób i narzędzi; dotyczy także asystenta kodującego) —
  oni nie oglądają zbioru (protokół, pkt 17).
- [ ] 6. **Magazyn zbioru** poza drzewem roboczym zmieniających silnik (np. prywatne repozytorium z kontrolą dostępu lub
  zaszyfrowane archiwum) oraz **kto uruchamia ewaluację** (osoba spoza kręgu zmieniających silnik albo zadanie w
  zamkniętym środowisku) — decyzja przed zamrożeniem; do tego czasu w repozytorium wolno trzymać tylko skróty.
- [ ] 7. **Limit otwarć:** ile otwarć wyników zbiorczych na wydanie (propozycja: 1, nie częściej niż co miesiąc) i ile
  otwarć niezbiorczych unieważnia zbiór (propozycja: 0 — każde przenosi ujawnione dokumenty do rozwojowych).
- [ ] 8. **Rotacja kwartalna:** potwierdzenie rytmu (10–15 dokumentów na kwartał), nowego ziarna dla każdej rotacji i
  osoby koordynującej.

**C. Zakres i progi**

- [ ] 9. **Koordynator zbioru:** osoba prowadząca losowanie, rejestr otwarć i przechowywanie (nie anotuje i nie zmienia silnika).
- [ ] 10. **Zakres etapu 2:** potwierdzenie minimów (≥ 60 dokumentów, ≥ 40 gmin, ≥ 10 województw, ≥ 10 prawdziwych skanów,
  ≥ 5 tabel) i osobnego profilu walidatora; decyzja o dolosowaniu gmin spoza RU z listy usług KIMPZP i o źródle listy.
- [ ] 11. **Wielkość gminy:** czy zasilić losowanie plikiem ludności (źródło, progi klas) zamiast przybliżenia „miasto na
  prawach powiatu / reszta”.
- [ ] 12. **Progi zgodności** (κ ≥ 0,8; zgodność wartości ≥ 0,95; α ≥ 0,8): potwierdzenie albo zmiana przed
  pilotażem (zmiana po anotacji jest niedozwolona) oraz decyzja, czy brak progu dla statusów braku i ustaleń opisowych
  jest wystarczający.
- [ ] 13. **Schemat manifestu:** zlecenie osobnego zadania (konwersja arkuszy CSV do manifestu, zachowanie powodów braku
  i warunków poza manifestem lub rozszerzenie schematu, rozszerzenie walidatora o raport `mpzp_blind_agreement.py`).
