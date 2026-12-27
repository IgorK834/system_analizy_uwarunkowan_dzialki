"""Sezonowe nasłonecznienie działki z rastra NMT (#321, AU-215, ADR-074): godziny bezpośredniego Słońca na dobę w czterech datach.

Czysty Python. Moduł **nie powiela** geometrii Słońca z BK-805 (``domain/sunlight.py``): korzysta z jej deklinacji, kąta godzinnego
wschodu, wysokości i azymutu Słońca oraz stałych (daty charakterystyczne, tarcza Słońca −0,833°). BK-805 daje szybki model
zamknięty dla jednej średniej powierzchni (wiersz „nasłonecznienie” macierzy dodatkowych uwarunkowań); ten moduł rozstrzyga
nasłonecznienie piksel po pikselu: lokalny spadek i ekspozycja (Horn, jak w BK-302) oraz zacienienie reliefem w oknie rastra.

Metoda (wersjonowana ``MODEL_VERSION``): dla wybranych pikseli działki (ekspozycja i spadek z okna 3×3) dla każdej daty
przechodzimy dzień od wschodu do zachodu w równych krokach kąta godzinnego (środki przedziałów, ≤ ``TIME_STEP_MINUTES``
minut, więc dzień płaski bez przeszkód daje dokładnie długość dnia). Piksel jest oświetlony w kroku, gdy (1) Słońce jest nad
horyzontem, (2) jego promień pada na przednią stronę lokalnej powierzchni (cos kąta padania > 0) oraz (3) wysokość Słońca
przekracza kąt horyzontu terenu w kierunku Słońca. Horyzont terenu: maksimum kąta wzniesienia punktów rastra wzdłuż promienia
(krok = piksel) do końca okna, w sektorach azymutu co ``HORIZON_SECTOR_DEG``. Wynik: średnia, minimum i maksimum godzin na
dobę po próbkowanych pikselach oraz długość dnia nad płaskim horyzontem jako odniesienie.

Ograniczenia, które wynik powtarza: tylko zacienienie reliefem NMT w pobranym oknie (obrys działki + bufor 2 piksele) — cień
zabudowy, drzew i wzniesień poza oknem nie jest liczony, więc godziny są **górną granicą** dla terenu zabudowanego i zadrzewionego;
bezchmurne niebo; liczba pikseli ograniczona do ``MAX_SAMPLES`` (równomierne rzedzenie w kolejności wierszy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Final, Sequence

from app.modules.analysis.domain.sunlight import (
    CHARACTERISTIC_DATES,
    SUNRISE_ALTITUDE_DEG,
    declination_rad,
    sun_altitude_azimuth,
    sunrise_hour_angle_rad,
)
from app.modules.analysis.domain.terrain import ElevationGrid, HeightGrid, horn_gradient

MODEL_VERSION: Final[str] = "terrain-sunlight-direct-horizon/1.0"
TIME_STEP_MINUTES: Final[float] = 6.0
HORIZON_SECTOR_DEG: Final[float] = 10.0
MAX_SAMPLES: Final[int] = 400
MAX_SEARCH_DISTANCE_M: Final[float] = 300.0
# Rok odniesienia tylko wybiera dzień roku (deklinacja zmienia się o < 0,01° między latami): wynik nie zależy od daty analizy.
REFERENCE_YEAR: Final[int] = 2023
REASON_NO_SAMPLES: Final[str] = "NO_VALID_SAMPLES"
REASON_LATITUDE_UNKNOWN: Final[str] = "LATITUDE_UNKNOWN"

ASSUMPTIONS: Final[tuple[str, ...]] = (
    "bezchmurne niebo, tylko wiązka bezpośrednia; refrakcja i tarcza Słońca (−0,833°); pozycja Słońca jak w modelu BK-805 (przybliżenie NOAA)",
    "zacienienie wyłącznie reliefem NMT w pobranym oknie rastra (obrys działki i bufor 2 piksele); NMT nie zawiera zabudowy ani roślinności, "
    "więc cień budynków, drzew i wzniesień poza oknem nie jest liczony — godziny są górną granicą dla terenu zabudowanego i zadrzewionego",
    f"lokalna powierzchnia z okna 3×3 (Horn); horyzont w sektorach {int(HORIZON_SECTOR_DEG)}° i do {int(MAX_SEARCH_DISTANCE_M)} m lub brzegu okna",
    f"średnia, minimum i maksimum po największej liczbie pikseli ≤ {MAX_SAMPLES} (równomierne rzedzenie); krok czasu ≤ {int(TIME_STEP_MINUTES)} min",
    "wynik nie jest dokumentacją nasłonecznienia wg przepisów techniczno-budowlanych (WT) ani badaniem wnikania światła do pomieszczeń",
)


@dataclass(frozen=True)
class SeasonalSunlightDay:
    label: str
    month: int
    day: int
    day_length_h: float
    mean_sun_hours: float | None
    min_sun_hours: float | None
    max_sun_hours: float | None
    polar: str | None = None


@dataclass(frozen=True)
class SeasonalSunlight:
    latitude_deg: float
    sample_count: int
    eligible_pixel_count: int
    days: tuple[SeasonalSunlightDay, ...]


def _sample_pixels(grid: ElevationGrid, inside_mask: Sequence[bool]) -> tuple[list[tuple[int, int, float, float]], int]:
    """Piksele działki z gradientem (col, row, dz_east, dz_north) po równomiernym rzedzeniu do ``MAX_SAMPLES`` i ich pełna liczba."""
    eligible: list[tuple[int, int, float, float]] = []
    for row in range(1, grid.height - 1):
        base = row * grid.width
        for col in range(1, grid.width - 1):
            if not inside_mask[base + col] or grid.values[base + col] is None:
                continue
            gradient = horn_gradient(grid, col, row)
            if gradient is not None:
                eligible.append((col, row, gradient[0], gradient[1]))
    total = len(eligible)
    return [eligible[index] for index in sample_indices(total)], total


def sample_indices(total: int) -> list[int]:
    """Numery próbkowanych pikseli wśród ``total`` kwalifikujących się w kolejności wierszy (równomierne rzedzenie)."""
    if total <= MAX_SAMPLES:
        return list(range(total))
    return [int(i * total / MAX_SAMPLES) for i in range(MAX_SAMPLES)]


def _sector_count() -> int:
    return int(round(360.0 / HORIZON_SECTOR_DEG))


def horizon_angle_tan(grid: HeightGrid, col: int, row: int, azimuth_deg: float) -> float:
    """Tangens kąta horyzontu terenu w kierunku azymutu (≥ 0 gdy teren wznosi się, ujemny gdy opada; −∞ dla braku punktów).

    Promień idzie co piksel w stronę azymutu (0° = N, zgodnie z ruchem wskazówek) do końca okna albo ``MAX_SEARCH_DISTANCE_M``;
    NoData jest pomijane (nie tworzy przeszkody). Zwraca maksimum ``(z − z0) / odległość``.
    """
    z0 = grid.value(col, row)
    if z0 is None:
        return -math.inf
    sin_a = math.sin(math.radians(azimuth_deg))
    cos_a = math.cos(math.radians(azimuth_deg))
    steps = int(MAX_SEARCH_DISTANCE_M / grid.resolution)
    best = -math.inf
    width, height, values = grid.width, grid.height, grid.values
    for k in range(1, steps + 1):
        # Współrzędne w pikselach względem środków pikseli; wiersz rośnie ku południowi, więc ruch ku północy zmniejsza numer wiersza.
        u = col + k * sin_a
        v = row - k * cos_a
        c0 = int(math.floor(u))
        r0 = int(math.floor(v))
        if c0 < 0 or r0 < 0 or c0 + 1 >= width or r0 + 1 >= height:
            if u < 0 or v < 0 or u > width - 1 or v > height - 1:
                break
            c0 = min(c0, width - 2)
            r0 = min(r0, height - 2)
        fu = u - c0
        fv = v - r0
        a = values[r0 * width + c0]
        b = values[r0 * width + c0 + 1]
        c = values[(r0 + 1) * width + c0]
        d = values[(r0 + 1) * width + c0 + 1]
        if a is None or b is None or c is None or d is None:
            continue
        value = (a * (1 - fu) + b * fu) * (1 - fv) + (c * (1 - fu) + d * fu) * fv
        tangent = (value - z0) / (k * grid.resolution)
        if tangent > best:
            best = tangent
    return best


def _sun_positions(latitude_deg: float, day: date) -> tuple[list[tuple[float, float]], float, str | None, float]:
    """Położenia Słońca (wysokość, azymut) w środkach równych przedziałów dnia, długość kroku [h], polar i długość dnia [h]."""
    delta = declination_rad(day.timetuple().tm_yday)
    omega0 = sunrise_hour_angle_rad(latitude_deg, delta)
    if omega0 is None:
        noon_alt = 90.0 - abs(latitude_deg - math.degrees(delta))
        polar = "dzień polarny" if noon_alt + SUNRISE_ALTITUDE_DEG > 0 else "noc polarna"
        return [], 0.0, polar, 24.0 if polar == "dzień polarny" else 0.0
    day_length_h = 2.0 * math.degrees(omega0) / 15.0
    n = max(1, math.ceil(day_length_h * 60.0 / TIME_STEP_MINUTES))
    step = 2.0 * omega0 / n
    positions = []
    for i in range(n):
        omega = -omega0 + (i + 0.5) * step
        altitude, azimuth = sun_altitude_azimuth(latitude_deg, delta, omega)
        positions.append((math.degrees(altitude), math.degrees(azimuth)))
    return positions, day_length_h / n, None, day_length_h


def compute_seasonal_sunlight(
    grid: ElevationGrid, inside_mask: Sequence[bool], latitude_deg: float
) -> SeasonalSunlight | None:
    """Godziny bezpośredniego Słońca na dobę w czterech datach charakterystycznych; ``None`` bez pikseli z gradientem."""
    if len(inside_mask) != grid.width * grid.height:
        raise ValueError("Maska działki nie odpowiada wymiarom rastra.")
    samples, eligible = _sample_pixels(grid, inside_mask)
    return sunlight_for_samples(grid, samples, eligible, latitude_deg)


def sunlight_for_samples(
    grid: HeightGrid, samples: Sequence[tuple[int, int, float, float]], eligible: int, latitude_deg: float
) -> SeasonalSunlight | None:
    """Godziny Słońca dla wybranych pikseli (col, row, dz_east, dz_north); ``None`` bez próbek."""
    if not samples:
        return None
    sectors = _sector_count()
    horizon_cache: dict[tuple[int, int, int], float] = {}

    def sector_tan(col: int, row: int, sector: int) -> float:
        key = (col, row, sector)
        cached = horizon_cache.get(key)
        if cached is None:
            # Ujemny horyzont (teren opada) i brak punktów w promieniu nie zasłaniają Słońca (wysokość ≥ 0°) — obcinamy do 0.
            cached = max(0.0, horizon_angle_tan(grid, col, row, sector * HORIZON_SECTOR_DEG))
            horizon_cache[key] = cached
        return cached

    def horizon(col: int, row: int, azimuth_deg: float) -> float:
        """Tangens horyzontu w azymucie: interpolacja liniowa między sąsiednimi sektorami (bez skoków na granicach sektorów)."""
        position = (azimuth_deg % 360.0) / HORIZON_SECTOR_DEG
        lower = int(math.floor(position))
        fraction = position - lower
        first = sector_tan(col, row, lower % sectors)
        if fraction < 1e-9:
            return first
        return (1.0 - fraction) * first + fraction * sector_tan(col, row, (lower + 1) % sectors)

    days: list[SeasonalSunlightDay] = []
    for label, month, dom in CHARACTERISTIC_DATES:
        positions, dt_h, polar, day_length_h = _sun_positions(latitude_deg, date(REFERENCE_YEAR, month, dom))
        if polar is not None:
            days.append(SeasonalSunlightDay(label, month, dom, round(day_length_h, 2), None, None, None, polar))
            continue
        per_pixel: list[float] = []
        for col, row, dz_east, dz_north in samples:
            norm = math.sqrt(dz_east * dz_east + dz_north * dz_north + 1.0)
            nx, ny, nz = -dz_east / norm, -dz_north / norm, 1.0 / norm
            lit = 0
            for altitude, azimuth in positions:
                # Między −0,833° a 0° Słońce jest widoczne dzięki refrakcji: geometrię padania liczymy dla horyzontu (0°).
                effective = max(altitude, 0.0)
                cos_alt = math.cos(math.radians(effective))
                sx = math.sin(math.radians(azimuth)) * cos_alt
                sy = math.cos(math.radians(azimuth)) * cos_alt
                sz = math.sin(math.radians(effective))
                if nx * sx + ny * sy + nz * sz < 0.0:
                    continue
                if math.tan(math.radians(effective)) < horizon(col, row, azimuth):
                    continue
                lit += 1
            per_pixel.append(lit * dt_h)
        mean = math.fsum(per_pixel) / len(per_pixel)
        days.append(
            SeasonalSunlightDay(
                label, month, dom, round(day_length_h, 2), round(mean, 2), round(min(per_pixel), 2), round(max(per_pixel), 2)
            )
        )
    return SeasonalSunlight(
        latitude_deg=round(latitude_deg, 4), sample_count=len(samples), eligible_pixel_count=eligible, days=tuple(days)
    )
