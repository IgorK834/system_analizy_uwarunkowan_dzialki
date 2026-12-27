"""Przypadek użycia: pochodne rastra NMT dla działki (BK-302).

Warstwa aplikacyjna zna wyłącznie porty — źródło rastra (WCS + dekoder GDAL)
i obrys działki (operacje geometryczne) są dostarczane przez infrastrukturę.
Każda ścieżka zwraca ``ReliefOutcome`` z provenance, także gdy pomiaru nie
wykonano: brak danych, zły CRS, za duży raster i timeout nigdy nie wytwarzają
statystyk ze sztucznych zer.
"""

from __future__ import annotations

import hashlib
import math
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Final, Protocol, Sequence

from app.modules.analysis.domain.earthworks import REASON_NO_VALID_PIXELS, EarthworksSummary, compute_earthworks
from app.modules.analysis.domain.terrain import (
    ElevationGrid,
    TerrainDerivatives,
    TerrainProfile,
    aligned_window,
    compute_derivatives,
    sample_profile,
    window_pixel_count,
)
from app.modules.analysis.domain.terrain_sunlight import (
    REASON_LATITUDE_UNKNOWN,
    REASON_NO_SAMPLES,
    MAX_SEARCH_DISTANCE_M,
    SeasonalSunlight,
    compute_seasonal_sunlight,
)
from app.shared.geometry import BoundingBox
from app.shared.provenance import Provenance

# Kody przyczyn — trafiają do ``TerrainReliefResult.reason_code``.
REASON_SOURCE_NOT_RUNNABLE: Final[str] = "SOURCE_NOT_RUNNABLE"
REASON_SERVICE_TIMEOUT: Final[str] = "SERVICE_TIMEOUT"
REASON_SERVICE_ERROR: Final[str] = "SERVICE_ERROR"
REASON_CONTRACT_MISMATCH: Final[str] = "CONTRACT_MISMATCH"
REASON_RASTER_TOO_LARGE: Final[str] = "RASTER_TOO_LARGE"
REASON_RASTER_CRS_MISMATCH: Final[str] = "RASTER_CRS_MISMATCH"
REASON_RASTER_GRID_INVALID: Final[str] = "RASTER_GRID_INVALID"
REASON_RASTER_DECODE_ERROR: Final[str] = "RASTER_DECODE_ERROR"
REASON_OUTSIDE_COVERAGE: Final[str] = "OUTSIDE_COVERAGE"
REASON_NO_DATA_IN_PARCEL: Final[str] = "NO_DATA_IN_PARCEL"
REASON_PARCEL_BELOW_RESOLUTION: Final[str] = "PARCEL_BELOW_RESOLUTION"
REASON_INSUFFICIENT_WINDOW: Final[str] = "INSUFFICIENT_VALID_WINDOW"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"

# Brak pokrycia jest faktem o danych, a nie awarią — osobny status.
_NO_COVERAGE_REASONS: Final[frozenset[str]] = frozenset(
    {REASON_OUTSIDE_COVERAGE, REASON_NO_DATA_IN_PARCEL}
)


@dataclass(frozen=True)
class NativeGridSpec:
    """Natywna siatka pokrycia potwierdzona w DescribeCoverage."""

    coverage_id: str
    origin_x: float  # lewa krawędź pierwszej kolumny (easting)
    origin_y: float  # górna krawędź pierwszego wiersza (northing)
    resolution: float
    crs: str = "EPSG:2180"


@dataclass(frozen=True)
class RasterMetadata:
    coverage_id: str
    resolution_m: float
    width_px: int
    height_px: int
    bbox: BoundingBox
    buffer_m: float
    size_bytes: int
    nodata_value: float | None
    nodata_policy: str
    masked_pixel_count: int
    vertical_datum: str | None
    gdal_version: str | None


@dataclass(frozen=True)
class FetchedElevationRaster:
    grid: ElevationGrid
    metadata: RasterMetadata
    provenance: Provenance
    warnings: tuple[str, ...] = ()


class ElevationRasterError(Exception):
    """Kontrolowana porażka pobrania albo dekodowania rastra z provenance."""

    def __init__(
        self,
        message: str,
        *,
        reason_code: str,
        provenance: Provenance | None = None,
        transient: bool = False,
    ) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.provenance = provenance
        # Timeout, zerwane połączenie albo 5xx: to samo zapytanie GET może się powieść przy ponowieniu.
        self.transient = transient


