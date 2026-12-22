"""Kolejka zadań analizy w PostgreSQL (``analysis_jobs``, ``FOR UPDATE SKIP LOCKED``) — #338, ADR-045.

Adapter portu ``JobStore`` dla workera oraz operacje strony API (``enqueue``, ``get``, ``request_cancel``). Każda metoda to
jedna krótka transakcja na własnej sesji; czas bierze baza (``now()``), więc dzierżawy nie zależą od zegarów hostów.

* **Dzierżawa i ogrodzenie:** worker przedłuża dzierżawę przy każdym zapisie postępu. Zapisy workera są warunkowane
  ``worker_id`` i numerem próby (``attempts``), więc proces, któremu odebrano zadanie (dzierżawa wygasła, ktoś inny je
  wznowił), nie nadpisze cudzego wyniku — ``tick``/``complete`` zwracają wtedy ``alive=False``/``False``.
* **Awaria procesu:** zadanie ``running`` z wygasłą dzierżawą wraca do kolejki (kolejna próba, od zera), a po wyczerpaniu
  ``max_attempts`` kończy się ``failed`` z kodem ``WORKER_LOST``. Anulowane zadanie z wygasłą dzierżawą kończy się ``cancelled``.
* **Brak workera:** zadanie ``queued`` starsze niż limit oczekiwania kończy się ``failed``/``QUEUE_TIMEOUT`` (sprawdzane przy
  odbiorze zadań i przy odczycie przez API, więc działa także, gdy żaden worker nie żyje).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.analysis.application.jobs import (
    ERROR_QUEUE_TIMEOUT,
    ERROR_WORKER_LOST,
    ClaimedAnalysisJob,
    JobFailure,
    JobTick,
    Snapshot,
    empty_sections,
)

_QUEUE_TIMEOUT_DETAIL = "Zadanie analizy nie zostało podjęte w wyznaczonym czasie. Spróbuj ponownie za chwilę."
_WORKER_LOST_DETAIL = "Proces wykonujący analizę został przerwany. Uruchom analizę ponownie."


@dataclass(frozen=True)
class JobRecord:
    """Odczyt zadania dla API (bez wewnętrznych pól dzierżawy)."""

    id: str
    status: str
    request: dict[str, Any]
    force_refresh: bool
    sections: dict[str, Any]
    partials: dict[str, Any]
    version: int
    analysis_id: int | None
    error_code: str | None
    error_status: int | None
    error_detail: str | None
    request_id: str | None
    attempts: int
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None
    first_section_at: datetime | None
    finished_at: datetime | None


_RECORD_COLUMNS = (
    "id, status, request, force_refresh, sections, partials, version, analysis_id, error_code, error_status, "
    "error_detail, request_id, attempts, cancel_requested, created_at, started_at, first_section_at, finished_at"
)


def _record(row: Any) -> JobRecord:
    return JobRecord(
        id=str(row.id),
        status=row.status,
        request=row.request,
        force_refresh=row.force_refresh,
        sections=row.sections,
        partials=row.partials,
        version=row.version,
        analysis_id=row.analysis_id,
        error_code=row.error_code,
        error_status=row.error_status,
        error_detail=row.error_detail,
        request_id=row.request_id,
        attempts=row.attempts,
        cancel_requested=row.cancel_requested,
        created_at=row.created_at,
        started_at=row.started_at,
        first_section_at=row.first_section_at,
        finished_at=row.finished_at,
    )


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class SqlAnalysisJobStore:
    """Implementacja ``JobStore`` na sesjach SQLAlchemy (fabryka sesji wstrzykiwana — testy podają własną)."""

    def __init__(self, session_factory: Callable[[], Session], *, queue_timeout_seconds: float = 300.0) -> None:
        self._session_factory = session_factory
        self._queue_timeout_seconds = queue_timeout_seconds

    # --- strona API ---------------------------------------------------------------------------------------------
    def enqueue(
        self,
        request: dict[str, Any],
        *,
        force_refresh: bool,
        request_id: str | None,
        max_attempts: int,
        priority: int = 0,
    ) -> str:
        with self._session_factory() as session:
            job_id = self.enqueue_in_session(
                session, request, force_refresh=force_refresh, request_id=request_id, max_attempts=max_attempts, priority=priority
            )
            session.commit()
        return job_id

    @staticmethod
    def enqueue_in_session(
        session: Session,
        request: dict[str, Any],
        *,
        force_refresh: bool,
        request_id: str | None,
        max_attempts: int,
        priority: int = 0,
    ) -> str:
        """Wstawia zadanie w transakcji wywołującego (bez ``commit``) — publiczne API wiąże je z kluczem w jednej transakcji (#348)."""
        job_id = uuid.uuid4()
        session.execute(
            text(
                "INSERT INTO analysis_jobs (id, request, force_refresh, request_id, max_attempts, sections, priority) "
                "VALUES (:id, CAST(:request AS jsonb), :force, :request_id, :max_attempts, CAST(:sections AS jsonb), :priority)"
            ),
            {
                "id": job_id,
                "request": _json(request),
                "force": force_refresh,
                "request_id": request_id,
                "max_attempts": max_attempts,
                "sections": _json(empty_sections()),
                "priority": priority,
            },
        )
        return str(job_id)

    def queue_depth(self) -> int:
        with self._session_factory() as session:
            return int(
                session.execute(text("SELECT count(*) FROM analysis_jobs WHERE status IN ('queued', 'running')")).scalar_one()
            )

    def get(self, job_id: str) -> JobRecord | None:
        parsed = _parse_uuid(job_id)
        if parsed is None:
            return None
        with self._session_factory() as session:
            self._expire_stale_queued(session, parsed)
            row = session.execute(
                text(f"SELECT {_RECORD_COLUMNS} FROM analysis_jobs WHERE id = :id"), {"id": parsed}
            ).first()
            session.commit()
            return _record(row) if row is not None else None

    def request_cancel(self, job_id: str) -> JobRecord | None:
        """Anuluje zadanie: kolejkowane (albo bez żywego workera) od razu, trwające — flagą, którą worker zauważy przy zapisie postępu."""
        parsed = _parse_uuid(job_id)
        if parsed is None:
            return None
        with self._session_factory() as session:
            cancelled = session.execute(
                text(
                    "UPDATE analysis_jobs SET status = 'cancelled', cancel_requested = true, finished_at = now(), "
                    "updated_at = now(), version = version + 1, lease_until = NULL "
                    "WHERE id = :id AND (status = 'queued' OR (status = 'running' AND lease_until < now())) "
                    "RETURNING id"
                ),
                {"id": parsed},
            ).first()
            if cancelled is None:
                session.execute(
                    text(
                        "UPDATE analysis_jobs SET cancel_requested = true, updated_at = now(), version = version + 1 "
                        "WHERE id = :id AND status = 'running' AND NOT cancel_requested"
                    ),
                    {"id": parsed},
                )
            session.commit()
        return self.get(job_id)

    def _expire_stale_queued(self, session: Session, job_id: uuid.UUID | None = None) -> int:
        where = "AND id = :id" if job_id is not None else ""
        params: dict[str, Any] = {"timeout": self._queue_timeout_seconds, "code": ERROR_QUEUE_TIMEOUT, "detail": _QUEUE_TIMEOUT_DETAIL}
        if job_id is not None:
            params["id"] = job_id
        result = session.execute(
            text(
                "UPDATE analysis_jobs SET status = 'failed', error_code = :code, error_status = 503, error_detail = :detail, "
                "finished_at = now(), updated_at = now(), version = version + 1 "
                f"WHERE status = 'queued' AND created_at < now() - make_interval(secs => :timeout) {where}"
            ),
            params,
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    # --- strona workera -----------------------------------------------------------------------------------------
    def claim_next(self, *, worker_id: str, lease_seconds: float) -> ClaimedAnalysisJob | None:
        with self._session_factory() as session:
            self._expire_stale_queued(session)
            while True:
                row = session.execute(
                    text(
                        "SELECT id, status, attempts, max_attempts, cancel_requested FROM analysis_jobs "
                        "WHERE status = 'queued' OR (status = 'running' AND lease_until < now()) "
                        "ORDER BY priority, created_at LIMIT 1 FOR UPDATE SKIP LOCKED"
                    )
                ).first()
                if row is None:
                    session.commit()
                    return None
                if row.status == "running" and row.cancel_requested:
                    self._finish_orphan(session, row.id, "cancelled", None)
                    continue
                if row.status == "running" and row.attempts >= row.max_attempts:
                    self._finish_orphan(session, row.id, "failed", JobFailure(ERROR_WORKER_LOST, 503, _WORKER_LOST_DETAIL))
                    continue
                claimed = session.execute(
                    text(
                        "UPDATE analysis_jobs SET status = 'running', attempts = attempts + 1, worker_id = :worker, "
                        "lease_until = now() + make_interval(secs => :lease), started_at = COALESCE(started_at, now()), "
                        "sections = CAST(:sections AS jsonb), partials = '{}'::jsonb, first_section_at = NULL, "
                        "updated_at = now(), version = version + 1 "
                        "WHERE id = :id RETURNING id, request, force_refresh, attempts, request_id, created_at"
                    ),
                    {"id": row.id, "worker": worker_id, "lease": lease_seconds, "sections": _json(empty_sections())},
                ).one()
                session.commit()
                return ClaimedAnalysisJob(
                    job_id=str(claimed.id),
                    request=claimed.request,
                    force_refresh=claimed.force_refresh,
                    attempt=claimed.attempts,
                    request_id=claimed.request_id,
                    created_at=claimed.created_at,
                )

    @staticmethod
    def _finish_orphan(session: Session, job_id: uuid.UUID, status: str, failure: JobFailure | None) -> None:
        session.execute(
            text(
                "UPDATE analysis_jobs SET status = :status, error_code = :code, error_status = :http, error_detail = :detail, "
                "finished_at = now(), updated_at = now(), version = version + 1, lease_until = NULL WHERE id = :id"
            ),
            {
                "id": job_id,
                "status": status,
                "code": failure.code if failure else None,
                "http": failure.http_status if failure else None,
                "detail": failure.detail if failure else None,
            },
        )

    def tick(
        self, job: ClaimedAnalysisJob, *, worker_id: str, lease_seconds: float, snapshot: Snapshot | None
    ) -> JobTick:
        params: dict[str, Any] = {"id": _parse_uuid(job.job_id), "worker": worker_id, "attempt": job.attempt, "lease": lease_seconds}
        if snapshot is None:
            statement = (
                "UPDATE analysis_jobs SET lease_until = now() + make_interval(secs => :lease) "
                "WHERE id = :id AND status = 'running' AND worker_id = :worker AND attempts = :attempt "
                "RETURNING cancel_requested"
            )
        else:
            sections, partials, first_section_at = snapshot
            params.update(sections=_json(sections), partials=_json(partials), first=first_section_at)
            statement = (
                "UPDATE analysis_jobs SET lease_until = now() + make_interval(secs => :lease), "
                "sections = CAST(:sections AS jsonb), partials = CAST(:partials AS jsonb), "
                "first_section_at = COALESCE(first_section_at, CAST(:first AS timestamptz)), "
                "updated_at = now(), version = version + 1 "
                "WHERE id = :id AND status = 'running' AND worker_id = :worker AND attempts = :attempt "
                "RETURNING cancel_requested"
            )
        with self._session_factory() as session:
            row = session.execute(text(statement), params).first()
            session.commit()
        if row is None:
            return JobTick(alive=False)
        return JobTick(alive=True, cancel=bool(row.cancel_requested))

    def check(self, job: ClaimedAnalysisJob, *, worker_id: str) -> JobTick:
        """Odczyt bez zapisu: czy zadanie nadal należy do workera i czy zażądano anulowania."""
        with self._session_factory() as session:
            row = session.execute(
                text(
                    "SELECT cancel_requested FROM analysis_jobs "
                    "WHERE id = :id AND status = 'running' AND worker_id = :worker AND attempts = :attempt"
                ),
                {"id": _parse_uuid(job.job_id), "worker": worker_id, "attempt": job.attempt},
            ).first()
        if row is None:
            return JobTick(alive=False)
        return JobTick(alive=True, cancel=bool(row.cancel_requested))

    def _finalize(
        self,
        job: ClaimedAnalysisJob,
        worker_id: str,
        snapshot: Snapshot,
        *,
        status: str,
        analysis_id: int | None = None,
        failure: JobFailure | None = None,
    ) -> bool:
        sections, partials, first_section_at = snapshot
        with self._session_factory() as session:
            row = session.execute(
                text(
                    "UPDATE analysis_jobs SET status = :status, analysis_id = :analysis_id, error_code = :code, "
                    "error_status = :http, error_detail = :detail, sections = CAST(:sections AS jsonb), "
                    "partials = CAST(:partials AS jsonb), "
                    "first_section_at = COALESCE(first_section_at, CAST(:first AS timestamptz), "
                    "CASE WHEN :status = 'succeeded' THEN now() END), "
                    "finished_at = now(), lease_until = NULL, updated_at = now(), version = version + 1 "
                    "WHERE id = :id AND status = 'running' AND worker_id = :worker AND attempts = :attempt RETURNING id"
                ),
                {
                    "id": _parse_uuid(job.job_id),
                    "worker": worker_id,
                    "attempt": job.attempt,
                    "status": status,
                    "analysis_id": analysis_id,
                    "code": failure.code if failure else None,
                    "http": failure.http_status if failure else None,
                    "detail": failure.detail if failure else None,
                    "sections": _json(sections),
                    "partials": _json(partials),
                    "first": first_section_at,
                },
            ).first()
            session.commit()
        return row is not None

    def complete(self, job: ClaimedAnalysisJob, *, worker_id: str, analysis_id: int | None, snapshot: Snapshot) -> bool:
        return self._finalize(job, worker_id, snapshot, status="succeeded", analysis_id=analysis_id)

    def fail(self, job: ClaimedAnalysisJob, *, worker_id: str, failure: JobFailure, snapshot: Snapshot) -> bool:
        return self._finalize(job, worker_id, snapshot, status="failed", failure=failure)

    def mark_cancelled(self, job: ClaimedAnalysisJob, *, worker_id: str, snapshot: Snapshot) -> bool:
        return self._finalize(job, worker_id, snapshot, status="cancelled")

    def release(self, job: ClaimedAnalysisJob, *, worker_id: str) -> bool:
        """Oddaje zadanie do kolejki (łagodne zatrzymanie workera): próba nie liczy się do limitu."""
        with self._session_factory() as session:
            row = session.execute(
                text(
                    "UPDATE analysis_jobs SET status = 'queued', attempts = GREATEST(attempts - 1, 0), worker_id = NULL, "
                    "lease_until = NULL, updated_at = now(), version = version + 1 "
                    "WHERE id = :id AND status = 'running' AND worker_id = :worker AND attempts = :attempt RETURNING id"
                ),
                {"id": _parse_uuid(job.job_id), "worker": worker_id, "attempt": job.attempt},
            ).first()
            session.commit()
        return row is not None


def _parse_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return None
