"""#313: najbliższa podstacja BDOT10k w sekcji linii energetycznych — domena, przypadek użycia, kontrakt i import prawdziwej paczki.

Oczekiwania dla działki ``141801_4.0701.23/8`` (Góra Kalwaria) liczy test niezależnie od aplikacji: ``gml:posList`` czytane z
zamrożonej paczki i odległości Shapely. OnGeo NIE było odpytywane (nie ma publicznego, dozwolonego kanału) — porównanie z OnGeo
pozostaje nieweryfikowane; zob. ADR-071 i ``docs/current_state.md``.
"""

from __future__ import annotations

import json
import re
import zipfile
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from shapely import from_wkt
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from sqlalchemy import text

from app.db.session import SessionLocal
from app.modules.analysis.application.bdot_ports import BdotIndexTimeout
from app.modules.analysis.application.powerlines import find_power_lines
from app.modules.analysis.composition import analyze_power_lines
from app.modules.analysis.domain.powerlines import (
    REASON_SUBSTATIONS_NOT_IMPORTED,
    PowerLineSearchPlan,
    SubstationCandidate,
    nearest_substation,
    round_substation_distance,
)
from app.modules.analysis.infrastructure.bdot_repository import PostgisBdotIndex
from app.schemas.power_lines import NearestSubstationResult, PowerLinesResult
from app.services.power_lines import build_power_lines, power_lines_from_snapshot
from tests.bdot_support import import_package, purge_bdot
from tests.test_power_lines_context import WKT, FakeIndex, _line

PLAN = PowerLineSearchPlan(radius_m=200.0, candidate_limit=3, substation_radius_m=5000.0)


def _sub(feature_id: str, distance: float, kind: str = "area") -> SubstationCandidate:
    return SubstationCandidate(feature_id=feature_id, distance_m=distance, geometry_kind=kind, intersects=distance == 0.0)  # type: ignore[arg-type]


def test_distance_is_rounded_to_10_m_and_never_negative() -> None:
    assert round_substation_distance(1412.27) == 1410.0
    assert round_substation_distance(1416.0) == 1420.0
    assert round_substation_distance(4.9) == 0.0 and round_substation_distance(6.0) == 10.0
    with pytest.raises(ValueError):
        round_substation_distance(-0.1)


def test_nearest_is_deterministic_and_none_for_an_empty_list() -> None:
    assert nearest_substation([]) is None  # brak kandydata to None, nie 0
    best = nearest_substation([_sub("b", 100.0), _sub("a", 100.0), _sub("c", 90.0, "point")])
    assert best is not None and best.feature_id == "c"
    assert nearest_substation([_sub("b", 100.0), _sub("a", 100.0)]).feature_id == "a"  # type: ignore[union-attr]


def test_available_substation_is_reported_next_to_available_lines() -> None:
    outcome = find_power_lines(WKT, FakeIndex(lines=[_line("l1", 4.0)], substations=[_sub("s2", 2500.0), _sub("s1", 1412.27, "point")]), PLAN)
    assert outcome.status == "available"
    section = build_power_lines(outcome)
    sub = section.nearest_substation
    assert sub is not None and sub.status == "available" and sub.feature_id == "s1" and sub.geometry_kind == "point"
    assert sub.distance_m == 1410.0 and sub.tolerance_m == 10.0 and sub.radius_m == 5000.0
    assert "najbliższa w kraju" in sub.interpretation_note and "±10 m" in sub.interpretation_note
    assert not any(name in sub.model_dump() for name in ("area_sqm", "share_pct", "overlap_m2"))  # brak precyzji ewidencyjnej


def test_no_match_in_a_covered_radius_is_not_proof_of_no_substation() -> None:
    sub = build_power_lines(find_power_lines(WKT, FakeIndex(), PLAN)).nearest_substation
    assert sub is not None and sub.status == "no_match" and sub.reason_code == "SEARCH_RADIUS_EXHAUSTED"
    assert sub.distance_m is None and sub.feature_id is None  # null, nie 0
    assert any("nie dowodzi braku podstacji" in w for w in sub.warnings)


