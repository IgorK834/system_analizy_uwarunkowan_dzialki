#!/usr/bin/env python3
"""Generuje ``frontend/test/bdotFixtures.ts`` z backendowych funkcji budujących sekcje drogi i zabudowy (Task 23.2–23.3).

Fixtures UI nie są pisane ręcznie: powstają z ``build_road_context`` / ``build_neighbour_buildings`` na geometrii zamrożonych
fixtures raportu (``tests/fixtures/reports/build_fixtures.py``), a stany niepełne — z tych samych modeli kontraktu (walidatory
Pydantic pilnują spójności statusu, ``nearest`` i statystyk). Uruchomienie z katalogu ``backend`` w obrazie testowym::

    python scripts/export_bdot_fixtures.py > ../frontend/test/bdotFixtures.ts
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
os.chdir(BACKEND_DIR)
sys.path.insert(0, str(BACKEND_DIR))

from shapely.geometry import LineString, box  # noqa: E402

from app.modules.analysis.application.buildings import BuildingContextOutcome  # noqa: E402
from app.modules.analysis.domain.buildings import (  # noqa: E402
    BuildingFootprint,
    BuildingSearchPlan,
    compute_building_metrics,
)
from app.modules.analysis.application.bdot_ports import BdotIndexTimeout  # noqa: E402
from app.modules.analysis.application.powerlines import find_power_lines  # noqa: E402
from app.modules.analysis.domain.bdot import CoverageCheck  # noqa: E402
from app.modules.analysis.domain.powerlines import PowerLineCandidate, PowerLineSearchPlan  # noqa: E402
from app.schemas.bdot_context import NeighbourBuildingsResult, RoadContextResult  # noqa: E402
from app.schemas.power_lines import PowerLinesResult  # noqa: E402
from app.services.bdot_context import build_neighbour_buildings  # noqa: E402
from app.services.power_lines import build_power_lines  # noqa: E402
from app.shared.provenance import Provenance  # noqa: E402
from tests.fixtures.reports import build_fixtures as base  # noqa: E402


def _road_cases() -> dict[str, dict]:
    available = RoadContextResult.model_validate(base._road_context())
    nearest = available.nearest
    assert nearest is not None
    intersecting = available.model_copy(
        update={
            "nearest": nearest.model_copy(update={"distance_m": 0.0, "relation": "intersects", "link_geojson": None}),
            "intersecting_road_count": 2,
            "touching_road_count": 1,
        }
    )
    partial = available.model_copy(
        update={
            "search_area_within_coverage": False,
            "warnings": ["Obszar do znalezionej drogi wykracza poza zasięg zaimportowanego powiatu."],
        }
    )

    def without_road(status: str, reason: str, **extra: object) -> RoadContextResult:
        return available.model_copy(
            update={
                "status": status, "reason_code": reason, "nearest": None, "search_radius_m": None,
                "searched_radii_m": [], "intersecting_road_count": None, "touching_road_count": None,
                "release": None, **extra,
            }
        )

    no_match = without_road(
        "no_match", "SEARCH_RADIUS_EXHAUSTED", search_radius_m=500.0, searched_radii_m=[25.0, 50.0, 100.0, 250.0, 500.0],
        search_area_within_coverage=True, release=available.release,
    )
    return {
        "available": available,
        "intersects": intersecting,
        "partial_coverage": partial,
        "no_match": no_match,
        "no_coverage": without_road("no_coverage", "OUTSIDE_COVERAGE", search_area_within_coverage=None),
        "unavailable": without_road("unavailable", "QUERY_TIMEOUT", search_area_within_coverage=None),
    }


def _buildings_cases() -> dict[str, NeighbourBuildingsResult]:
    available = NeighbourBuildingsResult.model_validate(base._neighbour_buildings())
    plan = BuildingSearchPlan()
    crowd = [
        BuildingFootprint(
            building_id=f"CROWD-{index:03d}-0000-0000",
            geometry=box(566062.0 + 1.5 * (index % 10), 244000.0 + 2.0 * (index // 10), 566063.0 + 1.5 * (index % 10), 244001.5 + 2.0 * (index // 10)),
            area_sqm=1.5, general_function="budynki mieszkalne", floors=1 + index % 3, geometry_source="EGiB",
        )
        for index in range(30)
    ]
    crowded = build_neighbour_buildings(
        BuildingContextOutcome(
            status="available",
            provenance=Provenance(source_id="bdot10k", fetched_at=base.ANALYZED_AT, data_release_id=21),
            plan=plan, metrics=compute_building_metrics(base.PARCEL_2180, crowd, plan), search_area_within_coverage=True,
            release=base._bdot_release(),
        )
    )
    empty = build_neighbour_buildings(
        BuildingContextOutcome(
            status="available",
            provenance=Provenance(source_id="bdot10k", fetched_at=base.ANALYZED_AT, data_release_id=21),
            plan=plan, metrics=compute_building_metrics(base.PARCEL_2180, [], plan), search_area_within_coverage=True,
            release=base._bdot_release(),
        )
    )

    def without_stats(status: str, reason: str) -> NeighbourBuildingsResult:
        return available.model_copy(
            update={
                "status": status, "reason_code": reason, "parcel_area_sqm": None, "on_parcel": None, "buffers": [],
                "buildings": [], "buildings_truncated": False, "listed_radius_m": None, "candidates_considered": None,
                "search_area_within_coverage": None, "release": None,
            }
        )

    return {
        "available": available,
        "crowded": crowded,
        "empty": empty,
        "partial_coverage": available.model_copy(update={"search_area_within_coverage": False}),
        "no_coverage": without_stats("no_coverage", "OUTSIDE_COVERAGE"),
        "unavailable": without_stats("unavailable", "QUERY_TIMEOUT"),
    }


class _PowerLinesIndex:
    """Port indeksu linii na sztywnych danych: ten sam przypadek użycia co w aplikacji, bez bazy."""

    def __init__(self, lines: list[PowerLineCandidate], *, release: object = "use", class_ok: bool = True,
                 covered: bool = True, timeout: bool = False) -> None:
        self._lines, self._class_ok, self._covered, self._timeout = lines, class_ok, covered, timeout
        self._release = base._bdot_release() if release == "use" else release

    def releases_for(self, parcel_wkt: str, radius_m: float):  # type: ignore[no-untyped-def]
        return (self._release,) if self._release else ()

    def has_active_releases(self) -> bool:
        return True

    def coverage(self, release, parcel_wkt: str, radius_m: float) -> CoverageCheck:  # type: ignore[no-untyped-def]
        return CoverageCheck(parcel_covered=True, search_area_covered=self._covered)

    def class_imported(self, release) -> bool:  # type: ignore[no-untyped-def]
        return self._class_ok

    def lines(self, release, parcel_wkt: str, radius_m: float, limit: int):  # type: ignore[no-untyped-def]
        if self._timeout:
            raise BdotIndexTimeout("fixture")
        return self._lines[:limit]

    def substation_class_imported(self, release) -> bool:  # type: ignore[no-untyped-def]
        return False  # fixtures UI: wydanie bez klas podstacji (no_coverage), osobny test pokrywa wynik z podstacją

    def substations(self, release, parcel_wkt: str, radius_m: float, limit: int):  # type: ignore[no-untyped-def]
        return []


_MEDIUM = "linia elektroenergetyczna średniego napięcia"
_HIGH = "linia elektroenergetyczna wysokiego napięcia"
_EXTRA = "linia elektroenergetyczna najwyższego napięcia"


def _power_line(index: int, kind: str, distance: float) -> PowerLineCandidate:
    """Pionowa oś linii na zachód od zamrożonej działki raportu, w odległości ``distance`` od jej obrysu."""
    min_x, min_y, _max_x, max_y = base.PARCEL_2180.bounds
    x = min_x - distance
    geometry = LineString([(x, min_y - 40.0), (x, max_y + 40.0)])
    return PowerLineCandidate(
        line_id=f"28BA1C52-{index:04X}-8554-E053-CC2BA8C0F941", distance_m=distance, intersects=distance == 0.0, touches=False,
        kind=kind, existence_category="eksploatowany", line_wkt=geometry.wkt, length_in_radius_m=round(geometry.length, 2),
        feature_version="2026-01-22T00:00:00+00:00",
    )


def _power_lines_cases() -> dict[str, PowerLinesResult]:
    plan = PowerLineSearchPlan(radius_m=200.0, candidate_limit=25)
    wkt = base.PARCEL_2180.wkt
    few = [_power_line(1, _MEDIUM, 0.0), _power_line(2, _HIGH, 61.5), _power_line(3, _EXTRA, 148.25)]

    def run(index: _PowerLinesIndex, plan_: PowerLineSearchPlan = plan) -> PowerLinesResult:
        return build_power_lines(find_power_lines(wkt, index, plan_))

    crowd = [_power_line(100 + n, _MEDIUM if n % 2 else _HIGH, 5.0 + n) for n in range(30)]
    return {
        "available": run(_PowerLinesIndex(few)),
        "crowded": run(_PowerLinesIndex(crowd), PowerLineSearchPlan(radius_m=200.0, candidate_limit=40)),
        "truncated": run(_PowerLinesIndex(crowd), PowerLineSearchPlan(radius_m=200.0, candidate_limit=29)),
        "partial_coverage": run(_PowerLinesIndex(few, covered=False)),
        "no_match": run(_PowerLinesIndex([])),
        "no_coverage": run(_PowerLinesIndex([], release=None)),
        "class_not_imported": run(_PowerLinesIndex([], class_ok=False)),
        "unavailable": run(_PowerLinesIndex([], timeout=True)),
    }


COORDINATE_DECIMALS = 9  # ok. 0,1 mm w EPSG:4326 — ostatnie cyfry transformacji różnią się między arm64 i amd64 (PROJ/GEOS)


def _round_coordinates(value: object, *, inside: bool = False) -> object:
    """Zaokrągla liczby w tablicach ``coordinates`` GeoJSON, żeby fixture był identyczny na każdej architekturze."""
    if isinstance(value, dict):
        return {key: _round_coordinates(item, inside=inside or key == "coordinates") for key, item in value.items()}
    if isinstance(value, list):
        return [_round_coordinates(item, inside=inside) for item in value]
    if inside and isinstance(value, float):
        return round(value, COORDINATE_DECIMALS)
    return value


def main() -> None:
    roads = _round_coordinates({key: value.model_dump(mode="json") for key, value in _road_cases().items()})
    buildings = _round_coordinates({key: value.model_dump(mode="json") for key, value in _buildings_cases().items()})
    power_lines = _round_coordinates({key: value.model_dump(mode="json") for key, value in _power_lines_cases().items()})
    header = (
        "/**\n"
        " * Sekcje drogi i zabudowy sąsiedniej wygenerowane przez backend (`build_road_context`, `build_neighbour_buildings`)\n"
        " * na zamrożonej geometrii raportu — po jednym przypadku na istotną sytuację (Task 23.2–23.3); linie energetyczne (#391)\n"
        " * powstają z przypadku użycia `find_power_lines` na sztywnym porcie. Nie edytuj ręcznie:\n"
        " * `python scripts/export_bdot_fixtures.py > ../frontend/test/bdotFixtures.ts`.\n"
        " */\n"
        'import type { NeighbourBuildingsResult, PowerLinesResult, RoadContextResult } from "@/lib/types";\n\n'
    )
    sys.stdout.write(header)
    sys.stdout.write(
        "export const ROAD_CASES: Record<string, RoadContextResult> = "
        + json.dumps(roads, ensure_ascii=False, indent=2)
        + ";\n\n"
    )
    sys.stdout.write(
        "export const BUILDINGS_CASES: Record<string, NeighbourBuildingsResult> = "
        + json.dumps(buildings, ensure_ascii=False, indent=2)
        + ";\n\n"
    )
    sys.stdout.write(
        "export const POWER_LINES_CASES: Record<string, PowerLinesResult> = "
        + json.dumps(power_lines, ensure_ascii=False, indent=2)
        + ";\n"
    )


if __name__ == "__main__":
    main()
