"""Wynik ``partial`` z ``DOCUMENT_TOO_EXPENSIVE`` w cache analiz (#381, D-09).

Pełna globalna kolejka OCR kończy się ``DocumentWorkerBusyError`` w prawdziwym workerze (slot trzyma inny
worker), parser zamienia to na ``partial`` z kodem ``DOCUMENT_TOO_EXPENSIVE``, a analiza jest przez
15 minut serwowana z cache (bez kolejnego OCR i bez ULDK); potem liczona od nowa, a ``force_refresh`` omija cache.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.db.session import SessionLocal
from app.models.analysis import Analysis
from app.modules.documents.infrastructure.worker import (
    DocumentWorkerBusyError,
    ProcessDocumentWorker,
    WorkerLimits,
)
from app.schemas.analyze import ParcelIdAnalyzeRequest
from app.services.analysis_orchestrator import run_analysis
from app.services.cache import DEFAULT_PARTIAL_CACHE_MAX_AGE_MINUTES
from tests.test_analysis_orchestrator import (  # noqa: F401 - fixtures autouse + wspólne szwy
    _empty_context,
    _found_discovery,
    _lookup,
    cleanup_orchestrator_rows,
    mock_kiut_coverage,
)
from tests.test_ocr_limits import _blank_pdf, _blob

pytestmark = pytest.mark.integration

IDENTIFIER = "ORCHESTRATOR_TEST_OCR_PARTIAL"


def _sleep(seconds: float) -> str:
    time.sleep(seconds)
    return "done"


def _worker(queue: float) -> ProcessDocumentWorker:
    return ProcessDocumentWorker(
        WorkerLimits(
            max_concurrency=1,
            queue_timeout_seconds=queue,
            timeout_seconds=60.0,
            global_limit=True,
            slot_poll_seconds=0.05,
        )
    )


class _QueuedOcr:
    """Dostawca OCR idący przez prawdziwy worker z globalnym slotem; liczy próby."""

    def __init__(self) -> None:
        self.attempts = 0
        self._worker = _worker(queue=0.3)

    async def extract_text_from_scan(self, pdf_bytes: bytes):
        self.attempts += 1
        return await self._worker.run(_sleep, 0.0)


def _age(analysis_id: int, minutes: float) -> None:
    with SessionLocal() as db:
        row = db.get(Analysis, analysis_id)
        assert row is not None
        row.analyzed_at = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        db.commit()


@pytest.fixture
async def busy_queue():
    """Slot globalny jest zajęty przez inny worker (inne połączenie z bazą) przez cały test."""
    holder = asyncio.create_task(_worker(queue=60.0).run(_sleep, 120.0))
    await asyncio.sleep(1.0)
    yield
    holder.cancel()
    with pytest.raises(asyncio.CancelledError):
        await holder


def _patches(ocr: _QueuedOcr, uldk: AsyncMock):
    return (
        patch("app.services.analysis_orchestrator.resolve_parcel", new=uldk),
        patch("app.services.analysis_orchestrator.analyze_context", new=AsyncMock(return_value=_empty_context())),
        patch("app.services.analysis_orchestrator.discover_mpzp", new=AsyncMock(return_value=_found_discovery())),
        patch("app.services.analysis_orchestrator.fetch_mpzp_document", new=AsyncMock(return_value=_blob(_blank_pdf(2)))),
        patch("app.services.analysis_orchestrator._ocr_provider_for_request", new=lambda: ocr),
    )


async def _analyze(force_refresh: bool = False):
    request = ParcelIdAnalyzeRequest(method="parcel_id", parcel_identifier=IDENTIFIER)
    with SessionLocal() as db:
        return await run_analysis(request, db, force_refresh=force_refresh)


@pytest.mark.asyncio
async def test_full_queue_result_is_cached_15_minutes_then_recomputed_and_force_refresh_bypasses(busy_queue) -> None:
    assert DEFAULT_PARTIAL_CACHE_MAX_AGE_MINUTES == 15
    ocr = _QueuedOcr()
    uldk = AsyncMock(return_value=_lookup(IDENTIFIER))
    from contextlib import ExitStack

    with ExitStack() as stack:
        for patcher in _patches(ocr, uldk):
            stack.enter_context(patcher)

        first = await _analyze()
        assert first.status == "partial"
        assert any(w.code == "DOCUMENT_TOO_EXPENSIVE" for w in first.warnings)
        attempts, uldk_calls = ocr.attempts, uldk.await_count
        assert attempts >= 1 and uldk_calls == 1

        # 14 minut: ten sam wynik, bez OCR i bez ULDK (cache przed identyfikacją, #380).
        _age(first.analysis_id, 14)
        within = await _analyze()
        assert within.analysis_id == first.analysis_id
        assert any(w.code == "DOCUMENT_TOO_EXPENSIVE" for w in within.warnings)
        assert (ocr.attempts, uldk.await_count) == (attempts, uldk_calls)

        # force_refresh omija cache nawet świeżego wyniku.
        forced = await _analyze(force_refresh=True)
        assert forced.analysis_id != first.analysis_id
        assert ocr.attempts > attempts
        attempts = ocr.attempts

        # 16 minut: wynik wygasł, liczony od nowa.
        _age(first.analysis_id, 20)
        _age(forced.analysis_id, 16)
        recomputed = await _analyze()
        assert recomputed.analysis_id not in {first.analysis_id, forced.analysis_id}
        assert ocr.attempts > attempts


@pytest.mark.asyncio
async def test_queue_busy_error_is_what_the_provider_raised() -> None:
    """Sanity: bez zajętego slotu ten sam dostawca OCR działa (nie ma stałego Busy)."""
    ocr = _QueuedOcr()
    assert await ocr._worker.run(_sleep, 0.0) == "done"
    with pytest.raises(DocumentWorkerBusyError):
        holder = asyncio.create_task(_worker(queue=60.0).run(_sleep, 5.0))
        try:
            await asyncio.sleep(1.0)
            await ocr.extract_text_from_scan(b"")
        finally:
            holder.cancel()
            await asyncio.gather(holder, return_exceptions=True)