class ElevationRasterSource(Protocol):
    """Port źródła rastra wysokości (np. WCS + dekoder GeoTIFF)."""

    source_id: str
    service_url: str

    def describe(self) -> NativeGridSpec: ...

    def fetch(
        self, window: BoundingBox, spec: NativeGridSpec, buffer_m: float
    ) -> FetchedElevationRaster: ...

    def fetch_part(
        self, window: BoundingBox, spec: NativeGridSpec, buffer_m: float
    ) -> FetchedElevationRaster:
        """Jedna próba pobrania części, bez ponowień transportu — ponowienia liczy przypadek użycia."""
        ...


class ParcelFootprint(Protocol):
    """Port operacji geometrycznych na obrysie działki w EPSG:2180."""

    @property
    def bounds(self) -> BoundingBox: ...

    def pixel_mask(self, grid: ElevationGrid) -> tuple[bool, ...]: ...

    def contains(self, x: float, y: float) -> bool: ...

    def intersects_xy(self, xs: Any, ys: Any) -> Any:
        """Maska punktów (tablice) w obrysie — ta sama reguła co ``pixel_mask``."""
        ...

    def within(self, window: BoundingBox, distance_m: float) -> bool:
        """Czy prostokąt leży nie dalej niż ``distance_m`` od obrysu."""
        ...

    def profile_line(
        self,
    ) -> tuple[tuple[float, float], tuple[float, float]] | None: ...


class ReliefMosaic(Protocol):
    """Port rastra złożonego z części: wysokości całego okna poza pamięcią procesu i pochodne liczone pasami."""

    def write(self, grid: ElevationGrid) -> None:
        """Wkleja część w jej miejsce okna; piksele niepobranych części pozostają NoData."""
        ...

    def derivatives(self, footprint: ParcelFootprint, checkpoint: Callable[[], None]) -> TerrainDerivatives:
        """Statystyki identyczne z ``compute_derivatives`` na jednym rastrze; wywoływane przed pozostałymi pomiarami."""
        ...

    def sunlight(self, latitude_deg: float) -> SeasonalSunlight | None: ...

    def earthworks(self, checkpoint: Callable[[], None]) -> EarthworksSummary | None: ...

    def profile(self, footprint: ParcelFootprint) -> TerrainProfile | None: ...


MosaicFactory = Callable[[BoundingBox, float], AbstractContextManager[ReliefMosaic]]

# Bok części w pikselach (przy 1 m: 700 m), pomniejszany, gdy limit jednego zapytania jest mniejszy. Z pomiarów na
# usłudze (ADR-006): część 700 px przychodzi z zapasem przed jej odcięciem po ok. 10 s, a 24 części wystarczają
# dla okien korpusu (najwięcej 20); przy 500 px dwa z nich przekraczałyby limit części.
TILE_SIDE_PX: Final[int] = 700


@dataclass(frozen=True)
class ReliefLimits:
    """Limity jednego zapytania (``max_pixels``) i — dla działek składanych z części — całej analizy.

    ``max_total_pixels = 0`` wyłącza pobieranie w częściach.
    """

    max_pixels: int
    buffer_px: int = 2
    max_total_pixels: int = 0
    max_tiles: int = 24
    total_deadline_s: float = 90.0
    concurrency: int = 2
    part_retries: int = 2
    retry_budget: int = 4
    retry_delay_s: float = 1.0

    def __post_init__(self) -> None:
        if self.max_pixels <= 0 or self.buffer_px < 1:
            raise ValueError("Limit pikseli musi być dodatni, a bufor ≥ 1 piksel.")
        if self.max_total_pixels < 0 or self.max_tiles < 1 or self.concurrency < 1 or not self.total_deadline_s > 0:
            raise ValueError("Limity pobierania w częściach muszą być dodatnie.")
        if self.part_retries < 0 or self.retry_budget < 0 or self.retry_delay_s < 0:
            raise ValueError("Limity ponowień części nie mogą być ujemne.")


