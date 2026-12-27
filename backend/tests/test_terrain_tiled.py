"""Raster NMT większy niż limit jednego zapytania (#359): części złożone w całość dają wynik identyczny jak jeden raster.

Wszystkie rastry i obrysy są syntetyczne.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field

import numpy as np
import pytest
from shapely.geometry import MultiPolygon, Polygon, box

import httpx

from app.core.settings import settings
from app.modules.analysis import composition
from app.modules.analysis.application.terrain import (
    TILE_SIDE_PX,
    ElevationRasterError,
    FetchedElevationRaster,
    NativeGridSpec,
    RasterMetadata,
    ReliefLimits,
    ReliefOutcome,
    analyze_parcel_relief,
    plan_tiles,
)
from app.modules.analysis.domain.terrain import ElevationGrid
from app.modules.analysis.infrastructure import terrain_mosaic
from app.modules.analysis.infrastructure.terrain_mosaic import DiskReliefMosaic, order_statistic
from app.modules.analysis.infrastructure.terrain_raster import (
    ShapelyParcelFootprint,
    WcsCoverageContract,
    WcsElevationRasterSource,
    clear_native_grid_cache,
)
from app.modules.imports.composition import GdalRasterProcessor, OgcTransportError, build_ogc_client
from app.shared.geometry import BoundingBox
from app.shared.provenance import Provenance
from tests.terrain_fixtures import COVERAGE_ID, SERVICE_URL, FakeWcsClient, make_geotiff, requires_gdal

# Origin natywnej siatki WCS GRID1 (ułamkowy, jak w usłudze).
ORIGIN_X, ORIGIN_Y = 160828.343266, 796521.669410
SPEC = NativeGridSpec(coverage_id="C", origin_x=ORIGIN_X, origin_y=ORIGIN_Y, resolution=1.0)
X0, Y0 = 500_000.0, 400_000.0


def _height(x: float, y: float) -> float:
    """Deterministyczna powierzchnia piksela: zmienne spadki we wszystkich kierunkach i szum."""
    u, v = x - X0, y - Y0
    noise = ((int(u * 7) * 73856093) ^ (int(v * 7) * 19349663)) % 1000 / 2500.0
    return 200.0 + 12.0 * math.sin(u / 23.0) + 7.0 * math.cos(v / 17.0) + 0.04 * u + noise


def _hole(x: float, y: float) -> bool:
    """Dziury NoData: koło, pas na szwie części i pojedyncze piksele."""
    u, v = x - X0, y - Y0
    return math.hypot(u - 45, v - 30) < 9 or 79 < u < 82 or (int(u) * 31 + int(v) * 17) % 211 == 0


@dataclass
class SyntheticSource:
    """Serwer WCS w pamięci: piksel zależy wyłącznie od swojego położenia, więc każde okno jest spójne."""

    height_of: object = _height
    nodata: object = _hole
    fail: dict[int, ElevationRasterError] = field(default_factory=dict)
    delay_s: float = 0.0
    fetched: list[BoundingBox] = field(default_factory=list)
    peak: int = 0
    source_id: str = "nmt_wcs"
    service_url: str = SERVICE_URL

    def __post_init__(self) -> None:
        self._active = 0
        self._lock = threading.Lock()

    def describe(self) -> NativeGridSpec:
        return SPEC

    def fetch_part(self, window: BoundingBox, spec: NativeGridSpec, buffer_m: float) -> FetchedElevationRaster:
        return self.fetch(window, spec, buffer_m)

    def fetch(self, window: BoundingBox, spec: NativeGridSpec, buffer_m: float) -> FetchedElevationRaster:
        with self._lock:
            number = len(self.fetched)
            self.fetched.append(window)
            self._active += 1
            self.peak = max(self.peak, self._active)
        try:
            time.sleep(self.delay_s)
            if number in self.fail:
                raise self.fail[number]
            width = round(window.max_x - window.min_x)
            height = round(window.max_y - window.min_y)
            values: list[float | None] = []
            for row in range(height):
                for col in range(width):
                    # Położenie piksela liczone z indeksu natywnej siatki, więc niezależne od okna.
                    x = ORIGIN_X + (round(window.min_x - ORIGIN_X) + col) + 0.5
                    y = ORIGIN_Y - (round(ORIGIN_Y - window.max_y) + row) - 0.5
                    values.append(None if self.nodata(x, y) else self.height_of(x, y))  # type: ignore[operator]
            grid = ElevationGrid(width, height, window.min_x, window.max_y, 1.0, tuple(values))
            masked = values.count(None)
            metadata = RasterMetadata(
                coverage_id="C", resolution_m=1.0, width_px=width, height_px=height, bbox=window,
                buffer_m=buffer_m, size_bytes=4 * width * height, nodata_value=None, nodata_policy="test",
                masked_pixel_count=masked, vertical_datum=None, gdal_version=None,
            )
            provenance = Provenance(
                source_id="nmt_wcs", content_hash=f"{number:064d}", request_url=f"{SERVICE_URL}?n={number}", complete=True
            )
            return FetchedElevationRaster(grid=grid, metadata=metadata, provenance=provenance)
        finally:
            with self._lock:
                self._active -= 1


def _rect(u0: float, v0: float, u1: float, v1: float) -> Polygon:
    return box(X0 + u0, Y0 + v0, X0 + u1, Y0 + v1)


def _ring(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    return [(X0 + u, Y0 + v) for u, v in points]


SHAPES = {
    "non_square": Polygon(_ring([(0, 0), (150, 12), (133, 71), (61, 55), (9, 80)])),
    "multipart": MultiPolygon([_rect(0, 0, 52, 47), _rect(97, 61, 171, 93)]),
    "with_hole": Polygon(
        _ring([(0, 0), (130, 0), (130, 90), (0, 90)]), [_ring([(30, 25), (95, 20), (90, 66), (35, 60)])]
    ),
    "narrow": Polygon(_ring([(0, 0), (260, 40), (258, 49), (-2, 9)])),
}


def _single(parcel, source: SyntheticSource) -> ReliefOutcome:
    return analyze_parcel_relief(
        ShapelyParcelFootprint(parcel), source, ReliefLimits(max_pixels=10_000_000), latitude_deg=50.1
    )


def _tiled(parcel, source: SyntheticSource, **limits) -> ReliefOutcome:
    values = {"max_pixels": 1_600, "max_total_pixels": 2_000_000, "max_tiles": 500} | limits
    return analyze_parcel_relief(
        ShapelyParcelFootprint(parcel), source, ReliefLimits(**values), latitude_deg=50.1,
        mosaic_factory=DiskReliefMosaic,
    )


def _assert_same_measurement(tiled: ReliefOutcome, single: ReliefOutcome) -> None:
    assert (tiled.status, tiled.reason_code) == (single.status, single.reason_code)
    assert tiled.derivatives == single.derivatives
    assert tiled.profile == single.profile
    assert tiled.sunlight == single.sunlight
    assert tiled.earthworks == single.earthworks
    assert tiled.raster is not None and single.raster is not None
    assert (tiled.raster.width_px, tiled.raster.height_px, tiled.raster.bbox) == (
        single.raster.width_px, single.raster.height_px, single.raster.bbox,
    )


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_tiled_result_equals_single_raster(shape: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # Małe pasy: szwy zarówno między częściami (40 px), jak i między pasami obliczeń.
    monkeypatch.setattr(terrain_mosaic, "BAND_PIXELS", 700)
    single_source, tiled_source = SyntheticSource(), SyntheticSource()

    single = _single(SHAPES[shape], single_source)
    tiled = _tiled(SHAPES[shape], tiled_source)

    assert single.status == "available" and len(single_source.fetched) == 1
    assert len(tiled_source.fetched) > 3 and tiled_source.peak <= 2
    assert all((w.max_x - w.min_x) * (w.max_y - w.min_y) <= 1_600 for w in tiled_source.fetched)
    _assert_same_measurement(tiled, single)
    assert tiled.derivatives is not None and tiled.derivatives.nodata_pixel_count > 0
    assert tiled.provenance is not None and tiled.provenance.complete
    assert f"part_count={len(tiled_source.fetched)}" in str(tiled.provenance.request_url)
    assert any(warning.startswith("Okno rastra") for warning in tiled.warnings)


@pytest.mark.parametrize(
    ("height_of", "nodata"),
    [
        (lambda x, y: 150.0, lambda x, y: False),  # płasko: same zera spadku i remisy statystyk pozycyjnych
        (lambda x, y: 100.0 + 0.07 * (x - X0), lambda x, y: False),  # płaszczyzna: jeden spadek i azymut
        (_height, lambda x, y: True),  # brak danych w całym oknie
        (_height, lambda x, y: (int(x - X0) % 3 == 0)),  # żaden piksel nie ma pełnego okna 3×3
    ],
    ids=["flat", "plane", "all_nodata", "no_window"],
)
def test_tiled_result_equals_single_raster_in_edge_cases(height_of, nodata) -> None:
    parcel = SHAPES["non_square"]
    single = _single(parcel, SyntheticSource(height_of=height_of, nodata=nodata))
    tiled = _tiled(parcel, SyntheticSource(height_of=height_of, nodata=nodata))
    _assert_same_measurement(tiled, single)


def test_parts_far_from_parcel_are_skipped_without_changing_the_result() -> None:
    # Litera L o ramionach 700 m: środek i przeciwny róg okna leżą dalej niż 300 m od działki.
    parcel = Polygon(_ring([(0, 0), (700, 0), (700, 12), (12, 12), (12, 700), (0, 700)]))
    single = _single(parcel, SyntheticSource())
    source = SyntheticSource()

    tiled = _tiled(parcel, source, max_pixels=10_000)

    assert tiled.raster is not None
    all_parts = plan_tiles(tiled.raster.bbox, 1.0, 100)
    assert 0 < len(source.fetched) < len(all_parts)
    _assert_same_measurement(tiled, single)
    assert any("pominięto" in warning for warning in tiled.warnings)


def test_multipart_profile_across_a_gap_is_fully_downloaded() -> None:
    """Linia profilu przez przerwę dłuższą niż zasięg horyzontu: części pod nią muszą być pobrane."""
    parcel = MultiPolygon([_rect(0, 0, 30, 30), _rect(900, 0, 930, 30)])
    single = _single(parcel, SyntheticSource())
    tiled = _tiled(parcel, SyntheticSource(), max_pixels=2_500)
    _assert_same_measurement(tiled, single)


def test_plan_covers_window_without_overlap() -> None:
    window = BoundingBox(ORIGIN_X + 10, ORIGIN_Y - 250, ORIGIN_X + 115, ORIGIN_Y - 7)
    tiles = plan_tiles(window, 1.0, 40)
    areas = [round(t.max_x - t.min_x) * round(t.max_y - t.min_y) for t in tiles]
    assert sum(areas) == 105 * 243 and max(areas) <= 1_600
    union = MultiPolygon([box(t.min_x, t.min_y, t.max_x, t.max_y) for t in tiles])
    assert sum(part.area for part in union.geoms) == pytest.approx(box(*window.as_tuple()).area)


def test_window_within_one_request_is_fetched_once_as_before() -> None:
    source = SyntheticSource()
    outcome = _tiled(SHAPES["non_square"], source, max_pixels=1_000_000)
    assert len(source.fetched) == 1 and outcome.raster is not None
    assert source.fetched[0] == outcome.raster.bbox
    assert not any(warning.startswith("Okno rastra") for warning in outcome.warnings)


def _error(reason: str) -> ElevationRasterError:
    return ElevationRasterError(
        "Usługa WCS NMT zawiodła.", reason_code=reason,
        provenance=Provenance(source_id="nmt_wcs", complete=False, error_code="x"),
    )


@pytest.mark.parametrize("reason", ["SERVICE_TIMEOUT", "SERVICE_ERROR", "OUTSIDE_COVERAGE", "RASTER_DECODE_ERROR"])
def test_one_failed_part_leaves_no_statistics(reason: str) -> None:
    source = SyntheticSource(fail={3: _error(reason)})

    outcome = _tiled(SHAPES["with_hole"], source)

    assert (outcome.status, outcome.reason_code) == ("unavailable", reason)
    assert outcome.derivatives is None and outcome.profile is None and outcome.earthworks is None
    assert source.fetched.count(source.fetched[3]) == 1  # błąd nieprzejściowy: bez ponowienia
    assert outcome.raster is None
    assert outcome.provenance is not None and outcome.provenance.complete is False
    assert any("części" in warning for warning in outcome.warnings)
    assert len(source.fetched) < len(plan_tiles(BoundingBox(0, 0, 134, 94), 1.0, 40))  # reszty nie pobierano


def test_first_part_outside_coverage_is_no_coverage() -> None:
    source = SyntheticSource(fail={0: _error("OUTSIDE_COVERAGE"), 1: _error("OUTSIDE_COVERAGE")})
    outcome = _tiled(SHAPES["non_square"], source, concurrency=1)
    assert (outcome.status, outcome.reason_code) == ("no_coverage", "OUTSIDE_COVERAGE")


def test_total_deadline_stops_downloading() -> None:
    source = SyntheticSource(delay_s=0.05)

    outcome = _tiled(SHAPES["with_hole"], source, total_deadline_s=0.08)

    assert (outcome.status, outcome.reason_code) == ("unavailable", "SERVICE_TIMEOUT")
    assert outcome.derivatives is None
    assert outcome.provenance is not None and outcome.provenance.error_code == "deadline"
    assert len(source.fetched) < 12


@pytest.mark.parametrize("limits", [{"max_total_pixels": 5_000}, {"max_tiles": 3}, {"max_total_pixels": 0}])
def test_total_caps_are_checked_before_fetch(limits: dict[str, int]) -> None:
    source = SyntheticSource()
    outcome = _tiled(SHAPES["non_square"], source, **limits)
    assert (outcome.status, outcome.reason_code) == ("unavailable", "RASTER_TOO_LARGE")
    assert source.fetched == [] and outcome.derivatives is None


def test_tiling_limits_validation() -> None:
    for wrong in ({"max_total_pixels": -1}, {"max_tiles": 0}, {"concurrency": 0}, {"total_deadline_s": 0}):
        with pytest.raises(ValueError):
            ReliefLimits(max_pixels=10, **wrong)  # type: ignore[arg-type]


def test_default_total_limits_cover_the_corpus_cases() -> None:
    assert settings.terrain_raster_max_pixels == 1_000_000
    assert settings.terrain_raster_max_bytes == 8 * 1024 * 1024
    assert settings.terrain_raster_timeout_seconds == 20.0
    assert 7_900_000 <= settings.terrain_raster_max_total_pixels < 119_000_000
    assert settings.terrain_raster_concurrency == 2
    # Bok części z pomiarów na usłudze; wydłużone okno 8 mln pikseli mieści się w limicie części.
    assert TILE_SIDE_PX == 700
    elongated = BoundingBox(0, 0, 1650, 4900)
    assert len(plan_tiles(elongated, 1.0, TILE_SIDE_PX)) <= settings.terrain_raster_max_tiles


@pytest.mark.parametrize("seed", [0, 1])
def test_order_statistic_is_exact_with_small_memory(seed: int) -> None:
    rng = np.random.default_rng(seed)
    values = np.concatenate([rng.random(4_000) * 3, np.zeros(3_000), np.full(2_000, 0.125), rng.random(500) * 1e-9])
    rng.shuffle(values)
    ordered = np.sort(values)

    def chunks():
        return iter(np.array_split(values, 17))

    for rank in (0, 1, 2_999, 3_000, 4_750, len(values) // 2, len(values) - 2, len(values) - 1):
        assert order_statistic(chunks, rank, limit=64) == ordered[rank]


@requires_gdal
def test_composition_downloads_large_parcel_in_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    def coverage(subsets) -> bytes:
        (_, min_x, max_x), (_, min_y, max_y) = subsets
        width, height = round(max_x - min_x), round(max_y - min_y)
        values = [
            [100.0 + 0.05 * (min_x + col - 637000) + 0.0007 * (max_y - row - 486000) ** 2 for col in range(width)]
            for row in range(height)
        ]
        return make_geotiff(values, origin_x=min_x, origin_y=max_y)

    parcel = box(637000, 486000, 637120, 486090)
    clear_native_grid_cache()
    whole_client = FakeWcsClient(coverage=coverage)
    whole = composition.run_terrain_relief(parcel, client=whole_client)  # type: ignore[arg-type]
    monkeypatch.setattr(settings, "terrain_raster_max_pixels", 2_500)
    parts_client = FakeWcsClient(coverage=coverage)
    parts = composition.run_terrain_relief(parcel, client=parts_client)  # type: ignore[arg-type]

    assert len(whole_client.coverage_calls) == 1 and len(parts_client.coverage_calls) == 6
    _assert_same_measurement(parts, whole)


# --- Ponowienia części po błędach przejściowych -------------------------------


def _transient(reason: str = "SERVICE_TIMEOUT") -> ElevationRasterError:
    return ElevationRasterError(
        "Usługa WCS NMT zawiodła chwilowo.", reason_code=reason, transient=True,
        provenance=Provenance(source_id="nmt_wcs", complete=False, error_code="transport"),
    )


@pytest.mark.parametrize("reason", ["SERVICE_TIMEOUT", "SERVICE_ERROR"])
def test_one_transient_part_failure_is_retried_and_changes_nothing(reason: str) -> None:
    parcel = SHAPES["non_square"]
    single = _single(parcel, SyntheticSource())
    clean, source = SyntheticSource(), SyntheticSource(fail={1: _transient(reason)})
    _tiled(parcel, clean, retry_delay_s=0)

    tiled = _tiled(parcel, source, retry_delay_s=0)

    _assert_same_measurement(tiled, single)
    assert len(source.fetched) == len(clean.fetched) + 1 and source.peak <= 2
    assert source.fetched.count(source.fetched[1]) == 2
    assert any(warning.startswith("Ponowiono 1 ") for warning in tiled.warnings)


def test_part_retries_exhausted_leave_no_statistics() -> None:
    source = SyntheticSource(fail={0: _transient(), 1: _transient(), 2: _transient()})

    outcome = _tiled(SHAPES["non_square"], source, concurrency=1, retry_delay_s=0)

    assert (outcome.status, outcome.reason_code) == ("unavailable", "SERVICE_TIMEOUT")
    assert outcome.derivatives is None and outcome.earthworks is None and outcome.profile is None
    assert len(source.fetched) == 3 and len(set(source.fetched)) == 1  # próba i dwa ponowienia tej samej części
    assert any("Ponowień części: 2." in warning for warning in outcome.warnings)


def test_retry_budget_is_shared_by_all_parts() -> None:
    # Każda część zawodzi raz: budżet 4 wystarcza na cztery, piąta porażka kończy analizę.
    source = SyntheticSource(fail={number: _transient() for number in (0, 2, 4, 6, 8)})

    outcome = _tiled(SHAPES["non_square"], source, concurrency=1, retry_delay_s=0)

    assert (outcome.status, outcome.reason_code) == ("unavailable", "SERVICE_TIMEOUT")
    assert len(source.fetched) == 9 and outcome.derivatives is None
    assert any("Pobrano 4 z " in warning for warning in outcome.warnings)


def test_no_retry_when_the_pause_would_pass_the_deadline() -> None:
    source = SyntheticSource(fail={0: _transient()})

    outcome = _tiled(SHAPES["non_square"], source, concurrency=1, retry_delay_s=60, total_deadline_s=30)

    assert (outcome.status, outcome.reason_code) == ("unavailable", "SERVICE_TIMEOUT")
    assert len(source.fetched) == 1 and outcome.derivatives is None


def test_retries_stay_inside_the_total_deadline() -> None:
    source = SyntheticSource(fail={number: _transient() for number in range(20)}, delay_s=0.05)

    outcome = _tiled(
        SHAPES["non_square"], source, concurrency=1, part_retries=20, retry_budget=20, retry_delay_s=0,
        total_deadline_s=0.12,
    )

    assert (outcome.status, outcome.reason_code) == ("unavailable", "SERVICE_TIMEOUT")
    assert 1 < len(source.fetched) < 6 and outcome.derivatives is None


def _wcs_source(handler) -> tuple[WcsElevationRasterSource, list[str]]:
    calls: list[str] = []

    def record(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return handler(request)

    def client(retries: int):
        built = build_ogc_client(
            source_id="nmt_wcs", urls=[SERVICE_URL], total_timeout_seconds=20, max_response_bytes=1_000_000, retries=retries
        )
        built._client = httpx.Client(transport=httpx.MockTransport(record))
        built._resolver = lambda _host: ["93.184.216.34"]
        built._sleep = lambda _seconds: None
        return built

    source = WcsElevationRasterSource(
        WcsCoverageContract(service_url=SERVICE_URL, coverage_id=COVERAGE_ID, vertical_datum=None),
        client(1), GdalRasterProcessor(command_timeout_s=5), max_bytes=1_000_000, part_client=client(0),
    )
    return source, calls


def _raise(error: type[httpx.TransportError]):
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("zerwane", request=request)

    return handler


def _status(code: int):
    return lambda _request: httpx.Response(code, text="x", headers={"content-type": "text/plain"})


@pytest.mark.parametrize(
    ("handler", "transient"),
    [
        (_raise(httpx.ReadTimeout), True),
        (_raise(httpx.RemoteProtocolError), True),
        (_raise(httpx.ConnectError), True),
        (_status(500), True),
        (_status(503), True),
        (_status(429), False),
        (_status(403), False),
        (lambda _r: httpx.Response(200, text="<html/>", headers={"content-type": "text/html"}), False),
        (lambda _r: httpx.Response(200, content=b"II*\x00zepsuty", headers={"content-type": "image/tiff"}), False),
    ],
    ids=["timeout", "disconnect", "connect", "500", "503", "429", "403", "contract", "decode"],
)
def test_part_request_is_sent_once_and_only_transient_errors_are_retryable(handler, transient: bool) -> None:
    source, calls = _wcs_source(handler)

    with pytest.raises(ElevationRasterError) as raised:
        source.fetch_part(BoundingBox(ORIGIN_X, ORIGIN_Y - 10, ORIGIN_X + 10, ORIGIN_Y), SPEC, 2.0)

    assert len(calls) == 1  # ponowienie należy do przypadku użycia, nie do klienta
    assert raised.value.transient is transient


def test_single_window_keeps_the_client_retry_and_composition_disables_it_for_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    source, calls = _wcs_source(_status(503))
    with pytest.raises(ElevationRasterError):
        source.fetch(BoundingBox(ORIGIN_X, ORIGIN_Y - 10, ORIGIN_X + 10, ORIGIN_Y), SPEC, 2.0)
    assert len(calls) == 2

    built: list[int] = []
    clients: list[FakeWcsClient] = []

    def fake(**kwargs):
        built.append(kwargs.get("retries", 1))
        clients.append(FakeWcsClient(coverage=OgcTransportError("HTTP 429", source=None)))
        return clients[-1]

    monkeypatch.setattr(composition, "build_ogc_client", fake)
    monkeypatch.setattr(settings, "terrain_raster_max_pixels", 2_500)
    clear_native_grid_cache()
    composition.run_terrain_relief(box(637000, 486000, 637120, 486090))

    assert built == [1, 0]
    assert clients[0].coverage_calls == [] and 1 <= len(clients[1].coverage_calls) <= 2  # 429 bez ponowień
