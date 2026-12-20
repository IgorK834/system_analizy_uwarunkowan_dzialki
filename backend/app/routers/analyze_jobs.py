"""Zadania analizy asynchronicznej: stan, strumień zdarzeń i anulowanie (#338, ADR-045).

``POST /analyze`` (``app/routers/analyze.py``) zleca zadanie i zwraca 202 z tokenem zadania. Odczyt i anulowanie wymagają tego
tokenu (ten sam model co analizy: ``X-Analysis-Token`` albo ``?access_token=``, 403 bez ważnego tokenu niezależnie od istnienia
zadania). Stan zadania nigdy nie jest publiczny — także częściowe wyniki.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Response
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.core.access_control import require_job_token
from app.core.rate_limit import rate_limit
from app.core.response_headers import SENSITIVE_RESPONSE_HEADERS
from app.core.settings import settings
from app.db.session import SessionLocal, get_db
from app.modules.analysis.application.jobs import JOB_TERMINAL_STATUSES
from app.modules.analysis.infrastructure.job_store import SqlAnalysisJobStore
from app.schemas.analysis_job import AnalysisJobStatus
from app.schemas.analyze import ErrorResponse
from app.services.analysis_jobs import build_job_status, get_job_store

router = APIRouter(prefix="/analyze/jobs", tags=["analyze"])

_job_limit = rate_limit(settings.rate_limit_job_poll_per_minute)

JobId = Annotated[str, Path(min_length=32, max_length=36, pattern=r"^[0-9a-fA-F-]+$", description="Identyfikator zadania (UUID).")]

_JOB_NOT_FOUND = "Zadanie analizy nie istnieje albo zostało usunięte."
_SSE_KEEPALIVE_SECONDS = 15.0
_SSE_POLL_SECONDS = 0.5


def _etag(version: int) -> str:
    return f'W/"{version}"'


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=_JOB_NOT_FOUND)


@router.get(
    "/{job_id}",
    response_model=AnalysisJobStatus,
    responses={
        304: {"description": "Stan nie zmienił się od wersji z ``If-None-Match``."},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
    dependencies=[Depends(_job_limit), Depends(require_job_token)],
    description=(
        "Stan zadania analizy: ``status`` (``queued|running|succeeded|failed|cancelled``), ``sections`` (status każdej sekcji "
        "postępu: ``pending|running|done|failed|cancelled``), ``partial_results`` (wyniki ukończonych sekcji), a po sukcesie "
        "``result`` (pełny ``AnalyzeResponse`` z tokenem analizy) albo po porażce ``error`` (kod, komunikat, ``request_id``, "
        "``http_status`` jak w odpowiedzi synchronicznej). Wymaga tokenu zadania z odpowiedzi 202 (nagłówek ``X-Analysis-Token`` "
        "albo ``access_token``); bez ważnego tokenu 403, niezależnie od istnienia zadania. ``ETag`` = wersja stanu; "
        "``If-None-Match`` daje 304 bez ciała, więc polling co sekundę nie przesyła wyników cząstkowych bez zmian."
    ),
)
def get_job(
    job_id: JobId,
    if_none_match: Annotated[str | None, Header()] = None,
    store: SqlAnalysisJobStore = Depends(get_job_store),
    db: Session = Depends(get_db),
) -> Response:
    record = store.get(str(uuid.UUID(job_id)))
    if record is None:
        raise _not_found()
    headers = {"ETag": _etag(record.version), **SENSITIVE_RESPONSE_HEADERS}
    if if_none_match is not None and if_none_match.strip() == _etag(record.version):
        return Response(status_code=304, headers=headers)
    body = build_job_status(record, db)
    return JSONResponse(body.model_dump(mode="json"), headers=headers)


@router.delete(
    "/{job_id}",
    response_model=AnalysisJobStatus,
    responses={403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
    dependencies=[Depends(_job_limit), Depends(require_job_token)],
    description=(
        "Anuluje zadanie. Kolejkowane kończy się od razu (``cancelled``); trwające dostaje flagę ``cancel_requested`` i worker "
        "przerywa je przy najbliższym zapisie postępu (zwykle < 1 s), po czym status to ``cancelled``. Zadanie zakończone "
        "(``succeeded``/``failed``/``cancelled``) zostaje bez zmian — wywołanie jest idempotentne i zwraca aktualny stan."
    ),
)
def cancel_job(
    job_id: JobId,
    store: SqlAnalysisJobStore = Depends(get_job_store),
    db: Session = Depends(get_db),
) -> Response:
    record = store.request_cancel(str(uuid.UUID(job_id)))
    if record is None:
        raise _not_found()
    body = build_job_status(record, db)
    return JSONResponse(
        body.model_dump(mode="json"), headers={"ETag": _etag(record.version), **SENSITIVE_RESPONSE_HEADERS}
    )


def _sse(event: str, data: object, event_id: int | None = None) -> bytes:
    lines = [f"event: {event}"]
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"data: {json.dumps(data, ensure_ascii=False)}")
    return ("\n".join(lines) + "\n\n").encode("utf-8")


async def _event_stream(job_id: str, store: SqlAnalysisJobStore, last_version: int | None) -> AsyncIterator[bytes]:
    """Strumień SSE: zdarzenie ``progress`` przy każdej zmianie wersji, ``done`` z pełnym wynikiem na końcu.

    Zdarzenia niosą ten sam kształt co ``GET /analyze/jobs/{id}`` (bez ``result`` do chwili ukończenia). Komentarz
    ``: keepalive`` co 15 s podtrzymuje połączenie za proxy; po ``ANALYSIS_JOB_SSE_MAX_SECONDS`` strumień się kończy
    i klient łączy się ponownie (``EventSource`` robi to sam, wznawiając od ``Last-Event-ID``).
    """
    started = time.monotonic()
    last_beat = started
    yield b"retry: 2000\n\n"
    while time.monotonic() - started < settings.analysis_job_sse_max_seconds:
        record = await asyncio.to_thread(store.get, job_id)
        if record is None:
            yield _sse("error", {"error": "JOB_NOT_FOUND", "detail": _JOB_NOT_FOUND})
            return
        terminal = record.status in JOB_TERMINAL_STATUSES
        if record.version != last_version or terminal:
            last_version = record.version

            def render() -> dict[str, object]:
                with SessionLocal() as session:
                    return build_job_status(record, session, include_result=terminal).model_dump(mode="json")

            payload = await asyncio.to_thread(render)
            yield _sse("done" if terminal else "progress", payload, record.version)
            last_beat = time.monotonic()
            if terminal:
                return
        elif time.monotonic() - last_beat >= _SSE_KEEPALIVE_SECONDS:
            yield b": keepalive\n\n"
            last_beat = time.monotonic()
        await asyncio.sleep(_SSE_POLL_SECONDS)


@router.get(
    "/{job_id}/events",
    responses={
        200: {"content": {"text/event-stream": {}}},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
    dependencies=[Depends(_job_limit), Depends(require_job_token)],
    description=(
        "Strumień zdarzeń SSE (``text/event-stream``) ze stanem zadania: ``progress`` przy każdej zmianie postępu, ``done`` "
        "(z pełnym wynikiem albo błędem) na końcu. Token zadania w nagłówku ``X-Analysis-Token`` albo ``?access_token=`` "
        "(``EventSource`` nie ustawia nagłówków). Interfejs aplikacji używa pollingu ``GET``; strumień jest dla skryptów i klientów, "
        "którym zależy na braku pollingu. Odpowiedź ma ``X-Accel-Buffering: no`` (nginx), a Caddy opróżnia strumień bez opóźnienia."
    ),
)
async def job_events(
    job_id: JobId,
    last_event_id: Annotated[str | None, Header()] = None,
    store: SqlAnalysisJobStore = Depends(get_job_store),
) -> StreamingResponse:
    canonical = str(uuid.UUID(job_id))
    record = await asyncio.to_thread(store.get, canonical)
    if record is None:
        raise _not_found()
    last_version = int(last_event_id) if last_event_id is not None and last_event_id.isdigit() else None
    return StreamingResponse(
        _event_stream(canonical, store, last_version),
        media_type="text/event-stream",
        headers={**SENSITIVE_RESPONSE_HEADERS, "X-Accel-Buffering": "no"},
    )
