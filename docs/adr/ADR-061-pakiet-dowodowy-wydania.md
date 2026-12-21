# ADR-061 — Pakiet dowodowy wydania: manifest zamrożonych wyników w gicie, skróty zmienne z commitem w raporcie generowanym poza gitem

Status: **Zaakceptowany** 2026-12-20 (Task 27.6, issue #357, BK-705/BK-706). Nie zmienia kontraktu API ani schematów.
Powiązane: [ADR-018](ADR-018-dependency-lockfiles-multistage-images-and-ci-gates.md) (lockfile'e, obrazy, bramki CI), [ADR-051](ADR-051-wydania-danych-i-provenance.md) (wydania danych i provenance), [ADR-054](ADR-054-odtwarzalny-raport-pdf.md).

## Kontekst

Wyniki pracy (`docs/evaluation/results/`, ponad 600 plików, ok. 42 MB) są w gicie, ale nic nie wiązało ich z poleceniem, które je wytworzyło, ani nie wykrywało cichej zmiany pliku.
Jednocześnie skróty lockfile'i, Dockerfile'i, Compose i identyfikatory zbudowanych obrazów zmieniają się z niemal każdym commitem; wpisane ręcznie do dokumentu byłyby nieaktualne od następnego commita
i test, który je sprawdza, psułby się przy każdej zmianie niezwiązanej z wydaniem.

## Decyzje

1. **W gicie:** `docs/evidence/INDEX.md` (ręczny wykaz grup wyników: co dowodzą, jakie polecenie, tryb `offline`/`live`/`test`/`ręczny`) i `docs/evidence/MANIFEST.sha256`
   (generowany, format `sha256sum`, tylko pliki z `docs/evaluation/results/`). Zmienia się wyłącznie wtedy, gdy zmieniają się wyniki.
2. **Poza gitem, generowane przy wydaniu:** raport wydania (`evidence_pack.py bundle`, `scripts/release_candidate.sh`) z commitem, skrótami lockfile'i, Dockerfile'i, Compose, workflow i migracji,
   przypiętymi obrazami, ID zbudowanych obrazów i skrótami dołączonych logów CI. Dołącza się go do wydania jako załącznik.
3. **Test (`backend/tests/test_evidence_index.py`) sprawdza strukturę i weryfikowalne skróty**, nie wartości zależne od commita: pokrycie każdego pliku wyników wierszem indeksu, istnienie ścieżek i skryptów,
   zgodność skrótów wpisów manifestu z plikami, przypięcie `@sha256:` obrazów zewnętrznych. Brak wpisu manifestu dla nowego pliku w istniejącej grupie wykrywa `verify --strict` (procedura wydania), nie test w CI —
   dzięki temu równoległa praca nad wynikami nie psuje CI, a wydanie i tak blokuje się na pełnej kontroli.
4. **Odtworzenie** (`evidence_pack.py reproduce`) uruchamia polecenia offline do katalogu tymczasowego i porównuje istotę wyniku z zamrożoną; różnicę raportuje, nie ukrywa.
5. **Tag i wydanie na GitHubie tworzy właściciel**; narzędzia drukują polecenia, nie wykonują ich.

## Alternatywy

* **Skróty wszystkiego w jednym pliku w gicie.** Odrzucone: nieaktualny po każdym commicie, test stale czerwony albo wyłączony.
* **Tylko CI generuje pakiet.** Odrzucone jako jedyne rozwiązanie: wymaga sieci i GitHub Actions do obrony pracy; lokalna weryfikacja musi działać z samego klonu.
* **Git LFS / zewnętrzny magazyn dla wyników.** Odrzucone: 42 MB mieści się w repozytorium, a zależność od zewnętrznego magazynu osłabia odtwarzalność.

## Konsekwencje i ograniczenia

* Wyniki `live` i zrzuty ręczne mają skrót, ale nie polecenie, które daje ten sam plik; indeks mówi to wprost kolumną „Tryb”.
* Nowa grupa wyników wymaga wiersza w indeksie (test w CI zawiedzie bez niego) i `evidence_pack.py generate`.
* Tabela parsera MPZP z BK-603 nie odtwarza się na bieżącym `HEAD` (zmiana silnika `legacy` po zamrożeniu); pakiet to raportuje, nie naprawia.
