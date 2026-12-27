"""Raster NMT złożony z części: wysokości okna na dysku, pochodne liczone pasami wierszy.

Pamięć procesu zależy od rozmiaru pasa i części, nie działki: wysokości okna i wartości pośrednie
(gradienty, azymuty) leżą w plikach tymczasowych. Wyniki są identyczne z liczonymi przez domenę na jednym
rastrze — te same działania zmiennoprzecinkowe w tej samej kolejności, funkcje transcendentalne z ``math``
(nie z numpy), sumy przez ``math.fsum`` po wszystkich wartościach, a mediana i P90 z dokładnych statystyk
pozycyjnych (R-7), wyznaczanych bez wczytywania całego zbioru.
"""

from __future__ import annotations

import math
import mmap
import tempfile
from itertools import chain, repeat
from pathlib import Path
from types import TracebackType
from typing import Callable, Final, Iterable, Iterator, Sequence

import numpy as np

from app.modules.analysis.application.terrain import ParcelFootprint
from app.modules.analysis.domain import earthworks as ew
from app.modules.analysis.domain.terrain import (
    FLAT_THRESHOLD_PCT,
    SLOPE_CLASSES,
    ElevationGrid,
    SlopeStatistics,
    TerrainDerivatives,
    TerrainProfile,
    aspect_from_gradient,
    aspect_summary_from_sums,
    horn_gradient,
    percentile_linear,
    round_value,
    sample_profile,
    slope_classes_from_counts,
)
from app.modules.analysis.domain.terrain_sunlight import (
    SeasonalSunlight,
    sample_indices,
    sunlight_for_samples,
)
from app.shared.geometry import BoundingBox

# Liczba pikseli przetwarzanych naraz (pas wierszy rastra albo porcja wartości z pliku).
BAND_PIXELS: Final[int] = 250_000
_EMPTY: Final[np.ndarray] = np.empty(0)


class _ValueFile:
    """Dopisywane tablice jednego typu; odczyt porcjami."""

    def __init__(self, path: Path, dtype: type) -> None:
        self._path = path
        self._dtype = np.dtype(dtype)
        self.count = 0
        self._handle = path.open("wb")

    def append(self, values: np.ndarray) -> None:
        self._handle.write(np.ascontiguousarray(values, dtype=self._dtype).tobytes())
        self.count += len(values)

    def chunks(self, size: int) -> Iterator[np.ndarray]:
        self._handle.flush()
        with self._path.open("rb") as handle:
            while raw := handle.read(size * self._dtype.itemsize):
                yield np.frombuffer(raw, dtype=self._dtype)

    def take(self, positions: list[int]) -> list[int]:
        """Wartości z podanych pozycji (liczby całkowite)."""
        self._handle.flush()
        result: list[int] = []
        with self._path.open("rb") as handle:
            for position in positions:
                handle.seek(position * self._dtype.itemsize)
                result.append(int(np.frombuffer(handle.read(self._dtype.itemsize), dtype=self._dtype)[0]))
        return result

    def close(self) -> None:
        self._handle.close()


class _Values(Sequence[float | None]):
    """Płaska sekwencja wysokości dla funkcji domeny: NaN z pliku to ``None``."""

    def __init__(self, view: "memoryview[float]") -> None:
        self._view = view

    def __len__(self) -> int:
        return len(self._view)

    def __getitem__(self, index: int) -> float | None:  # type: ignore[override]  # tylko dostęp po indeksie
        value = self._view[index]
        return None if value != value else value


class _MosaicGrid:
    """Widok ``HeightGrid`` na plik wysokości całego okna."""

    def __init__(self, window: BoundingBox, resolution: float, width: int, height: int, view: "memoryview[float]") -> None:
        self.width = width
        self.height = height
        self.origin_x = window.min_x
        self.origin_y = window.max_y
        self.resolution = resolution
        self.values: Sequence[float | None] = _Values(view)

    def value(self, col: int, row: int) -> float | None:
        return self.values[row * self.width + col]


