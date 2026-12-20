"""Live smoke korpusu referencyjnego (AU-011): klient, statystyki, porównanie przebiegów, raport i kod wyjścia."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.main import app
from app.schemas.analyze import AnalyzeResponse, ParcelIdAnalyzeRequest
from scripts import live_smoke_corpus as smoke

CASES = [{"case_id": f"c{i:02d}", "parcel_identifier": f"146510_8.0502.{i}"} for i in range(1, 7)]


def _ok(status: str = "partial", *, mpzp: int | None = 0, pog: int | None = None, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "analysis_id": 7,
        "access_token": "v2.1.k.TAJNYTOKEN",
        "status": status,
        "mpzp_zones": [{}] * mpzp if mpzp is not None else None,
        "pog": None if pog is None else {"zones": [{}] * pog, "legal_status": "binding", "coverage_status": "available"},
        "warnings": [{"code": "B"}, {"code": "A"}, {"code": "A"}],
    }
    body.update(extra)
    return body


def _error(code: str) -> dict[str, Any]:
    return {"error": code, "detail": "x", "request_id": "r"}


def _run(handler, cases=CASES, **kwargs) -> list[dict[str, Any]]:
    async def no_sleep(_: float) -> None:
        return None

    kwargs.setdefault("sleep", no_sleep)
    return asyncio.run(
        smoke.run_smoke("http://api.test", cases, transport=httpx.MockTransport(handler), run_id="t", **kwargs)
    )


def _by_id(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {result["case_id"]: result for result in results}


# --- Retry-After i klasy --------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("30", 30.0), (" 5 ", 5.0), ("0", 0.0), (None, None), ("", None), ("kiedyś", None), ("-3", None), ("1.5", None)],
)
def test_parse_retry_after_seconds(raw: str | None, expected: float | None) -> None:
    assert smoke.parse_retry_after(raw) == expected


def test_parse_retry_after_http_date_is_relative_to_now_and_never_negative() -> None:
    now = datetime(2026, 10, 8, 12, 0, 0, tzinfo=UTC).timestamp()

    assert smoke.parse_retry_after("Thu, 08 Oct 2026 12:01:30 GMT", now=lambda: now) == 90.0
    assert smoke.parse_retry_after("Thu, 08 Oct 2026 11:00:00 GMT", now=lambda: now) == 0.0


def test_rate_limit_gate_holds_everyone_until_the_longest_window_ends() -> None:
    clock = [100.0]
    gate = smoke.RateLimitGate(lambda: clock[0])

    assert gate.remaining() == 0.0
    gate.close_for(30)
    gate.close_for(10)  # krótsza prośba nie skraca bramki
    assert gate.remaining() == 30.0
    clock[0] = 125.0
    assert gate.remaining() == 5.0
    clock[0] = 140.0
    assert gate.remaining() == 0.0


@pytest.mark.parametrize(("code", "expected"), [(200, "2xx"), (404, "4xx"), (429, "4xx"), (500, "5xx"), (503, "5xx"), (None, "transport")])
def test_classify_http(code: int | None, expected: str) -> None:
    assert smoke.classify_http(code) == expected


# --- Pola pochodne odpowiedzi -----------------------------------------------------


def test_summary_of_a_success_never_contains_the_access_token() -> None:
    summary = smoke.summarize_response(200, _ok("complete", mpzp=2, pog=3, manual_zone_required=False, mpzp_discovery={"status": "available"}))

    assert summary["analysis_status"] == "complete"
    assert (summary["mpzp_zone_count"], summary["pog_zone_count"]) == (2, 3)
    assert summary["pog_legal_status"] == "binding" and summary["pog_coverage_status"] == "available"
    assert summary["mpzp_discovery_status"] == "available"
    assert summary["manual_zone_required"] is False
    assert summary["warning_codes"] == ["A", "B"]
    assert "TAJNYTOKEN" not in json.dumps(summary)


COMPLETENESS = {
    "checked": 6,
    "total": 8,
    "headline": "6 z 8 sekcji sprawdzono; brak: strefy POG, relacja MPZP–POG.",
    "sections": [
        {"section": "mpzp", "state": "checked", "basis": "document_candidate"},
        {"section": "pog", "state": "missing", "basis": None},
        {"section": "mpzp_pog_relation", "state": "missing", "basis": None},
        {"section": "utilities", "state": "out_of_scope", "basis": None},
        {"section": "transport", "state": "out_of_scope", "basis": None},
    ],
}


def test_summary_carries_completeness_and_the_basis_of_the_mpzp_finding() -> None:
    summary = smoke.summarize_response(200, _ok(completeness=COMPLETENESS))

    assert (summary["completeness_checked"], summary["completeness_total"]) == (6, 8)
    assert summary["completeness_missing"] == ["mpzp_pog_relation", "pog"]
    assert summary["completeness_out_of_scope"] == ["transport", "utilities"]
    assert summary["mpzp_basis"] == "document_candidate"
    assert summary["completeness_headline"].startswith("6 z 8 sekcji sprawdzono")


def test_summary_without_completeness_or_with_a_missing_mpzp_has_no_basis() -> None:
    legacy = smoke.summarize_response(200, _ok())
    assert legacy["completeness_checked"] is None and legacy["completeness_missing"] == [] and legacy["mpzp_basis"] is None

    missing_mpzp = {**COMPLETENESS, "sections": [{"section": "mpzp", "state": "missing", "basis": "document_candidate"}]}
    assert smoke.summarize_response(200, _ok(completeness=missing_mpzp))["mpzp_basis"] is None
    assert smoke.summarize_response(200, _ok(completeness="zepsute"))["completeness_total"] is None


def test_summary_histograms_name_the_sections_that_block_complete() -> None:
    results = [
        {**_result("a", 200, status="partial", mpzp=0, pog=0), **smoke.summarize_response(200, _ok(completeness=COMPLETENESS))},
        {**_result("b", 200, status="complete", mpzp=1, pog=1), **smoke.summarize_response(
            200,
            _ok("complete", completeness={**COMPLETENESS, "checked": 8, "sections": [
                {"section": "mpzp", "state": "checked", "basis": "vector_intersection"}]}),
        )},
    ]

    summary = smoke.build_summary(results)

    assert summary["completeness_missing_histogram"] == {"mpzp_pog_relation": 1, "pog": 1}
    assert summary["completeness_checked_histogram"] == {"6 z 8": 1, "8 z 8": 1}
    assert summary["mpzp_basis_histogram"] == {"document_candidate": 1, "vector_intersection": 1}
    assert summary["complete"] == 1


def test_summary_carries_the_road_and_buildings_statuses_without_inventing_zeros() -> None:
    body = _ok(
        road_context={"status": "available", "reason_code": None, "nearest": {"distance_m": 12.35}},
        neighbour_buildings={"status": "available", "reason_code": None, "on_parcel": {"count": 0}},
    )
    summary = smoke.summarize_response(200, body)
    assert (summary["road_status"], summary["road_distance_m"]) == ("available", 12.35)
    assert (summary["buildings_status"], summary["buildings_on_parcel"]) == ("available", 0)  # sprawdzone 0 ≠ brak sekcji

    uncovered = smoke.summarize_response(
        200,
        _ok(
            road_context={"status": "no_coverage", "reason_code": "OUTSIDE_COVERAGE", "nearest": None},
            neighbour_buildings={"status": "no_coverage", "reason_code": "OUTSIDE_COVERAGE", "on_parcel": None},
        ),
    )
    assert uncovered["road_distance_m"] is None and uncovered["buildings_on_parcel"] is None  # null ≠ 0
    assert (uncovered["road_reason"], uncovered["buildings_reason"]) == ("OUTSIDE_COVERAGE", "OUTSIDE_COVERAGE")
    legacy = smoke.summarize_response(200, _ok())  # odpowiedź sprzed sekcji
    assert legacy["road_status"] is None and legacy["buildings_status"] is None


def test_summary_histograms_separate_no_coverage_no_match_and_unavailable_per_reason() -> None:
    def result(case: str, road: dict | None, buildings: dict | None) -> dict[str, Any]:
        return _result(case, 200, status="partial") | smoke.summarize_response(
            200, _ok(road_context=road, neighbour_buildings=buildings)
        ) | {"http_class": "2xx"}

    results = [
        result("a", {"status": "available", "nearest": {"distance_m": 1.0}}, {"status": "available", "on_parcel": {"count": 2}}),
        result("b", {"status": "no_match", "reason_code": "SEARCH_RADIUS_EXHAUSTED"}, {"status": "no_coverage", "reason_code": "OUTSIDE_COVERAGE"}),
        result("c", {"status": "no_coverage", "reason_code": "OUTSIDE_COVERAGE"}, {"status": "unavailable", "reason_code": "QUERY_TIMEOUT"}),
        result("d", None, None),
    ]

    summary = smoke.build_summary(results)

    assert summary["road_status_histogram"] == {
        "available": 1, "brak sekcji": 1, "no_coverage (OUTSIDE_COVERAGE)": 1, "no_match (SEARCH_RADIUS_EXHAUSTED)": 1,
    }
    assert summary["buildings_status_histogram"] == {
        "available": 1, "brak sekcji": 1, "no_coverage (OUTSIDE_COVERAGE)": 1, "unavailable (QUERY_TIMEOUT)": 1,
    }


def test_comparison_and_markdown_show_the_change_of_the_distributions() -> None:
    def with_road(result: dict[str, Any], status: str, checked: int, total: int) -> dict[str, Any]:
        return result | {
            "road_status": status, "road_reason": None, "buildings_status": status, "buildings_reason": None,
            "completeness_checked": checked, "completeness_total": total, "completeness_missing": [],
        }

    previous = _report([with_road(_result("a", 200, status="partial"), "unknown", 3, 8)])
    previous["summary"]["road_status_histogram"] = {"brak sekcji": 1}
    metadata = {
        "generated_at": "2026-10-14T10:00:00Z", "started_at": "s", "finished_at": "f", "run_date": "2026-10-14",
        "duration_seconds": 1.0, "base_url": "http://x", "corpus_id": "BK-002", "manifest_sha256": "a" * 64,
        "commit_sha": "deadbeef", "concurrency": 3, "timeout_seconds": 180.0, "force_refresh": False,
    }

    report = smoke.build_report(
        [with_road(_result("a", 200, status="partial"), "available", 6, 11)], metadata=metadata, previous=previous
    )
    markdown = smoke.render_markdown(report)

    deltas = report["comparison"]["histogram_deltas"]
    assert deltas["road_status_histogram"] == {"before": {"brak sekcji": 1}, "after": {"available": 1}}
    assert "| `3 z 8` | 1 | 0 |" in markdown
    assert "| `6 z 11` | 0 | 1 |" in markdown
    assert "| `brak sekcji` | 1 | 0 |" in markdown and "| `available` | 0 | 1 |" in markdown  # klucz nieobecny = 0
    assert "Droga (`road_context.status`)" in markdown
    assert "### Droga i zabudowa sąsiednia" in markdown


def _risk_body(**sections: dict[str, Any]) -> dict[str, Any]:
    return _ok(risk_sections=[{"section": name, **value} for name, value in sections.items()])


def test_summary_carries_the_risk_sections_and_worp_without_inventing_zeros() -> None:
    summary = smoke.summarize_response(
        200,
        _risk_body(
            flood={
                "status": "available", "reason_code": None, "relation": "near", "nearest_distance_m": 144.4,
                "preliminary_assessment": {"status": "contract_required", "reason_code": "WORP_CONTRACT_NOT_CONFIRMED"},
            },
            nature={"status": "available", "reason_code": None, "relation": "intersection", "nearest_distance_m": 0.0},
        ),
    )
    assert (summary["flood_status"], summary["flood_relation"], summary["flood_nearest_distance_m"]) == (
        "available", "near", 144.4,
    )
    assert (summary["worp_status"], summary["worp_reason"]) == ("contract_required", "WORP_CONTRACT_NOT_CONFIRMED")
    assert summary["nature_nearest_distance_m"] == 0.0  # przecięcie to prawdziwe 0, nie brak pomiaru

    failed = smoke.summarize_response(
        200,
        _risk_body(
            flood={"status": "unavailable", "reason_code": "SERVICE_HTTP_ERROR", "relation": "unknown", "nearest_distance_m": None},
            nature={"status": "available", "relation": "none_within_radius", "nearest_distance_m": True},
        ),
    )
    assert failed["flood_nearest_distance_m"] is None and failed["worp_status"] is None  # null ≠ 0
    assert failed["nature_nearest_distance_m"] is None  # bool nie jest odległością
    legacy = smoke.summarize_response(200, _ok())  # odpowiedź sprzed sekcji
    assert legacy["flood_status"] is None and legacy["nature_status"] is None and legacy["worp_status"] is None
    assert smoke.summarize_response(200, _ok(risk_sections="x"))["flood_status"] is None
    assert smoke.summarize_response(200, _ok(risk_sections=[1, {"section": "other", "status": "available"}]))[
        "flood_status"
    ] is None


def test_risk_histograms_never_merge_a_source_outage_with_an_empty_radius() -> None:
    def result(case: str, flood: dict | None, nature: dict | None) -> dict[str, Any]:
        sections = {name: value for name, value in (("flood", flood), ("nature", nature)) if value is not None}
        return _result(case, 200, status="partial") | smoke.summarize_response(200, _risk_body(**sections)) | {
            "http_class": "2xx"
        }

    results = [
        result("a", {"status": "available", "relation": "near"}, {"status": "available", "relation": "none_within_radius"}),
        result("b", {"status": "available", "relation": "none_within_radius"}, {"status": "unavailable", "reason_code": "SERVICE_TIMEOUT"}),
        result("c", {"status": "unavailable", "reason_code": "SERVICE_HTTP_ERROR"}, {"status": "error", "reason_code": "INVALID_RESPONSE"}),
        result("d", None, None),
    ]

    summary = smoke.build_summary(results)

    assert summary["flood_status_histogram"] == {
        "available (near)": 1,
        "available (none_within_radius)": 1,
        "brak sekcji": 1,
        "unavailable (SERVICE_HTTP_ERROR)": 1,
    }
    assert summary["nature_status_histogram"] == {
        "available (none_within_radius)": 1,
        "brak sekcji": 1,
        "error (INVALID_RESPONSE)": 1,
        "unavailable (SERVICE_TIMEOUT)": 1,
    }
    assert summary["worp_status_histogram"] == {"brak sekcji": 4}


def test_comparison_and_markdown_show_the_change_of_the_risk_distributions() -> None:
    def with_risk(result: dict[str, Any], flood: str, relation: str | None) -> dict[str, Any]:
        return result | {
            "flood_status": flood, "flood_reason": None, "flood_relation": relation,
            "nature_status": "available", "nature_reason": None, "nature_relation": "intersection",
            "worp_status": "contract_required", "worp_reason": "WORP_CONTRACT_NOT_CONFIRMED",
        }

    previous = _report([_result("a", 200, status="partial")])
    previous["summary"]["flood_status_histogram"] = {"brak sekcji": 1}
    metadata = {
        "generated_at": "2026-10-14T10:00:00Z", "started_at": "s", "finished_at": "f", "run_date": "2026-10-14",
        "duration_seconds": 1.0, "base_url": "http://x", "corpus_id": "BK-002", "manifest_sha256": "a" * 64,
        "commit_sha": "deadbeef", "concurrency": 3, "timeout_seconds": 180.0, "force_refresh": False,
    }

    report = smoke.build_report(
        [with_risk(_result("a", 200, status="partial"), "available", "near")], metadata=metadata, previous=previous
    )
    markdown = smoke.render_markdown(report)

    deltas = report["comparison"]["histogram_deltas"]
    assert deltas["flood_status_histogram"] == {"before": {"brak sekcji": 1}, "after": {"available (near)": 1}}
    assert deltas["worp_status_histogram"]["after"] == {"contract_required (WORP_CONTRACT_NOT_CONFIRMED)": 1}
    assert "### Zagrożenie powodziowe i formy ochrony przyrody" in markdown
    assert "| `available (near)` | 0 | 1 |" in markdown and "| `brak sekcji` | 1 | 0 |" in markdown
    assert "Wstępna ocena WORP" in markdown and "nigdy brak ograniczenia" in markdown


def test_missing_sections_are_null_not_zero() -> None:
    summary = smoke.summarize_response(200, _ok(mpzp=None, pog=None))

    assert summary["mpzp_zone_count"] is None
    assert summary["pog_zone_count"] is None
    assert smoke.summarize_response(200, {**_ok(), "pog": {"zones": []}})["pog_zone_count"] == 0


def test_error_response_yields_the_error_code_and_nothing_else() -> None:
    summary = smoke.summarize_response(503, _error("PERSISTENCE_FAILED"))

    assert summary["error_code"] == "PERSISTENCE_FAILED"
    assert summary["analysis_status"] is None and summary["mpzp_zone_count"] is None


@pytest.mark.parametrize("body", [None, "tekst", [1, 2], 5])
def test_non_object_bodies_are_marked_invalid(body: object) -> None:
    assert smoke.summarize_response(200, body)["body_valid"] is False


# --- Klient: równoległość, 429, błędy -----------------------------------------------


def test_every_case_posts_the_parcel_id_with_a_correlation_header() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_ok())

    results = _run(handler)

    assert sorted(
        (json.loads(request.content) for request in seen), key=lambda body: body["parcel_identifier"]
    ) == [{"method": "parcel_id", "parcel_identifier": case["parcel_identifier"]} for case in CASES]
    assert {request.url.path for request in seen} == {"/analyze"}
    assert all(request.url.query == b"wait=true" for request in seen)  # analiza synchroniczna (#338)
    assert [result["case_id"] for result in results] == [case["case_id"] for case in CASES]  # kolejność manifestu
    assert [result["request_id"] for result in results] == [f"live-smoke-t-{i:03d}" for i in range(1, 7)]
    assert all(request.headers["x-request-id"].startswith("live-smoke-t-") for request in seen)


def test_force_refresh_is_sent_only_on_request() -> None:
    queries: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        queries.append(request.url.query)
        return httpx.Response(200, json=_ok())

    _run(handler, CASES[:1])
    _run(handler, CASES[:1], force_refresh=True)

    assert queries == [b"wait=true", b"force_refresh=true&wait=true"]


def test_concurrency_is_bounded() -> None:
    state = {"now": 0, "peak": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        state["now"] += 1
        state["peak"] = max(state["peak"], state["now"])
        await asyncio.sleep(0.01)
        state["now"] -= 1
        return httpx.Response(200, json=_ok())

    _run(handler, concurrency=3)
    assert state["peak"] == 3

    state.update(now=0, peak=0)
    _run(handler, concurrency=1)
    assert state["peak"] == 1


def test_invalid_concurrency_is_rejected() -> None:
    with pytest.raises(smoke.SmokeError):
        _run(lambda request: httpx.Response(200, json=_ok()), concurrency=0)


def test_server_errors_are_recorded_and_never_retried() -> None:
    calls: Counter[str] = Counter()

    def handler(request: httpx.Request) -> httpx.Response:
        identifier = json.loads(request.content)["parcel_identifier"]
        calls[identifier] += 1
        if identifier.endswith(".2"):
            return httpx.Response(500, json=_error("INTERNAL_ERROR"), headers={"X-Request-ID": "srv-req-0001"})
        if identifier.endswith(".3"):
            return httpx.Response(503, json=_error("PERSISTENCE_FAILED"))
        if identifier.endswith(".4"):
            return httpx.Response(404, json=_error("PARCEL_NOT_FOUND"))
        return httpx.Response(200, json=_ok("complete", mpzp=1, pog=2))

    results = _by_id(_run(handler))

    assert results["c02"]["http_status"] == 500 and results["c02"]["error_code"] == "INTERNAL_ERROR"
    assert results["c02"]["request_id"] == "srv-req-0001"  # identyfikator z odpowiedzi serwera
    assert results["c03"]["http_class"] == "5xx" and results["c04"]["http_class"] == "4xx"
    assert results["c01"]["analysis_status"] == "complete" and results["c01"]["attempts"] == 1
    assert all(count == 1 for count in calls.values())  # ani 4xx, ani 5xx nie są ponawiane


def test_429_waits_for_retry_after_and_then_succeeds() -> None:
    waits: list[float] = []
    attempts: Counter[str] = Counter()

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    def handler(request: httpx.Request) -> httpx.Response:
        identifier = json.loads(request.content)["parcel_identifier"]
        attempts[identifier] += 1
        if attempts[identifier] < 3:
            return httpx.Response(429, json=_error("RATE_LIMITED"), headers={"Retry-After": "7"})
        return httpx.Response(200, json=_ok())

    (result,) = _run(handler, CASES[:1], sleep=sleep)

    assert result["http_status"] == 200 and result["attempts"] == 3
    assert waits and all(wait > 0 for wait in waits)
    assert result["waited_seconds"] > 0


def test_429_without_retry_after_falls_back_to_the_limiter_window_capped_by_max_wait() -> None:
    gate_waits: list[float] = []

    async def sleep(seconds: float) -> None:
        gate_waits.append(seconds)

    responses = iter([httpx.Response(429, json=_error("RATE_LIMITED")), httpx.Response(200, json=_ok())])

    (result,) = _run(lambda request: next(responses), CASES[:1], sleep=sleep, max_wait_seconds=20)

    assert result["http_status"] == 200 and result["attempts"] == 2
    assert 0 < gate_waits[0] <= 20  # 60 s okna ograniczone do --max-wait


def test_persistent_429_gives_up_after_max_retries_and_is_not_a_server_error() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429, json=_error("RATE_LIMITED"), headers={"Retry-After": "1"})

    (result,) = _run(handler, CASES[:1], max_retries=2)

    assert len(calls) == 3 and result["attempts"] == 3
    assert (result["http_status"], result["http_class"], result["retry_after_seconds"]) == (429, "4xx", 1.0)
    assert smoke.build_summary([result])["passed"] is True  # limit to nie 5xx; widać go w histogramie


def test_transport_errors_are_recorded_without_a_status() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("odmowa połączenia", request=request)

    (result,) = _run(handler, CASES[:1])

    assert result["http_status"] is None and result["http_class"] == "transport"
    assert result["transport_error"].startswith("ConnectError")
    assert smoke.build_summary([result])["passed"] is False


def test_non_json_body_is_a_response_with_an_invalid_body() -> None:
    (result,) = _run(lambda request: httpx.Response(502, text="<html>Bad gateway</html>"), CASES[:1])

    assert result["http_status"] == 502 and result["body_valid"] is False and result["error_code"] is None


# --- Statystyki ---------------------------------------------------------------------


def _result(case_id: str, http: int | None, *, status: str | None = None, error: str | None = None,
            mpzp: int | None = None, pog: int | None = None, ms: float | None = 100.0, attempts: int = 1) -> dict[str, Any]:
    return {
        "case_id": case_id, "parcel_identifier": f"p-{case_id}", "http_status": http, "http_class": smoke.classify_http(http),
        "analysis_status": status, "error_code": error, "mpzp_zone_count": mpzp, "pog_zone_count": pog,
        "duration_ms": ms, "attempts": attempts, "warning_codes": [], "request_id": f"r-{case_id}", "transport_error": None,
    }


def test_percentile_is_linear_and_handles_empty_input() -> None:
    assert smoke.percentile([], 0.5) is None
    assert smoke.percentile([7], 0.95) == 7
    assert smoke.percentile([10, 20, 30, 40], 0.5) == 25.0
    assert smoke.percentile([0, 100], 0.95) == pytest.approx(95.0)


def test_summary_reproduces_the_audit_table_shape() -> None:
    results = [_result(f"ok{i}", 200, status="partial", mpzp=0, pog=0, ms=1000 + i) for i in range(20)]
    results += [_result("c", 200, status="complete", mpzp=1, pog=2, ms=500), _result("z", 200, status="partial", mpzp=1, pog=None, ms=700)]
    results += [_result(f"e{i}", 500, error="INTERNAL_ERROR", ms=50) for i in range(8)]

    summary = smoke.build_summary(results)

    assert summary["cases"] == 30
    assert summary["http_status_histogram"] == {"200": 22, "500": 8}
    assert summary["analysis_status_histogram"] == {"partial": 21, "complete": 1}
    assert summary["error_code_histogram"] == {"INTERNAL_ERROR": 8}
    assert (summary["successful"], summary["complete"], summary["five_xx"]) == (22, 1, 8)
    assert summary["mpzp"] == {"cases_with_zones": 2, "zones_total": 2, "cases_with_section": 22, "cases_without_section": 0}
    assert summary["pog"] == {"cases_with_zones": 1, "zones_total": 2, "cases_with_section": 21, "cases_without_section": 1}
    assert summary["passed"] is False
    assert summary["latency_ms"]["max"] == 1019 and summary["latency_ms"]["count"] == 30


def test_zero_five_xx_passes() -> None:
    assert smoke.build_summary([_result("a", 200, status="partial")])["passed"] is True


# --- Porównanie przebiegów ---------------------------------------------------------


def _report(results: list[dict[str, Any]], generated_at: str = "2026-10-01T00:00:00Z") -> dict[str, Any]:
    return smoke.build_report(
        results,
        metadata={"generated_at": generated_at, "commit_sha": "abc", "base_url": "http://x"},
        previous=None,
    )


def test_comparison_without_a_previous_run_is_marked_unavailable() -> None:
    assert smoke.compare_runs(None, _report([_result("a", 200, status="partial")])) == {"available": False}


def test_comparison_lists_new_regressions_fixes_and_other_changes() -> None:
    previous = _report([
        _result("fixed", 500, error="INTERNAL_ERROR"),
        _result("broke", 200, status="complete", mpzp=2, pog=1),
        _result("worse_status", 200, status="complete", mpzp=1),
        _result("fewer_zones", 200, status="partial", mpzp=3, pog=0),
        _result("more_zones", 200, status="partial", mpzp=0, pog=0),
        _result("same", 200, status="partial", mpzp=1, pog=1),
        _result("recode", 500, error="A"),
        _result("gone", 200, status="partial"),
        _result("sections_appear", 200, status="partial", mpzp=None, pog=None),
    ])
    current = _report([
        _result("fixed", 200, status="partial", mpzp=0),
        _result("broke", 503, error="PERSISTENCE_FAILED"),
        _result("worse_status", 200, status="partial", mpzp=1),
        _result("fewer_zones", 200, status="partial", mpzp=1, pog=0),
        _result("more_zones", 200, status="partial", mpzp=2, pog=0),
        _result("same", 200, status="partial", mpzp=1, pog=1),
        _result("recode", 500, error="B"),
        _result("new", 200, status="partial"),
        _result("sections_appear", 200, status="partial", mpzp=0, pog=0),
    ])

    comparison = smoke.compare_runs(previous, current)

    assert comparison["available"] is True
    brief = lambda items: sorted((item["case_id"], item["field"], item["before"], item["after"]) for item in items)  # noqa: E731
    assert brief(comparison["regressions"]) == [
        ("broke", "http_status", 200, 503),
        ("fewer_zones", "mpzp_zone_count", 3, 1),
        ("worse_status", "analysis_status", "complete", "partial"),
    ]
    assert brief(comparison["fixes"]) == [
        ("fixed", "http_status", 500, 200),
        ("more_zones", "mpzp_zone_count", 0, 2),
    ]
    assert brief(comparison["other_changes"]) == [
        ("recode", "error_code", "A", "B"),
        ("sections_appear", "mpzp_zone_count", None, 0),
        ("sections_appear", "pog_zone_count", None, 0),
    ]
    assert comparison["unchanged_cases"] == 1  # same
    assert comparison["added_cases"] == ["new"] and comparison["removed_cases"] == ["gone"]
    assert comparison["deltas"]["five_xx"] == {"before": 2, "after": 2}


def test_transport_failure_ranks_worse_than_a_server_error() -> None:
    previous = _report([_result("a", 500, error="X")])
    current = _report([_result("a", None, ms=None)])

    comparison = smoke.compare_runs(previous, current)

    assert [(c["field"], c["before"], c["after"]) for c in comparison["regressions"]] == [("http_status", 500, None)]


def test_find_previous_report_picks_the_newest_valid_one_and_skips_the_current(tmp_path: Path) -> None:
    older = _report([_result("a", 200, status="partial")], "2026-09-01T00:00:00Z")
    newer = _report([_result("a", 200, status="partial")], "2026-10-01T00:00:00Z")
    current = _report([_result("a", 200, status="partial")], "2026-10-08T00:00:00Z")
    for name, report in (("2026-09-01.json", older), ("2026-10-01.json", newer), ("2026-10-08.json", current)):
        (tmp_path / name).write_text(json.dumps(report), encoding="utf-8")
    (tmp_path / "zepsuty.json").write_text("{nie json", encoding="utf-8")
    (tmp_path / "obcy.json").write_text(json.dumps({"kind": "inny", "cases": []}), encoding="utf-8")

    path, report = smoke.find_previous_report(tmp_path, exclude=tmp_path / "2026-10-08.json")  # type: ignore[misc]

    assert path.name == "2026-10-01.json" and report["metadata"]["generated_at"] == "2026-10-01T00:00:00Z"
    assert smoke.find_previous_report(tmp_path / "brak") is None
    assert smoke.find_previous_report(tmp_path / "puste-dir-nie-istnieje", exclude=None) is None


def test_load_report_rejects_foreign_files(tmp_path: Path) -> None:
    (tmp_path / "x.json").write_text(json.dumps({"kind": "inny"}), encoding="utf-8")
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")

    for name in ("x.json", "bad.json", "nie-ma.json"):
        with pytest.raises(smoke.SmokeError):
            smoke.load_report(tmp_path / name)


# --- Markdown -----------------------------------------------------------------------


def test_markdown_has_the_required_sections_and_hides_secrets() -> None:
    previous = _report([_result("a", 200, status="complete", mpzp=1, pog=1), _result("b", 500, error="INTERNAL_ERROR")])
    current_results = [_result("a", 500, error="INTERNAL_ERROR"), _result("b", 200, status="partial", mpzp=0, pog=0)]
    metadata = {
        "generated_at": "2026-10-08T10:00:00Z", "started_at": "2026-10-08T09:55:00Z", "finished_at": "2026-10-08T10:00:00Z",
        "run_date": "2026-10-08", "duration_seconds": 300.0, "base_url": "http://localhost:8000", "corpus_id": "BK-002",
        "manifest_sha256": "a" * 64, "commit_sha": "deadbeef", "concurrency": 3, "timeout_seconds": 180.0, "force_refresh": False,
    }

    report = smoke.build_report(current_results, metadata=metadata, previous=previous)
    markdown = smoke.render_markdown(report)

    for heading in (
        "# Live smoke korpusu referencyjnego — 2026-10-08", "**Wynik: FAIL**", "### Statusy HTTP", "### Status analizy",
        "### Kody błędów", "### Czasy odpowiedzi", "### Strefy planistyczne", "## Zmiany względem poprzedniego przebiegu",
        "### Nowe regresje (1)", "### Naprawy (1)", "## Wyniki per działka",
    ):
        assert heading in markdown, heading
    assert "| 1 | `a` | `p-a` | 500 |" in markdown
    assert "`INTERNAL_ERROR`" in markdown and "p50" in markdown and "p95" in markdown
    assert "TAJNYTOKEN" not in markdown and "access_token" not in markdown


def test_markdown_without_a_previous_run_says_so_and_pass_verdict() -> None:
    metadata = {
        "generated_at": "g", "started_at": "s", "finished_at": "f", "run_date": "2026-10-08", "duration_seconds": 1.0,
        "base_url": "http://x", "corpus_id": None, "manifest_sha256": "b" * 64, "commit_sha": "c", "concurrency": 3,
        "timeout_seconds": 5.0, "force_refresh": True,
    }

    markdown = smoke.render_markdown(smoke.build_report([_result("a", 200, status="partial", mpzp=None, ms=None)], metadata=metadata, previous=None))

    assert "**Wynik: PASS**" in markdown and "Brak poprzedniego przebiegu" in markdown
    assert "| 1 | `a` | `p-a` | 200 | partial | — | — | — | — | 1 |" in markdown


# --- Manifest i prawdziwy kontrakt API ------------------------------------------------


def test_real_manifest_yields_30_valid_parcel_identifiers() -> None:
    manifest, sha = smoke.load_manifest(smoke.DEFAULT_MANIFEST)
    cases = smoke.manifest_cases(manifest)

    assert len(cases) == 30 and len(sha) == 64
    assert len({case["case_id"] for case in cases}) == 30 and len({case["parcel_identifier"] for case in cases}) == 30
    for case in cases:
        ParcelIdAnalyzeRequest(method="parcel_id", parcel_identifier=case["parcel_identifier"])  # to samo, co zwaliduje API
    assert len(smoke.manifest_cases(manifest, limit=4)) == 4


def test_manifest_errors_are_usage_errors(tmp_path: Path) -> None:
    (tmp_path / "bez-cases.json").write_text("{}", encoding="utf-8")
    (tmp_path / "bez-id.json").write_text(json.dumps({"cases": [{"case_id": "x"}]}), encoding="utf-8")
    (tmp_path / "zly.json").write_text("{", encoding="utf-8")

    for name in ("bez-cases.json", "zly.json", "nie-ma.json"):
        with pytest.raises(smoke.SmokeError):
            smoke.load_manifest(tmp_path / name)
    manifest, _ = smoke.load_manifest(tmp_path / "bez-id.json")
    with pytest.raises(smoke.SmokeError):
        smoke.manifest_cases(manifest)


def test_the_script_reads_the_real_api_contract_through_the_whole_app_stack(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prawdziwa aplikacja FastAPI (middleware, handlery błędów, serializacja ``AnalyzeResponse``)."""
    from app.core.settings import settings
    from app.services import uldk

    monkeypatch.setattr(settings, "rate_limit_enabled", False)
    response = AnalyzeResponse(
        analysis_id=7, status="partial", analyzed_at=datetime(2026, 10, 8, tzinfo=UTC), mpzp_zones=[], pog=None,
        infrastructure=[], risks=[], warnings=[], sources=[],
    )

    async def fake_run_analysis(request, db, force_refresh=False):  # noqa: ANN001, ANN202
        identifier = request.parcel_identifier
        if identifier.endswith(".2"):
            raise uldk.ParcelNotFoundError("brak działki")
        if identifier.endswith(".3"):
            raise RuntimeError("awaria wewnętrzna z tajnym szczegółem")
        return response

    async def go() -> list[dict[str, Any]]:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        return await smoke.run_smoke("http://testserver", CASES[:4], transport=transport, run_id="e2e")

    from app.db.session import get_db

    app.dependency_overrides[get_db] = lambda: None  # run_analysis jest podmienione — baza niepotrzebna
    try:
        with patch("app.routers.analyze.run_analysis", AsyncMock(side_effect=fake_run_analysis)):
            results = _by_id(asyncio.run(go()))
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert results["c01"]["http_status"] == 200 and results["c01"]["analysis_status"] == "partial"
    assert results["c01"]["mpzp_zone_count"] == 0 and results["c01"]["pog_zone_count"] is None
    assert results["c02"]["http_status"] == 404 and results["c02"]["error_code"] == "PARCEL_NOT_FOUND"
    assert results["c03"]["http_status"] == 500 and results["c03"]["error_code"] == "INTERNAL_ERROR"
    assert results["c03"]["request_id"] == "live-smoke-e2e-003"  # serwer odsyła przekazany X-Request-ID
    assert "tajnym" not in json.dumps(results)
    assert "access_token" not in json.dumps(results)
    summary = smoke.build_summary(list(results.values()))
    assert summary["five_xx"] == 1 and summary["passed"] is False


