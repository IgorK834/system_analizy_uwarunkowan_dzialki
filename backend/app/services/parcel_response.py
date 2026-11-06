"""Budowa ``ParcelGeometryResponse`` z geometrii EPSG:2180 — jedna ścieżka dla analizy świeżej i odczytu z cache.

Analiza liczona od zera (``analysis_orchestrator``) i odtwarzana z zapisu (``persistence``) muszą dawać tę samą
geometrię, metryki i tabelę wierzchołków, więc obie wołają ``build_parcel_geometry_response``.
"""

from __future__ import annotations

from typing import Literal

from shapely.geometry.base import BaseGeometry

from app.schemas.analyze import (
    BOUNDARY_POINTS_API_LIMIT,
    BoundaryPoint,
    BoundaryPointsTable,
    GeometryMetrics,
    ParcelGeometryResponse,
)
from app.schemas.source import SourceMetadata
from app.services.geojson import buildable_area_geometry_to_geojson, parcel_geometry_to_geojson
from app.services.geometry import (
    ParcelGeometryMetrics,
    TechnicalSetbackResult,
    boundary_points,
    calculate_geometry_metrics,
    calculate_technical_setback,
)

GeometryKind = Literal["parcel", "parcels", "polygon"]

_ANNOTATIONS: dict[str, str] = {
    "parcel": (
        "Wierzchołki obrysu działki z geometrii ULDK (stan na dzień pobrania). To nie są numerowane punkty graniczne "
        "z rejestru EGiB — numeracja jest kolejna w obrębie obrysu. Układ EPSG:2180 (x — wschód, y — północ) i WGS84."
    ),
    "parcels": (
        "Wierzchołki obrysu sumy geometrii działek z ULDK (stan na dzień pobrania), po scaleniu granic wspólnych. "
        "To nie są numerowane punkty graniczne z rejestru EGiB. Układ EPSG:2180 (x — wschód, y — północ) i WGS84."
    ),
    "polygon": (
        "Wierzchołki obrysu wielokąta wskazanego przez użytkownika, przeliczone z WGS84 do EPSG:2180 i zaokrąglone do "
        "1 cm. Obrys nie jest granicą działki ewidencyjnej. Układ EPSG:2180 (x — wschód, y — północ) i WGS84."
    ),
}


def metrics_response(metrics: ParcelGeometryMetrics) -> GeometryMetrics:
    return GeometryMetrics(
        area_sqm=metrics.area_sqm,
        area_ha=metrics.area_ha,
        perimeter_m=metrics.perimeter_m,
        is_valid=metrics.is_valid,
        geometry_repaired=metrics.geometry_repaired,
        length_m=metrics.length_m,
        width_m=metrics.width_m,
        shape_factor=metrics.shape_factor,
    )


def build_boundary_table(
    geometry: BaseGeometry,
    source: SourceMetadata,
    *,
    repaired: bool,
    kind: GeometryKind = "parcel",
) -> BoundaryPointsTable:
    """Tabela wierzchołków obrysu; ``points`` jest przycięte do ``BOUNDARY_POINTS_API_LIMIT`` z flagą ``truncated``."""
    points = boundary_points(geometry)
    rings = {(point.part, point.ring) for point in points}
    shown = points[:BOUNDARY_POINTS_API_LIMIT]
    return BoundaryPointsTable(
        point_count=len(points),
        ring_count=len(rings),
        truncated=len(shown) < len(points),
        geometry_state="repaired" if repaired else "valid",
        source_name=source.source_name,
        fetched_at=source.fetched_at,
        annotation=_ANNOTATIONS[kind],
        points=[
            BoundaryPoint(
                number=point.number,
                part=point.part,
                ring=point.ring,
                x_2180_m=point.x_m,
                y_2180_m=point.y_m,
                lon=point.lon,
                lat=point.lat,
                segment_length_m=point.segment_length_m,
            )
            for point in shown
        ],
    )


def build_parcel_geometry_response(
    parcel_identifier: str,
    geometry: BaseGeometry,
    source: SourceMetadata,
    *,
    metrics: ParcelGeometryMetrics | None = None,
    setback: TechnicalSetbackResult | None = None,
    kind: GeometryKind = "parcel",
) -> ParcelGeometryResponse:
    """Geometria, metryki, obszar po odsunięciu i tabela wierzchołków dla geometrii w EPSG:2180."""
    metrics = metrics or calculate_geometry_metrics(geometry)
    setback = setback or calculate_technical_setback(geometry)
    return ParcelGeometryResponse(
        parcel_identifier=parcel_identifier,
        geometry_geojson=parcel_geometry_to_geojson(geometry, parcel_identifier),
        metrics=metrics_response(metrics),
        source=source,
        # Techniczne odsunięcie od granicy, nie ostateczna linia zabudowy z MPZP. Gdy bufor ujemny zredukował obszar do
        # zera, geometria jest pusta i nie ma sensu wysyłać jej jako warstwy mapowej.
        buildable_area_geojson=(
            buildable_area_geometry_to_geojson(setback.buildable_geometry, setback.setback_m)
            if not setback.buildable_geometry.is_empty and setback.buildable_area_sqm > 0.0
            else None
        ),
        boundary=build_boundary_table(geometry, source, repaired=metrics.geometry_repaired, kind=kind),
    )
