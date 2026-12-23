#!/usr/bin/env python3
"""Dobór działek rozszerzenia korpusu referencyjnego (AU-608) według ``docs/evaluation/corpus_selection_protocol.md``.

Punkty są losowane z jawnym ziarnem, działki pochodzą z ULDK. Kryteria slotów są geometryczne albo warstwowe
(wielokąty urzędowe ISOK/GDOŚ) i nie zależą od wyniku aplikacji. Każde odrzucenie trafia do logu z powodem.

Uruchomienie (sieć): ``python backend/scripts/sample_reference_corpus.py --work /ścieżka/robocza``.
Wynik: ``<work>/selection.json`` i ``selection_log.json`` (ten drugi jest kopiowany do korpusu).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import reference_corpus_sources as sources  # noqa: E402
from pyproj import Transformer  # noqa: E402
from shapely import wkt  # noqa: E402
from shapely.geometry import Point, shape  # noqa: E402
from shapely.geometry.base import BaseGeometry  # noqa: E402
from shapely.ops import transform, unary_union  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent
COMMUNES = BACKEND / "app/data/commune_boundaries.geojson"
CORPUS = BACKEND / "tests/fixtures/reference_corpus/manifest.json"
SEED = 20261222
MIN_VERTICES = 100
MIN_AREA_SQM = 200_000.0
ATTEMPTS = {"A": 20, "B": 150, "C": 40}

# (TERYT, gmina, województwo, kryterium B, warstwa C); kolejność jak w protokole.
MUNICIPALITIES = (
    ("1418013", "Góra Kalwaria", "mazowieckie", None, "isok"),
    ("3064011", "Poznań", "wielkopolskie", "vertices", "isok"),
    ("2061011", "Białystok", "podlaskie", "area", "isok"),
    ("3262011", "Szczecin", "zachodniopomorskie", "vertices", "isok"),
    ("1611012", "Izbicko", "opolskie", "area", "gdos"),
    ("2211011", "Hel", "pomorskie", "vertices", "gdos"),
    ("1432022", "Izabelin", "mazowieckie", "area", "gdos"),
    ("0264011", "Wrocław", "dolnośląskie", "vertices", "isok"),
    ("2005022", "Białowieża", "podlaskie", "area", "gdos"),
    ("0614043", "Kazimierz Dolny", "lubelskie", "vertices", "isok"),
    ("1801052", "Lutowiska", "podkarpackie", "area", "gdos"),
)
AUDIT_PARCELS = ("141801_4.0701.23/7", "141801_4.0701.23/8")
GDOS_LAYERS = (
    "GDOS:ParkiNarodowe", "GDOS:Rezerwaty", "GDOS:ObszarySpecjalnejOchrony", "GDOS:SpecjalneObszaryOchrony",
    "GDOS:ParkiKrajobrazowe", "GDOS:ObszaryChronionegoKrajobrazu",
)


def commune_geometry(teryt: str) -> BaseGeometry:
    collection = json.loads(COMMUNES.read_text(encoding="utf-8"))
    feature = next(f for f in collection["features"] if f["properties"]["teryt"] == teryt)
    to_2180 = Transformer.from_crs(4326, 2180, always_xy=True).transform
    return transform(to_2180, shape(feature["geometry"]))


def random_points(area: BaseGeometry, seed: str, count: int):
    rng = random.Random(seed)
    min_x, min_y, max_x, max_y = area.bounds
    produced = 0
    for _ in range(count * 1000):
        point = Point(rng.uniform(min_x, max_x), rng.uniform(min_y, max_y))
        if area.contains(point):
            yield point
            produced += 1
            if produced == count:
                return


def uldk(cache: Path, **params: str) -> tuple[str, str, dict] | None:
    meta, data = sources.fetch(cache, sources.ULDK_URL, {**params, "result": "id,geom_wkt,teryt"})
    if meta["status"] != 200:
        raise RuntimeError(f"ULDK HTTP {meta['status']}: {meta['url']}")
    lines = data.decode("utf-8-sig").strip().splitlines()
    if not lines or lines[0].split()[0] != "0" or len(lines) < 2:
        return None
    identifier, geometry, *_ = lines[1].split("|")
    return identifier.strip(), geometry.split(";", 1)[-1].strip(), meta


def vertex_count(geometry: BaseGeometry) -> int:
    polygons = getattr(geometry, "geoms", [geometry])
    return sum(
        len(ring.coords) - 1 for polygon in polygons for ring in (polygon.exterior, *polygon.interiors)
    )


def layer_area(cache: Path, kind: str, commune: BaseGeometry) -> BaseGeometry:
    bbox = ",".join(f"{value:.0f}" for value in commune.bounds) + ",EPSG:2180"
    layers = ("nz-core:HazardArea",) if kind == "isok" else GDOS_LAYERS
    parts = []
    for layer in layers:
        params = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": layer, "bbox": bbox}
        if kind == "isok":
            params["srsName"] = "urn:ogc:def:crs:EPSG::2180"
        meta, data = sources.fetch(cache, sources.ISOK_URL if kind == "isok" else sources.GDOS_URL, params,
                                   timeout=400)
        if meta["status"] != 200:
            raise RuntimeError(f"{kind} {layer}: HTTP {meta['status']}")
        features, _ = sources.wfs_features(data)
        for _, element in features:
            geometry = sources.parse_geometry(element)
            if geometry is not None:
                clipped = geometry.intersection(commune)
                if clipped.area > 0:
                    parts.append(clipped)
    return unary_union(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    cache = args.work / "http"
    taken = {case["parcel_identifier"] for case in json.loads(CORPUS.read_text("utf-8"))["cases"]}
    chosen: list[dict] = []
    log: list[dict] = []

    def accept(identifier: str, geometry_wkt: str, meta: dict, row: tuple, slot: str) -> None:
        taken.add(identifier)
        chosen.append({"parcel_identifier": identifier, "wkt": geometry_wkt, "teryt_commune": row[0],
                       "municipality": row[1], "voivodeship": row[2], "slot": slot, "uldk": meta})

    for row in MUNICIPALITIES:
        teryt, name, _, b_rule, layer = row
        commune = commune_geometry(teryt)
        slots = ["A", "C"] if b_rule is None else ["A", "B", "C"]
        if b_rule is None:
            for identifier in AUDIT_PARCELS:
                found = uldk(cache, request="GetParcelById", id=identifier)
                if found is None:
                    log.append({"municipality": name, "slot": "audit", "parcel_identifier": identifier,
                                "reason": "brak wyniku ULDK"})
                    continue
                accept(found[0], found[1], found[2], row, "audit")
        for slot in slots:
            area = commune
            if slot == "C":
                try:
                    area = layer_area(cache, layer, commune)
                except (RuntimeError, ValueError) as error:
                    log.append({"municipality": name, "slot": slot, "reason": f"warstwa {layer} niedostępna: {error}"})
                    continue
                if area.is_empty:
                    log.append({"municipality": name, "slot": slot,
                                "reason": f"brak wielokątów warstwy {layer} w granicy gminy"})
                    continue
            filled = False
            for attempt, point in enumerate(random_points(area, f"{SEED}:{teryt}:{slot}", ATTEMPTS[slot]), 1):
                entry = {"municipality": name, "slot": slot, "attempt": attempt,
                         "point_2180": [round(point.x, 2), round(point.y, 2)]}
                found = uldk(cache, request="GetParcelByXY", xy=f"{point.x:.2f},{point.y:.2f},2180")
                if found is None:
                    log.append({**entry, "reason": "brak wyniku ULDK"})
                    continue
                identifier, geometry_wkt, meta = found
                entry["parcel_identifier"] = identifier
                geometry = wkt.loads(geometry_wkt)
                if not identifier.startswith(teryt[:6] + "_"):
                    reason = "działka innej gminy"
                elif identifier in taken:
                    reason = "duplikat"
                elif not geometry.is_valid or geometry.geom_type not in {"Polygon", "MultiPolygon"}:
                    reason = "geometria niepoprawna"
                elif slot == "B" and b_rule == "vertices" and vertex_count(geometry) < MIN_VERTICES:
                    reason = f"mniej niż {MIN_VERTICES} wierzchołków ({vertex_count(geometry)})"
                elif slot == "B" and b_rule == "area" and geometry.area <= MIN_AREA_SQM:
                    reason = f"powierzchnia nie przekracza 20 ha ({geometry.area / 10_000:.2f} ha)"
                else:
                    accept(identifier, geometry_wkt, meta, row, slot)
                    filled = True
                    break
                log.append({**entry, "reason": reason})
            if not filled:
                log.append({"municipality": name, "slot": slot, "reason": "slot niewypełniony w limicie prób"})
        print(name, [c["slot"] + " " + c["parcel_identifier"] for c in chosen if c["municipality"] == name], flush=True)

    args.work.mkdir(parents=True, exist_ok=True)
    (args.work / "selection.json").write_text(json.dumps(chosen, ensure_ascii=False, indent=1))
    (args.work / "selection_log.json").write_text(
        json.dumps({"seed": SEED, "protocol": "docs/evaluation/corpus_selection_protocol.md", "rejected": log},
                   ensure_ascii=False, indent=1) + "\n")
    print(len(chosen), "działek;", len(log), "odrzuceń")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
