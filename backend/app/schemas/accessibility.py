"""Wersjonowany kontrakt dostępności (BK-803): izochrony po sieci i trasy do punktów usług, osobno pieszo i samochodem.

``null`` oznacza brak wartości — brak połączenia ma ``reachable=false`` i ``duration_s=null`` (nigdy 0). Dostawcą jest
BDOT10k (sieć dróg i funkcje budynków); bez aktywnego wydania w otoczeniu punktu startu sekcja ma status ``no_coverage``, a bez
potwierdzonego źródła — ``unavailable`` z kodem ``ACCESSIBILITY_CONTRACT_NOT_CONFIRMED`` i ``contract_status=research``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.accessibility import ACCESSIBILITY_INTERPRETATION_NOTE
from app.schemas.source import SourceMetadata

# 1.0 (BK-803): sekcja ``accessibility`` — izochrony 5/10/15 min i trasy do punktów usług, z wersją silnika, sieci i profilu.
# 1.1: dostawca BDOT10k (sieć dróg i punkty usług z funkcji budynków): ``kind`` punktu, progi obciętych izochron (``truncated_minutes``).
ACCESSIBILITY_RESULT_SCHEMA_VERSION = "1.1"
AccessibilityStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]


class SnapInfo(BaseModel):
    node_id: str
    distance_m: float = Field(ge=0)
    longitude: float
    latitude: float


class IsochroneInfo(BaseModel):
    minutes: int = Field(gt=0)
    area_sqm: float = Field(ge=0)
    reachable_nodes: int = Field(ge=0)
    geometry_geojson: dict[str, Any] = Field(description="MultiPolygon EPSG:4326 (obszar osiągalny po sieci, nie okrąg).")


class PoiRouteInfo(BaseModel):
    poi_id: str
    category: str
    name: str | None = None
    kind: str | None = Field(default=None, description="Podtyp ze źródła (np. „przedszkole”); BDOT10k nie niesie nazw placówek.")
    straight_line_m: float = Field(ge=0, description="Odległość w linii prostej [m] — osobna od czasu trasy.")
    duration_s: float | None = Field(default=None, ge=0, description="Czas trasy [s]; null — brak połączenia (nigdy 0).")
    distance_m: float | None = Field(default=None, ge=0, description="Długość trasy po sieci [m]; null — brak połączenia.")
    reachable: bool
    reason_code: str | None = None
    geometry_geojson: dict[str, Any] | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.reachable != (self.duration_s is not None and self.distance_m is not None):
            raise ValueError("reachable wymaga czasu i długości trasy; brak połączenia nie ma czasu ani długości.")
        return self


class ModeInfo(BaseModel):
    mode: Literal["walk", "car"]
    label: str
    snap: SnapInfo | None = None
    isochrones: list[IsochroneInfo] = Field(default_factory=list)
    poi_routes: list[PoiRouteInfo] = Field(default_factory=list)
    reason_code: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    truncated_minutes: list[int] = Field(default_factory=list, description="Progi, których izochrona sięga granicy pobranej sieci (zaniżona).")


class AccessibilityResult(BaseModel):
    schema_version: str = ACCESSIBILITY_RESULT_SCHEMA_VERSION
    status: AccessibilityStatus
    reason_code: str | None = None
    contract_status: Literal["research", "confirmed"] = "research"
    research_report: str = "docs/data_sources/accessibility_research.md"
    engine_version: str | None = None
    network_version: str | None = None
    profile_version: str | None = None
    poi_version: str | None = None
    computed_at: datetime | None = None
    origin_longitude: float | None = None
    origin_latitude: float | None = None
    thresholds_min: list[int] = Field(default_factory=lambda: [5, 10, 15])
    modes: list[ModeInfo] = Field(default_factory=list)
    source: SourceMetadata | None = None
    interpretation_note: str = ACCESSIBILITY_INTERPRETATION_NOTE
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.status == "available" and not any(item.snap is not None for item in self.modes):
            raise ValueError("Wynik available wymaga co najmniej jednego trybu z przyciągniętym punktem startu.")
        if self.status != "available" and any(item.isochrones or item.poi_routes for item in self.modes):
            raise ValueError("Izochrony i trasy mogą występować tylko przy statusie available.")
        if self.status != "available" and not self.reason_code:
            raise ValueError("Brak wyniku wymaga reason_code.")
        if self.status == "available" and not (self.engine_version and self.network_version and self.profile_version):
            raise ValueError("Wynik wymaga wersji silnika, sieci i profilu.")
        return self
