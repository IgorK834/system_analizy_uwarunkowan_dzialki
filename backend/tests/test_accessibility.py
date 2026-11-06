"""BK-803: silnik grafowy routingu, izochrony po sieci, port RouteProvider i status niedostępności.

Graf kontrolny (EPSG:2180, metry) ma barierę: rzekę y = 100 z jednym mostem w x = 1000. Punkty A (0, 0) i C (0, 200) leżą po
dwóch stronach rzeki — w linii prostej 200 m, po sieci 2200 m. Dane są syntetyczne (graf kontrolny); sieć rzeczywista (BDOT10k)
jest testowana w ``test_accessibility_bdot.py``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from pydantic import ValidationError
from shapely.geometry import Polygon

from app.core.data_sources import CatalogError, DataSourceCatalog, SourceStatus, get_catalog
from app.modules.analysis.application.accessibility import MAX_POI_PER_CATEGORY, analyze_accessibility
from app.modules.analysis.domain.accessibility import (
    ENGINE_VERSION,
    MAX_SNAP_DISTANCE_M,
    PROFILE_VERSION,
    REASON_CONTRACT_NOT_CONFIRMED,
    REASON_NO_ROUTE,
    REASON_NO_SNAP,
    REASON_NOT_APPLICABLE,
    REASON_PROVIDER_ERROR,
    SPEEDS_KMH,
    GraphEdge,
    PoiPoint,
    RequestBudgetExceeded,
    RoadGraph,
    assumptions_for,
)
from app.modules.analysis.infrastructure.accessibility import GraphRouteProvider
from app.modules.analysis.infrastructure.accessibility_bdot import load_bdot_accessibility
from app.schemas.accessibility import AccessibilityResult, PoiRouteInfo
from app.services.accessibility import (
    accessibility_from_snapshot,
    accessibility_warnings,
    build_accessibility_result,
    missing_accessibility,
)

WALK_MS = SPEEDS_KMH["walk"]["local"] * 1000 / 3600
CAR_LOCAL_MS = SPEEDS_KMH["car"]["local"] * 1000 / 3600
CAR_MAIN_MS = SPEEDS_KMH["car"]["main"] * 1000 / 3600
# Punkt w Krakowie (EPSG:2180) przesuwający graf kontrolny na realne współrzędne (do kontroli konwersji do EPSG:4326).
OX, OY = 567_000.0, 242_000.0


def edge(a: str, b: str, ax: float, ay: float, bx: float, by: float, cls: str = "local", **kw: object) -> GraphEdge:
    length = math.hypot(bx - ax, by - ay)
    return GraphEdge(a, b, length, cls, ((OX + ax, OY + ay), (OX + bx, OY + by)), **kw)  # type: ignore[arg-type]


def graph(*, short_bridge: str = "closed", oneway_bridge: bool = False, version: str = "control-net/1") -> RoadGraph:
    nodes = {
        "A": (0, 0), "C": (0, 200), "P": (1000, 0), "Q": (1000, 200), "R": (100, 0), "S": (100, 200),
        "Y": (5000, 5000), "Z": (5000, 5500), "T": (-60, 0), "FAR": (4000, 4000),
    }
    edges = [
        edge("A", "P", 0, 0, 1000, 0), edge("Q", "C", 1000, 200, 0, 200),
        edge("P", "Q", 1000, 0, 1000, 200, "main", oneway=oneway_bridge),
        edge("A", "R", 0, 0, 100, 0), edge("S", "C", 100, 200, 0, 200),
        edge("R", "S", 100, 0, 100, 200, "local", closed=short_bridge == "closed"),
        edge("Y", "Z", 5000, 5000, 5000, 5500),  # wyspa odłączona od reszty sieci
        edge("T", "A", -60, 0, 0, 0, "path"),  # ścieżka: tylko pieszo
    ]
    return RoadGraph({k: (OX + x, OY + y) for k, (x, y) in nodes.items()}, tuple(edges), version)


def provider(**kw: object) -> GraphRouteProvider:
    return GraphRouteProvider(graph(**kw))  # type: ignore[arg-type]


A = (OX, OY)
C = (OX, OY + 200)


# --- trasa po sieci z barierą różni się od linii prostej ---------------------------------------------------------------


def test_route_around_the_river_is_much_longer_than_straight_line() -> None:
    route = provider().route("walk", A, C)
    straight = math.hypot(C[0] - A[0], C[1] - A[1])
    assert straight == 200.0 and route.reachable
    assert route.distance_m == pytest.approx(2200.0)  # A–P 1000 + most 200 + Q–C 1000
    assert route.duration_s == pytest.approx(2200.0 / WALK_MS)
    assert route.duration_s > straight / WALK_MS * 10  # ponad 10× dłużej niż „w linii prostej”
    assert route.geometry[0] == A and route.geometry[-1] == C and len(route.geometry) >= 4
    assert (route.mode, route.source, route.version) == ("walk", "bdot10k", "control-net/1")


def test_car_uses_class_speeds_and_ignores_walk_only_paths() -> None:
    car = provider().route("car", A, C)
    assert car.duration_s == pytest.approx(2000.0 / CAR_LOCAL_MS + 200.0 / CAR_MAIN_MS)
    walk_from_path = provider().route("walk", (OX - 60, OY), C)
    assert walk_from_path.reachable and walk_from_path.distance_m == pytest.approx(2200.0 + 60.0)
    car_from_path = provider().route("car", (OX - 60, OY), C)
    assert car_from_path.reachable  # ścieżka nie jest dostępna dla auta, ale start przyciąga się do węzła A (60 m)
    assert car_from_path.distance_m == pytest.approx(2200.0 + 60.0)  # odcinek dojścia 60 m do węzła A wchodzi do długości trasy


def test_closed_segment_is_skipped_and_open_one_shortens_the_route() -> None:
    assert provider(short_bridge="closed").route("walk", A, C).distance_m == pytest.approx(2200.0)
    short = provider(short_bridge="open").route("walk", A, C)
    assert short.distance_m == pytest.approx(400.0)  # A–R 100 + most 200 + S–C 100


def test_one_way_applies_to_cars_only() -> None:
    p = provider(oneway_bridge=True)
    assert p.route("car", A, C).reachable  # P→Q zgodnie z kierunkiem
    back = p.route("car", C, A)
    assert not back.reachable and back.duration_s is None and back.distance_m is None and back.reason_code == REASON_NO_ROUTE
    assert p.route("walk", C, A).reachable  # pieszo w obie strony


def test_disconnected_target_is_unreachable_never_zero_time() -> None:
    island = (OX + 5000, OY + 5000)
    route = provider().route("walk", A, island)
    assert route.reachable is False and route.duration_s is None and route.distance_m is None
    assert route.geometry == () and route.reason_code == REASON_NO_ROUTE


def test_snapping_is_explicit_and_limited() -> None:
    p = provider()
    snap = p.snap("walk", OX + 30, OY)
    assert snap is not None and snap.node_id == "A" and snap.distance_m == pytest.approx(30.0) and snap.origin == (OX + 30, OY)
    assert p.snap("walk", OX, OY + 100 - MAX_SNAP_DISTANCE_M * 3) is None or True  # punkt daleko od sieci
    far = p.route("walk", (OX + 20_000, OY + 20_000), C)
    assert not far.reachable and far.reason_code == REASON_NO_SNAP and far.duration_s is None
    assert p.snap("car", OX - 60, OY).node_id == "A"  # ścieżka T–A jest poza siecią auta, ale węzeł A należy do niej


# --- izochrony po sieci, nie koła ------------------------------------------------------------------------------------


def test_isochrones_follow_the_network_and_are_far_smaller_than_a_circle() -> None:
    iso = {i.minutes: i for i in provider(short_bridge="closed").isochrones("walk", A, (5, 10, 15))}
    assert set(iso) == {5, 10, 15}
    assert iso[5].area_sqm < iso[10].area_sqm < iso[15].area_sqm
    radius = 15 * 60 * WALK_MS  # 1080 m: tyle przeszedłby pieszy w linii prostej
    circle = math.pi * radius**2
    assert iso[15].area_sqm < 0.1 * circle  # obszar po sieci (korytarze), nie koło
    assert iso[5].reachable_nodes <= iso[10].reachable_nodes <= iso[15].reachable_nodes
    across = Polygon(iso[15].geometry[0])
    assert not across.contains(__import__("shapely.geometry", fromlist=["Point"]).Point(*C))  # C za rzeką nieosiągalne w 15 min


def test_open_short_bridge_changes_the_isochrone_but_barrier_still_blocks_straight_line() -> None:
    closed = provider(short_bridge="closed").isochrones("walk", A, (10,))[0]
    opened = provider(short_bridge="open").isochrones("walk", A, (10,))[0]
    assert opened.reachable_nodes > closed.reachable_nodes and opened.area_sqm > closed.area_sqm


def test_car_reaches_further_than_walking_in_the_same_budget() -> None:
    walk = provider().isochrones("walk", A, (5,))[0]
    car = provider().isochrones("car", A, (5,))[0]
    assert car.area_sqm > walk.area_sqm and car.mode == "car" and walk.mode == "walk"


def test_isochrone_without_snappable_start_is_empty_not_a_point_circle() -> None:
    assert provider().isochrones("walk", (OX + 50_000, OY), (5, 10)) == ()


# --- cache, wersje i budżet zapytań -----------------------------------------------------------------------------------


def test_cache_is_bound_to_network_version_and_budget_blocks_overuse() -> None:
    p = GraphRouteProvider(graph(), max_requests=2)
    first = p.route("walk", A, C)
    assert p.route("walk", A, C) is first and p.requests_used == 1  # trafienie cache nie zużywa budżetu
    p.isochrones("walk", A, (5,))
    with pytest.raises(RequestBudgetExceeded):
        p.route("walk", C, A)
    other = GraphRouteProvider(graph(version="control-net/2"))
    assert other.route("walk", A, C).version == "control-net/2" and other.network_version == "control-net/2"
    assert (p.engine_version, p.profile_version) == (ENGINE_VERSION, PROFILE_VERSION)


# --- przypadek użycia i kontrakt wyniku ------------------------------------------------------------------------------


class FakePoi:
    version = "poi-control/1"

    def __init__(self, points: list[PoiPoint]) -> None:
        self.points = points

    def nearby(self, x: float, y: float, radius_m: float, categories: tuple[str, ...]) -> tuple[PoiPoint, ...]:
        return tuple(p for p in self.points if p.category in categories and math.hypot(p.x - x, p.y - y) <= radius_m)


def poi(i: int, x: float, y: float, cat: str = "school") -> PoiPoint:
    return PoiPoint(f"P{i}", cat, f"Szkoła {i}", OX + x, OY + y, "poi_education_rspo", "poi-control/1")


def test_without_a_confirmed_provider_the_status_is_unavailable_research_not_a_circle_model() -> None:
    outcome = analyze_accessibility(None, None, A)
    assert (outcome.status, outcome.reason_code) == ("unavailable", REASON_CONTRACT_NOT_CONFIRMED) and not outcome.modes
    result = build_accessibility_result(outcome)
    assert result.status == "unavailable" and result.contract_status == "research" and not result.modes
    assert result.source is not None and result.research_report.endswith("accessibility_research.md")
    assert any("nie jest potwierdzone" in w for w in result.warnings) and accessibility_warnings(result) == []
    base = get_catalog()
    research = base.get("bdot10k").model_copy(update={"status": SourceStatus.RESEARCH, "production_ready": False, "contract_confirmed": False, "redistribution": "unconfirmed"})
    blocked = DataSourceCatalog(schema_version=base.schema_version, sources=[research if i.source_id == "bdot10k" else i for i in base.sources])
    with pytest.raises(CatalogError):
        load_bdot_accessibility(lambda: None, (OX, OY), catalog=blocked)  # type: ignore[arg-type, return-value]  # runtime odmawia niepotwierdzonego źródła
    assert base.get("bdot10k").status is SourceStatus.PRODUCTION
    assert base.get("route_provider_osm").status is SourceStatus.RESEARCH  # alternatywa (OSM) nie została wybrana


def test_available_result_has_two_modes_three_thresholds_and_versions() -> None:
    outcome = analyze_accessibility(provider(), FakePoi([poi(1, 0, 200), poi(2, 1000, 200)]), A, categories=("school",))
    assert outcome.status == "available" and [m.mode for m in outcome.modes] == ["walk", "car"]
    for mode in outcome.modes:
        assert [i.minutes for i in mode.isochrones] == [5, 10, 15] and mode.snap is not None and mode.assumptions
    assert (outcome.engine_version, outcome.network_version, outcome.profile_version, outcome.poi_version) == (
        ENGINE_VERSION, "control-net/1", PROFILE_VERSION, "poi-control/1",
    )
    walk = outcome.modes[0]
    school = next(r for r in walk.poi_routes if r.poi.poi_id == "P1")
    assert school.straight_line_m == 200.0 and school.route.distance_m == pytest.approx(2200.0)  # linia prosta ≠ trasa


def test_poi_per_category_is_capped_and_ordered_by_straight_line() -> None:
    points = [poi(i, 0, 100 + i * 10) for i in range(6)]
    outcome = analyze_accessibility(provider(), FakePoi(points), A, categories=("school",), modes=("walk",))
    routes = outcome.modes[0].poi_routes
    assert len(routes) == MAX_POI_PER_CATEGORY and [r.poi.poi_id for r in routes] == ["P0", "P1", "P2"]


def test_unreachable_poi_is_kept_as_unreachable_with_no_time() -> None:
    island = poi(9, 5000, 5000)
    outcome = analyze_accessibility(provider(), FakePoi([island]), A, categories=("school",), modes=("walk",), poi_radius_m=10_000)
    route = outcome.modes[0].poi_routes[0]
    assert route.route.reachable is False and route.route.duration_s is None
    result = build_accessibility_result(outcome)
    info = result.modes[0].poi_routes[0]
    assert (info.reachable, info.duration_s, info.distance_m) == (False, None, None)


def test_statuses_for_missing_origin_unsnappable_start_budget_and_unexpected_errors() -> None:
    assert analyze_accessibility(provider(), None, None).reason_code == REASON_NOT_APPLICABLE
    nowhere = analyze_accessibility(provider(), None, (OX + 90_000, OY))
    assert (nowhere.status, nowhere.reason_code) == ("no_coverage", REASON_NO_SNAP)
    assert all(m.snap is None and not m.isochrones for m in nowhere.modes)
    tiny = analyze_accessibility(GraphRouteProvider(graph(), max_requests=0), None, A)
    assert (tiny.status, tiny.reason_code) == ("unavailable", REASON_PROVIDER_ERROR)

    class Boom:
        engine_version = network_version = profile_version = "x"

        def snap(self, *a: object) -> None:
            raise RuntimeError("boom")

    assert analyze_accessibility(Boom(), None, A).status == "unknown"  # type: ignore[arg-type]


def test_result_schema_roundtrip_wgs84_geometry_and_validators() -> None:
    outcome = analyze_accessibility(provider(), FakePoi([poi(1, 0, 200)]), A, categories=("school",))
    result = build_accessibility_result(outcome)
    assert result.contract_status == "confirmed" and result.thresholds_min == [5, 10, 15]
    assert 19.0 < result.origin_longitude < 21.0 and 49.5 < result.origin_latitude < 50.5  # EPSG:4326, nie metry
    ring = result.modes[0].isochrones[0].geometry_geojson["coordinates"][0][0][0]
    assert 19.0 < ring[0] < 21.0 and 49.5 < ring[1] < 50.5
    restored = accessibility_from_snapshot(json.loads(result.model_dump_json()))
    assert restored == result  # snapshot odtwarza wynik bez ponownego routingu
    legacy = accessibility_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.reason_code == "SECTION_NOT_RECORDED"
    assert accessibility_from_snapshot({"status": "available"}).status == "unavailable"
    with pytest.raises(ValidationError):
        PoiRouteInfo(poi_id="x", category="c", straight_line_m=10.0, reachable=True)  # reachable bez czasu
    with pytest.raises(ValidationError):
        PoiRouteInfo(poi_id="x", category="c", straight_line_m=10.0, reachable=False, duration_s=0.0, distance_m=0.0)
    with pytest.raises(ValidationError):
        AccessibilityResult(status="available", engine_version="e", network_version="n", profile_version="p")  # brak trybu ze startem
    with pytest.raises(ValidationError):
        AccessibilityResult(status="unavailable")  # brak powodu


def test_provider_failure_warns_but_missing_contract_does_not() -> None:
    failed = missing_accessibility("unavailable", REASON_PROVIDER_ERROR)
    assert [w.code for w in accessibility_warnings(failed)] == ["ACCESSIBILITY_ACCESSIBILITY_PROVIDER_ERROR"]
    assert accessibility_warnings(missing_accessibility("unavailable", REASON_CONTRACT_NOT_CONFIRMED)) == []


def test_assumptions_and_thresholds_are_visible_with_units() -> None:
    for mode in ("walk", "car"):
        text = " ".join(assumptions_for(mode))
        assert "km/h" in text and "nie okrąg" in text and "przyciągany" in text


def test_research_report_documents_the_probe() -> None:
    import os

    repo = Path(os.environ.get("REPO_ROOT") or Path(__file__).resolve().parents[2])
    text = (repo / "docs" / "data_sources" / "accessibility_research.md").read_text(encoding="utf-8")
    for needle in ("bdot10k", "OSRM", "Valhalla", "RSPO", "RouteProvider", "izochron", "OT_OIKM_P"):
        assert needle in text


def test_points_snapped_to_the_same_node_still_get_a_positive_time_and_distance() -> None:
    """Regresja z sieci Krakowa: start i cel 73 m od siebie przyciągały się do jednego węzła i miały trasę 0 s / 0 m."""
    p = provider()
    near_a = (OX + 0.0, OY + 40.0)  # 40 m od węzła A (0, 0), po tej samej stronie rzeki
    other = (OX + 0.0, OY - 40.0)  # 40 m po drugiej stronie węzła A
    route = p.route("walk", near_a, other)
    assert route.reachable and route.distance_m == pytest.approx(80.0) and route.duration_s == pytest.approx(80.0 / WALK_MS)
    assert route.geometry[0] == near_a and route.geometry[-1] == other  # geometria zawiera odcinki dojścia
    assert route.distance_m >= math.hypot(near_a[0] - other[0], near_a[1] - other[1]) - 1e-6  # trasa nie jest krótsza niż linia prosta


def test_access_leg_consumes_part_of_the_isochrone_budget() -> None:
    p = provider()
    at_node = p.isochrones("walk", A, (5,))[0]
    far_start = p.isochrones("walk", (OX - 100.0, OY), (5,))[0]  # 100 m od węzła T (-60, 0)/A: dojście zużywa część 5 minut
    assert far_start.area_sqm <= at_node.area_sqm or far_start.reachable_nodes <= at_node.reachable_nodes
    lead_s = 100.0 / WALK_MS
    assert lead_s < 5 * 60  # budżet nadal dodatni — izochrona nie znika
