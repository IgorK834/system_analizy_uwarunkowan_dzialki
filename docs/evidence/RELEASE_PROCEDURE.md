# Procedura release candidate (BK-705/BK-706, #357)

Procedura przygotowuje wydanie i pakiet dowodowy. **Nie tworzy tagu ani wydania na GitHubie** — te kroki wykonuje właściciel (ostatnia sekcja).
Numer wersji i termin są jego decyzją; w zgłoszeniu padła nazwa `v1.0-rc`, ale żaden tag w repozytorium jeszcze nie istnieje.

## 1. Warunki wstępne

* Zatwierdzony i wypchnięty commit kandydujący; czyste drzewo robocze (`git status` pusty).
* Zielone CI na tym commicie (`.github/workflows/ci.yml`: backend z progiem pokrycia 80%, powtarzalność buildu, frontend, audyty `pip-audit` i `npm audit`,
  skan sekretów). Wynik CI to jedyne źródło prawdy dla bramek; ta procedura nie powtarza ich na maszynie lokalnej.
* E2E offline (`scripts/e2e.sh`, [opis](../operations/e2e.md)) uruchamiane osobno — nie jest zadaniem workflow CI.

## 2. Dowody w repozytorium

```bash
python3 backend/scripts/evidence_pack.py verify --strict
```

Sprawdza: skróty SHA-256 wszystkich plików z `docs/evaluation/results/` względem [`MANIFEST.sha256`](MANIFEST.sha256), pokrycie każdego pliku wierszem
[indeksu](INDEX.md), istnienie skryptów z indeksu oraz przypięcie obrazów zewnętrznych (`@sha256:`). Po świadomej zmianie wyników: `evidence_pack.py generate`,
przegląd różnicy manifestu i commit.

## 3. Odtworzenie kluczowych tabel (offline)

W obrazie testowym backendu (potrzebne `shapely` i kod aplikacji; sieć niepotrzebna):

```bash
docker compose --profile test run --rm -v "$PWD:/repo:ro" -e REPO_ROOT=/repo -e PYTHONPATH=/repo/backend \
  --entrypoint python backend-test /repo/backend/scripts/evidence_pack.py reproduce
```

Polecenie uruchamia metryki korpusu referencyjnego, porównanie centroid/przecięcie i ewaluację parsera MPZP do katalogu tymczasowego, po czym porównuje istotę
wyniku (bez commita, znaczników czasu, czasów i pamięci podręcznej) z zamrożoną. Kod wyjścia 1 oznacza różnicę; `--allow-drift` zostawia różnicę w raporcie,
ale nie zmienia kodu wyjścia. Znane odstępstwo (parser legacy po BK-603) opisuje sekcja „Wersje danych i ograniczenia odtwarzania” w [indeksie](INDEX.md).

## 4. Raport wydania

```bash
scripts/release_candidate.sh --out ./release-evidence --log <log-testow-ci.txt> --images
```

Skrypt sprawdza czystość drzewa, wykonuje `verify --strict` i zapisuje poza gitem `release-evidence.json` oraz `release-evidence.md`: commit i gałąź, skrót
manifestu wyników, skróty lockfile'i, Dockerfile'i, plików Compose, workflow i migracji, przypięte obrazy bazowe, identyfikatory lokalnie zbudowanych obrazów
(`--images`, wymaga Dockera i wcześniejszego `docker compose build`) oraz skróty dołączonych logów (`--log`, wielokrotnie). Logi z CI pobiera się z przebiegu
(`gh run view <id> --log` albo artefakt `reproducibility-ci`).

## 5. Czysty start (`docker compose up`)

Wymóg „od zera do działającej demonstracji” opisują [README](../../README.md) (pierwsze uruchomienie) i [zasilenie danymi demonstracyjnymi](../operations/demo.md)
(`scripts/demo_seed.sh`). Ten krok wymaga sieci (import POG i adresów z publicznych usług) i nie jest częścią automatycznej weryfikacji; wynik odnotowuje się w notatce wydania.

## 6. Kroki właściciela (nie wykonuje ich żaden skrypt)

```bash
git tag -a <wersja> -m "Release candidate" <commit z raportu>
git push origin <wersja>
gh release create <wersja> --prerelease --notes-file docs/evidence/RELEASE_NOTES_DRAFT.md release-evidence/release-evidence.json release-evidence/release-evidence.md
```

Przed tagiem uzupełnij [szkic notatki wydania](RELEASE_NOTES_DRAFT.md) (wersja, commit, wynik CI, ograniczenia) i usuń znaczniki `<…>`. Tag ma wskazywać
commit z raportu wydania; to jedyne miejsce, które łączy tag z manifestem i pakietem dowodowym.

## 7. Kopia zapasowa

Wymóg kopii repozytorium i wyników poza dyskiem lokalnym (wskazówka implementacyjna zgłoszenia) pozostaje decyzją właściciela: zdalne repozytorium GitHub jest jedną
kopią, a plik `release-evidence.json` i logi CI poza gitem wymagają osobnego miejsca (np. załączniki wydania albo zewnętrzny magazyn).