# --- CLI ----------------------------------------------------------------------------


def _fake_run_smoke(statuses: dict[str, int | None]):
    async def fake(base_url, cases, **kwargs):  # noqa: ANN001, ANN202
        results = []
        for case in cases:
            code = statuses.get(case["case_id"], 200)
            results.append(
                _result(case["case_id"], code, status="partial" if code == 200 else None,
                        error="INTERNAL_ERROR" if code and code >= 500 else None, mpzp=0 if code == 200 else None,
                        pog=0 if code == 200 else None)
            )
            if kwargs.get("on_result"):
                kwargs["on_result"](results[-1])
        return results

    return fake


def _manifest(tmp_path: Path, count: int = 3) -> Path:
    path = tmp_path / "manifest.json"
    path.write_text(
        json.dumps({"corpus_id": "T", "cases": [{"case_id": f"c{i}", "parcel_identifier": f"146510_8.0502.{i}"} for i in range(1, count + 1)]}),
        encoding="utf-8",
    )
    return path


def test_cli_writes_markdown_and_json_and_returns_zero_without_server_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(smoke, "run_smoke", _fake_run_smoke({}))
    out = tmp_path / "wyniki" / "2026-10-08.md"

    code = smoke.main(["--manifest", str(_manifest(tmp_path)), "--output", str(out), "--base-url", "http://x:8000"])

    assert code == 0
    report = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert report["kind"] == "live-smoke" and report["summary"]["passed"] is True and report["comparison"] == {"available": False}
    assert report["metadata"]["corpus_id"] == "T" and report["metadata"]["base_url"] == "http://x:8000"
    assert "Zmiany względem poprzedniego przebiegu" in out.read_text(encoding="utf-8")
    assert "5xx=0" in capsys.readouterr().out


