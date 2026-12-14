"""Dostawca sieci i punktów usług z BDOT10k dla dostępności (BK-803): osie jezdni → graf, budynki o funkcji usługowej → POI.

Źródło: ``bdot10k`` (GUGiK, dane otwarte; katalog ``production``). Czytane są wyłącznie lokalne tabele ``bdot_roads`` i
``bdot_buildings`` aktywnych wydań powiatów, których zasięg leży w promieniu sieci od punktu startu — adapter niczego nie pobiera.

Pomiar jakości sieci (paczka Kraków, 2026-11-05): 92,7% końców osi jezdni to wspólne węzły z innym odcinkiem, 0,2% leży na wnętrzu innego
odcinka, 7,1% to końce ślepe — osie są dzielone na skrzyżowaniach, więc graf buduje się ze współdzielonych końców (siatka 0,25 m), bez
przecinania geometrii (nadjazdy nie tworzą fałszywych połączeń). **Ścieżki piesze (OT_SKRP_L) łączą się inaczej:** z 1 802 końców
w centrum Krakowa 76% spotyka koniec innej ścieżki, tylko 2% koniec drogi, a 13% leży na WNĘTRZU drogi (T-skrzyżowanie bez węzła) —
dlatego koniec ścieżki w odległości ≤ 0,5 m od wnętrza odcinka „w poziomie” dzieli ten odcinek w tym punkcie (nowy węzeł).
BDOT10k nie niesie prędkości, jednokierunkowości ani zamknięć — prędkości są modelowe (``SPEEDS_KMH``), a pozostałe nie są modelowane.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

from shapely import wkb as shapely_wkb
from shapely.geometry import LineString, Point
from shapely.ops import substring
from shapely.strtree import STRtree
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.data_sources import DataSourceCatalog, ensure_source_runnable
from app.modules.analysis.domain.accessibility import (
    ACCESSIBILITY_SOURCE_ID,
    NETWORK_RADIUS_M,
    POI_CATEGORIES,
    POI_FUNCTION_PATTERNS,
    STOP_CATEGORY,
    GraphEdge,
    PoiPoint,
    ProviderUnavailable,
    RoadGraph,
)
from app.modules.analysis.infrastructure.accessibility import GraphRouteProvider

GRID_M = 0.25
IN_OPERATION = "eksploatowany"
STATEMENT_TIMEOUT_MS = 20_000
POI_LIMIT = 40
PATH_RADIUS_M = 3_000.0  # ścieżki piesze potrzebne w promieniu marszu (15 min × 4,8 km/h = 1,2 km z zapasem)

_RELEASES = text(
    """
    SELECT dr.id, br.teryt_powiat, br.package_sha256, br.data_as_of,
           COALESCE((br.class_stats->'paths'->>'complete')::boolean, false),
           COALESCE((br.class_stats->'stops'->>'complete')::boolean, false)
    FROM bdot_releases br
    JOIN data_releases dr ON dr.id = br.data_release_id
    JOIN data_sources ds ON ds.id = dr.data_source_id,
         (SELECT ST_SetSRID(ST_MakePoint(:x, :y), 2180) AS geom) p
    WHERE ds.source_id = :source_id AND dr.is_active AND ST_DWithin(br.extent, p.geom, :radius)
    ORDER BY br.teryt_powiat
    """
)
_ROADS_PRESENT = text("SELECT EXISTS (SELECT 1 FROM bdot_roads WHERE data_release_id = ANY(:ids))")
_CLIPPED = text(
    """
    SELECT NOT ST_Covers(u.geom, ST_Buffer(ST_SetSRID(ST_MakePoint(:x, :y), 2180), :radius, 'quad_segs=8'))
    FROM (SELECT ST_Union(br.extent) AS geom FROM bdot_releases br WHERE br.data_release_id = ANY(:ids)) u
    """
)
_ROADS = text(
    """
    SELECT r.road_class, ST_AsBinary(r.geometry), r.road_position
    FROM bdot_roads r, (SELECT ST_SetSRID(ST_MakePoint(:x, :y), 2180) AS geom) p
    WHERE r.data_release_id = ANY(:ids) AND r.existence_category = :in_operation AND ST_DWithin(r.geometry, p.geom, :radius)
    """
)
_PATHS = text(
    """
    SELECT n.kind, ST_AsBinary(n.geometry), n.position
    FROM bdot_network_features n, (SELECT ST_SetSRID(ST_MakePoint(:x, :y), 2180) AS geom) p
    WHERE n.data_release_id = ANY(:ids) AND n.class_code = 'OT_SKRP_L' AND n.existence_category = :in_operation
      AND ST_DWithin(n.geometry, p.geom, :radius)
    """
)
_STOPS = text(
    """
    SELECT n.local_id, n.kind, ST_X(n.geometry), ST_Y(n.geometry)
    FROM bdot_network_features n, (SELECT ST_SetSRID(ST_MakePoint(:x, :y), 2180) AS geom) p
    WHERE n.data_release_id = ANY(:ids) AND n.class_code = 'OT_OIKM_P' AND n.existence_category = :in_operation
      AND ST_DWithin(n.geometry, p.geom, :radius)
    ORDER BY ST_Distance(n.geometry, p.geom), n.local_id
    LIMIT :limit
    """
)
_POI = text(
    """
    SELECT b.local_id, b.detailed_function, ST_X(ST_PointOnSurface(b.geometry)), ST_Y(ST_PointOnSurface(b.geometry))
    FROM bdot_buildings b, (SELECT ST_SetSRID(ST_MakePoint(:x, :y), 2180) AS geom) p
    WHERE b.data_release_id = ANY(:ids) AND b.existence_category = :in_operation
      AND b.detailed_function ~* :pattern AND ST_DWithin(b.geometry, p.geom, :radius)
    ORDER BY ST_Distance(b.geometry, p.geom), b.local_id
    LIMIT :limit
    """
)


def _node_id(x: float, y: float) -> str:
    return f"n{round(x / GRID_M)}_{round(y / GRID_M)}"


SPLIT_TOLERANCE_M = 0.5  # koniec ścieżki bliżej niż tyle od wnętrza odcinka „w poziomie” dzieli ten odcinek (T-skrzyżowanie)
ELEVATED_MARKERS = ("ponad powierzchnią", "pod powierzchnią")


def _is_elevated(position: str | None) -> bool:
    return bool(position) and any(marker in str(position) for marker in ELEVATED_MARKERS)


def _lines(raw: bytes) -> list[LineString]:
    geometry = shapely_wkb.loads(bytes(raw))
    parts = list(geometry.geoms) if hasattr(geometry, "geoms") else [geometry]
    return [part for part in parts if isinstance(part, LineString) and not part.is_empty and part.length > 0]


def build_graph(
    rows: Iterable[tuple],  # type: ignore[type-arg]
    version: str,
    *,
    paths: Iterable[tuple] = (),  # type: ignore[type-arg]
) -> tuple[RoadGraph, int]:
    """Graf z osi jezdni i (opcjonalnie) ścieżek pieszych; zwraca graf i liczbę pominiętych linii.

    Wiersz to ``(klasa, wkb)`` albo ``(klasa, wkb, położenie)``. Końce odcinków to węzły (siatka 0,25 m); geometrie się nie przecinają,
    więc nadjazdy nie tworzą fałszywych połączeń. Koniec ścieżki leżący na wnętrzu odcinka „w poziomie” dzieli ten odcinek w tym punkcie.
    """
    skipped = 0
    edges: list[GraphEdge] = []
    path_ends: list[tuple[float, float]] = []

    def add(road_class: str | None, raw: bytes, position: str | None, *, is_path: bool) -> None:
        nonlocal skipped
        lines = _lines(raw)
        if not road_class or not lines:
            skipped += 1 if not lines else len(lines)
            return
        for part in lines:
            coords = tuple((float(x), float(y)) for x, y, *_ in part.coords)
            edges.append(
                GraphEdge(_node_id(*coords[0]), _node_id(*coords[-1]), float(part.length), road_class, coords, elevated=_is_elevated(position))
            )
            if is_path:
                path_ends.extend((coords[0], coords[-1]))

    for row in rows:
        add(row[0], row[1], row[2] if len(row) > 2 else None, is_path=False)
    for row in paths:
        add(row[0], row[1], row[2] if len(row) > 2 else None, is_path=True)
    if path_ends:
        edges = _split_at_path_ends(edges, path_ends)
    nodes: dict[str, tuple[float, float]] = {}
    for edge in edges:
        nodes.setdefault(edge.start, edge.coords[0])
        nodes.setdefault(edge.end, edge.coords[-1])
    return RoadGraph(nodes, tuple(edges), version), skipped


def _split_at_path_ends(edges: list[GraphEdge], ends: list[tuple[float, float]]) -> list[GraphEdge]:
    """Dzieli odcinki „w poziomie” w punktach, w których kończą się ścieżki (T-skrzyżowanie bez wspólnego węzła)."""
    surface = [index for index, edge in enumerate(edges) if not edge.elevated]
    lines = [LineString(edges[index].coords) for index in surface]
    tree = STRtree(lines)
    cuts: dict[int, list[tuple[float, tuple[float, float]]]] = {}
    for end in {_node_id(*point): point for point in ends}.values():
        point = Point(end)
        for hit in tree.query(point.buffer(SPLIT_TOLERANCE_M)):
            line = lines[int(hit)]
            if line.distance(point) > SPLIT_TOLERANCE_M:
                continue
            distance = float(line.project(point))
            if SPLIT_TOLERANCE_M < distance < line.length - SPLIT_TOLERANCE_M:  # przy końcu odcinka węzeł już istnieje (siatka)
                cuts.setdefault(surface[int(hit)], []).append((distance, end))
    if not cuts:
        return edges
    result: list[GraphEdge] = []
    for index, edge in enumerate(edges):
        marks = sorted(cuts.get(index, ()))
        if not marks:
            result.append(edge)
            continue
        line = LineString(edge.coords)
        bounds = [(0.0, edge.coords[0]), *marks, (line.length, edge.coords[-1])]
        for (d0, p0), (d1, p1) in zip(bounds, bounds[1:]):
            if d1 - d0 <= 0:
                continue
            piece = substring(line, d0, d1)
            coords = tuple((float(x), float(y)) for x, y, *_ in piece.coords)
            result.append(
                GraphEdge(_node_id(*p0), _node_id(*p1), float(piece.length), edge.road_class, coords, oneway=edge.oneway, closed=edge.closed, elevated=edge.elevated)
            )
    return result


class BdotPoiProvider:
    """Punkty usług: funkcje budynków BDOT10k (``detailed_function``) i przystanki (``OT_OIKM_P``); BDOT10k nie niesie nazw placówek."""

    def __init__(self, session_factory: Callable[[], Session], release_ids: list[int], version: str) -> None:
        self._session_factory = session_factory
        self._ids = release_ids
        self.version = version

    def nearby(self, x: float, y: float, radius_m: float, categories: tuple[str, ...]) -> tuple[PoiPoint, ...]:
        points: list[PoiPoint] = []
        try:
            with self._session_factory() as session:
                session.execute(text(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}"))
                for category in categories:
                    if category == STOP_CATEGORY:
                        stop_rows = session.execute(
                            _STOPS, {"x": x, "y": y, "ids": self._ids, "in_operation": IN_OPERATION, "radius": radius_m, "limit": POI_LIMIT}
                        ).all()
                        points.extend(
                            PoiPoint(f"stop:{local_id}", STOP_CATEGORY, None, float(px), float(py), ACCESSIBILITY_SOURCE_ID, self.version, kind=kind)
                            for local_id, kind, px, py in stop_rows
                        )
                        continue
                    pattern = POI_FUNCTION_PATTERNS.get(category)
                    if pattern is None:
                        continue
                    rows = session.execute(
                        _POI,
                        {"x": x, "y": y, "ids": self._ids, "in_operation": IN_OPERATION, "pattern": pattern, "radius": radius_m, "limit": POI_LIMIT},
                    ).all()
                    for local_id, detailed, px, py in rows:
                        found = re.search(pattern, str(detailed or ""), re.IGNORECASE)
                        points.append(
                            PoiPoint(f"{category}:{local_id}", category, None, float(px), float(py), ACCESSIBILITY_SOURCE_ID, self.version,
                                     kind=found.group(0) if found else None)
                        )
        except SQLAlchemyError as exc:
            raise ProviderUnavailable(type(exc).__name__) from exc
        return tuple(points)


@dataclass(frozen=True)
class BdotAccessibility:
    provider: GraphRouteProvider
    poi: BdotPoiProvider
    releases: tuple[str, ...]
    data_as_of: date | None
    clipped: bool
    edge_count: int
    skipped_lines: int
    radius_m: float
    paths_included: bool = False
    stops_available: bool = False

    @property
    def categories(self) -> tuple[str, ...]:
        """Kategorie punktów usług do policzenia: przystanki tylko dla wydań z zaimportowaną klasą ``OT_OIKM_P``."""
        return (*POI_CATEGORIES, STOP_CATEGORY) if self.stops_available else POI_CATEGORIES

    @property
    def notes(self) -> tuple[str, ...]:
        notes = []
        if self.clipped:
            notes.append(
                f"Sieć jest ograniczona do zaimportowanych powiatów ({', '.join(self.releases)}) — w promieniu {self.radius_m / 1000:g} km "
                "od punktu startu są obszary bez danych, więc izochrony przy granicy mogą być zaniżone."
            )
        return tuple(notes)


def load_bdot_accessibility(
    session_factory: Callable[[], Session],
    origin: tuple[float, float],
    *,
    catalog: DataSourceCatalog | None = None,
    radius_m: float = NETWORK_RADIUS_M,
    max_requests: int = 200,
) -> BdotAccessibility | None:
    """Sieć i POI wokół punktu startu z aktywnych wydań BDOT10k; ``None`` — żadne wydanie nie leży w promieniu sieci (brak pokrycia).

    Bramka katalogu: ``ensure_source_runnable`` odmawia (``SourceNotRunnableError``), gdy ``bdot10k`` nie jest ``production``.
    """
    ensure_source_runnable(ACCESSIBILITY_SOURCE_ID, catalog)
    x, y = origin
    try:
        with session_factory() as session:
            session.execute(text(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}"))
            releases = session.execute(_RELEASES, {"x": x, "y": y, "source_id": ACCESSIBILITY_SOURCE_ID, "radius": radius_m}).all()
            if not releases:
                return None
            ids = [int(row[0]) for row in releases]
            clipped = bool(session.execute(_CLIPPED, {"x": x, "y": y, "ids": ids, "radius": radius_m}).scalar_one())
            rows = session.execute(
                _ROADS, {"x": x, "y": y, "ids": ids, "in_operation": IN_OPERATION, "radius": radius_m}
            ).all()
            if not rows and not session.execute(_ROADS_PRESENT, {"ids": ids}).scalar_one():
                # Wydanie jest aktywne, ale tabela dróg nie ma dla niego wierszy: to niepełny import, nie „brak sieci”.
                raise ProviderUnavailable("EMPTY_PARTITION")
            paths_included = all(bool(row[4]) for row in releases)
            path_rows = (
                session.execute(_PATHS, {"x": x, "y": y, "ids": ids, "in_operation": IN_OPERATION, "radius": min(radius_m, PATH_RADIUS_M)}).all()
                if paths_included
                else []
            )
    except SQLAlchemyError as exc:
        raise ProviderUnavailable(type(exc).__name__) from exc
    labels = tuple(f"{row[1]}:{str(row[2])[:12]}" for row in releases)
    version = "bdot10k-" + ",".join(labels)
    graph, skipped = build_graph(((r[0], r[1], r[2]) for r in rows), version, paths=((r[0], r[1], r[2]) for r in path_rows))
    as_of = min((row[3] for row in releases if row[3] is not None), default=None)
    return BdotAccessibility(
        GraphRouteProvider(graph, max_requests=max_requests),
        BdotPoiProvider(session_factory, ids, version),
        labels, as_of, clipped, len(graph.edges), skipped, radius_m,
        paths_included=paths_included, stops_available=all(bool(row[5]) for row in releases),
    )
