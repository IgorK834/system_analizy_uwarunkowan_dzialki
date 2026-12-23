"""Pomiar etapów i żądań wychodzących (Task 27.2, ``app/core/timing.py``): ślad, atrybucja etapów, nagłówki, wyłączenie."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import timing
from app.core.timing import (
    MAX_TRACE_HEADER_BYTES,
    AnalysisTrace,
    TimingMiddleware,
    current_trace,
    install_httpx_counter,
    stage,
    uninstall_httpx_counter,
)


@pytest.fixture()
def pristine_httpx():
    """Czyste ``httpx`` na czas testu, potem stan zastany: licznik włączony przez aplikację zasila metryki w innych testach."""
    was_installed = getattr(httpx.AsyncClient.send, "_timing_wrapped", False)
    uninstall_httpx_counter()
    yield
    uninstall_httpx_counter()
    if was_installed:
        install_httpx_counter()


@pytest.fixture()
def counter(pristine_httpx):
    install_httpx_counter()


def _handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text="ok", request=request)


def test_stage_without_trace_is_a_noop() -> None:
    assert current_trace() is None
    with stage("anything"):
        value = 1
    assert value == 1


def test_stage_records_count_total_and_span() -> None:
    trace = AnalysisTrace()
    token = timing._trace_var.set(trace)
    try:
        with stage("a"):
            pass
        with stage("a"):
            pass
        with stage("b"):
            pass
    finally:
        timing._trace_var.reset(token)
    assert trace.stages["a"].count == 2 and trace.stages["b"].count == 1
    assert trace.stages["a"].total_ms >= 0 and trace.stages["a"].first_start_ms is not None
    header = trace.server_timing()
    assert header.startswith("app;dur=")
    assert 'a;dur=' in header and 'desc="n=2"' in header and "b;dur=" in header


def test_stage_resets_the_current_stage_even_when_the_block_raises() -> None:
    trace = AnalysisTrace()
    token = timing._trace_var.set(trace)
    try:
        with pytest.raises(RuntimeError):
            with stage("boom"):
                raise RuntimeError("x")
        assert timing._stage_var.get() is None
    finally:
        timing._trace_var.reset(token)
    assert trace.stages["boom"].count == 1


def test_upstream_requests_are_attributed_to_the_innermost_stage(counter) -> None:
    async def scenario() -> AnalysisTrace:
        trace = AnalysisTrace()
        token = timing._trace_var.set(trace)
        try:
            async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
                with stage("outer"):
                    await client.get("https://one.example/a")
                    with stage("inner"):
                        await client.get("https://two.example/b")
                await client.get("https://three.example/c")
        finally:
            timing._trace_var.reset(token)
        return trace

    trace = asyncio.run(scenario())
    assert trace.upstream_requests == 3
    keys = {(stage_name, host) for (stage_name, host) in trace.upstream}
    assert keys == {("outer", "one.example"), ("inner", "two.example"), (timing.UNATTRIBUTED_STAGE, "three.example")}
    rows = json.loads(trace.upstream_trace())
    assert [row[:3] for row in rows] == [["inner", "two.example", 1], ["outer", "one.example", 1], ["unattributed", "three.example", 1]]


def test_stage_context_flows_into_threads_and_gathered_tasks(counter) -> None:
    def blocking() -> None:
        with stage("in_thread"):
            httpx.Client(transport=httpx.MockTransport(_handler)).get("https://thread.example/")

    async def child(name: str, client: httpx.AsyncClient) -> None:
        with stage(name):
            await client.get(f"https://{name}.example/")

    async def scenario() -> AnalysisTrace:
        trace = AnalysisTrace()
        token = timing._trace_var.set(trace)
        try:
            async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
                await asyncio.gather(child("p1", client), child("p2", client), asyncio.to_thread(blocking))
        finally:
            timing._trace_var.reset(token)
        return trace

    trace = asyncio.run(scenario())
    assert {key for key in trace.upstream} == {("p1", "p1.example"), ("p2", "p2.example"), ("in_thread", "thread.example")}
    assert trace.upstream_requests == 3


def test_requests_without_a_trace_are_not_recorded_and_still_work(counter) -> None:
    async def scenario() -> int:
        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
            return (await client.get("https://x.example/")).status_code

    assert asyncio.run(scenario()) == 200


def test_install_is_idempotent_and_uninstall_restores_the_original(pristine_httpx) -> None:
    original_async, original_sync = httpx.AsyncClient.send, httpx.Client.send
    install_httpx_counter()
    wrapped = httpx.AsyncClient.send
    install_httpx_counter()
    assert httpx.AsyncClient.send is wrapped and wrapped is not original_async
    uninstall_httpx_counter()
    assert httpx.AsyncClient.send is original_async and httpx.Client.send is original_sync
    uninstall_httpx_counter()  # drugie wywołanie nic nie psuje
    assert httpx.AsyncClient.send is original_async


def test_trace_header_is_truncated_with_a_remainder_row() -> None:
    trace = AnalysisTrace()
    for index in range(400):
        trace.record_upstream("stage_with_a_long_name", f"host-{index:04d}.example.com", 0.01)
    text = trace.upstream_trace()
    assert len(text) <= MAX_TRACE_HEADER_BYTES
    rows = json.loads(text)
    assert rows[-1][0] == "_truncated"
    assert sum(row[2] for row in rows) == 400  # nic nie ginie: nadmiar jest zsumowany w ostatnim wpisie


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(TimingMiddleware)

    @app.get("/work")
    async def work() -> dict[str, str]:
        with stage("work_stage"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
                await client.get("https://upstream.example/x")
        return {"ok": "1"}

    @app.get("/sync")
    def sync_endpoint() -> dict[str, str]:
        with stage("sync_stage"):
            pass
        return {"ok": "1"}

    return app


def test_middleware_adds_headers_and_leaves_the_body_untouched(counter) -> None:
    client = TestClient(_app())
    response = client.get("/work")
    assert response.json() == {"ok": "1"}
    assert response.headers["x-upstream-requests"] == "1"
    assert "work_stage;dur=" in response.headers["server-timing"]
    assert json.loads(response.headers["x-upstream-trace"])[0][:3] == ["work_stage", "upstream.example", 1]


def test_sync_endpoints_run_in_a_thread_but_share_the_trace() -> None:
    response = TestClient(_app()).get("/sync")
    assert "sync_stage;dur=" in response.headers["server-timing"]
    assert response.headers["x-upstream-requests"] == "0"
    assert response.headers["x-upstream-trace"] == "[]"


def test_application_is_unchanged_when_timing_is_disabled() -> None:
    from app.core.settings import Settings
    from app.main import app

    assert Settings(_env_file=None).request_timing_enabled is False
    response = TestClient(app).get("/health")
    assert "server-timing" not in response.headers and "x-upstream-requests" not in response.headers


def test_non_http_scopes_pass_through() -> None:
    calls: list[str] = []

    async def inner(scope, receive, send) -> None:
        calls.append(scope["type"])

    middleware = TimingMiddleware(inner)
    asyncio.run(middleware({"type": "lifespan"}, None, None))
    assert calls == ["lifespan"]
