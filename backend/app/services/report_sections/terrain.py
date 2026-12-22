"""Sekcja raportu PDF: terrain (wydzielone z report.py, #334)."""

from __future__ import annotations

from typing import Any
from app.schemas.analyze import TerrainReliefResult, TerrainResult
from app.schemas.source import SourceMetadata
from app.services.report_charts import (
    ChartResult,
    ProfileSample,
    SlopeClassBar,
    aspect_rose_chart,
    slope_histogram_chart,
    terrain_profile_chart,
)
from app.services.terrain import terrain_from_snapshot
from app.shared.labels import label as labels_label
from app.services.report_sections.common import (
    _area,
    _confidence_context,
    _format_datetime,
    _format_number,
    _format_trimmed,
    _meters,
    _share,
)

# --- 6. Teren ----------------------------------------------------------------------


_TERRAIN_STATUS_LABELS: dict[str, str] = {
    "available": "zmierzono",
    "no_coverage": "brak pokrycia danymi NMT",
    "unavailable": "pomiar niedostępny",
    "unknown": "brak informacji w zapisanym wyniku",
}
_TERRAIN_STATUS_NOTES: dict[str, str] = {
    "no_coverage": (
        "Źródło potwierdziło brak danych wysokościowych dla obszaru działki. "
        "Deniwelacja jest nieznana — brak pokrycia nie oznacza płaskiego terenu."
    ),
    "unavailable": (
        "Nie udało się uzyskać danych wysokościowych. Deniwelacja jest nieznana — wynik nie oznacza płaskiego terenu."
    ),
    "unknown": (
        "Zapisany wynik pochodzi sprzed wprowadzenia sekcji rzeźby terenu i nie "
        "zawiera pomiaru NMT. Brak informacji nie oznacza płaskiego terenu."
    ),
}
_ASPECT_LABELS: dict[str, str] = {
    "N": "północna",
    "NE": "północno-wschodnia",
    "E": "wschodnia",
    "SE": "południowo-wschodnia",
    "S": "południowa",
    "SW": "południowo-zachodnia",
    "W": "zachodnia",
    "NW": "północno-zachodnia",
}


def _terrain_context(terrain: TerrainResult | None) -> dict[str, Any]:
    """Sekcja rzeźby terenu — cztery statusy prezentowane rozłącznie."""
    terrain = terrain or terrain_from_snapshot(None)
    note = _TERRAIN_STATUS_NOTES.get(terrain.status)
    if terrain.status == "available" and terrain.height_difference_m == 0:
        note = "Zmierzona deniwelacja wynosi 0 m — w siatce próbkowania teren w obrysie działki jest płaski."
    return {
        "status": terrain.status,
        "status_label": _TERRAIN_STATUS_LABELS[terrain.status],
        "note": note,
        "reason_code": terrain.reason_code,
        "elevation_note": terrain.elevation_note,
        "min_height": _meters(terrain.min_height_m),
        "max_height": _meters(terrain.max_height_m),
        "height_difference": _meters(terrain.height_difference_m),
        "grid_size": _meters(terrain.grid_size_m) if terrain.grid_size_m is not None else None,
        "sampled_points": terrain.sampled_points,
        "source": _terrain_source_context(terrain.source),
        "warnings": list(terrain.warnings),
        "relief": _relief_context(terrain.relief),
        "charts": _relief_charts(terrain.relief),
    }


