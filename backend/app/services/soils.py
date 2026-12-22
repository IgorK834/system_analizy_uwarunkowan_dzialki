"""Mapowanie wyniku przypadku użycia gleb (Mapa glebowo-rolnicza GUGiK) na sekcję ``soils`` kontraktu API (#321, AU-215).

Sekcja jest zapisywana w snapshocie ``optional_contexts`` i wchodzi do macierzy jakości (``source_id=geoportal_soil_agri_wms``). Awaria
sekcji nigdy nie przerywa analizy i nigdy nie jest „brakiem ograniczeń”.
"""

from __future__ import annotations

from typing import Any, Final

from app.modules.analysis.domain.soils import (
    REASON_FEATURE_DISABLED,
    REASON_NOT_RECORDED,
    REASON_UNEXPECTED_ERROR,
    SOILS_SOURCE_ID,
    SoilContour,
    SoilsOutcome,
)
from app.schemas.soils import SoilContourItem, SoilsResult
from app.schemas.source import SourceMetadata, WarningMessage

SOILS_SOURCE_NAME: Final[str] = "GUGiK — Mapa glebowo-rolnicza (WMS Geoportalu)"
LEGACY_SOILS_WARNING: Final[str] = (
    "Zapis sprzed sekcji gleb (#321) — brak informacji o konturach glebowych; nie oznacza to braku ograniczeń."
)


def _item(contour: SoilContour, hits: int) -> SoilContourItem:
    return SoilContourItem(
        item_id=contour.contour_id, complex_code=contour.complex_code, type_subtype=contour.type_subtype,
        substrate=list(contour.substrate), skeleton=list(contour.skeleton), organic_soil=list(contour.organic_soil),
        source_study=contour.source_study, currency_date=contour.currency_date, version_date=contour.version_date,
        flooded_area=contour.flooded_area, remarks=contour.remarks, points_hit=hits,
    )


def _source(outcome: SoilsOutcome | None, *, ok: bool) -> SourceMetadata:
    provenance = outcome.provenance if outcome else None
    dates = sorted({c.currency_date for c in (outcome.contours if outcome else ()) if c.currency_date})
    reason = (
        "Mapa glebowo-rolnicza: stan opracowania konturu wg atrybutu AKTUALNOSC (" + ", ".join(dates) + "); usługa nie podaje daty zestawu."
        if dates
        else "Usługa nie podaje daty zestawu, a kontury nie mają atrybutu stanu opracowania (AKTUALNOSC = Null)."
    )
    return SourceMetadata(
        source_id=SOILS_SOURCE_ID,
        source_name=SOILS_SOURCE_NAME,
        source_url=(outcome.source_url if outcome else None) or (provenance.url if provenance else None),
        fetched_at=provenance.fetched_at if provenance else None,
        artifact_sha256=provenance.sha256 if provenance else None,
        confidence=0.4 if ok else 0.0,
        manual_review_required=True,
        data_as_of_reason=reason,
    )


def build_soils(outcome: SoilsOutcome) -> SoilsResult:
    ok = outcome.status in {"available", "no_match", "no_coverage"}
    return SoilsResult(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code,
        points_total=outcome.points_total or None,
        points_checked=outcome.points_checked if outcome.points_total else None,
        contours=[_item(contour, outcome.hits.get(contour.contour_id, 1)) for contour in outcome.contours],
        source=_source(outcome, ok=ok),
        warnings=list(outcome.warnings),
    )


def missing_soils(status: str, reason: str, *, warning: str | None = None) -> SoilsResult:
    """Jawny brak: wyłączona sekcja, błąd mapowania albo zapis sprzed sekcji — nigdy „brak ograniczeń”."""
    return SoilsResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason,
        source=_source(None, ok=False) if status != "unknown" else None,
        warnings=[warning] if warning else [],
    )


def disabled_soils() -> SoilsResult:
    return missing_soils("unavailable", REASON_FEATURE_DISABLED, warning="Kontekst gleb jest wyłączony w konfiguracji — gleb nie sprawdzono.")


def failed_soils(error_name: str) -> SoilsResult:
    return missing_soils(
        "unavailable", REASON_UNEXPECTED_ERROR, warning=f"Nieoczekiwany błąd kontekstu gleb ({error_name}) — nie sprawdzono gleb."
    )


def soils_from_snapshot(raw: dict[str, Any] | None) -> SoilsResult:
    if raw is None:
        return missing_soils("unknown", REASON_NOT_RECORDED, warning=LEGACY_SOILS_WARNING)
    return SoilsResult.model_validate(raw)


def soils_warnings(section: SoilsResult | None) -> list[WarningMessage]:
    if section is None:
        return []
    severity = "info" if section.status in {"available", "no_match", "no_coverage"} and not section.reason_code else "warning"
    return [
        WarningMessage(
            code=f"SOILS_{section.reason_code or 'WARNING'}",
            message=message,
            severity=severity,  # type: ignore[arg-type]
            source_name=SOILS_SOURCE_ID,
        )
        for message in section.warnings
    ]


def soils_sources(section: SoilsResult | None) -> list[SourceMetadata]:
    return [section.source] if section is not None and section.source is not None else []
