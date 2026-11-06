"""Domena kafli wysokościowych (raster-dem) dla widoku 3D (BK-801).

Czysty Python (bez HTTP, ORM i GIS): geometria kafli Web Mercator, kodek **Terrarium**, resampling dwuliniowy oraz
reguły dopuszczające kafel (zakres powiększeń, obszar demonstracyjny).

Jawne rozróżnienie wysokości (kontrakt BK-801):

* **wysokość terenu** — metry nad poziomem odniesienia usługi NMT, zapisana w kaflu Terrarium
  (``elevation_m = R·256 + G + B/256 − 32768``); skala pionowa ``exaggeration`` jest wyłącznie parametrem prezentacji;
* **wysokość względna ekstruzji** — ``max_building_height_m`` strefy planu, odkładana od terenu; to parametr planu,
  nie bryła inwestycji ani dopuszczalna wysokość konkretnej działki.

Brak danych nie jest wysokością 0: kafel z choćby jednym brakującym punktem jest odrzucany (``incomplete``), a nie
uzupełniany zerem ani sąsiednią wartością.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

TERRAIN_ENCODING: Final[str] = "terrarium"
TILE_SIZE_PX: Final[int] = 256
MIN_ZOOM: Final[int] = 9
MAX_ZOOM: Final[int] = 13
# Siatka próbek na kafel (n × n punktów NMT), później dwuliniowo przepróbowana do 256 × 256 px.
SAMPLE_GRID_SIDE: Final[int] = 21
# Zakres wartości kodowalnych w Terrarium [m].
TERRARIUM_MIN_M: Final[float] = -32768.0
TERRARIUM_MAX_M: Final[float] = 32767.99609375  # 32768 − 1/256
# Rozsądny zakres wysokości terenu Polski [m] — wartość poza nim to błąd odpowiedzi usługi, nie rzeźba.
POLAND_MIN_PLAUSIBLE_M: Final[float] = -50.0
POLAND_MAX_PLAUSIBLE_M: Final[float] = 2600.0

WEB_MERCATOR_HALF_CIRCUMFERENCE_M: Final[float] = 20037508.342789244

REASON_ZOOM_OUT_OF_RANGE: Final[str] = "TERRAIN_ZOOM_OUT_OF_RANGE"
REASON_OUTSIDE_DEMO_REGION: Final[str] = "TERRAIN_OUTSIDE_DEMO_REGION"
REASON_INCOMPLETE: Final[str] = "TERRAIN_TILE_INCOMPLETE"
REASON_IMPLAUSIBLE: Final[str] = "TERRAIN_VALUE_IMPLAUSIBLE"
REASON_SOURCE_UNAVAILABLE: Final[str] = "TERRAIN_SOURCE_UNAVAILABLE"
REASON_BUDGET_EXHAUSTED: Final[str] = "TERRAIN_FETCH_BUDGET_EXHAUSTED"
REASON_DISABLED: Final[str] = "TERRAIN_TILES_DISABLED"

VISUALIZATION_LABEL: Final[str] = (
    "Wizualizacja parametrów planu (maksymalna wysokość zabudowy strefy) na modelu terenu NMT. "
    "To nie jest bryła inwestycji ani wysokość dopuszczalna na wskazanej działce."
)


class TerrainTileError(Exception):
    """Błąd kafla z kodem przyczyny; nigdy nie jest zamieniany na płaski teren."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class TileCoord:
    z: int
    x: int
    y: int

    def validate(self) -> None:
        if not 0 <= self.z <= 30:
            raise TerrainTileError(REASON_ZOOM_OUT_OF_RANGE, "Nieprawidłowy poziom powiększenia.")
        limit = 1 << self.z
        if not (0 <= self.x < limit and 0 <= self.y < limit):
            raise TerrainTileError(REASON_OUTSIDE_DEMO_REGION, "Współrzędne kafla poza siatką.")


def tile_bounds_3857(coord: TileCoord) -> tuple[float, float, float, float]:
    """Obwiednia kafla (min_x, min_y, max_x, max_y) w EPSG:3857; ``y`` kafla rośnie na południe."""
    size = 2 * WEB_MERCATOR_HALF_CIRCUMFERENCE_M / (1 << coord.z)
    min_x = -WEB_MERCATOR_HALF_CIRCUMFERENCE_M + coord.x * size
    max_y = WEB_MERCATOR_HALF_CIRCUMFERENCE_M - coord.y * size
    return (min_x, max_y - size, min_x + size, max_y)


def tile_bounds_lonlat(coord: TileCoord) -> tuple[float, float, float, float]:
    """Obwiednia kafla (west, south, east, north) w stopniach EPSG:4326."""
    n = 1 << coord.z
    west = coord.x / n * 360.0 - 180.0
    east = (coord.x + 1) / n * 360.0 - 180.0
    north = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * coord.y / n))))
    south = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (coord.y + 1) / n))))
    return (west, south, east, north)


def ground_resolution_m(coord: TileCoord, latitude_deg: float) -> float:
    """Rozmiar piksela kafla na gruncie [m] na danej szerokości."""
    return 2 * WEB_MERCATOR_HALF_CIRCUMFERENCE_M * math.cos(math.radians(latitude_deg)) / (TILE_SIZE_PX * (1 << coord.z))


def sample_spacing_m(coord: TileCoord, latitude_deg: float, side: int = SAMPLE_GRID_SIDE) -> float:
    """Odstęp między punktami NMT użytymi do kafla [m] — rzeczywista rozdzielczość wejściowa, nie piksela PNG."""
    return ground_resolution_m(coord, latitude_deg) * TILE_SIZE_PX / (side - 1)


