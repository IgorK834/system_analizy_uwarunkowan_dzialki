"""Wspólny model pomiaru odległości do obiektów środowiskowych.

Model jest niezależny od HTTP, Pydantic i warstwy prezentacji. Adaptery ISOK
i GDOŚ zwracają te same trzy rozłączne wyniki wyszukiwania w EPSG:2180:
przecięcie, najbliższy obiekt w promieniu albo potwierdzony brak obiektu w
ograniczonym promieniu. Brak obiektu w promieniu nie jest brakiem ograniczenia
poza tym promieniem.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from shapely.geometry.base import BaseGeometry

ProximityStatus = Literal["intersection", "near", "none_within_radius"]

# Odległość mniejsza niż 1 mm to styk, nie bliskość: tyle wynosi rozdzielczość publikowanej odległości (3 miejsca
# po przecinku), a różnice rzędu 1e-10 m to szum zmiennoprzecinkowy przekształceń współrzędnych. Styk jest
# przecięciem (``intersection``) z ``touches_boundary``, polem 0 i odległością 0; ``near`` ma zawsze odległość >= 1 mm.
CONTACT_TOLERANCE_M: Final[float] = 1e-3

# Odległość dodatnia, której zapis z jednym miejscem po przecinku dałby „0,0 m”.
_SHORTEST_PRINTED_DISTANCE_M: Final[float] = 0.05
BELOW_PRINTED_DISTANCE_TEXT: Final[str] = "mniej niż 0,1 m"


def is_below_printed_distance(distance_m: float) -> bool:
    return 0.0 < distance_m < _SHORTEST_PRINTED_DISTANCE_M


def contact_geometry(parcel: BaseGeometry, zone: BaseGeometry) -> BaseGeometry:
    """Fragment obiektu stykającego się z działką mimo szczeliny poniżej tolerancji (dokładne przecięcie jest puste)."""
    outline = zone.boundary if zone.area > 0 else zone
    return outline.intersection(parcel.buffer(2 * CONTACT_TOLERANCE_M))


@dataclass(frozen=True)
class EnvironmentalProximity:
    """Najbliższy wynik jednej klasy/warstwy, zmierzony w EPSG:2180."""

    category: str
    label: str
    layer_name: str
    status: ProximityStatus
    search_radius_m: float
    distance_m: float | None = None
    feature_id: str | None = None
    name: str | None = None
    probability_class: str | None = None
    return_period_years: int | None = None
    informational_only: bool = False
