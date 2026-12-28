"""Nasłonecznienie i objętość z realnego NMT (#321): wynik modułu kontra niezależne obliczenie w NumPy.

Rastry to zamrożone odpowiedzi WCS GUGiK (``tests/fixtures/terrain/real`` i ``tests/fixtures/terrain/parcel_23_8``; SHA-256 w
manifestach), dekodowane produkcyjnym adapterem (GDAL). Obliczenie niezależne nie używa kodu modułów ``earthworks`` ani
``terrain_sunlight``: objętości to sumy NumPy po masce z ``shapely.contains_xy``; nasłonecznienie — wszystkie piksele działki (nie
próbka), gradient różnicą centralną (nie Horn), krok 1 min (nie 6), horyzont promieniem po najbliższych pikselach i deklinacja
z almanachu Meeusa (nie szereg NOAA). OnGeo nie było odpytywane: wartości dla działki 23/8 to porównanie dwóch niezależnych
implementacji, a nie porównanie z serwisem komercyjnym.
"""

from __future__ import annotations

import json
import math
import subprocess
from datetime import date
from pathlib import Path

import numpy as np
import pytest
import shapely
from shapely import from_wkt

from app.modules.analysis.application.terrain import ReliefLimits, analyze_parcel_relief
from app.modules.analysis.infrastructure.terrain_raster import (
    ShapelyParcelFootprint,
    WcsCoverageContract,
    WcsElevationRasterSource,
)
from app.modules.imports.composition import GdalRasterProcessor
from scripts.compare_terrain_reference import COVERAGE_ID, SERVICE_URL, _FrozenClient
from tests.terrain_fixtures import requires_gdal

pytestmark = requires_gdal

TERRAIN = Path(__file__).parent / "fixtures" / "terrain"
CASES = {
    "gora_kalwaria_23_8": (TERRAIN / "parcel_23_8", None),
    "zakopane_stok": (TERRAIN / "real", None),
    "warszawa_plasko": (TERRAIN / "real", None),
}
LATITUDE = {"gora_kalwaria_23_8": 51.989, "zakopane_stok": 49.30, "warszawa_plasko": 52.23}
DATES = ((3, 20), (6, 21), (9, 22), (12, 21))


def _run(slug: str):  # type: ignore[no-untyped-def]
    directory = CASES[slug][0]
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest if isinstance(manifest, dict) else {item["slug"]: item for item in manifest}[slug]
    geometry = from_wkt((directory / f"{slug}.wkt").read_text(encoding="utf-8"))
    client = _FrozenClient(
        describe=(TERRAIN / "wcs_describecoverage.xml").read_bytes(),
        coverage=(directory / f"{slug}.tif").read_bytes(),
        request_url=entry["wcs_request_url"],
    )
    source = WcsElevationRasterSource(
        WcsCoverageContract(service_url=SERVICE_URL, coverage_id=COVERAGE_ID),
        client,  # type: ignore[arg-type]
        GdalRasterProcessor(command_timeout_s=300),  # test sprawdza wartości, nie czas; zapas na obciążoną maszynę
        max_bytes=16 * 1024 * 1024,
    )
    outcome = analyze_parcel_relief(
        ShapelyParcelFootprint(geometry), source, ReliefLimits(max_pixels=4_000_000), latitude_deg=LATITUDE[slug]
    )
    return geometry, outcome


def _declination(month: int, day: int) -> float:
    n = date(2023, month, day).toordinal() + 1721425.0 - 2451545.0
    mean_longitude = 280.460 + 0.9856474 * n
    anomaly = math.radians(357.528 + 0.9856003 * n)
    longitude = math.radians(mean_longitude + 1.915 * math.sin(anomaly) + 0.020 * math.sin(2 * anomaly))
    return math.asin(math.sin(math.radians(23.439)) * math.sin(longitude))


def _read_ascii_grid(tif: Path, tmp_path: Path) -> tuple[np.ndarray, float, float, float]:
    """Niezależny od adaptera produkcyjnego odczyt GeoTIFF: ``gdal_translate -of AAIGrid`` → (wartości, x_min, y_max, rozdzielczość).

    Kontrakt NMT: dokładne 0.0 bez znacznika NoData oznacza brak danych (maskowane tu jak w adapterze).
    """
    out = tmp_path / "grid.asc"
    subprocess.run(["gdal_translate", "-q", "-of", "AAIGrid", str(tif), str(out)], check=True, capture_output=True)
    lines = out.read_text(encoding="utf-8").splitlines()
    header_lines = [line for line in lines if line.split()[0].replace("_", "").isalpha()]  # ncols … cellsize [nodata_value]
    header = {parts[0].lower(): float(parts[1]) for parts in (line.split() for line in header_lines)}
    values = np.array(
        [[float(item) for item in line.split()] for line in lines[len(header_lines):] if line.strip()], dtype=float
    )
    values[(values == header.get("nodata_value", -9999.0)) | (values == 0.0)] = np.nan
    resolution = header["cellsize"]
    return values, header["xllcorner"], header["yllcorner"] + header["nrows"] * resolution, resolution


def _independent_volumes(values: np.ndarray, mask: np.ndarray) -> dict[str, float]:
    z = values[mask & ~np.isnan(values)]
    mean = float(z.mean())
    cut = float(np.clip(z - mean, 0, None).sum())
    fill = float(np.clip(mean - z, 0, None).sum())
    return {"mean": mean, "cut": cut, "fill": fill, "n": int(z.size)}


