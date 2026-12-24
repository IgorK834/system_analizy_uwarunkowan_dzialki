"""Mapowanie pomiarów NMT na sekcję ``terrain`` wyniku analizy (BK-301/BK-302).

Sekcja ma cztery rozłączne zachowania, których nie wolno pomylić:

* ``available`` — zmierzone Hmin/Hmax; deniwelacja 0 m to realny płaski teren;
* ``no_coverage`` — usługa potwierdziła brak danych (sentinel ``Hmin=2500``);
* ``unavailable`` — timeout, błąd HTTP lub błąd zgłoszony w treści odpowiedzi;
* ``unknown`` — snapshot zapisany przed BK-301, bez informacji o NMT.

Poza ``unknown`` wynik zawsze niesie provenance zapytania, także pusty.
"""

from __future__ import annotations

from typing import Any, Final

from shapely.geometry import LineString

from app.core.settings import settings
from app.modules.analysis.application.terrain import ReliefOutcome
from app.modules.analysis.domain import earthworks as earthworks_domain
from app.modules.analysis.domain import terrain_sunlight as sunlight_domain
from app.modules.analysis.domain.terrain import (
    ALGORITHM_VERSION,
    SLOPE_CLASSES_VERSION,
)
from app.schemas.analyze import (
    TerrainAspectResult,
    TerrainCrosscheck,
    TerrainProfileResult,
    TerrainProfileSample,
    TerrainRasterMetadata,
    TerrainEarthworksResult,
    TerrainEarthworksScenario,
    TerrainReliefResult,
    TerrainResult,
    TerrainSlopeClass,
    TerrainSlopeStatistics,
    TerrainSunlightDay,
    TerrainSunlightResult,
)
from app.schemas.source import SourceMetadata, WarningMessage
from app.services.context import ContextSectionResult
from app.services.geojson import analysis_layer_geometry_to_geojson
from app.services.nmt import (
    NMT_SOURCE_ID,
    NMT_SOURCE_NAME,
    REASON_NO_COVERAGE,
    TerrainExtremes,
    TerrainNoCoverage,
)

REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"
REASON_LEGACY_SNAPSHOT: Final[str] = "LEGACY_SNAPSHOT"
REASON_MISSING_MEASUREMENT: Final[str] = "MISSING_MEASUREMENT"
RELIEF_SOURCE_NAME: Final[str] = "NMT_WCS"
# Rozbieżność Hmin/Hmax między usługą GetMinMaxByPolygon a
# rastrem WCS (1 m), powyżej której wynik wymaga weryfikacji.
SOURCE_CONSISTENCY_TOLERANCE_M: Final[float] = 0.5
_PARTIAL_RELIEF_CONFIDENCE: Final[float] = 0.6
_RELIEF_CONFIDENCE: Final[float] = 0.9

LEGACY_TERRAIN_WARNING: Final[str] = (
    "Snapshot zapisano przed udostępnieniem sekcji rzeźby terenu (BK-301) — "
    "brak informacji o NMT; nie oznacza to płaskiego terenu."
)


def build_terrain_result(
    section: ContextSectionResult,
    relief: ReliefOutcome | None,
) -> TerrainResult:
    """Buduje sekcję ``terrain`` z wyniku sekcji NMT i opcjonalnych pochodnych."""
    relief_result = relief_result_from_outcome(relief) if relief is not None else None
    measurement = section.data[0] if section.status == "available" and section.data else None

    selected = _raster_result(measurement, relief_result)
    if selected is not None:
        return selected

    if isinstance(measurement, TerrainExtremes):
        terrain = TerrainResult(
            status="available",
            min_height_m=measurement.min_height_m,
            max_height_m=measurement.max_height_m,
            height_difference_m=measurement.height_difference_m,
            grid_size_m=measurement.grid_size_m,
            sampled_points=measurement.sampled_points,
            source=measurement.source_metadata,
            warnings=list(measurement.warnings),
            relief=relief_result,
            elevation_method="polygon_service",
            elevation_note=_polygon_service_note(measurement),
        )
        return terrain

    if isinstance(measurement, TerrainNoCoverage):
        return TerrainResult(
            status="no_coverage",
            reason_code=REASON_NO_COVERAGE,
            grid_size_m=measurement.grid_size_m,
            sampled_points=measurement.sampled_points,
            source=measurement.source_metadata,
            warnings=list(measurement.warnings),
            relief=relief_result,
        )

    if section.status == "available":
        reason = REASON_MISSING_MEASUREMENT
    elif section.status == "error":
        reason = REASON_UNEXPECTED_ERROR
    else:
        reason = section.reason_code or REASON_UNEXPECTED_ERROR
    return TerrainResult(
        status="unavailable",
        reason_code=reason,
        source=section.source_metadata or _attempt_source(),
        warnings=list(section.warnings),
        relief=relief_result,
    )


