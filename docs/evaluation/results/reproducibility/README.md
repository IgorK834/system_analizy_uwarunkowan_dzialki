# Eksperyment odtwarzalności raportu i pakietu audytowego (BK-606, #354, RQ5)

Pliki `results.json` i `results.csv` oraz `environments/*.json` są **generowane** przez
`backend/scripts/reproducibility_experiment.py`; nie edytuj ich ręcznie.

## Teza i metoda

Ten sam zapisany snapshot analizy daje te same bajty (SHA-256) trzech artefaktów: raportu PDF (`GET /report/{id}`),
Załącznika technicznego PDF (`GET /report/{id}/annex`) i pakietu audytowego ZIP (`GET /report/{id}/audit.zip`):

* **(a)** przy kolejnych renderowaniach — w tym samym procesie i w świeżym procesie Pythona (`PYTHONHASHSEED=random`);
* **(b)** w różnych środowiskach (obrazy, architektury, CI);
* **(c)** po aktywowaniu nowego wydania danych (stara analiza ma dawać te same bajty) i po wycofaniu go (rollback).

Przebieg jednego środowiska (`run`, bez sieci; strażnik gniazd liczy próby połączeń TCP, wynik: 0):

1. jednorazowa baza z szablonu `template_postgis`, migracje do `head` (049), źródło `reproducibility-experiment` z wydaniem A (aktywne);
2. dwa przypadki z **zamrożonych fixtures**, zapisane przez `save_analysis` (prawdziwa ścieżka zapisu): `multizone_orto` (pełny wynik,
   podkład ortofoto z zapisanego kafla `orto_wmts_tile_krakow_z19.jpg` w `analyses.report_basemap_png`) i `partial_23_8_no_basemap`
   (wynik częściowy, bez podkładu). `save_analysis` zamraża mapy z zegarem (`frozen_at` = teraz), więc skrypt przepisuje specyfikację
   map z `frozen_at` = czas fixture; bez tego dwa środowiska zapisywałyby różne snapshoty. To jedyne wejście, które skrypt ustawia
   „z góry”; analiza po zapisie jest niezmienna;
3. renderowanie `generate_analysis_report_pdf`, `generate_analysis_annex_pdf`, `generate_audit_package` z `export_at` = 2026-12-13T10:00Z
   (`export_at` jest jawnym wejściem raportu; pakiet audytowy od niego nie zależy);
4. (a1) drugie renderowanie w tym procesie, (a2) renderowanie w świeżym procesie na tej samej bazie;
5. (c1) publikacja wydania B i przełączenie aktywnego wskazania (A nieaktywne), nowa analiza T dla każdego przypadku, ponowne
   renderowanie starych analiz; (c2) rollback do A (zmiana wskazania, wiersze wydań zostają) i trzecie renderowanie;
6. kontrole negatywne: `SOURCE_DATE_EPOCH=1` oraz inny `export_at` **muszą** zmienić bajty PDF (dowód, że porównanie jest czułe).

`compare` zestawia zapisane środowiska i dla każdej różnicy skrótów podaje odcisk środowiska oraz opis bajtów (strony, tekst, piksele
obrazów, fonty, metadane, rozpakowane programy fontów; dla ZIP — nazwy, kolejność, metadane wpisów, skrót treści).

Polecenia (z katalogu repozytorium, obraz testowy backendu):

```sh
docker compose --profile test run --rm -v "$PWD/docs/evaluation/results/reproducibility:/out" -v /tmp/repro-art:/art \
  backend-test python scripts/reproducibility_experiment.py run --label <środowisko> --out /out --artifacts /art
docker compose --profile test run --rm --no-deps -v "$PWD/docs/evaluation/results/reproducibility:/out" -v /tmp/repro-art:/art \
  backend-test python scripts/reproducibility_experiment.py compare --out /out --artifacts /art
```

## Wyniki (2026-12-16, HEAD `311ac3b` + zmiany #354)

Środowiska: `local-arm64-cached` (obraz zbudowany z cache), `local-arm64-nocache` (obraz zbudowany od zera `--no-cache`),
`local-amd64-emulated` (ten sam Dockerfile zbudowany dla `linux/amd64`, uruchomiony w emulacji — architektura runnerów GitHub Actions).

