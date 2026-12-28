"""Czysta domena kontekstu geologiczno-hydrogeologicznego (#320, AU-214; źródła PIG-PIB: PmgiP300K, CBDH, CBDG).

Model zawiera wyłącznie **fakty geometryczne** w EPSG:2180: przecięcie obrysu działki z poligonami warunków budowlanych
(Przeglądowa mapa geologiczno-inżynierska Polski 1:300 000) oraz odległość obrysu od punktowych obiektów hydrogeologicznych (CBDH)
i otworów wiertniczych (CBDG) w promieniu. Skala 1:300 000 oznacza, że wynik jest wskazówką regionalną, nie warunkami gruntowymi
działki (ADR-067). Brak obiektu w promieniu nie dowodzi braku wody ani otworu, a brak poligonu to brak pokrycia mapą — nie „dobre
warunki”.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

GEOLOGY_SOURCE_ID: Final[str] = "pig_geology_rest"
ROLE_CONDITIONS: Final[str] = "geology_conditions"
ROLE_HYDRO_OBJECTS: Final[str] = "geology_cbdh"
ROLE_BOREHOLES: Final[str] = "geology_cbdg"

LAYER_CONDITIONS: Final[int] = 4
LAYER_HYDRO_OBJECTS: Final[int] = 0
LAYER_BOREHOLES: Final[int] = 0

DISTANCE_REFERENCE: Final[str] = "parcel_polygon_to_point_object"
CONDITIONS_SCALE: Final[str] = "1:300 000"

ObjectKind = Literal["hydro_object", "borehole"]

REASON_CONDITIONS_NOT_MAPPED: Final[str] = "GEOLOGY_CONDITIONS_NOT_MAPPED"
REASON_CONDITIONS_PARTIAL: Final[str] = "GEOLOGY_CONDITIONS_PARTIALLY_MAPPED"
REASON_CONDITIONS_UNAVAILABLE: Final[str] = "GEOLOGY_CONDITIONS_UNAVAILABLE"
REASON_OBJECTS_UNAVAILABLE: Final[str] = "GEOLOGY_OBJECTS_UNAVAILABLE"
REASON_CONTRACT_MISMATCH: Final[str] = "GEOLOGY_CONTRACT_MISMATCH"
REASON_SERVICE_ERROR: Final[str] = "GEOLOGY_SERVICE_ERROR"
REASON_SERVICE_TIMEOUT: Final[str] = "GEOLOGY_SERVICE_TIMEOUT"
REASON_TRUNCATED: Final[str] = "GEOLOGY_RESPONSE_TRUNCATED"
REASON_PAGING_LIMIT: Final[str] = "GEOLOGY_PAGING_LIMIT_EXCEEDED"
REASON_PAGING_INCONSISTENT: Final[str] = "GEOLOGY_PAGING_INCONSISTENT"
REASON_SOURCE_NOT_RUNNABLE: Final[str] = "GEOLOGY_SOURCE_NOT_RUNNABLE"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
REASON_FEATURE_DISABLED: Final[str] = "FEATURE_DISABLED"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"

AREA_EPSILON_SQM: Final[float] = 1e-6
FULL_COVERAGE_PCT: Final[float] = 99.5

# Co ta sekcja NIE obejmuje (jawnie, żeby brak nie był czytany jako „brak ograniczenia”). Klucze to etykiety w ``shared/labels.pl.json``.
NOT_COVERED: Final[tuple[str, ...]] = (
    "smgp_surface_geology",
    "water_table_depth",
    "lithology_profile",
    "engineering_geology_large_scale",
)

GEOLOGY_DISCLAIMER: Final[str] = (
    "Warunki budowlane pochodzą z Przeglądowej mapy geologiczno-inżynierskiej Polski w skali 1:300 000 (arkusze z lat 1955–1958) — to wskazówka regionalna, nie opis gruntu działki. Obiekty hydrogeologiczne (CBDH) i otwory (CBDG) są punktami "
    "archiwalnymi: nie zawierają głębokości zwierciadła wody ani profilu litologicznego, a ich brak w promieniu nie dowodzi braku "
    "wody. Sekcja nie zastępuje dokumentacji geologiczno-inżynierskiej, badań podłoża ani opinii geotechnicznej."
)


@dataclass(frozen=True)
class ConditionPolygon:
    """Wydzielenie warunków budowlanych (warstwa PmgiP300K 4) z geometrią w EPSG:2180."""

    feature_id: str
    series: str | None
    area_description: str | None
    conditions: str | None
    study: str | None
    scale: str | None
    sheet_number: str | None
    sheet_name: str | None
    year: int | None
    geometry: BaseGeometry


@dataclass(frozen=True)
class ConditionHit:
    polygon: ConditionPolygon
    overlap_sqm: float
    overlap_pct: float
    clipped: BaseGeometry


@dataclass(frozen=True)
class GeologyObject:
    """Punkt z CBDH (obiekt hydrogeologiczny) albo CBDG (otwór wiertniczy)."""

    kind: ObjectKind
    object_id: str
    name: str | None
    depth_m: float | None
    elevation_m: float | None
    purpose: str | None
    object_type: str | None
    stratigraphy: str | None
    year: str | None
    location_basis: str | None
    location_verification: str | None
    liquidated: bool | None
    geometry: Point


@dataclass(frozen=True)
class ObjectCandidate:
    obj: GeologyObject
    distance_m: float


@dataclass(frozen=True)
class ConditionsMeasure:
    hits: tuple[ConditionHit, ...]
    covered_pct: float


@dataclass(frozen=True)
class ObjectsSummary:
    hydro_count: int
    borehole_count: int
    nearest_hydro_distance_m: float | None
    nearest_borehole_distance_m: float | None
    deepest_m: float | None
    liquidated_count: int


def measure_conditions(parcel: BaseGeometry, polygons: list[ConditionPolygon]) -> ConditionsMeasure:
    """Przecięcie obrysu z wydzieleniami; ``covered_pct`` to udział działki objęty jakimkolwiek wydzieleniem (suma bez dublowania)."""
    area = float(parcel.area)
    hits: list[ConditionHit] = []
    for polygon in polygons:
        if polygon.geometry.is_empty:
            continue
        clipped = parcel.intersection(polygon.geometry)
        overlap = float(clipped.area)
        if overlap <= AREA_EPSILON_SQM:
            continue
        hits.append(ConditionHit(polygon, overlap, min(100.0, overlap / area * 100.0) if area > 0 else 0.0, clipped))
    hits.sort(key=lambda hit: (-hit.overlap_sqm, hit.polygon.feature_id))
    union = unary_union([hit.clipped for hit in hits]) if hits else None
    covered = min(100.0, float(union.area) / area * 100.0) if union is not None and area > 0 else 0.0
    return ConditionsMeasure(tuple(hits), covered)


def measure_objects(parcel: BaseGeometry, objects: list[GeologyObject], radius_m: float) -> list[ObjectCandidate]:
    """Odległość obrysu od punktu (0 — punkt wewnątrz albo na granicy); obiekty dalsze niż promień są odrzucane."""
    result = [ObjectCandidate(obj, float(parcel.distance(obj.geometry))) for obj in objects]
    result = [item for item in result if item.distance_m <= radius_m]
    result.sort(key=lambda item: (item.distance_m, item.obj.kind, item.obj.object_id))
    return result


def summarize_objects(items: list[ObjectCandidate]) -> ObjectsSummary:
    hydro = [i for i in items if i.obj.kind == "hydro_object"]
    holes = [i for i in items if i.obj.kind == "borehole"]
    depths = [i.obj.depth_m for i in items if i.obj.depth_m is not None]
    return ObjectsSummary(
        hydro_count=len(hydro),
        borehole_count=len(holes),
        nearest_hydro_distance_m=min((i.distance_m for i in hydro), default=None),
        nearest_borehole_distance_m=min((i.distance_m for i in holes), default=None),
        deepest_m=max(depths) if depths else None,
        liquidated_count=sum(1 for i in items if i.obj.liquidated),
    )
