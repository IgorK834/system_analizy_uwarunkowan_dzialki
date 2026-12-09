"""Adapter atlasu geologiczno-inżynierskiego PIG-PIB (ArcGIS REST ``query``) — geologia działki w zasięgu atlasów miejskich (BK-805).

Kontrakt potwierdzony realnymi zapytaniami 2026-11-05 (``docs/data_sources/additional_constraints.md``): usługa
``geoinz/geoinz_wfs/MapServer`` obsługuje ``query`` z geometrią poligonową w EPSG:2180 (JSON, ``rings``). Zasięg atlasu wyznacza warstwa
„Obszar atlasu” — poza nim wynik to ``no_coverage``, nigdy „brak warunków”. Do wyniku trafiają wyłącznie atrybuty z listy dozwolonej
(``ATLAS_LAYERS``). Filtr serwera to obwiednia działki (długi adres GET z wielokątem kończy się HTTP 404), a przecięcie liczone jest lokalnie.
Pierścienie ESRI: zewnętrzne zgodnie z ruchem wskazówek zegara, otwory — przeciwnie.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from shapely import from_wkt
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.core.data_sources import DataSourceEntry
from app.modules.analysis.application.additional import AdditionalServiceError, GeologyHit, OverlayFetch
from app.modules.analysis.domain.additional import (
    ATLAS_COVERAGE_LAYER,
    ATLAS_LAYERS,
    REASON_CONTRACT_MISMATCH,
    REASON_SERVICE_ERROR,
    REASON_SERVICE_TIMEOUT,
    AtlasLayer,
)
from app.modules.imports.composition import OgcClient, OgcContractError, OgcError, OgcTransportError

RESOURCE_ROLE = "atlas_rest"
_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")
COVERAGE_FULL_PCT = 99.5


def _signed_area(ring: list[list[float]]) -> float:
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])) / 2.0


def rings_to_geometry(rings: list[list[list[float]]]) -> BaseGeometry:
    """Geometria z pierścieni ESRI: zgodne z ruchem wskazówek zegara (pole ujemne) to zewnętrzne, pozostałe to otwory."""
    outers: list[Polygon] = []
    holes: list[Polygon] = []
    for ring in rings:
        pts = [(float(p[0]), float(p[1])) for p in ring[:-1] if len(p) >= 2] if ring and ring[0] == ring[-1] else [(float(p[0]), float(p[1])) for p in ring]
        if len(pts) < 3:
            continue
        polygon = Polygon(pts)
        if not polygon.is_valid:
            polygon = polygon.buffer(0)
        (outers if _signed_area([list(p) for p in pts]) < 0 else holes).append(polygon)
    if not outers:
        return Polygon()
    shape = unary_union(outers)
    return shape.difference(unary_union(holes)) if holes else shape


class AtlasRestSource:
    """Implementacja ``OverlayPort`` dla zasobu ``atlas_rest`` katalogu źródeł (adres bazowy ``…/MapServer``)."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient) -> None:
        resources = [item for item in entry.resources if item.role == RESOURCE_ROLE]
        if len(resources) != 1:
            raise ValueError("Katalog źródeł musi mieć dokładnie jeden zasób atlas_rest.")
        self._client = client
        self._base = resources[0].url.rstrip("/")
        self.source_url: str = self._base

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role == RESOURCE_ROLE]

    def _query(self, layer_id: int, parcel: BaseGeometry, fields: tuple[str, ...]) -> tuple[list[dict], str | None]:
        """Zapytanie ``query`` o cechy w OBWIEDNI działki; dokładne przecięcie liczone jest lokalnie z zwróconych geometrii.

        Rzeczywisty wielokąt działki (dziesiątki wierzchołków) wydłuża adres GET do ok. 2,3 KB i serwer PIG-PIB odpowiada HTTP 404 (zmierzone
        2026-11-05 na działce z ULDK), dlatego filtr serwera jest prostokątem, a wynik jest zawężany po stronie klienta.
        """
        min_e, min_n, max_e, max_n = parcel.bounds
        params = {
            "geometry": f"{min_e:.2f},{min_n:.2f},{max_e:.2f},{max_n:.2f}",
            "geometryType": "esriGeometryEnvelope", "inSR": "2180", "outSR": "2180", "spatialRel": "esriSpatialRelIntersects",
            "outFields": ",".join(fields) if fields else "OBJECTID", "returnGeometry": "true", "geometryPrecision": "2", "f": "json",
        }
        try:
            result = self._client.fetch_resource(f"{self._base}/{layer_id}/query", params=params, operation=f"REST:query:{layer_id}")
        except OgcContractError as exc:
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
        except OgcTransportError as exc:
            lowered = str(exc).casefold()
            raise AdditionalServiceError(REASON_SERVICE_TIMEOUT if any(m in lowered for m in _TIMEOUT_MARKERS) else REASON_SERVICE_ERROR, str(exc)) from exc
        except OgcError as exc:
            raise AdditionalServiceError(REASON_SERVICE_ERROR, str(exc)) from exc
        try:
            payload = json.loads(result.content)
        except (ValueError, RecursionError) as exc:
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Odpowiedź REST nie jest JSON-em.") from exc
        if not isinstance(payload, dict) or "error" in payload or not isinstance(payload.get("features"), list):
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Odpowiedź REST nie ma listy cech albo zawiera błąd.")
        if payload.get("exceededTransferLimit"):
            raise AdditionalServiceError(REASON_SERVICE_ERROR, "Odpowiedź REST przekroczyła limit rekordów — wynik byłby niepełny.")
        return payload["features"], result.source.content_hash

    def intersections(self, parcel_wkt: str) -> OverlayFetch:
        parcel = from_wkt(parcel_wkt)
        if parcel.is_empty or parcel.area <= 0:
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Pusta geometria działki.")
        area = float(parcel.area)
        hashes: list[str] = []
        coverage_features, digest = self._query(ATLAS_COVERAGE_LAYER, parcel, ("ATLAS", "NAZWA_ATLASU"))
        if digest:
            hashes.append(digest)
        covered = unary_union([rings_to_geometry(f.get("geometry", {}).get("rings", [])) for f in coverage_features]) if coverage_features else Polygon()
        coverage_pct = min(100.0, float(parcel.intersection(covered).area) / area * 100.0) if not covered.is_empty else 0.0
        checked: list[str] = ["Obszar atlasu"]
        if coverage_pct <= 0:
            return OverlayFetch((), tuple(checked), (), datetime.now(timezone.utc), self._base, _digest(hashes), 1, covered=False, coverage_share_pct=0.0)
        hits: list[GeologyHit] = []
        failed: list[tuple[str, str]] = []
        for layer in ATLAS_LAYERS:
            try:
                features, digest = self._query(layer.layer_id, parcel, tuple(name for name, _ in layer.fields))
            except AdditionalServiceError as exc:
                failed.append((layer.label, exc.reason_code))
                continue
            checked.append(layer.label)
            if digest:
                hashes.append(digest)
            for feature in features:
                hit = self._hit(layer, feature, parcel, area)
                if hit is not None:
                    hits.append(hit)
        return OverlayFetch(
            hits=tuple(hits), layers_checked=tuple(checked), layers_failed=tuple(failed), fetched_at=datetime.now(timezone.utc),
            source_url=self._base, artifact_sha256=_digest(hashes), request_count=len(checked) + len(failed), covered=True,
            coverage_share_pct=coverage_pct,
        )

    @staticmethod
    def _hit(layer: AtlasLayer, feature: dict, parcel: BaseGeometry, area: float) -> GeologyHit | None:
        geometry = rings_to_geometry(feature.get("geometry", {}).get("rings", []))
        if geometry.is_empty:
            return None
        overlap = float(parcel.intersection(geometry).area)
        if overlap <= 0:
            return None
        attrs = feature.get("attributes", {}) or {}
        values = tuple((label, _clean(attrs.get(name))) for name, label in layer.fields)
        atlas = next((str(v) for label, v in values if label == "atlas" and v), None)
        return GeologyHit(layer.key, layer.label, atlas, values, overlap, min(100.0, overlap / area * 100.0))


def _clean(value: object) -> str | float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = " ".join(str(value).split())
    return text or None


def _digest(hashes: list[str]) -> str | None:
    return hashlib.sha256("|".join(sorted(hashes)).encode()).hexdigest() if hashes else None
