"""AU-210: parametry geometryczne, tabela wierzchołków i pliki do pobrania (GPX, CSV, TXT, KML, GeoJSON).

Wartości referencyjne pochodzą z zamrożonej, rzeczywistej odpowiedzi ULDK dla działek 141801_4.0701.23/7 i /8
(``tests/fixtures/parcels/responses/gora_kalwaria_23``, pobrano 2026-10-28T10:49:18Z) i są liczone niezależnie od kodu
aplikacji: czystym Pythonem (obwód, pole, minimalny prostokąt z otoczki wypukłej) oraz biblioteką pyproj.

Pliki są walidowane względem oficjalnych schematów XSD (GPX 1.1, KML 2.2; ``lxml``) i otwierane przez OGR — ten sam
silnik wektorowy, którego używa QGIS (wymaga ``ogr2ogr`` w PATH, inaczej test jest pomijany).
"""

from __future__ import annotations

import csv
import io
import json
import math
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
from lxml import etree
from pyproj import Transformer
from shapely.geometry import MultiPolygon, Polygon

from app.modules.reporting.application.exports import (
    EXPORT_FORMATS,
    ExportNotSupportedError,
    build_all_exports,
    build_export,
    file_name,
    supported_crs,
)
from app.services.exports import export_source_for_geometry
from app.services.geometry import (
    SHAPE_FACTOR_DEFINITION,
    boundary_points,
    calculate_geometry_metrics,
    calculate_rectangle_dimensions,
    calculate_shape_factor,
)
from app.services.uldk import _parse_uldk_response

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SCHEMAS = FIXTURES / "schemas"
ULDK_DIR = FIXTURES / "parcels" / "responses" / "gora_kalwaria_23"
requires_gdal = pytest.mark.skipif(shutil.which("ogr2ogr") is None, reason="brak ogr2ogr (GDAL) w PATH")

ANALYZED_AT = datetime(2026, 10, 28, 12, 0, tzinfo=timezone.utc)
FETCHED_AT = datetime(2026, 10, 28, 10, 49, 18, tzinfo=timezone.utc)


def _parcel(number: int) -> tuple[str, Polygon]:
    parsed = _parse_uldk_response((ULDK_DIR / f"uldk_23_{number}.txt").read_text("utf-8"), f"23/{number}")
    from app.services.geometry import parse_parcel_geometry

    return parsed.parcel_identifier, parse_parcel_geometry(parsed.geometry_wkt)


def _source(geometry, identifier: str = "141801_4.0701.23/8", title: str | None = None):
    return export_source_for_geometry(
        geometry,
        analysis_id=17,
        identifier=identifier,
        title=title or identifier,
        source_name="ULDK",
        fetched_at=FETCHED_AT,
        analyzed_at=ANALYZED_AT,
        annotation="Wierzchołki obrysu z ULDK — nie są punktami granicznymi z EGiB.",
    )


@pytest.fixture(scope="module")
def parcel_8() -> tuple[str, Polygon]:
    return _parcel(8)


# --- Niezależne obliczenia (czysty Python) --------------------------------------------------------------------------


def _ring_vertices(polygon: Polygon) -> list[tuple[float, float]]:
    return list(polygon.exterior.coords)[:-1]


def _independent_perimeter(vertices: list[tuple[float, float]]) -> float:
    return sum(math.dist(vertices[i], vertices[(i + 1) % len(vertices)]) for i in range(len(vertices)))


def _independent_area(vertices: list[tuple[float, float]]) -> float:
    """Wzór Gaussa na współrzędnych względem pierwszego wierzchołka (bez utraty precyzji przy wartościach ~10⁶)."""
    ox, oy = vertices[0]
    local = [(x - ox, y - oy) for x, y in vertices]
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(local, local[1:] + local[:1]))) / 2.0


