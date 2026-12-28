"""Wartości liczbowe podane dla list stref łączonych spójnikiem (mpzp-parser/3.6-det). Zdania napisane na potrzeby testu."""

from __future__ import annotations

import pytest

from app.modules.planning.domain.quantity_engine import extract_quantities
from app.services.mpzp_parser_descriptive import describe_text


def _heights(text: str, symbol: str) -> list[float]:
    return [m.value for m in extract_quantities(text, target_symbol=symbol).matches if m.parameter == "max_building_height_m"]


@pytest.mark.parametrize(
    "lead",
    [
        "Dla terenu 22MN i terenu 35MN",
        "Dla terenu 22MN oraz terenów 35MN i 36MN",
        "Dla terenu 22MN a także terenu 35MN",
        "Dla terenu 22MN, terenu 35MN",
        "Dla terenu 22MN i dla terenu 35MN",
        "Dla terenu 22MN oraz na terenie 35MN",
        "Dla terenów 1MN-5MN i terenu o symbolu 35MN",
        "Dla terenu 22MN i terenu oznaczonego symbolem 35MN",
        "Dla terenu 22MN,\ni terenu\n35MN",
    ],
)
def test_every_zone_of_a_joined_list_gets_the_value(lead: str) -> None:
    text = f"{lead} ustala się maksymalną wysokość zabudowy 9 m."
    assert _heights(text, "35MN") == [9.0]
    assert _heights(text, "22MN") == ([] if "1MN-5MN" in lead else [9.0])  # 22MN nie należy do przedziału 1MN-5MN
    assert _heights(text, "44MN") == []


def test_joined_list_after_the_value() -> None:
    text = "1) maksymalna wysokość zabudowy:\na) 9 m na terenie 22MN i terenie 35MN,\nb) 12 m na terenie 44MN."
    assert _heights(text, "35MN") == [9.0]
    assert _heights(text, "22MN") == [9.0]
    assert _heights(text, "44MN") == [12.0]


def test_joined_list_in_a_header_applies_to_its_points() -> None:
    text = "1) dla terenu 22MN i terenu 35MN:\na) maksymalna wysokość zabudowy 9 m;\n2) dla terenu 44MN:\na) maksymalna wysokość zabudowy 12 m."
    assert _heights(text, "35MN") == [9.0]
    assert _heights(text, "44MN") == [12.0]


def test_remaining_zones_exclude_every_zone_of_a_joined_list() -> None:
    text = (
        "1) dla terenu 22MN i terenu 35MN: maksymalna wysokość zabudowy 9 m;\n"
        "2) dla pozostałych terenów: maksymalna wysokość zabudowy 12 m."
    )
    assert _heights(text, "35MN") == [9.0]
    assert _heights(text, "44MN") == [12.0]


@pytest.mark.parametrize(
    "text",
    [
        # drugi teren ma własną wartość albo nie jest adresatem zapisu
        "Dla terenu 22MN maksymalna wysokość zabudowy 9 m i terenu 35MN 12 m.",
        "Dla terenu 22MN i terenu zieleni ustala się maksymalną wysokość zabudowy 9 m; teren 35MN bez zmian.",
        "Dla terenu 22MN ustala się maksymalną wysokość zabudowy 9 m, a teren 35MN pozostaje niezabudowany.",
        # przy „odpowiednio” nie wiadomo, która liczba należy do dopisanej strefy
        "Dla terenu 22MN i terenu 35MN maksymalna wysokość zabudowy wynosi odpowiednio 9 m i 12 m.",
    ],
)
def test_value_does_not_leak_to_a_zone_outside_the_list(text: str) -> None:
    assert 9.0 not in _heights(text, "35MN")


@pytest.mark.parametrize("joint", ["i terenu oznaczonego symbolem", ", a także terenu"])
def test_descriptive_statements_read_the_same_joined_lists(joint: str) -> None:
    text = f"Dla terenu 22MN{' ' if joint[0] != ',' else ''}{joint} 35MN ustala się dach płaski."
    assert [(p.value, p.manual_review_required) for p in describe_text(text, "35MN") if p.name == "roof_geometry"] == [
        ("płaski", False)
    ]
    assert not [p for p in describe_text(text, "44MN") if p.name == "roof_geometry"]
