"""Obserwowanie działki (#347, ADR-068): przypadki użycia i porty.

``WatchService`` nie zna bazy ani HTTP. Obserwacja przechowuje **baseline** — rzut ostatniego rozstrzygalnego wyniku każdej
sekcji (``domain/projection.py``) — i co jakiś czas zleca ponowną analizę działki zwykłym zadaniem kolejki (``analysis_jobs``,
najniższy priorytet, ``force_refresh``). Po zakończeniu zadania porównuje nowy wynik z baseline'em sekcja po sekcji
(``domain/diff.py``) i zapisuje wpis dziennika zmian. Sekcje, których źródło nie odpowiedziało, są pomijane (nie są zmianą),
a ich poprzedni stan zostaje w baseline'ie.

Wyzwalacze ponownego sprawdzenia: upływ interwału (``schedule``), zmiana wydań danych istotnych dla działki
(``release`` — odcisk aktywnych wydań i stanu rejestru POG gminy; nie częściej niż co ``min_recheck_hours``) i żądanie
właściciela obserwacji (``manual``; nie częściej niż co ``manual_min_seconds``).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final, Protocol

from app.modules.watch.domain.diff import DiffResult, Skipped, compare_projections, summarize
from app.modules.watch.domain.projection import PROJECTION_VERSION, SECTION_LABELS
from app.modules.watch.domain.schedule import (
    OUTCOME_CHANGED,
    OUTCOME_FAILED,
    OUTCOME_UNCHANGED,
    OUTCOME_UNVERIFIED,
    TRIGGER_MANUAL,
    TRIGGER_RELEASE,
    TRIGGER_SCHEDULE,
    clamp_interval,
    retry_delay_minutes,
)

logger = logging.getLogger(__name__)

TOKEN_PREFIX: Final[str] = "dzw_"
LABEL_MAX_LENGTH: Final[int] = 120
ACCEPTED_ANALYSIS_STATUSES: Final[frozenset[str]] = frozenset({"complete", "partial"})

STATUS_ACTIVE: Final[str] = "active"
STATUS_PAUSED: Final[str] = "paused"

PAUSE_USER: Final[str] = "user"
PAUSE_FAILURES: Final[str] = "repeated_failures"


class WatchError(Exception):
    """Błąd domenowy obserwacji; ``code`` trafia do odpowiedzi API."""

    code = "WATCH_ERROR"
    http_status = 400


class WatchAccessDenied(WatchError):
    code = "WATCH_ACCESS_DENIED"
    http_status = 403


class AnalysisGone(WatchError):
    code = "WATCH_ANALYSIS_GONE"
    http_status = 404


class AnalysisNotSuitable(WatchError):
    code = "WATCH_ANALYSIS_NOT_SUITABLE"
    http_status = 409


class AreaNotSupported(WatchError):
    code = "WATCH_AREA_NOT_SUPPORTED"
    http_status = 422


class WatchLimitReached(WatchError):
    code = "WATCH_LIMIT_REACHED"
    http_status = 429


class CheckTooSoon(WatchError):
    code = "WATCH_CHECK_TOO_SOON"
    http_status = 429

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after
        self.response_headers = {"Retry-After": str(retry_after)}


class CheckQueueFull(WatchError):
    code = "WATCH_QUEUE_FULL"
    http_status = 503


@dataclass(frozen=True)
class WatchConfig:
    """Wartości do strojenia przez właściciela (``WATCH_*`` w ``.env``)."""

    sections: tuple[str, ...]
    default_interval_days: int = 7
    min_interval_days: int = 1
    max_interval_days: int = 90
    max_active: int = 200
    max_per_parcel: int = 10
    daily_budget: int = 100
    min_recheck_hours: int = 24
    release_scan_seconds: float = 900.0
    manual_min_seconds: int = 3600
    max_failures: int = 8
    pending_timeout_minutes: int = 120
    max_queue_depth: int = 200
    max_attempts: int = 2
    batch_size: int = 10


@dataclass(frozen=True)
class WatchRecord:
    id: str
    parcel_identifier: str
    label: str | None
    status: str
    paused_reason: str | None
    interval_days: int
    created_at: datetime
    expires_at: datetime | None
    next_check_at: datetime | None
    last_check_at: datetime | None
    last_outcome: str | None
    last_detail: dict[str, Any]
    consecutive_failures: int
    pending_job_id: str | None
    pending_trigger: str | None
    pending_since: datetime | None
    pending_fingerprint: str | None
    baseline: dict[str, Any]
    baseline_analysis_id: int | None
    baseline_at: datetime | None
    release_fingerprint: str | None
    token_hash: str
    unseen_count: int = 0


@dataclass(frozen=True)
class DiffRecord:
    id: int
    watch_id: str
    created_at: datetime
    trigger: str
    outcome: str
    previous_analysis_id: int | None
    new_analysis_id: int | None
    change_count: int
    summary: str
    changes: list[dict[str, Any]]
    unverified: list[dict[str, Any]]
    established: list[str]
    error_code: str | None
    seen_at: datetime | None


@dataclass(frozen=True)
class PendingJob:
    """Stan zadania kolejki powiązanego z oczekującym sprawdzeniem (``status=None`` — wiersz zadania usunięty)."""

    job_id: str
    status: str | None
    analysis_id: int | None
    error_code: str | None
    pending_age_seconds: float


@dataclass(frozen=True)
class SnapshotView:
    """Zapisana analiza w postaci rzutów sekcji; ``supported=False`` — analiza nie nadaje się do obserwowania."""

    analysis_id: int
    status: str
    parcel_identifier: str | None
    supported: bool
    reason: str | None
    projections: dict[str, dict[str, Any]]


class WatchStore(Protocol):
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
    ) -> str: ...

    def get(self, watch_id: str) -> WatchRecord | None: ...

    def touch(self, watch_id: str, ttl_days: int) -> None: ...

    def delete(self, watch_id: str) -> bool: ...

    def count_active(self) -> int: ...

    def count_for_parcel(self, parcel_identifier: str) -> int: ...

    def update(
        self,
        watch_id: str,
        *,
        interval_days: int | None,
        label: str | None,
        set_label: bool,
        status: str | None,
        paused_reason: str | None,
    ) -> None: ...

    def list_diffs(self, watch_id: str, *, unseen_only: bool, with_changes_only: bool, limit: int, offset: int) -> list[DiffRecord]: ...

    def count_diffs(self, watch_id: str, *, unseen_only: bool, with_changes_only: bool) -> int: ...

    def mark_seen(self, watch_id: str, up_to_id: int | None) -> int: ...

    def due(self, limit: int) -> list[WatchRecord]: ...

    def idle_for_release_scan(self, min_recheck_hours: int, limit: int) -> list[WatchRecord]: ...

    def checks_started_last_day(self) -> int: ...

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
    ) -> str | None: ...

    def pending(self, limit: int) -> list[tuple[WatchRecord, PendingJob]]: ...

    def seconds_since_last_dispatch(self, watch_id: str) -> float | None: ...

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
    ) -> bool: ...


class SnapshotReader(Protocol):
    def read(self, analysis_id: int, sections: Sequence[str]) -> SnapshotView | None: ...


class ReleaseFingerprints(Protocol):
    def reset(self) -> None: ...

    def for_parcel(self, parcel_identifier: str) -> str | None: ...


@dataclass(frozen=True)
class CreatedWatch:
    record: WatchRecord
    token: str


@dataclass
class TickReport:
    collected: int = 0
    changed: int = 0
    dispatched: int = 0
    failed: int = 0
    details: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ManualCheck:
    accepted: bool
    job_id: str | None
    already_pending: bool


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


class WatchService:
    def __init__(
        self,
        store: WatchStore,
        snapshots: SnapshotReader,
        fingerprints: ReleaseFingerprints,
        config: WatchConfig,
        *,
        ttl_days: int = 365,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._store = store
        self._snapshots = snapshots
        self._fingerprints = fingerprints
        self.config = config
        self._ttl_days = ttl_days
        self._clock = clock
        self._last_release_scan: float | None = None

    # --- dostęp ----------------------------------------------------------------------------------------------------
    def authorize(self, watch_id: str, token: str | None) -> WatchRecord:
        """Rekord obserwacji albo ``WatchAccessDenied`` — jednakowo dla błędnego tokenu i nieistniejącej obserwacji."""
        record = self._store.get(watch_id)
        presented = hash_token(token or "")
        expected = record.token_hash if record is not None else hash_token("-")
        valid = hmac.compare_digest(presented.encode("ascii"), expected.encode("ascii"))
        if record is None or not token or not valid:
            raise WatchAccessDenied("Brak dostępu do tej obserwacji.")
        self._store.touch(watch_id, self._ttl_days)
        return record

    # --- tworzenie i zarządzanie ----------------------------------------------------------------------------------
    def create(self, analysis_id: int, *, interval_days: int | None, label: str | None) -> CreatedWatch:
        view = self._snapshots.read(analysis_id, self.config.sections)
        if view is None:
            raise AnalysisGone("Analiza nie istnieje albo wygasła; uruchom analizę ponownie.")
        if not view.supported or view.parcel_identifier is None:
            raise AreaNotSupported(
                view.reason or "Obserwować można pojedynczą działkę ewidencyjną (nie teren złożony ani wielokąt)."
            )
        if view.status not in ACCEPTED_ANALYSIS_STATUSES:
            raise AnalysisNotSuitable(
                "Analiza jest wstrzymana albo niepełna (oczekuje na dane od użytkownika); dokończ ją przed obserwowaniem."
            )
        if self._store.count_active() >= self.config.max_active:
            raise WatchLimitReached("Osiągnięto limit aktywnych obserwacji w tej instalacji.")
        if self._store.count_for_parcel(view.parcel_identifier) >= self.config.max_per_parcel:
            raise WatchLimitReached("Osiągnięto limit obserwacji tej działki.")
        interval = clamp_interval(
            interval_days or self.config.default_interval_days,
            minimum=self.config.min_interval_days,
            maximum=self.config.max_interval_days,
        )
        token = new_token()
        clean_label = _clean_label(label)
        baseline = {"version": PROJECTION_VERSION, "sections": view.projections}
        watch_id = self._store.insert(
            token_hash=hash_token(token),
            parcel_identifier=view.parcel_identifier,
            label=clean_label,
            interval_days=interval,
            baseline=baseline,
            baseline_analysis_id=analysis_id,
            fingerprint=self._fingerprints.for_parcel(view.parcel_identifier),
            ttl_days=self._ttl_days,
        )
        record = self._store.get(watch_id)
        assert record is not None  # noqa: S101 - wiersz został właśnie wstawiony
        return CreatedWatch(record, token)

    def update(
        self,
        record: WatchRecord,
        *,
        interval_days: int | None,
        label: str | None,
        set_label: bool,
        paused: bool | None,
    ) -> WatchRecord:
        interval = (
            None
            if interval_days is None
            else clamp_interval(interval_days, minimum=self.config.min_interval_days, maximum=self.config.max_interval_days)
        )
        status = None
        reason = None
        if paused is True:
            status, reason = STATUS_PAUSED, PAUSE_USER
        elif paused is False:
            status = STATUS_ACTIVE
        self._store.update(
            record.id,
            interval_days=interval,
            label=_clean_label(label),
            set_label=set_label,
            status=status,
            paused_reason=reason,
        )
        updated = self._store.get(record.id)
        assert updated is not None  # noqa: S101
        return updated

    def delete(self, record: WatchRecord) -> None:
        self._store.delete(record.id)

    def changes(
        self, record: WatchRecord, *, unseen_only: bool, with_changes_only: bool, limit: int, offset: int
    ) -> tuple[list[DiffRecord], int]:
        items = self._store.list_diffs(
            record.id, unseen_only=unseen_only, with_changes_only=with_changes_only, limit=limit, offset=offset
        )
        total = self._store.count_diffs(record.id, unseen_only=unseen_only, with_changes_only=with_changes_only)
        return items, total

    def mark_seen(self, record: WatchRecord, up_to_id: int | None) -> int:
        return self._store.mark_seen(record.id, up_to_id)

    def request_check(self, record: WatchRecord) -> ManualCheck:
        """Ręczne sprawdzenie (właściciel obserwacji): jedno oczekujące naraz, nie częściej niż ``manual_min_seconds``."""
        if record.pending_job_id is not None:
            return ManualCheck(True, record.pending_job_id, True)
        elapsed = self._store.seconds_since_last_dispatch(record.id)
        if elapsed is not None and elapsed < self.config.manual_min_seconds:
            raise CheckTooSoon(
                "Obserwacja była sprawdzana przed chwilą; spróbuj ponownie później.",
                retry_after=max(1, int(self.config.manual_min_seconds - elapsed)),
            )
        job_id = self._dispatch(record, TRIGGER_MANUAL, priority=0)
        if job_id is None:
            raise CheckQueueFull("Kolejka analiz jest przepełniona; spróbuj ponownie za chwilę.")
        return ManualCheck(True, job_id, False)

    # --- pętla workera ----------------------------------------------------------------------------------------------
    def tick(self) -> TickReport:
        """Jeden obieg: odbiór wyników zakończonych zadań, potem zlecenie sprawdzeń, które są na to gotowe."""
        report = TickReport()
        self._collect(report)
        self._dispatch_due(report)
        return report

    def _dispatch(self, record: WatchRecord, trigger: str, *, priority: int) -> str | None:
        fingerprint = self._fingerprints.for_parcel(record.parcel_identifier)
        return self._store.dispatch(
            record.id,
            request={"method": "parcel_id", "parcel_identifier": record.parcel_identifier},
            trigger=trigger,
            priority=priority,
            fingerprint=fingerprint,
            max_attempts=self.config.max_attempts,
            max_queue_depth=self.config.max_queue_depth,
        )

    def _dispatch_due(self, report: TickReport) -> None:
        budget = self.config.daily_budget - self._store.checks_started_last_day()
        if budget <= 0:
            return
        for record in self._store.due(min(budget, self.config.batch_size)):
            if self._dispatch(record, TRIGGER_SCHEDULE, priority=2) is not None:
                report.dispatched += 1
                budget -= 1
        now = self._clock()
        scan_due = self._last_release_scan is None or now - self._last_release_scan >= self.config.release_scan_seconds
        if budget <= 0 or not scan_due:
            return
        self._last_release_scan = now
        self._fingerprints.reset()
        for record in self._store.idle_for_release_scan(self.config.min_recheck_hours, 200):
            if budget <= 0:
                break
            current = self._fingerprints.for_parcel(record.parcel_identifier)
            if current is None or current == record.release_fingerprint:
                continue
            if self._dispatch(record, TRIGGER_RELEASE, priority=2) is not None:
                report.dispatched += 1
                budget -= 1

    def _collect(self, report: TickReport) -> None:
        for record, job in self._store.pending(50):
            try:
                self._finish(record, job, report)
            except Exception:  # noqa: BLE001 - jedna obserwacja nie zatrzymuje pozostałych
                logger.exception("watch_collect_failed watch_id=%s", record.id)

    def _fail(self, record: WatchRecord, job: PendingJob, code: str, report: TickReport) -> None:
        failures = record.consecutive_failures + 1
        pause = PAUSE_FAILURES if failures >= self.config.max_failures else None
        delay = min(retry_delay_minutes(failures), record.interval_days * 24 * 60)
        stored = self._store.record_check(
            record.id,
            job.job_id,
            outcome=OUTCOME_FAILED,
            trigger=record.pending_trigger or TRIGGER_SCHEDULE,
            previous_analysis_id=record.baseline_analysis_id,
            new_analysis_id=None,
            summary="Sprawdzenie nie powiodło się; stan obserwacji bez zmian (to nie jest zmiana planistyczna).",
            changes=[],
            unverified=[],
            established=[],
            error_code=code,
            new_baseline=None,
            next_check_delay_minutes=delay,
            failures=failures,
            pause_reason=pause,
        )
        if stored:
            report.collected += 1
            report.failed += 1

    def _finish(self, record: WatchRecord, job: PendingJob, report: TickReport) -> None:
        if job.status is None:
            self._fail(record, job, "JOB_LOST", report)
            return
        if job.status in ("queued", "running"):
            if job.pending_age_seconds > self.config.pending_timeout_minutes * 60:
                self._fail(record, job, "PENDING_TIMEOUT", report)
            return
        if job.status != "succeeded" or job.analysis_id is None:
            self._fail(record, job, job.error_code or "JOB_" + str(job.status).upper(), report)
            return
        view = self._snapshots.read(job.analysis_id, self.config.sections)
        if view is None:
            self._fail(record, job, "ANALYSIS_EXPIRED", report)
            return
        trigger = record.pending_trigger or TRIGGER_SCHEDULE
        if not view.supported or view.status not in ACCEPTED_ANALYSIS_STATUSES:
            skipped = [Skipped(key, (), "unknown", "current").as_dict() for key in self.config.sections]
            stored = self._store.record_check(
                record.id,
                job.job_id,
                outcome=OUTCOME_UNVERIFIED,
                trigger=trigger,
                previous_analysis_id=record.baseline_analysis_id,
                new_analysis_id=job.analysis_id,
                summary="Analiza nie zwróciła rozstrzygalnego wyniku; nie porównano — to nie jest zmiana planistyczna.",
                changes=[],
                unverified=skipped,
                established=[],
                error_code=None,
                new_baseline=None,
                next_check_delay_minutes=min(24 * 60, record.interval_days * 24 * 60),
                failures=record.consecutive_failures,
                pause_reason=None,
            )
            if stored:
                report.collected += 1
            return
        stored_baseline = record.baseline if record.baseline.get("version") == PROJECTION_VERSION else {}
        diff = compare_projections(stored_baseline.get("sections") or {}, view.projections)
        outcome = _outcome(diff)
        new_baseline = {"version": PROJECTION_VERSION, "sections": diff.baseline}
        changes = [change.as_dict() for change in diff.changes]
        unverified = [item.as_dict() for item in diff.skipped if item.side == "current"]
        delay = (
            min(24 * 60, record.interval_days * 24 * 60)
            if outcome == OUTCOME_UNVERIFIED
            else record.interval_days * 24 * 60
        )
        stored = self._store.record_check(
            record.id,
            job.job_id,
            outcome=outcome,
            trigger=trigger,
            previous_analysis_id=record.baseline_analysis_id,
            new_analysis_id=job.analysis_id,
            summary=_summary(diff, outcome),
            changes=changes,
            unverified=unverified,
            established=diff.established,
            error_code=None,
            new_baseline=new_baseline,
            next_check_delay_minutes=delay,
            failures=0,
            pause_reason=None,
        )
        if stored:
            report.collected += 1
            if outcome == OUTCOME_CHANGED:
                report.changed += 1


def _outcome(diff: DiffResult) -> str:
    if diff.changes:
        return OUTCOME_CHANGED
    if any(item.side == "current" for item in diff.skipped):
        return OUTCOME_UNVERIFIED
    return OUTCOME_UNCHANGED


def _summary(diff: DiffResult, outcome: str) -> str:
    skipped = sorted({item.section for item in diff.skipped if item.side == "current"})
    names = ", ".join(SECTION_LABELS.get(key, key) for key in skipped)
    if outcome == OUTCOME_CHANGED:
        text = summarize(diff.changes)
        return text + (f" Nie sprawdzono (źródło niedostępne): {names}." if names else "")
    if outcome == OUTCOME_UNVERIFIED:
        return f"Bez wykrytych zmian w sprawdzonych sekcjach. Nie sprawdzono (źródło niedostępne): {names}."
    return "Bez zmian."


def _clean_label(label: str | None) -> str | None:
    if label is None:
        return None
    cleaned = " ".join(label.split())
    return cleaned[:LABEL_MAX_LENGTH] or None
