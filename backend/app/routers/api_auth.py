"""Uwierzytelnianie kluczem API dla publicznych endpointów ``/api/v1`` (#348, ADR-066).

Klucz przychodzi wyłącznie w nagłówku: ``Authorization: Bearer <klucz>`` (zalecane) albo ``X-API-Key``. Klucz w adresie
trafiałby do logów dostępu, historii przeglądarki i ``Referer``, więc żądanie z takim parametrem jest odrzucane (400),
zanim klucz zostanie przeczytany. Kolejność: limit per IP (przed kluczem, chroni przed zgadywaniem) → klucz → limit per klucz →
zakres. Wartość klucza nigdy nie trafia do logów ani komunikatów błędów.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from app.core.rate_limit import enforce_keyed_limit, rate_limit
from app.core.settings import settings
from app.modules.analysis.application.batch import SubmissionLimits
from app.modules.identity.application.api_keys import ApiKeyAuthError, ApiKeyScopeError, ApiKeyService, require_scope
from app.modules.identity.composition import api_key_service
from app.modules.identity.domain.api_key import ApiPrincipal

# Limit per IP działa przed sprawdzeniem klucza (``Depends`` w kolejności deklaracji), więc ogranicza też zgadywanie kluczy.
api_v1_ip_limit = rate_limit(settings.rate_limit_api_v1_per_minute, name="api_v1_ip")

_FORBIDDEN_QUERY_PARAMS = frozenset({"api_key", "apikey", "api-key", "key", "access_key", "x-api-key"})
_RATE_POLICY = "api_key"

_bearer = HTTPBearer(
    auto_error=False,
    scheme_name="ApiKeyBearer",
    description="Klucz API wydany przez operatora: ``Authorization: Bearer dzk_…`` (zalecane). Nie przekazuj klucza w adresie URL.",
)
_header_key = APIKeyHeader(
    name="X-API-Key", auto_error=False, scheme_name="ApiKeyHeader", description="Alternatywa dla ``Authorization: Bearer``."
)


def _presented_key(bearer: HTTPAuthorizationCredentials | None, x_api_key: str | None) -> str | None:
    if bearer is not None and bearer.credentials.strip():
        return bearer.credentials.strip()
    return x_api_key.strip() if x_api_key and x_api_key.strip() else None


async def authenticate(
    request: Request,
    service: Annotated[ApiKeyService, Depends(api_key_service)],
    bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
    x_api_key: Annotated[str | None, Depends(_header_key)] = None,
) -> ApiPrincipal:
    if any(name.lower() in _FORBIDDEN_QUERY_PARAMS for name in request.query_params):
        raise HTTPException(
            status_code=400,
            detail="Klucz API przekazuj w nagłówku Authorization albo X-API-Key, nigdy w adresie URL.",
        )
    principal = await asyncio.to_thread(service.authenticate, _presented_key(bearer, x_api_key))
    await enforce_keyed_limit(_RATE_POLICY, principal.id, principal.limits.rate_limit_per_minute)
    return principal


def require_api_scope(scope: str) -> Callable[..., Awaitable[ApiPrincipal]]:
    """Zależność: uwierzytelniony klucz z wymaganym zakresem (403 ``INSUFFICIENT_SCOPE`` bez niego)."""

    async def dependency(principal: Annotated[ApiPrincipal, Depends(authenticate)]) -> ApiPrincipal:
        require_scope(principal, scope)
        return principal

    return dependency


def require_api_scope_any() -> Callable[..., Awaitable[ApiPrincipal]]:
    """Zależność: dowolny ważny klucz (bez wymaganego zakresu) — np. odczyt własnego zużycia."""

    async def dependency(principal: Annotated[ApiPrincipal, Depends(authenticate)]) -> ApiPrincipal:
        return principal

    return dependency


def submission_limits(principal: ApiPrincipal) -> SubmissionLimits:
    return SubmissionLimits(
        daily_quota=principal.limits.daily_quota,
        max_active_jobs=principal.limits.max_active_jobs,
        max_batch_items=principal.limits.max_batch_items,
    )


__all__ = [
    "ApiKeyAuthError",
    "ApiKeyScopeError",
    "api_v1_ip_limit",
    "authenticate",
    "require_api_scope",
    "require_api_scope_any",
    "submission_limits",
]
