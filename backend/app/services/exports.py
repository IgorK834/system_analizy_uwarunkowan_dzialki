"""Pliki do pobrania (GPX, CSV, TXT, KML, GeoJSON) generowane ze snapshotu zapisanej analizy (AU-210).

Serwis składa ``ExportSource`` z geometrii zapisanej w ``parcels`` (EPSG:2180), metryk i źródła z odtworzonej
odpowiedzi analizy; same pliki buduje czysta logika z ``modules.reporting.application.exports``. Nie odpytuje żadnego
źródła zewnętrznego, więc ten sam snapshot daje te same bajty.
"""

from __future__ import annotations

from datetime import datetime

from geoalchemy2.shape import to_shape
from shapely.geometry.base import BaseGeometry
from sqlalchemy.orm import Session

from app.models.analysis import Analysis
from app.modules.reporting.application.exports import (
    ExportFile,
    ExportPoint,
    ExportRing,
    ExportSource,
    build_all_exports,
    build_export,
)
from app.schemas.analyze import AnalyzeResponse
from app.services.geometry import boundary_points, boundary_rings, calculate_geometry_metrics
from app.services.persistence import build_analyze_response_from_analysis


class ExportAnalysisNotFoundError(Exception):
    """Analiza o podanym identyfikatorze nie istnieje."""


def build_export_source(analysis_id: int, db: Session) -> ExportSource:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None or analysis.parcel is None:
        raise ExportAnalysisNotFoundError(f"Analiza o identyfikatorze {analysis_id} nie istnieje.")
    return export_source_from(analysis, build_analyze_response_from_analysis(analysis, db))


def export_source_from(analysis: Analysis, response: AnalyzeResponse) -> ExportSource:
    """Dane plików z zapisanej geometrii (EPSG:2180) i odtworzonej odpowiedzi analizy."""
    parcel = response.parcel
    if parcel is None or analysis.parcel is None:  # pragma: no cover - odpowiedź z zapisu zawsze niesie działkę
        raise ExportAnalysisNotFoundError(f"Analiza {analysis.id} nie ma zapisanej geometrii.")
    composition = response.area_composition
    return export_source_for_geometry(
        to_shape(analysis.parcel.geometry),
        analysis_id=analysis.id,
        identifier=parcel.parcel_identifier,
        title=composition.display_name if composition is not None else parcel.parcel_identifier,
        source_name=parcel.source.source_name,
        fetched_at=parcel.source.fetched_at,
        analyzed_at=response.analyzed_at,
        annotation=parcel.boundary.annotation if parcel.boundary is not None else "",
    )


def export_source_for_geometry(
    geometry: BaseGeometry,
    *,
    analysis_id: int,
    identifier: str,
    title: str,
    source_name: str,
    fetched_at: datetime | None,
    analyzed_at: datetime,
    annotation: str,
) -> ExportSource:
    """``ExportSource`` z geometrii w EPSG:2180: metryki, numerowane wierzchołki i pierścienie w obu układach."""
    metrics = calculate_geometry_metrics(geometry)
    return ExportSource(
        analysis_id=analysis_id,
        identifier=identifier,
        title=title,
        source_name=source_name,
        fetched_at=fetched_at,
        analyzed_at=analyzed_at,
        geometry_state="repaired" if metrics.geometry_repaired else "valid",
        annotation=annotation,
        area_sqm=metrics.area_sqm,
        perimeter_m=metrics.perimeter_m,
        length_m=metrics.length_m,
        width_m=metrics.width_m,
        shape_factor=metrics.shape_factor,
        points=tuple(
            ExportPoint(
                number=point.number,
                part=point.part,
                ring=point.ring,
                x=point.x_m,
                y=point.y_m,
                lon=point.lon,
                lat=point.lat,
                segment_length_m=point.segment_length_m,
            )
            for point in boundary_points(geometry)
        ),
        rings=tuple(
            ExportRing(part=ring.part, ring=ring.ring, coords_2180=ring.coords_2180, coords_4326=ring.coords_4326)
            for ring in boundary_rings(geometry)
        ),
    )


def generate_export(analysis_id: int, fmt: str, crs: int, db: Session) -> ExportFile:
    """Plik ``fmt`` w układzie ``crs``; zgłasza ``ExportAnalysisNotFoundError`` i ``ExportNotSupportedError``."""
    return build_export(build_export_source(analysis_id, db), fmt, crs)


def generate_all_exports(source: ExportSource) -> tuple[ExportFile, ...]:
    return build_all_exports(source)