def test_partial_coverage_marks_the_result_and_warns_that_a_closer_one_may_exist() -> None:
    empty = build_power_lines(find_power_lines(WKT, FakeIndex(covered=False), PLAN)).nearest_substation
    assert empty is not None and empty.status == "no_match" and empty.reason_code == "SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE"
    found = build_power_lines(find_power_lines(WKT, FakeIndex(covered=False, substations=[_sub("s", 3000.0)]), PLAN)).nearest_substation
    assert found is not None and found.status == "available" and found.search_area_within_coverage is False
    assert any("mogłaby być bliższa" in w for w in found.warnings)


def test_release_without_the_classes_is_no_coverage_never_no_substation() -> None:
    outcome = find_power_lines(WKT, FakeIndex(lines=[_line("l1", 4.0)], substation_class_ok=False), PLAN)
    sub = build_power_lines(outcome).nearest_substation
    assert outcome.status == "available"  # linie niezależne od klas podstacji
    assert sub is not None and sub.status == "no_coverage" and sub.reason_code == REASON_SUBSTATIONS_NOT_IMPORTED
    assert sub.distance_m is None


@pytest.mark.parametrize(("active", "reason"), [(True, "OUTSIDE_COVERAGE"), (False, "NO_ACTIVE_RELEASE")])
def test_parcel_without_a_release_is_no_coverage(active: bool, reason: str) -> None:
    sub = build_power_lines(find_power_lines(WKT, FakeIndex(release=None, active=active), PLAN)).nearest_substation
    assert sub is not None and sub.status == "no_coverage" and sub.reason_code == reason


def test_source_error_is_unavailable_and_does_not_break_the_lines() -> None:
    error = BdotIndexTimeout("x")
    outcome = find_power_lines(WKT, FakeIndex(lines=[_line("l1", 4.0)], substation_error=error), PLAN)
    sub = build_power_lines(outcome).nearest_substation
    assert outcome.status == "available"
    assert sub is not None and sub.status == "unavailable" and sub.reason_code == error.reason_code and sub.distance_m is None
    both = build_power_lines(find_power_lines(WKT, FakeIndex(error=error, substation_error=error), PLAN))
    assert both.status == "unavailable" and both.nearest_substation is not None and both.nearest_substation.status == "unavailable"


def test_contract_rejects_inconsistent_substation_blocks() -> None:
    with pytest.raises(ValidationError):
        NearestSubstationResult(status="available")  # bez odległości
    with pytest.raises(ValidationError):
        NearestSubstationResult(status="no_match", reason_code="X", distance_m=0.0)  # null ≠ 0
    with pytest.raises(ValidationError):
        NearestSubstationResult(status="unavailable")  # bez reason_code
    ok = NearestSubstationResult(status="available", distance_m=0.0, feature_id="s", geometry_kind="area")
    assert ok.distance_m == 0.0  # 0 jest wartością (działka przecina podstację), a nie brakiem


def test_snapshot_before_the_change_has_no_substation_block_not_a_fake_none_found() -> None:
    section = build_power_lines(find_power_lines(WKT, FakeIndex(lines=[_line("l1", 4.0)], substations=[_sub("s", 10.0)]), PLAN))
    raw = json.loads(section.model_dump_json())
    raw.pop("nearest_substation")
    legacy = power_lines_from_snapshot(raw)
    assert legacy.nearest_substation is None
    assert PowerLinesResult.model_validate(json.loads(section.model_dump_json())).nearest_substation is not None


# --- prawdziwa paczka powiatu 1418 (Góra Kalwaria), działka 141801_4.0701.23/8 -------------------------------------------------------

DIR = Path(__file__).parent / "fixtures/source_contracts"
PACKAGE = DIR / "bdot10k_substations/1418/1418_GML.zip"
PARCEL = from_wkt((DIR / "bdot_land_cover/1418/uldk_response.txt").read_text(encoding="utf-8").split(";", 1)[1].strip())
PREFIX = "PL.PZGiK.330.1418/BDOT10k/PL.PZGiK.330.1418__"


def _blocks(member: str, tag: str) -> list[str]:
    with zipfile.ZipFile(PACKAGE) as archive:
        xml = archive.read(PREFIX + member + ".xml").decode("utf-8")
    return re.findall(rf"<ot:{tag} .*?</ot:{tag}>", xml, re.S)


