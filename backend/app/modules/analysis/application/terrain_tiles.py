"""Przypadek użycia: kafel wysokościowy Terrarium dla widoku 3D (BK-801).

Kafle są budowane z lokalnie przypiętego, dozwolonego źródła NMT (port ``ElevationPointSource``) tylko dla obszaru
demonstracyjnego i ograniczonego zakresu powiększeń. Gotowy kafel trafia do magazynu przypiętego do ``release``;
budowa kafla poza magazynem zużywa budżet pobrań (``FetchBudget``), dzięki czemu nie powstają nieograniczone zapytania
do usługi publicznej. Brak danych zwraca błąd z kodem przyczyny — nigdy kafel z zerami.
"""

from __future__ import annotations

import hashlib
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from app.modules.analysis.domain.terrain_tiles import (
    MAX_ZOOM,
    MIN_ZOOM,
    REASON_BUDGET_EXHAUSTED,
    REASON_SOURCE_UNAVAILABLE,
    SAMPLE_GRID_SIDE,
    TERRAIN_ENCODING,
    TILE_SIZE_PX,
    DemoRegion,
    TerrainTileError,
    TileCoord,
    ensure_servable,
    resample_bilinear,
    sample_points_3857,
    terrarium_rgb_bytes,
    validate_samples,
)


class ElevationPointSource(Protocol):
    """Źródło wysokości punktów (EPSG:3857 → wysokość [m] albo ``None`` bez danych)."""

    source_id: str
    vertical_unit: str

    def heights(self, points_3857: Sequence[tuple[float, float]]) -> list[float | None]:
        """Wysokości w kolejności punktów; ``TerrainTileError`` przy awarii usługi (nie zera)."""
        ...


class TileStore(Protocol):
    """Magazyn gotowych kafli PNG przypiętych do wydania źródła."""

    def get(self, coord: TileCoord) -> bytes | None: ...

    def put(self, coord: TileCoord, png: bytes) -> None: ...


class PngEncoder(Protocol):
    def __call__(self, rgb: bytes, size: int) -> bytes: ...


@dataclass(frozen=True)
class TerrainTile:
    coord: TileCoord
    png: bytes
    etag: str
    cached: bool
    release: str
    source_id: str
    encoding: str = TERRAIN_ENCODING


class FetchBudget:
    """Okno przesuwne: najwyżej ``limit`` budów kafli spoza magazynu w ``window_seconds``."""

    def __init__(self, limit: int, window_seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit i window_seconds muszą być dodatnie.")
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._events: deque[float] = deque()

    def try_acquire(self) -> bool:
        now = self._clock()
        while self._events and now - self._events[0] >= self._window:
            self._events.popleft()
        if len(self._events) >= self._limit:
            return False
        self._events.append(now)
        return True


DEFAULT_RELEASE: Final[str] = "gugik-nmt-rest"


class TerrainTileService:
    """Buduje i serwuje kafle ``raster-dem`` w kodowaniu Terrarium."""

    def __init__(
        self,
        source: ElevationPointSource,
        store: TileStore,
        region: DemoRegion,
        png_encoder: PngEncoder,
        *,
        release: str,
        budget: FetchBudget,
        min_zoom: int = MIN_ZOOM,
        max_zoom: int = MAX_ZOOM,
    ) -> None:
        self._source = source
        self._store = store
        self._region = region
        self._encode_png = png_encoder
        self._release = release
        self._budget = budget
        self._min_zoom = min_zoom
        self._max_zoom = max_zoom

    @property
    def release(self) -> str:
        return self._release

    @property
    def source_id(self) -> str:
        return self._source.source_id

    @property
    def region(self) -> DemoRegion:
        return self._region

    @property
    def zoom_range(self) -> tuple[int, int]:
        return self._min_zoom, self._max_zoom

    def get_tile(self, coord: TileCoord) -> TerrainTile:
        ensure_servable(coord, self._region, min_zoom=self._min_zoom, max_zoom=self._max_zoom)
        cached = self._store.get(coord)
        if cached is not None:
            return self._tile(coord, cached, cached=True)
        if not self._budget.try_acquire():
            raise TerrainTileError(REASON_BUDGET_EXHAUSTED, "Wyczerpano budżet pobrań kafli NMT; spróbuj za chwilę.")
        try:
            samples = self._source.heights(sample_points_3857(coord, SAMPLE_GRID_SIDE))
        except TerrainTileError:
            raise
        except Exception as exc:  # noqa: BLE001 - awaria adaptera to niedostępność źródła, nie płaski teren
            raise TerrainTileError(REASON_SOURCE_UNAVAILABLE, "Źródło NMT nie odpowiedziało poprawnie.") from exc
        values = validate_samples(samples, SAMPLE_GRID_SIDE)
        png = self._encode_png(terrarium_rgb_bytes(resample_bilinear(values, SAMPLE_GRID_SIDE, TILE_SIZE_PX)), TILE_SIZE_PX)
        self._store.put(coord, png)
        return self._tile(coord, png, cached=False)

    def _tile(self, coord: TileCoord, png: bytes, *, cached: bool) -> TerrainTile:
        etag = hashlib.sha256(self._release.encode() + b"\0" + png).hexdigest()[:32]
        return TerrainTile(coord, png, etag, cached, self._release, self._source.source_id)
