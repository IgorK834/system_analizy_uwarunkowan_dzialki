"""Wiersze adresowane gołym symbolem, bez słowa „teren” (mpzp-parser/3.7-det). Zdania napisane na potrzeby testu."""

from __future__ import annotations

import re

import pytest

from app.modules.planning.domain.quantity_engine import ZONE_ROW_UNVERIFIED_FLAG, attribute_to_zone, extract_quantities
from app.services.mpzp_parser_descriptive import describe_text
from app.services.mpzp_parser_numeric import extract_numeric_matches

_HEIGHT = "max_building_height_m"


def _heights(text: str, symbol: str) -> dict[float, bool]:
    """Wysokość -> czy adres wiersza jest wątpliwy (wartość do weryfikacji)."""
    return {
        m.value: ZONE_ROW_UNVERIFIED_FLAG in m.flags
        for m in extract_quantities(text, target_symbol=symbol).matches
        if m.parameter == _HEIGHT
    }


@pytest.mark.parametrize(
    "text",
    [
        "1) dla MW.1: maksymalna wysokość zabudowy 38 m;\n2) dla MW.2: maksymalna wysokość zabudowy 21 m.",
        "maksymalna wysokość zabudowy:\na) w MW.1 - 38 m,\nb) w MW.2 - 21 m.",
        "maksymalna wysokość zabudowy:\na) MW.1, MW.3: 38 m,\nb) MW.2: 21 m.",
        "maksymalna wysokość zabudowy: dla MW.1 – 38 m, dla MW.2 – 21 m.",
        "maksymalna wysokość zabudowy: MW.1 – 38 m, MW.2 – 21 m.",
        "maksymalna wysokość zabudowy:\na) 38 m dla MW.1,\nb) 21 m dla MW.2.",
        "maksymalna wysokość zabudowy:\nw MW.1 – 38 m;\nw MW.2 – 21 m.",
        # punkty dziedziczą adres wiersza
        "1) dla MW.1:\na) maksymalna wysokość zabudowy 38 m;\n2) dla MW.2:\na) maksymalna wysokość zabudowy 21 m.",
        "1) dla MW.1, MW.3, MW.7\na) maksymalna wysokość zabudowy 38 m;\n2) dla MW.2:\na) maksymalna wysokość zabudowy 21 m.",
        # przełamania wierszy, listy łączone, przedziały
        "1) dla MW.1,\nMW.3 i\nMW.5: maksymalna wysokość zabudowy 38 m;\n2) dla\nMW.2: maksymalna wysokość zabudowy 21 m.",
        "1) dla MW.1 i dla MW.3: maksymalna wysokość zabudowy 38 m;\n2) dla MW.2: maksymalna wysokość zabudowy 21 m.",
        "1) dla MW.3 – MW.9: maksymalna wysokość zabudowy 38 m;\n2) dla MW.2: maksymalna wysokość zabudowy 21 m.",
        "1) dla U.1 :\na) maksymalna wysokość zabudowy 38 m;\n2) dla MW.2 :\na) maksymalna wysokość zabudowy 21 m.",
        "1) dla MW.1: maksymalna wysokość zabudowy 38 m;\n2) dla pozostałych terenów: maksymalna wysokość zabudowy 21 m.",
    ],
)
def test_rows_of_other_zones_are_not_reported(text: str) -> None:
    assert _heights(text, "MW.2") == {21.0: False}


@pytest.mark.parametrize(
    "text",
    [
        # wyliczenie symboli w zdaniu nie jest wierszem ostatniego z nich
        "Dla terenów oznaczonych w planie symbolami MW.2, MW.3:\na) maksymalna wysokość zabudowy 9 m.",
        "Ustalenia dla jednostek symbolami MW.2,\nMW.3:\na) maksymalna wysokość zabudowy 9 m.",
    ],
)
def test_enumeration_of_symbols_is_not_a_row_of_the_last_one(text: str) -> None:
    assert _heights(text, "MW.2") == {9.0: False}


def test_member_of_a_joined_list_and_range_gets_the_value() -> None:
    text = "1) dla MW.1 oraz MW.3 – MW.9: maksymalna wysokość zabudowy 38 m;\n2) dla MW.2: maksymalna wysokość zabudowy 21 m."
    for symbol in ("MW.1", "MW.3", "MW.5", "MW.9"):
        assert _heights(text, symbol) == {38.0: False}
    assert _heights(text, "MW.11") == {}


def test_number_first_symbols() -> None:
    text = "maksymalna wysokość zabudowy:\na) dla 1MN – 9 m,\nb) dla 2MN i 3MN – 12 m."
    assert _heights(text, "1MN") == {9.0: False}
    assert _heights(text, "3MN") == {12.0: False}


@pytest.mark.parametrize(
    "text",
    [
        # jednostki, klasy dróg, numery uchwał i rysunków, paragrafy, liczby rzymskie, skróty
        "Dla PBC: maksymalna wysokość zabudowy 9 m.",
        "Maksymalna wysokość zabudowy w WIZ: 9 m.",
        "Dla KD-L: maksymalna wysokość zabudowy 9 m.",
        "W II.2: maksymalna wysokość zabudowy 9 m.",
        "Dla XII: maksymalna wysokość zabudowy 9 m.",
        "Na A4 pokazano: maksymalna wysokość zabudowy 9 m.",
        "Dla § 14: maksymalna wysokość zabudowy 9 m.",
        "W LXX/1007/13: maksymalna wysokość zabudowy 9 m.",
        "Dla 500kW: maksymalna wysokość zabudowy 9 m.",
        "Dla 2b: maksymalna wysokość zabudowy 9 m.",
    ],
)
def test_other_tokens_are_not_zone_rows(text: str) -> None:
    assert _heights(text, "MW.2") == {9.0: False}


