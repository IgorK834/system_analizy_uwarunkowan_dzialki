"""Silnik grafowy routingu (BK-803): Dijkstra po sieci z barierami, snapping do węzła i izochrony po sieci.

``GraphRouteProvider`` implementuje port ``RouteProvider`` na jawnym grafie (``RoadGraph``). W runtime graf buduje
``accessibility_bdot.load_bdot_accessibility`` z osi jezdni BDOT10k; silnik jest dodatkowo weryfikowany na grafie kontrolnym z
barierą (rzeka z jednym mostem), zamkniętym odcinkiem i odłączoną wyspą. Cache wiąże wynik z wersją sieci, profilem i wejściem,
a liczba żądań jest ograniczona (``RequestBudget``).
"""

from __future__ import annotations

import heapq
import math
from collections import defaultdict
from dataclasses import dataclass, field

from shapely.geometry import LineString, Point
from shapely.ops import substring, unary_union

from app.modules.analysis.domain.accessibility import (
    ACCESSIBILITY_SOURCE_ID,
    ENGINE_VERSION,
    ISOCHRONE_BUFFER_M,
    MAX_SNAP_DISTANCE_M,
    PROFILE_VERSION,
    REASON_NO_ROUTE,
    REASON_NO_SNAP,
    SPEEDS_KMH,
    RequestBudgetExceeded,
    GraphEdge,
    IsochroneResult,
    RoadGraph,
    RouteResult,
    Snap,
)


SIMPLIFY_M = 5.0  # uproszczenie odcinków i obrysu izochrony [m] — mniejszy koszt i rozmiar odpowiedzi


@dataclass
class RequestBudget:
    limit: int
    used: int = 0

    def take(self) -> None:
        if self.used >= self.limit:
            raise RequestBudgetExceeded(f"Limit {self.limit} zapytań routingu na analizę został wyczerpany.")
        self.used += 1


def _allowed(mode: str, edge: GraphEdge) -> float | None:
    """Prędkość [m/s] krawędzi dla trybu albo ``None`` (krawędź zamknięta lub klasa niedostępna dla trybu)."""
    if edge.closed:
        return None
    speed = SPEEDS_KMH[mode].get(edge.road_class)
    return None if speed is None else speed * 1000.0 / 3600.0


