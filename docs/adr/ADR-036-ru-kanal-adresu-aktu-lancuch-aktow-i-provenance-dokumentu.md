# ADR-036 — RU jako podstawowy kanał adresu tekstu aktu, łańcuch aktów zamiast braku wyniku, provenance dokumentu

Status: przyjęta technicznie 2026-11-24 (MP-05); trzy decyzje czekają na potwierdzenie właściciela (sekcja „Do potwierdzenia”). Rozstrzygnięcia z 2026-11-25: [rejestr decyzji](../research/mpzp-owner-decisions-2026-11-25.md).
Powiązane: [ADR-016](ADR-016-kimpzp-discovery-acts-and-source-status.md) (KIMPZP jako lista aktów), [ADR-020](ADR-020-mpzp-acts-ru-channel-precedence-and-state.md)
(kanał RU, przecięcie z granicą aktu, reguła pierwszeństwa informacyjnego, stan MPZP), [ADR-035](ADR-035-kontrakt-stanu-parametrow-i-ustalen-opisowych-mpzp.md)
(strefa bez odczytu nie udaje odczytu), badanie [mpzp-parser-improvement-report.md](../research/mpzp-parser-improvement-report.md) (A.4, C.1),
zadanie [mpzp-parser-backlog.md](../research/mpzp-parser-backlog.md) (MP-05), kontrakty źródeł: [mpzp_contracts.md](../data_sources/mpzp_contracts.md).

## Kontekst

Do MP-05 adres tekstu uchwały brał się wyłącznie z KIMPZP (`discovery.uchwala_url`), choć od AU-101 tor produkcyjny odpytuje też Rejestr
Urbanistyczny (RU), który dla aktu przecinającego działkę zwraca dokument uchwalający z łączem (`DokumentFormalny.lacze`). Skutki widoczne w smoke
z 2026-10-13 (30 działek korpusu): 14 × `MPZP_DOCUMENT_OR_SYMBOL_MISSING`, 11 × `MPZP_DISCOVERY_UNAVAILABLE`. Lejek „od działki” (MP-02) pokazał dwa
wzorce: Bielsko-Biała — RU wybiera plan `LIII/749/1998` z łączem do tekstu, a tor go nie używa (KIMPZP zwraca błąd usługi); Góra Kalwaria — dwa akty
w punkcie, tor zwraca nic, bez kodu i bez listy. Dodatkowo „RU nie ma aktu” i „planu brak” nie były rozróżnione.

## Decyzje

### 1. Kolejność kanałów adresu tekstu i provenance

Adres tekstu aktu: **RU (akt przecinający działkę → dokument uchwalający → `lacze`), potem KIMPZP**. Dokładnie (`_merged_document`):

1. RU, gdy dokument aktu ma rodzaj `adopting` (uchwała uchwalająca);
2. KIMPZP (`text_url`, a gdy go brak `www_url`);
3. RU, gdy jedynym dokumentem jest dokument ogólny (`other`) — z kodem `MPZP_ACT_DOCUMENT_KIND_OTHER`;
4. uchwała o przystąpieniu (`commencement`) **nigdy nie jest adresem tekstu planu** (`usable_text_url` zwraca `None`), choć zostaje widoczna w `document_url`
   z `document_kind = commencement` (kontrakt AU-101 bez zmian).

Rekord aktu niesie `ru_document_url`, `kimpzp_document_url` i `document_channel` (kanał, który dał `document_url`). W odpowiedzi API:
`mpzp_acts[].document_channel` (`mpzp_ru` | `kimpzp`) oraz `mpzp_status.document_selection.document_channel`/`zone_symbols_channel`. Jeden akt wskazany przez
oba kanały jest łączony po numerze uchwały (ADR-020 pkt 4); gdy adresy się różnią, wygrywa RU, a adres KIMPZP zostaje w `kimpzp_document_url`.

### 2. Symbol strefy

