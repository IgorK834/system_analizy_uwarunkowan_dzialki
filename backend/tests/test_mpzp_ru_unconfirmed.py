"""Awaria Rejestru Urbanistycznego: akt i strefy MPZP zostają w wyniku, ale nie jako potwierdzone (zgłoszenie #359).

Bez odpowiedzi RU nie da się sprawdzić, czy plan nie został uchylony lub zastąpiony, więc API, macierz aktów i raport
PDF muszą to mówić przy stanie, akcie i strefach. Odpowiedź RU bez aktu dla działki (pokrycie RU jest częściowe) nie
jest awarią. Wszystkie dane są syntetyczne (prostokąt zamiast działki, fikcyjne numery uchwał).
"""

from __future__ import annotations

import asyncio

import pytest
from bs4 import BeautifulSoup
from shapely import box

from app.modules.planning.application.ports import RuActsResponse, RuRelatedResponse
from app.modules.reporting.domain import mpzp_texts as mt
from app.schemas.analyze import AnalyzeResponse
from app.services import mpzp_acts as service
from app.shared.mpzp_status_text import (
    MPZP_RU_IN_FORCE_UNCONFIRMED,
    MPZP_RU_UNCONFIRMED_WARNING,
    MPZP_STATUS_LABELS,
    MPZP_STATUS_MESSAGES,
)
from tests.report_map_reference import load_fixture
from tests.test_mpzp_acts_service import AS_OF, _discovery, _FakeSource, _kimpzp_act
from tests.test_report_mpzp_origin import _flat, _soup

PARCEL = box(500000.0, 500000.0, 500050.0, 500040.0)


def _resolution(response: RuActsResponse, *numbers: str) -> service.MpzpActsResolution:
    source = _FakeSource(response, RuRelatedResponse(documents={}, drawings={}))
    ru = asyncio.run(service.fetch_ru_channel(PARCEL, source=source, as_of=AS_OF))
    acts = [_kimpzp_act(number, zone_symbols=["1MN"]) for number in numbers]
    discovery = _discovery(acts, status="available" if acts else "no_match")
    return service.resolve_mpzp_acts(discovery, ru, as_of=AS_OF)


FAILED = RuActsResponse(acts=(), complete=False, error_code="MPZP_RU_TRANSPORT_ERROR", error_message="x")
PARTIAL = RuActsResponse(acts=(), complete=False, issues=("MPZP_RU_PARTIAL_RESPONSE",))
EMPTY = RuActsResponse(acts=(), complete=True)


@pytest.mark.parametrize("response", [FAILED, PARTIAL], ids=["failed", "partial"])
@pytest.mark.parametrize("has_zones", [False, True], ids=["acts", "zones"])
def test_unread_ru_never_presents_the_act_or_zones_as_confirmed(response: RuActsResponse, has_zones: bool) -> None:
    resolution = _resolution(response, "I/1/2001")

    (act,) = service.acts_to_contract(resolution)
    assert act.resolution_number == "I/1/2001"  # nic nie znika
    assert act.precedence == "applies" and act.legal_status == "binding"  # reguła pierwszeństwa bez zmian
    assert MPZP_RU_IN_FORCE_UNCONFIRMED in act.reason_codes and act.manual_review_required

    state = service.build_mpzp_status(resolution, has_zones=has_zones, manual_zone_required=False)
    assert state.status == "available"
    assert MPZP_RU_IN_FORCE_UNCONFIRMED in state.reason_codes
    assert state.label == "Wskazano akt MPZP — obowiązywanie niepotwierdzone"
    assert state.message == MPZP_RU_UNCONFIRMED_WARNING
    selection = state.document_selection
    assert selection is not None and selection.zone_symbols == ["1MN"]
    assert MPZP_RU_IN_FORCE_UNCONFIRMED in selection.reason_codes

    (warning,) = [w for w in resolution.warnings if w.code == MPZP_RU_IN_FORCE_UNCONFIRMED]
    assert warning.message == MPZP_RU_UNCONFIRMED_WARNING and warning.severity == "warning"


def test_two_unresolved_acts_keep_the_ambiguity_and_add_the_reservation() -> None:
    state = service.build_mpzp_status(
        _resolution(FAILED, "I/1/2001", "II/2/2002"), has_zones=False, manual_zone_required=False
    )
    assert state.status == "ambiguous"
    assert state.message == f"{MPZP_STATUS_MESSAGES['ambiguous']} {MPZP_RU_UNCONFIRMED_WARNING}"