| Przypadek | Artefakt | SHA-256 (identyczny we wszystkich 3 środowiskach) | Rozmiar | Strony / wpisy |
| --- | --- | --- | --- | --- |
| multizone_orto | raport PDF | `b78eb5c7c02fe1fe2d8f0ba9291b7dde6b829262cbad21edb71eb942986a708a` | 1 737 462 B | 22 s. |
| multizone_orto | załącznik PDF | `49d7e7ea8ef6b1288a30c6d292beef1a3ff772310b78e4aea7babc030ba293e0` | 84 098 B | 15 s. |
| multizone_orto | pakiet ZIP | `ef11ef93303f38a74f4e9ed54c3f94b6e79c4ed57e7d8798398c8ffd4bdcf1a4` | 40 357 B | 22 wpisy |
| partial_23_8_no_basemap | raport PDF | `7fccc58b972c64a49de04c4bdc13c89fa05d3de669487e35f58d45288f4336ca` | 104 758 B | 15 s. |
| partial_23_8_no_basemap | załącznik PDF | `ac91cac2ffb028c2b1af27c4513b00ffef325b6316e3bc3f6774b17c908a0711` | 82 782 B | 15 s. |
| partial_23_8_no_basemap | pakiet ZIP | `d28a245f6e4b5821dc5dd7d81aa34513927eda490936f512bc1ed6b3c5ee3fb2` | 29 278 B | 15 wpisów |

Liczby (z `results.json`): w każdym środowisku 35 kontroli (6 x a1, 6 x a2, 6 x c1, 6 x c2, 5 kontroli wydań, 5 negatywnych, 1 offline), razem 105 + 18 porównań (b) = **123 / 123 zgodne z oczekiwaniem**.

* **(a)** powtórzenie w procesie: 6 / 6 równych; świeży proces: 6 / 6 równych (w każdym środowisku).
* **(b)** porównania między środowiskami: **18 / 18 równych** (6 artefaktów x 3 pary środowisk), w tym obraz z cache vs `--no-cache`
  (identyczne odciski: te same wersje pakietów dzięki `requirements.lock` z hashami i przypiętemu obrazowi bazowemu) oraz arm64 vs x86_64.
* **(c)** po aktywacji wydania B: 6 / 6 równych; po rollbacku: 6 / 6 równych. Nowe analizy T wskazują wydanie B i inną sygnaturę cache
  niż S (`old_signature_is_not_current_after_publish`), S nadal wskazuje A; rollback przywraca sygnaturę A, a oba wiersze wydań zostają (2 / 2).
  Raport, załącznik i pakiet czytają wydania wyłącznie jako dane zapisane przy analizie (pakiet celowo pomija `is_active`).
* **Kontrole negatywne:** `SOURCE_DATE_EPOCH=1` zmienia bajty raportu i załącznika; inny `export_at` zmienia raport i załącznik, ale **nie** pakiet ZIP (oczekiwane).
* **Offline:** 0 prób połączeń TCP w każdym środowisku.

## Źródła różnic bajtów (co by je zmieniło) i dowód z kontroli

Zmierzone w tym eksperymencie: różnic między środowiskami **nie było**, więc nie ma różnicy do wyjaśniania w parach (b). Odcisk środowiska
(`environments/*.json`, pole `fingerprint`) zapisuje wszystko, co może zmienić bajty, tak aby różnica z CI dała się wyjaśnić od razu:

* **Znaczniki czasu podzbiorów fontów.** fontTools wpisuje bieżący czas do tabeli `head` osadzonego fontu. `_html_to_pdf` ustawia
  `SOURCE_DATE_EPOCH=1767225600` (`os.environ.setdefault`, więc **wartość z otoczenia ma pierwszeństwo**). Kontrola `SOURCE_DATE_EPOCH=1`: 5 / 5
  osadzonych fontów różni się po rozpakowaniu o najwyżej 12 bajtów (ta sama długość programu), a tekst, strony, piksele obrazów, lista fontów
  i metadane są identyczne; plik różni się natomiast przesunięciem skompresowanego strumienia (pierwszy różny bajt: offset 103 099, rozmiar +1 B).
  Wniosek: zmienna `SOURCE_DATE_EPOCH` ustawiona w CI/środowisku inaczej niż w kodzie zmieni skrót PDF bez zmiany treści.
