"""Ogólne reguły przeciw pewnym, a błędnym odczytom parametrów (parser 3.4). Zdania są wymyślone."""

from __future__ import annotations

import pytest

from app.modules.planning.domain.descriptive_engine import find_use_designations
from app.modules.planning.domain.quantity_engine import extract_quantities
from app.services.mpzp_parser import _without_decision_annexes
from app.services.mpzp_parser_extract import TextExtractionResult


def _values(text: str, parameter: str, symbol: str | None = None) -> list[float]:
    return [m.value for m in extract_quantities(text, target_symbol=symbol).matches if m.parameter == parameter]


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("Dopuszcza się stacje transformatorowe w odległości 1,5 m od granicy działki.", []),
        ("Ustala się ogrodzenia w odległości 2 m od linii rozgraniczającej drogi.", []),
        ("Budynki należy sytuować w odległości 4 m od granicy działki.", [4.0]),
        ("Nieprzekraczalna linia zabudowy od sieci gazowej w odległości 6 m od linii rozgraniczającej.", [6.0]),
    ],
)
def test_distance_of_other_objects_is_not_the_building_setback(sentence: str, expected: list[float]) -> None:
    assert _values(sentence, "setback_m") == expected


@pytest.mark.parametrize(
    ("sentence", "unit", "review"),
    [
        ("2 miejsca postojowe na każdy lokal mieszkalny.", "miejsca/lokal", False),
        ("jedno miejsce postojowe na każde pięć stanowisk handlowych.", "miejsca/pięć stanowisk", True),
        ("3 miejsca postojowe na każde 100 m2 powierzchni użytkowej sklepów.", "miejsca/100 m2", True),
    ],
)
def test_parking_unit_follows_the_stated_base(sentence: str, unit: str, review: bool) -> None:
    (match,) = [m for m in extract_quantities(sentence).matches if m.parameter == "parking_minimum"]
    assert (match.unit, "parking_base_unverified" in match.flags) == (unit, review)


_LISTS = """c) powierzchnia zabudowy nie większa niż:
- 20% na terenach: 1MN, 2MN,
3MN,
- 25% na terenach: od 4MN do 9MN,
12MN,
- 30% na terenie 10MN,
"""


@pytest.mark.parametrize(("symbol", "expected"), [("12MN", [25.0]), ("6MN", [25.0]), ("10MN", [30.0]), ("11MN", [])])
def test_only_the_list_item_naming_the_zone_applies(symbol: str, expected: list[float]) -> None:
    assert _values(_LISTS, "max_building_coverage_percent", symbol) == expected


def test_glossary_definition_is_not_a_zone_use() -> None:
    text = "określa przeznaczenie podstawowe –\nprzeważające na danym terenie."
    assert find_use_designations(text) == []


def test_use_value_continues_over_line_breaks_and_joins_hyphenated_words() -> None:
    text = (
        "przeznaczenie podstawowe terenu: zabudowa miesza-\nna handlowo-\nbiurowa.\n"
        "przeznaczenie uzupełniające terenu: zieleń\nurządzona, garaże.\n2) zasady:"
    )
    assert [f.value for f in find_use_designations(text)] == [
        "zabudowa mieszana handlowo-biurowa",
        "zieleń urządzona, garaże",
    ]


def test_decision_annex_on_comments_is_not_read_as_plan_text() -> None:
    pages = [
        "§ 1. Ustalenia planu.\nZałącznik nr 2 do uchwały nr I/1/00",
        "Rozstrzygnięcie o sposobie rozpatrzenia uwag\nUwaga o linii zabudowy.",
    ]
    trimmed = _without_decision_annexes(TextExtractionResult(pages=pages))
    assert trimmed.pages == [pages[0], ""]
    listing = TextExtractionResult(pages=["Rozstrzygnięcie o sposobie rozpatrzenia uwag stanowi załącznik.\n§ 2. Plan."])
    assert _without_decision_annexes(listing).pages == listing.pages
