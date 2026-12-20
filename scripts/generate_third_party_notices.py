#!/usr/bin/env python3
"""Generuje ``THIRD_PARTY_NOTICES.md`` z plików blokad zależności (AU-407, ADR-046).

Bez nowych zależności: tylko biblioteka standardowa. Wersje pochodzą z ``backend/requirements.lock`` (obraz
``runtime``) i ``frontend/package-lock.json`` (pakiety z ``dev != true``), a licencje:

* Python — z metadanych zainstalowanych pakietów (``importlib.metadata``); zbiera je podpolecenie ``collect``
  uruchamiane W OBRAZIE ``runtime`` (tam są zainstalowane dokładnie pakiety z blokady);
* JavaScript — z pola ``license`` w ``package-lock.json`` (npm zapisuje je z ``package.json`` pakietu).

Odtwarzanie (z katalogu głównego repozytorium)::

    docker compose --profile test build backend-test   # albo obraz runtime
    docker run --rm --entrypoint python -v "$PWD/scripts:/s:ro" <obraz> /s/generate_third_party_notices.py collect > /tmp/py-licenses.json
    python3 scripts/generate_third_party_notices.py render --python-licenses /tmp/py-licenses.json

Sprawdzenie spójności z blokadami (bez obrazu): ``python3 scripts/generate_third_party_notices.py check``
(wykonuje je też test ``backend/tests/test_third_party_notices.py``).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTICES = ROOT / "THIRD_PARTY_NOTICES.md"
PY_LOCK = ROOT / "backend" / "requirements.lock"
JS_LOCK = ROOT / "frontend" / "package-lock.json"

# Pakiety systemowe obrazu backendu (apt; Dockerfile) — nie mają blokady, więc lista jest ręczna.
SYSTEM_PACKAGES = (
    ("Tesseract OCR (tesseract-ocr, tesseract-ocr-pol)", "Apache-2.0", "https://github.com/tesseract-ocr/tesseract"),
    ("GDAL (gdal-bin)", "MIT/X", "https://gdal.org/license.html"),
    ("PROJ (proj-bin)", "MIT", "https://proj.org/en/stable/about.html#license"),
    ("GEOS (libgeos)", "LGPL-2.1", "https://libgeos.org/"),
    ("Pango, Cairo (WeasyPrint)", "LGPL-2.1+ / LGPL-2.1 lub MPL-1.1", "https://pango.gnome.org/ , https://cairographics.org/"),
    ("DejaVu fonts (fonts-dejavu-core)", "Bitstream Vera / public domain", "https://dejavu-fonts.github.io/License.html"),
)

# Licencje wymagające uwagi przy publicznym wdrożeniu usługi sieciowej (AGPL) lub zmieniające kod (GPL/LGPL).
ATTENTION = re.compile(r"\b(A?GPL|LGPL|SSPL|MPL)\b", re.I)

_LOCK_LINE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\]+)", re.M)


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def python_lock() -> dict[str, str]:
    return {normalize(n): v for n, v in _LOCK_LINE.findall(PY_LOCK.read_text(encoding="utf-8"))}


def js_lock() -> dict[str, tuple[str, str]]:
    data = json.loads(JS_LOCK.read_text(encoding="utf-8"))
    out: dict[str, tuple[str, str]] = {}
    for path, meta in data["packages"].items():
        if not path or meta.get("dev"):
            continue
        name = path.rsplit("node_modules/", 1)[-1]
        license_ = meta.get("license")
        if isinstance(license_, dict):
            license_ = license_.get("type")
        out[f"{name}@{meta['version']}"] = (str(license_ or "UNKNOWN"), str(meta.get("resolved") or ""))
    return out


def collect() -> int:
    """Uruchamiane w obrazie: licencje zainstalowanych pakietów (JSON na stdout; ``render`` filtruje wg blokady)."""
    from importlib import metadata

    names = {normalize(d.metadata["Name"]): d.version for d in metadata.distributions()}
    result: dict[str, dict[str, str]] = {}
    for dist in metadata.distributions():
        name = normalize(dist.metadata["Name"] or "")
        if name not in names:
            continue
        meta = dist.metadata
        expression = meta.get("License-Expression")
        text = (meta.get("License") or "").strip()
        classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
        if expression:
            license_ = expression
        elif text and len(text) <= 80 and "\n" not in text:
            license_ = text
        elif classifiers:
            license_ = " OR ".join(c for c in classifiers if c != "OSI Approved")
        else:
            license_ = "UNKNOWN"
        result[name] = {"name": dist.metadata["Name"], "version": dist.version, "license": license_, "home": meta.get("Home-page") or ""}
    json.dump(result, sys.stdout, ensure_ascii=False, indent=1, sort_keys=True)
    return 0


def render(py_licenses: dict[str, dict[str, str]]) -> str:
    lock = python_lock()
    lines = [
        "# Licencje oprogramowania firm trzecich",
        "",
        "Plik GENEROWANY przez `scripts/generate_third_party_notices.py` (ADR-046) z `backend/requirements.lock`,",
        "`frontend/package-lock.json` (tylko pakiety produkcyjne) i metadanych zainstalowanych pakietów obrazu `runtime`.",
        "Nie edytuj ręcznie: po zmianie blokady uruchom generator (opis w nagłówku skryptu); test",
        "`backend/tests/test_third_party_notices.py` wykrywa rozjazd z blokadami. Nie zastępuje opinii prawnej;",
        "licencje danych źródłowych są w `docs/data_sources/catalog.yaml` i `docs/data_sources/redistribution-queries/`.",
        "",
        "## Wymagają uwagi przy publicznym wdrożeniu",
        "",
    ]
    attention = [
        (n, v, py_licenses.get(n, {}).get("license", "UNKNOWN"))
        for n, v in sorted(lock.items())
        if ATTENTION.search(py_licenses.get(n, {}).get("license", ""))
    ]
    for name, version, lic in attention:
        lines.append(f"* Python: `{name}` {version} — {lic}")
    for key, (lic, _resolved) in sorted(js_lock().items()):
        if ATTENTION.search(lic):
            lines.append(f"* JavaScript: `{key}` — {lic}")
    lines.append("* Szczegóły i decyzja dla `pymupdf` (AGPL-3.0): `docs/adr/ADR-046-licencja-pymupdf-agpl.md`.")
    lines += ["", "Biblioteki LGPL/MPL (GEOS, Pango, Cairo, libvips w `sharp`, `psycopg2-binary`, `certifi`) są używane jako osobne, niezmodyfikowane komponenty.", ""]
    lines += ["## Python (`backend/requirements.lock`)", "", "| Pakiet | Wersja | Licencja |", "|---|---|---|"]
    for name, version in sorted(lock.items()):
        lic = py_licenses.get(name, {}).get("license", "UNKNOWN").replace("|", "/")
        lines.append(f"| {name} | {version} | {lic} |")
    lines += ["", "## JavaScript (`frontend/package-lock.json`, bez pakietów developerskich)", "", "| Pakiet | Wersja | Licencja |", "|---|---|---|"]
    for key, (lic, _resolved) in sorted(js_lock().items()):
        name, version = key.rsplit("@", 1)
        lines.append(f"| {name} | {version} | {lic.replace('|', '/')} |")
    lines += ["", "## Pakiety systemowe obrazu backendu (`backend/Dockerfile`)", "", "| Składnik | Licencja | Źródło |", "|---|---|---|"]
    for name, lic, url in SYSTEM_PACKAGES:
        lines.append(f"| {name} | {lic} | {url} |")
    lines.append("")
    return "\n".join(lines)


def parse_notices(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """Wiersze tabel Python i JS z pliku NOTICE (nazwa -> wersja)."""
    py: dict[str, str] = {}
    js: dict[str, str] = {}
    section = None
    for line in text.splitlines():
        if line.startswith("## Python"):
            section = py
        elif line.startswith("## JavaScript"):
            section = js
        elif line.startswith("## "):
            section = None
        elif section is not None and line.startswith("| ") and not line.startswith(("| Pakiet", "|---")):
            cells = [c.strip() for c in line.strip("|").split("|")]
            section[cells[0]] = cells[1]
    return py, js


def check() -> list[str]:
    """Rozjazd pliku NOTICE z blokadami (puste = spójny)."""
    problems: list[str] = []
    if not NOTICES.exists():
        return ["brak THIRD_PARTY_NOTICES.md"]
    py, js = parse_notices(NOTICES.read_text(encoding="utf-8"))
    if py != python_lock():
        problems.append("tabela Python różni się od backend/requirements.lock")
    expected_js = {k.rsplit("@", 1)[0] + "@" + k.rsplit("@", 1)[1]: 1 for k in js_lock()}
    got_js = {f"{n}@{v}": 1 for n, v in js.items()}
    if got_js != expected_js:
        problems.append("tabela JavaScript różni się od frontend/package-lock.json")
    if "UNKNOWN" in NOTICES.read_text(encoding="utf-8"):
        problems.append("są pakiety z nieustaloną licencją (UNKNOWN) — uzupełnij ręcznie i opisz w ADR-046")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("collect")
    sub.add_parser("check")
    rend = sub.add_parser("render")
    rend.add_argument("--python-licenses", type=Path, required=True)
    args = parser.parse_args()
    if args.cmd == "collect":
        return collect()
    if args.cmd == "render":
        NOTICES.write_text(render(json.loads(args.python_licenses.read_text(encoding="utf-8"))), encoding="utf-8")
        print(f"zapisano {NOTICES}")
        return 0
    problems = check()
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
