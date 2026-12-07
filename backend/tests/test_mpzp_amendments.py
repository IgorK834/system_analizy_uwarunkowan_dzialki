"""Teksty uchwał zmieniających w indeksie offline (MP-18): zakres zmian, nowe brzmienie, przegląd przy niepewności."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import text

from app.modules.planning.domain.amendment_scope import paragraph_zones, parse_amendment
from app.modules.planning.domain.mpzp_index import (
    FLAG_AMENDED_ZONE,
    FLAG_AMENDMENT_SCOPE_UNRESOLVED,
    FLAG_AMENDMENT_TEXT_UNAVAILABLE,
    FLAG_FROM_AMENDMENT,
    ActIndexSpec,
    AmendingDocument,
    initial_review_status,
)
from app.schemas import mpzp as mpzp_schemas
from app.services.mpzp_index_amendments import (
    AMENDMENT_SCOPE_UNRESOLVED,
    AMENDMENT_TEXT_UNAVAILABLE,
    AMENDMENTS_READ,
    AmendmentRead,
    AmendmentReport,
    apply_amendments,
)

BASE = """§ 1. Przepisy ogólne dla całego planu.
§ 5. Ustalenia ogólne: dachy strome o nachyleniu od 30° do 45°.
§ 12. Dla terenu oznaczonego symbolem 1MN ustala się: 1) maksymalna wysokość zabudowy: 9 m; 2) maksymalna powierzchnia zabudowy: 30%.
§ 13. Dla terenu 2MN ustala się maksymalną wysokość zabudowy 10 m.
"""
SYMBOLS = ["1MN", "2MN"]


def _param(name: str, value: float, unit: str = "m") -> mpzp_schemas.MpzpParameter:
    return mpzp_schemas.MpzpParameter(name=name, normalized_value=value, unit=unit, raw_value=str(value), source_text="x",
                                      page_number=1, confidence=0.9, manual_review_required=False)


def _result() -> mpzp_schemas.MpzpParseResult:
    return mpzp_schemas.MpzpParseResult(zones=[
        mpzp_schemas.MpzpZoneResult(zone_symbol="1MN", parameters=[
            _param("max_building_height_m", 9.0), _param("max_building_coverage_percent", 30.0, "%")]),
        mpzp_schemas.MpzpZoneResult(zone_symbol="2MN", parameters=[_param("max_building_height_m", 10.0)]),
    ], status="complete")


def _report(*texts: str | None) -> AmendmentReport:
    reads = []
    for index, body in enumerate(texts, start=1):
        document = AmendingDocument(f"XX/{index}/25", date(2025, 1, index), f"https://bip.test/zmiana{index}.pdf")
        if body is None:
            reads.append(AmendmentRead(document, "fetch_failed"))
        else:
            reads.append(AmendmentRead(document, "read", "a" * 64, parse_amendment(body, BASE, SYMBOLS)))
    return AmendmentReport(reads)


def _zone(result: mpzp_schemas.MpzpParseResult, symbol: str) -> mpzp_schemas.MpzpZoneResult:
    return next(zone for zone in result.zones if zone.zone_symbol == symbol)


def test_paragraph_zones_mark_general_provisions_with_no_symbol() -> None:
    assert paragraph_zones(BASE, SYMBOLS) == {"1": (), "5": (), "12": ("1MN",), "13": ("2MN",)}


def test_new_wording_of_a_zone_paragraph_replaces_the_value_and_goes_to_review() -> None:
    amendment = "§ 1. W uchwale wprowadza się zmiany: 1) w § 12 pkt 1 otrzymuje brzmienie: „1) maksymalna wysokość zabudowy: 11 m;”."
    result, records = apply_amendments(_result(), _report(amendment))
    one = _zone(result, "1MN")
    heights = [p for p in one.parameters if p.name == "max_building_height_m"]
    assert [(p.normalized_value, p.extraction_strategy) for p in heights] == [(11.0, "amendment_new_wording")]
    assert FLAG_FROM_AMENDMENT in heights[0].normalization_flags and heights[0].manual_review_required
    coverage = next(p for p in one.parameters if p.name == "max_building_coverage_percent")
    assert FLAG_AMENDED_ZONE in coverage.normalization_flags and coverage.manual_review_required  # tekst bazowy, strefa zmieniona
    # strefa spoza zakresu zmian: bez flag i bez przeglądu
    two = _zone(result, "2MN")
    assert two.parameters[0].normalization_flags == [] and not two.parameters[0].manual_review_required
    assert records["1MN"]["amended"] and records["1MN"]["documents"][0]["changes"][0]["address"] == "§ 12 pkt 1"
    assert records["2MN"] == {"amended": False, "documents": []}
    assert [w.code for w in result.warnings] == [AMENDMENTS_READ]
    assert initial_review_status(heights[0].model_dump(mode="json"))[0] == "needs_review"
    assert initial_review_status(two.parameters[0].model_dump(mode="json"))[0] == "auto"


def test_change_of_a_general_paragraph_touches_every_zone() -> None:
    result, records = apply_amendments(_result(), _report("1) w § 5 uchyla się zdanie drugie;"))
    for zone in result.zones:
        assert all(FLAG_AMENDED_ZONE in p.normalization_flags and p.manual_review_required for p in zone.parameters)
    assert all(record["amended"] for record in records.values())


@pytest.mark.parametrize(
    ("body", "flag", "code"),
    [
        ("1) w § 40 dodaje się ust. 3.", FLAG_AMENDMENT_SCOPE_UNRESOLVED, AMENDMENT_SCOPE_UNRESOLVED),
        ("Uchwała porządkowa bez instrukcji i bez symboli stref.", FLAG_AMENDMENT_SCOPE_UNRESOLVED, AMENDMENT_SCOPE_UNRESOLVED),
        (None, FLAG_AMENDMENT_TEXT_UNAVAILABLE, AMENDMENT_TEXT_UNAVAILABLE),
    ],
)
def test_unassignable_or_unavailable_amendment_sends_every_value_to_review(body: str | None, flag: str, code: str) -> None:
    result, _records = apply_amendments(_result(), _report(body))
    for zone in result.zones:
        assert all(flag in p.normalization_flags and p.manual_review_required for p in zone.parameters)
    assert code in [w.code for w in result.warnings] and AMENDMENTS_READ not in [w.code for w in result.warnings]


def test_amendment_written_as_a_plan_for_part_of_the_area_marks_the_mentioned_zones() -> None:
    body = "§ 1. Uchwala się zmianę planu w granicach terenu 2MN. § 2. Dla terenu 2MN ustala się wysokość zabudowy do 12 m."
    result, records = apply_amendments(_result(), _report(body))
    assert records["2MN"]["amended"] and not records["1MN"]["amended"]
    assert FLAG_AMENDED_ZONE in _zone(result, "2MN").parameters[0].normalization_flags


def test_without_amendments_nothing_changes() -> None:
    base = _result()
    assert apply_amendments(base, AmendmentReport()) == (base, {})


def test_amending_document_url_round_trips_but_does_not_change_the_fingerprint() -> None:
    from app.modules.planning.domain.mpzp_index import amendments_fingerprint

    with_url = AmendingDocument("XX/1/25", date(2025, 1, 1), "https://bip.test/z.pdf")
    spec = ActIndexSpec(act_key="k", document_url="https://bip.test/p.pdf", amending_documents=(with_url,))
    assert ActIndexSpec.from_json(spec.as_json()).amending_documents == (with_url,)
    assert amendments_fingerprint([with_url]) == amendments_fingerprint([AmendingDocument("XX/1/25", date(2025, 1, 1))])


@pytest.mark.integration
def test_index_act_reads_the_amendment_text_and_stores_the_zone_marker() -> None:
    from app.db.session import SessionLocal
    from app.modules.planning.infrastructure.mpzp_index_repository import PostgresMpzpIndexRepository
    from app.services import mpzp_index
    from tests.mpzp_index_support import FrozenSource, frozen_extraction

    key = f"mp18-{uuid.uuid4().hex[:8]}"
    slug = "czarny_bor_lxxxi_420_2024"
    source = FrozenSource()
    amendment_url = f"https://frozen.test/{key}-zmiana.pdf"
    amendment = "§ 1. W uchwale wprowadza się zmiany: 1) w § 14 ust. 2 pkt 1 otrzymuje brzmienie: „1) maksymalna wysokość zabudowy – 11,00 m;”."
    source.register(amendment_url, slug, edit=lambda _pages: [amendment])
    spec = ActIndexSpec(
        act_key=key, document_url=f"https://frozen.test/{key}.pdf", teryt="0221042",
        amending_documents=(AmendingDocument("LXXXV/1/2025", date(2025, 3, 1), amendment_url),),
    )
    source.register(spec.document_url, slug)
    try:
        with SessionLocal() as db, frozen_extraction():
            outcome = asyncio.run(mpzp_index.index_act(db, spec, fetcher=source.fetch, now=datetime(2026, 12, 6, tzinfo=timezone.utc)))
            assert outcome.action in {"new_act", "new_version"} and amendment_url in source.fetches
            repo = PostgresMpzpIndexRepository(db)
            zones = {zone.zone_symbol: zone for zone in repo.zones(outcome.version_id)}
            marker = zones["1MN"].zone_payload["amendment"]
            assert marker["amended"] and marker["documents"][0]["identifier"] == "LXXXV/1/2025"
            heights = [v for v in zones["1MN"].values if v.parameter_name == "max_building_height_m"]
            assert [v.payload["normalized_value"] for v in heights] == [11.0]
            assert all(v.review_status == "needs_review" for v in zones["1MN"].values)
            version = repo.active_version(key)
            assert any(item["code"] == AMENDMENTS_READ for item in version.parse_warnings)
    finally:
        with SessionLocal() as db:
            db.execute(text("DELETE FROM mpzp_index_acts WHERE act_key = :k"), {"k": key})
            db.commit()


def test_analysis_drops_the_may_be_amended_warning_only_when_the_index_read_all_amendments() -> None:
    from app.schemas.source import WarningMessage
    from app.services.analysis_orchestrator import _without_amendment_warning_when_applied

    amended = WarningMessage(code="MPZP_ACT_TEXT_MAY_BE_AMENDED", message="m", severity="warning", source_name="mpzp")
    applied = WarningMessage(code="MPZP_INDEX_AMENDMENTS_APPLIED", message="a", severity="info", source_name="mpzp")
    assert _without_amendment_warning_when_applied([amended]) == [amended]
    assert _without_amendment_warning_when_applied([amended, applied]) == [applied]
