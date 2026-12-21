"""Kontrakt sekcji ``heritage``: zabytki i ochrona archeologiczna z usług NID (#314, Task 23.8, ADR-063).

Statusy rozłączne ``available | no_match | no_coverage | unavailable | unknown`` (ADR-050). Brak danych nie jest brakiem
ochrony, ``null`` nie jest zerem (odległość 0 oznacza przecięcie albo styk, ``null`` — brak geometrii w źródle), a błąd usługi
nigdy nie staje się „brakiem zabytków”. Rejestr zabytków nieruchomych i archeologicznych jest dostępny tylko jako WMS bez
geometrii, więc jego sprawdzenie to próbkowanie punktów działki: trafienie jest faktem, brak trafienia nie dowodzi braku obiektu
(``no_match`` zawsze niesie ``reason_code = REGISTER_WMS_POINT_PROBE_ONLY``).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.heritage import DISTANCE_REFERENCE, HERITAGE_DISCLAIMER, PROBE_NOTE
from app.schemas.source import SourceMetadata

HERITAGE_RESULT_SCHEMA_VERSION = "1.0"

HeritageStatusValue = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]
HeritageRegisterValue = Literal["monuments_of_history", "world_heritage", "immovable_register", "archaeological_register"]
HeritageRelationValue = Literal["intersects", "touches", "disjoint", "point_probe"]
HeritageMethodValue = Literal["wfs_geometry", "wms_point_probe"]

_STATUS_DESCRIPTION = (
    "available — w promieniu wyszukiwania (WFS) albo pod punktami działki (WMS) jest obiekt rejestru NID; no_match — nic nie "
    "znaleziono w sprawdzonych rejestrach (nie dowodzi braku ochrony: rejestr nieruchomych i archeologicznych sprawdzono tylko "
    "punktowo); no_coverage — nieużywany (usługi obejmują cały kraj); unavailable — przynajmniej jeden rejestr nie został "
    "sprawdzony i nie ma obiektów z pozostałych; unknown — zapis sprzed tej sekcji."
)


class HeritageObject(BaseModel):
    """Obiekt rejestru NID: fakty ze źródła i — dla rejestrów z geometrią — pomiar względem działki w EPSG:2180."""

    register_id: HeritageRegisterValue
    feature_id: str = Field(description="Identyfikator INSPIRE obiektu w rejestrze NID.")
    name: str | None = Field(default=None, description="Nazwa obiektu (SITENAME).")
    protection_class: str | None = Field(default=None, description="Klasyfikacja ochrony ze źródła (cultural, archaeological, landscape).")
    record_kind: str | None = Field(default=None, description="Rodzaj obiektu wg słownika INSPIRE (NATIONALMONUMENTSRECORD).")
    legal_foundation_date: date | None = Field(default=None, description="Data aktu wpisu do rejestru, jeżeli źródło ją podaje.")
    legal_foundation_document: str | None = Field(default=None, description="Dokument wpisu ze źródła (numer decyzji albo adres opisu).")
    percentage_under_designation: float | None = Field(default=None, ge=0.0, le=100.0)
    relation: HeritageRelationValue = Field(
        description="intersects/touches/disjoint — z geometrii (WFS); point_probe — obiekt znaleziony pod punktem działki (WMS)."
    )
    distance_m: float | None = Field(
        default=None, ge=0.0, description="Odległość od poligonu działki do obiektu, m (0 — przecina/dotyka); null — brak geometrii (WMS)."
    )
    overlap_share: float | None = Field(
        default=None, ge=0.0, le=1.0, description="Udział powierzchni działki objęty obiektem powierzchniowym; null — nie dotyczy."
    )
    method: HeritageMethodValue
    geometry_geojson: dict[str, Any] | None = Field(
        default=None, description="Geometria obiektu przycięta do promienia wyszukiwania jako GeoJSON Feature (EPSG:4326); null dla WMS."
    )


class HeritageRegisterCheckResult(BaseModel):
    """Wynik sprawdzenia jednego rejestru — także nieudanego (to nie jest „brak obiektów”)."""

    register_id: HeritageRegisterValue
    method: HeritageMethodValue
    status: Literal["checked", "unavailable"]
    reason_code: str | None = None
    objects_in_source: int | None = Field(default=None, ge=0, description="Liczba obiektów w pobranej warstwie (WFS).")
    points_probed: int | None = Field(default=None, ge=0, description="Liczba punktów działki sprawdzonych w usłudze WMS.")


class HeritageSummaryResult(BaseModel):
    count: int = Field(ge=0)
    in_contact_count: int = Field(ge=0, description="Obiekty przecinające, stykające się lub znalezione pod punktem działki.")
    monuments_of_history_count: int = Field(ge=0)
    world_heritage_count: int = Field(ge=0)
    immovable_register_count: int = Field(ge=0)
    archaeological_register_count: int = Field(ge=0)
    nearest_distance_m: float | None = Field(default=None, ge=0.0, description="Najmniejsza odległość z geometrii; null — brak obiektów z geometrią.")


class HeritageResult(BaseModel):
    """Zabytki i ochrona archeologiczna w otoczeniu działki (rejestry NID)."""

    schema_version: str = HERITAGE_RESULT_SCHEMA_VERSION
    status: HeritageStatusValue = Field(description=_STATUS_DESCRIPTION)
    reason_code: str | None = Field(default=None, description="Kod przyczyny: powód statusu innego niż available albo ograniczenie wyniku.")
    distance_reference: str = Field(default=DISTANCE_REFERENCE, description="Co jest mierzone: od poligonu działki do geometrii obiektu.")
    radius_m: float | None = Field(default=None, gt=0.0, description="Promień wyszukiwania od obrysu działki dla rejestrów z geometrią, m.")
    summary: HeritageSummaryResult | None = None
    objects: list[HeritageObject] = Field(default_factory=list)
    objects_truncated: bool = False
    registers: list[HeritageRegisterCheckResult] = Field(default_factory=list)
    interpretation_note: str = Field(default=HERITAGE_DISCLAIMER, description="Obowiązkowa uwaga interpretacyjna — ta sama w API, UI, PDF i pakiecie audytowym.")
    probe_note: str = Field(default=PROBE_NOTE, description="Zastrzeżenie do rejestrów sprawdzanych tylko próbkowaniem punktów (WMS).")
    source: SourceMetadata | None = Field(default=None, description="Provenance usługi WFS (Pomniki Historii, Światowe Dziedzictwo); null tylko dla unknown.")
    probe_source: SourceMetadata | None = Field(default=None, description="Provenance usługi WMS (rejestr nieruchomych i archeologicznych).")
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        if self.status == "available":
            if self.summary is None or not self.objects:
                raise ValueError("Wynik available wymaga co najmniej jednego obiektu i zestawienia.")
        elif self.objects:
            raise ValueError("Bez ustalonych obiektów lista musi być pusta — brak danych to nie brak ochrony.")
        if self.status not in {"available", "no_match"} and self.summary is not None:
            raise ValueError("Bez sprawdzonego obszaru zestawienie musi być null — brak danych to nie zero obiektów.")
        if self.status != "unknown" and self.source is None:
            raise ValueError("Wynik sekcji zabytków musi zachować provenance źródła.")
        if self.status not in {"available", "unknown"} and self.reason_code is None:
            raise ValueError("Status inny niż available wymaga reason_code.")
        if self.status == "no_match" and self.reason_code is None:
            raise ValueError("no_match wymaga reason_code opisującego ograniczenie sprawdzenia.")
        return self
