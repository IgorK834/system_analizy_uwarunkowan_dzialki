# Licencje oprogramowania firm trzecich

Plik GENEROWANY przez `scripts/generate_third_party_notices.py` (ADR-046) z `backend/requirements.lock`,
`frontend/package-lock.json` (tylko pakiety produkcyjne) i metadanych zainstalowanych pakietów obrazu `runtime`.
Nie edytuj ręcznie: po zmianie blokady uruchom generator (opis w nagłówku skryptu); test
`backend/tests/test_third_party_notices.py` wykrywa rozjazd z blokadami. Nie zastępuje opinii prawnej;
licencje danych źródłowych są w `docs/data_sources/catalog.yaml` i `docs/data_sources/redistribution-queries/`.

## Wymagają uwagi przy publicznym wdrożeniu

* Python: `certifi` 2026.10.19 — MPL-2.0
* Python: `psycopg2-binary` 2.9.13 — LGPL with exceptions
* Python: `pymupdf` 1.28.2 — Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License
* Python: `pyphen` 0.18.1 — GNU General Public License v2 or later (GPLv2+) OR GNU Lesser General Public License v2 or later (LGPLv2+) OR Mozilla Public License 1.1 (MPL 1.1)
* JavaScript: `@img/sharp-libvips-darwin-arm64@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-libvips-darwin-x64@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-libvips-linux-arm64@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-libvips-linux-arm@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-libvips-linux-ppc64@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-libvips-linux-riscv64@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-libvips-linux-s390x@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-libvips-linux-x64@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-libvips-linuxmusl-arm64@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-libvips-linuxmusl-x64@1.3.4` — LGPL-3.0-or-later
* JavaScript: `@img/sharp-wasm32@0.35.5` — Apache-2.0 AND LGPL-3.0-or-later AND MIT
* JavaScript: `@img/sharp-win32-arm64@0.35.5` — Apache-2.0 AND LGPL-3.0-or-later
* JavaScript: `@img/sharp-win32-ia32@0.35.5` — Apache-2.0 AND LGPL-3.0-or-later
* JavaScript: `@img/sharp-win32-x64@0.35.5` — Apache-2.0 AND LGPL-3.0-or-later
* Szczegóły i decyzja dla `pymupdf` (AGPL-3.0): `docs/adr/ADR-046-licencja-pymupdf-agpl.md`.

Biblioteki LGPL/MPL (GEOS, Pango, Cairo, libvips w `sharp`, `psycopg2-binary`, `certifi`) są używane jako osobne, niezmodyfikowane komponenty.

## Python (`backend/requirements.lock`)

