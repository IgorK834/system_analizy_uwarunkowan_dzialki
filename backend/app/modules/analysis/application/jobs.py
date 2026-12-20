"""Zadania analizy asynchronicznej (#338, ADR-045): sekcje postępu, śledzenie etapów i port kolejki.

``JobProgress`` jest ujściem postępu orkiestratora (``app/core/progress.py``): zamienia zdarzenia etapów na statusy sekcji
(``pending|running|done|failed|cancelled``) i zbiera wyniki cząstkowe. Nie zna bazy — zapisem stanu zajmuje się worker
przez port ``JobStore``, którego adapterem jest ``infrastructure/job_store.py``.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Final, Protocol

JOB_ACTIVE_STATUSES: Final[tuple[str, ...]] = ("queued", "running")
JOB_TERMINAL_STATUSES: Final[tuple[str, ...]] = ("succeeded", "failed", "cancelled")

# Kody błędów zadania, których nie niesie wyjątek domenowy.
ERROR_WORKER_LOST: Final[str] = "WORKER_LOST"
ERROR_QUEUE_TIMEOUT: Final[str] = "QUEUE_TIMEOUT"

Snapshot = tuple[dict[str, Any], dict[str, Any], "str | None"]
"""``(sekcje, wyniki_cząstkowe, first_section_at)`` — stan postępu do zapisu."""


@dataclass(frozen=True)
class SectionSpec:
    """Sekcja postępu: etapy orkiestratora, które do niej należą, i warunek ukończenia.

    ``required`` to lista grup — sekcja jest gotowa, gdy w każdej grupie ukończył się co najmniej jeden etap
    (grupa z kilkoma etapami = „któryś z”; ścieżka analizy wstrzymanej pomija część etapów).
    """

    key: str
    label: str
    stages: frozenset[str]
    required: tuple[frozenset[str], ...]


def _spec(key: str, label: str, stages: tuple[str, ...], required: tuple[tuple[str, ...], ...]) -> SectionSpec:
    return SectionSpec(key, label, frozenset(stages), tuple(frozenset(group) for group in required))


SECTIONS: Final[tuple[SectionSpec, ...]] = (
    _spec("parcel", "Działka i geometria", ("parcel_lookup", "cache_lookup", "geometry"), (("geometry",),)),
    _spec(
        "environment",
        "Uzbrojenie, ryzyka i rzeźba terenu",
        ("context_gather", "kiut_coverage", "terrain_relief", "isok_flood", "gdos_nature", "kiut_network", "nmt_extremes"),
        (("context_gather",),),
    ),
    _spec(
        "local_context",
        "Droga, zabudowa, pokrycie terenu i EGiB",
        ("bdot_context_local", "land_cover_local", "egib", "optional_contexts_network"),
        (("bdot_context_local",), ("egib",)),
    ),
    _spec(
        "mpzp",
        "Miejscowy plan (MPZP)",
        (
            "mpzp_vector_local",
            "mpzp_discovery_kimpzp",
            "mpzp_ru_channel",
            "mpzp_document_pin",
            "mpzp_zones_total",
            "mpzp_document_fetch",
            "mpzp_index_lookup",
            "mpzp_ocr",
        ),
        (("mpzp_vector_local",), ("mpzp_discovery_kimpzp",), ("mpzp_zones_total", "mpzp_document_pin")),
    ),
    _spec(
        "pog",
        "Plan ogólny gminy (POG)",
        ("pog_total", "pog_local_release", "pog_vector_fetch"),
        (("pog_total",),),
    ),
    _spec(
        "finalize",
        "Ocena jakości i zapis",
        ("quality_completeness", "report_basemap", "save_analysis"),
        (("save_analysis",),),
    ),
)
SECTION_KEYS: Final[tuple[str, ...]] = tuple(spec.key for spec in SECTIONS)
SECTION_LABELS: Final[dict[str, str]] = {spec.key: spec.label for spec in SECTIONS}
_STAGE_TO_SECTION: Final[dict[str, SectionSpec]] = {stage: spec for spec in SECTIONS for stage in spec.stages}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def empty_sections() -> dict[str, dict[str, Any]]:
    return {spec.key: {"status": "pending", "started_at": None, "finished_at": None} for spec in SECTIONS}


class JobProgress:
    """Ujście postępu jednego zadania (bezpieczne wątkowo; wołane z pętli zdarzeń i z wątków roboczych)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._completed: dict[str, set[str]] = {spec.key: set() for spec in SECTIONS}
        self._sections = empty_sections()
        self._partials: dict[str, Any] = {}
        self._dirty = True
        self.first_section_at: str | None = None

    # --- ProgressSink -------------------------------------------------------------------------------------------
    def stage_started(self, name: str) -> None:
        spec = _STAGE_TO_SECTION.get(name)
        if spec is None:
            return
        with self._lock:
            section = self._sections[spec.key]
            if section["status"] == "pending":
                section["status"] = "running"
                section["started_at"] = now_iso()
                self._dirty = True

    def stage_finished(self, name: str, completed: bool) -> None:
        spec = _STAGE_TO_SECTION.get(name)
        if spec is None or not completed:
            return
        with self._lock:
            self._completed[spec.key].add(name)
            if self._sections[spec.key]["status"] == "done":
                return
            if all(group & self._completed[spec.key] for group in spec.required):
                self._mark_done(spec.key)

    def partial(self, section: str, data: dict[str, Any]) -> None:
        if section not in self._sections:
            return
        with self._lock:
            self._partials[section] = data
            self._dirty = True

    # --- stan -----------------------------------------------------------------------------------------------------
    def _mark_done(self, key: str) -> None:
        section = self._sections[key]
        stamp = now_iso()
        if section["started_at"] is None:
            section["started_at"] = stamp
        section["status"] = "done"
        section["finished_at"] = stamp
        if self.first_section_at is None:
            self.first_section_at = stamp
        self._dirty = True

    def finish(self, outcome: str) -> None:
        """Domyka sekcje po zakończeniu zadania: sukces → ``done``; porażka/anulowanie → sekcje w toku ``failed``/``cancelled``."""
        with self._lock:
            for key, section in self._sections.items():
                if outcome == "succeeded":
                    if section["status"] != "done":
                        self._mark_done(key)
                elif section["status"] == "running":
                    section["status"] = "failed" if outcome == "failed" else "cancelled"
                    section["finished_at"] = now_iso()
                    self._dirty = True

    def final_snapshot(self) -> Snapshot:
        """Stan do zapisu końcowego (zawsze, niezależnie od zmian od ostatniego odczytu)."""
        with self._lock:
            self._dirty = False
            sections = {key: dict(value) for key, value in self._sections.items()}
            return sections, dict(self._partials), self.first_section_at

    def take_snapshot(self, *, force: bool = False) -> Snapshot | None:
        """Zwraca stan do zapisu, jeśli zmienił się od ostatniego odczytu (``force`` — zawsze)."""
        with self._lock:
            if not self._dirty and not force:
                return None
            self._dirty = False
            sections = {key: dict(value) for key, value in self._sections.items()}
            return sections, dict(self._partials), self.first_section_at


