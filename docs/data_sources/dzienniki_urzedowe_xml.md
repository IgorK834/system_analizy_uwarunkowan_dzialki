# Dzienniki urzędowe województw: XML aktów (MP-17)

Rozpoznanie z 24 listopada 2026 r. (data dostępu wszystkich adresów poniżej).
Zakres: czy dzienniki urzędowe województw udostępniają publicznie akty
(w tym uchwały w sprawie MPZP) w postaci XML lub innej strukturalnej, na jakich
warunkach i od kiedy, oraz czy to się nadaje do odtwarzania struktury
§/ust./pkt/lit. i tabel bez zgadywania z PDF. Backlog:
[`docs/research/mpzp-parser-backlog.md`](../research/mpzp-parser-backlog.md),
pozycja MP-17; tło: sekcja B.1 raportu
[`docs/research/mpzp-parser-improvement-report.md`](../research/mpzp-parser-improvement-report.md),
wiersz „Źródłowy XML aktu”.

Oznaczenia: **[źródło]** — widziałem to bezpośrednio pod podanym adresem;
**[wniosek]** — moje wnioskowanie z obserwacji; **[niezweryfikowane]** — nie
sprawdziłem lub nie dało się sprawdzić.

Tryb badania: tylko publiczne adresy, bez logowania i kont, TLS zawsze
włączony, robots.txt uszanowany (na wszystkich badanych hostach:
`Disallow: /login`, mapa strony `/sitemap.xml` [źródło]). Pobrano kilka paczek
na dziennik do katalogu tymczasowego poza repozytorium; zawartość
traktowano wyłącznie jako dane (rozpakowanie biblioteką, bez uruchamiania
czegokolwiek). Nie wykonywano zapytań POST ani zapytań wymagających tokenów.

## 1. Wynik w skrócie

1. **Tak, XML aktu istnieje i jest osiągalny publicznie, ale nie jest
   „reklamowany”.** Trzynaście dzienników z potwierdzonym
   dostępem (plus wielkopolski i mazowiecki, odpowiadające tym samym API) działa na jednej
   platformie (Elektroniczny Dziennik Urzędowy firmy ABCPro) [źródło:
   komentarz w nagłówku pliku `wiza.xml` oraz odnośnik do `abcpro.pl` na
   stronie gov.pl dziennika łódzkiego]. Dla aktów
   opublikowanych mniej więcej od I–IV 2022 r. pod stałym adresem
   `https://<host>/<id-publikacji>/shadow_plik.zipx` leży paczka ZIPX z
   plikiem `akt.xml` w schemacie Legislatora/EAP
   (`http://www.crd.gov.pl/xml/schematy/edap/2010/01/02`). Interfejs WWW
   tego pliku nie linkuje; jego nazwa jest widoczna w podpisie XAdES w
   `pozycja.xml` [źródło, 14 dzienników, ≥ 28 aktów].
2. **XML ma drzewo jednostek redakcyjnych** — elementy `rozdzial`,
   `paragraf`, `ustep`, `punkt`, `litera`, `tiret` z atrybutem numeru `nr`
   i identyfikatorem GUID — oraz tabele (`tabela` / `tabela-word` →
   `wiersz` → `komorka`) [źródło, próby: Ruciane-Nida, Czarny Bór, Opole,
   Kraków 2011].
3. **Załączniki graficzne (rysunek planu, rozstrzygnięcia) są plikami PDF**,
   a tylko niektóre załączniki tekstowe są w samym XML (w Opolu dwa
   załączniki jako `zalacznik` z tabelami; w Ruciane-Nida i Czarnym Borze
   — PDF-y i plik danych przestrzennych) [źródło].
4. **Pokrycie czasowe jest wąskie**: akty sprzed ok. 2022 r. mają w
   dzienniku wyłącznie PDF (próby: 2010–2022 w Małopolsce i warmińsko-
   mazurskim, 2016 w dolnośląskim, 2013 i 2021 w Małopolsce). Jedyny
   znaleziony wyjątek to Kraków 2011 (paczka `Plik.lapx` z `akt.xml`),
   obecnie nie znaleziono potwierdzenia, że to reguła dla całego
   okresu 2010–2012 [źródło, 1 akt].
