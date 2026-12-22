"""Magazyn obserwacji w PostgreSQL (``watches``/``analysis_diffs``) — adapter portu ``WatchStore`` (#347, ADR-068).

Każda metoda to krótka transakcja na własnej sesji; czas liczy baza (``now()``), więc harmonogram nie zależy od zegarów hostów.
Zlecenie sprawdzenia (``dispatch``) wstawia zadanie do kolejki analiz i zapisuje je w obserwacji w jednej transakcji, pod blokadą
wiersza obserwacji (``FOR UPDATE SKIP LOCKED``): dwa workery nie zlecą dwóch sprawdzeń tej samej obserwacji. Zapis wyniku
(``record_check``) jest warunkowany numerem oczekującego zadania, więc obserwacja usunięta w międzyczasie albo odebrana przez
inny proces nie dostaje wyniku dwa razy.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import CursorResult, text
from sqlalchemy.orm import Session

from app.modules.analysis.application.jobs import empty_sections
from app.modules.watch.application.service import DiffRecord, PendingJob, WatchRecord

logger = logging.getLogger(__name__)

_COLUMNS = (
    "w.id, w.token_hash, w.parcel_identifier, w.label, w.status, w.paused_reason, w.interval_days, w.created_at, w.expires_at, "
    "w.next_check_at, w.last_check_at, w.last_outcome, w.last_detail, w.consecutive_failures, w.pending_job_id, "
    "w.pending_trigger, w.pending_since, w.pending_fingerprint, w.baseline, w.baseline_analysis_id, w.baseline_at, "
    "w.release_fingerprint, "
    "(SELECT count(*) FROM analysis_diffs d WHERE d.watch_id = w.id AND d.change_count > 0 AND d.seen_at IS NULL) AS unseen_count"
)
_ACTIVE_FILTER = "w.status = 'active' AND w.pending_trigger IS NULL AND (w.expires_at IS NULL OR w.expires_at > now())"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _record(row: Any) -> WatchRecord:
    return WatchRecord(
        id=str(row.id),
        parcel_identifier=row.parcel_identifier,
        label=row.label,
        status=row.status,
        paused_reason=row.paused_reason,
        interval_days=row.interval_days,
        created_at=row.created_at,
        expires_at=row.expires_at,
        next_check_at=row.next_check_at,
        last_check_at=row.last_check_at,
        last_outcome=row.last_outcome,
        last_detail=row.last_detail or {},
        consecutive_failures=row.consecutive_failures,
        pending_job_id=str(row.pending_job_id) if row.pending_job_id is not None else None,
        pending_trigger=row.pending_trigger,
        pending_since=row.pending_since,
        pending_fingerprint=row.pending_fingerprint,
        baseline=row.baseline or {},
        baseline_analysis_id=row.baseline_analysis_id,
        baseline_at=row.baseline_at,
        release_fingerprint=(row.release_fingerprint or None),
        token_hash=row.token_hash,
        unseen_count=int(row.unseen_count),
    )


def _diff(row: Any) -> DiffRecord:
    return DiffRecord(
        id=row.id,
        watch_id=str(row.watch_id),
        created_at=row.created_at,
        trigger=row.trigger,
        outcome=row.outcome,
        previous_analysis_id=row.previous_analysis_id,
        new_analysis_id=row.new_analysis_id,
        change_count=row.change_count,
        summary=row.summary,
        changes=row.changes or [],
        unverified=row.unverified or [],
        established=row.established or [],
        error_code=row.error_code,
        seen_at=row.seen_at,
    )


def _diff_filter(unseen_only: bool, with_changes_only: bool) -> str:
    clauses = ["watch_id = CAST(:w AS uuid)"]
    if unseen_only:
        clauses.append("seen_at IS NULL AND change_count > 0")
    if with_changes_only:
        clauses.append("change_count > 0")
    return " AND ".join(clauses)


def _rowcount(result: Any) -> int:
    return int(result.rowcount) if isinstance(result, CursorResult) else 0


class SqlWatchStore:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    # --- tworzenie i odczyt ----------------------------------------------------------------------------------------
    def insert(
        self,
        *,
        token_hash: str,
        parcel_identifier: str,
        label: str | None,
        interval_days: int,
        baseline: dict[str, Any],
        baseline_analysis_id: int,
        fingerprint: str | None,
        ttl_days: int,
    ) -> str:
        with self._session_factory() as session:
            watch_id = session.execute(
                text(
                    "INSERT INTO watches (token_hash, parcel_identifier, label, interval_days, next_check_at, expires_at, "
                    "baseline, baseline_analysis_id, release_fingerprint) VALUES (:hash, :parcel, :label, :days, "
                    "now() + make_interval(days => :days), now() + make_interval(days => :ttl), CAST(:baseline AS jsonb), "
                    ":analysis, :fingerprint) RETURNING id"
                ),
                {
                    "hash": token_hash,
                    "parcel": parcel_identifier,
                    "label": label,
                    "days": interval_days,
                    "ttl": ttl_days,
                    "baseline": _json(baseline),
                    "analysis": baseline_analysis_id,
                    "fingerprint": fingerprint,
                },
            ).scalar_one()
            session.commit()
            return str(watch_id)

    def get(self, watch_id: str) -> WatchRecord | None:
        try:
            with self._session_factory() as session:
                row = session.execute(
                    text(f"SELECT {_COLUMNS} FROM watches w WHERE w.id = CAST(:id AS uuid)"), {"id": watch_id}  # noqa: S608
                ).first()
        except Exception as exc:  # noqa: BLE001 - zły UUID itp.: jak brak obserwacji
            if "invalid input syntax" in str(exc).lower():
                return None
            raise
        return _record(row) if row is not None else None

    def touch(self, watch_id: str, ttl_days: int) -> None:
        with self._session_factory() as session:
            session.execute(
                text(
                    "UPDATE watches SET expires_at = now() + make_interval(days => :ttl) WHERE id = CAST(:id AS uuid) "
                    "AND (expires_at IS NULL OR expires_at < now() + make_interval(days => :ttl) - interval '1 day')"
                ),
                {"id": watch_id, "ttl": ttl_days},
            )
            session.commit()

    def delete(self, watch_id: str) -> bool:
        with self._session_factory() as session:
            deleted = _rowcount(session.execute(text("DELETE FROM watches WHERE id = CAST(:id AS uuid)"), {"id": watch_id}))
            session.commit()
            return bool(deleted)

    def count_active(self) -> int:
        with self._session_factory() as session:
            return int(session.execute(text("SELECT count(*) FROM watches WHERE status = 'active'")).scalar_one())

    def count_for_parcel(self, parcel_identifier: str) -> int:
        with self._session_factory() as session:
            return int(
                session.execute(
                    text("SELECT count(*) FROM watches WHERE parcel_identifier = :p"), {"p": parcel_identifier}
                ).scalar_one()
            )

    def update(
        self,
        watch_id: str,
        *,
        interval_days: int | None,
        label: str | None,
        set_label: bool,
        status: str | None,
        paused_reason: str | None,
    ) -> None:
        assignments: list[str] = []
        params: dict[str, Any] = {"id": watch_id}
        if interval_days is not None:
            assignments.append("interval_days = :days, next_check_at = LEAST(next_check_at, now() + make_interval(days => :days))")
            params["days"] = interval_days
        if set_label:
            assignments.append("label = :label")
            params["label"] = label
        if status is not None:
            assignments.append("status = :status, paused_reason = :reason")
            params["status"] = status
            params["reason"] = paused_reason
            if status == "active":
                # Wznowienie: zeruje licznik błędów i planuje sprawdzenie od teraz + interwał.
                assignments.append(
                    "consecutive_failures = 0, next_check_at = GREATEST(next_check_at, now())"
                )
        if not assignments:
            return
        with self._session_factory() as session:
            session.execute(
                text(f"UPDATE watches SET {', '.join(assignments)} WHERE id = CAST(:id AS uuid)"),  # noqa: S608
                params,
            )
            session.commit()

    # --- dziennik --------------------------------------------------------------------------------------------------
    def list_diffs(
        self, watch_id: str, *, unseen_only: bool, with_changes_only: bool, limit: int, offset: int
    ) -> list[DiffRecord]:
        where = _diff_filter(unseen_only, with_changes_only)
        with self._session_factory() as session:
            rows = session.execute(
                text(f"SELECT * FROM analysis_diffs WHERE {where} ORDER BY id DESC LIMIT :limit OFFSET :offset"),  # noqa: S608
                {"w": watch_id, "limit": limit, "offset": offset},
            ).all()
            return [_diff(row) for row in rows]

    def count_diffs(self, watch_id: str, *, unseen_only: bool, with_changes_only: bool) -> int:
        where = _diff_filter(unseen_only, with_changes_only)
        with self._session_factory() as session:
            return int(
                session.execute(text(f"SELECT count(*) FROM analysis_diffs WHERE {where}"), {"w": watch_id}).scalar_one()  # noqa: S608
            )

    def mark_seen(self, watch_id: str, up_to_id: int | None) -> int:
        with self._session_factory() as session:
            updated = _rowcount(session.execute(
                text(
                    "UPDATE analysis_diffs SET seen_at = now() WHERE watch_id = CAST(:w AS uuid) AND seen_at IS NULL "
                    "AND change_count > 0 AND (CAST(:upto AS bigint) IS NULL OR id <= CAST(:upto AS bigint))"
                ),
                {"w": watch_id, "upto": up_to_id},
            ))
            session.commit()
            return updated

    # --- harmonogram -----------------------------------------------------------------------------------------------
    def due(self, limit: int) -> list[WatchRecord]:
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    f"SELECT {_COLUMNS} FROM watches w WHERE {_ACTIVE_FILTER} AND w.next_check_at <= now() "  # noqa: S608
                    "ORDER BY w.next_check_at LIMIT :n"
                ),
                {"n": limit},
            ).all()
            return [_record(row) for row in rows]

    def idle_for_release_scan(self, min_recheck_hours: int, limit: int) -> list[WatchRecord]:
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    f"SELECT {_COLUMNS} FROM watches w WHERE {_ACTIVE_FILTER} "  # noqa: S608
                    "AND COALESCE(w.last_check_at, w.baseline_at) < now() - make_interval(hours => :h) "
                    "ORDER BY COALESCE(w.last_check_at, w.baseline_at) LIMIT :n"
                ),
                {"h": min_recheck_hours, "n": limit},
            ).all()
            return [_record(row) for row in rows]

    def checks_started_last_day(self) -> int:
        with self._session_factory() as session:
            return int(
                session.execute(
                    text(
                        "SELECT (SELECT count(*) FROM analysis_diffs WHERE created_at > now() - interval '24 hours' "
                        "AND trigger <> 'manual') + (SELECT count(*) FROM watches WHERE pending_trigger IS NOT NULL "
                        "AND pending_trigger <> 'manual')"
                    )
                ).scalar_one()
            )

    def seconds_since_last_dispatch(self, watch_id: str) -> float | None:
        with self._session_factory() as session:
            value = session.execute(
                text("SELECT EXTRACT(EPOCH FROM now() - last_dispatch_at) FROM watches WHERE id = CAST(:id AS uuid)"),
                {"id": watch_id},
            ).scalar_one_or_none()
            return float(value) if value is not None else None

    def dispatch(
        self,
        watch_id: str,
        *,
        request: dict[str, Any],
        trigger: str,
        priority: int,
        fingerprint: str | None,
        max_attempts: int,
        max_queue_depth: int,
    ) -> str | None:
        with self._session_factory() as session:
            locked = session.execute(
                text(
                    "SELECT id FROM watches WHERE id = CAST(:id AS uuid) AND pending_trigger IS NULL "
                    "FOR UPDATE SKIP LOCKED"
                ),
                {"id": watch_id},
            ).first()
            if locked is None:
                session.rollback()
                return None
            depth = int(
                session.execute(text("SELECT count(*) FROM analysis_jobs WHERE status IN ('queued', 'running')")).scalar_one()
            )
            if depth >= max_queue_depth:
                session.rollback()
                return None
            job_id = str(uuid.uuid4())
            session.execute(
                text(
                    "INSERT INTO analysis_jobs (id, request, force_refresh, request_id, max_attempts, sections, priority) "
                    "VALUES (CAST(:id AS uuid), CAST(:request AS jsonb), true, NULL, :max_attempts, CAST(:sections AS jsonb), "
                    ":priority)"
                ),
                {
                    "id": job_id,
                    "request": _json(request),
                    "max_attempts": max_attempts,
                    "sections": _json(empty_sections()),
                    "priority": priority,
                },
            )
            session.execute(
                text(
                    "UPDATE watches SET pending_job_id = CAST(:job AS uuid), pending_trigger = :trigger, pending_since = now(), "
                    "pending_fingerprint = :fingerprint, last_dispatch_at = now() WHERE id = CAST(:id AS uuid)"
                ),
                {"job": job_id, "trigger": trigger, "fingerprint": fingerprint, "id": watch_id},
            )
            session.commit()
            return job_id

    def pending(self, limit: int) -> list[tuple[WatchRecord, PendingJob]]:
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    f"SELECT {_COLUMNS}, j.status AS job_status, j.analysis_id AS job_analysis_id, "  # noqa: S608
                    "j.error_code AS job_error, EXTRACT(EPOCH FROM now() - w.pending_since) AS age "
                    "FROM watches w LEFT JOIN analysis_jobs j ON j.id = w.pending_job_id "
                    "WHERE w.pending_trigger IS NOT NULL ORDER BY w.pending_since LIMIT :n"
                ),
                {"n": limit},
            ).all()
            return [
                (
                    _record(row),
                    PendingJob(
                        job_id=str(row.pending_job_id),
                        status=row.job_status,
                        analysis_id=row.job_analysis_id,
                        error_code=row.job_error,
                        pending_age_seconds=float(row.age or 0.0),
                    ),
                )
                for row in rows
                if row.pending_job_id is not None
            ]

    def record_check(
        self,
        watch_id: str,
        job_id: str,
        *,
        outcome: str,
        trigger: str,
        previous_analysis_id: int | None,
        new_analysis_id: int | None,
        summary: str,
        changes: list[dict[str, Any]],
        unverified: list[dict[str, Any]],
        established: list[str],
        error_code: str | None,
        new_baseline: dict[str, Any] | None,
        next_check_delay_minutes: int | None,
        failures: int,
        pause_reason: str | None,
    ) -> bool:
        detail = {"summary": summary, "unverified": unverified, "error_code": error_code, "change_count": len(changes)}
        with self._session_factory() as session:
            updated = session.execute(
                text(
                    "UPDATE watches SET pending_job_id = NULL, pending_trigger = NULL, pending_since = NULL, "
                    "last_check_at = now(), last_outcome = :outcome, last_detail = CAST(:detail AS jsonb), "
                    "consecutive_failures = :failures, "
                    "next_check_at = now() + make_interval(mins => :delay), "
                    "baseline = COALESCE(CAST(:baseline AS jsonb), baseline), "
                    "baseline_analysis_id = CASE WHEN CAST(:baseline AS jsonb) IS NULL THEN baseline_analysis_id ELSE :new_id END, "
                    "baseline_at = CASE WHEN CAST(:baseline AS jsonb) IS NULL THEN baseline_at ELSE now() END, "
                    "release_fingerprint = CASE WHEN :outcome = 'failed' THEN release_fingerprint "
                    "ELSE COALESCE(pending_fingerprint, release_fingerprint) END, "
                    "pending_fingerprint = NULL, "
                    "status = CASE WHEN CAST(:pause AS text) IS NOT NULL THEN 'paused' ELSE status END, "
                    "paused_reason = CASE WHEN CAST(:pause AS text) IS NOT NULL THEN CAST(:pause AS text) ELSE paused_reason END "
                    "WHERE id = CAST(:id AS uuid) AND pending_job_id = CAST(:job AS uuid) RETURNING id"
                ),
                {
                    "id": watch_id,
                    "job": job_id,
                    "outcome": outcome,
                    "detail": _json(detail),
                    "failures": failures,
                    "delay": next_check_delay_minutes if next_check_delay_minutes is not None else 24 * 60,
                    "baseline": _json(new_baseline) if new_baseline is not None else None,
                    "new_id": new_analysis_id,
                    "pause": pause_reason,
                },
            ).first()
            if updated is None:
                session.rollback()
                return False
            session.execute(
                text(
                    "INSERT INTO analysis_diffs (watch_id, trigger, outcome, previous_analysis_id, new_analysis_id, job_id, "
                    "change_count, summary, changes, unverified, established, error_code) VALUES (CAST(:w AS uuid), :trigger, "
                    ":outcome, :prev, :new, CAST(:job AS uuid), :count, :summary, CAST(:changes AS jsonb), "
                    "CAST(:unverified AS jsonb), CAST(:established AS jsonb), :error)"
                ),
                {
                    "w": watch_id,
                    "trigger": trigger,
                    "outcome": outcome,
                    "prev": previous_analysis_id,
                    "new": new_analysis_id,
                    "job": job_id,
                    "count": len(changes),
                    "summary": summary,
                    "changes": _json(changes),
                    "unverified": _json(unverified),
                    "established": _json(established),
                    "error": error_code,
                },
            )
            session.commit()
            return True
