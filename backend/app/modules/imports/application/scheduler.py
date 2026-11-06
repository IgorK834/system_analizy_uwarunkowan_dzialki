"""Harmonogram importu krajowego (BK-806): partycje źródło+TERYT, dzierżawy, checkpointy, backoff, budżety, wydania i alerty.

Proces roboczy tego samego modularnego monolitu z trwałą kolejką w PostgreSQL (ADR-033; bez zewnętrznej kolejki). Jedna partycja to
``(źródło, TERYT)``: przejmowana atomowo z dzierżawą i blokadą doradczą (dwa procesy nie importują tego samego zakresu), z
checkpointem (przerwanie nie gubi ani nie dubluje obiektów — wznowienie od checkpointu), deduplikacją po SHA (identyczna treść nie
jest publikowana ponownie), wykładniczym backoffem oraz limitami na host i budżetem pobierania.

Wydanie krajowe (manifest) powstaje atomowo i jest aktywne tylko, gdy KAŻDA oczekiwana partycja zakończyła się sukcesem; wynik
niepełny jest zapisywany jako ``partial`` z rzeczywistym pokryciem i nie zmienia aktywnego wskazania. Wycofanie przestawia
wskazanie na poprzednie wydanie bez kasowania historii. Alerty są wysyłane wyłącznie przy zmianie stanu/progu (z deduplikacją).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from app.modules.imports.domain.scheduler import (
    STAGE_ORDER,
    AlertDecision,
    AlertMemory,
    AlertObservation,
    BackoffPolicy,
    BytesBudget,
    DownloadBudget,
    HostLimiter,
    ManifestDecision,
    PartitionKey,
    PartitionRecord,
    PartitionResult,
    decide_alert,
    decide_manifest,
    fingerprint,
    is_data_defect,
    manifest_sha256,
    stage_allows,
)

logger = logging.getLogger(__name__)


class LeaseLost(Exception):
    """Dzierżawa partycji wygasła albo została przejęta — proces musi przerwać pracę bez zapisu wyniku."""


class RollbackError(Exception):
    """Brak wydania, do którego można wrócić (nie ma aktywnego albo wcześniejszego kompletnego wydania)."""


class PartitionFailure(Exception):
    """Błąd partycji z kodem przyczyny; wada danych źródła (``qa_*``, ``gml_*``) blokuje partycję do zmiany danych."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class PartitionOutcome:
    content_sha256: str
    item_count: int
    bytes_downloaded: int = 0
    requests: int = 0


class RunControl(Protocol):
    resume: dict[str, Any] | None

    def checkpoint(self, data: dict[str, Any]) -> None:
        """Zapisuje checkpoint i przedłuża dzierżawę; ``LeaseLost``, gdy dzierżawa przepadła."""
        ...


class PartitionRunner(Protocol):
    host: str

    def estimated_bytes(self, key: PartitionKey) -> int: ...

    def run(self, key: PartitionKey, control: RunControl) -> PartitionOutcome: ...


@dataclass
class ManifestRecord:
    id: int
    source: str
    stage: str
    status: str
    is_active: bool
    complete: bool
    expected: int
    succeeded: int
    coverage_pct: float
    partitions: dict[str, dict[str, Any]]
    manifest_sha256: str
    previous_id: int | None
    created_at: datetime
    note: str | None = None


class SchedulerRepository(Protocol):
    def ensure_partitions(self, source: str, teryts: Sequence[str]) -> int: ...

    def claim(
        self, source: str, worker: str, now: datetime, lease_seconds: int, limit: int, refresh_after: timedelta
    ) -> list[PartitionRecord]: ...

    def save_checkpoint(self, key: PartitionKey, worker: str, data: dict[str, Any], now: datetime, lease_seconds: int) -> bool: ...

    def release(self, key: PartitionKey, worker: str) -> None: ...

    def complete(
        self, key: PartitionKey, worker: str, now: datetime, outcome: PartitionOutcome, *, unchanged: bool
    ) -> bool: ...

    def fail(
        self, key: PartitionKey, worker: str, now: datetime, code: str, next_attempt_at: datetime | None, *, blocked: bool
    ) -> bool: ...

    def partitions(self, source: str) -> list[PartitionRecord]: ...

    def active_manifest(self, source: str) -> ManifestRecord | None: ...

    def manifests(self, source: str, limit: int) -> list[ManifestRecord]: ...

    def save_manifest(
        self, source: str, stage: str, decision: ManifestDecision, partitions: dict[str, dict[str, Any]], sha: str,
        *, activate: bool, note: str | None,
    ) -> ManifestRecord: ...

    def rollback(self, source: str, to_manifest_id: int | None, note: str | None) -> ManifestRecord: ...

    def alert_memory(self, key: str) -> AlertMemory | None: ...

    def save_alert(self, observation: AlertObservation, decision: AlertDecision, now: datetime) -> None: ...