5. **Warunki korzystania nie są opisane.** Strona „Informacje” dziennika
   mówi o dostępności całodobowej, kwalifikowanym podpisie i
   rozporządzeniu o wymaganiach technicznych; nie znalazłem licencji ani
   regulaminu ponownego wykorzystania [źródło: `/api/information` na hoście
   małopolskim]. Pliki są wprost wymienione w sygnaturze, ale
   brak ich w menu — status prawny ścieżki `shadow_plik.zipx`
   wymaga potwierdzenia u wydawcy (patrz MP-14).
6. **ELI Sejmu nie obejmuje dzienników wojewódzkich** (rozdz. 5).

Rekomendacja: **pilotaż** (rozdz. 7).

## 2. Platforma i punkty wejścia (wspólne dla 14 dzienników)

Wszystko poniżej sprawdzone na hoście warmińsko-mazurskim i powtórzone na
pozostałych (te same ścieżki zwracały dane) [źródło].

| Cel | Adres (wzorzec) | Uwagi |
|---|---|---|
| Lista wydawców i lat | `GET /api/eli/acts` | JSON: kod (`POL_WOJ_xx`), lata, liczba pozycji |
| Metadane pozycji | `GET /api/eli/acts/{kod}/{rok}/{poz}` | tytuł, typ, `textPDF`, `textHTML`, status |
| Lista roku | `GET /api/eli/acts/{kod}/{rok}` | cała lista roku w jednej odpowiedzi, 2–6 MB JSON |
| Lista wg hasła | `GET /api/eli/keywords/` i `.../keywords/{hasło}` | hasło „Planowanie przestrzenne” → ok. 6 tys. pozycji w Małopolsce (3,3 MB) |
| Metryka pozycji (XML) | `GET /eli/{kod}/{rok}/{poz}/ogl/pol/xml` | plik `pozycja.xml`: metadane, lista plików, podpis XAdES |
| Wiza publikacyjna | `GET /eli/{kod}/{rok}/{poz}/ogl/wiza/pol/xml` | **to nie jest tekst aktu**, tylko poświadczenie wizy do publikacji (kilka KB) |
| PDF aktu | `GET /eli/{kod}/{rok}/{poz}/ogl/pol/pdf` | |
| Pliki publikacji | `GET /{id}/akt.pdf`, `/{id}/Zalacznik*.pdf|xml|gml`, `/{id}/shadow_plik.zipx` | `{id}` bierze się z elementu `psa:id` w `pozycja.xml`, np. `WDU_N/2024/863` |
| Wyszukiwanie w UI | pole „Szukaj w tytule aktu” (POST `/api/LegalActs/search`, POST `/api/SearchLegalAct`) | nieużyte (POST, możliwe tokeny anty-CSRF) [niezweryfikowane] |

Uwagi techniczne [źródło]:

- Kod w ELI jest inny niż prefiks katalogu plików (np. `POL_WOJ_WM` vs.
  `WDU_N`): ścieżkę plików należy brać z `pozycja.xml`.
- Serwer nie obsługuje nagłówka `Range` (odpowiada 200 z pełnym ciałem), a
  `HEAD` zwraca 405; rozmiar paczki widać tylko z `Content-Length` przy GET.
  Nie da się więc pobrać samego `akt.xml` z wnętrza ZIPX bez ściągnięcia
  całej paczki (w próbach od 0,2 MB do 127 MB, mediana ok. 7 MB).
- Plik `pozycja.xml` wylicza publiczne pliki aktu (np. `Zalacznik4.gml`,
  `wiza.xml`, `wiza.html`, `akt.pdf`), ale **nie** wymienia `shadow_plik.zipx`
  w liście `pliki`; nazwa pojawia się wyłącznie jako `Reference` w
  podpisie (`URI="shadow_plik.zipx"`) [źródło].
