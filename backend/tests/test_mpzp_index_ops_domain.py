"""MP-06, przyrost 2 (ADR-037): reguły czyste eksploatacji indeksu — stan „niezweryfikowana”, przenoszenie przeglądów, odsiew fragmentów symboli."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.modules.planning.domain.mpzp_index import (
    UNVERIFIED_AFTER_FAILURES,
    ReadingFacts,
    ReviewedSnapshot,
    canonical_conditions,
    carry_kind,
    normalize_quote,
    reading_differences,
    resolve_review_carry,
    unverified_since_after_failure,
    verification_label,
)
from app.modules.planning.domain.mpzp_index_symbols import REASON_FRAGMENT_OF_COMPOUND, has_own_section, select_index_symbols
from tests.mpzp_index_support import load_pages

NOW = datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)
LAST_OK = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
READ_AT = datetime(2026, 11, 10, 8, 0, tzinfo=timezone.utc)


# --- stan „niezweryfikowana od …” -----------------------------------------------------------------------------------


def test_version_becomes_unverified_only_at_the_third_consecutive_failure() -> None:
    assert UNVERIFIED_AFTER_FAILURES == 3
    for failures in (1, 2):
        assert unverified_since_after_failure(failures_after=failures, current=None, last_success=LAST_OK, fallback=READ_AT) is None
    assert unverified_since_after_failure(failures_after=3, current=None, last_success=LAST_OK, fallback=READ_AT) == LAST_OK


def test_unverified_date_is_the_last_successful_check_and_does_not_move_with_later_failures() -> None:
    first = unverified_since_after_failure(failures_after=3, current=None, last_success=LAST_OK, fallback=READ_AT)
    again = unverified_since_after_failure(failures_after=4, current=first, last_success=NOW, fallback=READ_AT)
    assert again == first == LAST_OK


def test_without_any_successful_check_the_read_date_of_the_version_is_used() -> None:
    assert unverified_since_after_failure(failures_after=3, current=None, last_success=None, fallback=READ_AT) == READ_AT


def test_verification_label_is_polish_and_absent_for_a_verified_version() -> None:
    assert verification_label(LAST_OK) == "niezweryfikowana od 2026-11-20"
    assert verification_label(None) is None


# --- przeniesienie przeglądu ---------------------------------------------------------------------------------------


def facts(value: float | str | None = 12.0, unit: str | None = "m", conditions: str = "[]", quote: str = "wysokość do 12 m") -> ReadingFacts:
    return ReadingFacts(value=value, unit=unit, conditions=conditions, quote=quote)


def snapshot(value_id: int = 1, *, zone: str = "1MN", parameter: str = "max_building_height_m", original: ReadingFacts | None = None,
             current: ReadingFacts | None = None, correction: dict | None = None) -> ReviewedSnapshot:
    return ReviewedSnapshot(
        value_id=value_id, version_id=7, zone_symbol=zone, parameter_name=parameter, original=original or facts(),
        current=current or original or facts(), correction=correction, reviewed_by="anna", reviewed_at=LAST_OK, reason="zgodne z cytatem",
    )


def test_quote_comparison_ignores_runs_of_whitespace() -> None:
    assert normalize_quote("wysokość  do\n 12 m ") == normalize_quote("wysokość do 12 m") == "wysokość do 12 m"
    assert normalize_quote(None) == ""


def test_conditions_are_compared_regardless_of_order_and_spacing() -> None:
    first = canonical_conditions([{"kind": "roof", "quote": "dach  płaski"}, {"kind": "use", "quote": "usługi"}])
    second = canonical_conditions([{"kind": "use", "quote": "usługi"}, {"kind": "roof", "quote": "dach płaski"}])
    assert first == second
    assert first != canonical_conditions([{"kind": "roof", "quote": "dach stromy"}])


@pytest.mark.parametrize(
    ("new", "differences"),
    [
        (facts(), ()),
        (facts(quote="wysokość  do\n12 m"), ()),  # tylko spacje
        (facts(value=13.0), ("value",)),
        (facts(unit="cm"), ("unit",)),
        (facts(conditions='["dach"]'), ("conditions",)),
        (facts(quote="wysokość do 12 m, nie więcej"), ("quote",)),
        (facts(value=13.0, quote="inny cytat"), ("value", "quote")),
    ],
)
def test_reading_differences_name_exactly_what_changed(new: ReadingFacts, differences: tuple[str, ...]) -> None:
    new = ReadingFacts(new.value, new.unit, new.conditions, normalize_quote(new.quote))
    assert reading_differences(facts(), new) == differences


def test_decision_carries_for_the_same_reading_and_not_for_a_changed_one() -> None:
    assert carry_kind(snapshot(), facts()) == "same_reading"
    assert carry_kind(snapshot(), facts(value=13.0)) is None


def test_decision_with_a_correction_carries_for_the_original_reading_and_for_the_corrected_value() -> None:
    corrected = snapshot(original=facts(value=4.0, unit="deg"), current=facts(value=40.0, unit="deg"), correction={"normalized_value": 40.0})
    assert carry_kind(corrected, facts(value=4.0, unit="deg")) == "same_reading"
    assert carry_kind(corrected, facts(value=40.0, unit="deg")) == "matches_correction"
    assert carry_kind(corrected, facts(value=41.0, unit="deg")) is None


def test_resolution_is_one_to_one_and_prefers_identical_readings() -> None:
    previous = [snapshot(1, original=facts(value=12.0)), snapshot(2, original=facts(value=15.0, quote="inny cytat"))]
    candidates = [("1MN", "max_building_height_m", facts(value=15.0, quote="inny cytat")), ("1mn", "max_building_height_m", facts(value=12.0))]
    resolved = {item.new_index: item for item in resolve_review_carry(previous, candidates)}
    assert resolved[0].source.value_id == 2 and resolved[0].kind == "same_reading"
    assert resolved[1].source.value_id == 1 and resolved[1].kind == "same_reading"  # symbol bez względu na wielkość liter


def test_second_identical_value_does_not_inherit_the_same_decision_twice() -> None:
    resolved = resolve_review_carry([snapshot(1)], [("1MN", "max_building_height_m", facts()), ("1MN", "max_building_height_m", facts())])
    assert [item.kind for item in resolved] == ["same_reading", None]
    assert resolved[1].differences == ()


def test_unreviewed_zone_or_parameter_gets_no_resolution() -> None:
    assert resolve_review_carry([snapshot()], [("2MN", "max_building_height_m", facts()), ("1MN", "max_floors", facts())]) == []


def test_changed_reading_of_a_reviewed_pair_is_denied_with_the_differences() -> None:
    (denied,) = resolve_review_carry([snapshot()], [("1MN", "max_building_height_m", facts(value=14.0, quote="wysokość do 14 m"))])
    assert denied.kind is None and denied.differences == ("value", "quote") and denied.source.value_id == 1


# --- fragmenty symboli złożonych (Legnica: ``L1/2`` obok ``1KDL1/2``) -------------------------------------------------


LEGNICA_TEXT = "\n".join(load_pages("legnica_xxiv_220_16"))
LEGNICA_DISCOVERED = ["1MW", "1MN", "1E", "1KDL1/2", "2KDL1/2", "3KDD1/2", "1KDW", "1KD", "L1/2", "2KD", "3KD", "D1/2"]


def test_fragments_of_spaced_compound_symbols_are_skipped_with_the_parent_named() -> None:
    selection = select_index_symbols(LEGNICA_TEXT, LEGNICA_DISCOVERED)
    assert set(selection.kept) == {"1MW", "1MN", "1E", "1KDL1/2", "2KDL1/2", "3KDD1/2", "1KDW"}
    assert {item.symbol: item.detail for item in selection.skipped} == {
        "1KD": "1KDL1/2",
        "L1/2": "1KDL1/2",
        "2KD": "2KDL1/2",
        "3KD": "3KDD1/2",
        "D1/2": "3KDD1/2",
    }
    assert all(item.reason == REASON_FRAGMENT_OF_COMPOUND for item in selection.skipped)


def test_kept_symbols_keep_the_order_of_discovery() -> None:
    selection = select_index_symbols(LEGNICA_TEXT, LEGNICA_DISCOVERED)
    assert list(selection.kept) == [symbol for symbol in LEGNICA_DISCOVERED if symbol in selection.kept]


def test_symbol_requested_by_the_analysis_is_never_skipped() -> None:
    selection = select_index_symbols(LEGNICA_TEXT, LEGNICA_DISCOVERED, protected=["l1/2"])
    assert "L1/2" in selection.kept and "1KD" not in selection.kept


def test_fragment_with_its_own_section_is_kept_and_a_bare_fragment_is_not() -> None:
    text = (
        "§ 3. Dla terenu oznaczonego na rysunku planu symbolem 1A ustala się przeznaczenie: usługi.\n"
        "§ 4. Dla terenu oznaczonego symbolem 1AB ustala się: zabudowa.\n"
    )
    assert has_own_section(text, "1A") and not has_own_section(text, "B")
    selection = select_index_symbols(text, ["1A", "B", "1AB"])
    assert selection.kept == ("1A", "1AB")
    assert [(item.symbol, item.detail) for item in selection.skipped] == [("B", "1AB")]


def test_symbols_without_any_relation_are_all_kept() -> None:
    assert select_index_symbols("§ 1. Dla terenu symbolem 1MN ustala się: dom.", ["1MN", "2U", "3ZP"]).kept == ("1MN", "2U", "3ZP")
