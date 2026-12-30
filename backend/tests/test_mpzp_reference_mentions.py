"""Strefa wymieniona tylko jako punkt odniesienia nie dostaje wartości w trybie ``legacy`` (zdania wymyślone)."""

from __future__ import annotations

import pytest

from app.modules.planning.domain.reference_mentions import mention_role
from app.services.mpzp_parser import extract_parameters
from app.services.mpzp_parser_segment import DocumentSegment, find_zone_sections


@pytest.mark.parametrize(
    ("text", "symbol"),
    [
        ("linia zabudowy w odległości 6 m od drogi 7KDW", "7KDW"),
        ("elewacja pełna od strony terenu Ab.1", "Ab.1"),
        ("6 m od linii rozgraniczającej drogę 7KDW", "7KDW"),
        ("6 m od linii rozgraniczających drogi oznaczonej na rysunku planu symbolem 7KDW", "7KDW"),
        ("6 m od drogi publicznej – ulicy Lipowej (7KDD)", "7KDD"),
        ("działek przylegających do terenu 3ZZ", "3ZZ"),
        ("w sąsiedztwie terenu 3ZZ", "3ZZ"),
        ("przy granicy z terenem 3ZZ", "3ZZ"),
        ("obsługa komunikacyjna terenu z drogi 7KDW", "7KDW"),
        ("obsługa terenu z dróg 6KDD, 7KDW oraz z drogi 9KDL", "7KDW"),
        ("obsługa terenu z drogi 9KDL poprzez teren 4QQ", "4QQ"),
        ("dojazd od drogi 2KD L1/2", "L1/2"),
        ("zakaz ogrodzeń pełnych od strony Terenów Ab.1-Ab.5", "Ab.3"),
        ("miejsc postojowych do obsługi działek budowlanych w terenach: 2QQ.1, 2QQ.2", "2QQ.2"),
        ("placów zabaw związanych z Terenami 2QQ.1 i 2QQ.3", "2QQ.3"),
    ],
)
def test_reference_only(text: str, symbol: str) -> None:
    assert mention_role(text, symbol) == "reference"


@pytest.mark.parametrize(
    ("text", "symbol"),
    [
        ("Dla terenu 3ZZ ustala się wysokość 9 m.", "3ZZ"),
        ("Teren drogi dojazdowej, oznaczony symbolem 7KDD", "7KDD"),
        ("publicznie dostępny ciąg pieszy: 7KDX", "7KDX"),
        ("Obsługę komunikacyjną terenów oznaczonych symbolami 3ZZ z drogi 7KDW", "3ZZ"),
        ("odprowadzanie wód opadowych z dróg 7KDD", "7KDD"),
        ("w liniach rozgraniczających drogi oznaczonej symbolem 7KDD", "7KDD"),
        ("na terenach oznaczonych symbolami: od 3ZZ do 5ZZ", "3ZZ"),
        ("od drogi 3ZZ 6 m; dla terenu 3ZZ wysokość 9 m", "3ZZ"),
        ("zdanie bez symbolu", "3ZZ"),
    ],
)
def test_own_mention_keeps_values(text: str, symbol: str) -> None:
    assert mention_role(text, symbol) == "own"


def test_uncertain_wording_is_doubt() -> None:
    assert mention_role("linia zabudowy 6 m od 7KDW", "7KDW") == "doubt"
    assert mention_role("zieleń wzdłuż drogi 7KDW", "7KDW") == "doubt"


def _parameters(symbol: str, *texts: str):
    segments = [
        DocumentSegment(f"seg-{index:04d}", text, index + 1, None, "paragraph") for index, text in enumerate(texts)
    ]
    zone = extract_parameters(find_zone_sections(segments, [symbol]), segments)[0]
    return [(p.name, p.normalized_value, p.manual_review_required) for p in zone.parameters]


_OTHER_ZONE = (
    "§ 5. Dla terenu 3ZZ ustala się: maksymalna wysokość zabudowy 9 m; zakaz lokalizacji garaży; "
    "nieprzekraczalna linia zabudowy w odległości 6 m od drogi 7KDW."
)


def test_reference_paragraph_gives_no_values_and_addressed_zone_keeps_them() -> None:
    assert _parameters("7KDW", _OTHER_ZONE) == []
    names = {name for name, _value, _review in _parameters("3ZZ", _OTHER_ZONE)}
    assert {"max_building_height_m", "prohibition"} <= names


def test_two_paragraphs_on_one_page_are_judged_separately() -> None:
    own = "\n§ 6 1. Dla terenu 7KDW ustala się: maksymalna wysokość zabudowy 4 m."
    values = [(name, value) for name, value, _review in _parameters("7KDW", _OTHER_ZONE + own)]
    assert values == [("max_building_height_m", 4.0)]


def test_next_page_of_own_paragraph_keeps_values() -> None:
    values = _parameters(
        "7KDW",
        "§ 6. Dla terenu 7KDW ustala się:",
        "1) maksymalna wysokość zabudowy 4 m; 2) zieleń od strony drogi 7KDW.",
    )
    assert ("max_building_height_m", 4.0) in [(name, value) for name, value, _review in values]


def test_uncertain_wording_keeps_value_for_review() -> None:
    values = _parameters("7KDW", "§ 5. Maksymalna wysokość zabudowy 9 m, linia zabudowy 6 m od 7KDW.")
    assert values and all(review for _name, _value, review in values)
