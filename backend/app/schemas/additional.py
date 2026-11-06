"""Wersjonowany kontrakt dodatkowych uwarunkowań środowiskowych i terenowych (BK-805).

Sekcja ma zawsze osiem wierszy macierzy (hałas, jakość powietrza, geologia, hydrogeologia, gleby, lasy, nasłonecznienie,
osuwiska) — klasa bez potwierdzonego kontraktu ma status ``research`` i nie niesie żadnych wartości. ``null`` oznacza brak
wartości (nie ustalono), nigdy zero; brak danych, awaria usługi i brak przecięcia są odrębnymi statusami.
"""

from __future__ import annotations

from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.additional import (
    ADDITIONAL_INTERPRETATION_NOTE,
    CATEGORY_KEYS,
    MATRIX_VERSION,
)
from app.schemas.source import SourceMetadata

# 1.0 (BK-805): osiem klas macierzy; włączone: hydrogeologia (GZWP), lasy (z land_cover), nasłonecznienie (model).
# 1.1: włączone także hałas (mapy akustyczne 2017, WFS), geologia (atlas geologiczno-inżynierski PIG-PIB) i jakość powietrza (stacje GIOŚ).
ADDITIONAL_RESULT_SCHEMA_VERSION = "1.1"

AdditionalStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown", "research"]


class HydrogeologyValue(BaseModel):
    layer: str
    layer_label: str
    number: str | None = None
    name: str | None = None
    rank: str | None = None
    documentation_state: str | None = None
    documentation_year: int | None = None
    depth_from_m: float | None = None
    depth_to_m: float | None = None
    medium_type: str | None = None
    overlap_sqm: float = Field(gt=0, description="Pole przecięcia działki z poligonem [m²], EPSG:2180.")
    overlap_share_pct: float = Field(ge=0, le=100.0001, description="Udział powierzchni działki objęty poligonem [%].")


class NoiseValue(BaseModel):
    """Przecięcie działki z klasą hałasu strategicznej mapy akustycznej (EPSG:2180)."""

    source_kind: str
    source_label: str
    indicator: Literal["Lden", "Lnight"]
    scope: Literal["main", "agglomeration"]
    db_low: int | None = Field(default=None, description="Dolna granica klasy [dB]; null — źródło nie podało.")
    db_high: int | None = Field(default=None, description="Górna granica klasy [dB]; null — klasa otwarta lub brak.")
    map_year: int
    overlap_sqm: float = Field(gt=0)
    overlap_share_pct: float = Field(ge=0, le=100.0001)


class GeologyValue(BaseModel):
    """Przecięcie działki z warstwą atlasu geologiczno-inżynierskiego (atrybuty z listy dozwolonej)."""

    layer: str
    layer_label: str
    atlas: str | None = None
    attributes: dict[str, str | float | None] = Field(default_factory=dict)
    overlap_sqm: float = Field(gt=0)
    overlap_share_pct: float = Field(ge=0, le=100.0001)


class AirStationValue(BaseModel):
    station_id: int
    name: str
    city: str | None = None
    distance_km: float = Field(ge=0)
    index_category: str | None = Field(default=None, description="Nazwa kategorii indeksu; null — stacja nie podaje indeksu (np. „Brak indeksu”).")
    index_calculated_at: str | None = None
    pollutant_categories: dict[str, str | None] = Field(default_factory=dict)


class AirQualityValue(BaseModel):
    stations: list[AirStationValue]
    radius_km: float = Field(gt=0)
    stations_in_radius: int = Field(ge=0)
    note: str


class ForestValue(BaseModel):
    forest_on_parcel_sqm: float | None = Field(default=None, ge=0, description="Pole klasy lasu na działce [m²] z sekcji land_cover.")
    forest_on_parcel_share_pct: float | None = Field(default=None, ge=0, le=100.0001)
    nearest_forest_distance_m: float | None = Field(default=None, ge=0)
    search_radius_m: float | None = Field(default=None, gt=0)
    forest_context_status: str | None = None
    forest_context_reason: str | None = None
    land_cover_release: str | None = None


class SunlightDayValue(BaseModel):
    label: str
    date: date
    day_length_h: float = Field(ge=0, le=24)
    solar_noon_altitude_deg: float
    declination_deg: float
    tilt_ratio: float | None = Field(
        default=None, ge=0, description="Całodzienna wiązka bezpośrednia na powierzchni działki / na poziomej; null — brak spadku z NMT."
    )
    polar: str | None = None


class SunlightValue(BaseModel):
    model_version: str
    latitude_deg: float
    year: int
    slope_deg: float | None = None
    aspect_deg: float | None = None
    days: list[SunlightDayValue]
    assumptions: list[str]


class AdditionalCategory(BaseModel):
    key: str
    label: str
    enablement: Literal["enabled", "research"]
    value_kind: Literal["vector_intersection", "reference_section", "model", "point_context", "none"]
    status: AdditionalStatus
    reason_code: str | None = None
    source_description: str
    source_id: str | None = None
    unit: str
    scale_time: str
    contract: str
    license: str
    computable: str
    limitations: str
    verified_on: str
    source: SourceMetadata | None = None
    hydrogeology: list[HydrogeologyValue] = Field(default_factory=list)
    noise: list[NoiseValue] = Field(default_factory=list)
    geology: list[GeologyValue] = Field(default_factory=list)
    air_quality: AirQualityValue | None = None
    forest: ForestValue | None = None
    sunlight: SunlightValue | None = None
    layers_checked: list[str] = Field(default_factory=list)
    layers_failed: list[str] = Field(default_factory=list)
    incomplete: bool = False
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.enablement == "research":
            if self.status != "research" or self._has_values():
                raise ValueError("Klasa research nie niesie wartości i ma status research.")
            if not self.reason_code:
                raise ValueError("Klasa research wymaga reason_code.")
            return self
        if self.status == "research":
            raise ValueError("Klasa włączona nie może mieć statusu research.")
        if self.status != "available" and self._has_values():
            raise ValueError("Wartości mogą występować tylko przy statusie available.")
        if self.status not in {"available", "no_match"} and not self.reason_code:
            raise ValueError("Brak wyniku wymaga reason_code.")
        if self.status == "available" and self.value_kind == "vector_intersection" and not (self.hydrogeology or self.noise or self.geology):
            raise ValueError("Przecięcie available wymaga co najmniej jednego trafienia.")
        if self.status == "available" and self.value_kind == "point_context" and (self.air_quality is None or not self.air_quality.stations):
            raise ValueError("Kontekst punktowy available wymaga co najmniej jednej stacji.")
        return self

    def _has_values(self) -> bool:
        return bool(self.hydrogeology or self.noise or self.geology or self.air_quality or self.forest or self.sunlight)


class AdditionalConstraintsResult(BaseModel):
    schema_version: str = ADDITIONAL_RESULT_SCHEMA_VERSION
    matrix_version: str = MATRIX_VERSION
    categories: list[AdditionalCategory]
    interpretation_note: str = ADDITIONAL_INTERPRETATION_NOTE
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def all_eight(self) -> Self:
        if [item.key for item in self.categories] != list(CATEGORY_KEYS):
            raise ValueError("Sekcja musi zawierać dokładnie osiem klas macierzy w ustalonej kolejności.")
        return self
