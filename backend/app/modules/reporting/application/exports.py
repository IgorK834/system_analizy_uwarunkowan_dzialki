"""Generatory plików do pobrania z geometrii zapisanej w snapshocie analizy (AU-210).

Czysta logika: dostaje ``ExportSource`` (wierzchołki i pierścienie obrysu policzone przez wywołującego w EPSG:2180 i
WGS84) i zwraca bajty pliku. Nie zna bazy, HTTP, Shapely ani PROJ — dzięki temu te same bajty trafiają do pobrania przez
API i do pakietu audytowego, a plik nigdy nie powstaje z ponownego odpytania źródeł.

Formaty i układy:

* ``gpx`` (GPX 1.1) i ``kml`` (KML 2.2) są z definicji w WGS84, więc obsługują wyłącznie ``crs=4326``; współrzędne
  EPSG:2180 wierzchołków są w ich opisach. Żądanie ``crs=2180`` zgłasza ``ExportNotSupportedError``.
* ``csv``, ``txt`` i ``geojson`` mają wersje w EPSG:4326 i EPSG:2180. GeoJSON w EPSG:2180 niesie jawny element ``crs``
  (ten sam, który zapisuje GDAL), bo RFC 7946 zna tylko WGS84.

Bajty są deterministyczne (czas pochodzi z analizy, nie z zegara), a liczby mają stałą liczbę miejsc po przecinku.
"""

from __future__ import annotations

import csv
import io
import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Final, Literal

ExportFormat = Literal["gpx", "csv", "txt", "kml", "geojson"]
ExportCrs = Literal[4326, 2180]

EXPORT_FORMATS: Final[tuple[str, ...]] = ("gpx", "csv", "txt", "kml", "geojson")
EXPORT_CRS_CODES: Final[tuple[int, ...]] = (4326, 2180)
# GPX i KML są zdefiniowane wyłącznie w WGS84 (lat/lon) — nie wolno wpisać do nich metrów EPSG:2180.
WGS84_ONLY_FORMATS: Final[frozenset[str]] = frozenset({"gpx", "kml"})

MEDIA_TYPES: Final[dict[str, str]] = {
    "gpx": "application/gpx+xml",
    "kml": "application/vnd.google-earth.kml+xml",
    "csv": "text/csv; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "geojson": "application/geo+json",
}
FILE_STEM: Final[str] = "obrys_punkty"

GPX_NS: Final[str] = "http://www.topografix.com/GPX/1/1"
GPX_SCHEMA: Final[str] = "http://www.topografix.com/GPX/1/1 http://www.topografix.com/GPX/1/1/gpx.xsd"
KML_NS: Final[str] = "http://www.opengis.net/kml/2.2"
XSI_NS: Final[str] = "http://www.w3.org/2001/XMLSchema-instance"
CRS_2180_URN: Final[str] = "urn:ogc:def:crs:EPSG::2180"


class ExportNotSupportedError(ValueError):
    """Format albo układ współrzędnych nie jest obsługiwany dla tej kombinacji."""


@dataclass(frozen=True)
class ExportPoint:
    number: int
    part: int
    ring: int
    x: float
    y: float
    lon: float
    lat: float
    segment_length_m: float


@dataclass(frozen=True)
class ExportRing:
    """Zamknięty pierścień obrysu (pierwszy i ostatni punkt się powtarzają) w obu układach."""

    part: int
    ring: int
    coords_2180: tuple[tuple[float, float], ...]
    coords_4326: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class ExportSource:
    analysis_id: int
    identifier: str
    title: str
    source_name: str
    fetched_at: datetime | None
    analyzed_at: datetime
    geometry_state: str
    annotation: str
    area_sqm: float
    perimeter_m: float
    length_m: float | None
    width_m: float | None
    shape_factor: float | None
    points: tuple[ExportPoint, ...]
    rings: tuple[ExportRing, ...]


@dataclass(frozen=True)
class ExportFile:
    name: str
    media_type: str
    data: bytes


def supported_crs(fmt: str) -> tuple[int, ...]:
    return (4326,) if fmt in WGS84_ONLY_FORMATS else EXPORT_CRS_CODES


def file_name(fmt: str, crs: int) -> str:
    """Nazwa pliku bez katalogu, np. ``obrys_punkty_4326.gpx``."""
    return f"{FILE_STEM}_{crs}.{fmt}"


