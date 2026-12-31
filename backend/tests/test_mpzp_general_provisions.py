"""Przepisy ogólne planu (parser 3.17): tylko zapisy dla całego planu, osobno od parametrów stref.

Wszystkie teksty są syntetyczne.
"""

from __future__ import annotations

import asyncio
import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.modules.reporting.domain import mpzp_texts as mt
from app.schemas.analyze import MpzpActGeneralProvisions
from app.schemas.mpzp import MpzpParseResult
from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_zones import DocumentEvidenceContext, general_provisions_group
from app.services.persistence import mpzp_general_provisions_from_snapshot
from app.services.mpzp_parser_extract import TextExtractionResult
from app.services.report_sections.mpzp import _mpzp_general_provisions_context

PLAN_WIDE = """§ 1. Plan obejmuje obszar wsi.
§ 2. Ustala się następujące zasady parkowania:
1) co najmniej 2 miejsca parkingowe na 1 lokal mieszkalny;
2) co najmniej 3 miejsca parkingowe na 100 m2 powierzchni użytkowej usług.
§ 3. Dla terenu 1MN ustala się maksymalną wysokość zabudowy 9 m.
"""


def _parse(text: str, mode: str = "v3", symbols: tuple[str, ...] = ("1MN",)) -> MpzpParseResult:
    blob = DocumentBlob(
        content=b"%PDF",
        media_type="application/pdf",
        filename="a.pdf",
        source_metadata=SourceMetadata(source_name="MPZP_BIP", source_url="https://example.invalid/a.pdf",
                                       confidence=0.9, manual_review_required=False),
    )
    extraction = AsyncMock(return_value=TextExtractionResult(pages=[text]))
    with patch("app.services.mpzp_parser.extract_document_text", new=extraction):
        return asyncio.run(parse_mpzp_document(blob, list(symbols), mode=mode))


def _found(text: str) -> list[tuple[str, float, str | None]]:
    return [(item.kind, item.value, item.basis) for item in _parse(text).general_provisions]


def test_plan_wide_parking_norms_keep_their_use_quote_and_place() -> None:
    result = _parse(PLAN_WIDE)

    assert [(item.value, item.bound, item.basis) for item in result.general_provisions] == [
        (2.0, "min", "na 1 lokal mieszkalny"),
        (3.0, "min", "na 100 m2 powierzchni użytkowej usług"),
    ]
    first = result.general_provisions[0]
    assert first.page_number == 1 and first.section_ref and first.section_ref.startswith("§ 2")
    assert "2 miejsca parkingowe na 1 lokal mieszkalny" in first.quote
    assert PLAN_WIDE[first.char_start : first.char_end].strip().endswith(first.quote.split()[-1])
    assert first.document_sha256 == hashlib.sha256(b"%PDF").hexdigest() and first.parser_version == "mpzp-parser/3.20-det+scope.11"
    assert first.manual_review_required is True


def test_items_do_not_become_zone_parameters_and_legacy_returns_an_empty_list() -> None:
    blocks = _parse(PLAN_WIDE)
    legacy = _parse(PLAN_WIDE, mode="legacy")

    assert legacy.general_provisions == []
    assert not any("parking" in p.name for zone in blocks.zones for p in zone.parameters)


def test_provisions_are_found_without_any_requested_symbol() -> None:
    assert len(_parse(PLAN_WIDE, symbols=()).general_provisions) == 2


@pytest.mark.parametrize(
    "text",
    [
        # lista stref w zdaniu
        "§ 2. Dla terenów 1MN, 2MN ustala się co najmniej 2 miejsca parkingowe na 1 lokal mieszkalny.\n",
        # sekcja strefy
        "§ 5. Dla terenu oznaczonego symbolem 1MN ustala się:\n"
        "1) co najmniej 2 miejsca parkingowe na 1 lokal mieszkalny.\n",
        # zdanie nadrzędne ograniczające do obszaru
        "§ 2. W obszarze zabudowy śródmiejskiej ustala się:\n"
        "1) co najmniej 2 miejsca parkingowe na 1 lokal mieszkalny.\n",
        # brak podstawy wskaźnika: goła liczba nie obowiązuje „wszystkiego”
        "§ 2. Ustala się następujące zasady parkowania:\n1) co najmniej 2 miejsca parkingowe.\n",
    ],
)
def test_limited_or_unclear_provisions_are_left_out(text: str) -> None:
    assert _found(text) == []


