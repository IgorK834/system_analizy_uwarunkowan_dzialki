"""Mapowanie wyniku przypadku użycia geologii (PIG-PIB) na sekcję ``geology`` kontraktu API (#320, AU-214).

Sekcja jest zapisywana w snapshocie ``optional_contexts`` i wchodzi do macierzy jakości (``source_id=pig_geology_rest``). Awaria
sekcji nigdy nie przerywa analizy i nigdy nie jest „brakiem ograniczeń”.
"""

from __future__ import annotations

from typing import Any, Final

from app.core.settings import settings
from app.modules.analysis.application.geology import GeologyOutcome
from app.modules.analysis.domain.geology import (
    GEOLOGY_SOURCE_ID,
    REASON_FEATURE_DISABLED,
    REASON_NOT_RECORDED,
    REASON_UNEXPECTED_ERROR,
    ConditionHit,
    ObjectCandidate,
)
from app.schemas.geology import (
    GeologyConditionItem,
    GeologyConditionsBlock,
    GeologyObjectItem,
    GeologyObjectsBlock,
    GeologyObjectsSummary,
    GeologyResult,
)
from app.schemas.source import SourceMetadata, WarningMessage
from app.services.geojson import analysis_layer_geometry_to_geojson

GEOLOGY_SOURCE_NAME: Final[str] = "PIG-PIB — mapa geologiczno-inżynierska 1:300 000, CBDH, CBDG"
LEGACY_GEOLOGY_WARNING: Final[str] = (
    "Zapis sprzed sekcji geologii (#320) — brak informacji o warunkach geologicznych i obiektach hydrogeologicznych; "
    "nie oznacza to braku ograniczeń."
)


def _condition_item(hit: ConditionHit) -> GeologyConditionItem:
    polygon = hit.polygon
    geometry = analysis_layer_geometry_to_geojson(
        hit.clipped, "geology_conditions", {"series": polygon.series, "conditions": polygon.conditions, "item_id": polygon.feature_id}
    )
    return GeologyConditionItem(
        item_id=polygon.feature_id, series=polygon.series, area_description=polygon.area_description, conditions=polygon.conditions,
        study=polygon.study, scale=polygon.scale, sheet_number=polygon.sheet_number, sheet_name=polygon.sheet_name, year=polygon.year,
        overlap_area_sqm=round(hit.overlap_sqm, 3), overlap_pct=round(hit.overlap_pct, 4), geometry_geojson=geometry,
    )


def _object_item(candidate: ObjectCandidate) -> GeologyObjectItem:
    obj = candidate.obj
    geometry = analysis_layer_geometry_to_geojson(
        obj.geometry, "geology_objects",
        {"kind": obj.kind, "name": obj.name, "depth_m": obj.depth_m, "distance_m": round(candidate.distance_m, 2), "item_id": obj.object_id},
    )
    return GeologyObjectItem(
        item_id=obj.object_id, kind=obj.kind, name=obj.name, depth_m=obj.depth_m, elevation_m=obj.elevation_m, purpose=obj.purpose,
        object_type=obj.object_type, stratigraphy=obj.stratigraphy, year=obj.year, location_basis=obj.location_basis,
        location_verification=obj.location_verification, liquidated=obj.liquidated, distance_m=round(candidate.distance_m, 2),
        geometry_geojson=geometry,
    )


def _source(outcome: GeologyOutcome | None, *, ok: bool) -> SourceMetadata:
    years = sorted({hit.polygon.year for hit in (outcome.conditions if outcome else ()) if hit.polygon.year})
    reason = (
        "Mapa warunków budowlanych 1:300 000: rok opracowania arkusza " + ", ".join(str(y) for y in years) + "; CBDH i CBDG nie podają "
        "daty zestawu (rejestry aktualizowane codziennie wg dane.gov.pl)."
        if years
        else "Rejestry CBDH i CBDG nie podają daty zestawu (aktualizacja codzienna wg dane.gov.pl); mapa 1:300 000 jest opracowaniem archiwalnym."
    )
    return SourceMetadata(
        source_id=GEOLOGY_SOURCE_ID,
        source_name=GEOLOGY_SOURCE_NAME,
        source_url=outcome.source_url if outcome else None,
        fetched_at=outcome.fetched_at if outcome else None,
        artifact_sha256=outcome.artifact_sha256 if outcome else None,
        confidence=0.5 if ok else 0.0,
        manual_review_required=True,
        data_as_of_reason=reason,
    )


def build_geology(outcome: GeologyOutcome) -> GeologyResult:
    ok = outcome.status in {"available", "no_match", "no_coverage"}
    conditions = None
    if outcome.conditions_status is not None:
        conditions = GeologyConditionsBlock(
            status=outcome.conditions_status,  # type: ignore[arg-type]
            reason_code=outcome.conditions_reason,
            covered_pct=round(outcome.conditions_covered_pct, 2) if outcome.conditions_covered_pct is not None else None,
            items=[_condition_item(hit) for hit in outcome.conditions],
        )
    objects = None
    if outcome.objects_status is not None:
        summary = outcome.objects_summary
        objects = GeologyObjectsBlock(
            status=outcome.objects_status,  # type: ignore[arg-type]
            reason_code=outcome.objects_reason,
            summary=GeologyObjectsSummary(**vars(summary)) if summary is not None else None,
            items=[_object_item(candidate) for candidate in outcome.objects],
            items_truncated=outcome.objects_truncated,
        )
    return GeologyResult(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code,
        radius_m=outcome.radius_m,
        candidate_limit=outcome.candidate_limit,
        conditions=conditions,
        objects=objects,
        source=_source(outcome, ok=ok),
        warnings=list(outcome.warnings),
    )


def missing_geology(status: str, reason: str, *, warning: str | None = None) -> GeologyResult:
    """Jawny brak: wyłączona sekcja, błąd mapowania albo zapis sprzed sekcji — nigdy „brak ograniczeń”."""
    return GeologyResult(
        status=status,  # type: ignore[arg-type]
        reason_code=reason,
        radius_m=float(settings.geology_radius_m),
        source=_source(None, ok=False) if status != "unknown" else None,
        warnings=[warning] if warning else [],
    )


def disabled_geology() -> GeologyResult:
    return missing_geology(
        "unavailable", REASON_FEATURE_DISABLED, warning="Kontekst geologii jest wyłączony w konfiguracji — geologii nie sprawdzono."
    )


def failed_geology(error_name: str) -> GeologyResult:
    return missing_geology(
        "unavailable", REASON_UNEXPECTED_ERROR, warning=f"Nieoczekiwany błąd kontekstu geologii ({error_name}) — nie sprawdzono geologii."
    )


def geology_from_snapshot(raw: dict[str, Any] | None) -> GeologyResult:
    if raw is None:
        return missing_geology("unknown", REASON_NOT_RECORDED, warning=LEGACY_GEOLOGY_WARNING)
    return GeologyResult.model_validate(raw)


def geology_warnings(section: GeologyResult | None) -> list[WarningMessage]:
    if section is None:
        return []
    severity = "info" if section.status in {"available", "no_coverage"} and not section.reason_code else "warning"
    return [
        WarningMessage(
            code=f"GEOLOGY_{section.reason_code or 'WARNING'}",
            message=message,
            severity=severity,  # type: ignore[arg-type]
            source_name=GEOLOGY_SOURCE_ID,
        )
        for message in section.warnings
    ]


def geology_sources(section: GeologyResult | None) -> list[SourceMetadata]:
    return [section.source] if section is not None and section.source is not None else []