@dataclass(frozen=True)
class ClaimedAnalysisJob:
    job_id: str
    request: dict[str, Any]
    force_refresh: bool
    attempt: int
    request_id: str | None
    created_at: datetime


@dataclass(frozen=True)
class JobFailure:
    code: str
    http_status: int
    detail: str


@dataclass(frozen=True)
class JobTick:
    """Wynik zapisu postępu: ``alive`` = zadanie nadal należy do tego workera, ``cancel`` = zażądano anulowania."""

    alive: bool = True
    cancel: bool = False


class JobStore(Protocol):
    """Port kolejki zadań (adapter: ``infrastructure/job_store.py``); każda metoda to jedna krótka transakcja."""

    def claim_next(self, *, worker_id: str, lease_seconds: float) -> ClaimedAnalysisJob | None: ...

    def tick(
        self, job: ClaimedAnalysisJob, *, worker_id: str, lease_seconds: float, snapshot: Snapshot | None
    ) -> JobTick: ...

    def check(self, job: ClaimedAnalysisJob, *, worker_id: str) -> JobTick: ...

    def complete(self, job: ClaimedAnalysisJob, *, worker_id: str, analysis_id: int | None, snapshot: Snapshot) -> bool: ...

    def fail(self, job: ClaimedAnalysisJob, *, worker_id: str, failure: JobFailure, snapshot: Snapshot) -> bool: ...

    def mark_cancelled(self, job: ClaimedAnalysisJob, *, worker_id: str, snapshot: Snapshot) -> bool: ...

    def release(self, job: ClaimedAnalysisJob, *, worker_id: str) -> bool: ...