RU nie zawiera wydzieleń stref (ADR-004), więc **nie daje symbolu**. Symbole pochodzą z KIMPZP (symbole dopasowanego aktu; symbole bez przypisania do aktu —
tylko gdy KIMPZP ma jeden obowiązujący akt), z wektora gminy albo z ręcznego wyboru (te dwie ścieżki działają jak dotąd, poza tą funkcją). Gdy adres dokumentu jest,
a symbolu brak, wynik to `document_without_symbol`: dokument jest zwrócony (`mpzp_acts[].document_url`, `document_selection.document_url`) z jawnym kodem
`MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL` w ostrzeżeniach i w `document_selection.reason_code`. **Nie powstaje strefa** i nie ma odczytu parametrów — zgodnie z ADR-035
strefa bez odczytu nie może udawać odczytu (stan `not_checked` dotyczy stref, a tej strefy nie ma). Kod `MPZP_DOCUMENT_OR_SYMBOL_MISSING` zostaje wyłącznie dla
„brak adresu dokumentu w żadnym kanale”.

### 3. Czysta funkcja kandydata dokumentu

`app.services.mpzp_document_candidate.select_document_candidate(resolution, *, as_of=None) -> DocumentCandidate` — czysta funkcja (bez bazy, sieci i zegara poza
domyślnym dniem) nad wynikiem scalenia kanałów. Zwraca: wynik (`ready`, `document_without_symbol`, `no_document`, `chain_unresolved`, `complementary_parts`, `no_act`),
kod zatrzymania toru (`gate_code`), akt z tekstem właściwym, adres i jego kanał, symbole i ich kanał, łańcuch aktów, komunikat. Wywołują ją: orkiestrator
(`_analyze_mpzp_best_effort`, `_discovery_with_candidate`), budowa `mpzp_status` i ewaluator lejka MP-02 — ewaluator nie ma już własnej kopii bramki
(`production_gate`, `discovery_with_selected_act`, `production_document_url` usunięte), więc mierzy ten sam kod.

Kody zatrzymania: `no_act` — kod stanu MPZP (`MPZP_NO_ACT_AT_PARCEL` → ostrzeżenie `MPZP_NOT_FOUND` jak dotąd; `MPZP_SOURCE_UNAVAILABLE`, `KIMPZP_NO_SERVICE_FOR_AREA`,
`MPZP_NOT_DETERMINED` — bez dodatkowego ostrzeżenia, kody niesie stan i discovery; `MPZP_ONLY_NON_BINDING_ACTS` — nowe ostrzeżenie z listą aktów); `chain_unresolved` —
`MPZP_ACT_CHAIN_UNRESOLVED`; `complementary_parts` — `MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS`; `no_document` — `MPZP_DOCUMENT_OR_SYMBOL_MISSING`;
`document_without_symbol` — `MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL`. **Każde zatrzymanie toru ma kod** (dotąd kilka aktów w punkcie dawało pusty wynik bez ostrzeżenia).

### 4. Łańcuch aktów (`mpzp-act-chain/1.0`)

Moduł `modules/planning/domain/mpzp_act_chain.py`. Dla każdego aktu: plan (uchwała uchwalająca), zmiany (`dokumentZmieniajacy`) i uchylenia
(`dokumentUchylajacy`, `dokumentUniewazniajacy`) jako kroki z numerem, adresem, datą „obowiązuje od” i **stanem na dzień analizy** (`in_force`, `not_yet_in_force`,
`ended`, `date_unknown`). Wynik łańcucha: `single` (jeden akt w punkcie), `resolved_by_repeal` (jeden akt po jawnym uchyleniu pozostałych), `complementary_parts`
(kilka aktów w rozłącznych częściach działki — brak jednego tekstu), `unresolved` (akty mogą się nakładać, dane nie rozstrzygają), `none`. Tekst właściwy wskazuje
się **tylko** dla `single` i `resolved_by_repeal`; w pozostałych przypadkach wynik to lista aktów z kodem (`document_selection.chain[]`). Zmiany planu nie zastępują
tekstu bazowego (nie ma tekstu jednolitego): tekst właściwy to uchwała uchwalająca, a zmiany obowiązujące (albo o nieznanej dacie) są wymienione i oznaczone kodem
`MPZP_ACT_TEXT_MAY_BE_AMENDED` (ostrzeżenie: wartości mogą być zmienione przez zmiany planu).

### 5. Reguła pierwszeństwa 1.0 → 1.1 (rola bez zmian: informacyjna, jawne sygnały)