def test_repeated_provision_is_reported_once() -> None:
    rule = "§ 2. Ustala się co najmniej 2 miejsca parkingowe na 1 lokal mieszkalny.\n"

    assert len(_found(rule + rule)) == 1


def test_dash_after_a_reference_is_not_a_range() -> None:
    result = _parse(
        "§ 2. Ustala się minimalną liczbę miejsc do parkowania:\n"
        "1) budynki mieszkalne - 1 miejsce na 1 mieszkanie;\n"
        "2) usługi inne niż wymienione w pkt 1 – 20 miejsc na 1000 m2 powierzchni użytkowej;\n"
        "3) biura 5-10 miejsc na 100 zatrudnionych.\n"
    )

    assert [(item.value, item.upper_value) for item in result.general_provisions] == [(1.0, None), (20.0, None), (5.0, 10.0)]


def test_group_round_trips_through_the_stored_snapshot() -> None:
    group = general_provisions_group(
        _parse(PLAN_WIDE),
        DocumentEvidenceContext(document_version_id=7),
        act_identifier="akt",
        document_url="https://example.test/uchwala.pdf",
    )

    assert group is not None and group.provisions[0].document_version_id == 7
    assert mpzp_general_provisions_from_snapshot([group.model_dump(mode="json")]) == [group]
    assert mpzp_general_provisions_from_snapshot(None) == []
    assert general_provisions_group(_parse(PLAN_WIDE, mode="legacy"), DocumentEvidenceContext(), act_identifier="akt") is None


def test_report_value_texts() -> None:
    group = general_provisions_group(_parse(PLAN_WIDE), DocumentEvidenceContext(), act_identifier="akt")

    assert isinstance(group, MpzpActGeneralProvisions)
    assert mt.general_provision_value(group.provisions[0]) == "co najmniej 2 miejsca/lokal"


def _kinds(text: str) -> list[tuple[float, str | None, str]]:
    return [(item.value, item.parking_for, item.unit) for item in _parse(text).general_provisions]


@pytest.mark.parametrize(
    ("lead", "item", "expected"),
    [
        ("liczbę miejsc do parkowania samochodów osobowych", "2 miejsca na 1 lokal mieszkalny", "car"),
        ("liczbę stanowisk postojowych dla rowerów", "2 miejsca na 1 lokal mieszkalny", "bicycle"),
        ("liczbę miejsc do parkowania", "2 miejsca dla rowerów na 1 lokal mieszkalny", "bicycle"),
        ("liczbę miejsc do parkowania", "2 stanowiska rowerowe na 1 lokal mieszkalny", "bicycle"),
        ("liczbę miejsc dla pojazdów zaopatrzonych w kartę parkingową", "2 miejsca na 100 miejsc", "parking_card"),
        ("liczbę miejsc dla pojazdów samochodowych z kartą parkingową", "2 miejsca na 100 miejsc", "parking_card"),
        ("liczbę miejsc dla samochodów", "2 miejsca dla pojazdów zaopatrzonych w kartę parkingową na 100 miejsc", "parking_card"),
        # tekst nie mówi, czego dotyczy
        ("liczbę miejsc do parkowania", "2 miejsca na 1 lokal mieszkalny", "not_stated"),
        ("liczbę miejsc postojowych, w tym dla pojazdów z kartą parkingową", "2 miejsca na 1 lokal mieszkalny", "not_stated"),
        ("liczbę miejsc do parkowania", "salony samochodowe – 2 miejsca na 100 m2", "not_stated"),
        # słowo o innym pojeździe albo dwa rodzaje naraz odbierają pewność
        ("liczbę miejsc do parkowania samochodów i rowerów", "2 miejsca na 1 lokal mieszkalny", "not_stated"),
        ("liczbę miejsc do parkowania samochodów oraz rowerów", "2 miejsca na 1 lokal mieszkalny", "not_stated"),
        ("liczbę miejsc do parkowania samochodów", "2 miejsca na 100 łóżek dla autobusów", "not_stated"),
        # pozycja rozstrzyga przed zdaniem nadrzędnym; „w tym” nie zmienia rodzaju
        ("liczbę miejsc do parkowania samochodów", "2 miejsca na 1 lokal, w tym dla pojazdów z kartą parkingową", "car"),
        ("liczbę miejsc do parkowania samochodów", "warsztaty samochodowe – 2 miejsca na 100 m2", "car"),
    ],
)
def test_parking_item_says_what_it_is_for_only_when_the_text_does(lead: str, item: str, expected: str) -> None:
    text = f"§ 2. Ustala się {lead}:\n1) {item};\n"

    assert [entry[1] for entry in _kinds(text)] == [expected]


