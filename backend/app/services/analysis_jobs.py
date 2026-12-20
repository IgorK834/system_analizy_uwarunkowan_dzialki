"""Zlecanie i odczyt zadań analizy asynchronicznej (#338, ADR-045): spoiwo między routerem a kolejką w PostgreSQL."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Final

from sqlalchemy.orm import Session

from app.core.settings import settings
from app.db.session import SessionLocal
from app.models.analysis import Analysis
from app.modules.analysis.application.jobs import SECTION_KEYS, SECTION_LABELS
from app.modules.analysis.infrastructure.job_store import JobRecord, SqlAnalysisJobStore
from app.schemas.analysis_job import (
    AnalysisJobError,
    AnalysisJobSectionState,
    AnalysisJobStatus,
)
from app.services.analysis_retention import touch_analysis
from app.services.persistence import build_analyze_response_from_analysis

JOBS_PATH: Final[str] = "/analyze/jobs"


class QueueFullError(Exception):
    """Kolejka zadań osiągnęła ``ANALYSIS_JOB_QUEUE_MAX_DEPTH`` (503 z ``Retry-After``)."""

    response_headers = {"Retry-After": "5"}


def job_store() -> SqlAnalysisJobStore:
    return SqlAnalysisJobStore(SessionLocal, queue_timeout_seconds=settings.analysis_job_queue_timeout_seconds)


def get_job_store() -> SqlAnalysisJobStore:
    """Zależność FastAPI (testy podmieniają ją na magazyn z własną sesją)."""
    return job_store()


def _parse_dt(value: object) -> datetime | None:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def build_job_status(record: JobRecord, db: Session | None, *, include_result: bool = True) -> AnalysisJobStatus:
    """Widok API zadania; wynik końcowy jest odtwarzany z zapisanej analizy (jak ``GET /analyze/{id}``)."""
    sections = []
    for key in SECTION_KEYS:
        raw = record.sections.get(key) or {}
        sections.append(
            AnalysisJobSectionState(
                key=key,
                label=SECTION_LABELS[key],
                status=raw.get("status", "pending"),
                started_at=_parse_dt(raw.get("started_at")),
                finished_at=_parse_dt(raw.get("finished_at")),
            )
        )
    result = None
    error = None
    if record.status == "succeeded" and include_result and db is not None and record.analysis_id is not None:
        analysis = db.get(Analysis, record.analysis_id)
        if analysis is not None:
            result = build_analyze_response_from_analysis(analysis, db)
            touch_analysis(db, record.analysis_id)
        else:  # retencja usunęła analizę przed odczytem zadania
            error = AnalysisJobError(
                error="ANALYSIS_EXPIRED",
                detail="Wynik analizy wygasł i został usunięty.",
                request_id=record.request_id,
                http_status=404,
            )
    elif record.status == "failed":
        error = AnalysisJobError(
            error=record.error_code or "INTERNAL_ERROR",
            detail=record.error_detail or "Analiza nie powiodła się.",
            request_id=record.request_id,
            http_status=record.error_status or 500,
        )
    return AnalysisJobStatus(
        job_id=record.id,
        status=record.status,  # type: ignore[arg-type]
        sections=sections,
        partial_results=record.partials or {},
        version=record.version,
        analysis_id=record.analysis_id,
        result=result,
        error=error,
        cancel_requested=record.cancel_requested,
        attempts=record.attempts,
        created_at=record.created_at,
        started_at=record.started_at,
        first_section_at=record.first_section_at,
        finished_at=record.finished_at,
    )
