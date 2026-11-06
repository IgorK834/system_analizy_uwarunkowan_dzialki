"""Buduje fixtures klas sieci BDOT10k (``OT_SKRP_L`` i ``OT_OIKM_P``, BK-803) z prawdziwej paczki powiatowej.

Uruchomienie (po ręcznym pobraniu paczki powiatu, np. importem BDOT10k)::

    python backend/scripts/build_bdot_network_fixtures.py --full 1261_GML.zip --mini backend/tests/fixtures/bdot10k/1261/1261_GML.zip

Zachowuje cechy w ich oryginalnej postaci XML (bez zmiany geometrii i atrybutów) — wybiera te, których obwiednia przecina obwiednię osi
jezdni z wycinka testowego (``--mini``) powiększoną o margines. Wynik trafia do ``tests/fixtures/source_contracts/bdot10k_network/<powiat>/``
razem z manifestem (SHA-256 plików i liczności). Nazwa przystanku (``nazwa``) jest w oryginalnym XML-u, ale importer jej nie czyta.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

GML = "http://www.opengis.net/gml/3.2"
OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "source_contracts" / "bdot10k_network"


def _find(archive: zipfile.ZipFile, layer: str) -> str:
    return next(name for name in archive.namelist() if name.endswith(f"__{layer}.xml"))


def _bounds(root: ET.Element) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for pos in root.iter(f"{{{GML}}}posList"):
        values = [float(v) for v in (pos.text or "").split()]
        xs += values[0::2]
        ys += values[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def _feature_bounds(feature: ET.Element) -> tuple[float, float, float, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for node in feature.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag in {"posList", "pos"} and node.text:
            values = [float(v) for v in node.text.split()]
            xs += values[0::2]
            ys += values[1::2]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", type=Path, required=True)
    parser.add_argument("--mini", type=Path, required=True)
    parser.add_argument("--margin", type=float, default=400.0)
    args = parser.parse_args()
    teryt = re.search(r"(\d{4})_GML", args.full.name).group(1)  # type: ignore[union-attr]
    with zipfile.ZipFile(args.mini) as mini:
        min_x, min_y, max_x, max_y = _bounds(ET.fromstring(mini.read(_find(mini, "OT_SKJZ_L"))))
    window = (min_x - args.margin, min_y - args.margin, max_x + args.margin, max_y + args.margin)
    target = OUT / teryt
    target.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {"teryt_powiat": teryt, "window_epsg2180": window, "source_package": args.full.name, "classes": {}}
    with zipfile.ZipFile(args.full) as full:
        for layer in ("OT_SKRP_L", "OT_OIKM_P"):
            raw = full.read(_find(full, layer))
            for prefix, uri in re.findall(rb'xmlns:(\w+)="([^"]+)"', raw[:4000]):
                ET.register_namespace(prefix.decode(), uri.decode())
            root = ET.fromstring(raw)
            members = [m for m in root if m.tag.endswith("featureMember")]
            kept = 0
            for member in members:
                box = _feature_bounds(member)
                if box and box[2] >= window[0] and box[0] <= window[2] and box[3] >= window[1] and box[1] <= window[3]:
                    kept += 1
                else:
                    root.remove(member)
            data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            (target / f"{layer}.xml").write_bytes(data)
            manifest["classes"][layer] = {"features": kept, "of": len(members), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}  # type: ignore[index]
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(manifest["classes"], ensure_ascii=False))


if __name__ == "__main__":
    main()