> R1a w poniższym brzmieniu (bez geometrii) została poprawiona w wersji 1.2 — zob. „Aneks 2026-12-27”.

`PRECEDENCE_RULE_VERSION` = `mpzp-act-precedence/1.1`. Dodano jedną regułę **R1a**: akt obowiązujący, którego dokument uchylający ma numer uchwały równy numerowi
innego aktu obowiązującego na dzień analizy, dostaje `superseded` (typ był w schemacie od AU-101, nieużywany) z kodem `MPZP_ACT_SUPERSEDED_BY_REPEAL` i nie uczestniczy
w dalszej ocenie. Dokument uchylający bez dopasowania (albo wzajemne uchylenia) **nie rozstrzyga**: akt zostaje z kodem `MPZP_ACT_REPEAL_DOCUMENT_UNMATCHED` i
`manual_review_required`. Pozostałe reguły (R1–R4) i zasada „późniejsza data nie rozstrzyga” zostają. **Rola reguły się nie zmienia**: ADR-020 już wiązał jedyny rozstrzygnięty
akt (`MpzpActsResolution.selected`) z wyborem dokumentu — zmiana polega na tym, że RU dostarcza dodatkowy jawny sygnał (uchylenie wskazujące akt), a decyzja jest widoczna
w wyniku (`precedence`, `document_selection.chain_outcome`, kody), a nie ukryta.

### 6. „Gmina nie zasiliła RU” a „brak planu” — wyłącznie z istniejących statusów źródeł

Statusy kanałów i tabela decyzyjna stanu MPZP (ADR-020 pkt 6) zostają bez zmian; doszły kody wyjaśniające:

- `MPZP_ACT_NOT_IN_RU` (akt) — plan jest wskazany przez KIMPZP, RU odpowiedziało poprawnie i go nie ma: gmina nie zasiliła RU (albo RU jest niepełny); to nie jest brak planu.
- `MPZP_RU_FEED_PRESENT` (kanał RU, `no_match`) — RU zwróciło akty gminy w obwiedni działki, żaden nie przecina działki: RU ma dane gminy, a brak aktu na działce jest informacją.
- `MPZP_RU_FEED_UNCONFIRMED` (kanał RU, `no_match`) — RU nie zwróciło żadnego aktu w obwiedni: pusta odpowiedź **nie rozstrzyga**, czy gmina nie zasila RU, czy planu brak.

Stan `no_match` nadal wymaga, by każdy odpytany kanał odpowiedział poprawnie; błąd któregokolwiek to `unavailable`, „brak serwisu” KIMPZP to `no_coverage`.
Nie wprowadzono wykazu gmin zasilających RU (wymagałby źródła spoza odpowiedzi; zob. „Do potwierdzenia” 3).

### 7. Kontrakt odpowiedzi i zgodność

`MPZP_RESULT_SCHEMA_VERSION` 3.1 → **3.2** (zapis 3.1 nie jest trafieniem cache). Nowe pola, wszystkie opcjonalne: `mpzp_acts[].document_channel`,
`mpzp_status.document_selection` (`MpzpDocumentSelection`: `chain_rule_version`, `as_of`, `outcome`, `reason_code`, `reason_codes`, `message`, `chain_outcome`, `text_act`,
`document_url`, `document_channel`, `zone_symbols`, `zone_symbols_channel`, `chain[]` z `steps[]`). `mpzp_status` jest zapisywany jako JSONB, więc **bez migracji**; snapshot
sprzed zmiany nie ma pola i ładuje się bez błędu. Frontend: typy w `frontend/lib/types.ts`; UI nie pokazuje jeszcze łańcucha (pola są dostępne dla raportu i dalszych zadań).

## Konsekwencje

- Dla gmin, w których KIMPZP zawodzi, a RU ma obowiązujący plan z łączem, tor wskazuje dokument (dziś kończy się brakiem symbolu — jawnie, z kodem, bez strefy).
  Pełny tor do wartości wymaga symbolu: z KIMPZP, wektora albo ręcznego wyboru.
- Przy kilku aktach w punkcie wynik zawiera listę aktów z kodem; dokument nadal nie jest wybierany po cichu.
- Brak dodatkowych żądań sieciowych (wszystko liczone z odpowiedzi już pobieranych kanałów).

