# ADR-046: Licencja `pymupdf` (AGPL-3.0), wymienny silnik rasteryzacji PDF i redystrybucja danych (AU-407, #344)

Status: **przyjęta — decyzja właściciela 2026-12-20: opcja A** (zostaje `pymupdf`, akceptacja AGPL-3.0). Konsekwencja: przed publicznym wdrożeniem kod źródłowy backendu musi być udostępniony użytkownikom na licencji zgodnej z AGPL, z linkiem w interfejsie. Silnik `pdfium` pozostaje wybieralny przez `PDF_RENDER_BACKEND`. Tego samego dnia właściciel obniżył `mpzp_ru` i `isok` z `allowed` do `derived_only` (dowód tylko z metadanych usług).
Data: 2026-12-20. Powiązane: ADR-018 (blokady zależności), ADR-014 (dane do modelu), ADR-039 (podkład map w raporcie),
`THIRD_PARTY_NOTICES.md`, `docs/data_sources/catalog.yaml`.

## Kontekst

`pymupdf` (MuPDF, Artifex) jest wydawany na licencji **GNU AGPL-3.0 albo licencji komercyjnej Artifex**. AGPL § 13 wymaga, by
użytkownik komunikujący się z modyfikowanym programem przez sieć mógł pobrać jego kod źródłowy; aplikacja importująca bibliotekę
AGPL jest zwykle uznawana za dzieło zależne, więc zobowiązanie obejmuje kod całego serwisu backendu. Dla wdrożenia wyłącznie
prywatnego/wewnętrznego ryzyko jest małe; dla **publicznie dostępnej usługi** wymaga świadomej decyzji. Dokument nie jest opinią
prawną; ocenę prawną należy zlecić prawnikowi.

### Gdzie `pymupdf` jest używany

| Miejsce | Rola | Środowisko |
|---|---|---|
| `app/modules/documents/infrastructure/ocr_tesseract.py` | rasteryzacja stron skanów przed Tesseract | produkcja (worker) |
| `app/services/mpzp_scan_crop.py` | wycinek obrazu dowodu dla recenzenta | produkcja (worker) |
| `app/modules/imports/infrastructure/raster/gdal.py` | render strony PDF przed georeferencją | produkcja |
| `tests/*`, `scripts/build_mpzp_text_fixture.py`, `scripts/reproducibility_experiment.py`, `scripts/compare_pdf_backends.py` | generowanie dokumentów testowych i pomiary | tylko testy/narzędzia (obraz `test`) |

Ekstrakcja **tekstu** i tabel z PDF (parser MPZP) używa już `pdfplumber` (MIT) i nie zależy od `pymupdf`.

## Zmiana (zrobiona)

Cały dostęp produkcyjny do biblioteki przeniesiono za adapter `app/shared/pdf_raster.py`
(`open_pdf`, `PdfRaster`: liczba stron, rozmiar strony, render PNG z opcjonalnym wycinkiem). Silnik wybiera zmienna środowiskowa
`PDF_RENDER_BACKEND`:

* `pymupdf` (domyślny) — bez zmiany zachowania;
* `pdfium` — `pypdfium2`, już w `requirements.lock` jako zależność `pdfplumber` (z hashami; **nowej zależności nie dodano**).

### Licencje rozważanych bibliotek

| Biblioteka | Licencja | Czy zastępuje rasteryzację? |
|---|---|---|
| `pymupdf` | AGPL-3.0 albo komercyjna (Artifex) | tak (obecnie) |
| `pypdfium2` (PDFium) | Apache-2.0 lub BSD-3-Clause (PDFium: BSD-3-Clause/Apache-2.0) | **tak** — zaimplementowane jako `pdfium` |
| `pdfplumber` | MIT | nie samodzielnie; rasteryzuje przez `pypdfium2` |
| `pdfminer.six` | MIT | nie — brak renderu (tylko układ tekstu) |
| `pypdf` | BSD-3-Clause | nie — brak renderu rastrowego; nie dodano zależności |

`pypdf` i `pdfminer.six` nie wykonują rasteryzacji, więc nie nadają się do zastąpienia roli `pymupdf` w aplikacji (OCR, wycinek,
georeferencja). Jedyny kandydat spełniający rolę bez nowej zależności to `pypdfium2`.

