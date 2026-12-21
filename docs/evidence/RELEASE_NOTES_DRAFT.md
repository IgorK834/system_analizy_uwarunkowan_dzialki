# <wersja> (release candidate) — szkic notatki wydania

> Szkic. Uzupełnij pola w nawiasach ostrych, sprawdź każde zdanie z faktami i usuń ten akapit przed publikacją.

* **Commit:** `<pełny SHA z release-evidence.md>`
* **Wynik CI na tym commicie:** `<adres przebiegu i status zadań backend / backend-reproducible / frontend>`
* **Pakiet dowodowy:** `docs/evidence/INDEX.md`, `docs/evidence/MANIFEST.sha256` (SHA-256 manifestu: `<z release-evidence.md>`), załączniki `release-evidence.json` i `release-evidence.md`.

## Co zawiera

System analizy uwarunkowań przestrzennych działki: wyszukiwanie działki (identyfikator, adres, gmina–obręb–numer, mapa), analiza ULDK, KIMPZP, POG (stan krajowy),
MPZP, OUZ, ryzyka (ISOK, GDOŚ), droga i zabudowa sąsiednia (BDOT10k), raport PDF i pakiet audytowy. Szczegóły i stan faktyczny: `docs/current_state.md`.

## Jak to uruchomić

`cp .env.example .env && docker compose up --build`, następnie opcjonalnie `scripts/demo_seed.sh` (zob. README i `docs/operations/demo.md`). Obrazy bazowe i zależności są
przypięte skrótami (lockfile'e `backend/requirements.lock`, `frontend/package-lock.json`).

## Jak sprawdzić wyniki pracy

```bash
python3 backend/scripts/evidence_pack.py verify --strict
```

Odtworzenie kluczowych tabel: `docs/evidence/RELEASE_PROCEDURE.md`, sekcja 3.

## Znane ograniczenia

* Wyniki `live` (live smoke, badanie wydajności, import POG) są zapisem stanu usług zewnętrznych z konkretnego dnia i nie powtarzają się na żądanie.
* Tabela parsera MPZP z BK-603 jest wynikiem kodu z chwili zamrożenia; obecny silnik `legacy` daje inny skrót istoty wyniku (`docs/evidence/INDEX.md`).
* Anotacje korpusu MPZP sporządził asystent AI; przegląd człowieka oczekuje (`docs/evaluation/bk-601-603-verification.md`).
* `<uzupełnij pozostałe znane ograniczenia z docs/current_state.md>`

## Decyzje właściciela przy wydaniu

* `<numer wersji i nazwa tagu>`, `<termin>`, `<miejsce kopii zapasowej poza dyskiem lokalnym>`.
