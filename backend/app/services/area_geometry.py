"""Geometria terenu złożonego z działek albo narysowanego wielokąta (AU-211).

Wszystkie obliczenia (walidacja, pole, limity, klucz) odbywają się w EPSG:2180. Wielokąt wskazany przez użytkownika nie
jest naprawiany po cichu: geometria nieprawidłowa kończy się błędem 422 z przyczyną, bo naprawa zmieniłaby analizowany
obszar bez wiedzy użytkownika. Geometrie z ULDK mogą być naprawione (``make_valid``) jak w analizie pojedynczej działki.

Klucz tożsamości terenu to SHA-256 znormalizowanej sumy geometrii w EPSG:2180: ten sam obrys daje ten sam klucz
niezależnie od kolejności działek w żądaniu, początkowego wierzchołka i zapisu liczb (siatka 1 cm).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Any, Final

import shapely
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import explain_validity, make_valid

from app.schemas.area import AREA_MAX_HECTARES, AREA_MAX_PARCELS, AREA_MAX_SQM, AreaKind
from app.services.geometry import transform_wgs84_geometry_to_puwg1992

PRECISION_M: Final[float] = 0.01
_IDENTIFIER_PREFIX: Final[dict[str, str]] = {"parcels": "MULTI", "polygon": "POLY"}


class InvalidAreaGeometryError(ValueError):
    """Wielokąt jest nieprawidłowy (samoprzecięcie, za mało punktów, pusty) albo suma geometrii nie jest powierzchnią."""


class AreaLimitExceededError(ValueError):
    """Teren przekracza limit powierzchni (``AREA_MAX_HECTARES`` ha)."""


# Najczęstsze przyczyny z GEOS w języku użytkownika; nieznana przyczyna jest podawana w oryginale.
_VALIDITY_REASONS: Final[tuple[tuple[str, str], ...]] = (
    ("Self-intersection", "obrys przecina sam siebie"),
    ("Ring Self-intersection", "pierścień przecina sam siebie"),
    ("Too few points", "zbyt mało punktów, by utworzyć pierścień"),
    ("Hole lies outside shell", "otwór leży poza konturem zewnętrznym"),
    ("Holes are nested", "otwory zagnieżdżają się w sobie"),
    ("Interior is disconnected", "wnętrze wielokąta jest niespójne"),
    ("Duplicate Rings", "pierścienie się powtarzają"),
    ("Nested shells", "kontury zewnętrzne zagnieżdżają się w sobie"),
    ("Invalid Coordinate", "współrzędne są nieprawidłowe"),
)


def validity_reason_pl(reason: str) -> str:
    for marker, text in _VALIDITY_REASONS:
        if reason.startswith(marker):
            return f"{text} ({reason})"
    return reason


def polygon_geometry_from_geojson(geojson: dict[str, Any]) -> BaseGeometry:
    """Wielokąt GeoJSON (WGS84) jako geometria EPSG:2180; nieprawidłowy albo za duży → wyjątek (HTTP 422).

    Struktura GeoJSON jest sprawdzana już w modelu żądania. Tu rozstrzygamy poprawność geometryczną i limit pola.
    """
    try:
        geometry = shape(geojson)
    except Exception as exc:  # noqa: BLE001 - dowolny błąd budowy geometrii jest błędem danych wejściowych
        raise InvalidAreaGeometryError(f"Nie udało się zbudować wielokąta z GeoJSON: {exc}") from exc
    if geometry.is_empty:
        raise InvalidAreaGeometryError("Wielokąt jest pusty.")
    if not geometry.is_valid:
        raise InvalidAreaGeometryError(
            "Wielokąt jest nieprawidłowy: " + validity_reason_pl(explain_validity(geometry)) + "."
        )
    projected = transform_wgs84_geometry_to_puwg1992(geometry)
    if not projected.is_valid or projected.is_empty or projected.area <= 0.0:
        raise InvalidAreaGeometryError("Wielokąt ma zerowe pole albo staje się nieprawidłowy w układzie EPSG:2180.")
    ensure_within_area_limit(projected)
    return projected


def repaired_parcel_geometry(geometry: BaseGeometry) -> BaseGeometry:
    """Geometria działki z ULDK, w razie potrzeby naprawiona; wynik musi być powierzchnią."""
    if geometry.is_valid:
        return geometry
    repaired = make_valid(geometry)
    polygons = [part for part in shapely.get_parts(repaired) if part.geom_type == "Polygon" and part.area > 0.0]
    if not polygons:
        raise InvalidAreaGeometryError("Geometria działki jest nieprawidłowa i nie da się jej naprawić.")
    return unary_union(polygons)


def union_parts(geometries: Sequence[BaseGeometry]) -> tuple[BaseGeometry, float]:
    """Suma geometrii części i pole nakładania (suma pól minus pole sumy, nie mniej niż 0)."""
    union = unary_union(list(geometries))
    polygons = [part for part in shapely.get_parts(union) if part.geom_type == "Polygon" and part.area > 0.0]
    if not polygons:
        raise InvalidAreaGeometryError("Suma geometrii nie jest powierzchnią.")
    union = polygons[0] if len(polygons) == 1 else shapely.MultiPolygon(polygons)
    overlap = max(sum(part.area for part in geometries) - union.area, 0.0)
    return union, overlap


def ensure_within_area_limit(geometry: BaseGeometry) -> None:
    if geometry.area > AREA_MAX_SQM:
        raise AreaLimitExceededError(
            f"Teren ma {geometry.area / 10_000.0:.2f} ha; limit to {AREA_MAX_HECTARES:.0f} ha."
        )


def ensure_parcel_count(count: int) -> None:
    if count > AREA_MAX_PARCELS:
        raise AreaLimitExceededError(f"Podano {count} działek; limit to {AREA_MAX_PARCELS}.")


def normalize_area_geometry(geometry: BaseGeometry) -> BaseGeometry:
    """Kanoniczna postać geometrii do skrótu: siatka 1 cm i ustalona kolejność wierzchołków oraz pierścieni."""
    return shapely.normalize(shapely.set_precision(geometry, PRECISION_M))


def area_geometry_sha256(geometry: BaseGeometry) -> str:
    normalized = normalize_area_geometry(geometry)
    return hashlib.sha256(shapely.to_wkb(normalized, hex=False, output_dimension=2, byte_order=1)).hexdigest()


def area_identifier(kind: AreaKind, sha256: str) -> str:
    """Identyfikator terenu w ``parcels.parcel_identifier`` i kluczu cache (``MULTI-<sha>`` albo ``POLY-<sha>``)."""
    return f"{_IDENTIFIER_PREFIX[kind]}-{sha256}"


def component_count(geometry: BaseGeometry) -> int:
    return sum(1 for part in shapely.get_parts(geometry) if part.geom_type == "Polygon")
