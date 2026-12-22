"""Wydawanie, uwierzytelnianie i odwoływanie kluczy API (#348, ADR-066).

Port ``ApiKeyStore`` jest zaimplementowany w ``infrastructure/api_key_store.py``. Usługa nie loguje wartości kluczy —
w logach i błędach pojawia się wyłącznie ``key_id``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Final, Protocol

from app.modules.identity.domain.api_key import (
    ApiPrincipal,
    GeneratedKey,
    KeyLimits,
    generate_key,
    matches_hash,
    parse_key_id,
    validate_scopes,
)

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]

AUTH_FAILURE_DETAIL: Final[str] = "Nieprawidłowy, wygasły albo odwołany klucz API."


class ApiKeyAuthError(Exception):
    """Brak ważnego klucza (401, ``WWW-Authenticate``); ``reason`` służy tylko logom i metrykom."""

    response_headers = {"WWW-Authenticate": "Bearer"}

    def __init__(self, reason: str) -> None:
        super().__init__(AUTH_FAILURE_DETAIL)
        self.reason = reason


class ApiKeyScopeError(Exception):
    """Klucz jest ważny, ale nie ma wymaganego zakresu (403)."""


@dataclass(frozen=True)
class StoredApiKey:
    id: str
    key_id: str
    key_hash: str
    name: str
    scopes: tuple[str, ...]
    limits: KeyLimits
    created_at: datetime
    created_by: str
    expires_at: datetime | None
    revoked_at: datetime | None
    revoked_by: str | None
    last_used_at: datetime | None

    def principal(self) -> ApiPrincipal:
        return ApiPrincipal(
            id=self.id, key_id=self.key_id, name=self.name, scopes=frozenset(self.scopes), limits=self.limits
        )


class ApiKeyStore(Protocol):
    def insert(
        self,
        generated: GeneratedKey,
        *,
        name: str,
        scopes: tuple[str, ...],
        limits: KeyLimits,
        created_by: str,
        expires_at: datetime | None,
    ) -> StoredApiKey: ...

    def find_by_key_id(self, key_id: str) -> StoredApiKey | None: ...

    def list_keys(self) -> list[StoredApiKey]: ...

    def revoke(self, key_id: str, *, revoked_by: str) -> StoredApiKey | None: ...

    def update(
        self, key_id: str, *, scopes: tuple[str, ...] | None, limits: KeyLimits | None, expires_at: datetime | None, set_expires: bool
    ) -> StoredApiKey | None: ...

    def touch_last_used(self, key_id: str) -> None: ...


@dataclass(frozen=True)
class IssuedKey:
    """Wynik wydania: ``secret_key`` istnieje tylko tu — nie da się go odczytać z bazy."""

    secret_key: str
    stored: StoredApiKey


class ApiKeyService:
    def __init__(self, store: ApiKeyStore, *, clock: Clock | None = None) -> None:
        self._store = store
        self._clock = clock or _utc_now

    def issue(
        self,
        *,
        name: str,
        scopes: list[str] | tuple[str, ...],
        limits: KeyLimits,
        created_by: str,
        expires_at: datetime | None = None,
    ) -> IssuedKey:
        limits.validate()
        checked_scopes = validate_scopes(scopes)
        generated = generate_key()
        stored = self._store.insert(
            generated, name=name, scopes=checked_scopes, limits=limits, created_by=created_by, expires_at=expires_at
        )
        logger.info("api_key_issued key_id=%s name=%s by=%s", stored.key_id, name, created_by)
        return IssuedKey(secret_key=generated.secret_key, stored=stored)

    def authenticate(self, presented: str | None) -> ApiPrincipal:
        """Zwraca klucz albo ``ApiKeyAuthError``; powody (brak, zły format, nieznany, odwołany, wygasły) są rozróżnione tylko w logu."""
        if not presented or not presented.strip():
            raise ApiKeyAuthError("missing")
        key_id = parse_key_id(presented)
        if key_id is None:
            raise ApiKeyAuthError("malformed")
        stored = self._store.find_by_key_id(key_id)
        if not matches_hash(presented, stored.key_hash if stored else None) or stored is None:
            raise ApiKeyAuthError("unknown")
        now = self._clock()
        if stored.revoked_at is not None:
            logger.info("api_key_rejected key_id=%s reason=revoked", key_id)
            raise ApiKeyAuthError("revoked")
        if stored.expires_at is not None and stored.expires_at <= now:
            logger.info("api_key_rejected key_id=%s reason=expired", key_id)
            raise ApiKeyAuthError("expired")
        if stored.last_used_at is None or (now - stored.last_used_at).total_seconds() > 60:
            self._store.touch_last_used(key_id)
        return stored.principal()

    def revoke(self, key_id: str, *, revoked_by: str) -> StoredApiKey | None:
        stored = self._store.revoke(key_id, revoked_by=revoked_by)
        if stored is not None:
            logger.info("api_key_revoked key_id=%s by=%s", key_id, revoked_by)
        return stored

    def list_keys(self) -> list[StoredApiKey]:
        return self._store.list_keys()

    def update(
        self,
        key_id: str,
        *,
        scopes: list[str] | None = None,
        limits: KeyLimits | None = None,
        expires_at: datetime | None = None,
        set_expires: bool = False,
    ) -> StoredApiKey | None:
        if limits is not None:
            limits.validate()
        checked = validate_scopes(scopes) if scopes is not None else None
        return self._store.update(key_id, scopes=checked, limits=limits, expires_at=expires_at, set_expires=set_expires)


def require_scope(principal: ApiPrincipal, scope: str) -> None:
    if not principal.has_scope(scope):
        raise ApiKeyScopeError(f"Klucz nie ma wymaganego zakresu {scope}.")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
