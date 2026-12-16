"""RU jako podstawowy kanał adresu tekstu aktu, łańcuch aktów i rozróżnienie „gmina nie zasiliła RU” od „brak planu” (MP-05).

Przypadki rzeczywiste używają zamrożonych odpowiedzi KIMPZP (``source_contracts/kimpzp``) i RU
(``source_contracts/ru_mpzp_acts``) przez prawdziwy adapter; układy, których żywe usługi nie dały (dokument uchylający,
rozłączne części działki, uchwała o przystąpieniu jako jedyny dokument), są konstrukcjami pochodnymi opisanymi w
nazwach testów. Żadne żądanie nie opuszcza procesu.
"""

from __future__ import annotations

import asyncio
import json
import socket
from dataclasses import replace
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from shapely import box

from app.modules.planning.domain.mpzp_act_chain import (
    MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS,
    MPZP_ACT_CHAIN_NO_ACT,
    MPZP_ACT_CHAIN_RESOLVED,
    MPZP_ACT_CHAIN_UNRESOLVED,
    MPZP_ACT_TEXT_MAY_BE_AMENDED,
    build_act_chain,
)
from app.modules.planning.domain.mpzp_acts import (
    ActAmendment,
    ActIntersection,
    MpzpActRecord,
    apply_precedence,
    kimpzp_candidates,
    merge_channels,
)
from app.schemas.analyze import MpzpStatus
from app.services import analysis_orchestrator as orchestrator
from app.services import mpzp_acts as service
from app.services.mpzp_document_candidate import select_document_candidate
from tests.ru_mpzp_fixtures import BIELSKO, DYGOWO_EMPTY, GORA_KALWARIA, KRAKOW_DRAFT, WARSZAWA_EMPTY
from tests.test_mpzp_acts_service import (
    AS_OF,
    _discovery,
    _kimpzp_act,
    _ru_bielsko,
    _run,
    _status,
)

BIELSKO_RU_TEXT = "https://brm.bielsko-biala.pl/wp-content/uploads/2021/01/006_uchwala.pdf"
BIELSKO_AMENDMENT = "XLIV/1038/2022"


def _bielsko_with_kimpzp(**kwargs: Any) -> service.MpzpActsResolution:
    ru = asyncio.run(_ru_bielsko())
    act = _kimpzp_act("LIII/749/1998", valid_from=date(1998, 4, 1), **kwargs)
    return service.resolve_mpzp_acts(_discovery([act]), ru, as_of=AS_OF)


# --- kolejność kanałów adresu --------------------------------------------------------------------------------------


def test_ru_text_link_wins_over_kimpzp_and_the_channel_is_recorded() -> None:
    resolution = _bielsko_with_kimpzp(
        text_url="https://bip.example.gov.pl/inny-adres.pdf", zone_symbols=("12MN",)
    )
    candidate = select_document_candidate(resolution)
    assert candidate.ready and candidate.gate_code is None
    assert candidate.url == BIELSKO_RU_TEXT and candidate.url_channel == "mpzp_ru"
    # RU nie podaje symbolu strefy — pochodzi z KIMPZP, i tak jest zapisany
    assert candidate.symbols == ("12MN",) and candidate.symbols_channel == "kimpzp"
    assert candidate.plan_id == "LIII/749/1998" and candidate.act is not None
    assert candidate.act.sources == ("kimpzp", "mpzp_ru")
    (record,) = resolution.records
    assert record.document_url == BIELSKO_RU_TEXT and record.document_channel == "mpzp_ru"
    assert record.kimpzp_document_url == "https://bip.example.gov.pl/inny-adres.pdf"