## Pomiar (2026-12-20)

Narzędzia: `backend/scripts/compare_pdf_backends.py` (kod produkcyjny `pdf_raster` + Tesseract `pol`, 5.x, Docker Linux aarch64,
CPU emulowane przez Docker Desktop; surowe wyniki `docs/evaluation/results/au-407-pdf-backends.json` i `-200dpi.json`) oraz
`scripts/evaluate_mpzp_parser.py --engine legacy` na zamrożonym korpusie (21 próbek, 423 wiersze parametrów).

**Korpus pomiarowy.** Zamrożone PDF-y skanów MPZP nie są w repozytorium (`tests/fixtures/mpzp/*/README.md`), więc z zamrożonych
stron tekstowych korpusu ewaluacyjnego zbudowano 13 syntetycznych skanów (strona o największej gęstości liczb z 7 dokumentów;
render, obrót 0,6°, JPEG q60, PDF tylko z obrazem). To **nie** jest pomiar na rzeczywistych skanach (Pisz, Stare Miasto).

| Metryka (13 stron) | pymupdf | pdfium | Różnica |
|---|---|---|---|
| OCR 300 dpi (produkcja), obraz osadzony 200 dpi — podobieństwo słów | 0,9196 | 0,9191 | −0,0005 |
| … odsetek błędów znaków (CER) | 0,0774 | 0,0776 | +0,0002 |
| … odzysk tokenów liczbowych (parametry) | 0,9137 | 0,9097 | **−0,0040** |
| … średnia ufność Tesseract | 0,8767 | 0,8756 | −0,0011 |
| … strony z identycznym tekstem OCR | — | 6 z 13 | — |
| … mediana czasu rasteryzacji strony | 0,318 s | 0,372 s | +17% |
| … mediana czasu rasteryzacji + OCR strony | 2,165 s | 2,192 s | +1% |
| OCR 200 dpi (bez przeskalowania obrazu): teksty OCR | — | 13 z 13 identycznych | 0 |
| … mediana rasteryzacji strony | 0,121 s | 0,157 s | +30% |
| Render wektorowego PDF, 300 dpi: rozmiar obrazu | — | identyczny (4 próbki) | średnia różnica pikseli 0–2 z 255 |
| Ewaluator parsera (frozen corpus, `legacy`): precyzja / pełność / `source_consistent` | 1,000 / 0,832 / 0,838 | 1,000 / 0,832 / 0,838 | **0** (pliki wyników parametrów bajt w bajt) |

Wnioski: (1) dla ścieżki tekstowej i całego korpusu ewaluatora parsera różnica wynosi 0, bo ewaluator i parser nie używają
rasteryzacji; (2) na ścieżce OCR `pdfium` jest równy `pymupdf`, gdy rasteryzacja nie przeskalowuje obrazu skanu, ale przy
przeskalowaniu 200→300 dpi daje drobny spadek (odzysk liczb −0,4 pkt, dwie strony gorsze, jedna lepsza) i jest wolniejszy
w samej rasteryzacji. Kryterium zadania (nie usuwać `pymupdf`, jeśli którakolwiek metryka jest gorsza) **nie jest spełnione**,
dlatego `pymupdf` pozostaje domyślny, a `pdfium` jest dostępny konfiguracyjnie.

**Ograniczenia pomiaru:** 13 stron syntetycznych skanów, jedna platforma, bez rzeczywistych skanów i bez interwału ufności;
różnica −0,4 pkt może być szumem, ale nie wolno zakładać tego bez pomiaru na realnych skanach. Przed przełączeniem produkcji
należy powtórzyć pomiar na kilkunastu rzeczywistych skanach (np. Pisz XXV/254/98, Stare Miasto XLIV/305/2002; pobranie wymaga
zgody właściciela) poleceniem `python -m scripts.compare_pdf_backends` rozszerzonym o ścieżki PDF.

## Opcje decyzji właściciela

1. **A. Zostać przy `pymupdf` i zaakceptować AGPL-3.0.** Warunek dla publicznej usługi: udostępnić użytkownikom kod źródłowy
   całego backendu na licencji zgodnej z AGPL (np. AGPL-3.0), z linkiem w interfejsie; wymagana ocena prawnika wobec modelu
   biznesowego (zamknięty kod = niedopuszczalne). Zero zmian w kodzie i jakości OCR.
