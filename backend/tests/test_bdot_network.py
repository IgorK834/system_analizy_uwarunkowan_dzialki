"""BK-803: ścieżki piesze (OT_SKRP_L) i przystanki (OT_OIKM_P) BDOT10k — import, uzupełnienie wydania i wykorzystanie w dostępności.

Klasy pochodzą z prawdziwej paczki powiatu Kraków (``tests/fixtures/source_contracts/bdot10k_network/1261``, cechy w oryginalnej postaci XML,
wybrane obwiednią wycinka testowego; ``scripts/build_bdot_network_fixtures.py``) i są dodawane do wycinka z ``tests/fixtures/bdot10k/1261``.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import struct
import zipfile
from pathlib import Path

import pytest
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from sqlalchemy import text

from app.core.data_sources import get_catalog
from app.db.session import SessionLocal
from app.modules.analysis.application.accessibility import analyze_accessibility
from app.modules.analysis.domain.accessibility import POI_CATEGORIES, STOP_CATEGORY
from app.modules.analysis.infrastructure.accessibility import GraphRouteProvider
from app.modules.analysis.infrastructure.accessibility_bdot import build_graph, load_bdot_accessibility
from app.modules.imports.application.bdot_network import prepare_network_layer
from app.modules.imports.domain.bdot10k import LayerStats, RawFeature
from app.modules.imports.domain.bdot_network import PATH_LAYER, STOP_LAYER, is_line, is_point, wkb_base_type
from app.modules.imports.infrastructure.bdot10k.geometry import ShapelyGeometryTools
from app.modules.imports.infrastructure.bdot10k.reader import ZipBdot10kReader
from tests.bdot_support import case_ids, corpus_parcels, import_package, package_path, purge_bdot

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "source_contracts" / "bdot10k_network" / "1261"
MAPPING = get_catalog().get("bdot10k").field_mapping
# W prawdziwym wycinku 4 z 122 obiektów OT_OIKM_P nie ma rodzaju (pole puste) — nie są przystankami, więc importer odrzuca je z powodem ``not_a_stop``.
STOPS_IMPORTED = 118
STOPS_REJECTED = 4


def manifest() -> dict:
    return json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))


def augmented_package(tmp_path: Path) -> Path:
    """Wycinek testowy Krakowa + prawdziwe klasy sieci (to samo ``PL.PZGiK.283.1261``)."""
    target = tmp_path / "1261_GML.zip"
    with zipfile.ZipFile(package_path("1261")) as base, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for info in base.infolist():
            out.writestr(info.filename, base.read(info.filename))
        for layer in (PATH_LAYER, STOP_LAYER):
            out.writestr(f"PL.PZGiK.283.1261/BDOT10k/PL.PZGiK.283.1261__{layer}.xml", gzip.open(FIXTURES / f"{layer}.xml.gz").read())
    return target


def raw(attributes: dict, geometry) -> RawFeature:  # type: ignore[no-untyped-def]
    return RawFeature(attributes=attributes, geometry_wkb=geometry.wkb if geometry is not None else None)


def path_attrs(**kw: object) -> dict:
    base = {"lokalnyId": "P1", "wersja": "2026-05-27T00:00:00", "kategoriaIstnienia": "eksploatowany", "polozenie": "na powierzchni gruntu", "rodzaj": "ścieżka"}
    base.update(kw)
    return base


# --- geometria WKB i normalizacja -------------------------------------------------------------------------------------------


def test_wkb_type_reads_iso_and_ewkb_headers_and_rejects_garbage() -> None:
    assert wkb_base_type(Point(1, 2).wkb) == 1 and is_point(Point(1, 2).wkb)
    assert wkb_base_type(MultiPoint([(0, 0), (1, 1)]).wkb) == 4 and is_point(MultiPoint([(0, 0)]).wkb)
    assert is_line(LineString([(0, 0), (1, 1)]).wkb) and not is_line(Point(0, 0).wkb)
    assert wkb_base_type(Polygon([(0, 0), (1, 0), (1, 1)]).wkb) == 3 and not is_line(Polygon([(0, 0), (1, 0), (1, 1)]).wkb)
    assert wkb_base_type(Point(1, 2, 3).wkb) == 1  # Point Z (ISO 1001)
    assert wkb_base_type(struct.pack("<BI", 1, 0x80000001) + b"\0" * 24) == 1  # EWKB z flagą Z
    assert wkb_base_type(b"") is None and wkb_base_type(b"\x07garbage") is None and wkb_base_type(struct.pack("<BI", 1, 99)) is None


def test_paths_are_validated_and_rejections_are_counted_with_reasons() -> None:
    line = LineString([(0, 0), (10, 0)])
    features = [
        raw(path_attrs(), line),
        raw(path_attrs(lokalnyId="P2", rodzaj="nowy rodzaj"), line),  # nieznany rodzaj: odrzucony, nie import
        raw(path_attrs(lokalnyId=None), line),
        raw(path_attrs(lokalnyId="x" * 65), line),
        raw(path_attrs(lokalnyId="P3"), None),
        raw(path_attrs(lokalnyId="P4"), Point(0, 0)),  # punkt w klasie liniowej
        raw(path_attrs(lokalnyId="P5", wersja="2026-06-01T00:00:00"), line),
        raw(path_attrs(lokalnyId="P5", wersja="2026-01-01T00:00:00"), line),  # duplikat: zostaje nowsza wersja
    ]
    stats = LayerStats()
    rows = prepare_network_layer(PATH_LAYER, features, MAPPING, ShapelyGeometryTools(), stats)
    assert sorted(row.local_id for row in rows) == ["P1", "P5"] and stats.imported == 2 and stats.read == 8
    assert stats.rejected == {"unknown_kind": 1, "missing_local_id": 1, "local_id_too_long": 1, "no_geometry": 1, "wrong_geometry_type": 1, "duplicate_local_id": 1}
    p5 = next(row for row in rows if row.local_id == "P5")
    assert p5.feature_version_at is not None and p5.feature_version_at.month == 6 and p5.position == "na powierzchni gruntu"


def test_stops_keep_only_real_stops_and_never_read_the_name() -> None:
    point = Point(5, 5)
    features = [
        raw({"lokalnyId": "S1", "wersja": "2026-05-27T00:00:00", "kategoriaIstnienia": "eksploatowany", "rodzaj": "przystanek autobusowy lub tramwajowy", "nazwa": "Rondo Testowe"}, point),
        raw({"lokalnyId": "S2", "wersja": "2026-05-27T00:00:00", "kategoriaIstnienia": "eksploatowany", "rodzaj": "stacja lub przystanek kolejowy"}, point),
        raw({"lokalnyId": "H1", "wersja": "2026-05-27T00:00:00", "kategoriaIstnienia": "eksploatowany", "rodzaj": "lądowisko dla helikopterów"}, point),
        raw({"lokalnyId": "S3", "wersja": "2026-05-27T00:00:00", "kategoriaIstnienia": "eksploatowany", "rodzaj": "przystanek autobusowy lub tramwajowy"}, LineString([(0, 0), (1, 1)])),
    ]
    stats = LayerStats()
    rows = prepare_network_layer(STOP_LAYER, features, MAPPING, ShapelyGeometryTools(), stats)
    assert [row.local_id for row in rows] == ["S1", "S2"] and stats.rejected == {"not_a_stop": 1, "wrong_geometry_type": 1}
    assert "Rondo Testowe" not in repr(rows) and not hasattr(rows[0], "name")  # tekst wolny nie wchodzi do wiersza
    assert prepare_network_layer(STOP_LAYER, (), MAPPING, ShapelyGeometryTools(), LayerStats()) == ()  # potwierdzona pusta klasa
    with pytest.raises(ValueError):
        prepare_network_layer("OT_XXXX_L", (), MAPPING, ShapelyGeometryTools(), LayerStats())


def test_real_fixture_files_match_their_manifest_and_the_reader_exposes_the_classes(tmp_path: Path) -> None:
    info = manifest()
    for layer, expected in info["classes"].items():
        assert hashlib.sha256(gzip.open(FIXTURES / f"{layer}.xml.gz").read()).hexdigest() == expected["sha256"]
    batch = ZipBdot10kReader(augmented_package(tmp_path), teryt_powiat="1261", mapping=MAPPING).read()
    assert batch.paths is not None and len(batch.paths) == info["classes"][PATH_LAYER]["features"]
    assert batch.stops is not None and len(batch.stops) == info["classes"][STOP_LAYER]["features"] == STOPS_IMPORTED + STOPS_REJECTED
    assert all("nazwa" not in feature.attributes for feature in batch.stops)  # kolumna nazwy nie jest czytana z GML
    older = ZipBdot10kReader(package_path("1261"), teryt_powiat="1261", mapping=MAPPING).read()
    assert older.paths is None and older.stops is None  # klasa nieobecna = nieustalona, nie „brak przystanków”


# --- graf: T-skrzyżowania ścieżek -------------------------------------------------------------------------------------------


def _wkb(*coords: tuple[float, float]) -> bytes:
    return LineString(coords).wkb


def test_path_ending_on_the_interior_of_a_road_splits_it_and_connects_the_network() -> None:
    roads = [("droga lokalna", _wkb((0, 0), (200, 0)), "na powierzchni gruntu")]
    paths = [("ścieżka", _wkb((100, 0.2), (100, 300)), "na powierzchni gruntu"), ("aleja lub pasaż", _wkb((100, 300), (180, 300)), None)]
    graph, _ = build_graph(roads, "v", paths=paths)
    assert len(graph.edges) == 4  # droga podzielona w (100, 0) + dwie ścieżki
    lengths = sorted(round(edge.length_m) for edge in graph.edges if edge.road_class == "droga lokalna")
    assert lengths == [100, 100]
    provider = GraphRouteProvider(graph)
    assert provider.route("walk", (0, 0), (180, 300)).reachable  # z drogi na ścieżkę przez nowy węzeł
    blocked = provider.route("car", (0, 0), (180, 300))
    assert not blocked.reachable and blocked.reason_code == "ACCESSIBILITY_START_NOT_SNAPPABLE"  # samochód nie jeździ po ścieżkach (cel >150 m od jezdni)
    assert provider.route("car", (0, 0), (200, 0)).reachable


def test_roads_alone_keep_the_previous_graph_and_elevated_roads_are_not_split() -> None:
    roads = [("droga lokalna", _wkb((0, 0), (200, 0)), "ponad powierzchnią gruntu poziom 1")]
    paths = [("ścieżka", _wkb((100, 0.1), (100, 80)), None)]
    graph, _ = build_graph(roads, "v", paths=paths)
    assert len(graph.edges) == 2  # nadjazd nie jest dzielony pod ścieżką (brak fałszywego zejścia na most)
    assert all(edge.elevated for edge in graph.edges if edge.road_class == "droga lokalna")
    plain, _ = build_graph([("droga lokalna", _wkb((0, 0), (200, 0)))], "v")
    assert len(plain.edges) == 1 and not plain.edges[0].elevated


def test_path_ending_near_an_existing_node_does_not_create_a_tiny_split() -> None:
    roads = [("droga lokalna", _wkb((0, 0), (200, 0)), None)]
    paths = [("ścieżka", _wkb((0.3, 0.1), (0, 50)), None)]
    graph, _ = build_graph(roads, "v", paths=paths)
    assert len(graph.edges) == 2 and all(edge.length_m > 1 for edge in graph.edges)


# --- baza: import, uzupełnienie wydania i dostępność --------------------------------------------------------------------------


@pytest.fixture()
def clean_bdot():  # type: ignore[no-untyped-def]
    with SessionLocal() as db:
        purge_bdot(db)
    yield
    with SessionLocal() as db:
        purge_bdot(db)


@pytest.mark.integration
def test_import_stores_paths_and_stops_and_is_reproducible(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    info = manifest()["classes"]
    package = augmented_package(tmp_path)
    with SessionLocal() as db:
        first = import_package(db, "1261", tmp_path, package=package)
        second = import_package(db, "1261", tmp_path, package=package)
        assert first.data_release_id == second.data_release_id and second.stats["created"] == 0 and second.stats["network_backfilled"] == 0
        assert (first.stats["paths_imported"], first.stats["stops_imported"]) == (info[PATH_LAYER]["features"], STOPS_IMPORTED)
        assert first.stats["paths_complete"] == first.stats["stops_complete"] == 1
        counts = dict(db.execute(text("SELECT class_code, count(*) FROM bdot_network_features WHERE data_release_id=:id GROUP BY 1"), {"id": first.data_release_id}).all())
        assert counts == {PATH_LAYER: info[PATH_LAYER]["features"], STOP_LAYER: STOPS_IMPORTED}
        rejected = db.execute(text("SELECT class_stats->'stops'->'rejected' FROM bdot_releases WHERE data_release_id=:id"), {"id": first.data_release_id}).scalar_one()
        assert rejected == {"not_a_stop": STOPS_REJECTED}
        flags = db.execute(text("SELECT class_stats->'paths'->>'complete', class_stats->'stops'->>'complete' FROM bdot_releases WHERE data_release_id=:id"), {"id": first.data_release_id}).one()
        assert flags == ("true", "true")
        valid = db.execute(text("SELECT bool_and(ST_SRID(geometry)=2180 AND ST_IsValid(geometry)) FROM bdot_network_features WHERE data_release_id=:id"), {"id": first.data_release_id}).scalar_one()
        assert valid is True
        kinds = {row[0] for row in db.execute(text("SELECT DISTINCT kind FROM bdot_network_features WHERE class_code='OT_OIKM_P'"))}
        assert kinds <= {"przystanek autobusowy lub tramwajowy", "stacja lub przystanek kolejowy"}


@pytest.mark.integration
def test_release_imported_before_the_change_is_backfilled_in_place(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    package = augmented_package(tmp_path)
    with SessionLocal() as db:
        first = import_package(db, "1261", tmp_path, package=package)
        # symulacja wydania sprzed BK-803: ta sama paczka, bez obiektów sieci i z oznaczeniem „klasa nieobecna”
        db.execute(text("DELETE FROM bdot_network_features WHERE data_release_id=:id"), {"id": first.data_release_id})
        db.execute(text("UPDATE bdot_releases SET class_stats = class_stats - 'paths' - 'stops' WHERE data_release_id=:id"), {"id": first.data_release_id})
        db.commit()
        again = import_package(db, "1261", tmp_path, package=package)
        assert again.data_release_id == first.data_release_id and again.stats["created"] == 0 and again.stats["network_backfilled"] == 1
        total = db.execute(text("SELECT count(*) FROM bdot_network_features WHERE data_release_id=:id"), {"id": first.data_release_id}).scalar_one()
        assert total == manifest()["classes"][PATH_LAYER]["features"] + STOPS_IMPORTED
        stats = db.execute(text("SELECT class_stats FROM bdot_releases WHERE data_release_id=:id"), {"id": first.data_release_id}).scalar_one()
        assert stats["paths"]["complete"] is True and stats["stops"]["complete"] is True and stats["powerlines"]["complete"] in (True, False)
        third = import_package(db, "1261", tmp_path, package=package)
        assert third.stats["network_backfilled"] == 0  # drugi raz nic nie jest dopisywane


def _origin() -> tuple[float, float]:
    point = corpus_parcels()[case_ids("1261")[0]].representative_point()
    return (float(point.x), float(point.y))


@pytest.mark.integration
def test_accessibility_uses_paths_and_reports_stops_when_the_release_has_them(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    package = augmented_package(tmp_path)
    origin = _origin()
    with SessionLocal() as db:
        import_package(db, "1261", tmp_path, package=package)
    loaded = load_bdot_accessibility(SessionLocal, origin)
    assert loaded is not None and loaded.paths_included and loaded.stops_available
    assert loaded.categories == (*POI_CATEGORIES, STOP_CATEGORY)
    outcome = analyze_accessibility(
        loaded.provider, loaded.poi, origin, network_radius_m=loaded.radius_m, categories=loaded.categories, paths_included=loaded.paths_included
    )
    assert outcome.status == "available" and not any("OT_OIKM_P" in w for w in outcome.warnings)  # przystanki są policzone
    walk, car = outcome.modes
    stops = [route for route in walk.poi_routes if route.poi.category == STOP_CATEGORY]
    assert stops and all(route.poi.kind in {"przystanek autobusowy lub tramwajowy", "stacja lub przystanek kolejowy"} and route.poi.name is None for route in stops)
    for route in stops:
        assert route.route.reachable is False or route.route.distance_m >= route.straight_line_m - 1.0
    assert any("ścieżki piesze" in line and "OT_SKRP_L" in line for line in walk.assumptions)
    assert any("samochód nie korzysta" in line for line in car.assumptions)
    # sieć pieszą wzbogacają ścieżki: więcej odcinków niż w grafie samych jezdni
    with SessionLocal() as db:
        db.execute(text("UPDATE bdot_releases SET class_stats = class_stats - 'paths' - 'stops'"))
        db.commit()
    roads_only = load_bdot_accessibility(SessionLocal, origin)
    assert roads_only is not None and not roads_only.paths_included and not roads_only.stops_available
    assert loaded.edge_count > roads_only.edge_count and roads_only.categories == POI_CATEGORIES
    older = analyze_accessibility(roads_only.provider, roads_only.poi, origin, categories=roads_only.categories, paths_included=False)
    assert any("OT_OIKM_P" in w for w in older.warnings)  # wydanie bez klasy: jawnie „nie liczono”, nie „brak przystanków”
    assert any("nie są w tym wydaniu" in line for line in older.modes[0].assumptions)
