"""Sekcja raportu PDF: infrastructure (wydzielone z report.py, #334)."""

from __future__ import annotations

from typing import Any, Final
from app.modules.reporting.domain.sections import NOT_SPECIFIED
from app.schemas.analyze import AnalyzeResponse
from app.services.land_cover import land_cover_from_snapshot
from app.schemas.bdot_context import NeighbourBuildingsResult, RoadContextResult
from app.schemas.power_lines import NearestSubstationResult, PowerLinesResult
from app.services.power_lines import power_lines_from_snapshot
from app.services.bdot_context import neighbour_buildings_from_snapshot, road_context_from_snapshot
from app.shared.data_quality import reason_label_pl
from app.shared.labels import label
from app.services.report_sections.common import (
    _area,
    _format_bool,
    _format_date,
    _format_datetime,
    _format_number,
    _format_trimmed,
    _format_percent,
    _meters,
    _share,
    _source_brief,
)

# --- 7. Infrastruktura ------------------------------------------------------------


_UTILITIES_LABELS: dict[str, str] = {
    "covered": "powiat publikuje dane GESUT w KIUT",
    "not_covered": "KIUT nie potwierdził publikacji danych GESUT przez powiat",
    "unknown": "nie udało się sprawdzić pokrycia powiatu",
}
# D-15: pusta odpowiedź usługi to „brak danych z usługi” — nigdy „brak sieci”.
_UTILITIES_EMPTY_LABEL: Final[str] = "brak danych z usługi (pusta odpowiedź KIUT) — pokrycie powiatu nieustalone"


def _utilities_preview_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    preview = response.utilities_preview
    if preview is None:
        return None
    return {
        "coverage_status": preview.coverage_status,
        "coverage_label": _UTILITIES_EMPTY_LABEL
        if preview.reason_code == "KIUT_EMPTY_RESPONSE"
        else _UTILITIES_LABELS[preview.coverage_status],
        "empty_response": preview.reason_code == "KIUT_EMPTY_RESPONSE",
        "county_name": preview.county_name,
        "layer_available": _format_bool(preview.layer_available),
        "note": preview.note,
        "source": _source_brief(preview.source),
    }


def _infrastructure_context(item: Any) -> dict[str, Any]:
    return {
        "network_type": item.network_type,
        "buffer": _meters(item.buffer_m, 2),
        "zone_area": _area(item.zone_area_sqm),
        "affects_buildable_area": _format_bool(item.affects_buildable_area),
        "rule_source": item.rule_source,
        "rule_confidence": (
            _format_percent(item.rule_confidence * 100.0) if item.rule_confidence is not None else None
        ),
        "rule_note": item.rule_note,
        "source": _source_brief(item.source),
    }


# --- 7. Droga i zabudowa sąsiednia (BDOT10k, Task 23.2–23.3) -----------------------------------------------------


_BDOT_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "obliczono z lokalnego wydania BDOT10k",
    "no_match": "nic nie znaleziono w ograniczonym zasięgu",
    "no_coverage": "brak pełnego pokrycia zaimportowanymi danymi BDOT10k",
    "unavailable": "źródło niedostępne",
    "unknown": "zapis sprzed tej sekcji — brak informacji",
}
_ROAD_RELATION_LABELS: Final[dict[str, str]] = {
    "intersects": "oś jezdni przecina działkę",
    "touches": "oś jezdni styka się z granicą działki",
    "disjoint": "oś jezdni leży poza działką",
}
_BUILDING_RELATION_LABELS: Final[dict[str, str]] = {
    "on_parcel": "na działce",
    "straddling": "zachodzi na działkę",
    "adjacent": "przylega do działki",
    "neighbour": "sąsiedni",
}
_PDF_BUILDING_ROWS: Final[int] = 25
_PDF_POWER_LINE_ROWS: Final[int] = 25


def _road_finding(road: RoadContextResult | None) -> tuple[str, str | None]:
    road = road or road_context_from_snapshot(None)
    if road.status == "available" and road.nearest is not None:
        nearest = road.nearest
        kind = ", ".join(item for item in (nearest.category, nearest.road_class) if item) or "droga bez opisu w źródle"
        return (
            f"Najbliższa oś jezdni BDOT10k: {_meters(nearest.distance_m, 2)} ({_ROAD_RELATION_LABELS[nearest.relation]}; "
            f"{kind}). {road.interpretation_note}",
            "computed",
        )
    if road.status == "no_match":
        return (
            f"W promieniu {_meters(road.search_radius_m)} nie znaleziono osi jezdni BDOT10k — nie dowodzi to braku drogi. "
            f"{road.interpretation_note}",
            "computed",
        )
    return f"{_BDOT_STATUS_LABELS[road.status]} — nie oznacza braku drogi. {road.interpretation_note}", None


