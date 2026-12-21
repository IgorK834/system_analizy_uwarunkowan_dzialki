"""Osuwiska (#315): mapowanie na sekcję API, zapis snapshotu, brak fałszywego „braku osuwisk” i raport."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.schemas.landslides import LandslidesResult
from app.services.landslides import (
    build_landslides,
    disabled_landslides,
    failed_landslides,
    landslides_from_snapshot,
    landslides_sources,
    landslides_warnings,
)
from app.services.report_sections.landslides import _landslides_context, _landslides_finding, _landslides_limitations
from tests.test_landslides_contract import FakeSopo, _run

EMPTY = b'{"results": []}'


def _result(case: str = "gora_kalwaria_23_8") -> LandslidesResult:
    return build_landslides(_run(case))


def test_mapping_keeps_facts_geometry_and_snapshot_roundtrip() -> None:
    section = _result()
    assert section.status == "available" and section.summary is not None and len(section.items) == 8
    assert all(item.geometry_geojson for item in section.items)
    assert section.source is not None and section.source.source_id == "sopo_rest" and section.source.manual_review_required
    assert landslides_from_snapshot(json.loads(section.model_dump_json())) == section
    assert landslides_sources(section) == [section.source]
    assert all(w.code.startswith("LANDSLIDES_") for w in landslides_warnings(section))


def test_missing_states_are_never_a_clean_negative() -> None:
    legacy = landslides_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.summary is None and not legacy.items
    for section in (disabled_landslides(), failed_landslides("RuntimeError")):
        assert section.status == "unavailable" and section.reason_code and section.summary is None
    text, basis = _landslides_finding(legacy)
    assert "Brak danych nie oznacza braku osuwiska" in text and basis is None


def test_no_match_in_register_and_no_coverage_are_distinct() -> None:
    overrides = {"identify_13.json": EMPTY, "identify_12.json": EMPTY}
    in_register = build_landslides(_run("gora_kalwaria_23_8", FakeSopo("gora_kalwaria_23_8", overrides=overrides)))
    assert in_register.status == "no_match" and not in_register.items and (in_register.summary is None or in_register.summary.count == 0)
    other = {**overrides, "stan.json": b'{"features": []}'}
    outside = build_landslides(_run("gora_kalwaria_23_8", FakeSopo("gora_kalwaria_23_8", overrides=other)))
    assert outside.status == "no_coverage" and outside.reason_code != in_register.reason_code


def test_validator_rejects_values_without_available_status() -> None:
    data = json.loads(_result().model_dump_json())
    data["status"] = "no_match"
    with pytest.raises(ValidationError):
        LandslidesResult.model_validate(data)


def test_report_context_and_limitations_state_scale() -> None:
    section = _result()
    context = _landslides_context(section)
    assert context["status"] == "available" and context["summary"]["count"] == 8
    text, basis = _landslides_finding(section)
    assert "najbliższa strefa" in text and basis == "computed"
    assert "1:10 000" in " ".join(str(item) for item in _landslides_limitations(section))
