"""Litera jako symbol strefy: tylko zapis adresujący teren jest wzmianką strefy.

Zdania i symbole są wymyślone.
"""

from __future__ import annotations

import pytest

from app.modules.planning.domain.reference_mentions import mention_role
from app.services.mpzp_parser import extract_parameters
from app.services.mpzp_parser_segment import DocumentSegment, find_zone_sections
from app.shared.zone_symbol import find_zone_symbol_mentions, one_letter_role


@pytest.mark.parametrize(
    ("text", "symbol"),
    [
        ("Dla terenu oznaczonego symbolem W ustala się:", "W"),
        ("Dla terenu oznaczonego symbolem W ustala się:", "w"),
        ("dla terenu oznaczonego symbolem w ustala się:", "W"),
        ("Na terenie C obowiązuje zakaz zabudowy.", "C"),
        ("Dla W ustala się:", "W"),
        ("W terenie ustala się: w C dopuszcza się garaże.", "C"),
        ("o) K – teren kolejki linowej,", "K"),
        ("dla terenów oznaczonych symbolami 1KS-5KS, 1E-8E, W,\n- 400 m2", "W"),
        ("dla terenów 1MN, 1U,\nC,\n- 1000 m2", "C"),
        ("dla terenów oznaczonych symbolami: W, C i 2P.", "C"),
        ("ustalenia dla terenu „Z”: zieleń urządzona.", "Z"),
        ("tereny wodociągów (W)", "W"),
    ],
)
def test_addressing_wording_is_a_mention(text: str, symbol: str) -> None:
    assert find_zone_symbol_mentions(text, symbol)


@pytest.mark.parametrize(
    ("text", "symbol"),
    [
        ("Zabudowa w granicach działki.", "W"),
        ("Teren w liniach rozgraniczających.", "W"),
        ("W przypadku scalania ustala się:", "W"),
        ("3. W granicach obszaru obowiązuje:", "w"),
        ("PRZEZNACZENIE TERENÓW W PLANIE", "W"),
        ("2) zasady:\nc) zakładów stwarzających zagrożenie;", "C"),
        ("o których mowa w lit. c) i w pkt 2", "C"),
        ("Dz. U. z 2020 r. poz. 293", "U"),
        ("Dz. U. z 2020 r. poz. 293", "Z"),
        ("droga publiczna klasy Z o szerokości 20 m", "Z"),
        ("poziom hałasu L = 65 dB", "L"),
        ("zieleń z dopuszczeniem parkingów, i inne", "I"),
    ],
)
def test_prose_and_list_markers_are_not_mentions(text: str, symbol: str) -> None:
    assert find_zone_symbol_mentions(text, symbol) == []


def test_unclear_capital_letter_is_doubt() -> None:
    text = "funkcja podstawowa terenu to W, a uzupełniająca to zieleń"
    start = text.index("W")
    assert one_letter_role(text, start, start + 1) == "doubt"
    assert mention_role(text, "W") == "doubt"


@pytest.mark.parametrize("tail", ["", "\n§ 8. 1. Wyznacza się teren K.1."])
def test_subheading_at_the_end_of_a_paragraph_does_not_address_it(tail: str) -> None:
    text = "§ 7. 1) maksymalna wysokość zabudowy: 21 m.\nDla terenów K" + tail
    assert mention_role(text.split("\n§ 8")[0], "K") == "reference"


def test_longer_symbol_is_not_filtered() -> None:
    assert find_zone_symbol_mentions("zabudowa w granicach mn i inne", "MN")


def _parameters(symbol: str, *texts: str):
    segments = [
        DocumentSegment(f"seg-{index:04d}", text, index + 1, None, "paragraph") for index, text in enumerate(texts)
    ]
    zones = extract_parameters(find_zone_sections(segments, [symbol]), segments)
    return [p for p in zones[0].parameters if p.name == "max_building_height_m"]


def test_one_letter_zone_takes_values_only_from_its_own_section() -> None:
    other = "§ 3. Dla terenu 1MN ustala się:\nc) maksymalna wysokość zabudowy w granicach działki: 9 m."
    own = "§ 4. Dla terenu oznaczonego symbolem C ustala się:\n1) maksymalna wysokość zabudowy: 4 m."
    assert [p.normalized_value for p in _parameters("C", other, own)] == [4.0]
    assert [p.normalized_value for p in _parameters("c", other, own)] == [4.0]
    assert _parameters("W", other, own) == []


def test_unclear_address_keeps_value_for_review() -> None:
    values = _parameters("W", "§ 5. Funkcja podstawowa to W, maksymalna wysokość zabudowy: 7 m.")
    assert [p.normalized_value for p in values] == [7.0]
    assert all(p.manual_review_required for p in values)


def test_table_row_keyed_by_letter_is_kept() -> None:
    row = DocumentSegment("seg-0000", "C tereny ciepłownictwa 4 m", 1, None, "table")
    assert find_zone_sections([row], ["C"])[0].candidates
    prose = DocumentSegment("seg-0001", "C tereny ciepłownictwa 4 m", 1, None, "paragraph")
    assert find_zone_sections([prose], ["C"])[0].candidates == []
