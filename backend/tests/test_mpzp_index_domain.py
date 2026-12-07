"""MP-06 (ADR-037): reguły czyste indeksu aktów — odcisk wersji, unieważnienie, status przeglądu, polityka publikacji."""

from __future__ import annotations

from datetime import date

import pytest

from app.modules.planning.domain import mpzp_index as index
from app.modules.planning.domain.mpzp_index import ActIndexSpec, AmendingDocument, PublicationPolicy
from app.services.mpzp_index import teryt_from_parcel_identifier

A1 = AmendingDocument("LIV/100/2022", date(2022, 5, 1))
A2 = AmendingDocument("XX/7/2024", None)


def test_fingerprint_ignores_amendment_order_and_changes_with_every_input() -> None:
    base = index.version_fingerprint("a" * 64, [A1, A2], "p/1")
    assert base == index.version_fingerprint("a" * 64, [A2, A1], "p/1")
    assert base != index.version_fingerprint("b" * 64, [A1, A2], "p/1")
    assert base != index.version_fingerprint("a" * 64, [A1], "p/1")
    assert base != index.version_fingerprint("a" * 64, [A1, A2], "p/2")


def _decide(**overrides: object) -> index.ReindexDecision:
    arguments: dict[str, object] = dict(
        active_document_sha256="a" * 64,
        active_amendments=[A1],
        active_parser_version="p/1",
        observed_document_sha256="a" * 64,
        observed_amendments=[A1],
        parser_version="p/1",
    )
    arguments.update(overrides)
    return index.decide_reindex(**arguments)  # type: ignore[arg-type]


def test_same_hash_amendments_and_parser_means_no_new_version() -> None:
    assert _decide() == index.ReindexDecision("unchanged")


def test_changed_document_hash_invalidates_and_wins_over_other_signals() -> None:
    decision = _decide(observed_document_sha256="b" * 64, observed_amendments=[A1, A2], parser_version="p/2")
    assert decision == index.ReindexDecision("new_version", index.REASON_DOCUMENT_CHANGED)


def test_new_amending_document_invalidates() -> None:
    assert _decide(observed_amendments=[A1, A2]) == index.ReindexDecision("new_version", index.REASON_AMENDMENT_ADDED)


def test_new_parser_version_is_a_new_version_without_a_legal_reason() -> None:
    assert _decide(parser_version="p/2") == index.ReindexDecision("new_version", index.REASON_PARSER_CHANGED)


def test_first_sight_of_an_act_is_new_act_and_invalidated_act_gets_a_new_version() -> None:
    assert _decide(active_document_sha256=None, active_amendments=None, active_parser_version=None, has_version=False).action == "new_act"
    assert _decide(active_document_sha256=None, active_amendments=None, active_parser_version=None).action == "new_version"


@pytest.mark.parametrize(
    ("parameter", "status", "flags"),
    [
        ({"confidence_band": "high"}, "auto", ()),
        ({"confidence_band": None}, "auto", ()),
        ({"value_kind": "conflict"}, "needs_review", ("conflict",)),
        ({"confidence_band": "low"}, "needs_review", ("low_confidence",)),
        ({"extraction_method": "ocr"}, "needs_review", ("scanned",)),
        ({"scope_kind": "fallback"}, "needs_review", ("scope_fallback",)),
        ({"review_status": "ai_candidate"}, "needs_review", ("ai_candidate",)),
        ({"confidence_band": "low", "extraction_method": "ocr"}, "needs_review", ("low_confidence", "scanned")),
        ({"manual_review_required": True, "confidence_band": "medium"}, "auto", ()),
    ],
)
def test_initial_review_status_sends_only_contested_values_to_the_queue(parameter: dict, status: str, flags: tuple) -> None:
    assert index.initial_review_status(parameter) == (status, flags)


def test_review_requires_a_reason_and_valid_transition() -> None:
    with pytest.raises(index.ReviewError, match="uzasadnienia"):
        index.decide_review("approve", current_status="needs_review", reason=" ", original_value=9.0)
    with pytest.raises(index.ReviewError, match="ponownie"):
        index.decide_review("approve", current_status="rejected", reason="zgodne", original_value=9.0)
    assert index.decide_review("approve", current_status="auto", reason="zgodne z cytatem", original_value=9.0).to_status == "reviewed"
    assert index.decide_review("reject", current_status="auto", reason="cudza sekcja", original_value=9.0).to_status == "rejected"
    assert index.decide_review("reopen", current_status="rejected", reason="błędna decyzja", original_value=9.0).to_status == "needs_review"


def test_correction_keeps_the_type_of_the_reading() -> None:
    decision = index.decide_review(
        "correct", current_status="needs_review", reason="OCR: 6 zamiast 8", original_value=6.0,
        correction={"normalized_value": 8, "unit": "m", "evil": "x"},
    )
    assert decision.to_status == "reviewed" and decision.correction == {"normalized_value": 8, "unit": "m"}
    for bad in ({}, {"normalized_value": "osiem"}, {"normalized_value": True}, {"normalized_value": None}):
        with pytest.raises(index.ReviewError):
            index.decide_review("correct", current_status="needs_review", reason="x y z", original_value=6.0, correction=bad)
    with pytest.raises(index.ReviewError):
        index.decide_review("correct", current_status="needs_review", reason="x y z", original_value="usługi", correction={"normalized_value": 3})
    with pytest.raises(index.ReviewError):
        index.decide_review("correct", current_status="needs_review", reason="x y z", original_value="usługi", correction={"normalized_value": " "})


def test_publication_policy_and_labels() -> None:
    default = PublicationPolicy()
    assert [default.is_published(s) for s in index.REVIEW_STATUSES] == [True, True, True, True, False]
    strict = PublicationPolicy(show_needs_review=False)
    assert [strict.is_published(s) for s in index.REVIEW_STATUSES] == [True, True, False, True, False]
    assert index.review_label("auto") == "odczyt automatyczny" == index.review_label("auto_agreed")
    assert index.review_label("needs_review") == "wymaga przeglądu"
    assert index.review_label("reviewed") == "przeglądnięte"
    assert index.review_label("rejected") is None


def test_spec_round_trips_through_json() -> None:
    spec = ActIndexSpec(
        act_key="mpzp-document:https://x/y.pdf",
        document_url="https://x/y.pdf",
        teryt="1261059",
        title="Plan",
        ru_dates={"effective_from": "2024-01-01"},
        amending_documents=(A1, A2),
        symbols_hint=("MN", "U"),
    )
    assert ActIndexSpec.from_json(spec.as_json()) == spec


def test_teryt_comes_from_the_parcel_identifier() -> None:
    assert teryt_from_parcel_identifier("126105_9.0001.49/2") == "1261059"
    assert teryt_from_parcel_identifier("246101_1.0056.155/3") == "2461011"
    assert teryt_from_parcel_identifier("manual") is None
