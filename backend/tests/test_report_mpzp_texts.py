"""Teksty MPZP w raporcie PDF są dosłownie tymi, które pokazuje interfejs (``frontend/lib/mpzp*.ts``)."""

from __future__ import annotations

import re

import pytest

from app.core.labels import load_labels
from app.modules.reporting.domain import mpzp_texts as mt
from app.services.mpzp_contract import STATUS_LABELS
from tests.repo_structure import find_repo_root

FRONTEND = find_repo_root() / "frontend"


def _source(*names: str) -> str:
    paths = [FRONTEND / name for name in names]
    if not all(path.is_file() for path in paths):
        pytest.skip("źródła frontendu niedostępne w tym środowisku")
    return re.sub(r"\s+", " ", " ".join(path.read_text("utf-8") for path in paths))


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _assert_all_in(texts: list[str], source: str) -> None:
    missing = [text for text in texts if _squash(text) not in source]
    assert missing == []


def _assert_reasons_from_shared_dictionary(notes: dict[str, str], frontend_module: str) -> None:
    """Powody są w słowniku (#386): PDF czyta go, a moduł frontendu nie trzyma własnych kopii tekstów."""
    reasons = load_labels().category("reason")
    assert notes and all(reasons[code] == text for code, text in notes.items())
    source = _source(frontend_module)
    assert 'label("reason"' in source
    assert not any(_squash(text) in source for text in notes.values())


def test_chain_texts_match_the_interface() -> None:
    source = _source("lib/mpzpChain.ts", "components/MpzpDocumentSelectionCard.tsx")
    texts = [
        *mt.CHANNEL_LABELS.values(),
        *mt.OUTCOME_LABELS.values(),
        *mt.OUTCOME_MESSAGES.values(),
        *mt.STEP_ROLE_LABELS.values(),
        *mt.STEP_STATE_LABELS.values(),
        mt.AMENDED_TEXT_NOTE,
        mt.NO_DOCUMENT_URL,
        mt.NO_TEXT_ACT,
        mt.SYMBOLS_UNKNOWN,
        mt.DOCUMENT_URL_WITHOUT_CHANNEL,
    ]
    _assert_all_in(texts, source)
    assert set(mt.OUTCOME_LABELS) == set(mt.OUTCOME_MESSAGES)
    _assert_reasons_from_shared_dictionary(mt.REASON_CODE_NOTES, "lib/mpzpChain.ts")


def test_index_ref_and_reference_texts_match_the_interface() -> None:
    source = _source("lib/mpzpIndexRef.ts", "lib/mpzpReference.ts")
    texts = [
        *mt.REVIEW_LABELS.values(),
        *mt.REVIEW_EXPLANATIONS.values(),
        *mt.REFERENCE_ROLE_TEXT.values(),
        mt.REFERENCES_NOT_FOLLOWED_HINT,
        "z wyjątku",
        "zakres wg",
        "strona nieustalona",
    ]
    _assert_all_in(texts, source)
    _assert_reasons_from_shared_dictionary(mt.REASON_HINTS, "lib/mpzpReference.ts")


def test_status_and_parameter_labels_match_the_interface() -> None:
    source = _source("lib/mpzpContract.ts")
    _assert_all_in([*STATUS_LABELS.values()], source)
    # Nazwy parametrów pochodzą ze wspólnego słownika (AU-302): interfejs czyta ten sam plik JSON.
    assert dict(mt.PARAMETER_LABELS) == dict(load_labels().category("parameter"))
    assert "labels.pl.json" in _source("lib/labels.ts")


def test_reference_mark_and_review_label_rules() -> None:
    class Hop:
        def __init__(self, address: str | None) -> None:
            self.address = address

    class Trace:
        def __init__(self, role: str, *addresses: str | None) -> None:
            self.role, self.hops = role, [Hop(address) for address in addresses]

    assert mt.reference_mark(Trace("value_at_target", "§ 5", "§ 11 ust. 2")) == "z § 11 ust. 2"
    assert mt.reference_mark(Trace("value_at_target", None)) == "z odwołania"
    assert mt.reference_mark(Trace("scope_of_value", "pkt 3")) == "zakres wg pkt 3"
    assert mt.reference_mark(Trace("exception", None)) == "z wyjątku"
    assert mt.review_label("needs_review", "  ") == "wymaga przeglądu"
    assert mt.review_label("auto", "etykieta z API") == "etykieta z API"
    assert mt.step_state_label("repeal", "in_force") == "obowiązuje na dzień analizy"


def test_general_provision_texts_match_the_interface() -> None:
    source = _source("lib/mpzpGeneralProvisions.ts")
    _assert_all_in(
        [
            mt.GENERAL_PROVISIONS_HEADING,
            mt.GENERAL_PROVISIONS_NOTE,
            mt.GENERAL_PROVISIONS_INCOMPLETE,
            mt.GENERAL_PROVISION_BOUNDARY_NOTE,
            *mt.GENERAL_PROVISION_KIND_LABELS.values(),
            *mt.PARKING_FOR_LABELS.values(),
        ],
        source,
    )
