"""Czysta domena kontekstu osuwisk i ruchów masowych (#315, AU-209; źródło SOPO10k PIG-PIB).

Model opisuje wyłącznie **fakty geometryczne** w EPSG:2180, ale z dokładnością adekwatną do skali 1:10 000 (ADR-064, decyzja
2026-12-21): obrys działki pochodzi z EGiB (dokładność cm–dm), a SOPO10k to mapa o dokładności graficznej ok. 10 m w terenie,
więc nie raportujemy pola ani udziału przecięcia ani dokładnej relacji/odległości. Relacja jest pasmem tolerancji
(``within_or_near`` / ``outside``), a odległość podawana jest tylko dla stref poza pasmem, zaokrąglona do 10 m. Żaden wynik tego
modułu nie jest oceną stateczności zbocza ani zagrożenia osuwiskowego działki. Brak strefy w promieniu nie dowodzi braku osuwiska.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final, Literal

from shapely.geometry.base import BaseGeometry

SOPO_SOURCE_ID: Final[str] = "sopo_rest"
ROLE_IDENTIFY: Final[str] = "sopo_identify"
ROLE_STAN: Final[str] = "sopo_stan"

LAYER_THREATENED_AREAS: Final[int] = 12
LAYER_ACTIVITY_ZONES: Final[int] = 13

DISTANCE_REFERENCE: Final[str] = "parcel_polygon_to_landslide_zone_boundary"

ActivityClass = Literal["continuous", "periodic", "inactive"]
LandslideKind = Literal["activity_zone", "threatened_area"]
LandslideRelation = Literal["within_or_near", "outside"]

# Tolerancja położenia: 1 mm na mapie 1:10 000 to 10 m w terenie (dokładność graficzna opracowania), a generalizacja
# kartograficzna jej nie zmniejsza. Strefa w odległości <= tolerancji od obrysu działki jest „w zasięgu lub w pasie
# niepewności mapy”; dla stref dalej odległość zaokrąglamy do tego samego kroku, żeby nie sugerować fałszywej precyzji.
POSITIONAL_TOLERANCE_M: Final[float] = 10.0
DISTANCE_ROUNDING_STEP_M: Final[float] = 10.0

# Etykiety klasy aktywności zwracane przez ``identify`` (alias domeny TYP_AKTYWNOSCI_DOM). Nowa, nieznana wartość to zmiana
# kontraktu usługi: sekcja kończy się ``unavailable``, a nie zgadniętą klasą.
ACTIVITY_BY_LABEL: Final[dict[str, ActivityClass]] = {
    "aktywne ciągle": "continuous",
    "aktywne okresowo": "periodic",
    "nieaktywne": "inactive",
}
ACTIVE_CLASSES: Final[frozenset[str]] = frozenset({"continuous", "periodic"})

REASON_NO_FEATURES_IN_RADIUS: Final[str] = "NO_LANDSLIDE_FEATURES_IN_RADIUS"
REASON_COMMUNE_NOT_MAPPED: Final[str] = "SOPO_COMMUNE_NOT_MAPPED"
REASON_COMMUNE_NOT_LISTED: Final[str] = "SOPO_COMMUNE_NOT_LISTED"
REASON_SEARCH_AREA_PARTIAL: Final[str] = "SOPO_SEARCH_AREA_PARTIALLY_MAPPED"
REASON_TRUNCATED: Final[str] = "SOPO_RESPONSE_TRUNCATED"
REASON_CONTRACT_MISMATCH: Final[str] = "SOPO_CONTRACT_MISMATCH"
REASON_SERVICE_ERROR: Final[str] = "SOPO_SERVICE_ERROR"
REASON_SERVICE_TIMEOUT: Final[str] = "SOPO_SERVICE_TIMEOUT"
REASON_SOURCE_NOT_RUNNABLE: Final[str] = "SOPO_SOURCE_NOT_RUNNABLE"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
REASON_FEATURE_DISABLED: Final[str] = "FEATURE_DISABLED"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"

LANDSLIDES_DISCLAIMER: Final[str] = (
    "Dane SOPO10k (PIG-PIB) mają skalę opracowania 1:10 000 (dokładność graficzna ok. 10 m w terenie) i charakter orientacyjny. "
    "Obrys działki pochodzi z EGiB i jest wielokrotnie dokładniejszy, a opis usługi PIG-PIB odradza łączenie SOPO z danymi o "
    "znacznie większej dokładności — dlatego nie podajemy pola ani udziału przecięcia, a położenie jest pasmem: „w zasięgu lub w "
    "pasie niepewności mapy (±10 m)” albo „poza pasmem”, z odległością zaokrągloną do 10 m. Wynik nie jest oceną stateczności "
    "zbocza ani zagrożenia osuwiskowego działki i nie zastępuje dokumentacji geologiczno-inżynierskiej ani opinii geotechnicznej. "
    "Brak strefy w promieniu nie dowodzi braku osuwiska. Wykorzystanie danych wymaga zacytowania autorów opracowań "
    "(geoportal.pgi.gov.pl/SOPO/cytowanie)."
)



@dataclass(frozen=True)
class SopoFeature:
    """Obiekt zwrócony przez usługę (geometria w EPSG:2180)."""

    kind: LandslideKind
    feature_id: str
    landslide_id: str | None
    activity_class: ActivityClass | None
    geometry: BaseGeometry


@dataclass(frozen=True)
class SopoCommune:
    """Gmina z warstwy stanu prac SOPO (zasięg opracowania)."""

    teryt: str
    name: str | None
    county: str | None
    voivodeship: str | None
    completion_year: int | None
    field_currency: str | None


@dataclass(frozen=True)
class LandslideCandidate:
    kind: LandslideKind
    feature_id: str
    landslide_id: str | None
    activity_class: ActivityClass | None
    distance_m: float | None  # None w pasie tolerancji; poza nim zaokrąglona do 10 m, nigdy 0
    relation: LandslideRelation
    clipped: BaseGeometry


@dataclass(frozen=True)
class LandslideSummary:
    count: int
    activity_zone_count: int
    continuous_count: int
    periodic_count: int
    inactive_count: int
    threatened_area_count: int
    within_or_near_count: int
    nearest_distance_m: float | None
    nearest_active_distance_m: float | None
    nearest_threatened_distance_m: float | None


def round_distance_m(distance_m: float) -> float:
    """Odległość poza pasem tolerancji, zaokrąglona do najbliższych 10 m (połówki w górę); nigdy 0."""
    step = DISTANCE_ROUNDING_STEP_M
    return max(step, math.floor(distance_m / step + 0.5) * step)


def measure(parcel: BaseGeometry, features: list[SopoFeature], radius_m: float) -> list[LandslideCandidate]:
    """Relacja pasmowa i (poza pasem) zaokrąglona odległość każdej strefy w promieniu; wynik od najbliższej."""
    window = parcel.buffer(radius_m)
    measured: list[tuple[float, SopoFeature]] = []
    for feature in features:
        if feature.geometry.is_empty:
            continue
        distance = float(parcel.distance(feature.geometry))
        if distance <= radius_m:
            measured.append((distance, feature))
    measured.sort(key=lambda pair: (pair[0], pair[1].kind, pair[1].feature_id))
    result: list[LandslideCandidate] = []
    for distance, feature in measured:
        near = distance <= POSITIONAL_TOLERANCE_M
        result.append(
            LandslideCandidate(
                kind=feature.kind,
                feature_id=feature.feature_id,
                landslide_id=feature.landslide_id,
                activity_class=feature.activity_class,
                distance_m=None if near else round_distance_m(distance),
                relation="within_or_near" if near else "outside",
                clipped=feature.geometry.intersection(window),
            )
        )
    return result


def _nearest(items: list[LandslideCandidate]) -> float | None:
    """Najbliższa odległość grupy; ``None``, gdy grupa jest pusta albo jej najbliższy obiekt jest w pasie tolerancji.

    ``items`` są posortowane od najbliższego (``measure``), więc pierwszy element jest najbliższy.
    """
    if not items or items[0].distance_m is None:
        return None
    return items[0].distance_m


def summarize(items: list[LandslideCandidate]) -> LandslideSummary:
    zones = [i for i in items if i.kind == "activity_zone"]
    threatened = [i for i in items if i.kind == "threatened_area"]
    active = [i for i in zones if i.activity_class in ACTIVE_CLASSES]
    return LandslideSummary(
        count=len(items),
        activity_zone_count=len(zones),
        continuous_count=sum(1 for i in zones if i.activity_class == "continuous"),
        periodic_count=sum(1 for i in zones if i.activity_class == "periodic"),
        inactive_count=sum(1 for i in zones if i.activity_class == "inactive"),
        threatened_area_count=len(threatened),
        within_or_near_count=sum(1 for i in items if i.relation == "within_or_near"),
        nearest_distance_m=_nearest(items),
        nearest_active_distance_m=_nearest(active),
        nearest_threatened_distance_m=_nearest(threatened),
    )