def test_kimpzp_address_is_used_when_ru_has_the_act_without_a_link() -> None:
    ru = asyncio.run(_ru_bielsko())
    without_link = replace(
        ru.records[0], document_url=None, ru_document_url=None, document_kind=None, document_channel=None
    )
    ru = replace(ru, records=(without_link,))
    act = _kimpzp_act("LIII/749/1998", text_url="https://bip.example.gov.pl/uchwala.pdf", zone_symbols=("12MN",))
    candidate = select_document_candidate(service.resolve_mpzp_acts(_discovery([act]), ru, as_of=AS_OF))
    assert candidate.ready
    assert candidate.url == "https://bip.example.gov.pl/uchwala.pdf" and candidate.url_channel == "kimpzp"


def test_commencement_resolution_is_never_the_text_address() -> None:
    ru = asyncio.run(_ru_bielsko())
    commencement = replace(ru.records[0], document_kind="commencement")
    # sam dokument o przystąpieniu: nie jest tekstem planu
    alone = service.resolve_mpzp_acts(None, replace(ru, records=(commencement,)), as_of=AS_OF)
    candidate = select_document_candidate(alone)
    assert candidate.outcome == "no_document" and candidate.url is None
    assert candidate.gate_code == "MPZP_DOCUMENT_OR_SYMBOL_MISSING"
    # z adresem z KIMPZP wygrywa KIMPZP
    act = _kimpzp_act("LIII/749/1998", text_url="https://bip.example.gov.pl/uchwala.pdf", zone_symbols=("1MN",))
    both = select_document_candidate(
        service.resolve_mpzp_acts(_discovery([act]), replace(ru, records=(commencement,)), as_of=AS_OF)
    )
    assert both.url == "https://bip.example.gov.pl/uchwala.pdf" and both.url_channel == "kimpzp"


def test_general_ru_document_is_used_last_and_flagged() -> None:
    ru = asyncio.run(_ru_bielsko())
    general = replace(ru.records[0], document_kind="other")
    merged = merge_channels([general], kimpzp_candidates([_kimpzp_act("LIII/749/1998", text_url=None)], AS_OF))
    assert merged[0].document_url == BIELSKO_RU_TEXT and merged[0].document_channel == "mpzp_ru"
    assert "MPZP_ACT_DOCUMENT_KIND_OTHER" in merged[0].reason_codes


def test_kimpzp_only_act_keeps_the_kimpzp_channel_and_is_marked_as_missing_in_ru() -> None:
    discovery, _ru, resolution = _run(GORA_KALWARIA, "gora_kalwaria_141801_4.0701.23_8.html")
    iv = next(item for item in resolution.records if item.resolution_number == "IV/30/2024")
    assert iv.document_channel == "kimpzp" and iv.ru_document_url is None
    # gmina nie zasiliła RU tym aktem (albo RU jest niepełny), ale plan istnieje — to nie jest „brak planu”
    assert "MPZP_ACT_NOT_IN_RU" in iv.reason_codes


# --- symbol strefy ---------------------------------------------------------------------------------------------------


def test_document_without_symbol_returns_the_document_with_an_explicit_reason() -> None:
    discovery, ru, resolution = _run(BIELSKO, "bielsko_biala_246101_1.0056.155_3.html")
    assert discovery.status == "unavailable"
    candidate = select_document_candidate(resolution)
    assert candidate.outcome == "document_without_symbol" and not candidate.ready
    assert candidate.url == BIELSKO_RU_TEXT and candidate.url_channel == "mpzp_ru"
    assert candidate.symbols == () and candidate.symbols_channel is None
    assert candidate.gate_code == "MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL"
    (warning, *rest) = candidate.warnings()
    assert warning.code == "MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL" and "symbolu strefy" in warning.message
    # zmiany planu obowiązujące na dzień analizy są jawne: tekst bazowy może być zmieniony
    assert [item.code for item in rest] == [MPZP_ACT_TEXT_MAY_BE_AMENDED]
    assert BIELSKO_AMENDMENT in rest[0].message


