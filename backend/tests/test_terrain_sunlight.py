"""Sezonowe nasłonecznienie z rastra NMT (#321, ADR-074): rastry syntetyczne i niezależne obliczenie wzorami zamkniętymi.

Oczekiwane wartości liczy ``_expected_hours`` bez kodu produkcyjnego: deklinacja z almanachu Meeusa (inna niż szereg NOAA modelu),
a okno oświetlenia płaszczyzny nachylonej ku południowi/północy — z tożsamości ``cos θ = sin δ sin φ′ + cos δ cos φ′ cos ω``
(φ′ = φ − β dla płaszczyzny ku południowi, φ + β ku północy), całkowane z krokiem 0,1 min.
"""

from __future__ import annotations

import math
from datetime import date

import pytest

from app.modules.analysis.domain.terrain import ElevationGrid
from app.modules.analysis.domain.terrain_sunlight import (
    MAX_SAMPLES,
    compute_seasonal_sunlight,
    horizon_angle_tan,
)

LAT = 50.0
DATES = {3: 20, 6: 21, 9: 22, 12: 21}


def _grid(width: int, height: int, fn) -> ElevationGrid:  # type: ignore[no-untyped-def]
    values = tuple(fn(col + 0.5, height - row - 0.5) for row in range(height) for col in range(width))
    return ElevationGrid(width, height, 0.0, float(height), 1.0, values)


def _declination(month: int, day: int) -> float:
    """Deklinacja z almanachu (Meeus, niskiej dokładności): długość ekliptyczna Słońca i nachylenie ekliptyki — inna metoda niż szereg NOAA."""
    n = date(2023, month, day).toordinal() + 1721425.0 - 2451545.0  # doba juliańska 12:00 UT − J2000
    mean_longitude = 280.460 + 0.9856474 * n
    anomaly = math.radians(357.528 + 0.9856003 * n)
    ecliptic_longitude = math.radians(mean_longitude + 1.915 * math.sin(anomaly) + 0.020 * math.sin(2 * anomaly))
    obliquity = math.radians(23.439 - 0.0000004 * n)
    return math.asin(math.sin(obliquity) * math.sin(ecliptic_longitude))


def _expected_hours(lat: float, month: int, day: int, slope_deg: float = 0.0, facing: str = "S") -> float:
    delta = _declination(month, day)
    phi = math.radians(lat)
    beta = math.radians(slope_deg)
    phi_eff = phi - beta if facing == "S" else phi + beta
    lit = 0.0
    step_min = 0.1
    omega = -math.pi
    while omega < math.pi:
        sin_alt = math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.cos(omega)
        cos_theta = math.sin(delta) * math.sin(phi_eff) + math.cos(delta) * math.cos(phi_eff) * math.cos(omega)
        # Model liczy refrakcję (−0,833°): płaska powierzchnia jest oświetlona od wschodu do zachodu tarczy, nachylona — gdy cos θ ≥ 0.
        incident_ok = cos_theta >= 0.0 or (slope_deg == 0.0 and sin_alt > math.sin(math.radians(-0.833)))
        if sin_alt > math.sin(math.radians(-0.833)) and incident_ok:
            lit += step_min / 60.0
        omega += math.radians(step_min * 15.0 / 60.0)
    return lit


def _mask(width: int, height: int) -> list[bool]:
    return [True] * (width * height)


@pytest.mark.parametrize("month", [3, 6, 9, 12])
def test_flat_terrain_gets_the_whole_day_length(month: int) -> None:
    grid = _grid(20, 20, lambda x, y: 100.0)
    result = compute_seasonal_sunlight(grid, _mask(20, 20), LAT)
    assert result is not None
    day = next(d for d in result.days if d.month == month)
    assert day.mean_sun_hours == day.min_sun_hours == day.max_sun_hours == day.day_length_h
    assert day.mean_sun_hours == pytest.approx(_expected_hours(LAT, month, DATES[month]), abs=0.12)


@pytest.mark.parametrize("facing,sign", [("S", -1.0), ("N", 1.0)])
@pytest.mark.parametrize("month", [3, 6, 9, 12])
def test_30_degree_slope_matches_closed_form_independent_of_the_code(month: int, facing: str, sign: float) -> None:
    # Wysokość rośnie ku północy (sign = −1) → stok ku południu; maleje ku północy (sign = +1) → stok ku północy. Nachylenie 30° (tan = 0,5774).
    grid = _grid(40, 40, lambda x, y: 100.0 - sign * math.tan(math.radians(30.0)) * y)
    result = compute_seasonal_sunlight(grid, _mask(40, 40), LAT)
    assert result is not None
    day = next(d for d in result.days if d.month == month)
    assert day.mean_sun_hours == pytest.approx(_expected_hours(LAT, month, DATES[month], 30.0, facing), abs=0.3)