@pytest.mark.parametrize("status", [500, 502, 503, None])
def test_cli_exit_code_is_nonzero_for_any_5xx_or_missing_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int | None
) -> None:
    monkeypatch.setattr(smoke, "run_smoke", _fake_run_smoke({"c2": status}))
    out = tmp_path / "r.md"

    code = smoke.main(["--manifest", str(_manifest(tmp_path)), "--output", str(out)])

    assert code == 1
    assert out.exists()  # raport powstaje także przy awarii


def test_cli_compares_with_the_latest_previous_report_in_the_output_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = _manifest(tmp_path)
    monkeypatch.setattr(smoke, "run_smoke", _fake_run_smoke({"c1": 500}))
    assert smoke.main(["--manifest", str(manifest), "--output", str(tmp_path / "r" / "2026-10-01.md")]) == 1

    monkeypatch.setattr(smoke, "run_smoke", _fake_run_smoke({}))
    second = tmp_path / "r" / "2026-10-08.md"
    assert smoke.main(["--manifest", str(manifest), "--output", str(second), "--fail-on-regression"]) == 0

    comparison = json.loads(second.with_suffix(".json").read_text(encoding="utf-8"))["comparison"]
    assert comparison["available"] is True and len(comparison["fixes"]) == 1 and comparison["regressions"] == []
    assert "### Naprawy (1)" in second.read_text(encoding="utf-8")

    monkeypatch.setattr(smoke, "run_smoke", _fake_run_smoke({"c3": 404}))
    third = tmp_path / "r" / "2026-10-15.md"
    assert smoke.main(["--manifest", str(manifest), "--output", str(third)]) == 0  # 4xx nie jest 5xx
    assert smoke.main(["--manifest", str(manifest), "--output", str(third), "--fail-on-regression"]) == 1  # …ale to regresja