def test_orchestrator_does_not_invent_a_zone_when_the_symbol_is_missing() -> None:
    _discovery_result, _ru, resolution = _run(BIELSKO, "bielsko_biala_246101_1.0056.155_3.html")
    candidate = select_document_candidate(resolution)
    fake = AsyncMock()
    with patch("app.services.analysis_orchestrator._parse_document_with_audit", new=fake):
        zones, warnings, sources, status = asyncio.run(
            orchestrator._analyze_mpzp_best_effort(None, 500.0, "TEST", None, candidate=candidate)  # type: ignore[arg-type]
        )
    fake.assert_not_awaited()
    assert zones == [] and sources == [] and status is None
    assert [item.code for item in warnings] == ["MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL", MPZP_ACT_TEXT_MAY_BE_AMENDED]


def test_orchestrator_parses_the_ru_document_with_kimpzp_symbols() -> None:
    resolution = _bielsko_with_kimpzp(zone_symbols=("12MN",))
    candidate = select_document_candidate(resolution)
    fake = AsyncMock(return_value=(None, None, None, []))
    with patch("app.services.analysis_orchestrator._parse_document_with_audit", new=fake):
        _zones, warnings, _sources, _status_value = asyncio.run(
            orchestrator._analyze_mpzp_best_effort(None, 500.0, "TEST", None, candidate=candidate)  # type: ignore[arg-type]
        )
    args = fake.await_args
    assert args is not None and args.args == (BIELSKO_RU_TEXT, ["12MN"])
    assert [item.code for item in warnings] == [MPZP_ACT_TEXT_MAY_BE_AMENDED]


def test_discovery_follows_the_candidate_only_when_an_act_was_chosen() -> None:
    discovery = _discovery([_kimpzp_act("IV/30/2024", zone_symbols=("1MN",))])
    ru = asyncio.run(_ru_bielsko())
    resolution = service.resolve_mpzp_acts(discovery, ru, as_of=AS_OF)
    # KIMPZP wskazuje inny akt niż RU: brak rozstrzygnięcia, odkrycie bez zmian
    candidate = select_document_candidate(resolution)
    assert candidate.outcome == "chain_unresolved"
    assert orchestrator._discovery_with_candidate(discovery, candidate) is discovery
    # po wyborze aktu odkrycie niesie jego adres i symbole
    chosen = select_document_candidate(_bielsko_with_kimpzp(zone_symbols=("12MN",)))
    updated = orchestrator._discovery_with_candidate(discovery, chosen)
    assert updated is not None
    assert updated.uchwala_url == BIELSKO_RU_TEXT and updated.candidate_zone_symbols == ["12MN"]
    assert orchestrator._discovery_with_candidate(None, chosen) is None


# --- kilka aktów: łańcuch albo jawny powód -----------------------------------------------------------------------


def test_two_binding_acts_without_a_decisive_signal_give_a_list_with_a_code() -> None:
    _discovery_result, _ru, resolution = _run(GORA_KALWARIA, "gora_kalwaria_141801_4.0701.23_8.html")
    candidate = select_document_candidate(resolution)
    assert candidate.outcome == "chain_unresolved" and candidate.gate_code == MPZP_ACT_CHAIN_UNRESOLVED
    assert candidate.act is None and candidate.url is None
    assert candidate.chain.outcome == "unresolved" and candidate.chain.selected is None
    assert [item.label for item in candidate.chain.acts] == ["IV/30/2024", "576/XLVII/2010"]
    assert candidate.message is not None and "IV/30/2024" in candidate.message and "576/XLVII/2010" in candidate.message
    assert "późniejsza data nie rozstrzyga" in candidate.message
    (warning,) = candidate.warnings()
    assert warning.code == MPZP_ACT_CHAIN_UNRESOLVED
    assert all(item.text_document_url for item in candidate.chain.acts) and not any(
        item.is_text_act for item in candidate.chain.acts
    )


