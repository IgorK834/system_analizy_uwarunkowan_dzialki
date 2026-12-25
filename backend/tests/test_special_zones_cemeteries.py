"""#322: cmentarze z BDOT10k (OT_KUSC_A) — import prawdziwej klasy, uzupełnienie starszego wydania i zapytanie PostGIS.

Oczekiwania liczy test niezależnie od aplikacji: ``gml:posList`` czytane ElementTree (pary E, N) i odległości Shapely.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

import pytest
from shapely import from_wkt
from shapely.geometry import Polygon
from sqlalchemy import text
from xml.etree import ElementTree

from app.db.session import SessionLocal
from app.modules.analysis.application.bdot_ports import BdotIndexTimeout
from app.modules.analysis.application.special_zones import analyze_cemeteries
from app.modules.analysis.composition import analyze_special_zones_cemeteries_section
from app.modules.analysis.domain.special_zones import round_distance_m
from app.modules.analysis.infrastructure.bdot_repository import PostgisBdotIndex
from app.modules.imports.domain.bdot_network import CEMETERY_KINDS
from tests.bdot_support import import_package, purge_bdot

pytestmark = pytest.mark.integration

DIR = Path(__file__).parent / "fixtures/source_contracts/bdot10k_cemeteries"
PARCELS = json.loads((DIR / "parcels.json").read_text(encoding="utf-8"))["parcels"]
GML = "{http://www.opengis.net/gml/3.2}"
OT = "{urn:gugik:specyfikacje:gmlas:bazaDanychObiektowTopograficznych10k:2.0}"
RADIUS = 300.0
EXPECTED_COUNTS = {"0262": (25, 6), "1261": (152, 40)}


def package(county: str) -> Path:
    return DIR / county / f"{county}_GML.zip"


@lru_cache(maxsize=2)
def reference(county: str) -> tuple[tuple[str, str, Polygon], ...]:
    """Wszystkie obiekty OT_KUSC_A odczytane z GML bez kodu aplikacji: (lokalnyId, rodzaj, poligon)."""
    with zipfile.ZipFile(package(county)) as archive:
        name = next(item for item in archive.namelist() if item.endswith("__OT_KUSC_A.xml"))
        root = ElementTree.fromstring(archive.read(name))
    rows = []
    for feature in root.iter():
        if not feature.tag.endswith("}OT_KUSC_A"):
            continue
        local_id = next(n.text for n in feature.iter() if n.tag.endswith("}lokalnyId"))
        kind = next(n.text for n in feature.iter() if n.tag.endswith("}rodzaj"))
        polygons = []
        for polygon in feature.iter(f"{GML}Polygon"):
            def ring(node):  # type: ignore[no-untyped-def]
                numbers = [float(v) for v in next(node.iter(f"{GML}posList")).text.split()]
                return list(zip(numbers[0::2], numbers[1::2], strict=True))

            exterior = ring(polygon.find(f"{GML}exterior"))
            holes = [ring(node) for node in polygon.findall(f"{GML}interior")]
            polygons.append(Polygon(exterior, holes).buffer(0))
        geometry = polygons[0]
        for extra in polygons[1:]:
            geometry = geometry.union(extra)
        rows.append((local_id, kind, geometry))
    return tuple(rows)


def human(county: str) -> list[tuple[str, str, Polygon]]:
    return [row for row in reference(county) if row[1] in CEMETERY_KINDS]


@pytest.fixture()
def clean_bdot():  # type: ignore[no-untyped-def]
    with SessionLocal() as db:
        purge_bdot(db)
    yield
    with SessionLocal() as db:
        purge_bdot(db)


def imported(county: str, tmp_path: Path):  # type: ignore[no-untyped-def]
    with SessionLocal() as db:
        outcome = import_package(db, county, tmp_path, package=package(county))
    assert outcome.status == "succeeded"
    return outcome


def test_fixture_class_matches_the_documented_counts_and_kinds() -> None:
    for county, (total, people) in EXPECTED_COUNTS.items():
        assert len(reference(county)) == total and len(human(county)) == people
    kinds = {row[1] for row in reference("1261")}
    assert {"cmentarz komunalny", "cmentarz wojenny", "cmentarz wyznaniowy"} <= kinds
    assert kinds - CEMETERY_KINDS  # w klasie są też zespoły sakralne i cmentarze zwierząt: nie są importowane
    assert hashlib.sha256(zipfile.ZipFile(package("0262")).read("PL.PZGiK.337.0262/BDOT10k/PL.PZGiK.337.0262__OT_KUSC_A.xml")).hexdigest() == (
        "021de800c83e9e447971b91af87578a6bb5488e99780e17e26e600bc082a969d"
    )


@pytest.mark.parametrize("county", ["0262", "1261"])
def test_import_keeps_exactly_the_human_cemeteries_and_no_free_text(county: str, tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    outcome = imported(county, tmp_path)
    stats = outcome.stats
    assert stats["cemeteries_imported"] == len(human(county)) and stats["cemeteries_complete"] == 1
    with SessionLocal() as db:
        rows = db.execute(
            text("SELECT local_id, kind, ST_Area(geometry) AS a FROM bdot_network_features WHERE data_release_id=:id AND class_code='OT_KUSC_A'"),
            {"id": outcome.data_release_id},
        ).mappings().all()
        columns = {r[0] for r in db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name='bdot_network_features'"))}
        class_stats = db.execute(text("SELECT class_stats->'cemeteries' FROM bdot_releases WHERE data_release_id=:id"), {"id": outcome.data_release_id}).scalar_one()
    assert {r["local_id"]: r["kind"] for r in rows} == {row[0]: row[1] for row in human(county)}
    expected_area = {row[0]: row[2].area for row in human(county)}
    assert all(abs(float(r["a"]) - expected_area[r["local_id"]]) < 0.5 for r in rows)
    assert "name" not in columns and "nazwa" not in columns  # tekst wolny (nazwa) nie jest przechowywany
    assert class_stats["complete"] is True and class_stats["imported"] == len(human(county))
    assert sum(class_stats["rejected"].values()) == len(reference(county)) - len(human(county))


def test_release_imported_before_the_change_is_backfilled_and_reports_the_class_as_not_imported_until_then(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    first = imported("0262", tmp_path)
    with SessionLocal() as db:
        db.execute(text("DELETE FROM bdot_network_features WHERE data_release_id=:id AND class_code='OT_KUSC_A'"), {"id": first.data_release_id})
        db.execute(text("UPDATE bdot_releases SET class_stats = class_stats - 'cemeteries' WHERE data_release_id=:id"), {"id": first.data_release_id})
        db.commit()
        parcel = from_wkt(PARCELS["legnica_0"]["parcel_wkt"])
        ref = db.execute(text("SELECT data_release_id FROM bdot_releases WHERE data_release_id=:id"), {"id": first.data_release_id}).scalar_one()
        assert ref == first.data_release_id
        before = analyze_special_zones_cemeteries_section(db, parcel)
        assert before.status == "no_coverage" and before.reason_code == "SPECIAL_ZONES_CEMETERIES_CLASS_NOT_IMPORTED" and before.items == ()
        again = import_package(db, "0262", tmp_path, package=package("0262"))
        assert again.data_release_id == first.data_release_id and again.stats["created"] == 0
        after = analyze_special_zones_cemeteries_section(db, parcel)
        assert after.status == "available"
        third = import_package(db, "0262", tmp_path, package=package("0262"))
        assert third.stats["created"] == 0
        count = db.execute(text("SELECT count(*) FROM bdot_network_features WHERE data_release_id=:id AND class_code='OT_KUSC_A'"), {"id": first.data_release_id}).scalar_one()
        assert count == len(human("0262"))  # drugi raz nic nie jest dopisywane


def expected_for(county: str, parcel: Polygon) -> dict[str, float]:
    return {row[0]: float(parcel.distance(row[2])) for row in human(county) if parcel.distance(row[2]) <= RADIUS + 10.0}  # promień + pas tolerancji


@pytest.mark.parametrize("key", list(PARCELS))
def test_query_matches_the_independent_geometry_for_every_real_parcel(key: str, tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    case = PARCELS[key]
    imported(case["county"], tmp_path)
    parcel = from_wkt(case["parcel_wkt"])
    expected = expected_for(case["county"], parcel)
    with SessionLocal() as db:
        outcome = analyze_special_zones_cemeteries_section(db, parcel)
    assert {item.feature.feature_id: item for item in outcome.items}.keys() == expected.keys()
    for item in outcome.items:
        distance = expected[item.feature.feature_id]
        if distance <= 10:
            assert item.relation == "within_or_near" and item.distance_m is None
        else:
            assert item.relation == "outside" and item.distance_m == round_distance_m(distance) and item.distance_m > 0
    assert outcome.status == ("available" if expected else "no_match")
    if expected:
        nearest = min(expected.values())
        assert outcome.summary.near_state == ("within" if nearest <= 40 else "threshold_band" if nearest <= 60 else "beyond")
        assert outcome.summary.presence_state in {"within", "threshold_band"}


def test_real_parcels_give_each_documented_outcome(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    imported("0262", tmp_path)
    with SessionLocal() as db:
        by_key = {key: analyze_special_zones_cemeteries_section(db, from_wkt(PARCELS[key]["parcel_wkt"])) for key in ("legnica_0", "legnica_45", "legnica_200", "legnica_far")}
    assert by_key["legnica_0"].summary.near_state == "within" and by_key["legnica_0"].items[0].relation == "within_or_near"
    assert by_key["legnica_45"].summary.near_state in {"within", "threshold_band"}
    assert by_key["legnica_200"].summary.near_state == "beyond" and by_key["legnica_200"].summary.presence_state == "within"
    far = by_key["legnica_far"]
    assert far.status == "no_match" and far.reason_code == "SPECIAL_ZONES_NO_FEATURES_IN_RADIUS" and far.summary.count == 0
    assert all(o.provenance_release is not None for o in by_key.values()) if hasattr(far, "provenance_release") else True


def test_parcel_outside_every_release_is_no_coverage_and_no_release_is_no_bdot(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    parcel = from_wkt(PARCELS["legnica_0"]["parcel_wkt"])
    with SessionLocal() as db:
        empty = analyze_special_zones_cemeteries_section(db, parcel)
    assert empty.status == "no_coverage" and empty.reason_code == "SPECIAL_ZONES_CEMETERIES_NO_BDOT_RELEASE"
    imported("1261", tmp_path)
    with SessionLocal() as db:
        elsewhere = analyze_special_zones_cemeteries_section(db, parcel)  # Legnica przy wydaniu tylko dla Krakowa
    assert elsewhere.status == "no_coverage" and elsewhere.reason_code == "SPECIAL_ZONES_CEMETERIES_OUTSIDE_COVERAGE"


def test_query_timeout_and_a_partition_that_lost_its_rows_are_unavailable(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    release = imported("0262", tmp_path)
    parcel = from_wkt(PARCELS["legnica_0"]["parcel_wkt"])
    with patch.object(PostgisBdotIndex, "cemeteries", side_effect=BdotIndexTimeout("x")), SessionLocal() as db:
        timed_out = analyze_special_zones_cemeteries_section(db, parcel)
    assert timed_out.status == "unavailable" and timed_out.items == () and timed_out.summary is None
    with SessionLocal() as db:
        db.execute(text("DELETE FROM bdot_network_features WHERE data_release_id=:id AND class_code='OT_KUSC_A'"), {"id": release.data_release_id})
        db.commit()
        lost = analyze_special_zones_cemeteries_section(db, parcel)
    assert lost.status == "unavailable"  # klasa „zaimportowana”, a partycja pusta: awaria danych, nie „brak cmentarza”
    assert lost.status != "no_match"


def test_the_query_respects_the_candidate_limit_and_orders_by_distance(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    imported("1261", tmp_path)
    parcel = from_wkt(PARCELS["krakow_200"]["parcel_wkt"])
    with SessionLocal() as db:
        index = PostgisBdotIndex(db, statement_timeout_ms=3000)
        releases = index.releases_for(parcel.wkt, 5000.0)
        assert len(releases) == 1 and index.cemetery_class_imported(releases[0])
        found = index.cemeteries(releases, parcel.wkt, 5000.0, 3)
        outcome = analyze_cemeteries(parcel.wkt, index, radius_m=5000.0, candidate_limit=3)
    distances = [float(parcel.distance(f.geometry)) for f in found]
    assert len(found) == 3 and distances == sorted(distances)
    assert outcome.truncated is True and "pokazano 3 najbliższych" in " ".join(outcome.warnings)