def test_cli_previous_none_and_explicit_previous(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    manifest = _manifest(tmp_path)
    monkeypatch.setattr(smoke, "run_smoke", _fake_run_smoke({}))
    first = tmp_path / "a.md"
    assert smoke.main(["--manifest", str(manifest), "--output", str(first)]) == 0

    skipped = tmp_path / "b.md"
    assert smoke.main(["--manifest", str(manifest), "--output", str(skipped), "--previous", "none"]) == 0
    assert json.loads(skipped.with_suffix(".json").read_text())["comparison"] == {"available": False}

    explicit = tmp_path / "c.md"
    assert smoke.main(["--manifest", str(manifest), "--output", str(explicit), "--previous", str(first.with_suffix(".json"))]) == 0
    assert json.loads(explicit.with_suffix(".json").read_text())["comparison"]["available"] is True


def test_cli_usage_errors_return_two(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert smoke.main(["--manifest", str(tmp_path / "nie-ma.json"), "--output", str(tmp_path / "o.md")]) == 2
    assert smoke.main(["--manifest", str(_manifest(tmp_path)), "--output", str(tmp_path / "o.md"), "--previous", str(tmp_path / "nie-ma.json")]) == 2
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"cases": []}), encoding="utf-8")
    assert smoke.main(["--manifest", str(empty), "--output", str(tmp_path / "o.md")]) == 2
    assert "live smoke:" in capsys.readouterr().err