- Interfejs użytkownika celowo ukrywa załączniki `wiza.xml`, `pozycja.xml`,
  `pdf źródłowy`, `pdf xades` w trybie „NDAP” (skrypt strony) [źródło:
  `/js/main.min.js` hosta warmińsko-mazurskiego].
- Podpis w `pozycja.xml` zawiera skróty SHA-256 `akt.pdf`, `wiza.xml` oraz
  (gdy występuje) `shadow_plik.zipx`, co pozwala zweryfikować spójność
  paczki z opublikowanym PDF-em [źródło].

## 3. Tabela per dziennik

Kolumny: adres hosta; kod ELI i lata dostępne w API (z `/api/eli/acts`, 24.11.2026);
liczba pozycji ogółem; stan XML; próba (1–2 uchwały MPZP lub inne akty
próbne); wynik próby; wyszukiwanie po numerze.

Wszystkie wiersze: warunki dostępu — publicznie, bez logowania; licencja/regulamin
ponownego wykorzystania **nieustalone** (rozdz. 1, pkt 5). Wyszukiwanie po numerze
uchwały i gminie: brak dedykowanego pola po numerze; praktycznie przez
tytuł (pole wyszukiwania w UI, listę roku lub listę wg hasła w API; tytuł
zawiera „Uchwała nr …” i organ) [wniosek].

