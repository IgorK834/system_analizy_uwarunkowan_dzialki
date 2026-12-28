"""Zapisy opisowe podane w uchwale dla innych stref (mpzp-parser/3.5-det). Zdania napisane na potrzeby testu."""

from __future__ import annotations

import pytest

from app.modules.planning.domain.descriptive_engine import find_permissions
from app.services.mpzp_parser_descriptive import DescribedParameter, describe_text


def _described(name: str, text: str, symbol: str) -> list[DescribedParameter]:
    return [p for p in describe_text(text, symbol) if p.name == name]


def _roofs(text: str, symbol: str) -> dict[str, bool]:
    """Rodzaj dachu -> czy do weryfikacji."""
    return {p.value: p.manual_review_required for p in _described("roof_geometry", text, symbol)}


@pytest.mark.parametrize(
    "text",
    [
        # lista za wartością
        "Ustala się:\na) dach płaski dla terenu 22MN,\nb) dach stromy dla terenów 35MN i 36MN.",
        "Ustala się dach płaski dla terenu 22MN, dach stromy dla terenów 35MN, 36MN.",
        "a) dach płaski dla terenu 22MN, b) dach stromy dla terenu 35MN.",
        # lista przed wartością
        "Ustala się:\na) dla terenu 22MN dach płaski,\nb) dla terenu 35MN dach stromy.",
        "Dla terenu 22MN: dach płaski; dla terenu 35MN: dach stromy.",
        # lista w nagłówku
        "1) dla terenów 22MN i 23MN:\na) dach płaski;\n2) dla terenu 35MN:\na) dach stromy.",
        # przedział i przełamania wierszy
        "a) dach płaski dla terenów 1MN-5MN,\nb) dach stromy dla terenu 35MN.",
        "a) dach płaski dla\nterenów 22MN,\n23MN,\nb) dach stromy dla terenu\n35MN.",
        "a) dachy płaskie na budynkach garażowych na terenie 22MN,\nb) dach stromy na terenie 35MN.",
    ],
)
def test_roof_given_for_another_zone_is_not_reported(text: str) -> None:
    assert _roofs(text, "35MN") == {"stromy": False}


def test_header_of_remaining_zones() -> None:
    text = "1) dla terenu 22MN:\na) dach płaski;\n2) dla pozostałych terenów:\na) dach stromy."
    assert _roofs(text, "35MN") == {"stromy": False}
    assert _roofs(text, "22MN") == {"płaski": False}


def test_each_zone_gets_its_own_value() -> None:
    text = "a) dach płaski dla terenów 1MN-5MN,\nb) dach stromy dla terenu 35MN."
    assert _roofs(text, "3MN") == {"płaski": False}
    assert _roofs(text, "35MN") == {"stromy": False}


@pytest.mark.parametrize("symbol, expected", [("35MN", {"stromy": False}), ("22MN", {"płaski": False})])
def test_remaining_zones_clause(symbol: str, expected: dict[str, bool]) -> None:
    text = "a) dla terenu 22MN dach płaski,\nb) dla pozostałych terenów dach stromy."
    assert _roofs(text, symbol) == expected
    reversed_order = "a) dach płaski dla terenu 22MN,\nb) dach stromy dla pozostałych terenów."
    assert _roofs(reversed_order, symbol) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Ustala się dach płaski.",
        "Na wszystkich terenach ustala się dach płaski.",
        "a) dach płaski dla terenu 35MN,\nb) dach stromy dla terenu 22MN.",
        "a) dach płaski dla terenów 30MN-40MN.",
        "a) dach płaski dla terenów 22MN, 35MN.",
        "Dla terenu 35MN ustala się dach płaski.",
        "Dach płaski.\nDla terenu 22MN ustala się zieleń.",
    ],
)
def test_value_for_this_zone_or_all_zones_stays(text: str) -> None:
    assert _roofs(text, "35MN")["płaski"] is False


