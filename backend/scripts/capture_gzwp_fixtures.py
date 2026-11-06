"""Zamraża rzeczywiste odpowiedzi usługi WFS GZWP (PIG-PIB) do ``tests/fixtures/source_contracts/gzwp/`` (BK-805, hydrogeologia).

Zapisuje GetCapabilities, DescribeFeatureType trzech warstw i odpowiedzi GetFeature z ``bbox`` 60 × 60 m wokół punktów
korpusu referencyjnego (Pisz — przecina GZWP udokumentowany i nieudokumentowany, Warszawa — nieudokumentowany, Kraków —
brak przecięcia). Skrypt wymaga internetu i jest uruchamiany ręcznie, nie w CI::

    python backend/scripts/capture_gzwp_fixtures.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

BASE = "https://cbdgmapa.pgi.gov.pl/arcgis/services/hydrogeologia/gzwp/MapServer/WFSServer"
OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "source_contracts" / "gzwp"
LAYERS = ("GZWP_udokumentowane", "GZWP_nieudokumentowane", "LZWP")
# (northing, easting) EPSG:2180 — urn:ogc:def:crs:EPSG::2180 ma kolejność osi (northing, easting), także w bbox.
POINTS = {"pisz": (643756, 685851), "warszawa": (486757, 637382), "krakow": (244246, 567045)}
HALF = 30


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    meta: dict[str, object] = {"captured_at": datetime.now(timezone.utc).isoformat(), "base": BASE, "files": {}}
    jobs: dict[str, str] = {"capabilities_wfs.xml": f"{BASE}?service=WFS&request=GetCapabilities&version=2.0.0"}
    for layer in LAYERS:
        jobs[f"describe_{layer}.xsd"] = (
            f"{BASE}?service=WFS&version=2.0.0&request=DescribeFeatureType&typeNames=hydrogeologia_gzwp:{layer}"
        )
        for city, (north, east) in POINTS.items():
            bbox = f"{north - HALF},{east - HALF},{north + HALF},{east + HALF},urn:ogc:def:crs:EPSG::2180"
            jobs[f"getfeature_{city}_{layer}.xml"] = (
                f"{BASE}?service=WFS&version=2.0.0&request=GetFeature&typeNames=hydrogeologia_gzwp:{layer}"
                f"&srsName=urn:ogc:def:crs:EPSG::2180&bbox={bbox}"
            )
    with httpx.Client(timeout=90.0, follow_redirects=False) as client:
        for name, url in jobs.items():
            response = client.get(url)
            response.raise_for_status()
            (OUT / name).write_bytes(response.content)
            files = meta["files"]
            assert isinstance(files, dict)
            files[name] = {"url": url, "sha256": hashlib.sha256(response.content).hexdigest(), "bytes": len(response.content)}
            print(f"{name}: {response.status_code} {len(response.content)} B")
    (OUT / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