| Dziennik (woj.) | Adres [źródło] | Kod ELI, lata, pozycji | XML / format | Próba i wynik |
|---|---|---|---|---|
| warmińsko-mazurskie | `https://edzienniki.olsztyn.uw.gov.pl` | `POL_WOJ_WM`, 2010–2026, 85 271 | `shadow_plik.zipx` z `akt.xml` od ok. I–V 2022 (poz. 30/2022: brak; 2500/2022: jest); `Zalacznik*.gml/xml` (dane przestrzenne) | **Ruciane-Nida LXXIV/686/2023 (`WDU_N/2024/863`, fixture holdout):** pobrano ZIPX (11,2 MB) → `akt.xml` 62 KB, 21 `paragraf`, 8 `ustep`, 72 `punkt`, 4 `litera`; `Zalacznik4.xml` (zasięg planu), 3 PDF-y; **tak**. Dodatkowo poz. 44 i 46/2024: ZIPX istnieje (nie pobrano). Uchwała Pisz XXI/232/20 (fixture): nie zlokalizowana w API [niezweryfikowane] |
| dolnośląskie | `https://edzienniki.duw.pl` | `POL_WOJ_DS`, 2009–2026, 108 942 | ZIPX od 2024 (próby); `Zalacznik4.xml` | **Czarny Bór LXXXI/420/2024 (`WDU_D/2024/1615`, holdout):** ZIPX 1,8 MB → `akt.xml` 66 KB: 18 `paragraf`, 39 `ustep`, 79 `punkt`, 52 `litera`, 5 `rozdzial`, 10 `tiret`; strefa `1MN` w osobnym § z ustępami (przeznaczenie, parametry); **tak**. **Legnica XXIV/220/16 (`WDU_D/2016/4379`, holdout):** `shadow_plik.zipx` 404, tylko `akt.pdf` + `Zalacznik1.pdf`; **nie**. Poz. 13 i 14/2024 (Miłkowice): ZIPX jest |
| małopolskie | `https://edziennik.malopolska.uw.gov.pl` | `POL_WOJ_MP`, 1999–2026, 195 172 | ZIPX od ok. XII 2022 (poz. 30/2022: brak; 30/2023: jest, 0,8 MB); wcześniej PDF; wyjątek Kraków 2011: `Plik.lapx` | **Kraków Stare Miasto XII/131/11 (`WDU_K/2011/255/2059`, fixture):** pobrano `Plik.lapx` (7,2 MB, ZIP) → `Content/akt.xml` 595 KB: 117 `paragraf`, 498 `ustep`, 1258 `punkt`, 749 `litera`, 33 `tiret`, 2 `tabela`; plan opisowy, symbole stref są w tekście jako zakresy, nie jako osobne karty; ponadto `Printable.html` 3,8 MB (HTML z pełnym tekstem). **Tak (XML)**. **Kraków Bieńczyce LXX/1007/13 (`2013/2746`):** tylko PDF-y; **nie**. **Kraków Kleparz LIII/1464/21 (`2021/1156`):** PDF + `Zalacznik4.gml`, ZIPX 404; **nie**. Poz. 114 (Trzyciąż) i 396 (Kraków, CXXV/3418/23)/2024: ZIPX jest (127 MB dla Krakowa, brak Range) |
| opolskie | `https://duwo.opole.uw.gov.pl` | `POL_WOJ_OP`, 2001–2026, 77 464 | ZIPX od ok. II–III 2022 (poz. 400/2022 z 31.01.2022: brak; 1000/2022 z 29.03.2022: jest) | **Opole Gosławice Va LXXXII/1404/23 (`WDU_O/2024/40`):** ZIPX 4,5 MB → `akt.xml` 143 KB: 8 `paragraf`, 3 `rozdzial`, 15 `ustep`, 42 `punkt`, 10 `litera`, 4 `tabela-word`, 155 `wiersz`, 243 `komorka`; załączniki 2 i 3 **w samym XML** (`zalacznik` z tekstem i tabelami); załącznik 1 (rysunek) PDF; **tak**. Poz. 49/2024 (Tarnów Opolski): ZIPX jest |
| świętokrzyskie | `https://edziennik.kielce.uw.gov.pl` | `POL_WOJ_SK`, 2009–2026, 80 577 | ZIPX (2024) | Poz. 128/2024 (rozstrzygnięcie nadzorcze, nie MPZP): ZIPX 0,2 MB → `akt.xml` 15 KB (rozstrzygnięcie, bez §); poz. 2206/2024 (MPZP): ZIPX 17,5 MB istnieje, nie pobrano; **struktura MPZP nieustalona** |
| podlaskie | `https://edziennik.bialystok.uw.gov.pl` | `POL_WOJ_PL`, 2009–2026, 91 426 | ZIPX (2024) | Poz. 731/2024 (rozstrzygnięcie nadzorcze): ZIPX 0,19 MB, w środku `akt.xml` 15 KB, `Word/akt.docx`; poz. 217/2024 (MPZP): ZIPX 6,6 MB istnieje, nie pobrano; **struktura MPZP nieustalona** |
| śląskie | `https://dzienniki.slask.eu` | `POL_WOJ_SL`, 2005–2026, 154 163 | ZIPX (2024); `Zalacznik4.xml` | Poz. 114 i 115/2024 (MPZP): ZIPX 7,9 i 10,1 MB istnieje, nie pobrano; **struktura nieustalona**. Bielsko-Biała LIII/749/98 (fixture, skan): dziennik zaczyna się w API od 2005 → **brak** [wniosek] |
| pomorskie | `https://edziennik.gdansk.uw.gov.pl` | `POL_WOJ_PM`, 2001–2026 (z lukami), 98 438 | ZIPX (2024) | Poz. 189 i 197/2024 (MPZP): ZIPX 8,6 i 10,2 MB istnieje, nie pobrano; **struktura nieustalona** |
| łódzkie | `https://dziennik.lodzkie.eu` (również `http://`, tak podaje urząd) | `POL_WOJ_LD`, 2009–2026, 123 820 | ZIPX (2024); `Zalacznik4.gml` | Poz. 78 i 242/2024 (MPZP): ZIPX istnieje, nie pobrano; **struktura nieustalona** |
| lubuskie | `https://dzienniki.luw.pl` (adres z BIP urzędu: `https://bip.lubuskie.uw.gov.pl/wojewoda/dziennik_urzedowy`) | `POL_WOJ_LS`, 2009–2026, 52 283 | ZIPX (2024) | Poz. 181 i 182/2024 (MPZP): ZIPX istnieje, nie pobrano; **struktura nieustalona** |
| kujawsko-pomorskie | `https://edzienniki.bydgoszcz.uw.gov.pl` (host `edziennik.bydgoszcz...` zwrócił 403) | `POL_WOJ_KP`, 2009–2026, 101 395 | ZIPX (2024); `Zalacznik*.gml` | Poz. 696 i 697/2024 (MPZP): ZIPX istnieje, nie pobrano; **struktura nieustalona** |
| lubelskie | `https://edziennik.lublin.uw.gov.pl` | `POL_WOJ_LB`, 2010–2026, 99 647 | ZIPX (2024) | Poz. 427 i 455/2024 (MPZP): ZIPX istnieje, nie pobrano; **struktura nieustalona** |
| podkarpackie | `https://edziennik.rzeszow.uw.gov.pl` | `POL_WOJ_PK`, 2005–2026, 97 213 | ZIPX (2024) | Poz. 59 i 152/2024 (MPZP): ZIPX 98,6 i 33,3 MB istnieje (największe w próbie), nie pobrano; **struktura nieustalona** |
| wielkopolskie | `https://edziennik.poznan.uw.gov.pl` | `POL_WOJ_WP`, 2010–2026, 152 419 (z `/api/eli/acts` i listy roku 2024: 11 120 pozycji) | **nieustalone** | Lista roku i kod ELI odpowiedziały wcześniej tego dnia, ale przy próbie pobrania pojedynczych pozycji (poz. 248 i 669/2024) serwer przekierowywał każdy adres, także stronę główną, na `404_notfound` (HTTP 302) albo przekraczał limit czasu; ZIPX → 500. Prawdopodobna awaria po stronie dziennika; powtórzyć. Tej platformy dotyczy ta sama architektura [wniosek] |
| mazowieckie | `https://edziennik.mazowieckie.pl` | `POL_WOJ_MZ`, 2009–2026, 217 824 (odczyt przez narzędzie do czytania stron) | **nieustalone** | `curl` nie łączy się z tym hostem (błąd HTTP/2 `INTERNAL_ERROR`, także po wymuszeniu HTTP/1.1; DNS wskazuje CDN Akamai) — przypuszczalnie blokada automatu; strona główna i `/api/eli/acts` odczytane innym narzędziem i potwierdzają tę samą platformę (stopka „Elektroniczne Dzienniki Urzędowe”, ścieżki `/download`, `/informations`). Uchwały Góra Kalwaria nie sprawdzono. Plików ZIPX/`pozycja.xml` nie pobrano |
| zachodniopomorskie | **nieustalone** | — | **nieustalone** | Nie znalazłem adresu dziennika ani na stronie urzędu (gov.pl/web/uw-zachodniopomorski), ani w wyszukiwaniu; próby domyślnych nazw hostów nie rozwiązały się w DNS (nie podaję ich, bo nic nie potwierdzają) |

