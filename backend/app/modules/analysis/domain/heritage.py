"""Czysta domena kontekstu zabytków i ochrony archeologicznej (#314, Task 23.8, ADR-063).

Model opisuje wyłącznie **fakty z usług NID** i **fakty geometryczne** w EPSG:2180: relację ``intersects``/``touches``/
``disjoint`` poligonu działki do geometrii obiektu oraz odległość. Cztery rejestry mają różną jakość kontraktu:

* ``monuments_of_history`` (Pomniki Historii) i ``world_heritage`` (Światowe Dziedzictwo UNESCO) — WFS z geometrią, więc
  przecięcie i odległość są policzone na realnej geometrii (``wfs_geometry``);
* ``immovable_register`` (rejestr zabytków nieruchomych) i ``archaeological_register`` (rejestr zabytków archeologicznych) —
  tylko WMS: usługa zwraca atrybuty obiektu pod punktem (GetFeatureInfo), ale nie geometrię. Sprawdzenie to próbkowanie punktów
  działki (``wms_point_probe``): trafienie jest faktem, brak trafienia **nie** dowodzi braku obiektu.

Żaden wynik tego modułu nie jest oceną ograniczeń inwestycyjnych: Gminna Ewidencja Zabytków, strefy ochrony konserwatorskiej
w MPZP i decyzje wojewódzkiego konserwatora zabytków mogą wprowadzać dodatkową ochronę, której usługi NID nie obejmują.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Final, Literal

from shapely.geometry.base import BaseGeometry

HERITAGE_WFS_SOURCE_ID: Final[str] = "nid_heritage_wfs"
HERITAGE_WMS_SOURCE_ID: Final[str] = "nid_heritage_wms"

HeritageStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]
RegisterId = Literal["monuments_of_history", "world_heritage", "immovable_register", "archaeological_register"]
CheckMethod = Literal["wfs_geometry", "wms_point_probe"]
CheckStatus = Literal["checked", "unavailable"]
Relation = Literal["intersects", "touches", "disjoint", "point_probe"]

DISTANCE_REFERENCE: Final[str] = "parcel_polygon_to_heritage_geometry"

REASON_PROBE_INDICATIVE: Final[str] = "REGISTER_WMS_POINT_PROBE_ONLY"
REASON_RADIUS_EXHAUSTED: Final[str] = "SEARCH_RADIUS_EXHAUSTED"
REASON_SERVICE_TIMEOUT: Final[str] = "SERVICE_TIMEOUT"
REASON_HTTP_ERROR: Final[str] = "SERVICE_HTTP_ERROR"
REASON_INVALID_RESPONSE: Final[str] = "INVALID_RESPONSE"
REASON_CONTRACT_VIOLATION: Final[str] = "CONTRACT_VIOLATION"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
REASON_FEATURE_DISABLED: Final[str] = "FEATURE_DISABLED"
REASON_SOURCE_NOT_RUNNABLE: Final[str] = "SOURCE_NOT_RUNNABLE"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"

HERITAGE_DISCLAIMER: Final[str] = (
    "Zestawienie obejmuje rejestry Narodowego Instytutu Dziedzictwa: Pomniki Historii i Światowe Dziedzictwo UNESCO (geometria "
    "z usługi WFS) oraz rejestr zabytków nieruchomych i archeologicznych (usługa WMS bez geometrii — sprawdzono wyłącznie "
    "wybrane punkty działki). Brak wyniku nie dowodzi braku ochrony. Gminna Ewidencja Zabytków, strefy ochrony konserwatorskiej "
    "w planie miejscowym i decyzje wojewódzkiego konserwatora zabytków mogą wprowadzać dodatkową ochronę — wymagają "
    "weryfikacji u właściwego konserwatora."
)
PROBE_NOTE: Final[str] = (
    "Rejestry zabytków nieruchomych i archeologicznych są dostępne tylko jako usługa WMS: sprawdzono obiekty pod wybranymi "
    "punktami działki, więc obiekt leżący na działce poza tymi punktami mógł nie zostać znaleziony."
)


@dataclass(frozen=True)
class RegisterSpec:
    """Opis rejestru: sposób sprawdzenia i nazwa warstwy w usłudze."""

    register_id: RegisterId
    method: CheckMethod
    service: str
    layer: str


REGISTERS: Final[tuple[RegisterSpec, ...]] = (
    RegisterSpec("monuments_of_history", "wfs_geometry", "INSPIRE_WFS_MHD", "gmgml:Monuments_of_History"),
    RegisterSpec("world_heritage", "wfs_geometry", "INSPIRE_WFS_WHD", "gmgml:World_Heritage_Properties_List"),
    RegisterSpec("immovable_register", "wms_point_probe", "INSPIRE_IMD", "Immovable_Monuments"),
    RegisterSpec("archaeological_register", "wms_point_probe", "INSPIRE_AMD", "Archaeological_Monuments"),
)
REGISTER_BY_ID: Final[dict[str, RegisterSpec]] = {spec.register_id: spec for spec in REGISTERS}


@dataclass(frozen=True)
class HeritageSearchPlan:
    radius_m: float
    probe_max_points: int
    item_limit: int = 50
    per_register_limit: int = 25


@dataclass(frozen=True)
class HeritageRecord:
    """Obiekt ze źródła przed pomiarem względem działki (geometria w EPSG:2180 albo ``None`` dla próbki WMS)."""

    register_id: RegisterId
    feature_id: str
    name: str | None
    protection_class: str | None
    record_kind: str | None
    legal_foundation_date: str | None
    legal_foundation_document: str | None
    percentage_under_designation: float | None
    geometry: BaseGeometry | None = None


@dataclass(frozen=True)
class HeritageFeature:
    """Obiekt w otoczeniu działki z pomiarem; ``distance_m`` jest ``None`` dla trafień próbkowania WMS (brak geometrii)."""

    record: HeritageRecord
    relation: Relation
    distance_m: float | None
    overlap_share: float | None
    geometry_wkt: str | None


@dataclass(frozen=True)
class SourceProvenance:
    """Ślad zapytania do usługi: adres, czas, status HTTP i skrót odpowiedzi (także dla nieudanej próby)."""

    url: str
    fetched_at: datetime
    response_status: int | None
    sha256: str | None
    failed: bool = False


@dataclass(frozen=True)
class RegisterCheck:
    register_id: RegisterId
    method: CheckMethod
    status: CheckStatus
    reason_code: str | None = None
    objects_in_source: int | None = None
    points_probed: int | None = None
    provenance: SourceProvenance | None = None


@dataclass(frozen=True)
class HeritageSummary:
    count: int
    intersecting_count: int
    by_register: dict[str, int]
    nearest_distance_m: float | None


@dataclass(frozen=True)
class HeritageOutcome:
    status: HeritageStatus
    reason_code: str | None
    plan: HeritageSearchPlan
    features: tuple[HeritageFeature, ...] = ()
    checks: tuple[RegisterCheck, ...] = ()
    summary: HeritageSummary | None = None
    truncated: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)


def measure(parcel: BaseGeometry, geometry: BaseGeometry) -> tuple[Relation, float, float | None]:
    """Relacja, odległość [m] od poligonu działki i udział działki pokryty obiektem (tylko dla obiektów powierzchniowych).

    ``touches`` to wspólna granica bez wspólnej powierzchni; odległość 0 oznacza przecięcie lub styk (nie brak danych).
    """
    if parcel.intersects(geometry):
        relation: Relation = "touches" if parcel.touches(geometry) else "intersects"
        share: float | None = None
        if relation == "intersects" and geometry.geom_type in {"Polygon", "MultiPolygon"} and parcel.area > 0:
            share = max(0.0, min(1.0, float(parcel.intersection(geometry).area / parcel.area)))
        return relation, 0.0, share
    return "disjoint", float(parcel.distance(geometry)), None


def feature_sort_key(item: HeritageFeature) -> tuple[int, float, str]:
    """Najpierw obiekty w kontakcie z działką i trafienia próbkowania, potem rosnąca odległość, na końcu identyfikator."""
    in_contact = item.relation in {"intersects", "touches", "point_probe"}
    return (0 if in_contact else 1, item.distance_m if item.distance_m is not None else 0.0, item.record.feature_id)


def summarize(features: tuple[HeritageFeature, ...]) -> HeritageSummary:
    by_register: dict[str, int] = {}
    for item in features:
        by_register[item.record.register_id] = by_register.get(item.record.register_id, 0) + 1
    distances = [item.distance_m for item in features if item.distance_m is not None]
    return HeritageSummary(
        count=len(features),
        intersecting_count=sum(1 for item in features if item.relation in {"intersects", "touches", "point_probe"}),
        by_register=by_register,
        nearest_distance_m=min(distances) if distances else None,
    )
