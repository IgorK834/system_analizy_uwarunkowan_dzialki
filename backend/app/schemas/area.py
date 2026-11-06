"""Kontrakt „składu terenu” — analiza kilku działek albo narysowanego wielokąta (AU-211).

Analiza liczona jest na sumie geometrii (jedna spójna odpowiedź i jeden raport), a skład terenu opisuje działki składowe
i ich udział w poszczególnych warstwach planistycznych. Brak rozbicia dla warstwy jest jawnym statusem (``unknown``),
nigdy zerowym udziałem.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Final, Literal, Self

from pydantic import BaseModel, Field, model_validator

# 1.0 (AU-211, Task 23.11): sekcja ``area_composition`` — działki składowe, suma, nakładanie, rozbicie stref MPZP i POG.
AREA_RESULT_SCHEMA_VERSION = "1.0"

AREA_MIN_PARCELS: Final[int] = 2
AREA_MAX_PARCELS: Final[int] = 20
AREA_MAX_HECTARES: Final[float] = 100.0
AREA_MAX_SQM: Final[float] = AREA_MAX_HECTARES * 10_000.0
AREA_MAX_VERTICES: Final[int] = 500
AREA_LABEL_MAX_LENGTH: Final[int] = 120
# Przybliżenie siatki 1 cm przed skrótem: ten sam obrys z różnym zapisem liczb i kolejnością wierzchołków daje ten sam klucz.
AREA_NORMALIZATION: Final[str] = (
    "EPSG:2180; sklejenie geometrii (unary_union), siatka 0,01 m (set_precision), kanoniczna kolejność wierzchołków "
    "(shapely.normalize), WKB little-endian 2D, SHA-256"
)

AreaKind = Literal["parcels", "polygon"]


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def normalize_polygon_geojson(value: dict[str, Any]) -> dict[str, Any]:
    """Waliduje strukturę GeoJSON Polygon/MultiPolygon w WGS84 i zwraca postać 2D bez dodatkowych kluczy.

    Sprawdza typ, zagnieżdżenie, skończone liczby, zakres lon/lat, zamknięcie pierścieni i limit wierzchołków
    (``AREA_MAX_VERTICES``, bez powtórzenia zamykającego). Poprawność geometryczną (samoprzecięcia) rozstrzyga
    dopiero geometria w EPSG:2180. Każde naruszenie to ``ValueError`` z komunikatem dla użytkownika (HTTP 422).
    """
    kind = value.get("type")
    if kind not in ("Polygon", "MultiPolygon"):
        raise ValueError("Geometria musi być typu Polygon albo MultiPolygon (GeoJSON, WGS84).")
    coordinates = value.get("coordinates")
    polygons = [coordinates] if kind == "Polygon" else coordinates
    if not isinstance(polygons, list) or not polygons:
        raise ValueError("Geometria nie ma współrzędnych.")
    vertices = 0
    cleaned_polygons: list[list[list[list[float]]]] = []
    for polygon in polygons:
        if not isinstance(polygon, list) or not polygon:
            raise ValueError("Każdy wielokąt wymaga co najmniej jednego pierścienia (konturu zewnętrznego).")
        cleaned_rings: list[list[list[float]]] = []
        for ring in polygon:
            if not isinstance(ring, list) or len(ring) < 4:
                raise ValueError("Pierścień wymaga co najmniej 4 pozycji (3 wierzchołki i zamknięcie).")
            cleaned_ring: list[list[float]] = []
            for position in ring:
                if not isinstance(position, (list, tuple)) or not 2 <= len(position) <= 3:
                    raise ValueError("Pozycja musi mieć postać [lon, lat].")
                if not all(_is_number(item) for item in position):
                    raise ValueError("Współrzędne muszą być skończonymi liczbami.")
                lon, lat = float(position[0]), float(position[1])
                if not -180.0 <= lon <= 180.0 or not -90.0 <= lat <= 90.0:
                    raise ValueError("Współrzędne poza zakresem WGS84: lon −180…180, lat −90…90 (kolejność lon, lat).")
                cleaned_ring.append([lon, lat])
            if cleaned_ring[0] != cleaned_ring[-1]:
                raise ValueError("Pierścień musi być zamknięty (ostatnia pozycja równa pierwszej).")
            vertices += len(cleaned_ring) - 1
            if vertices > AREA_MAX_VERTICES:
                raise ValueError(f"Wielokąt ma więcej niż {AREA_MAX_VERTICES} wierzchołków (limit).")
            cleaned_rings.append(cleaned_ring)
        cleaned_polygons.append(cleaned_rings)
    if kind == "Polygon":
        return {"type": "Polygon", "coordinates": cleaned_polygons[0]}
    return {"type": "MultiPolygon", "coordinates": cleaned_polygons}
PartLayerStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]


class AreaLimits(BaseModel):
    max_parcels: int = AREA_MAX_PARCELS
    max_area_ha: float = AREA_MAX_HECTARES
    max_vertices: int = AREA_MAX_VERTICES


class AreaPartZoneShare(BaseModel):
    """Udział jednej strefy w części terenu (pole przecięcia policzone w EPSG:2180)."""

    symbol: str | None = Field(default=None, description="Symbol strefy (MPZP albo POG) ze źródła.")
    label: str | None = Field(default=None, description="Etykieta strefy, jeśli źródło ją podaje.")
    area_sqm: float = Field(ge=0.0)
    share_pct: float = Field(ge=0.0, le=100.0001, description="Udział w polu części terenu.")


class AreaPartLayer(BaseModel):
    """Rozbicie jednej warstwy planistycznej na część terenu; ``zones`` jest puste, gdy rozbicia nie ustalono."""

    status: PartLayerStatus
    reason_code: str | None = None
    zones: list[AreaPartZoneShare] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.status == "available" and not self.zones:
            raise ValueError("Status available wymaga co najmniej jednej strefy.")
        if self.status != "available" and self.zones:
            raise ValueError("Strefy mogą występować tylko przy statusie available.")
        if self.status in {"unavailable", "unknown", "no_coverage"} and not self.reason_code:
            raise ValueError("Brak rozbicia wymaga reason_code.")
        return self


def _not_computed() -> AreaPartLayer:
    """Rozbicie jeszcze nie wyliczone (część tuż po rozstrzygnięciu terenu, przed analizą) — nigdy zerowy udział."""
    return AreaPartLayer(status="unknown", reason_code="BREAKDOWN_NOT_COMPUTED")


class AreaPart(BaseModel):
    index: int = Field(ge=1, description="Numer części w kolejności żądania (od 1).")
    label: str = Field(description="Identyfikator działki albo opis części wielokąta.")
    parcel_identifier: str | None = Field(default=None, description="Identyfikator ULDK; null dla części wielokąta.")
    teryt: str | None = Field(default=None, description="Kod TERYT ze źródła, jeśli jest znany.")
    area_sqm: float = Field(ge=0.0)
    perimeter_m: float = Field(ge=0.0)
    share_of_sum_pct: float = Field(ge=0.0, le=100.0001, description="Udział w sumie pól części (suma wynosi 100).")
    source_name: str | None = None
    fetched_at: datetime | None = None
    geometry_geojson: dict[str, Any] | None = Field(default=None, description="Obrys części w WGS84 (GeoJSON Feature).")
    mpzp: AreaPartLayer = Field(default_factory=_not_computed)
    pog: AreaPartLayer = Field(default_factory=_not_computed)


class AreaComposition(BaseModel):
    schema_version: str = AREA_RESULT_SCHEMA_VERSION
    kind: AreaKind
    display_name: str = Field(description="Czytelna nazwa terenu użyta w UI, raporcie i plikach do pobrania.")
    geometry_sha256: str = Field(min_length=64, max_length=64, description="SHA-256 znormalizowanej sumy geometrii.")
    normalization: str = AREA_NORMALIZATION
    parts: list[AreaPart] = Field(min_length=1)
    parts_area_sum_sqm: float = Field(ge=0.0, description="Suma pól części; przy nakładaniu większa od pola sumy.")
    union_area_sqm: float = Field(ge=0.0, description="Pole sumy geometrii, na której policzono analizę.")
    overlap_area_sqm: float = Field(
        ge=0.0, description="Różnica między sumą pól części a polem sumy (nakładanie się części); 0 przy rozłącznych."
    )
    component_count: int = Field(ge=1, description="Liczba rozłącznych płatów sumy (1 — teren spójny).")
    limits: AreaLimits = Field(default_factory=AreaLimits)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.kind == "parcels" and not AREA_MIN_PARCELS <= len(self.parts) <= AREA_MAX_PARCELS:
            raise ValueError(f"Teren z działek ma {AREA_MIN_PARCELS}–{AREA_MAX_PARCELS} części.")
        if self.kind == "parcels" and any(part.parcel_identifier is None for part in self.parts):
            raise ValueError("Każda część terenu z działek ma identyfikator działki.")
        if self.union_area_sqm > self.parts_area_sum_sqm + 0.01:
            raise ValueError("Pole sumy nie może przekraczać sumy pól części.")
        return self
