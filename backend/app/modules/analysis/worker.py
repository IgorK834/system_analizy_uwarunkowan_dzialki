"""Pętla workera analiz asynchronicznych (#338, ADR-045).

Worker odbiera zadania z kolejki (``JobStore.claim_next``), uruchamia analizę jako zadanie ``asyncio`` i co ``tick_seconds``
zapisuje postęp (sekcje, wyniki cząstkowe), przedłuża dzierżawę i sprawdza flagę anulowania. Zadanie, któremu odebrano
dzierżawę (inny worker je wznowił), jest porzucane bez zapisu wyniku. Łagodne zatrzymanie (``stop``) przerywa trwające
analizy i oddaje zadania do kolejki bez zużycia próby, więc restart workera nie gubi zadania; nagłe zabicie procesu
obsługuje wygasła dzierżawa (``JobStore.claim_next`` wznawia zadanie albo kończy je ``WORKER_LOST``).
"""

from __future__ import annotations

import asyncio
import logging
import socket
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core import metrics
from app.core.progress import bind_progress, unbind_progress
from app.modules.analysis.application.jobs import (
    ClaimedAnalysisJob,
    JobFailure,
    JobProgress,
    JobStore,
)

logger = logging.getLogger(__name__)

#: Wykonanie analizy: ``(zadanie) -> analysis_id``; wyjątki trafiają do ``classify_error``.
AnalysisRunner = Callable[[ClaimedAnalysisJob], Awaitable[int | None]]
ErrorClassifier = Callable[[BaseException], JobFailure]


@dataclass
class WorkerConfig:
    """Parametry pętli workera (wartości z ``Settings``; testy je skracają)."""

    concurrency: int = 2
    poll_seconds: float = 0.5
    tick_seconds: float = 0.5
    lease_seconds: float = 60.0


def new_worker_id() -> str:
    return f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"[:80]


