"""PostGIS: rzeczywiste przecięcia klas PT, pierścień 200 m i najbliższy las."""

from shapely import from_wkb
from shapely.ops import unary_union
from sqlalchemy import text

from app.modules.analysis.application.bdot_ports import BdotIndexError
from app.modules.analysis.domain.landcover import CoverMeasurement, ForestMeasurement
from app.modules.analysis.infrastructure.bdot_repository import PostgisBdotIndex

_COVER = text(
    """
                WITH p AS (SELECT ST_GeomFromText(:wkt,2180) geom),
                zones AS (SELECT 'parcel' zone, geom FROM p UNION ALL
                    SELECT 'surroundings', ST_Difference(ST_Buffer(geom,:radius,'quad_segs=16'),geom) FROM p),
                clipped AS (SELECT z.zone, z.geom zone_geom, c.class_code,
                    ST_Intersection(c.geometry,z.geom) geom
                    FROM zones z JOIN bdot_landcover c ON c.data_release_id=:release AND ST_Intersects(c.geometry,z.geom)),
                merged AS (SELECT zone,class_code,ST_Area(zone_geom) zone_area,
                    ST_UnaryUnion(ST_Collect(geom)) geom FROM clipped GROUP BY zone,class_code,zone_geom)
                SELECT zone,class_code,zone_area,ST_Area(geom) area,ST_AsBinary(geom) wkb
                FROM merged WHERE ST_Area(geom)>0 ORDER BY zone,class_code
                """
)
_PARTITION_EMPTY = text(
    """
    SELECT COALESCE((SELECT (class_stats->'land_cover'->>'imported')::int FROM bdot_releases
                     WHERE data_release_id = :release_id), 0) > 0
           AND NOT EXISTS (SELECT 1 FROM bdot_landcover WHERE data_release_id = :release_id)
    """
)
# Przy kilku wydaniach każde wnosi obiekty tylko poza zasięgiem wydań wcześniejszych: zasięgi sąsiadów nakładają się o
# kilka metrów, a dwa opisy tego samego paska dałyby udziały ponad 100%. ``gap_sqm`` to szczelina styku (nikt jej nie
# opisuje). Dla jednego wydania działa niezmienione zapytanie poniżej.
_COVER_UNION = text(
    """
    WITH p AS (SELECT ST_GeomFromText(:wkt,2180) geom),
    zones AS (SELECT 'parcel' zone, geom FROM p UNION ALL
        SELECT 'surroundings', ST_Difference(ST_Buffer(geom,:radius,'quad_segs=16'),geom) FROM p),
    win AS (SELECT ST_Expand(ST_Envelope(ST_Buffer(geom,:radius)),10) box FROM p),
    ext AS MATERIALIZED (
        SELECT o.id, o.ord, ST_CollectionExtract(ST_Intersection(br.extent, win.box),3) geom
        FROM unnest(CAST(:release_ids AS bigint[])) WITH ORDINALITY o(id,ord)
        JOIN bdot_releases br ON br.data_release_id=o.id CROSS JOIN win),
    earlier AS MATERIALIZED (
        SELECT e.id, (SELECT ST_Union(f.geom) FROM ext f WHERE f.ord<e.ord) geom FROM ext e),
    clipped AS (SELECT z.zone, z.geom zone_geom, c.class_code,
        ST_CollectionExtract(ST_Intersection(
            CASE WHEN e.geom IS NULL OR NOT ST_Intersects(c.geometry,e.geom) THEN c.geometry
                 ELSE ST_Difference(c.geometry,e.geom) END, z.geom),3) geom
        FROM zones z
        JOIN bdot_landcover c ON c.data_release_id=ANY(:release_ids) AND ST_Intersects(c.geometry,z.geom)
        JOIN earlier e ON e.id=c.data_release_id),
    merged AS (SELECT zone,class_code,zone_geom,ST_UnaryUnion(ST_Collect(geom)) geom
        FROM clipped GROUP BY zone,class_code,zone_geom)
    SELECT zone,class_code,ST_Area(zone_geom) zone_area,ST_Area(geom) area,ST_AsBinary(geom) wkb,
        ST_Area(ST_Difference(zone_geom,(SELECT ST_Union(geom) FROM ext))) gap_sqm
    FROM merged WHERE ST_Area(geom)>0 ORDER BY zone,class_code
    """
)


