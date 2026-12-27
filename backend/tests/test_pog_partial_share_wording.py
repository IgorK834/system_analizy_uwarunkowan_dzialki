"""Częściowe pokrycie POG: API, podsumowanie i raport mówią, jaka część działki ma strefę (dane syntetyczne)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from shapely.geometry import box

from app.services import analysis_orchestrator as orchestrator
from app.services.report_sections.findings import _pog_finding
from app.services.report_summary import build_result_summary
from app.shared.planning_status import pog_zone_share_note_pl
from tests.report_map_reference import load_fixture

_NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)
_LEGAL_FORCE = "http://inspire.ec.europa.eu/codelist/ProcessStepGeneralValue/legalForce"


def _analyse(monkeypatch: pytest.MonkeyPatch, zone_width_m: float):
    """Działka 1000 × 1000 m; strefa obejmuje tylko pas o szerokości ``zone_width_m``, reszta leży poza aktem."""
    act = {
        "act_version_id": 1,
        "act_identifier": "PL.SYNTHETIC/000000-POG/1POG",
        "object_version_id": "v1",
        "content_hash": "0" * 64,
        "legal_status": "binding",
        "raw_legal_status": _LEGAL_FORCE,
        "data_release_id": 1,
        "release_label": "synthetic",
        "artifact_sha256": "1" * 64,
        "status_confirmed_at": _NOW,
        "features_on_parcel": 1,
        "has_spatial_data": True,
    }
    row = {
        "act_version_id": 1,
        "feature_type": "planning_zone",
        "feature_identifier": "1POG-1SO",
        "symbol": "SO",
        "geometry_wkt": box(1000.0 - zone_width_m, 0, 1500, 1000).wkt,
    }
    monkeypatch.setattr(orchestrator, "active_pog_state", lambda db: {"id": 1})
    monkeypatch.setattr(orchestrator, "find_pog_acts_for_parcel", lambda *args, **kwargs: [act])
    monkeypatch.setattr(orchestrator, "load_pog_state_features", lambda *args, **kwargs: [row])
    monkeypatch.setattr(orchestrator, "load_pog_act_provenance", lambda *args: None)
    result = orchestrator._analyze_pog_local_release(object(), box(0, 0, 1000, 1000), "0000001")
    assert result is not None
    return result[0], result[2]


@pytest.mark.parametrize(("width", "shown"), [(20.0, "2,00%"), (0.0000001, "mniej niż 0,01%")])
def test_partial_coverage_states_share(monkeypatch: pytest.MonkeyPatch, width: float, shown: str) -> None:
    pog, warnings = _analyse(monkeypatch, width)
    expected = f"strefy POG obejmują {shown} powierzchni działki, dla reszty strefa jest nieustalona"

    assert pog.coverage_status == "partial"
    warning = next(item for item in warnings if item.code == "POG_COVERAGE_PARTIAL")
    assert expected in warning.message
    assert "nie oznacza braku planu" in warning.message
    assert expected in _pog_finding(pog)[0]
    response, _ = load_fixture("multizone")
    summary = build_result_summary(response.model_copy(update={"pog": pog}))
    line = next(item for item in summary.known if item.topic == "pog")
    assert expected in line.text


def test_share_note_is_silent_without_a_gap_or_without_zones() -> None:
    assert pog_zone_share_note_pl([]) is None
    assert pog_zone_share_note_pl([60.0, 39.95]) is None
    assert pog_zone_share_note_pl([60.0, 39.0]) is not None
