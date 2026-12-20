"""Kolejka przeglądu indeksu aktów MPZP (MP-06, ADR-037): lista wartości ``needs_review`` i decyzje przeglądu.

Tylko dla operatora z kluczem ``X-Admin-Key`` (jak panel importów BK-806): bez skonfigurowanego ``ADMIN_API_KEYS`` endpointy są
wyłączone (fail closed), a decyzja zapisuje w dzienniku operatora wyprowadzonego z klucza — nie pole wpisane przez wywołującego.
Limit zapytań działa przed sprawdzeniem klucza. UI przeglądu: ``frontend/app/operations/mpzp-review`` (#377).
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.access_control import AdminOperator
from app.core.rate_limit import rate_limit
from app.core.settings import settings
from app.db.session import get_db
from app.modules.planning.domain.mpzp_index import ReviewError
from app.modules.planning.infrastructure.mpzp_index_repository import PostgresMpzpIndexRepository
from app.services.mpzp_index import ReviewTargetError, review_counts, review_queue_entries, review_value
from app.services.mpzp_scan_crop import CropError, evidence_crop_png

logger = logging.getLogger(__name__)
_review_limit = rate_limit(settings.rate_limit_data_per_minute)
router = APIRouter(prefix="/api/v1/operations/mpzp-review", tags=["operations"], dependencies=[Depends(_review_limit)])


class ReviewRequest(BaseModel):
    action: Literal["approve", "reject", "correct", "reopen"]
    reason: str = Field(min_length=3, max_length=1000, description="Uzasadnienie decyzji (obowiązkowe).")
    normalized_value: float | str | None = Field(default=None, description="Poprawiona wartość (tylko dla ``correct``).")
    unit: str | None = Field(default=None, max_length=32)


@router.get("/queue", description="Wartości aktywnych wersji aktów ze statusem needs_review, z cytatem i miejscem w dokumencie.")
def review_queue(
    operator: AdminOperator,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    teryt_prefix: Annotated[str, Query(max_length=7, pattern=r"^\d*$")] = "",
    sort: Annotated[Literal["default", "page_quality", "act_traffic"], Query(description="default: akt/strefa; page_quality: najsłabsza strona skanu najpierw; act_traffic: najczęściej zgłaszany akt najpierw.")] = "default",
) -> dict[str, Any]:
    entries = review_queue_entries(db, limit=limit, offset=offset, teryt_prefix=teryt_prefix, sort=sort)
    return {"entries": [asdict(item) for item in entries], "counts": review_counts(db)}


@router.post("/values/{value_id}/decision", description="Zatwierdź, odrzuć, popraw albo otwórz ponownie wartość; uzasadnienie obowiązkowe.")
def decide(value_id: int, payload: ReviewRequest, operator: AdminOperator, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    correction = None
    if payload.action == "correct":
        correction = {"normalized_value": payload.normalized_value}
        if payload.unit is not None:
            correction["unit"] = payload.unit
    try:
        result = review_value(db, value_id, action=payload.action, actor=operator, reason=payload.reason, correction=correction)
    except ReviewTargetError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ReviewError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    logger.info("mpzp_index_review operator=%s value=%s action=%s to=%s", operator, value_id, payload.action, result["to_status"])
    return result


@router.get(
    "/values/{value_id}/evidence.png",
    description=(
        "MP-08: wycinek obrazu strony skanu z wartością (pas pełnej szerokości strony wokół ``evidence_region``). "
        "Dokument jest pobierany ponownie i musi mieć skrót wersji; obraz nie jest zapisywany."
    ),
    response_class=Response,
)
async def evidence_image(value_id: int, operator: AdminOperator, db: Annotated[Session, Depends(get_db)]) -> Response:
    source = PostgresMpzpIndexRepository(db).value_evidence_source(value_id)
    try:
        image = await evidence_crop_png(source)
    except CropError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    logger.info("mpzp_index_evidence_image operator=%s value=%s bytes=%s", operator, value_id, len(image))
    return Response(content=image, media_type="image/png", headers={"Cache-Control": "no-store"})

