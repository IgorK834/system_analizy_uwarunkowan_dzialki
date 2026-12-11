"""Pomocniki pomiaru w orkiestratorze analizy (Task 27.2): ``_timed`` i opakowanie OCR nie zmieniają zachowania."""

from __future__ import annotations

import asyncio

from app.core import timing
from app.core.timing import AnalysisTrace
from app.services import analysis_orchestrator as orchestrator


class _FakeOcr:
    limits = "limits"

    async def extract_text_from_scan(self, pdf_bytes: bytes) -> str:
        return f"text:{len(pdf_bytes)}"


def test_timed_passes_the_result_through_and_records_the_stage() -> None:
    async def scenario() -> tuple[int, AnalysisTrace]:
        trace = AnalysisTrace()
        token = timing._trace_var.set(trace)
        try:
            async def work() -> int:
                return 42

            return await orchestrator._timed("probe_stage", work()), trace
        finally:
            timing._trace_var.reset(token)

    value, trace = asyncio.run(scenario())
    assert value == 42 and trace.stages["probe_stage"].count == 1


def test_timed_without_a_trace_just_awaits() -> None:
    async def work() -> str:
        return "x"

    assert asyncio.run(orchestrator._timed("probe_stage", work())) == "x"


def test_ocr_wrapper_delegates_and_records_only_with_a_trace(monkeypatch) -> None:
    fake = _FakeOcr()
    monkeypatch.setattr(orchestrator, "build_ocr_provider", lambda: fake)
    assert orchestrator._ocr_provider_for_request() is fake  # bez śladu: ten sam obiekt, zero narzutu

    async def scenario() -> tuple[str, str, AnalysisTrace]:
        trace = AnalysisTrace()
        token = timing._trace_var.set(trace)
        try:
            wrapped = orchestrator._ocr_provider_for_request()
            assert isinstance(wrapped, orchestrator._TimedOcrProvider)
            return await wrapped.extract_text_from_scan(b"abc"), wrapped.limits, trace
        finally:
            timing._trace_var.reset(token)

    text, limits, trace = asyncio.run(scenario())
    assert text == "text:3" and limits == "limits"
    assert trace.stages["mpzp_ocr"].count == 1
