"""Repozytorium PostgreSQL harmonogramu importu (BK-806): partycje, dzierżawy, manifesty wydań i pamięć alertów.

Dzierżawa partycji to wiersz ``import_partitions`` (``lease_owner``/``lease_until``) przejmowany jednym atomowym ``UPDATE`` pod
``FOR UPDATE SKIP LOCKED`` i dodatkową blokadą doradczą ``pg_try_advisory_xact_lock`` per ``źródło+TERYT``; wygasła dzierżawa
(zabity proces) jest przejmowana przez inny proces, z zachowanym checkpointem.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import text
from sqlalchemy.engine import CursorResult, RowMapping
from sqlalchemy.orm import Session

from app.modules.imports.application.scheduler import ManifestRecord, PartitionOutcome, RollbackError
from app.modules.imports.domain.scheduler import (
    AlertDecision,
    AlertMemory,
    AlertObservation,
    ManifestDecision,
    PartitionKey,
    PartitionRecord,
)

_PARTITION_COLUMNS = (
    "source, teryt, status, lease_owner, lease_until, checkpoint, attempts, consecutive_failures, next_attempt_at, "
    "last_attempt_at, last_success_at, last_error_code, content_sha256, item_count, bytes_downloaded, failed_runs_total"
)


def _affected_rows(result: Any) -> int:
    """Liczba wierszy objętych instrukcją DML (``Session.execute`` zwraca ``CursorResult``, typowany szerzej jako ``Result``)."""
    return int(cast("CursorResult[Any]", result).rowcount or 0)


def _partition(row: RowMapping) -> PartitionRecord:
    return PartitionRecord(
        key=PartitionKey(row["source"], row["teryt"]), status=row["status"], lease_owner=row["lease_owner"],
        lease_until=row["lease_until"], checkpoint=row["checkpoint"], attempts=row["attempts"],
        consecutive_failures=row["consecutive_failures"], next_attempt_at=row["next_attempt_at"],
        last_attempt_at=row["last_attempt_at"], last_success_at=row["last_success_at"],
        last_error_code=row["last_error_code"], content_sha256=row["content_sha256"], item_count=row["item_count"],
        bytes_downloaded=row["bytes_downloaded"], failed_runs_total=row["failed_runs_total"],
    )


def _manifest(row: RowMapping) -> ManifestRecord:
    return ManifestRecord(
        id=row["id"], source=row["source"], stage=row["stage"], status=row["status"], is_active=row["is_active"],
        complete=row["complete"], expected=row["expected_partitions"], succeeded=row["succeeded_partitions"],
        coverage_pct=float(row["coverage_pct"]), partitions=row["partitions"], manifest_sha256=row["manifest_sha256"],
        previous_id=row["previous_manifest_id"], created_at=row["created_at"], note=row["note"],
    )


class PostgresSchedulerRepository:
    """Implementacja ``SchedulerRepository``; każda metoda zapisująca commituje własną transakcję (krótka, atomowa)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # --- partycje ---------------------------------------------------------------------------------------------------

    def ensure_partitions(self, source: str, teryts: Sequence[str]) -> int:
        result = self._session.execute(
            text(
                "INSERT INTO import_partitions (source, teryt) SELECT :source, unnest(CAST(:teryts AS text[])) "
                "ON CONFLICT DO NOTHING"
            ),
            {"source": source, "teryts": list(dict.fromkeys(teryts))},
        )
        self._session.commit()
        return _affected_rows(result)

    def claim(
        self, source: str, worker: str, now: datetime, lease_seconds: int, limit: int, refresh_after: timedelta
    ) -> list[PartitionRecord]:
        rows = self._session.execute(
            text(
                f"""
                WITH due AS (
                    SELECT source, teryt FROM import_partitions
                    WHERE source = :source AND (
                          status = 'idle'
                       OR (status = 'failed' AND (next_attempt_at IS NULL OR next_attempt_at <= :now))
                       OR (status = 'succeeded' AND last_success_at <= :now - make_interval(secs => :refresh))
                       OR (status = 'running' AND lease_until < :now)
                    )
                    ORDER BY (status = 'running') DESC, last_attempt_at NULLS FIRST, teryt
                    LIMIT :limit FOR UPDATE SKIP LOCKED
                )
                UPDATE import_partitions p
                   SET status = 'running', lease_owner = :worker, lease_until = :until,
                       attempts = p.attempts + 1, last_attempt_at = :now
                  FROM due
                 WHERE p.source = due.source AND p.teryt = due.teryt
                   AND pg_try_advisory_xact_lock(hashtext('import-partition:' || p.source || ':' || p.teryt))
                RETURNING {', '.join('p.' + c.strip() for c in _PARTITION_COLUMNS.split(','))}
                """
            ),
            {
                "source": source, "worker": worker, "now": now, "until": now + timedelta(seconds=lease_seconds),
                "limit": limit, "refresh": refresh_after.total_seconds(),
            },
        ).mappings().all()
        self._session.commit()
        return [_partition(row) for row in rows]

    def save_checkpoint(self, key: PartitionKey, worker: str, data: dict[str, Any], now: datetime, lease_seconds: int) -> bool:
        result = self._session.execute(
            text(
                "UPDATE import_partitions SET checkpoint = CAST(:cp AS jsonb), lease_until = :until "
                "WHERE source = :source AND teryt = :teryt AND lease_owner = :worker AND status = 'running' "
                "AND lease_until >= :now"
            ),
            {"cp": json.dumps(data), "until": now + timedelta(seconds=lease_seconds), "source": key.source,
             "teryt": key.teryt, "worker": worker, "now": now},
        )
        self._session.commit()
        return _affected_rows(result) > 0

    def release(self, key: PartitionKey, worker: str) -> None:
        self._session.execute(
            text(
                "UPDATE import_partitions SET status = CASE WHEN last_success_at IS NOT NULL THEN 'succeeded' ELSE 'idle' END, "
                "lease_owner = NULL, lease_until = NULL, attempts = GREATEST(attempts - 1, 0) "
                "WHERE source = :source AND teryt = :teryt AND lease_owner = :worker AND status = 'running'"
            ),
            {"source": key.source, "teryt": key.teryt, "worker": worker},
        )
        self._session.commit()

    def complete(self, key: PartitionKey, worker: str, now: datetime, outcome: PartitionOutcome, *, unchanged: bool) -> bool:
        result = self._session.execute(
            text(
                "UPDATE import_partitions SET status = 'succeeded', lease_owner = NULL, lease_until = NULL, checkpoint = NULL, "
                "consecutive_failures = 0, next_attempt_at = NULL, last_error_code = NULL, last_success_at = :now, "
                "content_sha256 = :sha, item_count = :items, bytes_downloaded = :bytes "
                "WHERE source = :source AND teryt = :teryt AND lease_owner = :worker AND status = 'running'"
            ),
            {"now": now, "sha": outcome.content_sha256, "items": outcome.item_count, "bytes": outcome.bytes_downloaded,
             "source": key.source, "teryt": key.teryt, "worker": worker},
        )
        self._session.commit()
        return _affected_rows(result) > 0

    def fail(
        self, key: PartitionKey, worker: str, now: datetime, code: str, next_attempt_at: datetime | None, *, blocked: bool
    ) -> bool:
        result = self._session.execute(
            text(
                "UPDATE import_partitions SET status = :status, lease_owner = NULL, lease_until = NULL, "
                "consecutive_failures = consecutive_failures + 1, failed_runs_total = failed_runs_total + 1, "
                "last_error_code = :code, next_attempt_at = :next "
                "WHERE source = :source AND teryt = :teryt AND lease_owner = :worker AND status = 'running'"
            ),
            {"status": "blocked" if blocked else "failed", "code": code, "next": next_attempt_at, "source": key.source,
             "teryt": key.teryt, "worker": worker},
        )
        self._session.commit()
        return _affected_rows(result) > 0

    def partitions(self, source: str) -> list[PartitionRecord]:
        rows = self._session.execute(
            text(f"SELECT {_PARTITION_COLUMNS} FROM import_partitions WHERE source = :source ORDER BY teryt"), {"source": source}
        ).mappings().all()
        return [_partition(row) for row in rows]

    # --- manifesty --------------------------------------------------------------------------------------------------

    def active_manifest(self, source: str) -> ManifestRecord | None:
        row = self._session.execute(
            text("SELECT * FROM import_release_manifests WHERE source = :source AND is_active"), {"source": source}
        ).mappings().first()
        return _manifest(row) if row else None

    def manifests(self, source: str, limit: int) -> list[ManifestRecord]:
        rows = self._session.execute(
            text("SELECT * FROM import_release_manifests WHERE source = :source ORDER BY id DESC LIMIT :limit"),
            {"source": source, "limit": limit},
        ).mappings().all()
        return [_manifest(row) for row in rows]

    def save_manifest(
        self, source: str, stage: str, decision: ManifestDecision, partitions: dict[str, dict[str, Any]], sha: str,
        *, activate: bool, note: str | None,
    ) -> ManifestRecord:
        previous = None
        if activate:
            previous = self._session.execute(
                text("SELECT id FROM import_release_manifests WHERE source = :source AND is_active FOR UPDATE"), {"source": source}
            ).scalar()
            self._session.execute(
                text("UPDATE import_release_manifests SET is_active = false, status = 'superseded' WHERE source = :source AND is_active"),
                {"source": source},
            )
        row = self._session.execute(
            text(
                "INSERT INTO import_release_manifests (source, stage, status, is_active, complete, expected_partitions, "
                "succeeded_partitions, coverage_pct, partitions, manifest_sha256, previous_manifest_id, note) "
                "VALUES (:source, :stage, :status, :active, :complete, :expected, :succeeded, :coverage, "
                "CAST(:partitions AS jsonb), :sha, :previous, :note) RETURNING *"
            ),
            {"source": source, "stage": stage, "status": "active" if activate else "partial", "active": activate,
             "complete": decision.complete, "expected": decision.expected, "succeeded": decision.succeeded,
             "coverage": decision.coverage_pct, "partitions": json.dumps(partitions), "sha": sha, "previous": previous,
             "note": note},
        ).mappings().one()
        self._session.commit()
        return _manifest(row)

    def rollback(self, source: str, to_manifest_id: int | None, note: str | None) -> ManifestRecord:
        active = self._session.execute(
            text("SELECT * FROM import_release_manifests WHERE source = :source AND is_active FOR UPDATE"), {"source": source}
        ).mappings().first()
        if active is None:
            self._session.rollback()
            raise RollbackError("Brak aktywnego wydania — nie ma czego wycofywać.")
        target = self._session.execute(
            text(
                "SELECT * FROM import_release_manifests WHERE source = :source AND complete AND NOT is_active AND id <> :active "
                + ("AND id = :target " if to_manifest_id is not None else "AND id < :active ")
                + "ORDER BY id DESC LIMIT 1"
            ),
            {"source": source, "active": active["id"], "target": to_manifest_id},
        ).mappings().first()
        if target is None:
            self._session.rollback()
            raise RollbackError("Brak wcześniejszego kompletnego wydania, do którego można wrócić.")
        self._session.execute(
            text("UPDATE import_release_manifests SET is_active = false, status = 'rolled_back', note = COALESCE(:note, note) WHERE id = :id"),
            {"id": active["id"], "note": note},
        )
        restored = self._session.execute(
            text("UPDATE import_release_manifests SET is_active = true, status = 'active' WHERE id = :id RETURNING *"), {"id": target["id"]}
        ).mappings().one()
        self._session.commit()
        return _manifest(restored)

    # --- alerty -----------------------------------------------------------------------------------------------------

    def alert_memory(self, key: str) -> AlertMemory | None:
        row = self._session.execute(
            text("SELECT alert_key, state, fingerprint, last_emitted_at, emit_count, last_value FROM import_alert_state WHERE alert_key = :k"), {"k": key}
        ).mappings().first()
        if row is None:
            return None
        return AlertMemory(row["alert_key"], row["state"], row["fingerprint"], row["last_emitted_at"], row["emit_count"], row["last_value"])

    def save_alert(self, observation: AlertObservation, decision: AlertDecision, now: datetime) -> None:
        self._session.execute(
            text(
                "INSERT INTO import_alert_state (alert_key, state, fingerprint, first_seen_at, last_emitted_at, emit_count, last_value) "
                "VALUES (:k, :state, :fp, :now, CASE WHEN :emit THEN :now END, CASE WHEN :emit THEN 1 ELSE 0 END, CAST(:val AS jsonb)) "
                "ON CONFLICT (alert_key) DO UPDATE SET state = EXCLUDED.state, fingerprint = EXCLUDED.fingerprint, "
                "first_seen_at = CASE WHEN import_alert_state.state = 'ok' AND EXCLUDED.state <> 'ok' THEN :now ELSE import_alert_state.first_seen_at END, "
                "last_emitted_at = CASE WHEN :emit THEN :now ELSE import_alert_state.last_emitted_at END, "
                "emit_count = import_alert_state.emit_count + CASE WHEN :emit THEN 1 ELSE 0 END, last_value = EXCLUDED.last_value"
            ),
            {"k": observation.key, "state": observation.state, "fp": observation.fingerprint, "now": now,
             "emit": decision.emit, "val": json.dumps(dict(observation.value), default=str)},
        )
        self._session.commit()