Uwaga do próbek 2024: numery pozycji dobrano z listy roku (pierwsze
uchwały „w sprawie uchwalenia miejscowego planu…”), nie z manifestów
fixture’ów, bo większość uchwał fixture’ów (m.in. Góra Kalwaria, Pisz,
Bielsko-Biała) nie była w badanych dziennikach lub nie udało się ich
odnaleźć w liście.

## 4. Struktura `akt.xml` (opis własnymi słowami)

Źródło: pliki rozpakowane z ZIPX Ruciane-Nida (WM), Czarny Bór (DS), Opole,
`Plik.lapx` Kraków 2011 (MP). [źródło]

- **Korzeń** to element `uchwala` (dla innych typów aktów inny element, np.
  `rozstrzygniecie-nadzorcze`) w przestrzeni nazw
  `http://www.crd.gov.pl/xml/schematy/edap/2010/01/02`; komentarz nagłówkowy
  wskazuje edytor („Legislator …” w 2022–2024, „EAP 1.5.1.2” w 2011).
  Ta sama przestrzeń nazw w obu epokach.
- `metryka` niesie numer uchwały, datę, organ (w dopełniaczu i mianowniku) i
  tytuł. Dalej `podstawa-prawna`, jednostki treści, `podpisy`, opcjonalnie
  `zalaczniki` i `uzasadnienie`.
