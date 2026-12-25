"""Kontrakt sekcji ``special_zones``: strefy ochronne i ograniczenia specjalne (#322, AU-216, ADR-069).

Cztery podwarstwy o niezależnych, rozłącznych statusach ``available | no_match | no_coverage | unavailable | unknown``: obszary CPK
(WFS GUGiK), cmentarze (BDOT10k), uzdrowiska (rejestr Ministra Zdrowia, tylko poziom gminy) i tereny zamknięte (brak publicznego
źródła). ``null`` nie jest zerem, błąd źródła nigdy nie staje się „brakiem ograniczenia”, a położenie to pasmo tolerancji ±10 m
(``within_or_near`` / ``outside``) — bez pola i udziału przecięcia, bo obrys EGiB jest wielokrotnie dokładniejszy niż mapy źródłowe.
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.special_zones import (
    CEMETERY_NEAR_THRESHOLD_M,
    CEMETERY_PRESENCE_THRESHOLD_M,
    DISTANCE_REFERENCE,
    DISTANCE_ROUNDING_STEP_M,
    NOT_COVERED,
    POSITIONAL_TOLERANCE_M,
    SPECIAL_ZONES_DISCLAIMER,
)
from app.schemas.bdot_context import RELEASES_DESCRIPTION, BdotContextStatus, BdotReleaseInfo
from app.schemas.source import SourceMetadata

SPECIAL_ZONES_SCHEMA_VERSION = "1.1"

_STATUS_DESCRIPTION = (
    "Zbiorczy status sekcji: available — co najmniej jedna podwarstwa ma fakt (obszar CPK, cmentarz albo gmina w rejestrze uzdrowisk); "
    "unavailable — co najmniej jedna podwarstwa nie odpowiedziała i żadna nie ma faktu; no_match — wszystkie sprawdzone podwarstwy bez "
    "wyniku; no_coverage — źródło nie pokrywa działki; unknown — zapis sprzed sekcji. Tereny zamknięte nie wpływają na status zbiorczy."
)


class _BlockBase(BaseModel):
    status: BdotContextStatus
    reason_code: str | None = None
    source: SourceMetadata | None = None
    warnings: list[str] = Field(default_factory=list)


class CpkItem(BaseModel):
    item_id: str
    kind: Literal["pre_emption", "investment_ban", "survey_right", "reservation_plan"]
    layer: str = Field(description="Nazwa warstwy WFS GUGiK.")
    title: str | None = Field(default=None, description="Opis obszaru ze źródła (tekst bez własnej klasyfikacji).")
    legal_basis: str | None = None
    annex: str | None = Field(default=None, description="Numery załączników z mapami obszarów (pole zalacznik).")
    relation: Literal["within_or_near", "outside"]
    distance_m: float | None = Field(default=None, ge=10.0, description="Poza pasem tolerancji: odległość zaokrąglona do 10 m (nigdy 0); w pasie null.")
    geometry_geojson: dict[str, Any] | None = None


class CpkSummary(BaseModel):
    count: int = Field(ge=0)
    counts_by_kind: dict[str, int]
    within_or_near_count: int = Field(ge=0)
    nearest_distance_m: float | None = Field(default=None, ge=10.0)
    pre_emption_within_or_near: bool


class CpkBlock(_BlockBase):
    radius_m: float | None = Field(default=None, gt=0.0)
    layers_failed: list[str] = Field(default_factory=list)
    summary: CpkSummary | None = None
    items: list[CpkItem] = Field(default_factory=list)
    items_truncated: bool = False


class CemeteryItem(BaseModel):
    item_id: str
    kind: str = Field(description="Rodzaj z BDOT10k: cmentarz komunalny, wojenny albo wyznaniowy.")
    relation: Literal["within_or_near", "outside"]
    distance_m: float | None = Field(default=None, ge=10.0)
    near_state: Literal["within", "threshold_band", "beyond"] = Field(description=f"Stan względem progu {CEMETERY_NEAR_THRESHOLD_M:g} m.")
    presence_state: Literal["within", "threshold_band", "beyond"] = Field(description=f"Stan względem progu {CEMETERY_PRESENCE_THRESHOLD_M:g} m.")
    geometry_geojson: dict[str, Any] | None = None


class CemeterySummary(BaseModel):
    count: int = Field(ge=0)
    within_or_near_count: int = Field(ge=0)
    nearest_distance_m: float | None = Field(default=None, ge=10.0)
    near_state: Literal["within", "threshold_band", "beyond"] | None = None
    presence_state: Literal["within", "threshold_band", "beyond"] | None = None


class CemeteriesBlock(_BlockBase):
    radius_m: float | None = Field(default=None, gt=0.0)
    search_area_within_coverage: bool | None = None
    summary: CemeterySummary | None = None
    items: list[CemeteryItem] = Field(default_factory=list)
    items_truncated: bool = False
    releases: list[BdotReleaseInfo] = Field(default_factory=list, description=RELEASES_DESCRIPTION)


class SpaItem(BaseModel):
    kind: Literal["spa", "spa_protection_area"]
    name: str
    commune_name: str | None = None
    county: str | None = None
    voivodeship: str | None = None
    legal_basis: str | None = None
    zone_a_ha: float | None = Field(default=None, ge=0.0)
    zone_b_ha: float | None = Field(default=None, ge=0.0)
    zone_c_ha: float | None = Field(default=None, ge=0.0)
    total_ha: float | None = Field(default=None, ge=0.0)


class SpaBlock(_BlockBase):
    commune_teryt6: str | None = None
    register_version: str | None = None
    zones_located: Literal[False] = Field(default=False, description="Rejestr nie ma granic stref A, B, C — położenie działki w strefie nieustalone.")
    items: list[SpaItem] = Field(default_factory=list)


class ClosedAreasBlock(_BlockBase):
    """Stała podwarstwa bez źródła — zawsze ``no_coverage`` (nigdy „brak terenu zamkniętego”)."""


class SpecialZonesResult(BaseModel):
    schema_version: str = SPECIAL_ZONES_SCHEMA_VERSION
    status: BdotContextStatus = Field(description=_STATUS_DESCRIPTION)
    reason_code: str | None = None
    distance_reference: str = Field(default=DISTANCE_REFERENCE)
    positional_tolerance_m: float = Field(default=POSITIONAL_TOLERANCE_M)
    distance_rounding_m: float = Field(default=DISTANCE_ROUNDING_STEP_M)
    cpk: CpkBlock | None = None
    cemeteries: CemeteriesBlock | None = None
    spa: SpaBlock | None = None
    closed_areas: ClosedAreasBlock | None = None
    not_covered: list[str] = Field(
        default_factory=lambda: list(NOT_COVERED),
        description="Klucze zagadnień, których sekcja NIE obejmuje (etykiety w shared/labels.pl.json, grupa special_zones_not_covered).",
    )
    interpretation_note: str = Field(default=SPECIAL_ZONES_DISCLAIMER)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        if self.cpk is not None:
            if self.cpk.status == "available" and not self.cpk.items:
                raise ValueError("Podwarstwa CPK available wymaga co najmniej jednego obszaru.")
            if self.cpk.status != "available" and self.cpk.items:
                raise ValueError("Bez statusu available lista obszarów CPK musi być pusta.")
        if self.cemeteries is not None:
            if self.cemeteries.status == "available" and not self.cemeteries.items:
                raise ValueError("Podwarstwa cmentarzy available wymaga co najmniej jednego cmentarza.")
            if self.cemeteries.status != "available" and self.cemeteries.items:
                raise ValueError("Bez statusu available lista cmentarzy musi być pusta.")
        if self.spa is not None:
            if self.spa.status == "available" and not self.spa.items:
                raise ValueError("Podwarstwa uzdrowisk available wymaga co najmniej jednego wpisu rejestru.")
            if self.spa.status != "available" and self.spa.items:
                raise ValueError("Bez statusu available lista wpisów rejestru musi być pusta.")
        if self.closed_areas is not None and self.closed_areas.status == "available":
            raise ValueError("Tereny zamknięte nie mają źródła — status available jest niedozwolony.")
        for block in (self.cpk, self.cemeteries, self.spa, self.closed_areas):
            if block is not None and block.status not in {"available", "no_match", "unknown"} and block.reason_code is None:
                raise ValueError("Podwarstwa bez wyniku wymaga reason_code.")
        if self.status not in {"available", "unknown"} and self.reason_code is None:
            raise ValueError("Status inny niż available wymaga reason_code.")
        return self


__all__ = [
    "CemeteriesBlock", "CemeteryItem", "CemeterySummary", "ClosedAreasBlock", "CpkBlock", "CpkItem", "CpkSummary", "SpaBlock", "SpaItem",
    "SpecialZonesResult", "SPECIAL_ZONES_SCHEMA_VERSION",
]
