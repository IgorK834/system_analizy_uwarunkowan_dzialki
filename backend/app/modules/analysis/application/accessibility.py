"""Przypadek użycia dostępności (BK-803): izochrony i trasy do punktów usług po sieci, osobno pieszo i samochodem.

Bez potwierdzonego dostawcy (``provider=None``) wynik to ``unavailable`` z kodem ``ACCESSIBILITY_CONTRACT_NOT_CONFIRMED`` —
nie uruchamia się żaden model zastępczy. Brak połączenia z celem daje ``reachable=False`` bez czasu; awaria dostawcy jest
``unavailable``, nieoczekiwany błąd ``unknown`` — żaden z nich nie jest „brakiem usług”.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from app.modules.analysis.application.ports import PoiProvider, RouteProvider
from app.modules.analysis.domain.accessibility import (
    ISOCHRONE_MINUTES,
    MODES,
    MODE_LABELS,
    NETWORK_EDGE_MARGIN_M,
    POI_CATEGORIES,
    REASON_STOPS_NOT_IMPORTED,
    REASON_CONTRACT_NOT_CONFIRMED,
    REASON_NO_SNAP,
    REASON_NOT_APPLICABLE,
    REASON_PROVIDER_ERROR,
    REASON_UNEXPECTED_ERROR,
    ProviderUnavailable,
    ModeResult,
    PoiRoute,
    RequestBudgetExceeded,
    assumptions_for,
)

MAX_POI_PER_CATEGORY = 3


@dataclass(frozen=True)
class AccessibilityOutcome:
    status: str
    reason_code: str | None
    origin: tuple[float, float] | None = None
    modes: tuple[ModeResult, ...] = ()
    engine_version: str | None = None
    network_version: str | None = None
    profile_version: str | None = None
    poi_version: str | None = None
    computed_at: datetime | None = None
    data_as_of: date | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)


def analyze_accessibility(
    provider: RouteProvider | None,
    poi: PoiProvider | None,
    origin: tuple[float, float] | None,
    *,
    modes: Sequence[str] = MODES,
    minutes: tuple[int, ...] = ISOCHRONE_MINUTES,
    categories: tuple[str, ...] = POI_CATEGORIES,
    poi_radius_m: float = 2000.0,
    network_radius_m: float | None = None,
    data_as_of: date | None = None,
    notes: Sequence[str] = (),
    paths_included: bool = False,
) -> AccessibilityOutcome:
    if provider is None:
        return AccessibilityOutcome("unavailable", REASON_CONTRACT_NOT_CONFIRMED)
    if origin is None:
        return AccessibilityOutcome("unknown", REASON_NOT_APPLICABLE)
    try:
        results = tuple(_mode(provider, poi, mode, origin, minutes, categories, poi_radius_m, network_radius_m, paths_included) for mode in modes)
    except (RequestBudgetExceeded, ProviderUnavailable):
        return AccessibilityOutcome("unavailable", REASON_PROVIDER_ERROR, origin=origin)
    except Exception:  # noqa: BLE001 - nieprzewidziany błąd dostawcy to „nie ustalono”, nie „brak usług”
        return AccessibilityOutcome("unknown", REASON_UNEXPECTED_ERROR, origin=origin)
    common = {
        "origin": origin,
        "modes": results,
        "engine_version": provider.engine_version,
        "network_version": provider.network_version,
        "profile_version": provider.profile_version,
        "poi_version": poi.version if poi is not None else None,
        "computed_at": datetime.now(timezone.utc),
        "data_as_of": data_as_of,
        "warnings": _warnings(results, notes, categories),
    }
    if all(item.snap is None for item in results):
        return AccessibilityOutcome("no_coverage", REASON_NO_SNAP, **common)  # type: ignore[arg-type]
    return AccessibilityOutcome("available", None, **common)  # type: ignore[arg-type]


def _warnings(results: Sequence[ModeResult], notes: Sequence[str], categories: tuple[str, ...]) -> tuple[str, ...]:
    warnings = list(notes)
    for item in results:
        if item.truncated_minutes:
            warnings.append(
                f"Izochrona {', '.join(str(m) for m in item.truncated_minutes)} min ({MODE_LABELS[item.mode]}) sięga granicy pobranej "
                "sieci — obszar osiągalny jest zaniżony."
            )
    if "stop" not in categories:
        warnings.append(
            "Przystanki komunikacji publicznej nie są liczone: wydanie BDOT10k nie ma zaimportowanej klasy OT_OIKM_P "
            f"({REASON_STOPS_NOT_IMPORTED}) — ponowny import paczki powiatu ją uzupełnia. To nie jest brak przystanków."
        )
    return tuple(dict.fromkeys(warnings))


def _truncated(origin: tuple[float, float], isochrones: Sequence, radius_m: float | None) -> tuple[int, ...]:
    """Progi, których izochrona dochodzi do brzegu pobranej sieci (promień − margines) — wtedy jest zaniżona."""
    if radius_m is None:
        return ()
    limit = radius_m - NETWORK_EDGE_MARGIN_M
    return tuple(
        iso.minutes
        for iso in isochrones
        if any(math.hypot(x - origin[0], y - origin[1]) >= limit for ring in iso.geometry for x, y in ring)
    )


def _mode(
    provider: RouteProvider,
    poi: PoiProvider | None,
    mode: str,
    origin: tuple[float, float],
    minutes: tuple[int, ...],
    categories: tuple[str, ...],
    radius_m: float,
    network_radius_m: float | None = None,
    paths_included: bool = False,
) -> ModeResult:
    snap = provider.snap(mode, *origin)
    if snap is None:
        return ModeResult(mode, None, reason_code=REASON_NO_SNAP, assumptions=assumptions_for(mode, paths_included))
    isochrones = provider.isochrones(mode, origin, minutes)
    routes: list[PoiRoute] = []
    if poi is not None:
        points = poi.nearby(origin[0], origin[1], radius_m, categories)
        per_category: dict[str, int] = {}
        for point in sorted(points, key=lambda item: math.hypot(item.x - origin[0], item.y - origin[1])):
            if per_category.get(point.category, 0) >= MAX_POI_PER_CATEGORY:
                continue
            per_category[point.category] = per_category.get(point.category, 0) + 1
            straight = math.hypot(point.x - origin[0], point.y - origin[1])
            routes.append(PoiRoute(point, straight, provider.route(mode, origin, (point.x, point.y))))
    return ModeResult(
        mode, snap, tuple(isochrones), tuple(routes), assumptions=assumptions_for(mode, paths_included),
        truncated_minutes=_truncated(origin, isochrones, network_radius_m),
    )