def _polygon_service_note(measurement: TerrainExtremes) -> str:
    grid = measurement.grid_size_m
    if measurement.part_count > 1:
        spacing = f"siatką do {_pl(grid)} m" if grid is not None else "siatką o nieznanej rozdzielczości"
        return (
            "Brak wysokości z rastra WCS — wysokości z GetMinMaxByPolygon. Działka przekracza limit 10 ha "
            f"usługi, więc zapytano o {measurement.part_count} części pokrywających cały obrys i przyjęto "
            f"najniższą i najwyższą wartość ze wszystkich. Usługa próbkuje teren {spacing}; rzeczywiste "
            "skrajne wysokości mogą wykraczać poza ten przedział."
        )
    if grid is not None:
        return (
            f"Raster WCS niedostępny — wysokości z GetMinMaxByPolygon; siatka {_pl(grid)} m, "
            "mniejsza dokładność."
        )
    return (
        "Raster WCS niedostępny — wysokości z GetMinMaxByPolygon; rozdzielczość siatki nieznana, "
        "mniejsza dokładność."
    )


def raster_has_heights(relief: ReliefOutcome | None) -> bool:
    """Czy raster WCS dał Hmin/Hmax (wtedy usługa poligonowa jest tylko kontrolą krzyżową)."""
    derivatives = relief.derivatives if relief is not None and relief.status == "available" else None
    return (
        derivatives is not None
        and derivatives.min_height_m is not None
        and derivatives.max_height_m is not None
    )


def _raster_result(
    measurement: TerrainExtremes | TerrainNoCoverage | None, relief_result: TerrainReliefResult | None,
) -> TerrainResult | None:
    if (
        relief_result is not None and relief_result.status == "available"
        and relief_result.min_height_m is not None and relief_result.max_height_m is not None
        and relief_result.source is not None
    ):
        crosscheck = None
        warnings = list(measurement.warnings) if isinstance(measurement, TerrainExtremes) else []
        if isinstance(measurement, TerrainExtremes):
            difference = round(max(
                abs(relief_result.min_height_m - measurement.min_height_m),
                abs(relief_result.max_height_m - measurement.max_height_m),
            ), 6)
            crosscheck = TerrainCrosscheck(
                min_height_m=measurement.min_height_m, max_height_m=measurement.max_height_m,
                grid_size_m=measurement.grid_size_m, source=measurement.source_metadata,
                max_difference_m=difference, threshold_m=SOURCE_CONSISTENCY_TOLERANCE_M,
                warning_code="NMT_CROSSCHECK_DIFF" if difference > SOURCE_CONSISTENCY_TOLERANCE_M else None,
            )
            if crosscheck.warning_code:
                warnings.append(
                    f"NMT_CROSSCHECK_DIFF: różnica wysokości względem GetMinMaxByPolygon wynosi "
                    f"{_pl(difference)} m i przekracza próg 0,5 m — wynik wymaga weryfikacji."
                )
        else:
            warnings.append("Kontrola krzyżowa GetMinMaxByPolygon niedostępna; wysokości pochodzą z rastra WCS.")
        return TerrainResult(
            status="available", min_height_m=relief_result.min_height_m,
            max_height_m=relief_result.max_height_m,
            height_difference_m=round(relief_result.max_height_m - relief_result.min_height_m, 4),
            grid_size_m=relief_result.resolution_m, sampled_points=relief_result.valid_pixel_count,
            source=relief_result.source, warnings=warnings, relief=relief_result,
            elevation_method="wcs_raster", crosscheck=crosscheck,
            elevation_note=(
                "Wysokości nadrzędne: raster WCS 1 m, w obrysie działki. GetMinMaxByPolygon służy do kontroli "
                "krzyżowej. Produkty mogą mieć różną siatkę, datę aktualizacji i układ wysokości; "
                "bez metadanych nie zakładamy zgodności układów ani nie korygujemy wysokości."
            ),
        )

    return None