def sample_points_3857(coord: TileCoord, side: int = SAMPLE_GRID_SIDE) -> list[tuple[float, float]]:
    """Punkty próbkowania (x, y) EPSG:3857, wiersz po wierszu od północy (jak piksele obrazu), włącznie z krawędziami."""
    min_x, min_y, max_x, max_y = tile_bounds_3857(coord)
    points: list[tuple[float, float]] = []
    for row in range(side):
        y = max_y - (max_y - min_y) * row / (side - 1)
        for col in range(side):
            x = min_x + (max_x - min_x) * col / (side - 1)
            points.append((x, y))
    return points


def encode_terrarium(elevation_m: float) -> tuple[int, int, int]:
    """Wysokość [m] → (R, G, B) w kodowaniu Terrarium; wartość spoza zakresu to błąd, nie obcięcie."""
    if not TERRARIUM_MIN_M <= elevation_m <= TERRARIUM_MAX_M:
        raise TerrainTileError(REASON_IMPLAUSIBLE, f"Wysokość {elevation_m} m poza zakresem Terrarium.")
    shifted = elevation_m + 32768.0
    red = int(shifted // 256)
    green = int(shifted % 256)
    blue = int((shifted - math.floor(shifted)) * 256)
    return red, green, blue


def decode_terrarium(red: int, green: int, blue: int) -> float:
    """(R, G, B) → wysokość [m]: ``R·256 + G + B/256 − 32768``."""
    return red * 256.0 + green + blue / 256.0 - 32768.0


def validate_samples(samples: Sequence[float | None], side: int = SAMPLE_GRID_SIDE) -> list[float]:
    """Zwraca kompletną, wiarygodną siatkę albo podnosi ``TerrainTileError`` (brak ≠ 0 m)."""
    if len(samples) != side * side:
        raise TerrainTileError(REASON_INCOMPLETE, "Źródło zwróciło niepełną siatkę wysokości.")
    values: list[float] = []
    for value in samples:
        if value is None or isinstance(value, bool) or not math.isfinite(value):
            raise TerrainTileError(REASON_INCOMPLETE, "Brak wysokości w co najmniej jednym punkcie kafla.")
        if not POLAND_MIN_PLAUSIBLE_M <= value <= POLAND_MAX_PLAUSIBLE_M:
            raise TerrainTileError(REASON_IMPLAUSIBLE, f"Wysokość {value} m poza wiarygodnym zakresem dla Polski.")
        values.append(float(value))
    return values


def resample_bilinear(values: Sequence[float], side: int = SAMPLE_GRID_SIDE, size: int = TILE_SIZE_PX) -> list[float]:
    """Dwuliniowe przepróbowanie siatki ``side × side`` do ``size × size`` (środki pikseli; krawędzie = próbki brzegowe)."""
    out: list[float] = []
    scale = (side - 1) / (size - 1)
    for row in range(size):
        fy = row * scale
        y0 = min(int(fy), side - 2)
        ty = fy - y0
        for col in range(size):
            fx = col * scale
            x0 = min(int(fx), side - 2)
            tx = fx - x0
            top = values[y0 * side + x0] * (1 - tx) + values[y0 * side + x0 + 1] * tx
            bottom = values[(y0 + 1) * side + x0] * (1 - tx) + values[(y0 + 1) * side + x0 + 1] * tx
            out.append(top * (1 - ty) + bottom * ty)
    return out


def terrarium_rgb_bytes(elevations: Sequence[float]) -> bytes:
    """Bajty RGB (3 na piksel) kafla Terrarium dla płaskiej listy wysokości."""
    buffer = bytearray(len(elevations) * 3)
    for index, value in enumerate(elevations):
        buffer[index * 3 : index * 3 + 3] = bytes(encode_terrarium(value))
    return bytes(buffer)


@dataclass(frozen=True)
class DemoRegion:
    """Obszar demonstracyjny: obwiednie gmin korpusu (EPSG:4326) — nie cały kraj."""

    boxes: tuple[tuple[str, tuple[float, float, float, float]], ...]

    def teryts_intersecting(self, coord: TileCoord) -> tuple[str, ...]:
        west, south, east, north = tile_bounds_lonlat(coord)
        return tuple(
            teryt
            for teryt, (b_west, b_south, b_east, b_north) in self.boxes
            if not (east < b_west or west > b_east or north < b_south or south > b_north)
        )


def ensure_servable(coord: TileCoord, region: DemoRegion, *, min_zoom: int = MIN_ZOOM, max_zoom: int = MAX_ZOOM) -> None:
    """Dopuszcza kafel tylko w zakresie powiększeń i na obszarze demonstracyjnym; inaczej ``TerrainTileError``."""
    coord.validate()
    if not min_zoom <= coord.z <= max_zoom:
        raise TerrainTileError(REASON_ZOOM_OUT_OF_RANGE, f"Dozwolone powiększenia {min_zoom}–{max_zoom}.")
    if not region.teryts_intersecting(coord):
        raise TerrainTileError(REASON_OUTSIDE_DEMO_REGION, "Kafel poza gminami korpusu demonstracyjnego.")


def extrusion_height_m(max_building_height_m: float | None) -> float | None:
    """Wysokość względna ekstruzji [m]; ``None`` (brak wartości w planie) NIE jest wysokością 0.

    Zwraca ``None`` dla braku, wartości ujemnej, nieskończonej lub nieliczbowej — strefa bez wysokości nie jest
    wyciągana, a UI oznacza ją osobno jako „brak parametru w planie”.
    """
    if max_building_height_m is None or isinstance(max_building_height_m, bool):
        return None
    if not math.isfinite(max_building_height_m) or max_building_height_m < 0:
        return None
    return float(max_building_height_m)
