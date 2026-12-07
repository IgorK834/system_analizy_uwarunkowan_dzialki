# ADR-038 — Tabele parametrów, dowód obrazowy skanów, teksty zmian planu, leksykon 1.1 i wykaz gmin RU

Status: przyjęta technicznie 2026-12-06 (MP-08, MP-12, MP-16, MP-18 i pkt 3.6 rejestru decyzji). Zakres zgodny z decyzjami
właściciela z 2026-12-04 ([rejestr](../research/mpzp-owner-decisions-2026-11-25.md), część 4: pkt 28–32). **Akceptacja jakości
każdego z tych zadań czeka na zbiór ślepy MP-01** — liczby poniżej pochodzą z korpusów rozwojowych i testów, nie z oceny niezależnej.
Powiązane: [ADR-021](ADR-021-mpzp-zone-section-detection.md) (zakres strefy, układ 6 — tabela), [ADR-013](ADR-013-mpzp-quantity-engine-conditions-calibration.md)
(silnik ilości, kalibracja), [ADR-036](ADR-036-ru-kanal-adresu-aktu-lancuch-aktow-i-provenance-dokumentu.md) (kanał RU, łańcuch aktów),
[ADR-037](ADR-037-indeks-offline-aktow-mpzp-wersje-i-kolejka-przegladu.md) (indeks offline, kolejka przeglądu).

## Wersje i artefakty

| Element | Przed | Po |
|---|---|---|
| leksykon | `quantity-lexicon/1.0` | `quantity-lexicon/1.1` (MP-16) |
| parser `legacy` | `mpzp-parser/3.2-det` | `mpzp-parser/3.3-det` (wartości `legacy` się zmieniają — reguła pkt 5) |
| parser blokowy (`v3`) | `3.2-det+scope.5` | `3.3-det+scope.6` (MP-12 zmienia tylko `v3`) |
| wersja odczytu indeksu | = parser blokowy | `3.3-det+scope.6+amendment-scope/1` (MP-18; zmiana zakresu zmian unieważnia wersje) |
| `MPZP_RESULT_SCHEMA_VERSION` | 3.4 | 3.5 (zapis 3.4 nie jest trafieniem cache) |

Kalibracja pewności (`calibrate_mpzp_confidence.py`), migawka trybów (`freeze_mpzp_parser_modes.py`) i złote odpowiedzi (`build_llm_replay_fixtures.py --check`,
14 rekordów) odświeżone w tej kolejności. W migawce zmieniły się wyłącznie ciągi wersji — jej dokumenty nie mają nowych sformułowań, tabel macierzowych
ani słów OCR z pozycjami.

## 1. Leksykon 1.1 (MP-16)

Trzy rzeczowniki wysokości budynku, każdy tylko z „budynku” (zakazy z leksykonu 1.0 — mała architektura, sam okap, gzyms — bez zmian):
„wysokość elewacji lub attyki budynku” (także „okapu / elewacji lub attyki”), „wysokość kalenicy budynku” i wtrącenie o sposobie pomiaru przy wysokości
zabudowy („…, liczona do wysokości kalenicy lub najwyższego punktu obiektu budowlanego – 9,00 m”), które wcześniej neutralizowało liczbę. Minimum
(„minimalna wysokość elewacji…”) jest rozpoznane, ale nie zwracane — katalog nie zna minimalnej wysokości.

Wynik: `mpzp_live` (41 stref) recall oczekiwanych parametrów `v3` 0,936 → 0,973, `legacy` 0,782 → 0,809 (Legnica 1MW/1MN/1E, Czarny Bór 1MN);
korpus BK-603 (21 próbek) bez zmiany wartości w obu trybach. To dostrajanie do znanych dokumentów — kryterium MP-16 (brak regresji na zbiorze ślepym)
zostaje do sprawdzenia testem sparowanym. Testy: `test_quantity_engine.py::test_facade_parapet_and_ridge_heights_of_a_building`.

## 2. Tabele macierzowe (MP-12, decyzja pkt 29)

`planning/domain/parameter_tables.py` + `services/mpzp_parser_tables.py`, tylko tryb blokowy i tylko PDF z warstwą tekstu:

* układy `zone_rows` (wiersz = strefa, kolumna = parametr) i `zone_columns` (kolumna = strefa); nagłówek jest parametrem, gdy leksykon znajduje w nim
  rzeczownik rodziny parametru; kolumna/wiersz symboli — ≥ 60 % komórek to symbole; tabele „parametr | wartość” zostają przy ścieżce tekstowej;
