"""Mapowanie wyniku przypadku użycia linii energetycznych (BDOT10k OT_SULN_L) na sekcję ``power_lines`` kontraktu API (#391).

Sekcja jest informacyjna: nie wchodzi do macierzy jakości ani do kompletności (decyzja właściciela produktu w toku), a jej
awaria nigdy nie przerywa analizy. Statusy są rozłączne; brak pokrycia, awaria i pusty ograniczony promień nie są „brakiem
linii”.
"""

from __future__ import annotations

from typing import Any, Final

from shapely import from_wkt

from app.core.settings import settings
from app.modules.analysis.application.powerlines import PowerLinesOutcome, SubstationOutcome
from app.modules.analysis.domain.bdot import BDOT10K_SOURCE_ID
from app.modules.analysis.domain.powerlines import PowerLineCandidate, PowerLineSummary, round_substation_distance
from app.schemas.power_lines import NearestSubstationResult, PowerLineItem, PowerLinesResult, PowerLinesSummaryResult
from app.schemas.source import SourceMetadata, WarningMessage
from app.services.bdot_context import (
    REASON_FEATURE_DISABLED,
    REASON_NOT_RECORDED,
    bdot_source_metadata,
    release_info,
    releases_info,
    secondary_release_sources,
)
from app.services.geojson import analysis_layer_geometry_to_geojson

LEGACY_POWER_LINES_WARNING: Final[str] = (
    "Zapis sprzed sekcji linii energetycznych (#391) — brak informacji o liniach; nie oznacza to braku linii."
)


def _line_geojson(candidate: PowerLineCandidate) -> dict[str, Any] | None:
    if not candidate.line_wkt:
        return None
    properties = {
        "line_id": candidate.line_id,
        "distance_m": round(candidate.distance_m, 2),
        "voltage_class": candidate.voltage_class,
        "kind": candidate.kind,
    }
    return analysis_layer_geometry_to_geojson(from_wkt(candidate.line_wkt), "power_lines", properties)


def _item(candidate: PowerLineCandidate) -> PowerLineItem:
    return PowerLineItem(
        line_id=candidate.line_id,
        distance_m=round(candidate.distance_m, 2),
        relation=candidate.relation,
        voltage_class=candidate.voltage_class,
        kind=candidate.kind,
        existence_category=candidate.existence_category,
        length_in_radius_m=round(candidate.length_in_radius_m, 2) if candidate.length_in_radius_m is not None else None,
        indicative_strip_half_width_m=candidate.strip_half_width_m,
        within_indicative_strip=candidate.within_indicative_strip,
        feature_version=candidate.feature_version,
        geometry_geojson=_line_geojson(candidate),
    )


def _summary(summary: PowerLineSummary) -> PowerLinesSummaryResult:
    return PowerLinesSummaryResult(
        count=summary.count,
        medium_count=summary.by_class["medium"],
        high_count=summary.by_class["high"],
        extra_high_count=summary.by_class["extra_high"],
        unknown_class_count=summary.by_class["unknown"],
        intersecting_count=summary.intersecting_count,
        within_indicative_strip_count=summary.within_strip_count,
        nearest_distance_m=summary.nearest_distance_m,
    )


def _substation(outcome: SubstationOutcome | None) -> NearestSubstationResult | None:
    if outcome is None:
        return None
    nearest = outcome.nearest
    return NearestSubstationResult(
        status=outcome.status,
        reason_code=outcome.reason_code,
        radius_m=outcome.radius_m,
        distance_m=round_substation_distance(nearest.distance_m) if nearest is not None else None,
        geometry_kind=nearest.geometry_kind if nearest is not None else None,
        feature_id=nearest.feature_id if nearest is not None else None,
        search_area_within_coverage=outcome.search_area_within_coverage,
        releases=releases_info(outcome.releases, None),
        warnings=list(outcome.warnings),
    )


def build_power_lines(outcome: PowerLinesOutcome) -> PowerLinesResult:
    """Sekcja ``power_lines`` z wyniku przypadku użycia."""
    covered = outcome.search_area_within_coverage
    partial = outcome.status in {"available", "no_match"} and covered is False
    return PowerLinesResult(
        status=outcome.status,
        reason_code=outcome.reason_code,
        radius_m=outcome.plan.radius_m,
        candidate_limit=outcome.plan.candidate_limit,
        summary=_summary(outcome.summary) if outcome.summary is not None else None,
        lines=[_item(item) for item in outcome.lines],
        lines_truncated=outcome.truncated,
        search_area_within_coverage=covered,
        release=release_info(outcome.release),
        releases=releases_info(outcome.releases, outcome.release),
        nearest_substation=_substation(outcome.substation),
        source=bdot_source_metadata(
            outcome.release,
            available=outcome.status in {"available", "no_match"},
            partial=partial,
            manual_review=outcome.status == "unavailable" or partial,
        ),
        warnings=list(outcome.warnings),
    )


def disabled_power_lines() -> PowerLinesResult:
    """Sekcja wyłączona konfiguracją (``POWER_LINES_ENABLED=false``): jawny brak, nie „brak linii”."""
    return PowerLinesResult(
        status="unavailable",
        reason_code=REASON_FEATURE_DISABLED,
        radius_m=float(settings.power_lines_radius_m),
        source=bdot_source_metadata(None, available=False, partial=False, manual_review=True),
        warnings=["Kontekst linii energetycznych jest wyłączony w konfiguracji — linii nie sprawdzono."],
    )


def failed_power_lines(error_name: str) -> PowerLinesResult:
    """Awaria mapowania sekcji: jawny ``unavailable``, nigdy „brak linii” (typ błędu w kodzie, bez treści)."""
    return PowerLinesResult(
        status="unavailable",
        reason_code="UNEXPECTED_ERROR",
        radius_m=float(settings.power_lines_radius_m),
        source=bdot_source_metadata(None, available=False, partial=False, manual_review=True),
        warnings=[f"Nieoczekiwany błąd kontekstu linii energetycznych ({error_name}) — odległości nie policzono."],
    )


def power_lines_from_snapshot(raw: dict[str, Any] | None) -> PowerLinesResult:
    """Odczyt historyczny: brak zapisu to ``unknown``, nigdy „brak linii”."""
    if raw is None:
        return PowerLinesResult(
            status="unknown", reason_code=REASON_NOT_RECORDED, warnings=[LEGACY_POWER_LINES_WARNING]
        )
    return PowerLinesResult.model_validate(raw)


def power_lines_warnings(section: PowerLinesResult | None) -> list[WarningMessage]:
    """Ostrzeżenia sekcji dla listy ostrzeżeń odpowiedzi (jeden wpis na komunikat, z kodem sekcji)."""
    if section is None:
        return []
    severity = (
        "info"
        if section.status in {"available", "no_match"} and section.search_area_within_coverage is not False
        else "warning"
    )
    return [
        WarningMessage(
            code=f"POWER_LINES_{section.reason_code or 'WARNING'}",
            message=message,
            severity=severity,  # type: ignore[arg-type]
            source_name=BDOT10K_SOURCE_ID,
        )
        for message in section.warnings
    ]


def power_lines_sources(section: PowerLinesResult | None) -> list[SourceMetadata]:
    if section is None or section.source is None:
        return []
    substation = section.nearest_substation
    known = {item.data_release_id for item in section.releases}
    extra = [item for item in substation.releases if item.data_release_id not in known] if substation else []
    every = section.model_copy(update={"releases": [*section.releases, *extra]})
    return [section.source, *secondary_release_sources(every)]
