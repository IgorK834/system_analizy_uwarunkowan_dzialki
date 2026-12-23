#!/usr/bin/env python3
"""Zamraża urzędowe odpowiedzi dla działek rozszerzenia korpusu (AU-608).

Wejście: ``<work>/selection.json`` z ``sample_reference_corpus.py``. Wyjście: ``<work>/excerpts/<case_id>.json`` —
dla każdego źródła lista żądań (URL, czas, HTTP, SHA-256 i rozmiar pełnej odpowiedzi) oraz **wycinek** obiektów:
geometrie przycięte do obwiedni działki powiększonej o 50 m (współrzędne w EPSG:2180, bez zmiany wartości wewnątrz
okna). Pełne odpowiedzi (ISOK bywa 26 MB na zapytanie) zostają w ``<work>/http`` i nie trafiają do repozytorium.
Nieudane żądanie jest zapisane jako nieudane; nie staje się pustą listą obiektów.

Uruchomienie (sieć): ``python backend/scripts/capture_reference_corpus_extension.py --work /ścieżka/robocza``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import reference_corpus_sources as sources  # noqa: E402
from shapely import wkt  # noqa: E402
from shapely.geometry import Point, box, mapping  # noqa: E402
from shapely.geometry.base import BaseGeometry  # noqa: E402

CLIP_MARGIN_M = 50.0
POG_TYPES = ("AktPlanowaniaPrzestrzennego", "StrefaPlanistyczna", "ObszarUzupelnieniaZabudowy")
GDOS_LAYERS = {
    "GDOS:ParkiNarodowe": "park_narodowy",
    "GDOS:Rezerwaty": "rezerwat_przyrody",
    "GDOS:ObszarySpecjalnejOchrony": "natura2000",
    "GDOS:SpecjalneObszaryOchrony": "natura2000",
    "GDOS:ParkiKrajobrazowe": "park_krajobrazowy",
    "GDOS:ObszaryChronionegoKrajobrazu": "obszar_chronionego_krajobrazu",
    "GDOS:UzytkiEkologiczne": "uzytek_ekologiczny",
    "GDOS:ZespolyPrzyrodniczoKrajobrazowe": "zespol_przyrodniczo_krajobrazowy",
    "GDOS:StanowiskaDokumentacyjne": "stanowisko_dokumentacyjne",
    "GDOS:PomnikiPrzyrodyPowierzchniowe": "pomnik_przyrody",
    "GDOS:PomnikiPrzyrodyPunktowe": "pomnik_przyrody",
}


def _request(meta: dict) -> dict:
    return {key: meta[key] for key in ("url", "status", "captured_at", "sha256", "bytes")}


def _clip(geometry: BaseGeometry | None, window: BaseGeometry) -> dict | None:
    if geometry is None:
        return None
    clipped = geometry.intersection(window)
    return None if clipped.is_empty else mapping(clipped)


def _properties(element, wanted: tuple[str, ...]) -> dict:
    """Wybrane pola obiektu: tekst elementu, a dla słowników także ``xlink:href``/``title``."""
    found: dict = {}
    for node in element.iter():
        name = sources.local(node.tag)
        if name not in wanted:
            continue
        attributes = {sources.local(key): value for key, value in node.attrib.items()}
        if "href" in attributes:
            found.setdefault(name, attributes["href"])
        elif node.text and node.text.strip():
            found.setdefault(name, node.text.strip())
    return found


def capture_pog(cache: Path, parcel: BaseGeometry, window: BaseGeometry) -> dict:
    min_x, min_y, max_x, max_y = parcel.buffer(1.0).bounds
    result: dict = {"requests": [], "status": "ok", "features": {name: [] for name in POG_TYPES}}
    for feature_type in POG_TYPES:
        start = 0
        while True:
            meta, data = sources.fetch(cache, sources.RU_POG_WFS, {
                "service": "WFS", "version": "2.0.0", "request": "GetFeature",
                "typeNames": f"app-pog:{feature_type}", "startIndex": str(start),
                "bbox": f"{min_y:.3f},{min_x:.3f},{max_y:.3f},{max_x:.3f},urn:ogc:def:crs:EPSG::2180",
            })
            result["requests"].append({**_request(meta), "type": feature_type})
            if meta["status"] != 200:
                result["status"] = "failed"
                break
            try:
                features, matched = sources.wfs_features(data)
                for _, element in features:
                    result["features"][feature_type].append({
                        "id": element.get("{http://www.opengis.net/gml/3.2}id"),
                        **_properties(element, ("symbol", "oznaczenie", "lokalnyId", "wersjaId", "status", "plan",
                                                "tytul", "obowiazujeOd", "przestrzenNazw")),
                        "geometry": _clip(sources.parse_geometry(element), window),
                    })
            except (ValueError, SyntaxError) as error:
                result["status"] = "failed"
                result["error"] = f"{feature_type}: {error}"
                break
            start += len(features)
            if not features or matched is None or start >= matched:
                break
    return result


def capture_isok(cache: Path, parcel: BaseGeometry, window: BaseGeometry) -> dict:
    min_x, min_y, max_x, max_y = window.bounds
    meta, data = sources.fetch(cache, sources.ISOK_URL, {
        "service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": "nz-core:HazardArea",
        "srsName": "urn:ogc:def:crs:EPSG::2180",
        "bbox": f"{min_x:.3f},{min_y:.3f},{max_x:.3f},{max_y:.3f},EPSG:2180",
    }, retries=5, timeout=400)
    result: dict = {"requests": [_request(meta)], "status": "ok", "features": []}
    if meta["status"] != 200:
        return {**result, "status": "failed", "error": f"HTTP {meta['status']}"}
    try:
        features, matched = sources.wfs_features(data)
        if matched is not None and matched > len(features):
            raise ValueError(f"odpowiedź niepełna: {len(features)} z {matched}")
        for _, element in features:
            clipped = _clip(sources.parse_geometry(element), window)
            if clipped is None:
                continue
            result["features"].append({
                "id": element.get("{http://www.opengis.net/gml/3.2}id"),
                **_properties(element, ("qualitativeLikelihood", "returnPeriod")),
                "geometry": clipped,
            })
    except (ValueError, SyntaxError) as error:
        return {**result, "status": "failed", "error": str(error)}
    return result


def capture_gdos(cache: Path, parcel: BaseGeometry, window: BaseGeometry) -> dict:
    min_x, min_y, max_x, max_y = window.bounds
    result: dict = {"requests": [], "status": "ok", "failed_layers": [], "features": []}
    for layer, kind in GDOS_LAYERS.items():
        meta, data = sources.fetch(cache, sources.GDOS_URL, {
            "service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": layer,
            "bbox": f"{min_x:.3f},{min_y:.3f},{max_x:.3f},{max_y:.3f},EPSG:2180",
        })
        result["requests"].append({**_request(meta), "layer": layer})
        if meta["status"] != 200:
            result["failed_layers"].append(layer)
            continue
        try:
            features, _ = sources.wfs_features(data)
            for _, element in features:
                clipped = _clip(sources.parse_geometry(element), window)
                if clipped is not None:
                    result["features"].append({
                        "layer": layer, "type": kind,
                        **_properties(element, ("nazwa", "kodinspire", "gid")),
                        "geometry": clipped,
                    })
        except (ValueError, SyntaxError) as error:
            result["failed_layers"].append(layer)
            result["error"] = f"{layer}: {error}"
    if result["failed_layers"]:
        result["status"] = "failed"
    return result


def sample_points(parcel: BaseGeometry) -> list[tuple[float, float]]:
    """Punkt wewnętrzny, centroid (gdy leży w działce), a dla działek od 2000 m² także punkty ćwiartek obwiedni."""
    points = [parcel.representative_point()]
    if parcel.contains(parcel.centroid):
        points.append(parcel.centroid)
    if parcel.area >= 2000:
        min_x, min_y, max_x, max_y = parcel.bounds
        mid_x, mid_y = (min_x + max_x) / 2, (min_y + max_y) / 2
        for quadrant in (box(min_x, min_y, mid_x, mid_y), box(mid_x, min_y, max_x, mid_y),
                         box(min_x, mid_y, mid_x, max_y), box(mid_x, mid_y, max_x, max_y)):
            part = parcel.intersection(quadrant)
            if part.area > 0:
                points.append(part.representative_point())
    return list(dict.fromkeys((round(p.x, 3), round(p.y, 3)) for p in points if isinstance(p, Point)))


def capture_kimpzp(cache: Path, parcel: BaseGeometry) -> dict:
    result: dict = {"points": []}
    for x, y in sample_points(parcel):
        meta, data = sources.fetch(cache, sources.KIMPZP_URL, {
            "service": "WMS", "version": "1.1.1", "request": "GetFeatureInfo", "layers": "plany_granice",
            "query_layers": "plany_granice", "srs": "EPSG:2180",
            "bbox": f"{x - 0.5},{y - 0.5},{x + 0.5},{y + 0.5}", "width": "2", "height": "2", "x": "1", "y": "1",
            "info_format": "text/html", "feature_count": "5",
        }, timeout=60)
        result["points"].append({
            "point_2180": [x, y], **_request(meta),
            "body": data.decode("utf-8", errors="replace") if meta["status"] == 200 else None,
        })
    return result


def capture_nmt(cache: Path, parcel: BaseGeometry) -> dict:
    meta, data = sources.fetch(cache, sources.NMT_URL, {"request": "GetMinMaxByPolygon", "polygon": parcel.wkt})
    url = meta["url"]
    request = _request(meta)
    if len(url) > 400:  # wielokąt jest w geometrii przypadku; w wycinku wystarczy skrót adresu
        request["url"] = f"{sources.NMT_URL}?request=GetMinMaxByPolygon&polygon_url_sha256={sources.sha256(url.encode())}"
    return {"requests": [request], "body": data.decode("utf-8", errors="replace") if meta["status"] == 200 else None}


def case_id(number: int, identifier: str) -> str:
    return f"real-{number:03d}-" + identifier.replace("_", "-").replace(".", "-").replace("/", "-")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    cache = args.work / "http"
    output = args.work / "excerpts"
    output.mkdir(parents=True, exist_ok=True)
    selection = json.loads((args.work / "selection.json").read_text(encoding="utf-8"))
    for number, item in enumerate(selection, 31):
        identifier = item["parcel_identifier"]
        name = case_id(number, identifier)
        parcel = wkt.loads(item["wkt"])
        window = box(*parcel.buffer(CLIP_MARGIN_M).bounds)
        excerpt = {
            "case_id": name,
            "selection": {key: item[key] for key in ("teryt_commune", "municipality", "voivodeship", "slot")},
            "parcel": {"parcel_identifier": identifier, "wkt": item["wkt"], "request": _request(item["uldk"])},
            "ru_pog": capture_pog(cache, parcel, window),
            "isok": capture_isok(cache, parcel, window),
            "gdos": capture_gdos(cache, parcel, window),
            "kimpzp": capture_kimpzp(cache, parcel),
            "nmt": capture_nmt(cache, parcel),
        }
        (output / f"{name}.json").write_text(json.dumps(excerpt, ensure_ascii=False), encoding="utf-8")
        print(name, "pog", excerpt["ru_pog"]["status"], {k: len(v) for k, v in excerpt["ru_pog"]["features"].items()},
              "isok", excerpt["isok"]["status"], len(excerpt["isok"]["features"]),
              "gdos", excerpt["gdos"]["status"], len(excerpt["gdos"]["features"]), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
