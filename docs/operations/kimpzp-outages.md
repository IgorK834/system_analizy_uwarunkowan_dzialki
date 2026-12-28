# Operacje: rejestr awarii usług KIMPZP i zgłoszenia do gmin (Task 28.9, #378)

Tygodniowy live smoke (`.github/workflows/live-smoke.yml`, poniedziałek 03:17 UTC) przepuszcza korpus 30 działek przez `POST /analyze`.
Skrypt `backend/scripts/kimpzp_outage_register.py` zamienia jego wynik w **rejestr awarii usług KIMPZP per gmina** i wskazuje gminy,
których usługa zawodzi dłużej niż 14 dni, jako kandydatów do zgłoszenia. Awaria usługi gminy nie jest „brakiem planu” (statusy rozłączne).

## Co jest awarią

Gmina (TERC = 6 cyfr TERYT + cyfra rodzaju gminy z identyfikatora działki, np. `146510_8.…` -> `1465108`) ma awarię w przebiegu, gdy
którakolwiek jej działka w korpusie ma kod kanału `kimpzp`: `KIMPZP_SERVICE_ERROR`, `KIMPZP_NO_RESULT_UNVERIFIED`,
`KIMPZP_PARTIAL_SERVICE_ERROR`, `KIMPZP_UNRECOGNIZED_RESPONSE`, `KIMPZP_EMPTY_RESPONSE`, `MPZP_DISCOVERY_UNAVAILABLE`, albo status
rozpoznania `unavailable`/`unknown` bez kodu (kody zastępcze `KIMPZP_STATUS_UNAVAILABLE`/`_UNKNOWN`).

* `KIMPZP_NO_RESULT_UNVERIFIED` (lista `KIMPZP_UNVERIFIED_NO_RESULT_SERVICES`, dziś `m. Warszawa`: usługa odpowiada „brak wyniku” dla całego
  miasta) **liczy się jako awaria**. Gdy wpis zniknie z listy (usługa znów zwraca akty), odczyt `available`/`no_match` zeruje licznik.
* **Udany odczyt** = `available`/`no_match` u wszystkich zbadanych działek gminy bez kodu awarii: zeruje licznik (`consecutive_runs=0`,
  `first_seen=null`, `last_success` = data przebiegu); nowa awaria zaczyna serię od 1.
* Awaria samej usługi krajowej (`KIMPZP_NATIONAL_SERVICE_ERROR` bez kodu wskazującego usługę gminną) **nic nie zmienia** w liczniku gminy.
* Działka bez odpowiedzi (5xx, błąd transportu, 4xx) albo `no_coverage` **nic nie zmienia** — awaria zbioru smoke to nie „brak awarii”.

## Rejestr

`docs/operations/kimpzp-outages.json` (schemat `kimpzp-outage-register` 1.0) — wyłącznie fakty nieosobowe: TERC, kod (główny + lista),
`first_seen`, `last_seen`, `consecutive_runs`, `last_success`, ostatni przebieg (`run_id`, `run_date`). Bez identyfikatorów działek i treści
odpowiedzi usług. Lista „do zgłoszenia”: seria trwa **> 14 dni** (14 dni jeszcze nie, 15 tak; liczone od `first_seen` do daty przebiegu).

### Trwałość między przebiegami (decyzja: artefakt GitHub Actions, bez sekretów i bez pushy)

Workflow ma `contents: read` i `actions: read` i niczego nie zapisuje w repozytorium. Rejestr jest artefaktem `kimpzp-outage-register`
(retencja 90 dni) każdego przebiegu. Kolejny przebieg: `gh run list` + `gh run download --name kimpzp-outage-register` domyślnym `github.token`
z ostatniego przebiegu, który artefakt zapisał (przeszukuje 12 ostatnich); gdy go nie ma (pierwszy przebieg, przerwa > 90 dni), bierze plik
początkowy z repozytorium. Skutek: przebieg, w którym rejestr się nie zaktualizował, nie psuje łańcucha (następny pobierze starszy artefakt).
Przerwa w łańcuchu > 90 dni resetuje serie do stanu pliku w repozytorium — dlatego **co kilka miesięcy właściciel zatwierdza w repozytorium
świeży `kimpzp-outages.json` z artefaktu** (zwykły commit, jak raporty smoke z `docs/evaluation/results/live-smoke/`). Idempotencja: ten sam
`run_id` nie jest zliczony dwa razy, przebieg starszy niż ostatni zastosowany jest odrzucany.

