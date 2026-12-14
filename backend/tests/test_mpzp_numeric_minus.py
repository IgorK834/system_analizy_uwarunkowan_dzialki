"""Znak minus w ekstraktorze liczb MPZP (D-12, #382): ``-5 m``, ``−20%`` (U+2212) i myślnik zakresu.

Wcześniej silnik gubił znak: ``wysokość -5 m`` czytał jako 5 m, a ``od -2 do 3`` jako zakres 2–3. Teraz znak należy do
liczby, a wartości ujemne (żadna rodzina parametrów planu ich nie dopuszcza) nie dają parametru zamiast cichej,
dodatniej, błędnej wartości. Myślnik zakresu (``5-10``, ``od 12 do 45``) działa jak dotąd.

Cytaty zakresów pochodzą z realnej uchwały Bielska-Białej (``tests/fixtures/mpzp_documents``). W repozytorium nie ma
realnego cytatu z liczbą ujemną w parametrach stref, więc zapisy z minusem są typowymi sformułowaniami uchwał
zapisanymi ręcznie; test jawnie to oznacza (``synthetic``).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.modules.planning.domain.candidate_verifier import derive_value
from app.modules.planning.domain.quantity_engine import extract_quantities, find_atoms
from app.shared.numbers import negative_sign_start

_REAL_PAGES = (
    Path(__file__).parent
    / "fixtures"
    / "mpzp_documents"
    / "bielsko_biala_uchwala_viii_187_2024"
    / "pages.json"
)


def _atoms(text: str) -> list[tuple[tuple[float, ...], str | None]]:
    return [(atom.numbers, atom.range_style) for atom in find_atoms(text, 0, len(text))]


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("-5 m", (-5.0,)),
        ("−5 m", (-5.0,)),  # U+2212
        ("−20%", (-20.0,)),
        ("-20 %", (-20.0,)),
        ("poziom posadzki (-0,50 m)", (-0.5,)),
        ("obniżenie: -1,5 m", (-1.5,)),
    ],
)
def test_synthetic_atom_keeps_minus_sign(text: str, numbers: tuple[float, ...]) -> None:
    atoms = _atoms(text)
    assert atoms and atoms[0][0] == numbers


@pytest.mark.parametrize(
    ("text", "numbers", "style"),
    [
        ("od -2 do 3", (-2.0, 3.0), "from_to"),
        ("od 1 do -3", (1.0, -3.0), "from_to"),
        ("5-10 m", (5.0, 10.0), "dash"),
        ("5 - 10 m", (5.0, 10.0), "dash"),
        ("5–10 m", (5.0, 10.0), "dash"),  # półpauza to zawsze myślnik zakresu
        ("5−10 m", (5.0, 10.0), "dash"),  # U+2212 między liczbami to myślnik zakresu
        ("od 12 do 45 m", (12.0, 45.0), "from_to"),
        ("5 m -3 m", (5.0, 3.0), "dash"),  # po liczbie z jednostką myślnik łączy wartości
    ],
)
def test_range_dash_is_still_a_range_and_signed_bounds_are_kept(
    text: str, numbers: tuple[float, ...], style: str
) -> None:
    atoms = _atoms(text)
    assert atoms[0] == (numbers, style)


@pytest.mark.parametrize(
    ("text", "start"),
    [("-5", 1), ("(-5", 2), ("a -5", 3), ("a: −5", 4)],
)
def test_negative_sign_start_marks_only_true_signs(text: str, start: int) -> None:
    assert negative_sign_start(text, start) == start - 1


@pytest.mark.parametrize(
    ("text", "start"),
    [("A-5", 2), ("5-10", 2), ("2017-05", 5), ("1,5-10", 4), ("a –5", 3), ("30% -5", 5)],
)
def test_negative_sign_start_ignores_hyphens_of_symbols_dates_ranges_and_en_dash(text: str, start: int) -> None:
    assert negative_sign_start(text, start) is None


def test_synthetic_negative_height_is_not_read_as_positive_height() -> None:
    extraction = extract_quantities("Maksymalna wysokość zabudowy: -5 m.")
    assert [m for m in extraction.matches if m.parameter == "max_building_height_m"] == []


def test_synthetic_negative_percent_with_unicode_minus_gives_no_biologically_active_value() -> None:
    extraction = extract_quantities("Minimalny udział powierzchni biologicznie czynnej: −20%.")
    assert [m for m in extraction.matches if "biolog" in m.parameter] == []


def test_synthetic_range_with_negative_bound_is_not_reduced_to_one_sided_value() -> None:
    extraction = extract_quantities("Maksymalna wysokość zabudowy: od -2 do 3 m.")
    assert [m for m in extraction.matches if m.parameter == "max_building_height_m"] == []


def test_synthetic_setback_with_negative_value_is_dropped() -> None:
    extraction = extract_quantities("Nieprzekraczalna linia zabudowy w odległości -4 m od granicy działki.")
    assert [m for m in extraction.matches if m.parameter == "setback_m"] == []


def test_positive_values_are_unchanged_by_the_sign_rule() -> None:
    extraction = extract_quantities("Maksymalna wysokość zabudowy: 12 m. Minimalny udział powierzchni biologicznie czynnej: 30%.")
    values = {m.parameter: m.value for m in extraction.matches}
    assert values["max_building_height_m"] == 12.0
    assert values["min_biologically_active_percent"] == 30.0


def test_real_bielsko_biala_dash_ranges_stay_ranges() -> None:
    """Realne zapisy ``5-10 miejsc`` i ``3-5%`` z uchwały nie są liczbami ujemnymi."""
    pages = json.loads(_REAL_PAGES.read_text(encoding="utf-8"))["pages"]
    text = "\n".join(page if isinstance(page, str) else page.get("text", "") for page in pages)
    for quote in ("5-10 miejsc na 1000 m²", "3-5% ogólnej liczby miejsc do parkowania"):
        assert quote in text, f"cytat zniknął z fixture: {quote}"
        for atom in find_atoms(quote, 0, len(quote)):
            assert all(number > 0 for number in atom.numbers)
    assert _atoms("5-10 miejsc na 1000 m²")[0] == ((5.0, 10.0), "dash")
    assert _atoms("3-5% ogólnej liczby")[0] == ((3.0, 5.0), "dash")


def test_candidate_verifier_rejects_negative_raw_value_instead_of_reading_it_as_positive() -> None:
    from app.modules.planning.domain.candidate_verifier import _Rejected

    with pytest.raises(_Rejected):
        derive_value("max_building_height_m", "max", "-5 m")
    with pytest.raises(_Rejected):
        derive_value("max_building_height_m", "max", "−5 m")
    assert derive_value("max_building_height_m", "max", "5 m").value == 5.0
