"""Kilka stref z własnymi wartościami w jednym zdaniu oraz warunek „strefy zieleni” (zdania i symbole wymyślone)."""

from __future__ import annotations

import pytest

from app.modules.planning.domain.quantity_engine import ZONE_ROW_UNVERIFIED_FLAG, extract_quantities
from app.modules.planning.domain.value_conditions import classify_conditions
from tests.test_mpzp_parser_foreign_values import _values as _parsed


def _values(text: str, symbol: str) -> list[tuple[float, bool]]:
    matches = extract_quantities(text, target_symbol=symbol).matches
    return [(match.value, ZONE_ROW_UNVERIFIED_FLAG in match.flags) for match in matches]


@pytest.mark.parametrize(
    "text",
    [
        "wysokość zabudowy: dla terenu 71ZK 9 m, dla terenu 84ZK 12 m.",
        "wysokość zabudowy: dla 71ZK – 9 m, dla 84ZK – 12 m",
        "wysokość zabudowy: w terenie 71ZK do 9 m; w terenie 84ZK do 12 m",
        "dla terenu 71ZK wysokość zabudowy do 9 m, a dla terenu 84ZK do 12 m",
        "wysokość zabudowy: 9 m dla terenu 71ZK, 12 m dla terenu 84ZK",
        "maksymalna wysokość zabudowy: 9 m dla 71ZK, 12 m dla 84ZK",
        "maksymalna wysokość zabudowy 9 m dla terenu 71ZK i 12 m dla terenu 84ZK",
    ],
)
def test_each_zone_gets_only_its_own_value(text: str) -> None:
    assert _values(text, "71ZK") == [(9.0, False)]
    assert _values(text, "84ZK") == [(12.0, False)]
    assert _values(text, "99ZK") == []


@pytest.mark.parametrize("mode", ["legacy", "blocks"])
def test_parser_gives_each_zone_its_own_value(mode: str) -> None:
    pages = [
        "§ 5. 1. Dla terenów oznaczonych symbolami 71ZK i 84ZK ustala się:\n"
        "1) maksymalna wysokość zabudowy: dla terenu 71ZK 9 m, dla terenu 84ZK 12 m."
    ]
    assert _parsed(pages, "71ZK", "max_building_height_m", mode) == {9.0}
    assert _parsed(pages, "84ZK", "max_building_height_m", mode) == {12.0}


def test_every_value_of_an_address_stays_with_it() -> None:
    text = (
        "maksymalna wysokość zabudowy dla terenu 71ZK: 9 m, dla budynków gospodarczych 6 m, "
        "a dla terenu 84ZK: 12 m, dla budynków gospodarczych 5 m"
    )
    assert _values(text, "71ZK") == [(9.0, False), (6.0, False)]
    assert _values(text, "84ZK") == [(12.0, False), (5.0, False)]


def test_value_before_the_first_address_stays_common() -> None:
    text = "maksymalna wysokość zabudowy 8 m; dla terenu 71ZK 9 m, dla terenu 84ZK 12 m"
    assert _values(text, "84ZK") == [(8.0, False), (12.0, False)]


def test_group_of_zones_and_the_remaining_terrains() -> None:
    grouped = "wysokość zabudowy: dla terenów 71ZK i 72ZK 9 m, dla terenu 84ZK 12 m"
    assert _values(grouped, "72ZK") == [(9.0, False)]
    assert _values(grouped, "84ZK") == [(12.0, False)]
    remaining = "wysokość zabudowy: dla terenu 71ZK 9 m, w pozostałych terenach 12 m"
    assert _values(remaining, "71ZK") == [(9.0, False)]
    assert _values(remaining, "84ZK") == [(12.0, False)]


def test_repeated_preposition_without_value_between_is_one_list() -> None:
    text = "wysokość zabudowy: dla terenu 71ZK, dla terenu 84ZK: 12 m"
    assert _values(text, "71ZK") == _values(text, "84ZK") == [(12.0, False)]


@pytest.mark.parametrize(
    "text",
    [
        "wysokość zabudowy: 9 m dla terenu 71ZK, dla terenu 84ZK: 12 m",
        "dla terenu 71ZK wysokość zabudowy 9 m, a 12 m dla terenu 84ZK",
    ],
)
def test_mixed_order_keeps_values_for_review(text: str) -> None:
    for symbol in ("71ZK", "84ZK"):
        assert _values(text, symbol) == [(9.0, True), (12.0, True)]


def test_green_strip_coverage_is_conditional() -> None:
    text = (
        "3. Wyznacza się na rysunku planu strefy zieleni, dla których dodatkowo ustala się:\n"
        "1) minimalny wskaźnik terenu biologicznie czynnego: 60%;\n"
    )
    (match,) = extract_quantities(text, target_symbol="71ZK").matches
    assert [(c.kind, c.label) for c in classify_conditions(text, match.qualifiers)] == [("subzone", "strefa zieleni")]
