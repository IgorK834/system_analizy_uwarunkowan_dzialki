"""Model nasłonecznienia działki (BK-805): geometria Słońca i względne bezpośrednie promieniowanie na nachylonej powierzchni.

Czysty Python. To **model z założeniami**, a nie pomiar ani gotowa liczba: dla dat charakterystycznych (równonoce i przesilenia)
podaje długość dnia nad horyzontem, wysokość Słońca w południe i — gdy znany jest średni spadek i ekspozycja z NMT —
stosunek całodziennego bezpośredniego promieniowania na tej powierzchni do powierzchni poziomej.

Założenia (zapisywane w wyniku): bezchmurne niebo i brak atmosfery rozpraszającej (tylko wiązka bezpośrednia), brak
zacienienia przez zabudowę, roślinność i rzeźbę otoczenia (horyzont płaski), powierzchnia jednolita o średnim spadku i
ekspozycji z NMT, refrakcja i tarcza Słońca (-0,833°), wysokość nad poziomem morza pomijana. Wynik nie jest dokumentacją
nasłonecznienia w rozumieniu przepisów techniczno-budowlanych.

Pozycja Słońca: przybliżenie NOAA (rozwinięcie Fouriera deklinacji i równania czasu), błąd poniżej ~0,1° — wystarcza do
długości dnia z dokładnością do ok. 1 minuty.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Final

MODEL_VERSION: Final[str] = "sunlight-clear-sky-direct/1.0"
SUNRISE_ALTITUDE_DEG: Final[float] = -0.833
INTEGRATION_STEP_MINUTES: Final[float] = 2.0
# Daty charakterystyczne: istotne przekroje roku, a nie „wybrana liczba”.
CHARACTERISTIC_DATES: Final[tuple[tuple[str, int, int], ...]] = (
    ("równonoc wiosenna", 3, 20),
    ("przesilenie letnie", 6, 21),
    ("równonoc jesienna", 9, 22),
    ("przesilenie zimowe", 12, 21),
)

ASSUMPTIONS: Final[tuple[str, ...]] = (
    "bezchmurne niebo, tylko wiązka bezpośrednia (bez promieniowania rozproszonego)",
    "brak zacienienia przez zabudowę, roślinność i rzeźbę otoczenia (płaski horyzont)",
    "powierzchnia o średnim spadku i ekspozycji z NMT; brak NMT oznacza brak współczynnika nachylenia, nie powierzchnię płaską",
    "refrakcja i tarcza Słońca uwzględnione (−0,833°); wysokość n.p.m. pominięta",
    "pozycja Słońca: przybliżenie NOAA; wynik nie jest dokumentacją nasłonecznienia wg przepisów techniczno-budowlanych",
)


@dataclass(frozen=True)
class SunlightDay:
    label: str
    day: date
    day_length_h: float
    solar_noon_altitude_deg: float
    declination_deg: float
    tilt_ratio: float | None
    polar: str | None = None


def _gamma(day_of_year: int, hour: float = 12.0) -> float:
    return 2 * math.pi / 365.0 * (day_of_year - 1 + (hour - 12) / 24.0)


def declination_rad(day_of_year: int) -> float:
    g = _gamma(day_of_year)
    return (
        0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
        + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g)
    )


def sunrise_hour_angle_rad(latitude_deg: float, declination: float) -> float | None:
    """Kąt godzinny wschodu; ``None`` — dzień/noc polarna (Słońce nie przecina horyzontu)."""
    phi = math.radians(latitude_deg)
    value = (math.sin(math.radians(SUNRISE_ALTITUDE_DEG)) - math.sin(phi) * math.sin(declination)) / (
        math.cos(phi) * math.cos(declination)
    )
    if value <= -1 or value >= 1:
        return None
    return math.acos(value)


def sun_altitude_azimuth(latitude_deg: float, declination: float, hour_angle: float) -> tuple[float, float]:
    """(wysokość, azymut od północy zgodnie z ruchem wskazówek zegara) w radianach dla kąta godzinnego (ujemny przed południem)."""
    phi = math.radians(latitude_deg)
    sin_alt = math.sin(phi) * math.sin(declination) + math.cos(phi) * math.cos(declination) * math.cos(hour_angle)
    altitude = math.asin(max(-1.0, min(1.0, sin_alt)))
    azimuth = math.atan2(
        -math.sin(hour_angle) * math.cos(declination),
        math.cos(phi) * math.sin(declination) - math.sin(phi) * math.cos(declination) * math.cos(hour_angle),
    )
    return altitude, azimuth % (2 * math.pi)


def tilt_ratio(latitude_deg: float, declination: float, slope_deg: float, aspect_deg: float) -> float | None:
    """Całodzienna wiązka bezpośrednia na powierzchni (spadek, ekspozycja = azymut ku dołowi stoku) / na poziomej.

    ``0,0`` oznacza powierzchnię całkowicie odwróconą od Słońca tego dnia (wynik modelu, nie brak danych); ``None`` — brak
    wiązki na powierzchni poziomej (dzień polarny nocny).
    """
    omega0 = sunrise_hour_angle_rad(latitude_deg, declination)
    if omega0 is None:
        return None
    beta = math.radians(slope_deg)
    gamma_s = math.radians(aspect_deg)
    step = math.radians(INTEGRATION_STEP_MINUTES * 15.0 / 60.0)  # 15° na godzinę
    tilted = flat = 0.0
    omega = -omega0
    while omega <= omega0:
        altitude, azimuth = sun_altitude_azimuth(latitude_deg, declination, omega)
        if altitude > 0:
            flat += math.sin(altitude)
            cos_theta = math.cos(beta) * math.sin(altitude) + math.sin(beta) * math.cos(altitude) * math.cos(azimuth - gamma_s)
            tilted += max(0.0, cos_theta)
        omega += step
    return tilted / flat if flat > 0 else None


def analyze_day(
    latitude_deg: float, label: str, day: date, *, slope_deg: float | None = None, aspect_deg: float | None = None
) -> SunlightDay:
    doy = day.timetuple().tm_yday
    delta = declination_rad(doy)
    omega0 = sunrise_hour_angle_rad(latitude_deg, delta)
    noon_alt = 90.0 - abs(latitude_deg - math.degrees(delta))
    if omega0 is None:
        polar = "dzień polarny" if noon_alt + SUNRISE_ALTITUDE_DEG > 0 else "noc polarna"
        return SunlightDay(label, day, 24.0 if polar == "dzień polarny" else 0.0, noon_alt, math.degrees(delta), None, polar)
    ratio = tilt_ratio(latitude_deg, delta, slope_deg, aspect_deg) if slope_deg is not None and aspect_deg is not None else None
    return SunlightDay(label, day, 2 * math.degrees(omega0) / 15.0, noon_alt, math.degrees(delta), ratio)


def analyze_year(
    latitude_deg: float, year: int, *, slope_deg: float | None = None, aspect_deg: float | None = None
) -> tuple[SunlightDay, ...]:
    return tuple(
        analyze_day(latitude_deg, label, date(year, month, dom), slope_deg=slope_deg, aspect_deg=aspect_deg)
        for label, month, dom in CHARACTERISTIC_DATES
    )
