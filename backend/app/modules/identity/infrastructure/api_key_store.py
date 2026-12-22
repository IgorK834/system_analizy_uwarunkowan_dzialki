"""Magazyn kluczy API w PostgreSQL (``api_keys``) — adapter portu ``ApiKeyStore`` (#348, ADR-066)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.identity.application.api_keys import StoredApiKey
from app.modules.identity.domain.api_key import GeneratedKey, KeyLimits

_COLUMNS = (
    "id, key_id, key_hash, name, scopes, rate_limit_per_minute, daily_quota, max_active_jobs, max_batch_items, "
    "created_at, created_by, expires_at, revoked_at, revoked_by, last_used_at"
)


def _stored(row: Any) -> StoredApiKey:
    return StoredApiKey(
        id=str(row.id),
        key_id=row.key_id,
        key_hash=row.key_hash,
        name=row.name,
        scopes=tuple(row.scopes),
        limits=KeyLimits(
            rate_limit_per_minute=row.rate_limit_per_minute,
            daily_quota=row.daily_quota,
            max_active_jobs=row.max_active_jobs,
            max_batch_items=row.max_batch_items,
        ),
        created_at=row.created_at,
        created_by=row.created_by,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        revoked_by=row.revoked_by,
        last_used_at=row.last_used_at,
    )


class SqlApiKeyStore:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def insert(
        self,
        generated: GeneratedKey,
        *,
        name: str,
        scopes: tuple[str, ...],
        limits: KeyLimits,
        created_by: str,
        expires_at: Any,
    ) -> StoredApiKey:
        with self._session_factory() as session:
            row = session.execute(
                text(
                    "INSERT INTO api_keys (key_id, key_hash, name, scopes, rate_limit_per_minute, daily_quota, "
                    "max_active_jobs, max_batch_items, created_by, expires_at) "
                    "VALUES (:key_id, :key_hash, :name, :scopes, :rate, :quota, :active, :batch, :by, :expires) "
                    f"RETURNING {_COLUMNS}"
                ),
                {
                    "key_id": generated.key_id,
                    "key_hash": generated.key_hash,
                    "name": name,
                    "scopes": list(scopes),
                    "rate": limits.rate_limit_per_minute,
                    "quota": limits.daily_quota,
                    "active": limits.max_active_jobs,
                    "batch": limits.max_batch_items,
                    "by": created_by,
                    "expires": expires_at,
                },
            ).one()
            session.commit()
            return _stored(row)

    def find_by_key_id(self, key_id: str) -> StoredApiKey | None:
        with self._session_factory() as session:
            row = session.execute(text(f"SELECT {_COLUMNS} FROM api_keys WHERE key_id = :k"), {"k": key_id}).first()
            return _stored(row) if row is not None else None

    def list_keys(self) -> list[StoredApiKey]:
        with self._session_factory() as session:
            rows = session.execute(text(f"SELECT {_COLUMNS} FROM api_keys ORDER BY created_at, key_id")).all()
            return [_stored(row) for row in rows]

    def revoke(self, key_id: str, *, revoked_by: str) -> StoredApiKey | None:
        """Odwołuje klucz (idempotentnie: ponowne odwołanie zachowuje pierwszy czas i operatora)."""
        with self._session_factory() as session:
            session.execute(
                text(
                    "UPDATE api_keys SET revoked_at = now(), revoked_by = :by WHERE key_id = :k AND revoked_at IS NULL"
                ),
                {"k": key_id, "by": revoked_by},
            )
            row = session.execute(text(f"SELECT {_COLUMNS} FROM api_keys WHERE key_id = :k"), {"k": key_id}).first()
            session.commit()
            return _stored(row) if row is not None else None

    def update(
        self,
        key_id: str,
        *,
        scopes: tuple[str, ...] | None,
        limits: KeyLimits | None,
        expires_at: Any,
        set_expires: bool,
    ) -> StoredApiKey | None:
        assignments: list[str] = []
        params: dict[str, Any] = {"k": key_id}
        if scopes is not None:
            assignments.append("scopes = :scopes")
            params["scopes"] = list(scopes)
        if limits is not None:
            assignments.append(
                "rate_limit_per_minute = :rate, daily_quota = :quota, max_active_jobs = :active, max_batch_items = :batch"
            )
            params.update(
                rate=limits.rate_limit_per_minute,
                quota=limits.daily_quota,
                active=limits.max_active_jobs,
                batch=limits.max_batch_items,
            )
        if set_expires:
            assignments.append("expires_at = :expires")
            params["expires"] = expires_at
        with self._session_factory() as session:
            if assignments:
                session.execute(text(f"UPDATE api_keys SET {', '.join(assignments)} WHERE key_id = :k"), params)  # noqa: S608
            row = session.execute(text(f"SELECT {_COLUMNS} FROM api_keys WHERE key_id = :k"), {"k": key_id}).first()
            session.commit()
            return _stored(row) if row is not None else None

    def touch_last_used(self, key_id: str) -> None:
        with self._session_factory() as session:
            session.execute(text("UPDATE api_keys SET last_used_at = now() WHERE key_id = :k"), {"k": key_id})
            session.commit()
