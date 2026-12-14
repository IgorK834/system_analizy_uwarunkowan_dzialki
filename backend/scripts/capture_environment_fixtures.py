"""Zamraża rzeczywiste odpowiedzi usług BK-805 (hałas, geologia, jakość powietrza) do ``tests/fixtures/source_contracts``.

Uruchomienie (wymaga internetu; zapisuje obok kodu)::

    python backend/scripts/capture_environment_fixtures.py

* ``noise/`` — odpowiedź WFS Ekoportalu dla bbox działki w Krakowie (klasy hałasu dróg aglomeracji 55–74 dB); poligony są przycięte do okna
  600 m wokół działki, a cechy bez części w oknie usunięte (zachowana struktura GML, atrybuty i oś (northing, easting)), bo oryginał ma 2,4 MB;
* ``atlas/`` — odpowiedzi ``query`` warstw Atlasu geologiczno-inżynierskiego dla tej samej działki (geometrie przycięte do okna 600 m);
* ``gios/`` — lista stacji (``station/findAll``) i indeksy trzech najbliższych stacji.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.shared.safe_xml import fromstring_safe  # noqa: E402  (jedyna droga parsowania XML z sieci, #382)

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "source_contracts"
PARCEL = (567000.0, 244200.0, 567060.0, 244260.0)  # (E min, N min, E max, N max), EPSG:2180 — centrum Krakowa
WINDOW = box(PARCEL[0] - 300, PARCEL[1] - 300, PARCEL[2] + 300, PARCEL[3] + 300)
NOISE_URL = "https://iip.ekoportal.gov.pl/geoserver/ows"
ATLAS_URL = "https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/geoinz/geoinz_wfs/MapServer"
GIOS_URL = "https://api.gios.gov.pl/pjp-api/v1/rest"
GML = "http://www.opengis.net/gml/3.2"
ET.register_namespace("gml", GML)


def _ring_pairs(element: ET.Element) -> list[tuple[float, float]]:
    pos = next(element.iter(f"{{{GML}}}posList"))
    values = [float(v) for v in (pos.text or "").split()]
    return [(values[i + 1], values[i]) for i in range(0, len(values), 3)]  # (E, N) z trójek (northing, easting, z)


def clip_gml(xml: bytes) -> bytes:
    """Przycina poligony każdej cechy do okna; cechy bez części w oknie są usuwane (posList: northing easting z)."""
    for prefix, uri in re.findall(rb'xmlns:(\w+)="([^"]+)"', xml):
        ET.register_namespace(prefix.decode(), uri.decode())
    root = fromstring_safe(xml)
    for holder in list(root.iter("{http://www.opengis.net/wfs/2.0}member")):
        surface = next(holder.iter(f"{{{GML}}}MultiSurface"))
        pieces = []
        for polygon in surface.iter(f"{{{GML}}}Polygon"):
            exterior = _ring_pairs(next(polygon.iter(f"{{{GML}}}exterior")))
            holes = [_ring_pairs(i) for i in polygon.iter(f"{{{GML}}}interior")]
            shape = Polygon(exterior, holes).buffer(0).intersection(WINDOW)
            if not shape.is_empty:
                pieces.append(shape)
        clipped = unary_union(pieces) if pieces else Polygon()
        if clipped.is_empty:
            root.remove(holder)
            continue
        for child in list(surface):
            surface.remove(child)
        for geometry in (g for g in (clipped.geoms if hasattr(clipped, "geoms") else [clipped]) if isinstance(g, Polygon) and not g.is_empty):
            node = ET.SubElement(ET.SubElement(surface, f"{{{GML}}}surfaceMember"), f"{{{GML}}}Polygon")
            for tag, ring in [("exterior", geometry.exterior), *[("interior", r) for r in geometry.interiors]]:
                holder_ring = ET.SubElement(ET.SubElement(node, f"{{{GML}}}{tag}"), f"{{{GML}}}LinearRing")
                ET.SubElement(holder_ring, f"{{{GML}}}posList").text = " ".join(f"{y:.2f} {x:.2f} 0" for x, y in ring.coords)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def clip_rings(rings: list[list[list[float]]]) -> list[list[list[float]]]:
    out = []
    for ring in rings:
        clipped = Polygon(ring).buffer(0).intersection(WINDOW)
        for geometry in (clipped.geoms if hasattr(clipped, "geoms") else [clipped]):
            if isinstance(geometry, Polygon) and not geometry.is_empty:
                coords = [[round(x, 1), round(y, 1)] for x, y in geometry.exterior.coords]
                area = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(coords[:-1], coords[1:])) / 2.0
                out.append(coords if area < 0 else coords[::-1])  # zewnętrzny pierścień ESRI idzie zgodnie z ruchem wskazówek zegara
    return out


def main() -> None:
    client = httpx.Client(timeout=120.0, follow_redirects=False)
    (OUT / "noise").mkdir(parents=True, exist_ok=True)
    (OUT / "atlas").mkdir(parents=True, exist_ok=True)
    (OUT / "gios").mkdir(parents=True, exist_ok=True)
    bbox = f"{PARCEL[1]},{PARCEL[0]},{PARCEL[3]},{PARCEL[2]},urn:ogc:def:crs:EPSG::2180"
    for name, layer in (("agg_road_lden", "DF4_8_AggRoad2017Lden:PL_a_AggRoad2017_Lden_polygon"),):
        response = client.get(NOISE_URL, params={"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": layer, "bbox": bbox})
        response.raise_for_status()
        (OUT / "noise" / f"{name}.xml").write_bytes(clip_gml(response.content))
    ring = [[PARCEL[0], PARCEL[1]], [PARCEL[2], PARCEL[1]], [PARCEL[2], PARCEL[3]], [PARCEL[0], PARCEL[3]], [PARCEL[0], PARCEL[1]]]
    geometry = json.dumps({"rings": [ring[::-1]], "spatialReference": {"wkid": 2180}})
    for layer_id in (20, 6, 14, 17, 16, 19, 12):
        response = client.get(f"{ATLAS_URL}/{layer_id}/query", params={
            "geometry": geometry, "geometryType": "esriGeometryPolygon", "inSR": "2180", "outSR": "2180", "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*", "returnGeometry": "true", "geometryPrecision": "1", "f": "json"})
        response.raise_for_status()
        payload = response.json()
        for feature in payload.get("features", []):
            if "geometry" in feature:
                feature["geometry"]["rings"] = clip_rings(feature["geometry"]["rings"])
        (OUT / "atlas" / f"layer_{layer_id}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    stations = client.get(f"{GIOS_URL}/station/findAll", params={"size": "500", "page": "0"})
    stations.raise_for_status()
    (OUT / "gios" / "station_findAll.json").write_bytes(stations.content)
    rows = stations.json()["Lista stacji pomiarowych"]
    lat, lon = 50.0614, 19.9372  # Kraków, Rynek Główny
    nearest = sorted(rows, key=lambda r: (float(r["WGS84 φ N"]) - lat) ** 2 + ((float(r["WGS84 λ E"]) - lon) * 0.64) ** 2)[:3]
    for row in nearest:
        index = client.get(f"{GIOS_URL}/aqindex/getIndex/{row['Identyfikator stacji']}")
        index.raise_for_status()
        (OUT / "gios" / f"getIndex_{row['Identyfikator stacji']}.json").write_bytes(index.content)
    print("zapisano", sorted(p.relative_to(OUT).as_posix() for p in OUT.glob("*/*") if p.parent.name in {"noise", "atlas", "gios"}))


if __name__ == "__main__":
    sys.exit(main())