## Do potwierdzenia przez właściciela

> **Rozstrzygnięcia** (rejestr `docs/research/mpzp-owner-decisions-2026-11-25.md`): pkt 1 — przyjęte 2026-11-25 (rejestr pkt 6);
> pkt 2 — przyjęte 2026-11-25 (pkt 7); pkt 3 — **nadal otwarte** (rejestr 3.6); pkt 4 — 2026-12-04: zostaje kod bez wstrzymania
> analizy (pkt 21); pkt 5 — 2026-12-04: czytanie tekstów zmian jako zadanie MP-18 w indeksie offline, w żądaniu zostaje
> ostrzeżenie (pkt 32).


1. **Pierwszeństwo RU przed KIMPZP dla adresu tekstu** (także gdy adresy się różnią) — decyzja produktowa; uzasadnienie: RU niesie dokument uchwalający z numerem i datami,
   a KIMPZP bywa zawodny lub podaje stronę BIP zamiast tekstu. Ryzyko: łącza RU bywają nieaktualne albo prowadzą do stron HTML — to samo ryzyko dotyczy KIMPZP.
2. **Reguła R1a** (jawny dokument uchylający wskazujący inny obowiązujący akt → `superseded`) — zmiana wersji reguły pierwszeństwa na 1.1; zmiana reguły wymaga zgody wg ADR-020 pkt 2.
   Nowsza data „obowiązuje od” nadal nie rozstrzyga.
3. **Wykaz gmin zasilających RU** (do odróżnienia „RU puste, bo gmina nie zasiliła” od „planu brak” bez przypadku wskazanego przez KIMPZP) — wymaga źródła (np. katalog CSW RU
   albo licznik aktów gminy z importu POG); decyzja, czy je budować (MP-14/MP-06).
4. **Zachowanie przy `document_without_symbol`**: dziś dokument jest zwracany z kodem, bez wstrzymania analizy; alternatywa — przejście w `waiting_for_user_input` (jak przy braku wektora),
   by użytkownik wskazał symbol z rysunku. Zmienia to przepływ użytkownika, więc nie wprowadzono bez decyzji.
5. **Brak tekstu jednolitego**: gdy plan ma obowiązujące zmiany, parser czyta tekst bazowy (ostrzeżenie `MPZP_ACT_TEXT_MAY_BE_AMENDED`); czy czytać też teksty zmian — osobne zadanie (MP-06).

## Aneks 2026-12-27: uchylenie działa tylko w granicach aktu uchylającego (`mpzp-act-precedence/1.2`, issue 359)

**Błąd reguły 1.1.** R1a oznaczała akt jako `superseded`, gdy dokument uchylający miał numer innego aktu na działce, bez względu na geometrię.
Na działce `026201_1.0010.410_1` (Legnica) akt `XLI/366/09` obejmuje 98,26% działki i ma w RU jako `dokumentUchylajacy` m.in. `XV/151/11`,
który obejmuje 1,74%. Wynik odrzucał `XLI/366/09` i wskazywał tekst `XV/151/11`, czyli plan niewłaściwy dla prawie całej działki.

**Dowody.** Tekst uchwały `XV/151/11` (Dz. Urz. Woj. Dolnośląskiego 2012 poz. 1690) nie ma klauzuli uchylającej — przepisy końcowe (§ 80–82)
ustalają stawkę opłaty, wykonanie i wejście w życie. Skutek uchylający może więc wynikać tylko z ustawy (art. 34 ust. 1 u.p.z.p.), a ta ogranicza
go do terenu objętego nowym planem. W zamrożonym wykazie RU dla Legnicy 57 ze 163 aktów o statusie `legalForce` ma `dokumentUchylajacy`:
RU wpisuje tam także uchylenia częściowe i nie podaje ich zakresu.

**Decyzja (R1a w wersji 1.2).** Następcą jest uczestniczący akt o numerze równym numerowi dokumentu uchylającego. Porównywane są części obu aktów
na działce (EPSG:2180, próg `MIN_INTERSECTION_AREA_SQM` = 0,5 m²), a przy kilku następcach — ich suma:

