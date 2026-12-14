"""Sekcja raportu PDF: overview (wydzielone z report.py, #334)."""

from __future__ import annotations

from typing import Any, Final

from app.shared.labels import label as labels_label
from app.modules.reporting.domain.sections import SECTION_STATUS_LABELS
from app.schemas.analyze import AnalyzeResponse
from app.services.report_map import RenderedMap, ReportMaps, format_length_m
from app.services.report_sections.common import (
    _format_iso,
    _format_trimmed,
)

_COMPLETENESS_STATE_LABELS: Final[dict[str, str]] = {
    "checked": "sprawdzono",
    "missing": "brak",
    "out_of_scope": "poza zakresem",
}
_COMPLETENESS_BASIS_LABELS: Final[dict[str, str]] = {
    "vector_intersection": "przecięcie z lokalnym wektorem stref",
    "document_candidate": "akt i dokument, bez lokalnego wektora",
    "no_match": "kanały odpowiedziały i nie wskazały planu",
}


def _completeness_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    """Pasek kompletności ze strony 1 raportu — ten sam komunikat i te same stany co w API i UI (AU-104)."""
    completeness = response.completeness
    if completeness is None:
        return None
    return {
        "headline": completeness.headline,
        "checked": completeness.checked,
        "total": completeness.total,
        "complete": completeness.complete,
        "rule_version": completeness.rule_version,
        "origin": completeness.origin,
        "notes": list(completeness.notes),
        "sections": [
            {
                "label": item.label,
                "state": item.state,
                "state_label": _COMPLETENESS_STATE_LABELS[item.state],
                "quality_label": SECTION_STATUS_LABELS[item.quality_status],
                "basis": _COMPLETENESS_BASIS_LABELS.get(item.basis or "", None),
                "manual_review": item.manual_review_required,
            }
            for item in completeness.sections
        ],
    }


def _map_source_labels(response: AnalyzeResponse | None, map_id: str) -> list[str]:
    """Etykiety źródeł warstw danej mapy (te same źródła, z których liczone są daty „Stan na” w snapshocie mapy)."""
    if response is None:
        return []
    sources: list[Any] = []
    if response.parcel is not None:
        sources.append(response.parcel.source)
    if map_id == "mpzp":
        sources.extend(zone.source for zone in response.mpzp_zones)
    elif map_id == "mpzp_acts":
        if response.mpzp_status is not None:
            sources.extend(channel.source for channel in response.mpzp_status.channels)
    elif map_id == "pog":
        if response.pog is not None:
            sources.append(response.pog.source)
    elif map_id == "environment":
        sources.extend(section.source for section in response.risk_sections or [])
    names = [labels_label("source", source.source_name) for source in sources if source is not None and source.source_name]
    return list(dict.fromkeys(names))


def _maps_context(maps: ReportMaps | None, response: AnalyzeResponse | None = None) -> dict[str, Any]:
    if maps is None:
        return {}
    frame = maps.frame
    bar = frame.get("scale_bar", {})
    common = {
        "config_version": maps.config_version,
        "crs": frame.get("crs", "EPSG:2180"),
        "scale_text": (
            f"podziałka {format_length_m(float(bar['length_m']))}; 1 piksel obrazu = "
            f"{_format_trimmed(float(frame['meters_per_pixel']), 3)} m w terenie"
            if bar
            else None
        ),
        "extent": (
            f"{_format_trimmed(frame['min_x'], 2)}–{_format_trimmed(frame['max_x'], 2)} m (X), "
            f"{_format_trimmed(frame['min_y'], 2)}–{_format_trimmed(frame['max_y'], 2)} m (Y)"
        ),
        "semantic_short": maps.semantic_sha256[:16],
        "from_snapshot": maps.from_snapshot,
        "integrity_ok": maps.integrity_ok,
        "basemap_used": maps.basemap.get("used", False),
        "basemap_license": maps.basemap.get("license"),
        "basemap_attribution": maps.basemap.get("attribution") if maps.basemap.get("used") else None,
        "basemap_fetched_at": _format_iso(maps.basemap["fetched_at"]) if maps.basemap.get("used") and maps.basemap.get("fetched_at") else None,
        "basemap_zoom": maps.basemap.get("zoom") if maps.basemap.get("used") else None,
        "basemap_tile_count": maps.basemap.get("tile_count") if maps.basemap.get("used") else None,
        "basemap_sha": maps.basemap.get("sha256") if maps.basemap.get("used") else None,
        "basemap_absence": maps.basemap.get("absence_text"),
        "warnings": maps.warnings,
    }
    return {
        item.id: {**common, **_rendered_map_context(item, maps), "layer_sources": _map_source_labels(response, item.id)}
        for item in maps.maps
    }


def _rendered_map_context(item: RenderedMap, maps: ReportMaps) -> dict[str, Any]:
    return {
        "id": item.id,
        "title": item.title,
        "mode": item.mode,
        "mode_label": item.mode_label,
        "status": item.status,
        "empty_reason": item.empty_reason,
        "data_uri": item.data_uri,
        "png_sha_short": (item.png_sha256 or "")[:16] or None,
        "legend": item.legend,
        "notes": item.notes,
        "data_dates": [_format_iso(value) for value in item.data_dates],
        "data_release_ids": item.data_release_ids,
        "style_version": maps.pog_style_version if item.id == "pog" else None,
        "style_from_analysis": maps.pog_style_from_analysis,
    }