def _convex_hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    pts = sorted(set(points))

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _independent_min_rectangle(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Minimalny prostokąt obrysu: najmniejsze pole spośród obrotów wyrównanych do krawędzi otoczki wypukłej."""
    hull = _convex_hull(points)
    best: tuple[float, float, float] | None = None
    for i in range(len(hull)):
        (x1, y1), (x2, y2) = hull[i], hull[(i + 1) % len(hull)]
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        along = [(px - x1) * ux + (py - y1) * uy for px, py in hull]
        across = [-(px - x1) * uy + (py - y1) * ux for px, py in hull]
        side_a, side_b = max(along) - min(along), max(across) - min(across)
        if best is None or side_a * side_b < best[0]:
            best = (side_a * side_b, max(side_a, side_b), min(side_a, side_b))
    assert best is not None
    return best[1], best[2]


# --- Kryterium akceptacji: działka 23/8 -----------------------------------------------------------------------------


def test_parcel_23_8_has_six_ring_positions_and_the_documented_perimeter(parcel_8) -> None:
    identifier, geometry = parcel_8
    assert identifier == "141801_4.0701.23/8"
    # „6 wierzchołków” liczy pozycje pierścienia razem z zamykającą (jak „Extract vertices” w QGIS): 5 różnych punktów.
    assert len(geometry.exterior.coords) == 6
    vertices = _ring_vertices(geometry)
    assert len(vertices) == 5
    perimeter = _independent_perimeter(vertices)
    assert round(perimeter, 2) == 137.85
    metrics = calculate_geometry_metrics(geometry)
    assert metrics.perimeter_m == pytest.approx(perimeter, abs=1e-9)
    assert metrics.area_sqm == pytest.approx(_independent_area(vertices), abs=1e-6)
    assert round(metrics.area_sqm, 2) == 1199.01


def test_rectangle_dimensions_and_shape_factor_match_independent_calculation(parcel_8) -> None:
    _, geometry = parcel_8
    metrics = calculate_geometry_metrics(geometry)
    length, width = _independent_min_rectangle(_ring_vertices(geometry))
    assert metrics.length_m == pytest.approx(length, abs=1e-6)
    assert metrics.width_m == pytest.approx(width, abs=1e-6)
    assert metrics.length_m >= metrics.width_m > 0
    # Prostokąt obejmuje obrys, więc jego pole nie jest mniejsze od pola działki.
    assert metrics.length_m * metrics.width_m >= metrics.area_sqm - 1e-6
    expected_factor = 4 * math.pi * _independent_area(_ring_vertices(geometry)) / _independent_perimeter(
        _ring_vertices(geometry)
    ) ** 2
    assert metrics.shape_factor == pytest.approx(expected_factor, abs=1e-12)
    assert 0 < metrics.shape_factor < 1
    assert "4·π·P / O²" in SHAPE_FACTOR_DEFINITION


def test_pinned_reference_values_for_parcel_23_8(parcel_8) -> None:
    """Wartości przypięte (policzone raz niezależnie): zmiana algorytmu musi być świadoma."""
    _, geometry = parcel_8
    metrics = calculate_geometry_metrics(geometry)
    assert round(metrics.area_sqm, 3) == 1199.011
    assert round(metrics.perimeter_m, 3) == 137.848
    assert round(metrics.length_m, 2) == round(_independent_min_rectangle(_ring_vertices(geometry))[0], 2)


def test_square_and_degenerate_geometries() -> None:
    square = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    metrics = calculate_geometry_metrics(square)
    assert (metrics.length_m, metrics.width_m) == (pytest.approx(10.0), pytest.approx(10.0))
    assert metrics.shape_factor == pytest.approx(math.pi / 4)
    thin = Polygon([(0, 0), (100, 0), (100, 1), (0, 1)])
    assert calculate_shape_factor(thin.area, thin.length) < 0.1
    # Brak wymiaru to None, nie 0 m.
    assert calculate_rectangle_dimensions(Polygon()) is None
    assert calculate_shape_factor(0.0, 4.0) is None
    assert calculate_shape_factor(1.0, 0.0) is None


def test_union_of_23_7_and_23_8_is_2399_square_metres_within_one(parcel_8) -> None:
    _, other = _parcel(7)
    union = parcel_8[1].union(other)
    assert union.geom_type == "Polygon"  # wspólna granica: jeden płat
    assert abs(calculate_geometry_metrics(union).area_sqm - 2399.0) <= 1.0


# --- Tabela wierzchołków --------------------------------------------------------------------------------------------


def test_boundary_points_are_numbered_and_segments_sum_to_perimeter(parcel_8) -> None:
    _, geometry = parcel_8
    points = boundary_points(geometry)
    assert [p.number for p in points] == [1, 2, 3, 4, 5]
    assert {(p.part, p.ring) for p in points} == {(1, 0)}
    assert sum(p.segment_length_m for p in points) == pytest.approx(geometry.length, abs=1e-9)
    # Ostatni punkt łączy się z pierwszym.
    assert points[-1].segment_length_m == pytest.approx(math.dist((points[-1].x_m, points[-1].y_m), (points[0].x_m, points[0].y_m)))
    transformer = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)
    for point in points:
        lon, lat = transformer.transform(point.x_m, point.y_m)
        assert (point.lon, point.lat) == (pytest.approx(lon, abs=1e-12), pytest.approx(lat, abs=1e-12))
        assert 20.9 < point.lon < 21.3 and 51.9 < point.lat < 52.2  # Góra Kalwaria


def _holed_multipart() -> MultiPolygon:
    outer = [(0, 0), (40, 0), (40, 30), (0, 30)]
    hole = [(10, 10), (20, 10), (20, 20), (10, 20)]
    second = [(100, 0), (120, 0), (120, 15), (100, 15)]
    # Współrzędne w Polsce (EPSG:2180): przesunięcie do okolic Warszawy.
    shift = lambda ring: [(x + 638000, y + 486000) for x, y in ring]  # noqa: E731
    return MultiPolygon([Polygon(shift(outer), [shift(hole)]), Polygon(shift(second))])


def test_boundary_points_cover_parts_and_holes_and_total_equals_perimeter() -> None:
    geometry = _holed_multipart()
    points = boundary_points(geometry)
    assert len(points) == 12
    assert [p.number for p in points] == list(range(1, 13))
    assert {(p.part, p.ring) for p in points} == {(1, 0), (1, 1), (2, 0)}
    assert sum(p.segment_length_m for p in points) == pytest.approx(geometry.length)


# --- Pliki: format, treść, determinizm ------------------------------------------------------------------------------


def _gpx_schema() -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(str(SCHEMAS / "gpx.xsd")))


def _kml_schema() -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(str(SCHEMAS / "ogckml22.xsd")))


@pytest.mark.parametrize("geometry_name", ["parcel_23_8", "holed_multipart"])
def test_gpx_and_kml_validate_against_official_xsd(geometry_name: str, parcel_8) -> None:
    geometry = parcel_8[1] if geometry_name == "parcel_23_8" else _holed_multipart()
    source = _source(geometry)
    gpx = etree.fromstring(build_export(source, "gpx", 4326).data)
    kml = etree.fromstring(build_export(source, "kml", 4326).data)
    gpx_schema, kml_schema = _gpx_schema(), _kml_schema()
    assert gpx_schema.validate(gpx), gpx_schema.error_log
    assert kml_schema.validate(kml), kml_schema.error_log


def test_xsd_validation_actually_rejects_invalid_documents(parcel_8) -> None:
    """Test własny walidatora: zepsuty plik GPX/KML nie przechodzi, więc zielona walidacja coś znaczy."""
    gpx = build_export(_source(parcel_8[1]), "gpx", 4326).data
    broken_gpx = etree.fromstring(gpx.replace(b'lat="', b'latitude="', 1))
    assert not _gpx_schema().validate(broken_gpx)
    kml = build_export(_source(parcel_8[1]), "kml", 4326).data
    broken_kml = etree.fromstring(kml.replace(b"<Polygon>", b"<Polygon><bogus/>", 1))
    assert not _kml_schema().validate(broken_kml)


def test_gpx_waypoints_are_numbered_and_in_wgs84(parcel_8) -> None:
    source = _source(parcel_8[1])
    root = etree.fromstring(build_export(source, "gpx", 4326).data)
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    waypoints = root.findall("g:wpt", ns)
    assert [w.findtext("g:name", namespaces=ns) for w in waypoints] == [f"P{i}" for i in range(1, 6)]
    for waypoint, point in zip(waypoints, source.points, strict=True):
        assert float(waypoint.get("lon")) == pytest.approx(point.lon, abs=1e-8)
        assert float(waypoint.get("lat")) == pytest.approx(point.lat, abs=1e-8)
        assert "EPSG:2180" in waypoint.findtext("g:desc", namespaces=ns)  # współrzędne 2180 są w opisie punktu
    track = root.find("g:trk/g:trkseg", ns)
    assert len(track.findall("g:trkpt", ns)) == 6  # pierścień zamknięty


@pytest.mark.parametrize("fmt", ["gpx", "kml"])
def test_wgs84_only_formats_reject_epsg_2180_with_a_hint(fmt: str, parcel_8) -> None:
    assert supported_crs(fmt) == (4326,)
    with pytest.raises(ExportNotSupportedError, match="WGS84"):
        build_export(_source(parcel_8[1]), fmt, 2180)


def test_unknown_format_or_crs_are_rejected(parcel_8) -> None:
    with pytest.raises(ExportNotSupportedError):
        build_export(_source(parcel_8[1]), "shp", 4326)
    with pytest.raises(ExportNotSupportedError):
        build_export(_source(parcel_8[1]), "csv", 3857)


def test_csv_has_one_row_per_vertex_with_source_and_state(parcel_8) -> None:
    source = _source(parcel_8[1])
    for crs, columns in ((2180, ("x_wschod_m", "y_polnoc_m")), (4326, ("lon", "lat"))):
        export = build_export(source, "csv", crs)
        assert export.name == f"obrys_punkty_{crs}.csv" and export.media_type.startswith("text/csv")
        rows = list(csv.DictReader(io.StringIO(export.data.decode("utf-8"))))
        assert len(rows) == 5
        assert [row["nr"] for row in rows] == ["1", "2", "3", "4", "5"]
        assert {row["zrodlo"] for row in rows} == {"ULDK"}
        assert {row["stan_na"] for row in rows} == {"2026-10-28T10:49:18Z"}
        assert {row["stan_geometrii"] for row in rows} == {"valid"}
        assert all(name in rows[0] for name in columns)
        assert sum(float(row["dlugosc_odcinka_m"]) for row in rows) == pytest.approx(source.perimeter_m, abs=0.003)
    first = list(csv.DictReader(io.StringIO(build_export(source, "csv", 2180).data.decode("utf-8"))))[0]
    assert float(first["x_wschod_m"]) == pytest.approx(652131.499, abs=1e-3)
    assert float(first["y_polnoc_m"]) == pytest.approx(460398.698, abs=1e-3)


def test_txt_has_provenance_header_and_table(parcel_8) -> None:
    text = build_export(_source(parcel_8[1]), "txt", 2180).data.decode("utf-8")
    header = [line for line in text.splitlines() if line.startswith("#")]
    assert any("ULDK" in line and "2026-10-28T10:49:18Z" in line for line in header)
    assert any("EPSG:2180" in line for line in header)
    assert any("nie są punktami granicznymi" in line for line in header)
    body = [line for line in text.splitlines() if not line.startswith("#")]
    assert len(body) == 5 and body[0].split()[0] == "1"


def test_geojson_is_rfc7946_in_4326_and_carries_crs_in_2180(parcel_8) -> None:
    source = _source(parcel_8[1])
    wgs = json.loads(build_export(source, "geojson", 4326).data)
    assert "crs" not in wgs and wgs["features"][0]["geometry"]["type"] == "Polygon"
    ring = wgs["features"][0]["geometry"]["coordinates"][0]
    assert ring[0] == ring[-1] and len(ring) == 6
    signed = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:]))
    assert signed > 0  # RFC 7946: kontur zewnętrzny przeciwnie do ruchu wskazówek zegara
    assert [f["properties"]["number"] for f in wgs["features"][1:]] == [1, 2, 3, 4, 5]
    puwg = json.loads(build_export(source, "geojson", 2180).data)
    assert puwg["crs"]["properties"]["name"] == "urn:ogc:def:crs:EPSG::2180"
    assert puwg["features"][0]["geometry"]["coordinates"][0][0][0] == pytest.approx(652131.499, abs=1e-3)
    assert puwg["features"][0]["properties"]["perimeter_m"] == pytest.approx(137.8484, abs=1e-4)


def test_multipart_geometry_exports_as_multipolygon_with_hole() -> None:
    source = _source(_holed_multipart(), identifier="MULTI-test", title="Teren testowy")
    document = json.loads(build_export(source, "geojson", 4326).data)
    geometry = document["features"][0]["geometry"]
    assert geometry["type"] == "MultiPolygon" and len(geometry["coordinates"]) == 2
    assert len(geometry["coordinates"][0]) == 2  # kontur zewnętrzny + otwór
    hole = geometry["coordinates"][0][1]
    assert sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(hole, hole[1:])) < 0  # otwór zgodnie z zegarem


def test_exports_are_deterministic_and_complete(parcel_8) -> None:
    first = build_all_exports(_source(parcel_8[1]))
    second = build_all_exports(_source(parcel_8[1]))
    assert [(f.name, f.data) for f in first] == [(f.name, f.data) for f in second]
    expected = {file_name(fmt, crs) for fmt in EXPORT_FORMATS for crs in supported_crs(fmt)}
    assert {f.name for f in first} == expected and len(expected) == 8
    assert b"2026-10-28T12:00:00Z" in next(f.data for f in first if f.name.endswith(".gpx"))  # czas z analizy, nie z zegara


def test_special_characters_in_titles_are_escaped_in_xml(parcel_8) -> None:
    source = _source(parcel_8[1], title='Teren <b>&"\'</b> zażółć gęślą jaźń')
    for fmt in ("gpx", "kml"):
        etree.fromstring(build_export(source, fmt, 4326).data)  # dobrze sformowany XML
    assert _gpx_schema().validate(etree.fromstring(build_export(source, "gpx", 4326).data))


# --- Otwieranie w OGR (silnik QGIS) --------------------------------------------------------------------------------


def _ogr_features(path: Path, *args: str) -> list[dict]:
    """Wszystkie obiekty ze wszystkich warstw pliku, odczytane przez OGR (``ogrinfo -json -al``)."""
    result = subprocess.run(["ogrinfo", "-json", "-features", "-al", *args, str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return [feature for layer in json.loads(result.stdout)["layers"] for feature in layer.get("features", [])]


@requires_gdal
@pytest.mark.parametrize("fmt", ["gpx", "kml", "geojson", "csv"])
def test_ogr_opens_files_in_wgs84(fmt: str, tmp_path: Path, parcel_8) -> None:
    source = _source(parcel_8[1])
    export = build_export(source, fmt, 4326)
    path = tmp_path / export.name
    path.write_bytes(export.data)
    args = ["-oo", "X_POSSIBLE_NAMES=lon", "-oo", "Y_POSSIBLE_NAMES=lat"] if fmt == "csv" else []
    features = _ogr_features(path, *args)
    points = [f for f in features if f["geometry"] and f["geometry"]["type"] == "Point"]
    assert len(points) >= 5, fmt
    found = {(round(f["geometry"]["coordinates"][0], 7), round(f["geometry"]["coordinates"][1], 7)) for f in points}
    assert {(round(p.lon, 7), round(p.lat, 7)) for p in source.points} <= found, fmt
    if fmt != "csv":  # GPX/KML/GeoJSON niosą też obrys (ścieżka albo poligon)
        assert any(f["geometry"] and f["geometry"]["type"] != "Point" for f in features), fmt


@requires_gdal
def test_ogr_reads_epsg_2180_geojson_crs_and_csv_coordinates(tmp_path: Path, parcel_8) -> None:
    source = _source(parcel_8[1])
    geojson = tmp_path / "obrys_2180.geojson"
    geojson.write_bytes(build_export(source, "geojson", 2180).data)
    info = subprocess.run(["ogrinfo", "-json", "-al", "-so", str(geojson)], capture_output=True, text=True)
    assert info.returncode == 0, info.stderr
    system = json.loads(info.stdout)["layers"][0]["geometryFields"][0]["coordinateSystem"]
    assert system["projjson"]["id"]["code"] == 2180
    outline = next(f for f in _ogr_features(geojson) if f["properties"].get("layer") == "outline")
    ring = outline["geometry"]["coordinates"][0]
    assert Polygon(ring).area == pytest.approx(source.area_sqm, abs=0.01)  # współrzędne OGR są w metrach EPSG:2180
    assert Polygon(ring).length == pytest.approx(source.perimeter_m, abs=0.01)
    csv_path = tmp_path / "obrys_2180.csv"
    csv_path.write_bytes(build_export(source, "csv", 2180).data)
    features = _ogr_features(csv_path, "-oo", "X_POSSIBLE_NAMES=x_wschod_m", "-oo", "Y_POSSIBLE_NAMES=y_polnoc_m")
    assert len(features) == 5
    xs = sorted(round(f["geometry"]["coordinates"][0], 3) for f in features)
    assert xs == sorted(round(p.x, 3) for p in source.points)
