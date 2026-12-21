"""Kontrakt sekcji ``landslides``: osuwiska i ruchy masowe z SOPO10k PIG-PIB (#315, AU-209).

Statusy rozłączne ``available | no_match | no_coverage | unavailable | unknown`` (ADR-050). Brak strefy w promieniu nie jest
brakiem osuwiska, ``null`` nie jest zerem (odległość 0 oznacza przecięcie albo styk), a błąd źródła nigdy nie staje się „brakiem”.
W kontrakcie nie ma oceny stateczności ani zagrożenia działki — tylko fakty geometryczne i klasa aktywności ze źródła.
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.landslides import DISTANCE_REFERENCE, LANDSLIDES_DISCLAIMER
from app.schemas.bdot_context import BdotContextStatus
from app.schemas.source import SourceMetadata

LANDSLIDES_RESULT_SCHEMA_VERSION = "1.0"

_STATUS_DESCRIPTION = (
    "available — w promieniu jest strefa aktywności osuwiska albo teren zagrożony; no_match — gmina jest w zasięgu opracowania SOPO, "
    "ale w promieniu nic nie znaleziono (nie dowodzi braku osuwiska); no_coverage — gmina spoza listy opracowań SOPO (to NIE jest "
    "brak osuwisk); unavailable — błąd usługi, zmiana kontraktu albo odpowiedź obcięta; unknown — zapis sprzed tej sekcji."
)


class LandslideItem(BaseModel):
    item_id: str = Field(description="Identyfikator obiektu w usłudze (pole ID).")
    kind: Literal["activity_zone", "threatened_area"]
    activity_class: Literal["continuous", "periodic", "inactive"] | None = Field(
        default=None, description="Klasa aktywności strefy (tylko activity_zone); null dla terenu zagrożonego."
    )
    landslide_id: str | None = Field(default=None, description="Numer identyfikacyjny osuwiska / terenu zagrożonego w SOPO.")
    distance_m: float = Field(ge=0.0, description="Odległość od obrysu działki do granicy strefy, m (0 — przecina/dotyka).")
    relation: Literal["intersects", "touches", "disjoint"]
    intersection_area_sqm: float | None = Field(default=None, ge=0.0)
    intersection_pct: float | None = Field(default=None, ge=0.0, le=100.0001)
    geometry_geojson: dict[str, Any] | None = Field(
        default=None, description="Strefa przycięta do promienia wyszukiwania jako GeoJSON Feature (EPSG:4326); do mapy."
    )


class LandslidesSummaryResult(BaseModel):
    count: int = Field(ge=0)
    activity_zone_count: int = Field(ge=0)
    continuous_count: int = Field(ge=0)
    periodic_count: int = Field(ge=0)
    inactive_count: int = Field(ge=0)
    threatened_area_count: int = Field(ge=0)
    intersecting_count: int = Field(ge=0)
    nearest_distance_m: float | None = Field(default=None, ge=0.0)
    nearest_active_distance_m: float | None = Field(default=None, ge=0.0, description="Najbliższa strefa aktywna ciągle lub okresowo.")
    nearest_threatened_distance_m: float | None = Field(default=None, ge=0.0)


class LandslideCommune(BaseModel):
    teryt: str
    name: str | None = None
    county: str | None = None
    voivodeship: str | None = None
    completion_year: int | None = None
    field_currency: str | None = Field(default=None, description="Aktualność terenowa opracowania gminy (tekst ze źródła, np. 2010.04).")


class LandslidesResult(BaseModel):
    schema_version: str = LANDSLIDES_RESULT_SCHEMA_VERSION
    status: BdotContextStatus = Field(description=_STATUS_DESCRIPTION)
    reason_code: str | None = None
    distance_reference: str = Field(default=DISTANCE_REFERENCE)
    radius_m: float | None = Field(default=None, gt=0.0)
    candidate_limit: int | None = Field(default=None, ge=1)
    summary: LandslidesSummaryResult | None = None
    items: list[LandslideItem] = Field(default_factory=list)
    items_truncated: bool = False
    parcel_in_register: bool | None = Field(default=None, description="Czy działka leży w gminie z listy opracowań SOPO.")
    search_area_within_coverage: bool | None = None
    communes: list[LandslideCommune] = Field(default_factory=list)
    interpretation_note: str = Field(default=LANDSLIDES_DISCLAIMER)
    source: SourceMetadata | None = None
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        if self.status == "available":
            if self.summary is None or not self.items:
                raise ValueError("Wynik available wymaga co najmniej jednej strefy i zestawienia.")
        elif self.items:
            raise ValueError("Bez ustalonych stref lista musi być pusta — brak danych to nie brak osuwisk.")
        if self.status not in {"available", "no_match"} and self.summary is not None:
            raise ValueError("Bez sprawdzonego obszaru zestawienie musi być null — brak danych to nie zero stref.")
        if self.status != "unknown" and self.source is None:
            raise ValueError("Wynik sekcji osuwisk musi zachować provenance źródła.")
        if self.status not in {"available", "unknown"} and self.reason_code is None:
            raise ValueError("Status inny niż available wymaga reason_code.")
        return self
