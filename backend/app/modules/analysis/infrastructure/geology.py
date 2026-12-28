"""Adapter PIG-PIB (ArcGIS REST ``query``) — warunki budowlane (PmgiP300K), obiekty hydrogeologiczne (CBDH) i otwory (CBDG) (#320).

Kontrakt potwierdzony realnymi zapytaniami 2026-12-21 (``docs/data_sources/catalog.yaml``, ``pig_geology_rest``; fixtures w
``tests/fixtures/source_contracts/pig_geology/``). Wszystkie trzy usługi MapServer obsługują ``query`` z obwiednią w EPSG:2180
(JSON; punkty jako ``x``/``y``, poligony jako pierścienie ESRI). Filtr serwera to obwiednia działki powiększona o promień, a
przecięcie i odległość liczone są lokalnie. Odpowiedź z ``exceededTransferLimit`` uruchamia stronicowanie po ``OBJECTID``
(``arcgis_paging``; potwierdzone realnymi zapytaniami 2026-12-28). Gdy kompletu nie da się pobrać albo potwierdzić (limit stron,
rekordów, bajtów lub czasu, powtórzenie, luka, błąd na dalszej stronie), część kończy się błędem z przyczyną, nigdy „brakiem
obiektów” ani częściową listą. Części (warunki, obiekty hydro, otwory) są pobierane niezależnie; awaria jednej nie zeruje pozostałych.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from shapely import from_wkt
from shapely.geometry import Point

from app.core.data_sources import DataSourceEntry
from app.modules.analysis.application.geology import GeologyFetch, GeologyServiceError
from app.modules.analysis.domain.geology import (
    LAYER_BOREHOLES,
    LAYER_CONDITIONS,
    LAYER_HYDRO_OBJECTS,
    REASON_CONTRACT_MISMATCH,
    REASON_PAGING_INCONSISTENT,
    REASON_PAGING_LIMIT,
    REASON_SERVICE_ERROR,
    REASON_SERVICE_TIMEOUT,
    REASON_TRUNCATED,
    ROLE_BOREHOLES,
    ROLE_CONDITIONS,
    ROLE_HYDRO_OBJECTS,
    ConditionPolygon,
    GeologyObject,
)
from app.modules.analysis.infrastructure.additional.geology import rings_to_geometry
from app.modules.analysis.infrastructure.arcgis_paging import PagedResponse, PagingError, PagingLimits, query_all
from app.modules.imports.composition import OgcClient, OgcContractError, OgcError, OgcTransportError

_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")
_ROLES = (ROLE_CONDITIONS, ROLE_HYDRO_OBJECTS, ROLE_BOREHOLES)
# Pole identyfikatora, po którym wolno stronicować daną warstwę (``supportsPagination``/``supportsOrderBy`` w metadanych).
_ORDER_BY: dict[str, str | None] = dict.fromkeys(_ROLES, "OBJECTID")
_PAGING_REASONS = {
    "unsupported": REASON_TRUNCATED, "limit": REASON_PAGING_LIMIT,
    "inconsistent": REASON_PAGING_INCONSISTENT, "contract": REASON_CONTRACT_MISMATCH,
}

CONDITION_FIELDS = "SERIA,OBSZAR,WARUNKI,OPRACOWANIE,SKALA,NR_ARKUSZA,NAZWA_ARKUSZA,ROK,OBJECTID"
HYDRO_FIELDS = (
    "ID,NAZWA,GLEBOKOSC,RZEDNA,DATA_WYKONANIA,STRATYGRAFIA_NA_DNIE,TYP_OTWORU,PRZEZNACZENIE_OTWORU,"
    "SPOSOBY_POMIARU_WSPOLRZ,WERYFIKACJA_LOKALIZACJI,ZLIKWIDOWANY,OBJECTID"
)
BOREHOLE_FIELDS = "ID_CBDG,NAZWA,GLEBOKOSC,RZEDNA,STRAT,CEL_WIERC,ROK,PODS_LOKA,OBJECTID"


class GeologyRestSource:
    """Implementacja ``GeologyPort`` dla zasobów ``geology_conditions``, ``geology_cbdh`` i ``geology_cbdg`` katalogu źródeł."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient, limits: PagingLimits | None = None) -> None:
        by_role = {item.role: item.url.rstrip("/") for item in entry.resources}
        missing = [role for role in _ROLES if role not in by_role]
        if missing:
            raise ValueError(f"Katalog źródeł musi mieć zasoby {', '.join(_ROLES)}.")
        self._client = client
        self._limits = limits or PagingLimits()
        self._requests = 0
        self._urls = {role: by_role[role] for role in _ROLES}
        self.source_url: str = self._urls[ROLE_CONDITIONS]

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role in _ROLES]

    def _query(self, role: str, layer: int, envelope: str, fields: str) -> tuple[list[dict[str, Any]], str | None]:
        params = {
            "geometry": envelope, "geometryType": "esriGeometryEnvelope", "inSR": "2180", "outSR": "2180",
            "spatialRel": "esriSpatialRelIntersects", "outFields": fields, "returnGeometry": "true", "geometryPrecision": "2", "f": "json",
        }
        url = f"{self._urls[role]}/{layer}/query"

        def fetch(page_params: dict[str, str], timeout: float | None) -> PagedResponse:
            return self._request(role, url, page_params, timeout)

        try:
            return query_all(fetch, params, order_by=_ORDER_BY[role], limits=self._limits)
        except PagingError as exc:
            raise GeologyServiceError(_PAGING_REASONS[exc.kind], str(exc)) from exc

    def _request(self, role: str, url: str, params: dict[str, str], timeout: float | None) -> PagedResponse:
        self._requests += 1
        try:
            result = self._client.fetch_resource(url, params=params, operation=f"REST:query:{role}", total_timeout_seconds=timeout)
        except OgcContractError as exc:
            raise GeologyServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
        except OgcTransportError as exc:
            lowered = str(exc).casefold()
            raise GeologyServiceError(
                REASON_SERVICE_TIMEOUT if any(m in lowered for m in _TIMEOUT_MARKERS) else REASON_SERVICE_ERROR, str(exc)
            ) from exc
        except OgcError as exc:
            raise GeologyServiceError(REASON_SERVICE_ERROR, str(exc)) from exc
        try:
            payload = json.loads(result.content)
        except (ValueError, RecursionError) as exc:
            raise GeologyServiceError(REASON_CONTRACT_MISMATCH, "Odpowiedź REST nie jest JSON-em.") from exc
        listing = "returnIdsOnly" in params
        if not isinstance(payload, dict) or "error" in payload or not (listing or isinstance(payload.get("features"), list)):
            raise GeologyServiceError(REASON_CONTRACT_MISMATCH, "Odpowiedź REST nie ma listy cech albo zawiera błąd usługi.")
        return PagedResponse(payload, result.source.content_hash, len(result.content))

    # --- warunki budowlane (poligony) --------------------------------------------------------------------------------

    @staticmethod
    def _condition(feature: Any) -> ConditionPolygon:
        attrs = feature.get("attributes") if isinstance(feature, dict) else None
        rings = (feature.get("geometry") or {}).get("rings") if isinstance(feature, dict) else None
        if not isinstance(attrs, dict) or not {"OBSZAR", "WARUNKI", "OBJECTID"} <= attrs.keys() or not isinstance(rings, list):
            raise GeologyServiceError(REASON_CONTRACT_MISMATCH, "Wydzielenie warunków bez atrybutów albo geometrii poligonowej.")
        year = _text(attrs.get("ROK"))
        return ConditionPolygon(
            feature_id=str(attrs["OBJECTID"]), series=_text(attrs.get("SERIA")), area_description=_text(attrs.get("OBSZAR")),
            conditions=_text(attrs.get("WARUNKI")), study=_text(attrs.get("OPRACOWANIE")), scale=_text(attrs.get("SKALA")),
            sheet_number=_text(attrs.get("NR_ARKUSZA")), sheet_name=_text(attrs.get("NAZWA_ARKUSZA")),
            year=int(year) if year and year.isdigit() else None, geometry=rings_to_geometry(rings),
        )

    # --- obiekty punktowe -----------------------------------------------------------------------------------------------

    @staticmethod
    def _point(feature: Any) -> tuple[dict[str, Any], Point]:
        attrs = feature.get("attributes") if isinstance(feature, dict) else None
        geometry = feature.get("geometry") if isinstance(feature, dict) else None
        if not isinstance(attrs, dict) or not isinstance(geometry, dict):
            raise GeologyServiceError(REASON_CONTRACT_MISMATCH, "Obiekt punktowy bez atrybutów albo geometrii.")
        x, y = geometry.get("x"), geometry.get("y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)) or isinstance(x, bool) or isinstance(y, bool):
            raise GeologyServiceError(REASON_CONTRACT_MISMATCH, "Geometria obiektu nie jest punktem x/y.")
        return attrs, Point(float(x), float(y))

    @classmethod
    def _hydro(cls, feature: Any) -> GeologyObject:
        attrs, point = cls._point(feature)
        if not {"ID", "NAZWA", "GLEBOKOSC", "ZLIKWIDOWANY"} <= attrs.keys():
            raise GeologyServiceError(REASON_CONTRACT_MISMATCH, "Obiekt CBDH bez wymaganych atrybutów.")
        liquidated = _text(attrs.get("ZLIKWIDOWANY"))
        return GeologyObject(
            kind="hydro_object", object_id=_ident(attrs["ID"]), name=_text(attrs.get("NAZWA")), depth_m=_number(attrs.get("GLEBOKOSC")),
            elevation_m=_number(attrs.get("RZEDNA")), purpose=_text(attrs.get("PRZEZNACZENIE_OTWORU")),
            object_type=_text(attrs.get("TYP_OTWORU")), stratigraphy=_text(attrs.get("STRATYGRAFIA_NA_DNIE")),
            year=_text(attrs.get("DATA_WYKONANIA")), location_basis=_text(attrs.get("SPOSOBY_POMIARU_WSPOLRZ")),
            location_verification=_text(attrs.get("WERYFIKACJA_LOKALIZACJI")),
            liquidated=(liquidated.casefold() == "tak") if liquidated else None, geometry=point,
        )

    @classmethod
    def _borehole(cls, feature: Any) -> GeologyObject:
        attrs, point = cls._point(feature)
        if not {"ID_CBDG", "NAZWA", "GLEBOKOSC"} <= attrs.keys():
            raise GeologyServiceError(REASON_CONTRACT_MISMATCH, "Otwór CBDG bez wymaganych atrybutów.")
        return GeologyObject(
            kind="borehole", object_id=_ident(attrs["ID_CBDG"]), name=_text(attrs.get("NAZWA")), depth_m=_number(attrs.get("GLEBOKOSC")),
            elevation_m=_number(attrs.get("RZEDNA")), purpose=_text(attrs.get("CEL_WIERC")), object_type=None,
            stratigraphy=_text(attrs.get("STRAT")), year=_text(attrs.get("ROK")), location_basis=_text(attrs.get("PODS_LOKA")),
            location_verification=None, liquidated=None, geometry=point,
        )

    # --- całość -----------------------------------------------------------------------------------------------------------

    def fetch(self, parcel_wkt: str, radius_m: float) -> GeologyFetch:
        parcel = from_wkt(parcel_wkt)
        parcel_envelope = ",".join(f"{v:.2f}" for v in parcel.bounds)
        min_e, min_n, max_e, max_n = parcel.bounds
        # Obwiednia działki powiększona o promień (nie bounds bufora: koło przybliżone odcinkami mogłoby zgubić obiekt przy skraju).
        window_envelope = ",".join(f"{v:.2f}" for v in (min_e - radius_m, min_n - radius_m, max_e + radius_m, max_n + radius_m))
        hashes: list[str] = []
        self._requests = 0

        def part(role: str, layer: int, envelope: str, fields: str, build: Any) -> tuple[tuple[Any, ...] | None, str | None]:
            try:
                features, digest = self._query(role, layer, envelope, fields)
                built = tuple(build(feature) for feature in features)
            except GeologyServiceError as exc:
                return None, exc.reason_code
            if digest:
                hashes.append(digest)
            return built, None

        conditions, conditions_error = part(ROLE_CONDITIONS, LAYER_CONDITIONS, parcel_envelope, CONDITION_FIELDS, self._condition)
        hydro, hydro_error = part(ROLE_HYDRO_OBJECTS, LAYER_HYDRO_OBJECTS, window_envelope, HYDRO_FIELDS, self._hydro)
        holes, holes_error = part(ROLE_BOREHOLES, LAYER_BOREHOLES, window_envelope, BOREHOLE_FIELDS, self._borehole)
        # Obiekty to jedna część wyniku: gdy któraś z dwóch warstw punktowych zawiodła, wynik byłby niepełny.
        objects: tuple[GeologyObject, ...] | None = None
        objects_error = hydro_error or holes_error
        if objects_error is None and hydro is not None and holes is not None:
            objects = (*hydro, *holes)
        return GeologyFetch(
            conditions=conditions, conditions_error=conditions_error, objects=objects, objects_error=objects_error,
            fetched_at=datetime.now(timezone.utc), source_url=self._urls[ROLE_CONDITIONS],
            artifact_sha256=hashlib.sha256("|".join(sorted(hashes)).encode()).hexdigest() if hashes else None,
            request_count=self._requests,
        )


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).replace("\xa0", " ").split())
    return text or None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if number == number and abs(number) != float("inf") else None


def _ident(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)