def plan_tiles(window: BoundingBox, resolution: float, side_px: int) -> list[BoundingBox]:
    """Rozłączne części okna o boku ≤ ``side_px``, na krawędziach natywnych pikseli, w kolejności wierszy od północy.

    Części nie zachodzą na siebie: pochodne liczone są na złożonym rastrze, więc okno 3×3 przy szwie widzi
    piksele sąsiedniej części dokładnie tak jak w jednym rastrze.
    """
    width = round((window.max_x - window.min_x) / resolution)
    height = round((window.max_y - window.min_y) / resolution)
    tiles: list[BoundingBox] = []
    for row in range(0, height, side_px):
        for col in range(0, width, side_px):
            tiles.append(
                BoundingBox(
                    min_x=round(window.min_x + col * resolution, 6),
                    min_y=round(window.max_y - min(row + side_px, height) * resolution, 6),
                    max_x=round(window.min_x + min(col + side_px, width) * resolution, 6),
                    max_y=round(window.max_y - row * resolution, 6),
                    crs=window.crs,
                )
            )
    return tiles


@dataclass(frozen=True)
class ReliefOutcome:
    """Wynik pochodnych rastra: status, pomiar (albo None) i provenance."""

    status: str  # available | no_coverage | unavailable
    reason_code: str | None
    derivatives: TerrainDerivatives | None = None
    profile: TerrainProfile | None = None
    raster: RasterMetadata | None = None
    provenance: Provenance | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)
    # #321 (AU-215): pochodne tego samego rastra — sezonowe nasłonecznienie i objętość robót ziemnych. ``None`` + kod przyczyny
    # oznacza „nie policzono” (nie zero godzin ani zero m³).
    sunlight: SeasonalSunlight | None = None
    sunlight_reason: str | None = None
    earthworks: EarthworksSummary | None = None
    earthworks_reason: str | None = None


def _segment_touches(
    line: tuple[tuple[float, float], tuple[float, float]], window: BoundingBox, margin_m: float
) -> bool:
    """Czy odcinek przechodzi przez prostokąt powiększony o ``margin_m`` (przycinanie Lianga–Barsky'ego)."""
    (x0, y0), (x1, y1) = line
    low, high = 0.0, 1.0
    for start, delta, minimum, maximum in (
        (x0, x1 - x0, window.min_x - margin_m, window.max_x + margin_m),
        (y0, y1 - y0, window.min_y - margin_m, window.max_y + margin_m),
    ):
        if delta == 0.0:
            if not minimum <= start <= maximum:
                return False
            continue
        first, second = (minimum - start) / delta, (maximum - start) / delta
        low, high = max(low, min(first, second)), min(high, max(first, second))
    return low <= high