- **Jednostki redakcyjne**: `rozdzial` → `paragraf` → `ustep` → `punkt` →
  `litera` → `tiret`, zagnieżdżone tak jak w tekście; każda ma atrybut
  numeru (`nr`) i GUID (`id`); w nowszych plikach także sekwencyjny `par`.
  W Ruciane-Nida pierwszy § ma `nr="1"`, a jego drugi ustęp zawiera pięć
  punktów — hierarchia jest wprost w drzewie, nie trzeba jej zgadywać.
- **Tekst w jednostce** to `fragment`/`akapit` oraz tekst mieszany z
  elementami wbudowanymi: `nbsp`, `nl`, `tab`, `wytluszczenie`,
  `indeks-gorny`, `cyfra-rzymska`. Twarde spacje są osobnym elementem
  (np. ok. 500 w jednej uchwale), więc ekstrakcja tekstu musi je
  zamieniać na spację (to wymaganie dla ewentualnego importera).
- **Tabele**: `tabela` (2011) lub `tabela-word` (2022+) →
  `kolumny-podzial` (szerokości) → `wiersz` → `komorka` → `akapit`.
  Tabele z danymi w załącznikach występują w XML tylko wtedy, gdy załącznik
  jest redagowany w edytorze (`zalacznik`); załączniki jako pliki mają
  wpis `zalacznik_bin` z nazwą pliku i skrótem SHA-512.
- **Załączniki**: rysunek planu i rozstrzygnięcia to zwykle
  `ZalacznikN.pdf`; dane przestrzenne planu (art. 67a ustawy o
  planowaniu i zagospodarowaniu przestrzennym) są plikiem `Zalacznik*.xml`
  lub `.gml` — w próbach zawierają obiekt „akt planowania przestrzennego”
  (zasięg, typ planu, status, odwołania do dokumentu i rysunku), **bez
  parametrów stref** (nie znaleziono elementów typu wysokość, intensywność,
  symbol) [źródło: `Zalacznik4.xml` z Trzyciąża i Ruciane-Nida].
- Dodatkowo w ZIPX: `metadane.xml` (metadane w standardzie MSWiA),
  `akt.pdf` (PDF opublikowany), katalog `Properties/*.xml` (informacje
  redakcyjne: formatowanie, odsyłacze, adnotacje), `Content/*.dat`
  (format wewnętrzny edytora; nie badałem).
- W jednej z próbek (Białystok, rozstrzygnięcie nadzorcze) ZIPX zawierał
  także `Word/akt.docx` obok `akt.xml` [źródło].

## 5. ELI Sejmu i eli.gov.pl a dzienniki wojewódzkie

- `https://api.sejm.gov.pl/eli/acts` wylicza wyłącznie dwóch wydawców:
  Dziennik Ustaw (98 130 aktów) i Monitor Polski (66 906) [źródło, 24.11.2026].
  Zapytanie o `https://api.sejm.gov.pl/eli/acts/POL_WOJ_MP` zwraca 404 i
  `.../acts/POL_WOJ_WM/2024/863` też 404 [źródło].
- `https://eli.gov.pl` (robots.txt zezwala) obsługuje Dz.U. i M.P.; zapytanie
  o `https://eli.gov.pl/eli/POL_WOJ_WM/2024/863/ogl/pol/pdf` zwróciło błąd
  serwera 500 [źródło] — [wniosek] dzienniki wojewódzkie tam nie są
  udostępniane (lub nie tą ścieżką).
- Każdy dziennik wojewódzki ma za to własne, lokalne API zgodne ze wzorcem
  ELI (`/api/eli/...`, kody `POL_WOJ_xx`, ścieżki `/eli/{kod}/{rok}/{poz}/...`),
  ale **bez jednego wspólnego punktu wejścia**: trzeba znać host każdego z
  16 dzienników i zmapować gminę → województwo (to już mamy w manifestach).