def build_export(source: ExportSource, fmt: str, crs: int) -> ExportFile:
    """Plik ``fmt`` w układzie ``crs`` albo ``ExportNotSupportedError``."""
    if fmt not in EXPORT_FORMATS:
        raise ExportNotSupportedError(f"Nieobsługiwany format pliku: {fmt!r}. Dostępne: {', '.join(EXPORT_FORMATS)}.")
    if crs not in EXPORT_CRS_CODES:
        raise ExportNotSupportedError(f"Nieobsługiwany układ współrzędnych: {crs}. Dostępne: 4326, 2180.")
    if crs not in supported_crs(fmt):
        raise ExportNotSupportedError(
            f"Format {fmt.upper()} jest zdefiniowany wyłącznie w WGS84 (EPSG:4326). Dla współrzędnych w EPSG:2180 "
            "pobierz CSV, TXT albo GeoJSON — współrzędne EPSG:2180 wierzchołków są też w opisach punktów pliku GPX i KML."
        )
    builders = {
        "gpx": _gpx,
        "kml": _kml,
        "csv": _csv,
        "txt": _txt,
        "geojson": _geojson,
    }
    return ExportFile(file_name(fmt, crs), MEDIA_TYPES[fmt], builders[fmt](source, crs))


def build_all_exports(source: ExportSource) -> tuple[ExportFile, ...]:
    """Wszystkie dozwolone kombinacje (do pakietu audytowego), w stałej kolejności."""
    return tuple(
        build_export(source, fmt, crs) for fmt in sorted(EXPORT_FORMATS) for crs in supported_crs(fmt)
    )


# --- Wspólne formatowanie ---------------------------------------------------------------------------------------


def _meters(value: float) -> str:
    return f"{value:.3f}"


def _degrees(value: float) -> str:
    return f"{value:.8f}"


def _iso_utc(value: datetime | None) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ring_label(ring: int) -> str:
    return "zewnetrzny" if ring == 0 else f"otwor_{ring}"


def _ring_label_pl(ring: int) -> str:
    return "kontur zewnętrzny" if ring == 0 else f"otwór {ring}"


def _summary(source: ExportSource) -> str:
    parts = [f"pole {source.area_sqm:.2f} m²", f"obwód {source.perimeter_m:.2f} m"]
    if source.length_m is not None and source.width_m is not None:
        parts.append(f"długość {source.length_m:.2f} m, szerokość {source.width_m:.2f} m")
    if source.shape_factor is not None:
        parts.append(f"współczynnik kształtu {source.shape_factor:.4f}")
    return "; ".join(parts)


def _provenance(source: ExportSource) -> str:
    fetched = _iso_utc(source.fetched_at) or "brak daty pobrania"
    return f"źródło: {source.source_name}, pobrano {fetched}; stan geometrii: {source.geometry_state}"


def _point_description(point: ExportPoint) -> str:
    return (
        f"x(EPSG:2180)={_meters(point.x)} m, y(EPSG:2180)={_meters(point.y)} m, "
        f"odcinek do następnego punktu: {_meters(point.segment_length_m)} m"
    )


# --- CSV i TXT --------------------------------------------------------------------------------------------------


def _csv(source: ExportSource, crs: int) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    first, second = ("lon", "lat") if crs == 4326 else ("x_wschod_m", "y_polnoc_m")
    writer.writerow(
        ["nr", "czesc", "kontur", first, second, "dlugosc_odcinka_m", "zrodlo", "stan_na", "stan_geometrii"]
    )
    stan_na = _iso_utc(source.fetched_at)
    for point in source.points:
        coords = (_degrees(point.lon), _degrees(point.lat)) if crs == 4326 else (_meters(point.x), _meters(point.y))
        writer.writerow(
            [
                point.number,
                point.part,
                _ring_label(point.ring),
                *coords,
                _meters(point.segment_length_m),
                source.source_name,
                stan_na,
                source.geometry_state,
            ]
        )
    return buffer.getvalue().encode("utf-8")


