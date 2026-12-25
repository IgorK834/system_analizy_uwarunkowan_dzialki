"""Łączenie obiektów z sąsiednich wydań powiatowych BDOT10k (#359). Moduł czysty (Shapely, bez SQL).

BDOT10k jest prowadzony osobno dla każdego powiatu, a obiekt leżący w dwóch powiatach ma więcej niż jeden rekord
(Vademecum użytkownika BDOT10k, rozdz. o segmentacji na granicach powiatów; w paczce 1418 obiekty są przycięte do
granicy). ``lokalnyId`` to UUID unikalny w skali kraju, więc:

* ten sam ``lokalnyId`` w dwóch wydaniach to ten sam obiekt — geometrie są sumowane (kopie i części), a atrybuty
  pochodzą z najnowszej wersji (remis: wydanie wcześniejsze na liście);
* różne ``lokalnyId`` z różnych wydań są duplikatem tylko przy jednoznacznej zgodności geometrii: linia w całości
  w pasie ``DUPLICATE_TOLERANCE_M`` wokół drugiej albo poligony nakładające się w ponad połowie mniejszego;
* części rozcięte na granicy pozostają osobnymi rekordami (jak każda segmentacja źródła): ich pola i długości się
  nie nakładają.

Obiekty jednego wydania nigdy nie są łączone ze sobą. Wynik nie zależy od kolejności wierszy z bazy.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Final, TypeVar

from shapely import from_wkt
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.strtree import STRtree

from app.modules.analysis.domain.buildings import BuildingFootprint
from app.modules.analysis.domain.powerlines import PowerLineCandidate, SubstationCandidate
from app.modules.analysis.domain.roads import RoadCandidate
from app.modules.analysis.domain.special_zones import CemeteryFeature

# Rząd dokładności położenia obiektów topograficznych; zapis BDOT10k ma precyzję 0,01 m.
DUPLICATE_TOLERANCE_M: Final[float] = 0.5
_SAME_GEOMETRY_M: Final[float] = 0.01
_POLYGON_DUPLICATE_SHARE: Final[float] = 0.5
_OLDEST: Final[datetime] = datetime.min.replace(tzinfo=timezone.utc)

T = TypeVar("T")


def _by_identifier(
    groups: Sequence[Sequence[T]], identifier: Callable[[T], str], version: Callable[[T], Any], default: Any
) -> list[tuple[int, list[T]]]:
    """``(najwcześniejsze wydanie, kopie)`` dla każdego identyfikatora; pierwsza kopia to źródło atrybutów."""
    found: dict[str, list[tuple[int, T]]] = {}
    for index, group in enumerate(groups):
        for item in group:
            found.setdefault(identifier(item), []).append((index, item))
    result: list[tuple[int, list[T]]] = []
    for copies in found.values():
        newest = sorted(copies, key=lambda pair: version(pair[1]) or default, reverse=True)  # stabilne: remis = kolejność wydań
        result.append((min(index for index, _ in copies), [item for _, item in newest]))
    return result


def _union(geometries: Sequence[BaseGeometry]) -> BaseGeometry | None:
    """``None``: wszystkie kopie mają tę samą geometrię (nie ma czego sumować)."""
    first = geometries[0].normalize()
    if all(first.equals_exact(other.normalize(), _SAME_GEOMETRY_M) for other in geometries[1:]):
        return None
    return unary_union(list(geometries))


def _covered_duplicates(entries: Sequence[tuple[int, str, BaseGeometry]]) -> dict[int, int]:
    """Indeksy linii w całości powtórzonych przez linię innego wydania: ``duplikat -> zachowana``."""
    order = sorted(range(len(entries)), key=lambda i: (-entries[i][2].length, entries[i][0], entries[i][1]))
    bands: dict[int, BaseGeometry] = {}
    dropped: dict[int, int] = {}
    for position, index in enumerate(order):
        release, _, geometry = entries[index]
        for kept in order[:position]:
            if kept in dropped or entries[kept][0] == release:
                continue
            band = bands.get(kept)
            if band is None:
                band = bands[kept] = entries[kept][2].buffer(DUPLICATE_TOLERANCE_M)
            if band.covers(geometry):
                dropped[index] = kept
                break
    return dropped


def _overlap_duplicates(entries: Sequence[tuple[int, str, BaseGeometry]]) -> set[int]:
    """Indeksy poligonów nakładających się w ponad połowie z zachowanym poligonem innego wydania."""
    if len({release for release, _, _ in entries}) < 2:
        return set()
    tree = STRtree([geometry for _, _, geometry in entries])
    order = sorted(range(len(entries)), key=lambda i: (entries[i][0], entries[i][1]))
    kept: set[int] = set()
    dropped: set[int] = set()
    for index in order:
        release, _, geometry = entries[index]
        for other in tree.query(geometry):
            other = int(other)
            if other not in kept or entries[other][0] == release:
                continue
            smaller = min(geometry.area, entries[other][2].area)
            if smaller > 0 and geometry.intersection(entries[other][2]).area > _POLYGON_DUPLICATE_SHARE * smaller:
                dropped.add(index)
                break
        else:
            kept.add(index)
    return dropped


def merge_roads(groups: Sequence[Sequence[RoadCandidate]]) -> list[RoadCandidate]:
    merged: list[tuple[int, RoadCandidate, BaseGeometry]] = []
    for release, copies in _by_identifier(groups, lambda item: item.road_id, lambda item: item.feature_version, ""):
        item = copies[0]
        geometry = from_wkt(item.road_wkt)
        if len(copies) > 1:
            union = _union([from_wkt(copy.road_wkt) for copy in copies])
            item = _combined_road(item, copies)
            if union is not None:
                geometry, item = union, replace(item, road_wkt=union.wkt)
        merged.append((release, item, geometry))
    dropped = _covered_duplicates([(release, item.road_id, geometry) for release, item, geometry in merged])
    items = {index: item for index, (_, item, _) in enumerate(merged)}
    for duplicate, kept in dropped.items():
        items[kept] = _combined_road(items[kept], [items[kept], items[duplicate]])
    return sorted(
        (item for index, item in items.items() if index not in dropped), key=lambda item: (item.distance_m, item.road_id)
    )


def _combined_road(base: RoadCandidate, copies: Sequence[RoadCandidate]) -> RoadCandidate:
    nearest = min(copies, key=lambda item: item.distance_m)
    contacting = [item for item in copies if item.intersects]
    return replace(
        base,
        distance_m=nearest.distance_m,
        link_wkt=nearest.link_wkt,
        intersects=bool(contacting),
        touches=bool(contacting) and all(item.touches for item in contacting),
    )


def merge_power_lines(groups: Sequence[Sequence[PowerLineCandidate]]) -> list[PowerLineCandidate]:
    merged: list[tuple[int, PowerLineCandidate, BaseGeometry]] = []
    for release, copies in _by_identifier(groups, lambda item: item.line_id, lambda item: item.feature_version, ""):
        item = copies[0]
        geometry = from_wkt(item.line_wkt or "LINESTRING EMPTY")
        if len(copies) > 1:
            parts = [from_wkt(copy.line_wkt) for copy in copies if copy.line_wkt]
            item = _combined_line(item, copies)
            union = _union(parts) if parts else None
            if union is not None:
                geometry = union
                item = replace(item, line_wkt=union.wkt, length_in_radius_m=union.length)
        merged.append((release, item, geometry))
    comparable = [index for index, (_, _, geometry) in enumerate(merged) if not geometry.is_empty]
    found = _covered_duplicates([(merged[i][0], merged[i][1].line_id, merged[i][2]) for i in comparable])
    dropped = {comparable[duplicate]: comparable[kept] for duplicate, kept in found.items()}
    items = {index: item for index, (_, item, _) in enumerate(merged)}
    for duplicate, kept in dropped.items():
        items[kept] = _combined_line(items[kept], [items[kept], items[duplicate]])
    return sorted(
        (item for index, item in items.items() if index not in dropped), key=lambda item: (item.distance_m, item.line_id)
    )


def _combined_line(base: PowerLineCandidate, copies: Sequence[PowerLineCandidate]) -> PowerLineCandidate:
    contacting = [item for item in copies if item.intersects]
    return replace(
        base,
        distance_m=min(item.distance_m for item in copies),
        intersects=bool(contacting),
        touches=bool(contacting) and all(item.touches for item in contacting),
    )


def merge_buildings(parcel: BaseGeometry, groups: Sequence[Sequence[BuildingFootprint]]) -> list[BuildingFootprint]:
    merged: list[tuple[int, BuildingFootprint]] = []
    for release, copies in _by_identifier(groups, lambda item: item.building_id, lambda item: item.feature_version, _OLDEST):
        item = copies[0]
        if len(copies) > 1:
            union = _union([copy.geometry for copy in copies])
            if union is not None:
                item = replace(item, geometry=union, area_sqm=float(union.area))
        merged.append((release, item))
    dropped = _overlap_duplicates([(release, item.building_id, item.geometry) for release, item in merged])
    kept = [item for index, (_, item) in enumerate(merged) if index not in dropped]
    return sorted(kept, key=lambda item: (parcel.distance(item.geometry), item.building_id))


def merge_cemeteries(parcel: BaseGeometry, groups: Sequence[Sequence[CemeteryFeature]]) -> list[CemeteryFeature]:
    merged: list[tuple[int, CemeteryFeature]] = []
    for release, copies in _by_identifier(groups, lambda item: item.feature_id, lambda item: None, ""):
        item = copies[0]
        if len(copies) > 1:
            union = _union([copy.geometry for copy in copies])
            if union is not None:
                item = replace(item, geometry=union)
        merged.append((release, item))
    dropped = _overlap_duplicates([(release, item.feature_id, item.geometry) for release, item in merged])
    kept = [item for index, (_, item) in enumerate(merged) if index not in dropped]
    return sorted(kept, key=lambda item: (parcel.distance(item.geometry), item.feature_id))


def merge_substations(groups: Sequence[Sequence[SubstationCandidate]]) -> list[SubstationCandidate]:
    """Wynikiem jest najbliższy obiekt, więc kopie o różnych identyfikatorach nie zmieniają odpowiedzi."""
    merged = []
    for _, copies in _by_identifier(groups, lambda item: item.feature_id, lambda item: None, ""):
        nearest = min(copies, key=lambda item: item.distance_m)
        merged.append(replace(nearest, intersects=any(item.intersects for item in copies)))
    return sorted(merged, key=lambda item: (item.distance_m, item.feature_id))
