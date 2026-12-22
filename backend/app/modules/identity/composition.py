"""Root kompozycji modułu ``identity``: wiąże usługę kluczy API z magazynem w PostgreSQL (#348, ADR-066)."""

from __future__ import annotations

from app.db.session import SessionLocal
from app.modules.identity.application.api_keys import ApiKeyService
from app.modules.identity.infrastructure.api_key_store import SqlApiKeyStore


def api_key_service() -> ApiKeyService:
    """Zależność FastAPI (testy podmieniają ją przez ``dependency_overrides``)."""
    return ApiKeyService(SqlApiKeyStore(SessionLocal))
