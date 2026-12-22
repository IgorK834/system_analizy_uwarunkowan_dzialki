"""Przypadek użycia: geologia i wody podziemne w otoczeniu działki (#320, AU-214).

Sekcja składa się z dwóch niezależnych części pobieranych osobno: warunków budowlanych (poligony PmgiP300K) oraz obiektów
punktowych w promieniu (CBDH, CBDG). Statusy sekcji są rozłączne: ``available`` (jest co najmniej jeden fakt), ``no_match``
(zarezerwowany: obie części sprawdzone, nic nie znaleziono — w praktyce brak poligonu daje ``no_coverage``), ``no_coverage``
(działka poza wydzieleniami mapy, w promieniu brak obiektów; to NIE „dobre warunki”), ``unavailable`` (błąd usługi, zmiana
kontraktu, odpowiedź obcięta — także gdy druga część nic nie znalazła), ``unknown`` (niemożliwe rozstrzygnięcie).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from shapely import from_wkt

from app.modules.analysis.domain.geology import (
    FULL_COVERAGE_PCT,
    REASON_CONDITIONS_NOT_MAPPED,
    REASON_CONDITIONS_PARTIAL,
    REASON_CONDITIONS_UNAVAILABLE,
    REASON_CONTRACT_MISMATCH,
    REASON_OBJECTS_UNAVAILABLE,
    REASON_SOURCE_NOT_RUNNABLE,
    REASON_UNEXPECTED_ERROR,
    ConditionHit,
    ConditionPolygon,
    GeologyObject,
    ObjectCandidate,
    ObjectsSummary,
    measure_conditions,
    measure_objects,
    summarize_objects,
)


class GeologyServiceError(Exception):
    """Błąd całego zapytania (np. pusta geometria) z kodem przyczyny."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class GeologyFetch:
    """Surowy wynik adaptera: każda część ma wartość albo kod błędu (nigdy oba)."""

    conditions: tuple[ConditionPolygon, ...] | None
    conditions_error: str | None
    objects: tuple[GeologyObject, ...] | None
    objects_error: str | None
    fetched_at: datetime
    source_url: str
    artifact_sha256: str | None
    request_count: int


class GeologyPort(Protocol):
    source_url: str

    def fetch(self, parcel_wkt: str, radius_m: float) -> GeologyFetch: ...


@dataclass(frozen=True)
class GeologyOutcome:
    status: str
    reason_code: str | None
    radius_m: float | None = None
    candidate_limit: int | None = None
    conditions_status: str | None = None
    conditions_reason: str | None = None
    conditions: tuple[ConditionHit, ...] = ()
    conditions_covered_pct: float | None = None
    objects_status: str | None = None
    objects_reason: str | None = None
    objects: tuple[ObjectCandidate, ...] = ()
    objects_summary: ObjectsSummary | None = None
    objects_truncated: bool = False
    fetched_at: datetime | None = None
    source_url: str | None = None
    artifact_sha256: str | None = None
    request_count: int = 0
    warnings: tuple[str, ...] = field(default_factory=tuple)


def analyze_geology(
    port: GeologyPort | None, parcel_wkt: str | None, *, radius_m: float, candidate_limit: int
) -> GeologyOutcome:
    """Warunki budowlane i obiekty w promieniu; błąd źródła nigdy nie jest „brakiem ograniczeń”."""
    if port is None:
        return GeologyOutcome("unavailable", REASON_SOURCE_NOT_RUNNABLE, radius_m=radius_m)
    if not parcel_wkt:
        return GeologyOutcome("unknown", REASON_UNEXPECTED_ERROR, radius_m=radius_m, source_url=port.source_url)
    try:
        parcel = from_wkt(parcel_wkt)
        if parcel.is_empty or parcel.area <= 0:
            raise GeologyServiceError(REASON_CONTRACT_MISMATCH, "Pusta geometria działki.")
        fetched = port.fetch(parcel_wkt, radius_m)
    except GeologyServiceError as exc:
        return GeologyOutcome("unavailable", exc.reason_code, radius_m=radius_m, source_url=port.source_url)
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd to „nie ustalono”, nie brak ograniczeń
        return GeologyOutcome("unknown", REASON_UNEXPECTED_ERROR, radius_m=radius_m, source_url=port.source_url)

    common: dict[str, Any] = {
        "radius_m": radius_m, "candidate_limit": candidate_limit, "fetched_at": fetched.fetched_at,
        "source_url": fetched.source_url, "artifact_sha256": fetched.artifact_sha256, "request_count": fetched.request_count,
    }
    warnings: list[str] = []

    cond_status: str
    cond_reason: str | None = None
    hits: tuple[ConditionHit, ...] = ()
    covered: float | None = None
    if fetched.conditions is None:
        cond_status, cond_reason = "unavailable", fetched.conditions_error or REASON_CONDITIONS_UNAVAILABLE
        warnings.append("Warunków budowlanych (mapa 1:300 000) nie udało się sprawdzić — brak danych nie oznacza dobrych warunków.")
    else:
        measured = measure_conditions(parcel, list(fetched.conditions))
        hits, covered = measured.hits, measured.covered_pct
        if not hits:
            cond_status, cond_reason = "no_coverage", REASON_CONDITIONS_NOT_MAPPED
        else:
            cond_status = "available"
            if covered < FULL_COVERAGE_PCT:
                cond_reason = REASON_CONDITIONS_PARTIAL
                warnings.append(
                    f"Wydzielenia mapy obejmują {covered:.1f}% działki; pozostała część nie ma opisu warunków budowlanych.".replace(".", ",")
                )

    obj_status: str
    obj_reason: str | None = None
    items: list[ObjectCandidate] = []
    if fetched.objects is None:
        obj_status, obj_reason = "unavailable", fetched.objects_error or REASON_OBJECTS_UNAVAILABLE
        warnings.append("Obiektów hydrogeologicznych i otworów w promieniu nie udało się sprawdzić — brak danych nie oznacza braku wody.")
    else:
        items = measure_objects(parcel, list(fetched.objects), radius_m)
        obj_status = "available" if items else "no_match"
    truncated = len(items) > candidate_limit
    kept = tuple(items[:candidate_limit])
    summary = summarize_objects(items) if obj_status in {"available", "no_match"} else None

    base = {
        **common, "conditions_status": cond_status, "conditions_reason": cond_reason, "conditions": hits,
        "conditions_covered_pct": covered, "objects_status": obj_status, "objects_reason": obj_reason, "objects": kept,
        "objects_summary": summary, "objects_truncated": truncated, "warnings": tuple(warnings),
    }
    if cond_status == "available" or obj_status == "available":
        reason = None
        if cond_status == "unavailable":
            reason = cond_reason
        elif obj_status == "unavailable":
            reason = obj_reason
        elif cond_reason in {REASON_CONDITIONS_PARTIAL, REASON_CONDITIONS_NOT_MAPPED}:
            reason = cond_reason
        return GeologyOutcome("available", reason, **base)
    if "unavailable" in {cond_status, obj_status}:
        return GeologyOutcome("unavailable", cond_reason if cond_status == "unavailable" else obj_reason, **base)
    return GeologyOutcome("no_coverage", REASON_CONDITIONS_NOT_MAPPED, **base)