class AnalysisWorker:
    def __init__(
        self,
        store: JobStore,
        runner: AnalysisRunner,
        classify_error: ErrorClassifier,
        config: WorkerConfig | None = None,
        *,
        worker_id: str | None = None,
        housekeeping: Callable[[], object] | None = None,
        housekeeping_interval_seconds: float = 1.0,
    ) -> None:
        self._store = store
        self._runner = runner
        self._classify = classify_error
        self.config = config or WorkerConfig()
        self.worker_id = worker_id or new_worker_id()
        # #348: okresowe zadanie pomocnicze (dyspozytor partii publicznego API); błąd nie zatrzymuje pętli.
        self._housekeeping = housekeeping
        self._housekeeping_interval = housekeeping_interval_seconds
        self._last_housekeeping = 0.0

    async def run(self, stop: asyncio.Event) -> None:
        """Działa do ustawienia ``stop``; na końcu czeka, aż trwające zadania oddadzą się do kolejki."""
        running: set[asyncio.Task[None]] = set()
        stop_waiter = asyncio.create_task(stop.wait())
        try:
            while not stop.is_set():
                await self._run_housekeeping()
                if len(running) < self.config.concurrency:
                    try:
                        claimed = await asyncio.to_thread(
                            self._store.claim_next, worker_id=self.worker_id, lease_seconds=self.config.lease_seconds
                        )
                    except Exception:  # noqa: BLE001 - baza chwilowo niedostępna: ponów po przerwie
                        logger.exception("analysis_worker_claim_failed")
                        claimed = None
                    if claimed is not None:
                        task = asyncio.create_task(self._process(claimed, stop))
                        running.add(task)
                        task.add_done_callback(running.discard)
                        continue
                await asyncio.wait({stop_waiter, *running}, timeout=self.config.poll_seconds, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stop_waiter.cancel()
            if running:
                await asyncio.gather(*running, return_exceptions=True)

    async def _run_housekeeping(self) -> None:
        if self._housekeeping is None or time.monotonic() - self._last_housekeeping < self._housekeeping_interval:
            return
        self._last_housekeeping = time.monotonic()
        try:
            await asyncio.to_thread(self._housekeeping)
        except Exception:  # noqa: BLE001 - baza chwilowo niedostępna: ponów w następnym cyklu
            logger.exception("analysis_worker_housekeeping_failed")

    async def _process(self, job: ClaimedAnalysisJob, stop: asyncio.Event) -> None:
        try:
            await self._process_job(job, stop)
        except Exception:  # noqa: BLE001 - utrata połączenia z bazą: dzierżawa wygaśnie i zadanie zostanie wznowione
            logger.exception("analysis_worker_job_failed job_id=%s", job.job_id)

    async def _process_job(self, job: ClaimedAnalysisJob, stop: asyncio.Event) -> None:
        cfg = self.config
        progress = JobProgress()
        started = time.monotonic()
        metrics.observe_queue_wait((datetime.now(job.created_at.tzinfo) - job.created_at).total_seconds())
        token = bind_progress(progress)
        try:
            analysis_task: asyncio.Task[int | None] = asyncio.ensure_future(self._runner(job))
        finally:
            unbind_progress(token)  # zadanie ma własną kopię kontekstu z ujściem
        stop_waiter = asyncio.create_task(stop.wait())
        last_lease = time.monotonic()
        first_observed = False
        try:
            while True:
                done, _ = await asyncio.wait({analysis_task, stop_waiter}, timeout=cfg.tick_seconds, return_when=asyncio.FIRST_COMPLETED)
                if analysis_task in done:
                    break
                if stop.is_set():
                    await _cancel(analysis_task)
                    await asyncio.to_thread(self._store.release, job, worker_id=self.worker_id)
                    metrics.observe_job("released")
                    return
                snapshot = progress.take_snapshot()
                if snapshot is not None and snapshot[2] is not None and not first_observed:
                    first_observed = True
                    metrics.observe_first_section(_seconds_since(job.created_at, snapshot[2]))
                lease_due = time.monotonic() - last_lease >= cfg.lease_seconds / 3
                if snapshot is not None or lease_due:
                    tick = await asyncio.to_thread(
                        self._store.tick, job, worker_id=self.worker_id, lease_seconds=cfg.lease_seconds, snapshot=snapshot
                    )
                    last_lease = time.monotonic()
                else:
                    tick = await asyncio.to_thread(self._store.check, job, worker_id=self.worker_id)
                if not tick.alive:
                    await _cancel(analysis_task)  # zadanie przejął inny worker albo zostało zamknięte — bez zapisu wyniku
                    return
                if tick.cancel:
                    await _cancel(analysis_task)
                    progress.finish("cancelled")
                    await asyncio.to_thread(
                        self._store.mark_cancelled, job, worker_id=self.worker_id, snapshot=progress.final_snapshot()
                    )
                    metrics.observe_job("cancelled")
                    return
        finally:
            stop_waiter.cancel()

        try:
            analysis_id = analysis_task.result()
        except asyncio.CancelledError:
            await asyncio.to_thread(self._store.release, job, worker_id=self.worker_id)
            metrics.observe_job("released")
            return
        except Exception as exc:  # noqa: BLE001 - każdy błąd analizy staje się kodem błędu zadania
            failure = self._classify(exc)
            progress.finish("failed")
            await asyncio.to_thread(
                self._store.fail, job, worker_id=self.worker_id, failure=failure, snapshot=progress.final_snapshot()
            )
            metrics.observe_job("failed")
            logger.info("analysis_job_failed job_id=%s code=%s status=%s", job.job_id, failure.code, failure.http_status)
            return
        progress.finish("succeeded")
        snapshot = progress.final_snapshot()
        if not first_observed and snapshot[2] is not None:
            metrics.observe_first_section(_seconds_since(job.created_at, snapshot[2]))
        stored = await asyncio.to_thread(
            self._store.complete, job, worker_id=self.worker_id, analysis_id=analysis_id, snapshot=snapshot
        )
        if stored:
            metrics.observe_job("succeeded")
            logger.info("analysis_job_succeeded job_id=%s seconds=%.1f", job.job_id, time.monotonic() - started)


async def _cancel(task: asyncio.Task[Any]) -> None:
    task.cancel()
    try:
        await task
    except BaseException:  # noqa: BLE001 - CancelledError i błąd zadania po anulowaniu nie mają znaczenia
        pass


def _seconds_since(created_at: datetime, iso_stamp: str) -> float:
    try:
        return (datetime.fromisoformat(iso_stamp) - created_at).total_seconds()
    except ValueError:
        return 0.0
