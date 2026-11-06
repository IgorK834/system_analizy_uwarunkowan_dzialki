"""Wersjonowany kontrakt nieosobowych danych ewidencyjnych (EGiB) działki (AU-212).

Kontrakt celowo nie ma pól na właścicieli, władających, grupę rejestrową ani księgi wieczyste. Test własności po schemacie
(``tests/test_no_personal_data.py``) pilnuje, by takie pole nie pojawiło się w żadnym modelu odpowiedzi. ``null`` oznacza
brak wartości (nie ustalono), nigdy zero.
"""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.egib import (
    EGIB_INTERPRETATION_NOTE,
    EGIB_PERSONAL_DATA_POLICY,
)
from app.schemas.source import SourceMetadata

# 1.0 (AU-212, Task 23.12): sekcja ``egib`` — powierzchnia urzędowa, użytki i klasy gleby działek z powiatowych usług WFS.
EGIB_RESULT_SCHEMA_VERSION = "1.0"

EgibStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]


class EgibLandUse(BaseModel):
    """Człon klasoużytków: oryginał ze źródła oraz kod użytku i klasa gleby, o ile pasują do słownika EGiB."""

    raw: str = Field(description="Człon dokładnie jak w źródle (po zwinięciu białych znaków).")
    use_code: str | None = Field(default=None, description="Kod użytku gruntowego (OFU/OZU) ze słownika EGiB.")
    soil_class: str | None = Field(default=None, description="Klasa bonitacyjna gleby (OZK) ze słownika EGiB.")
    recognized: bool = Field(description="Czy człon pasuje do słownika; nierozpoznany wymaga weryfikacji.")


class EgibParcelRecord(BaseModel):
    parcel_identifier: str
    status: EgibStatus
    reason_code: str | None = None
    official_area_sqm: float | None = Field(
        default=None, ge=0.0, description="Powierzchnia urzędowa w m²; null, gdy źródło jej nie podało albo jednostka nieustalona."
    )
    official_area_raw: str | None = Field(default=None, description="Wartość pola powierzchni dokładnie jak w źródle.")
    area_unit: Literal["m2", "ha"] | None = Field(
        default=None, description="Jednostka pola powierzchni potwierdzona w katalogu źródeł."
    )
    geometric_area_sqm: float | None = Field(default=None, ge=0.0, description="Pole geometrii ULDK (EPSG:2180), dla porównania.")
    area_difference_sqm: float | None = Field(
        default=None, description="Pole geometrii minus powierzchnia urzędowa [m²]; null bez powierzchni urzędowej."
    )
    land_use_raw: str | None = Field(default=None, description="Klasoużytki dokładnie jak w źródle.")
    land_use: list[EgibLandUse] = Field(default_factory=list)
    updated_at_raw: str | None = Field(default=None, description="Data rekordu w źródle (atrybut DATA) w oryginalnym zapisie.")

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.status != "available" and (self.official_area_sqm is not None or self.land_use):
            raise ValueError("Wartości ewidencyjne mogą występować tylko przy statusie available.")
        if self.status in {"unavailable", "unknown", "no_coverage"} and not self.reason_code:
            raise ValueError("Brak danych wymaga reason_code.")
        return self


class EgibResult(BaseModel):
    schema_version: str = EGIB_RESULT_SCHEMA_VERSION
    status: EgibStatus
    reason_code: str | None = None
    parcels: list[EgibParcelRecord] = Field(default_factory=list)
    source: SourceMetadata | None = None
    personal_data_policy: str = EGIB_PERSONAL_DATA_POLICY
    interpretation_note: str = EGIB_INTERPRETATION_NOTE
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.status == "available" and not any(item.status == "available" for item in self.parcels):
            raise ValueError("Wynik available wymaga co najmniej jednej działki z danymi.")
        if self.status != "unknown" and self.source is None:
            raise ValueError("Sekcja wymaga provenance źródła.")
        if self.status not in {"available", "no_match"} and not self.reason_code:
            raise ValueError("Brak wyniku wymaga reason_code.")
        return self