* komórki scalone (`None` z `pdfplumber`) — symbol z góry, nagłówek z lewej; tabela łamana — tabela z początku strony `p+1` o tej samej liczbie kolumn (≥ 3)
  dokleja się do ostatniej tabeli strony `p`, powtórzony nagłówek jest pomijany; jednostka z nagłówka (`[m]`, `(%)`, „w metrach”) trafia do komórki;
* **spłaszczony tekst tabeli macierzowej nie jest prozą**: wartości toru tekstowego, których zakres znaków leży w wierszu takiej tabeli, są usuwane we
  wszystkich strefach (kod `MPZP_TABLE_TEXT_VALUES_REPLACED`) — przed zmianą liczba z kolumny „wysokość” była czytana jako intensywność, a wiersz strefy 1U
  trafiał do 1MN; potem tabela uzupełnia parametry, których tekst nie dał;
* wartość z komórki: `extraction_strategy = table_matrix`, flaga `table_cell`, `block_id = table:<nr>:r<w>:c<k>`, dowód „nagłówek | strefa | komórka”,
  **zawsze `manual_review_required`** do pomiaru na tabelach zbioru ślepego (kryterium: dokładność ≥ 0,95, 0 pomyłek stref).

Testy na dwóch syntetycznych PDF-ach z prawdziwą siatką (`tests/fixtures/mpzp_tables/`, generator `make_fixtures.py` — `reportlab` tylko na hoście):
`test_mpzp_parameter_tables.py`. Prawdziwe tabele w repozytorium (Legnica, Kraków Morelowa) to tabele dwukolumnowe — nie są macierzami i nie zmieniają wyniku.

## 3. Skany: jakość strony i obszar dowodu (MP-08 po decyzji pkt 28)

Bez drugiego odczytu OCR. `documents/domain/scan_evidence.py` + `services/mpzp_parser_scan.py` (oba tryby, tylko `extraction_method = ocr`):

* jakość strony = średnia pewność słów × (1 − udział tokenów nieczytelnych); `good` ≥ 0,70 > `weak` ≥ 0,45 > `unreadable` (także < 20 tokenów);
  **progi wstępne**, do ustalenia na skanach zbioru ślepego; ślad strony (`document_audit.pages[]`) dostaje `quality_label` i `quality_metrics`, wartości
  ze strony słabej/nieczytelnej — flagę `ocr_page_weak` / `ocr_page_unreadable`, wynik — ostrzeżenie `OCR_PAGE_WEAK`;
* `evidence_region` (strona, prostokąt w punktach PDF, metoda `char_span` albo `token_match`) — tekst strony OCR to słowa Tesseracta złączone spacją, więc
  zakres znaków wartości wskazuje dokładnie słowa; bez zakresu — jednoznaczne dopasowanie tokenów, inaczej brak obszaru (nigdy zgadywanie);
* wycinek dla recenzenta: `GET /api/v1/operations/mpzp-review/values/{id}/evidence.png` (klucz operatora) — dokument pobierany ponownie, SHA-256 musi się
  zgadzać ze skrótem wersji (inaczej 409), rasteryzacja pasa strony w osobnym procesie z limitami (jak OCR), obraz nie jest zapisywany;
* każda wartość ze skanu nadal `needs_review` (decyzja pkt 1).

Pole `evidence_region` jest pomijane w JSON, gdy puste — wyniki PDF/HTML są bajtowo takie jak przed zmianą. Testy: `test_mpzp_scan_evidence.py`,
`test_mpzp_scan_crop.py`, `test_mpzp_review_api.py::test_evidence_image_…`.

## 4. Teksty uchwał zmieniających w indeksie (MP-18, decyzja pkt 32)

`planning/domain/amendment_scope.py` + `services/mpzp_index_amendments.py`, wywoływane przez `index_act`, gdy akt ma zmiany. `AmendingDocument` dostaje
`document_url` (z `ActAmendment.document_url`; nie wchodzi do odcisku zbioru zmian).

* instrukcja = „w § N [ust./pkt/lit.] … otrzymuje brzmienie | uchyla się | skreśla się | dodaje się | w brzmieniu”; strefy instrukcji = symbole w jej treści
  + strefy wymienione w § N planu bazowego; § N bez symbolu = przepis ogólny → wszystkie strefy; § N spoza planu bazowego = zakres nierozstrzygnięty;
  uchwała bez instrukcji, ale z symbolami (zmiana „w granicach” części obszaru) → wymienione strefy;
* strefa zmieniona: wartości `needs_review` z flagą `amended_zone`; nowe brzmienie przepisu strefy daje wartości `from_amendment`
  (`amendment_new_wording`) i usuwa wartości tekstu bazowego tego samego parametru w tej strefie;