def _record(number: str, *, geometry: Any = None, **kwargs: Any) -> MpzpActRecord:
    intersection = ActIntersection(round(geometry.area, 2), 50.0, geometry) if geometry is not None else None
    base: dict[str, Any] = {
        "act_identifier": None,
        "title": f"Plan {number}",
        "resolution_number": number,
        "resolution_number_basis": "document_number",
        "effective_from": date(2010, 1, 1),
        "effective_to": None,
        "legal_status": "binding",
        "raw_status": None,
        "document_url": f"https://example.gov.pl/{number.replace('/', '_')}.pdf",
        "document_kind": "adopting",
        "legend_url": None,
        "drawing_url": None,
        "sources": ("mpzp_ru",),
        "intersection": intersection,
        "ru_document_url": f"https://example.gov.pl/{number.replace('/', '_')}.pdf",
        "document_channel": "mpzp_ru",
    }
    base.update(kwargs)
    return MpzpActRecord(**base)


def _resolution(records: list[MpzpActRecord]) -> service.MpzpActsResolution:
    resolved = apply_precedence(records)
    return service.MpzpActsResolution(
        records=tuple(resolved),
        rejected=(),
        channels=(service.ChannelOutcome("mpzp_ru", "available", (), len(resolved)),),
        sources={},
        agreement="none",
        warnings=(),
        as_of=AS_OF,
    )


def test_repeal_document_naming_another_binding_act_resolves_the_chain_explicitly() -> None:
    area = box(0, 0, 10, 10)
    old = _record(
        "A/1/2010",
        geometry=area,
        repeals=(ActAmendment(resolution_number="B/2/2020", effective_from=date(2020, 5, 1), source="mpzp_ru"),),
    )
    new = _record("B/2/2020", geometry=area, effective_from=date(2020, 5, 1))
    resolution = _resolution([old, new])
    by_number = {item.resolution_number: item for item in resolution.records}
    assert by_number["A/1/2010"].precedence == "superseded"
    assert "MPZP_ACT_SUPERSEDED_BY_REPEAL" in by_number["A/1/2010"].reason_codes
    assert by_number["B/2/2020"].precedence == "applies"
    assert resolution.selected is not None and resolution.selected.resolution_number == "B/2/2020"
    candidate = select_document_candidate(resolution)
    assert candidate.chain.outcome == "resolved_by_repeal" and candidate.chain.reason_code == MPZP_ACT_CHAIN_RESOLVED
    assert candidate.act is not None and candidate.act.resolution_number == "B/2/2020"
    assert candidate.url == "https://example.gov.pl/B_2_2020.pdf" and candidate.url_channel == "mpzp_ru"
    labels = {item.label: item for item in candidate.chain.acts}
    assert labels["B/2/2020"].is_text_act and not labels["A/1/2010"].is_text_act
    repeal_step = next(step for step in labels["A/1/2010"].steps if step.role == "repeal")
    assert repeal_step.resolution_number == "B/2/2020" and repeal_step.state == "in_force"


def test_repeal_document_without_a_matching_binding_act_does_not_decide() -> None:
    area = box(0, 0, 10, 10)
    only = _record(
        "A/1/2010", geometry=area, repeals=(ActAmendment(resolution_number="C/9/2019", source="mpzp_ru"),)
    )
    other = _record("B/2/2020", geometry=box(5, 0, 15, 10))
    result = {item.resolution_number: item for item in apply_precedence([only, other])}
    assert {item.precedence for item in result.values()} == {"unresolved"}
    assert "MPZP_ACT_REPEAL_DOCUMENT_UNMATCHED" in result["A/1/2010"].reason_codes
    alone = apply_precedence([only])[0]
    assert alone.precedence == "applies" and alone.manual_review_required is True


def test_mutual_repeals_are_a_data_error_and_decide_nothing() -> None:
    area = box(0, 0, 10, 10)
    first = _record("A/1/2010", geometry=area, repeals=(ActAmendment(resolution_number="B/2/2020", source="mpzp_ru"),))
    second = _record("B/2/2020", geometry=area, repeals=(ActAmendment(resolution_number="A/1/2010", source="mpzp_ru"),))
    result = apply_precedence([first, second])
    assert {item.precedence for item in result} == {"unresolved"}


