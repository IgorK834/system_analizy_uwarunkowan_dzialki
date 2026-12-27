# ADR-070 — Szukanie uchwały po numerze w RU i dzienniku urzędowym, gdy KIMPZP nie podaje linku (Task 28.10, L2 pkt 2)

Status: przyjęta technicznie 2026-12-22. Powiązane: [ADR-036](ADR-036-ru-kanal-adresu-aktu-lancuch-aktow-i-provenance-dokumentu.md) (kanał RU, łańcuch aktów,
provenance dokumentu), [ADR-038](ADR-038-tabele-skany-zmiany-planu-i-wykaz-gmin-ru.md) pkt 5 (wykaz gmin RU),
[ru_contracts.md](../data_sources/ru_contracts.md) (kontrakt strony aktu), [dzienniki_urzedowe_xml.md](../data_sources/dzienniki_urzedowe_xml.md).

## Problem

KIMPZP często podaje numer uchwały i datę, ale nie link do tekstu (korpus: Legnica, Pisz, Czarny Bór). Bez linku tor MPZP kończył się `no_document`
(„brak dokumentu”), mimo że uchwała bywa w Rejestrze Urbanistycznym.

## Decyzje

1. **Moduł `planning`:** czysta domena `domain/resolution_lookup.py` (normalizacja numeru, role dokumentów, ranking, ocena dopasowania, statusy), przypadek użycia
   `application/resolution_lookup.py` (budżet pobrań i czasu, kolejność, status) oraz adapter `infrastructure/ru_act_catalog.py` (wykaz + pobranie GML
   przez klienta `RuPublishedClient`, pamięć podręczna z TTL, bezpieczny parser XML). Kompozycja: `planning.composition.ru_resolution_lookup_service()`;
   cienka warstwa `services/mpzp_resolution_lookup.py` wzbogaca akty bez adresu tekstu i zapisuje dowód w rekordzie aktu.
2. **Kanały i statusy.** `ru_by_number` (wykonywany) i `gazette_by_number` (zarejestrowany, niewykonywany). Statusy rozłączne: `found`, `ambiguous`, `no_match`,
   `no_coverage`, `unavailable`, `unknown`, `not_applicable`, każdy z kodem powodu (`MPZP_LOOKUP_*`). **`no_match` wyłącznie po pełnym, bezbłędnym przeglądzie
   kompletnego wykazu gminy**; wykaz niekompletny, przegląd urwany budżetem, błąd pobrania aktu → `unknown`/`unavailable`. Żaden status nie mówi „brak planu”.
3. **Wybór: bez cichej decyzji (AU-101).** Dwa różne akty RU z dokumentem uchwalającym o tym numerze → `ambiguous`, brak adresu i brak wybranego dokumentu
   (test). Dopasowanie liczą tylko dokumenty o roli `uchwala` (uchwalający) i `zmienia` (zmieniający); `przystapienie`, `uchyla`, `uniewaznia` — nigdy.
4. **Dowód.** Wynik niesie kanał, numer pozycji wykazu RU (`publishedActId`), identyfikator dokumentu formalnego, rolę, adres wykazu i pobrania GML, sumę SHA-256
   GML, liczniki (wykaz/przejrzane/pobrane), kody i pewność (0,7 bazowo, ±data, +tytuł, −brak linku, −przegląd częściowy; etykiety high ≥ 0,85, medium ≥ 0,6).
   Trafia do `MpzpDocumentSelection.document_lookup`, ostrzeżeń, `sources[]` (`mpzp_ru`, `manual_review_required`, o ile nie high z adresem) i pakietu audytowego.
5. **Bramki pobrania bez zmian.** Znaleziony adres wchodzi do rekordu aktu jako adres kanału `mpzp_ru` i przechodzi te same bramki co adres z KIMPZP (host,
   SSRF, limity rozmiaru). Adres strony repozytorium RU (powłoka aplikacji, nie plik) nie jest adresem dokumentu (`MPZP_LOOKUP_LINK_NOT_A_DOCUMENT`).
   Zmiana 2026-12-27 ([ADR-077](ADR-077-dokument-z-repozytorium-ru.md)): po włączeniu `RU_REPOSITORY_DOWNLOAD_ENABLED` (domyślnie `false`) `/repository/<uuid>` jest pobieralny i kod dotyczy tylko innych stron aplikacji RU.