* zakres nierozstrzygnięty albo tekst zmiany niedostępny (brak adresu, błąd pobrania, skan) → **wszystkie** wartości aktu `needs_review`
  (`amendment_scope_unresolved` / `amendment_text_unavailable`) i ostrzeżenie `MPZP_AMENDMENT_SCOPE_UNRESOLVED` / `MPZP_AMENDMENT_TEXT_UNAVAILABLE`;
* strefa poza zmianami — wartości tekstu bazowego bez flag; `zone_payload.amendment` = `{amended, documents: [{identifier, document_url, document_sha256,
  effective_from, changes: [{address, kind, quote}]}]}`;
* wszystkie zmiany przeczytane i przypisane → ostrzeżenie wersji `MPZP_AMENDMENTS_READ`; odczyt z indeksu dodaje `MPZP_INDEX_AMENDMENTS_APPLIED`, a analiza
  zdejmuje wtedy ostrzeżenie `MPZP_ACT_TEXT_MAY_BE_AMENDED` (kod zostaje w `mpzp_status.document_selection` — to opis łańcucha aktów, nie wartości).

Ograniczenia: rozpoznawanie instrukcji to wzorce językowe (bez modelu); zmiana rysunku planu (np. nowe granice stref) nie jest czytana — symbol z mapy
zmienionego obszaru wymaga przeglądu; skan uchwały zmieniającej nie jest OCR-owany (status `no_text` → przegląd całego aktu). Testy: `test_mpzp_amendments.py`
(domena, usługa, integracja z bazą na `czarny_bor_lxxxi_420_2024`).

## 5. Wykaz gmin zasilających RU (pkt 3.6 rejestru, ADR-036 pkt 3)

Publiczny wykaz RU (`POST /api/public/published/query`, ten sam co dla POG) przyjmuje `planType = LOCAL_SPATIAL_DEVELOPMENT_PLAN`. Zweryfikowane
2026-12-06: **18 526 bieżących wersji aktów MPZP w 1 042 gminach** (z 2 479 gmin PRG), 186 stron po 100, bez HTTP 429 przy odstępie 1,2 s. Miasta z dzielnicami
publikują pod kodem miasta (Warszawa `146501`, Kraków `126101`, Łódź `106101`, Poznań `306401`, Wrocław `026401`).

* `scripts/build_ru_mpzp_coverage.py` → `backend/app/data/ru_mpzp_coverage.json` (`ru-mpzp-coverage/1`: per TERC6 liczba aktów, wiążących, data ostatniej
  publikacji); niepełny wykaz nie nadpisuje pliku (kod 3);
* `planning/domain/ru_mpzp_coverage.py`: `publishes` (gmina w wykazie, także przez kod miasta dla dzielnicy/delegatury), `not_publishing` — **tylko** z wykazu
  kompletnego i nie starszego niż 45 dni, inaczej `unknown`;
* kanał RU przy `no_match` bez aktów w obwiedni: `MPZP_RU_FEED_PRESENT` (gmina w wykazie), nowy `MPZP_RU_FEED_ABSENT` (gminy brak — pusta odpowiedź RU nic nie
  mówi o planie) albo jak dotąd `MPZP_RU_FEED_UNCONFIRMED`. Kod jest informacyjny; stan MPZP (`no_match` wymaga odpowiedzi wszystkich kanałów) bez zmian.

Testy: `test_ru_mpzp_coverage.py`. Odświeżanie: cron tygodniowy (`deploy/cron/dzialki-mpzp.cron`), plik jest zmianą do przejrzenia w repozytorium.

## Konsekwencje

* Cache: zapisy 3.4 nie są trafieniem; indeks: wszystkie wersje mają starszą wersję odczytu i zostaną przeczytane ponownie przy `recheck` (powód `parser_changed`).
* Nowe kody ostrzeżeń: `MPZP_TABLE_TEXT_VALUES_REPLACED`, `OCR_PAGE_WEAK`, `MPZP_AMENDMENTS_READ`, `MPZP_AMENDMENT_TEXT_UNAVAILABLE`,
  `MPZP_AMENDMENT_SCOPE_UNRESOLVED`, `MPZP_INDEX_AMENDMENTS_APPLIED`, `MPZP_RU_FEED_ABSENT`; nowe flagi wartości (UI pokazuje je jako krótkie oznaczenie
  źródła: `frontend/lib/mpzpValueSource.ts`).
* Niczego nie wdrożono na zbiorze ślepym; zdjęcie flagi przeglądu z wartości tabelarycznych i ustalenie progów jakości skanu wymaga wyniku MP-01.