def test_newer_date_alone_never_selects_the_text() -> None:
    older = _record("A/1/2010", geometry=box(0, 0, 10, 10))
    newer = _record("B/2/2024", geometry=box(5, 0, 15, 10), effective_from=date(2024, 1, 1))
    candidate = select_document_candidate(_resolution([older, newer]))
    assert candidate.outcome == "chain_unresolved" and candidate.url is None


def test_acts_on_disjoint_parts_are_listed_without_choosing_one_text() -> None:
    candidate = select_document_candidate(
        _resolution([_record("A/1/2010", geometry=box(0, 0, 10, 10)), _record("B/2/2020", geometry=box(20, 0, 30, 10))])
    )
    assert candidate.outcome == "complementary_parts" and candidate.gate_code == MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS
    assert candidate.act is None and {item.label for item in candidate.chain.acts} == {"A/1/2010", "B/2/2020"}
    assert [item.code for item in candidate.warnings()] == [MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS]


def test_chain_lists_plan_amendments_and_states_for_the_analysis_date() -> None:
    amendments = (
        ActAmendment(resolution_number="Z/1/2015", effective_from=date(2015, 3, 1), source="mpzp_ru"),
        ActAmendment(resolution_number="Z/2/2030", effective_from=date(2030, 1, 1), source="mpzp_ru"),
        ActAmendment(resolution_number="Z/3/0000", effective_from=None, source="mpzp_ru"),
    )
    chain = build_act_chain(apply_precedence([_record("A/1/2010", geometry=box(0, 0, 10, 10), amendments=amendments)]), AS_OF)
    (act,) = chain.acts
    assert [(step.role, step.state) for step in act.steps] == [
        ("plan", "in_force"),
        ("amendment", "in_force"),
        ("amendment", "not_yet_in_force"),
        ("amendment", "date_unknown"),
    ]
    assert chain.as_of == AS_OF and act.is_text_act and MPZP_ACT_TEXT_MAY_BE_AMENDED in act.reason_codes
    assert MPZP_ACT_TEXT_MAY_BE_AMENDED in chain.reason_codes


def test_bielsko_chain_from_the_frozen_ru_response() -> None:
    _discovery_result, _ru, resolution = _run(BIELSKO, "bielsko_biala_246101_1.0056.155_3.html")
    chain = select_document_candidate(resolution).chain
    (act,) = chain.acts
    assert chain.outcome == "single" and act.is_text_act and act.text_channel == "mpzp_ru"
    assert [(step.role, step.resolution_number, step.state) for step in act.steps] == [
        ("plan", "LIII/749/1998", "in_force"),
        ("amendment", BIELSKO_AMENDMENT, "in_force"),
    ]


# --- brak aktu: powód zamiast pustego wyniku, gmina bez RU a brak planu -----------------------------------------


@pytest.mark.parametrize(
    ("slug", "html", "gate"),
    [
        (WARSZAWA_EMPTY, "regression/warszawa_146510_8.0502.1_3_oms_error.html", "MPZP_SOURCE_UNAVAILABLE"),
        (DYGOWO_EMPTY, "dygowo_321606_2.0029.362.html", "KIMPZP_NO_SERVICE_FOR_AREA"),
        (KRAKOW_DRAFT, "krakow_126105_9.0001.580_4.html", None),
    ],
)
def test_no_act_always_carries_a_code(slug: str, html: str, gate: str | None) -> None:
    _discovery_result, _ru, resolution = _run(slug, html)
    candidate = select_document_candidate(resolution)
    if gate is None:
        # KIMPZP wskazuje plan, którego RU nie ma w obwiedni — to nie jest brak planu
        assert candidate.act is not None and candidate.url_channel == "kimpzp"
        assert candidate.outcome in {"ready", "no_document", "document_without_symbol"}
        return
    assert candidate.outcome == "no_act" and candidate.gate_code == gate
    assert candidate.chain.reason_code == MPZP_ACT_CHAIN_NO_ACT and candidate.act is None