6. **Koszt.** RU nie ma wyszukiwania po numerze (zmierzone), więc szukanie to skan dokumentów gminy: limit pobrań (12) i czasu (45 s) na analizę, kolejność
   według podpowiedzi RU dla działki (`parcelIdentifier`, tylko ranking), podobieństwa tytułu i okna dat, pamięć podręczna wykazu i dokumentów, więc kolejne analizy
   zbliżają się do pełnego przeglądu. Maksymalnie dwa szukania na analizę. Wyłączenie: `RU_RESOLUTION_LOOKUP_ENABLED=false`.
7. **Dziennik urzędowy: bez wykonywania.** Dostęp do list dzienników wymaga zgody wydawców (Task 28.6); do tego czasu kanał zwraca `unavailable`
   z `MPZP_GAZETTE_LOOKUP_NOT_PERMITTED`, a pobieranie ograniczone jest do adresów podlinkowanych publicznie (np. `lacze` w RU).
8. **Wersje.** `MPZP_RESULT_SCHEMA_VERSION` 3.5 → 3.6 (nowe pole `document_selection.document_lookup`; zapis 3.5 nie jest trafieniem cache), `RESULT_CONTRACT_VERSION`
   wynika z niej. Reguła `mpzp-resolution-lookup/1.0`. Bez migracji bazy.

## Wynik na korpusie (zamrożone odpowiedzi 2026-12-22)

14 działek z numerem uchwały i bez linku w KIMPZP (Legnica 5, Pisz 5, Czarny Bór 4) — [wyniki](../evaluation/results/ru-resolution-lookup/). Przy limicie 12 pobrań na
pierwsze wywołanie: found 7, no_match 5, unknown 2 (Legnica: 168 aktów, przejrzane 12 i 34); po zbieżności pamięci podręcznej (limit 500): found 9, no_match 5, unknown 0.
Czarny Bór: znaleziona uchwała XXVIII/139/2026 (akt 22255, pewność high, 9/9 aktów), Pisz: XXI/232/20 i pozostałe nieobecne w RU (`no_match`, nie „brak planu”).
Legnica: 5/5 znalezionych dopiero po ≥ 22 pobraniach, więc przy limicie 12 szukanie bywa `unknown` — to wada kosztowa, nie błąd (zob. decyzje właściciela).
To nie jest ocena na zbiorze ślepym (adnotacje korpusu bez niezależnej recenzji).

## Nie zweryfikowano

Żywego przebiegu (`--live`) po wdrożeniu; zgodności z żywym GML w starszej przestrzeni APP 2.0 (parser testowany na modyfikacji aktu 3.0); pobrania dokumentu
z adresu `rejestr-urbanistyczny.gov.pl/repository/…` (brak udokumentowanego publicznego API plików); dziennika urzędowego (kanał niewykonywany); zachowania pod
wieloma procesami (pamięć podręczna jest w procesie).

## Decyzje właściciela (otwarte)

* Zgoda wydawców dzienników (Task 28.6), od której zależy `gazette_by_number`.
* Limit pobrań i czas (12 / 45 s) vs koszt dla RU (limit 429) — podniesienie skraca drogę do pełnego przeglądu dużych gmin (Legnica 168 aktów).
* Trwały indeks dokumentów aktów w bazie (zamiast pamięci procesu) — zniósłby koszt powtarzanych skanów; wymagałby migracji 061.
* Czy dwa akty z tym samym numerem uchwalającym (np. uchwała ujęta w kilku aktach RU) mają być zawsze `ambiguous` (obecnie tak).
* Koordynacja podniesienia wersji kontraktu z równoległym zadaniem #322.