def relief_result_from_outcome(outcome: ReliefOutcome) -> TerrainReliefResult:
    """Mapuje wynik przypadku użycia BK-302 na kontrakt API."""
    derivatives = outcome.derivatives if outcome.status == "available" else None
    raster = outcome.raster
    return TerrainReliefResult(
        algorithm_version=ALGORITHM_VERSION,
        slope_classes_version=SLOPE_CLASSES_VERSION,
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code,
        resolution_m=raster.resolution_m if raster is not None else None,
        parcel_pixel_count=derivatives.parcel_pixel_count if derivatives else None,
        valid_pixel_count=derivatives.valid_pixel_count if derivatives else None,
        nodata_pixel_count=derivatives.nodata_pixel_count if derivatives else None,
        valid_area_share_pct=derivatives.valid_area_share_pct if derivatives else None,
        min_height_m=derivatives.min_height_m if derivatives else None,
        max_height_m=derivatives.max_height_m if derivatives else None,
        mean_height_m=derivatives.mean_height_m if derivatives else None,
        slope=(
            TerrainSlopeStatistics(**derivatives.slope.__dict__)
            if derivatives and derivatives.slope
            else None
        ),
        slope_classes=[
            TerrainSlopeClass(**item.__dict__)
            for item in (derivatives.slope_classes if derivatives else ())
        ],
        aspect=(
            TerrainAspectResult(**derivatives.aspect.__dict__)
            if derivatives and derivatives.aspect
            else None
        ),
        profile=_profile_result(outcome) if derivatives else None,
        sunlight=_sunlight_result(outcome) if derivatives else None,
        earthworks=_earthworks_result(outcome) if derivatives else None,
        raster=(
            TerrainRasterMetadata(
                coverage_id=raster.coverage_id,
                resolution_m=raster.resolution_m,
                width_px=raster.width_px,
                height_px=raster.height_px,
                bbox=raster.bbox.as_tuple(),
                buffer_m=raster.buffer_m,
                size_bytes=raster.size_bytes,
                nodata_value=raster.nodata_value,
                nodata_policy=raster.nodata_policy,
                vertical_datum=raster.vertical_datum,
                gdal_version=raster.gdal_version,
            )
            if raster is not None
            else None
        ),
        source=_relief_source(outcome),
        warnings=list(outcome.warnings),
    )


SUNLIGHT_RELATION_NOTE: Final[str] = (
    "Model pikselowy z NMT (zacienienie reliefem w oknie rastra) uzupełnia wiersz „nasłonecznienie” dodatkowych uwarunkowań (BK-805): "
    "tamten model liczy współczynnik nachylenia jednej średniej powierzchni i korzysta z tej samej geometrii Słońca; oba nie "
    "uwzględniają zabudowy ani roślinności."
)


def _sunlight_result(outcome: ReliefOutcome) -> TerrainSunlightResult:
    base = {
        "model_version": sunlight_domain.MODEL_VERSION,
        "time_step_minutes": sunlight_domain.TIME_STEP_MINUTES,
        "horizon_sector_deg": sunlight_domain.HORIZON_SECTOR_DEG,
        "search_distance_m": sunlight_domain.MAX_SEARCH_DISTANCE_M,
        "assumptions": list(sunlight_domain.ASSUMPTIONS),
        "relation_note": SUNLIGHT_RELATION_NOTE,
    }
    model = outcome.sunlight
    if model is None:
        return TerrainSunlightResult(status="unavailable", reason_code=outcome.sunlight_reason, **base)  # type: ignore[arg-type]
    return TerrainSunlightResult(
        status="available",
        latitude_deg=model.latitude_deg,
        sample_count=model.sample_count,
        eligible_pixel_count=model.eligible_pixel_count,
        days=[TerrainSunlightDay(**day.__dict__) for day in model.days],
        **base,  # type: ignore[arg-type]
    )


def _earthworks_result(outcome: ReliefOutcome) -> TerrainEarthworksResult:
    base = {
        "model_version": earthworks_domain.MODEL_VERSION,
        "method": earthworks_domain.METHOD,
        "assumptions": list(earthworks_domain.ASSUMPTIONS),
    }
    model = outcome.earthworks
    if model is None:
        return TerrainEarthworksResult(status="unavailable", reason_code=outcome.earthworks_reason, **base)  # type: ignore[arg-type]
    return TerrainEarthworksResult(
        status="available",
        pixel_count=model.pixel_count,
        analysed_area_m2=model.analysed_area_m2,
        valid_area_share_pct=model.valid_area_share_pct,
        scenarios=[TerrainEarthworksScenario(**item.__dict__) for item in model.scenarios],
        **base,  # type: ignore[arg-type]
    )