def test_empty_ru_does_not_prove_the_absence_of_a_plan_but_nearby_acts_prove_the_feed() -> None:
    _d, ru_empty, _r = _run(WARSZAWA_EMPTY, "regression/warszawa_146510_8.0502.1_3_oms_error.html")
    assert ru_empty.status == "no_match"
    assert "MPZP_RU_FEED_UNCONFIRMED" in ru_empty.reason_codes and "MPZP_RU_FEED_PRESENT" not in ru_empty.reason_codes
    _d, ru_nearby, _r = _run(GORA_KALWARIA, "gora_kalwaria_141801_4.0701.23_8.html")
    assert ru_nearby.status == "no_match"
    assert "MPZP_RU_FEED_PRESENT" in ru_nearby.reason_codes and "MPZP_RU_FEED_UNCONFIRMED" not in ru_nearby.reason_codes


def test_no_plan_needs_every_channel_to_answer_and_non_binding_acts_have_their_own_code() -> None:
    old = _kimpzp_act("OLD/1/2000", repealed_on=date(2020, 1, 1), legal_status="not_binding")
    resolution = service.resolve_mpzp_acts(_discovery([old]), service.RuChannelResult(queried=False), as_of=AS_OF)
    candidate = select_document_candidate(resolution)
    assert candidate.outcome == "no_act" and candidate.gate_code == "MPZP_ONLY_NON_BINDING_ACTS"
    (warning,) = candidate.warnings()
    assert warning.code == "MPZP_ONLY_NON_BINDING_ACTS" and "OLD/1/2000" in warning.message


# --- kontrakt odpowiedzi ----------------------------------------------------------------------------------------


def test_status_carries_the_document_selection_and_acts_carry_the_channel() -> None:
    _discovery_result, _ru, resolution = _run(BIELSKO, "bielsko_biala_246101_1.0056.155_3.html")
    status = _status(resolution)
    selection = status.document_selection
    assert selection is not None
    assert (selection.outcome, selection.reason_code) == ("document_without_symbol", "MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL")
    assert selection.document_url == BIELSKO_RU_TEXT and selection.document_channel == "mpzp_ru"
    assert selection.zone_symbols == [] and selection.zone_symbols_channel is None
    assert selection.text_act == "LIII/749/1998" and selection.chain_outcome == "single"
    assert selection.as_of == AS_OF and selection.chain_rule_version == "mpzp-act-chain/1.0"
    assert [step.role for step in selection.chain[0].steps] == ["plan", "amendment"]
    (act,) = service.acts_to_contract(resolution)
    assert act.document_channel == "mpzp_ru" and act.document_url == BIELSKO_RU_TEXT
    # round-trip: zapis i odczyt snapshotu
    assert MpzpStatus.model_validate(json.loads(status.model_dump_json())).document_selection == selection


def test_status_for_a_snapshot_before_the_change_has_no_selection() -> None:
    _discovery_result, _ru, resolution = _run(GORA_KALWARIA, "gora_kalwaria_141801_4.0701.23_8.html")
    payload = json.loads(_status(resolution).model_dump_json())
    payload.pop("document_selection")
    assert MpzpStatus.model_validate(payload).document_selection is None
    selection = _status(resolution).document_selection
    assert selection is not None and selection.outcome == "chain_unresolved" and selection.reason_code
    assert selection.text_act is None and len(selection.chain) == 2


def test_selection_is_pure_and_needs_no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    resolution = _bielsko_with_kimpzp(zone_symbols=("12MN",))

    def blocked(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("sieć nie może być używana")

    monkeypatch.setattr(socket, "socket", blocked)
    assert select_document_candidate(resolution).ready
    assert select_document_candidate(resolution, as_of=date(1990, 1, 1)).as_of == date(1990, 1, 1)
