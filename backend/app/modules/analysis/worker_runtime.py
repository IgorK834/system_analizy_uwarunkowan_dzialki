"""Root kompozycji workera analiz asynchronicznych (#338, ADR-045).

Plik leży poza warstwami modułu (jak ``composition.py``): wiąże pętlę ``AnalysisWorker`` z kolejką w PostgreSQL i z
przypadkiem użycia ``run_analysis``. Uruchomienie osobnego procesu: ``python -m app.modules.analysis worker``; ta sama
pętla może działać w procesie API (``ANALYSIS_EMBEDDED_WORKER=true`` — E2E, rozwój bez osobnego kontenera).
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import signal
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from pydantic import TypeAdapter

from app.core import metrics
from app.core.request_id import request_id_var
from app.core.settings import settings
from app.db.session import SessionLocal
from app.modules.analysis.application.jobs import ClaimedAnalysisJob, JobFailure
from app.modules.analysis.worker import AnalysisWorker, WorkerConfig
from app.modules.analysis.batch_composition import batch_service
from app.modules.watch.composition import watch_tick_hook
from app.modules.analysis.infrastructure.job_store import SqlAnalysisJobStore
from app.routers.error_handlers import describe_exception
from app.schemas.analyze import AnalyzeInputRequest
from app.services.analysis_orchestrator import run_analysis

logger = logging.getLogger(__name__)

_REQUEST: TypeAdapter[AnalyzeInputRequest] = TypeAdapter(AnalyzeInputRequest)


async def run_job(job: ClaimedAnalysisJob) -> int | None:
    """Wykonuje analizę zadania na własnej sesji bazy i zwraca ``analysis_id`` zapisanego wyniku."""
    token = request_id_var.set(job.request_id)
    try:
        request = _REQUEST.validate_python(job.request)
        with SessionLocal() as db:
            response = await run_analysis(request, db, force_refresh=job.force_refresh)
        return response.analysis_id
    finally:
        request_id_var.reset(token)


def classify_error(exc: BaseException) -> JobFailure:
    status, code, detail = describe_exception(exc)
    return JobFailure(code=code, http_status=status, detail=detail)


def build_worker(config: WorkerConfig | None = None, *, store: SqlAnalysisJobStore | None = None) -> AnalysisWorker:
    batches = batch_service()
    watches = watch_tick_hook()  # #347 (ADR-068): obserwowanie działek; ``None`` przy ``WATCH_ENABLED=false``

    def housekeeping() -> None:
        batches.dispatch_pending(max_queue_depth=settings.analysis_job_queue_max_depth)
        if watches is not None:
            watches()

    return AnalysisWorker(
        store or SqlAnalysisJobStore(SessionLocal, queue_timeout_seconds=settings.analysis_job_queue_timeout_seconds),
        run_job,
        classify_error,
        config
        or WorkerConfig(
            concurrency=settings.analysis_worker_concurrency,
            poll_seconds=settings.analysis_worker_poll_seconds,
            tick_seconds=settings.analysis_worker_tick_seconds,
            lease_seconds=settings.analysis_worker_lease_seconds,
        ),
        housekeeping=housekeeping,
        housekeeping_interval_seconds=settings.api_batch_dispatch_interval_seconds,
    )


def start_metrics_server(port: int, token: str) -> ThreadingHTTPServer:
    """Eksport metryk workera (``GET /metrics`` z ``Authorization: Bearer <METRICS_TOKEN>``) — worker to osobny proces,
    więc jego liczniki (etapy, zadania, czas do pierwszej sekcji) nie są widoczne w ``/metrics`` API."""
    expected = f"Bearer {token}".encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - API ``http.server``
            if self.path.split("?")[0] != "/metrics":
                self.send_error(404)
                return
            presented = (self.headers.get("Authorization") or "").encode()
            if not hmac.compare_digest(presented, expected):
                self.send_response(401)
                self.send_header("WWW-Authenticate", "Bearer")
                self.end_headers()
                return
            body = metrics.render_metrics()
            self.send_response(200)
            self.send_header("Content-Type", metrics.METRICS_CONTENT_TYPE)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - cisza: brak tokenu w logach dostępu
            return

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)  # noqa: S104 - sieć wewnętrzna Compose, za tokenem
    threading.Thread(target=server.serve_forever, name="analysis-worker-metrics", daemon=True).start()
    return server


async def run_worker_forever() -> int:
    """Uruchamia pętlę do SIGTERM/SIGINT; trwające zadania wracają do kolejki (próba nie jest zużywana)."""
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop.set)
        except NotImplementedError:  # pragma: no cover - platformy bez obsługi sygnałów w pętli
            signal.signal(signum, lambda *_: loop.call_soon_threadsafe(stop.set))
    server = None
    token = settings.metrics_token.get_secret_value().strip() if settings.metrics_token is not None else ""
    if token and settings.analysis_worker_metrics_port:
        server = start_metrics_server(settings.analysis_worker_metrics_port, token)
    worker = build_worker()
    logger.info("analysis_worker_started worker_id=%s concurrency=%d", worker.worker_id, worker.config.concurrency)
    try:
        await worker.run(stop)
    finally:
        if server is not None:
            server.shutdown()
    logger.info("analysis_worker_stopped worker_id=%s", worker.worker_id)
    return 0
