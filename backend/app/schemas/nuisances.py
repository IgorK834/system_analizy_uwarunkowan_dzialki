"""Kontrakt sekcji ``nuisances``: zagrożenia i uciążliwości (#319, AU-213, ADR-072).

Sześć podsekcji o niezależnych, rozłącznych statusach ``available | no_match | no_coverage | unavailable | unknown``: hałas i jakość powietrza
(odnotowane z klas sekcji ``additional_constraints``), azbest (Baza Azbestowa, WFS GeoAzbest — jedyna podsekcja z własnym zapytaniem) oraz obiekty
uciążliwe, osiadanie terenu i stagnacja wody (``contract_required``: stały status ``no_coverage`` z jawnym powodem). ``null`` nie jest zerem, błąd
źródła nigdy nie staje się „brakiem zagrożenia”, a brak wpisu w bazie zasilanej przez gminy nie dowodzi braku azbestu.
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.nuisances import DISTANCE_REFERENCE, DISTANCE_ROUNDING_STEP_M, NOT_COVERED, NUISANCES_DISCLAIMER
from app.schemas.bdot_context import BdotContextStatus
from app.schemas.source import SourceMetadata

NUISANCES_SCHEMA_VERSION = "1.0"

_STATUS_DESCRIPTION = (
    "Zbiorczy status sekcji: available — co najmniej jedna sprawdzalna podsekcja (hałas, jakość powietrza, azbest) ma fakt; unavailable — co najmniej "
    "jedna nie odpowiedziała i żadna nie ma faktu; no_match — wszystkie sprawdzone podsekcje bez wyniku; no_coverage — źródła nie pokrywają działki; "
    "unknown — zapis sprzed sekcji. Obiekty uciążliwe, osiadanie i stagnacja wody (contract_required) nie wpływają na status zbiorczy."
)


class _BlockBase(BaseModel):
    status: BdotContextStatus
    reason_code: str | None = None
    source: SourceMetadata | None = None
    warnings: list[str] = Field(default_factory=list)


class NoiseBlock(_BlockBase):
    """Hałas odnotowany z klasy ``noise`` sekcji ``additional_constraints`` (mapy akustyczne 2017: tylko główne źródła i aglomeracje)."""

    reference: Literal["additional_constraints.noise"] = "additional_constraints.noise"
    strongest_lden_class: str | None = Field(default=None, description="Najwyższa klasa Lden na działce, np. „65–69 dB”; null — brak trafienia albo nie sprawdzono.")
    strongest_lnight_class: str | None = None
    entries_count: int | None = Field(default=None, ge=0, description="Liczba trafień klasy hałasu; null — nie sprawdzono (nie 0).")
    map_year: int | None = None


class AirQualityBlock(_BlockBase):
    """Jakość powietrza odnotowana z klasy ``air_quality`` (najbliższa stacja GIOŚ; indeks to stan z chwili odczytu, nie średnia roczna)."""

    reference: Literal["additional_constraints.air_quality"] = "additional_constraints.air_quality"
    nearest_station: str | None = None
    nearest_station_distance_km: float | None = Field(default=None, ge=0.0)
    index_category: str | None = None
    stations_in_radius: int | None = Field(default=None, ge=0)
    annual_model_available: Literal[False] = Field(
        default=False,
        description="Roczny model stężeń GIOŚ (PM10, PM2.5, NO2, BaP) ma potwierdzony kontrakt, ale nie jest zaimportowany (ADR-072) — wartość roczna nie jest podawana.",
    )


class AsbestosItem(BaseModel):
    item_id: str
    kind: Literal["parcel_location", "building"]
    layer: str = Field(description="Nazwa warstwy WFS Bazy Azbestowej.")
    parcel_id: str | None = Field(default=None, description="Identyfikator działki ze źródła (nr_dzialki).")
    urgency_degree: int | None = Field(default=None, ge=1, description="Stopień pilności usunięcia ze źródła; null — źródło nie podało.")
    urgency_label: str | None = Field(default=None, description="Opis stopnia pilności ze źródła (bez własnej klasyfikacji).")
    planned_removal_year: int | None = None
    removal_year: int | None = Field(default=None, description="Rok unieszkodliwienia wyrobu ze źródła; null — nie podano (nie „nigdy”).")
    relation: Literal["on_parcel", "nearby"]
    distance_m: float | None = Field(default=None, ge=1.0, description="Poza działką: odległość od obrysu działki zaokrąglona do 1 m (nigdy 0); na działce null.")
    overlap_sqm: float | None = Field(default=None, gt=0.0, description="Pole wspólne obrysu wpisu z działką [m²] (obrysy są kadastralne); null poza działką.")
    geometry_geojson: dict[str, Any] | None = None


class AsbestosSummary(BaseModel):
    count: int = Field(ge=0)
    counts_by_kind: dict[str, int]
    on_parcel_count: int = Field(ge=0)
    nearest_distance_m: float | None = Field(default=None, ge=1.0)
    most_urgent_degree: int | None = Field(default=None, ge=1)


class AsbestosBlock(_BlockBase):
    radius_m: float | None = Field(default=None, gt=0.0)
    commune_teryt6: str | None = None
    commune_records: int | None = Field(default=None, ge=0, description="Liczba działek gminy w Bazie Azbestowej; null — nie sprawdzono (nie 0).")
    layers_failed: list[str] = Field(default_factory=list)
    summary: AsbestosSummary | None = None
    items: list[AsbestosItem] = Field(default_factory=list)
    items_truncated: bool = False


class ContractRequiredBlock(_BlockBase):
    """Stała podsekcja bez potwierdzonego kontraktu — zawsze ``no_coverage`` (nigdy „brak zagrożenia”)."""


class NuisancesResult(BaseModel):
    schema_version: str = NUISANCES_SCHEMA_VERSION
    status: BdotContextStatus = Field(description=_STATUS_DESCRIPTION)
    reason_code: str | None = None
    distance_reference: str = Field(default=DISTANCE_REFERENCE)
    distance_rounding_m: float = Field(default=DISTANCE_ROUNDING_STEP_M)
    noise: NoiseBlock | None = None
    air_quality: AirQualityBlock | None = None
    asbestos: AsbestosBlock | None = None
    nuisance_objects: ContractRequiredBlock | None = None
    subsidence: ContractRequiredBlock | None = None
    water_stagnation: ContractRequiredBlock | None = None
    not_covered: list[str] = Field(
        default_factory=lambda: list(NOT_COVERED),
        description="Klucze zagadnień, których sekcja NIE obejmuje (etykiety w shared/labels.pl.json, grupa nuisances_not_covered).",
    )
    interpretation_note: str = Field(default=NUISANCES_DISCLAIMER)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        if self.asbestos is not None:
            if self.asbestos.status == "available" and not self.asbestos.items:
                raise ValueError("Podsekcja azbestu available wymaga co najmniej jednego wpisu.")
            if self.asbestos.status != "available" and self.asbestos.items:
                raise ValueError("Bez statusu available lista wpisów azbestu musi być pusta.")
        for fixed in (self.nuisance_objects, self.subsidence, self.water_stagnation):
            if fixed is not None and fixed.status == "available":
                raise ValueError("Podsekcje contract_required nie mają źródła — status available jest niedozwolony.")
        for block in (self.noise, self.air_quality, self.asbestos, self.nuisance_objects, self.subsidence, self.water_stagnation):
            if block is not None and block.status not in {"available", "no_match", "unknown"} and block.reason_code is None:
                raise ValueError("Podsekcja bez wyniku wymaga reason_code.")
        if self.status not in {"available", "unknown"} and self.reason_code is None:
            raise ValueError("Status inny niż available wymaga reason_code.")
        return self


__all__ = [
    "AirQualityBlock", "AsbestosBlock", "AsbestosItem", "AsbestosSummary", "ContractRequiredBlock", "NoiseBlock", "NuisancesResult",
    "NUISANCES_SCHEMA_VERSION",
]