| Układ części na działce | Skutek dla aktu uchylanego | Kod |
|---|---|---|
| następcy obejmują całą jego część | `superseded` (jak w 1.1) | `MPZP_ACT_SUPERSEDED_BY_REPEAL` |
| części rozłączne | uczestniczy; oba akty `complementary` | `MPZP_ACT_REPEAL_PARTIAL` |
| nakładają się częściowo | uczestniczy poza obszarem następcy; `intersection_area_sqm`, `intersection_pct` i geometria przecięcia nie zawierają tego obszaru | `MPZP_ACT_REPEAL_PARTIAL` |
| brak geometrii którejkolwiek strony | nic nie jest rozstrzygane: `unresolved` i ręczna weryfikacja | `MPZP_ACT_REPEAL_SCOPE_UNKNOWN` |

Dokument uchylający bez następcy (w tym wyrok bez numeru oraz uchylenia wzajemne albo w cyklu) zostaje z `MPZP_ACT_REPEAL_DOCUMENT_UNMATCHED`.
Każdy akt z dokumentem uchylającym, który dalej uczestniczy, wymaga ręcznej weryfikacji (jak w 1.1). Część uchylona przez akt pośredni nie wraca
do najstarszego aktu. Przy aktach w rozłącznych częściach obowiązuje dotychczasowa zasada: brak jednego tekstu, więc nic nie jest odczytywane
automatycznie; komunikat mówi, że uchylenie obejmuje tylko część obszaru. `MPZP_RESULT_SCHEMA_VERSION` 3.6 → 3.7 unieważnia zapisane wyniki.

**Korpus (odtworzenie z zapisanych odpowiedzi z 2026-12-24, 64 działki, 36 z aktami):** zmienia się jedna działka — `026201_1.0010.410_1`:
`XV/151/11 applies` + `XLI/366/09 superseded`, tekst `XV/151/11` → oba `complementary`, bez wskazanego tekstu.

**Otwarte.** (1) Czy akt obejmujący prawie całą działkę ma być czytany mimo skrawka drugiego aktu (dziś nie — brak uzgodnionego progu).
(2) Strefy z lokalnego importu wektorowego nie są filtrowane przez regułę pierwszeństwa (tak jak w 1.1). (3) Zakres uchylenia z tekstu uchwały
nie jest odczytywany; porównywana jest tylko geometria z RU.

## Aneks 2026-12-27 (2): tekst aktu dominującego (`mpzp-dominant-act/1.0`)

**Decyzja właściciela (2026-12-27):** gdy jeden akt obejmuje prawie całą działkę, a drugi tylko skrawek, parametry są czytane z aktu dominującego.
Rozstrzyga to punkt (1) z listy „Otwarte” poprzedniego aneksu.

**Reguła.** Tekst aktu jest wybierany, gdy obejmuje on co najmniej 95% działki (`DOMINANT_ACT_MIN_SHARE_PCT`, włącznie), a każdy akt uczestniczący ma
geometrię, status `binding` i pierwszeństwo `complementary`. Regułę blokują: nieznany zakres uchylenia, nieudany albo niepełny odczyt RU, akt z RU
o nieużytecznej geometrii, który może obowiązywać, oraz strefy z lokalnego importu wektorowego. Wynik łańcucha pozostaje `complementary_parts`.

**Zastrzeżenie.** `document_selection.dominant_act` podaje wybrany akt, jego udział, resztę działki, której parametry nie dotyczą, i pozostałe akty.
Ten sam tekst jest w API (`MPZP_DOMINANT_ACT_PARTIAL_COVERAGE`), interfejsie, PDF i CSV. Udział strefy w działce pozostaje nieustalony (`null`).
Dokument uchylający bez następcy nie blokuje reguły, ale jest wymieniony w zastrzeżeniu.

**Do potwierdzenia.** Próg 95% jest wartością roboczą, nie ustaloną przez właściciela. Przy obszarze z wielu działek pozostałe 5% może być całą małą działką.

**Kompletność.** Reguła `completeness/1.8` pozostaje bez zmian (decyzja właściciela z 2026-12-27). Strefa z symbolu punktowego liczy się jako sprawdzona
sekcja MPZP także bez odczytanych parametrów, więc `complete` nie oznacza, że parametry są znane.
