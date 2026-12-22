"""Administracja kluczami API (#348, ADR-066): wydawanie, lista, zmiana limitów i odwołanie.

Wymaga ``X-Admin-Key`` (``ADMIN_API_KEYS``, fail closed). Pełny klucz jest zwracany raz, przy wydaniu; lista i odczyt pokazują
tylko metadane (``key_id``, zakresy, limity, daty) — nigdy klucz ani jego skrót. Operator z klucza administracyjnego trafia do
``created_by``/``revoked_by``.
"""

from __future__ import annotations

import asyncio
import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path

from app.core.access_control import AdminOperator
from app.core.rate_limit import rate_limit
from app.core.settings import settings
from app.modules.identity.application.api_keys import ApiKeyService, StoredApiKey
from app.modules.identity.composition import api_key_service
from app.modules.identity.domain.api_key import KeyLimits
from app.schemas.analyze import ErrorResponse
from app.schemas.public_api import ApiKeyCreate, ApiKeyInfo, ApiKeyIssued, ApiKeyUpdate

# Limit działa przed sprawdzeniem klucza administracyjnego, więc ogranicza też zgadywanie klucza.
_admin_limit = rate_limit(settings.rate_limit_data_per_minute, name="api_v1_admin")

router = APIRouter(
    prefix="/api/v1/admin/api-keys",
    tags=["api-keys"],
    dependencies=[Depends(_admin_limit)],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)

KeyIdPath = Annotated[str, Path(pattern=r"^[a-z0-9]{12}$", description="Publiczny identyfikator klucza (``key_id``).")]
Service = Annotated[ApiKeyService, Depends(api_key_service)]
_NOT_FOUND = "Klucz API nie istnieje."


def _info(stored: StoredApiKey) -> dict[str, object]:
    return {
        "key_id": stored.key_id,
        "name": stored.name,
        "scopes": list(stored.scopes),
        "rate_limit_per_minute": stored.limits.rate_limit_per_minute,
        "daily_quota": stored.limits.daily_quota,
        "max_active_jobs": stored.limits.max_active_jobs,
        "max_batch_items": stored.limits.max_batch_items,
        "created_at": stored.created_at,
        "created_by": stored.created_by,
        "expires_at": stored.expires_at,
        "revoked_at": stored.revoked_at,
        "revoked_by": stored.revoked_by,
        "last_used_at": stored.last_used_at,
    }


@router.post(
    "",
    status_code=201,
    response_model=ApiKeyIssued,
    description=(
        "Wydaje klucz API. Pola limitów pominięte dostają wartości domyślne z ustawień (``API_KEY_DEFAULT_*``). Odpowiedź niesie "
        "pełny klucz (``api_key``) JEDEN raz; w bazie zostaje wyłącznie jego skrót SHA-256."
    ),
)
async def issue_key(payload: ApiKeyCreate, operator: AdminOperator, service: Service) -> ApiKeyIssued:
    limits = KeyLimits(
        rate_limit_per_minute=payload.rate_limit_per_minute or settings.api_key_default_rate_limit_per_minute,
        daily_quota=settings.api_key_default_daily_quota if payload.daily_quota is None else payload.daily_quota,
        max_active_jobs=payload.max_active_jobs or settings.api_key_default_max_active_jobs,
        max_batch_items=payload.max_batch_items or settings.api_key_default_max_batch_items,
    )
    name = re.sub(r"\s+", " ", payload.name).strip()
    if not name:
        raise HTTPException(status_code=422, detail="Nazwa klucza nie może być pusta.")
    issued = await asyncio.to_thread(
        lambda: service.issue(
            name=name, scopes=list(payload.scopes), limits=limits, created_by=operator, expires_at=payload.expires_at
        )
    )
    return ApiKeyIssued(**_info(issued.stored), api_key=issued.secret_key)  # type: ignore[arg-type]


@router.get("", response_model=list[ApiKeyInfo], description="Lista kluczy (metadane, bez wartości kluczy).")
async def list_keys(_: AdminOperator, service: Service) -> list[ApiKeyInfo]:
    keys = await asyncio.to_thread(service.list_keys)
    return [ApiKeyInfo(**_info(key)) for key in keys]  # type: ignore[arg-type]


@router.patch(
    "/{key_id}",
    response_model=ApiKeyInfo,
    responses={404: {"model": ErrorResponse}},
    description="Zmienia zakresy, limity albo termin ważności klucza; działa od następnego żądania.",
)
async def update_key(key_id: KeyIdPath, payload: ApiKeyUpdate, _: AdminOperator, service: Service) -> ApiKeyInfo:
    current = await asyncio.to_thread(lambda: next((k for k in service.list_keys() if k.key_id == key_id), None))
    if current is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    limits = KeyLimits(
        rate_limit_per_minute=payload.rate_limit_per_minute or current.limits.rate_limit_per_minute,
        daily_quota=current.limits.daily_quota if payload.daily_quota is None else payload.daily_quota,
        max_active_jobs=payload.max_active_jobs or current.limits.max_active_jobs,
        max_batch_items=payload.max_batch_items or current.limits.max_batch_items,
    )
    updated = await asyncio.to_thread(
        lambda: service.update(
            key_id,
            scopes=list(payload.scopes) if payload.scopes is not None else None,
            limits=limits,
            expires_at=None if payload.clear_expiry else payload.expires_at,
            set_expires=payload.clear_expiry or payload.expires_at is not None,
        )
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return ApiKeyInfo(**_info(updated))  # type: ignore[arg-type]


@router.delete(
    "/{key_id}",
    response_model=ApiKeyInfo,
    responses={404: {"model": ErrorResponse}},
    description=(
        "Odwołuje klucz natychmiast (kolejne żądania: 401); oczekujące elementy jego partii są anulowane, trwające zadania "
        "dokończą się. Idempotentne: ponowne odwołanie zachowuje pierwszy czas i operatora."
    ),
)
async def revoke_key(key_id: KeyIdPath, operator: AdminOperator, service: Service) -> ApiKeyInfo:
    stored = await asyncio.to_thread(service.revoke, key_id, revoked_by=operator)
    if stored is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return ApiKeyInfo(**_info(stored))  # type: ignore[arg-type]
