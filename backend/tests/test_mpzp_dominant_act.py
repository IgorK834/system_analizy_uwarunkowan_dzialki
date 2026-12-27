"""Tekst aktu dominującego przy aktach w rozłącznych częściach działki (reguła ``mpzp-dominant-act/1.0``, ADR-036).

Geometrie są syntetyczne: działka 100 × 100 m, akty to prostokąty. Żadne żądanie nie opuszcza procesu.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from shapely import box

from app.modules.planning.domain.mpzp_acts import (
    MPZP_ACT_REPEAL_PARTIAL,
    ActAmendment,
    MpzpActRecord,
    RejectedAct,
    apply_precedence,
    intersect_act_with_parcel,
)
from app.schemas.analyze import AnalyzeResponse
from app.schemas.mpzp import MpzpParseResult
from app.schemas.mpzp import MpzpZoneResult as ParsedZone
from app.services import analysis_orchestrator as orchestrator
from app.services import mpzp_acts as service
from app.services.completeness import build_completeness
from app.services.mpzp_document_candidate import DocumentCandidate, select_document_candidate
from app.services.mpzp_zones import DocumentEvidenceContext, cap_fallback_zone
from app.shared.labels import category
from app.shared.mpzp_status_text import MPZP_RU_IN_FORCE_UNCONFIRMED
from tests.test_completeness import _base
from tests.test_mpzp_acts_service import AS_OF, _kimpzp_act

CODE = "MPZP_DOMINANT_ACT_PARTIAL_COVERAGE"
PARCEL = box(0, 0, 100, 100)


def _act(number: str, west: float, east: float, **kwargs: Any) -> MpzpActRecord:
    """Akt obejmujący pas działki od ``west`` do ``east`` procent szerokości."""
    accepted = intersect_act_with_parcel(PARCEL, box(west, 0, east, 100)).accepted
    assert accepted is not None
    url = f"https://example.gov.pl/{number.replace('/', '_')}.pdf"
    base: dict[str, Any] = {
        "act_identifier": None,
        "title": f"Plan {number}",
        "resolution_number": number,
        "resolution_number_basis": "document_number",
        "effective_from": date(2010, 1, 1),
        "effective_to": None,
        "legal_status": "binding",
        "raw_status": None,
        "document_url": url,
        "document_kind": "adopting",
        "legend_url": None,
        "drawing_url": None,
        "sources": ("mpzp_ru",),
        "intersection": accepted,
        "ru_document_url": url,
        "document_channel": "mpzp_ru",
    }
    base.update(kwargs)
    return MpzpActRecord(**base)


def _with_symbols(record: MpzpActRecord, *symbols: str) -> MpzpActRecord:
    return replace(
        record,
        sources=("kimpzp", "mpzp_ru"),
        kimpzp=_kimpzp_act(record.resolution_number or "X/1/2000", zone_symbols=symbols),
    )


def _resolution(records: list[MpzpActRecord], **kwargs: Any) -> service.MpzpActsResolution:
    resolved = apply_precedence(records)
    base: dict[str, Any] = {
        "records": tuple(resolved),
        "rejected": (),
        "channels": (service.ChannelOutcome("mpzp_ru", "available", (), len(resolved)),),
        "sources": {},
        "agreement": "none",
        "warnings": (),
        "as_of": AS_OF,
    }
    base.update(kwargs)
    return service.MpzpActsResolution(**base)


def _candidate(records: list[MpzpActRecord], **kwargs: Any) -> DocumentCandidate:
    return select_document_candidate(_resolution(records, **kwargs))


def _assert_not_selected(candidate: DocumentCandidate) -> None:
    assert candidate.act is None and candidate.url is None and candidate.chain.dominant is None
    assert CODE not in candidate.reason_codes and CODE not in [item.code for item in candidate.warnings()]
    assert service.document_selection_model(candidate).dominant_act is None


# --- wybór ----------------------------------------------------------------------------------------------------------


def test_98_to_2_reads_the_dominant_act_and_says_what_it_does_not_cover() -> None:
    candidate = _candidate([_with_symbols(_act("A/1/2009", 0, 98), "MU9.9"), _act("B/2/2011", 98, 100)])
    assert candidate.ready and candidate.url == "https://example.gov.pl/A_1_2009.pdf"
    assert candidate.symbols == ("MU9.9",) and candidate.plan_id == "A/1/2009"
    # Łańcuch nadal mówi prawdę: akty obejmują różne części działki.
    assert candidate.chain.outcome == "complementary_parts" and CODE in candidate.reason_codes
    assert {item.label: item.is_text_act for item in candidate.chain.acts} == {"A/1/2009": True, "B/2/2011": False}

    selection = service.document_selection_model(candidate)
    assert selection.dominant_act is not None
    dominant = selection.dominant_act
    assert (dominant.rule_version, dominant.threshold_pct) == ("mpzp-dominant-act/1.0", 95.0)
    assert (dominant.act, dominant.share_pct, dominant.remaining_pct) == ("A/1/2009", 98.0, 2.0)
    assert [(item.act, item.share_pct) for item in dominant.other_acts] == [("B/2/2011", 2.0)]
    for expected in ("A/1/2009 (98,00% działki)", "Nie dotyczą pozostałych 2,00% działki", "B/2/2011 (2,00% działki)"):
        assert expected in dominant.message
    assert [(item.code, item.message) for item in candidate.warnings()] == [(CODE, dominant.message)]
    assert CODE in category("reason")


@pytest.mark.parametrize(("share", "selected"), [(95.0, True), (94.99, False), (50.0, False)])
def test_threshold_is_inclusive(share: float, selected: bool) -> None:
    candidate = _candidate([_act("A/1/2009", 0, share), _act("B/2/2011", share, 100)])
    if selected:
        assert candidate.act is not None and candidate.act.resolution_number == "A/1/2009"
    else:
        _assert_not_selected(candidate)
        assert candidate.outcome == "complementary_parts"


def test_three_acts_list_both_others() -> None:
    candidate = _candidate([_act("A/1/2009", 0, 96), _act("B/2/2011", 96, 98), _act("C/3/2012", 98, 100)])
    dominant = candidate.chain.dominant
    assert dominant is not None and (dominant.label, dominant.remaining_pct) == ("A/1/2009", 4.0)
    assert {item.label for item in dominant.other_acts} == {"B/2/2011", "C/3/2012"}
    assert "B/2/2011 (2,00% działki)" in dominant.message and "C/3/2012 (2,00% działki)" in dominant.message


def test_partial_repeal_with_known_scope_keeps_the_rest_of_the_older_act_dominant() -> None:
    """Kształt z Legnicy: nowszy akt uchyla starszy tylko w swoich granicach, a starszy ma prawie całą działkę."""
    older = _with_symbols(
        _act("XLI/366/09", 0, 100, repeals=(ActAmendment(resolution_number="XV/151/11", source="mpzp_ru"),)), "MU9.9"
    )
    newer = _act("XV/151/11", 98.26, 100, effective_from=date(2012, 1, 1))
    candidate = _candidate([older, newer])
    assert candidate.ready and candidate.plan_id == "XLI/366/09" and candidate.symbols == ("MU9.9",)
    assert candidate.act is not None and MPZP_ACT_REPEAL_PARTIAL in candidate.act.reason_codes
    assert candidate.act.manual_review_required is True
    dominant = candidate.chain.dominant
    assert dominant is not None and (dominant.share_pct, dominant.remaining_pct) == (98.26, 1.74)
    assert "nie odpowiada żadnemu aktowi" not in dominant.message


def test_unmatched_repeal_document_of_the_dominant_act_is_named_in_the_reservation() -> None:
    older = _act("A/1/2009", 0, 98, repeals=(ActAmendment(resolution_number="Z/9/2021", source="mpzp_ru"),))
    candidate = _candidate([older, _act("B/2/2011", 98, 100)])
    assert candidate.chain.dominant is not None
    assert "nie odpowiada żadnemu aktowi na działce" in candidate.chain.dominant.message


# --- blokady ---------------------------------------------------------------------------------------------------------


def test_overlapping_acts_are_not_resolved_by_share() -> None:
    candidate = _candidate([_act("A/1/2009", 0, 100), _act("B/2/2011", 98, 100)])
    assert candidate.outcome == "chain_unresolved"
    _assert_not_selected(candidate)


def test_unresolved_pair_beside_a_dominant_act_blocks_the_rule() -> None:
    candidate = _candidate([_act("A/1/2009", 0, 96), _act("B/2/2011", 96, 99), _act("C/3/2012", 98, 100)])
    assert candidate.outcome == "chain_unresolved"
    _assert_not_selected(candidate)


def test_act_without_geometry_blocks_the_rule() -> None:
    unknown = _act("B/2/2011", 98, 100, intersection=None, sources=("kimpzp",))
    candidate = _candidate([_act("A/1/2009", 0, 98), unknown])
    _assert_not_selected(candidate)


@pytest.mark.parametrize(("status", "blocks"), [("binding", True), ("unknown", True), ("not_binding", False)])
def test_ru_act_with_unusable_boundary_blocks_the_rule(status: str, blocks: bool) -> None:
    rejected = RejectedAct("PL.X/1", "Plan", status, "geometry_unusable", None, 0.0)  # type: ignore[arg-type]
    candidate = _candidate([_act("A/1/2009", 0, 98), _act("B/2/2011", 98, 100)], rejected=(rejected,))
    if blocks:
        _assert_not_selected(candidate)
    else:
        assert candidate.act is not None


@pytest.mark.parametrize("how", ["resolution_flag", "act_code"])
def test_ru_failure_blocks_the_rule(how: str) -> None:
    records = [_act("A/1/2009", 0, 98), _act("B/2/2011", 98, 100)]
    if how == "act_code":
        records[1] = replace(records[1], reason_codes=(MPZP_RU_IN_FORCE_UNCONFIRMED,))
        _assert_not_selected(_candidate(records))
    else:
        _assert_not_selected(_candidate(records, in_force_unconfirmed=True))


def test_unknown_legal_status_of_the_sliver_blocks_the_rule() -> None:
    _assert_not_selected(_candidate([_act("A/1/2009", 0, 98), _act("B/2/2011", 98, 100, legal_status="unknown")]))


def test_unknown_repeal_scope_blocks_the_rule() -> None:
    repealed = _act("A/1/2009", 0, 98, repeals=(ActAmendment(resolution_number="B/2/2011", source="mpzp_ru"),))
    unknown = _act("B/2/2011", 98, 100, intersection=None)
    _assert_not_selected(_candidate([repealed, unknown]))


def test_local_vector_zones_keep_their_own_acts() -> None:
    records = [_act("A/1/2009", 0, 98), _act("B/2/2011", 98, 100)]
    _assert_not_selected(_candidate(records, has_local_zones=True))


def test_point_symbol_of_the_other_act_is_not_used() -> None:
    records = [_act("A/1/2009", 0, 98), _with_symbols(_act("B/2/2011", 98, 100), "KD")]
    resolution = _resolution(records, kimpzp_zone_symbols=("KD",))
    candidate = select_document_candidate(resolution)
    assert candidate.act is not None and candidate.act.resolution_number == "A/1/2009"
    assert candidate.symbols == () and candidate.outcome == "document_without_symbol"
    # Zastrzeżenie jest także wtedy, gdy strefy nie odczytano.
    assert CODE in [item.code for item in candidate.warnings()]


# --- odbiorcy wyniku -------------------------------------------------------------------------------------------------


def _ready_candidate() -> DocumentCandidate:
    return _candidate([_with_symbols(_act("A/1/2009", 0, 98), "MN"), _act("B/2/2011", 98, 100)])


def _response() -> AnalyzeResponse:
    """Odpowiedź ze strefą z dokumentu (bez udziału) i wyborem aktu dominującego."""
    base = _base()
    resolution = _resolution([_with_symbols(_act("A/1/2009", 0, 98), "MN"), _act("B/2/2011", 98, 100)])
    zones = [
        zone.model_copy(
            update={"assignment_method": "document_candidate", "intersection_pct": None,
                    "intersection_area_sqm": None, "is_dominant": False}
        )
        for zone in base.mpzp_zones[:1]
    ]
    return base.model_copy(
        update={
            "mpzp_zones": zones,
            "mpzp_status": service.build_mpzp_status(resolution, has_zones=False, manual_zone_required=False),
            "mpzp_acts": service.acts_to_contract(resolution),
        }
    )


def _message() -> str:
    dominant = _ready_candidate().chain.dominant
    assert dominant is not None
    return dominant.message


def test_orchestrator_zone_has_no_share_and_is_not_dominant() -> None:
    parsed = MpzpParseResult(status="complete", zones=[ParsedZone(zone_symbol="MN", parameters=[])])
    source = _base().mpzp_zones[0].source
    fake = AsyncMock(return_value=(parsed, source, DocumentEvidenceContext(), []))
    with patch("app.services.analysis_orchestrator._parse_document_with_audit", new=fake):
        zones, warnings, _sources, _status = asyncio.run(
            orchestrator._analyze_mpzp_best_effort(None, 10_000.0, "TEST", None, candidate=_ready_candidate())  # type: ignore[arg-type]
        )
    assert fake.await_args is not None and fake.await_args.args == ("https://example.gov.pl/A_1_2009.pdf", ["MN"])
    (zone,) = zones
    assert zone.intersection_pct is None and zone.intersection_area_sqm is None and zone.is_dominant is False
    capped = cap_fallback_zone(zone, assignment_method="document_candidate")
    assert capped.manual_review_required is True and capped.intersection_pct is None
    assert [item.message for item in warnings if item.code == CODE] == [_message()]


def test_report_summary_findings_pdf_html_and_batch_csv_carry_the_reservation() -> None:
    from app.services.batch_export import SUMMARY_COLUMNS, _summary_row
    from app.services.report import _build_report_context, _render_report_html
    from app.services.report_sections.findings import _mpzp_finding
    from app.services.report_summary import _mpzp_outcome

    response, message = _response(), _message()
    assert message in str(_mpzp_outcome(response).unknown)
    assert message in _mpzp_finding(response)[0]

    html = _render_report_html(_build_report_context(response, None))
    assert 'data-note="mpzp-dominant-act"' in html and 'data-note="document-selection-dominant"' in html
    assert "Akt, którego tekst odczytano (tylko część działki)" in html
    assert "Akt z tekstem właściwym" not in html

    item = SimpleNamespace(
        index=0, ref=None, parcel_identifier="X", status="succeeded", error=None, analysis_id=1, sections={}
    )

    def cell(value: AnalyzeResponse) -> str:
        return _summary_row(item, value, None)[SUMMARY_COLUMNS.index("mpzp_zones")]  # type: ignore[arg-type]

    assert message in cell(response)
    assert cell(response.model_copy(update={"mpzp_zones": []})).startswith("brak stref (")


def test_monitoring_projection_keeps_the_reservation_only_when_present() -> None:
    from app.modules.watch.domain.projection import _mpzp

    assert _mpzp(_response().model_dump(mode="json"))["data"]["dominant_act"]["act"] == "A/1/2009"
    single = _resolution([_act("A/1/2009", 0, 100)])
    status = service.build_mpzp_status(single, has_zones=False, manual_zone_required=False)
    plain = _response().model_copy(update={"mpzp_status": status})
    assert "dominant_act" not in _mpzp(plain.model_dump(mode="json"))["data"]


def test_completeness_rules_are_unchanged_but_the_read_zone_counts_as_checked() -> None:
    """Świadomy skutek do decyzji właściciela: przed regułą sekcja MPZP była brakiem (brak stref), po regule strefa z
    dokumentu jest ``checked`` — według dotychczasowych reguł kompletności, więc sama może domknąć ``complete``."""
    response = _response()
    after = build_completeness(response)
    before = build_completeness(response.model_copy(update={"mpzp_zones": []}))
    row_after = next(item for item in after.sections if item.section == "mpzp")
    row_before = next(item for item in before.sections if item.section == "mpzp")
    assert (row_before.state, row_after.state, row_after.basis) == ("missing", "checked", "document_candidate")
    assert after.complete and not before.complete
    assert "Do weryfikacji ręcznej: MPZP" in after.headline
