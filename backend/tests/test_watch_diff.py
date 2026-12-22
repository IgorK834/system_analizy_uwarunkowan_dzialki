"""Diff obserwowanej działki (#347, ADR-068): rzut sekcji i porównanie sekcja po sekcji.

Punkt wyjścia to zamrożona, prawdziwa odpowiedź analizy działki 146510_8.0502.1/3 (``fixtures/watch``; ULDK, ISOK, GDOŚ, NMT z
zamrożonych odpowiedzi). Warianty „przed/po” powstają przez jawne zmiany pól tej odpowiedzi (strefa MPZP, wersja aktu POG, awaria
źródła), więc testy sprawdzają regułę (np. „niedostępne ≠ zmienione”), a nie ręcznie uproszczony fixture.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from app.modules.watch.domain.diff import Change, compare_projections, summarize, values_equal
from app.modules.watch.domain.projection import (
    DEFAULT_SECTIONS,
    KNOWN_SECTIONS,
    build_projections,
    parse_sections,
    strip_volatile,
    topic_of,
)
from app.modules.watch.domain.schedule import clamp_interval, retry_delay_minutes

FROZEN = json.loads((Path(__file__).parent / "fixtures" / "watch" / "analysis_146510_8.0502.1_3.json").read_text("utf-8"))
SECTIONS = ("parcel", "mpzp", "pog", "risk_flood", "risk_nature", "heritage", "landslides")


def _zone(symbol: str = "1MN", *, height: float | None = 9.0, act: str = "PL.ZIPPZP.1/MPZP/1", **extra: Any) -> dict[str, Any]:
    return {
        "zone_symbol": symbol,
        "primary_use": "zabudowa mieszkaniowa jednorodzinna",
        "max_building_height_m": height,
        "max_floors": 2,
        "min_biologically_active_pct": 40.0,
        "intersection_area_sqm": 1200.5,
        "intersection_pct": 100.0,
        "is_dominant": True,
        "act_identifier": act,
        "zone_id": "db-row-17",  # techniczny identyfikator wiersza: nie wolno go porównywać
        "parameters": [{"evidence": "§ 5 ust. 2", "confidence": 0.7}],
        "source": {"fetched_at": "2026-12-01T10:00:00Z"},
        **extra,
    }


def _act(identifier: str = "PL.ZIPPZP.1/MPZP/1", **extra: Any) -> dict[str, Any]:
    return {
        "act_identifier": identifier,
        "title": "Uchwała w sprawie MPZP",
        "resolution_number": "XV/120/2020",
        "legal_status": "binding",
        "precedence": "applies",
        "effective_from": "2020-05-01",
        **extra,
    }


def _response(**changes: Any) -> dict[str, Any]:
    response = copy.deepcopy(FROZEN)
    response["mpzp_status"] = {**response["mpzp_status"], "status": "available", "reason_code": "MPZP_FOUND", "label": "x"}
    response["mpzp_zones"] = [_zone()]
    response["mpzp_acts"] = [_act()]
    for key, value in changes.items():
        response[key] = value
    return response


def _project(response: dict[str, Any], sections: tuple[str, ...] = SECTIONS) -> dict[str, dict[str, Any]]:
    return build_projections(response, sections)


def _compare(before: dict[str, Any], after: dict[str, Any], sections: tuple[str, ...] = SECTIONS):
    return compare_projections(_project(before, sections), _project(after, sections))


def _texts(changes: list[Change]) -> list[str]:
    return [change.description for change in changes]


# --- projekcja ---------------------------------------------------------------------------------------------------------


def test_projection_of_the_frozen_response_keeps_statuses_and_drops_technical_fields() -> None:
    projections = _project(FROZEN, SECTIONS)
    assert projections["mpzp"]["status"] == "unavailable"  # źródło MPZP nie odpowiedziało w zamrożonej analizie
    assert projections["risk_flood"]["status"] == "available" and projections["risk_nature"]["status"] == "available"
    assert projections["heritage"]["status"] == "unavailable" and projections["landslides"]["status"] == "unknown"
    assert projections["pog"]["status"] == "available"
    flat = json.dumps(projections)
    for volatile in ("fetched_at", "retrieved_at", "geometry_geojson", "registry_state_id", "access_token", "request_id"):
        assert volatile not in flat
    # status jest polem rzutu, nie powtarza się w danych sekcji
    assert "status" not in projections["risk_flood"]["data"]["section"]
    assert projections["parcel"]["data"]["metrics"]["area_sqm"] == FROZEN["parcel"]["metrics"]["area_sqm"]


def test_missing_section_is_unknown_not_empty() -> None:
    response = copy.deepcopy(FROZEN)
    response["geology"] = None
    projection = build_projections(response, ("geology", "risk_flood"))
    assert projection["geology"] == {"status": "unknown", "data": None}
    response["risk_sections"] = []
    assert build_projections(response, ("risk_flood",))["risk_flood"]["status"] == "unknown"


def test_pog_with_unavailable_source_or_unknown_coverage_is_not_decidable() -> None:
    response = copy.deepcopy(FROZEN)
    response["pog"]["data_availability"] = "unavailable"
    assert build_projections(response, ("pog",))["pog"]["status"] == "unavailable"
    response["pog"]["data_availability"] = "stale"  # nieświeże, ale odczytane: to nadal stan źródła
    response["pog"]["coverage_status"] = "unknown"
    assert build_projections(response, ("pog",))["pog"]["status"] == "unknown"


def test_parse_sections_ignores_unknown_names_and_falls_back_to_defaults() -> None:
    assert parse_sections("mpzp, pog ,nope") == ("mpzp", "pog")
    assert parse_sections("") == DEFAULT_SECTIONS and parse_sections("nope") == DEFAULT_SECTIONS and parse_sections(None) == DEFAULT_SECTIONS
    assert set(DEFAULT_SECTIONS) <= set(KNOWN_SECTIONS)
    assert topic_of("mpzp") == "planning" and topic_of("risk_flood") == "risk" and topic_of("market") == "context"


def test_strip_volatile_keeps_null_values() -> None:
    assert strip_volatile({"a": None, "retrieved_at": "x", "n": [{"source": 1, "b": 0}]}) == {"a": None, "n": [{"b": 0}]}


# --- brak zmiany --------------------------------------------------------------------------------------------------------


def test_identical_results_produce_no_changes_and_technical_noise_is_ignored() -> None:
    before = _response()
    after = _response()
    after["analysis_id"] = 999
    after["analyzed_at"] = "2027-01-01T00:00:00Z"
    after["mpzp_zones"][0]["zone_id"] = "db-row-99"
    after["mpzp_zones"][0]["source"] = {"fetched_at": "2027-01-01T00:00:00Z"}
    after["mpzp_zones"][0]["parameters"] = [{"evidence": "inny fragment", "confidence": 0.9}]
    after["pog"]["registry_state_id"] = 12345  # numer stanu krajowego rośnie przy imporcie dowolnej gminy
    after["pog"]["data_availability"] = "stale"
    result = _compare(before, after)
    assert result.changes == []
    states = {section.key: section.state for section in result.sections}
    assert states["mpzp"] == states["pog"] == states["risk_flood"] == "unchanged"
    # sekcje, których źródło nie odpowiedziało po obu stronach, są niesprawdzone, a nie „bez zmian”
    assert states["heritage"] == "unverifiable" and states["landslides"] == "unverifiable"


# --- zmiany planistyczne -------------------------------------------------------------------------------------------------


def test_zone_parameter_change_is_described_with_zone_and_values() -> None:
    before, after = _response(), _response()
    after["mpzp_zones"] = [_zone(height=12.0)]
    result = _compare(before, after)
    assert [change.kind for change in result.changes] == ["changed"]
    change = result.changes[0]
    assert (change.section, change.before, change.after) == ("mpzp", 9.0, 12.0)
    assert "[1MN]" in change.description and "maks. wysokość zabudowy [m]" in change.description and "9 → 12" in change.description
    assert change.as_dict()["topic"] == "planning" and change.as_dict()["section_label"] == "Miejscowy plan (MPZP)"
    assert "1 zmiana: Miejscowy plan (MPZP) (1)." == summarize(result.changes)


def test_new_zone_and_new_act_are_reported_as_added_and_removed_zone_as_removed() -> None:
    before = _response()
    after = _response()
    after["mpzp_zones"] = [_zone(), _zone("2U", height=15.0, is_dominant=False)]
    after["mpzp_acts"] = [_act(), _act("PL.ZIPPZP.2/MPZP/7", title="Zmiana planu")]
    result = _compare(before, after)
    kinds = {(change.kind, change.path[-1] if change.path else "") for change in result.changes}
    assert ("added", "[2U]") in kinds and ("added", "[PL.ZIPPZP.2/MPZP/7]") in kinds
    assert any("dodano" in text and "2U" in text for text in _texts(result.changes))
    reverse = compare_projections(_project(after), _project(before))
    assert {change.kind for change in reverse.changes} == {"removed"}


def test_act_legal_status_and_effective_dates_changes_are_detected() -> None:
    before, after = _response(), _response()
    after["mpzp_acts"] = [_act(legal_status="not_binding", effective_to="2026-12-31", precedence="superseded")]
    result = _compare(before, after)
    paths = {change.path[-1] for change in result.changes}
    assert {"status prawny", "obowiązuje do", "pierwszeństwo"} <= paths


def test_pog_new_act_version_changes_the_watched_parcel_with_a_description() -> None:
    """Zmiana wydania POG (nowa wersja aktu w rejestrze) daje diff z opisem zmiany wersji i pokrycia."""
    before = _response()
    after = _response()
    after["pog"] = {
        **after["pog"],
        "coverage_status": "available",
        "act": {"id": "pog-1", "act_identifier": "PL.ZIPPZP.9999/POG/1", "act_version": "2", "title": "POG gminy", "valid_from": "2026-12-01"},
        "pinned_act_versions": [
            {"act_version_id": 77, "act_identifier": "PL.ZIPPZP.9999/POG/1", "object_version_id": "2", "content_hash": "a" * 64, "legal_status": "binding"}
        ],
        "registry_state_id": 4242,
    }
    result = _compare(before, after)
    assert {change.section for change in result.changes} == {"pog"}
    descriptions = " | ".join(_texts(result.changes))
    assert "Plan ogólny gminy (POG)" in descriptions and "wersje aktów POG" in descriptions and "pokrycie danymi: partial → available" in descriptions
    assert all(change.as_dict()["topic"] == "planning" for change in result.changes)
    # po drugim, identycznym sprawdzeniu nie ma już zmian (baseline został przesunięty)
    again = compare_projections(result.baseline, _project(after))
    assert again.changes == []


def test_status_transition_between_decidable_states_is_a_change() -> None:
    before = _response()
    after = _response()
    after["mpzp_status"] = {**after["mpzp_status"], "status": "no_match"}
    after["mpzp_zones"] = []
    after["mpzp_acts"] = []
    result = _compare(before, after)
    texts = _texts(result.changes)
    assert any("stan sekcji zmienił się z „dane dostępne” na „brak wyniku w zasięgu”" in text for text in texts)
    assert any("usunięto" in text and "1MN" in text for text in texts)


# --- niedostępne ≠ zmienione ---------------------------------------------------------------------------------------------


def test_source_outage_is_not_a_change_and_keeps_the_previous_baseline() -> None:
    before = _response()
    outage = _response(mpzp_zones=[], mpzp_acts=[])
    outage["mpzp_status"] = {**outage["mpzp_status"], "status": "unavailable"}
    result = _compare(before, outage)
    assert result.changes == []
    mpzp = next(section for section in result.sections if section.key == "mpzp")
    assert mpzp.state == "unverifiable" and mpzp.skipped[0].reason == "unavailable" and mpzp.skipped[0].side == "current"
    # poprzedni, rozstrzygalny stan (strefa 1MN) zostaje w baseline'ie
    assert result.baseline["mpzp"]["status"] == "available"
    assert result.baseline["mpzp"]["data"]["zones"][0]["zone_symbol"] == "1MN"
    # po ustąpieniu awarii identyczny wynik nie jest „dodaniem” strefy
    recovered = compare_projections(result.baseline, _project(_response()))
    assert recovered.changes == []
    # a prawdziwa zmiana po awarii jest porównywana z ostatnim rozstrzygalnym stanem
    changed = _response()
    changed["mpzp_zones"] = [_zone(height=14.0)]
    after_outage = compare_projections(result.baseline, _project(changed))
    assert [(c.before, c.after) for c in after_outage.changes] == [(9.0, 14.0)]


@pytest.mark.parametrize("status", ["unavailable", "unknown", "error"])
def test_nested_undecidable_subsection_is_skipped_without_false_removals(status: str) -> None:
    before = {"x": {"status": "available", "data": {"items": [{"id": "a", "n": 1}, {"id": "b", "n": 2}], "wms": {"status": "available", "count": 5}}}}
    after = {"x": {"status": "available", "data": {"items": [{"id": "a", "n": 1}, {"id": "b", "n": 2}], "wms": {"status": status, "count": None}}}}
    result = compare_projections(before, after)
    assert result.changes == []
    assert result.skipped[0].path == ("wms",) and result.skipped[0].reason == status
    assert result.baseline["x"]["data"]["wms"] == {"status": "available", "count": 5}  # zachowany poprzedni stan podsekcji


def test_first_decidable_observation_after_outage_is_established_not_changed() -> None:
    before = _response()
    before["mpzp_status"] = {**before["mpzp_status"], "status": "unavailable"}
    before["mpzp_zones"] = []
    after = _response()
    result = _compare(before, after)
    assert result.changes == []
    mpzp = next(section for section in result.sections if section.key == "mpzp")
    assert mpzp.state == "established" and mpzp.skipped[0].side == "baseline"
    assert result.baseline["mpzp"]["data"]["zones"][0]["zone_symbol"] == "1MN"


def test_section_missing_from_the_baseline_is_established_not_changed() -> None:
    baseline = {key: value for key, value in _project(_response()).items() if key != "pog"}
    result = compare_projections(baseline, _project(_response()))
    assert result.changes == [] and "pog" in result.established
    unverifiable_first = compare_projections({}, _project(_response(), ("heritage",)))
    assert unverifiable_first.sections[0].state == "unverifiable" and unverifiable_first.changes == []


def test_sections_outside_the_current_set_are_kept_in_the_baseline() -> None:
    baseline = _project(_response(), ("pog", "mpzp"))
    result = compare_projections(baseline, _project(_response(), ("pog",)))
    assert set(result.baseline) == {"pog", "mpzp"}


# --- null, zero i liczby ----------------------------------------------------------------------------------------------


def test_null_is_not_zero_and_bool_is_not_a_number() -> None:
    assert not values_equal(None, 0) and not values_equal(0, None) and not values_equal(True, 1) and not values_equal(False, 0)
    assert values_equal(None, None) and values_equal(0, 0.0) and values_equal("a", "a") and not values_equal("a", "b")
    before, after = _response(), _response()
    before["mpzp_zones"] = [_zone(height=None)]
    after["mpzp_zones"] = [_zone(height=0.0)]
    result = _compare(before, after)
    assert [(c.before, c.after) for c in result.changes] == [(None, 0.0)]
    assert "brak wartości → 0" in result.changes[0].description


def test_numbers_are_compared_with_a_tolerance_against_rounding_noise() -> None:
    assert values_equal(100.0, 100.004) and values_equal(15893.4585, 15893.4600) and not values_equal(100.0, 100.5)
    before, after = _response(), _response()
    after["parcel"]["metrics"]["area_sqm"] = FROZEN["parcel"]["metrics"]["area_sqm"] + 0.003
    assert _compare(before, after).changes == []
    after["parcel"]["metrics"]["area_sqm"] = FROZEN["parcel"]["metrics"]["area_sqm"] + 25.0
    changes = _compare(before, after).changes
    assert len(changes) == 1 and changes[0].section == "parcel" and "pole [m²]" in changes[0].description


# --- listy -----------------------------------------------------------------------------------------------------------


def test_reordering_and_duplicate_identities_are_not_changes() -> None:
    a = {"x": {"status": "available", "data": {"zones": [_zone("1MN"), _zone("2U", height=15.0), _zone("2U", height=15.0, max_floors=3)]}}}
    b = {"x": {"status": "available", "data": {"zones": [_zone("2U", height=15.0, max_floors=3), _zone("1MN"), _zone("2U", height=15.0)]}}}
    assert compare_projections(a, b).changes == []


def test_lists_without_identity_are_compared_as_multisets() -> None:
    a = {"x": {"status": "available", "data": {"codes": ["A", "B", "B"]}}}
    b = {"x": {"status": "available", "data": {"codes": ["B", "C", "B"]}}}
    result = compare_projections(a, b)
    assert sorted((c.kind, c.before, c.after) for c in result.changes) == [("added", None, "C"), ("removed", "A", None)]


def test_type_change_and_dict_to_null_are_changes() -> None:
    a = {"x": {"status": "available", "data": {"act": {"id": "1"}}}}
    b = {"x": {"status": "available", "data": {"act": None}}}
    assert [c.kind for c in compare_projections(a, b).changes] == ["changed"]
    c = {"x": {"status": "available", "data": {"act": "tekst"}}}
    assert [ch.kind for ch in compare_projections(a, c).changes] == ["changed"]


def test_summarize_pluralizes_polish_nouns() -> None:
    def make(count: int) -> list[Change]:
        return [Change("pog", ("a",), "changed", 1, 2, "x") for _ in range(count)]

    assert summarize([]) == "Brak zmian."
    assert summarize(make(1)).startswith("1 zmiana:") and summarize(make(3)).startswith("3 zmiany:")
    assert summarize(make(5)).startswith("5 zmian:") and summarize(make(12)).startswith("12 zmian:") and summarize(make(22)).startswith("22 zmiany:")


# --- harmonogram -------------------------------------------------------------------------------------------------------


def test_retry_delay_is_exponential_and_capped() -> None:
    assert [retry_delay_minutes(n) for n in (0, 1, 2, 3, 4)] == [0, 15, 30, 60, 120]
    assert retry_delay_minutes(50) == 24 * 60
    assert clamp_interval(0, minimum=1, maximum=90) == 1 and clamp_interval(400, minimum=1, maximum=90) == 90 and clamp_interval(7, minimum=1, maximum=90) == 7
