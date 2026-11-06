"""Zamraża rzeczywiste odpowiedzi usługi RCN (WFS GUGiK) do ``tests/fixtures/source_contracts/rcn/`` (BK-802).

Zapisuje GetCapabilities, DescribeFeatureType czterech warstw, odpowiedzi ``resultType=hits`` (powiat z danymi i kod
bez danych) oraz próbki GetFeature dla gruntu niezabudowanego, lokali i budynków w okolicy Krakowa. Z próbek usuwane są
atrybuty osobowe i opisowe (twórca dokumentu, numer dokumentu, strony transakcji, opisy, adresy) — fixtures nie
przechowują danych osobowych; ``metadata.json`` zawiera adresy żądań, czas pobrania i SHA-256 odpowiedzi przed
czyszczeniem. Skrypt wymaga internetu i jest uruchamiany ręcznie, nie w CI::

    python backend/scripts/capture_rcn_fixtures.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import httpx

BASE = "https://mapy.geoportal.gov.pl/wss/service/rcn"
OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "source_contracts" / "rcn"
SRS = "urn:ogc:def:crs:EPSG::2180"
# Punkt w Krakowie (EPSG:2180: northing, easting) — jak w korpusie testów rynku.
NORTH, EAST = 241500, 568000
PERSONAL = (
    "TRAN_SPRZEDAJACY", "TRAN_KUPUJACY", "DOK_OZNACZENIE", "DOK_TWORCA", "NIER_OPIS", "DZI_ADRES", "DZI_INFO",
    "LOK_ADRES", "LOK_INFO", "BUD_ADRES", "BUD_INFO", "TRAN_OZNACZENIE_TRANS",
)


def _filter(kind: str, radius: int, since: str | None, north: int = NORTH, east: int = EAST) -> str:
    date_clause = (
        ""
        if since is None
        else f"<fes:PropertyIsGreaterThanOrEqualTo><fes:ValueReference>DOK_DATA</fes:ValueReference><fes:Literal>{since}</fes:Literal>"
        "</fes:PropertyIsGreaterThanOrEqualTo>"
    )
    xml = (
        '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0" xmlns:gml="http://www.opengis.net/gml/3.2"><fes:And>'
        f'<fes:BBOX><fes:ValueReference>GEOMETRIA</fes:ValueReference><gml:Envelope srsName="{SRS}">'
        f"<gml:lowerCorner>{north - radius} {east - radius}</gml:lowerCorner>"
        f"<gml:upperCorner>{north + radius} {east + radius}</gml:upperCorner></gml:Envelope></fes:BBOX>"
        f"{date_clause}<fes:PropertyIsEqualTo><fes:ValueReference>NIER_RODZAJ</fes:ValueReference>"
        f"<fes:Literal>{kind}</fes:Literal></fes:PropertyIsEqualTo></fes:And></fes:Filter>"
    )
    return quote(xml, safe="")


def _teryt_filter(code: str) -> str:
    xml = (
        '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0"><fes:PropertyIsEqualTo><fes:ValueReference>TERYT'
        f"</fes:ValueReference><fes:Literal>{code}</fes:Literal></fes:PropertyIsEqualTo></fes:Filter>"
    )
    return quote(xml, safe="")


def _strip_personal(xml: str) -> str:
    for name in PERSONAL:
        xml = re.sub(rf"\s*<ms:{name}[^>]*>.*?</ms:{name}>|\s*<ms:{name}[^>]*/>", "", xml, flags=re.S)
    return xml


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    meta: dict[str, object] = {"captured_at": datetime.now(timezone.utc).isoformat(), "base": BASE, "files": {}}
    jobs: dict[str, tuple[str, bool]] = {
        "capabilities_wfs.xml": (f"{BASE}?service=WFS&request=GetCapabilities&version=2.0.0", False),
        **{
            f"describe_{layer}.xsd": (
                f"{BASE}?service=WFS&version=2.0.0&request=DescribeFeatureType&typeNames=ms:{layer}", False
            )
            for layer in ("dzialki", "budynki", "lokale", "powiaty")
        },
        "hits_teryt_1261_krakow.xml": (
            f"{BASE}?service=WFS&version=2.0.0&request=GetFeature&typeNames=ms:dzialki&resultType=hits&FILTER={_teryt_filter('1261')}",
            False,
        ),
        "hits_teryt_9999_none.xml": (
            f"{BASE}?service=WFS&version=2.0.0&request=GetFeature&typeNames=ms:dzialki&resultType=hits&FILTER={_teryt_filter('9999')}",
            False,
        ),
        "getfeature_dzialki_land_unbuilt_krakow.xml": (
            f"{BASE}?service=WFS&version=2.0.0&request=GetFeature&typeNames=ms:dzialki&count=100&srsName={SRS}&sortBy=gid"
            f"&FILTER={_filter('nieruchomoscGruntowaNiezabudowana', 1500, '2023-11-01')}",
            True,
        ),
        # Legnica (powiat 0262): powierzchnie w m², nie w ha — dowód, że jednostka RCN zależy od źródła powiatowego.
        "getfeature_dzialki_land_unbuilt_legnica.xml": (
            f"{BASE}?service=WFS&version=2.0.0&request=GetFeature&typeNames=ms:dzialki&count=100&srsName={SRS}&sortBy=gid"
            f"&FILTER={_filter('nieruchomoscGruntowaNiezabudowana', 1000, '2024-11-05', 374969, 301815)}",
            True,
        ),
        "getfeature_lokale_krakow.xml": (
            f"{BASE}?service=WFS&version=2.0.0&request=GetFeature&typeNames=ms:lokale&count=100&srsName={SRS}&sortBy=gid"
            f"&FILTER={_filter('nieruchomoscLokalowa', 700, '2024-11-01')}",
            True,
        ),
        "getfeature_budynki_krakow.xml": (
            f"{BASE}?service=WFS&version=2.0.0&request=GetFeature&typeNames=ms:budynki&count=100&srsName={SRS}&sortBy=gid"
            f"&FILTER={_filter('nieruchomoscBudynkowa', 4000, None, 242000, 569000)}",
            True,
        ),
    }
    with httpx.Client(timeout=60.0, follow_redirects=False) as client:
        for name, (url, strip) in jobs.items():
            response = client.get(url)
            response.raise_for_status()
            text = response.text
            digest = hashlib.sha256(response.content).hexdigest()
            (OUT / name).write_text(_strip_personal(text) if strip else text, encoding="utf-8")
            files = meta["files"]
            assert isinstance(files, dict)
            files[name] = {"url": url.split("&FILTER=")[0] + ("&FILTER=…" if "&FILTER=" in url else ""), "sha256_raw": digest,
                           "bytes_raw": len(response.content), "personal_attributes_removed": strip}
            print(f"{name}: {response.status_code} {len(response.content)} B")
    (OUT / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
