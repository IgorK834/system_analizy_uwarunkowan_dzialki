"""MP-10 i MP-09: dowód z własnego bloku strefy oraz wiersze list i klauzule resztowe.

Testy opierają się na realnych fragmentach korpusu rozwojowego (Łódź D04, Szczytno F13) oraz na wariantach
syntetycznych (inne sformułowania „pozostałych”, lista z myślnikiem i z dwukropkiem, zakresy symboli,
niepełny słownik). Korpus jest rozwojowy: to regresja i diagnoza, nie akceptacja.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from app.modules.documents.domain.document_tree import build_document_tree
from app.modules.planning.domain.quantity_engine import extract_quantities
from app.modules.planning.domain.zone_scope import (
    ZONE_LIST_ROW_UNRESOLVED,
    ZONE_SCOPE_AMBIGUOUS,
    ZONE_SYMBOL_NEAR_MATCH,
    resolve_zone_scope,
)
from app.schemas.mpzp import MpzpParseResult, MpzpZoneResult
from app.services.mpzp_parser_blocks import MPZP_PARSER_VERSION_BLOCKS, extract_zone_from_blocks
from app.services.mpzp_parser_structure import build_tree_from_extraction, structure_view
from scripts import evaluate_mpzp_parser as ev
from tests.parcel_fixtures_config import find_repo_root

FIXTURES = find_repo_root() / "backend/tests/fixtures/mpzp_evaluation"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))


def _loaded(document_id: str) -> dict[str, Any]:
    return ev.load_document(FIXTURES, MANIFEST["documents"][document_id])


def _parse(document_id: str, symbols: list[str]) -> tuple[MpzpParseResult, dict[str, Any]]:
    loaded = _loaded(document_id)
    return asyncio.run(ev.run_parser(loaded, symbols, "blocks")), loaded


def _zone(result: MpzpParseResult, symbol: str) -> MpzpZoneResult:
    return next(zone for zone in result.zones if zone.zone_symbol == symbol)


def _values(zone: MpzpZoneResult, name: str, kind: str | None = None) -> list[float]:
    return sorted(
        float(p.normalized_value) for p in zone.parameters
        if p.name == name and (kind is None or p.scope_kind == kind) and isinstance(p.normalized_value, (int, float))
    )


def test_blocks_parser_version_marks_the_mp10_mp09_rules() -> None:
    assert MPZP_PARSER_VERSION_BLOCKS == "mpzp-parser/3.21-det+scope.12"


# --- MP-10: dowód z własnego bloku (Szczytno F13, PDF tekstowy) ---------------------------------------------------------------


def _f13() -> tuple[dict[str, Any], Any, Any, Any]:
    loaded = _loaded("szczytno_lxxvi_555_2023")
    extraction, _ = ev.build_extraction(loaded)
    tree = build_tree_from_extraction(extraction)
    view = structure_view(tree)
    resolution = resolve_zone_scope(view, ["1MNW", "1ML-U"], ocr_confusions=False)
    return loaded, tree, view, resolution


def test_f13_every_value_and_citation_comes_from_the_block_of_its_own_zone() -> None:
    """Te same zapisy (6,0 m, 30–45°) są w § obu stref: cytat i pozycja znaków muszą wskazywać własny blok."""
    _loaded_doc, tree, view, resolution = _f13()
    own: dict[str, set[str]] = {}
    for symbol in ("1MNW", "1ML-U"):
        own[symbol] = {block.block_id for block in resolution.blocks_for(symbol)}
        zone = extract_zone_from_blocks(symbol, resolution, tree, view)
        blocks = {block.block_id: block for block in resolution.blocks_for(symbol)}
        assert zone.parameters
        for parameter in zone.parameters:
            assert parameter.block_id in blocks, (symbol, parameter.name)
            block = blocks[parameter.block_id]
            normalized = " ".join(block.text.split())
            assert " ".join((parameter.source_text or "").split()) in normalized, (symbol, parameter.name, parameter.source_text)
    assert own["1MNW"].isdisjoint(own["1ML-U"])
    # to samo zdanie występuje w obu blokach, ale w różnych miejscach dokumentu
    first, second = (resolution.blocks_for(symbol)[0] for symbol in ("1MNW", "1ML-U"))
    assert first.char_span[1] <= second.char_span[0]
    assert "nie wyżej niż 6,0 m" in first.text and "nie wyżej niż 6,0 m" in second.text


def test_f13_duplicated_statements_inside_one_zone_keep_their_own_positions() -> None:
    result, _loaded_doc = _parse("szczytno_lxxvi_555_2023", ["1MNW", "1ML-U"])
    for symbol in ("1MNW", "1ML-U"):
        sixes = [p for p in _zone(result, symbol).parameters if p.name == "max_building_height_m" and p.normalized_value == 6.0]
        assert len(sixes) >= 2  # powtórzenie w kolejnych punktach § jest osobnym dowodem
        assert len({(p.page_number, p.char_start) for p in sixes}) == len(sixes)
    one = {p.char_start for p in _zone(result, "1MNW").parameters if p.name == "roof_angle_min_deg"}
    other = {p.char_start for p in _zone(result, "1ML-U").parameters if p.name == "roof_angle_min_deg"}
    assert one and other  # pozycje znaków liczone w bloku, nie „pierwsze wystąpienie w dokumencie”


def test_f13_has_no_wrong_block_status_when_the_zone_block_spans_its_paragraph() -> None:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    evaluation = ev.evaluate(manifest, FIXTURES, engine=ev.V3Engine())
    statuses = [
        output["source_check"]["status"]
        for row in evaluation["rows"] if row["sample_id"].startswith("F13")
        for output in row["parser_outputs"]
    ]
    assert statuses and "wrong_block" not in statuses and "wrong_page" not in statuses


def test_evaluator_block_covers_the_paragraph_but_never_the_next_paragraph() -> None:
    filler = " opis wymagań dla zabudowy bez liczb." * 20  # powtórzenie leży dalej niż tolerancja 300 znaków
    text = (
        "§ 1. Dla terenu oznaczonego symbolem A1: wysokość 6,0 m," + filler + " c) wysokość 6,0 m. "
        "§ 2. Ustalenia dla terenu B2: wysokość 6,0 m."
    )
    truth = ev.TruthText([text], [1])
    sample = {"zones": [{"symbol": "A1", "annotations": [
        {"anchor": "symbolem A1:", "evidence": "wysokość 6,0 m", "parameter": "x", "normalized_value": 6.0}]}]}
    start, end = ev.zone_block_spans(sample, truth)["symbolem A1:"]
    repeat = truth.text.index("c) wysokość 6,0 m")
    assert repeat - truth.text.index("wysokość 6,0 m", start) > ev.BLOCK_TOLERANCE  # sam zapas 300 znaków by nie wystarczył
    assert start <= repeat < end
    assert end == truth.text.index("§ 2.")  # blok nie wchodzi w następny paragraf (identyczny zapis w § 2 to inne miejsce)


def test_citation_is_clipped_to_the_block_segment_so_it_never_quotes_a_neighbouring_row() -> None:
    result, _loaded_doc = _parse("lodz_lxxviii_2337_23", ["6.8.MW/U"])
    zone = _zone(result, "6.8.MW/U")
    forty = next(p for p in zone.parameters if p.name == "max_building_coverage_percent" and p.normalized_value == 40.0)
    assert "40%" in forty.source_text
    # sąsiednie wiersze listy dotyczą innych stref i leżą poza segmentami bloku tej strefy
    assert "4.2.MW/U" not in forty.source_text and "45%" not in forty.source_text and "50%" not in forty.source_text


# --- MP-09: wiersze list i klauzule resztowe (Łódź D04) ---------------------------------------------------------------


def test_d04_list_rows_assign_each_zone_only_its_own_values() -> None:
    result, _loaded_doc = _parse("lodz_lxxviii_2337_23", ["4.2.MW/U", "6.6.MW/U", "6.8.MW/U"])
    coverage = {s: _values(_zone(result, s), "max_building_coverage_percent") for s in ("4.2.MW/U", "6.6.MW/U", "6.8.MW/U")}
    assert coverage == {"4.2.MW/U": [45.0], "6.6.MW/U": [55.0], "6.8.MW/U": [40.0]}  # wiersz „w terenach X i Y – …” dotyczy obu
    max_intensity = {s: _values(_zone(result, s), "max_intensity") for s in ("4.2.MW/U", "6.6.MW/U", "6.8.MW/U")}
    assert max_intensity == {"4.2.MW/U": [2.0], "6.6.MW/U": [2.5], "6.8.MW/U": [1.7]}


def test_d04_residual_clause_is_a_separate_scope_and_typo_row_is_a_marked_near_match() -> None:
    result, _loaded_doc = _parse("lodz_lxxviii_2337_23", ["4.2.MW/U", "6.6.MW/U", "6.8.MW/U"])
    for symbol in ("4.2.MW/U", "6.6.MW/U"):  # nie wymienione w wierszu „w terenach: … i 6.8MW/U – minimum 10%”
        zone = _zone(result, symbol)
        assert _values(zone, "min_biologically_active_percent", "residual_clause") == [20.0]
        assert _values(zone, "min_biologically_active_percent", "zone_section") == []
        assert all(p.manual_review_required for p in zone.parameters if p.scope_kind == "residual_clause")
    typo = _zone(result, "6.8.MW/U")  # „6.8MW/U” bez kropki w wierszu → wartość 10 %, nie klauzula resztowa 20 %
    assert _values(typo, "min_biologically_active_percent", "zone_section") == [10.0]
    assert _values(typo, "min_biologically_active_percent", "residual_clause") == []
    assert any(w.code == ZONE_SYMBOL_NEAR_MATCH and w.zone_symbol == "6.8.MW/U" for w in result.warnings)


def test_d04_value_from_a_list_of_zones_drawn_on_the_plan_is_unresolved_not_a_zone_value() -> None:
    """„strefy zwiększonego udziału … oznaczone na rysunku planu – minimum 60 %” zależy od rysunku, nie od symbolu terenu."""
    result, _loaded_doc = _parse("lodz_lxxviii_2337_23", ["4.2.MW/U", "6.6.MW/U", "6.8.MW/U"])
    for symbol in ("4.2.MW/U", "6.6.MW/U", "6.8.MW/U"):
        zone = _zone(result, symbol)
        assert 60.0 not in _values(zone, "min_biologically_active_percent", "zone_section")
        drawn = [p for p in zone.parameters if p.name == "min_biologically_active_percent" and p.normalized_value == 60.0]
        assert drawn and all(p.scope_kind == "fallback" and p.manual_review_required for p in drawn)
    assert any(w.code == ZONE_SCOPE_AMBIGUOUS for w in result.warnings)


# --- warianty syntetyczne ------------------------------------------------------------------------------------------------------


def _list_doc(rows: list[str], head: str = "wskaźnik zabudowy:") -> str:
    return (
        "§ 1. 1. Dla terenów oznaczonych na rysunku planu symbolami: A1, A2, A3 i B7 obowiązują ustalenia poniżej.\n"
        "2. Ustala się:\n"
        f"1) {head}\n" + "\n".join(rows) + "\n"
    )


def _run(text: str, symbol: str) -> tuple[MpzpZoneResult, Any]:
    tree = build_document_tree([text])
    view = structure_view(tree)
    resolution = resolve_zone_scope(view, [symbol], ocr_confusions=False)
    return extract_zone_from_blocks(symbol, resolution, tree, view), resolution


@pytest.mark.parametrize(
    "residual",
    [
        "- w pozostałych terenach - maksimum 50%,",
        "- w pozostałym terenie - maksimum 50%,",
        "- w pozostałym zakresie - maksimum 50%,",
        "- dla pozostałych terenów - maksimum 50%,",
        "- na pozostałych obszarach - maksimum 50%,",
    ],
)
def test_residual_wordings_apply_only_to_symbols_not_named_in_other_rows(residual: str) -> None:
    rows = ["- w terenie A1 - maksimum 55%,", "- w terenach A2 i A3 - maksimum 45%,", residual]
    named, _ = _run(_list_doc(rows), "A2")
    assert _values(named, "max_building_coverage_percent") == [45.0]
    rest, resolution = _run(_list_doc(rows), "B7")
    assert _values(rest, "max_building_coverage_percent", "residual_clause") == [50.0]
    assert _values(rest, "max_building_coverage_percent", "zone_section") == []
    assert [b.scope_kind for b in resolution.blocks_for("B7")].count("residual_clause") == 1


@pytest.mark.parametrize(
    "separator",
    [" - ", " – ", ": ", " — "],
)
def test_list_rows_with_a_dash_or_a_colon_are_one_scope_unit(separator: str) -> None:
    rows = [
        f"- w terenie A1{separator}maksimum 55%,",
        f"- w terenach A2 i A3{separator}maksimum 45%,",
        f"- w pozostałych terenach{separator}maksimum 50%,",
    ]
    for symbol, expected in (("A1", [55.0]), ("A2", [45.0]), ("A3", [45.0])):
        zone, _ = _run(_list_doc(rows), symbol)
        assert _values(zone, "max_building_coverage_percent") == expected, (symbol, separator)
    zone, _ = _run(_list_doc(rows), "B7")
    assert _values(zone, "max_building_coverage_percent") == [50.0]


def test_a_range_row_names_the_symbols_inside_it_and_the_rest_is_residual() -> None:
    rows = ["- w terenach od A1 do A2 - maksimum 55%,", "- w pozostałych terenach - maksimum 50%,"]
    inside, _ = _run(_list_doc(rows), "A2")
    assert _values(inside, "max_building_coverage_percent") == [55.0]
    outside, resolution = _run(_list_doc(rows), "A3")
    assert _values(outside, "max_building_coverage_percent") == [50.0]
    assert [b.scope_kind for b in resolution.blocks_for("A3")].count("residual_clause") == 1


def test_a_row_whose_symbols_cannot_be_compared_makes_the_residual_unresolved() -> None:
    """Niepełny słownik: zakres między różnymi rodzinami symboli nie daje się rozwinąć — nie zgadujemy zbioru resztowego."""
    rows = ["- w terenach od A1 do B7 - maksimum 55%,", "- w pozostałych terenach - maksimum 50%,"]
    zone, resolution = _run(_list_doc(rows), "A3")
    assert [b.scope_kind for b in resolution.blocks_for("A3")].count("residual_clause") == 0
    unresolved = [b for b in resolution.blocks_for("A3") if b.scope_kind == "fallback"]
    assert unresolved and ZONE_LIST_ROW_UNRESOLVED in unresolved[0].warnings and ZONE_SCOPE_AMBIGUOUS in unresolved[0].warnings
    assert all(p.scope_kind == "fallback" and p.manual_review_required for p in zone.parameters if p.name == "max_building_coverage_percent")
    assert _values(zone, "max_building_coverage_percent", "zone_section") == []


def test_a_descriptive_row_is_never_assigned_but_blocks_a_guessed_residual() -> None:
    rows = ["- w terenach zabudowy usługowej - maksimum 55%,", "- w terenie A1 - maksimum 45%,", "- w pozostałych terenach - maksimum 50%,"]
    zone, resolution = _run(_list_doc(rows), "A2")
    assert _values(zone, "max_building_coverage_percent", "zone_section") == []
    assert _values(zone, "max_building_coverage_percent", "residual_clause") == []
    assert ZONE_LIST_ROW_UNRESOLVED in {c for b in resolution.blocks_for("A2") for c in b.warnings}
    named, _ = _run(_list_doc(rows), "A1")  # symbol nazwany wprost nie zależy od zbioru resztowego
    assert _values(named, "max_building_coverage_percent") == [45.0]


def test_a_typo_symbol_in_a_row_is_matched_after_normalisation_and_marked() -> None:
    doc = (
        "§ 1. 1. Dla terenów oznaczonych na rysunku planu symbolami: 6.4.MW/U, 6.8.MW/U i 6.9.MW/U obowiązują ustalenia poniżej.\n"
        "2. Ustala się:\n"
        "1) wskaźnik powierzchni biologicznie czynnej:\n"
        "- w terenach: 6.4.MW/U i 6.8MW/U - minimum 10%,\n"
        "- w pozostałych terenach - minimum 20%,\n"
    )
    zone, resolution = _run(doc, "6.8.MW/U")
    assert _values(zone, "min_biologically_active_percent") == [10.0]
    assert ZONE_SYMBOL_NEAR_MATCH in {c for b in resolution.blocks_for("6.8.MW/U") for c in b.warnings}
    other, _ = _run(doc, "6.9.MW/U")
    assert _values(other, "min_biologically_active_percent", "residual_clause") == [20.0]


def test_a_list_of_zones_drawn_on_the_plan_is_unresolved_for_every_symbol() -> None:
    doc = (
        "§ 1. 1. Dla terenów oznaczonych na rysunku planu symbolami: A1 i A2 obowiązują ustalenia poniżej.\n"
        "2. Ustala się:\n"
        "1) wskaźnik powierzchni biologicznie czynnej - minimum 20%,\n"
        "2) wprowadza się strefy zwiększonego udziału terenu biologicznie czynnego oznaczone na rysunku planu, "
        "dla których ustala się:\n"
        "- udział terenu biologicznie czynnego w powierzchni strefy - minimum 60%,\n"
        "- w terenie A2 - zakaz realizacji kondygnacji podziemnych,\n"
    )
    for symbol in ("A1", "A2"):
        zone, resolution = _run(doc, symbol)
        assert _values(zone, "min_biologically_active_percent", "zone_section") == [20.0]
        assert _values(zone, "min_biologically_active_percent", "fallback") == [60.0]
        assert ZONE_SCOPE_AMBIGUOUS in {c for b in resolution.blocks_for(symbol) for c in b.warnings}


def test_a_header_that_lists_symbols_is_a_zone_section_not_a_drawn_zone_list() -> None:
    doc = (
        "§ 1. 1. Dla stref oznaczonych na rysunku planu symbolami: A1 i A2 ustala się:\n"
        "1) wskaźnik powierzchni biologicznie czynnej - minimum 20%,\n"
    )
    zone, _ = _run(doc, "A1")
    assert _values(zone, "min_biologically_active_percent", "zone_section") == [20.0]


# --- silnik wartości: zbiór resztowy po rodzeństwie, przedziały symboli ------------------------------------------------------------


def _engine(text: str, symbol: str) -> tuple[list[float], list[str]]:
    result = extract_quantities(text, target_symbol=symbol, families=None)
    return sorted(m.value for m in result.matches if m.parameter == "max_building_coverage_percent"), [
        d.reason for d in result.dropped
    ]


_ENGINE_LIST = (
    "wskaźnik powierzchni zabudowy:\n- w terenie A1 - maksimum 55%,\n- w terenach od A2 do A4 - maksimum 45%,\n"
    "- w pozostałych terenach - maksimum 50%,\n"
)


def test_engine_residual_excludes_symbols_in_a_range_row_and_keeps_the_rest() -> None:
    assert _engine(_ENGINE_LIST, "A3")[0] == [45.0]
    assert _engine(_ENGINE_LIST, "A9")[0] == [50.0]


def test_engine_range_between_numeric_families_does_not_name_a_symbol_of_another_family() -> None:
    text = "maksimum powierzchni zabudowy:\n- w terenach od 1.4.MW/U do 1.9.MW/U - maksimum 45%,\n- w pozostałych terenach - maksimum 50%,\n"
    assert _engine(text, "6.6.MW/U")[0] == [50.0]
    assert _engine(text, "1.5.MW/U")[0] == [45.0]


def test_engine_does_not_guess_the_residual_when_a_sibling_range_cannot_be_compared() -> None:
    text = "wskaźnik powierzchni zabudowy:\n- w terenach od A1 do B7 - maksimum 45%,\n- w pozostałych terenach - maksimum 50%,\n"
    values, dropped = _engine(text, "C3")
    assert 50.0 not in values and "residual_unresolved" in dropped