@lru_cache(maxsize=1)
def reference_lines() -> tuple[tuple[str, float], ...]:
    """Istniejące linie OT_SULN_L w 200 m od działki — niezależnie od aplikacji (regex po GML + Shapely)."""
    rows = []
    for block in _blocks("OT_SULN_L", "OT_SULN_L"):
        existence = re.search(r"<ot:kategoriaIstnienia>([^<]*)", block)
        if existence is None or existence.group(1) != "eksploatowany":
            continue
        segments = []
        for pos in re.findall(r"<gml:posList>([^<]*)</gml:posList>", block):
            numbers = [float(v) for v in pos.split()]
            segments.append(LineString(list(zip(numbers[0::2], numbers[1::2], strict=True))))
        distance = PARCEL.distance(unary_union(segments))
        if distance <= 200.0:
            rows.append((re.search(r"<ot:lokalnyId>([^<]*)", block).group(1), distance))  # type: ignore[union-attr]
    return tuple(sorted(rows, key=lambda row: row[1]))


@lru_cache(maxsize=1)
def reference_substations() -> tuple[tuple[str, str, float], ...]:
    rows = []
    for member in ("OT_KUPG_A", "OT_KUPG_P"):
        for block in _blocks(member, member):
            if "<ot:rodzaj>podstacja elektroenergetyczna</ot:rodzaj>" not in block:
                continue
            geoms: list[Polygon | Point] = [
                Polygon(list(zip(*(iter(float(v) for v in pos.split()),) * 2, strict=True)))
                for pos in re.findall(r"<gml:posList>([^<]*)</gml:posList>", block)
            ]
            geoms += [Point(*(float(v) for v in pos.split())) for pos in re.findall(r"<gml:pos>([^<]*)</gml:pos>", block)]
            rows.append((re.search(r"<ot:lokalnyId>([^<]*)", block).group(1), member, PARCEL.distance(unary_union(geoms))))  # type: ignore[union-attr]
    return tuple(sorted(rows, key=lambda row: row[2]))


def test_independent_expectation_for_parcel_23_8() -> None:
    lines = reference_lines()
    assert len(lines) == 4 and round(lines[0][1], 2) == 4.16  # średnie napięcie, 4,16 m od działki
    substations = reference_substations()
    assert len(substations) == 14 and round(substations[0][2], 2) == 1412.27
    assert round_substation_distance(substations[0][2]) == 1410.0
    assert sum(1 for row in substations if row[2] <= 5000.0) == 4  # dwie pary obszar+punkt w promieniu 5 km


@pytest.fixture()
def clean_bdot():  # type: ignore[no-untyped-def]
    with SessionLocal() as db:
        purge_bdot(db)
    yield
    with SessionLocal() as db:
        purge_bdot(db)