def _relief_context(relief: TerrainReliefResult | None) -> dict[str, Any] | None:
    if relief is None:
        return None
    slope = relief.slope
    aspect = relief.aspect
    raster = relief.raster
    return {
        "status": relief.status,
        "status_label": _TERRAIN_STATUS_LABELS[relief.status],
        "reason_code": relief.reason_code,
        "algorithm_version": relief.algorithm_version,
        "slope_classes_version": relief.slope_classes_version,
        "resolution": _meters(relief.resolution_m) if relief.resolution_m is not None else None,
        "valid_share": _share(relief.valid_area_share_pct),
        "valid_pixel_count": relief.valid_pixel_count,
        "parcel_pixel_count": relief.parcel_pixel_count,
        "nodata_pixel_count": relief.nodata_pixel_count,
        "min_height": _meters(relief.min_height_m),
        "max_height": _meters(relief.max_height_m),
        "mean_height": _meters(relief.mean_height_m),
        "slope": (
            [
                ("Średni", slope.mean_deg, slope.mean_pct),
                ("Mediana", slope.median_deg, slope.median_pct),
                ("P90", slope.p90_deg, slope.p90_pct),
                ("Maksymalny", slope.max_deg, slope.max_pct),
            ]
            if slope is not None
            else []
        ),
        "classes": [
            {
                "id": item.class_id,
                "label": item.label,
                "range": (
                    f"{_format_trimmed(item.min_pct, 2)}–{_format_trimmed(item.max_pct, 2)}%"
                    if item.max_pct is not None
                    else f"≥ {_format_trimmed(item.min_pct, 2)}%"
                ),
                "pixels": item.pixel_count,
                "area": _area(item.area_sqm),
                "share": _share(item.share_pct),
            }
            for item in relief.slope_classes
        ],
        "aspect": (
            {
                "status": aspect.status,
                "direction": _ASPECT_LABELS.get(aspect.dominant_direction or "", None),
                "azimuth": _format_trimmed(aspect.mean_azimuth_deg, 1),
                "resultant": _format_trimmed(aspect.resultant_length, 2),
                "non_flat_share": _share(aspect.non_flat_share_pct),
                "flat_threshold": _format_trimmed(aspect.flat_threshold_pct, 1),
                "sectors": [
                    f"{_ASPECT_LABELS.get(key, key)} {_share(value)}"
                    for key, value in sorted(aspect.sector_shares_pct.items())
                ],
            }
            if aspect is not None
            else None
        ),
        "profile": _profile_context(relief),
        "sunlight": _sunlight_context(relief),
        "earthworks": _earthworks_context(relief),
        "raster": (
            {
                "coverage_id": raster.coverage_id,
                "crs": raster.crs,
                "resolution": _meters(raster.resolution_m),
                "size": f"{raster.width_px} × {raster.height_px} px",
                "bytes": f"{raster.size_bytes:,}".replace(",", " ") + " B",
                "bbox": ", ".join(_format_trimmed(value, 3) or "" for value in raster.bbox),
                "buffer": _meters(raster.buffer_m),
                "vertical_datum": raster.vertical_datum,
                "gdal_version": raster.gdal_version,
                "nodata_value": raster.nodata_value,
                "nodata_policy": raster.nodata_policy,
            }
            if raster is not None
            else None
        ),
        "source": _terrain_source_context(relief.source),
        "warnings": list(relief.warnings),
    }


def _hours(value: float | None) -> str:
    return f"{_format_trimmed(value, 1)} h" if value is not None else "nie policzono"


def _cubic(value: float | None) -> str:
    return f"{_format_number(value, 1)} m³" if value is not None else "nie policzono"


def _sunlight_context(relief: TerrainReliefResult) -> dict[str, Any] | None:
    """Tabela 6.6 — sezonowe nasłonecznienie z NMT; ``None`` dla zapisu sprzed #321 (brak informacji, nie 0 h)."""
    sunlight = relief.sunlight
    if sunlight is None:
        return None
    return {
        "status": sunlight.status,
        "status_label": _TERRAIN_STATUS_LABELS[sunlight.status],
        "reason_code": sunlight.reason_code,
        "model_version": sunlight.model_version,
        "latitude": _format_trimmed(sunlight.latitude_deg, 3),
        "samples": f"{sunlight.sample_count} z {sunlight.eligible_pixel_count} pikseli" if sunlight.sample_count is not None else None,
        "step": f"{_format_trimmed(sunlight.time_step_minutes, 1)} min",
        "sector": f"{_format_trimmed(sunlight.horizon_sector_deg, 1)}°",
        "distance": _meters(sunlight.search_distance_m),
        "days": [
            {
                "label": f"{day.label} ({day.day}.{day.month:02d})",
                "day_length": _hours(day.day_length_h),
                "mean": _hours(day.mean_sun_hours),
                "min": _hours(day.min_sun_hours),
                "max": _hours(day.max_sun_hours),
                "polar": day.polar,
            }
            for day in sunlight.days
        ],
        "assumptions": list(sunlight.assumptions),
        "relation_note": sunlight.relation_note,
    }


