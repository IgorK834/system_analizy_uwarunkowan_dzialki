"""Buduje migawkę rejestru uzdrowisk i obszarów ochrony uzdrowiskowej Ministra Zdrowia (#322, ADR-069).

Użycie (bez sieci; pliki .xlsx pobrano ze strony Ministerstwa Zdrowia, patrz katalog źródeł ``mz_spa_register``)::

    python scripts/build_spa_register.py REJESTR_UZDROWISK.xlsx REJESTR_OBSZAROW_OCHRONY.xlsx app/data/spa_register.json 2026-12-17

Rejestr jest wykazem **gmin** (bez granic stref A, B, C): każdy wpis jest przypisany do gminy kodem TERYT (6 cyfr: województwo, powiat,
gmina) rozstrzygniętym po nazwie, województwie i rodzaju gminy z ``app/data/commune_boundaries.geojson`` (PRG). Niejednoznaczne albo
nierozstrzygnięte przypisanie przerywa budowanie — migawka nie zgaduje. Tylko biblioteka standardowa.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from datetime import date
from pathlib import Path

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
VOIVODESHIPS = {
    "dolnośląskie": "02", "kujawsko-pomorskie": "04", "lubelskie": "06", "lubuskie": "08", "łódzkie": "10", "małopolskie": "12",
    "mazowieckie": "14", "opolskie": "16", "podkarpackie": "18", "podlaskie": "20", "pomorskie": "22", "śląskie": "24",
    "świętokrzyskie": "26", "warmińsko-mazurskie": "28", "wielkopolskie": "30", "zachodniopomorskie": "32",
}
COMMUNE_TYPES = {
    "gmina miejska": "1", "miejska": "1", "gmina wiejska": "2", "wiejska": "2", "gmina miejsko-wiejska": "3", "miejsko-wiejska": "3",
}
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.shared.safe_xml import fromstring_safe  # noqa: E402  (jedyna droga parsowania XML, #382)


def read_rows(path: Path) -> list[dict[str, str]]:
    archive = zipfile.ZipFile(path)
    shared = [
        "".join(t.text or "" for t in si.iter("{%s}t" % NS["m"]))
        for si in fromstring_safe(archive.read("xl/sharedStrings.xml")).findall("m:si", NS)
    ]
    rows: list[dict[str, str]] = []
    for row in fromstring_safe(archive.read("xl/worksheets/sheet1.xml")).iter("{%s}row" % NS["m"]):
        cells: dict[str, str] = {}
        for cell in row.findall("m:c", NS):
            value = cell.find("m:v", NS)
            if value is None:
                continue
            column = re.match(r"[A-Z]+", cell.get("r", "")).group(0)  # type: ignore[union-attr]
            cells[column] = shared[int(value.text or "0")] if cell.get("t") == "s" else (value.text or "")
        if cells:
            rows.append(cells)
    return rows


def number(raw: str) -> float | None:
    try:
        return float(raw.replace(",", ".").strip())
    except ValueError:
        return None


def parse_zones(text: str) -> tuple[list[dict[str, object]], float | None]:
    zones: list[dict[str, object]] = []
    total: float | None = None
    for line in re.split(r"[\r\n]+", text):
        match = re.match(r"^\s*(powierzchnia[^-–]*)[-–]\s*([\d.,]+)", line, re.IGNORECASE)
        if match:
            total = number(match.group(2))
            continue
        match = re.match(r"^\s*([A-Za-zŻż0-9-]+)\s*[-–]\s*([\d.,]+)\s*$", line)
        if match and number(match.group(2)) is not None:
            zones.append({"zone": match.group(1), "ha": number(match.group(2))})
    return zones, total


def clean(value: str | None) -> str | None:
    text = " ".join((value or "").split())
    return text or None


def build(uzdrowiska: Path, obszary: Path, output: Path, as_of: date) -> None:
    communes: dict[tuple[str, str], list[str]] = {}
    geojson = json.loads((ROOT / "app/data/commune_boundaries.geojson").read_text(encoding="utf-8"))
    for feature in geojson["features"]:
        props = feature["properties"]
        communes.setdefault((props["teryt"][:2], props["nazwa"]), []).append(props["teryt"])

    def resolve(name: str, voivodeship: str, commune_type: str) -> str:
        found = [code for code in communes.get((VOIVODESHIPS[voivodeship], name), []) if code[6] == COMMUNE_TYPES[commune_type]]
        if len(found) != 1:
            raise SystemExit(f"Nie rozstrzygnięto gminy {name!r} ({voivodeship}, {commune_type}): {found}")
        return found[0][:6]

    entries: list[dict[str, object]] = []
    for kind, path in (("spa", uzdrowiska), ("spa_protection_area", obszary)):
        last: dict[str, object] | None = None
        for row in read_rows(path):
            if "A" in row and row["A"].rstrip(".").isdigit():
                zones, total = parse_zones(row.get("J", ""))
                commune = row["C"].strip()
                entry: dict[str, object] = {
                    "kind": kind, "name": row["B"].strip(), "commune_name": commune, "county": clean(row.get("E")),
                    "voivodeship": row["F"].strip(), "commune_teryt6": [resolve(commune, row["F"].strip(), row["D"].strip())],
                    "legal_basis": clean(row.get("G")), "zones_ha": zones, "total_ha": total,
                }
                if not any(e["kind"] == kind and e["name"] == entry["name"] and e["commune_teryt6"] == entry["commune_teryt6"] for e in entries):
                    entries.append(entry)
                    last = entry
                else:
                    last = None
            elif last is not None and set(row) == {"D"}:
                # Wiersz kontynuacji: ta sama pozycja rejestru obejmuje także drugą gminę o tej samej nazwie (np. Ustka, Lidzbark Warmiński).
                extra = resolve(str(last["commune_name"]), str(last["voivodeship"]), row["D"].strip())
                if extra not in last["commune_teryt6"]:  # type: ignore[operator]
                    last["commune_teryt6"].append(extra)  # type: ignore[union-attr]
    payload = {
        "register": "Rejestr uzdrowisk i obszarów ochrony uzdrowiskowej wraz z kierunkami leczniczymi (Minister Zdrowia)",
        "register_page": "https://www.gov.pl/web/zdrowie/rejestr-uzdrowisk-i-obszarow-ochrony-uzdrowiskowej-wraz-z-kierunkami-leczniczymi",
        "register_version": "17.0",
        "data_as_of": as_of.isoformat(),
        "retrieved_on": "2026-12-22",
        "files": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (uzdrowiska, obszary)
        },
        "zones_located": False,
        "note": "Rejestr wskazuje gminy; granice stref A, B i C nie są jego częścią (są w rozporządzeniach Rady Ministrów).",
        "entries": entries,
    }
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    build(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), date.fromisoformat(sys.argv[4]))
