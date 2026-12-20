"""Schematy transportowe wyszukiwania działki po gminie, obrębie i numerze oraz po położeniu (#330)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.modules.location.api.schemas import SourceInfo


class UnitItem(BaseModel):
    code: str = Field(description="Kod jednostki ewidencyjnej PRG (przedrostek identyfikatora ULDK), np. 141801_4.")
    name: str
    county_name: str | None = None
    voivodeship_name: str | None = None
    label: str = Field(description="Nazwa z powiatem i województwem do wyświetlenia.")


class UnitSearchResponse(BaseModel):
    query: str
    results: list[UnitItem]
    total_returned: int


class ObrebItem(BaseModel):
    code: str = Field(description="Kod obrębu PRG, np. 141801_4.0701.")
    number: str = Field(description="Numer obrębu (4 cyfry), np. 0701.")
    name: str
    label: str


class ObrebListResponse(BaseModel):
    unit_code: str
    obreby: list[ObrebItem]
    total_returned: int


class UnitIndexStatusResponse(BaseModel):
    ready: bool
    imported_at: str | None = None
    source_version: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    source: SourceInfo


class ParcelByUnitResponse(BaseModel):
    status: Literal["available", "no_match"] = Field(
        description="available: ULDK potwierdził działkę; no_match: ULDK potwierdził brak działki o tym numerze."
    )
    parcel_identifier: str = Field(description="Identyfikator ULDK TERYT_obręb.numer.")
    teryt: str | None = None
    obreb: ObrebItem | None = None
    suggestions: list[str] = Field(
        default_factory=list,
        description="Numery z sąsiedztwa, które ULDK potwierdził jako istniejące (tylko przy no_match).",
    )
    suggestions_complete: bool = Field(
        default=True, description="False, gdy część kandydatów nie została sprawdzona z powodu awarii ULDK."
    )
    unit_index_checked: bool = Field(
        description="False, gdy lokalny rejestr obrębów jest pusty i kod obrębu nie został w nim sprawdzony."
    )
    source: SourceInfo


class LocateRequest(BaseModel):
    lat: float = Field(ge=-90.0, le=90.0, description="Szerokość geograficzna WGS84 z Geolocation API.")
    lon: float = Field(ge=-180.0, le=180.0, description="Długość geograficzna WGS84 z Geolocation API.")
    accuracy_m: float | None = Field(
        default=None, ge=0.0, le=1_000_000.0, description="Deklarowana dokładność położenia w metrach."
    )


class LocateResponse(BaseModel):
    status: Literal["available", "no_match", "no_coverage"]
    parcel_identifier: str | None = None
    teryt: str | None = None
    obreb: ObrebItem | None = None
    accuracy_m: float | None = None
    low_accuracy: bool = Field(
        default=False, description="True, gdy deklarowana dokładność jest gorsza niż typowa szerokość działki."
    )
    source: SourceInfo
