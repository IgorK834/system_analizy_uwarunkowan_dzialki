"""Przypadek użycia: osuwiska i ruchy masowe w otoczeniu działki (#315, AU-209).

Statusy rozłączne: ``available`` (strefa w promieniu), ``no_match`` (gmina w zasięgu opracowania, nic w promieniu — nie dowód
braku osuwiska), ``no_coverage`` (gmina poza listą opracowań SOPO — nigdy „brak osuwisk”), ``unavailable`` (błąd usługi,
zmiana kontraktu, odpowiedź obcięta), ``unknown`` (niemożliwe rozstrzygnięcie).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from shapely import from_wkt

from app.modules.analysis.domain.landslides import (
    REASON_COMMUNE_NOT_LISTED,
    REASON_COMMUNE_NOT_MAPPED,
    REASON_CONTRACT_MISMATCH,
    REASON_NO_FEATURES_IN_RADIUS,
    REASON_SEARCH_AREA_PARTIAL,
    REASON_SOURCE_NOT_RUNNABLE,
    REASON_UNEXPECTED_ERROR,
    LandslideCandidate,
    LandslideSummary,
    SopoCommune,
    SopoFeature,
    measure,
    summarize,
)
from shapely.geometry.base import BaseGeometry


class SopoServiceError(Exception):
    """Błąd usługi z kodem przyczyny (limit czasu, HTTP, zmiana kontraktu, obcięta odpowiedź)."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class SopoFetch:
    features: tuple[SopoFeature, ...]
    communes: tuple[SopoCommune, ...]
    coverage: BaseGeometry
    fetched_at: datetime
    source_url: str
    artifact_sha256: str | None
    request_count: int


class SopoPort(Protocol):
    source_url: str

    def fetch(self, parcel_wkt: str, radius_m: float) -> SopoFetch: ...


@dataclass(frozen=True)
class LandslidesOutcome:
    status: str
    reason_code: str | None
    radius_m: float | None = None
    candidate_limit: int | None = None
    items: tuple[LandslideCandidate, ...] = ()
    summary: LandslideSummary | None = None
    truncated: bool = False
    parcel_in_register: bool | None = None
    search_area_within_coverage: bool | None = None
    communes: tuple[SopoCommune, ...] = ()
    fetched_at: datetime | None = None
    source_url: str | None = None
    artifact_sha256: str | None = None
    request_count: int = 0
    warnings: tuple[str, ...] = field(default_factory=tuple)


def analyze_landslides(
    port: SopoPort | None, parcel_wkt: str | None, *, radius_m: float, candidate_limit: int
) -> LandslidesOutcome:
    """Strefy osuwisk i tereny zagrożone w promieniu; błąd źródła nigdy nie jest „brakiem osuwisk”."""
    if port is None:
        return LandslidesOutcome("unavailable", REASON_SOURCE_NOT_RUNNABLE, radius_m=radius_m)
    if not parcel_wkt:
        return LandslidesOutcome("unknown", REASON_UNEXPECTED_ERROR, radius_m=radius_m, source_url=port.source_url)
    try:
        parcel = from_wkt(parcel_wkt)
        if parcel.is_empty or parcel.area <= 0:
            raise SopoServiceError(REASON_CONTRACT_MISMATCH, "Pusta geometria działki.")
        fetched = port.fetch(parcel_wkt, radius_m)
    except SopoServiceError as exc:
        return LandslidesOutcome("unavailable", exc.reason_code, radius_m=radius_m, source_url=port.source_url)
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd to „nie ustalono”, nie brak osuwisk
        return LandslidesOutcome("unknown", REASON_UNEXPECTED_ERROR, radius_m=radius_m, source_url=port.source_url)

    in_register = bool(fetched.communes) and parcel.intersects(fetched.coverage)
    search_area = parcel.buffer(radius_m)
    within = bool(in_register) and search_area.difference(fetched.coverage).area <= 1.0
    measured = measure(parcel, list(fetched.features), radius_m)
    truncated = len(measured) > candidate_limit
    kept = tuple(measured[:candidate_limit])
    common: dict[str, Any] = {
        "radius_m": radius_m,
        "candidate_limit": candidate_limit,
        "communes": fetched.communes,
        "fetched_at": fetched.fetched_at,
        "source_url": fetched.source_url,
        "artifact_sha256": fetched.artifact_sha256,
        "request_count": fetched.request_count,
        "parcel_in_register": in_register,
        "search_area_within_coverage": within,
    }
    if measured:
        warnings: list[str] = []
        reason = None
        if not in_register:
            reason = REASON_COMMUNE_NOT_LISTED
            warnings.append(
                "Gmina działki nie występuje na liście opracowań SOPO; strefy w promieniu są faktem ze źródła, ale pokrycie "
                "opracowaniem jest niepotwierdzone."
            )
        return LandslidesOutcome(
            "available", reason, items=kept, summary=summarize(list(kept)), truncated=truncated, warnings=tuple(warnings), **common
        )
    if not in_register:
        return LandslidesOutcome("no_coverage", REASON_COMMUNE_NOT_MAPPED, **common)
    reason = REASON_NO_FEATURES_IN_RADIUS if within else REASON_SEARCH_AREA_PARTIAL
    return LandslidesOutcome("no_match", reason, summary=summarize([]), **common)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
