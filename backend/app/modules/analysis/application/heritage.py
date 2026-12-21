"""Przypadek użycia: zabytki i ochrona archeologiczna działki z usług NID (#314, ADR-063).

Porty ukrywają transport: ``HeritageVectorPort`` zwraca całą warstwę wektorową rejestru (usługa WFS NID ignoruje filtr BBOX, więc
przecięcie liczy się lokalnie na realnej geometrii EPSG:2180), a ``HeritageProbePort`` pyta usługę WMS o obiekty pod punktami
działki. Statusy są rozłączne (ADR-050): błąd rejestru nigdy nie daje ``no_match``, a sprawdzenie przez próbkowanie WMS jest
zawsze oznaczone jako orientacyjne (``REGISTER_WMS_POINT_PROBE_ONLY``) — nie jest dowodem braku obiektu.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from shapely import from_wkt
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry

from app.modules.analysis.domain.heritage import (
    PROBE_NOTE,
    REASON_CONTRACT_VIOLATION,
    REASON_HTTP_ERROR,
    REASON_INVALID_RESPONSE,
    REASON_PROBE_INDICATIVE,
    REASON_RADIUS_EXHAUSTED,
    REASON_SERVICE_TIMEOUT,
    REASON_UNEXPECTED_ERROR,
    REGISTERS,
    HeritageFeature,
    HeritageOutcome,
    HeritageRecord,
    HeritageSearchPlan,
    RegisterCheck,
    RegisterSpec,
    SourceProvenance,
    feature_sort_key,
    measure,
    summarize,
)


class HeritageSourceError(Exception):
    """Rejestr nie został sprawdzony (timeout, HTTP, odpowiedź niezgodna z kontraktem) — to nie jest „brak obiektów”."""

    def __init__(self, reason_code: str, message: str = "", provenance: SourceProvenance | None = None) -> None:
        super().__init__(message or reason_code)
        self.reason_code = reason_code
        self.provenance = provenance


@dataclass(frozen=True)
class VectorLayer:
    records: tuple[HeritageRecord, ...]
    provenance: SourceProvenance


@dataclass(frozen=True)
class ProbeResult:
    records: tuple[HeritageRecord, ...]
    points_probed: int
    provenance: SourceProvenance


class HeritageVectorPort(Protocol):
    async def fetch_layer(self, spec: RegisterSpec) -> VectorLayer:
        """Cała warstwa rejestru z geometrią w EPSG:2180; ``HeritageSourceError`` przy każdej awarii."""
        ...


class HeritageProbePort(Protocol):
    async def probe(self, spec: RegisterSpec, points: Sequence[tuple[float, float]]) -> ProbeResult:
        """Obiekty rejestru pod punktami (EPSG:2180); ``HeritageSourceError``, gdy któregokolwiek punktu nie sprawdzono."""
        ...


def probe_points(parcel: BaseGeometry, max_points: int) -> list[tuple[float, float]]:
    """Punkty próbkowania: punkt wewnątrz działki, wierzchołki obrysu i siatka 3x3 przycięta do działki (bez duplikatów).

    Kolejność jest deterministyczna, a liczba ograniczona ``max_points`` (równomierne rzedzenie wierzchołków i siatki).
    """
    if parcel.is_empty:
        return []
    inside = parcel.representative_point()
    candidates: list[tuple[float, float]] = [(inside.x, inside.y)]
    polygons = list(parcel.geoms) if parcel.geom_type == "MultiPolygon" else [parcel]
    vertices: list[tuple[float, float]] = []
    for polygon in polygons:
        vertices.extend((x, y) for x, y in list(polygon.exterior.coords)[:-1])
    minx, miny, maxx, maxy = parcel.bounds
    grid = [
        (minx + (maxx - minx) * fx, miny + (maxy - miny) * fy)
        for fy in (0.17, 0.5, 0.83)
        for fx in (0.17, 0.5, 0.83)
        if parcel.contains(Point(minx + (maxx - minx) * fx, miny + (maxy - miny) * fy))
    ]
    budget = max(1, max_points - 1)
    grid_share = min(len(grid), max(1, budget // 2))
    vertex_share = min(len(vertices), budget - grid_share)
    candidates.extend(_thin(grid, grid_share))
    candidates.extend(_thin(vertices, vertex_share))
    unique: list[tuple[float, float]] = []
    for x, y in candidates:
        if not any(math.hypot(x - ux, y - uy) < 0.5 for ux, uy in unique):
            unique.append((float(x), float(y)))
    return unique[:max_points]


def _thin(items: list[tuple[float, float]], count: int) -> list[tuple[float, float]]:
    if count <= 0 or not items:
        return []
    if len(items) <= count:
        return list(items)
    step = len(items) / count
    return [items[int(i * step)] for i in range(count)]


@dataclass(frozen=True)
class _Registered:
    check: RegisterCheck
    features: tuple[HeritageFeature, ...] = ()


def _failed(spec: RegisterSpec, error: HeritageSourceError) -> _Registered:
    return _Registered(RegisterCheck(spec.register_id, spec.method, "unavailable", error.reason_code, provenance=error.provenance))


async def _check_vector(spec: RegisterSpec, parcel: BaseGeometry, port: HeritageVectorPort, plan: HeritageSearchPlan) -> _Registered:
    try:
        layer = await port.fetch_layer(spec)
    except HeritageSourceError as exc:
        return _failed(spec, exc)
    except Exception:  # noqa: BLE001 - nieznany błąd adaptera to „nie sprawdzono”, nie „brak obiektów”
        return _failed(spec, HeritageSourceError(REASON_UNEXPECTED_ERROR))
    measured: list[HeritageFeature] = []
    for record in layer.records:
        if record.geometry is None or record.geometry.is_empty:
            continue
        relation, distance, share = measure(parcel, record.geometry)
        if distance > plan.radius_m:
            continue
        clipped = record.geometry.intersection(parcel.buffer(plan.radius_m)) if record.geometry.geom_type != "Point" else record.geometry
        measured.append(
            HeritageFeature(record, relation, round(distance, 3), share, (clipped if not clipped.is_empty else record.geometry).wkt)
        )
    check = RegisterCheck(spec.register_id, spec.method, "checked", objects_in_source=len(layer.records), provenance=layer.provenance)
    return _Registered(check, tuple(measured))


async def _check_probe(spec: RegisterSpec, parcel: BaseGeometry, port: HeritageProbePort | None, plan: HeritageSearchPlan) -> _Registered:
    if port is None:
        return _failed(spec, HeritageSourceError("SOURCE_NOT_RUNNABLE"))
    points = probe_points(parcel, plan.probe_max_points)
    try:
        result = await port.probe(spec, points)
    except HeritageSourceError as exc:
        return _failed(spec, exc)
    except Exception:  # noqa: BLE001
        return _failed(spec, HeritageSourceError(REASON_UNEXPECTED_ERROR))
    found = tuple(HeritageFeature(record, "point_probe", None, None, None) for record in result.records)
    check = RegisterCheck(spec.register_id, spec.method, "checked", points_probed=result.points_probed, provenance=result.provenance)
    return _Registered(check, found)


async def find_heritage(
    parcel_wkt: str,
    vector_port: HeritageVectorPort | None,
    probe_port: HeritageProbePort | None,
    plan: HeritageSearchPlan,
) -> HeritageOutcome:
    """Sprawdza cztery rejestry NID; brak portu, timeout czy zmiana kontraktu to ``unavailable``, nigdy „brak obiektów”."""
    parcel = from_wkt(parcel_wkt)
    if parcel.is_empty:
        raise ValueError("Geometria działki nie może być pusta.")
    tasks = [
        _check_vector(spec, parcel, vector_port, plan)
        if spec.method == "wfs_geometry" and vector_port is not None
        else _check_probe(spec, parcel, probe_port, plan)
        if spec.method == "wms_point_probe"
        else _unrunnable(spec)
        for spec in REGISTERS
    ]
    registered = await asyncio.gather(*tasks)
    return _compose(registered, plan)


async def _unrunnable(spec: RegisterSpec) -> _Registered:
    return _failed(spec, HeritageSourceError("SOURCE_NOT_RUNNABLE"))


def _compose(registered: Sequence[_Registered], plan: HeritageSearchPlan) -> HeritageOutcome:
    checks = tuple(item.check for item in registered)
    seen: set[tuple[str, str]] = set()
    pooled: list[HeritageFeature] = []
    for item in registered:
        capped = sorted(item.features, key=feature_sort_key)
        for feature in capped:
            key = (feature.record.register_id, feature.record.feature_id)
            if key not in seen:
                seen.add(key)
                pooled.append(feature)
    pooled.sort(key=feature_sort_key)
    per_register: dict[str, int] = {}
    kept: list[HeritageFeature] = []
    truncated = False
    for feature in pooled:
        count = per_register.get(feature.record.register_id, 0)
        if count >= plan.per_register_limit or len(kept) >= plan.item_limit:
            truncated = True
            continue
        per_register[feature.record.register_id] = count + 1
        kept.append(feature)
    features = tuple(kept)
    failed = [check for check in checks if check.status == "unavailable"]
    warnings = [PROBE_NOTE] if any(c.method == "wms_point_probe" and c.status == "checked" for c in checks) else []
    if truncated:
        warnings.append("Obiektów w promieniu jest więcej niż limit — lista obejmuje najbliższe (pełny wykaz w pakiecie audytowym).")
    if features:
        reason = failed[0].reason_code if failed else None
        if failed:
            warnings.append("Nie sprawdzono części rejestrów NID (usługa niedostępna) — wynik jest niepełny.")
        return HeritageOutcome("available", reason, plan, features, checks, summarize(features), truncated, tuple(warnings))
    if failed:
        return HeritageOutcome("unavailable", failed[0].reason_code or REASON_UNEXPECTED_ERROR, plan, (), checks, None, False, tuple(warnings))
    # Wszystkie rejestry sprawdzone, nic w promieniu (WFS) ani pod punktami (WMS): to nie dowód braku ochrony.
    return HeritageOutcome("no_match", REASON_PROBE_INDICATIVE, plan, (), checks, summarize(()), False, tuple(warnings))


__all__ = [
    "HeritageProbePort",
    "HeritageSourceError",
    "HeritageVectorPort",
    "ProbeResult",
    "VectorLayer",
    "find_heritage",
    "probe_points",
    "REASON_CONTRACT_VIOLATION",
    "REASON_HTTP_ERROR",
    "REASON_INVALID_RESPONSE",
    "REASON_RADIUS_EXHAUSTED",
    "REASON_SERVICE_TIMEOUT",
]
