"""Repozytorium PostgreSQL indeksu offline aktów MPZP (MP-06, ADR-037).

Zapis wersji jest jedną transakcją: poprzednia aktywna wersja przechodzi w ``superseded``, nowa (albo reaktywowana,
gdy dokument wrócił do znanego odcisku) staje się jedyną ``active`` — gwarantuje to częściowy indeks unikalny.
Każda metoda zapisująca commituje własną transakcję, a odczyt analizy nie blokuje zapisu wsadowego.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, cast

from sqlalchemy import text
from sqlalchemy.engine import CursorResult, RowMapping
from sqlalchemy.orm import Session

from app.modules.planning.domain.mpzp_index import (
    ActIndexSpec,
    AmendingDocument,
    ReadingFacts,
    ReviewDecision,
    ReviewedSnapshot,
    canonical_conditions,
    normalize_quote,
    unverified_since_after_failure,
)


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _rows(result: Any) -> int:
    return int(cast("CursorResult[Any]", result).rowcount or 0)


@dataclass(frozen=True)
class IndexedAct:
    id: int
    act_key: str
    teryt: str | None
    document_url: str
    title: str | None
    last_checked_at: datetime | None
    consecutive_failures: int = 0
    unverified_since: datetime | None = None


@dataclass(frozen=True)
class IndexedVersion:
    id: int
    act_id: int
    act_key: str
    document_sha256: str
    document_url: str
    parser_mode: str
    parser_version: str
    parse_status: str
    parse_warnings: list[dict[str, Any]]
    result_payload: dict[str, Any]
    ru_dates: dict[str, Any]
    amending_documents: tuple[AmendingDocument, ...]
    status: str
    read_at: datetime
    media_type: str | None = None
    extraction_method: str | None = None
    invalidation_reason: str | None = None
    unverified_since: datetime | None = None
    consecutive_failures: int = 0


@dataclass(frozen=True)
class IndexedValue:
    id: int
    ordinal: int
    parameter_name: str
    payload: dict[str, Any]
    review_status: str
    review_flags: tuple[str, ...]
    contract_status: str | None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_reason: str | None = None
    correction: dict[str, Any] | None = None
    carried_from_value_id: int | None = None


@dataclass(frozen=True)
class IndexedZone:
    id: int
    zone_symbol: str
    zone_payload: dict[str, Any]
    parameter_statuses: list[dict[str, Any]] | None
    values: tuple[IndexedValue, ...] = ()


@dataclass(frozen=True)
class JournalEntry:
    """Wpis dziennika decyzji zapisywany razem z wartością (np. przeniesienie przeglądu na nową wersję)."""

    action: str
    from_status: str
    to_status: str
    actor: str
    reason: str
    correction: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class ValueToStore:
    parameter_name: str
    payload: dict[str, Any]
    review_status: str
    review_flags: tuple[str, ...]
    contract_status: str | None = None
    value_number: float | None = None
    value_text: str | None = None
    unit: str | None = None
    raw_value: str | None = None
    conditions: Sequence[Mapping[str, Any]] = ()
    value_kind: str = "unconditional"
    page_number: int | None = None
    quote: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    block_id: str | None = None
    scope_kind: str | None = None
    confidence: float | None = None
    # Przegląd przeniesiony z poprzedniej wersji aktu: odnośnik do decyzji źródłowej i jej ślad (kto, kiedy, dlaczego).
    carried_from_value_id: int | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_reason: str | None = None
    correction: Mapping[str, Any] | None = None
    journal: Sequence[JournalEntry] = ()


@dataclass(frozen=True)
class ZoneToStore:
    zone_symbol: str
    zone_payload: Mapping[str, Any] = field(default_factory=dict)
    parameter_statuses: Sequence[Mapping[str, Any]] | None = None
    values: Sequence[ValueToStore] = field(default_factory=tuple)


@dataclass(frozen=True)
class VersionToStore:
    fingerprint: str
    document_sha256: str
    document_url: str
    parser_mode: str
    parser_version: str
    parse_status: str
    parse_warnings: Sequence[Mapping[str, Any]]
    result_payload: Mapping[str, Any]
    ru_dates: Mapping[str, Any]
    amending_documents: Sequence[AmendingDocument]
    zones: Sequence[ZoneToStore]
    read_at: datetime
    media_type: str | None = None
    extraction_method: str | None = None
    created_by: str = "batch"
    skipped_symbols: Sequence[Mapping[str, Any]] = ()


@dataclass(frozen=True)
class QueueItem:
    id: int
    act_key: str
    spec: ActIndexSpec
    reason: str
    request_count: int
    state: str
    lease_owner: str | None = None


@dataclass(frozen=True)
class ReviewQueueEntry:
    value_id: int
    act_key: str
    teryt: str | None
    version_id: int
    zone_symbol: str
    parameter_name: str
    review_status: str
    review_flags: tuple[str, ...]
    value: float | str | None
    unit: str | None
    raw_value: str | None
    page_number: int | None
    quote: str | None
    char_start: int | None
    char_end: int | None
    confidence: float | None
    document_url: str
    read_at: datetime
    extraction_method: str | None = None
    has_evidence: bool = False
    page_quality: str | None = None  # good | weak | unreadable (tylko skany); None = nie dotyczy
    act_request_count: int = 0  # suma zgłoszeń aktu w kolejce indeksowania („ruch” aktu)


REVIEW_QUEUE_SORTS: dict[str, str] = {
    "default": "a.act_key, z.zone_symbol, val.id",
    # najgorsza jakość strony najpierw (nieczytelna → słaba → dobra/nie dotyczy), potem ruch aktu
    "page_quality": "page_rank, act_request_count DESC, a.act_key, z.zone_symbol, val.id",
    "act_traffic": "act_request_count DESC, page_rank, a.act_key, z.zone_symbol, val.id",
}


def _version(row: RowMapping) -> IndexedVersion:
    return IndexedVersion(
        id=row["id"],
        act_id=row["act_id"],
        act_key=row["act_key"],
        document_sha256=row["document_sha256"],
        document_url=row["document_url"],
        parser_mode=row["parser_mode"],
        parser_version=row["parser_version"],
        parse_status=row["parse_status"],
        parse_warnings=list(row["parse_warnings"] or []),
        result_payload=dict(row["result_payload"] or {}),
        ru_dates=dict(row["ru_dates"] or {}),
        amending_documents=tuple(
            AmendingDocument(
                identifier=item["identifier"],
                effective_from=datetime.fromisoformat(item["effective_from"]).date() if item.get("effective_from") else None,
            )
            for item in row["amending_documents"] or ()
        ),
        status=row["status"],
        read_at=row["read_at"],
        media_type=row["media_type"],
        extraction_method=row["extraction_method"],
        invalidation_reason=row["invalidation_reason"],
        unverified_since=row["unverified_since"],
        consecutive_failures=row["consecutive_failures"],
    )


_VERSION_COLUMNS = (
    "v.id, v.act_id, a.act_key, v.document_sha256, v.document_url, v.parser_mode, v.parser_version, v.parse_status, "
    "v.parse_warnings, v.result_payload, v.ru_dates, v.amending_documents, v.status, v.read_at, v.media_type, v.extraction_method, "
    "v.invalidation_reason, a.unverified_since, a.consecutive_failures"
)
_ACT_COLUMNS = "id, act_key, teryt, document_url, title, last_checked_at, consecutive_failures, unverified_since"
_ACT_COLUMNS_A = "a.id, a.act_key, a.teryt, a.document_url, a.title, a.last_checked_at, a.consecutive_failures, a.unverified_since"


def _queue_item(row: RowMapping) -> QueueItem:
    return QueueItem(
        id=row["id"],
        act_key=row["act_key"],
        spec=ActIndexSpec.from_json(row["spec"]),
        reason=row["reason"],
        request_count=row["request_count"],
        state=row["state"],
        lease_owner=row["lease_owner"],
    )


class PostgresMpzpIndexRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    # --- akty ---------------------------------------------------------------------------------------------------------

    def get_act(self, act_key: str) -> IndexedAct | None:
        row = self._session.execute(
            text(f"SELECT {_ACT_COLUMNS} FROM mpzp_index_acts WHERE act_key = :k"),
            {"k": act_key},
        ).mappings().first()
        return IndexedAct(**row) if row else None

    def upsert_act(self, spec: ActIndexSpec, now: datetime) -> int:
        row = self._session.execute(
            text(
                """
                INSERT INTO mpzp_index_acts (act_key, teryt, ru_identifier, kimpzp_identifier, title, document_url, created_at, updated_at)
                VALUES (:k, :teryt, :ru, :kim, :title, :url, :now, :now)
                ON CONFLICT (act_key) DO UPDATE SET
                    teryt = CASE WHEN EXCLUDED.teryt IS NOT NULL
                                  AND LENGTH(EXCLUDED.teryt) >= COALESCE(LENGTH(mpzp_index_acts.teryt), 0)
                                 THEN EXCLUDED.teryt ELSE mpzp_index_acts.teryt END,
                    ru_identifier = COALESCE(EXCLUDED.ru_identifier, mpzp_index_acts.ru_identifier),
                    kimpzp_identifier = COALESCE(EXCLUDED.kimpzp_identifier, mpzp_index_acts.kimpzp_identifier),
                    title = COALESCE(EXCLUDED.title, mpzp_index_acts.title),
                    document_url = EXCLUDED.document_url,
                    updated_at = EXCLUDED.updated_at
                RETURNING id
                """
            ),
            {
                "k": spec.act_key,
                "teryt": spec.teryt,
                "ru": spec.ru_identifier,
                "kim": spec.kimpzp_identifier,
                "title": spec.title,
                "url": spec.document_url,
                "now": now,
            },
        ).scalar_one()
        self._session.commit()
        return int(row)

    def touch_checked(self, act_id: int, now: datetime) -> None:
        """Udane sprawdzenie dokumentu: zeruje licznik porażek i zdejmuje stan „niezweryfikowana” (decyzja pkt 11)."""
        self._session.execute(
            text(
                "UPDATE mpzp_index_acts SET last_checked_at = :now, consecutive_failures = 0, last_failure_at = NULL, "
                "last_failure_error = NULL, unverified_since = NULL WHERE id = :id"
            ),
            {"now": now, "id": act_id},
        )
        self._session.commit()

    def record_fetch_failure(self, act_id: int, error: str, now: datetime) -> tuple[int, datetime | None]:
        """Nieudany odczyt dokumentu: licznik +1; od trzeciej (``UNVERIFIED_AFTER_FAILURES``) kolejnej porażki wersja jest „niezweryfikowana od”
        daty ostatniego udanego sprawdzenia (a gdy go nie było — daty odczytu aktywnej wersji). Wersja NIE jest unieważniana."""
        row = self._session.execute(
            text(
                """
                SELECT a.consecutive_failures, a.unverified_since, a.last_checked_at,
                       (SELECT MAX(v.read_at) FROM mpzp_index_versions v WHERE v.act_id = a.id AND v.status = 'active') AS read_at
                FROM mpzp_index_acts a WHERE a.id = :id FOR UPDATE
                """
            ),
            {"id": act_id},
        ).mappings().one()
        failures = int(row["consecutive_failures"]) + 1
        since = unverified_since_after_failure(
            failures_after=failures, current=row["unverified_since"], last_success=row["last_checked_at"], fallback=row["read_at"] or now
        )
        self._session.execute(
            text(
                "UPDATE mpzp_index_acts SET consecutive_failures = :n, last_failure_at = :now, last_failure_error = :err, "
                "unverified_since = :since WHERE id = :id"
            ),
            {"n": failures, "now": now, "err": error[:200], "since": since, "id": act_id},
        )
        self._session.commit()
        return failures, since

    def acts_due_for_recheck(self, older_than: datetime, limit: int = 500, teryt_prefix: str = "") -> list[IndexedAct]:
        """Akty, których ostatnia PRÓBA (udana albo nie) jest starsza niż ``older_than``; bez dzierżawy (do podglądu)."""
        rows = self._session.execute(
            text(
                f"""
                SELECT {_ACT_COLUMNS} FROM mpzp_index_acts
                WHERE (GREATEST(last_checked_at, last_failure_at) IS NULL OR GREATEST(last_checked_at, last_failure_at) < :older)
                  AND COALESCE(teryt, '') LIKE :prefix
                ORDER BY GREATEST(last_checked_at, last_failure_at) NULLS FIRST, id LIMIT :limit
                """
            ),
            {"older": older_than, "prefix": f"{teryt_prefix}%", "limit": limit},
        ).mappings()
        return [IndexedAct(**row) for row in rows]

    # --- dzierżawy (równoległe ``drain-queue``/``recheck`` nie biorą tego samego aktu) ---------------------------------

    def claim_acts_for_recheck(
        self, older_than: datetime, limit: int, teryt_prefix: str, *, owner: str, lease_until: datetime, now: datetime
    ) -> list[IndexedAct]:
        """Atomowo dzierżawi akty do ponownego sprawdzenia (``FOR UPDATE SKIP LOCKED``): drugi proces dostaje inne akty.

        Dzierżawa wygasa o ``lease_until`` — proces, który padł w połowie, nie blokuje aktu na zawsze. Wybór wierszy jest
        w CTE ``MATERIALIZED``: bez tego planista może wykonać podzapytanie z ``LIMIT`` wielokrotnie i zdzierżawić więcej wierszy
        niż limit (wychwycone testem ``test_two_claims_take_different_queue_entries_most_requested_first``).
        """
        rows = self._session.execute(
            text(
                f"""
                WITH picked AS MATERIALIZED (
                    SELECT id FROM mpzp_index_acts
                    WHERE (GREATEST(last_checked_at, last_failure_at) IS NULL OR GREATEST(last_checked_at, last_failure_at) < :older)
                      AND COALESCE(teryt, '') LIKE :prefix
                      AND (lease_expires_at IS NULL OR lease_expires_at <= :now)
                    ORDER BY GREATEST(last_checked_at, last_failure_at) NULLS FIRST, id
                    LIMIT :limit FOR UPDATE SKIP LOCKED
                )
                UPDATE mpzp_index_acts a SET lease_owner = :owner, lease_expires_at = :until
                FROM picked WHERE a.id = picked.id
                RETURNING {_ACT_COLUMNS_A}
                """
            ),
            {"older": older_than, "prefix": f"{teryt_prefix}%", "limit": limit, "owner": owner, "until": lease_until, "now": now},
        ).mappings()
        acts = [IndexedAct(**row) for row in rows]
        self._session.commit()
        acts.sort(key=lambda item: (item.last_checked_at is not None, item.last_checked_at.timestamp() if item.last_checked_at else 0.0, item.id))
        return acts

    def lease_act(self, spec: ActIndexSpec, owner: str, lease_until: datetime, now: datetime) -> int | None:
        """Dzierżawa aktu o znanej specyfikacji (kolejka): ``None``, gdy akt dzierżawi inny proces."""
        act_id = self.upsert_act(spec, now)
        row = self._session.execute(
            text(
                """
                UPDATE mpzp_index_acts SET lease_owner = :owner, lease_expires_at = :until
                WHERE id = :id AND (lease_expires_at IS NULL OR lease_expires_at <= :now OR lease_owner = :owner)
                RETURNING id
                """
            ),
            {"owner": owner, "until": lease_until, "id": act_id, "now": now},
        ).scalar()
        self._session.commit()
        return int(row) if row is not None else None

    def release_act(self, act_id: int, owner: str) -> None:
        self._session.execute(
            text("UPDATE mpzp_index_acts SET lease_owner = NULL, lease_expires_at = NULL WHERE id = :id AND lease_owner = :owner"),
            {"id": act_id, "owner": owner},
        )
        self._session.commit()

    def act_lease(self, act_key: str) -> tuple[str | None, datetime | None]:
        row = self._session.execute(
            text("SELECT lease_owner, lease_expires_at FROM mpzp_index_acts WHERE act_key = :k"), {"k": act_key}
        ).first()
        return (row[0], row[1]) if row else (None, None)

    # --- wersje -------------------------------------------------------------------------------------------------------

    def active_version(self, act_key: str) -> IndexedVersion | None:
        row = self._session.execute(
            text(
                f"SELECT {_VERSION_COLUMNS} FROM mpzp_index_versions v JOIN mpzp_index_acts a ON a.id = v.act_id "
                "WHERE a.act_key = :k AND v.status = 'active'"
            ),
            {"k": act_key},
        ).mappings().first()
        return _version(row) if row else None

    def latest_version(self, act_key: str) -> IndexedVersion | None:
        """Ostatnia wersja w dowolnym statusie (do porównania po unieważnieniu)."""
        row = self._session.execute(
            text(
                f"SELECT {_VERSION_COLUMNS} FROM mpzp_index_versions v JOIN mpzp_index_acts a ON a.id = v.act_id "
                "WHERE a.act_key = :k ORDER BY v.read_at DESC, v.id DESC LIMIT 1"
            ),
            {"k": act_key},
        ).mappings().first()
        return _version(row) if row else None

    def invalidate_active(self, act_id: int, reason: str, now: datetime) -> int | None:
        row = self._session.execute(
            text(
                "UPDATE mpzp_index_versions SET status = 'invalidated', invalidated_at = :now, invalidation_reason = :reason "
                "WHERE act_id = :id AND status = 'active' RETURNING id"
            ),
            {"now": now, "reason": reason, "id": act_id},
        ).scalar()
        self._session.commit()
        return int(row) if row is not None else None

    def version_id_by_fingerprint(self, act_id: int, fingerprint: str) -> int | None:
        row = self._session.execute(
            text("SELECT id FROM mpzp_index_versions WHERE act_id = :a AND version_fingerprint = :f"),
            {"a": act_id, "f": fingerprint},
        ).scalar()
        return int(row) if row is not None else None

    def reactivate_version(self, act_id: int, version_id: int, now: datetime) -> None:
        """Przywraca znaną wersję (dokument wrócił do jej treści) jako jedyną aktywną; jej przeglądy zostają."""
        self._session.execute(
            text("UPDATE mpzp_index_versions SET status = 'superseded' WHERE act_id = :a AND status = 'active' AND id <> :v"),
            {"a": act_id, "v": version_id},
        )
        self._session.execute(
            text(
                "UPDATE mpzp_index_versions SET status = 'active', invalidated_at = NULL, invalidation_reason = NULL, "
                "read_at = :now WHERE id = :v"
            ),
            {"v": version_id, "now": now},
        )
        self._session.commit()

    def store_version(self, act_id: int, version: VersionToStore) -> int:
        """Zapisuje nową wersję jako aktywną (poprzednia aktywna → ``superseded``) w jednej transakcji."""
        session = self._session
        try:
            session.execute(
                text("UPDATE mpzp_index_versions SET status = 'superseded' WHERE act_id = :a AND status = 'active'"),
                {"a": act_id},
            )
            version_id = int(
                session.execute(
                    text(
                        """
                        INSERT INTO mpzp_index_versions (
                            act_id, document_sha256, version_fingerprint, document_url, media_type, extraction_method,
                            parser_mode, parser_version, parse_status, parse_warnings, result_payload, ru_dates,
                            amending_documents, status, read_at, zone_count, value_count, created_by, skipped_symbols)
                        VALUES (:act, :sha, :fp, :url, :media, :method, :mode, :pver, :pstatus, CAST(:warn AS jsonb),
                                CAST(:result AS jsonb), CAST(:dates AS jsonb), CAST(:amend AS jsonb), 'active', :now, :zc, :vc, :by,
                                CAST(:skipped AS jsonb))
                        RETURNING id
                        """
                    ),
                    {
                        "act": act_id,
                        "sha": version.document_sha256,
                        "fp": version.fingerprint,
                        "url": version.document_url,
                        "media": version.media_type,
                        "method": version.extraction_method,
                        "mode": version.parser_mode,
                        "pver": version.parser_version,
                        "pstatus": version.parse_status,
                        "warn": _json(list(version.parse_warnings)),
                        "result": _json(dict(version.result_payload)),
                        "dates": _json(dict(version.ru_dates)),
                        "amend": _json([item.as_json() for item in version.amending_documents]),
                        "now": version.read_at,
                        "zc": len(version.zones),
                        "vc": sum(len(zone.values) for zone in version.zones),
                        "by": version.created_by,
                        "skipped": _json(list(version.skipped_symbols)),
                    },
                ).scalar_one()
            )
            for zone in version.zones:
                zone_id = int(
                    session.execute(
                        text(
                            "INSERT INTO mpzp_index_zones (version_id, zone_symbol, zone_payload, parameter_statuses) "
                            "VALUES (:v, :s, CAST(:e AS jsonb), CAST(:p AS jsonb)) RETURNING id"
                        ),
                        {
                            "v": version_id,
                            "s": zone.zone_symbol,
                            "e": _json(dict(zone.zone_payload)),
                            "p": _json(list(zone.parameter_statuses)) if zone.parameter_statuses is not None else None,
                        },
                    ).scalar_one()
                )
                for ordinal, value in enumerate(zone.values):
                    value_id = session.execute(
                        text(
                            """
                            INSERT INTO mpzp_index_values (
                                zone_id, ordinal, parameter_name, value_number, value_text, unit, raw_value, conditions,
                                value_kind, contract_status, page_number, quote, char_start, char_end, block_id, scope_kind,
                                confidence, payload, review_status, review_flags, carried_from_value_id, reviewed_by,
                                reviewed_at, review_reason, correction)
                            VALUES (:z, :o, :name, :num, :txt, :unit, :raw, CAST(:cond AS jsonb), :kind, :cstatus, :page,
                                    :quote, :cs, :ce, :block, :scope, :conf, CAST(:payload AS jsonb), :rs,
                                    CAST(:flags AS jsonb), :carried, :rby, :rat, :rreason, CAST(:corr AS jsonb))
                            RETURNING id
                            """
                        ),
                        {
                            "z": zone_id,
                            "o": ordinal,
                            "name": value.parameter_name,
                            "num": value.value_number,
                            "txt": value.value_text,
                            "unit": value.unit,
                            "raw": value.raw_value,
                            "cond": _json(list(value.conditions)),
                            "kind": value.value_kind,
                            "cstatus": value.contract_status,
                            "page": value.page_number,
                            "quote": value.quote,
                            "cs": value.char_start,
                            "ce": value.char_end,
                            "block": value.block_id,
                            "scope": value.scope_kind,
                            "conf": value.confidence,
                            "payload": _json(value.payload),
                            "rs": value.review_status,
                            "flags": _json(list(value.review_flags)),
                            "carried": value.carried_from_value_id,
                            "rby": value.reviewed_by,
                            "rat": value.reviewed_at,
                            "rreason": value.review_reason,
                            "corr": _json(dict(value.correction)) if value.correction is not None else None,
                        },
                    ).scalar_one()
                    for entry in value.journal:
                        session.execute(
                            text(
                                "INSERT INTO mpzp_index_review_events (value_id, at, actor, action, from_status, to_status, reason, "
                                "correction) VALUES (:id, :at, :actor, :action, :frm, :to, :reason, CAST(:corr AS jsonb))"
                            ),
                            {
                                "id": value_id,
                                "at": version.read_at,
                                "actor": entry.actor,
                                "action": entry.action,
                                "frm": entry.from_status,
                                "to": entry.to_status,
                                "reason": entry.reason,
                                "corr": _json(dict(entry.correction)) if entry.correction is not None else None,
                            },
                        )
            session.commit()
            return version_id
        except Exception:
            session.rollback()
            raise

    def zones(self, version_id: int) -> list[IndexedZone]:
        """Strefy wersji z wartościami — dwa zapytania, bez N+1 (sekcja MPZP z indeksu ma budżet < 2 s)."""
        zone_rows = list(
            self._session.execute(
                text(
                    "SELECT id, zone_symbol, zone_payload, parameter_statuses FROM mpzp_index_zones "
                    "WHERE version_id = :v ORDER BY id"
                ),
                {"v": version_id},
            ).mappings()
        )
        by_zone: dict[int, list[IndexedValue]] = {row["id"]: [] for row in zone_rows}
        value_rows = self._session.execute(
            text(
                """
                SELECT val.id, val.zone_id, val.ordinal, val.parameter_name, val.payload, val.review_status, val.review_flags,
                       val.contract_status, val.reviewed_by, val.reviewed_at, val.review_reason, val.correction,
                       val.carried_from_value_id
                FROM mpzp_index_values val JOIN mpzp_index_zones z ON z.id = val.zone_id
                WHERE z.version_id = :v ORDER BY val.zone_id, val.ordinal
                """
            ),
            {"v": version_id},
        ).mappings()
        for row in value_rows:
            by_zone[row["zone_id"]].append(
                IndexedValue(
                    id=row["id"],
                    ordinal=row["ordinal"],
                    parameter_name=row["parameter_name"],
                    payload=dict(row["payload"]),
                    review_status=row["review_status"],
                    review_flags=tuple(row["review_flags"] or ()),
                    contract_status=row["contract_status"],
                    reviewed_by=row["reviewed_by"],
                    reviewed_at=row["reviewed_at"],
                    review_reason=row["review_reason"],
                    correction=dict(row["correction"]) if row["correction"] else None,
                    carried_from_value_id=row["carried_from_value_id"],
                )
            )
        return [
            IndexedZone(
                id=row["id"],
                zone_symbol=row["zone_symbol"],
                zone_payload=dict(row["zone_payload"] or {}),
                parameter_statuses=list(row["parameter_statuses"]) if row["parameter_statuses"] is not None else None,
                values=tuple(by_zone[row["id"]]),
            )
            for row in zone_rows
        ]

    # --- kolejka indeksowania -----------------------------------------------------------------------------------------

    def enqueue(self, spec: ActIndexSpec, reason: str, now: datetime) -> bool:
        """Wstawia akt do kolejki albo zwiększa licznik próśb (ruch); zwraca True, gdy wpis jest nowy."""
        created = self._session.execute(
            text(
                """
                INSERT INTO mpzp_index_queue (act_key, teryt, spec, reason, requested_at, last_requested_at)
                VALUES (:k, :teryt, CAST(:spec AS jsonb), :reason, :now, :now)
                ON CONFLICT (act_key) WHERE state = 'pending' DO UPDATE SET
                    request_count = mpzp_index_queue.request_count + 1,
                    last_requested_at = EXCLUDED.last_requested_at,
                    spec = EXCLUDED.spec
                RETURNING (xmax = 0) AS inserted
                """
            ),
            {"k": spec.act_key, "teryt": spec.teryt, "spec": _json(spec.as_json()), "reason": reason, "now": now},
        ).scalar_one()
        self._session.commit()
        return bool(created)

    def pending_queue(self, limit: int = 100, teryt_prefix: str = "") -> list[QueueItem]:
        """Oczekujące wpisy kolejki do PODGLĄDU (bez dzierżawy); przetwarzanie używa ``claim_queue``."""
        rows = self._session.execute(
            text(
                """
                SELECT id, act_key, spec, reason, request_count, state, lease_owner FROM mpzp_index_queue
                WHERE state = 'pending' AND COALESCE(teryt, '') LIKE :prefix
                ORDER BY request_count DESC, requested_at, id LIMIT :limit
                """
            ),
            {"prefix": f"{teryt_prefix}%", "limit": limit},
        ).mappings()
        return [_queue_item(row) for row in rows]

    def claim_queue(
        self, limit: int, teryt_prefix: str, *, owner: str, lease_until: datetime, now: datetime
    ) -> list[QueueItem]:
        """Atomowo dzierżawi oczekujące wpisy (``FOR UPDATE SKIP LOCKED``): równoległe ``drain-queue`` dostają różne akty.

        Wpis z nieprzeterminowaną dzierżawą innego procesu jest pomijany; wygasła dzierżawa (proces padł) pozwala go przejąć.
        Kolejność jak w ``pending_queue``: największy ruch najpierw.
        """
        rows = self._session.execute(
            text(
                """
                WITH picked AS MATERIALIZED (
                    SELECT id FROM mpzp_index_queue
                    WHERE state = 'pending' AND COALESCE(teryt, '') LIKE :prefix
                      AND (lease_expires_at IS NULL OR lease_expires_at <= :now)
                    ORDER BY request_count DESC, requested_at, id
                    LIMIT :limit FOR UPDATE SKIP LOCKED
                )
                UPDATE mpzp_index_queue q SET lease_owner = :owner, lease_expires_at = :until
                FROM picked WHERE q.id = picked.id
                RETURNING q.id, q.act_key, q.spec, q.reason, q.request_count, q.state, q.lease_owner, q.requested_at
                """
            ),
            {"prefix": f"{teryt_prefix}%", "limit": limit, "owner": owner, "until": lease_until, "now": now},
        ).mappings()
        claimed = list(rows)
        self._session.commit()
        claimed.sort(key=lambda row: (-row["request_count"], row["requested_at"], row["id"]))
        return [_queue_item(row) for row in claimed]

    def release_queue(self, act_key: str, owner: str) -> None:
        """Oddaje wpis kolejki bez zmiany stanu (akt dzierżawi inny proces) — wróci przy następnym przebiegu."""
        self._session.execute(
            text(
                "UPDATE mpzp_index_queue SET lease_owner = NULL, lease_expires_at = NULL "
                "WHERE act_key = :k AND state = 'pending' AND lease_owner = :owner"
            ),
            {"k": act_key, "owner": owner},
        )
        self._session.commit()

    def finish_queue(self, act_key: str, *, ok: bool, error: str | None, now: datetime, owner: str | None = None) -> bool:
        """Kończy wpis kolejki; z ``owner`` tylko wtedy, gdy dzierżawa nadal należy do tego procesu (inaczej ``False``)."""
        result = self._session.execute(
            text(
                "UPDATE mpzp_index_queue SET state = :state, attempts = attempts + 1, last_error = :err, finished_at = :now, "
                "lease_owner = NULL, lease_expires_at = NULL "
                "WHERE act_key = :k AND state = 'pending' AND (CAST(:owner AS text) IS NULL OR lease_owner = :owner)"
            ),
            {"state": "done" if ok else "failed", "err": (error or None) and error[:200], "now": now, "k": act_key, "owner": owner},
        )
        self._session.commit()
        return _rows(result) > 0

    def queue_lease(self, act_key: str) -> tuple[str | None, datetime | None]:
        row = self._session.execute(
            text("SELECT lease_owner, lease_expires_at FROM mpzp_index_queue WHERE act_key = :k AND state = 'pending'"),
            {"k": act_key},
        ).first()
        return (row[0], row[1]) if row else (None, None)

    # --- przeniesienie przeglądów na nową wersję -----------------------------------------------------------------------

    def reviewed_snapshots(self, version_id: int) -> list[ReviewedSnapshot]:
        """Wartości ``reviewed`` wersji wraz z odczytem parsera (``payload``) i wartością po korekcie (kolumny)."""
        rows = self._session.execute(
            text(
                """
                SELECT val.id, z.version_id, z.zone_symbol, val.parameter_name, val.payload, val.value_number, val.value_text,
                       val.unit, val.conditions, val.quote, val.correction, val.reviewed_by, val.reviewed_at, val.review_reason
                FROM mpzp_index_values val JOIN mpzp_index_zones z ON z.id = val.zone_id
                WHERE z.version_id = :v AND val.review_status = 'reviewed' ORDER BY val.id
                """
            ),
            {"v": version_id},
        ).mappings()
        snapshots: list[ReviewedSnapshot] = []
        for row in rows:
            payload = row["payload"] or {}
            correction = dict(row["correction"]) if row["correction"] else None
            current_value = row["value_number"] if row["value_number"] is not None else row["value_text"]
            snapshots.append(
                ReviewedSnapshot(
                    value_id=row["id"],
                    version_id=row["version_id"],
                    zone_symbol=row["zone_symbol"],
                    parameter_name=row["parameter_name"],
                    original=ReadingFacts(
                        value=payload.get("normalized_value"),
                        unit=payload.get("unit"),
                        conditions=canonical_conditions(payload.get("conditions")),
                        quote=normalize_quote(payload.get("source_text")),
                    ),
                    current=ReadingFacts(
                        value=current_value,
                        unit=row["unit"],
                        conditions=canonical_conditions(row["conditions"]),
                        quote=normalize_quote(row["quote"]),
                    ),
                    correction=correction,
                    reviewed_by=row["reviewed_by"],
                    reviewed_at=row["reviewed_at"],
                    reason=row["review_reason"],
                )
            )
        return snapshots

    def stats(self) -> dict[str, Any]:
        """Liczby do polecenia ``stats``: kolejki, dzierżawy, wersje niezweryfikowane, pominięte symbole i przeniesione przeglądy."""
        scalar = lambda sql: int(self._session.execute(text(sql)).scalar() or 0)  # noqa: E731
        queue = {
            state: int(count)
            for state, count in self._session.execute(text("SELECT state, COUNT(*) FROM mpzp_index_queue GROUP BY state")).all()
        }
        return {
            "acts": scalar("SELECT COUNT(*) FROM mpzp_index_acts"),
            "queue": queue,
            "queue_leased": scalar(
                "SELECT COUNT(*) FROM mpzp_index_queue WHERE state = 'pending' AND lease_expires_at IS NOT NULL"
            ),
            "acts_leased": scalar("SELECT COUNT(*) FROM mpzp_index_acts WHERE lease_expires_at IS NOT NULL"),
            "acts_failing": scalar("SELECT COUNT(*) FROM mpzp_index_acts WHERE consecutive_failures > 0"),
            "versions_unverified": scalar(
                "SELECT COUNT(*) FROM mpzp_index_versions v JOIN mpzp_index_acts a ON a.id = v.act_id "
                "WHERE v.status = 'active' AND a.unverified_since IS NOT NULL"
            ),
            "skipped_symbols": scalar(
                "SELECT COALESCE(SUM(jsonb_array_length(skipped_symbols)), 0) FROM mpzp_index_versions WHERE status = 'active'"
            ),
            "reviews_carried": scalar(
                "SELECT COUNT(*) FROM mpzp_index_values val JOIN mpzp_index_zones z ON z.id = val.zone_id "
                "JOIN mpzp_index_versions v ON v.id = z.version_id AND v.status = 'active' "
                "WHERE val.carried_from_value_id IS NOT NULL AND val.review_status = 'reviewed'"
            ),
        }

    def skipped_symbols(self, version_id: int) -> list[dict[str, Any]]:
        value = self._session.execute(
            text("SELECT skipped_symbols FROM mpzp_index_versions WHERE id = :v"), {"v": version_id}
        ).scalar()
        return list(value or [])

    # --- kolejka przeglądu --------------------------------------------------------------------------------------------

    def review_queue(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        teryt_prefix: str = "",
        statuses: Sequence[str] = ("needs_review",),
        sort: str = "default",
    ) -> list[ReviewQueueEntry]:
        order_by = REVIEW_QUEUE_SORTS[sort]  # klucz ze słownika, nigdy tekst od wywołującego
        rows = self._session.execute(
            text(
                """
                SELECT val.id AS value_id, a.act_key, a.teryt, v.id AS version_id, z.zone_symbol, val.parameter_name,
                       val.review_status, val.review_flags, val.value_number, val.value_text, val.unit, val.raw_value,
                       val.page_number, val.quote, val.char_start, val.char_end, val.confidence, v.document_url, v.read_at,
                       v.extraction_method, (val.payload ? 'evidence_region') AS has_evidence,
                       CASE WHEN val.review_flags ? 'ocr_page_unreadable' THEN 0
                            WHEN val.review_flags ? 'ocr_page_weak' THEN 1 ELSE 2 END AS page_rank,
                       COALESCE((SELECT SUM(q.request_count) FROM mpzp_index_queue q WHERE q.act_key = a.act_key), 0) AS act_request_count
                FROM mpzp_index_values val
                JOIN mpzp_index_zones z ON z.id = val.zone_id
                JOIN mpzp_index_versions v ON v.id = z.version_id AND v.status = 'active'
                JOIN mpzp_index_acts a ON a.id = v.act_id
                WHERE val.review_status = ANY(:statuses) AND COALESCE(a.teryt, '') LIKE :prefix
                ORDER BY """
                + order_by
                + """ LIMIT :limit OFFSET :offset
                """
            ),
            {"statuses": list(statuses), "prefix": f"{teryt_prefix}%", "limit": limit, "offset": offset},
        ).mappings()
        return [
            ReviewQueueEntry(
                value_id=row["value_id"],
                act_key=row["act_key"],
                teryt=row["teryt"],
                version_id=row["version_id"],
                zone_symbol=row["zone_symbol"],
                parameter_name=row["parameter_name"],
                review_status=row["review_status"],
                review_flags=tuple(row["review_flags"] or ()),
                value=row["value_number"] if row["value_number"] is not None else row["value_text"],
                unit=row["unit"],
                raw_value=row["raw_value"],
                page_number=row["page_number"],
                quote=row["quote"],
                char_start=row["char_start"],
                char_end=row["char_end"],
                confidence=row["confidence"],
                document_url=row["document_url"],
                read_at=row["read_at"],
                extraction_method=row["extraction_method"],
                has_evidence=bool(row["has_evidence"]) and row["extraction_method"] == "ocr",
                page_quality=(
                    {0: "unreadable", 1: "weak", 2: "good"}[row["page_rank"]] if row["extraction_method"] == "ocr" else None
                ),
                act_request_count=int(row["act_request_count"]),
            )
            for row in rows
        ]

    def review_counts(self) -> dict[str, int]:
        rows = self._session.execute(
            text(
                "SELECT val.review_status, COUNT(*) FROM mpzp_index_values val JOIN mpzp_index_zones z ON z.id = val.zone_id "
                "JOIN mpzp_index_versions v ON v.id = z.version_id AND v.status = 'active' GROUP BY val.review_status"
            )
        ).all()
        return {status: int(count) for status, count in rows}

    def value_evidence_source(self, value_id: int) -> dict[str, Any] | None:
        """Adres i skrót dokumentu wersji oraz ładunek wartości — do wycinka obrazu strony (MP-08)."""
        row = self._session.execute(
            text(
                """
                SELECT val.payload, v.document_url, v.document_sha256, v.extraction_method, v.status AS version_status
                FROM mpzp_index_values val JOIN mpzp_index_zones z ON z.id = val.zone_id
                JOIN mpzp_index_versions v ON v.id = z.version_id WHERE val.id = :id
                """
            ),
            {"id": value_id},
        ).mappings().first()
        if row is None:
            return None
        return {
            "payload": dict(row["payload"] or {}),
            "document_url": row["document_url"],
            "document_sha256": row["document_sha256"],
            "extraction_method": row["extraction_method"],
            "version_status": row["version_status"],
        }

    def value_for_review(self, value_id: int) -> tuple[str, float | str | None, str | None] | None:
        """(status, wartość, status wersji) — do walidacji decyzji; blokuje wiersz do końca transakcji."""
        row = self._session.execute(
            text(
                """
                SELECT val.review_status, val.value_number, val.value_text, v.status AS version_status
                FROM mpzp_index_values val JOIN mpzp_index_zones z ON z.id = val.zone_id
                JOIN mpzp_index_versions v ON v.id = z.version_id WHERE val.id = :id FOR UPDATE OF val
                """
            ),
            {"id": value_id},
        ).mappings().first()
        if row is None:
            return None
        value = row["value_number"] if row["value_number"] is not None else row["value_text"]
        return row["review_status"], value, row["version_status"]

    def apply_review(
        self, value_id: int, *, actor: str, action: str, from_status: str, decision: ReviewDecision, reason: str, now: datetime
    ) -> None:
        correction = dict(decision.correction) if decision.correction else None
        if correction is not None:
            number = correction["normalized_value"]
            self._session.execute(
                text(
                    "UPDATE mpzp_index_values SET value_number = :num, value_text = :txt, unit = COALESCE(:unit, unit) WHERE id = :id"
                ),
                {
                    "num": float(number) if isinstance(number, (int, float)) else None,
                    "txt": number if isinstance(number, str) else None,
                    "unit": correction.get("unit"),
                    "id": value_id,
                },
            )
        self._session.execute(
            text(
                """
                UPDATE mpzp_index_values SET review_status = :to, reviewed_by = :actor, reviewed_at = :now,
                    review_reason = :reason, correction = COALESCE(CAST(:corr AS jsonb), correction)
                WHERE id = :id
                """
            ),
            {
                "to": decision.to_status,
                "actor": actor,
                "now": now,
                "reason": reason,
                "corr": _json(correction) if correction is not None else None,
                "id": value_id,
            },
        )
        self._session.execute(
            text(
                """
                INSERT INTO mpzp_index_review_events (value_id, at, actor, action, from_status, to_status, reason, correction)
                VALUES (:id, :now, :actor, :action, :from, :to, :reason, CAST(:corr AS jsonb))
                """
            ),
            {
                "id": value_id,
                "now": now,
                "actor": actor,
                "action": action,
                "from": from_status,
                "to": decision.to_status,
                "reason": reason,
                "corr": _json(correction) if correction is not None else None,
            },
        )
        self._session.commit()

    def review_events(self, value_id: int) -> list[dict[str, Any]]:
        rows = self._session.execute(
            text(
                "SELECT at, actor, action, from_status, to_status, reason, correction FROM mpzp_index_review_events "
                "WHERE value_id = :id ORDER BY at, id"
            ),
            {"id": value_id},
        ).mappings()
        return [dict(row) for row in rows]
