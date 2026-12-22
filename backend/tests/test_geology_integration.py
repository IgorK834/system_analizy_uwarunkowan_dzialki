"""Geologia (#320): mapowanie na sekcję API, snapshot, brak fałszywego „braku ograniczeń”, jakość i raport."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.modules.analysis.application.geology import GeologyOutcome
from app.schemas.geology import GeologyResult
from app.services.geology import (
    build_geology,
    disabled_geology,
    failed_geology,
    geology_from_snapshot,
    geology_sources,
    geology_warnings,
)
from app.services.report_sections.geology import _geology_context, _geology_finding, _geology_limitations
from tests.test_geology_contract import FakeGeology, _run
from app.modules.imports.composition import OgcTransportError
from app.shared.provenance import Provenance

EMPTY = b'{"features": []}'


def _result(case: str = "gora_kalwaria_23_8", fake: FakeGeology | None = None) -> GeologyResult:
    return build_geology(_run(case, fake))


def test_mapping_keeps_facts_geometry_and_snapshot_roundtrip() -> None:
    section = _result("lodz_38_25")
    assert section.status == "available" and section.conditions is not None and section.objects is not None
    assert section.conditions.items and section.conditions.items[0].geometry_geojson
    assert section.objects.items and all(item.geometry_geojson for item in section.objects.items)
    assert section.objects.items[0].geometry_geojson["geometry"]["type"] == "Point"
    assert section.source is not None and section.source.source_id == "pig_geology_rest" and section.source.manual_review_required
    assert "1955" in (section.source.data_as_of_reason or "")
    assert "smgp_surface_geology" in section.not_covered and "water_table_depth" in section.not_covered
    assert geology_from_snapshot(json.loads(section.model_dump_json())) == section
    assert geology_sources(section) == [section.source]
    assert all(w.code.startswith("GEOLOGY_") for w in geology_warnings(section))


def test_missing_states_are_never_a_clean_negative() -> None:
    legacy = geology_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.conditions is None and legacy.objects is None and legacy.source is None
    for section in (disabled_geology(), failed_geology("RuntimeError")):
        assert section.status == "unavailable" and section.reason_code and section.objects is None and section.conditions is None
    text, basis = _geology_finding(legacy)
    assert "Brak danych nie oznacza dobrych warunków" in text and basis is None


def test_no_coverage_and_total_outage_are_distinct() -> None:
    no_cov = _result("mogilany_151_6", FakeGeology("mogilany_151_6", overrides={"geology_conditions": EMPTY}))
    assert no_cov.status == "no_coverage" and no_cov.reason_code == "GEOLOGY_CONDITIONS_NOT_MAPPED"
    assert no_cov.conditions is not None and no_cov.conditions.status == "no_coverage" and not no_cov.conditions.items
    assert no_cov.objects is not None and no_cov.objects.status == "no_match" and no_cov.objects.summary is not None
    error = OgcTransportError("HTTP 500", source=Provenance(source_id="pig_geology_rest"))
    outage = _result("mogilany_151_6", FakeGeology("mogilany_151_6", errors={r: error for r in ("geology_conditions", "geology_cbdh", "geology_cbdg")}))
    assert outage.status == "unavailable" and outage.reason_code != no_cov.reason_code
    assert outage.objects is not None and outage.objects.summary is None and outage.objects.items == []


def test_validator_rejects_facts_without_available_and_empty_available() -> None:
    data = json.loads(_result().model_dump_json())
    data["status"] = "no_coverage"
    with pytest.raises(ValidationError):
        GeologyResult.model_validate(data)
    empty = json.loads(_result("mogilany_151_6", FakeGeology("mogilany_151_6", overrides={"geology_conditions": EMPTY})).model_dump_json())
    empty["status"] = "available"
    with pytest.raises(ValidationError):
        GeologyResult.model_validate(empty)
    unsourced = json.loads(_result().model_dump_json())
    unsourced["source"] = None
    with pytest.raises(ValidationError):
        GeologyResult.model_validate(unsourced)
    nocode = json.loads(disabled_geology().model_dump_json())
    nocode["reason_code"] = None
    with pytest.raises(ValidationError):
        GeologyResult.model_validate(nocode)
    unavailable_part = json.loads(_result().model_dump_json())
    unavailable_part["objects"] = {"status": "unavailable", "reason_code": None, "summary": None, "items": [], "items_truncated": False}
    with pytest.raises(ValidationError):
        GeologyResult.model_validate(unavailable_part)


def test_unavailable_objects_cannot_carry_summary_or_items() -> None:
    data = json.loads(_result("lodz_38_25").model_dump_json())
    data["objects"]["status"] = "unavailable"
    data["objects"]["reason_code"] = "GEOLOGY_SERVICE_ERROR"
    with pytest.raises(ValidationError):
        GeologyResult.model_validate(data)


def test_report_context_and_limitations_state_scale_and_scope() -> None:
    section = _result("lodz_38_25")
    context = _geology_context(section)
    assert context["status"] == "available" and context["summary"]["hydro"] >= 1 and context["listed"]
    assert context["conditions"][0]["conditions"].startswith("Warunki budowlane dobre")
    assert context["conditions_coverage"] == "100,0%"
    assert any("zwierciadła" in item for item in context["not_covered"])
    text, basis = _geology_finding(section)
    assert "warunki budowlane (mapa 1:300 000)" in text and basis == "computed"
    joined = " ".join(_geology_limitations(section))
    assert "1:300 000" in joined and "Poza zakresem sekcji geologii" in joined


def test_report_context_for_unavailable_part_states_no_data_not_none() -> None:
    error = OgcTransportError("HTTP 503", source=Provenance(source_id="pig_geology_rest"))
    section = _result("gora_kalwaria_23_8", FakeGeology("gora_kalwaria_23_8", errors={"geology_cbdh": error}))
    context = _geology_context(section)
    assert context["objects_status"] == "unavailable" and context["summary"] is None and context["listed"] == []
    assert section.warnings and any("braku wody" in w for w in section.warnings)


def test_outcome_without_parts_maps_without_blocks() -> None:
    section = build_geology(GeologyOutcome("unknown", "UNEXPECTED_ERROR", radius_m=200.0))
    assert section.status == "unknown" and section.conditions is None and section.objects is None
