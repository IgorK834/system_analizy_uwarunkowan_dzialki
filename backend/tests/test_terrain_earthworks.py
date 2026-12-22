"""Objętość robót ziemnych z rastra NMT (#321, ADR-074): rastry syntetyczne o znanym, policzonym ręcznie wyniku."""

from __future__ import annotations

import math

import pytest

from app.modules.analysis.domain.earthworks import (
    BEST_FIT_PLANE,
    LEVEL_AT_MEAN,
    compute_earthworks,
    fit_plane,
)
from app.modules.analysis.domain.terrain import ElevationGrid


def _grid(width: int, height: int, fn) -> ElevationGrid:  # type: ignore[no-untyped-def]
    """Raster 1 m; ``fn(x, y)`` w środku piksela, x na wschód, y na północ (wiersz 0 = północ)."""
    values = tuple(fn(col + 0.5, height - row - 0.5) for row in range(height) for col in range(width))
    return ElevationGrid(width, height, 0.0, float(height), 1.0, values)


def _by_id(summary):  # type: ignore[no-untyped-def]
    return {item.scenario_id: item for item in summary.scenarios}


def test_east_ramp_has_known_cut_and_fill_to_mean_level_and_zero_to_plane() -> None:
    # z = 0,1·x na 20×10 pikselach: średnia 1,0 m; wykop = 10 wierszy × Σ_{k=0,5…9,5} 0,1·k = 10 × 0,1 × 50 = 50 m³ (nasyp tyle samo).
    grid = _grid(20, 10, lambda x, y: 0.1 * x)
    summary = compute_earthworks(grid, [True] * 200)
    assert summary is not None and summary.pixel_count == 200
    assert summary.analysed_area_m2 == 200.0 and summary.valid_area_share_pct == 100.0
    level = _by_id(summary)[LEVEL_AT_MEAN]
    assert level.reference_height_m == pytest.approx(1.0)
    assert level.cut_m3 == pytest.approx(50.0) and level.fill_m3 == pytest.approx(50.0)
    assert level.net_m3 == pytest.approx(0.0, abs=0.1)
    assert level.max_cut_depth_m == pytest.approx(0.95) and level.max_fill_height_m == pytest.approx(0.95)
    plane = _by_id(summary)[BEST_FIT_PLANE]
    assert plane.cut_m3 == 0.0 and plane.fill_m3 == 0.0
    assert plane.plane_slope_pct == pytest.approx(10.0)
    assert plane.plane_downslope_azimuth_deg == pytest.approx(270.0)  # teren opada ku zachodowi


def test_tilted_plane_slope_and_downslope_direction() -> None:
    # z = 0,2·x + 0,1·y: spadek √(0,2²+0,1²) = 22,36%, opada ku azymutowi atan2(−0,2; −0,1) = 243,4°.
    grid = _grid(12, 12, lambda x, y: 50.0 + 0.2 * x + 0.1 * y)
    plane = _by_id(compute_earthworks(grid, [True] * 144))[BEST_FIT_PLANE]  # type: ignore[arg-type]
    assert plane.plane_slope_pct == pytest.approx(100.0 * math.hypot(0.2, 0.1), abs=0.01)
    assert plane.plane_downslope_azimuth_deg == pytest.approx(243.4, abs=0.1)
    assert plane.cut_m3 == pytest.approx(0.0, abs=0.05) and plane.fill_m3 == pytest.approx(0.0, abs=0.05)


def test_central_bump_volumes_computed_by_hand() -> None:
    # Płaski raster 10×10 na 100 m z garbem 2×2 wyższym o 1 m: średnia 100,04; wykop = 4·0,96 = 3,84 m³; nasyp = 96·0,04 = 3,84 m³.
    grid = _grid(10, 10, lambda x, y: 101.0 if 4 <= x <= 6 and 4 <= y <= 6 else 100.0)
    level = _by_id(compute_earthworks(grid, [True] * 100))[LEVEL_AT_MEAN]  # type: ignore[arg-type]
    assert level.reference_height_m == pytest.approx(100.04)
    assert level.cut_m3 == pytest.approx(3.8) and level.fill_m3 == pytest.approx(3.8)  # 3,84 zaokrąglone do 0,1 m³
    assert level.max_cut_depth_m == pytest.approx(0.96) and level.max_fill_height_m == pytest.approx(0.04)


def test_nodata_is_skipped_not_zeroed_and_share_is_reported() -> None:
    grid = _grid(10, 10, lambda x, y: 100.0)
    values = list(grid.values)
    for i in range(25):
        values[i] = None  # 25 pikseli bez danych (NoData ≠ 0 m n.p.m.: zero dałoby ogromny nasyp)
    holed = ElevationGrid(10, 10, 0.0, 10.0, 1.0, tuple(values))
    summary = compute_earthworks(holed, [True] * 100)
    assert summary is not None
    assert summary.pixel_count == 75 and summary.parcel_pixel_count == 100
    assert summary.valid_area_share_pct == 75.0 and summary.analysed_area_m2 == 75.0
    level = _by_id(summary)[LEVEL_AT_MEAN]
    assert level.cut_m3 == 0.0 and level.fill_m3 == 0.0


def test_mask_limits_the_computation_to_parcel_pixels() -> None:
    grid = _grid(10, 10, lambda x, y: 0.1 * x)
    mask = [(i % 10) < 5 for i in range(100)]  # tylko lewa połowa
    summary = compute_earthworks(grid, mask)
    assert summary is not None and summary.pixel_count == 50 and summary.parcel_pixel_count == 50
    # z = 0,1·x dla x = 0,5…4,5 w 10 wierszach: średnia 0,25; wykop = 10 × Σ_{x>2,5} 0,1(x − 2,5) = 10 × 0,1 × (0,5+1,5) → patrz niżej
    level = _by_id(summary)[LEVEL_AT_MEAN]
    expected_cut = 10 * sum(0.1 * (x + 0.5) - 0.25 for x in range(5) if 0.1 * (x + 0.5) > 0.25)
    assert level.cut_m3 == pytest.approx(round(expected_cut, 1))


def test_no_measured_pixels_returns_none_not_zero_volume() -> None:
    grid = ElevationGrid(3, 3, 0.0, 3.0, 1.0, (None,) * 9)
    assert compute_earthworks(grid, [True] * 9) is None
    assert compute_earthworks(_grid(3, 3, lambda x, y: 1.0), [False] * 9) is None


def test_collinear_pixels_have_no_plane_but_keep_level_scenario() -> None:
    grid = _grid(6, 1, lambda x, y: 10.0 + x)
    summary = compute_earthworks(grid, [True] * 6)
    assert summary is not None
    assert set(_by_id(summary)) == {LEVEL_AT_MEAN}
    assert fit_plane([(0.0, 0.0, 1.0), (1.0, 0.0, 2.0), (2.0, 0.0, 3.0)]) is None


def test_mask_size_mismatch_is_rejected() -> None:
    with pytest.raises(ValueError):
        compute_earthworks(_grid(3, 3, lambda x, y: 1.0), [True] * 4)


def test_values_do_not_depend_on_epsg_2180_offsets() -> None:
    grid = ElevationGrid(
        20, 10, 637000.343266, 486100.66941, 1.0,
        tuple(0.1 * (col + 0.5) for _row in range(10) for col in range(20)),
    )
    plane = _by_id(compute_earthworks(grid, [True] * 200))[BEST_FIT_PLANE]  # type: ignore[arg-type]
    assert plane.plane_slope_pct == pytest.approx(10.0) and plane.cut_m3 == pytest.approx(0.0, abs=0.05)