def _txt(source: ExportSource, crs: int) -> bytes:
    axes = "lon, lat [stopnie]" if crs == 4326 else "x — wschód [m], y — północ [m]"
    lines = [
        f"# Obrys i wierzchołki — analiza {source.analysis_id}",
        f"# Obiekt: {source.title} ({source.identifier})",
        f"# {_provenance(source)}",
        f"# Układ: EPSG:{crs} ({axes})",
        f"# {_summary(source)}",
        f"# {source.annotation}",
        "#",
    ]
    header = ["Nr", "Czesc", "Kontur", "Wsp1", "Wsp2", "Odcinek[m]"]
    widths = (5, 6, 11, 18 if crs == 4326 else 16, 18 if crs == 4326 else 16, 12)
    lines.append("# " + " ".join(name.ljust(width) for name, width in zip(header, widths, strict=True)).rstrip())
    for point in source.points:
        coords = (_degrees(point.lon), _degrees(point.lat)) if crs == 4326 else (_meters(point.x), _meters(point.y))
        cells = [str(point.number), str(point.part), _ring_label(point.ring), *coords, _meters(point.segment_length_m)]
        lines.append("  " + " ".join(cell.ljust(width) for cell, width in zip(cells, widths, strict=True)).rstrip())
    return ("\n".join(lines) + "\n").encode("utf-8")


# --- GeoJSON ----------------------------------------------------------------------------------------------------


def _signed_area(coords: tuple[tuple[float, float], ...]) -> float:
    return sum(
        coords[i][0] * coords[i + 1][1] - coords[i + 1][0] * coords[i][1] for i in range(len(coords) - 1)
    ) / 2.0


def _oriented(coords: tuple[tuple[float, float], ...], *, exterior: bool) -> list[list[float]]:
    """RFC 7946: kontur zewnętrzny przeciwnie do ruchu wskazówek zegara, otwory zgodnie z nim."""
    area = _signed_area(coords)
    reverse = (area < 0) if exterior else (area > 0)
    ordered = tuple(reversed(coords)) if reverse else coords
    return [[round(x, 8), round(y, 8)] for x, y in ordered]


def _polygons(source: ExportSource, crs: int) -> list[list[list[list[float]]]]:
    by_part: dict[int, list[ExportRing]] = {}
    for ring in source.rings:
        by_part.setdefault(ring.part, []).append(ring)
    polygons = []
    for part in sorted(by_part):
        rings = sorted(by_part[part], key=lambda item: item.ring)
        polygons.append(
            [
                _oriented(ring.coords_4326 if crs == 4326 else ring.coords_2180, exterior=ring.ring == 0)
                for ring in rings
            ]
        )
    return polygons


def _geojson(source: ExportSource, crs: int) -> bytes:
    polygons = _polygons(source, crs)
    geometry: dict[str, Any] = (
        {"type": "Polygon", "coordinates": polygons[0]}
        if len(polygons) == 1
        else {"type": "MultiPolygon", "coordinates": polygons}
    )
    features: list[dict[str, Any]] = [
        {
            "type": "Feature",
            "geometry": geometry,
            "properties": {
                "layer": "outline",
                "identifier": source.identifier,
                "title": source.title,
                "area_sqm": round(source.area_sqm, 4),
                "perimeter_m": round(source.perimeter_m, 4),
                "length_m": None if source.length_m is None else round(source.length_m, 4),
                "width_m": None if source.width_m is None else round(source.width_m, 4),
                "shape_factor": None if source.shape_factor is None else round(source.shape_factor, 6),
                "source": source.source_name,
                "fetched_at": _iso_utc(source.fetched_at) or None,
                "geometry_state": source.geometry_state,
                "annotation": source.annotation,
            },
        }
    ]
    for point in source.points:
        position = [round(point.lon, 8), round(point.lat, 8)] if crs == 4326 else [round(point.x, 3), round(point.y, 3)]
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": position},
                "properties": {
                    "layer": "boundary_point",
                    "number": point.number,
                    "part": point.part,
                    "ring": point.ring,
                    "segment_length_m": round(point.segment_length_m, 3),
                    "x_2180_m": round(point.x, 3),
                    "y_2180_m": round(point.y, 3),
                    "lon": round(point.lon, 8),
                    "lat": round(point.lat, 8),
                },
            }
        )
    document: dict[str, Any] = {"type": "FeatureCollection"}
    if crs == 2180:
        document["crs"] = {"type": "name", "properties": {"name": CRS_2180_URN}}
    document["features"] = features
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


# --- XML: GPX i KML ---------------------------------------------------------------------------------------------


def _serialize(root: ET.Element) -> bytes:
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def _text(parent: ET.Element, tag: str, value: str) -> ET.Element:
    element = ET.SubElement(parent, tag)
    element.text = value
    return element


