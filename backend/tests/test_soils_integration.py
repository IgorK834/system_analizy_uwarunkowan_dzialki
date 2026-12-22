"""Gleby (#321): mapowanie na sekcję API, snapshot, brak fałszywego „braku gleb”, macierz jakości, kompletność i raport."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.modules.analysis.domain.soils import SoilsOutcome
from app.schemas.soils import SoilsResult
from app.services.report_sections.soils import _soils_context, _soils_finding, _soils_limitations
from app.services.section_quality import _soils as quality_soils
from app.services.soils import build_soils, disabled_soils, failed_soils, soils_from_snapshot, soils_sources, soils_warnings
from tests.test_soils_contract import EMPTY, EXTENT_ONLY, FakeSoils, _error, _outside, _run


def _result(case: str = "gora_kalwaria_23_8", fake: FakeSoils | None = None) -> SoilsResult:
    return build_soils(_run(case, fake))


def test_mapping_keeps_facts_provenance_and_snapshot_roundtrip() -> None:
    section = _result()
    assert section.status == "available" and len(section.contours) == 1
    item = section.contours[0]
    assert (item.complex_code, item.type_subtype, item.substrate, item.currency_date) == ("6", "Bk", ["ps"], "01.01.1966")
    assert item.points_hit == section.points_total == section.points_checked
    assert section.source is not None and section.source.source_id == "geoportal_soil_agri_wms" and section.source.manual_review_required
    assert "01.01.1966" in (section.source.data_as_of_reason or "") and section.source.data_as_of is None
    assert "climate" in section.not_covered and "fertility_assessment" in section.not_covered
    assert soils_from_snapshot(json.loads(section.model_dump_json())) == section
    assert soils_sources(section) == [section.source]
    assert all(w.code.startswith("SOILS_") for w in soils_warnings(section))


def test_section_has_no_area_percent_or_distance_fields() -> None:
    """Zasada małej skali: sekcja punktowa nie niesie m², % ani odległości (ADR-064)."""
    def keys(node: object) -> set[str]:
        if isinstance(node, dict):
            return set(node) | {k for value in node.values() for k in keys(value)}
        if isinstance(node, list):
            return {k for value in node for k in keys(value)}
        return set()

    all_keys = keys(_result().model_dump(mode="json"))
    for forbidden in ("area", "pct", "percent", "distance", "overlap", "geometry"):
        assert not [k for k in all_keys if forbidden in k.casefold() and k != "flooded_area"], forbidden


def test_missing_states_are_never_a_clean_negative() -> None:
    legacy = soils_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.contours == [] and legacy.source is None
    for section in (disabled_soils(), failed_soils("RuntimeError")):
        assert section.status == "unavailable" and section.reason_code and section.contours == []
    text, basis = _soils_finding(legacy)
    assert "Brak danych nie oznacza braku gleb" in text and basis is None


def test_no_match_no_coverage_and_outage_are_distinct() -> None:
    no_match = build_soils(_outside(FakeSoils(None, default=EXTENT_ONLY)))
    no_coverage = build_soils(_outside(FakeSoils(None, default=EMPTY)))
    outage = build_soils(_outside(FakeSoils(None, default=EMPTY, errors={i: _error("http") for i in range(5)})))
    assert (no_match.status, no_coverage.status, outage.status) == ("no_match", "no_coverage", "unavailable")
    assert len({no_match.reason_code, no_coverage.reason_code, outage.reason_code}) == 3
    assert all(section.contours == [] for section in (no_match, no_coverage, outage))


def test_validator_rejects_inconsistent_sections() -> None:
    data = json.loads(_result().model_dump_json())
    for mutate in (
        lambda d: d.update(status="no_match", reason_code="SOILS_NO_CONTOUR_UNDER_POINTS"),  # kontury bez available
        lambda d: d.update(contours=[]),  # available bez konturu
        lambda d: d.update(source=None),
        lambda d: d.update(points_checked=d["points_total"] + 1),
    ):
        broken = json.loads(json.dumps(data))
        mutate(broken)
        with pytest.raises(ValidationError):
            SoilsResult.model_validate(broken)
    nocode = json.loads(disabled_soils().model_dump_json())
    nocode["reason_code"] = None
    with pytest.raises(ValidationError):
        SoilsResult.model_validate(nocode)


def test_outcome_without_points_maps_unknown() -> None:
    section = build_soils(SoilsOutcome("unknown", "UNEXPECTED_ERROR"))
    assert section.status == "unknown" and section.contours == [] and section.points_total is None


def test_quality_draft_statuses() -> None:
    def draft(section: SoilsResult):  # type: ignore[no-untyped-def]
        return quality_soils(SimpleNamespace(soils=section))

    assert draft(_result()).status == "available"
    partial = _result(fake=FakeSoils("gora_kalwaria_23_8", errors={0: _error("http")}))
    assert partial.reason_code == "SOILS_PROBE_PARTIAL" and draft(partial).status == "partial"
    assert draft(build_soils(_outside(FakeSoils(None, default=EXTENT_ONLY)))).status == "no_match"
    assert draft(build_soils(_outside(FakeSoils(None, default=EMPTY)))).status == "no_coverage"
    assert draft(disabled_soils()).status == "unavailable"
    assert draft(soils_from_snapshot(None)).status == "unknown"


def test_report_context_finding_and_limitations_state_scope() -> None:
    section = _result("zakopane_stok")
    context = _soils_context(section)
    assert context["status"] == "available" and len(context["contours"]) == 2
    assert {row["complex"] for row in context["contours"]} == {"Ls", "Tz"}
    assert any("klimat" in item for item in context["not_covered"])
    text, basis = _soils_finding(section)
    assert "kompleks Ls" in text and "2 różnych konturów" in text and basis == "source_fact"
    joined = " ".join(_soils_limitations(section))
    assert "archiwalne" in joined and "Poza zakresem sekcji gleb" in joined
    empty = _soils_context(build_soils(_outside(FakeSoils(None, default=EMPTY))))
    assert empty["contours"] == [] and empty["status"] == "no_coverage" and empty["reason"]