def terrain_from_snapshot(raw: dict[str, Any] | None) -> TerrainResult:
    """Odczyt historyczny: brak zapisu to ``unknown``, nigdy fikcyjne 0 m."""
    if raw is None:
        return TerrainResult(
            status="unknown",
            reason_code=REASON_LEGACY_SNAPSHOT,
            warnings=[LEGACY_TERRAIN_WARNING],
        )
    terrain = TerrainResult.model_validate(raw)
    if terrain.elevation_method is None and terrain.status == "available" and terrain.source:
        measurement = TerrainExtremes(
            terrain.min_height_m, terrain.max_height_m, terrain.height_difference_m,
            terrain.grid_size_m, terrain.sampled_points, terrain.source, terrain.warnings,
        )
        return _raster_result(measurement, terrain.relief) or terrain
    return terrain


def terrain_warnings(terrain: TerrainResult) -> list[WarningMessage]:
    """Ostrzeżenia pochodnych rastra dla listy ostrzeżeń odpowiedzi.

    Ostrzeżenia sekcji NMT (Hmin/Hmax) trafiają do listy już przez mapowanie
    kontekstu, więc nie są tu powielane.
    """
    relief = terrain.relief
    crosscheck_warnings = [
        WarningMessage(code="NMT_CROSSCHECK_DIFF", message=message, severity="warning", source_name="nmt")
        for message in terrain.warnings if message.startswith("NMT_CROSSCHECK_DIFF:")
    ]
    if relief is None:
        return crosscheck_warnings
    severity = "warning" if relief.status == "available" else "info"
    return crosscheck_warnings + [
        WarningMessage(
            code="NMT_RELIEF_WARNING",
            message=message,
            severity=severity,  # type: ignore[arg-type]
            source_name="nmt_wcs",
        )
        for message in relief.warnings
    ]


def terrain_sources(terrain: TerrainResult) -> list[SourceMetadata]:
    """Źródła sekcji NMT (w tym nieudanych prób) do rejestru źródeł wyniku."""
    sources = [terrain.source] if terrain.source is not None else []
    if terrain.relief is not None and terrain.relief.source is not None:
        sources.append(terrain.relief.source)
    if terrain.crosscheck is not None:
        sources.append(terrain.crosscheck.source)
    return sources


def _pl(value: float) -> str:
    return f"{value:.2f}".replace(".", ",")


def _profile_result(outcome: ReliefOutcome) -> TerrainProfileResult | None:
    profile = outcome.profile
    if profile is None:
        return None
    return TerrainProfileResult(
        method=profile.method,
        start=profile.start,
        end=profile.end,
        length_m=profile.length_m,
        step_m=profile.step_m,
        samples=[TerrainProfileSample(**sample.__dict__) for sample in profile.samples],
        line_geojson=analysis_layer_geometry_to_geojson(
            LineString([profile.start, profile.end]),
            "terrain_profile",
            {"length_m": profile.length_m, "step_m": profile.step_m},
        ),
    )


def _relief_source(outcome: ReliefOutcome) -> SourceMetadata | None:
    provenance = outcome.provenance
    if provenance is None:
        return None
    measured = outcome.status == "available"
    derivatives = outcome.derivatives
    partial = (
        measured
        and derivatives is not None
        and (derivatives.nodata_pixel_count > 0 or derivatives.valid_area_share_pct < 100.0)
    )
    content_hash = provenance.content_hash
    return SourceMetadata(
        data_as_of=provenance.data_as_of,
        data_as_of_basis=provenance.data_as_of_basis,
        data_as_of_reason="WCS nie podaje daty aktualizacji komórek NMT w dostępnej odpowiedzi.",
        source_id=provenance.source_id,
        source_name=RELIEF_SOURCE_NAME,
        source_version=(
            f"{outcome.raster.coverage_id} (WCS 2.0.1)" if outcome.raster else None
        ),
        artifact_sha256=content_hash if content_hash and len(content_hash) == 64 else None,
        source_url=provenance.request_url,
        fetched_at=provenance.fetched_at,
        response_status=200 if outcome.raster is not None else None,
        confidence=(
            (_PARTIAL_RELIEF_CONFIDENCE if partial else _RELIEF_CONFIDENCE)
            if measured or outcome.status == "no_coverage"
            else 0.0
        ),
        manual_review_required=outcome.status == "unavailable" or partial,
    )


def _attempt_source() -> SourceMetadata:
    """Provenance próby, gdy wyjątek sekcji nie przyniósł własnych metadanych."""
    return SourceMetadata(
        source_id=NMT_SOURCE_ID,
        source_name=NMT_SOURCE_NAME,
        source_url=settings.nmt_base_url,
        fetched_at=None,
        confidence=0.0,
        manual_review_required=True,
    )
