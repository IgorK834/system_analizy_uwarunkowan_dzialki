# Lejek „od działki” na zbiorze ślepym — instrukcja uruchomienia (MP-02, issue 371)

Raport lejka dla zbioru ślepego **jeszcze nie istnieje**: prawda podstawowa powstanie dopiero z anotacji ludzi
(MP-01, issue 370). Ten dokument mówi, co uruchomić, gdy dane będą gotowe. Zasady ślepoty: protokół anotacji, pkt 17 i 19.3.

## Zasada: nie oglądać pojedynczych błędów przed zamrożeniem raportu

- Polecenia uruchamia właściciel zbioru **poza sesją asystenta kodującego** (pkt 19.3, ppkt 5).
- Od pilotażu anotacji do zamrożenia raportu nie zmienia się parsera, odkrywania aktów, leksykonu ani progów.
- Nie uruchamiaj toru „na próbę” na działkach zbioru i nie otwieraj `details.json` przed zapisaniem raportu.
  `--blind` sam pokazuje tylko liczby zbiorcze, odmawia `--case`, `--json`, `--markdown` i nadpisania raportu.
- Osoby zmieniające silnik dostają wyłącznie `report.json`, `report.md` i `freeze.json`. Otwarcie `details.json` to
  otwarcie niezbiorcze (pkt 17.5) i trafia do rejestru.
- Nieudanego biegu (odmowa, niezgodne skróty) można powtórzyć; zapisanego raportu — nie.

## Przygotowanie (katalog `$BLIND` poza repozytorium)

1. Zbiór z issue 370 jest zamrożony (`mpzp_corpus_tools.py freeze --profile blind-stage1`); manifest i teksty
   dokumentów leżą w `$BLIND`. Arkusze działek A i B (`parcels_a.csv`, `parcels_b.csv`) są uzgodnione.
2. `$BLIND/dzialki.json` — obrys każdej działki z arkusza (WKT w EPSG:2180, np. z ULDK):

   ```json
   {"141801_4.0001.10/1": {"municipality": "Nazwa gminy", "wkt": "POLYGON((…))"}}
   ```

3. Nagranie odpowiedzi KIMPZP i RU (jedyny krok z siecią; `IMG` to obraz z `docker compose --profile test build backend-test`):

   ```bash
   docker run --rm --entrypoint python -v "$BLIND:/blind" dzialki-backend-test \
     -m scripts.capture_mpzp_funnel_fixtures /blind/recorded --parcels /blind/dzialki.json --fixtures-root /blind
   ```

   Powstaje `recorded/frozen.json`. Kod wyjścia 1 i wiersze `BRAK odpowiedzi` oznaczają błąd transportu — uruchom
   ponownie. Odpowiedzi z błędem usługi (HTTP 4xx/5xx, `ServiceException`) są zapisywane i zostają w zbiorze.
4. Prawda lejka (`act_numbers.json`: `{act_id: numer uchwały}`, gdy manifest nie podaje `resolution_number`):

   ```bash
   docker run --rm --entrypoint python -v "$BLIND:/blind" dzialki-backend-test \
     -m scripts.mpzp_blind_parcels_to_funnel_truth --parcels /blind/parcels_a.csv /blind/parcels_b.csv \
     --manifest /blind/manifest.json --fixtures-root /blind --frozen /blind/recorded/frozen.json \
     --act-numbers /blind/act_numbers.json --output /blind/truth_blind.json
   ```

5. `document_urls` w `truth_blind.json` zawiera adres dokumentu z manifestu. Jeśli nagrane odpowiedzi KIMPZP lub RU
   podają **inny adres tej samej uchwały**, dopisz go (`{"adres": {"document": "<id>"}}`), a adres innego dokumentu,
   który masz w zbiorze, wskaż na ten dokument. Rób to na podstawie plików z `recorded/`, nie z wyników toru. Adres
   spoza rejestru daje „nie do oceny” (`FROZEN_DOCUMENT_MISSING`) i zmniejsza mianownik etapu „dokument”.

## Pomiar

```bash
# 1. Gotowość danych (nie uruchamia toru)
docker run --rm --network none --entrypoint python -v "$BLIND:/blind:ro" dzialki-backend-test \
  -m scripts.evaluate_mpzp_parcel_funnel --blind --truth /blind/truth_blind.json --fixtures-root /blind --validate-only

# 2. Jeden bieg: legacy i v3, dwa przebiegi, zapis i zamrożenie (bez sieci)
docker run --rm --network none --entrypoint python -v "$BLIND:/blind:ro" \
  -v "$PWD/docs/evaluation/results/mpzp-parcel-funnel:/report" -v "$BLIND-details:/details" dzialki-backend-test \
  -m scripts.evaluate_mpzp_parcel_funnel --blind --truth /blind/truth_blind.json --fixtures-root /blind \
  --output-dir /report/stage1 --details-dir /details
```

Katalogi `/report` i `/details` muszą być zapisywalne dla użytkownika obrazu. `$BLIND-details` musi leżeć poza
repozytorium (z wnętrza kontenera skrypt nie widzi ścieżki gospodarza).

Odmowa (kod 1) wypisuje braki: przegląd inny niż `completed`, mniej niż dwie osoby, prawda `partial`, brak nagrania
KIMPZP lub RU, brak gminy albo adresu dokumentu. Braki usuwa się w danych, nigdy przez edycję statusu przeglądu.

## Po zamrożeniu

1. Wpisz otwarcie (rodzaj „zbiorcze”) do `mpzp_blind_openings_register.csv`; w `note` podaj `freeze_sha256` z
   `freeze.json` i commit kodu.
2. W README katalogu wyników opisz skład dwuosobowy i udział rozstrzygnięć (pkt 19.3), dopisz grupę dowodów do
   `docs/evidence/INDEX.md` i uruchom `python3 backend/scripts/evidence_pack.py generate`.
3. Dopiero potem można analizować przyczyny (liczby zbiorcze z `reason_summary`).

## Jak czytać raport

- Każdy etap: k/n, Wilson 95%, bootstrap po gminach. Pusty mianownik to `null` z `null_reason`, nigdy 0.
- „Iloczyn odsetków etapów” ma przedział Wilsona tylko bez przypadków nie do oceny (wtedy jest ułamkiem k/N);
  obok są zawsze `path_decided` (rozstrzygnięte) i `end_to_end` (nie do oceny = porażka).
- `reason_summary`: `code` to przyczyna z oceny, `mpzp_code` — kod zgłoszony przez tor; `null` oznacza, że tor
  pomylił się po cichu.