@dataclass
class CycleReport:
    claimed: int = 0
    succeeded: int = 0
    unchanged: int = 0
    failed: int = 0
    blocked: int = 0
    deferred_budget: int = 0
    deferred_host: int = 0
    lease_lost: int = 0
    interrupted: int = 0
    keys: list[str] = field(default_factory=list)


class _Control:
    def __init__(self, repo: SchedulerRepository, key: PartitionKey, worker: str, clock: Callable[[], datetime],
                 lease_seconds: int, resume: dict[str, Any] | None) -> None:
        self._repo, self._key, self._worker, self._clock, self._lease = repo, key, worker, clock, lease_seconds
        self.resume = resume

    def checkpoint(self, data: dict[str, Any]) -> None:
        if not self._repo.save_checkpoint(self._key, self._worker, data, self._clock(), self._lease):
            raise LeaseLost(str(self._key))


class ImportScheduler:
    def __init__(
        self,
        repo: SchedulerRepository,
        *,
        worker_id: str,
        clock: Callable[[], datetime],
        monotonic: Callable[[], float],
        backoff: BackoffPolicy | None = None,
        budget: DownloadBudget | None = None,
        lease_seconds: int = 900,
        refresh_after: timedelta = timedelta(days=1),
    ) -> None:
        self._repo = repo
        self._worker = worker_id
        self._clock = clock
        self._monotonic = monotonic
        self._backoff = backoff or BackoffPolicy()
        self._budget = budget or DownloadBudget()
        self._lease = lease_seconds
        self._refresh_after = refresh_after
        self._host_limiter = HostLimiter(self._budget.max_requests_per_host_per_minute)
        self._bytes = BytesBudget(self._budget.max_bytes_per_window, self._budget.window_seconds)

    def run_cycle(self, source: str, runner: PartitionRunner, *, max_partitions: int = 10) -> CycleReport:
        """Jeden cykl: przejmuje do ``max_partitions`` należnych partycji i wykonuje je po kolei (budżety i limity na hosta)."""
        report = CycleReport()
        claimed = self._repo.claim(source, self._worker, self._clock(), self._lease, max_partitions, self._refresh_after)
        report.claimed = len(claimed)
        for index, record in enumerate(claimed):
            key = record.key
            estimate = runner.estimated_bytes(key)
            now = self._monotonic()
            if not self._bytes.allow(estimate, now):
                self._repo.release(key, self._worker)
                report.deferred_budget += 1
                continue
            if self._host_limiter.acquire(runner.host, now) > 0:
                # Host wyczerpał limit minutowy: oddajemy resztę partycji do następnego cyklu zamiast czekać z dzierżawą.
                for rest in claimed[index:]:
                    self._repo.release(rest.key, self._worker)
                report.deferred_host += len(claimed) - index
                break
            self._run_one(record, runner, report)
        return report

    def _run_one(self, record: PartitionRecord, runner: PartitionRunner, report: CycleReport) -> None:
        key = record.key
        control = _Control(self._repo, key, self._worker, self._clock, self._lease, record.checkpoint)
        try:
            outcome = runner.run(key, control)
        except LeaseLost:
            report.lease_lost += 1
            return
        except PartitionFailure as exc:
            blocked = is_data_defect(exc.code)
            delay = None if blocked else self._backoff.delay(record.consecutive_failures + 1, key)
            now = self._clock()
            self._repo.fail(key, self._worker, now, exc.code, now + delay if delay else None, blocked=blocked)
            report.blocked += blocked
            report.failed += not blocked
            return
        except Exception as exc:  # noqa: BLE001 - przerwanie (np. zabicie procesu) zostawia checkpoint; ponowna próba z backoffem
            logger.warning("Partycja %s przerwana: %s", key, type(exc).__name__)
            now = self._clock()
            delay = self._backoff.delay(record.consecutive_failures + 1, key)
            self._repo.fail(key, self._worker, now, f"interrupted_{type(exc).__name__}", now + delay, blocked=False)
            report.interrupted += 1
            report.failed += 1
            return
        unchanged = record.last_success_at is not None and record.content_sha256 == outcome.content_sha256
        if self._repo.complete(key, self._worker, self._clock(), outcome, unchanged=unchanged):
            self._bytes.record(outcome.bytes_downloaded, self._monotonic())
            report.succeeded += 1
            report.unchanged += unchanged
            report.keys.append(str(key))
        else:
            report.lease_lost += 1

    # --- wydania: manifest, rollout, rollback -------------------------------------------------------------------------

    def publish_release(
        self, source: str, stage: str, expected: Sequence[str], *, note: str | None = None
    ) -> ManifestRecord:
        """Atomowy manifest wydania: aktywny tylko przy komplecie sukcesów i dozwolonym etapie rolloutu; inaczej ``partial``."""
        if stage not in STAGE_ORDER:
            raise ValueError(f"Nieznany etap rolloutu: {stage}")
        by_teryt = {p.key.teryt: p for p in self._repo.partitions(source)}
        results = {
            teryt: PartitionResult(teryt, p.status, p.content_sha256, p.item_count) for teryt, p in by_teryt.items()
        }
        decision = decide_manifest(expected, results)
        partitions = {
            teryt: {"status": r.status, "sha256": r.content_sha256, "items": r.item_count}
            for teryt, r in results.items()
            if teryt in set(expected)
        }
        active = self._repo.manifests(source, 50)
        active_stages = [m.stage for m in active if m.is_active and m.complete]
        allowed = stage_allows(stage, active_stages)
        activate = decision.complete and allowed
        note_text = note
        if decision.complete and not allowed:
            note_text = (note + "; " if note else "") + f"etap {stage} wymaga aktywnego, kompletnego wydania etapu poprzedniego"
        return self._repo.save_manifest(
            source, stage, decision, partitions, manifest_sha256(source, stage, partitions), activate=activate, note=note_text
        )

    def rollback(self, source: str, to_manifest_id: int | None = None, *, note: str | None = None) -> ManifestRecord:
        """Przestawia aktywne wskazanie na wcześniejsze kompletne wydanie; historia (manifesty) zostaje."""
        return self._repo.rollback(source, to_manifest_id, note)