def test_cli_limit_runs_only_the_first_cases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []

    async def fake(base_url, cases, **kwargs):  # noqa: ANN001, ANN202
        seen.append(len(cases))
        return [_result(case["case_id"], 200, status="partial") for case in cases]

    monkeypatch.setattr(smoke, "run_smoke", fake)

    assert smoke.main(["--manifest", str(_manifest(tmp_path, 5)), "--output", str(tmp_path / "o.md"), "--limit", "2"]) == 0
    assert seen == [2]


def test_report_marks_a_dirty_worktree_next_to_the_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(smoke, "run_smoke", _fake_run_smoke({}))
    monkeypatch.setattr(smoke, "_git_commit", lambda: "abc123")
    monkeypatch.setattr(smoke, "_worktree_dirty", lambda: True)
    out = tmp_path / "o.md"

    assert smoke.main(["--manifest", str(_manifest(tmp_path)), "--output", str(out)]) == 0

    assert "| Commit | `abc123` + niezacommitowane zmiany |" in out.read_text(encoding="utf-8")
    assert json.loads(out.with_suffix(".json").read_text())["metadata"]["worktree_dirty"] is True
    monkeypatch.setattr(smoke, "_worktree_dirty", lambda: False)
    assert smoke.main(["--manifest", str(_manifest(tmp_path)), "--output", str(out)]) == 0
    assert "niezacommitowane" not in out.read_text(encoding="utf-8")