def order_statistic(chunks: Callable[[], Iterable[np.ndarray]], rank: int, limit: int = BAND_PIXELS) -> float:
    """``rank``-ta (od 0) najmniejsza z nieujemnych liczb, dokładnie i w ograniczonej pamięci.

    Dla nieujemnych liczb IEEE 754 kolejność wzorców bitów jest kolejnością liczb, więc kolejne przebiegi
    zawężają przedział o 16 bitów, aż zbiór kandydatów zmieści się w ``limit``.
    """
    prefix, shift = 0, 64
    while shift > 0:
        shift -= 16
        histogram = np.zeros(1 << 16, dtype=np.int64)
        for chunk in chunks():
            bits = chunk.view(np.uint64)
            if shift < 48:
                bits = bits[(bits >> np.uint64(shift + 16)) == np.uint64(prefix)]
            histogram += np.bincount(((bits >> np.uint64(shift)) & np.uint64(0xFFFF)).astype(np.int64), minlength=1 << 16)
        cumulative = np.cumsum(histogram)
        bucket = int(np.searchsorted(cumulative, rank, side="right"))
        rank -= int(cumulative[bucket - 1]) if bucket else 0
        prefix = (prefix << 16) | bucket
        if shift and int(histogram[bucket]) <= limit:
            candidates = np.concatenate(
                [chunk[(chunk.view(np.uint64) >> np.uint64(shift)) == np.uint64(prefix)] for chunk in chunks()]
            )
            return float(np.partition(candidates, rank)[rank])
    return float(np.array([prefix], dtype=np.uint64).view(np.float64)[0])


def _fsum(chunks: Iterable[np.ndarray]) -> float:
    return math.fsum(chain.from_iterable(chunk.tolist() for chunk in chunks))