def _buildings_finding(buildings: NeighbourBuildingsResult | None) -> tuple[str, str | None]:
    buildings = buildings or neighbour_buildings_from_snapshot(None)
    if buildings.status in {"available", "no_match"} and buildings.on_parcel is not None:
        first = buildings.buffers[0] if buildings.buffers else None
        text = f"Budynki na działce: {buildings.on_parcel.count} (pokrycie {_format_percent(buildings.on_parcel.coverage_pct)})"
        if first is not None:
            text += f"; w buforze {_meters(first.radius_m)}: {first.count}"
        if buildings.search_area_within_coverage is False:
            text += "; bufor wykracza poza zasięg danych — liczby mogą być zaniżone"
        return text + ". Kontekst istniejącej zabudowy, nie ocena możliwości zabudowy.", "computed"
    return f"{_BDOT_STATUS_LABELS[buildings.status]} — nie oznacza braku budynków.", None


def _bdot_release_context(release: Any) -> dict[str, Any] | None:
    if release is None:
        return None
    return {
        "id": release.data_release_id,
        "label": release.version_label,
        "powiat": release.teryt_powiat,
        "data_as_of": _format_date(release.data_as_of) if release.data_as_of else None,
        "imported_at": _format_datetime(release.imported_at) if release.imported_at else None,
        "sha256": release.package_sha256,
    }


def _bdot_releases_context(releases: Any) -> list[dict[str, Any]]:
    """Wypisujemy listę tylko przy kilku wydaniach; dla jednego powiatu raport pozostaje bez zmian."""
    return [_bdot_release_context(item) for item in releases] if len(releases) > 1 else []  # type: ignore[misc]


def _road_context(road: RoadContextResult | None) -> dict[str, Any]:
    road = road or road_context_from_snapshot(None)
    nearest = road.nearest
    return {
        "status": road.status,
        "status_label": _BDOT_STATUS_LABELS[road.status],
        "reason_code": road.reason_code,
        "reason": reason_label_pl(road.reason_code) if road.reason_code else None,
        "note": road.interpretation_note,
        "distance_reference": road.distance_reference,
        "search_radius": _meters(road.search_radius_m) if road.search_radius_m else None,
        "max_radius": _meters(road.max_search_radius_m) if road.max_search_radius_m else None,
        "searched_radii": ", ".join(_meters(item) for item in road.searched_radii_m) or None,
        "coverage_complete": road.search_area_within_coverage,
        "nearest": (
            {
                "id": nearest.road_id,
                "distance": _meters(nearest.distance_m, 2),
                "relation": _ROAD_RELATION_LABELS[nearest.relation],
                "category": nearest.category,
                "road_class": nearest.road_class,
                "number": nearest.road_number,
                "street": nearest.street_name,
                "surface": nearest.surface_material,
                "width": _meters(nearest.surface_width_m, 1) if nearest.surface_width_m else None,
                "position": nearest.position,
                "version": nearest.feature_version,
            }
            if nearest is not None
            else None
        ),
        "intersecting": road.intersecting_road_count,
        "touching": road.touching_road_count,
        "release": _bdot_release_context(road.release),
        "releases": _bdot_releases_context(road.releases),
        "source": _source_brief(road.source),
        "warnings": list(road.warnings),
    }