# --- alerty -----------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AlertMessage:
    key: str
    kind: str
    state: str
    summary: str
    value: Mapping[str, Any]
    at: datetime


class AlertSink(Protocol):
    def emit(self, message: AlertMessage) -> None: ...


@dataclass(frozen=True)
class AlertThresholds:
    failing_partitions: int = 3
    consecutive_failures: int = 3
    stale_after: timedelta = timedelta(days=2)
    min_coverage_pct: float = 90.0


def observe_source(
    source: str, partitions: Sequence[PartitionRecord], active: ManifestRecord | None, expected: int, now: datetime,
    thresholds: AlertThresholds,
) -> list[AlertObservation]:
    """Stan zdrowia i świeżości źródła jako obserwacje alertów (klucze ``import:<źródło>:health|freshness``)."""
    failing = [p for p in partitions if p.status in {"failed", "blocked"} and (p.status == "blocked" or p.consecutive_failures >= thresholds.consecutive_failures)]
    codes = sorted({p.last_error_code or "unknown" for p in failing})
    succeeded = sum(1 for p in partitions if p.status == "succeeded" or p.last_success_at is not None)
    coverage = 100.0 * succeeded / expected if expected else 0.0
    if len(failing) >= thresholds.failing_partitions or (expected and coverage < thresholds.min_coverage_pct and partitions):
        state = "failing"
    elif failing:
        state = "degraded"
    else:
        state = "ok"
    health = AlertObservation(
        f"import:{source}:health", state, fingerprint(state, *codes),
        {"failing_partitions": len(failing), "error_codes": codes, "coverage_pct": round(coverage, 2), "expected": expected},
    )
    last_success = max((p.last_success_at for p in partitions if p.last_success_at), default=None)
    stale = last_success is None or now - last_success > thresholds.stale_after
    freshness = AlertObservation(
        f"import:{source}:freshness", "failing" if stale and partitions else "ok", fingerprint("stale" if stale else "fresh"),
        {"last_success_at": last_success.isoformat() if last_success else None, "active_release": active.id if active else None},
    )
    return [health, freshness]


