"""Zamraża realne odpowiedzi usług NID (zabytki) jako fixtures kontraktowe (#314, ADR-063).

Uruchomienie (wymaga sieci, jednorazowo; fixtures są zatwierdzane w repozytorium)::

    python backend/scripts/capture_nid_heritage_fixtures.py

Skrypt odpytuje wyłącznie oficjalne publiczne usługi ``usluga.zabytek.gov.pl`` z jawnym ``User-Agent`` i bez omijania
zabezpieczeń. Zapisuje bajty odpowiedzi bez zmian: GetCapabilities czterech usług, wyjątek usługi WFS, odpowiedzi
GetFeatureInfo dla punktów próbkowania działek korpusu referencyjnego oraz przycięte odpowiedzi GetFeature WFS (pełna odpowiedź
ma 2 MB; zachowane są kompletne elementy ``featureMember`` bez zmian — sąsiedzi działek korpusu, jeden obiekt z łukiem, jeden punktowy i
liniowy). Manifest ``manifest.json`` niesie SHA-256 każdego pliku i opis przypadków.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

import httpx
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.modules.analysis.application.heritage import probe_points  # noqa: E402
from app.modules.analysis.domain.heritage import REGISTERS  # noqa: E402

OUT = ROOT / "tests" / "fixtures" / "source_contracts" / "nid_heritage"
CORPUS = ROOT / "tests" / "fixtures" / "reference_corpus" / "artifacts" / "parcels"
BASE = "https://usluga.zabytek.gov.pl"
UA = {"User-Agent": "dzialki-contract-capture/1.0 (fixtures for an open-data analysis tool)"}
PROBE_CASES = (
    "real-005-126105-9-0001-580-4",  # Kraków, Stare Miasto — obiekty KRZ i trafienia WMS
    "real-006-126105-9-0001-49-2",  # Kraków, mała działka w centrum
    "real-001-146510-8-0502-1-3",  # Warszawa — Pomnik Historii obejmuje 6% działki
    "real-017-281603-4-0001-496-5",  # warmińsko-mazurskie — daleko od wszystkich obiektów
)
KEEP_MHD = ("Kraków - historyczny", "Warszawa - historyczny", "Pszczyna", "Legnickie Pole", "Krzeszów", "Święta Lipka")
KEEP_WHD = ("Historyczne centrum Krakowa", "Historyczne centrum Warszawy", "Auschwitz", "Kościoły Pokoju", "Puszcza Białowieska")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def trim(xml: str, keep: tuple[str, ...], extra_geometry: tuple[str, ...]) -> tuple[str, int, int]:
    members = re.findall(r"<gml:featureMember>.*?</gml:featureMember>", xml, re.S)
    chosen = [m for m in members if any(k in (re.search(r"SITENAME>([^<]*)", m) or [None, ""])[1] for k in keep)]
    for tag in extra_geometry:
        for m in members:
            if tag in m and m not in chosen:
                chosen.append(m)
                break
    head = xml[: xml.index("<gml:featureMember>")]
    head = re.sub(r'numberOfFeatures="\d+"', f'numberOfFeatures="{len(chosen)}"', head)
    return head + "".join(chosen) + "</gmgml:FeatureCollection>", len(chosen), len(members)


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest: dict = {"captured_on": date.today().isoformat(), "base": BASE, "files": {}, "probes": [], "notes": []}

    def save(name: str, data: bytes, note: str) -> None:
        (OUT / name).write_bytes(data)
        manifest["files"][name] = {"sha256": sha(data), "bytes": len(data), "note": note}

    async with httpx.AsyncClient(headers=UA, timeout=120) as client:
        for spec in REGISTERS:
            kind = "WFS" if spec.method == "wfs_geometry" else "WMS"
            r = await client.get(f"{BASE}/{spec.service}/service.svc/get", params={"SERVICE": kind, "REQUEST": "GetCapabilities"})
            save(f"{spec.register_id}_getcapabilities.xml", r.content, f"GetCapabilities {kind} {spec.service}, HTTP {r.status_code}")
            if spec.method != "wfs_geometry":
                continue
            r = await client.get(
                f"{BASE}/{spec.service}/service.svc/get",
                params={"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": spec.layer},
            )
            full = r.text
            keep, extra = (KEEP_MHD, ("<gml:Point", "<gml:LineString", "<gml:Arc")) if spec.register_id == "monuments_of_history" else (KEEP_WHD, ("<gml:Point",))
            trimmed, kept, total = trim(full, keep, extra)
            save(f"{spec.register_id}_getfeature_trimmed.xml", trimmed.encode(), f"GetFeature WFS 2.0.0; {kept} z {total} obiektów warstwy (pełna odpowiedź {len(r.content)} B, SHA-256 {sha(r.content)}); bajty featureMember bez zmian")
            manifest["files"][f"{spec.register_id}_getfeature_trimmed.xml"]["full_response_sha256"] = sha(r.content)
        r = await client.get(
            f"{BASE}/INSPIRE_WFS_MHD/service.svc/get",
            params={"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": "gmgml:Monuments_of_History", "BBOX": "566567,243747,567567,244747,urn:ogc:def:crs:EPSG::2180"},
        )
        save("wfs_bbox_urn_exception.xml", r.content, f"Realny ExceptionReport (HTTP {r.status_code}) dla BBOX z URN CRS — usługa nie obsługuje filtra przestrzennego")
        bodies: dict[str, str] = {}
        for case in PROBE_CASES:
            parcel = shape(json.loads((CORPUS / f"{case}.geojson").read_text())["geometry"])
            points = probe_points(parcel, 12)
            entry = {"case": case, "points": [[round(x, 3), round(y, 3)] for x, y in points], "responses": []}
            for spec in REGISTERS:
                if spec.method != "wms_point_probe":
                    continue
                for x, y in points:
                    half = 10.0
                    params = {
                        "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetFeatureInfo", "LAYERS": spec.layer, "QUERY_LAYERS": spec.layer,
                        "STYLES": "", "CRS": "EPSG:2180", "BBOX": f"{y - half:.3f},{x - half:.3f},{y + half:.3f},{x + half:.3f}",
                        "WIDTH": 20, "HEIGHT": 20, "I": 10, "J": 10, "INFO_FORMAT": "text/xml", "FEATURE_COUNT": 20,
                    }
                    r = await client.get(f"{BASE}/{spec.service}/service.svc/get", params=params)
                    digest = sha(r.content)[:12]
                    name = f"gfi_{spec.register_id}_{digest}.xml"
                    if name not in manifest["files"]:
                        save(name, r.content, f"GetFeatureInfo {spec.service}, HTTP {r.status_code}")
                    bodies[name] = r.text
                    entry["responses"].append({"register": spec.register_id, "bbox": params["BBOX"], "file": name, "status": r.status_code})
            manifest["probes"].append(entry)
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"zapisano {len(manifest['files'])} plików w {OUT}")


if __name__ == "__main__":
    asyncio.run(main())
