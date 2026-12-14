"""Streszczenie raportu (#334): ta sama logika co ``frontend/lib/resultSummary.ts`` (Co wiemy / Czego nie wiemy / Co sprawdzić ręcznie)."""

from __future__ import annotations

from app.services.report_summary import MAX_MANUAL_ITEMS, build_result_summary
from tests.report_map_reference import load_fixture


def _response(**update: object):
    response, _ = load_fixture("multizone")
    return response.model_copy(update=update)


def test_known_lines_cover_the_main_topics_in_order() -> None:
    summary = build_result_summary(_response())
    topics = [line.topic for line in summary.known]
    assert topics == ["mpzp", "pog", "flood", "nature", "terrain", "road"]
    assert len(summary.known) <= 6
    assert not summary.unknown


def test_missing_sources_are_unknown_with_a_reason_never_known() -> None:
    summary = build_result_summary(_response(terrain=None, risk_sections=[], road_context=None, pog=None))
    unknown = {item.id.removesuffix("-unknown") for item in summary.unknown}
    assert {"flood", "nature", "terrain", "road", "pog"} <= unknown
    assert not {"flood", "nature", "terrain", "road", "pog"} & {line.topic for line in summary.known}
    flood = next(item for item in summary.unknown if item.id.startswith("flood"))
    assert "braku ograniczeń" in flood.reason  # brak wyniku nie oznacza braku ograniczeń
    terrain = next(item for item in summary.unknown if item.id.startswith("terrain"))
    assert terrain.reason.startswith("Brak sekcji terenu")  # brak sekcji to niewiadoma, nie teren płaski (null ≠ 0)


def test_unknown_sections_yield_one_aggregated_manual_item_without_repetition() -> None:
    summary = build_result_summary(_response(terrain=None, risk_sections=[], road_context=None, pog=None))
    texts = [item.text for item in summary.manual_shown]
    assert sum(text.startswith("Nie ustalono automatycznie") for text in texts) == 1
    assert len(texts) == len(set(texts))
    assert len(summary.manual_shown) <= MAX_MANUAL_ITEMS and summary.manual_hidden_count >= 0


def test_measured_flat_terrain_is_knowledge_not_unknown() -> None:
    response = _response()
    assert response.terrain is not None
    flat = response.terrain.model_copy(
        update={"min_height_m": 120.0, "max_height_m": 120.0, "height_difference_m": 0.0}
    )
    summary = build_result_summary(response.model_copy(update={"terrain": flat}))
    assert any(line.topic == "terrain" for line in summary.known)  # 0 m to zmierzona wartość
    assert not any(item.id.startswith("terrain") for item in summary.unknown)
