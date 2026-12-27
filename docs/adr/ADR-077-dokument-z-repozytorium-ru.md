# ADR-077 — Tekst uchwały z `lacze` Rejestru Urbanistycznego: wybór pliku i pobranie z repozytorium RU

Status: przyjęta technicznie 2026-12-27; pobieranie z nieudokumentowanego API repozytorium jest **domyślnie wyłączone**
(`RU_REPOSITORY_DOWNLOAD_ENABLED=false`) do czasu akceptacji właściciela. Powiązane:
[ADR-026](ADR-026-krajowy-stan-pog-rejestr-wersji-aktow.md) (publiczne API RU), [ADR-036](ADR-036-ru-kanal-adresu-aktu-lancuch-aktow-i-provenance-dokumentu.md),
[ADR-070](ADR-070-szukanie-uchwaly-po-numerze-w-ru-i-dzienniku-urzedowym.md), [ru_contracts.md](../data_sources/ru_contracts.md) (pomiar).

## Problem

Tor WFS brał pierwszy `lacze` z `https`, a w Legnicy to strona `/repository/<uuid>`. Pobranie zwracało powłokę HTML aplikacji, którą parser czytał jak
tekst, więc parametry planu obejmującego 98,26% działki `026201_1.0010.410/1` nie powstawały, mimo że ten sam dokument formalny podawał plik PDF gminy.

## Decyzje

1. **Kolejność adresów jednego dokumentu** (`pick_text_link`): plik PDF/ZIP, potem repozytorium RU, inna strona, format bez czytnika (DOC/RTF/ODT),
   na końcu pozostałe strony aplikacji RU. Przy równej klasie `https` i kolejność publikacji. Ta sama reguła w torze WFS i w szukaniu po numerze.
2. **`/repository/<uuid>`** pobiera `mpzp_fetch`: opis dokumentu, potem jedyny publiczny załącznik PDF/ZIP (nazwy załączników graficznych i innych są
   pomijane; dwa pasujące pliki = brak wyboru). Te same bramki co zwykły dokument: SSRF, przypięty adres, typ, rozmiar, czas; odstęp między dwoma
   żądaniami `RU_PUBLISHED_MIN_INTERVAL_SECONDS`.
3. **Zgodność z aktem.** Gdy analiza zna numer uchwały aktu, `identificationNumber` dokumentu musi być tym samym numerem (`number_key`); inny albo
   brak numeru = dokument nie jest pobierany. Plik wybrany z `lacze` należy do tego samego `DokumentFormalny`, z którego pochodzi numer aktu.
4. **Strona aplikacji RU nigdy nie jest tekstem.** Także po przekierowaniu z innej witryny.
5. **Błąd** zostawia wynik jak przy każdym niepobranym dokumencie (`MPZP_DOCUMENT_UNAVAILABLE`), z powodem i adresem strony do ręcznego otwarcia.

6. **Wyłącznik (`RU_REPOSITORY_DOWNLOAD_ENABLED`, domyślnie `false`).** Gdy wyłączone: żadne żądanie nie trafia do `/api/public/repo/…`,
   adres `/repository/<uuid>` nie jest adresem tekstu aktu (kandydat `no_document`, szukanie po numerze `MPZP_LOOKUP_LINK_NOT_A_DOCUMENT`),
   a komunikat podaje adres strony do otwarcia ręcznie. Plik gminy nadal ma pierwszeństwo. Decyzje 2 i 3 działają po włączeniu.

## Konsekwencje i ograniczenia

* Bez migracji i bez zmiany pól `AnalyzeResponse`; `document_url` aktu wskazuje teraz plik gminy, gdy RU go podaje.
* Gdy plik gminy jest niedostępny, nie ma przejścia na repozytorium (jeden wybrany adres).
* API repozytorium jest nieudokumentowane; regulaminu pobierania automatycznego nie znaleziono.