@dataclass
class GraphRouteProvider:
    """Dostawca routingu na jawnym grafie; wyniki są deterministyczne i wersjonowane."""

    graph: RoadGraph
    max_requests: int = 200
    engine_version: str = ENGINE_VERSION
    profile_version: str = PROFILE_VERSION
    _cache: dict[tuple[object, ...], object] = field(default_factory=dict, repr=False)
    _budget: RequestBudget = field(init=False, repr=False)
    # Sieć dla trybu (lista sąsiedztwa i węzły dostępne) jest liczona raz na tryb: graf jest niezmienny, a każde ``snap`` i ``dijkstra``
    # przeglądało wcześniej wszystkie odcinki (przy 38 tys. odcinków i 18 trasach na tryb to dziesiątki sekund).
    _adjacency_cache: dict[str, dict[str, list[tuple[str, float, float, GraphEdge, bool]]]] = field(default_factory=dict, repr=False)
    _usable_cache: dict[str, list[tuple[str, tuple[float, float]]]] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self._budget = RequestBudget(self.max_requests)

    @property
    def network_version(self) -> str:
        return self.graph.version

    @property
    def requests_used(self) -> int:
        return self._budget.used

    # --- sieć dostępna dla trybu -------------------------------------------------------------------------------

    def _adjacency(self, mode: str) -> dict[str, list[tuple[str, float, float, GraphEdge, bool]]]:
        """węzeł → (sąsiad, długość, prędkość m/s, krawędź, czy_odwrócona) — jednokierunkowość tylko dla samochodu."""
        cached = self._adjacency_cache.get(mode)
        if cached is not None:
            return cached
        adjacency: dict[str, list[tuple[str, float, float, GraphEdge, bool]]] = defaultdict(list)
        for edge in self.graph.edges:
            speed = _allowed(mode, edge)
            if speed is None:
                continue
            adjacency[edge.start].append((edge.end, edge.length_m, speed, edge, False))
            if not (mode == "car" and edge.oneway):
                adjacency[edge.end].append((edge.start, edge.length_m, speed, edge, True))
        self._adjacency_cache[mode] = adjacency
        return adjacency

    def snap(self, mode: str, x: float, y: float) -> Snap | None:
        """Najbliższy węzeł sieci dostępnej dla trybu w promieniu ``MAX_SNAP_DISTANCE_M``; ``None`` — nie da się przyciągnąć."""
        usable = self._usable_cache.get(mode)
        if usable is None:
            names = {node for edge in self.graph.edges if _allowed(mode, edge) is not None for node in (edge.start, edge.end)}
            usable = [(node, self.graph.nodes[node]) for node in sorted(names)]
            self._usable_cache[mode] = usable
        best: tuple[float, str] | None = None
        for node, (nx, ny) in usable:
            distance = math.hypot(nx - x, ny - y)
            if best is None or distance < best[0]:
                best = (distance, node)
        if best is None or best[0] > MAX_SNAP_DISTANCE_M:
            return None
        return Snap(best[1], self.graph.nodes[best[1]], best[0], (x, y))

    def _access_speed_ms(self, mode: str) -> float:
        """Prędkość odcinka dojścia do sieci (snap): najwolniejsza klasa trybu — start i cel zwykle leżą poza osią drogi."""
        return min(SPEEDS_KMH[mode].values()) * 1000.0 / 3600.0

    # --- Dijkstra ---------------------------------------------------------------------------------------------

    def _dijkstra(self, mode: str, source: str) -> tuple[dict[str, float], dict[str, float], dict[str, tuple[str, GraphEdge, bool]]]:
        adjacency = self._adjacency(mode)
        time_s: dict[str, float] = {source: 0.0}
        dist_m: dict[str, float] = {source: 0.0}
        previous: dict[str, tuple[str, GraphEdge, bool]] = {}
        queue: list[tuple[float, str]] = [(0.0, source)]
        while queue:
            elapsed, node = heapq.heappop(queue)
            if elapsed > time_s.get(node, math.inf):
                continue
            for neighbour, length, speed, edge, reversed_ in adjacency.get(node, ()):
                candidate = elapsed + length / speed
                if candidate < time_s.get(neighbour, math.inf):
                    time_s[neighbour] = candidate
                    dist_m[neighbour] = dist_m[node] + length
                    previous[neighbour] = (node, edge, reversed_)
                    heapq.heappush(queue, (candidate, neighbour))
        return time_s, dist_m, previous

    def route(self, mode: str, origin: tuple[float, float], destination: tuple[float, float]) -> RouteResult:
        key = ("route", mode, self.graph.version, self.profile_version, origin, destination)
        cached = self._cache.get(key)
        if isinstance(cached, RouteResult):
            return cached
        self._budget.take()
        start, end = self.snap(mode, *origin), self.snap(mode, *destination)
        if start is None or end is None:
            result = self._unreachable(mode, REASON_NO_SNAP)
        else:
            time_s, dist_m, previous = self._dijkstra(mode, start.node_id)
            if end.node_id not in time_s:
                result = self._unreachable(mode, REASON_NO_ROUTE)
            else:
                coords: list[tuple[float, float]] = []
                node = end.node_id
                while node != start.node_id:
                    prev, edge, reversed_ = previous[node]
                    part = list(reversed(edge.coords)) if reversed_ else list(edge.coords)
                    coords = part + coords[1:] if coords else part
                    node = prev
                # Odcinki dojścia (punkt → węzeł i węzeł → cel) wchodzą do czasu i długości; bez nich dwa różne punkty przyciągnięte do
                # tego samego węzła miałyby trasę 0 s / 0 m.
                access_m = start.distance_m + end.distance_m
                path = tuple(coords) if coords else (start.snapped,)
                result = RouteResult(
                    mode=mode, duration_s=time_s[end.node_id] + access_m / self._access_speed_ms(mode),
                    distance_m=dist_m[end.node_id] + access_m, reachable=True,
                    geometry=((origin[0], origin[1]), *path, (destination[0], destination[1])), source=ACCESSIBILITY_SOURCE_ID, version=self.graph.version,
                )
        self._cache[key] = result
        return result

    def _unreachable(self, mode: str, reason: str) -> RouteResult:
        return RouteResult(mode, None, None, False, (), ACCESSIBILITY_SOURCE_ID, self.graph.version, reason)

    # --- izochrony po sieci ------------------------------------------------------------------------------------

    def isochrones(self, mode: str, origin: tuple[float, float], minutes: tuple[int, ...]) -> tuple[IsochroneResult, ...]:
        key = ("iso", mode, self.graph.version, self.profile_version, origin, minutes)
        cached = self._cache.get(key)
        if isinstance(cached, tuple):
            return cached  # type: ignore[return-value]
        self._budget.take()
        start = self.snap(mode, *origin)
        if start is None:
            return ()
        time_s, _, _ = self._dijkstra(mode, start.node_id)
        adjacency = self._adjacency(mode)
        lead = start.distance_m / self._access_speed_ms(mode)  # dojście z punktu startu do sieci zużywa część budżetu
        results: list[IsochroneResult] = []
        for budget_min in minutes:
            budget = budget_min * 60.0
            pieces: list[LineString] = []
            for node, node_elapsed in time_s.items():
                elapsed = node_elapsed + lead
                if elapsed > budget:
                    continue
                for neighbour, length, speed, edge, reversed_ in adjacency.get(node, ()):
                    coords = list(reversed(edge.coords)) if reversed_ else list(edge.coords)
                    line = LineString(coords)
                    remaining = (budget - elapsed) * speed
                    if remaining <= 0 or line.length <= 0:
                        continue
                    pieces.append(line if remaining >= line.length else substring(line, 0, remaining))
            # Pomiar na sieci Krakowa (izochrona dojazdu 15 min: 40 tys. odcinków, 232 tys. wierzchołków): unia buforów 5,3 s, jedno buforowanie
            # MultiLineString 8–23 s, a odcinki uproszczone o 5 m i bufor o 1 segmencie na ćwiartkę — 1,8 s przy polu różniącym się o ok. 2%.
            geometry = (
                unary_union([piece.simplify(SIMPLIFY_M).buffer(ISOCHRONE_BUFFER_M, quad_segs=1) for piece in pieces]).simplify(SIMPLIFY_M)
                if pieces
                else Point(*start.snapped).buffer(ISOCHRONE_BUFFER_M)
            )
            polygons = list(geometry.geoms) if hasattr(geometry, "geoms") else [geometry]
            results.append(
                IsochroneResult(
                    mode=mode, minutes=budget_min, area_sqm=float(geometry.area),
                    reachable_nodes=sum(1 for value in time_s.values() if value + lead <= budget),
                    geometry=tuple(tuple((round(x, 1), round(y, 1)) for x, y in polygon.exterior.coords) for polygon in polygons),
                )
            )
        result_tuple = tuple(results)
        self._cache[key] = result_tuple
        return result_tuple
