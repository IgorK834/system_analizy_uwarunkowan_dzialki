"""Czysta domena kontekstu osuwisk i ruchów masowych (#315, AU-209; źródło SOPO10k PIG-PIB).

Model opisuje wyłącznie **fakty geometryczne** w EPSG:2180: odległość obrysu działki od strefy aktywności osuwiska albo terenu
zagrożonego ruchami masowymi, relację ``intersects``/``touches``/``disjoint`` oraz — dla przecięcia — pole i udział. Skala
opracowania SOPO10k to 1:10 000, więc żaden wynik tego modułu nie jest oceną stateczności zbocza ani zagrożenia osuwiskowego
działki (ADR-064). Brak strefy w promieniu nie dowodzi braku osuwiska.
"""

from __future__ import annotations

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
LandslideRelation = Literal["intersects", "touches", "disjoint"]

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
    "Dane SOPO10k (PIG-PIB) mają skalę opracowania 1:10 000 i charakter orientacyjny. Odległość liczona jest od obrysu działki do "
    "granicy strefy (EPSG:2180); nie jest oceną stateczności zbocza ani zagrożenia osuwiskowego działki i nie zastępuje "
    "dokumentacji geologiczno-inżynierskiej ani opinii geotechnicznej. Brak strefy w promieniu nie dowodzi braku osuwiska. "
    "Wykorzystanie danych wymaga zacytowania autorów opracowań (geoportal.pgi.gov.pl/SOPO/cytowanie)."
)

AREA_EPSILON_SQM: Final[float] = 1e-6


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
    distance_m: float
    relation: LandslideRelation
    intersection_area_sqm: float | None
    intersection_pct: float | None
    clipped: BaseGeometry


@dataclass(frozen=True)
class LandslideSummary:
    count: int
    activity_zone_count: int
    continuous_count: int
    periodic_count: int
    inactive_count: int
    threatened_area_count: int
    intersecting_count: int
    nearest_distance_m: float | None
    nearest_active_distance_m: float | None
    nearest_threatened_distance_m: float | None


def measure(parcel: BaseGeometry, features: list[SopoFeature], radius_m: float) -> list[LandslideCandidate]:
    """Odległość, relacja i przecięcie każdej strefy w promieniu; wynik od najbliższej."""
    area = float(parcel.area)
    window = parcel.buffer(radius_m)
    result: list[LandslideCandidate] = []
    for feature in features:
        geometry = feature.geometry
        if geometry.is_empty:
            continue
        distance = float(parcel.distance(geometry))
        if distance > radius_m:
            continue
        overlap = float(parcel.intersection(geometry).area) if parcel.intersects(geometry) else 0.0
        if overlap > AREA_EPSILON_SQM:
            relation: LandslideRelation = "intersects"
        elif parcel.intersects(geometry):
            relation = "touches"
        else:
            relation = "disjoint"
        result.append(
            LandslideCandidate(
                kind=feature.kind,
                feature_id=feature.feature_id,
                landslide_id=feature.landslide_id,
                activity_class=feature.activity_class,
                distance_m=distance,
                relation=relation,
                intersection_area_sqm=overlap if relation == "intersects" else None,
                intersection_pct=min(100.0, overlap / area * 100.0) if relation == "intersects" and area > 0 else None,
                clipped=geometry.intersection(window),
            )
        )
    result.sort(key=lambda item: (item.distance_m, item.kind, item.feature_id))
    return result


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
        intersecting_count=sum(1 for i in items if i.relation != "disjoint"),
        nearest_distance_m=min((i.distance_m for i in items), default=None),
        nearest_active_distance_m=min((i.distance_m for i in active), default=None),
        nearest_threatened_distance_m=min((i.distance_m for i in threatened), default=None),
    )