@pytest.mark.parametrize(
    "text",
    [
        "Dla terenu 22MN i terenu 35MN ustala się dach płaski.",
        "Dla terenu 22MN oraz dla terenu 35MN ustala się dach płaski.",
        "a) dach płaski dla terenów 22MN, 23MN oraz terenu o symbolu 35MN.",
    ],
)
def test_list_joined_by_conjunction_covers_every_zone(text: str) -> None:
    assert _roofs(text, "35MN") == {"płaski": False}
    assert _roofs(text, "22MN") == {"płaski": False}


@pytest.mark.parametrize("symbol", ["U", "1.4U,MN"])
def test_symbol_the_list_reader_cannot_compare_is_never_dropped(symbol: str) -> None:
    assert _roofs("Dla terenów 22MN ustala się dach płaski.", symbol) == {"płaski": True}


def test_symbol_that_only_prefixes_a_listed_one_is_another_zone() -> None:
    text = "dopuszcza się garaże w terenach: MW.1, MW.25;"
    assert _described("permission", text, "MW.2") == []


def test_value_repeated_for_this_zone_survives_first_occurrence_for_another() -> None:
    text = "a) dach płaski dla terenu 22MN,\nb) dach płaski dla terenu 35MN."
    assert _roofs(text, "35MN") == {"płaski": False}


@pytest.mark.parametrize(
    "text",
    [
        "Dach płaski, z zielenią przy terenie 22MN, dla terenu 22MN.",
        "Dach płaski dla wszystkich budynków z wyjątkiem terenu 22MN.",
        "Dach płaski w sąsiedztwie obszaru o symbolu 22MN.",
        "22MN – dach płaski",
    ],
)
def test_ambiguous_wording_keeps_value_for_review(text: str) -> None:
    assert _roofs(text, "35MN") == {"płaski": True}


@pytest.mark.parametrize(
    "name, sentence",
    [
        ("permission", "dopuszcza się garaże dla terenu {};"),
        ("permission", "dla terenu {} dopuszcza się garaże;"),
        ("prohibition", "zakaz grodzenia na terenie {};"),
        ("prohibition", "dla terenu {}: zakaz grodzenia;"),
        ("parking_requirement_descriptive", "dla terenu {} nakaz lokalizacji miejsc przeznaczonych na parkowanie w garażu;"),
    ],
)
def test_statements_for_other_zones(name: str, sentence: str) -> None:
    assert _described(name, sentence.format("22MN"), "35MN") == []
    [own] = _described(name, sentence.format("35MN"), "35MN")
    assert not own.manual_review_required


def test_without_zone_symbol_nothing_is_filtered() -> None:
    # Reguły jednostek prawnych wołają silnik bez symbolu strefy.
    assert len(find_permissions("dopuszcza się garaże dla terenu 22MN;")) == 1


@pytest.mark.parametrize(
    "text",
    [
        "zakaz zjazdów na teren 22MN;",
        "zakaz lokalizacji dojazdu do garaży na terenie 22MN;",
        "zakaz zabudowy poza obiektami dla terenu 22MN;",
    ],
)
def test_statement_mentioning_neighbour_is_kept_for_review(text: str) -> None:
    [finding] = _described("prohibition", text, "35MN")
    assert finding.manual_review_required


def test_earlier_statement_is_not_bound_to_later_list() -> None:
    text = "zakaz grodzenia, dopuszcza się garaże na terenie 22MN;"
    assert [p.value for p in _described("prohibition", text, "35MN")] == ["zakaz grodzenia"]


def test_use_designation_for_another_zone_is_not_reported() -> None:
    text = "1) dla terenu 22MN:\na) przeznaczenie podstawowe: usługi;\n2) dla terenu 35MN:\na) przeznaczenie podstawowe: zabudowa."
    assert [p.value for p in _described("primary_use", text, "35MN")] == ["zabudowa"]


def test_retail_limit_for_another_zone_is_not_reported() -> None:
    text = "dla terenu {}: zakaz lokalizacji obiektów handlowych o powierzchni sprzedaży powyżej 400 m2;"
    assert _described("large_retail_restriction", text.format("22MN"), "35MN") == []
    assert len(_described("large_retail_restriction", text.format("35MN"), "35MN")) == 1
