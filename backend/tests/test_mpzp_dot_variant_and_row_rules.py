"""Symbol bez jednej kropki, wiersze z opisem terenów i ustęp dla całego „§” w trybie ``v3`` (zdania wymyślone)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser import parse_mpzp_document
from tests.test_mpzp_parser_foreign_values import _extraction


def _parse(text: str, symbols: list[str]):
    blob = DocumentBlob(
        content=b"%PDF-fixture", media_type="application/pdf", filename="x.pdf",
        source_metadata=SourceMetadata(
            source_name="MPZP_BIP", source_url="https://bip.example.test/x.pdf", confidence=0.9,
            manual_review_required=False,
        ),
    )
    with patch("app.services.mpzp_parser.extract_document_text", AsyncMock(return_value=_extraction([text]))):
        return asyncio.run(parse_mpzp_document(blob, symbols, scope_mode="blocks"))


def _values(result, name: str) -> dict[str, list[tuple]]:
    return {
        zone.zone_symbol: [
            (p.normalized_value, p.scope_kind, p.manual_review_required) for p in zone.parameters if p.name == name
        ]
        for zone in result.zones
    }


def _stated(values: list[tuple]) -> list[tuple]:
    """Bez bloku zapasowego (cały paragraf), który strefa bez własnej sekcji ma niezależnie od tych reguł."""
    return [item for item in values if item[1] != "fallback"]


COVERAGE = "max_building_coverage_percent"


def _sections(typo: str, extra: str = "") -> str:
    return (
        "§ 7. 1. Dla terenów oznaczonych na rysunku planu symbolami: 2.4.QE/U i 2.6.QE/U obowiązują ustalenia "
        "kolejnych ustępów.\n"
        "2. Ustala się wskaźnik powierzchni zabudowy:\n"
        "- w terenie 2.4.QE/U - maksimum 35%,\n"
        "- w terenie 2.6.QE/U - maksimum 45%,\n"
        "3. Ustala się wskaźnik powierzchni biologicznie czynnej:\n"
        f"- w terenach: 2.4.QE/U i {typo} - minimum 15%,\n"
        "- w pozostałych terenach - minimum 25%.\n"
        + extra
    )


def test_symbol_without_one_dot_takes_the_values_of_its_zone_for_review() -> None:
    result = _parse(_sections("2.6QE/U"), ["2.6QE/U", "2.6.QE/U"])
    coverage = _values(result, COVERAGE)
    assert coverage["2.6QE/U"] == [(45.0, "zone_section", True)]
    assert [value for value, _kind, _manual in coverage["2.6.QE/U"]] == [45.0]
    # Zapis z listy zostaje, jak był: klauzulą ogólną, bez powtórzenia z sekcji strefy.
    assert _values(result, "min_biologically_active_percent")["2.6QE/U"] == [(15.0, "general_clause", True)]
    assert any(w.code == "ZONE_SYMBOL_NEAR_MATCH" and w.zone_symbol == "2.6QE/U" for w in result.warnings)


@pytest.mark.parametrize(
    ("symbol", "extra"),
    [
        # Dwie strefy aktu mają tę samą formę bez kropek.
        ("2.6QE/U", "§ 8. Dla terenu oznaczonego symbolem 26.QE/U ustala się wysokość zabudowy 9 m.\n"),
        # Zapis bez kropki sam jest strefą.
        ("2.6QE/U", "§ 8. Dla terenu oznaczonego symbolem 2.6QE/U ustala się wysokość zabudowy 9 m.\n"),
        # Zapis występuje też poza sekcją strefy, której miałby być literówką.
        ("2.6QE/U", "§ 8. Obsługę komunikacyjną zapewnia droga od strony terenu 2.6QE/U.\n"),
    ],
)
def test_ambiguous_or_independent_symbol_takes_nothing(symbol: str, extra: str) -> None:
    result = _parse(_sections(symbol, extra), [symbol])
    assert all(value != 45.0 for value, _kind, _manual in _values(result, COVERAGE)[symbol])


def test_dot_between_digits_is_not_a_typo() -> None:
    text = _sections("26.QE/U")
    result = _parse(text, ["26.QE/U"])
    assert _values(result, COVERAGE)["26.QE/U"] == []


PLOT = "min_plot_area_m2"
LEAD = "§ 6. 5. Ustala się minimalną powierzchnię nowo wydzielanych działek budowlanych:\n"


def _plot_rows(tail: str) -> str:
    return LEAD + (
        f"1) w Terenie zabudowy mieszkaniowej jednorodzinnej - QE.1: 850 m²{tail}\n"
        "2) w Terenach zabudowy mieszkaniowej jednorodzinnej - QE.2 - QE.6: 750 m² - dla\n"
        "zabudowy jednorodzinnej wolnostojącej i bliźniaczej;\n"
        "3) dla pozostałej zabudowy nie określa się minimalnej powierzchni działek.\n"
    )


def test_row_with_terrain_description_keeps_the_remark_as_condition() -> None:
    result = _parse(_plot_rows(" - dla zabudowy szeregowej;"), ["QE.1", "QE.2", "QE.6", "QE.7"])
    values = _values(result, PLOT)
    assert _stated(values["QE.1"]) == [(850.0, "general_clause", True)]
    assert _stated(values["QE.2"]) == _stated(values["QE.6"]) == [(750.0, "general_clause", True)]
    assert _stated(values["QE.7"]) == []
    for zone in result.zones:
        for parameter in (p for p in zone.parameters if p.name == PLOT and p.scope_kind == "general_clause"):
            labels = [condition.label for condition in parameter.conditions]
            remark = "szeregowej" if zone.zone_symbol == "QE.1" else "wolnostojącej i bliźniaczej"
            assert any(remark in label for label in labels)
            assert remark in parameter.source_text
            assert parameter.value_kind == "conditional"


@pytest.mark.parametrize(
    "tail",
    [
        " - z wyjątkiem działek narożnych;",
        " - chyba że przepisy odrębne stanowią inaczej;",
        " - dla zabudowy szeregowej z wyjątkiem skrajnej;",
        ", przy czym dopuszcza się 500 m²;",
    ],
)
def test_row_with_any_other_remark_is_not_read(tail: str) -> None:
    assert _stated(_values(_parse(_plot_rows(tail), ["QE.1"]), PLOT)["QE.1"]) == []


def test_row_whose_description_narrows_the_area_is_not_read() -> None:
    text = LEAD + "1) w terenach położonych przy drodze - QE.1: 850 m²;\n"
    assert _stated(_values(_parse(text, ["QE.1"]), PLOT)["QE.1"]) == []


HEIGHT = "max_building_height_m"
GROUP = (
    "§ 9. 1. Wyznacza się Tereny Komunikacji, z podziałem na:\n"
    "1) tereny dróg publicznych, oznaczone symbolem KQZ.1 i KQZ.2;\n"
    "2) teren ciągu pieszego, oznaczony symbolem KQX.1.\n"
)
GROUP_HEIGHT = "3. W zakresie kształtowania zabudowy i zagospodarowania terenu ustala się maksymalną wysokość zabudowy: 4 m.\n"


def test_single_value_section_applies_to_every_zone_the_paragraph_designates() -> None:
    text = GROUP + "2. W wyznaczonym terenie KQZ.1 znajduje się kapliczka.\n" + GROUP_HEIGHT
    values = _values(_parse(text, ["KQZ.1", "KQZ.2", "KQX.1", "KQZ.3"]), HEIGHT)
    assert values["KQZ.1"] == values["KQZ.2"] == values["KQX.1"] == [(4.0, "general_clause", True)]
    assert values["KQZ.3"] == []


def test_zone_with_its_own_value_does_not_take_the_paragraph_value() -> None:
    text = GROUP + "2. Dla terenu KQZ.2 ustala się maksymalną wysokość zabudowy: 7 m.\n" + GROUP_HEIGHT
    values = _values(_parse(text, ["KQZ.1", "KQZ.2"]), HEIGHT)
    assert [value for value, _kind, _manual in values["KQZ.2"]] == [7.0]
    assert [value for value, _kind, _manual in values["KQZ.1"]] == [4.0]


@pytest.mark.parametrize(
    "section",
    [
        "3. W terenach dróg publicznych ustala się maksymalną wysokość zabudowy: 4 m.\n",
        "3. W zakresie kształtowania zabudowy i zagospodarowania terenu ustala się maksymalną wysokość zabudowy: 4 m, "
        "z wyjątkiem masztów.\n",
    ],
)
def test_narrowed_section_is_not_a_paragraph_wide_value(section: str) -> None:
    assert _values(_parse(GROUP + section, ["KQZ.1"]), HEIGHT)["KQZ.1"] == []