def _independent_plane(values: np.ndarray, mask: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> dict[str, float]:
    sel = mask & ~np.isnan(values)
    design = np.column_stack([np.ones(sel.sum()), xs[sel] - xs[sel].mean(), ys[sel] - ys[sel].mean()])
    coefficients, *_ = np.linalg.lstsq(design, values[sel], rcond=None)
    residual = values[sel] - design @ coefficients
    return {
        "cut": float(np.clip(residual, 0, None).sum()),
        "fill": float(np.clip(-residual, 0, None).sum()),
        "slope_pct": float(100 * math.hypot(coefficients[1], coefficients[2])),
    }


def _independent_hours(values: np.ndarray, mask: np.ndarray, resolution: float, latitude: float, month: int, day: int) -> float:
    rows, cols = values.shape
    d_row, d_col = np.gradient(values, resolution)
    eligible = mask & np.isfinite(d_row) & np.isfinite(d_col)
    # Tylko piksele działki (listy 1D): wiersze rosną ku południu, więc d/d(północ) = −d_row; normalna (−dE, −dN, 1).
    pr, pc = np.nonzero(eligible)
    nx, ny = -d_col[pr, pc], d_row[pr, pc]
    norm = np.sqrt(nx**2 + ny**2 + 1.0)
    nx, ny, nz = nx / norm, ny / norm, 1.0 / norm
    z0 = values[pr, pc]
    delta = _declination(month, day)
    phi = math.radians(latitude)
    cos_omega0 = (math.sin(math.radians(-0.833)) - math.sin(phi) * math.sin(delta)) / (math.cos(phi) * math.cos(delta))
    omega0 = math.acos(cos_omega0)
    lit = np.zeros(pr.size)
    dt_h = 1.0 / 60.0
    omega = -omega0
    while omega <= omega0:  # krok 1 min: ω co 0,25°
        sin_alt = math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.cos(omega)
        alt = max(math.asin(sin_alt), 0.0)
        azimuth = math.atan2(math.sin(omega), math.cos(omega) * math.sin(phi) - math.tan(delta) * math.cos(phi)) + math.pi
        sx, sy, sz = math.sin(azimuth) * math.cos(alt), math.cos(azimuth) * math.cos(alt), math.sin(alt)
        facing = (nx * sx + ny * sy + nz * sz) >= 0
        horizon = np.zeros(pr.size)
        for k in range(1, int(300 / resolution) + 1):
            c = np.rint(pc + k * math.sin(azimuth)).astype(int)
            r = np.rint(pr - k * math.cos(azimuth)).astype(int)
            inside = (c >= 0) & (c < cols) & (r >= 0) & (r < rows)
            if not inside.any():
                break
            sampled = np.full(pr.size, np.nan)
            sampled[inside] = values[r[inside], c[inside]]
            horizon = np.fmax(horizon, np.nan_to_num((sampled - z0) / (k * resolution), nan=0.0))
        lit += (facing & (math.tan(alt) >= horizon)) * dt_h
        omega += math.radians(0.25)
    return float(lit.mean())


@pytest.mark.parametrize("slug", list(CASES))
def test_volumes_and_sunlight_match_independent_numpy_computation(slug: str, tmp_path: Path) -> None:
    geometry, outcome = _run(slug)
    assert outcome.status == "available" and outcome.earthworks is not None and outcome.sunlight is not None

    values, origin_x, origin_y, resolution = _read_ascii_grid(CASES[slug][0] / f"{slug}.tif", tmp_path)
    xs = origin_x + (np.arange(values.shape[1]) + 0.5) * resolution
    ys = origin_y - (np.arange(values.shape[0]) + 0.5) * resolution
    grid_x, grid_y = np.meshgrid(xs, ys)
    mask = shapely.intersects_xy(geometry, grid_x, grid_y)

    volumes = _independent_volumes(values, mask)
    level = next(item for item in outcome.earthworks.scenarios if item.scenario_id == "level_at_mean_height")
    assert outcome.earthworks.pixel_count == volumes["n"]
    assert level.reference_height_m == pytest.approx(volumes["mean"], abs=0.001)
    assert level.cut_m3 == pytest.approx(volumes["cut"], abs=0.06) and level.fill_m3 == pytest.approx(volumes["fill"], abs=0.06)
    plane = next(item for item in outcome.earthworks.scenarios if item.scenario_id == "best_fit_plane")
    reference = _independent_plane(values, mask, grid_x, grid_y)
    assert plane.cut_m3 == pytest.approx(reference["cut"], abs=0.06) and plane.fill_m3 == pytest.approx(reference["fill"], abs=0.06)
    assert plane.plane_slope_pct == pytest.approx(reference["slope_pct"], abs=0.01)

    for day in outcome.sunlight.days:
        expected = _independent_hours(values, mask, resolution, LATITUDE[slug], day.month, day.day)
        assert day.mean_sun_hours == pytest.approx(expected, abs=0.3), (slug, day.month)
        assert day.min_sun_hours is not None and day.max_sun_hours is not None
        assert day.min_sun_hours <= day.mean_sun_hours <= day.max_sun_hours <= day.day_length_h + 1e-9
