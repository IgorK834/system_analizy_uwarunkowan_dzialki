"""Przypadki użycia dodatkowych uwarunkowań (BK-805): przecięcie z GZWP (hydrogeologia) i model nasłonecznienia.

Każdy wynik ma rozłączny status (``available|no_match|no_coverage|unavailable|unknown``). Awaria jednej warstwy usługi nie jest
„brakiem przecięcia”: brak przecięcia (``no_match``) wymaga, by KAŻDA warstwa została sprawdzona.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from app.modules.analysis.domain.additional import (
    REASON_NO_COVERAGE,
    REASON_NO_STATION,
    REASON_NOT_APPLICABLE,
    REASON_RELIEF_UNAVAILABLE,
    REASON_SOURCE_NOT_RUNNABLE,
    REASON_UNEXPECTED_ERROR,
)
from app.modules.analysis.domain.sunlight import SunlightDay, analyze_year


class AdditionalServiceError(Exception):
    """Błąd usługi źródłowej z kodem przyczyny (limit czasu, HTTP, zmiana kontraktu)."""

    def __init__(self, reason_code: str, message: str = "") -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class GzwpHit:
    """Przecięcie działki z jednym poligonem GZWP (powierzchnie w EPSG:2180)."""

    layer: str
    layer_label: str
    number: str | None
    name: str | None
    rank: str | None
    documentation_state: str | None
    documentation_year: int | None
    depth_from_m: float | None
    depth_to_m: float | None
    medium_type: str | None
    overlap_sqm: float
    overlap_share_pct: float


@dataclass(frozen=True)
class GzwpFetch:
    hits: tuple[GzwpHit, ...]
    layers_checked: tuple[str, ...]
    layers_failed: tuple[tuple[str, str], ...]
    fetched_at: datetime
    source_url: str
    artifact_sha256: str | None
    request_count: int


class HydrogeologyPort(Protocol):
    source_url: str

    def intersections(self, parcel_wkt: str) -> GzwpFetch: ...


@dataclass(frozen=True)
class HydrogeologyOutcome:
    status: str
    reason_code: str | None
    hits: tuple[GzwpHit, ...] = ()
    layers_checked: tuple[str, ...] = ()
    layers_failed: tuple[tuple[str, str], ...] = ()
    fetched_at: datetime | None = None
    source_url: str | None = None
    artifact_sha256: str | None = None
    request_count: int = 0
    incomplete: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)


def analyze_hydrogeology(port: HydrogeologyPort | None, parcel_wkt: str | None) -> HydrogeologyOutcome:
    """Przecięcie z GZWP; ``port=None`` oznacza źródło bez potwierdzonego kontraktu w katalogu."""
    if port is None:
        return HydrogeologyOutcome("unavailable", REASON_SOURCE_NOT_RUNNABLE)
    if parcel_wkt is None:
        return HydrogeologyOutcome("unknown", REASON_NOT_APPLICABLE, source_url=port.source_url)
    try:
        fetched = port.intersections(parcel_wkt)
    except AdditionalServiceError as exc:
        return HydrogeologyOutcome("unavailable", exc.reason_code, source_url=port.source_url)
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd to „nie ustalono”, nie brak przecięcia
        return HydrogeologyOutcome("unknown", REASON_UNEXPECTED_ERROR, source_url=port.source_url)
    common = {
        "layers_checked": fetched.layers_checked,
        "layers_failed": fetched.layers_failed,
        "fetched_at": fetched.fetched_at,
        "source_url": fetched.source_url,
        "artifact_sha256": fetched.artifact_sha256,
        "request_count": fetched.request_count,
        "incomplete": bool(fetched.layers_failed),
    }
    if fetched.hits:
        return HydrogeologyOutcome("available", None, hits=fetched.hits, **common)  # type: ignore[arg-type]
    if fetched.layers_failed:
        # Brak trafień przy nieudanej warstwie nie dowodzi braku przecięcia.
        return HydrogeologyOutcome("unavailable", fetched.layers_failed[0][1], **common)  # type: ignore[arg-type]
    return HydrogeologyOutcome("no_match", None, **common)  # type: ignore[arg-type]


@dataclass(frozen=True)
class SunlightOutcome:
    status: str
    reason_code: str | None
    latitude_deg: float | None = None
    days: tuple[SunlightDay, ...] = ()
    slope_deg: float | None = None
    aspect_deg: float | None = None
    year: int | None = None


def analyze_sunlight(
    latitude_deg: float | None,
    year: int,
    *,
    slope_deg: float | None = None,
    aspect_deg: float | None = None,
    relief_status: str | None = None,
) -> SunlightOutcome:
    """Model nasłonecznienia dla dat charakterystycznych; współczynnik nachylenia tylko ze znanego spadku i ekspozycji.

    Brak spadku (NMT niedostępny) nie oznacza terenu płaskiego: model podaje wtedy samą długość dnia i wysokość Słońca,
    a współczynnik nachylenia jest ``None`` z powodem ``SUNLIGHT_SLOPE_UNAVAILABLE``. Teren płaski (``relief_status=flat``
    ze znanym spadkiem ≈ 0) daje współczynnik 1,0.
    """
    if latitude_deg is None:
        return SunlightOutcome("unknown", REASON_NOT_APPLICABLE)
    days = analyze_year(latitude_deg, year, slope_deg=slope_deg, aspect_deg=aspect_deg)
    reason = None if slope_deg is not None and aspect_deg is not None else REASON_RELIEF_UNAVAILABLE
    return SunlightOutcome("available", reason, latitude_deg, days, slope_deg, aspect_deg, year)




# --- Hałas (mapy akustyczne) i geologia (atlas geologiczno-inżynierski): przecięcia wektorowe (BK-805) ----------------------


@dataclass(frozen=True)
class NoiseHit:
    """Przecięcie działki z klasą hałasu jednej warstwy mapy akustycznej (powierzchnie w EPSG:2180)."""

    source_kind: str
    source_label: str
    indicator: str
    scope: str
    db_low: int | None
    db_high: int | None
    map_year: int
    overlap_sqm: float
    overlap_share_pct: float


@dataclass(frozen=True)
class GeologyHit:
    layer: str
    layer_label: str
    atlas: str | None
    attributes: tuple[tuple[str, str | float | None], ...]
    overlap_sqm: float
    overlap_share_pct: float


@dataclass(frozen=True)
class OverlayFetch:
    """Wynik zapytania warstw przecięcia: trafienia, sprawdzone i nieudane warstwy oraz ślad pobrania (provenance)."""

    hits: tuple[NoiseHit | GeologyHit, ...]
    layers_checked: tuple[str, ...]
    layers_failed: tuple[tuple[str, str], ...]
    fetched_at: datetime
    source_url: str
    artifact_sha256: str | None
    request_count: int
    covered: bool | None = None  # geologia: czy działka leży w zasięgu atlasu; None — nie dotyczy
    coverage_share_pct: float | None = None


class OverlayPort(Protocol):
    source_url: str

    def intersections(self, parcel_wkt: str) -> OverlayFetch: ...


@dataclass(frozen=True)
class OverlayOutcome:
    status: str
    reason_code: str | None
    hits: tuple[NoiseHit | GeologyHit, ...] = ()
    layers_checked: tuple[str, ...] = ()
    layers_failed: tuple[tuple[str, str], ...] = ()
    fetched_at: datetime | None = None
    source_url: str | None = None
    artifact_sha256: str | None = None
    request_count: int = 0
    incomplete: bool = False
    coverage_share_pct: float | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)


def analyze_overlay(port: OverlayPort | None, parcel_wkt: str | None) -> OverlayOutcome:
    """Przecięcie z warstwami; ``port=None`` — źródło bez potwierdzonego kontraktu w katalogu.

    ``no_match`` wymaga sprawdzenia KAŻDEJ warstwy; brak zasięgu (geologia) to ``no_coverage``, nigdy „brak warunków”.
    """
    if port is None:
        return OverlayOutcome("unavailable", REASON_SOURCE_NOT_RUNNABLE)
    if parcel_wkt is None:
        return OverlayOutcome("unknown", REASON_NOT_APPLICABLE, source_url=port.source_url)
    try:
        fetched = port.intersections(parcel_wkt)
    except AdditionalServiceError as exc:
        return OverlayOutcome("unavailable", exc.reason_code, source_url=port.source_url)
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd to „nie ustalono”, nie brak przecięcia
        return OverlayOutcome("unknown", REASON_UNEXPECTED_ERROR, source_url=port.source_url)
    common = {
        "layers_checked": fetched.layers_checked, "layers_failed": fetched.layers_failed, "fetched_at": fetched.fetched_at,
        "source_url": fetched.source_url, "artifact_sha256": fetched.artifact_sha256, "request_count": fetched.request_count,
        "incomplete": bool(fetched.layers_failed), "coverage_share_pct": fetched.coverage_share_pct,
    }
    if fetched.covered is False:
        return OverlayOutcome("no_coverage", REASON_NO_COVERAGE, **common)  # type: ignore[arg-type]
    if fetched.hits:
        return OverlayOutcome("available", None, hits=fetched.hits, **common)  # type: ignore[arg-type]
    if fetched.layers_failed:
        return OverlayOutcome("unavailable", fetched.layers_failed[0][1], **common)  # type: ignore[arg-type]
    return OverlayOutcome("no_match", None, **common)  # type: ignore[arg-type]


# --- Jakość powietrza: kontekst najbliższych stacji GIOŚ (BK-805) -------------------------------------------------------------


@dataclass(frozen=True)
class AirStation:
    station_id: int
    name: str
    city: str | None
    distance_km: float
    index_category: str | None
    index_calculated_at: str | None
    pollutant_categories: tuple[tuple[str, str | None], ...]


@dataclass(frozen=True)
class AirFetch:
    stations: tuple[AirStation, ...]
    stations_in_radius: int
    radius_km: float
    fetched_at: datetime
    source_url: str
    artifact_sha256: str | None
    request_count: int


class AirQualityPort(Protocol):
    source_url: str

    def nearby(self, latitude: float, longitude: float) -> AirFetch: ...


@dataclass(frozen=True)
class AirQualityOutcome:
    status: str
    reason_code: str | None
    stations: tuple[AirStation, ...] = ()
    stations_in_radius: int = 0
    radius_km: float | None = None
    fetched_at: datetime | None = None
    source_url: str | None = None
    artifact_sha256: str | None = None
    request_count: int = 0


def analyze_air_quality(port: AirQualityPort | None, latitude: float | None, longitude: float | None) -> AirQualityOutcome:
    """Najbliższe stacje GIOŚ z bieżącym indeksem. Stacja to punkt: wynik jest kontekstem, nie wartością dla działki."""
    if port is None:
        return AirQualityOutcome("unavailable", REASON_SOURCE_NOT_RUNNABLE)
    if latitude is None or longitude is None:
        return AirQualityOutcome("unknown", REASON_NOT_APPLICABLE, source_url=port.source_url)
    try:
        fetched = port.nearby(latitude, longitude)
    except AdditionalServiceError as exc:
        return AirQualityOutcome("unavailable", exc.reason_code, source_url=port.source_url)
    except Exception:  # noqa: BLE001
        return AirQualityOutcome("unknown", REASON_UNEXPECTED_ERROR, source_url=port.source_url)
    common = {
        "stations": fetched.stations, "stations_in_radius": fetched.stations_in_radius, "radius_km": fetched.radius_km,
        "fetched_at": fetched.fetched_at, "source_url": fetched.source_url, "artifact_sha256": fetched.artifact_sha256,
        "request_count": fetched.request_count,
    }
    if not fetched.stations:
        return AirQualityOutcome("no_match", REASON_NO_STATION, **common)  # type: ignore[arg-type]
    return AirQualityOutcome("available", None, **common)  # type: ignore[arg-type]
