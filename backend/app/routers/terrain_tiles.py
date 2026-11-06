"""Kafle wysokościowe i metadane widoku 3D (BK-801, ADR-032).

``GET /api/v1/map/terrain/metadata`` opisuje kontrakt prezentacji (kodowanie, zakres powiększeń, źródło, wydanie,
jednostki, obszar demonstracyjny, rozróżnienie wysokości terenu i wysokości względnej ekstruzji).
``GET /api/v1/map/terrain/{z}/{x}/{y}.png`` serwuje kafel ``raster-dem`` w kodowaniu Terrarium — wyłącznie dla gmin
korpusu i powiększeń 9–13; poza nimi 404, nie pusty ani płaski kafel.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.core.data_sources import CatalogError, get_catalog
from app.core.rate_limit import rate_limit
from app.core.settings import settings
from app.modules.analysis.application.terrain_tiles import TerrainTileService
from app.modules.analysis.composition import get_terrain_tile_service
from app.modules.analysis.domain.terrain_tiles import (
    REASON_BUDGET_EXHAUSTED,
    REASON_DISABLED,
    REASON_SOURCE_UNAVAILABLE,
    SAMPLE_GRID_SIDE,
    TERRAIN_ENCODING,
    TILE_SIZE_PX,
    VISUALIZATION_LABEL,
    TerrainTileError,
    TileCoord,
)
from app.modules.analysis.infrastructure.terrain_tiles import demo_region_communes

router = APIRouter(prefix="/api/v1/map/terrain", tags=["terrain-3d"])

_terrain_limit = rate_limit(settings.rate_limit_tiles_per_minute)
_metadata_limit = rate_limit(settings.rate_limit_data_per_minute)

_STATUS_BY_REASON: dict[str, int] = {
    REASON_SOURCE_UNAVAILABLE: 503,
    REASON_BUDGET_EXHAUSTED: 429,
}


class TerrainSourceInfo(BaseModel):
    source_id: str
    name: str
    data_provider: str
    license: str
    attribution: str
    access: str
    release: str
    sampling: str


class TerrainHeights(BaseModel):
    terrain: str = Field(description="Co oznacza wysokość terenu w kaflu.")
    extrusion: str = Field(description="Co oznacza wysokość ekstruzji strefy.")
    null_policy: str = Field(description="Jak traktowany jest brak wysokości w planie.")


class TerrainMetadata(BaseModel):
    schema_version: Literal["1.0"] = "1.0"
    enabled: bool
    encoding: Literal["terrarium"] = TERRAIN_ENCODING  # type: ignore[assignment]
    tile_url_template: str
    tile_size: int = TILE_SIZE_PX
    min_zoom: int
    max_zoom: int
    vertical_unit: Literal["m"] = "m"
    vertical_datum: str | None = Field(
        default=None,
        description="Układ wysokościowy nie jest potwierdzony dla usługi REST NMT (potwierdzony tylko dla WCS) — null.",
    )
    sample_grid_side: int = SAMPLE_GRID_SIDE
    exaggeration_default: float = 1.0
    exaggeration_min: float = 1.0
    exaggeration_max: float = 3.0
    pitch_default: int = 60
    pitch_max: int = 75
    label: str = VISUALIZATION_LABEL
    heights: TerrainHeights
    source: TerrainSourceInfo
    demo_communes: list[dict[str, object]]
    demo_region_note: str


def _service() -> TerrainTileService:
    if not settings.terrain_tiles_enabled:
        raise HTTPException(status_code=404, detail={"code": REASON_DISABLED, "message": "Kafle wysokościowe są wyłączone."})
    try:
        return get_terrain_tile_service()
    except CatalogError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": REASON_SOURCE_UNAVAILABLE, "message": "Źródło NMT nie ma potwierdzonego kontraktu w katalogu."},
        ) from exc


@router.get("/metadata", response_model=TerrainMetadata, dependencies=[Depends(_metadata_limit)])
def terrain_metadata(request: Request, response: Response) -> TerrainMetadata:
    entry = get_catalog().get("nmt")
    release = settings.terrain_tiles_release
    min_zoom, max_zoom = 9, 13
    response.headers["Cache-Control"] = "public, max-age=300"
    return TerrainMetadata(
        enabled=settings.terrain_tiles_enabled,
        tile_url_template="/api/v1/map/terrain/{z}/{x}/{y}.png",
        min_zoom=min_zoom,
        max_zoom=max_zoom,
        heights=TerrainHeights(
            terrain=(
                "Wysokość terenu z NMT w metrach, zapisana w kaflu Terrarium (R·256 + G + B/256 − 32768); skala pionowa "
                "(przewyższenie) jest tylko parametrem prezentacji i nie zmienia danych."
            ),
            extrusion=(
                "Wysokość względna ekstruzji strefy: max_building_height_m z planu, liczona od powierzchni terenu "
                "(nie n.p.m.), w metrach; nie jest skalowana przewyższeniem terenu."
            ),
            null_policy=(
                "Brak max_building_height_m w planie nie oznacza wysokości 0 m: strefa nie jest wyciągana i ma osobne "
                "oznaczenie braku parametru."
            ),
        ),
        source=TerrainSourceInfo(
            source_id=entry.source_id,
            name=entry.name,
            data_provider=entry.owner,
            license=entry.license,
            attribution=entry.attribution,
            access="REST GetHByPointList (EPSG:2180, do 500 punktów na zapytanie)",
            release=release,
            sampling=(
                f"Siatka {SAMPLE_GRID_SIDE}×{SAMPLE_GRID_SIDE} punktów NMT na kafel, dwuliniowo przepróbowana do "
                f"{TILE_SIZE_PX}×{TILE_SIZE_PX} px; odstęp punktów NMT maleje z powiększeniem (ok. 160 m przy z13 na szerokości 50°, 8× więcej przy z10)."
            ),
        ),
        demo_communes=demo_region_communes(),
        demo_region_note="Demonstracja ograniczona do gmin korpusu referencyjnego; poza nimi widok pozostaje 2D.",
    )


@router.get(
    "/{z}/{x}/{y}.png",
    dependencies=[Depends(_terrain_limit)],
    responses={200: {"content": {"image/png": {}}}, 404: {}, 429: {}, 503: {}},
)
def terrain_tile(
    z: int,
    x: int,
    y: int,
    request: Request,
    service: Annotated[TerrainTileService, Depends(_service)],
) -> Response:
    try:
        tile = service.get_tile(TileCoord(z, x, y))
    except TerrainTileError as exc:
        status = _STATUS_BY_REASON.get(exc.reason_code, 404)
        headers = {"Retry-After": "30"} if status == 429 else {}
        raise HTTPException(status_code=status, detail={"code": exc.reason_code, "message": str(exc)}, headers=headers) from exc
    headers = {
        "ETag": f'"{tile.etag}"',
        "Cache-Control": "public, max-age=86400",
        "X-Terrain-Source": tile.source_id,
        "X-Terrain-Release": tile.release,
        "X-Terrain-Encoding": tile.encoding,
        "X-Terrain-Cache": "hit" if tile.cached else "miss",
    }
    if request.headers.get("if-none-match") == f'"{tile.etag}"':
        return Response(status_code=304, headers=headers)
    return Response(content=tile.png, media_type="image/png", headers=headers)