def test_45_degree_north_slope_is_dark_in_winter_and_lit_all_day_in_summer() -> None:
    # Przy φ = 50° i stoku 45° ku północy (φ + β > 90°) latem Słońce świeci cały dzień; zimą i przy równonocy (wysokość w południe
    # ≤ 40° < 45°) stok ku północy nie dostaje wiązki bezpośredniej — wynik 0 h to wynik modelu, nie brak danych.
    south = compute_seasonal_sunlight(_grid(30, 30, lambda x, y: 100.0 + y), _mask(30, 30), LAT)
    north = compute_seasonal_sunlight(_grid(30, 30, lambda x, y: 100.0 - y), _mask(30, 30), LAT)
    assert south is not None and north is not None
    by = {d.month: d.mean_sun_hours for d in south.days}
    bn = {d.month: d.mean_sun_hours for d in north.days}
    assert by[12] == pytest.approx(8.07, abs=0.05) and bn[12] == 0.0
    assert by[3] > 11.5 and bn[3] == 0.0
    assert bn[6] == pytest.approx(16.37, abs=0.1)
    assert by[6] < bn[6]  # latem stok południowy 45° ma krótszy dzień niż północny (Słońce wcześnie i późno za jego płaszczyzną)


def test_wall_to_the_east_blocks_the_morning_sun() -> None:
    # Ściana N–S (+1000 m) w kolumnach ≥ 25, 3–8 m na wschód od próbkowanych pikseli (kolumny 17–22), okno 300 wierszy, żeby promienie
    # nie wychodziły z okna przed ścianą: Słońce ze wschodu (azymut < 180°) jest zasłonięte, po południu nie. Oczekiwanie: ok. połowa
    # długości dnia przy równonocy (czas po górowaniu), liczona niezależnie wzorem zamkniętym.
    width, height = 60, 300
    grid = _grid(width, height, lambda x, y: 1100.0 if x >= 25 else 100.0)
    mask = [(i % width) in range(17, 23) and (i // width) in range(140, 160) for i in range(width * height)]
    result = compute_seasonal_sunlight(grid, mask, LAT)
    assert result is not None
    for month in (3, 9):
        day = next(d for d in result.days if d.month == month)
        assert day.mean_sun_hours == pytest.approx(_expected_hours(LAT, month, DATES[month]) / 2.0, abs=0.3)
        assert day.mean_sun_hours < day.day_length_h - 4.0


def test_horizon_angle_matches_geometry_of_a_wall() -> None:
    grid = _grid(60, 30, lambda x, y: 1100.0 if x >= 25 else 100.0)
    col, row = 10, 15  # środek piksela x = 10,5; ściana zaczyna się między kolumną 24 a 25 (x = 24,5…25,5)
    tangent = horizon_angle_tan(grid, col, row, 90.0)  # prosto na wschód
    assert tangent == pytest.approx(1000.0 / 15.0, rel=0.1)  # 1000 m wysokości w odległości ok. 15 m (rampa dwuliniowa na krawędzi)
    assert horizon_angle_tan(grid, col, row, 270.0) == pytest.approx(0.0, abs=1e-9)  # na zachód teren płaski


def test_sample_count_is_capped_and_deterministic() -> None:
    grid = _grid(60, 60, lambda x, y: 100.0 + 0.01 * x)
    first = compute_seasonal_sunlight(grid, _mask(60, 60), LAT)
    second = compute_seasonal_sunlight(grid, _mask(60, 60), LAT)
    assert first is not None and first == second
    assert first.sample_count == MAX_SAMPLES and first.eligible_pixel_count == 58 * 58


def test_nodata_pixels_have_no_gradient_and_are_not_sampled() -> None:
    values = [100.0] * 100
    for i in range(0, 40):
        values[i] = None  # type: ignore[call-overload]
    grid = ElevationGrid(10, 10, 0.0, 10.0, 1.0, tuple(values))
    result = compute_seasonal_sunlight(grid, _mask(10, 10), LAT)
    assert result is not None and result.eligible_pixel_count < 64
    all_none = ElevationGrid(5, 5, 0.0, 5.0, 1.0, (None,) * 25)
    assert compute_seasonal_sunlight(all_none, _mask(5, 5), LAT) is None  # brak wyniku, nie 0 godzin


def test_polar_day_has_null_hours_not_zero() -> None:
    grid = _grid(10, 10, lambda x, y: 100.0)
    result = compute_seasonal_sunlight(grid, _mask(10, 10), 80.0)
    assert result is not None
    june = next(d for d in result.days if d.month == 6)
    december = next(d for d in result.days if d.month == 12)
    assert june.polar == "dzień polarny" and june.mean_sun_hours is None
    assert december.polar == "noc polarna" and december.mean_sun_hours is None


def test_mask_size_mismatch_is_rejected() -> None:
    with pytest.raises(ValueError):
        compute_seasonal_sunlight(_grid(5, 5, lambda x, y: 1.0), [True] * 3, LAT)
