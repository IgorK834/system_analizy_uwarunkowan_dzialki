"""Objętość robót ziemnych z rastra NMT (#321, AU-215, ADR-074): wyrównanie działki do poziomu albo do płaszczyzny.

Czysty Python (biblioteka standardowa i ``app.shared``). Raster przychodzi jako ``ElevationGrid`` w metrycznym EPSG:2180, maska
działki to piksele, których środek leży w obrysie (ta sama co przy spadku). Brak danych (NoData) jest pomijany, nigdy
traktowany jak wysokość 0 — wynik obejmuje wyłącznie zmierzone piksele i podaje ich pole oraz udział w pikselach działki.

Metoda (wersjonowana ``MODEL_VERSION``): dla każdego zmierzonego piksela różnica ``dz = z − z_ref`` wyznacza objętość słupa
``dz · A`` (``A`` = pole piksela). Dodatnie różnice to **wykop** (teren powyżej poziomu odniesienia), ujemne — **nasyp**.
Dwa scenariusze odniesienia, oba z założenia bilansujące (wykop = nasyp z dokładnością do zaokrągleń):

* ``level_at_mean_height`` — płaszczyzna pozioma na średniej wysokości zmierzonych pikseli;
* ``best_fit_plane`` — płaszczyzna najmniejszych kwadratów (spadek i kierunek spadku podane w wyniku); przy terenie, który jest
  płaszczyzną, objętość wynosi 0.

Założenia (zapisywane w wyniku): NMT opisuje powierzchnię terenu bez zabudowy i roślinności, bez korekty na humus, rozluźnienie
gruntu, skarpy, fundamenty ani odwodnienie; objętość jest geometryczną różnicą między rastrem a powierzchnią odniesienia, a nie
kosztorysem; błąd wysokościowy NMT nie jest tu propagowany (zależy od metody pozyskania danych), więc wynik jest rzędem
wielkości do wstępnej oceny, a nie podstawą do projektu.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final, Sequence

from app.modules.analysis.domain.terrain import ElevationGrid

MODEL_VERSION: Final[str] = "earthworks-pixel-columns/1.0"
METHOD: Final[str] = (
    "Suma słupów ``(z − z_odniesienia) · A`` po zmierzonych pikselach działki (środek piksela w obrysie); wykop to różnice "
    "dodatnie, nasyp ujemne; poziom odniesienia: średnia wysokość albo płaszczyzna najmniejszych kwadratów."
)
ASSUMPTIONS: Final[tuple[str, ...]] = (
    "NMT to powierzchnia terenu bez zabudowy i roślinności; humusu, rozluźnienia gruntu, skarp, fundamentów i odwodnienia nie modelowano",
    "objętość to różnica geometryczna rastra i powierzchni odniesienia (wykop i nasyp w m³ w gruncie rodzimym), nie kosztorys",
    "pole działki to suma zmierzonych pikseli (środek w obrysie), a nie pole ewidencyjne; piksele bez danych NMT są pominięte, nie zerowane",
    "błąd wysokościowy NMT nie jest propagowany; wynik jest rzędem wielkości do wstępnej oceny, nie podstawą projektu",
)
LEVEL_AT_MEAN: Final[str] = "level_at_mean_height"
BEST_FIT_PLANE: Final[str] = "best_fit_plane"
REASON_NO_VALID_PIXELS: Final[str] = "NO_VALID_PIXELS"
_ROUND_M3: Final[int] = 1
_ROUND_M: Final[int] = 3


@dataclass(frozen=True)
class EarthworksScenarioResult:
    scenario_id: str
    label: str
    reference_height_m: float | None  # wysokość płaszczyzny poziomej; dla płaszczyzny nachylonej: wysokość w środku ciężkości
    plane_slope_pct: float | None
    plane_downslope_azimuth_deg: float | None
    cut_m3: float
    fill_m3: float
    net_m3: float  # nasyp − wykop (bilans: ≈ 0 dla obu scenariuszy)
    max_cut_depth_m: float
    max_fill_height_m: float


@dataclass(frozen=True)
class EarthworksSummary:
    pixel_count: int
    parcel_pixel_count: int
    analysed_area_m2: float
    valid_area_share_pct: float
    scenarios: tuple[EarthworksScenarioResult, ...]


def _measured(grid: ElevationGrid, inside_mask: Sequence[bool]) -> tuple[list[tuple[float, float, float]], int]:
    """Zmierzone piksele działki jako (x, y, z) w środku piksela oraz liczba wszystkich pikseli działki."""
    if len(inside_mask) != grid.width * grid.height:
        raise ValueError("Maska działki nie odpowiada wymiarom rastra.")
    points: list[tuple[float, float, float]] = []
    parcel_pixels = 0
    for row in range(grid.height):
        base = row * grid.width
        for col in range(grid.width):
            if not inside_mask[base + col]:
                continue
            parcel_pixels += 1
            value = grid.values[base + col]
            if value is None:
                continue
            x, y = grid.pixel_center(col, row)
            points.append((x, y, value))
    return points, parcel_pixels


def _volumes(
    residuals: Sequence[float], pixel_area: float
) -> tuple[float, float, float, float]:
    cut = math.fsum(r for r in residuals if r > 0) * pixel_area
    fill = math.fsum(-r for r in residuals if r < 0) * pixel_area
    max_cut = max((r for r in residuals if r > 0), default=0.0)
    max_fill = max((-r for r in residuals if r < 0), default=0.0)
    return cut, fill, max_cut, max_fill


def _scenario(
    scenario_id: str, label: str, reference: float | None, slope_pct: float | None, azimuth: float | None,
    residuals: Sequence[float], pixel_area: float,
) -> EarthworksScenarioResult:
    cut, fill, max_cut, max_fill = _volumes(residuals, pixel_area)
    return scenario_from_volumes(scenario_id, label, reference, slope_pct, azimuth, cut, fill, max_cut, max_fill)


def scenario_from_volumes(
    scenario_id: str, label: str, reference: float | None, slope_pct: float | None, azimuth: float | None,
    cut: float, fill: float, max_cut: float, max_fill: float,
) -> EarthworksScenarioResult:
    """Zaokrąglenia scenariusza — wspólne dla rastra z jednego zapytania i złożonego z części."""
    return EarthworksScenarioResult(
        scenario_id=scenario_id,
        label=label,
        reference_height_m=round(reference, _ROUND_M) if reference is not None else None,
        plane_slope_pct=round(slope_pct, 2) if slope_pct is not None else None,
        plane_downslope_azimuth_deg=round(azimuth, 1) if azimuth is not None else None,
        cut_m3=round(cut, _ROUND_M3) + 0.0,
        fill_m3=round(fill, _ROUND_M3) + 0.0,
        net_m3=round(fill - cut, _ROUND_M3) + 0.0,  # + 0.0 zamienia −0,0 na 0,0 (bilans zerowy w JSON)
        max_cut_depth_m=round(max_cut, _ROUND_M),
        max_fill_height_m=round(max_fill, _ROUND_M),
    )


def fit_plane(points: Sequence[tuple[float, float, float]]) -> tuple[float, float, float, float, float] | None:
    """Płaszczyzna najmniejszych kwadratów ``z = zc + a·(x − xc) + b·(y − yc)``.

    Zwraca (xc, yc, zc, a, b) albo ``None``, gdy punkty są współliniowe (macierz normalna osobliwa), a płaszczyzny nie da się
    jednoznacznie wyznaczyć. Współrzędne centrowane, więc nie ma utraty precyzji przy wartościach EPSG:2180 rzędu 10^5–10^6.
    """
    n = len(points)
    if n < 3:
        return None
    xc = math.fsum(p[0] for p in points) / n
    yc = math.fsum(p[1] for p in points) / n
    zc = math.fsum(p[2] for p in points) / n
    sxx = math.fsum((p[0] - xc) ** 2 for p in points)
    syy = math.fsum((p[1] - yc) ** 2 for p in points)
    sxy = math.fsum((p[0] - xc) * (p[1] - yc) for p in points)
    sxz = math.fsum((p[0] - xc) * (p[2] - zc) for p in points)
    syz = math.fsum((p[1] - yc) * (p[2] - zc) for p in points)
    return solve_plane(xc, yc, zc, sxx, syy, sxy, sxz, syz)


def solve_plane(
    xc: float, yc: float, zc: float, sxx: float, syy: float, sxy: float, sxz: float, syz: float
) -> tuple[float, float, float, float, float] | None:
    """Rozwiązanie układu normalnego z sum wycentrowanych; ``None`` dla punktów współliniowych."""
    det = sxx * syy - sxy * sxy
    if det <= 1e-9 * max(sxx * syy, 1.0):
        return None
    a = (sxz * syy - syz * sxy) / det
    b = (syz * sxx - sxz * sxy) / det
    return xc, yc, zc, a, b


def plane_slope_and_azimuth(a: float, b: float) -> tuple[float, float | None]:
    """Spadek płaszczyzny [%] i azymut kierunku spadku (0° = N, zgodnie z ruchem wskazówek zegara), ku dołowi płaszczyzny."""
    slope_pct = 100.0 * math.hypot(a, b)
    return slope_pct, math.degrees(math.atan2(-a, -b)) % 360.0 if slope_pct > 0 else None


def compute_earthworks(grid: ElevationGrid, inside_mask: Sequence[bool]) -> EarthworksSummary | None:
    """Wykop i nasyp dla dwóch scenariuszy odniesienia; ``None``, gdy żaden piksel działki nie ma danych."""
    points, parcel_pixels = _measured(grid, inside_mask)
    if not points:
        return None
    area = grid.pixel_area
    heights = [p[2] for p in points]
    mean = math.fsum(heights) / len(heights)
    scenarios = [
        _scenario(
            LEVEL_AT_MEAN, "Wyrównanie do poziomu na średniej wysokości", mean, None, None,
            [z - mean for z in heights], area,
        )
    ]
    plane = fit_plane(points)
    if plane is not None:
        xc, yc, zc, a, b = plane
        residuals = [p[2] - (zc + a * (p[0] - xc) + b * (p[1] - yc)) for p in points]
        slope_pct, azimuth = plane_slope_and_azimuth(a, b)
        scenarios.append(
            _scenario(
                BEST_FIT_PLANE, "Wyrównanie do płaszczyzny najmniejszych kwadratów", zc, slope_pct, azimuth, residuals, area
            )
        )
    return EarthworksSummary(
        pixel_count=len(points),
        parcel_pixel_count=parcel_pixels,
        analysed_area_m2=round(len(points) * area, 1),
        valid_area_share_pct=round(100.0 * len(points) / parcel_pixels, 2) if parcel_pixels else 0.0,
        scenarios=tuple(scenarios),
    )
