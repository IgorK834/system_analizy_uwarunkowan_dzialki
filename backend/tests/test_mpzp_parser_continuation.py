"""Dalsze części sekcji strefy w trybie ``legacy`` (mpzp-parser/3.8-det). Zdania napisane na potrzeby testu."""

from __future__ import annotations

import pytest

from app.services.mpzp_parser import extract_parameters
from app.services.mpzp_parser_continuation import add_continuations
from app.services.mpzp_parser_extract import TextExtractionResult
from app.services.mpzp_parser_segment import find_zone_sections, segment_document


def _extraction(*pages: str) -> TextExtractionResult:
    return TextExtractionResult(
        pages=list(pages), tables=[], extraction_method="text_layer", quality_score=1.0, manual_review_required=False
    )


def _values(symbol: str, *pages: str) -> dict[tuple[str, object], int | None]:
    """(parametr, wartość) -> strona dowodu."""
    extraction = _extraction(*pages)
    segments = segment_document(extraction)
    [(section, parts)] = add_continuations(extraction, segments, find_zone_sections(segments, [symbol]))
    [zone] = extract_parameters([section], parts)
    return {(p.name, p.normalized_value): p.page_number for p in zone.parameters}


def _numbers(symbol: str, *pages: str) -> dict[object, int | None]:
    return {value: page for (name, value), page in _values(symbol, *pages).items() if name == "max_building_height_m"}


_OWN = "§ 5. Dla terenu oznaczonego symbolem 3MW ustala się:\n1) przeznaczenie: zabudowa mieszkaniowa;\n2) parametry:\n"


def test_next_page_of_the_own_section_is_read_with_its_page_number() -> None:
    assert _numbers("3MW", _OWN, "a) maksymalna wysokość zabudowy 17 m.") == {17.0: 2}


def test_repeated_sentence_keeps_the_page_of_the_match() -> None:
    other = "§ 4. Dla terenu oznaczonego symbolem 1MW maksymalna wysokość zabudowy 17 m."
    assert _numbers("3MW", other, _OWN, "a) maksymalna wysokość zabudowy 17 m.") == {17.0: 3}


@pytest.mark.parametrize(
    "row",
    [
        "3) dla terenu oznaczonego symbolem 4MW:",
        "3) dla 4MW:",
        "3) 4MW:",
        "3) 4MW",
        "3) teren 4MW:",
        "3) w odniesieniu do terenów 4MW-6MW:",
        "3) dla jednostki 4MW:",
        "3) dla pozostałych terenów:",
        "3) dla terenów zieleni:",
        "§ 6 Dla zabudowy gospodarczej:",
        "Rozdział 4.",
        "POSTANOWIENIA KOŃCOWE",
    ],
)
def test_nothing_is_read_past_the_address_of_something_else(row: str) -> None:
    page = f"a) maksymalna wysokość zabudowy 17 m;\n{row}\na) maksymalna wysokość zabudowy 9 m."
    assert _numbers("3MW", _OWN, page) == {17.0: 2}


def test_value_before_the_foreign_symbol_in_its_item_is_not_taken() -> None:
    page = "a) maksymalna wysokość zabudowy 17 m;\nb) maksymalna wysokość zabudowy\n9 m w terenie 4MW."
    assert _numbers("3MW", _OWN, page) == {17.0: 2}


def test_row_of_another_zone_at_the_end_of_the_first_part_stops_the_continuation() -> None:
    anchor = _OWN + "3) teren 4MW:\n"
    assert _numbers("3MW", anchor, "a) maksymalna wysokość zabudowy 9 m.") == {}


def test_section_of_zone_listed_with_others_is_continued() -> None:
    anchor = "§ 5. Dla terenów oznaczonych symbolami 2MW, 3MW i 4MW ustala się:\n1) parametry:\n"
    assert _numbers("3MW", anchor, "a) maksymalna wysokość zabudowy 17 m.") == {17.0: 2}


def test_next_paragraph_is_not_read() -> None:
    assert _numbers("3MW", _OWN, "§ 6. Maksymalna wysokość zabudowy 9 m.") == {}


def test_zones_differing_only_in_letter_case_get_no_continuation() -> None:
    other = "§ 4. Dla terenu oznaczonego symbolem 3Mw ustala się zieleń."
    assert _numbers("3MW", other, _OWN, "a) maksymalna wysokość zabudowy 17 m.") == {}
