"""Przypadek użycia: gleby (mapa glebowo-rolnicza) pod punktami próbkowania działki (#321, AU-215, ADR-074).

Statusy sekcji są rozłączne (ADR-050): ``available`` — co najmniej jeden kontur pod punktem; ``no_match`` — punkty w zasięgu opracowania,
ale bez konturu; ``no_coverage`` — wszystkie sprawdzone punkty poza zasięgiem opracowania; ``unavailable`` — błąd usługi albo zmiana
kontraktu (także gdy część punktów nie została sprawdzona i nic nie znaleziono); ``unknown`` — nieoczekiwany błąd. Brak konturu nie
jest „brakiem gleb”, a błąd źródła nigdy nie staje się „brakiem”.
"""

from __future__ import annotations

from typing import Any, Protocol

from shapely import from_wkt

from app.modules.analysis.application.heritage import probe_points
from app.modules.analysis.domain.soils import (
    PROBE_NOTE,
    REASON_NO_CONTOUR,
    REASON_NOT_MAPPED,
    REASON_PARTIAL_PROBES,
    REASON_SOURCE_NOT_RUNNABLE,
    REASON_UNAVAILABLE,
    REASON_UNEXPECTED_ERROR,
    SoilsFetch,
    SoilsOutcome,
    contour_hits,
    distinct_contours,
)


class SoilsServiceError(Exception):
    """Błąd całego zapytania (timeout, HTTP, zmiana kontraktu) z kodem przyczyny."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code


class SoilsPort(Protocol):
    source_url: str

    def probe(self, points: list[tuple[float, float]]) -> SoilsFetch:
        """Kontury pod punktami (EPSG:2180: easting, northing); gdy żaden punkt nie ma konturu, także zasięg opracowania."""
        ...


def analyze_soils(port: SoilsPort | None, parcel_wkt: str | None, *, max_points: int) -> SoilsOutcome:
    if port is None:
        return SoilsOutcome("unavailable", REASON_SOURCE_NOT_RUNNABLE)
    if not parcel_wkt:
        return SoilsOutcome("unknown", REASON_UNEXPECTED_ERROR, source_url=port.source_url)
    try:
        parcel = from_wkt(parcel_wkt)
        if parcel.is_empty or parcel.area <= 0:
            return SoilsOutcome("unknown", REASON_UNEXPECTED_ERROR, source_url=port.source_url)
        points = probe_points(parcel, max_points)
        fetched = port.probe(points)
    except SoilsServiceError as exc:
        return SoilsOutcome("unavailable", exc.reason_code, source_url=port.source_url)
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd to „nie ustalono”, nie brak gleb
        return SoilsOutcome("unknown", REASON_UNEXPECTED_ERROR, source_url=port.source_url)

    checked = len({item.index for item in fetched.observations})
    contours = distinct_contours(fetched.observations)
    common: dict[str, Any] = {
        "points_total": len(points), "points_checked": checked, "hits": contour_hits(fetched.observations), "provenance": fetched.provenance, "source_url": port.source_url,
    }
    warnings: list[str] = []
    if fetched.failed_points:
        warnings.append(
            f"Nie sprawdzono {fetched.failed_points} z {len(points)} punktów próbkowania (usługa niedostępna) — wynik jest niepełny."
        )
    if contours:
        warnings.append(PROBE_NOTE)
        return SoilsOutcome(
            "available", REASON_PARTIAL_PROBES if fetched.failed_points else None, contours=contours, warnings=tuple(warnings), **common
        )
    if fetched.failed_points or checked == 0:
        return SoilsOutcome("unavailable", fetched.first_error or REASON_UNAVAILABLE, warnings=tuple(warnings), **common)
    coverage = [item.in_coverage for item in fetched.observations]
    if coverage and all(flag is False for flag in coverage):
        return SoilsOutcome("no_coverage", REASON_NOT_MAPPED, warnings=tuple(warnings), **common)
    if any(flag is None for flag in coverage):
        # Kontur nie znaleziony, a zasięgu nie sprawdzono: nie wiemy, czy to brak pokrycia, czy brak konturu.
        return SoilsOutcome("unavailable", REASON_UNAVAILABLE, warnings=tuple(warnings), **common)
    warnings.append(PROBE_NOTE)
    return SoilsOutcome("no_match", REASON_NO_CONTOUR, warnings=tuple(warnings), **common)
