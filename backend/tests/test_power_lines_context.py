"""Linie energetyczne z BDOT10k (#391): domena, przypadek użycia na porcie, kontrakt i mapowanie — bez bazy danych.

Statusy są rozłączne; brak pokrycia, klasa niezaimportowana, timeout i pusty ograniczony promień nigdy nie są „brakiem
linii”, a ``null`` nie jest zerem.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.analysis.application.bdot_ports import BdotIndexError, BdotIndexTimeout
from app.modules.analysis.application.powerlines import PowerLinesOutcome, find_power_lines
from app.modules.analysis.domain.bdot import BdotReleaseRef, CoverageCheck
from app.modules.analysis.domain.powerlines import (
    INDICATIVE_STRIP_HALF_WIDTH_M,
    POWER_LINES_DISCLAIMER,
    STRIP_DISCLAIMER,
    InvalidPowerLineSearchPlan,
    PowerLineCandidate,
    PowerLineSearchPlan,
    sort_candidates,
    summarize,
    voltage_class,
)
from app.modules.analysis.domain.powerlines import REASON_CLASS_NOT_IMPORTED
from app.schemas.power_lines import POWER_LINES_RESULT_SCHEMA_VERSION, PowerLinesResult
from app.services.power_lines import (
    build_power_lines,
    disabled_power_lines,
    failed_power_lines,
    power_lines_from_snapshot,
    power_lines_sources,
    power_lines_warnings,
)

MEDIUM = "linia elektroenergetyczna średniego napięcia"
HIGH = "linia elektroenergetyczna wysokiego napięcia"
EXTRA = "linia elektroenergetyczna najwyższego napięcia"
WKT = "POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))"
RELEASE = BdotReleaseRef(data_release_id=7, version_label="test", teryt_powiat="1261")


def _line(line_id: str, distance: float, kind: str = MEDIUM, *, wkt: str | None = "LINESTRING (20 0, 20 10)", **kwargs):
    return PowerLineCandidate(
        line_id=line_id,
        distance_m=distance,
        intersects=distance == 0.0,
        touches=False,
        kind=kind,
        existence_category="eksploatowany",
        line_wkt=wkt,
        length_in_radius_m=10.0,
        **kwargs,
    )


class FakeIndex:
    def __init__(
        self,
        *,
        release: BdotReleaseRef | None = RELEASE,
        active: bool = True,
        class_ok: bool = True,
        lines: list[PowerLineCandidate] | None = None,
        covered: bool = True,
        error: BdotIndexError | None = None,
        substations: list | None = None,
        substation_class_ok: bool = True,
        substation_error: BdotIndexError | None = None,
    ) -> None:
        self.release, self.active, self.class_ok = release, active, class_ok
        self._substations, self.substation_class_ok, self.substation_error = substations or [], substation_class_ok, substation_error
        self._lines, self.covered, self.error = lines or [], covered, error
        self.requested_limit: int | None = None

    def releases_for(self, parcel_wkt: str, radius_m: float) -> tuple[BdotReleaseRef, ...]:
        return (self.release,) if self.release else ()

    def has_active_releases(self) -> bool:
        return self.active

    def coverage(self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float) -> CoverageCheck:
        return CoverageCheck(parcel_covered=True, search_area_covered=self.covered)

    def class_imported(self, release: BdotReleaseRef) -> bool:
        return self.class_ok

    def substation_class_imported(self, release: BdotReleaseRef) -> bool:
        return self.substation_class_ok

    def substations(self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float, limit: int) -> list:
        if self.substation_error is not None:
            raise self.substation_error
        return list(self._substations)[:limit]

    def lines(self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float, limit: int) -> list[PowerLineCandidate]:
        if self.error is not None:
            raise self.error
        self.requested_limit = limit
        return list(self._lines)[:limit]


PLAN = PowerLineSearchPlan(radius_m=200.0, candidate_limit=3)


def _run(index: FakeIndex) -> PowerLinesOutcome:
    return find_power_lines(WKT, index, PLAN)


def test_voltage_class_comes_from_the_kind_and_unknown_kinds_have_no_strip() -> None:
    assert [voltage_class(k) for k in (MEDIUM, HIGH, EXTRA)] == ["medium", "high", "extra_high"]
    assert voltage_class("coś innego") == "unknown" and voltage_class(None) == "unknown"
    unknown = _line("u", 3.0, "coś innego")
    assert unknown.strip_half_width_m is None and unknown.within_indicative_strip is None  # null, nie „poza pasem”
    assert set(INDICATIVE_STRIP_HALF_WIDTH_M) == {"medium", "high", "extra_high"}


def test_indicative_strip_is_a_distance_threshold_per_class() -> None:
    half = INDICATIVE_STRIP_HALF_WIDTH_M
    assert _line("a", half["medium"], MEDIUM).within_indicative_strip is True
    assert _line("b", half["medium"] + 0.01, MEDIUM).within_indicative_strip is False
    assert _line("c", half["extra_high"] - 1, EXTRA).within_indicative_strip is True
    assert _line("d", half["high"] + 1, HIGH).within_indicative_strip is False


def test_plan_requires_positive_radius_and_limit() -> None:
    with pytest.raises(InvalidPowerLineSearchPlan):
        PowerLineSearchPlan(radius_m=0)
    with pytest.raises(InvalidPowerLineSearchPlan):
        PowerLineSearchPlan(radius_m=10, candidate_limit=0)


def test_candidates_are_ordered_by_distance_then_id_and_summary_counts_by_class() -> None:
    items = [_line("b", 5.0, HIGH), _line("a", 5.0, MEDIUM), _line("z", 0.0, EXTRA), _line("y", 90.0, "x")]
    ordered = sort_candidates(items)
    assert [item.line_id for item in ordered] == ["z", "a", "b", "y"]
    summary = summarize(ordered)
    assert (summary.count, summary.intersecting_count, summary.nearest_distance_m) == (4, 1, 0.0)
    assert summary.by_class == {"medium": 1, "high": 1, "extra_high": 1, "unknown": 1}
    assert summary.within_strip_count == 3  # z (0 m), a (5 m ≤ 7,5), b (5 m ≤ 18); y bez pasa
    assert summarize([]).nearest_distance_m is None and summarize([]).count == 0


def test_available_lists_nearest_first_with_provenance() -> None:
    outcome = _run(FakeIndex(lines=[_line("far", 80.0, HIGH), _line("near", 12.5, MEDIUM)]))
    assert outcome.status == "available" and outcome.reason_code is None
    assert [item.line_id for item in outcome.lines] == ["near", "far"]
    assert outcome.summary is not None and outcome.summary.nearest_distance_m == 12.5
    assert outcome.provenance.complete is True and outcome.provenance.data_release_id == 7
    assert outcome.search_area_within_coverage is True and outcome.warnings == ()


def test_the_limit_is_probed_with_one_extra_candidate_and_truncation_is_flagged() -> None:
    index = FakeIndex(lines=[_line(f"l{i}", float(i)) for i in range(1, 6)])
    outcome = _run(index)
    assert index.requested_limit == PLAN.candidate_limit + 1
    assert outcome.truncated is True and len(outcome.lines) == PLAN.candidate_limit
    assert any("więcej niż 3 linii" in message for message in outcome.warnings)


def test_empty_covered_radius_is_no_match_never_zero_lines_proof() -> None:
    outcome = _run(FakeIndex(lines=[]))
    assert outcome.status == "no_match" and outcome.reason_code == "SEARCH_RADIUS_EXHAUSTED"
    assert outcome.summary is not None and outcome.summary.count == 0 and outcome.summary.nearest_distance_m is None
    assert outcome.provenance.complete is True
    assert any("nie dowodzi braku linii" in message for message in outcome.warnings)


def test_empty_radius_partly_outside_coverage_is_flagged_not_a_clean_no_match() -> None:
    outcome = _run(FakeIndex(lines=[], covered=False))
    assert outcome.status == "no_match" and outcome.reason_code == "SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE"
    assert outcome.search_area_within_coverage is False


def test_lines_found_with_the_radius_partly_outside_coverage_warn_about_the_uncovered_part() -> None:
    outcome = _run(FakeIndex(lines=[_line("a", 4.0)], covered=False))
    assert outcome.status == "available" and outcome.search_area_within_coverage is False
    assert any("poza zasięg" in message for message in outcome.warnings)


@pytest.mark.parametrize(
    ("index", "reason"),
    [
        (FakeIndex(release=None, active=False), "NO_ACTIVE_RELEASE"),
        (FakeIndex(release=None, active=True), "OUTSIDE_COVERAGE"),
        (FakeIndex(class_ok=False), REASON_CLASS_NOT_IMPORTED),
    ],
)
def test_missing_coverage_or_class_is_no_coverage_with_no_numbers(index: FakeIndex, reason: str) -> None:
    outcome = _run(index)
    assert outcome.status == "no_coverage" and outcome.reason_code == reason
    assert outcome.lines == () and outcome.summary is None  # nie „0 linii”
    assert outcome.provenance.complete is False
    assert any("Nie oznacza to braku linii" in message for message in outcome.warnings)


def test_index_errors_are_unavailable_with_the_reason_code() -> None:
    timeout = _run(FakeIndex(error=BdotIndexTimeout("x")))
    assert (timeout.status, timeout.reason_code, timeout.provenance.error_code) == ("unavailable", "QUERY_TIMEOUT", "QUERY_TIMEOUT")
    empty = _run(FakeIndex(error=BdotIndexError("x", "EMPTY_PARTITION")))
    assert (empty.status, empty.reason_code) == ("unavailable", "EMPTY_PARTITION")
    assert timeout.summary is None and timeout.lines == ()


# --- kontrakt i mapowanie ----------------------------------------------------------------------------------


def test_build_maps_every_status_and_keeps_the_mandatory_notes() -> None:
    result = build_power_lines(
        _run(FakeIndex(lines=[_line("a", 0.0, MEDIUM), _line("b", 30.0, HIGH, feature_version="2026-01-02T00:00:00+00:00")]))
    )
    assert result.status == "available" and result.schema_version == POWER_LINES_RESULT_SCHEMA_VERSION
    assert result.interpretation_note == POWER_LINES_DISCLAIMER and result.strip_disclaimer == STRIP_DISCLAIMER
    first, second = result.lines
    assert (first.relation, first.distance_m, first.voltage_class) == ("intersects", 0.0, "medium")
    assert first.indicative_strip_half_width_m == 7.5 and first.within_indicative_strip is True
    assert second.within_indicative_strip is False and second.feature_version
    assert first.geometry_geojson is not None and first.geometry_geojson["geometry"]["type"] == "LineString"
    assert first.geometry_geojson["properties"]["layer"] == "power_lines"
    assert result.summary is not None and result.summary.medium_count == 1 and result.summary.high_count == 1
    assert result.release is not None and result.release.teryt_powiat == "1261"
    assert result.source is not None and result.source.source_id == "bdot10k" and result.source.confidence > 0
    assert "operatorem sieci" in result.interpretation_note and "orientacyjne" in result.strip_disclaimer


@pytest.mark.parametrize("index", [FakeIndex(release=None), FakeIndex(class_ok=False), FakeIndex(error=BdotIndexTimeout("x"))])
def test_non_available_results_have_no_lines_no_summary_and_a_reason(index: FakeIndex) -> None:
    result = build_power_lines(_run(index))
    assert result.lines == [] and result.summary is None and result.reason_code
    assert result.source is not None and result.source.confidence == 0.0
    assert result.source.manual_review_required is (result.status == "unavailable")
    assert all(item.severity == "warning" for item in power_lines_warnings(result))


def test_no_match_keeps_a_zero_summary_but_a_null_nearest_distance() -> None:
    result = build_power_lines(_run(FakeIndex(lines=[])))
    assert result.status == "no_match" and result.summary is not None
    assert result.summary.count == 0 and result.summary.nearest_distance_m is None
    assert [item.severity for item in power_lines_warnings(result)] == ["info"]
    assert power_lines_sources(result) == [result.source]


def test_disabled_failed_and_legacy_sections_are_explicit_not_empty() -> None:
    disabled, failed = disabled_power_lines(), failed_power_lines("ValueError")
    assert (disabled.status, disabled.reason_code) == ("unavailable", "FEATURE_DISABLED")
    assert (failed.status, failed.reason_code) == ("unavailable", "UNEXPECTED_ERROR") and "ValueError" in failed.warnings[0]
    legacy = power_lines_from_snapshot(None)
    assert (legacy.status, legacy.reason_code, legacy.source) == ("unknown", "SECTION_NOT_RECORDED", None)
    assert "nie oznacza to braku linii" in legacy.warnings[0]
    assert power_lines_sources(None) == [] and power_lines_warnings(None) == []


def test_snapshot_roundtrip_is_lossless() -> None:
    result = build_power_lines(_run(FakeIndex(lines=[_line("a", 1.0), _line("b", 2.0, EXTRA)])))
    assert power_lines_from_snapshot(result.model_dump(mode="json")) == result


def test_contract_rejects_lines_without_status_available_and_numbers_without_a_checked_area() -> None:
    good = build_power_lines(_run(FakeIndex(lines=[_line("a", 1.0)]))).model_dump(mode="json")
    with pytest.raises(ValidationError):
        PowerLinesResult.model_validate({**good, "status": "no_match", "reason_code": "SEARCH_RADIUS_EXHAUSTED"})  # linie przy no_match
    with pytest.raises(ValidationError):
        PowerLinesResult.model_validate({**good, "status": "no_coverage", "reason_code": "OUTSIDE_COVERAGE", "lines": []})  # zestawienie bez sprawdzenia
    with pytest.raises(ValidationError):
        PowerLinesResult.model_validate({**good, "lines": []})  # available bez linii
    with pytest.raises(ValidationError):
        PowerLinesResult.model_validate({**good, "source": None})  # provenance obowiązkowe
    with pytest.raises(ValidationError):
        PowerLinesResult.model_validate({**good, "status": "unavailable", "lines": [], "summary": None, "reason_code": None})
    PowerLinesResult.model_validate({"status": "unknown"})  # zapis sprzed sekcji


def test_contract_has_no_legal_or_protection_zone_verdict_field() -> None:
    fields = set(PowerLinesResult.model_fields)
    assert not {name for name in fields if "legal" in name or "restriction" in name or "protection_zone" in name}
