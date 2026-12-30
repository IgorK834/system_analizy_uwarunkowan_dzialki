"""Kąt z zakazu dotyczącego dachu nie jest kątem dopuszczonym; strefa o symbolu jednoliterowym w liście stref.

Zdania i symbole są wymyślone.
"""

from __future__ import annotations

import pytest

from app.modules.planning.domain.quantity_engine import ROOF_EXCEPTION_FLAG, extract_quantities, find_quantities
from app.services.mpzp_parser_numeric import extract_numeric_matches


def _angles(text: str) -> set[tuple[str, float]]:
    return {(m.parameter, m.value) for m in find_quantities(text) if m.parameter.startswith("roof_angle")}


@pytest.mark.parametrize(
    "text",
    [
        "Zakaz dachów płaskich o kącie nachylenia do 12°.",
        "Zakaz stosowania dachów płaskich, o kącie nachylenia do 12°.",
        "Zakaz dachów płaskich, jednospadowych o kącie nachylenia do 12°.",
        "Zakaz stosowania blachy i dachów płaskich o kącie nachylenia do 12°.",
        "Dachy płaskie o kącie nachylenia do 12° są zakazane.",
        "Zakazuje się:\na) dachów płaskich o kącie nachylenia do 12°;",
    ],
)
def test_prohibited_roof_gives_no_angle(text: str) -> None:
    assert _angles(text) == set()
    assert any(item.reason == "prohibited_roof" for item in extract_quantities(text).dropped)


@pytest.mark.parametrize(
    "text",
    [
        "Zakazuje się stosowania dachów o kącie nachylenia połaci poniżej 30°.",
        "Nie dopuszcza się dachów o kącie nachylenia powyżej 45°.",
        "Zakaz stosowania kąta nachylenia połaci dachowych mniejszego niż 30°.",
    ],
)
def test_threshold_in_prohibition_gives_no_angle_and_no_opposite_bound(text: str) -> None:
    assert _angles(text) == set()


@pytest.mark.parametrize(
    "text",
    [
        "Zakaz reklam na dachach o kącie nachylenia od 30° do 45°.",
        "Zakaz stosowania blachy, kąt nachylenia dachu od 30° do 45°.",
        "Zakaz lukarn w dachach o kącie nachylenia od 30° do 45°.",
        "Zakaz lokalizacji reklam na budynkach z dachami o kącie nachylenia od 30° do 45°.",
        "Zakaz dachów płaskich, kąt nachylenia połaci dachowych od 30° do 45°.",
        "Zakaz dachów płaskich oraz nakaz stosowania dachów o kącie nachylenia od 30° do 45°.",
        "Kąt nachylenia połaci dachowych od 30° do 45°, z zakazem dachów płaskich.",
    ],
)
def test_prohibition_of_something_else_keeps_angle(text: str) -> None:
    assert _angles(text) == {("roof_angle_min_deg", 30.0), ("roof_angle_max_deg", 45.0)}


def test_limit_written_as_negation_keeps_angle() -> None:
    assert ("roof_angle_max_deg", 45.0) in _angles("Kąt nachylenia dachu nie może przekraczać 45°.")


@pytest.mark.parametrize(
    "text",
    [
        "Zakaz dachów płaskich o kącie nachylenia do 12°, z wyjątkiem garaży.",
        "Zakaz dachów innych niż dwuspadowe o kącie nachylenia od 30° do 45°.",
    ],
)
def test_prohibition_with_exception_requires_review(text: str) -> None:
    matches = [m for m in find_quantities(text) if m.parameter.startswith("roof_angle")]
    assert matches and all(ROOF_EXCEPTION_FLAG in m.flags for m in matches)
    parameters = [m for name, _unit, found in extract_numeric_matches(text) for m in found if name.startswith("roof_angle")]
    assert parameters and all(ROOF_EXCEPTION_FLAG in m.flags for m in parameters)


_PLOTS = (
    "Minimalna powierzchnia działki:\n"
    "᠆ 25 m2 dla terenów oznaczonych symbolami 1QS-3QS, 1V-4V, Y,\n"
    "᠆ 700 m2 dla terenów oznaczonych symbolami 1RQ-9RQ, B,\n"
    "᠆ 900 m2 dla terenów oznaczonych symbolami 1ZQ-2ZQ, J."
)


def _plots(text: str, symbol: str) -> set[float]:
    return {m.value for m in find_quantities(text, target_symbol=symbol) if m.parameter == "min_plot_area_m2"}


@pytest.mark.parametrize(
    ("symbol", "expected"), [("Y", 25.0), ("B", 700.0), ("J", 900.0), ("2V", 25.0), ("5RQ", 700.0)]
)
def test_one_letter_symbol_gets_only_its_own_value(symbol: str, expected: float) -> None:
    assert _plots(_PLOTS, symbol) == {expected}


def test_one_letter_symbol_in_the_middle_of_a_list() -> None:
    text = "Minimalna powierzchnia działki: 300 m2 dla terenów oznaczonych symbolami 1RQ, B i 4V."
    assert _plots(text, "B") == {300.0}


@pytest.mark.parametrize(
    "text",
    [
        "Dla terenu 1RQ, w przypadku podziału, minimalna powierzchnia działki: 300 m2.",
        "Dla terenów 1RQ i W przypadku podziału minimalna powierzchnia działki wynosi 300 m2.",
    ],
)
def test_preposition_is_not_a_list_member(text: str) -> None:
    scopes = {symbol for m in find_quantities(text, target_symbol="W") for symbol in m.scope_symbols}
    assert "W" not in scopes and "w" not in scopes