## 6. Ocena przydatności dla parsera MPZP

| Kryterium | Ocena | Dowód / uwaga |
|---|---|---|
| Hierarchia §/ust./pkt/lit. bez zgadywania | **Wysoka** tam, gdzie XML jest | Drzewo w `akt.xml` z numerami; Kraków 2011: 117 § i 498 ust. odtwarzalne bez OCR i bez heurystyk |
| Tabele | **Średnia** | Struktura wiersz/komórka jest w XML; tabela w załączniku-pliku (PDF) pozostaje poza XML; tabele z podpisami też są oznaczone jako tabele (trzeba je odfiltrować) |
| Załączniki tekstowe (np. ustalenia szczegółowe w załączniku) | **Zmienna** | Opole: dwa załączniki w XML; Ruciane-Nida/Czarny Bór: załączniki to PDF-y (rysunek, rozstrzygnięcia). Odsetek MPZP z kartami terenu w załączniku PDF: nieustalony |
| Rozwiązuje problem planów opisowych (np. Kraków Stare Miasto) | **Nie** | XML daje strukturę, ale nie symbole stref ani parametry, które w planie opisowym nie istnieją jako karty |
| Rozwiązuje problem skanów | **Częściowo** | Skany PDF sprzed 2022 nie mają XML, więc OCR zostaje; XML dotyczy aktów nowych |
| Pokrycie czasowe | **Niska** | ZIPX od ok. I–V 2022; wcześniej PDF; pojedyncze akty 2010–2012 z `.lapx` [próba 1 aktu] |
| Pokrycie terytorialne | **Wysoka, z lukami** | 13 dzienników z próbami; 2 niepotwierdzone w próbach (WP, MZ); 1 bez adresu (ZP) |
| Ryzyko prawne/regulaminowe | **Nieznane** | Plik nie jest linkowany w UI, licencja niezapisana |
| Stabilność | **Niepewna** | Ścieżka nie jest udokumentowana; skrypt strony ukrywa pliki w trybie NDAP; awaria WP w trakcie badania |
| Koszt pobrania | **Duży na akt** | Brak `Range`, ZIPX 0,2–127 MB (mediana ok. 7 MB w 25 pobranych nagłówkach) |

## 7. Rekomendacja: pilotaż

**Pilotaż, nie wdrożenie produkcyjne.** Wartość: dokładna struktura dla
aktów z lat 2022+; to mniejszość planów obowiązujących, ale w największym
stopniu te, które będą w Rejestrze Urbanistycznym i w nowym kontrakcie po
2026 r. Ryzyka: brak potwierdzenia warunków, niska ciągłość, wielkość paczek.

**Warunki wejścia do pilotażu (wszystkie):**

1. Pisemna odpowiedź wydawcy dziennika (urząd wojewódzki) lub dostawcy
   platformy (ABCPro), że pobieranie `shadow_plik.zipx` i `Zalacznik*` jest
   dozwolone, na jakich warunkach i w jakim trybie (limit zapytań).
   Do tego czasu wyłącznie pobieranie na żądanie dla pojedynczej działki, bez
   przeglądania list.
2. Test na ≥ 30 aktach MPZP z lat 2022–2026 z ≥ 6 dzienników (w tym
   Mazowieckie i Wielkopolskie, jeśli odpowiedzą): zgodność drzewa XML z
   drzewem odtworzonym z PDF-a przez obecny parser (porównanie
   numeracji §/ust./pkt, liczba jednostek, tabel).
3. Kryteria sukcesu: ≥ 95 % aktów ze strukturą kompletną (brak „sierot”
   punktów), ≥ 90 % `akt.xml` czytelnych bez wyjątków (`nbsp`, `nl`, tabele
   zagnieżdżone), odsetek aktów, w których `akt.xml` nie zawiera ustaleń
   szczegółowych (załącznik tylko PDF), zmierzony i raportowany.
