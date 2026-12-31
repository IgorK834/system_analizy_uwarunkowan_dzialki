"""MP-11: graf odwołań §/ust./pkt/lit. i rysunek planu (ADR-021 aneks MP-11, ADR-035).

Testy opierają się na realnych fragmentach planów (Kraków „Stare Miasto”, Bieńczyce, Kleparz, Łódź) i na wariantach
syntetycznych: adres bezwzględny i względny, litera, lista i zakres, pętla, głębokość 3, odwołanie do ustawy,
wyjątek, rysunek, dziedziczenie warunku, pierwszeństwo wartości strefy. Korpusy są rozwojowe: to regresja i diagnoza,
nie miara jakości.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.modules.documents.domain.document_tree import build_document_tree
from app.modules.planning.domain.reference_graph import (
    MAX_REFERENCE_DEPTH,
    Address,
    ReferenceIndex,
    build_graph,
    find_inline_exceptions,
    scan_references,
)
from app.modules.planning.domain.zone_scope import resolve_zone_scope
from app.schemas.mpzp import MpzpParameter, MpzpParseResult, MpzpZoneResult
from app.schemas.source import SourceMetadata
from app.services.mpzp_contract import CATALOG_PARAMETERS, attach_zone_contract, parse_context
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_parser_blocks import MPZP_PARSER_VERSION_BLOCKS, extract_zone_from_blocks
from app.services.mpzp_parser_structure import structure_view
from app.services.mpzp_zones import map_parser_zone_to_analyze_response
from scripts import evaluate_mpzp_live as live
from scripts import evaluate_mpzp_parser as ev
from tests.parcel_fixtures_config import find_repo_root

SOURCE = SourceMetadata(
    source_name="MPZP_BIP",
    source_url="https://bip.example.test/uchwala.pdf",
    fetched_at=datetime(2026, 11, 24, tzinfo=timezone.utc),
    confidence=0.9,
    manual_review_required=False,
)
EVAL = find_repo_root() / "backend/tests/fixtures/mpzp_evaluation"
EVAL_MANIFEST = json.loads((EVAL / "manifest.json").read_text(encoding="utf-8"))
LIVE = {document["slug"]: document for document in live.load_manifest()["documents"]}
STARE_MIASTO = "krakow_stare_miasto_xii_131_11"


def test_blocks_parser_version_marks_the_reference_graph() -> None:
    assert MPZP_PARSER_VERSION_BLOCKS == "mpzp-parser/3.20-det+scope.11"


# --- adresy: rozpoznawanie ---------------------------------------------------------------------------------------------------


def _mentions(text: str) -> list:
    return scan_references(text, 0, len(text))


def _addresses(text: str) -> list[Address]:
    return [address for mention in _mentions(text) if mention.kind == "internal" for address in mention.addresses]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("zgodnie z ustaleniami określonymi w § 11;", [Address("11")]),
        ("z zastrzeżeniem § 9 ust. 1 pkt 1;", [Address("9", "1", "1")]),
        ("zgodnie z § 9 ust. 1 pkt 1 lit. a,", [Address("9", "1", "1", "a")]),
        ("§ 11 ust.2 pkt 2", [Address("11", "2", "2")]),
        ("zgodnie z §\n9 ust. 1 pkt 1", [Address("9", "1", "1")]),
        ("w § 9a ust. 3", [Address("9a", "3")]),
        ("zgodnie z ust.1 pkt 6 lit a.", [Address(None, "1", "6", "a")]),
        ("o których mowa w ust. 3", [Address(None, "3")]),
        ("o którym mowa w pkt 3 ustala się", [Address(None, None, "3")]),
        ("usług określonych w pkt 1 lit b, c, d na", [Address(None, None, "1", x) for x in "bcd"]),
        ("w pkt. 7 ustala się", [Address(None, None, "7")]),
        ("wymogów pkt 2-4;", [Address(None, None, x) for x in "234"]),
        ("w ust. 1 i 2", [Address(None, "1"), Address(None, "2")]),
        ("zgodnie z $5 ust. 2;", [Address("5", "2")]),  # OCR: § jako $
    ],
)
def test_addresses_absolute_relative_lists_and_ranges(text: str, expected: list[Address]) -> None:
    assert _addresses(text) == expected


def test_a_dash_with_spaces_after_a_label_is_a_value_not_a_range() -> None:
    # „usługi inne niż wymienione w pkt 2 – 20 miejsc postojowych” (Białystok): „– 20” to wartość.
    assert _addresses("usługi inne niż wymienione w pkt 2 – 20 miejsc postojowych") == [Address(None, None, "2")]


def test_a_single_letter_preposition_is_not_the_next_letter_of_a_list() -> None:
    assert _addresses("z zastrzeżeniem lit c, z uwzględnieniem") == [Address(None, None, None, "c")]


@pytest.mark.parametrize(
    "text",
    [
        "zgodnie z art. 15 ust. 2 pkt 6 ustawy z dnia 27 marca 2003 r. o planowaniu",
        "o których mowa w art. 6 ust. 1 pkt 2",
        "zgodnie z § 5 rozporządzenia Ministra Infrastruktury",
        "określonych w ust. 2 pkt 3 ustawy Prawo budowlane",
        "zgodnie z przepisami odrębnymi",
        "§ 3 uchwały Nr XVI/123/2019 Rady Miasta",
    ],
)
def test_references_to_statutes_and_other_acts_are_external_and_ignored(text: str) -> None:
    assert [m for m in _mentions(text) if m.kind == "internal"] == []


def test_a_reference_to_this_very_resolution_is_internal() -> None:
    assert _addresses("zgodnie z § 8 niniejszej uchwały") == [Address("8")]


def test_negative_edges_follow_the_exception_cue_and_its_conjunctions() -> None:
    mentions = [m for m in _mentions("zakaz zabudowy, z zastrzeżeniem lit. c i lit. d, oraz zgodnie z ust. 5") if m.kind == "internal"]
    assert [(m.addresses[0].lit, m.addresses[0].ust, m.negative) for m in mentions] == [
        ("c", None, True),
        ("d", None, True),
        (None, "5", False),
    ]
    assert _mentions("z wyjątkiem § 8 ust. 2")[0].negative


@pytest.mark.parametrize(
    "text",
    [
        "obiekty, oznaczone na rysunku planu symbolem 1MN",
        "zgodnie z rysunkiem planu",
        "linie zabudowy wyznaczone na rysunku planu",
        "według rysunku planu nr 2",
    ],
)
def test_drawing_references_are_recognised(text: str) -> None:
    assert [m.kind for m in _mentions(text)] == ["drawing"]


def test_a_negated_drawing_phrase_is_not_a_reference() -> None:
    assert _mentions("dojazdy i dojścia piesze nie wyznaczone na Rysunku Planu, obiekty małej architektury") == []


def test_an_inline_exception_without_address_is_found() -> None:
    text = "zakaz lokalizacji budynków, z wyjątkiem parkingów w układzie podziemnym; następny punkt"
    found = find_inline_exceptions(text, 0, len(text))
    assert len(found) == 1 and found[0][2].startswith("z wyjątkiem parkingów")


# --- graf na drzewie struktury ------------------------------------------------------------------------------------------------


def _view(text: str):  # noqa: ANN202
    tree = build_document_tree([text])
    return tree, structure_view(tree)


def _graph(text: str, section_start: str, section_end: str | None = None):  # noqa: ANN202
    tree, view = _view(text)
    index = ReferenceIndex(view)
    start = text.index(section_start)
    end = text.index(section_end) if section_end else len(text)
    return view, index, build_graph(index, [(start, end)])


CHAIN_DOC = (
    "§ 1. 1. Wyznacza się teren oznaczony symbolem 1MN.\n"
    "2. Ustala się zgodnie z § 2 ust. 1.\n"
    "§ 2. 1. Zasady zgodnie z § 3 ust. 1.\n"
    "§ 3. 1. Zasady zgodnie z § 4 ust. 1.\n"
    "§ 4. 1. Wysokość zabudowy – max. 5 m.\n"
)


def test_expansion_stops_at_depth_two_and_rejects_depth_three() -> None:
    view, index, graph = _graph(CHAIN_DOC, "§ 1.", "§ 2.")
    by_depth = {(edge.depth, edge.address.render() if edge.address else None): edge.outcome for edge in graph.edges}
    assert by_depth[(1, "§ 2 ust. 1")] == "followed"
    assert by_depth[(2, "§ 3 ust. 1")] == "followed"
    assert by_depth[(3, "§ 4 ust. 1")] == "depth_exceeded"
    assert MAX_REFERENCE_DEPTH == 2
    assert max(edge.depth for edge in graph.edges) == 3  # ślad odrzucenia, bez rozwijania celu


def test_a_reference_back_into_the_source_is_a_cycle_not_a_loop() -> None:
    text = (
        "§ 1. 1. Wyznacza się teren oznaczony symbolem 1MN.\n"
        "2. Ustala się zgodnie z § 2.\n"
        "§ 2. 1. Zasady jak w § 1 oraz w ust. 1.\n"
    )
    _, _, graph = _graph(text, "§ 1.", "§ 2. 1. Zasady")
    outcomes = {(edge.depth, edge.address.render()): edge.outcome for edge in graph.edges}
    assert outcomes[(1, "§ 2")] == "followed"
    assert outcomes[(2, "§ 1")] == "cycle"  # § 1 zawiera miejsce odwołania: nie rozwijamy go ponownie
    assert outcomes[(2, "ust. 1")] == "cycle"  # ust. 1 sekcji strefy zawiera źródło odwołania
    assert len(graph.edges) == 3


def test_relative_references_resolve_from_the_nearest_ancestor_and_missing_targets_stay_unresolved() -> None:
    text = (
        "§ 1. 1. Wyznacza się teren oznaczony symbolem 1MN.\n"
        "2. Ustala się:\n"
        "1) usługi nieuciążliwe;\n"
        "2) obiekty, o których mowa w pkt 1, oraz w pkt 7, a także w ust. 1;\n"
        "§ 2. 1. Inny paragraf.\n"
    )
    _, _, graph = _graph(text, "§ 1.", "§ 2.")
    results = {edge.address.render(): (edge.outcome, [t.path for t in edge.targets]) for edge in graph.edges}
    assert results["pkt 1"] == ("followed", ["§1 ust.2 pkt 1"])
    assert results["pkt 7"][0] == "target_not_found"  # nie zgadujemy innego ustępu
    assert results["ust. 1"] == ("followed", ["§1 ust.1"])


def test_paragraph_numbering_restarted_per_chapter_resolves_within_the_chapter_and_is_ambiguous_elsewhere() -> None:
    text = (
        "Rozdział 1\n§ 1. 1. Wyznacza się teren oznaczony symbolem 1MN, zgodnie z § 2.\n§ 2. 1. Pierwszy.\n"
        "Rozdział 2\n§ 1. 1. Inny.\n§ 2. 1. Drugi.\n"
    )
    _, index, graph = _graph(text, "§ 1. 1. Wyznacza", "Rozdział 2")
    edge = next(edge for edge in graph.edges if edge.address and edge.address.render() == "§ 2")
    assert edge.outcome == "followed" and edge.targets[0].path.endswith("§2") and "rozdz. 1" in edge.targets[0].path


# --- wartości przez odwołanie ------------------------------------------------------------------------------------------------


def _zone(text: str, symbol: str = "1MN") -> MpzpZoneResult:
    tree, view = _view(text)
    resolution = resolve_zone_scope(view, [symbol], ocr_confusions=False)
    return extract_zone_from_blocks(symbol, resolution, tree, view)


def _by_name(zone: MpzpZoneResult, name: str) -> list[MpzpParameter]:
    return [p for p in zone.parameters if p.name == name]


REFERENCE_DOC = (
    "§ 1. 1. Wyznacza się teren zabudowy mieszkaniowej, oznaczony symbolem 1MN, z podstawowym przeznaczeniem na zabudowę.\n"
    "2. W zakresie kształtowania zabudowy ustala się:\n"
    "1) dla budynków usługowych wysokość zabudowy zgodnie z § 5 ust. 1;\n"
    "2) zakaz lokalizacji nowych budynków na terenie.\n"
    "§ 5. 1. Wysokość zabudowy – max. 12 m.\n"
    "2. Zasady inne – max. 40 %.\n"
)


def test_a_value_from_the_target_inherits_the_condition_and_carries_both_quotes() -> None:
    zone = _zone(REFERENCE_DOC)
    (height,) = _by_name(zone, "max_building_height_m")
    assert height.normalized_value == 12.0
    assert height.scope_kind == "general_clause" and height.manual_review_required
    assert height.value_kind == "conditional"
    assert any(c.kind == "building_type" and "usługowych" in c.label for c in height.conditions)
    trace = height.via_reference
    assert trace is not None and trace.role == "value_at_target" and trace.depth == 1
    (hop,) = trace.hops
    assert hop.address == "§ 5 ust. 1"
    assert "zgodnie z § 5 ust. 1" in hop.from_quote and hop.from_page == 1
    assert hop.to_quote.startswith("1. Wysokość zabudowy") and hop.to_page == 1
    assert "12 m" in height.source_text
    # Odwołanie wskazywało ust. 1, więc wartość z ust. 2 (40 %) nie powstaje.
    assert _by_name(zone, "max_building_coverage_percent") == []
    check = zone.reference_check
    assert check is not None and check.version == "reference-graph/1.0" and check.followed == 1 and check.unresolved == 0


def test_every_value_assigned_through_a_reference_has_the_quote_of_the_reference_and_of_the_target() -> None:
    for document, symbols in (
        ("warszawa_falenica_a2", ["A1MN", "A2MN"]),
        ("bialystok_lxxxii_1136_24", ["2.1MN"]),
        ("szczytno_xxxviii_262_2021", ["1Up"]),
    ):
        loaded = ev.load_document(EVAL, EVAL_MANIFEST["documents"][document])
        result = asyncio.run(ev.run_parser(loaded, symbols, "blocks"))
        via = [p for zone in result.zones for p in zone.parameters if p.via_reference is not None]
        assert via, document  # korpus ma wartości ustalone przez odwołanie
        for parameter in via:
            trace = parameter.via_reference
            assert trace is not None and 1 <= len(trace.hops) <= 2 and trace.depth == len(trace.hops)
            assert trace.role == "value_at_target"
            assert parameter.scope_kind == "general_clause" and parameter.manual_review_required
            assert all(hop.from_quote and hop.to_quote and hop.from_page and hop.to_page for hop in trace.hops)
            assert parameter.source_text and parameter.page_number == trace.hops[-1].to_page


def test_a_zone_own_value_has_precedence_over_a_general_value_from_a_reference() -> None:
    text = REFERENCE_DOC.replace(
        "2) zakaz lokalizacji nowych budynków na terenie.", "2) wysokość zabudowy – max. 9 m."
    ).replace("1) dla budynków usługowych wysokość zabudowy zgodnie z § 5 ust. 1;", "1) wysokość zabudowy zgodnie z § 5 ust. 1;")
    zone = _zone(text)
    values = {(p.normalized_value, p.scope_kind, p.value_kind) for p in _by_name(zone, "max_building_height_m")}
    assert (9.0, "zone_section", "unconditional") in values
    general = [p for p in _by_name(zone, "max_building_height_m") if p.scope_kind == "general_clause"]
    assert [p.normalized_value for p in general] == [12.0]
    assert general[0].value_kind == "conditional" and any("własną wartość" in c.label for c in general[0].conditions)
    # Pole płaskie strefy się nie zmienia (jedna wartość bezwarunkowa).
    mapped, _ = map_parser_zone_to_analyze_response(zone, 1000.0, SOURCE)
    assert mapped.max_building_height_m == 9.0


def test_a_reference_that_repeats_the_zone_value_adds_nothing() -> None:
    text = REFERENCE_DOC.replace(
        "2) zakaz lokalizacji nowych budynków na terenie.", "2) wysokość zabudowy – max. 12 m."
    ).replace("1) dla budynków usługowych wysokość zabudowy zgodnie z § 5 ust. 1;", "1) wysokość zabudowy zgodnie z § 5 ust. 1;")
    assert [p.scope_kind for p in _by_name(_zone(text), "max_building_height_m")] == ["zone_section"]


def test_a_value_in_the_target_of_an_exception_is_never_unconditional() -> None:
    text = (
        "§ 1. 1. Wyznacza się teren oznaczony symbolem 1MN.\n"
        "2. Ustala się:\n"
        "1) zakaz zabudowy, z zastrzeżeniem pkt 2;\n"
        "2) możliwość lokalizacji budynku, wysokość zabudowy – max. 6 m.\n"
    )
    zone = _zone(text)
    (height,) = _by_name(zone, "max_building_height_m")
    assert height.value_kind == "conditional" and height.normalized_value == 6.0
    assert height.via_reference is not None and height.via_reference.role == "exception"
    assert "z zastrzeżeniem pkt 2" in height.via_reference.hops[0].from_quote
    assert height.via_reference.hops[0].to_quote.startswith("2) możliwość lokalizacji budynku")
    assert any(c.kind == "other" and c.label.startswith("wyjątek") for c in height.conditions)
    mapped, _ = map_parser_zone_to_analyze_response(zone, 1000.0, SOURCE)
    assert mapped.max_building_height_m is None  # wartość z wyjątku nie trafia do pola płaskiego jako bezwarunkowa


def test_an_exception_target_outside_the_section_yields_only_a_conditional_value() -> None:
    text = (
        "§ 1. 1. Wyznacza się teren oznaczony symbolem 1MN.\n"
        "2. Ustala się zakaz zabudowy, z zastrzeżeniem § 7 ust. 1.\n"
        "§ 7. 1. Dopuszcza się budynek o wysokości zabudowy – max. 6 m.\n"
    )
    (height,) = _by_name(_zone(text), "max_building_height_m")
    assert height.via_reference is not None and height.via_reference.role == "exception"
    assert height.value_kind == "conditional" and height.normalized_value == 6.0


def test_an_inline_exception_without_address_makes_the_value_conditional() -> None:
    text = (
        "§ 1. 1. Wyznacza się teren oznaczony symbolem 1MN.\n"
        "2. Ustala się wysokość zabudowy – max. 10 m, z wyjątkiem budynków gospodarczych – max. 5 m.\n"
    )
    heights = {p.normalized_value: p for p in _by_name(_zone(text), "max_building_height_m")}
    assert 5.0 in heights and heights[5.0].value_kind != "unconditional"
    assert heights[5.0].via_reference is not None and heights[5.0].via_reference.role == "exception"
    assert heights[5.0].via_reference.hops[0].address is None


def test_a_statute_reference_never_pulls_a_value_in() -> None:
    text = (
        "§ 1. 1. Wyznacza się teren oznaczony symbolem 1MN.\n"
        "2. Ustala się zgodnie z art. 5 ust. 1 ustawy o planowaniu oraz § 2 rozporządzenia.\n"
        "§ 2. 1. Wysokość zabudowy – max. 12 m.\n"
    )
    zone = _zone(text)
    assert _by_name(zone, "max_building_height_m") == []
    check = zone.reference_check
    assert check is not None and check.internal == 0 and check.external_ignored == 2


def test_a_value_beyond_depth_two_is_not_assigned_and_the_rejection_is_recorded() -> None:
    zone = _zone(CHAIN_DOC)
    assert _by_name(zone, "max_building_height_m") == []
    check = zone.reference_check
    assert check is not None and check.depth_exceeded == 1 and check.followed == 2 and check.unresolved == 0


def test_scope_of_value_condition_for_the_object_named_by_the_reference() -> None:
    text = (
        "§ 1. 1. Wyznacza się teren oznaczony symbolem 1ZP.\n"
        "2. W zakresie zabudowy ustala się:\n"
        "1) zakaz zabudowy, z zastrzeżeniem pkt 2;\n"
        "2) możliwość utrzymania istniejącego obiektu usługowego typu kiosk;\n"
        "3) dla obiektu, o którym mowa w pkt 2 ustala się:\n"
        "a) możliwość lokalizacji funkcji usługowych,\n"
        "b) wysokość zabudowy – max. 6 m do górnej krawędzi przekrycia;\n"
        "4) ochronę zieleni.\n"
    )
    zone = _zone(text, "1ZP")
    (height,) = _by_name(zone, "max_building_height_m")
    assert height.scope_kind == "zone_section" and height.value_kind == "conditional"
    trace = height.via_reference
    assert trace is not None and trace.role == "scope_of_value"
    (hop,) = trace.hops
    assert hop.address == "§ 1 ust. 2 pkt 2" and "o którym mowa w pkt 2" in hop.from_quote
    assert hop.to_quote.startswith("2) możliwość utrzymania istniejącego obiektu usługowego typu kiosk")
    assert any("§ 1 ust. 2 pkt 2" in c.label for c in height.conditions)
    mapped, _ = map_parser_zone_to_analyze_response(zone, 1000.0, SOURCE)
    assert mapped.max_building_height_m is None


# --- rysunek planu i nierozwiązane odwołania w kontrakcie ------------------------------------------------------------------


def _contract(zone: MpzpZoneResult, warnings: list | None = None):  # noqa: ANN202
    mapped, _ = map_parser_zone_to_analyze_response(zone, 1000.0, SOURCE)
    return attach_zone_contract(mapped, zone, parse_context(warnings or []).for_zone(zone.zone_symbol))


def _status(api_zone, name: str):  # noqa: ANN001, ANN202
    return next(item for item in api_zone.parameter_statuses if item.parameter == name)


DRAWING_DOC = (
    "§ 1. 1. Wyznacza się teren zabudowy mieszkaniowej, oznaczony symbolem 1MN.\n"
    "2. Ustala się:\n"
    "1) nieprzekraczalne linie zabudowy, zgodnie z rysunkiem planu;\n"
    "2) wysokość zabudowy – max. 9 m;\n"
    "3) dojazdy nie wyznaczone na rysunku planu.\n"
)


def test_a_parameter_clause_that_points_to_the_drawing_is_on_drawing_with_the_quote() -> None:
    zone = _zone(DRAWING_DOC)
    api = _contract(zone)
    setback = _status(api, "setback_m")
    assert setback.status == "on_drawing" and setback.reason_code == "ON_DRAWING_REFERENCE"
    assert "nieprzekraczalne linie zabudowy, zgodnie z rysunkiem planu" in (setback.basis_quote or "")
    assert setback.basis_page_number == 1 and setback.references_followed is True
    # Wartość podana w tekście zostaje „stated”; parametr, który klauzula z rysunkiem nie nazywa, nie jest „on_drawing”.
    assert _status(api, "max_building_height_m").status == "stated"
    assert _status(api, "max_storeys").status == "not_stated_in_text"
    assert _status(api, "max_storeys").reason_code == "NOT_IN_SECTION_OR_REFERENCED_TEXT"
    assert {item.parameter for item in api.parameter_statuses if item.status == "on_drawing"} == {"setback_m"}


def test_a_negated_drawing_phrase_does_not_create_on_drawing() -> None:
    zone = _zone(DRAWING_DOC.replace("1) nieprzekraczalne linie zabudowy, zgodnie z rysunkiem planu;", "1) zakaz zabudowy;"))
    api = _contract(zone)
    assert not [item for item in api.parameter_statuses if item.status == "on_drawing"]
    assert zone.reference_check is not None and zone.reference_check.drawing == 0


def test_an_unresolved_reference_blocks_the_claim_that_the_value_is_not_stated() -> None:
    text = (
        "§ 1. 1. Wyznacza się teren oznaczony symbolem 1MN.\n"
        "2. Ustala się zgodnie z § 9 ust. 4; wskaźnik intensywności zabudowy – max. 1,2.\n"
        "§ 2. 1. Inny paragraf.\n"
    )
    zone = _zone(text)
    check = zone.reference_check
    assert check is not None and check.unresolved == 1
    api = _contract(zone)
    statuses = {item.parameter: item.status for item in api.parameter_statuses if item.parameter in CATALOG_PARAMETERS}
    assert statuses.pop("max_intensity") == "stated" and set(statuses.values()) == {"unresolved"}
    item = _status(api, "max_building_height_m")
    assert item.reason_code == "REFERENCE_NOT_RESOLVED" and "§ 9 ust. 4" in (item.basis_quote or "")
    assert item.references_followed is False


def test_references_followed_is_false_without_the_reference_step() -> None:
    zone = MpzpZoneResult(zone_symbol="1MN", parameters=[])
    parser_zone = _zone(REFERENCE_DOC)
    legacy_like = parser_zone.model_copy(update={"reference_check": None})
    api = _contract(legacy_like)
    assert all(item.references_followed is False for item in api.parameter_statuses)
    assert zone.reference_check is None


def test_results_without_references_serialize_as_before() -> None:
    plain = MpzpParameter(name="max_storeys", normalized_value=2, confidence=0.8, manual_review_required=False)
    assert "via_reference" not in plain.model_dump(mode="json")
    assert "reference_check" not in MpzpZoneResult(zone_symbol="1MN", parameters=[plain]).model_dump(mode="json")


# --- realne plany ------------------------------------------------------------------------------------------------------------


async def _parse_live(slug: str, symbols: list[str], mode: str = "v3") -> MpzpParseResult:
    extraction, source = live.build_extraction(LIVE[slug])
    with patch("app.services.mpzp_parser.extract_document_text", new=AsyncMock(return_value=extraction)):
        return await parse_mpzp_document(live.document_blob(source), symbols, mode=mode)  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def stare_miasto() -> MpzpParseResult:
    return asyncio.run(_parse_live(STARE_MIASTO, ["MW/U.4", "KP.1", "ZP.4", "U.9", "ZP.5"]))


def _live_zone(result: MpzpParseResult, symbol: str) -> MpzpZoneResult:
    return next(zone for zone in result.zones if zone.zone_symbol == symbol)


def test_stare_miasto_kp1_follows_the_reference_to_section_11_with_both_quotes(stare_miasto: MpzpParseResult) -> None:
    check = _live_zone(stare_miasto, "KP.1").reference_check
    assert check is not None and check.unresolved == 0 and check.followed >= 10
    items = {(i.kind, i.depth, i.address): i for i in check.items}
    follow = items[("follow", 1, "§ 11")]
    assert "zgodnie z ustaleniami określonymi w § 11" in follow.quote
    assert follow.outcome == "followed" and follow.page_number and follow.target_paths == ["rozdz. II §11"]
    # „z zastrzeżeniem § 11 ust. 2 pkt 8” to krawędź ujemna, nie źródło wartości.
    assert items[("exception", 1, "§ 11 ust. 2 pkt 8")].outcome == "followed"
    # „W odniesieniu do obiektów inwestycji, o której mowa w pkt. 7” — odwołanie względne z kropką po „pkt”.
    assert items[("follow", 1, "§ 95 ust. 5 pkt 7")].outcome == "followed"


def test_stare_miasto_mwu4_and_u9_get_exceptions_and_the_drawing_setback(stare_miasto: MpzpParseResult) -> None:
    mwu4 = _live_zone(stare_miasto, "MW/U.4").reference_check
    u9 = _live_zone(stare_miasto, "U.9").reference_check
    assert mwu4 is not None and u9 is not None
    assert {(i.kind, i.address) for i in u9.items if i.depth == 1} >= {
        ("exception", "§ 9 ust. 1 pkt 1"),
        ("follow", "§ 10 ust. 4"),
        ("follow", "§ 8"),
        ("follow", "§ 22 ust. 1"),
        ("follow", "§ 22 ust. 3"),
    }
    assert any(i.kind == "exception" and i.address == "§ 9 ust. 1 pkt 1" for i in mwu4.items)
    for check in (mwu4, u9):
        drawing = [i for i in check.items if i.kind == "drawing" and "setback_m" in i.parameters]
        assert drawing and "nieprzekraczalną linię zabudowy" in drawing[0].quote


def test_stare_miasto_four_zones_contract_follows_what_the_parser_did(stare_miasto: MpzpParseResult) -> None:
    context = parse_context(stare_miasto.warnings)
    on_drawing: dict[str, set[str]] = {}
    for symbol in ("MW/U.4", "KP.1", "ZP.4", "U.9"):
        parser_zone = _live_zone(stare_miasto, symbol)
        api = _contract(parser_zone, stare_miasto.warnings)
        assert parser_zone.reference_check is not None and parser_zone.reference_check.unresolved == 0, symbol
        assert not [p for p in parser_zone.parameters if p.via_reference], symbol  # plan opisowy: brak liczb w odwołaniach
        statuses = {item.parameter: item for item in api.parameter_statuses}
        assert all(item.references_followed is True for item in statuses.values()), symbol
        on_drawing[symbol] = {name for name in CATALOG_PARAMETERS if statuses[name].status == "on_drawing"}
        for name in CATALOG_PARAMETERS:
            item = statuses[name]
            if item.status == "not_stated_in_text":
                assert item.reason_code == "NOT_IN_SECTION_OR_REFERENCED_TEXT", (symbol, name)
                assert item.basis_quote and item.basis_page_number and item.values == []
            else:
                assert item.status == "on_drawing" and item.reason_code == "ON_DRAWING_REFERENCE", (symbol, name)
                assert item.basis_quote and item.basis_page_number
        assert context.for_zone(symbol).references is None  # kontekst ostrzeżeń nie niesie odwołań; bierze je strefa parsera
    assert on_drawing == {"MW/U.4": {"setback_m"}, "KP.1": set(), "ZP.4": set(), "U.9": {"setback_m"}}


def test_stare_miasto_kiosk_height_is_scoped_by_the_reference_to_the_object(stare_miasto: MpzpParseResult) -> None:
    zone = _live_zone(stare_miasto, "ZP.5")
    (height,) = [p for p in zone.parameters if p.name == "max_building_height_m"]
    assert height.normalized_value == 6.0 and height.value_kind == "conditional"
    trace = height.via_reference
    assert trace is not None and trace.role == "scope_of_value" and trace.depth == 1
    (hop,) = trace.hops
    assert "dla obiektu, o którym mowa w pkt 4 ustala się" in hop.from_quote
    assert "możliwość utrzymania istniejącego obiektu usługowego typu kiosk" in hop.to_quote
    assert hop.from_page and hop.to_page and hop.address.startswith("§ 106 ust. 3 pkt 4")
    api = _contract(zone, stare_miasto.warnings)
    status = _status(api, "max_building_height_m")
    assert status.status == "stated" and status.values[0].via_reference is not None
    assert status.values[0].via_reference.role == "scope_of_value"
    assert api.max_building_height_m is None  # 6 m dotyczy tylko kiosku, nie strefy


def test_stare_miasto_legacy_mode_does_not_claim_followed_references() -> None:
    result = asyncio.run(_parse_live(STARE_MIASTO, ["MW/U.4", "ZP.4"], "legacy"))
    for parser_zone in result.zones:
        assert parser_zone.reference_check is None
        api = _contract(parser_zone, result.warnings)
        assert all(item.references_followed is False for item in api.parameter_statuses)
        assert {item.reason_code for item in api.parameter_statuses} <= {"NOT_IN_ZONE_SECTION_TEXT"}


def test_bienczyce_zpp3_resolves_an_absolute_address_without_a_subsection() -> None:
    result = asyncio.run(_parse_live("krakow_bienczyce_lxx_1007_13", ["ZPp.3"]))
    check = result.zones[0].reference_check
    assert check is not None
    (item,) = [i for i in check.items if i.kind == "follow"]
    assert item.address == "§ 9 pkt 3" and item.outcome == "followed" and "o których mowa w § 9 pkt 3" in item.quote


def test_kleparz_zpb9_drawing_reference_names_no_parameter_so_nothing_is_on_drawing() -> None:
    result = asyncio.run(_parse_live("krakow_kleparz_liii_1464_21", ["ZPb.9"]))
    zone = result.zones[0]
    assert zone.reference_check is not None and zone.reference_check.drawing == 1
    assert zone.reference_check.items[0].parameters == []
    api = _contract(zone, result.warnings)
    assert not [item for item in api.parameter_statuses if item.status == "on_drawing"]


def test_lodz_values_tied_to_zones_on_the_drawing_stay_stated_not_on_drawing() -> None:
    loaded = ev.load_document(EVAL, EVAL_MANIFEST["documents"]["lodz_lxxviii_2337_23"])
    result = asyncio.run(ev.run_parser(loaded, ["6.8.MW/U"], "blocks"))
    zone = result.zones[0]
    check = zone.reference_check
    assert check is not None
    drawing_height = [i for i in check.items if i.kind == "drawing" and "max_building_height_m" in i.parameters]
    assert drawing_height and any("poza strefami oznaczonymi na rysunku planu" in i.quote for i in drawing_height)
    api = _contract(zone, result.warnings)
    assert _status(api, "max_building_height_m").status == "stated"
    assert any(c.kind == "subzone" for p in zone.parameters if p.name == "max_building_height_m" for c in p.conditions)