class DiskReliefMosaic:
    """Port ``ReliefMosaic``: menedżer kontekstu z plikami tymczasowymi usuwanymi na wyjściu."""

    def __init__(self, window: BoundingBox, resolution: float) -> None:
        self._window = window
        self._resolution = resolution
        self._width = round((window.max_x - window.min_x) / resolution)
        self._height = round((window.max_y - window.min_y) / resolution)
        self._parcel_pixels = 0

    def __enter__(self) -> "DiskReliefMosaic":
        self._directory = tempfile.TemporaryDirectory(prefix="nmt-mosaic-")
        root = Path(self._directory.name)
        path = root / "heights.f64"
        with path.open("wb") as handle:
            blank = np.full(self._width, np.nan).tobytes()
            for _ in range(self._height):
                handle.write(blank)
        with path.open("r+b") as handle:
            self._mapping = mmap.mmap(handle.fileno(), 0)
        self._heights = np.frombuffer(self._mapping, dtype=np.float64).reshape(self._height, self._width)
        self._grid = _MosaicGrid(
            self._window, self._resolution, self._width, self._height, memoryview(self._mapping).cast("d")
        )
        self._measured = _ValueFile(root / "measured.i64", np.int64)  # indeksy pikseli działki z wysokością
        self._z = _ValueFile(root / "z.f64", np.float64)
        self._valid = _ValueFile(root / "valid.i64", np.int64)  # indeksy pikseli z pełnym oknem 3×3
        self._magnitude = _ValueFile(root / "magnitude.f64", np.float64)
        self._sines = _ValueFile(root / "sin.f64", np.float64)
        self._cosines = _ValueFile(root / "cos.f64", np.float64)
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        for item in (self._measured, self._z, self._valid, self._magnitude, self._sines, self._cosines):
            item.close()
        # Mapowanie zwalnia odśmiecacz po zniknięciu widoków; plik można usunąć od razu.
        del self._heights, self._grid, self._mapping
        self._directory.cleanup()

    def write(self, grid: ElevationGrid) -> None:
        col = round((grid.origin_x - self._window.min_x) / self._resolution)
        row = round((self._window.max_y - grid.origin_y) / self._resolution)
        values = np.fromiter(
            (math.nan if value is None else value for value in grid.values), np.float64, grid.width * grid.height
        )
        self._heights[row : row + grid.height, col : col + grid.width] = values.reshape(grid.height, grid.width)

    def derivatives(self, footprint: ParcelFootprint, checkpoint: Callable[[], None]) -> TerrainDerivatives:
        width, height, resolution = self._width, self._height, self._resolution
        xs = self._window.min_x + (np.arange(width) + 0.5) * resolution
        band = max(1, BAND_PIXELS // width)
        class_counts = [0] * len(SLOPE_CLASSES)
        sector_counts = np.zeros(8, dtype=np.int64)
        nodata = 0
        self._parcel_pixels = 0
        for first in range(0, height, band):
            checkpoint()
            last = min(first + band, height)
            rows = last - first
            # Pas z marginesem jednego piksela; poza rastrem NaN, więc brzeg nie ma pochodnej.
            block = np.full((rows + 2, width + 2), np.nan)
            low, high = max(first - 1, 0), min(last + 1, height)
            block[low - first + 1 : high - first + 1, 1:-1] = self._heights[low:high]
            ys = self._window.max_y - (np.arange(first, last) + 0.5) * resolution
            mask = np.asarray(footprint.intersects_xy(np.tile(xs, rows), np.repeat(ys, width))).reshape(rows, width)
            z = block[1:-1, 1:-1]
            measured = mask & ~np.isnan(z)
            self._parcel_pixels += int(mask.sum())
            nodata += int((mask & np.isnan(z)).sum())
            self._measured.append(np.flatnonzero(measured) + first * width)
            self._z.append(z[measured])

            a, b, c = block[:-2, :-2], block[:-2, 1:-1], block[:-2, 2:]
            d, f = block[1:-1, :-2], block[1:-1, 2:]
            g, h, i = block[2:, :-2], block[2:, 1:-1], block[2:, 2:]
            scale = 8.0 * resolution
            east = ((c + 2.0 * f + i) - (a + 2.0 * d + g)) / scale
            north = ((a + 2.0 * b + c) - (g + 2.0 * h + i)) / scale
            valid = measured & ~np.isnan(east) & ~np.isnan(north)
            de, dn = east[valid], north[valid]
            magnitude = np.fromiter(map(math.hypot, de.tolist(), dn.tolist()), np.float64, len(de))
            self._valid.append(np.flatnonzero(valid) + first * width)
            self._magnitude.append(magnitude)

            percent = 100.0 * magnitude
            for index, definition in enumerate(SLOPE_CLASSES):
                inside = percent >= definition.min_pct
                if definition.max_pct is not None:
                    inside &= percent < definition.max_pct
                class_counts[index] += int(inside.sum())
            sloped = percent >= FLAT_THRESHOLD_PCT
            azimuth = np.fromiter(
                map(aspect_from_gradient, de[sloped].tolist(), dn[sloped].tolist()), np.float64, int(sloped.sum())
            )
            sectors = np.floor_divide(np.mod(azimuth + 22.5, 360.0), 45.0).astype(np.int64)
            sector_counts += np.bincount(sectors, minlength=8)
            radians = [math.radians(value) for value in azimuth.tolist()]
            self._sines.append(np.fromiter(map(math.sin, radians), np.float64, len(radians)))
            self._cosines.append(np.fromiter(map(math.cos, radians), np.float64, len(radians)))

        valid_count = self._magnitude.count
        share = 100.0 * valid_count / self._parcel_pixels if self._parcel_pixels else 0.0
        measured_count = self._z.count
        return TerrainDerivatives(
            resolution_m=resolution,
            parcel_pixel_count=self._parcel_pixels,
            valid_pixel_count=valid_count,
            nodata_pixel_count=nodata,
            valid_area_share_pct=round_value(share, 2),
            min_height_m=(
                round_value(min(float(chunk.min()) for chunk in self._z.chunks(BAND_PIXELS)), 3)
                if measured_count else None
            ),
            max_height_m=(
                round_value(max(float(chunk.max()) for chunk in self._z.chunks(BAND_PIXELS)), 3)
                if measured_count else None
            ),
            mean_height_m=(
                round_value(_fsum(self._z.chunks(BAND_PIXELS)) / measured_count, 3) if measured_count else None
            ),
            slope=self._slope_statistics(checkpoint) if valid_count else None,
            slope_classes=(
                slope_classes_from_counts(class_counts, valid_count, resolution * resolution) if valid_count else ()
            ),
            aspect=(
                aspect_summary_from_sums(
                    [int(count) for count in sector_counts],
                    _fsum(self._sines.chunks(BAND_PIXELS)),
                    _fsum(self._cosines.chunks(BAND_PIXELS)),
                    valid_count,
                )
                if valid_count else None
            ),
        )

    def _slope_statistics(self, checkpoint: Callable[[], None]) -> SlopeStatistics:
        count = self._magnitude.count

        def chunks() -> Iterator[np.ndarray]:
            checkpoint()
            return self._magnitude.chunks(BAND_PIXELS)

        def degrees(magnitude: float) -> float:
            return math.degrees(math.atan(magnitude))

        def percent(magnitude: float) -> float:
            return 100.0 * magnitude

        # R-7 jak ``percentile_linear``: dwie sąsiednie statystyki pozycyjne i waga; obie miary są
        # monotoniczne względem długości gradientu, więc pozycje są wspólne.
        def neighbours(fraction: float) -> tuple[float, float, float]:
            position = fraction * (count - 1)
            lower = math.floor(position)
            first = order_statistic(chunks, lower)
            second = first if math.ceil(position) == lower else order_statistic(chunks, math.ceil(position))
            return first, second, position - lower

        median, p90 = neighbours(0.5), neighbours(0.9)
        maximum = max(float(chunk.max()) for chunk in chunks())

        def stats(convert: Callable[[float], float]) -> tuple[float, float, float, float]:
            mean = math.fsum(chain.from_iterable(map(convert, chunk.tolist()) for chunk in chunks())) / count
            linear = [percentile_linear((convert(low), convert(high)), weight) for low, high, weight in (median, p90)]
            return round_value(mean), round_value(linear[0]), round_value(linear[1]), round_value(convert(maximum))

        mean_deg, median_deg, p90_deg, max_deg = stats(degrees)
        mean_pct, median_pct, p90_pct, max_pct = stats(percent)
        return SlopeStatistics(mean_deg, median_deg, p90_deg, max_deg, mean_pct, median_pct, p90_pct, max_pct)

    def sunlight(self, latitude_deg: float) -> SeasonalSunlight | None:
        total = self._valid.count
        samples = []
        for flat in self._valid.take(sample_indices(total)):
            row, col = divmod(flat, self._width)
            gradient = horn_gradient(self._grid, col, row)
            assert gradient is not None  # indeks pochodzi ze zbioru pikseli z pełnym oknem
            samples.append((col, row, gradient[0], gradient[1]))
        return sunlight_for_samples(self._grid, samples, total, latitude_deg)

    def _points(self) -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray]]:
        """Zmierzone piksele działki porcjami: (x, y, z) środków, w kolejności wierszy."""
        for index, z in zip(self._measured.chunks(BAND_PIXELS), self._z.chunks(BAND_PIXELS), strict=True):
            rows, cols = np.divmod(index, self._width)
            yield (
                self._window.min_x + (cols + 0.5) * self._resolution,
                self._window.max_y - (rows + 0.5) * self._resolution,
                z,
            )

    def earthworks(self, checkpoint: Callable[[], None]) -> ew.EarthworksSummary | None:
        count = self._z.count
        if not count:
            return None
        area = self._resolution * self._resolution

        def points() -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray]]:
            checkpoint()
            return self._points()

        def total(term: Callable[[np.ndarray, np.ndarray, np.ndarray], Iterable[float]]) -> float:
            return math.fsum(chain.from_iterable(term(*chunk) for chunk in points()))

        def volumes(
            residual: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray]
        ) -> tuple[float, float, float, float]:
            cut = total(lambda x, y, z: (r := residual(x, y, z))[r > 0].tolist()) * area
            fill = total(lambda x, y, z: (-(r := residual(x, y, z))[r < 0]).tolist()) * area
            max_cut = max_fill = 0.0
            for chunk in points():
                values = residual(*chunk)
                max_cut = max(max_cut, float(values.max()))
                max_fill = max(max_fill, float((-values).max()))
            return cut, fill, max_cut, max_fill

        mean = total(lambda _x, _y, z: z.tolist()) / count
        scenarios = [
            ew.scenario_from_volumes(
                ew.LEVEL_AT_MEAN, "Wyrównanie do poziomu na średniej wysokości", mean, None, None,
                *volumes(lambda _x, _y, z: z - mean),
            )
        ]
        plane = None
        if count >= 3:
            xc = total(lambda x, _y, _z: x.tolist()) / count
            yc = total(lambda _x, y, _z: y.tolist()) / count
            plane = ew.solve_plane(
                xc,
                yc,
                mean,
                total(lambda x, _y, _z: map(pow, (x - xc).tolist(), repeat(2))),
                total(lambda _x, y, _z: map(pow, (y - yc).tolist(), repeat(2))),
                total(lambda x, y, _z: ((x - xc) * (y - yc)).tolist()),
                total(lambda x, _y, z: ((x - xc) * (z - mean)).tolist()),
                total(lambda _x, y, z: ((y - yc) * (z - mean)).tolist()),
            )
        if plane is not None:
            xc, yc, zc, a, b = plane
            slope_pct, azimuth = ew.plane_slope_and_azimuth(a, b)
            scenarios.append(
                ew.scenario_from_volumes(
                    ew.BEST_FIT_PLANE, "Wyrównanie do płaszczyzny najmniejszych kwadratów", zc, slope_pct, azimuth,
                    *volumes(lambda x, y, z: z - (zc + a * (x - xc) + b * (y - yc))),
                )
            )
        return ew.EarthworksSummary(
            pixel_count=count,
            parcel_pixel_count=self._parcel_pixels,
            analysed_area_m2=round(count * area, 1),
            valid_area_share_pct=round(100.0 * count / self._parcel_pixels, 2) if self._parcel_pixels else 0.0,
            scenarios=tuple(scenarios),
        )

    def profile(self, footprint: ParcelFootprint) -> TerrainProfile | None:
        line = footprint.profile_line()
        return sample_profile(self._grid, line[0], line[1], footprint.contains) if line is not None else None
