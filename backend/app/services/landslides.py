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
    ACTIVE_CLASSES,
    LANDSLIDES_DISCLAIMER,
    POSITIONAL_TOLERANCE_M,
    SOPO_SOURCE_ID,
    LandslideCandidate,
    round_distance_m,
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
MIGRATED_LANDSLIDES_WARNING: Final[str] = (
    "Zapis w kontrakcie osuwisk 1.0: pole i udział przecięcia pominięto, a położenie i odległości przeliczono na pasmo tolerancji "
    "±10 m i krok 10 m (SOPO10k, skala 1:10 000; ADR-064)."
)


def _item(candidate: LandslideCandidate) -> LandslideItem:
    geometry = analysis_layer_geometry_to_geojson(
        candidate.clipped,
        "landslides",
        {
            "kind": candidate.kind,
            "activity_class": candidate.activity_class,
            "landslide_id": candidate.landslide_id,
            "distance_m": candidate.distance_m,
            "relation": candidate.relation,
        },
    )
    return LandslideItem(
        item_id=candidate.feature_id,
        kind=candidate.kind,
        activity_class=candidate.activity_class,
        landslide_id=candidate.landslide_id,
        distance_m=candidate.distance_m,
        relation=candidate.relation,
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
    if str(raw.get("schema_version", "1.0")) == "1.0":
        raw = _migrate_v1_0(raw)
    return LandslidesResult.model_validate(raw)


def _migrate_v1_0(raw: dict[str, Any]) -> dict[str, Any]:
    """Zapis kontraktu 1.0 (dokładna relacja, odległość, pole/udział przecięcia) -> 1.1; nigdy nie przerywa odczytu.

    Pola przecięcia są odrzucane; ``intersects``/``touches`` oraz odległość do 10 m dają ``within_or_near`` bez odległości,
    pozostałe odległości są zaokrąglane do 10 m. Podsumowanie jest przeliczane z obiektów (są posortowane od najbliższego).
    """
    data = dict(raw)
    items: list[dict[str, Any]] = []
    for old in data.get("items") or []:
        item = {k: v for k, v in old.items() if k not in {"intersection_area_sqm", "intersection_pct"}}
        distance = item.get("distance_m")
        near = item.get("relation") in {"intersects", "touches"} or not isinstance(distance, (int, float)) or distance <= POSITIONAL_TOLERANCE_M
        item["relation"] = "within_or_near" if near else "outside"
        item["distance_m"] = None if near else round_distance_m(float(distance))
        props = (item.get("geometry_geojson") or {}).get("properties")
        if isinstance(props, dict):
            props["distance_m"] = item["distance_m"]
            props["relation"] = item["relation"]
        items.append(item)
    data["items"] = items
    summary = data.get("summary")
    if isinstance(summary, dict):
        summary = {k: v for k, v in summary.items() if k != "intersecting_count"}
        ordered = sorted(items, key=lambda i: (i["distance_m"] is not None, i["distance_m"] or 0.0))

        def nearest(group: list[dict[str, Any]]) -> float | None:
            return group[0]["distance_m"] if group else None

        summary["within_or_near_count"] = sum(1 for i in items if i["relation"] == "within_or_near")
        summary["nearest_distance_m"] = nearest(ordered)
        summary["nearest_active_distance_m"] = nearest([i for i in ordered if i.get("activity_class") in ACTIVE_CLASSES])
        summary["nearest_threatened_distance_m"] = nearest([i for i in ordered if i.get("kind") == "threatened_area"])
        data["summary"] = summary
    data["schema_version"] = "1.1"
    data["interpretation_note"] = LANDSLIDES_DISCLAIMER
    data["warnings"] = [*(data.get("warnings") or []), MIGRATED_LANDSLIDES_WARNING]
    return data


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