def _buildings_context(buildings: NeighbourBuildingsResult | None) -> dict[str, Any]:
    buildings = buildings or neighbour_buildings_from_snapshot(None)
    on_parcel = buildings.on_parcel
    rows = [
        {
            "radius": _meters(item.radius_m),
            "count": item.count,
            "straddling": item.straddling_parcel_count,
            "footprints": _area(item.footprint_area_in_ring_sqm),
            "union": _area(item.union_area_in_ring_sqm),
            "share": _format_percent(item.built_share_pct),
            "min_distance": _meters(item.min_distance_m, 2),
            "size": (
                f"{_format_number(item.footprint_min_sqm, 1)} / {_format_number(item.footprint_median_sqm, 1)} / "
                f"{_format_number(item.footprint_max_sqm, 1)} m²"
                if item.footprint_median_sqm is not None
                else NOT_SPECIFIED
            ),
        }
        for item in buildings.buffers
    ]
    return {
        "status": buildings.status,
        "status_label": _BDOT_STATUS_LABELS[buildings.status],
        "reason_code": buildings.reason_code,
        "reason": reason_label_pl(buildings.reason_code) if buildings.reason_code else None,
        "note": buildings.interpretation_note,
        "ring_definition": buildings.ring_definition,
        "coverage_complete": buildings.search_area_within_coverage,
        "parcel_area": _area(buildings.parcel_area_sqm),
        "on_parcel": (
            {
                "count": on_parcel.count,
                "area": _area(on_parcel.union_area_in_parcel_sqm),
                "coverage": _format_percent(on_parcel.coverage_pct),
            }
            if on_parcel is not None
            else None
        ),
        "buffers": rows,
        "listed": [
            {
                "id": item.building_id,
                "distance": _meters(item.distance_m, 2),
                "relation": _BUILDING_RELATION_LABELS[item.relation],
                "area": _area(item.footprint_sqm),
                "function": item.general_function or NOT_SPECIFIED,
                "detail": item.predominant_function or item.detailed_function,
                "floors": item.floors if item.floors is not None else NOT_SPECIFIED,
            }
            for item in buildings.buildings[:_PDF_BUILDING_ROWS]
        ],
        "items_total": len(buildings.buildings),
        "items_shown": min(len(buildings.buildings), _PDF_BUILDING_ROWS),
        "items_truncated": buildings.buildings_truncated,
        "listed_radius": _meters(buildings.listed_radius_m) if buildings.listed_radius_m else None,
        "candidates": buildings.candidates_considered,
        "release": _bdot_release_context(buildings.release),
        "releases": _bdot_releases_context(buildings.releases),
        "source": _source_brief(buildings.source),
        "warnings": list(buildings.warnings),
    }


def _power_lines_context(power_lines: PowerLinesResult | None) -> dict[str, Any]:
    power_lines = power_lines or power_lines_from_snapshot(None)
    summary = power_lines.summary
    return {
        "status": power_lines.status,
        "status_label": _BDOT_STATUS_LABELS[power_lines.status],
        "reason_code": power_lines.reason_code,
        "reason": reason_label_pl(power_lines.reason_code) if power_lines.reason_code else None,
        "note": power_lines.interpretation_note,
        "strip_disclaimer": power_lines.strip_disclaimer,
        "distance_reference": power_lines.distance_reference,
        "radius": _meters(power_lines.radius_m) if power_lines.radius_m else None,
        "coverage_complete": power_lines.search_area_within_coverage,
        "summary": (
            {
                "count": summary.count,
                "medium": summary.medium_count,
                "high": summary.high_count,
                "extra_high": summary.extra_high_count,
                "unknown_class": summary.unknown_class_count,
                "intersecting": summary.intersecting_count,
                "within_strip": summary.within_indicative_strip_count,
                "nearest": _meters(summary.nearest_distance_m, 2) if summary.nearest_distance_m is not None else NOT_SPECIFIED,
            }
            if summary is not None
            else None
        ),
        "listed": [
            {
                "id": item.line_id,
                "distance": _meters(item.distance_m, 2),
                "relation": label("power_line_relation", item.relation),
                "voltage": label("power_line_class", item.voltage_class),
                "length": _meters(item.length_in_radius_m, 1) if item.length_in_radius_m is not None else NOT_SPECIFIED,
                "strip": (
                    f"±{_format_number(item.indicative_strip_half_width_m, 1)} m od osi; "
                    + ("działka w pasie" if item.within_indicative_strip else "działka poza pasem")
                    if item.indicative_strip_half_width_m is not None
                    else NOT_SPECIFIED
                ),
            }
            for item in power_lines.lines[:_PDF_POWER_LINE_ROWS]
        ],
        "items_total": len(power_lines.lines),
        "items_shown": min(len(power_lines.lines), _PDF_POWER_LINE_ROWS),
        "items_truncated": power_lines.lines_truncated,
        "release": _bdot_release_context(power_lines.release),
        "releases": _bdot_releases_context(power_lines.releases),
        "source": _source_brief(power_lines.source),
        "warnings": list(power_lines.warnings),
        "substation": _substation_context(power_lines.nearest_substation),
    }


