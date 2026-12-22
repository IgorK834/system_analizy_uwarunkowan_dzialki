"""Kontrakt sekcji ``landslides``: osuwiska i ruchy masowe z SOPO10k PIG-PIB (#315, AU-209).

Statusy rozłączne ``available | no_match | no_coverage | unavailable | unknown`` (ADR-050). Brak strefy w promieniu nie jest
brakiem osuwiska, ``null`` nie jest zerem, a błąd źródła nigdy nie staje się „brakiem”. W kontrakcie nie ma oceny stateczności
ani zagrożenia działki — tylko fakty geometryczne i klasa aktywności ze źródła.

Wersja 1.1 (ADR-064, decyzja 2026-12-21): SOPO10k (skala 1:10 000, ok. 10 m w terenie) nie jest łączone z precyzją EGiB obrysu
działki, więc kontrakt nie ma pola ani udziału przecięcia; relacja to pasmo tolerancji ±10 m (``within_or_near``/``outside``),
a odległość jest podawana tylko poza pasmem, zaokrąglona do 10 m (``null`` w pasie tolerancji, nigdy 0).
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.landslides import DISTANCE_REFERENCE, LANDSLIDES_DISCLAIMER
from app.schemas.bdot_context import BdotContextStatus
from app.schemas.source import SourceMetadata

LANDSLIDES_RESULT_SCHEMA_VERSION = "1.1"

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
    distance_m: float | None = Field(
        default=None,
        gt=0.0,
        description=(
            "Odległość od obrysu działki do granicy strefy, m, zaokrąglona do 10 m (skala 1:10 000); tylko dla stref poza pasem "
            "tolerancji ±10 m. null dla within_or_near — to nie jest 0 m."
        ),
    )
    relation: Literal["within_or_near", "outside"] = Field(
        description=(
            "within_or_near — strefa obejmuje działkę lub leży w pasie niepewności mapy (±10 m od obrysu działki); outside — dalej. "
            "Nie podajemy pola ani udziału przecięcia: SOPO10k jest zbyt mało dokładne, by łączyć je z obrysem z EGiB."
        )
    )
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
    within_or_near_count: int = Field(ge=0, description="Liczba stref obejmujących działkę lub leżących w pasie tolerancji ±10 m.")
    nearest_distance_m: float | None = Field(
        default=None,
        gt=0.0,
        description="Odległość najbliższej strefy, zaokrąglona do 10 m; null, gdy brak stref albo najbliższa jest w pasie tolerancji.",
    )
    nearest_active_distance_m: float | None = Field(
        default=None, gt=0.0, description="Jak wyżej, dla stref aktywnych ciągle lub okresowo."
    )
    nearest_threatened_distance_m: float | None = Field(default=None, gt=0.0, description="Jak wyżej, dla terenów zagrożonych.")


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
