"""Domena harmonogramu importu krajowego (BK-806): partycje, backoff, budżety, manifest wydania i decyzje o alertach.

Czysty Python (bez HTTP, ORM i GIS). Partycja to para ``(źródło, TERYT)``; wydanie krajowe jest kompletne **tylko**, gdy
wszystkie oczekiwane partycje zakończyły się sukcesem — błąd QA jednej partycji nie publikuje niepełnego wydania jako
kompletnego, a pokrycie jest zawsze liczone z rzeczywistych wyników (nie z liczby uruchomień).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Final, Literal

PartitionStatus = Literal["idle", "running", "succeeded", "failed", "blocked"]
RolloutStage = Literal["pilot", "region", "national"]
STAGE_ORDER: Final[tuple[str, ...]] = ("pilot", "region", "national")
AlertState = Literal["ok", "degraded", "failing"]

# Kody wad danych źródła: ponowienie tego samego pliku da ten sam wynik, więc partycja jest blokowana do zmiany danych.
DATA_DEFECT_PREFIXES: Final[tuple[str, ...]] = ("qa_", "gml_", "contract_")


def is_data_defect(code: str) -> bool:
    return code.startswith(DATA_DEFECT_PREFIXES)


@dataclass(frozen=True)
class PartitionKey:
    source: str
    teryt: str

    def __str__(self) -> str:
        return f"{self.source}:{self.teryt}"


@dataclass
class PartitionRecord:
    key: PartitionKey
    status: str = "idle"
    lease_owner: str | None = None
    lease_until: datetime | None = None
    checkpoint: dict[str, Any] | None = None
    attempts: int = 0
    consecutive_failures: int = 0
    next_attempt_at: datetime | None = None
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error_code: str | None = None
    content_sha256: str | None = None
    item_count: int | None = None
    bytes_downloaded: int | None = None
    failed_runs_total: int = 0


@dataclass(frozen=True)
class BackoffPolicy:
    """Wykładniczy backoff z deterministycznym rozrzutem ±10% (z klucza partycji) — powtarzalny w testach, bez burzy ponowień."""

    base_seconds: float = 60.0
    factor: float = 2.0
    max_seconds: float = 6 * 3600.0

    def delay(self, failures: int, key: PartitionKey) -> timedelta:
        if failures <= 0:
            return timedelta(0)
        raw = min(self.max_seconds, self.base_seconds * self.factor ** (failures - 1))
        jitter = (int(hashlib.sha256(f"{key}:{failures}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF - 0.5) * 0.2
        return timedelta(seconds=min(self.max_seconds, raw * (1 + jitter)))


@dataclass(frozen=True)
class DownloadBudget:
    """Budżet pobierania: bajty na okno, żądania na hosta na minutę i równoległość na hosta — ochrona usług publicznych."""

    max_bytes_per_window: int = 8 * 1024**3
    window_seconds: float = 3600.0
    max_requests_per_host_per_minute: int = 60
    max_concurrent_per_host: int = 2


class HostLimiter:
    """Limiter żądań na host (okno minutowe); zwraca czas oczekiwania, nie śpi — czas wstrzykiwany z zewnątrz."""

    def __init__(self, per_minute: int) -> None:
        if per_minute <= 0:
            raise ValueError("Limit na minutę musi być dodatni.")
        self._per_minute = per_minute
        self._events: dict[str, list[float]] = {}

    def acquire(self, host: str, now: float) -> float:
        events = [t for t in self._events.get(host, []) if now - t < 60.0]
        if len(events) >= self._per_minute:
            self._events[host] = events
            return max(0.0, 60.0 - (now - events[0]))
        events.append(now)
        self._events[host] = events
        return 0.0


class BytesBudget:
    """Okno przesuwne bajtów: ``allow`` mówi, czy partycja o oszacowanym rozmiarze mieści się w budżecie."""

    def __init__(self, limit_bytes: int, window_seconds: float) -> None:
        self._limit = limit_bytes
        self._window = window_seconds
        self._events: list[tuple[float, int]] = []

    def used(self, now: float) -> int:
        self._events = [(t, b) for t, b in self._events if now - t < self._window]
        return sum(b for _, b in self._events)

    def allow(self, size: int, now: float) -> bool:
        return self.used(now) + size <= self._limit

    def record(self, size: int, now: float) -> None:
        self._events.append((now, size))


@dataclass(frozen=True)
class PartitionResult:
    teryt: str
    status: str
    content_sha256: str | None
    item_count: int | None


def coverage_pct(expected: int, succeeded: int) -> float:
    """Pokrycie wydania [%]: udział oczekiwanych partycji z sukcesem; brak oczekiwanych partycji to 0, nie 100."""
    if expected <= 0:
        return 0.0
    return round(100.0 * min(succeeded, expected) / expected, 2)


@dataclass(frozen=True)
class ManifestDecision:
    complete: bool
    expected: int
    succeeded: int
    coverage_pct: float
    missing: tuple[str, ...]
    failed: tuple[str, ...]


def decide_manifest(expected: Iterable[str], results: Mapping[str, PartitionResult]) -> ManifestDecision:
    """Wydanie jest kompletne wyłącznie, gdy KAŻDA oczekiwana partycja ma wynik ``succeeded`` — inaczej częściowe z pokryciem."""
    wanted = list(dict.fromkeys(expected))
    missing = tuple(t for t in wanted if t not in results)
    failed = tuple(t for t in wanted if t in results and results[t].status != "succeeded")
    succeeded = len(wanted) - len(missing) - len(failed)
    return ManifestDecision(
        complete=bool(wanted) and not missing and not failed,
        expected=len(wanted),
        succeeded=succeeded,
        coverage_pct=coverage_pct(len(wanted), succeeded),
        missing=missing,
        failed=failed,
    )


def manifest_sha256(source: str, stage: str, partitions: Mapping[str, Mapping[str, Any]]) -> str:
    """Skrót manifestu niezależny od kolejności partycji — to samo wydanie ma ten sam skrót."""
    payload = json.dumps({"source": source, "stage": stage, "partitions": partitions}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def stage_allows(stage: str, active_stages: Iterable[str]) -> bool:
    """Rollout pilotaż → region → kraj: etap wymaga aktywnego, kompletnego wydania etapu poprzedniego."""
    index = STAGE_ORDER.index(stage)
    return index == 0 or STAGE_ORDER[index - 1] in set(active_stages)


# --- alerty: tylko zmiana stanu lub progu, z deduplikacją -------------------------------------------------------------------


@dataclass(frozen=True)
class AlertObservation:
    """Bieżący stan monitorowanego obiektu (źródło/partycja): stan, odcisk przyczyny i wartości dla opisu alertu."""

    key: str
    state: str
    fingerprint: str
    value: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AlertMemory:
    key: str
    state: str
    fingerprint: str
    last_emitted_at: datetime | None
    emit_count: int = 0
    last_value: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class AlertDecision:
    emit: bool
    kind: str | None  # opened | changed | recovered | reminder


def decide_alert(
    previous: AlertMemory | None, current: AlertObservation, now: datetime, *, reminder_after: timedelta = timedelta(hours=24)
) -> AlertDecision:
    """Alert tylko przy zmianie stanu/progu i z deduplikacją: ten sam stan i ta sama przyczyna nie powtarzają alertu."""
    was = previous.state if previous else "ok"
    if current.state == "ok":
        return AlertDecision(was != "ok", "recovered" if was != "ok" else None)
    if previous is None or was == "ok":
        return AlertDecision(True, "opened")
    if current.state != was:
        return AlertDecision(True, "changed")
    if current.fingerprint != previous.fingerprint:
        return AlertDecision(True, "changed")
    if previous.last_emitted_at is None or now - previous.last_emitted_at >= reminder_after:
        return AlertDecision(True, "reminder")
    return AlertDecision(False, None)


def fingerprint(*parts: object) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:32]