| Pakiet | Wersja | Licencja |
|---|---|---|
| alembic | 1.20.0 | MIT |
| annotated-doc | 0.0.5 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.15.1 | MIT |
| beautifulsoup4 | 4.15.0 | MIT License |
| brotli | 1.2.1 | MIT |
| certifi | 2026.10.19 | MPL-2.0 |
| cffi | 2.1.1 | MIT-0 |
| charset-normalizer | 3.5.1 | MIT |
| click | 8.5.0 | BSD-3-Clause |
| cryptography | 50.0.1 | Apache-2.0 OR BSD-3-Clause |
| cssselect2 | 0.10.1 | BSD License |
| fastapi | 0.141.1 | MIT |
| fonttools | 4.65.0 | MIT |
| geoalchemy2 | 0.20.0 | MIT |
| greenlet | 3.5.6 | MIT AND PSF-2.0 |
| h11 | 0.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httptools | 0.8.0 | MIT |
| httpx | 0.28.1 | BSD-3-Clause |
| idna | 3.20 | BSD-3-Clause |
| jinja2 | 3.1.6 | BSD License |
| mako | 1.4.3 | MIT |
| markupsafe | 3.0.3 | BSD-3-Clause |
| numpy | 2.5.3 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause |
| pdfminer-six | 20260107 | MIT |
| pdfplumber | 0.11.10 | MIT License |
| pillow | 13.0.0 | MIT-CMU |
| prometheus-client | 0.27.0 | Apache-2.0 AND BSD-2-Clause |
| psycopg2-binary | 2.9.13 | LGPL with exceptions |
| pycparser | 3.0 | BSD-3-Clause |
| pydantic | 2.13.5 | MIT |
| pydantic-core | 2.46.5 | MIT |
| pydantic-settings | 2.15.0 | MIT |
| pydyf | 0.12.1 | BSD License |
| pymupdf | 1.28.2 | Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License |
| pyogrio | 0.13.0 | MIT License |
| pypdfium2 | 5.13.0 | BSD-3-Clause, Apache-2.0, dependency licenses |
| pyphen | 0.18.1 | GNU General Public License v2 or later (GPLv2+) OR GNU Lesser General Public License v2 or later (LGPLv2+) OR Mozilla Public License 1.1 (MPL 1.1) |
| pyproj | 3.8.0 | MIT |
| pytesseract | 0.3.13 | Apache License 2.0 |
| python-dotenv | 1.2.3 | BSD-3-Clause |
| pyyaml | 6.0.3 | MIT |
| shapely | 2.1.2 | BSD 3-Clause |
| soupsieve | 4.1.4 | MIT |
| sqlalchemy | 2.0.54 | MIT |
| starlette | 1.7.0 | BSD-3-Clause |
| tinycss2 | 1.5.1 | BSD License |
| tinyhtml5 | 2.1.0 | MIT License |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.4 | MIT |
| uvicorn | 0.53.0 | BSD-3-Clause |
| uvloop | 0.22.1 | MIT License |
| watchfiles | 1.3.0 | MIT |
| weasyprint | 70.0 | BSD License |
| webencodings | 0.6.1 | BSD License |
| websockets | 17.1 | BSD-3-Clause |
| zopfli | 0.4.3 | Apache-2.0 |

## JavaScript (`frontend/package-lock.json`, bez pakietów developerskich)

