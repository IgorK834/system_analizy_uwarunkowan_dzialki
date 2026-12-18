"""Cienka warstwa HTTP dla plików do pobrania z geometrii analizy: GPX, CSV, TXT, KML, GeoJSON (AU-210)."""

import hashlib
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy.orm import Session

from app.core.access_control import require_analysis_token
from app.core.rate_limit import rate_limit
from app.core.response_headers import SENSITIVE_RESPONSE_HEADERS
from app.core.settings import settings
from app.db.session import get_db
from app.modules.reporting.application.exports import ExportNotSupportedError
from app.schemas.analyze import ErrorResponse
from app.services.analysis_retention import not_found_error, touch_analysis
from app.services.exports import ExportAnalysisNotFoundError, generate_export

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/analyze", tags=["exports"])

# Generowanie pliku odtwarza odpowiedź analizy z bazy, więc podlega temu samemu limitowi co raport.
_export_limit = rate_limit(settings.rate_limit_report_per_minute)


@router.get(
    "/{analysis_id}/export/{export_format}",
    responses={
        200: {
            "content": {
                "application/gpx+xml": {},
                "application/vnd.google-earth.kml+xml": {},
                "text/csv": {},
                "text/plain": {},
                "application/geo+json": {},
            },
            "description": "Plik z obrysem i numerowanymi wierzchołkami zapisanej analizy.",
            "headers": {
                "X-Export-SHA256": {"description": "SHA-256 bajtów pliku.", "schema": {"type": "string"}},
            },
        },
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
    dependencies=[Depends(_export_limit), Depends(require_analysis_token)],
    description=(
        "Zwraca obrys i numerowane wierzchołki zapisanej analizy w formacie GPX, CSV, TXT, KML albo GeoJSON "
        "(AU-210). Plik powstaje wyłącznie ze snapshotu analizy — bez ponownego odpytywania źródeł. ``crs=4326`` "
        "(domyślnie) lub ``crs=2180``; GPX i KML są zdefiniowane tylko w WGS84, więc ``crs=2180`` dla nich to 422 "
        "z podpowiedzią. Wymaga tokenu dostępu (nagłówek ``X-Analysis-Token`` albo parametr ``access_token``)."
    ),
)
def get_analysis_export(
    export_format: Annotated[
        Literal["gpx", "csv", "txt", "kml", "geojson"],
        Path(description="Format pliku: gpx, csv, txt, kml albo geojson."),
    ],
    analysis_id: Annotated[int, Path(gt=0, description="Identyfikator zapisanej analizy.", examples=[123])],
    crs: Annotated[
        int,
        Query(description="Układ współrzędnych pliku: 4326 (WGS84) albo 2180 (PUWG 1992); inna wartość to 422."),
    ] = 4326,
    db: Session = Depends(get_db),
) -> Response:
    try:
        export = generate_export(analysis_id, export_format, crs, db)
    except ExportAnalysisNotFoundError as exc:
        raise not_found_error(db, analysis_id) from exc
    except ExportNotSupportedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    touch_analysis(db, analysis_id)
    # Nazwa pliku składa się z liczby z walidowanej ścieżki i stałych nazw, więc Content-Disposition jest bezpieczny.
    filename = f"analiza_{analysis_id}_{export.name}"
    return Response(
        content=export.data,
        media_type=export.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-SHA256": hashlib.sha256(export.data).hexdigest(),
            "X-Content-Type-Options": "nosniff",
            **SENSITIVE_RESPONSE_HEADERS,
        },
    )