@pytest.mark.parametrize(
    "text",
    [
        # droga albo sąsiedni teren nie jest adresatem zapisu
        "Nieprzekraczalna linia zabudowy od dróg:\na) KD.1 – maksymalna wysokość zabudowy 9 m.",
        "Od strony drogi w KD.1 maksymalna wysokość zabudowy 9 m.",
        "Od granicy z terenem, dla KD.1: maksymalna wysokość zabudowy 9 m.",
        # adres nie obejmuje całego zapisu albo lista jest urwana
        "Dla KD.1 i ZP: maksymalna wysokość zabudowy 9 m.",
        "W KD.1 dopuszcza się dojazdy. Maksymalna wysokość zabudowy 9 m.",
        "Dla KD.1 i pozostałych maksymalna wysokość zabudowy 9 m.",
        "Dla KD.1 i KD.3 maksymalna wysokość zabudowy wynosi odpowiednio 9 m i 9 m.",
        "1) dla KD.1:\na) zieleń;\ndla MW.2:\nb) maksymalna wysokość zabudowy 9 m.",
    ],
)
def test_doubtful_address_keeps_the_value_for_review(text: str) -> None:
    assert _heights(text, "MW.2").get(9.0) is True


def test_value_before_the_first_address_is_kept() -> None:
    text = "Maksymalna wysokość zabudowy 9 m, w tym w MW.1 maksymalna wysokość zabudowy 12 m."
    assert 9.0 in _heights(text, "MW.2")


def test_symbol_without_a_recognised_form_changes_nothing() -> None:
    text = "1) dla MW.1: maksymalna wysokość zabudowy 38 m."
    assert _heights(text, "MN") == {38.0: False}
    assert _heights(text, "22 KD G1/2") == {38.0: False}


def test_review_flag_reaches_the_parameter() -> None:
    matches = dict(
        (name, found) for name, _unit, found in extract_numeric_matches("Od strony drogi w KD.1 wysokość zabudowy do 9 m.", "MW.2")
    )[_HEIGHT]
    assert [ZONE_ROW_UNVERIFIED_FLAG in m.flags for m in matches] == [True]


def _roofs(text: str, symbol: str) -> dict[str, bool]:
    return {p.value: p.manual_review_required for p in describe_text(text, symbol) if p.name == "roof_geometry"}


@pytest.mark.parametrize(
    "text",
    [
        "1) dla MW.1:\na) dach płaski;\n2) dla MW.2:\na) dach stromy.",
        "a) w MW.1 dach płaski,\nb) w MW.2 dach stromy.",
        "a) dach płaski dla MW.1,\nb) dach stromy dla MW.2.",
        "a) MW.1, MW.3: dach płaski;\nb) MW.2: dach stromy.",
        "Dla MW.1 i MW.3: dach płaski; dla MW.2: dach stromy.",
    ],
)
def test_descriptive_statements_read_bare_rows(text: str) -> None:
    assert _roofs(text, "MW.2") == {"stromy": False}
    assert _roofs(text, "MW.1") == {"płaski": False}


def test_descriptive_statement_with_a_neighbouring_zone_stays_for_review() -> None:
    assert _roofs("Obsługa od drogi w KD.1, dach płaski.", "MW.2") == {"płaski": True}
    assert _roofs("Dla KD.1 i ZP: dach płaski.", "MW.2") == {"płaski": True}


@pytest.mark.parametrize("text", ["Dla PBC ustala się dach płaski.", "Na A4 dach płaski.", "W II.2 dach płaski."])
def test_descriptive_statements_ignore_other_tokens(text: str) -> None:
    assert _roofs(text, "MW.2") == {"płaski": False}


def test_row_doubt_does_not_bring_back_statements_rejected_before() -> None:
    """Sklejone segmenty: nagłówek placu KP.3 i wiersze dróg „- KDD.n - …” z dalszej strony."""
    text = (
        "§ 9. Ustala się Teren placu o symbolu KP.3, o podstawowym przeznaczeniu\n"
        "- KDD.4 - do 20 m, z dopuszczeniem poszerzenia do 40 m,\n"
        "- KDD.5 - do 18 m, z dopuszczeniem poszerzenia do 30 m;\n"
        "- KDD.6 - do 30 m, z dopuszczeniem poszerzenia do 50 m"
    )
    spans = [match.span() for match in re.finditer(r"dopuszczeniem poszerzenia[^,;]*", text)]
    assert attribute_to_zone(text, spans, "KP.3", statements=True) == ["other_zone"] * 3


@pytest.mark.parametrize(
    "text",
    [
        "Dla terenu MW.1: od strony drogi w KD.1 wysokość zabudowy do 9 m.",
        "1) dla terenu MW.1:\na) od strony drogi w MW.3 wysokość zabudowy do 9 m.",
    ],
)
def test_doubtful_row_does_not_bring_back_a_value_of_another_zone(text: str) -> None:
    assert _heights(text, "MW.2") == {}
