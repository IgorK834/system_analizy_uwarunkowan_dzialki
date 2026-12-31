"""Jednostka parkingu i warunki z kontekstu wartości w trybie ``v3`` (zdania wymyślone)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser import parse_mpzp_document
from tests.test_mpzp_parser_foreign_values import _extraction


def _parse(body: str, scope_mode: str = "blocks"):
    blob = DocumentBlob(
        content=b"%PDF-fixture", media_type="application/pdf", filename="x.pdf",
        source_metadata=SourceMetadata(
            source_name="MPZP_BIP", source_url="https://bip.example.test/x.pdf", confidence=0.9,
            manual_review_required=False,
        ),
    )
    text = "§ 7. Dla terenu oznaczonego symbolem 4.ZX ustala się:\n" + body
    with patch("app.services.mpzp_parser.extract_document_text", AsyncMock(return_value=_extraction([text]))):
        return asyncio.run(parse_mpzp_document(blob, ["4.ZX"], scope_mode=scope_mode))


def _found(body: str, name: str, scope_mode: str = "blocks") -> list:
    return [p for p in _parse(body, scope_mode).zones[0].parameters if p.name == name]


def _labels(parameter) -> list[str]:
    return [c.label for c in parameter.conditions]


# --- jednostka normy parkingowej -----------------------------------------------------------------------------------


def test_parking_unit_comes_from_the_text_and_different_bases_stay_apart() -> None:
    found = _found(
        "1) minimum 20 miejsc postojowych na 1000 m2 powierzchni użytkowej,\n"
        "2) minimum 20 miejsc postojowych na 100 miejsc konsumpcyjnych.\n",
        "parking_minimum",
    )
    assert [(p.normalized_value, p.unit) for p in found] == [(20.0, "miejsca/1000 m2"), (20.0, "miejsca/100 miejsc")]
    assert found[1].manual_review_required
    assert "parking_base_unverified" in found[1].normalization_flags


def test_parking_per_flat_keeps_its_unit() -> None:
    found = _found("1) minimum 2 miejsca parkingowe na 1 lokal mieszkalny.\n", "parking_minimum")
    assert [(p.normalized_value, p.unit) for p in found] == [(2.0, "miejsca/lokal")]
    assert "parking_base_unverified" not in found[0].normalization_flags


# --- dach mansardowy -----------------------------------------------------------------------------------------------


def test_the_angle_for_a_mansard_roof_is_conditional_and_the_range_stays() -> None:
    body = "1) dachy strome o kącie nachylenia od 20 do 40, w przypadku dachu mansardowego do 65.\n"
    found = _found(body, "roof_angle_max_deg")
    assert [(p.normalized_value, "dach mansardowy" in _labels(p)) for p in found] == [(40.0, False), (65.0, True)]
    assert [(p.normalized_value, "dach mansardowy" in _labels(p)) for p in _found(body, "roof_angle_min_deg")] == [(20.0, False)]


def test_an_unconditional_steep_angle_stays_unconditional() -> None:
    found = _found("1) kąt nachylenia połaci dachowych do 60°.\n", "roof_angle_max_deg")
    assert [(p.normalized_value, p.conditions) for p in found] == [(60.0, [])]


# --- kondygnacje ---------------------------------------------------------------------------------------------------


def test_existing_one_storey_garages_are_not_a_storey_limit() -> None:
    body = "1) utrzymuje się lokalizację istniejących:\na) sklepów,\nb) jednokondygnacyjnych garaży naziemnych;\n"
    assert _found(body, "max_storeys") == []


@pytest.mark.parametrize(
    "body",
    [
        "1) zabudowę jednokondygnacyjną.\n",
        "1) zachowuje się istniejące drzewa; dopuszcza się wyłącznie zabudowę jednokondygnacyjną.\n",
        "1) dla nowych budynków: liczba kondygnacji nadziemnych - maksimum 1.\n",
    ],
)
def test_a_one_storey_limit_of_the_zone_is_kept(body: str) -> None:
    assert [(p.normalized_value, p.conditions) for p in _found(body, "max_storeys")] == [(1.0, [])]


def test_a_storey_count_under_an_object_heading_names_that_object() -> None:
    found = _found("1) gabaryty:\na) obiekty handlowe:\n- jednokondygnacyjne,\n", "max_storeys")
    assert [(p.normalized_value, _labels(p)) for p in found] == [(1.0, ["obiekty handlowe"])]


# --- przyrost wysokości i kondygnacje podziemne ----------------------------------------------------------------------


def test_a_height_increment_is_not_a_building_height() -> None:
    body = "1) maksymalna wysokość zabudowy - dopuszczenie nadbudowy o maksimum 1,5 m dla budynków wyższych.\n"
    assert _found(body, "max_building_height_m") == []


def test_a_height_limit_in_a_sentence_about_raising_is_kept() -> None:
    body = "1) dopuszcza się nadbudowę, przy czym wysokość zabudowy - maksimum 12 m.\n"
    assert [p.normalized_value for p in _found(body, "max_building_height_m")] == [12.0]


def test_underground_intensity_is_conditional() -> None:
    body = (
        "1) intensywność zabudowy - maksimum 1,2 dla kondygnacji nadziemnych, dla kondygnacji podziemnych "
        "dopuszczenie maksymalnej intensywności zabudowy: 2,5,\n"
    )
    found = {p.normalized_value: _labels(p) for p in _found(body, "max_intensity")}
    assert found[2.5] == ["kondygnacje podziemne"]
    assert "kondygnacje podziemne" not in found[1.2]


def test_intensity_for_both_storey_kinds_is_not_underground_only() -> None:
    body = "1) intensywność zabudowy dla kondygnacji nadziemnych i podziemnych łącznie - maksimum 2,5.\n"
    found = _found(body, "max_intensity")
    assert [p.normalized_value for p in found] == [2.5]
    assert "kondygnacje podziemne" not in _labels(found[0])


# --- obiekt i działka ------------------------------------------------------------------------------------------------


def test_the_exception_for_an_existing_building_names_it() -> None:
    body = (
        "1) maksymalną wysokość zabudowy: 14 m, z tym, że dla istniejącego budynku przy ul. Zmyślonej 4, "
        "maksymalna wysokość zabudowy wynosi: 17 m.\n"
    )
    found = _found(body, "max_building_height_m")
    assert [(p.normalized_value, p.value_kind) for p in found] == [(14.0, "unconditional"), (17.0, "conditional")]
    assert _labels(found[1]) == ["dla istniejącego budynku przy ul. zmyślonej 4"]


def test_an_allowance_only_for_existing_buildings_is_conditional() -> None:
    body = (
        "1) intensywność zabudowy: 1,0 - 2,0, z dopuszczeniem jedynie dla istniejącej zabudowy z ewidencji, "
        "maksymalnego wskaźnika intensywności zabudowy: 5,5;\n"
    )
    found = {p.normalized_value: _labels(p) for p in _found(body, "max_intensity")}
    assert found == {2.0: [], 5.5: ["dla istniejącej zabudowy z ewidencji"]}


def test_lettered_exceptions_keep_their_own_buildings() -> None:
    body = (
        "1) maksymalną wysokość zabudowy: 14 m, z tym, że:\n"
        "a) dla istniejącego budynku przy ul. Zmyślonej 1, maksymalna wysokość zabudowy wynosi: 17 m,\n"
        "b) dla istniejącego budynku przy ul. Zmyślonej 2, maksymalna wysokość zabudowy wynosi: 19 m.\n"
    )
    found = {p.normalized_value: p for p in _found(body, "max_building_height_m")}
    assert "zmyślonej 1" in " ".join(_labels(found[17.0]))
    assert "zmyślonej 2" in " ".join(_labels(found[19.0])) and "zmyślonej 1" not in " ".join(_labels(found[19.0]))
    assert found[14.0].conditions == []


def test_a_height_for_a_structure_after_the_value_is_conditional() -> None:
    body = "1) maksymalną wysokość zabudowy: 7 m dla budowli przeciwpożarowych.\n"
    assert [_labels(p) for p in _found(body, "max_building_height_m")] == [["dla budowli przeciwpożarowych"]]


def test_values_for_one_plot_are_conditional_and_the_next_point_is_not() -> None:
    body = (
        "1) możliwość zabudowy na działce nr 12/3, dla której ustala się:\n"
        "a) wysokość zabudowy - maksimum 8 m;\n"
        "2) wskaźnik powierzchni biologicznie czynnej - minimum 40%.\n"
    )
    assert [_labels(p) for p in _found(body, "max_building_height_m")] == [["działka nr 12/3"]]
    assert all("działka nr 12/3" not in _labels(p) for p in _found(body, "min_biologically_active_percent"))


def test_a_roof_for_a_raised_corner_is_conditional() -> None:
    body = "1) dopuszcza się nadbudowę południowego narożnika zabudowy, z zastosowaniem dachu jednospadowego.\n"
    found = _found(body, "roof_geometry")
    assert found and all(p.conditions and p.manual_review_required for p in found)
    assert _found("1) ustala się dachy jednospadowe.\n", "roof_geometry")[0].conditions == []


# --- dopuszczenie przy granicy ---------------------------------------------------------------------------------------


def test_placement_at_the_boundary_is_a_permission() -> None:
    body = "1) dopuszcza się sytuowanie budynku w odległości 1,5 m od granicy działki lub bezpośrednio przy granicy.\n"
    found = _found(body, "setback_m")
    assert [(p.normalized_value, p.manual_review_required, p.value_kind) for p in found] == [(1.5, True, "conditional")]
    assert "lub bezpośrednio przy granicy" in found[0].source_text


def test_a_required_setback_stays_unconditional() -> None:
    body = "1) linia zabudowy w odległości 6 m od granicy działki.\n"
    assert [(p.normalized_value, p.conditions) for p in _found(body, "setback_m")] == [(6.0, [])]


# --- tryb ``legacy`` --------------------------------------------------------------------------------------------------


def test_legacy_mode_does_not_apply_the_context_rules() -> None:
    body = "1) maksymalna wysokość zabudowy - dopuszczenie nadbudowy o maksimum 1,5 m dla budynków wyższych.\n"
    assert [p.normalized_value for p in _found(body, "max_building_height_m", "legacy")] == [1.5]
