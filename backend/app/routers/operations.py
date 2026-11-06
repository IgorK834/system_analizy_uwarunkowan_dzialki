"""Panel operacyjny importów (BK-806): dashboard, publikacja wydania i wycofanie — wyłącznie dla operatora z kluczem ``X-Admin-Key``.

Endpointy administracyjne są poza publicznym API analiz: bez skonfigurowanego ``ADMIN_API_KEYS`` są wyłączone (403, fail closed),
a każda operacja zapisu loguje operatora z klucza (nie pole wpisane przez wywołującego).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.access_control import AdminOperator
from app.core.rate_limit import rate_limit
from app.core.settings import settings
from app.db.session import get_db
from app.modules.imports.api.scheduler_cli import build_scheduler
from app.modules.imports.application.scheduler import AlertThresholds, RollbackError, build_import_dashboard
from app.modules.imports.composition import PostgresSchedulerRepository

logger = logging.getLogger(__name__)
# Limit działa przed sprawdzeniem klucza, więc ogranicza też zgadywanie klucza administracyjnego.
_operations_limit = rate_limit(settings.rate_limit_data_per_minute)
router = APIRouter(prefix="/api/v1/operations", tags=["operations"], dependencies=[Depends(_operations_limit)])

Source = Annotated[str, Query(pattern=r"^[a-z0-9_-]{2,64}$")]


class PublishRequest(BaseModel):
    source: str = Field(pattern=r"^[a-z0-9_-]{2,64}$")
    stage: Literal["pilot", "region", "national"]
    terc_prefix: str = Field(default="", max_length=7, pattern=r"^\d*$")
    note: str | None = Field(default=None, max_length=500)


class RollbackRequest(BaseModel):
    source: str = Field(pattern=r"^[a-z0-9_-]{2,64}$")
    to_release_id: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=3, max_length=500)


def _thresholds() -> AlertThresholds:
    return AlertThresholds(
        failing_partitions=settings.import_alert_failing_partitions,
        consecutive_failures=settings.import_alert_consecutive_failures,
        stale_after=timedelta(hours=settings.import_alert_stale_hours),
        min_coverage_pct=settings.import_alert_min_coverage_pct,
    )


@router.get("/imports", description="Panel importu: świeżość, pokrycie, opóźnienie, nieudane przebiegi, liczności i wydania.")
def imports_dashboard(operator: AdminOperator, db: Annotated[Session, Depends(get_db)], source: Source = "pog_app") -> dict[str, Any]:
    repo = PostgresSchedulerRepository(db)
    return build_import_dashboard(repo, source, datetime.now(timezone.utc), thresholds=_thresholds())


@router.post("/imports/publish", description="Atomowy manifest wydania; aktywny tylko przy komplecie sukcesów partycji etapu.")
def publish_release(payload: PublishRequest, operator: AdminOperator, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    repo = PostgresSchedulerRepository(db)
    expected = [p.key.teryt for p in repo.partitions(payload.source) if p.key.teryt.startswith(payload.terc_prefix)]
    manifest = build_scheduler(repo).publish_release(payload.source, payload.stage, expected, note=payload.note)
    logger.info("import_release_published operator=%s source=%s stage=%s manifest=%s active=%s",
                operator, payload.source, payload.stage, manifest.id, manifest.is_active)
    return {"manifest_id": manifest.id, "active": manifest.is_active, "complete": manifest.complete,
            "coverage_pct": manifest.coverage_pct, "status": manifest.status, "note": manifest.note}


@router.post("/imports/rollback", description="Wycofanie aktywnego wydania do poprzedniego kompletnego; historia zostaje.")
def rollback_release(payload: RollbackRequest, operator: AdminOperator, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    repo = PostgresSchedulerRepository(db)
    try:
        manifest = build_scheduler(repo).rollback(payload.source, payload.to_release_id, note=f"{operator}: {payload.reason}")
    except RollbackError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    logger.info("import_release_rolled_back operator=%s source=%s to=%s", operator, payload.source, manifest.id)
    return {"active_manifest_id": manifest.id, "stage": manifest.stage, "complete": manifest.complete}