def test_norms_for_different_vehicles_are_not_merged() -> None:
    text = (
        "§ 2. Ustala się liczbę miejsc do parkowania:\n"
        "1) dla samochodów:\n"
        "a) 1 miejsce na 1 mieszkanie;\n"
        "2) dla rowerów:\n"
        "a) 1 miejsce na 1 mieszkanie;\n"
    )

    assert _kinds(text) == [(1.0, "car", "miejsca/lokal"), (1.0, "bicycle", "miejsca/lokal")]


def test_a_later_norm_of_the_same_sentence_does_not_lend_its_vehicle() -> None:
    text = "§ 2. Ustala się 2 miejsca na 1 lokal mieszkalny oraz 1 miejsce dla rowerów na 5 mieszkań.\n"

    assert [(value, vehicle) for value, vehicle, _ in _kinds(text)] == [(2.0, "not_stated")]


@pytest.mark.parametrize(
    ("item", "value", "unit", "basis"),
    [
        ("2 miejsca dla każdego mieszkania", 2.0, "miejsca/lokal", "dla każdego mieszkania"),
        ("2 miejsca postojowe dla każdego lokalu mieszkalnego", 2.0, "miejsca/lokal", "dla każdego lokalu mieszkalnego"),
        ("dwa miejsca dla każdego budynku mieszkalnego", 2.0, "miejsca/budynek", "dla każdego budynku mieszkalnego"),
        ("1 stanowisko na każdy lokal", 1.0, "miejsca/lokal", "na każdy lokal"),
        ("po 2 miejsca postojowe na mieszkanie", 2.0, "miejsca/lokal", "na mieszkanie"),
        ("1 miejsce postojowe /1 mieszkanie", 1.0, "miejsca/lokal", "/1 mieszkanie"),
        ("1 miejsce parkingowe /50 m2 powierzchni użytkowej", 1.0, "miejsca/50 m2", "/50 m2 powierzchni użytkowej"),
        ("1 stanowisko postojowe - na każde 200 m2 powierzchni usług", 1.0, "miejsca/200 m2", "na każde 200 m2 powierzchni usług"),
        ("2 stanowiska (w tym miejsce garażowe) na działkę", 2.0, "miejsca/działkę", "na działkę"),
        ("1 miejsce przypadające na jeden budynek mieszkalny", 1.0, "miejsca/budynek", "na jeden budynek mieszkalny"),
        ("5 miejsc na100 użytkowników", 5.0, "miejsca/100 użytkowników", "na100 użytkowników"),
    ],
)
def test_other_wordings_of_a_parking_norm_are_read(item: str, value: float, unit: str, basis: str) -> None:
    result = _parse(f"§ 2. Ustala się następujące zasady parkowania:\n1) {item};\n").general_provisions

    assert [(entry.value, entry.unit, entry.basis) for entry in result] == [(value, unit, basis)]
    assert result[0].applies_to is None


