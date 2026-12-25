"""#359: działka przy granicy powiatów — wyniki ze wszystkich aktywnych wydań, bez podwójnego liczenia (PostGIS).

Dwa syntetyczne powiaty po obu stronach południka ``x = BORDER`` (EPSG:2180). Geometrie są wymyślone.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, box
from shapely.geometry.base import BaseGeometry
from sqlalchemy import select, text

from app.core.data_sources import get_catalog

from app.db.session import SessionLocal
from app.models.bdot10k import BdotBuilding, BdotLandCover, BdotRelease, BdotRoad
from app.models.bdot_network import BdotNetworkFeature
from app.models.bdot_powerline import BdotPowerline
from app.models.source_record import SourceRecord
from app.models.versioned import DataRelease
from app.modules.analysis.application.buildings import find_building_context
from app.modules.analysis.application.landcover import find_land_cover
from app.modules.analysis.application.powerlines import find_nearest_substation, find_power_lines
from app.modules.analysis.application.roads import find_road_context
from app.modules.analysis.application.special_zones import analyze_cemeteries
from app.modules.analysis.domain.powerlines import PowerLineSearchPlan
from app.modules.analysis.infrastructure.bdot_repository import PostgisBdotIndex
from app.modules.analysis.infrastructure.landcover import PostgisLandCoverIndex
from app.modules.imports.infrastructure.artifacts import LocalArtifactStore
from app.modules.imports.infrastructure.bdot10k.repository import SqlAlchemyBdot10kRepository
from tests.bdot_support import purge_bdot
from tests.test_building_context import PLAN as BUILDING_PLAN
from tests.test_bdot_context_e2e import _analyze_parcel, _links, _members
from tests.test_road_context import PLAN as ROAD_PLAN
from tests.test_special_zones_e2e import CPK_CASE, patch_cpk
from tests.test_terrain_e2e import CONTROL, _PREFIX, _pdf_text, _reread, cleanup_rows, client  # noqa: F401 - fixtures pytest

pytestmark = pytest.mark.integration

X, Y = 500_000.0, 500_000.0
BORDER = X + 1000.0
# Działka 40 x 40 m, 10 m na zachód od granicy.
PARCEL = box(BORDER - 50, Y, BORDER - 10, Y + 40)
WEST, EAST = "9901", "9902"
_VERSION = datetime(2026, 1, 1, tzinfo=timezone.utc)


def west_extent(edge: float = BORDER) -> BaseGeometry:
    return box(X - 9000, Y - 9000, edge, Y + 9000)


def east_extent(edge: float = BORDER) -> BaseGeometry:
    return box(edge, Y - 9000, X + 9000, Y + 9000)


def _wkt(geometry: BaseGeometry) -> str:
    return f"SRID=2180;{geometry.wkt}"


def _multi_polygon(geometry: BaseGeometry) -> str:
    return _wkt(geometry if geometry.geom_type == "MultiPolygon" else MultiPolygon([geometry]))


def county(session, teryt: str, extent: BaseGeometry, *, active: bool = True, as_of: date = date(2026, 6, 1),
           roads=(), buildings=(), lines=(), cemeteries=(), substations=(), cover=(), imported=("powerlines", "cemeteries", "substations", "land_cover")) -> int:
    source = SqlAlchemyBdot10kRepository(session, get_catalog().get("bdot10k"), LocalArtifactStore(Path("."))).ensure_source_row()
    release = DataRelease(
        data_source_id=source.id, version_label=f"syntetyczne-{teryt}-{as_of}-{int(active)}", is_active=active,
        scope_key=f"powiat:{teryt}", published_at=_VERSION,
    )
    session.add(release)
    session.flush()
    counts = {"land_cover": len(cover), "powerlines": len(lines), "cemeteries": len(cemeteries), "substations": len(substations)}
    session.add(
        BdotRelease(
            data_release_id=release.id, teryt_powiat=teryt, package_name=f"{teryt}.zip", package_sha256=teryt * 16,
            data_as_of=as_of, road_count=len(roads), building_count=len(buildings),
            class_stats={name: {"imported": count, "complete": name in imported} for name, count in counts.items()},
            extent=_multi_polygon(extent),
        )
    )
    for local_id, line in roads:
        session.add(BdotRoad(data_release_id=release.id, local_id=local_id, existence_category="eksploatowany",
                             feature_version_at=_VERSION, geometry=_wkt(MultiLineString([line]))))
    for local_id, polygon in buildings:
        session.add(BdotBuilding(data_release_id=release.id, local_id=local_id, existence_category="eksploatowany",
                                 feature_version_at=_VERSION, area_sqm=polygon.area, geometry=_multi_polygon(polygon)))
    for local_id, line in lines:
        session.add(BdotPowerline(data_release_id=release.id, local_id=local_id, kind="linia elektroenergetyczna wysokiego napięcia",
                                  existence_category="eksploatowany", geometry=_wkt(MultiLineString([line]))))
    for class_code, features in (("OT_KUSC_A", cemeteries), ("OT_KUPG_P", substations)):
        for local_id, geometry in features:
            session.add(BdotNetworkFeature(data_release_id=release.id, class_code=class_code, local_id=local_id,
                                           kind="cmentarz" if class_code == "OT_KUSC_A" else "podstacja", geometry=_wkt(geometry)))
    for local_id, class_code, kind, polygon in cover:
        session.add(BdotLandCover(data_release_id=release.id, local_id=local_id, class_code=class_code, kind=kind,
                                  geometry=_multi_polygon(polygon)))
    session.flush()
    return release.id


@pytest.fixture()
def session():
    with SessionLocal() as db:
        purge_bdot(db)
        yield db
        db.rollback()
        purge_bdot(db)


def index_of(session) -> PostgisLandCoverIndex:
    session.commit()
    return PostgisLandCoverIndex(session, statement_timeout_ms=10_000)


def road(local_id: str, x: float) -> tuple[str, LineString]:
    return local_id, LineString([(x, Y - 100), (x, Y + 140)])


def house(local_id: str, x: float, y: float = Y + 10) -> tuple[str, BaseGeometry]:
    return local_id, box(x, y, x + 10, y + 10)


FILLER_ROAD = road("daleka", X - 5000)
FILLER_HOUSE = house("daleki", X - 5000)


def test_the_nearest_road_in_the_neighbouring_county_is_found_and_both_releases_are_reported(session) -> None:
    county(session, WEST, west_extent(), roads=[road("zachodnia", BORDER - 450)], as_of=date(2026, 6, 1))
    county(session, EAST, east_extent(), roads=[road("wschodnia", BORDER + 30)], as_of=date(2026, 3, 1))
    outcome = find_road_context(PARCEL.wkt, index_of(session), ROAD_PLAN)

    assert outcome.status == "available" and outcome.nearest.road_id == "wschodnia"
    assert outcome.nearest.distance_m == pytest.approx(40.0)
    assert outcome.search_area_within_coverage is True
    assert [item.teryt_powiat for item in outcome.releases] == [WEST, EAST] and outcome.release.teryt_powiat == WEST
    assert any("różnym stanie danych" in text and "2026-03-01" in text for text in outcome.warnings)


def test_buildings_are_counted_across_the_border_and_a_duplicate_only_once(session) -> None:
    across = house("po-drugiej-stronie", BORDER + 5)
    on_border = house("na-granicy", BORDER - 5, Y - 30)
    county(session, WEST, west_extent(), buildings=[house("nasz", BORDER - 90), on_border])
    county(session, EAST, east_extent(), buildings=[across, on_border, ("inny-identyfikator", box(BORDER - 89.8, Y + 10.2, BORDER - 80, Y + 20))])
    outcome = find_building_context(PARCEL.wkt, index_of(session), BUILDING_PLAN)

    assert outcome.status == "available" and outcome.search_area_within_coverage is True
    largest = max(outcome.metrics.buffers, key=lambda ring: ring.radius_m)
    assert largest.count == 3  # nasz, na granicy (raz), po drugiej stronie; kopia o innym identyfikatorze odpada


def test_a_search_area_reaching_past_both_counties_stays_partial(session) -> None:
    county(session, WEST, box(X - 9000, Y - 9000, BORDER, Y + 60), roads=[FILLER_ROAD])
    county(session, EAST, box(BORDER, Y - 9000, X + 9000, Y + 60), roads=[road("wschodnia", BORDER + 30)])
    outcome = find_road_context(PARCEL.wkt, index_of(session), ROAD_PLAN)

    assert outcome.search_area_within_coverage is False
    assert [item.teryt_powiat for item in outcome.releases] == [WEST, EAST]
    assert outcome.nearest.road_id == "wschodnia"


@pytest.mark.parametrize("active", [None, False], ids=["sasiad-niezaimportowany", "wydanie-nieaktywne"])
def test_a_missing_or_inactive_neighbour_is_partial_and_not_used(session, active) -> None:
    county(session, WEST, west_extent(), roads=[road("zachodnia", BORDER - 90)], buildings=[FILLER_HOUSE])
    if active is False:
        county(session, EAST, east_extent(), active=False, roads=[road("wschodnia", BORDER + 30)])
    index = index_of(session)
    roads = find_road_context(PARCEL.wkt, index, ROAD_PLAN)
    buildings = find_building_context(PARCEL.wkt, index, BUILDING_PLAN)

    assert roads.search_area_within_coverage is False and roads.nearest.road_id == "zachodnia"
    assert buildings.search_area_within_coverage is False and buildings.reason_code == "SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE"
    assert [item.teryt_powiat for item in roads.releases] == [WEST]


@pytest.mark.parametrize(
    ("west_edge", "east_edge", "covered"),
    [(BORDER, BORDER + 0.8, True), (BORDER + 2.0, BORDER, True), (BORDER, BORDER + 3.0, False)],
    ids=["szczelina-0.8m", "nakladka-2m", "luka-3m"],
)
def test_only_a_rounding_sliver_on_the_shared_border_is_treated_as_covered(session, west_edge, east_edge, covered) -> None:
    county(session, WEST, west_extent(west_edge), roads=[FILLER_ROAD])
    county(session, EAST, east_extent(east_edge), roads=[road("wschodnia", BORDER + 30)])
    outcome = find_road_context(PARCEL.wkt, index_of(session), ROAD_PLAN)

    assert outcome.search_area_within_coverage is covered and outcome.nearest.road_id == "wschodnia"


def test_an_empty_partition_of_the_neighbour_is_a_failure_and_never_nothing_found(session) -> None:
    county(session, WEST, west_extent(), roads=[FILLER_ROAD])
    east = county(session, EAST, east_extent(), roads=[road("wschodnia", BORDER + 30)])
    session.execute(text("DELETE FROM bdot_roads WHERE data_release_id = :id"), {"id": east})
    outcome = find_road_context(PARCEL.wkt, index_of(session), ROAD_PLAN)

    assert outcome.status == "unavailable" and outcome.nearest is None


def test_power_lines_substations_and_cemeteries_of_the_neighbour_are_found_once(session) -> None:
    line = ("linia", LineString([(BORDER + 20, Y - 500), (BORDER + 20, Y + 500)]))
    cemetery = ("cmentarz", box(BORDER + 40, Y, BORDER + 90, Y + 40))
    substation = ("stacja", Point(BORDER + 60, Y + 20))
    county(session, WEST, west_extent(), lines=[line], cemeteries=[cemetery], substations=[substation])
    county(
        session, EAST, east_extent(),
        lines=[line, ("linia-wschodnia", LineString([(BORDER + 100, Y - 500), (BORDER + 100, Y + 500)]))],
        cemeteries=[cemetery, ("cmentarz-wschodni", box(BORDER + 150, Y, BORDER + 190, Y + 40))],
        substations=[substation, ("stacja-blizsza", Point(BORDER + 5, Y + 20))],
    )
    index = index_of(session)
    lines = find_power_lines(PARCEL.wkt, index, PowerLineSearchPlan(radius_m=200.0))
    substations = find_nearest_substation(PARCEL.wkt, index, radius_m=2000)
    cemeteries = analyze_cemeteries(PARCEL.wkt, index, radius_m=500, candidate_limit=10)

    assert [item.line_id for item in lines.lines] == ["linia", "linia-wschodnia"]
    assert lines.lines[0].distance_m == pytest.approx(30.0)
    assert substations.nearest.feature_id == "stacja-blizsza" and len(substations.releases) == 2
    assert [item.feature.feature_id for item in cemeteries.items] == ["cmentarz", "cmentarz-wschodni"] and len(cemeteries.releases) == 2


def test_land_cover_of_two_counties_is_complete_and_never_counted_twice(session) -> None:
    # Zasięgi nakładają się o 2 m i oba powiaty opisują ten pas — udziały nie mogą przekroczyć 100%.
    county(session, WEST, west_extent(BORDER + 1), cover=[("pole", "OT_PTTR_A", "uprawa", box(X - 9000, Y - 9000, BORDER + 1, Y + 9000))])
    county(session, EAST, east_extent(BORDER - 1),
           cover=[("las", "OT_PTLZ_A", "las", box(BORDER - 1, Y - 9000, X + 9000, Y + 9000))])
    outcome = find_land_cover(PARCEL.wkt, index_of(session))

    assert outcome.status == "available" and outcome.search_area_within_coverage is True
    zones: dict[str, float] = {}
    for item in outcome.measurements:
        zones[item.zone] = zones.get(item.zone, 0.0) + item.area_sqm / item.zone_area_sqm
    assert zones == {"parcel": pytest.approx(1.0), "surroundings": pytest.approx(1.0)}
    assert outcome.forest is not None and outcome.forest.distance_m == pytest.approx(9.0)
    assert [item.teryt_powiat for item in outcome.releases] == [WEST, EAST]


def test_a_parcel_inside_one_county_uses_only_that_release(session) -> None:
    county(session, WEST, west_extent(X + 8000), roads=[road("zachodnia", BORDER - 90)])
    county(session, EAST, east_extent(X + 8000), roads=[road("wschodnia", X + 8100)])
    index = PostgisBdotIndex(session, statement_timeout_ms=10_000)
    session.commit()
    outcome = find_road_context(PARCEL.wkt, index, ROAD_PLAN)

    assert [item.teryt_powiat for item in outcome.releases] == [WEST] and outcome.warnings == ()


def test_both_releases_reach_the_api_the_source_records_the_reread_the_pdf_and_the_audit_package(
    session, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_cpk(monkeypatch, CPK_CASE)  # sekcja stref ochronnych (z cmentarzami) jest w testach domyślnie wyłączona
    west, south, east, north = CONTROL.bounds
    edge = east + 10.0
    common = {"cover": [], "lines": [], "cemeteries": [], "substations": []}
    ids = []
    for teryt, extent, x, as_of in (
        (WEST, box(west - 9000, south - 9000, edge, north + 9000), west - 40, date(2026, 6, 1)),
        (EAST, box(edge, south - 9000, east + 9000, north + 9000), edge + 5, date(2026, 3, 1)),
    ):
        cover = [(f"pole-{teryt}", "OT_PTTR_A", "uprawa", extent)]
        ids.append(
            county(session, teryt, extent, as_of=as_of, **{**common, "cover": cover},
                   roads=[(f"droga-{teryt}", LineString([(x, south - 100), (x, north + 100)]))],
                   buildings=[(f"dom-{teryt}", box(x - 3, south, x + 3, south + 10))])
        )
    session.commit()

    response, _ = _analyze_parcel(f"{_PREFIX}GRANICA_{uuid4().hex[:6]}", CONTROL.wkt)

    assert response.status_code == 200, response.text
    body = response.json()
    for key in ("road_context", "neighbour_buildings", "power_lines", "land_cover"):
        assert [item["data_release_id"] for item in body[key]["releases"]] == ids, key
    assert body["road_context"]["nearest"]["road_id"] == f"droga-{EAST}"
    assert [item["data_release_id"] for item in body["special_zones"]["cemeteries"]["releases"]] == ids
    assert {item["data_release_id"] for item in body["sources"] if item.get("data_release_id") in ids} == set(ids)
    with SessionLocal() as db:
        saved = db.scalars(select(SourceRecord).where(SourceRecord.analysis_id == body["analysis_id"])).all()
    assert {item.data_release_id for item in saved if item.data_release_id in ids} == set(ids)
    reread = _reread(body["analysis_id"])
    assert reread["road_context"] == body["road_context"] and reread["land_cover"] == body["land_cover"]

    links = _links(body["analysis_id"])
    report = _pdf_text(client.get(links["report_url"]).content)
    assert "Wydania danych (2 powiatów)" in report and f"powiat {EAST}" in report and EAST * 16 in report.replace("\n", "")
    members = _members(client.get(links["audit_package_url"]).content)
    for teryt in (WEST, EAST):
        assert teryt * 16 in members["analysis.json"].decode()
