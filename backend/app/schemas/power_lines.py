"""Kontrakt sekcji ``power_lines``: linie energetyczne z lokalnego wydania BDOT10k (OT_SULN_L; #391, Task 24.14).

Statusy rozłączne ``available | no_match | no_coverage | unavailable | unknown`` jak w sekcjach drogi i zabudowy. Brak danych
nie jest brakiem linii, ``null`` nie jest zerem (odległość 0 oznacza linię przecinającą lub stykającą się z działką), a błąd
źródła nigdy nie staje się „brakiem”. W kontrakcie nie ma pola oceny stref ochronnych ani ograniczeń zabudowy — jest tylko
orientacyjna półszerokość pasa dla klasy napięcia z jawnym zastrzeżeniem.
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.analysis.domain.powerlines import (
    DISTANCE_REFERENCE,
    POWER_LINES_DISCLAIMER,
    STRIP_DISCLAIMER,
    SUBSTATION_DISCLAIMER,
    SUBSTATION_DISTANCE_REFERENCE,
    SUBSTATION_TOLERANCE_M,
)
from app.schemas.bdot_context import RELEASES_DESCRIPTION, BdotContextStatus, BdotReleaseInfo
from app.schemas.source import SourceMetadata

# 1.1 (#313): ``nearest_substation`` (najbliższa podstacja BDOT10k, odległość zaokrąglona do 10 m, tolerancja ±10 m).
POWER_LINES_RESULT_SCHEMA_VERSION = "1.2"

_STATUS_DESCRIPTION = (
    "available — w promieniu wyszukiwania jest istniejąca linia z lokalnego wydania BDOT10k; no_match — nic nie "
    "znaleziono w ograniczonym promieniu (nie dowodzi braku linii); no_coverage — działka poza zasięgiem zaimportowanych "
    "powiatów albo wydanie bez klasy linii (to NIE jest brak linii); unavailable — timeout lub błąd zapytania; "
    "unknown — zapis sprzed tej sekcji."
)

PowerLineVoltageClassValue = Literal["medium", "high", "extra_high", "unknown"]


class PowerLineItem(BaseModel):
    """Linia w tabeli i na mapie: fakty geometryczne i opis ze źródła (rodzaj/klasa napięcia), bez oceny prawnej."""

    line_id: str = Field(description="lokalnyId obiektu OT_SULN_L.")
    distance_m: float = Field(ge=0.0, description="Odległość od poligonu działki do osi linii, m (0 — przecina/dotyka).")
    relation: Literal["intersects", "touches", "disjoint"]
    voltage_class: PowerLineVoltageClassValue = Field(
        description="Klasa napięcia z pola rodzaj (średnie/wysokie/najwyższe); BDOT10k nie podaje napięcia znamionowego."
    )
    kind: str = Field(description="Surowa wartość pola rodzaj z BDOT10k.")
    existence_category: str | None = Field(default=None, description="Kategoria istnienia ze źródła (uwzględniane tylko eksploatowane).")
    length_in_radius_m: float | None = Field(default=None, ge=0.0, description="Długość osi w promieniu wyszukiwania, m.")
    indicative_strip_half_width_m: float | None = Field(
        default=None,
        gt=0.0,
        description="Orientacyjna półszerokość pasa od osi dla klasy napięcia, m; null — klasa nieznana (nie 0). " + STRIP_DISCLAIMER + ".",
    )
    within_indicative_strip: bool | None = Field(
        default=None,
        description="Czy działka leży w orientacyjnym pasie od osi (odległość ≤ półszerokość); null — brak pasa dla klasy.",
    )
    feature_version: str | None = Field(default=None, description="Wersja obiektu w źródle (ISO 8601, UTC).")
    geometry_geojson: dict[str, Any] | None = Field(
        default=None, description="Oś linii przycięta do promienia wyszukiwania jako GeoJSON Feature (EPSG:4326)."
    )


class PowerLinesSummaryResult(BaseModel):
    """Zestawienie wylistowanych linii; najbliższa odległość ``null``, gdy nie ma linii (nie 0)."""

    count: int = Field(ge=0)
    medium_count: int = Field(ge=0)
    high_count: int = Field(ge=0)
    extra_high_count: int = Field(ge=0)
    unknown_class_count: int = Field(ge=0)
    intersecting_count: int = Field(ge=0, description="Linie przecinające lub stykające się z działką (odległość 0).")
    within_indicative_strip_count: int = Field(ge=0, description="Linie, których orientacyjny pas obejmuje działkę.")
    nearest_distance_m: float | None = Field(default=None, ge=0.0)


class NearestSubstationResult(BaseModel):
    """Najbliższa podstacja elektroenergetyczna z BDOT10k (``OT_KUPG_A``/``OT_KUPG_P``): dane topograficzne, nie ewidencyjne.

    Odległość jest zaokrąglona do 10 m i ma jawną tolerancję ±10 m; kontrakt nie ma pól powierzchni ani udziałów.
    ``null`` ≠ 0: odległość 0 znaczy, że działka przecina podstację albo leży w granicach tolerancji od niej.
    """

    status: BdotContextStatus = Field(description=_STATUS_DESCRIPTION)
    reason_code: str | None = Field(default=None, description="Kod przyczyny statusu innego niż available.")
    distance_reference: str = Field(default=SUBSTATION_DISTANCE_REFERENCE)
    radius_m: float | None = Field(default=None, gt=0.0, description="Promień szukania podstacji od obrysu działki, m.")
    distance_m: float | None = Field(default=None, ge=0.0, description="Odległość zaokrąglona do 10 m; null — nie ustalono (nie 0).")
    tolerance_m: float = Field(default=SUBSTATION_TOLERANCE_M, description="Tolerancja położenia danych topograficznych, ±m.")
    geometry_kind: Literal["area", "point"] | None = Field(default=None, description="Obiekt w źródle: poligon albo punkt.")
    feature_id: str | None = Field(default=None, description="lokalnyId obiektu OT_KUPG_A/OT_KUPG_P.")
    search_area_within_coverage: bool | None = Field(
        default=None, description="Czy promień leży w całości w zasięgu wydania; false — bliższa podstacja mogła zostać nieuwzględniona."
    )
    interpretation_note: str = Field(default=SUBSTATION_DISCLAIMER)
    releases: list[BdotReleaseInfo] = Field(default_factory=list, description=RELEASES_DESCRIPTION)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        if self.status == "available":
            if self.distance_m is None or self.feature_id is None or self.geometry_kind is None:
                raise ValueError("Wynik available wymaga odległości, identyfikatora i rodzaju geometrii podstacji.")
        elif self.distance_m is not None or self.feature_id is not None:
            raise ValueError("Bez ustalonej podstacji odległość i identyfikator muszą być null — brak danych to nie 0 m.")
        if self.status not in {"available", "unknown"} and self.reason_code is None:
            raise ValueError("Status inny niż available wymaga reason_code.")
        return self


class PowerLinesResult(BaseModel):
    """Linie energetyczne w otoczeniu działki z lokalnego wydania BDOT10k."""

    schema_version: str = POWER_LINES_RESULT_SCHEMA_VERSION
    status: BdotContextStatus = Field(description=_STATUS_DESCRIPTION)
    reason_code: str | None = Field(default=None, description="Kod przyczyny statusu innego niż available.")
    distance_reference: str = Field(
        default=DISTANCE_REFERENCE,
        description="Co jest mierzone: od poligonu działki do osi linii (nie do skrajnego przewodu ani pasa ochronnego).",
    )
    radius_m: float | None = Field(default=None, gt=0.0, description="Promień wyszukiwania od obrysu działki, m.")
    candidate_limit: int | None = Field(default=None, ge=1)
    summary: PowerLinesSummaryResult | None = None
    lines: list[PowerLineItem] = Field(default_factory=list)
    lines_truncated: bool = Field(default=False, description="Linii w promieniu jest więcej niż limit — lista i zestawienie obejmują najbliższe.")
    search_area_within_coverage: bool | None = Field(
        default=None, description="Czy promień leży w całości w zasięgu wydania; false — wynik częściowy."
    )
    release: BdotReleaseInfo | None = None
    releases: list[BdotReleaseInfo] = Field(default_factory=list, description=RELEASES_DESCRIPTION)
    nearest_substation: NearestSubstationResult | None = Field(
        default=None, description="Najbliższa podstacja BDOT10k z własnym statusem; null — zapis sprzed #313 albo sekcja wyłączona."
    )
    interpretation_note: str = Field(
        default=POWER_LINES_DISCLAIMER,
        description="Obowiązkowa uwaga interpretacyjna — ta sama w API, UI, PDF i pakiecie audytowym.",
    )
    strip_disclaimer: str = Field(default=STRIP_DISCLAIMER, description="Zastrzeżenie do orientacyjnych pasów.")
    source: SourceMetadata | None = Field(default=None, description="Provenance zapytania; null tylko dla statusu unknown.")
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        if self.status == "available":
            if self.summary is None or not self.lines:
                raise ValueError("Wynik available wymaga co najmniej jednej linii i zestawienia.")
        elif self.lines:
            raise ValueError("Bez ustalonych linii lista musi być pusta — brak danych to nie brak linii.")
        if self.status not in {"available", "no_match"} and self.summary is not None:
            raise ValueError("Bez sprawdzonego obszaru zestawienie musi być null — brak danych to nie zero linii.")
        if self.status != "unknown" and self.source is None:
            raise ValueError("Wynik sekcji linii energetycznych musi zachować provenance źródła.")
        if self.status not in {"available", "unknown"} and self.reason_code is None:
            raise ValueError("Status inny niż available wymaga reason_code.")
        return self