### Awaria samego rejestru

Krok „Rejestr awarii KIMPZP” jest `continue-on-error` (nie zmienia wyniku smoke). Uszkodzony plik rejestru, zmiana schematu rejestru lub raportu
smoke, pusty wynik, brak obserwacji KIMPZP albo nieoczekiwany wyjątek dają: kod wyjścia 2, adnotację `::error::`, w podsumowaniu napis
**„Rejestr awarii usług KIMPZP: NIEDOSTĘPNY … to NIE oznacza braku awarii”**, brak nowego rejestru (poprzedni nietknięty). Nigdy „0 awarii”.

## Ręczne użycie

```
python backend/scripts/kimpzp_outage_register.py --smoke-json <raport.json> --register-in docs/operations/kimpzp-outages.json \
  --register-out docs/operations/kimpzp-outages.json --summary-out /tmp/raport.md --run-id <run_id> [--init]
```

Zasilanie historyczne: raporty JSON z artefaktów `live-smoke-<data>-<run_id>` (`gh run download <run_id>`) stosuje się chronologicznie.

## Procedura zgłoszenia do gminy (wysyła właściciel)

1. **Kto:** wyłącznie właściciel projektu. Automat niczego nie wysyła ani nie zakłada zgłoszeń; rejestr i podsumowanie to materiał pomocniczy.
2. **Kiedy:** po przebiegu, w którego podsumowaniu sekcja „Kandydaci do zgłoszenia” zawiera gminę (awaria > 14 dni, czyli zwykle co najmniej 3 kolejne
   przebiegi). Przed wysyłką właściciel sprawdza ręcznie, że usługa nadal zawodzi (adres usługi: `KIMPZP_WMS_BASE_URL`, zapytanie
   `GetFeatureInfo` w punkcie działki), i czy zgłoszenie do tej gminy nie jest już otwarte.
3. **Kanał:** kanał zgłaszania awarii i korekt do gminy ustala [Task 28.5] pkt 4 (#374, otwarte; szkice pism w
   `docs/research/mpzp-letter-drafts-2026-11-25.md`). Do czasu jego zamknięcia: skrzynka/formularz urzędu gminy (BIP) lub administrator
   serwisu planów wskazany na stronie gminy. **Adresów e-mail adresatów nie zapisuje się w repozytorium.** Szablon poniżej jest tymczasowy
   do czasu wzoru z #374 — wtedy zastąpić go wzorem z #374.
4. **Po wysyłce:** właściciel dopisuje w `docs/research/mpzp-owner-decisions-2026-11-25.md` (nowy wpis z datą) TERC, datę wysłania i
   odpowiedź (brak odpowiedzi ≠ naprawa); rejestr tego nie śledzi. Naprawę potwierdza dopiero udany odczyt (licznik zerowy).

### Szablon zgłoszenia (tymczasowy)

> Temat: Awaria usługi planów miejscowych (WMS/KIMPZP) dla gminy <nazwa gminy, TERC>
>
> Dzień dobry, od <first_seen> (<N> kolejnych tygodniowych kontroli, ostatnia: <last_seen>) usługa udostępniania planów miejscowych dla
> gminy <nazwa> zwraca <opis kodu: błąd usługi / „brak wyniku” dla całego obszaru / odpowiedź nierozpoznana> dla zapytań w punktach położonych
> w granicach gminy, w tym w obszarach objętych obowiązującymi planami. Prosimy o weryfikację usługi i informację o terminie przywrócenia.
> Do wiadomości: kod awarii `<code>`, adres usługi, przykładowe zapytanie. Wiadomość nie zawiera danych osobowych.

## Ograniczenia

* Rejestr obejmuje tylko gminy z korpusu 30 działek (dziś 7 TERC); awaria w gminie spoza korpusu nie jest widoczna.
* Zmiana, która poprawia/pogarsza rozpoznanie (np. przesunięcie Warszawy na `unknown`), pojawia się w rejestrze dopiero od przebiegu z
  nową wersją kodu — historia sprzed zmiany (np. Warszawa jako `no_match` w przebiegach 2026-11-30 i późniejszych) jest wiernym zapisem
  tamtych odczytów, nie korektą.
