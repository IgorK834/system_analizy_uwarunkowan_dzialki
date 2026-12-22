"""Kontrakt sekcji ``geology``: warunki budowlane i obiekty hydrogeologiczne z PIG-PIB (#320, AU-214).

Statusy rozłączne ``available | no_match | no_coverage | unavailable | unknown`` (ADR-050). Brak poligonu mapy to brak pokrycia
(nie „dobre warunki”), brak obiektu w promieniu nie dowodzi braku wody, ``null`` nie jest zerem (odległość 0 oznacza punkt na działce
albo na jej granicy), a błąd źródła nigdy nie staje się „brakiem”. Kontrakt nie zawiera głębokości zwierciadła wody, profilu
litologicznego ani oceny geotechnicznej — źródła ich nie publikują; ``not_covered`` wylicza to jawnie.
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.geology import CONDITIONS_SCALE, DISTANCE_REFERENCE, GEOLOGY_DISCLAIMER, NOT_COVERED
from app.schemas.bdot_context import BdotContextStatus
from app.schemas.source import SourceMetadata

GEOLOGY_RESULT_SCHEMA_VERSION = "1.0"

_STATUS_DESCRIPTION = (
    "available — jest co najmniej jeden fakt (wydzielenie warunków budowlanych pod działką albo obiekt hydrogeologiczny/otwór w "
    "promieniu); no_match — zarezerwowany; no_coverage — działka poza wydzieleniami mapy 1:300 000 i brak obiektów w promieniu (to "
    "NIE „dobre warunki”); unavailable — błąd usługi, zmiana kontraktu albo odpowiedź obcięta; unknown — zapis sprzed tej sekcji."
)


class GeologyConditionItem(BaseModel):
    item_id: str = Field(description="Identyfikator wydzielenia w usłudze (OBJECTID).")
    series: str | None = Field(default=None, description="Numer serii/wydzielenia w legendzie arkusza (pole SERIA).")
    area_description: str | None = Field(default=None, description="Opis obszaru (grunty, morfologia) ze źródła.")
    conditions: str | None = Field(default=None, description="Opis warunków budowlanych ze źródła (tekst bez klasyfikacji własnej).")
    study: str | None = None
    scale: str | None = Field(default=None, description="Skala opracowania ze źródła, np. 1:300 000.")
    sheet_number: str | None = None
    sheet_name: str | None = None
    year: int | None = Field(default=None, description="Rok opracowania arkusza.")
    overlap_area_sqm: float = Field(ge=0.0, description="Pole przecięcia wydzielenia z działką, m² (EPSG:2180).")
    overlap_pct: float = Field(ge=0.0, le=100.0001, description="Udział przecięcia w powierzchni działki, %.")
    geometry_geojson: dict[str, Any] | None = Field(default=None, description="Wydzielenie przycięte do działki, GeoJSON Feature (EPSG:4326).")


class GeologyConditionsBlock(BaseModel):
    status: Literal["available", "no_coverage", "unavailable"]
    reason_code: str | None = None
    scale: str = Field(default=CONDITIONS_SCALE)
    covered_pct: float | None = Field(default=None, ge=0.0, le=100.0001, description="Udział działki objęty wydzieleniami; null gdy nie sprawdzono.")
    items: list[GeologyConditionItem] = Field(default_factory=list)


class GeologyObjectItem(BaseModel):
    item_id: str
    kind: Literal["hydro_object", "borehole"]
    name: str | None = None
    depth_m: float | None = Field(default=None, ge=0.0, description="Głębokość obiektu/otworu, m (nie głębokość zwierciadła wody).")
    elevation_m: float | None = Field(default=None, description="Rzędna terenu, m n.p.m.")
    purpose: str | None = Field(default=None, description="Przeznaczenie obiektu (CBDH) albo cel wiercenia (CBDG).")
    object_type: str | None = None
    stratigraphy: str | None = Field(default=None, description="Stratygrafia na dnie (CBDH) albo stratygrafia otworu (CBDG).")
    year: str | None = None
    location_basis: str | None = Field(default=None, description="Sposób/podstawa ustalenia współrzędnych.")
    location_verification: str | None = None
    liquidated: bool | None = Field(default=None, description="Czy obiekt zlikwidowano (tylko CBDH); null — brak informacji.")
    distance_m: float = Field(ge=0.0, description="Odległość od obrysu działki do punktu, m (0 — wewnątrz/na granicy).")
    geometry_geojson: dict[str, Any] | None = Field(default=None, description="Punkt jako GeoJSON Feature (EPSG:4326); do mapy.")


class GeologyObjectsSummary(BaseModel):
    hydro_count: int = Field(ge=0)
    borehole_count: int = Field(ge=0)
    nearest_hydro_distance_m: float | None = Field(default=None, ge=0.0)
    nearest_borehole_distance_m: float | None = Field(default=None, ge=0.0)
    deepest_m: float | None = Field(default=None, ge=0.0)
    liquidated_count: int = Field(ge=0)


class GeologyObjectsBlock(BaseModel):
    status: Literal["available", "no_match", "unavailable"]
    reason_code: str | None = None
    summary: GeologyObjectsSummary | None = None
    items: list[GeologyObjectItem] = Field(default_factory=list)
    items_truncated: bool = False


class GeologyResult(BaseModel):
    schema_version: str = GEOLOGY_RESULT_SCHEMA_VERSION
    status: BdotContextStatus = Field(description=_STATUS_DESCRIPTION)
    reason_code: str | None = None
    distance_reference: str = Field(default=DISTANCE_REFERENCE)
    radius_m: float | None = Field(default=None, gt=0.0)
    candidate_limit: int | None = Field(default=None, ge=1)
    conditions: GeologyConditionsBlock | None = None
    objects: GeologyObjectsBlock | None = None
    not_covered: list[str] = Field(
        default_factory=lambda: list(NOT_COVERED),
        description="Klucze zagadnień, których sekcja NIE obejmuje (etykiety w shared/labels.pl.json, grupa geology_not_covered).",
    )
    interpretation_note: str = Field(default=GEOLOGY_DISCLAIMER)
    source: SourceMetadata | None = None
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        has_facts = bool(self.conditions and self.conditions.items) or bool(self.objects and self.objects.items)
        if self.status == "available" and not has_facts:
            raise ValueError("Wynik available wymaga co najmniej jednego wydzielenia albo obiektu.")
        if self.status != "available" and has_facts:
            raise ValueError("Bez statusu available listy muszą być puste — brak danych to nie brak warunków.")
        if self.objects is not None:
            if self.objects.status == "unavailable" and (self.objects.summary is not None or self.objects.items):
                raise ValueError("Bez sprawdzonych obiektów zestawienie musi być null — brak danych to nie zero obiektów.")
            if self.objects.status == "available" and not self.objects.items:
                raise ValueError("Część obiektów available wymaga co najmniej jednego obiektu.")
            if self.objects.status == "no_match" and self.objects.items:
                raise ValueError("Część obiektów no_match nie może mieć obiektów.")
        if self.conditions is not None:
            if self.conditions.status == "available" and not self.conditions.items:
                raise ValueError("Część warunków available wymaga co najmniej jednego wydzielenia.")
            if self.conditions.status != "available" and self.conditions.items:
                raise ValueError("Bez pokrycia mapą lista wydzieleń musi być pusta.")
        for block in (self.conditions, self.objects):
            if block is not None and block.status == "unavailable" and block.reason_code is None:
                raise ValueError("Część niedostępna wymaga reason_code.")
        if self.status != "unknown" and self.source is None:
            raise ValueError("Wynik sekcji geologii musi zachować provenance źródła.")
        if self.status not in {"available", "unknown"} and self.reason_code is None:
            raise ValueError("Status inny niż available wymaga reason_code.")
        return self