class PostgisLandCoverIndex(PostgisBdotIndex):
    def land_cover_ready(self, release):
        with self._guarded("land_cover_ready"):
            return (
                self._session.execute(
                    text("""SELECT class_stats->'land_cover'->>'complete' = 'true'
                FROM bdot_releases WHERE data_release_id=:release"""),
                    {"release": release.data_release_id},
                ).scalar_one()
                is True
            )

    def cover(self, releases, parcel_wkt, radius_m, limit):
        release_ids = [item.data_release_id for item in releases]
        params = {"release_ids": release_ids, "wkt": parcel_wkt, "radius": radius_m}
        if len(releases) > 1:
            for release in releases:
                self._ensure_partition_not_empty(_PARTITION_EMPTY, release, "land_cover_partition")
        with self._guarded("land_cover"):
            count = self._session.execute(
                text("""SELECT count(*) FROM bdot_landcover
                WHERE data_release_id=ANY(:release_ids) AND ST_DWithin(geometry, ST_GeomFromText(:wkt,2180), :radius)"""),
                params,
            ).scalar_one()
        if count > limit:
            raise BdotIndexError("Przekroczono limit obiektów pokrycia.", "TOO_MANY_CANDIDATES")
        with self._guarded("land_cover_intersections"):
            statement = _COVER_UNION if len(releases) > 1 else _COVER
            single = {"release": release_ids[0], "wkt": parcel_wkt, "radius": radius_m}
            rows = self._session.execute(statement, params if len(releases) > 1 else single).mappings().all()
        return [
            CoverMeasurement(
                r["zone"], r["class_code"], float(r["area"]), float(r["zone_area"]), bytes(r["wkb"]),
                float(r.get("gap_sqm") or 0.0),
            )
            for r in rows
        ]

    def forest(self, releases, parcel_wkt, radius_m):
        found = []
        for release in releases:
            params = {"release": release.data_release_id, "wkt": parcel_wkt, "radius": radius_m}
            with self._guarded("forest"):
                row = (
                    self._session.execute(
                        text("""
                SELECT local_id,ST_Distance(geometry,ST_GeomFromText(:wkt,2180)) distance,
                    ST_AsBinary(ST_Intersection(geometry,ST_Buffer(ST_GeomFromText(:wkt,2180),:radius,'quad_segs=16'))) wkb
                FROM bdot_landcover WHERE data_release_id=:release AND class_code='OT_PTLZ_A' AND kind='las'
                    AND ST_DWithin(geometry,ST_GeomFromText(:wkt,2180),:radius)
                ORDER BY geometry <-> ST_GeomFromText(:wkt,2180),local_id LIMIT 1
            """),
                        params,
                    )
                    .mappings()
                    .first()
                )
            if row is not None:
                found.append(row)
            elif len(releases) > 1:
                self._ensure_partition_not_empty(_PARTITION_EMPTY, release, "forest_partition")
        if not found:
            return None
        row = min(found, key=lambda item: (float(item["distance"]), item["local_id"]))
        parts = [bytes(item["wkb"]) for item in found if item["local_id"] == row["local_id"]]
        nearest_wkb = parts[0] if len(set(parts)) == 1 else unary_union([from_wkb(part) for part in parts]).wkb
        with self._guarded("forest"):
            buffers = (
                self._session.execute(
                    text("""
                WITH p AS (SELECT ST_GeomFromText(:wkt,2180) geom), forests AS (
                    SELECT COALESCE(ST_UnaryUnion(ST_Collect(geometry)),
                        ST_GeomFromText('MULTIPOLYGON EMPTY',2180)) geom FROM bdot_landcover,p
                    WHERE data_release_id=ANY(:release_ids) AND class_code='OT_PTLZ_A' AND kind='las'
                        AND ST_DWithin(geometry,p.geom,16)), clipped AS (
                    SELECT r,ST_Intersection(p.geom,ST_Buffer(f.geom,r,'quad_segs=16')) geom
                    FROM p,forests f,unnest(ARRAY[8,12,16]) r)
                SELECT r,ST_Area(geom) area,ST_AsBinary(geom) wkb FROM clipped ORDER BY r
            """),
                    {"release_ids": [item.data_release_id for item in releases], "wkt": parcel_wkt},
                )
                .mappings()
                .all()
            )
        return ForestMeasurement(
            row["local_id"],
            float(row["distance"]),
            nearest_wkb,
            tuple((r["r"], float(r["area"]), bytes(r["wkb"]) if r["wkb"] else b"") for r in buffers),
        )
