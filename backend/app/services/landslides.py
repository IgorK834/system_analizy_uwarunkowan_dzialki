"""Mapowanie wyniku przypadku użycia osuwisk (SOPO10k) na sekcję ``landslides`` kontraktu API (#315, AU-209).

Sekcja jest zapisywana w snapshotcie ``optional_contexts`` i wchodzi do macierzy jakości (``source_id=sopo_rest``). Awaria sekcji
nigdy nie przerywa analizy i nigdy nie jest „brakiem osuwisk”.
"""

from __future__ import annotations

from typing import Any, Final

from app.core.settings import settings
from app.modules.analysis.application.landslides import LandslidesOutcome
from app.modules.analysis.domain.landslides import (
    REASON_FEATURE_DISABLED,
    REASON_NOT_RECORDED,
    REASON_UNEXPECTED_ERROR,
    SOPO_SOURCE_ID,
    LandslideCandidate,
)
from app.schemas.landslides import (
    LandslideCommune,
    LandslideItem,
    LandslidesResult,
    LandslidesSummaryResult,
)
from app.schemas.source import SourceMetadata, WarningMessage
from app.services.geojson import analysis_layer_geometry_to_geojson

SOPO_SOURCE_NAME: Final[str] = "PIG-PIB SOPO10k"
LEGACY_LANDSLIDES_WARNING: Final[str] = (
    "Zapis sprzed sekcji osuwisk (#315) — brak informacji o osuwiskach; nie oznacza to braku osuwisk."
)


def _item(candidate: LandslideCandidate) -> LandslideItem:
    geometry = analysis_layer_geometry_to_geojson(
        candidate.clipped,
        "landslides",
        {
            "kind": candidate.kind,
            "activity_class": candidate.activity_class,
            "landslide_id": candidate.landslide_id,
            "distance_m": round(candidate.distance_m, 2),
        },
    )
    return LandslideItem(
        item_id=candidate.feature_id,
        kind=candidate.kind,
        activity_class=candidate.activity_class,
        landslide_id=candidate.landslide_id,
        distance_m=round(candidate.distance_m, 2),
        relation=candidate.relation,
        intersection_area_sqm=round(candidate.intersection_area_sqm, 3) if candidate.intersection_area_sqm is not None else None,
        intersection_pct=round(candidate.intersection_pct, 4) if candidate.intersection_pct is not None else None,
        geometry_geojson=geometry,
    )


def _source(outcome: LandslidesOutcome | None, *, ok: bool) -> SourceMetadata:
    currencies = sorted({c.field_currency for c in (outcome.communes if outcome else ()) if c.field_currency})
    reason = (
        "Zbiór SOPO nie podaje jednej daty; aktualność terenowa jest per gmina: " + ", ".join(currencies) + "."
        if currencies
        else "Zbiór SOPO nie podaje daty zestawu; aktualność terenowa jest atrybutem gminy w warstwie stanu prac."
    )
    return SourceMetadata(
        source_id=SOPO_SOURCE_ID,
        source_name=SOPO_SOURCE_NAME,
        source_url=outcome.source_url if outcome else None,
        fetched_at=outcome.fetched_at if outcome else None,
        artifact_sha256=outcome.artifact_sha256 if outcome else None,
        confidence=0.6 if ok else 0.0,
        manual_review_required=True,
        data_as_of_reason=reason,
    )


def build_landslides(outcome: LandslidesOutcome) -> LandslidesResult:
    ok = outcome.status in {"available", "no_match"}
    summary = outcome.summary
    return LandslidesResult(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code,
        radius_m=outcome.radius_m,
        candidate_limit=outcome.candidate_limit,
        summary=LandslidesSummaryResult(**vars(summary)) if summary is not None and ok else None,
        items=[_item(c) for c in outcome.items],
        items_truncated=outcome.truncated,
        parcel_in_register=outcome.parcel_in_register,
        search_area_within_coverage=outcome.search_area_within_coverage,
        communes=[LandslideCommune(**vars(c)) for c in outcome.communes],
        source=_source(outcome, ok=ok),
        warnings=list(outcome.warnings),
    )


def missing_landslides(status: str, reason: str, *, warning: str | None = None) -> LandslidesResult:
    """Jawny brak: wyłączona sekcja, błąd mapowania albo zapis sprzed sekcji — nigdy „brak osuwisk”."""
    return LandslidesResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason,
        radius_m=float(settings.landslides_radius_m),
        source=_source(None, ok=False) if status != "unknown" else None,
        warnings=[warning] if warning else [],
    )


def disabled_landslides() -> LandslidesResult:
    return missing_landslides(
        "unavailable", REASON_FEATURE_DISABLED, warning="Kontekst osuwisk jest wyłączony w konfiguracji — osuwisk nie sprawdzono."
    )


def failed_landslides(error_name: str) -> LandslidesResult:
    return missing_landslides(
        "unavailable", REASON_UNEXPECTED_ERROR, warning=f"Nieoczekiwany błąd kontekstu osuwisk ({error_name}) — nie sprawdzono osuwisk."
    )


def landslides_from_snapshot(raw: dict[str, Any] | None) -> LandslidesResult:
    if raw is None:
        return missing_landslides("unknown", REASON_NOT_RECORDED, warning=LEGACY_LANDSLIDES_WARNING)
    return LandslidesResult.model_validate(raw)


def landslides_warnings(section: LandslidesResult | None) -> list[WarningMessage]:
    if section is None:
        return []
    severity = "info" if section.status == "no_match" and section.search_area_within_coverage else "warning"
    if section.status == "available" and section.parcel_in_register:
        severity = "info"
    return [
        WarningMessage(
            code=f"LANDSLIDES_{section.reason_code or 'WARNING'}",
            message=message,
            severity=severity,  # type: ignore[arg-type]
            source_name=SOPO_SOURCE_ID,
        )
        for message in section.warnings
    ]


def landslides_sources(section: LandslidesResult | None) -> list[SourceMetadata]:
    return [section.source] if section is not None and section.source is not None else []