def test_vector_zones_without_any_act_are_not_confirmed_either() -> None:
    state = service.build_mpzp_status(_resolution(FAILED), has_zones=True, manual_zone_required=False)
    assert MPZP_RU_IN_FORCE_UNCONFIRMED in state.reason_codes and state.message == MPZP_RU_UNCONFIRMED_WARNING


def test_ru_answering_without_an_act_changes_nothing() -> None:
    resolution = _resolution(EMPTY, "I/1/2001")

    (act,) = service.acts_to_contract(resolution)
    assert MPZP_RU_IN_FORCE_UNCONFIRMED not in act.reason_codes
    state = service.build_mpzp_status(resolution, has_zones=False, manual_zone_required=False)
    assert MPZP_RU_IN_FORCE_UNCONFIRMED not in state.reason_codes
    assert (state.label, state.message) == (MPZP_STATUS_LABELS["available"], MPZP_STATUS_MESSAGES["available"])
    assert [w.code for w in resolution.warnings] == []


def _report_response(response: RuActsResponse) -> AnalyzeResponse:
    base, _ = load_fixture("multizone")
    resolution = _resolution(response, "I/1/2001")
    return base.model_copy(
        update={
            "mpzp_acts": service.acts_to_contract(resolution),
            "mpzp_status": service.build_mpzp_status(resolution, has_zones=True, manual_zone_required=False),
            "warnings": [*base.warnings, *resolution.warnings],
        }
    )


def test_report_qualifies_zones_acts_and_document_selection_when_ru_failed() -> None:
    soup: BeautifulSoup = _soup(_report_response(FAILED))
    text = _flat(soup)

    zones_note = soup.select_one('[data-note="mpzp-unconfirmed"]')
    assert zones_note is not None and mt.UNCONFIRMED_NOTE in _flat(zones_note)
    assert MPZP_RU_UNCONFIRMED_WARNING in text
    act = soup.select_one('tr[data-row="mpzp-act"]')
    assert act is not None and mt.UNCONFIRMED_PRECEDENCE_LABEL in _flat(act)
    assert "obowiązuje na działce" not in _flat(act)
    selection = soup.select_one('[data-mpzp-document-selection="ready"]')
    assert selection is not None and selection["data-tone"] == "warn"
    assert mt.UNCONFIRMED_READY_MESSAGE in _flat(selection)
    assert mt.OUTCOME_MESSAGES["ready"] not in text and "tekst właściwy" not in text
    step = soup.select_one('[data-row="mpzp-chain-step"]')
    assert step is not None and mt.UNCONFIRMED_STEP_STATE_LABEL in _flat(step)
    assert "obowiązuje na dzień analizy" not in _flat(step)


def test_report_without_ru_failure_has_no_reservation() -> None:
    text = _flat(_soup(_report_response(EMPTY)))
    assert "niepotwierdz" not in text and mt.OUTCOME_MESSAGES["ready"] in text


def test_report_summary_and_findings_carry_the_reservation() -> None:
    from app.services.report_sections.findings import _mpzp_finding
    from app.services.report_summary import _mpzp_outcome

    failed, answered = _report_response(FAILED), _report_response(EMPTY)
    assert _mpzp_outcome(failed).unknown == mt.UNCONFIRMED_NOTE
    assert mt.UNCONFIRMED_NOTE in _mpzp_finding(failed)[0]
    assert _mpzp_outcome(answered).unknown is None
    assert mt.UNCONFIRMED_NOTE not in _mpzp_finding(answered)[0]
    without_zones = failed.model_copy(update={"mpzp_zones": []})
    assert str(_mpzp_outcome(without_zones).unknown).startswith(mt.UNCONFIRMED_NOTE)


def test_batch_summary_csv_marks_the_zone_symbols() -> None:
    from types import SimpleNamespace

    from app.services.batch_export import SUMMARY_COLUMNS, _summary_row

    item = SimpleNamespace(
        index=0, ref=None, parcel_identifier="X", status="succeeded", error=None, analysis_id=1, sections={}
    )

    def cell(response: AnalyzeResponse) -> str:
        return _summary_row(item, response, None)[SUMMARY_COLUMNS.index("mpzp_zones")]  # type: ignore[arg-type]

    answered = cell(_report_response(EMPTY))
    assert "niepotwierdz" not in answered
    assert cell(_report_response(FAILED)) == f"{answered} (obowiązywanie niepotwierdzone)"
