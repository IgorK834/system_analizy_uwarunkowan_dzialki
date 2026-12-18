# ADR-042: Retencja danych i czyszczenie

- Status: **Zaakceptowany technicznie (2026-12-18)**; progi i okres 12 miesięcy do potwierdzenia przez właściciela (zob. „Decyzje do właściciela”).
- Zakres: #342 (Task 25.5, AU-405, audyt R6/R7). Numer ADR-018 z opisu zadania jest zajęty; ten dokument go zastępuje.
- Powiązane: ADR-001 (granice modułów), ADR-015 (kontrakt błędów), ADR-041 (blokady doradcze, migracje), ADR-012 (cache modelu, retencja 180 dni).
- Instrukcja operacyjna: `docs/operations/retention.md`.

## Kontekst

Analizy z migawkami (~26 kB), cache kafli, oryginały importu i tabele pomocnicze rosły bez retencji. Brakowało oceny danych osobowych w danych zapisywanych z formularza adresu.

## Decyzje

1. **Jedno polecenie, `python -m app.maintenance purge [--dry-run]`.** Moduł `app/maintenance` (poza `app/modules`: to narzędzie operacyjne obejmujące wiele modułów, bez własnej domeny). `--dry-run` liczy to, co zostałoby usunięte, i niczego nie zmienia ani nie blokuje; wynik to jedna linia JSON per kategoria (`found`, `deleted`, bajty dla plików). Wzorzec CLI jak `app.modules.imports` (JSON na stdout, kody wyjścia 0/1/2/3).
2. **Analizy: 12 miesięcy bez odczytu.** Dotąd nie było znacznika odczytu, więc migracja 051 dodaje `analyses.last_accessed_at` (NULL = brak odczytu po zapisie; liczy się `analyzed_at`). Znacznik ustawia odczyt wyniku (raport, załącznik, pakiet audytowy, eksport, wydanie linków, trafienie w cache analizy) jednym `UPDATE` co najwyżej raz na dobę na analizę, na osobnym połączeniu i bez wpływu na odpowiedź przy błędzie. Usunięcie obejmuje wiersze potomne (`mpzp_parameters`, `mpzp_zones`, `pog_data`, `infrastructure_records`, `risk_records`, `source_records`, `analysis_pending_documents`); `parcels` zostają (dane publiczne ewidencji, bez związku z użytkownikiem).
3. **404 „wygasła”.** Usunięta analiza zostawia w `analysis_tombstones` wyłącznie `analysis_id`, czas i powód. Endpointy raportu, załącznika, pakietu audytowego, eksportu, linków, dokumentu przypiętego i wznowienia zwracają wtedy `404` z `ErrorResponse` (`error=ANALYSIS_EXPIRED`, `request_id`); brak znacznika to zwykłe `404 NOT_FOUND`. Błąd odczytu znacznika degraduje do zwykłego 404, nigdy do 500. Znaczniki są małe (~40 B) i zostają bez terminu.
4. **Pozostałe kategorie.** Liczniki limitera (#339) starsze niż 24 h; cache modelu (`mpzp_llm_extractions`) wg istniejącego `MPZP_LLM_CACHE_RETENTION_DAYS` (to samo co `purge-llm-cache`); kafle w `MAP_TILE_CACHE_DIR` po 45 dniach (powyżej najdłuższego `STALE_TTL` 30 dni; aplikacja nadal sama przycina serwowane kafle, ta kategoria usuwa pozostałości po wyłączonych źródłach i zmienionych stylach; katalog kafli NMT jest przypięty do wydania i pominięty); **pliki** oryginałów importu dla wydań spoza „aktywne + N poprzednich” (domyślnie N = 2, osobno dla źródła i zakresu), starsze niż 30 dni, niewskazywane przez rastry, dokumenty ani słownik adresów. Wiersze `source_artifacts` zostają jako dowód pochodzenia (SHA-256, adres, rozmiar) — pliku oryginału po retencji nie da się już odtworzyć z magazynu, tylko pobrać ponownie ze źródła. Brak odrębnych „negatywnych” cache w bazie ani na dysku poza wymienionymi (cache KIMPZP/ULDK jest w pamięci procesu).
5. **Bezpieczeństwo współbieżne.** Sesyjna blokada doradcza (`pg_try_advisory_lock`, jak migracje i sloty OCR) wyklucza dwa czyszczenia naraz (kod 3). Analizy są usuwane partiami (`FOR UPDATE SKIP LOCKED`, ponowne sprawdzenie progu w transakcji, domyślnie 200 wierszy), więc aplikacja nie czeka na całość, a świeżo odczytana analiza zostaje. Awaria jednej kategorii nie zatrzymuje pozostałych (kod 1).
6. **Harmonogram.** Usługa Compose `retention-purge` (profil `maintenance`) i linia cron w `docs/operations/retention.md`; nie dodano do `import-scheduler`, bo ten proces jest zbudowany wokół partycji i kolejki importu.
7. **Deduplikacja analiz o tej samej sygnaturze — nie wykonujemy.** Analiza jest adresowana identyfikatorem i tokenem wydanym użytkownikowi; usunięcie „duplikatu” unieważniłoby jego linki i raporty. Duplikaty powstają tylko przy `force_refresh` i po wygaśnięciu cache, a świeże żądania już dostają istniejącą analizę (trafienie w `cache_signature`). Starsze duplikaty zniknie retencja 12 miesięcy. Dedup wymagałby tabeli aliasów (`replaced_by`) — odłożony do decyzji właściciela.

## Dane osobowe (adresy wpisywane przez użytkowników)

* Adres wpisany w formularzu jest rozwiązywany do działki (indeks adresowy z lokalnej bazy albo usługa geokodowania) i **nie jest zapisywany** w `analyses` ani w tabelach potomnych: trwała jest tylko działka (identyfikator, geometria, powierzchnia), czyli dane publiczne ewidencji, oraz wynik analizy. Aplikacja nie ma kont użytkowników ani identyfikatora osoby przy analizie; token dostępu jest bezstanowy (HMAC).
* Potencjalnie osobowe pozostają: wpisany adres w zapytaniu HTTP (logi proxy/serwera WWW poza aplikacją — retencja logów należy do wdrożenia, zalecane ≤ 30 dni) i przekazanie adresu zewnętrznej usłudze geokodowania (podstawa, retencja i klauzula informacyjna po stronie administratora wdrożenia). Kod nie loguje treści adresu w komunikatach analizy.
* Retencja 12 miesięcy bez odczytu jest uzasadniona celem (powrót do raportu), minimalizacją i ograniczeniem przechowywania (art. 5 ust. 1 lit. c, e RODO); działka powiązana z osobą (np. właściciel) nie jest tu rozpoznawana. To nie jest porada prawna ani ocena skutków (DPIA) — wymaga potwierdzenia przez administratora danych.

## Konsekwencje

* Dodana migracja 051 (kolumna i indeksy w `analyses`, tabela `analysis_tombstones`); `AnalyzeResponse` bez zmian (wersje schematu i kontraktu wyniku bez zmian).
* Odczyt wyniku kosztuje co najwyżej jedno tanie `UPDATE` na dobę na analizę.
* Pierwsze uruchomienie na istniejącej bazie może usunąć wszystkie analizy starsze niż próg: **najpierw `--dry-run`**.

## Decyzje do właściciela

* Czy 12 miesięcy bez odczytu i liczba zachowanych wydań importu (N = 2) są właściwe; czy `waiting_for_zone_symbol` ma dłuższy okres (dziś ten sam).
* Czy wprowadzić tabelę aliasów i deduplikację analiz (punkt 7).
* Czy znaczniki wygaśnięcia mają własny termin (dziś bezterminowe).
* Retencja logów dostępowych i podstawa prawna/umowa powierzenia dla usługi geokodowania (poza kodem).