def _gpx(source: ExportSource, crs: int) -> bytes:
    ET.register_namespace("", GPX_NS)
    ET.register_namespace("xsi", XSI_NS)
    q = lambda tag: f"{{{GPX_NS}}}{tag}"  # noqa: E731 - krótki lokalny kwalifikator przestrzeni nazw
    root = ET.Element(q("gpx"), {"version": "1.1", "creator": "Uwarunkowania działki"})
    root.set(f"{{{XSI_NS}}}schemaLocation", GPX_SCHEMA)
    metadata = ET.SubElement(root, q("metadata"))
    _text(metadata, q("name"), source.title)
    _text(metadata, q("desc"), f"{_summary(source)}. {_provenance(source)}. {source.annotation}")
    _text(metadata, q("time"), _iso_utc(source.analyzed_at))
    if source.points:
        ET.SubElement(
            metadata,
            q("bounds"),
            {
                "minlat": _degrees(min(p.lat for p in source.points)),
                "minlon": _degrees(min(p.lon for p in source.points)),
                "maxlat": _degrees(max(p.lat for p in source.points)),
                "maxlon": _degrees(max(p.lon for p in source.points)),
            },
        )
    for point in source.points:
        waypoint = ET.SubElement(root, q("wpt"), {"lat": _degrees(point.lat), "lon": _degrees(point.lon)})
        _text(waypoint, q("name"), f"P{point.number}")
        _text(waypoint, q("desc"), _point_description(point))
    for ring in source.rings:
        track = ET.SubElement(root, q("trk"))
        _text(track, q("name"), f"{source.identifier} — część {ring.part}, {_ring_label_pl(ring.ring)}")
        segment = ET.SubElement(track, q("trkseg"))
        for lon, lat in ring.coords_4326:
            ET.SubElement(segment, q("trkpt"), {"lat": _degrees(lat), "lon": _degrees(lon)})
    return _serialize(root)


def _kml(source: ExportSource, crs: int) -> bytes:
    ET.register_namespace("", KML_NS)
    q = lambda tag: f"{{{KML_NS}}}{tag}"  # noqa: E731
    root = ET.Element(q("kml"))
    document = ET.SubElement(root, q("Document"))
    _text(document, q("name"), source.title)
    _text(document, q("description"), f"{_summary(source)}. {_provenance(source)}. {source.annotation}")

    outline = ET.SubElement(document, q("Placemark"))
    _text(outline, q("name"), f"Obrys {source.title}")
    _text(outline, q("description"), _summary(source))
    data = ET.SubElement(outline, q("ExtendedData"))
    for key, value in (
        ("identyfikator", source.identifier),
        ("zrodlo", source.source_name),
        ("stan_na", _iso_utc(source.fetched_at)),
        ("stan_geometrii", source.geometry_state),
        ("pole_m2", f"{source.area_sqm:.2f}"),
        ("obwod_m", f"{source.perimeter_m:.2f}"),
    ):
        _text(ET.SubElement(data, q("Data"), {"name": key}), q("value"), value)
    polygons = _polygons(source, 4326)
    container = outline
    if len(polygons) > 1:
        container = ET.SubElement(outline, q("MultiGeometry"))
    for polygon in polygons:
        shape = ET.SubElement(container, q("Polygon"))
        _text(shape, q("tessellate"), "1")
        for index, ring in enumerate(polygon):
            boundary = ET.SubElement(shape, q("outerBoundaryIs" if index == 0 else "innerBoundaryIs"))
            linear = ET.SubElement(boundary, q("LinearRing"))
            _text(linear, q("coordinates"), " ".join(f"{lon:.8f},{lat:.8f},0" for lon, lat in ring))

    folder = ET.SubElement(document, q("Folder"))
    _text(folder, q("name"), "Wierzchołki obrysu")
    for point in source.points:
        placemark = ET.SubElement(folder, q("Placemark"))
        _text(placemark, q("name"), f"P{point.number}")
        _text(placemark, q("description"), _point_description(point))
        extended = ET.SubElement(placemark, q("ExtendedData"))
        for key, value in (
            ("nr", str(point.number)),
            ("czesc", str(point.part)),
            ("kontur", _ring_label(point.ring)),
            ("x_2180_m", _meters(point.x)),
            ("y_2180_m", _meters(point.y)),
            ("dlugosc_odcinka_m", _meters(point.segment_length_m)),
        ):
            _text(ET.SubElement(extended, q("Data"), {"name": key}), q("value"), value)
        shape = ET.SubElement(placemark, q("Point"))
        _text(shape, q("coordinates"), f"{_degrees(point.lon)},{_degrees(point.lat)},0")
    return _serialize(root)
