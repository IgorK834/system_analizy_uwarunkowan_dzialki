"""Listy stref łączone przecinkiem z powtórzonym przyimkiem (mpzp-parser/3.10-det). Zdania i symbole testowe."""

from __future__ import annotations

import pytest

from app.modules.planning.domain.descriptive_engine import find_prohibitions
from app.modules.planning.domain.quantity_engine import _detect_scope, extract_quantities
from tests.test_mpzp_parser_foreign_values import _values

_HEAD = "§ 5. 1. Dla terenów oznaczonych symbolami 22MN i 35MN ustala się:\n"


def _height(text: str, symbol: str) -> list[float]:
    return [m.value for m in extract_quantities(text, target_symbol=symbol).matches if m.parameter == "max_building_height_m"]


@pytest.mark.parametrize("mode", ["legacy", "blocks"])
@pytest.mark.parametrize(
    "line",
    [
        "dla terenu 22MN, dla terenu 35MN: maksymalna wysokość zabudowy 9 m.",
        "na terenie 22MN, na terenie 35MN – maksymalna wysokość zabudowy 9 m.",
        "dla terenu 22MN, a także dla terenu 35MN: maksymalna wysokość zabudowy 9 m.",
    ],
)
def test_repeated_lead_addresses_both_zones(mode: str, line: str) -> None:
    pages = [_HEAD + "1) " + line]
    assert _values(pages, "22MN", "max_building_height_m", mode) == {9.0}
    assert _values(pages, "35MN", "max_building_height_m", mode) == {9.0}


def _listed(text: str) -> tuple[str, ...]:
    scope = _detect_scope(text, 0, len(text))
    assert scope is not None
    return scope.symbols


@pytest.mark.parametrize(
    "text",
    [
        "dla terenu 22MN 9 m, dla terenu 35MN 12 m.",
        "maksymalna wysokość 9 m dla terenu 22MN, dla terenu 35MN: 12 m.",
        "dla terenu 22MN, dla terenu 35MN 12 m.",
        "dla terenu 22MN; dla terenu 35MN: 12 m.",
        "dla terenu 22MN,\nDziennik Urzędowy Województwa Testowego – 3 – Poz. 7\ndla terenu 35MN: 12 m.",
        "dla terenu 22MN, na terenie 35MN: 12 m.",
    ],
)
def test_other_statement_is_not_joined_to_list(text: str) -> None:
    assert _listed(text) == ("22MN",)


@pytest.mark.parametrize(
    "text",
    [
        "dla terenu 22MN, dla terenu 35MN: 9 m.",
        "w terenie 22MN, w terenie 35MN – 9 m.",
        "dla terenu 22MN, dla terenu 35MN ustala się wysokość 9 m.",
        "dla terenu 22MN, dla terenu 35MN\n- wysokość 9 m.",
    ],
)
def test_closed_list_is_joined(text: str) -> None:
    assert _listed(text) == ("22MN", "35MN")


def test_lettered_rows_stay_separate() -> None:
    text = "1) maksymalna wysokość zabudowy:\na) dla terenu 22MN: 9 m,\nb) dla terenu 35MN: 12 m."
    assert (_height(text, "22MN"), _height(text, "35MN")) == ([9.0], [12.0])


def test_repeated_lead_applies_to_descriptive_statements() -> None:
    text = "1) dla terenu 22MN, dla terenu 35MN: zakaz lokalizacji garaży."
    assert find_prohibitions(text, "35MN") and find_prohibitions(text, "22MN")
    assert not find_prohibitions(text, "7MN")