def dispatch_alerts(
    repo: SchedulerRepository, sinks: Sequence[AlertSink], observations: Sequence[AlertObservation], now: datetime,
    *, reminder_after: timedelta = timedelta(hours=24),
) -> list[AlertMessage]:
    """Wysyła alerty tylko przy zmianie stanu/progu (deduplikacja przez pamięć stanu); zwraca faktycznie wysłane."""
    sent: list[AlertMessage] = []
    for observation in observations:
        decision = decide_alert(repo.alert_memory(observation.key), observation, now, reminder_after=reminder_after)
        repo.save_alert(observation, decision, now)
        if not decision.emit or decision.kind is None:
            continue
        message = AlertMessage(
            observation.key, decision.kind, observation.state,
            f"{observation.key}: {observation.state} ({decision.kind})", dict(observation.value), now,
        )
        for sink in sinks:
            try:
                sink.emit(message)
            except Exception:  # noqa: BLE001 - awaria kanału alertów nie przerywa harmonogramu
                logger.warning("Kanał alertów %s nie przyjął alertu %s", type(sink).__name__, observation.key)
        sent.append(message)
    return sent


# --- dashboard (odczyt dla operatora) --------------------------------------------------------------------------------------


def _manifest_summary(manifest: ManifestRecord) -> dict[str, Any]:
    return {
        "id": manifest.id, "stage": manifest.stage, "status": manifest.status, "is_active": manifest.is_active,
        "complete": manifest.complete, "expected": manifest.expected, "succeeded": manifest.succeeded,
        "coverage_pct": manifest.coverage_pct, "manifest_sha256": manifest.manifest_sha256, "note": manifest.note,
        "created_at": manifest.created_at.isoformat(), "previous_id": manifest.previous_id,
    }


def build_import_dashboard(
    repo: SchedulerRepository, source: str, now: datetime, *, expected: int | None = None, refresh_interval: timedelta = timedelta(days=1),
    thresholds: AlertThresholds | None = None,
) -> dict[str, Any]:
    """Dane panelu operacyjnego: świeżość, pokrycie, opóźnienie, nieudane przebiegi, liczności i ostatnie wydanie (rzeczywiste, z bazy)."""
    limits = thresholds or AlertThresholds()
    partitions = repo.partitions(source)
    total = expected if expected is not None else len(partitions)
    counts: dict[str, int] = {}
    for item in partitions:
        counts[item.status] = counts.get(item.status, 0) + 1
    succeeded = counts.get("succeeded", 0)
    last_success = max((p.last_success_at for p in partitions if p.last_success_at), default=None)
    oldest = min((p.last_success_at for p in partitions if p.last_success_at), default=None)
    lag = (now - last_success).total_seconds() if last_success else None
    codes: dict[str, int] = {}
    for item in partitions:
        if item.status in {"failed", "blocked"} and item.last_error_code:
            codes[item.last_error_code] = codes.get(item.last_error_code, 0) + 1
    manifests = repo.manifests(source, 10)
    active = next((m for m in manifests if m.is_active), None)
    memories = [repo.alert_memory(f"import:{source}:{kind}") for kind in ("health", "freshness")]
    return {
        "source": source,
        "generated_at": now.isoformat(),
        "expected_partitions": total,
        "status_counts": counts,
        "coverage": {"succeeded": succeeded, "expected": total, "pct": round(100.0 * succeeded / total, 2) if total else 0.0},
        "freshness": {
            "last_success_at": last_success.isoformat() if last_success else None,
            "oldest_partition_success_at": oldest.isoformat() if oldest else None,
            "lag_seconds": lag,
            "stale": lag is None or lag > limits.stale_after.total_seconds(),
            "refresh_interval_seconds": refresh_interval.total_seconds(),
        },
        "failed_runs": {
            "total": sum(p.failed_runs_total for p in partitions),
            "partitions_failing": counts.get("failed", 0) + counts.get("blocked", 0),
            "top_errors": [{"code": c, "count": n} for c, n in sorted(codes.items(), key=lambda kv: (-kv[1], kv[0]))[:10]],
        },
        "counts": {
            "items_total": sum(p.item_count or 0 for p in partitions),
            "bytes_total": sum(p.bytes_downloaded or 0 for p in partitions),
        },
        "active_release": _manifest_summary(active) if active else None,
        "last_release": _manifest_summary(manifests[0]) if manifests else None,
        "releases": [_manifest_summary(m) for m in manifests],
        "failing_partitions": [
            {
                "teryt": p.key.teryt, "status": p.status, "error_code": p.last_error_code,
                "consecutive_failures": p.consecutive_failures,
                "next_attempt_at": p.next_attempt_at.isoformat() if p.next_attempt_at else None,
            }
            for p in partitions if p.status in {"failed", "blocked"}
        ][:50],
        "alerts": [
            {"key": m.key, "state": m.state, "emit_count": m.emit_count,
             "last_emitted_at": m.last_emitted_at.isoformat() if m.last_emitted_at else None,
             "detail": dict(m.last_value) if m.last_value else None}
            for m in memories if m is not None and m.state != "ok"
        ],
    }