def analyze_parcel_relief(
    footprint: ParcelFootprint,
    source: ElevationRasterSource,
    limits: ReliefLimits,
    *,
    latitude_deg: float | None = None,
    mosaic_factory: MosaicFactory | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> ReliefOutcome:
    """Pobiera wyrównany raster działki z buforem i liczy pochodne.

    Okno mieszczące się w limicie jednego zapytania pobierane jest jednym zapytaniem. Większe — w częściach
    (gdy jest ``mosaic_factory`` i okno mieści się w limicie łącznym). Limity są sprawdzane przed pobraniem,
    a każda porażka kończy się jawnym statusem z provenance próby.
    """
    deadline = clock() + limits.total_deadline_s
    try:
        spec = source.describe()
    except ElevationRasterError as exc:
        return _failed(exc)

    window = aligned_window(
        footprint.bounds,
        grid_origin_x=spec.origin_x,
        grid_origin_y=spec.origin_y,
        resolution=spec.resolution,
        buffer_px=limits.buffer_px,
    )
    pixels = window_pixel_count(window, spec.resolution)
    buffer_m = limits.buffer_px * spec.resolution
    if pixels > limits.max_pixels:
        if mosaic_factory is None or pixels > limits.max_total_pixels:
            limit = max(limits.max_pixels, limits.max_total_pixels if mosaic_factory else 0)
            return _too_large(source, f"Raster działki ma {pixels} pikseli przy limicie {limit}")
        side = min(TILE_SIDE_PX, math.isqrt(limits.max_pixels))
        planned = plan_tiles(window, spec.resolution, side)
        # Żaden pomiar nie czyta dalej niż horyzont nasłonecznienia od piksela działki (plus piksele interpolacji)
        # ani poza otoczeniem linii profilu, która przy działce wieloczęściowej przecina także przerwy między częściami.
        reach_m = MAX_SEARCH_DISTANCE_M + 3 * spec.resolution
        line = footprint.profile_line()
        tiles = [
            tile
            for tile in planned
            if footprint.within(tile, reach_m)
            or (line is not None and _segment_touches(line, tile, 2 * spec.resolution))
        ]
        if len(tiles) > limits.max_tiles:
            return _too_large(source, f"Raster działki wymaga {len(tiles)} części przy limicie {limits.max_tiles}")
        return _analyze_tiled(
            footprint, source, spec, window, tiles, len(planned) - len(tiles), limits,
            latitude_deg=latitude_deg, mosaic_factory=mosaic_factory, clock=clock, deadline=deadline,
        )

    try:
        raster = source.fetch(window, spec, buffer_m)
    except ElevationRasterError as exc:
        return _failed(exc)

    mask = footprint.pixel_mask(raster.grid)

    def profile() -> TerrainProfile | None:
        line = footprint.profile_line()
        return sample_profile(raster.grid, line[0], line[1], footprint.contains) if line is not None else None

    return _assemble(
        compute_derivatives(raster.grid, mask),
        metadata=raster.metadata,
        provenance=raster.provenance,
        source_warnings=raster.warnings,
        latitude_deg=latitude_deg,
        sunlight_of=lambda latitude: compute_seasonal_sunlight(raster.grid, mask, latitude),
        earthworks_of=lambda: compute_earthworks(raster.grid, mask),
        profile_of=profile,
    )


def _assemble(
    derivatives: TerrainDerivatives,
    *,
    metadata: RasterMetadata,
    provenance: Provenance,
    source_warnings: Sequence[str],
    latitude_deg: float | None,
    sunlight_of: Callable[[float], SeasonalSunlight | None],
    earthworks_of: Callable[[], EarthworksSummary | None],
    profile_of: Callable[[], TerrainProfile | None],
) -> ReliefOutcome:
    """Status, ostrzeżenia i pomiary pochodne — te same dla rastra z jednego zapytania i z części."""
    warnings = list(source_warnings)

    def empty(status: str, reason_code: str, message: str) -> ReliefOutcome:
        return ReliefOutcome(
            status=status,
            reason_code=reason_code,
            raster=metadata,
            provenance=provenance,
            warnings=(*warnings, message),
        )

    if derivatives.parcel_pixel_count == 0:
        return empty(
            "unavailable",
            REASON_PARCEL_BELOW_RESOLUTION,
            "Działka jest mniejsza niż piksel rastra NMT — spadku nie policzono.",
        )
    if derivatives.nodata_pixel_count == derivatives.parcel_pixel_count:
        return empty(
            "no_coverage",
            REASON_NO_DATA_IN_PARCEL,
            "Raster NMT nie ma danych w obrysie działki — spadek i ekspozycja są "
            "nieznane; brak danych nie oznacza płaskiego terenu.",
        )
    if derivatives.valid_pixel_count == 0:
        return empty(
            "unavailable",
            REASON_INSUFFICIENT_WINDOW,
            "Żaden piksel działki nie ma pełnego okna 3×3 z danymi — spadku nie "
            "policzono.",
        )
    if derivatives.nodata_pixel_count > 0 or derivatives.valid_area_share_pct < 100.0:
        warnings.append(
            "Pochodne policzono dla "
            f"{derivatives.valid_area_share_pct:.2f}% pikseli działki; pozostała "
            "część nie ma danych NMT albo pełnego okna 3×3 i nie jest wliczana "
            "jako teren płaski."
        )

    sunlight_reason: str | None
    if latitude_deg is None:
        sunlight, sunlight_reason = None, REASON_LATITUDE_UNKNOWN
    else:
        sunlight = sunlight_of(latitude_deg)
        sunlight_reason = None if sunlight is not None else REASON_NO_SAMPLES
    earthworks = earthworks_of()
    if earthworks is not None and earthworks.valid_area_share_pct < 100.0:
        warnings.append(
            f"Objętość robót ziemnych policzono dla {earthworks.valid_area_share_pct:.2f}% pikseli działki (pozostałe nie mają danych "
            "NMT i nie są wliczone jako teren równy poziomowi odniesienia) — wynik dotyczy tylko zmierzonej części działki."
        )

    return ReliefOutcome(
        status="available",
        reason_code=None,
        derivatives=derivatives,
        profile=profile_of(),
        raster=metadata,
        provenance=provenance,
        warnings=tuple(warnings),
        sunlight=sunlight,
        sunlight_reason=sunlight_reason,
        earthworks=earthworks,
        earthworks_reason=None if earthworks is not None else REASON_NO_VALID_PIXELS,
    )


class _DeadlineExceeded(Exception):
    """Łączny termin analizy w częściach minął."""


def _analyze_tiled(
    footprint: ParcelFootprint,
    source: ElevationRasterSource,
    spec: NativeGridSpec,
    window: BoundingBox,
    tiles: Sequence[BoundingBox],
    skipped: int,
    limits: ReliefLimits,
    *,
    latitude_deg: float | None,
    mosaic_factory: MosaicFactory,
    clock: Callable[[], float],
    deadline: float,
) -> ReliefOutcome:
    """Pobiera części, składa raster i liczy pochodne. Brak którejkolwiek części to brak wyniku całej działki."""

    def checkpoint() -> None:
        if clock() > deadline:
            raise _DeadlineExceeded

    buffer_m = limits.buffer_px * spec.resolution
    fetched: list[tuple[RasterMetadata, Provenance] | None] = [None] * len(tiles)
    attempts = [0] * len(tiles)
    retried = 0

    def fetch_after(delay_s: float, window: BoundingBox) -> FetchedElevationRaster:
        # Przerwa przed ponowieniem odbywa się w wątku części, więc pozostałe pobrania trwają.
        if delay_s > 0:
            time.sleep(delay_s)
        return source.fetch_part(window, spec, buffer_m)

    try:
        with mosaic_factory(window, spec.resolution) as mosaic:
            executor = ThreadPoolExecutor(max_workers=limits.concurrency, thread_name_prefix="nmt-tile")
            try:
                running: dict[Future[FetchedElevationRaster], int] = {}
                waiting: list[tuple[int, float]] = [(index, 0.0) for index in range(len(tiles))]
                while waiting or running:
                    checkpoint()
                    # Tylko tyle części w locie, ile wątków: zdekodowane rastry nie gromadzą się w pamięci.
                    while waiting and len(running) < limits.concurrency:
                        index, delay = waiting.pop(0)
                        attempts[index] += 1
                        running[executor.submit(fetch_after, delay, tiles[index])] = index
                    done, _pending = wait(running, timeout=max(0.0, deadline - clock()), return_when=FIRST_COMPLETED)
                    for future in done:
                        index = running.pop(future)
                        try:
                            raster = future.result()
                        except ElevationRasterError as exc:
                            delay = limits.retry_delay_s * attempts[index]
                            if not (
                                exc.transient
                                and attempts[index] <= limits.part_retries
                                and retried < limits.retry_budget
                                and clock() + delay < deadline
                            ):
                                raise
                            retried += 1
                            waiting.insert(0, (index, delay))
                            continue
                        mosaic.write(raster.grid)
                        fetched[index] = (raster.metadata, raster.provenance)
            finally:
                # Żądania w locie kończą się w limicie czasu klienta; kolejne nie są już wysyłane.
                executor.shutdown(wait=True, cancel_futures=True)

            parts = [item for item in fetched if item is not None]
            metadata, provenance = _merge_parts(window, parts)
            masked = metadata.masked_pixel_count
            warnings = [
                f"Okno rastra przekracza limit jednego zapytania — pobrano {len(tiles)} części"
                + (f" (pominięto {skipped} dalej niż {int(MAX_SEARCH_DISTANCE_M)} m od działki i poza linią profilu)" if skipped else "")
                + " i policzono pochodne na złożonym rastrze."
            ]
            if retried:
                warnings.append(f"Ponowiono {retried} zapytań o części po przejściowym błędzie usługi.")
            if masked:
                warnings.append(
                    f"{masked} pikseli pobranych części rastra NMT nie ma danych (NoData) — zamaskowano "
                    "je; nie są traktowane jako wysokość 0 m."
                )
            derivatives = mosaic.derivatives(footprint, checkpoint)
            return _assemble(
                derivatives,
                metadata=metadata,
                provenance=provenance,
                source_warnings=warnings,
                latitude_deg=latitude_deg,
                sunlight_of=lambda latitude: _checked(checkpoint, lambda: mosaic.sunlight(latitude)),
                earthworks_of=lambda: mosaic.earthworks(checkpoint),
                profile_of=lambda: mosaic.profile(footprint),
            )
    except _DeadlineExceeded:
        return _incomplete(
            source, REASON_SERVICE_TIMEOUT, "deadline", sum(item is not None for item in fetched), len(tiles),
            f"Analiza rastra w częściach przekroczyła łączny limit {limits.total_deadline_s:.0f} s.",
        )
    except ElevationRasterError as exc:
        received = sum(item is not None for item in fetched)
        failed = _incomplete(
            source, exc.reason_code, "tile", received, len(tiles),
            f"{exc} Ponowień części: {retried}." if retried else str(exc), provenance=exc.provenance,
        )
        # ExtentError dla wszystkiego to brak pokrycia; po odebraniu części danych — niepełny wynik.
        if exc.reason_code in _NO_COVERAGE_REASONS and received == 0:
            return replace(failed, status="no_coverage")
        return failed


def _checked(checkpoint: Callable[[], None], measure: Callable[[], SeasonalSunlight | None]) -> SeasonalSunlight | None:
    checkpoint()
    return measure()


def _merge_parts(
    window: BoundingBox, parts: Sequence[tuple[RasterMetadata, Provenance]]
) -> tuple[RasterMetadata, Provenance]:
    """Metadane i provenance całego okna z metadanych części (w kolejności okna, więc powtarzalnie)."""
    first_metadata, first = parts[0]
    metadata = replace(
        first_metadata,
        width_px=round((window.max_x - window.min_x) / first_metadata.resolution_m),
        height_px=round((window.max_y - window.min_y) / first_metadata.resolution_m),
        bbox=window,
        size_bytes=sum(item.size_bytes for item, _ in parts),
        masked_pixel_count=sum(item.masked_pixel_count for item, _ in parts),
    )
    hashes = "\n".join(item.content_hash or "" for _, item in parts)
    fetched_at = [item.fetched_at for _, item in parts if item.fetched_at is not None]
    same_date = len({item.data_as_of for _, item in parts}) == 1
    url = first.request_url
    return metadata, Provenance(
        **{
            **first.__dict__,
            "request_url": f"{url}{'&' if '?' in url else '?'}part_count={len(parts)}" if url else url,
            "content_hash": hashlib.sha256(hashes.encode("utf-8")).hexdigest(),
            "fetched_at": max(fetched_at) if fetched_at else None,
            "data_as_of": first.data_as_of if same_date else None,
            "data_as_of_basis": first.data_as_of_basis if same_date else None,
        }
    )


def _too_large(source: ElevationRasterSource, cause: str) -> ReliefOutcome:
    return ReliefOutcome(
        status="unavailable",
        reason_code=REASON_RASTER_TOO_LARGE,
        provenance=Provenance(
            source_id=source.source_id,
            request_url=source.service_url,
            operation="WCS:GetCoverage",
            complete=False,
            error_code="limit",
        ),
        warnings=(
            f"{cause} — spadku i ekspozycji nie policzono. "
            "Brak statystyk nie oznacza płaskiego terenu.",
        ),
    )


def _incomplete(
    source: ElevationRasterSource,
    reason_code: str,
    error_code: str,
    received: int,
    total: int,
    cause: str,
    *,
    provenance: Provenance | None = None,
) -> ReliefOutcome:
    """Porażka w trakcie pobierania w częściach: bez statystyk, choćby większość działki była już pobrana."""
    return ReliefOutcome(
        status="unavailable",
        reason_code=reason_code,
        provenance=provenance
        or Provenance(
            source_id=source.source_id,
            request_url=source.service_url,
            operation="WCS:GetCoverage",
            complete=False,
            error_code=error_code,
        ),
        warnings=(
            f"{cause} Pobrano {received} z {total} części rastra działki — spadku i ekspozycji nie policzono; "
            "wynik części nie zastępuje wyniku całej działki.",
        ),
    )


def _failed(exc: ElevationRasterError) -> ReliefOutcome:
    status = "no_coverage" if exc.reason_code in _NO_COVERAGE_REASONS else "unavailable"
    suffix = (
        " Brak danych nie oznacza płaskiego terenu."
        if status == "no_coverage"
        else " Spadku i ekspozycji nie policzono."
    )
    return ReliefOutcome(
        status=status,
        reason_code=exc.reason_code,
        provenance=exc.provenance,
        warnings=(f"{exc}{suffix}",),
    )