2. **B. Licencja komercyjna Artifex.** Usuwa obowiązek AGPL; koszt i warunki wg cennika/umowy Artifex (nie zweryfikowano).
3. **C. Przełączyć na `pdfium` i usunąć `pymupdf` z zależności produkcyjnych.** Brak AGPL w runtime. Koszt: drobna możliwa
   regresja OCR (do potwierdzenia na realnych skanach) i +17% czasu rasteryzacji. Kroki: ustawić `PDF_RENDER_BACKEND=pdfium`;
   usunąć `pymupdf` z `requirements.in`/`requirements.lock` i dodać go do `requirements-dev.in` (generowanie fixture'ów testowych
   korzysta z `fitz`), przegenerować blokady (pip-compile z hashami), zmienić `DEFAULT_BACKEND` w `pdf_raster.py` i test
   `test_pdf_backend_default_is_pymupdf_until_owner_decides`, wygenerować ponownie `THIRD_PARTY_NOTICES.md`. Obraz `runtime`
   nie zawiera wtedy AGPL; obraz `test` nadal go zawiera (narzędzie deweloperskie, niedystrybuowane).
4. Odroczenie: do decyzji nie uruchamiać publicznego wdrożenia (profil produkcyjny ADR-043 jest gotowy technicznie).

**Rekomendacja inżyniera (nie decyzja):** C po pozytywnym pomiarze na rzeczywistych skanach, jeśli usługa ma być publiczna i
zamknięta; A, jeśli kod i tak ma być otwarty.

## Redystrybucja danych źródłowych (część R7)

* Katalog źródeł ma teraz dla każdego źródła `production` albo `redistribution_evidence` (adres oficjalnej strony/metadanych,
  data odczytu 2026-12-20, parafraza, podstawa `official_terms`/`service_metadata`), albo `unconfirmed` z `redistribution_note`.
  Test `tests/test_redistribution_evidence.py` pilnuje tej reguły. **Żadne źródło nie ma `redistribution_owner_confirmed: true`**:
  zapytania do właścicieli (`docs/data_sources/redistribution-queries/`) czekają na wysłanie przez właściciela produktu.
* Zmiany wartości względem poprzedniego katalogu: `gunb_rwdz`, `gios_api`, `gzwp_wfs`, `pig_geoinz_atlas`: `derived_only` →
  `unconfirmed` (brak dowodu: strona GUNB bez licencji, GIOŚ „wszelkie prawa zastrzeżone”, strony PIG-PIB za ochroną
  antybotową, której nie obchodzono); `kimpzp`, `pog_wms`, `kiut_wms`, `orto_wmts`: `unconfirmed` → `derived_only` (Regulamin
  Geoportalu § 3 + metadane usług). Skutek: pakiet audytowy nie zawiera już faktów pochodnych z GUNB/GIOŚ/PIG i zawiera pochodne
  z warstw WMS Geoportalu; to do potwierdzenia przez właściciela.
* Wartości `allowed` (`prg_commune_boundaries`, `nmt`, `nmt_wcs`: oficjalne strony „do dowolnego wykorzystania”; `mpzp_ru`,
  `isok`: wyłącznie metadane usług) są **interpretacją dowodów, nie potwierdzeniem właściciela**; dla `mpzp_ru` i `isok` dowód jest
  słabszy (brak strony regulaminu) i właściciel może je zdegradować do `derived_only`.
* Zasady buforowania kafli rządowych: `docs/data_sources/wms-tile-caching.md`.

## Konsekwencje

* Zmiana silnika nie wymaga zmian kodu aplikacji ani migracji; konfiguracja `PDF_RENDER_BACKEND` jest odczytywana w procesach
  potomnych z środowiska. Nieznana wartość kończy się błędem konfiguracji, nie cichym wycofaniem.
* Obraz `runtime` wciąż zawiera `pymupdf` (AGPL); w `THIRD_PARTY_NOTICES.md` jest on wskazany jako wymagający decyzji, a test
  `test_agpl_dependency_is_declared_in_adr_and_requirements` nie pozwala dodać kolejnej zależności AGPL bez wzmianki w tym ADR.
* Dalszy dystrybuowany obraz publiczny bez decyzji właściciela = ryzyko niezgodności z AGPL.
