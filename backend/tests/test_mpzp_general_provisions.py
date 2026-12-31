"""Przepisy ogólne planu (parser 3.17): tylko zapisy dla całego planu, osobno od parametrów stref.

Wszystkie teksty są syntetyczne.
"""

from __future__ import annotations

import asyncio
import hashlib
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
    assert first.document_sha256 == hashlib.sha256(b"%PDF").hexdigest() and first.parser_version == "mpzp-parser/3.17-det+scope.8"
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
