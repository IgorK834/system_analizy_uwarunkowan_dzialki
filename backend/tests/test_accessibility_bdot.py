"""BK-803: dostawca BDOT10k dla dostępności — graf z osi jezdni, profil prędkości, punkty usług z funkcji budynków, wynik końcowy.

Sieć rzeczywista pochodzi z zamrożonej paczki powiatu Kraków (``tests/fixtures/bdot10k/1261``, wycinek oryginalnej paczki),
importowanej prawdziwym przypadkiem użycia; grafy syntetyczne sprawdzają zachowanie przy nadjazdach, nieznanych klasach i brzegu sieci.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from shapely.geometry import LineString, MultiLineString
from sqlalchemy.exc import OperationalError

from app.db.session import SessionLocal
from app.modules.analysis.application.accessibility import analyze_accessibility
from app.modules.analysis.domain.accessibility import (
    MAX_SNAP_DISTANCE_M,
    NETWORK_RADIUS_M,
    POI_CATEGORIES,
    POI_FUNCTION_PATTERNS,
    SPEEDS_KMH,
    ProviderUnavailable,
)
from app.modules.analysis.infrastructure.accessibility import GraphRouteProvider
from app.modules.analysis.infrastructure.accessibility_bdot import BdotPoiProvider, build_graph, load_bdot_accessibility
from app.services.accessibility import build_accessibility_result
from tests.bdot_support import case_ids, corpus_parcels, installed_releases


def wkb_line(*coords: tuple[float, float]) -> bytes:
    return MultiLineString([LineString(coords)]).wkb


# --- graf z osi jezdni ----------------------------------------------------------------------------------------------------


def test_graph_joins_lines_at_shared_endpoints_but_not_at_crossings() -> None:
    rows = [
        ("droga lokalna", wkb_line((0, 0), (100, 0))),
        ("droga lokalna", wkb_line((100, 0), (200, 0))),  # wspólny koniec → jeden węzeł
        ("droga lokalna", wkb_line((50, -50), (50, 50))),  # nadjazd: przecina pierwszą linię w (50, 0) bez wspólnego końca
        ("droga lokalna", wkb_line((0, 0), (0, 0))),  # zdegenerowana linia
        (None, wkb_line((0, 10), (10, 10))),  # bez klasy
    ]
    graph, skipped = build_graph(rows, "v1")
    assert len(graph.edges) == 3 and skipped == 2 and graph.version == "v1"
    ends = {(edge.start, edge.end) for edge in graph.edges}
    shared = {n for e in graph.edges for n in (e.start, e.end)}
    assert len(shared) == 5  # (0,0), (100,0), (200,0), (50,-50), (50,50) — przecięcie w (50,0) NIE jest węzłem
    provider = GraphRouteProvider(graph)
    assert provider.route("walk", (0, 0), (200, 0)).reachable
    assert not provider.route("walk", (50, -50), (200, 0)).reachable  # brak fałszywego połączenia na nadjeździe
    assert ends == {(e.start, e.end) for e in graph.edges}


def test_nodes_within_the_grid_cell_are_merged_and_far_ones_are_not() -> None:
    graph, _ = build_graph([("droga lokalna", wkb_line((0, 0), (100, 0))), ("droga lokalna", wkb_line((100.05, 0.04), (200, 0)))], "v")
    assert len({n for e in graph.edges for n in (e.start, e.end)}) == 3  # 5 cm różnicy to ten sam węzeł
    graph, _ = build_graph([("droga lokalna", wkb_line((0, 0), (100, 0))), ("droga lokalna", wkb_line((101, 0), (200, 0)))], "v")
    assert len({n for e in graph.edges for n in (e.start, e.end)}) == 4  # metr przerwy to rozłączna sieć


def test_profile_pedestrians_avoid_motorways_and_cars_use_class_speeds() -> None:
    graph, _ = build_graph(
        [("autostrada", wkb_line((0, 0), (1000, 0))), ("droga lokalna", wkb_line((0, 0), (1000, 400))), ("droga dojazdowa", wkb_line((0, 0), (0, 1000)))],
        "v",
    )
    provider = GraphRouteProvider(graph)
    blocked = provider.route("walk", (0, 0), (1000, 0))
    assert not blocked.reachable and blocked.reason_code == "ACCESSIBILITY_START_NOT_SNAPPABLE"  # autostrada zamknięta dla pieszych
    assert provider.route("walk", (0, 0), (1000, 400)).reachable
    motorway = provider.route("car", (0, 0), (1000, 0))
    assert motorway.duration_s == pytest.approx(1000 / (SPEEDS_KMH["car"]["autostrada"] / 3.6))
    side = provider.route("car", (0, 0), (0, 1000))
    assert side.duration_s == pytest.approx(1000 / (SPEEDS_KMH["car"]["droga dojazdowa"] / 3.6))
    assert side.duration_s > motorway.duration_s  # wolniejsza klasa = dłuższy czas przy tej samej długości


# --- punkty usług ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("category", "detailed", "expected"),
    [
        ("school", "przedszkole", "przedszkole"),
        ("school", "['budynek wielorodzinny' 'szkoła podstawowa']", "szkoła podstawowa"),
        ("school", "szkoła wyższa", "szkoła wyższa"),
        ("health", "szpital", "szpital"),
        ("health", "['apteka' 'obiekt handlowo-usługowy']", "apteka"),
        ("health", "['budynek jednorodzinny' 'placówka ochrony zdrowia']", "placówka ochrony zdrowia"),
        ("shop", "dom towarowy lub handlowy", "dom towarowy lub handlowy"),
        ("shop", "['apteka' 'obiekt handlowo-usługowy']", "obiekt handlowo-usługowy"),
    ],
)
def test_poi_categories_come_from_building_functions(category: str, detailed: str, expected: str) -> None:
    found = re.search(POI_FUNCTION_PATTERNS[category], detailed, re.IGNORECASE)
    assert found is not None and found.group(0) == expected


def test_poi_patterns_do_not_match_unrelated_functions() -> None:
    for detailed in ("budynek jednorodzinny", "stacja transformatorowa", "szklarnia lub cieplarnia", "garaż"):
        assert not any(re.search(p, detailed, re.IGNORECASE) for p in POI_FUNCTION_PATTERNS.values())
    assert POI_CATEGORIES == ("school", "health", "shop") and "stop" not in POI_FUNCTION_PATTERNS


# --- sieć rzeczywista: paczka Kraków ----------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def krakow(tmp_path_factory):  # type: ignore[no-untyped-def]
    store = tmp_path_factory.mktemp("bdot-accessibility")
    with installed_releases(Path(store), "1261"):
        yield


def _origin() -> tuple[float, float]:
    case = case_ids("1261")[0]
    point = corpus_parcels()[case].representative_point()
    return (float(point.x), float(point.y))


@pytest.mark.integration
def test_real_krakow_network_gives_nested_isochrones_and_poi_routes(krakow) -> None:  # type: ignore[no-untyped-def]
    origin = _origin()
    loaded = load_bdot_accessibility(SessionLocal, origin)
    assert loaded is not None and loaded.edge_count > 100 and loaded.releases and loaded.radius_m == NETWORK_RADIUS_M
    assert loaded.data_as_of is not None and loaded.provider.network_version.startswith("bdot10k-1261:")
    outcome = analyze_accessibility(
        loaded.provider, loaded.poi, origin, network_radius_m=loaded.radius_m, data_as_of=loaded.data_as_of, notes=loaded.notes
    )
    assert outcome.status == "available"
    for mode in outcome.modes:
        assert mode.snap is not None and mode.snap.distance_m <= MAX_SNAP_DISTANCE_M
        areas = [iso.area_sqm for iso in mode.isochrones]
        assert areas == sorted(areas) and 0 < areas[0] < areas[-1], mode.mode  # izochrony zagnieżdżone: 5 ≤ 10 ≤ 15 min
    walk, car = outcome.modes
    assert car.isochrones[-1].area_sqm > walk.isochrones[-1].area_sqm  # samochodem dalej niż pieszo
    # izochrona nie jest kołem: pole znacznie mniejsze niż koło o promieniu wynikającym z prędkości marszu (15 min × 4,8 km/h = 1,2 km)
    assert walk.isochrones[-1].area_sqm < 0.9 * 3.14159 * 1200**2
    for route in (r for m in outcome.modes for r in m.poi_routes):
        assert route.route.reachable is False or (route.route.duration_s and route.route.distance_m >= route.straight_line_m - 1.0)
    assert any("OT_OIKM_P" in w for w in outcome.warnings)  # przystanki: jawnie niepoliczone, nie „brak przystanków”
    result = build_accessibility_result(outcome)
    assert result.contract_status == "confirmed" and result.source is not None and result.source.source_id == "bdot10k"
    assert result.source.data_as_of == loaded.data_as_of and result.network_version == loaded.provider.network_version
    assert all(r.kind for m in result.modes for r in m.poi_routes if r.category == "school")


@pytest.mark.integration
def test_poi_come_from_active_release_buildings_and_respect_radius(krakow) -> None:  # type: ignore[no-untyped-def]
    origin = _origin()
    loaded = load_bdot_accessibility(SessionLocal, origin)
    assert loaded is not None
    points = loaded.poi.nearby(origin[0], origin[1], 3000.0, POI_CATEGORIES)
    assert {p.category for p in points} <= set(POI_CATEGORIES) and all(p.source == "bdot10k" and p.name is None for p in points)
    near = loaded.poi.nearby(origin[0], origin[1], 50.0, POI_CATEGORIES)
    assert len(near) <= len(points)
    assert loaded.poi.nearby(origin[0], origin[1], 3000.0, ("stop",)) == ()  # przystanków nie ma — nie zgadujemy


@pytest.mark.integration
def test_no_active_release_nearby_is_no_coverage_not_an_empty_network(krakow) -> None:  # type: ignore[no-untyped-def]
    assert load_bdot_accessibility(SessionLocal, (637_000.0, 486_000.0)) is None  # Warszawa: wydanie 1465 nie jest zainstalowane
    far = (_origin()[0] + 500_000, _origin()[1])
    assert load_bdot_accessibility(SessionLocal, far) is None


@pytest.mark.integration
def test_database_failure_is_provider_unavailable_not_no_services() -> None:
    def broken():  # type: ignore[no-untyped-def]
        raise OperationalError("SELECT 1", {}, Exception("baza leży"))

    with pytest.raises(ProviderUnavailable):
        load_bdot_accessibility(broken, (567_000.0, 242_000.0))
    poi = BdotPoiProvider(broken, [1], "v")
    with pytest.raises(ProviderUnavailable):
        poi.nearby(567_000.0, 242_000.0, 500.0, ("school",))
    outcome = analyze_accessibility(_RaisingProvider(), None, (567_000.0, 242_000.0))
    assert (outcome.status, outcome.reason_code) == ("unavailable", "ACCESSIBILITY_PROVIDER_ERROR")


class _RaisingProvider:
    engine_version = network_version = profile_version = "x"

    def snap(self, *args: object) -> None:
        raise ProviderUnavailable("db")


def test_isochrone_that_reaches_the_edge_of_the_loaded_network_is_flagged() -> None:
    graph, _ = build_graph([("autostrada", wkb_line((0, 0), (20_000, 0)))], "v")
    outcome = analyze_accessibility(GraphRouteProvider(graph), None, (0.0, 0.0), modes=("car",), network_radius_m=12_000.0)
    car = outcome.modes[0]
    assert car.truncated_minutes == (15,) or 15 in car.truncated_minutes  # 15 min × 80 km/h = 20 km > promień sieci
    assert any("zaniżony" in w for w in outcome.warnings)
    assert build_accessibility_result(outcome).modes[0].truncated_minutes == list(car.truncated_minutes)
    short = analyze_accessibility(GraphRouteProvider(graph), None, (0.0, 0.0), modes=("walk",), network_radius_m=12_000.0)
    assert short.modes[0].truncated_minutes == ()  # pieszo 15 min ≈ 1,2 km — daleko od brzegu sieci
