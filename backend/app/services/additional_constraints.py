"""Budowa sekcji dodatkowych uwarunkowań (BK-805) z wyników hydrogeologii, lasów (land_cover) i modelu nasłonecznienia."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.modules.analysis.application.additional import AirQualityOutcome, HydrogeologyOutcome, OverlayOutcome, SunlightOutcome
from app.modules.analysis.domain.additional import (
    ADDITIONAL_MATRIX,
    AIR_QUALITY_SOURCE_ID,
    GEOLOGY_SOURCE_ID,
    HYDROGEOLOGY_SOURCE_ID,
    NOISE_SOURCE_ID,
    REASON_PARTIAL_COVERAGE,
    REASON_NOT_RECORDED,
    REASON_REFERENCE_UNAVAILABLE,
    REASON_RESEARCH_ONLY,
    CategorySpec,
)
from app.modules.analysis.domain.sunlight import ASSUMPTIONS, MODEL_VERSION
from app.schemas.additional import (
    AdditionalCategory,
    AdditionalConstraintsResult,
    AirQualityValue,
    AirStationValue,
    ForestValue,
    GeologyValue,
    HydrogeologyValue,
    NoiseValue,
    SunlightDayValue,
    SunlightValue,
)
from app.schemas.analyze import TerrainResult, WarningMessage
from app.schemas.land_cover import LandCoverResult
from app.schemas.landslides import LandslidesResult
from app.schemas.source import SourceMetadata

FOREST_CLASS_CODE = "OT_PTLZ_A"
GZWP_SOURCE_NAME = "PIG-PIB — Główne Zbiorniki Wód Podziemnych (usługa WFS)"
NOISE_SOURCE_NAME = "MKiŚ Ekoportal — strategiczne mapy akustyczne 2017 (usługa WFS)"
GEOLOGY_SOURCE_NAME = "PIG-PIB — Atlas geologiczno-inżynierski (usługa REST)"
AIR_SOURCE_NAME = "GIOŚ — API jakości powietrza (stacje i indeks)"
COVERAGE_FULL_PCT = 99.5
AIR_NOTE = "Stacja pomiarowa to punkt, a indeks to stan z chwili odczytu — nie wartość dla działki ani średnia roczna."
ASPECT_DISPERSED = "SUNLIGHT_ASPECT_DISPERSED"


def _category(spec: CategorySpec, status: str, reason: str | None, **extra: Any) -> AdditionalCategory:
    return AdditionalCategory(
        key=spec.key,
        label=spec.label,
        enablement=spec.enablement,
        value_kind=spec.value_kind,
        status=status,  # type: ignore[arg-type]
        reason_code=reason,
        source_description=spec.source,
        source_id=spec.source_id,
        unit=spec.unit,
        scale_time=spec.scale_time,
        contract=spec.contract,
        license=spec.license,
        computable=spec.computable,
        limitations=spec.limitations,
        verified_on=spec.verified_on,
        **extra,
    )


def _research(spec: CategorySpec) -> AdditionalCategory:
    return _category(spec, "research", REASON_RESEARCH_ONLY)


def _hydrogeology(spec: CategorySpec, outcome: HydrogeologyOutcome | None) -> AdditionalCategory:
    if outcome is None:
        return _category(spec, "unknown", REASON_NOT_RECORDED)
    source = SourceMetadata(
        source_id=HYDROGEOLOGY_SOURCE_ID,
        source_name=GZWP_SOURCE_NAME,
        source_url=outcome.source_url,
        fetched_at=outcome.fetched_at,
        artifact_sha256=outcome.artifact_sha256,
        confidence=0.8 if outcome.status in {"available", "no_match"} else 0.0,
        manual_review_required=True,
        data_as_of_reason="Usługa nie podaje daty zestawu; rok udokumentowania jest atrybutem poligonu.",
    )
    warnings = []
    if outcome.incomplete:
        failed = ", ".join(layer for layer, _ in outcome.layers_failed)
        warnings.append(f"Nie sprawdzono warstw: {failed} — brak trafień w nich nie jest dowodem braku przecięcia.")
    return _category(
        spec,
        outcome.status,
        outcome.reason_code,
        source=source,
        hydrogeology=[
            HydrogeologyValue(
                layer=hit.layer, layer_label=hit.layer_label, number=hit.number, name=hit.name, rank=hit.rank,
                documentation_state=hit.documentation_state, documentation_year=hit.documentation_year,
                depth_from_m=hit.depth_from_m, depth_to_m=hit.depth_to_m, medium_type=hit.medium_type,
                overlap_sqm=hit.overlap_sqm, overlap_share_pct=hit.overlap_share_pct,
            )
            for hit in outcome.hits
        ],
        layers_checked=list(outcome.layers_checked),
        layers_failed=[layer for layer, _ in outcome.layers_failed],
        incomplete=outcome.incomplete,
        warnings=warnings,
    )


def _overlay_source(source_id: str, name: str, outcome: OverlayOutcome, *, reason: str) -> SourceMetadata:
    return SourceMetadata(
        source_id=source_id, source_name=name, source_url=outcome.source_url, fetched_at=outcome.fetched_at, artifact_sha256=outcome.artifact_sha256,
        confidence=0.7 if outcome.status in {"available", "no_match", "no_coverage"} else 0.0, manual_review_required=True, data_as_of_reason=reason,
    )


def _incomplete_warning(outcome: OverlayOutcome) -> list[str]:
    if not outcome.incomplete:
        return []
    failed = ", ".join(layer for layer, _ in outcome.layers_failed)
    return [f"Nie sprawdzono warstw: {failed} — brak trafień w nich nie jest dowodem braku przecięcia."]


def _noise(spec: CategorySpec, outcome: OverlayOutcome | None) -> AdditionalCategory:
    if outcome is None:
        return _category(spec, "unknown", REASON_NOT_RECORDED)
    source = _overlay_source(NOISE_SOURCE_ID, NOISE_SOURCE_NAME, outcome, reason="Usługa nie podaje daty zestawu; mapy pochodzą z rundy mapowania 2017.")
    warnings = _incomplete_warning(outcome)
    if outcome.status == "no_match":
        warnings.append("Brak przecięcia z mapami akustycznymi nie oznacza ciszy: mapy obejmują tylko główne drogi, koleje, lotniska i aglomeracje >100 tys.")
    values = [
        NoiseValue(
            source_kind=hit.source_kind, source_label=hit.source_label, indicator=hit.indicator,  # type: ignore[arg-type]
            scope=hit.scope, db_low=hit.db_low, db_high=hit.db_high, map_year=hit.map_year,  # type: ignore[arg-type]
            overlap_sqm=hit.overlap_sqm, overlap_share_pct=hit.overlap_share_pct,
        )
        for hit in outcome.hits
        if hasattr(hit, "indicator")
    ]
    return _category(
        spec, outcome.status, outcome.reason_code, source=source, noise=values, layers_checked=list(outcome.layers_checked),
        layers_failed=[layer for layer, _ in outcome.layers_failed], incomplete=outcome.incomplete, warnings=warnings,
    )


def _geology(spec: CategorySpec, outcome: OverlayOutcome | None) -> AdditionalCategory:
    if outcome is None:
        return _category(spec, "unknown", REASON_NOT_RECORDED)
    source = _overlay_source(GEOLOGY_SOURCE_ID, GEOLOGY_SOURCE_NAME, outcome, reason="Usługa nie podaje daty zestawu; stan wg dokumentacji atlasu.")
    warnings = _incomplete_warning(outcome)
    if outcome.status == "no_coverage":
        warnings.append("Działka leży poza zasięgiem atlasów geologiczno-inżynierskich PIG-PIB — brak danych, nie „brak warunków”.")
    elif outcome.coverage_share_pct is not None and outcome.coverage_share_pct < COVERAGE_FULL_PCT:
        warnings.append(f"Atlas pokrywa tylko {outcome.coverage_share_pct:.0f}% działki ({REASON_PARTIAL_COVERAGE}) — pozostała część nie ma danych.")
    values = [
        GeologyValue(
            layer=hit.layer, layer_label=hit.layer_label, atlas=hit.atlas, attributes=dict(hit.attributes),
            overlap_sqm=hit.overlap_sqm, overlap_share_pct=hit.overlap_share_pct,
        )
        for hit in outcome.hits
        if hasattr(hit, "attributes")
    ]
    return _category(
        spec, outcome.status, outcome.reason_code, source=source, geology=values, layers_checked=list(outcome.layers_checked),
        layers_failed=[layer for layer, _ in outcome.layers_failed], incomplete=outcome.incomplete, warnings=warnings,
    )


def _air(spec: CategorySpec, outcome: AirQualityOutcome | None) -> AdditionalCategory:
    if outcome is None:
        return _category(spec, "unknown", REASON_NOT_RECORDED)
    source = SourceMetadata(
        source_id=AIR_QUALITY_SOURCE_ID, source_name=AIR_SOURCE_NAME, source_url=outcome.source_url, fetched_at=outcome.fetched_at,
        artifact_sha256=outcome.artifact_sha256, confidence=0.5 if outcome.status in {"available", "no_match"} else 0.0, manual_review_required=True,
        data_as_of_reason="Indeks jest stanem z chwili odczytu (data obliczeń w polu stacji).",
    )
    value = None
    if outcome.status == "available":
        value = AirQualityValue(
            stations=[
                AirStationValue(
                    station_id=item.station_id, name=item.name, city=item.city, distance_km=item.distance_km, index_category=item.index_category,
                    index_calculated_at=item.index_calculated_at, pollutant_categories=dict(item.pollutant_categories),
                )
                for item in outcome.stations
            ],
            radius_km=outcome.radius_km or 0.0, stations_in_radius=outcome.stations_in_radius, note=AIR_NOTE,
        )
    warnings = [AIR_NOTE] if outcome.status in {"available", "no_match"} else []
    if outcome.status == "no_match":
        warnings.append("Brak stacji GIOŚ w promieniu nie oznacza czystego powietrza.")
    return _category(spec, outcome.status, outcome.reason_code, source=source, air_quality=value, warnings=warnings)


def _forests(spec: CategorySpec, land_cover: LandCoverResult | None) -> AdditionalCategory:
    if land_cover is None:
        return _category(spec, "unknown", REASON_NOT_RECORDED)
    if land_cover.status != "available":
        return _category(
            spec, land_cover.status, land_cover.reason_code or REASON_REFERENCE_UNAVAILABLE, source=land_cover.source
        )
    parcel = land_cover.parcel
    forest_sqm: float | None = None
    forest_share: float | None = None
    if parcel is not None:
        forest_sqm = sum(item.area_sqm for item in parcel.classes if item.class_code == FOREST_CLASS_CODE)
        forest_share = forest_sqm / parcel.area_sqm * 100.0 if parcel.area_sqm else None
        if forest_sqm == 0 and parcel.classified_share_pct < 99.9:
            # Część działki nie ma klasy pokrycia: zero w klasyfikowanej części nie dowodzi braku lasu.
            forest_sqm = forest_share = None
    forest = land_cover.forest
    value = ForestValue(
        forest_on_parcel_sqm=forest_sqm,
        forest_on_parcel_share_pct=min(forest_share, 100.0) if forest_share is not None else None,
        nearest_forest_distance_m=forest.distance_m if forest.status == "available" else None,
        search_radius_m=forest.search_radius_m,
        forest_context_status=forest.status,
        forest_context_reason=forest.reason_code,
        land_cover_release=(land_cover.release.label if land_cover.release is not None and hasattr(land_cover.release, "label") else None),
    )
    warnings = [] if forest.status in {"available", "no_match"} else ["Sąsiedztwo lasu nie zostało ustalone — odległość do lasu nieznana."]
    return _category(spec, "available", None, source=land_cover.source, forest=value, warnings=warnings)


def _landslides(spec: CategorySpec, section: "LandslidesResult | None") -> AdditionalCategory:
    """Osuwiska: odwołanie do sekcji ``landslides`` tej samej analizy (bez ponownego zapytania i bez własnych wartości)."""
    if section is None:
        return _category(spec, "unknown", REASON_NOT_RECORDED)
    return _category(
        spec, section.status, section.reason_code, source=section.source,
        warnings=["Szczegóły i odległości: sekcja „Osuwiska i ruchy masowe” tej analizy (SOPO10k, skala 1:10 000, wynik orientacyjny)."],
    )


def _sunlight(spec: CategorySpec, outcome: SunlightOutcome | None) -> AdditionalCategory:
    if outcome is None:
        return _category(spec, "unknown", REASON_NOT_RECORDED)
    if outcome.status != "available":
        return _category(spec, outcome.status, outcome.reason_code)
    value = SunlightValue(
        model_version=MODEL_VERSION,
        latitude_deg=outcome.latitude_deg or 0.0,
        year=outcome.year or 0,
        slope_deg=outcome.slope_deg,
        aspect_deg=outcome.aspect_deg,
        days=[
            SunlightDayValue(
                label=day.label, date=day.day, day_length_h=day.day_length_h,
                solar_noon_altitude_deg=day.solar_noon_altitude_deg, declination_deg=day.declination_deg,
                tilt_ratio=day.tilt_ratio, polar=day.polar,
            )
            for day in outcome.days
        ],
        assumptions=list(ASSUMPTIONS),
    )
    warnings = [] if outcome.reason_code is None else ["Brak spadku i ekspozycji z NMT — podano długość dnia i wysokość Słońca bez współczynnika nachylenia."]
    return _category(spec, "available", outcome.reason_code, sunlight=value, warnings=warnings)


def build_additional_constraints(
    *,
    hydro: HydrogeologyOutcome | None,
    sunlight: SunlightOutcome | None,
    land_cover: LandCoverResult | None,
    noise: OverlayOutcome | None = None,
    geology: OverlayOutcome | None = None,
    air: AirQualityOutcome | None = None,
    landslides: "LandslidesResult | None" = None,
) -> AdditionalConstraintsResult:
    builders = {
        "hydrogeology": lambda spec: _hydrogeology(spec, hydro),
        "noise": lambda spec: _noise(spec, noise),
        "geology": lambda spec: _geology(spec, geology),
        "air_quality": lambda spec: _air(spec, air),
        "forests": lambda spec: _forests(spec, land_cover),
        "sunlight": lambda spec: _sunlight(spec, sunlight),
        "landslides": lambda spec: _landslides(spec, landslides),
    }
    categories = [
        builders[spec.key](spec) if spec.enablement == "enabled" else _research(spec) for spec in ADDITIONAL_MATRIX
    ]
    return AdditionalConstraintsResult(categories=categories)


def missing_additional(status: str = "unknown", reason: str = REASON_NOT_RECORDED) -> AdditionalConstraintsResult:
    """Zapis sprzed BK-805 albo błąd całej sekcji: klasy włączone mają ``status``, a research pozostają research."""
    categories = [
        _research(spec) if spec.enablement == "research" else _category(spec, status, reason) for spec in ADDITIONAL_MATRIX
    ]
    return AdditionalConstraintsResult(
        categories=categories,
        warnings=["Dodatkowych uwarunkowań nie ustalono. Brak danych nie oznacza braku ograniczeń."],
    )


def additional_from_snapshot(raw: dict[str, Any] | None) -> AdditionalConstraintsResult:
    if raw is None:
        return missing_additional()
    try:
        return AdditionalConstraintsResult.model_validate(raw)
    except ValidationError:
        return missing_additional("unavailable", "SNAPSHOT_SCHEMA_INVALID")


def additional_sources(result: AdditionalConstraintsResult | None) -> list[SourceMetadata]:
    """Źródła z faktycznie odpytanych klas (land_cover ma własne źródło w analizie, więc nie jest dublowane)."""
    if result is None:
        return []
    return [
        item.source
        for item in result.categories
        if item.source is not None
        and item.source_id in {HYDROGEOLOGY_SOURCE_ID, NOISE_SOURCE_ID, GEOLOGY_SOURCE_ID, AIR_QUALITY_SOURCE_ID}
        and item.source.fetched_at is not None
    ]


def additional_warnings(result: AdditionalConstraintsResult) -> list[WarningMessage]:
    return [
        WarningMessage(
            code=f"ADDITIONAL_{item.key.upper()}_{item.reason_code or 'UNAVAILABLE'}",
            message=f"Nie udało się ustalić klasy „{item.label}”. Brak danych nie oznacza braku ograniczeń.",
            severity="warning",
            source_name=item.source_id or item.key,
        )
        for item in result.categories
        if item.enablement == "enabled" and item.status == "unavailable"
    ]


def terrain_slope_aspect(terrain: TerrainResult | None) -> tuple[float | None, float | None, str | None]:
    """(spadek średni [°], ekspozycja [°], powód braku) z sekcji NMT; teren płaski to spadek bez kierunku (współczynnik 1)."""
    relief = terrain.relief if terrain is not None else None
    if relief is None or relief.status != "available" or relief.slope is None or relief.aspect is None:
        return None, None, "SUNLIGHT_SLOPE_UNAVAILABLE"
    if relief.aspect.status == "flat":
        return 0.0, 0.0, None
    if relief.aspect.status == "dispersed" or relief.aspect.mean_azimuth_deg is None:
        return None, None, ASPECT_DISPERSED
    return relief.slope.mean_deg, relief.aspect.mean_azimuth_deg, None