def _earthworks_context(relief: TerrainReliefResult) -> dict[str, Any] | None:
    """Tabela 6.7 — objętość robót ziemnych z NMT; ``None`` dla zapisu sprzed #321."""
    earthworks = relief.earthworks
    if earthworks is None:
        return None
    return {
        "status": earthworks.status,
        "status_label": _TERRAIN_STATUS_LABELS[earthworks.status],
        "reason_code": earthworks.reason_code,
        "model_version": earthworks.model_version,
        "method": earthworks.method,
        "pixels": earthworks.pixel_count,
        "area": _area(earthworks.analysed_area_m2) if earthworks.analysed_area_m2 is not None else None,
        "share": _share(earthworks.valid_area_share_pct) if earthworks.valid_area_share_pct is not None else None,
        "scenarios": [
            {
                "label": item.label,
                "reference": _meters(item.reference_height_m),
                "plane": (
                    f"{_format_trimmed(item.plane_slope_pct, 2)}%"
                    + (f", ku {_format_trimmed(item.plane_downslope_azimuth_deg, 0)}°" if item.plane_downslope_azimuth_deg is not None else "")
                    if item.plane_slope_pct is not None
                    else "—"
                ),
                "cut": _cubic(item.cut_m3),
                "fill": _cubic(item.fill_m3),
                "net": _cubic(item.net_m3),
                "max_cut": _meters(item.max_cut_depth_m),
                "max_fill": _meters(item.max_fill_height_m),
            }
            for item in earthworks.scenarios
        ],
        "assumptions": list(earthworks.assumptions),
    }


def _profile_context(relief: TerrainReliefResult) -> dict[str, Any] | None:
    """Opis profilu (liczby i metoda); sam wykres to SVG z ``report_charts`` (``_relief_charts``)."""
    profile = relief.profile
    if profile is None:
        return None
    heights = [sample.height_m for sample in profile.samples if sample.height_m is not None]
    return {
        "method": profile.method,
        "interpolation": profile.interpolation,
        "crs": profile.crs,
        "start": f"{_format_trimmed(profile.start[0], 3)}, {_format_trimmed(profile.start[1], 3)}",
        "end": f"{_format_trimmed(profile.end[0], 3)}, {_format_trimmed(profile.end[1], 3)}",
        "length": _meters(profile.length_m),
        "step": _meters(profile.step_m),
        "sample_count": len(profile.samples),
        "inside_count": sum(1 for sample in profile.samples if sample.inside_parcel),
        "missing_count": len(profile.samples) - len(heights),
        "min_label": _meters(min(heights)) if heights else None,
        "max_label": _meters(max(heights)) if heights else None,
    }


def _relief_charts(relief: TerrainReliefResult | None) -> dict[str, ChartResult]:
    """Trzy wykresy rzeźby; brak danych daje jawną notatkę zamiast wykresu (null ≠ 0)."""
    measured = relief is not None and relief.status == "available"
    profile = relief.profile if relief is not None else None
    slope_bars: list[SlopeClassBar] | None = None
    if measured and relief is not None and relief.slope_classes and (relief.valid_pixel_count or 0) > 0:
        slope_bars = [
            SlopeClassBar(
                label=item.label,
                range_text=(
                    f"{_format_trimmed(item.min_pct, 2)}–{_format_trimmed(item.max_pct, 2)}%"
                    if item.max_pct is not None
                    else f"≥ {_format_trimmed(item.min_pct, 2)}%"
                ),
                share_pct=item.share_pct,
            )
            for item in relief.slope_classes
        ]
    aspect = relief.aspect if measured and relief is not None else None
    return {
        "profile": terrain_profile_chart(
            [ProfileSample(s.distance_m, s.height_m, s.inside_parcel) for s in profile.samples] if profile else None,
            profile.length_m if profile else None,
        ),
        "slope": slope_histogram_chart(slope_bars),
        "aspect": aspect_rose_chart(
            aspect.sector_shares_pct if aspect is not None else None,
            status=aspect.status if aspect is not None else None,
            mean_azimuth_deg=aspect.mean_azimuth_deg if aspect is not None else None,
        ),
    }


def _terrain_source_context(source: SourceMetadata | None) -> dict[str, Any] | None:
    if source is None:
        return None
    return {
        "name": labels_label("source", source.source_name),
        "version": source.source_version,
        "url": source.source_url,
        "fetched_at": _format_datetime(source.fetched_at) if source.fetched_at else None,
        "response_status": source.response_status,
        "sha256": source.artifact_sha256,
        "confidence": _confidence_context(source),
    }
