"""Port i przypadek użycia lokalnej analizy pokrycia BDOT10k (AU-204)."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.modules.analysis.application.bdot_ports import BdotIndexError, BdotReleaseLocator
from app.modules.analysis.domain.bdot import (
    BdotReleaseRef,
    class_not_imported_warnings,
    merge_releases,
    mixed_dates_warnings,
    releases_within,
)
from app.modules.analysis.domain.landcover import CoverMeasurement, ForestMeasurement, coverage_is_complete


class LandCoverIndex(BdotReleaseLocator, Protocol):
    def land_cover_ready(self, release: BdotReleaseRef) -> bool: ...
    def cover(
        self, releases: Sequence[BdotReleaseRef], parcel_wkt: str, radius_m: float, limit: int
    ) -> list[CoverMeasurement]: ...
    def forest(
        self, releases: Sequence[BdotReleaseRef], parcel_wkt: str, radius_m: float
    ) -> ForestMeasurement | None: ...


@dataclass
class LandCoverOutcome:
    status: str
    reason_code: str | None = None
    release: BdotReleaseRef | None = None
    measurements: list[CoverMeasurement] = field(default_factory=list)
    search_area_within_coverage: bool | None = None
    forest: ForestMeasurement | None = None
    forest_status: str = "unknown"
    forest_reason_code: str | None = None
    forest_search_radius_m: float = 5000
    releases: tuple[BdotReleaseRef, ...] = ()
    warnings: tuple[str, ...] = ()


def find_land_cover(
    parcel_wkt: str,
    index: LandCoverIndex,
    *,
    radius_m: float = 200,
    forest_radius_m: float = 5000,
    candidate_limit: int = 20000,
) -> LandCoverOutcome:
    result = LandCoverOutcome("unavailable", forest_search_radius_m=forest_radius_m)
    try:
        around = index.releases_for(parcel_wkt, radius_m)
        result.release = release = around[0] if around else None
        result.releases = around[:1]
        if release is None:
            result.status = "no_coverage"
            result.reason_code = "OUTSIDE_COVERAGE" if index.has_active_releases() else "NO_ACTIVE_RELEASE"
            return result
        if not index.land_cover_ready(release):
            result.status, result.reason_code = "no_coverage", "LAND_COVER_NOT_IMPORTED"
            return result
        used = (release, *(item for item in around[1:] if index.land_cover_ready(item)))
        result.releases = used
        result.warnings = (
            *mixed_dates_warnings(used),
            *class_not_imported_warnings([item for item in around if item not in used], "pokrycie terenu"),
        )
        coverage = index.coverage(used, parcel_wkt, radius_m)
        result.search_area_within_coverage = coverage.parcel_covered and coverage.search_area_covered
        if not result.search_area_within_coverage:
            result.status, result.reason_code = "no_coverage", "SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE"
            return result
        result.measurements = index.cover(used, parcel_wkt, radius_m, candidate_limit)
        if coverage_is_complete(result.measurements):
            result.status = "available"
        else:
            result.status, result.reason_code = "unknown", "LAND_COVER_GEOMETRY_GAPS_OR_OVERLAPS"
        far = index.releases_for(parcel_wkt, forest_radius_m)
        ready = (release, *(item for item in far[1:] if index.land_cover_ready(item)))
        result.forest = index.forest(ready, parcel_wkt, forest_radius_m)
        # Sprawdzenie całego mniejszego promienia dowodzi, że bliższy las nie został pominięty za granicą wydania.
        check_radius = result.forest.distance_m if result.forest else forest_radius_m
        # Wydania dowodzące wyniku to te w promieniu znalezionego lasu; dalsze nie wpływają na odpowiedź.
        checked = releases_within(ready, max(16, check_radius))
        result.releases = merge_releases(used, checked)
        result.warnings = (
            *mixed_dates_warnings(result.releases),
            *class_not_imported_warnings(
                [item for item in releases_within(far, max(16, check_radius)) if item not in ready], "pokrycie terenu"
            ),
        )
        if index.coverage(checked, parcel_wkt, max(16, check_radius)).search_area_covered:
            result.forest_status = "available" if result.forest else "no_match"
            result.forest_reason_code = None if result.forest else "SEARCH_RADIUS_EXHAUSTED"
        else:
            result.forest = None
            result.forest_status, result.forest_reason_code = "no_coverage", "SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE"
        return result
    except BdotIndexError as exc:
        result.status, result.reason_code = "unavailable", exc.reason_code
        result.measurements, result.forest = [], None
        result.forest_status, result.forest_reason_code = "unavailable", exc.reason_code
        return result
