"""Adapter SOPO10k PIG-PIB (ArcGIS REST ``identify`` + warstwa stanu prac) — osuwiska i tereny zagrożone (#315, AU-209).

Kontrakt potwierdzony realnymi zapytaniami 2026-12-20 (``docs/data_sources/catalog.yaml``, ``sopo_rest``; fixtures w
``tests/fixtures/source_contracts/sopo/``). Operacja ``query`` usługi ``sopo_obszary`` jest wyłączona (HTTP 400), więc jedynym
kanałem wektorowym jest ``identify`` z obwiednią w EPSG:2180 (``tolerance=0``, ``returnGeometry=true``). Odpowiedź jest obcinana do
1000 obiektów na warstwę i niesie wtedy ``exceededTransferLimit`` — to wynik niepełny, nigdy „brak osuwisk”. Stronicowania
(``arcgis_paging``) tu nie ma: ``identify`` nie przyjmuje przesunięcia, a ``query`` tej usługi jest wyłączone. Zasięg opracowania
wyznacza warstwa ``sopo_stan`` (``query`` działa). Atrybuty ``identify`` są sformatowanymi tekstami (aliasy pól).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from shapely import from_wkt
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.core.data_sources import DataSourceEntry
from app.modules.analysis.application.landslides import SopoFetch, SopoServiceError
from app.modules.analysis.domain.landslides import (
    ACTIVITY_BY_LABEL,
    LAYER_ACTIVITY_ZONES,
    LAYER_THREATENED_AREAS,
    REASON_CONTRACT_MISMATCH,
    REASON_SERVICE_ERROR,
    REASON_SERVICE_TIMEOUT,
    REASON_TRUNCATED,
    ROLE_IDENTIFY,
    ROLE_STAN,
    SopoCommune,
    SopoFeature,
)
from app.modules.analysis.infrastructure.additional.geology import rings_to_geometry
from app.modules.imports.composition import OgcClient, OgcContractError, OgcError, OgcTransportError

_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")
# Skala, przy której warstwy 12/13 są widoczne dla ``identify`` (zakres 4 900–100 100); piksele wynikają z rozmiaru obwiedni.
_TARGET_SCALE = 25_000.0
_DPI = 96.0
_STAN_GENERALIZATION_M = 10


class SopoArcGisSource:
    """Implementacja ``SopoPort`` dla zasobów ``sopo_identify`` i ``sopo_stan`` katalogu źródeł."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient) -> None:
        by_role = {item.role: item.url.rstrip("/") for item in entry.resources}
        if ROLE_IDENTIFY not in by_role or ROLE_STAN not in by_role:
            raise ValueError("Katalog źródeł musi mieć zasoby sopo_identify i sopo_stan.")
        self._client = client
        self._identify = by_role[ROLE_IDENTIFY]
        self._stan = by_role[ROLE_STAN]
        self.source_url: str = self._identify

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role in (ROLE_IDENTIFY, ROLE_STAN)]

    # --- transport -----------------------------------------------------------------------------------------------

    def _get_json(self, url: str, params: dict[str, str], operation: str) -> tuple[dict[str, Any], str | None]:
        try:
            result = self._client.fetch_resource(url, params=params, operation=operation)
        except OgcContractError as exc:
            raise SopoServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
        except OgcTransportError as exc:
            lowered = str(exc).casefold()
            raise SopoServiceError(
                REASON_SERVICE_TIMEOUT if any(m in lowered for m in _TIMEOUT_MARKERS) else REASON_SERVICE_ERROR, str(exc)
            ) from exc
        except OgcError as exc:
            raise SopoServiceError(REASON_SERVICE_ERROR, str(exc)) from exc
        try:
            payload = json.loads(result.content)
        except (ValueError, RecursionError) as exc:
            raise SopoServiceError(REASON_CONTRACT_MISMATCH, "Odpowiedź REST nie jest JSON-em.") from exc
        if not isinstance(payload, dict) or "error" in payload:
            raise SopoServiceError(REASON_CONTRACT_MISMATCH, "Odpowiedź REST nie jest obiektem albo zawiera błąd usługi.")
        if payload.get("exceededTransferLimit"):
            raise SopoServiceError(REASON_TRUNCATED, "Odpowiedź REST przekroczyła limit rekordów — wynik byłby niepełny.")
        return payload, result.source.content_hash

    # --- warstwa stanu prac (zasięg) -------------------------------------------------------------------------------

    def _communes(self, envelope: str) -> tuple[tuple[SopoCommune, ...], BaseGeometry, str | None]:
        params = {
            "geometry": envelope, "geometryType": "esriGeometryEnvelope", "inSR": "2180", "outSR": "2180",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "TERYT,GMINA,POWIAT,WOJEWODZTWO,ROK_ZAKONCZENIA,AKTUALNOSC_TERENOWA",
            "returnGeometry": "true", "maxAllowableOffset": str(_STAN_GENERALIZATION_M), "f": "json",
        }
        payload, digest = self._get_json(f"{self._stan}/0/query", params, "REST:query:sopo_stan")
        features = payload.get("features")
        if not isinstance(features, list):
            raise SopoServiceError(REASON_CONTRACT_MISMATCH, "Warstwa stanu prac nie ma listy cech.")
        communes: list[SopoCommune] = []
        geoms: list[BaseGeometry] = []
        for feature in features:
            attrs = feature.get("attributes") if isinstance(feature, dict) else None
            rings = (feature.get("geometry") or {}).get("rings") if isinstance(feature, dict) else None
            if not isinstance(attrs, dict) or "TERYT" not in attrs or not isinstance(rings, list):
                raise SopoServiceError(REASON_CONTRACT_MISMATCH, "Cecha stanu prac bez TERYT albo geometrii.")
            year = str(attrs.get("ROK_ZAKONCZENIA") or "").strip()
            communes.append(
                SopoCommune(
                    teryt=str(attrs["TERYT"]), name=_text(attrs.get("GMINA")), county=_text(attrs.get("POWIAT")),
                    voivodeship=_text(attrs.get("WOJEWODZTWO")), completion_year=int(year) if year.isdigit() else None,
                    field_currency=_text(attrs.get("AKTUALNOSC_TERENOWA")),
                )
            )
            geoms.append(rings_to_geometry(rings))
        coverage = unary_union(geoms) if geoms else from_wkt("POLYGON EMPTY")
        return tuple(communes), coverage, digest

    # --- identify ---------------------------------------------------------------------------------------------------

    def _identify_layer(self, layer: int, bounds: tuple[float, float, float, float]) -> tuple[list[dict[str, Any]], str | None]:
        min_e, min_n, max_e, max_n = bounds
        width_px = int(min(4000, max(100, (max_e - min_e) * _DPI / (0.0254 * _TARGET_SCALE))))
        height_px = int(min(4000, max(100, (max_n - min_n) * _DPI / (0.0254 * _TARGET_SCALE))))
        envelope = {"xmin": min_e, "ymin": min_n, "xmax": max_e, "ymax": max_n, "spatialReference": {"wkid": 2180}}
        params = {
            "geometry": json.dumps(envelope, separators=(",", ":")), "geometryType": "esriGeometryEnvelope", "sr": "2180",
            "layers": f"all:{layer}", "tolerance": "0",
            "mapExtent": f"{min_e:.2f},{min_n:.2f},{max_e:.2f},{max_n:.2f}", "imageDisplay": f"{width_px},{height_px},96",
            "returnGeometry": "true", "f": "json",
        }
        payload, digest = self._get_json(f"{self._identify}/identify", params, f"REST:identify:{layer}")
        results = payload.get("results")
        if not isinstance(results, list):
            raise SopoServiceError(REASON_CONTRACT_MISMATCH, "identify nie zwrócił listy results.")
        return results, digest

    @staticmethod
    def _feature(layer: int, item: Any) -> SopoFeature | None:
        if not isinstance(item, dict) or item.get("layerId") != layer:
            raise SopoServiceError(REASON_CONTRACT_MISMATCH, "Wynik identify z nieoczekiwanej warstwy.")
        attrs = item.get("attributes")
        rings = (item.get("geometry") or {}).get("rings")
        if not isinstance(attrs, dict) or "ID" not in attrs or not isinstance(rings, list):
            raise SopoServiceError(REASON_CONTRACT_MISMATCH, "Wynik identify bez ID albo geometrii poligonowej.")
        geometry = rings_to_geometry(rings)
        if geometry.is_empty:
            return None
        if layer == LAYER_ACTIVITY_ZONES:
            label = _text(attrs.get("Stopień aktywności"))
            activity = ACTIVITY_BY_LABEL.get((label or "").casefold())
            if activity is None or "Numer osuwiska" not in attrs:
                raise SopoServiceError(REASON_CONTRACT_MISMATCH, "Nieznana klasa aktywności albo brak numeru osuwiska.")
            return SopoFeature("activity_zone", str(attrs["ID"]), _text(attrs.get("Numer osuwiska")), activity, geometry)
        if "Numer identyfikacyjny" not in attrs:
            raise SopoServiceError(REASON_CONTRACT_MISMATCH, "Teren zagrożony bez numeru identyfikacyjnego.")
        return SopoFeature("threatened_area", str(attrs["ID"]), _text(attrs.get("Numer identyfikacyjny")), None, geometry)

    def fetch(self, parcel_wkt: str, radius_m: float) -> SopoFetch:
        parcel = from_wkt(parcel_wkt)
        window = parcel.buffer(radius_m)
        bounds = window.bounds
        envelope = ",".join(f"{v:.2f}" for v in bounds)
        hashes: list[str] = []
        communes, coverage, digest = self._communes(envelope)
        if digest:
            hashes.append(digest)
        features: list[SopoFeature] = []
        seen: set[tuple[str, str]] = set()
        requests = 1
        for layer in (LAYER_ACTIVITY_ZONES, LAYER_THREATENED_AREAS):
            results, digest = self._identify_layer(layer, bounds)
            requests += 1
            if digest:
                hashes.append(digest)
            for item in results:
                feature = self._feature(layer, item)
                if feature is None or (feature.kind, feature.feature_id) in seen:
                    continue
                seen.add((feature.kind, feature.feature_id))
                features.append(feature)
        return SopoFetch(
            features=tuple(features), communes=communes, coverage=coverage, fetched_at=datetime.now(timezone.utc),
            source_url=self._identify, artifact_sha256=hashlib.sha256("|".join(sorted(hashes)).encode()).hexdigest() if hashes else None,
            request_count=requests,
        )


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None
