"""Skład terenu złożonego z działek albo wielokąta: opis części i rozbicie stref planistycznych (AU-211).

Analiza liczy sumę geometrii; ten moduł dodaje do niej opis działek składowych (pole, obwód, udział) oraz — z gotowych
przecięć stref w EPSG:2180 — udział stref MPZP i POG w każdej części. Rozbicie jest wyliczane raz, przy analizie, i
zapisywane w snapshocie; odczyt z cache go nie przelicza.

Reguła ``null ≠ 0``: gdy strefy nie mają geometrii wektorowej (przypisanie z dokumentu, strefa ręczna) albo sekcji nie
ustalono, warstwa części ma status ``unknown`` z kodem powodu — nigdy zerowy udział.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

import shapely
from pydantic import ValidationError
from shapely import from_wkt
from shapely.geometry.base import BaseGeometry

from app.schemas.analyze import MpzpZoneResult, PogResult
from app.schemas.area import (
    AreaComposition,
    AreaKind,
    AreaPart,
    AreaPartLayer,
    AreaPartZoneShare,
)
from app.services.area_geometry import area_geometry_sha256, component_count
from app.services.geojson import parcel_geometry_to_geojson

REASON_NO_ZONES: Final[str] = "ZONES_NOT_ESTABLISHED"
REASON_NO_GEOMETRY: Final[str] = "ZONES_WITHOUT_GEOMETRY"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_AVAILABLE"
_AREA_EPSILON_SQM = 0.005
_PARCEL_ID = re.compile(r"^\d{6}_\d\.(?P<precinct>\d{4})(?:\.[A-Z]+_\d+)?\.(?P<number>.+)$")


@dataclass(frozen=True)
class PartInput:
    """Część terenu przed obliczeniem metryk: geometria w EPSG:2180 i pochodzenie."""

    label: str
    geometry: BaseGeometry
    parcel_identifier: str | None = None
    teryt: str | None = None
    source_name: str | None = None
    fetched_at: datetime | None = None


def short_parcel_label(identifier: str) -> str:
    """Numer działki bez prefiksu jednostki, np. ``141801_4.0701.23/8`` → ``23/8 (obr. 0701)``."""
    match = _PARCEL_ID.match(identifier)
    if match is None:
        return identifier
    return f"{match.group('number')} (obr. {match.group('precinct')})"


def _plural(count: int, one: str, few: str, many: str) -> str:
    if count == 1:
        return one
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return few
    return many


def parcels_display_name(identifiers: Sequence[str], label: str | None) -> str:
    if label:
        return label
    shown = [short_parcel_label(item) for item in identifiers[:4]]
    rest = len(identifiers) - len(shown)
    joined = " + ".join(shown) + (f" + {rest} {_plural(rest, 'inna', 'inne', 'innych')}" if rest > 0 else "")
    count = len(identifiers)
    return f"Teren z {count} {_plural(count, 'działki', 'działek', 'działek')}: {joined}"


def polygon_display_name(area_sqm: float, label: str | None) -> str:
    if label:
        return label
    return f"Wielokąt użytkownika ({f'{area_sqm / 10_000.0:.4f}'.replace('.', ',')} ha)"


def build_composition(
    kind: AreaKind,
    parts: Sequence[PartInput],
    union: BaseGeometry,
    overlap_sqm: float,
    *,
    display_name: str,
    warnings: Sequence[str] = (),
) -> AreaComposition:
    """Skład terenu z metrykami części; rozbicie stref uzupełnia ``with_part_breakdown`` po analizie."""
    areas = [part.geometry.area for part in parts]
    total = sum(areas)
    pieces = component_count(union)
    notes = list(warnings)
    if overlap_sqm > _AREA_EPSILON_SQM:
        notes.append(
            f"Części nakładają się na {overlap_sqm:.2f} m²; analiza liczy sumę geometrii (nakładanie liczone raz), "
            "a pola części są podane osobno."
        )
    if pieces > 1:
        notes.append(f"Części tworzą {pieces} rozłączne płaty — teren nie jest jednolitym obszarem.")
    return AreaComposition(
        kind=kind,
        display_name=display_name,
        geometry_sha256=area_geometry_sha256(union),
        parts=[
            AreaPart(
                index=index,
                label=part.label,
                parcel_identifier=part.parcel_identifier,
                teryt=part.teryt,
                area_sqm=area,
                perimeter_m=part.geometry.length,
                share_of_sum_pct=(area / total * 100.0) if total > 0 else 0.0,
                source_name=part.source_name,
                fetched_at=part.fetched_at,
                geometry_geojson=parcel_geometry_to_geojson(part.geometry, part.parcel_identifier or part.label),
            )
            for index, (part, area) in enumerate(zip(parts, areas, strict=True), start=1)
        ],
        parts_area_sum_sqm=total,
        union_area_sqm=union.area,
        overlap_area_sqm=overlap_sqm,
        component_count=pieces,
        warnings=notes,
    )


# --- Rozbicie stref na części --------------------------------------------------------------------------------------


def _layer(
    part_geometry: BaseGeometry, items: Sequence[tuple[str | None, str | None, str | None]], empty_reason: str
) -> AreaPartLayer:
    """Warstwa części z listy ``(symbol, etykieta, wkt przecięcia w EPSG:2180)``."""
    if not items:
        return AreaPartLayer(status="unknown", reason_code=empty_reason)
    if any(wkt is None for _, _, wkt in items):
        return AreaPartLayer(status="unknown", reason_code=REASON_NO_GEOMETRY)
    part_area = part_geometry.area
    shares: list[AreaPartZoneShare] = []
    for symbol, label, wkt in items:
        assert wkt is not None
        overlap = part_geometry.intersection(from_wkt(wkt)).area
        if overlap > _AREA_EPSILON_SQM and part_area > 0.0:
            shares.append(
                AreaPartZoneShare(symbol=symbol, label=label, area_sqm=overlap, share_pct=min(overlap / part_area * 100.0, 100.0))
            )
    if not shares:
        return AreaPartLayer(status="no_match")
    return AreaPartLayer(status="available", zones=sorted(shares, key=lambda share: -share.area_sqm))


def with_part_breakdown(
    composition: AreaComposition,
    part_geometries: Sequence[BaseGeometry],
    mpzp_zones: Sequence[MpzpZoneResult],
    pog: PogResult | None,
) -> AreaComposition:
    """Dodaje do każdej części udział stref MPZP i POG policzony na przecięciach w EPSG:2180.

    Błąd obliczeń dla jednej warstwy nie przerywa analizy: warstwa części dostaje status ``unknown``.
    """
    mpzp_items = [(zone.zone_symbol, zone.primary_use, zone.intersection_wkt) for zone in mpzp_zones]
    pog_zones = list(pog.zones) if pog is not None else []
    pog_items = [(zone.symbol or zone.type, zone.label, zone.intersection_wkt) for zone in pog_zones]
    parts: list[AreaPart] = []
    for part, geometry in zip(composition.parts, part_geometries, strict=True):
        layers: dict[str, AreaPartLayer] = {}
        for name, items in (("mpzp", mpzp_items), ("pog", pog_items)):
            try:
                layers[name] = _layer(geometry, items, REASON_NO_ZONES if name == "mpzp" else REASON_NOT_RECORDED)
            except (shapely.errors.ShapelyError, ValueError, ValidationError):
                layers[name] = AreaPartLayer(status="unknown", reason_code="BREAKDOWN_FAILED")
        parts.append(part.model_copy(update=layers))
    return composition.model_copy(update={"parts": parts})


def area_composition_from_snapshot(raw: dict[str, Any] | None) -> AreaComposition | None:
    """Skład z zapisu; ``NULL`` (analiza pojedynczej działki) albo zapis niezgodny z kontraktem → ``None``."""
    if raw is None:
        return None
    try:
        return AreaComposition.model_validate(raw)
    except ValidationError:
        return None
