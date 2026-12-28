"""Symbole różniące się tylko wielkością liter to różne strefy (mpzp-parser/3.9-det). Zdania napisane na potrzeby testu."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_parser_extract import ExtractedTable, TextExtractionResult
from app.shared.zone_symbol import ZoneSymbolDictionary, case_sensitive_families, colliding_case_families

# Układ jak w uchwale z dwiema grupami: MNu (dopuszczone usługi) i MNU (mieszkaniowo-usługowe), każda z przedziałami.
_LOWER = """§ 17. Dla terenów oznaczonych symbolami 1MNu - 30MNu ustala się:
1) przeznaczenie: zabudowa mieszkaniowa jednorodzinna z dopuszczeniem usług;
2) wskaźniki dla terenów oznaczonych symbolami 3MNu-5MNu:
a) maksymalna wysokość zabudowy: 11 m,
b) maksymalna powierzchnia zabudowy w stosunku do powierzchni działki: 70%,
c) dachy płaskie;
3) wskaźniki dla terenów oznaczonych symbolami 6MNu-12MNu:
a) maksymalna wysokość zabudowy: 10 m,
b) maksymalna powierzchnia zabudowy w stosunku do powierzchni działki: 40%.
"""
_UPPER = """§ 18. Dla terenów oznaczonych symbolami 1MNU-23MNU ustala się:
1) przeznaczenie: zabudowa mieszkaniowo-usługowa;
2) wskaźniki dla terenów oznaczonych symbolami 1MNU-20MNU:
a) maksymalna wysokość zabudowy: 8 m,
b) maksymalna powierzchnia zabudowy w stosunku do powierzchni działki: 50%,
c) dachy mansardowe,
d) zakaz lokalizacji warsztatów.
"""
_HEIGHT = "max_building_height_m"
_COVERAGE = "max_building_coverage_percent"


def _parse(symbols: list[str], *pages: str, mode: str = "legacy", tables: list[ExtractedTable] | None = None):
    extraction = TextExtractionResult(
        pages=list(pages), tables=tables or [], extraction_method="pdf_text", quality_score=1.0,
        manual_review_required=False, page_qualities=[1.0] * len(pages), blocks=[[] for _ in pages],
    )
    blob = DocumentBlob(
        content=b"%PDF-test", media_type="application/pdf", filename="a.pdf",
        source_metadata=SourceMetadata(source_name="MPZP_BIP", source_url="https://example.invalid/a.pdf",
                                       confidence=0.9, manual_review_required=False),
    )
    with patch("app.services.mpzp_parser.extract_document_text", new=AsyncMock(return_value=extraction)):
        return asyncio.run(parse_mpzp_document(blob, symbols, mode=mode))  # type: ignore[arg-type]


def _values(result, symbol: str, name: str) -> set[object]:
    zone = next(z for z in result.zones if z.zone_symbol == symbol)
    return {p.normalized_value for p in zone.parameters if p.name == name}


@pytest.mark.parametrize("mode", ["legacy", "v3"])
def test_each_group_gets_only_its_own_values(mode: str) -> None:
    result = _parse(["5MNu", "12MNU", "12MNu"], _LOWER, _UPPER, mode=mode)
    assert _values(result, "5MNu", _HEIGHT) == {11.0}
    assert _values(result, "5MNu", _COVERAGE) == {70.0}
    assert _values(result, "12MNu", _HEIGHT) == {10.0}
    assert _values(result, "12MNU", _HEIGHT) == {8.0}
    assert _values(result, "12MNU", _COVERAGE) == {50.0}
    assert "mansardowy" not in _values(result, "5MNu", "roof_geometry")
    assert "płaski" not in _values(result, "12MNU", "roof_geometry")
    assert not _values(result, "5MNu", "prohibition")
    assert not any("mieszkaniowo-usługowa" in str(v) for v in _values(result, "5MNu", "primary_use"))


@pytest.mark.parametrize("mode", ["legacy", "v3"])
def test_symbol_in_neither_case_form_is_not_chosen_silently(mode: str) -> None:
    result = _parse(["5mnu"], _LOWER, _UPPER, mode=mode)
    assert [p for z in result.zones for p in z.parameters] == []
    assert "ZONE_SYMBOL_AMBIGUOUS" in {w.code for w in result.warnings}


@pytest.mark.parametrize("mode", ["legacy", "v3"])
def test_only_the_other_case_form_of_the_number_is_not_chosen(mode: str) -> None:
    # 30MNU nie istnieje (grupa MNU kończy się na 23); 30MNu to inna strefa.
    result = _parse(["30MNU"], _LOWER, _UPPER, mode=mode)
    assert [p for z in result.zones for p in z.parameters] == []


@pytest.mark.parametrize("mode", ["legacy", "v3"])
@pytest.mark.parametrize(
    "rows",
    [
        "a) dla 5MNu: maksymalna wysokość zabudowy 11 m;\nb) dla 6MNU: maksymalna wysokość zabudowy 8 m.",
        "a) 5MNu: maksymalna wysokość zabudowy 11 m,\nb) 6MNU: maksymalna wysokość zabudowy 8 m.",
        "a) maksymalna wysokość zabudowy dla terenu 5MNu i terenu 7MNu: 11 m;\n"
        "b) maksymalna wysokość zabudowy dla terenu 6MNU i terenu 7MNU: 8 m.",
    ],
    ids=["address", "bare_row", "joined_list"],
)
def test_rows_and_joined_lists_keep_the_case(mode: str, rows: str) -> None:
    page = f"§ 3. Dla terenów oznaczonych symbolami 5MNu, 7MNu, 6MNU i 7MNU ustala się:\n{rows}"
    result = _parse(["5MNu", "6MNU"], page, mode=mode)
    assert _values(result, "5MNu", _HEIGHT) == {11.0}
    assert _values(result, "6MNU", _HEIGHT) == {8.0}


def test_table_row_of_the_other_case_is_not_read() -> None:
    header = ["Symbol terenu", "Maksymalna wysokość zabudowy [m]", "Maksymalna powierzchnia zabudowy [%]"]
    table = ExtractedTable(page_number=1, rows=[header, ["5MNu", "11", "70"], ["5MNU", "8", "50"]])
    result = _parse(["5MNu", "5MNU"], "§ 3. Parametry terenów 5MNu i 5MNU podaje tabela.", mode="v3", tables=[table])
    assert _values(result, "5MNu", _HEIGHT) == {11.0}
    assert _values(result, "5MNU", _HEIGHT) == {8.0}


@pytest.mark.parametrize("mode", ["legacy", "v3"])
@pytest.mark.parametrize("symbol", ["1mn", "1MN", "1Mn"])
def test_case_stays_tolerant_when_the_document_has_one_form(mode: str, symbol: str) -> None:
    result = _parse([symbol], "§ 3. Dla terenu oznaczonego symbolem 1MN maksymalna wysokość zabudowy 9 m.", mode=mode)
    assert _values(result, symbol, _HEIGHT) == {9.0}


def test_collision_comes_from_the_document_or_the_request_but_not_from_the_map_alone() -> None:
    assert colliding_case_families("Teren oznaczony symbolem 1MN.", ["1mn"]) == frozenset()
    assert colliding_case_families("Teren oznaczony symbolem 1MN.", ["1mn", "2MN"]) == {"mn"}
    assert colliding_case_families(_LOWER + _UPPER, ["5mnu"]) == {"mnu"}
    assert colliding_case_families(_LOWER + _UPPER, ["1U"]) == frozenset()


def test_dictionary_does_not_fold_case_inside_a_colliding_family() -> None:
    dictionary = ZoneSymbolDictionary(["30MNu", "1MNU"])
    assert dictionary.lookup("30MNU").status == "exact"
    with case_sensitive_families(frozenset({"mnu"})):
        assert dictionary.lookup("30MNU").status == "ambiguous"
        assert dictionary.lookup("30MNu").status == "exact"


def test_own_section_is_continued_and_the_other_group_is_not() -> None:
    start = (
        "§ 5. Dla terenu oznaczonego symbolem 5MNu ustala się:\n1) przeznaczenie: zabudowa mieszkaniowa;\n"
        "2) parametry:\n"
    )
    rest = (
        "a) maksymalna wysokość zabudowy 11 m;\n3) dla terenu oznaczonego symbolem 5MNU:\n"
        "a) maksymalna wysokość zabudowy 8 m."
    )
    result = _parse(["5MNu"], start, rest)
    assert _values(result, "5MNu", _HEIGHT) == {11.0}
