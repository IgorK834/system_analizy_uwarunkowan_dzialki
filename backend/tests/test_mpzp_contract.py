"""Kontrakt stanu parametrów i ustaleń opisowych strefy MPZP (MP-03, ADR-035).

Regresja na realnym planie „Stare Miasto” (``tests/fixtures/mpzp_live``) oraz testy każdego statusu.
Test nie zmienia parsera ani zamrożonych artefaktów: kontrakt jest wyprowadzany z tego, co parser zwraca.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.analyze import MpzpZoneResult as ApiZone
from app.schemas.mpzp import MpzpParameter, MpzpParserWarning
from app.schemas.mpzp import MpzpZoneResult as ParserZone
from app.schemas.source import SourceMetadata
from app.services.mpzp_contract import (
    CATALOG_PARAMETERS,
    ParseContext,
    ZoneContractContext,
    attach_zone_contract,
    parse_context,
)
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_zones import map_parser_zone_to_analyze_response
from scripts import evaluate_mpzp_live as live

SOURCE = SourceMetadata(
    source_name="MPZP_BIP",
    source_url="https://bip.example.test/uchwala.pdf",
    fetched_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
    confidence=0.9,
    manual_review_required=False,
)
STARE_MIASTO = "krakow_stare_miasto_xii_131_11"
ZONES = ["MW/U.4", "KP.1", "ZP.4", "U.9"]
MANIFEST = {document["slug"]: document for document in live.load_manifest()["documents"]}


def _parameter(name: str, value: Any, **extra: Any) -> MpzpParameter:
    defaults: dict[str, Any] = {
        "name": name,
        "normalized_value": value,
        "unit": None,
        "raw_value": str(value),
        "source_text": f"cytat {name}",
        "page_number": 5,
        "confidence": 0.8,
        "manual_review_required": False,
        "scope_kind": "zone_section",
    }
    return MpzpParameter(**{**defaults, **extra})


def _contract(
    parameters: list[MpzpParameter], context: ZoneContractContext | None = None, symbol: str = "MN"
) -> ApiZone:
    parser_zone = ParserZone(zone_symbol=symbol, parameters=parameters)
    mapped, _ = map_parser_zone_to_analyze_response(parser_zone, 1000.0, SOURCE)
    return attach_zone_contract(mapped, parser_zone, context or ZoneContractContext())


def _status(zone: ApiZone, name: str):  # noqa: ANN202
    return next(item for item in zone.parameter_statuses or [] if item.parameter == name)


async def _parse_stare_miasto(mode: str):  # noqa: ANN202
    extraction, source = live.build_extraction(MANIFEST[STARE_MIASTO])
    with patch("app.services.mpzp_parser.extract_document_text", new=AsyncMock(return_value=extraction)):
        return await parse_mpzp_document(live.document_blob(source), list(ZONES), mode=mode)  # type: ignore[arg-type]


# --- regresja: plan opisowy „Stare Miasto” ---------------------------------------------------------


@pytest.mark.asyncio
async def test_stare_miasto_zones_state_provisions_with_quotes_and_why_indicators_are_missing() -> None:
    result = await _parse_stare_miasto("v3")
    context = parse_context(result.warnings)
    manifest_zones = {zone["zone_symbol"]: zone for zone in MANIFEST[STARE_MIASTO]["zones"]}
    for parser_zone in result.zones:
        symbol = parser_zone.zone_symbol
        mapped, _ = map_parser_zone_to_analyze_response(parser_zone, 1000.0, SOURCE)
        zone = attach_zone_contract(mapped, parser_zone, context.for_zone(symbol))

        provisions = zone.descriptive_provisions or []
        assert provisions and all(item.quote and item.page_number for item in provisions), symbol
        # Każde adnotowane ustalenie (rodzaj + strona) jest na liście, a jego cytat zawiera adnotowany cytat.
        for expected in manifest_zones[symbol]["parameters"]:
            matching = [
                item
                for item in provisions
                if item.kind == expected["name"] and item.page_number == expected["page"]
            ]
            assert matching, (symbol, expected["name"])
            # Miara pokrycia słów cytatu jak w ewaluatorze ``evaluate_mpzp_live`` (cytat parsera bywa szerszym kontekstem).
            assert any(live._coverage(expected["quote"], item.quote or "") >= live._WORD_COVERAGE for item in matching), (
                symbol,
                expected["name"],
            )

        statuses = {item.parameter: item for item in zone.parameter_statuses or []}
        assert set(CATALOG_PARAMETERS) <= set(statuses)
        for name in CATALOG_PARAMETERS:
            item = statuses[name]
            # MP-11: tryb v3 rozwiązuje odwołania §/ust./pkt/lit. do głębokości 2; jedyny parametr, o którym klauzula
            # odsyła do rysunku planu, to linia zabudowy (nieprzekraczalna linia zabudowy w MW/U.4 i U.9).
            if (symbol, name) in {("MW/U.4", "setback_m"), ("U.9", "setback_m")}:
                assert item.status == "on_drawing" and item.reason_code == "ON_DRAWING_REFERENCE", (symbol, name)
            else:
                assert item.status == "not_stated_in_text", (symbol, name)
                assert item.reason_code == "NOT_IN_SECTION_OR_REFERENCED_TEXT" and item.reason
            assert item.basis_quote and item.basis_page_number  # dowód przeczytania sekcji albo cytat odwołania
            assert item.references_followed is True  # wszystkie odwołania wewnętrzne rozwiązano
            assert item.values == []
        # Pola płaskie bez zmian: puste, bo uchwała nie podaje liczb.
        assert zone.max_building_height_m is None and zone.max_floor_area_ratio is None


@pytest.mark.asyncio
async def test_legacy_mode_does_not_claim_absence_where_the_section_is_ambiguous() -> None:
    result = await _parse_stare_miasto("legacy")
    context = parse_context(result.warnings)
    outcome = {}
    for parser_zone in result.zones:
        mapped, _ = map_parser_zone_to_analyze_response(parser_zone, 1000.0, SOURCE)
        zone = attach_zone_contract(mapped, parser_zone, context.for_zone(parser_zone.zone_symbol))
        outcome[parser_zone.zone_symbol] = {_status(zone, name).status for name in CATALOG_PARAMETERS}
    assert outcome["KP.1"] == {"unresolved"} and outcome["U.9"] == {"unresolved"}  # ZONE_SECTION_AMBIGUOUS
    assert outcome["MW/U.4"] == {"not_stated_in_text"} and outcome["ZP.4"] == {"not_stated_in_text"}


@pytest.mark.asyncio
async def test_a_zone_absent_from_the_document_is_not_checked_not_unstated() -> None:
    extraction, source = live.build_extraction(MANIFEST[STARE_MIASTO])
    with patch("app.services.mpzp_parser.extract_document_text", new=AsyncMock(return_value=extraction)):
        result = await parse_mpzp_document(live.document_blob(source), ["MW/U.99"], mode="v3")
    zone_context = parse_context(result.warnings).for_zone("MW/U.99")
    parser_zone = result.zones[0]
    mapped, _ = map_parser_zone_to_analyze_response(parser_zone, 1000.0, SOURCE)
    zone = attach_zone_contract(mapped, parser_zone, zone_context)
    assert {item.status for item in zone.parameter_statuses or []} == {"not_checked"}
    assert {item.reason_code for item in zone.parameter_statuses or []} == {"ZONE_NOT_IN_DOCUMENT"}
    assert zone.descriptive_provisions == []


# --- statusy ----------------------------------------------------------------------------------------


def test_stated_value_carries_quote_page_and_flat_field_is_unchanged() -> None:
    zone = _contract([_parameter("max_building_height_m", 12.0, source_text="nie więcej niż 12 m", page_number=9)])
    status = _status(zone, "max_building_height_m")
    assert zone.max_building_height_m == 12.0
    assert status.status == "stated" and status.reason_code is None and status.api_field == "max_building_height_m"
    [value] = status.values
    assert (value.value, value.quote, value.page_number, value.parameter_index) == (12.0, "nie więcej niż 12 m", 9, 0)
    assert zone.parameters[value.parameter_index or 0].normalized_value == 12.0


def test_conditional_values_are_separate_values_each_with_its_condition_not_a_conflict() -> None:
    from app.schemas.mpzp import ValueCondition

    flat = ValueCondition(kind="roof_type", label="dach płaski", quote="dla dachu płaskiego")
    other = ValueCondition(kind="roof_type", label="dach stromy", quote="dla dachu stromego")
    zone = _contract(
        [
            _parameter("max_building_height_m", 6.0, conditions=[flat], value_kind="conditional"),
            _parameter("max_building_height_m", 9.0, conditions=[other], value_kind="conditional"),
        ]
    )
    status = _status(zone, "max_building_height_m")
    assert zone.max_building_height_m is None  # brak jednej wartości dla strefy — jak dotąd
    assert status.status == "stated" and status.reason_code == "CONDITIONAL_VALUES_ONLY"
    assert [(v.value, [c.label for c in v.conditions], v.value_kind) for v in status.values] == [
        (6.0, ["dach płaski"], "conditional"),
        (9.0, ["dach stromy"], "conditional"),
    ]


def test_conflicting_values_are_unresolved_and_keep_every_candidate() -> None:
    zone = _contract(
        [
            _parameter("max_storeys", 3, value_kind="conflict", conflict_group_id="g1"),
            _parameter("max_storeys", 4, value_kind="conflict", conflict_group_id="g1"),
        ]
    )
    status = _status(zone, "max_storeys")
    assert status.status == "unresolved" and status.reason_code == "VALUE_CONFLICT"
    assert [v.value for v in status.values] == [3, 4]


def test_model_only_and_fallback_scope_values_are_unresolved() -> None:
    model = _contract([_parameter("max_storeys", 3, review_status="ai_candidate", extraction_method="llm_verified")])
    assert _status(model, "max_storeys").status == "unresolved"
    assert _status(model, "max_storeys").reason_code == "AI_CANDIDATE_UNVERIFIED"
    fallback = _contract([_parameter("max_storeys", 3, scope_kind="fallback")])
    assert _status(fallback, "max_storeys").reason_code == "SCOPE_UNRESOLVED"
    assert fallback.max_floors == 3  # pole płaskie bez zmian (zasady ADR-004)


def test_general_clause_value_is_stated_with_its_scope() -> None:
    zone = _contract([_parameter("max_storeys", 3, scope_kind="general_clause")])
    status = _status(zone, "max_storeys")
    assert status.status == "stated" and status.values[0].scope_kind == "general_clause"


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("SCANNED_NO_OCR", "SCANNED_NO_OCR"),
        ("ZONE_NOT_IN_DOCUMENT", "ZONE_NOT_IN_DOCUMENT"),
        ("ZONE_SECTION_NOT_FOUND", "ZONE_SECTION_NOT_FOUND"),
    ],
)
def test_missing_section_codes_give_not_checked_even_when_other_values_exist(code: str, reason: str) -> None:
    context = ZoneContractContext(zone_codes=frozenset({code}))
    zone = _contract([_parameter("prohibition", "zakaz zabudowy")], context)
    status = _status(zone, "max_building_height_m")
    assert (status.status, status.reason_code) == ("not_checked", reason)


@pytest.mark.parametrize(
    "code",
    ["ZONE_SECTION_AMBIGUOUS", "ZONE_SCOPE_AMBIGUOUS", "ZONE_SCOPE_MULTIPLE_SECTIONS", "ZONE_SYMBOL_NEAR_MATCH"],
)
def test_ambiguous_section_makes_a_missing_value_unresolved(code: str) -> None:
    zone = _contract([_parameter("prohibition", "zakaz zabudowy")], ZoneContractContext(zone_codes=frozenset({code})))
    status = _status(zone, "max_building_height_m")
    assert (status.status, status.reason_code) == ("unresolved", "SECTION_UNCERTAIN")


def test_ocr_text_and_unreadable_documents_never_yield_not_stated() -> None:
    ocr = _contract([_parameter("prohibition", "zakaz zabudowy", extraction_method="ocr")])
    assert (_status(ocr, "max_storeys").status, _status(ocr, "max_storeys").reason_code) == (
        "not_checked",
        "OCR_TEXT_UNVERIFIED",
    )
    failed = _contract(
        [_parameter("prohibition", "zakaz zabudowy")], ZoneContractContext(document_codes=frozenset({"OCR_FAILED"}))
    )
    assert _status(failed, "max_storeys").reason_code == "DOCUMENT_UNREADABLE"


def test_a_zone_without_any_read_value_is_not_checked_and_a_model_value_is_no_proof_of_reading() -> None:
    empty = _contract([])
    assert {item.status for item in empty.parameter_statuses or []} == {"not_checked"}
    assert {item.reason_code for item in empty.parameter_statuses or []} == {"SECTION_NOT_READ"}
    model_only = _contract([_parameter("prohibition", "zakaz", review_status="ai_candidate")])
    assert _status(model_only, "max_storeys").reason_code == "SECTION_NOT_READ"
    general_only = _contract([_parameter("prohibition", "zakaz", scope_kind="general_clause")])
    assert _status(general_only, "max_storeys").reason_code == "SECTION_NOT_READ"


def test_absent_document_gives_not_checked_with_the_given_reason_and_force_review() -> None:
    zone = _contract(
        [], ZoneContractContext(absent_reason="DOCUMENT_UNAVAILABLE", force_manual_review=True)
    )
    assert {(item.status, item.reason_code, item.manual_review_required) for item in zone.parameter_statuses or []} == {
        ("not_checked", "DOCUMENT_UNAVAILABLE", True)
    }


def test_on_drawing_is_never_derived_from_quotes_in_the_mapping_layer_without_the_parsers_reference_check() -> None:
    zone = _contract([_parameter("primary_use", "zabudowa", source_text="zgodnie z rysunkiem planu")])
    assert "on_drawing" not in {item.status for item in zone.parameter_statuses or []}


def test_non_catalog_numeric_parameters_get_a_status_and_descriptive_ones_do_not() -> None:
    zone = _contract([_parameter("parking_minimum", 2.0), _parameter("permission", "dopuszcza się usługi")])
    names = [item.parameter for item in zone.parameter_statuses or []]
    assert names == [*CATALOG_PARAMETERS, "parking_minimum"]
    assert [item.kind for item in zone.descriptive_provisions or []] == ["permission"]


def test_parse_context_groups_zone_and_document_warnings() -> None:
    def warning(code: str, symbol: str | None) -> MpzpParserWarning:
        return MpzpParserWarning(stage="segment_document", code=code, message=code, zone_symbol=symbol, severity="warning")

    context = parse_context(
        [warning("ZONE_NOT_IN_DOCUMENT", "A"), warning("OCR_FAILED", None), warning("ZONE_SYMBOL_NOT_DISCOVERED", "UNKNOWN")]
    )
    assert context.by_zone == {"A": frozenset({"ZONE_NOT_IN_DOCUMENT"})}
    assert context.document == {"OCR_FAILED", "ZONE_SYMBOL_NOT_DISCOVERED"}
    assert isinstance(context, ParseContext)


# --- zgodność wsteczna ------------------------------------------------------------------------------


def test_zone_mapped_without_the_contract_serializes_exactly_as_before() -> None:
    parser_zone = ParserZone(zone_symbol="MN", parameters=[_parameter("max_storeys", 2)])
    mapped, _ = map_parser_zone_to_analyze_response(parser_zone, 1000.0, SOURCE)
    dumped = mapped.model_dump(mode="json")
    assert not {"contract_version", "parameter_statuses", "descriptive_provisions"} & set(dumped)
    with_contract = attach_zone_contract(mapped, parser_zone, ZoneContractContext()).model_dump(mode="json")
    assert {key: value for key, value in with_contract.items() if key in dumped} == dumped
    assert with_contract["contract_version"] == "1.0"
    json.dumps(with_contract)  # serializowalne; zapis snapshotu strefy to ``model_dump(mode="json")``
    assert ApiZone.model_validate(with_contract).parameter_statuses == mapped.model_copy(
        update={"parameter_statuses": attach_zone_contract(mapped, parser_zone, ZoneContractContext()).parameter_statuses}
    ).parameter_statuses
