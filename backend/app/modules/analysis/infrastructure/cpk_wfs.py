"""Adapter usługi WFS „Port Polska (CPK)” Głównego Urzędu Geodezji i Kartografii (#322, AU-216).

Kontrakt potwierdzony realnymi zapytaniami 2026-12-22 (``docs/data_sources/catalog.yaml``, ``cpk_wfs``; fixtures w
``tests/fixtures/source_contracts/cpk_wfs/``): WFS 2.0.0 (MapServer), cztery warstwy poligonowe w przestrzeni ``ms:``, EPSG:2180 z osiami
(northing, easting) także w ``bbox``; geometria w polu ``msGeometry`` (``gml:Polygon`` albo ``gml:MultiSurface``); obiekty nie mają
stabilnego identyfikatora, więc identyfikator wyprowadzamy z warstwy i skrótu geometrii. Pusty wynik to poprawna kolekcja z
``numberMatched=0``; nieznana warstwa albo błąd serwera to ``ows:ExceptionReport`` (HTTP 200). Warstwy są pobierane niezależnie —
awaria jednej nie zeruje pozostałych i nigdy nie jest „brakiem obszaru”.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from shapely import from_wkt
from shapely.geometry.base import BaseGeometry

from app.core.data_sources import DataSourceEntry
from app.core.ru_contracts import RuContractError, parse_xml_root
from app.modules.analysis.application.special_zones import CpkFetch, SpecialZonesServiceError
from app.modules.analysis.domain.special_zones import (
    CPK_LAYER_KINDS,
    REASON_CPK_CONTRACT_MISMATCH,
    REASON_CPK_SERVICE_ERROR,
    REASON_CPK_SERVICE_TIMEOUT,
    REASON_CPK_TRUNCATED,
    CpkFeature,
)
from app.modules.analysis.infrastructure.gml_geometry import parse_geometry
from app.modules.imports.composition import OgcClient, OgcContractError, OgcError, OgcLimitError, OgcTransportError

RESOURCE_ROLE = "cpk_wfs"
SRS_NAME = "urn:ogc:def:crs:EPSG::2180"
TYPE_NAME_PREFIX = "ms:"
_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(value: str | None) -> str | None:
    cleaned = " ".join((value or "").split())
    return cleaned or None


def parse_member(member_xml: bytes, layer: str) -> CpkFeature:
    """Obiekt warstwy CPK z elementu ``wfs:member``; niepoprawny kształt to ``REASON_CPK_CONTRACT_MISMATCH``."""
    try:
        root = parse_xml_root(member_xml)
    except RuContractError as exc:
        raise SpecialZonesServiceError(REASON_CPK_CONTRACT_MISMATCH, str(exc)) from exc
    if _local(root.tag) != layer:
        raise SpecialZonesServiceError(REASON_CPK_CONTRACT_MISMATCH, f"Oczekiwano obiektu {layer}, otrzymano {_local(root.tag)}.")
    attributes = {_local(child.tag): _text(child.text) for child in root if len(child) == 0}
    try:
        geometry = parse_geometry(root, holder_name="msGeometry")
    except (ValueError, TypeError) as exc:
        raise SpecialZonesServiceError(REASON_CPK_CONTRACT_MISMATCH, f"Niepoprawna geometria GML: {exc}") from exc
    if geometry is None or geometry.is_empty:
        raise SpecialZonesServiceError(REASON_CPK_CONTRACT_MISMATCH, "Obiekt CPK bez geometrii.")
    if not geometry.is_valid:
        geometry = geometry.buffer(0)
    digest = hashlib.sha1(geometry.wkb, usedforsecurity=False).hexdigest()[:10]  # noqa: S324 - identyfikator, nie zabezpieczenie
    gml_id = root.get("{http://www.opengis.net/gml/3.2}id")
    if layer == "Plany_Rezerwacji_Terenu":
        title, legal = attributes.get("Podstawa"), attributes.get("Podstawa")
        annex = None
    elif layer == "Prawo_wykonywania_badan":
        title, legal, annex = attributes.get("NAZWA"), None, None
    else:
        title, legal, annex = attributes.get("info"), attributes.get("podst_praw"), attributes.get("zalacznik")
    return CpkFeature(
        kind=CPK_LAYER_KINDS[layer], layer=layer, feature_id=gml_id or f"{layer}:{digest}",
        title=title, legal_basis=legal, annex=annex, geometry=geometry,
    )


class CpkWfsSource:
    """Implementacja ``CpkPort`` dla zasobu ``cpk_wfs`` katalogu źródeł."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient) -> None:
        resources = [item for item in entry.resources if item.role == RESOURCE_ROLE]
        if len(resources) != 1 or not resources[0].type_names:
            raise ValueError("Katalog źródeł musi mieć dokładnie jeden zasób cpk_wfs z warstwami.")
        layers = [name.split(":")[-1] for name in resources[0].type_names]
        unknown = [name for name in layers if name not in CPK_LAYER_KINDS]
        if unknown:
            raise ValueError(f"Nieznane warstwy CPK w katalogu: {', '.join(unknown)}.")
        self._client = client
        self._url = resources[0].url
        self._layers = tuple(layers)
        self.source_url: str = self._url

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role == RESOURCE_ROLE]

    def fetch(self, parcel_wkt: str, radius_m: float) -> CpkFetch:
        parcel: BaseGeometry = from_wkt(parcel_wkt)
        if parcel.is_empty:
            raise SpecialZonesServiceError(REASON_CPK_CONTRACT_MISMATCH, "Pusta geometria działki.")
        min_e, min_n, max_e, max_n = parcel.buffer(radius_m).bounds
        bbox = f"{min_n:.1f},{min_e:.1f},{max_n:.1f},{max_e:.1f},{SRS_NAME}"
        features: dict[str, tuple[CpkFeature, ...]] = {}
        errors: dict[str, str] = {}
        hashes: list[str] = []
        for layer in self._layers:
            try:
                result = self._client.fetch_wfs(
                    self._url, type_name=f"{TYPE_NAME_PREFIX}{layer}", srs_name=SRS_NAME, extra_params={"bbox": bbox}
                )
                parsed = tuple(parse_member(member, layer) for member in result.features)
            except SpecialZonesServiceError as exc:
                errors[layer] = exc.reason_code
                continue
            except OgcContractError:
                errors[layer] = REASON_CPK_CONTRACT_MISMATCH
                continue
            except OgcLimitError:
                errors[layer] = REASON_CPK_TRUNCATED
                continue
            except OgcTransportError as exc:
                lowered = str(exc).casefold()
                errors[layer] = REASON_CPK_SERVICE_TIMEOUT if any(m in lowered for m in _TIMEOUT_MARKERS) else REASON_CPK_SERVICE_ERROR
                continue
            except OgcError:
                errors[layer] = REASON_CPK_SERVICE_ERROR
                continue
            features[layer] = parsed
            if result.source.content_hash:
                hashes.append(result.source.content_hash)
        digest = hashlib.sha256("|".join(sorted(hashes)).encode()).hexdigest() if hashes else None
        return CpkFetch(
            features=features, errors=errors, fetched_at=datetime.now(timezone.utc), source_url=self._url,
            artifact_sha256=digest, request_count=len(self._layers),
        )
