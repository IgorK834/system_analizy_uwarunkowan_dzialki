"""Zapis partii i zleceń publicznego API w PostgreSQL (``api_batches``/``api_jobs``) — #348, ADR-066.

Każda operacja zapisu bierze blokadę wiersza klucza (``SELECT … FOR UPDATE`` na ``api_keys``): sprawdzenie dobowego budżetu,
limitu aktywnych zadań i idempotencji oraz wstawienie wierszy to jedna transakcja szeregowana per klucz, więc równoległe
żądania z wielu procesów nie przekraczają limitów. Czas liczy baza (``now()``).

Dyspozytor (``dispatch_pending``) wstawia oczekujące elementy partii do ``analysis_jobs`` (priorytet 1) w granicach limitu
aktywnych zadań klucza i głębokości kolejki; wiersze oczekujących elementów blokuje ``FOR UPDATE SKIP LOCKED``, więc kilka
workerów dyspozytorów nie zdubluje zlecenia. Element klucza odwołanego albo wygasłego jest anulowany, nie wykonywany.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.analysis.application.batch import (
    STATUS_EXPIRED,
    STATUS_PENDING,
    STATUS_REJECTED,
    ApiConcurrencyLimitError,
    ApiQuotaExceededError,
    BatchItemView,
    BatchView,
    IdempotencyConflictError,
    ItemError,
    KeyUsage,
    PreparedItem,
    SingleSubmission,
    SubmissionLimits,
)
from app.modules.analysis.infrastructure.job_store import SqlAnalysisJobStore

logger = logging.getLogger(__name__)

_PENDING = (
    "job_id IS NULL AND dispatched_at IS NULL AND rejected_code IS NULL AND cancelled_at IS NULL"
)
_QUOTA_COUNTED = (
    "created_at > now() - interval '24 hours' AND rejected_code IS NULL "
    "AND NOT (cancelled_at IS NOT NULL AND dispatched_at IS NULL)"
)
_ACTIVE_SQL = text(
    "SELECT count(*) FROM api_jobs j JOIN analysis_jobs a ON a.id = j.job_id "
    "WHERE j.api_key_id = :k AND a.status IN ('queued', 'running')"
)
_QUOTA_SQL = text(f"SELECT count(*) FROM api_jobs WHERE api_key_id = :k AND {_QUOTA_COUNTED}")  # noqa: S608
_QUOTA_RETRY_SQL = text(
    f"SELECT COALESCE(EXTRACT(EPOCH FROM (min(created_at) + interval '24 hours' - now())), 0) "  # noqa: S608
    f"FROM api_jobs WHERE api_key_id = :k AND {_QUOTA_COUNTED}"
)


def _json(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)


class SqlBatchStore:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    # --- wspólne ---------------------------------------------------------------------------------------------------
    @staticmethod
    def _lock_key(session: Session, api_key_id: str) -> None:
        session.execute(text("SELECT id FROM api_keys WHERE id = :k FOR UPDATE"), {"k": api_key_id}).one()

    @staticmethod
    def _check_quota(session: Session, api_key_id: str, limits: SubmissionLimits, needed: int) -> None:
        used = int(session.execute(_QUOTA_SQL, {"k": api_key_id}).scalar_one())
        if used + needed > limits.daily_quota:
            retry = int(session.execute(_QUOTA_RETRY_SQL, {"k": api_key_id}).scalar_one() or 0)
            raise ApiQuotaExceededError(
                f"Dobowy budżet analiz klucza (limit {limits.daily_quota}) nie pozwala na {needed} analiz; "
                f"wykorzystano {used} w ostatnich 24 godzinach.",
                retry_after=retry,
            )

    # --- zapis -----------------------------------------------------------------------------------------------------
    def create_batch(
        self,
        api_key_id: str,
        limits: SubmissionLimits,
        items: list[PreparedItem],
        *,
        label: str | None,
        idempotency_key: str | None,
        request_sha256: str,
        request_id: str | None,
    ) -> tuple[str, bool]:
        with self._session_factory() as session:
            self._lock_key(session, api_key_id)
            if idempotency_key is not None:
                existing = session.execute(
                    text("SELECT id, request_sha256 FROM api_batches WHERE api_key_id = :k AND idempotency_key = :i"),
                    {"k": api_key_id, "i": idempotency_key},
                ).first()
                if existing is not None:
                    if existing.request_sha256 != request_sha256:
                        raise IdempotencyConflictError("Idempotency-Key został już użyty z inną partią.")
                    return str(existing.id), True
            accepted = sum(1 for item in items if item.rejected_code is None)
            self._check_quota(session, api_key_id, limits, accepted)
            batch_id = session.execute(
                text(
                    "INSERT INTO api_batches (api_key_id, idempotency_key, request_sha256, label, item_count) "
                    "VALUES (:k, :i, :h, :label, :n) RETURNING id"
                ),
                {"k": api_key_id, "i": idempotency_key, "h": request_sha256, "label": label, "n": len(items)},
            ).scalar_one()
            session.execute(
                text(
                    "INSERT INTO api_jobs (api_key_id, batch_id, item_index, item_ref, parcel_identifier, request, "
                    "request_id, rejected_code, rejected_detail) "
                    "VALUES (:k, :b, :idx, :ref, :pid, CAST(:request AS jsonb), :rid, :code, :detail)"
                ),
                [
                    {
                        "k": api_key_id,
                        "b": batch_id,
                        "idx": item.index,
                        "ref": item.ref,
                        "pid": item.parcel_identifier,
                        "request": _json(item.request),
                        "rid": request_id,
                        "code": item.rejected_code,
                        "detail": item.rejected_detail,
                    }
                    for item in items
                ],
            )
            session.commit()
            return str(batch_id), False

    def create_single(
        self,
        api_key_id: str,
        limits: SubmissionLimits,
        request: dict[str, Any],
        *,
        idempotency_key: str | None,
        request_sha256: str,
        request_id: str | None,
        max_attempts: int,
    ) -> SingleSubmission:
        with self._session_factory() as session:
            self._lock_key(session, api_key_id)
            if idempotency_key is not None:
                existing = session.execute(
                    text(
                        "SELECT id, request_sha256, job_id, created_at FROM api_jobs "
                        "WHERE api_key_id = :k AND batch_id IS NULL AND idempotency_key = :i"
                    ),
                    {"k": api_key_id, "i": idempotency_key},
                ).first()
                if existing is not None:
                    if existing.request_sha256 != request_sha256:
                        raise IdempotencyConflictError("Idempotency-Key został już użyty z inną analizą.")
                    if existing.job_id is not None:
                        return SingleSubmission(str(existing.job_id), existing.created_at, True)
                    # Zadanie usunęła retencja: klucz idempotencji wygasł razem z nim, zlecenie liczy się od nowa.
                    session.execute(text("DELETE FROM api_jobs WHERE id = :id"), {"id": existing.id})
            active = int(session.execute(_ACTIVE_SQL, {"k": api_key_id}).scalar_one())
            if active >= limits.max_active_jobs:
                raise ApiConcurrencyLimitError(
                    f"Klucz ma już {active} aktywnych zadań (limit {limits.max_active_jobs}); poczekaj na ich zakończenie."
                )
            self._check_quota(session, api_key_id, limits, 1)
            job_id = SqlAnalysisJobStore.enqueue_in_session(
                session, request, force_refresh=False, request_id=request_id, max_attempts=max_attempts, priority=0
            )
            created = session.execute(
                text(
                    "INSERT INTO api_jobs (api_key_id, request, request_sha256, idempotency_key, request_id, job_id, dispatched_at) "
                    "VALUES (:k, CAST(:request AS jsonb), :h, :i, :rid, :job, now()) RETURNING created_at"
                ),
                {"k": api_key_id, "request": _json(request), "h": request_sha256, "i": idempotency_key, "rid": request_id, "job": job_id},
            ).scalar_one()
            session.commit()
            return SingleSubmission(job_id, created, False)

    # --- odczyt ------------------------------------------------------------------------------------------------------
    def owns_job(self, api_key_id: str, job_id: str) -> bool:
        with self._session_factory() as session:
            return (
                session.execute(
                    text("SELECT 1 FROM api_jobs WHERE job_id = CAST(:j AS uuid) AND api_key_id = :k"),
                    {"j": job_id, "k": api_key_id},
                ).first()
                is not None
            )

    def usage(self, api_key_id: str, limits: SubmissionLimits) -> KeyUsage:
        with self._session_factory() as session:
            used = int(session.execute(_QUOTA_SQL, {"k": api_key_id}).scalar_one())
            active = int(session.execute(_ACTIVE_SQL, {"k": api_key_id}).scalar_one())
        return KeyUsage(used_last_24h=used, daily_quota=limits.daily_quota, active_jobs=active, max_active_jobs=limits.max_active_jobs)

    def get_batch(self, api_key_id: str, batch_id: str) -> BatchView | None:
        with self._session_factory() as session:
            batch = session.execute(
                text("SELECT id, label, created_at FROM api_batches WHERE id = CAST(:b AS uuid) AND api_key_id = :k"),
                {"b": batch_id, "k": api_key_id},
            ).first()
            if batch is None:
                return None
            rows = session.execute(
                text(
                    "SELECT j.item_index, j.item_ref, j.parcel_identifier, j.job_id, j.dispatched_at, j.cancelled_at, "
                    "j.rejected_code, j.rejected_detail, a.status AS job_status, a.analysis_id, a.error_code, a.error_status, "
                    "a.error_detail, a.sections "
                    "FROM api_jobs j LEFT JOIN analysis_jobs a ON a.id = j.job_id "
                    "WHERE j.batch_id = :b ORDER BY j.item_index"
                ),
                {"b": batch.id},
            ).all()
        return BatchView(id=str(batch.id), label=batch.label, created_at=batch.created_at, items=[_item(row) for row in rows])

    def cancel_batch(self, api_key_id: str, batch_id: str) -> BatchView | None:
        with self._session_factory() as session:
            owned = session.execute(
                text("SELECT id FROM api_batches WHERE id = CAST(:b AS uuid) AND api_key_id = :k"), {"b": batch_id, "k": api_key_id}
            ).first()
            if owned is None:
                return None
            session.execute(
                text(f"UPDATE api_jobs SET cancelled_at = now() WHERE batch_id = :b AND {_PENDING}"),  # noqa: S608
                {"b": owned.id},
            )
            active_jobs = session.execute(
                text(
                    "SELECT a.id FROM api_jobs j JOIN analysis_jobs a ON a.id = j.job_id "
                    "WHERE j.batch_id = :b AND a.status IN ('queued', 'running')"
                ),
                {"b": owned.id},
            ).all()
            session.commit()
        job_store = SqlAnalysisJobStore(self._session_factory)
        for row in active_jobs:
            job_store.request_cancel(str(row.id))
        return self.get_batch(api_key_id, batch_id)

    # --- dyspozytor ----------------------------------------------------------------------------------------------------
    def dispatch_pending(self, *, max_queue_depth: int, max_attempts: int) -> int:
        with self._session_factory() as session:
            key_ids = [
                row.api_key_id
                for row in session.execute(
                    text(f"SELECT DISTINCT api_key_id FROM api_jobs WHERE {_PENDING} LIMIT 50")  # noqa: S608
                ).all()
            ]
        dispatched = 0
        for key_id in key_ids:
            with self._session_factory() as session:
                key = session.execute(
                    text(
                        "SELECT max_active_jobs, revoked_at IS NOT NULL AS revoked, "
                        "(expires_at IS NOT NULL AND expires_at <= now()) AS expired "
                        "FROM api_keys WHERE id = :k FOR UPDATE SKIP LOCKED"
                    ),
                    {"k": key_id},
                ).first()
                if key is None:
                    continue
                if key.revoked or key.expired:
                    session.execute(
                        text(f"UPDATE api_jobs SET cancelled_at = now() WHERE api_key_id = :k AND {_PENDING}"),  # noqa: S608
                        {"k": key_id},
                    )
                    session.commit()
                    continue
                active = int(session.execute(_ACTIVE_SQL, {"k": key_id}).scalar_one())
                depth = int(
                    session.execute(text("SELECT count(*) FROM analysis_jobs WHERE status IN ('queued', 'running')")).scalar_one()
                )
                room = min(key.max_active_jobs - active, max_queue_depth - depth)
                if room <= 0:
                    session.rollback()
                    continue
                pending = session.execute(
                    text(
                        f"SELECT id, request, request_id FROM api_jobs WHERE api_key_id = :k AND {_PENDING} "  # noqa: S608
                        "ORDER BY id LIMIT :room FOR UPDATE SKIP LOCKED"
                    ),
                    {"k": key_id, "room": room},
                ).all()
                for row in pending:
                    job_id = SqlAnalysisJobStore.enqueue_in_session(
                        session, row.request, force_refresh=False, request_id=row.request_id, max_attempts=max_attempts, priority=1
                    )
                    session.execute(
                        text("UPDATE api_jobs SET job_id = CAST(:j AS uuid), dispatched_at = now() WHERE id = :id"),
                        {"j": job_id, "id": row.id},
                    )
                session.commit()
                dispatched += len(pending)
        return dispatched


def _item(row: Any) -> BatchItemView:
    base: dict[str, Any] = {
        "index": row.item_index,
        "ref": row.item_ref,
        "parcel_identifier": row.parcel_identifier,
        "job_id": str(row.job_id) if row.job_id is not None else None,
    }
    if row.rejected_code is not None:
        return BatchItemView(**base, status=STATUS_REJECTED, error=ItemError(row.rejected_code, row.rejected_detail or "", 422))
    if row.job_id is None:
        if row.cancelled_at is not None:
            return BatchItemView(**base, status="cancelled")
        if row.dispatched_at is not None:
            return _expired(base)
        return BatchItemView(**base, status=STATUS_PENDING)
    if row.job_status is None:  # wiersz zadania usunięty (nie powinno się zdarzyć przy ``ON DELETE SET NULL``)
        return _expired(base)
    status: str = row.job_status
    error = None
    analysis_id = row.analysis_id
    if status == "failed":
        error = ItemError(row.error_code or "INTERNAL_ERROR", row.error_detail or "Analiza nie powiodła się.", row.error_status)
    elif status == "succeeded" and analysis_id is None:  # retencja usunęła analizę po sukcesie zadania
        return _expired(base)
    return BatchItemView(**base, status=status, analysis_id=analysis_id, error=error, sections=row.sections or {})


def _expired(base: dict[str, Any]) -> BatchItemView:
    return BatchItemView(
        **base,
        status=STATUS_EXPIRED,
        error=ItemError("RESULT_EXPIRED", "Wynik zadania został usunięty przez retencję; zleć analizę ponownie.", 404),
    )

