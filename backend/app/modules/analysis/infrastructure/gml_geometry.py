"""Wspólny parser geometrii GML 3.2 z odpowiedzi WFS w EPSG:2180 o kolejności osi (northing, easting) (BK-802, BK-805).

``urn:ogc:def:crs:EPSG::2180`` ma w rejestrze EPSG osie (northing, easting), więc ``gml:posList`` i ``gml:pos`` zawierają
najpierw północ. Parser zwraca geometrię w konwencji systemu (easting, northing), zgodnej z ULDK i Shapely.
"""

from __future__ import annotations

from xml.etree import ElementTree

from shapely.geometry import Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _pairs(pos_list: str, dimension: int = 2) -> list[tuple[float, float]]:
    """Pary (easting, northing) z ``gml:posList`` zapisanej w kolejności osi EPSG (northing, easting).

    ``dimension`` to ``srsDimension`` (2 albo 3): trzecia współrzędna (wysokość, np. ``0`` w mapach akustycznych Ekoportalu) jest pomijana.
    """
    numbers = [float(item) for item in pos_list.split()]
    if dimension not in (2, 3) or len(numbers) % dimension:
        raise ValueError(f"Liczba współrzędnych w posList nie dzieli się przez srsDimension={dimension}.")
    return [(numbers[i + 1], numbers[i]) for i in range(0, len(numbers), dimension)]


def _ring(element: ElementTree.Element, dimension: int = 2) -> list[tuple[float, float]]:
    for child in element.iter():
        if _local(child.tag) == "posList" and child.text:
            return _pairs(child.text, int(child.get("srsDimension", dimension)))
    raise ValueError("Pierścień bez posList.")


def _polygon(element: ElementTree.Element, dimension: int = 2) -> Polygon:
    exterior: list[tuple[float, float]] | None = None
    holes: list[list[tuple[float, float]]] = []
    for child in element:
        name = _local(child.tag)
        if name == "exterior":
            exterior = _ring(child, dimension)
        elif name == "interior":
            holes.append(_ring(child, dimension))
    if exterior is None:
        raise ValueError("Wielokąt bez pierścienia zewnętrznego.")
    return Polygon(exterior, holes)


def parse_geometry(member: ElementTree.Element, holder_name: str = "GEOMETRIA") -> BaseGeometry | None:
    """Geometria (EPSG:2180, easting/northing) z elementu ``holder_name`` cechy; ``None``, gdy jej nie ma."""
    holder = next((child for child in member if _local(child.tag) == holder_name), None)
    if holder is None:
        return None
    polygons: list[Polygon] = []
    dimension = next((int(value) for e in holder.iter() if (value := e.get("srsDimension"))), 2)
    for element in holder.iter():
        name = _local(element.tag)
        if name == "Point":
            pos = next((c.text for c in element.iter() if _local(c.tag) == "pos" and c.text), None)
            if pos is None:
                return None
            north, east = (float(item) for item in pos.split()[:2])
            return Point(east, north)
        if name == "Polygon":
            polygons.append(_polygon(element, dimension))
    if not polygons:
        return None
    return polygons[0] if len(polygons) == 1 else unary_union(polygons)


