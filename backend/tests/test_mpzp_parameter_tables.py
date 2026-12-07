"""Tabele macierzowe parametrów stref w PDF tekstowych (MP-12)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from app.modules.planning.domain.parameter_tables import (
    cells_for_zone,
    classify,
    row_spans,
    stitch_tables,
    unit_hint,
)
from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_parser_tables import is_parameter_header, matrix_tables

FIXTURES = Path(__file__).parent / "fixtures"
HEADER = ["Symbol terenu", "Maksymalna wysokość zabudowy [m]", "Maksymalna powierzchnia zabudowy [%]", "Uwagi"]


def _blob(name: str) -> DocumentBlob:
    content = (FIXTURES / "mpzp_tables" / f"{name}.pdf").read_bytes()
    return DocumentBlob(content, "application/pdf", name, SourceMetadata.model_construct(source_id="test", name="test"))


def _numeric(zone) -> dict[str, list[float]]:  # noqa: ANN001
    out: dict[str, list[float]] = {}
    for parameter in zone.parameters:
        if not isinstance(parameter.normalized_value, str):
            out.setdefault(parameter.name, []).append(parameter.normalized_value)
    return out


def test_parameter_headers_are_recognised_by_the_lexicon() -> None:
    assert is_parameter_header("Maksymalna wysokość zabudowy [m]")
    assert is_parameter_header("minimalny udział powierzchni biologicznie czynnej")
    assert not is_parameter_header("Symbol terenu")
    assert not is_parameter_header("Uwagi")
    assert not is_parameter_header("maksymalna wysokość obiektów małej architektury")  # rzeczownik neutralizowany


def test_unit_hint_from_header() -> None:
    assert unit_hint("Maksymalna wysokość [m]") == "m"
    assert unit_hint("Powierzchnia zabudowy (%)") == "%"
    assert unit_hint("wysokość w metrach") == "m"
    assert unit_hint("Intensywność zabudowy") is None


def test_table_continued_on_the_next_page_is_stitched_and_the_repeated_header_dropped() -> None:
    tables = stitch_tables([
        (3, [HEADER, ["1MN", "9", "30", ""]]),
        (4, [HEADER, ["1U", "12", "60", "—"]]),
        (4, [["Lp.", "Kategoria", "Liczba"], ["1.", "biura", "2"]]),
    ])
    assert [t.number for t in tables] == [1, 2]
    assert tables[0].continued and [row[0] for row in tables[0].rows] == ["Symbol terenu", "1MN", "1U"]
    assert tables[0].pages == (3, 3, 4)


def test_merged_cells_inherit_the_symbol_from_above_and_the_header_from_the_left() -> None:
    (table,) = stitch_tables([(1, [["Symbol", "Maksymalna wysokość zabudowy", None], ["1MN", "9 m", "12 m"], [None, "8 m", ""]])])
    assert table.rows[0] == ("Symbol", "Maksymalna wysokość zabudowy", "Maksymalna wysokość zabudowy")
    assert table.rows[2][0] == "1MN"


def test_layouts_and_cells_for_a_zone() -> None:
    (rows_table,) = stitch_tables([(1, [HEADER, ["1MN", "9", "30", "x"], ["2MN", "10,5", "35", ""]])])
    assert classify(rows_table, is_parameter_header) == "zone_rows"
    cells = cells_for_zone(rows_table, "zone_rows", "2MN", is_parameter_header)
    assert [(c.cell, c.column, c.unit_hint) for c in cells] == [("10,5", 1, "m"), ("35", 2, "%")]
    assert cells[0].sentence() == "Maksymalna wysokość zabudowy: 10,5 m"

    (cols_table,) = stitch_tables([(2, [["Parametr", "1MW", "2MW"], ["maksymalna wysokość budynków", "16 m", "22 m"]])])
    assert classify(cols_table, is_parameter_header) == "zone_columns"
    assert [c.cell for c in cells_for_zone(cols_table, "zone_columns", "2MW", is_parameter_header)] == ["22 m"]

    # dwie kolumny „parametr | wartość” i tabela bez symboli nie są macierzami
    (pairs,) = stitch_tables([(1, [["Przedmiot ustaleń", "Wskaźniki"], ["maksymalna wysokość budynku", "16 m"]])])
    assert classify(pairs, is_parameter_header) is None
    (other,) = stitch_tables([(1, [["Lp.", "Kategorie obiektów", "Minimalna liczba miejsc"], ["1.", "Biura", "1,6"]])])
    assert classify(other, is_parameter_header) is None


def test_row_spans_follow_the_flattened_page_text_in_order() -> None:
    text = "§ 1. Tekst\nSymbol terenu Maksymalna wysokość\n1MN 9 30\n2MN 10,5 35\nkoniec"
    spans = row_spans(text, [("1MN", "9", "30"), ("2MN", "10,5", "35"), ("3MN", "1", "2")])
    assert [text[a:b] for a, b in spans] == ["1MN 9 30", "2MN 10,5 35"]


def test_existing_two_column_fixture_tables_are_not_matrices() -> None:
    for name in ("legnica_szpital", "krakow_morelowa"):
        raw = json.loads((FIXTURES / "mpzp" / name / "tables.json").read_text(encoding="utf-8"))
        assert matrix_tables([(t["page_number"], t["rows"]) for t in raw]) == []


def test_v3_reads_zone_rows_table_across_pages_and_drops_flattened_text_values() -> None:
    result = asyncio.run(parse_mpzp_document(_blob("zone_rows_two_pages"), ["1MN", "2MN", "1U", "1ZP"], mode="v3"))
    zones = {zone.zone_symbol: zone for zone in result.zones}
    assert _numeric(zones["1MN"]) == {
        "max_building_height_m": [9.0], "max_building_coverage_percent": [30.0],
        "min_biologically_active_percent": [50.0], "min_intensity": [0.1], "max_intensity": [0.6],
    }
    assert _numeric(zones["1U"])["max_building_height_m"] == [12.0]  # wiersz z następnej strony
    assert _numeric(zones["1ZP"]) == {}
    for parameter in zones["2MN"].parameters:
        if not isinstance(parameter.normalized_value, str):
            assert parameter.extraction_strategy == "table_matrix" and parameter.manual_review_required
            assert "table_cell" in parameter.normalization_flags and parameter.block_id.startswith("table:1:r2:")
    assert any(w.code == "MPZP_TABLE_TEXT_VALUES_REPLACED" for w in result.warnings)


def test_v3_reads_zone_columns_table() -> None:
    result = asyncio.run(parse_mpzp_document(_blob("zone_columns"), ["1MW", "2MW"], mode="v3"))
    zones = {zone.zone_symbol: zone for zone in result.zones}
    assert _numeric(zones["2MW"]) == {
        "max_building_height_m": [22.0], "max_building_coverage_percent": [45.0], "min_biologically_active_percent": [20.0],
    }


@pytest.mark.parametrize("name", ["zone_rows_two_pages", "zone_columns"])
def test_legacy_mode_is_unchanged_by_table_support(name: str) -> None:
    result = asyncio.run(parse_mpzp_document(_blob(name), ["1MN", "1MW"], mode="legacy"))
    assert all(p.extraction_strategy != "table_matrix" for zone in result.zones for p in zone.parameters)