4. Tryb pobierania: mapowanie uchwały → dziennik po gminie/województwie,
   znalezienie pozycji po tytule (lista roku lub hasło), pobranie
   `pozycja.xml`, potem ZIPX; cache po skrócie z podpisu.

**Szacunek rozmiaru.**

- Rozpoznanie (MP-17): zrobione.
- Pilotaż (kroki 2–3 + odczyt jednego dziennika end-to-end, bez integracji
  z produkcją): **M** — ok. 3–5 dni (importer `akt.xml` → drzewo,
  porównywarka z parserem PDF, raport).
- Wdrożenie produkcyjne (16 dzienników, harmonogram, monitorowanie zmian
  ścieżki): **M–L**, zależnie od odpowiedzi wydawców; bez zgody — nie.
- Wolumen: listy lat w API pokazują dla 2024 r. ok. 3,4 tys. pozycji z
  „miejscowy plan zagospodarowania” w tytule w 14 dziennikach (WP 505, DS 484,
  MP 359, SL 346, PM 319, LD 249, PK 216, WM 201, LB 194, KP 160, OP 129,
  LS 98, SK 86, PL 81; bez MZ i ZP); w tym zmiany planów, nie tylko nowe plany
  [wniosek, zliczanie po tytule, może zawierać uchwały o przystąpieniu].
  Przy medianie ok. 7 MB i skrajnych 127 MB masowy mirror roku to rząd
  dziesiątek GB [niezweryfikowane, szacunek] — dlatego tryb „na żądanie”.

**Kiedy „nie wdrażać”:** jeśli wydawcy odmówią lub zażądają licencji
niekompatybilnej z użyciem w usłudze; jeśli test na 30 aktach pokaże, że
ustalenia szczegółowe są w większości poza `akt.xml`; jeśli ścieżka
`shadow_plik.zipx` zniknie z kolejnych wersji platformy.

**Kiedy „wdrażać”:** po pozytywnym pilotażu i zgodzie wydawców, jako
źródło drzewa struktury dla aktów 2022+, z PDF jako rezerwą i z
dowodem (skrót podpisu z `pozycja.xml`).

## 8. Lista nieustalonych

1. Warunki prawne ponownego wykorzystania plików z dziennika (licencja,
   regulamin, limity); status ścieżki `shadow_plik.zipx` (nielinkowana).
2. Zachodniopomorskie: adres dziennika.
3. Wielkopolskie: stan po awarii (przekierowanie na `404_notfound`
   24.11.2026), obecność ZIPX; mazowieckie: ZIPX/`pozycja.xml` (blokada
   klienta `curl`), uchwała Góra Kalwaria IV/30/2024 nie sprawdzona.
4. Struktura `akt.xml` dla MPZP w dziennikach: SK, PL, SL, PM, LD, LS, KP, LB,
   PK (istnienie ZIPX potwierdzone, zawartość nie pobrana; dla SK i PL
   zbadano tylko rozstrzygnięcie nadzorcze).
5. Dokładna data początku ZIPX w każdym dzienniku (zbadano OP, WM i MP: od
   ok. I–V 2022; pozostałe — tylko próba z 2024).
6. Czy akty z 2010–2022 mają w innych dziennikach ukryte pliki XML (próby
   tylko w MP, WM, DS, OP: brak, z wyjątkiem Krakowa 2011).
7. Wyszukiwarka POST (`/api/LegalActs/search`) — możliwości filtrowania po
   numerze i organie; nie testowana.
8. Odsetek MPZP, w których ustalenia szczegółowe są w załączniku-pliku
   (PDF) zamiast w `akt.xml`.
9. Znaczenie flagi `textHTML` w metadanych oraz adresu `.../ogl/pol/html`
   (zwraca niewielki dokument ok. 3 KB, rozmiarem odpowiadający wizie, nie
   tekstowi aktu) — domniemanie, nie potwierdzone.
10. Zawartość `Content/*.dat` i poprawność weryfikacji podpisu XAdES
    (podpisu nie weryfikowano).