def test_norms_with_a_remark_in_brackets_are_read() -> None:
    lines = (
        "§ 2. Ustala się wskaźniki parkowania:\n"
        "a) kina: 1 miejsce na 4 widzów (miejsc siedzących),\n"
        "b) muzea: 1 miejsce na 5 odwiedzających (jednocześnie),\n"
        "c) hotele: 1 miejsce /2 pokoje;\n"
    )

    assert [entry[2] for entry in _kinds(lines)] == ["miejsca/4 widzów", "miejsca/5 odwiedzających", "miejsca/2 pokoje"]


def test_new_wording_is_read_only_as_the_first_norm_of_a_sentence() -> None:
    result = _parse(
        "§ 2. Ustala się 2 miejsca dla każdego mieszkania i 3 miejsca dla każdego budynku usług.\n"
    ).general_provisions

    assert [(item.value, item.unit) for item in result] == [(2.0, "miejsca/lokal")]


def test_count_written_without_the_place_noun_is_read() -> None:
    result = _parse(
        "§ 2. Nakazuje się zapewnienie miejsc postojowych dla funkcji usługowych: w liczbie nie mniejszej niż 1 na każde "
        "5 miejsc do parkowania samochodów.\n"
        "§ 3. Nakazuje się zapewnienie miejsc postojowych dla rowerów.\n"
    ).general_provisions

    assert [(i.value, i.bound, i.applies_to, i.basis, i.parking_for) for i in result] == [
        (1.0, "min", "dla funkcji usługowych", "na każde 5 miejsc do parkowania samochodów", "not_stated")
    ]


@pytest.mark.parametrize(
    "item",
    [
        "2 miejsca dla każdego obiektu",  # nie jest to lokal ani budynek
        "2 miejsca dla pojazdów na terenie",  # brak policzalnej podstawy
        "łącznie nie mniej niż 4 miejsca postojowe",
        "4 % liczby miejsc dla pojazdów z kartą parkingową",  # udział nie jest liczbą miejsc
    ],
)
def test_wordings_without_a_countable_basis_stay_out(item: str) -> None:
    assert _found(f"§ 2. Ustala się następujące zasady parkowania:\n1) {item};\n") == []


def test_new_wordings_keep_the_plan_wide_limits_and_do_not_reach_zones() -> None:
    limited = "§ 2. W obrębie zainwestowanych terenów ustala się:\n1) 2 miejsca postojowe dla każdego mieszkania;\n"

    assert _found(limited) == []
    assert not any("parking" in p.name for zone in _parse("§ 2. Dla terenu 1MN ustala się 2 miejsca dla każdego mieszkania.\n").zones for p in zone.parameters)


def test_snapshot_stored_before_the_field_still_loads_with_no_vehicle() -> None:
    stored = [{"act_identifier": "akt", "provisions": [{
        "kind": "parking", "value": 2.0, "bound": "min", "unit": "miejsca/lokal", "quote": "2 miejsca na 1 lokal",
        "parser_version": "mpzp-parser/3.17-det+scope.8",
    }]}]

    group = mpzp_general_provisions_from_snapshot(stored)

    assert group[0].provisions[0].parking_for is None
    assert mt.general_provision_label(group[0].provisions[0]) == "Miejsca parkingowe"


def test_report_label_names_the_vehicle() -> None:
    group = general_provisions_group(_parse(PLAN_WIDE), DocumentEvidenceContext(), act_identifier="akt")
    assert group is not None

    assert mt.general_provision_label(group.provisions[0]) == "Miejsca parkingowe — rodzaj pojazdu nie podany w przepisie"


def test_report_table_splits_sections_by_vehicle() -> None:
    text = (
        "§ 2. Ustala się liczbę miejsc do parkowania:\n"
        "1) 1 miejsce dla samochodów na 1 mieszkanie;\n"
        "2) 1 miejsce dla rowerów na 1 mieszkanie;\n"
    )
    group = general_provisions_group(_parse(text), DocumentEvidenceContext(), act_identifier="akt")

    context = _mpzp_general_provisions_context(SimpleNamespace(mpzp_general_provisions=[group]))

    assert [section["label"] for section in context["acts"][0]["sections"]] == [
        "Miejsca parkingowe — samochody",
        "Miejsca parkingowe — rowery",
    ]