def test_git_helpers_degrade_without_git(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        raise FileNotFoundError("git")

    monkeypatch.setattr(smoke.subprocess, "run", broken)
    monkeypatch.delenv("GITHUB_SHA", raising=False)

    assert smoke._git_commit() == "unknown" and smoke._worktree_dirty() is None
    monkeypatch.setenv("GITHUB_SHA", "feedface")
    assert smoke._git_commit() == "feedface"


def test_default_output_path_is_dated_markdown() -> None:
    assert smoke.default_output_path("2026-10-08").name == "2026-10-08.md"


def test_land_cover_and_forest_are_visible_in_smoke_summary():
    summary = smoke.summarize_response(200, _ok(land_cover={"status":"available", "reason_code":None,
        "forest":{"status":"available", "distance_m":0.0}}))
    assert summary['land_cover_status'] == 'available'
    assert summary['forest_status'] == 'available' and summary['forest_distance_m'] == 0.0


# --- AU-210/211/212 -----------------------------------------------------------------------------------------------


def test_summary_carries_geometry_parameters_area_composition_and_egib_without_inventing_zeros() -> None:
    body = _ok(
        parcel={
            "metrics": {"area_sqm": 2398.1, "perimeter_m": 197.7, "length_m": 63.0, "width_m": None, "shape_factor": 0.77},
            "boundary": {"point_count": 7},
        },
        area_composition={"kind": "parcels", "parts": [{}, {}], "overlap_area_sqm": 0.0},
        egib={"status": "no_coverage", "reason_code": "EGIB_CONTRACT_REQUIRED"},
    )
    summary = smoke.summarize_response(200, body)
    assert (summary["parcel_area_sqm"], summary["parcel_length_m"], summary["parcel_shape_factor"]) == (2398.1, 63.0, 0.77)
    assert summary["parcel_width_m"] is None  # brak wymiaru to null, nie 0
    assert (summary["boundary_points"], summary["area_kind"], summary["area_parts"], summary["area_overlap_sqm"]) == (7, "parcels", 2, 0.0)
    assert (summary["egib_status"], summary["egib_reason"]) == ("no_coverage", "EGIB_CONTRACT_REQUIRED")
    empty = smoke.summarize_response(200, _ok())
    assert empty["parcel_length_m"] is None and empty["area_kind"] is None and empty["egib_status"] is None
    assert "TAJNYTOKEN" not in json.dumps(summary)


def test_egib_histogram_separates_contract_required_from_outages_and_counts_geometry_parameters() -> None:
    def result(egib_status, egib_reason, length=None, kind=None):
        return {
            "http_class": "2xx", "http_status": 200, "analysis_status": "partial", "duration_ms": 10.0, "error_code": None,
            "egib_status": egib_status, "egib_reason": egib_reason, "parcel_length_m": length, "area_kind": kind,
        }

    results = [
        result("no_coverage", "EGIB_CONTRACT_REQUIRED", 10.0),
        result("no_coverage", "EGIB_CONTRACT_REQUIRED", 11.0, "parcels"),
        result("unavailable", "EGIB_SERVICE_TIMEOUT"),
        result("unknown", "EGIB_ATTRIBUTES_EMPTY"),
        result(None, None),
    ]
    summary = smoke.build_summary(results)
    assert summary["egib_status_histogram"] == {
        "no_coverage (EGIB_CONTRACT_REQUIRED)": 2,
        "unavailable (EGIB_SERVICE_TIMEOUT)": 1,
        "unknown (EGIB_ATTRIBUTES_EMPTY)": 1,
        "brak sekcji": 1,
    }
    assert (summary["geometry_params_present"], summary["area_cases"]) == (2, 1)


def test_manifest_accepts_area_cases_with_a_ready_payload() -> None:
    manifest = {
        "cases": [
            {"case_id": "parcel", "parcel_identifier": "141801_4.0701.23/8"},
            {"case_id": "area", "payload": {"method": "parcels", "parcel_identifiers": ["141801_4.0701.23/7", "141801_4.0701.23/8"]}},
            {"payload": {"method": "polygon", "geometry": {"type": "Polygon", "coordinates": []}}},
        ]
    }
    cases = smoke.manifest_cases(manifest)
    assert cases[0] == {"case_id": "parcel", "parcel_identifier": "141801_4.0701.23/8"}
    assert cases[1]["payload"]["method"] == "parcels" and cases[1]["case_id"] == "area"
    assert cases[2]["case_id"] == "area-2" and cases[2]["payload"]["method"] == "polygon"
    with pytest.raises(smoke.SmokeError):
        smoke.manifest_cases({"cases": [{"payload": {"method": "map"}}]})  # payload spoza AU-211 nie zastępuje identyfikatora
    with pytest.raises(smoke.SmokeError):
        smoke.manifest_cases({"cases": ["nie-obiekt"]})


def test_area_case_posts_its_own_payload_instead_of_a_parcel_id() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=_ok())

    payload = {"method": "parcels", "parcel_identifiers": ["a" * 6, "b" * 6]}
    _run(handler, cases=[{"case_id": "area", "parcel_identifier": "area", "payload": payload}])
    assert seen == [payload]


def test_summary_counts_mpzp_channel_reason_codes_outside_warnings() -> None:
    """Kody kanałów (np. ``MPZP_RU_RECORD_UNREADABLE``) są w ``mpzp_status.channels``, nie w ``warnings``."""
    body = {
        "status": "partial",
        "warnings": [],
        "mpzp_status": {
            "channels": [
                {"channel": "kimpzp", "reason_codes": ["KIMPZP_SERVICE_ERROR"]},
                {"channel": "mpzp_ru", "reason_codes": ["MPZP_RU_PARTIAL_RESPONSE", "MPZP_RU_RECORD_UNREADABLE"]},
            ]
        },
    }
    summary = smoke.summarize_response(200, body)
    assert summary["mpzp_channel_codes"] == [
        "kimpzp:KIMPZP_SERVICE_ERROR",
        "mpzp_ru:MPZP_RU_PARTIAL_RESPONSE",
        "mpzp_ru:MPZP_RU_RECORD_UNREADABLE",
    ]
    assert smoke.summarize_response(200, {"status": "partial"})["mpzp_channel_codes"] == []