| Pakiet | Wersja | Licencja |
|---|---|---|
| @emnapi/runtime | 1.11.3 | MIT |
| @img/colour | 1.1.0 | MIT |
| @img/sharp-darwin-arm64 | 0.35.5 | Apache-2.0 |
| @img/sharp-darwin-x64 | 0.35.5 | Apache-2.0 |
| @img/sharp-freebsd-wasm32 | 0.35.5 | Apache-2.0 |
| @img/sharp-libvips-darwin-arm64 | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-libvips-darwin-x64 | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-arm64 | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-arm | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-ppc64 | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-riscv64 | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-s390x | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-x64 | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-libvips-linuxmusl-arm64 | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-libvips-linuxmusl-x64 | 1.3.4 | LGPL-3.0-or-later |
| @img/sharp-linux-arm64 | 0.35.5 | Apache-2.0 |
| @img/sharp-linux-arm | 0.35.5 | Apache-2.0 |
| @img/sharp-linux-ppc64 | 0.35.5 | Apache-2.0 |
| @img/sharp-linux-riscv64 | 0.35.5 | Apache-2.0 |
| @img/sharp-linux-s390x | 0.35.5 | Apache-2.0 |
| @img/sharp-linux-x64 | 0.35.5 | Apache-2.0 |
| @img/sharp-linuxmusl-arm64 | 0.35.5 | Apache-2.0 |
| @img/sharp-linuxmusl-x64 | 0.35.5 | Apache-2.0 |
| @img/sharp-wasm32 | 0.35.5 | Apache-2.0 AND LGPL-3.0-or-later AND MIT |
| @img/sharp-webcontainers-wasm32 | 0.35.5 | Apache-2.0 |
| @img/sharp-win32-arm64 | 0.35.5 | Apache-2.0 AND LGPL-3.0-or-later |
| @img/sharp-win32-ia32 | 0.35.5 | Apache-2.0 AND LGPL-3.0-or-later |
| @img/sharp-win32-x64 | 0.35.5 | Apache-2.0 AND LGPL-3.0-or-later |
| @mapbox/jsonlint-lines-primitives | 2.0.3 | MIT |
| @mapbox/point-geometry | 1.1.0 | ISC |
| @mapbox/tiny-sdf | 2.2.0 | BSD-2-Clause |
| @mapbox/unitbezier | 1.0.0 | BSD-2-Clause |
| @mapbox/vector-tile | 3.0.0 | BSD-3-Clause |
| @maplibre/geojson-vt | 6.1.2 | ISC |
| @maplibre/maplibre-gl-style-spec | 26.4.4 | ISC |
| @maplibre/mlt | 1.3.0 | (MIT OR Apache-2.0) |
| @maplibre/vt-pbf | 4.3.2 | MIT |
| @next/env | 16.4.3 | MIT |
| @next/swc-darwin-arm64 | 16.4.3 | MIT |
| @next/swc-darwin-x64 | 16.4.3 | MIT |
| @next/swc-linux-arm64-gnu | 16.4.3 | MIT |
| @next/swc-linux-arm64-musl | 16.4.3 | MIT |
| @next/swc-linux-x64-gnu | 16.4.3 | MIT |
| @next/swc-linux-x64-musl | 16.4.3 | MIT |
| @next/swc-win32-arm64-msvc | 16.4.3 | MIT |
| @next/swc-win32-x64-msvc | 16.4.3 | MIT |
| @playwright/test | 1.65.2 | Apache-2.0 |
| @swc/helpers | 0.5.23 | Apache-2.0 |
| @types/geojson | 7946.0.16 | MIT |
| baseline-browser-mapping | 2.11.27 | Apache-2.0 |
| bidi-js | 1.1.0 | MIT |
| caniuse-lite | 1.0.30001815 | CC-BY-4.0 |
| client-only | 0.0.1 | MIT |
| detect-libc | 2.1.2 | Apache-2.0 |
| earcut | 3.2.4 | ISC |
| gl-matrix | 3.4.4 | MIT |
| json-stringify-pretty-compact | 4.0.0 | MIT |
| kdbush | 4.1.0 | ISC |
| maplibre-gl | 6.13.0 | BSD-3-Clause |
| minimist | 1.2.8 | MIT |
| murmurhash-js | 1.0.0 | MIT |
| nanoid | 3.3.20 | MIT |
| next | 16.4.3 | MIT |
| pbf | 5.1.2 | BSD-3-Clause |
| picocolors | 1.1.1 | ISC |
| playwright-core | 1.65.2 | Apache-2.0 |
| playwright | 1.65.2 | Apache-2.0 |
| postcss | 8.5.29 | MIT |
| potpack | 2.1.0 | ISC |
| protocol-buffers-schema | 3.6.1 | MIT |
| quickselect | 3.0.0 | ISC |
| react-dom | 19.2.7 | MIT |
| react | 19.2.7 | MIT |
| require-from-string | 2.0.2 | MIT |
| resolve-protobuf-schema | 2.1.0 | MIT |
| scheduler | 0.27.0 | MIT |
| semver | 7.8.5 | ISC |
| sharp | 0.35.5 | Apache-2.0 |
| source-map-js | 1.2.2 | BSD-3-Clause |
| styled-jsx | 5.1.6 | MIT |
| tinyqueue | 3.0.0 | ISC |
| tslib | 2.8.1 | 0BSD |

## Pakiety systemowe obrazu backendu (`backend/Dockerfile`)

| Składnik | Licencja | Źródło |
|---|---|---|
| Tesseract OCR (tesseract-ocr, tesseract-ocr-pol) | Apache-2.0 | https://github.com/tesseract-ocr/tesseract |
| GDAL (gdal-bin) | MIT/X | https://gdal.org/license.html |
| PROJ (proj-bin) | MIT | https://proj.org/en/stable/about.html#license |
| GEOS (libgeos) | LGPL-2.1 | https://libgeos.org/ |
| Pango, Cairo (WeasyPrint) | LGPL-2.1+ / LGPL-2.1 lub MPL-1.1 | https://pango.gnome.org/ , https://cairographics.org/ |
| DejaVu fonts (fonts-dejavu-core) | Bitstream Vera / public domain | https://dejavu-fonts.github.io/License.html |
