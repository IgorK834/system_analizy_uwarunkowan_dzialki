"""Adapter usługi WFS „GeoAzbest” Bazy Azbestowej Ministerstwa Rozwoju i Technologii (#319, AU-213, ADR-072).

Kontrakt potwierdzony realnymi zapytaniami 2026-12-22 (``docs/data_sources/catalog.yaml``, ``bazaazbestowa_wfs``; fixtures w
``tests/fixtures/source_contracts/bazaazbestowa_wfs/``): GeoServer, WFS 2.0.0 pod ``…/geoserver/wfs/ows`` (adres ``…/wfs/wfs`` z
GetCapabilities zwraca 404), przestrzeń nazw ``wfs:``, EPSG:2180 z osiami (northing, easting) także w ``bbox``. Serwer odrzuca format
``application/gml+xml; version=3.2`` (HTTP 400), więc adapter prosi o ``text/xml; subtype=gml/3.2``. Warstwy używane: ``wyroby_dzialki``
(obrysy działek z wyrobami; geometria ``geom_dzialki``) i ``budynki_z_azbestem`` (obrysy budynków; ``geom_obiektu``). Pola o podmiocie
(``rodzaj_podmiotu``, ``regon``) i ilości wyrobu nie są czytane. Pokrycie gminy to liczba działek z ``teryt = <gmina>`` (zapytanie o
jeden obiekt z ``numberMatched``). Warstwy są pobierane niezależnie — awaria jednej nie zeruje pozostałych i nigdy nie jest „brakiem wpisu”.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from shapely import from_wkt
from shapely.geometry.base import BaseGeometry

from app.core.data_sources import DataSourceEntry
from app.core.ru_contracts import RuContractError, parse_xml_root
from app.modules.analysis.application.nuisances import AsbestosFetch, NuisancesServiceError
from app.modules.analysis.domain.nuisances import (
    ASBESTOS_LAYER_KINDS,
    REASON_ASBESTOS_CONTRACT_MISMATCH,
    REASON_ASBESTOS_SERVICE_ERROR,
    REASON_ASBESTOS_SERVICE_TIMEOUT,
    REASON_ASBESTOS_TRUNCATED,
    AsbestosFeature,
)
from app.modules.analysis.infrastructure.gml_geometry import parse_geometry
from app.modules.imports.composition import OgcClient, OgcContractError, OgcError, OgcLimitError, OgcTransportError

RESOURCE_ROLE = "asbestos_wfs"
SRS_NAME = "urn:ogc:def:crs:EPSG::2180"
OUTPUT_FORMAT = "text/xml; subtype=gml/3.2"
_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")
_COMMUNE = re.compile(r"^\d{6}$")
_GEOMETRY_HOLDERS = {"wyroby_dzialki": "geom_dzialki", "budynki_z_azbestem": "geom_obiektu"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(value: str | None) -> str | None:
    cleaned = " ".join((value or "").split())
    return cleaned or None


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def parse_member(member_xml: bytes, layer: str) -> AsbestosFeature:
    """Wpis warstwy z elementu ``wfs:member``; niepoprawny kształt to ``REASON_ASBESTOS_CONTRACT_MISMATCH``."""
    try:
        root = parse_xml_root(member_xml)
    except RuContractError as exc:
        raise NuisancesServiceError(REASON_ASBESTOS_CONTRACT_MISMATCH, str(exc)) from exc
    if _local(root.tag) != layer:
        raise NuisancesServiceError(REASON_ASBESTOS_CONTRACT_MISMATCH, f"Oczekiwano obiektu {layer}, otrzymano {_local(root.tag)}.")
    attributes = {_local(child.tag): _text(child.text) for child in root if len(child) == 0}
    try:
        geometry = parse_geometry(root, holder_name=_GEOMETRY_HOLDERS[layer])
    except (ValueError, TypeError) as exc:
        raise NuisancesServiceError(REASON_ASBESTOS_CONTRACT_MISMATCH, f"Niepoprawna geometria GML: {exc}") from exc
    if geometry is None or geometry.is_empty:
        raise NuisancesServiceError(REASON_ASBESTOS_CONTRACT_MISMATCH, "Wpis Bazy Azbestowej bez geometrii.")
    if not geometry.is_valid:
        geometry = geometry.buffer(0)
    digest = hashlib.sha1(geometry.wkb, usedforsecurity=False).hexdigest()[:10]  # noqa: S324 - identyfikator, nie zabezpieczenie
    gml_id = root.get("{http://www.opengis.net/gml/3.2}id")
    return AsbestosFeature(
        kind=ASBESTOS_LAYER_KINDS[layer], layer=layer, feature_id=gml_id or f"{layer}:{digest}", parcel_id=attributes.get("nr_dzialki"),
        urgency_degree=_int(attributes.get("stopien_pilnosci")), urgency_label=attributes.get("stopien_pilnosci_opis"),
        planned_removal_year=_int(attributes.get("planowany_rok_unieszkodliwienia_wyrobu")),
        removal_year=_int(attributes.get("rok_unieszkodliwienia_wyrobu")), geometry=geometry,
    )


class AsbestosWfsSource:
    """Implementacja ``AsbestosPort`` dla zasobu ``asbestos_wfs`` katalogu źródeł."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient) -> None:
        resources = [item for item in entry.resources if item.role == RESOURCE_ROLE]
        if len(resources) != 1 or not resources[0].type_names:
            raise ValueError("Katalog źródeł musi mieć dokładnie jeden zasób asbestos_wfs z warstwami.")
        names = list(resources[0].type_names)
        unknown = [name for name in names if name.split(":")[-1] not in ASBESTOS_LAYER_KINDS]
        if unknown:
            raise ValueError(f"Nieznane warstwy Bazy Azbestowej w katalogu: {', '.join(unknown)}.")
        self._client = client
        self._url = resources[0].url
        self._type_names = tuple(names)
        self.source_url: str = self._url

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role == RESOURCE_ROLE]

    @staticmethod
    def _reason(exc: OgcError) -> str:
        if isinstance(exc, OgcContractError):
            return REASON_ASBESTOS_CONTRACT_MISMATCH
        if isinstance(exc, OgcLimitError):
            return REASON_ASBESTOS_TRUNCATED
        if isinstance(exc, OgcTransportError):
            lowered = str(exc).casefold()
            return REASON_ASBESTOS_SERVICE_TIMEOUT if any(m in lowered for m in _TIMEOUT_MARKERS) else REASON_ASBESTOS_SERVICE_ERROR
        return REASON_ASBESTOS_SERVICE_ERROR

    def fetch(self, parcel_wkt: str, radius_m: float, commune_teryt6: str | None) -> AsbestosFetch:
        parcel: BaseGeometry = from_wkt(parcel_wkt)
        if parcel.is_empty:
            raise NuisancesServiceError(REASON_ASBESTOS_CONTRACT_MISMATCH, "Pusta geometria działki.")
        min_e, min_n, max_e, max_n = parcel.buffer(radius_m).bounds
        bbox = f"{min_n:.1f},{min_e:.1f},{max_n:.1f},{max_e:.1f},{SRS_NAME}"
        features: dict[str, tuple[AsbestosFeature, ...]] = {}
        errors: dict[str, str] = {}
        hashes: list[str] = []
        requests = 0
        for type_name in self._type_names:
            layer = type_name.split(":")[-1]
            requests += 1
            try:
                result = self._client.fetch_wfs(
                    self._url, type_name=type_name, srs_name=SRS_NAME, extra_params={"bbox": bbox, "outputFormat": OUTPUT_FORMAT}
                )
                parsed = tuple(parse_member(member, layer) for member in result.features)
            except NuisancesServiceError as exc:
                errors[layer] = exc.reason_code
                continue
            except OgcError as exc:
                errors[layer] = self._reason(exc)
                continue
            features[layer] = parsed
            if result.source.content_hash:
                hashes.append(result.source.content_hash)
        commune_records: int | None = None
        commune_error: str | None = None
        if commune_teryt6 and _COMMUNE.match(commune_teryt6):
            requests += 1
            try:
                commune_records = self._commune_records(commune_teryt6)
            except NuisancesServiceError as exc:
                commune_error = exc.reason_code
            except OgcError as exc:
                commune_error = self._reason(exc)
        digest = hashlib.sha256("|".join(sorted(hashes)).encode()).hexdigest() if hashes else None
        return AsbestosFetch(
            features=features, errors=errors, commune_records=commune_records, commune_error=commune_error,
            fetched_at=datetime.now(timezone.utc), source_url=self._url, artifact_sha256=digest, request_count=requests,
        )

    def _commune_records(self, commune_teryt6: str) -> int:
        """Liczba działek gminy w Bazie Azbestowej (``numberMatched`` jednoobiektowej strony); brak ``numberMatched`` to błąd kontraktu."""
        parcels_type = next((name for name in self._type_names if name.endswith("wyroby_dzialki")), None)
        if parcels_type is None:
            raise NuisancesServiceError(REASON_ASBESTOS_CONTRACT_MISMATCH, "Katalog nie zawiera warstwy wyroby_dzialki — nie sprawdzono pokrycia gminy.")
        _, matched = self._client.fetch_wfs_page(
            self._url, type_name=parcels_type, srs_name=SRS_NAME, start=0, count=1,
            extra_params={"cql_filter": f"teryt='{commune_teryt6}'", "outputFormat": OUTPUT_FORMAT},
        )
        if matched is None:
            raise NuisancesServiceError(REASON_ASBESTOS_CONTRACT_MISMATCH, "Odpowiedź bez numberMatched — nie sprawdzono pokrycia gminy.")
        return matched