@pytest.mark.integration
def test_import_keeps_exactly_the_substations_and_the_query_matches_the_independent_geometry(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    with SessionLocal() as db:
        outcome = import_package(db, "1418", tmp_path, package=PACKAGE)
    assert outcome.status == "succeeded"
    assert outcome.stats["substations_imported"] == 14 and outcome.stats["substations_complete"] == 1
    with SessionLocal() as db:
        rows = db.execute(
            text("SELECT local_id, class_code, kind FROM bdot_network_features WHERE data_release_id=:id AND class_code IN ('OT_KUPG_A','OT_KUPG_P')"),
            {"id": outcome.data_release_id},
        ).mappings().all()
        class_stats = db.execute(text("SELECT class_stats->'substations' FROM bdot_releases WHERE data_release_id=:id"), {"id": outcome.data_release_id}).scalar_one()
        section = build_power_lines(analyze_power_lines(db, PARCEL))
    assert {(r["local_id"], r["class_code"]) for r in rows} == {(r[0], r[1]) for r in reference_substations()}
    assert {r["kind"] for r in rows} == {"podstacja elektroenergetyczna"}  # zakłady produkcyjne itd. odrzucone
    assert class_stats["complete"] is True and class_stats["imported"] == 14
    assert class_stats["area"]["rejected"]["not_a_substation"] > 100  # inne rodzaje kompleksu: odrzucone z powodem
    # linie: liczba i odległości zgodne z niezależnym odczytem GML (tolerancja 1 cm)
    assert section.status == "available" and section.summary is not None
    assert [round(item.distance_m, 2) for item in section.lines] == [round(row[1], 2) for row in reference_lines()]
    assert {item.line_id for item in section.lines} == {row[0] for row in reference_lines()}
    # podstacja: najbliższa z niezależnego odczytu, zaokrąglona do 10 m
    nearest = section.nearest_substation
    expected = reference_substations()[0]
    assert nearest is not None and nearest.status == "available" and nearest.feature_id == expected[0]
    assert nearest.distance_m == round_substation_distance(expected[2]) == 1410.0
    assert nearest.geometry_kind == ("area" if expected[1] == "OT_KUPG_A" else "point")


@pytest.mark.integration
def test_release_imported_before_the_change_reports_no_coverage_and_is_backfilled_in_place(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    with SessionLocal() as db:
        first = import_package(db, "1418", tmp_path, package=PACKAGE)
        db.execute(text("DELETE FROM bdot_network_features WHERE data_release_id=:id AND class_code IN ('OT_KUPG_A','OT_KUPG_P')"), {"id": first.data_release_id})
        db.execute(text("UPDATE bdot_releases SET class_stats = class_stats - 'substations' WHERE data_release_id=:id"), {"id": first.data_release_id})
        db.commit()
        before = build_power_lines(analyze_power_lines(db, PARCEL))
        assert before.status == "available"  # linie działają bez klas podstacji
        assert before.nearest_substation is not None and before.nearest_substation.status == "no_coverage"
        assert before.nearest_substation.reason_code == REASON_SUBSTATIONS_NOT_IMPORTED and before.nearest_substation.distance_m is None
        again = import_package(db, "1418", tmp_path, package=PACKAGE)
        assert again.data_release_id == first.data_release_id and again.stats["created"] == 0
        after = build_power_lines(analyze_power_lines(db, PARCEL))
        assert after.nearest_substation is not None and after.nearest_substation.status == "available"
        third = import_package(db, "1418", tmp_path, package=PACKAGE)
        assert third.stats["created"] == 0
        count = db.execute(text("SELECT count(*) FROM bdot_network_features WHERE data_release_id=:id AND class_code IN ('OT_KUPG_A','OT_KUPG_P')"), {"id": first.data_release_id}).scalar_one()
        assert count == 14  # drugi raz nic nie jest dopisywane


@pytest.mark.integration
def test_timeout_and_a_partition_that_lost_its_rows_are_unavailable_not_no_substation(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    with SessionLocal() as db:
        release = import_package(db, "1418", tmp_path, package=PACKAGE)
    with patch.object(PostgisBdotIndex, "substations", side_effect=BdotIndexTimeout("x")), SessionLocal() as db:
        timed_out = build_power_lines(analyze_power_lines(db, PARCEL)).nearest_substation
    assert timed_out is not None and timed_out.status == "unavailable" and timed_out.distance_m is None
    with SessionLocal() as db:
        db.execute(text("DELETE FROM bdot_network_features WHERE data_release_id=:id AND class_code IN ('OT_KUPG_A','OT_KUPG_P')"), {"id": release.data_release_id})
        db.commit()
        emptied = build_power_lines(analyze_power_lines(db, PARCEL)).nearest_substation
    assert emptied is not None and emptied.status == "unavailable" and emptied.reason_code == "EMPTY_PARTITION"


@pytest.mark.integration
def test_parcel_outside_every_release_is_no_coverage(tmp_path: Path, clean_bdot) -> None:  # type: ignore[no-untyped-def]
    far = from_wkt("POLYGON((200000 300000, 200030 300000, 200030 300030, 200000 300030, 200000 300000))")
    with SessionLocal() as db:
        import_package(db, "1418", tmp_path, package=PACKAGE)
        sub = build_power_lines(analyze_power_lines(db, far)).nearest_substation
    assert sub is not None and sub.status == "no_coverage" and sub.reason_code == "OUTSIDE_COVERAGE" and sub.distance_m is None
