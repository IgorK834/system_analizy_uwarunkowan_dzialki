"""Czysta domena kontekstu linii energetycznych działki (#391, Task 24.14).

Model opisuje wyłącznie **fakty geometryczne** w EPSG:2180: odległość poligonu działki od osi linii elektroenergetycznej
BDOT10k (OT_SULN_L) i relację ``intersects``/``touches``/``disjoint``. BDOT10k podaje tylko klasę napięcia
(średnie/wysokie/najwyższe), nie napięcie znamionowe, i nie rozróżnia linii napowietrznej od kablowej — dlatego żaden wynik
tego modułu nie jest oceną strefy ochronnej, ograniczeń zabudowy ani uzgodnień z operatorem sieci.

Orientacyjny pas ochronny to wyłącznie czytelna wskazówka: półszerokość pasa dla klasy napięcia (od osi linii) z tabeli
poniżej i test „odległość od działki ≤ półszerokość”. Wartości są przybliżeniem do potwierdzenia przez właściciela produktu
i nie zastępują uzgodnień z operatorem sieci.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

from app.modules.analysis.domain.roads import RoadRelation as LineRelation
from app.modules.analysis.domain.roads import classify_relation

# Statusy rozłączne jak w pozostałych sekcjach BDOT10k: ``no_match`` to pusty OGRANICZONY promień — nie dowód braku linii;
# ``no_coverage`` — brak wydania albo klasa linii nie została zaimportowana dla powiatu; ``unavailable`` — timeout, błąd bazy.
PowerLineStatus = Literal["available", "no_match", "no_coverage", "unavailable"]
PowerLineVoltageClass = Literal["medium", "high", "extra_high", "unknown"]

POWERLINE_LAYER: Final[str] = "OT_SULN_L"
DISTANCE_REFERENCE: Final[str] = "parcel_polygon_to_power_line_axis"

REASON_SEARCH_RADIUS_EXHAUSTED: Final[str] = "SEARCH_RADIUS_EXHAUSTED"
# Wydanie powiatu nie zawiera klasy OT_SULN_L (paczka bez tej warstwy albo import sprzed jej obsługi).
REASON_CLASS_NOT_IMPORTED: Final[str] = "POWER_LINES_NOT_IMPORTED"

POWER_LINES_DISCLAIMER: Final[str] = (
    "Linie z BDOT10k to oś obiektu o klasie napięcia (bez napięcia znamionowego i bez rozróżnienia linii napowietrznej od "
    "kablowej); dane nie są kompletne. Odległość nie jest oceną stref ochronnych ani ograniczeń zabudowy i nie zastępuje "
    "uzgodnień z operatorem sieci."
)
STRIP_DISCLAIMER: Final[str] = "orientacyjne, nie zastępują uzgodnień z operatorem sieci"

# Klasa napięcia z wartości ``rodzaj`` obiektu OT_SULN_L (kontrakt importu: ``imports.domain.powerlines``).
VOLTAGE_CLASS_BY_KIND: Final[dict[str, PowerLineVoltageClass]] = {
    "linia elektroenergetyczna średniego napięcia": "medium",
    "linia elektroenergetyczna wysokiego napięcia": "high",
    "linia elektroenergetyczna najwyższego napięcia": "extra_high",
}

# Orientacyjna półszerokość pasa od osi linii, m (DECYZJA WŁAŚCICIELA: wartości z typowych wytycznych operatorów; do
# potwierdzenia). Klasa nieznana nie ma pasa (null, nie 0).
INDICATIVE_STRIP_HALF_WIDTH_M: Final[dict[PowerLineVoltageClass, float]] = {
    "medium": 7.5,
    "high": 18.0,
    "extra_high": 32.0,
}

DISTANCE_TIE_TOLERANCE_M: Final[float] = 1e-3


class InvalidPowerLineSearchPlan(ValueError):
    """Plan wyszukiwania ma niedodatni promień albo limit."""


def voltage_class(kind: str | None) -> PowerLineVoltageClass:
    """Klasa napięcia dla ``rodzaj``; wartość spoza kontraktu to ``unknown`` (surowy ``rodzaj`` zostaje w wyniku)."""
    return VOLTAGE_CLASS_BY_KIND.get(kind or "", "unknown")


def strip_half_width_m(klass: PowerLineVoltageClass) -> float | None:
    return INDICATIVE_STRIP_HALF_WIDTH_M.get(klass)


@dataclass(frozen=True)
class PowerLineSearchPlan:
    """Jeden promień wyszukiwania od obrysu działki i limit kandydatów."""

    radius_m: float
    candidate_limit: int = 100

    def __post_init__(self) -> None:
        if self.radius_m <= 0:
            raise InvalidPowerLineSearchPlan("Promień wyszukiwania musi być dodatni.")
        if self.candidate_limit < 1:
            raise InvalidPowerLineSearchPlan("Limit kandydatów musi być dodatni.")


@dataclass(frozen=True)
class PowerLineCandidate:
    """Linia z pomiarem względem działki (EPSG:2180); ``line_wkt`` to oś przycięta do promienia wyszukiwania."""

    line_id: str
    distance_m: float
    intersects: bool
    touches: bool
    kind: str
    existence_category: str | None = None
    line_wkt: str | None = None
    length_in_radius_m: float | None = None
    feature_version: str | None = None

    @property
    def relation(self) -> LineRelation:
        return classify_relation(self.intersects, self.touches)

    @property
    def voltage_class(self) -> PowerLineVoltageClass:
        return voltage_class(self.kind)

    @property
    def strip_half_width_m(self) -> float | None:
        return strip_half_width_m(self.voltage_class)

    @property
    def within_indicative_strip(self) -> bool | None:
        """Czy działka leży w orientacyjnym pasie od osi (``None`` — brak pasa dla nieznanej klasy)."""
        half = self.strip_half_width_m
        return None if half is None else self.distance_m <= half


def sort_candidates(candidates: list[PowerLineCandidate]) -> list[PowerLineCandidate]:
    """Kolejność deterministyczna: odległość (do 1 mm), potem identyfikator."""
    return sorted(candidates, key=lambda item: (round(item.distance_m / DISTANCE_TIE_TOLERANCE_M), item.line_id))


def round_distance(distance_m: float) -> float:
    if distance_m < 0:
        raise ValueError("Odległość nie może być ujemna.")
    return round(distance_m, 2)


@dataclass(frozen=True)
class PowerLineSummary:
    """Zestawienie wylistowanych linii; ``null`` ≠ 0 (brak najbliższej linii to ``None``)."""

    count: int
    by_class: dict[PowerLineVoltageClass, int]
    intersecting_count: int
    within_strip_count: int
    nearest_distance_m: float | None


def summarize(candidates: list[PowerLineCandidate]) -> PowerLineSummary:
    by_class: dict[PowerLineVoltageClass, int] = {"medium": 0, "high": 0, "extra_high": 0, "unknown": 0}
    for item in candidates:
        by_class[item.voltage_class] += 1
    return PowerLineSummary(
        count=len(candidates),
        by_class=by_class,
        intersecting_count=sum(1 for item in candidates if item.distance_m <= 0.0),
        within_strip_count=sum(1 for item in candidates if item.within_indicative_strip),
        nearest_distance_m=round_distance(min(item.distance_m for item in candidates)) if candidates else None,
    )


def iso_version(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None