* **WeasyPrint / pydyf / fontTools / HarfBuzz / Pango / Pillow.** Wersje (WeasyPrint 70.0, pydyf 0.12.1, fontTools 4.65.0, Pillow 13.0.0, Pango
  1.56.3, HarfBuzz 10.2.0 z `libharfbuzz0b`) są w odcisku. WeasyPrint ostrzega, że używa fontTools zamiast HarfBuzz-Subset (przyszłe wersje
  wymagają HarfBuzz-Subset >= 4.1.0); zmiana biblioteki podzbiorów zmieni bajty między wersjami obrazu, nie powtarzalność w jednym obrazie.
* **Fonty.** Do PDF trafiają podzbiory DejaVu (pakiet `fonts-dejavu-core` 2.37-8); w odcisku są SHA-256 ośmiu plików fontów widocznych dla
  fontconfig. Inny font zastępczy (np. runner z innym zestawem fontów) zmieniłby układ i skrót.
* **GDAL.** 3.10.3 (`libgdal36`, pyogrio 0.13.0 z GDAL 3.12.4 w kole) odczytuje paczki BDOT10k przy imporcie; **raport i pakiet nie
  wywołują GDAL** — czytają zapisany snapshot z bazy, więc wersja GDAL nie wpływa na te bajty (jest w odcisku dla kompletności).
* **ZIP.** Wpisy w kolejności nazw, stały znacznik 1980-01-01, stałe atrybuty (`0o644`, system Unix), stała metoda i poziom kompresji (6).
  Bajty zależą jeszcze od implementacji zlib (`zlib_compiled`/`zlib_runtime` w odcisku: 1.3.1 w obrazie). Skrót treści niezależny od kompresji
  (`content_sha256` w wynikach) i SHA-256 plików w `manifest.json` nie zależą od środowiska w ogóle.
* **Czas eksportu.** Znacznik „wygenerowano” w PDF pochodzi z `export_at`; wywołanie bez `export_at` używa zegara i nie jest odtwarzalne bajtowo
  (endpointy HTTP tak działają: powtarzalny jest PDF dla ustalonego `export_at`, a pakiet ZIP zawsze).
* **Identyfikatory.** `analysis_id` i identyfikatory wydań są w treści; środowiska porównywane są na bazie zbudowanej tak samo (id 1–4), więc id
  są równe. Skrót dotyczy „tego samego snapshotu”, nie „tego samego wejścia ponownie zapisanego w innej bazie”.

## Ograniczenia i do potwierdzenia

* **Hash z CI.** Krok w `.github/workflows/ci.yml` (job `backend`, „Eksperyment odtwarzalności”) uruchamia ten sam skrypt na runnerze GitHub Actions,
  drukuje SHA-256 do logu i podsumowania zadania oraz wysyła artefakt `reproducibility-ci` (`environments/ci-x86_64.json`, pliki artefaktów).
  Nie został jeszcze uruchomiony: porównanie ze skrótami z tabeli powyżej jest **do potwierdzenia przy pierwszym przebiegu CI**
  (po pobraniu artefaktu: skopiuj `ci-x86_64.json` do `environments/` i uruchom `compare`). Emulowany obraz amd64 jest najlepszym lokalnym przybliżeniem,
  ale nie dowodzi, że runner ma te same wersje pakietów (obraz jest budowany z locka, więc powinien).
* Fixtures to dwa przypadki (pełny i częściowy), nie korpus 30 działek; nie ma przypadku z wznowieniem MPZP ani z użyciem modelu.
* PDF z bazy dla `multizone_orto` ma 22 strony, a ten sam fixture renderowany z pamięci w teście `test_report_v3.py` mieści się w 18 stronach
  (limit testu). Różnica nie wpływa na odtwarzalność i nie była badana w tym zadaniu.
* Brak testu `GET /report/{id}` przez HTTP w tym skrypcie (render przez te same funkcje, które wywołuje router); dostęp i nagłówki pokrywają `test_audit_e2e.py` i `test_report_pdf.py`.
