"""Mapowanie wyniku dostępności na kontrakt API (EPSG:4326) i bezpieczny odczyt historyczny (BK-803)."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from pyproj import Transformer

from app.modules.analysis.application.accessibility import AccessibilityOutcome
from app.modules.analysis.domain.accessibility import (
    ACCESSIBILITY_SOURCE_ID,
    MODE_LABELS,
    REASON_CONTRACT_NOT_CONFIRMED,
    REASON_NO_NETWORK,
    REASON_NOT_RECORDED,
    REASON_UNEXPECTED_ERROR,
)
from app.schemas.accessibility import AccessibilityResult, IsochroneInfo, ModeInfo, PoiRouteInfo, SnapInfo
from app.schemas.analyze import WarningMessage
from app.schemas.source import SourceMetadata

SOURCE_NAME = "BDOT10k (GUGiK): sieć dróg i funkcje budynków — dostępność"
SOURCE_URL = "https://www.geoportal.gov.pl/pl/dane/baza-danych-obiektow-topograficznych-bdot10k/"
_TO_WGS84 = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)


def _lonlat(x: float, y: float) -> tuple[float, float]:
    lon, lat = _TO_WGS84.transform(x, y)
    return round(lon, 6), round(lat, 6)


def _ring(coords: tuple[tuple[float, float], ...]) -> list[list[float]]:
    return [list(_lonlat(x, y)) for x, y in coords]


def missing_accessibility(status: str = "unknown", reason: str = REASON_NOT_RECORDED) -> AccessibilityResult:
    """Sekcja bez wyniku: zapis sprzed BK-803 (``unknown``), brak kontraktu albo błąd (``unavailable``) — nigdy „brak usług”."""
    source = None
    if status != "unknown":
        source = SourceMetadata(
            source_id=ACCESSIBILITY_SOURCE_ID, source_name=SOURCE_NAME, source_url=SOURCE_URL, confidence=0.0, manual_review_required=True,
            data_as_of_reason="Sieć nie została odczytana — żadne dane nie zostały użyte.",
        )
    warnings = ["Dostępności nie ustalono. Brak danych nie oznacza braku usług ani braku połączenia."]
    if reason == REASON_CONTRACT_NOT_CONFIRMED:
        warnings.append("Źródło sieci (BDOT10k) nie jest potwierdzone w katalogu — nie uruchomiono żadnego modelu.")
    if reason == REASON_NO_NETWORK:
        warnings.append("Brak aktywnego wydania BDOT10k w otoczeniu punktu startu — dostępności nie policzono (to nie jest brak usług).")
    return AccessibilityResult(status=status, reason_code=reason, source=source, warnings=warnings)  # type: ignore[arg-type]


def accessibility_from_snapshot(raw: dict[str, Any] | None) -> AccessibilityResult:
    if raw is None:
        return missing_accessibility()
    try:
        return AccessibilityResult.model_validate(raw)
    except ValidationError:
        return missing_accessibility("unavailable", "SNAPSHOT_SCHEMA_INVALID")


def build_accessibility_result(outcome: AccessibilityOutcome) -> AccessibilityResult:
    if outcome.status != "available" and not outcome.modes:
        result = missing_accessibility(outcome.status, outcome.reason_code or REASON_UNEXPECTED_ERROR)
        return result.model_copy(update={"contract_status": "confirmed"}) if outcome.reason_code != REASON_CONTRACT_NOT_CONFIRMED else result
    modes: list[ModeInfo] = []
    for item in outcome.modes:
        snap = None
        if item.snap is not None:
            lon, lat = _lonlat(*item.snap.snapped)
            snap = SnapInfo(node_id=item.snap.node_id, distance_m=item.snap.distance_m, longitude=lon, latitude=lat)
        modes.append(
            ModeInfo(
                mode=item.mode,  # type: ignore[arg-type]
                label=MODE_LABELS[item.mode],
                snap=snap,
                isochrones=[
                    IsochroneInfo(
                        minutes=iso.minutes, area_sqm=iso.area_sqm, reachable_nodes=iso.reachable_nodes,
                        geometry_geojson={"type": "MultiPolygon", "coordinates": [[_ring(ring)] for ring in iso.geometry]},
                    )
                    for iso in item.isochrones
                ],
                poi_routes=[
                    PoiRouteInfo(
                        poi_id=route.poi.poi_id, category=route.poi.category, name=route.poi.name, kind=route.poi.kind,
                        straight_line_m=route.straight_line_m, duration_s=route.route.duration_s,
                        distance_m=route.route.distance_m, reachable=route.route.reachable, reason_code=route.route.reason_code,
                        geometry_geojson=(
                            {"type": "LineString", "coordinates": _ring(route.route.geometry)} if route.route.geometry else None
                        ),
                    )
                    for route in item.poi_routes
                ],
                reason_code=item.reason_code,
                assumptions=list(item.assumptions),
                truncated_minutes=list(item.truncated_minutes),
            )
        )
    origin = _lonlat(*outcome.origin) if outcome.origin else (None, None)
    return AccessibilityResult(
        status=outcome.status,  # type: ignore[arg-type]
        reason_code=outcome.reason_code,
        contract_status="confirmed",
        engine_version=outcome.engine_version,
        network_version=outcome.network_version,
        profile_version=outcome.profile_version,
        poi_version=outcome.poi_version,
        computed_at=outcome.computed_at,
        origin_longitude=origin[0],
        origin_latitude=origin[1],
        modes=modes,
        warnings=list(outcome.warnings),
        source=SourceMetadata(
            source_id=ACCESSIBILITY_SOURCE_ID, source_name=SOURCE_NAME, source_url=SOURCE_URL, source_version=outcome.network_version,
            fetched_at=outcome.computed_at, data_as_of=outcome.data_as_of, data_as_of_basis="data stanu danych w paczce powiatu BDOT10k",
            confidence=0.6, manual_review_required=True,
        ),
    )


def accessibility_warnings(result: AccessibilityResult) -> list[WarningMessage]:
    """Ostrzeżenie tylko przy awarii dostawcy; stan „kontrakt niepotwierdzony” jest stałym stanem sekcji, nie ostrzeżeniem."""
    if result.status != "unavailable" or result.reason_code == REASON_CONTRACT_NOT_CONFIRMED:
        return []
    return [
        WarningMessage(
            code=f"ACCESSIBILITY_{result.reason_code or 'UNAVAILABLE'}",
            message="Nie udało się policzyć dostępności. Brak danych nie oznacza braku usług ani połączenia.",
            severity="warning", source_name=ACCESSIBILITY_SOURCE_ID,
        )
    ]
