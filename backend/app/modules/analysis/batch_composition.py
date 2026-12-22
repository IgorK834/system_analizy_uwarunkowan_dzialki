"""Root kompozycji analizy wsadowej i zleceń publicznego API (#348, ADR-066): ``BatchService`` na magazynie PostgreSQL."""

from __future__ import annotations

from app.core.settings import settings
from app.db.session import SessionLocal
from app.modules.analysis.application.batch import BatchService
from app.modules.analysis.infrastructure.batch_store import SqlBatchStore


def batch_service() -> BatchService:
    """Zależność FastAPI i dyspozytor workera (testy podmieniają ją przez ``dependency_overrides``)."""
    return BatchService(
        SqlBatchStore(SessionLocal),
        installation_max_items=settings.api_batch_max_items,
        max_attempts=settings.analysis_job_max_attempts,
    )