def _substation_context(substation: NearestSubstationResult | None) -> dict[str, Any] | None:
    """Najbliższa podstacja do PDF: odległość z tolerancją ±10 m (dane topograficzne), bez powierzchni i udziałów."""
    if substation is None:
        return None
    return {
        "status": substation.status,
        "status_label": _BDOT_STATUS_LABELS[substation.status],
        "reason": reason_label_pl(substation.reason_code) if substation.reason_code else None,
        "distance": (
            f"{_format_trimmed(substation.distance_m)} m (±{_format_trimmed(substation.tolerance_m)} m)"
            if substation.distance_m is not None
            else NOT_SPECIFIED
        ),
        "kind": label("substation_geometry", substation.geometry_kind) if substation.geometry_kind else NOT_SPECIFIED,
        "radius": _meters(substation.radius_m) if substation.radius_m else None,
        "partial": substation.search_area_within_coverage is False,
        "releases": _bdot_releases_context(substation.releases),
        "note": substation.interpretation_note,
        "warnings": list(substation.warnings),
    }


def _bdot_limitations(
    road: RoadContextResult | None,
    buildings: NeighbourBuildingsResult | None,
    power_lines: PowerLinesResult | None = None,
) -> list[str]:
    road = road or road_context_from_snapshot(None)
    buildings = buildings or neighbour_buildings_from_snapshot(None)
    limitations = [road.interpretation_note, buildings.interpretation_note]
    if power_lines is not None:
        limitations.append(power_lines.interpretation_note)
    if road.status in {"no_coverage", "unavailable", "unknown"}:
        limitations.append(
            f"Droga: {_BDOT_STATUS_LABELS[road.status]} — brak danych nie oznacza braku drogi ani braku dostępu do niej."
        )
    elif road.status == "no_match":
        limitations.append(
            f"Droga: w promieniu {_meters(road.search_radius_m)} nie znaleziono osi jezdni; ograniczony zasięg "
            "wyszukiwania nie dowodzi braku drogi."
        )
    if buildings.status in {"no_coverage", "unavailable", "unknown"}:
        limitations.append(
            f"Zabudowa sąsiednia: {_BDOT_STATUS_LABELS[buildings.status]} — brak danych nie oznacza braku budynków."
        )
    for section in (road, buildings, power_lines):
        if section is not None and section.search_area_within_coverage is False:
            limitations.append(
                "Obszar wyszukiwania wykracza poza zasięg zaimportowanego powiatu BDOT10k — wynik dotyczy wyłącznie "
                "pokrytej części otoczenia."
            )
            break
    data_as_of = [
        release.data_as_of
        for item in (road, buildings, power_lines)
        if item
        for release in (item.releases or ([item.release] if item.release else []))
        if release.data_as_of
    ]
    if data_as_of:
        limitations.append(
            f"Dane BDOT10k są migawką lokalnego wydania (stan na {_format_date(min(data_as_of))}); mogą nie "
            "odzwierciedlać późniejszych zmian w terenie."
        )
    return list(dict.fromkeys(limitations))


def _land_cover_context(value):
    value = value or land_cover_from_snapshot(None)
    return {
        "value": value,
        "status_label": "nieustalony — brak pełnych danych"
        if value.status == "unknown"
        else _BDOT_STATUS_LABELS[value.status],
        "forest_status_label": "nieustalony — brak pełnych danych"
        if value.forest.status == "unknown"
        else _BDOT_STATUS_LABELS[value.forest.status],
        "distance": _meters(value.forest.distance_m, 2) if value.forest.distance_m is not None else NOT_SPECIFIED,
        "source": _source_brief(value.source),
        "release": _bdot_release_context(value.release),
        "releases": _bdot_releases_context(value.releases),
        "zones": [
            {
                "label": label,
                "area": _area(zone.area_sqm),
                "classes": [
                    {"label": c.label, "area": _area(c.area_sqm), "share": _share(c.share_pct)} for c in zone.classes
                ],
                "sum": _share(zone.classified_share_pct),
            }
            for label, zone in (("Na działce", value.parcel), ("W pierścieniu do 200 m", value.surroundings))
            if zone is not None
        ],
        "buffers": [{"radius": b.radius_m, "area": _area(b.overlap_with_parcel_sqm)} for b in value.forest.buffers],
    }
