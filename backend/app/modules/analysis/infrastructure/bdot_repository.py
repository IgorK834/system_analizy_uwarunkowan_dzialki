"""Adapter PostGIS indeksów BDOT10k: wybór wydania po położeniu działki, osie jezdni i obrysy budynków.

Wszystkie zapytania filtrują po ``data_release_id`` aktywnego wydania powiatu, w którego granicy leży punkt
reprezentatywny działki, i po ``kategoriaIstnienia = eksploatowany``. Odległości liczy PostGIS od poligonu działki
(``ST_Distance``) w EPSG:2180; zakres kandydatów wyznacza ``ST_DWithin`` (indeks GiST). Każde zapytanie ma limit czasu
(``statement_timeout``), a jego przekroczenie to kontrolowany ``BdotIndexTimeout`` — nigdy „brak drogi”.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from shapely import wkb as shapely_wkb
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.modules.analysis.application.bdot_ports import BdotIndexError, BdotIndexTimeout
from app.modules.analysis.domain.bdot import (
    BDOT10K_SOURCE_ID,
    IN_OPERATION,
    BdotReleaseRef,
    REASON_EMPTY_PARTITION,
    CoverageCheck,
)
from app.modules.analysis.domain.buildings import BuildingFootprint
from app.modules.analysis.domain.powerlines import PowerLineCandidate, SubstationCandidate
from app.modules.analysis.domain.roads import RoadCandidate
from app.modules.analysis.domain.special_zones import CemeteryFeature

logger = logging.getLogger(__name__)

_QUERY_CANCELED = "57014"
_QUAD_SEGS = 16

_RELEASE_FOR = text(
    """
    SELECT dr.id, dr.version_label, dr.published_at, br.teryt_powiat, br.package_sha256, br.data_as_of
    FROM bdot_releases br
    JOIN data_releases dr ON dr.id = br.data_release_id
    JOIN data_sources ds ON ds.id = dr.data_source_id
    WHERE ds.source_id = :source_id
      AND dr.is_active
      AND ST_Intersects(br.extent, ST_PointOnSurface(ST_GeomFromText(:wkt, 2180)))
    ORDER BY ST_Area(ST_Intersection(br.extent, ST_GeomFromText(:wkt, 2180))) DESC, dr.id
    LIMIT 1
    """
)
_HAS_RELEASES = text(
    """
    SELECT EXISTS (
        SELECT 1 FROM bdot_releases br
        JOIN data_releases dr ON dr.id = br.data_release_id
        JOIN data_sources ds ON ds.id = dr.data_source_id
        WHERE ds.source_id = :source_id AND dr.is_active
    )
    """
)
# Pusta partycja: liczniki wydania mówią, że obiekty istnieją, a tabela nie ma ich wierszy (wydanie nie może być wtedy
# źródłem „brak drogi/budynków”). ``EXISTS`` kończy się na pierwszym wierszu, więc koszt jest stały.
_ROADS_PARTITION_EMPTY = text(
    """
    SELECT (SELECT road_count FROM bdot_releases WHERE data_release_id = :release_id) > 0
           AND NOT EXISTS (SELECT 1 FROM bdot_roads WHERE data_release_id = :release_id)
    """
)
_BUILDINGS_PARTITION_EMPTY = text(
    """
    SELECT (SELECT building_count FROM bdot_releases WHERE data_release_id = :release_id) > 0
           AND NOT EXISTS (SELECT 1 FROM bdot_buildings WHERE data_release_id = :release_id)
    """
)
_POWERLINES_PARTITION_EMPTY = text(
    """
    SELECT COALESCE((SELECT (class_stats->'powerlines'->>'imported')::int FROM bdot_releases
                     WHERE data_release_id = :release_id), 0) > 0
           AND NOT EXISTS (SELECT 1 FROM bdot_powerlines WHERE data_release_id = :release_id)
    """
)
_POWERLINES_CLASS = text(
    """
    SELECT COALESCE((class_stats->'powerlines'->>'complete')::boolean, false)
    FROM bdot_releases WHERE data_release_id = :release_id
    """
)
_CEMETERIES_PARTITION_EMPTY = text(
    """
    SELECT COALESCE((SELECT (class_stats->'cemeteries'->>'imported')::int FROM bdot_releases
                     WHERE data_release_id = :release_id), 0) > 0
           AND NOT EXISTS (SELECT 1 FROM bdot_network_features WHERE data_release_id = :release_id AND class_code = 'OT_KUSC_A')
    """
)
_CEMETERIES_CLASS = text(
    """
    SELECT COALESCE((class_stats->'cemeteries'->>'complete')::boolean, false)
    FROM bdot_releases WHERE data_release_id = :release_id
    """
)
# Cmentarze (#322): poligony ``OT_KUSC_A`` bez filtra ``kategoriaIstnienia`` (klasa jej nie ma); geometria pełna, bo odległość i pasmo
# tolerancji liczy domena w EPSG:2180 z poligonem działki.
_CEMETERIES = text(
    """
    SELECT n.local_id, n.kind, ST_AsBinary(n.geometry) AS geometry_wkb
    FROM bdot_network_features n, (SELECT ST_GeomFromText(:wkt, 2180) AS geom) p
    WHERE n.data_release_id = :release_id AND n.class_code = 'OT_KUSC_A'
      AND ST_DWithin(n.geometry, p.geom, :radius)
    ORDER BY n.geometry <-> p.geom, n.local_id
    LIMIT :limit
    """
)
_SUBSTATIONS_PARTITION_EMPTY = text(
    """
    SELECT COALESCE((SELECT (class_stats->'substations'->>'imported')::int FROM bdot_releases
                     WHERE data_release_id = :release_id), 0) > 0
           AND NOT EXISTS (SELECT 1 FROM bdot_network_features WHERE data_release_id = :release_id
                           AND class_code IN ('OT_KUPG_A', 'OT_KUPG_P'))
    """
)
_SUBSTATIONS_CLASS = text(
    """
    SELECT COALESCE((class_stats->'substations'->>'complete')::boolean, false)
    FROM bdot_releases WHERE data_release_id = :release_id
    """
)
# Podstacje (#313): poligony ``OT_KUPG_A`` i punkty ``OT_KUPG_P``; odległość od poligonu działki do geometrii podstacji (EPSG:2180).
_SUBSTATIONS = text(
    """
    SELECT n.local_id, n.class_code, ST_Distance(n.geometry, p.geom) AS distance_m, ST_Intersects(n.geometry, p.geom) AS intersects
    FROM bdot_network_features n, (SELECT ST_GeomFromText(:wkt, 2180) AS geom) p
    WHERE n.data_release_id = :release_id AND n.class_code IN ('OT_KUPG_A', 'OT_KUPG_P')
      AND ST_DWithin(n.geometry, p.geom, :radius)
    ORDER BY ST_Distance(n.geometry, p.geom), n.local_id
    LIMIT :limit
    """
)
_COVERAGE = text(
    f"""
    SELECT ST_Covers(br.extent, p.geom) AS parcel_covered,
           CASE WHEN :radius <= 0 THEN ST_Covers(br.extent, p.geom)
                ELSE ST_Covers(br.extent, ST_Buffer(p.geom, :radius, 'quad_segs={_QUAD_SEGS}')) END AS area_covered
    FROM bdot_releases br, (SELECT ST_GeomFromText(:wkt, 2180) AS geom) p
    WHERE br.data_release_id = :release_id
    """
)
# Obrys o tysiącach wierzchołków (działka kilku tysięcy hektarów) sprawdzany w całości przeciw każdej osi z jego
# prostokąta otaczającego przekraczał limit czasu. Najpierw więc tani odsiew: ``ST_DWithin`` po częściach obrysu
# (``ST_Subdivide``) z zapasem ``_PREFILTER_SLACK_M`` — nadzbiór wyniku (części różnią się od obrysu tylko
# zaokrągleniem na liniach cięcia, o rzędy wielkości mniej niż zapas) — a potem ten sam warunek na pełnym obrysie.
# Wynik, odległości i kolejność liczy wyłącznie niezmieniony obrys. Geometrii niepoprawnej nie dzielimy.
# ``MATERIALIZED`` i tablica identyfikatorów nie pozwalają planiście wrócić do sprawdzania całego prostokąta.
_SUBDIVIDE_MAX_VERTICES = 128
_PREFILTER_SLACK_M = 1.0
_NEAREST = text(
    f"""
    WITH p AS MATERIALIZED (SELECT ST_GeomFromText(:wkt, 2180) AS geom),
    pieces AS MATERIALIZED (
        SELECT ST_Subdivide(geom, {_SUBDIVIDE_MAX_VERTICES}) AS geom FROM p WHERE ST_IsValid(geom)
        UNION ALL
        SELECT geom FROM p WHERE NOT ST_IsValid(geom)
    ),
    near AS MATERIALIZED (
        SELECT * FROM bdot_roads WHERE id = ANY (ARRAY(
            SELECT r.id FROM pieces s
            JOIN bdot_roads r
              ON r.geometry && ST_Expand(s.geom, :radius + {_PREFILTER_SLACK_M})
             AND ST_DWithin(r.geometry, s.geom, :radius + {_PREFILTER_SLACK_M})
            WHERE r.data_release_id = :release_id AND r.existence_category = :in_operation
        ))
    )
    SELECT r.local_id,
           ST_Distance(r.geometry, p.geom) AS distance_m,
           ST_Intersects(r.geometry, p.geom) AS intersects,
           ST_Touches(r.geometry, p.geom) AS touches,
           r.management_category, r.road_class, r.road_number, r.street_name, r.surface_material,
           r.surface_width_m, r.road_position, r.feature_version_at,
           ST_AsText(r.geometry) AS road_wkt,
           CASE WHEN ST_Distance(r.geometry, p.geom) > 0
                THEN ST_AsText(ST_ShortestLine(p.geom, r.geometry)) END AS link_wkt
    FROM near r, p
    WHERE ST_DWithin(r.geometry, p.geom, :radius)
    ORDER BY r.geometry <-> p.geom, r.local_id
    LIMIT :limit
    """
)
_ADJACENCY = text(
    """
    SELECT count(*) FILTER (WHERE NOT ST_Touches(r.geometry, p.geom)) AS intersecting,
           count(*) FILTER (WHERE ST_Touches(r.geometry, p.geom)) AS touching
    FROM bdot_roads r, (SELECT ST_GeomFromText(:wkt, 2180) AS geom) p
    WHERE r.data_release_id = :release_id
      AND r.existence_category = :in_operation
      AND ST_Intersects(r.geometry, p.geom)
    """
)
# Oś linii przycięta do bufora promienia wyszukiwania (mały ładunek mapy); odległość liczona jest z pełnej geometrii.
_POWERLINES = text(
    f"""
    SELECT l.local_id,
           ST_Distance(l.geometry, p.geom) AS distance_m,
           ST_Intersects(l.geometry, p.geom) AS intersects,
           ST_Touches(l.geometry, p.geom) AS touches,
           l.kind, l.existence_category, l.feature_version_at,
           ST_AsText(clip.geom) AS line_wkt,
           ST_Length(clip.geom) AS length_m
    FROM bdot_powerlines l,
         (SELECT ST_GeomFromText(:wkt, 2180) AS geom) p
         CROSS JOIN LATERAL (
             SELECT ST_CollectionExtract(
                 ST_Intersection(l.geometry, ST_Buffer(p.geom, :radius, 'quad_segs={_QUAD_SEGS}')), 2) AS geom
         ) clip
    WHERE l.data_release_id = :release_id
      AND l.existence_category = :in_operation
      AND ST_DWithin(l.geometry, p.geom, :radius)
    ORDER BY l.geometry <-> p.geom, l.local_id
    LIMIT :limit
    """
)
_BUILDINGS = text(
    """
    SELECT b.local_id, b.general_function, b.detailed_function, b.predominant_function, b.floors,
           b.geometry_source, b.feature_version_at, b.area_sqm, ST_AsBinary(b.geometry) AS geometry_wkb
    FROM bdot_buildings b, (SELECT ST_GeomFromText(:wkt, 2180) AS geom) p
    WHERE b.data_release_id = :release_id
      AND b.existence_category = :in_operation
      AND ST_DWithin(b.geometry, p.geom, :radius)
    ORDER BY ST_Distance(b.geometry, p.geom), b.local_id
    LIMIT :limit
    """
)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class PostgisBdotIndex:
    """Port ``RoadNetworkIndex`` i ``BuildingIndex`` na jednej sesji SQLAlchemy (używanej sekwencyjnie)."""

    def __init__(self, session: Session, *, statement_timeout_ms: int) -> None:
        self._session = session
        self._timeout_ms = int(statement_timeout_ms)

    @contextmanager
    def _guarded(self, operation: str) -> Iterator[None]:
        """Limit czasu zapytania; po błędzie sesja jest wycofana, a przyczyna zamieniona na błąd indeksu."""
        try:
            self._session.execute(text(f"SET LOCAL statement_timeout = {self._timeout_ms}"))
            yield
        except DBAPIError as exc:
            self._session.rollback()
            code = getattr(getattr(exc, "orig", None), "pgcode", None)
            if code == _QUERY_CANCELED:
                logger.warning("bdot_query_timeout operation=%s timeout_ms=%d", operation, self._timeout_ms)
                raise BdotIndexTimeout(f"Zapytanie {operation} przekroczyło limit czasu.") from exc
            logger.warning("bdot_query_failed operation=%s error=%s", operation, type(exc.orig).__name__)
            raise BdotIndexError(f"Zapytanie {operation} nie powiodło się.") from exc
        except SQLAlchemyError as exc:
            self._session.rollback()
            logger.warning("bdot_query_failed operation=%s error=%s", operation, type(exc).__name__)
            raise BdotIndexError(f"Zapytanie {operation} nie powiodło się.") from exc
        else:
            self._session.execute(text("SET LOCAL statement_timeout = DEFAULT"))

    def release_for(self, parcel_wkt: str) -> BdotReleaseRef | None:
        with self._guarded("release_for"):
            row = self._session.execute(
                _RELEASE_FOR, {"source_id": BDOT10K_SOURCE_ID, "wkt": parcel_wkt}
            ).mappings().first()
        if row is None:
            return None
        return BdotReleaseRef(
            data_release_id=int(row["id"]),
            version_label=str(row["version_label"]),
            teryt_powiat=str(row["teryt_powiat"]),
            published_at=row["published_at"],
            package_sha256=row["package_sha256"],
            data_as_of=row["data_as_of"],
        )

    def _ensure_partition_not_empty(self, statement: Any, release: BdotReleaseRef, operation: str) -> None:
        """Wynik pusty jest wiarygodny tylko wtedy, gdy partycja wydania ma wiersze; inaczej to błąd indeksu."""
        with self._guarded(operation):
            empty = bool(self._session.execute(statement, {"release_id": release.data_release_id}).scalar_one())
        if empty:
            logger.warning("bdot_partition_empty operation=%s release_id=%d", operation, release.data_release_id)
            raise BdotIndexError(f"Partycja wydania {release.data_release_id} nie ma wierszy ({operation}).", REASON_EMPTY_PARTITION)

    def has_active_releases(self) -> bool:
        with self._guarded("has_active_releases"):
            return bool(self._session.execute(_HAS_RELEASES, {"source_id": BDOT10K_SOURCE_ID}).scalar_one())

    def coverage(self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float) -> CoverageCheck:
        with self._guarded("coverage"):
            row = self._session.execute(
                _COVERAGE,
                {"wkt": parcel_wkt, "release_id": release.data_release_id, "radius": float(radius_m)},
            ).mappings().one()
        return CoverageCheck(parcel_covered=bool(row["parcel_covered"]), search_area_covered=bool(row["area_covered"]))

    def nearest(
        self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float, limit: int
    ) -> list[RoadCandidate]:
        with self._guarded("roads_nearest"):
            rows = self._session.execute(
                _NEAREST,
                {
                    "wkt": parcel_wkt,
                    "release_id": release.data_release_id,
                    "radius": float(radius_m),
                    "limit": int(limit),
                    "in_operation": IN_OPERATION,
                },
            ).mappings().all()
        if not rows:
            self._ensure_partition_not_empty(_ROADS_PARTITION_EMPTY, release, "roads_partition")
        return [
            RoadCandidate(
                road_id=str(row["local_id"]),
                distance_m=float(row["distance_m"]),
                intersects=bool(row["intersects"]),
                touches=bool(row["touches"]),
                category=row["management_category"],
                road_class=row["road_class"],
                road_number=row["road_number"],
                street_name=row["street_name"],
                surface_material=row["surface_material"],
                surface_width_m=row["surface_width_m"],
                position=row["road_position"],
                road_wkt=row["road_wkt"],
                link_wkt=row["link_wkt"],
                feature_version=_iso(row["feature_version_at"]),
            )
            for row in rows
        ]

    def adjacency_counts(self, release: BdotReleaseRef, parcel_wkt: str) -> tuple[int, int]:
        with self._guarded("roads_adjacency"):
            row = self._session.execute(
                _ADJACENCY,
                {"wkt": parcel_wkt, "release_id": release.data_release_id, "in_operation": IN_OPERATION},
            ).mappings().one()
        return int(row["intersecting"]), int(row["touching"])

    def class_imported(self, release: BdotReleaseRef) -> bool:
        with self._guarded("powerlines_class"):
            value = self._session.execute(_POWERLINES_CLASS, {"release_id": release.data_release_id}).scalar_one_or_none()
        return bool(value)

    def cemetery_class_imported(self, release: BdotReleaseRef) -> bool:
        with self._guarded("cemeteries_class"):
            value = self._session.execute(_CEMETERIES_CLASS, {"release_id": release.data_release_id}).scalar_one_or_none()
        return bool(value)

    def cemeteries(self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float, limit: int) -> list[CemeteryFeature]:
        with self._guarded("cemeteries_nearest"):
            rows = self._session.execute(
                _CEMETERIES,
                {"wkt": parcel_wkt, "release_id": release.data_release_id, "radius": float(radius_m), "limit": int(limit)},
            ).mappings().all()
        if not rows:
            self._ensure_partition_not_empty(_CEMETERIES_PARTITION_EMPTY, release, "cemeteries_partition")
        return [
            CemeteryFeature(feature_id=str(row["local_id"]), kind=str(row["kind"]), geometry=shapely_wkb.loads(bytes(row["geometry_wkb"])))
            for row in rows
        ]

    def substation_class_imported(self, release: BdotReleaseRef) -> bool:
        with self._guarded("substations_class"):
            value = self._session.execute(_SUBSTATIONS_CLASS, {"release_id": release.data_release_id}).scalar_one_or_none()
        return bool(value)

    def substations(self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float, limit: int) -> list[SubstationCandidate]:
        with self._guarded("substations_nearest"):
            rows = self._session.execute(
                _SUBSTATIONS,
                {"wkt": parcel_wkt, "release_id": release.data_release_id, "radius": float(radius_m), "limit": int(limit)},
            ).mappings().all()
        if not rows:
            self._ensure_partition_not_empty(_SUBSTATIONS_PARTITION_EMPTY, release, "substations_partition")
        return [
            SubstationCandidate(
                feature_id=str(row["local_id"]),
                distance_m=float(row["distance_m"]),
                geometry_kind="area" if row["class_code"] == "OT_KUPG_A" else "point",
                intersects=bool(row["intersects"]),
            )
            for row in rows
        ]

    def lines(
        self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float, limit: int
    ) -> list[PowerLineCandidate]:
        with self._guarded("powerlines_nearest"):
            rows = self._session.execute(
                _POWERLINES,
                {
                    "wkt": parcel_wkt,
                    "release_id": release.data_release_id,
                    "radius": float(radius_m),
                    "limit": int(limit),
                    "in_operation": IN_OPERATION,
                },
            ).mappings().all()
        if not rows:
            self._ensure_partition_not_empty(_POWERLINES_PARTITION_EMPTY, release, "powerlines_partition")
        return [
            PowerLineCandidate(
                line_id=str(row["local_id"]),
                distance_m=float(row["distance_m"]),
                intersects=bool(row["intersects"]),
                touches=bool(row["touches"]),
                kind=str(row["kind"]),
                existence_category=row["existence_category"],
                line_wkt=row["line_wkt"],
                length_in_radius_m=float(row["length_m"]) if row["length_m"] is not None else None,
                feature_version=_iso(row["feature_version_at"]),
            )
            for row in rows
        ]

    def candidates(
        self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float, limit: int
    ) -> list[BuildingFootprint]:
        with self._guarded("buildings_candidates"):
            rows = self._session.execute(
                _BUILDINGS,
                {
                    "wkt": parcel_wkt,
                    "release_id": release.data_release_id,
                    "radius": float(radius_m),
                    "limit": int(limit),
                    "in_operation": IN_OPERATION,
                },
            ).mappings().all()
        if not rows:
            self._ensure_partition_not_empty(_BUILDINGS_PARTITION_EMPTY, release, "buildings_partition")
        return [
            BuildingFootprint(
                building_id=str(row["local_id"]),
                geometry=shapely_wkb.loads(bytes(row["geometry_wkb"])),
                area_sqm=float(row["area_sqm"]),
                general_function=row["general_function"],
                detailed_function=row["detailed_function"],
                predominant_function=row["predominant_function"],
                floors=row["floors"],
                geometry_source=row["geometry_source"],
                feature_version=row["feature_version_at"],
            )
            for row in rows
        ]
