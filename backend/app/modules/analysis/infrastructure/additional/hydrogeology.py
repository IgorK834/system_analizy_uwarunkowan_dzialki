"""Adapter usługi WFS GZWP (PIG-PIB) — przecięcie działki z Głównymi Zbiornikami Wód Podziemnych (BK-805).

Kontrakt potwierdzony realnymi zapytaniami 2026-11-04 (``docs/data_sources/additional_constraints.md``, fixtures
``tests/fixtures/source_contracts/gzwp``): WFS 2.0.0, trzy warstwy poligonowe (``GZWP_udokumentowane``,
``GZWP_nieudokumentowane``, ``LZWP``) w ``hydrogeologia_gzwp:``, EPSG:2180 z osiami (northing, easting) także w ``bbox``.
Adres i warstwy pochodzą z zasobu ``gzwp_wfs`` katalogu źródeł. Przecięcie liczone jest wyłącznie z wektorów w EPSG:2180.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from shapely import from_wkt
from shapely.geometry.base import BaseGeometry

from app.core.data_sources import DataSourceEntry
from app.core.ru_contracts import RuContractError, parse_xml_root
from app.modules.analysis.application.additional import AdditionalServiceError, GzwpFetch, GzwpHit
from app.modules.analysis.domain.additional import (
    REASON_CONTRACT_MISMATCH,
    REASON_SERVICE_ERROR,
    REASON_SERVICE_TIMEOUT,
)
from app.modules.analysis.infrastructure.gml_geometry import parse_geometry
from app.modules.imports.composition import OgcClient, OgcContractError, OgcError, OgcTransportError

RESOURCE_ROLE = "gzwp_wfs"
SRS_NAME = "urn:ogc:def:crs:EPSG::2180"
LAYER_LABELS: dict[str, str] = {
    "GZWP_udokumentowane": "GZWP udokumentowany",
    "GZWP_nieudokumentowane": "GZWP nieudokumentowany",
    "LZWP": "Lokalny zbiornik wód podziemnych",
}
_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _number(raw: str | None) -> float | None:
    if raw is None or not raw.strip():
        return None
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        return None
    return value if value == value and abs(value) != float("inf") else None


def parse_member(member_xml: bytes, layer: str, parcel: BaseGeometry) -> GzwpHit | None:
    """Trafienie z jednej cechy GZWP albo ``None``, gdy poligon nie ma niezerowego przecięcia z działką."""
    try:
        root = parse_xml_root(member_xml)
    except RuContractError as exc:
        raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
    attributes = {_local(child.tag): (child.text or "").strip() or None for child in root if len(child) == 0}
    try:
        geometry = parse_geometry(root, holder_name="Shape")
    except (ValueError, TypeError) as exc:
        raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, f"Niepoprawna geometria GML: {exc}") from exc
    if geometry is None or geometry.is_empty:
        raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Cecha GZWP bez geometrii.")
    if not geometry.is_valid:
        geometry = geometry.buffer(0)
    overlap = float(parcel.intersection(geometry).area)
    if overlap <= 0:
        return None
    parcel_area = float(parcel.area)
    year = _number(attributes.get("Rok_udokumentowania"))
    return GzwpHit(
        layer=layer,
        layer_label=LAYER_LABELS.get(layer, layer),
        number=attributes.get("Nr_GZWP"),
        name=attributes.get("Nazwa_GZWP"),
        rank=attributes.get("Ranga_ZWP"),
        documentation_state=attributes.get("Stan_udokumentowania"),
        documentation_year=int(year) if year is not None else None,
        depth_from_m=_number(attributes.get("Głębokość_od__m_")),
        depth_to_m=_number(attributes.get("Głębokość_do__m_")),
        medium_type=attributes.get("Typ_ośrodka"),
        overlap_sqm=overlap,
        overlap_share_pct=min(100.0, overlap / parcel_area * 100.0) if parcel_area > 0 else 0.0,
    )


class GzwpWfsSource:
    """Implementacja ``HydrogeologyPort`` dla zasobu ``gzwp_wfs`` katalogu źródeł."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient) -> None:
        resources = [item for item in entry.resources if item.role == RESOURCE_ROLE]
        if len(resources) != 1 or not resources[0].type_names:
            raise ValueError("Katalog źródeł musi mieć dokładnie jeden zasób gzwp_wfs z warstwami.")
        self._client = client
        self._url = resources[0].url
        self._layers = tuple(resources[0].type_names)
        self.source_url: str = self._url

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role == RESOURCE_ROLE]

    def intersections(self, parcel_wkt: str) -> GzwpFetch:
        parcel = from_wkt(parcel_wkt)
        if parcel.is_empty:
            raise AdditionalServiceError(REASON_CONTRACT_MISMATCH, "Pusta geometria działki.")
        min_e, min_n, max_e, max_n = parcel.bounds
        bbox = f"{min_n:.1f},{min_e:.1f},{max_n:.1f},{max_e:.1f},{SRS_NAME}"
        hits: list[GzwpHit] = []
        checked: list[str] = []
        failed: list[tuple[str, str]] = []
        hashes: list[str] = []
        for type_name in self._layers:
            layer = type_name.split(":")[-1]
            try:
                result = self._client.fetch_wfs(
                    self._url, type_name=type_name, srs_name=SRS_NAME, extra_params={"bbox": bbox}
                )
                hits.extend(hit for member in result.features if (hit := parse_member(member, layer, parcel)) is not None)
            except AdditionalServiceError as exc:
                failed.append((layer, exc.reason_code))
                continue
            except OgcContractError:
                failed.append((layer, REASON_CONTRACT_MISMATCH))
                continue
            except OgcTransportError as exc:
                lowered = str(exc).casefold()
                failed.append((layer, REASON_SERVICE_TIMEOUT if any(m in lowered for m in _TIMEOUT_MARKERS) else REASON_SERVICE_ERROR))
                continue
            except OgcError:
                failed.append((layer, REASON_SERVICE_ERROR))
                continue
            checked.append(layer)
            if result.source.content_hash:
                hashes.append(result.source.content_hash)
        if not checked and failed and len(failed) == len(self._layers):
            raise AdditionalServiceError(failed[0][1], "Żadna warstwa GZWP nie odpowiedziała poprawnie.")
        digest = hashlib.sha256("|".join(sorted(hashes)).encode()).hexdigest() if hashes else None
        return GzwpFetch(
            hits=tuple(sorted(hits, key=lambda item: item.overlap_sqm, reverse=True)),
            layers_checked=tuple(checked),
            layers_failed=tuple(failed),
            fetched_at=datetime.now(timezone.utc),
            source_url=self._url,
            artifact_sha256=digest,
            request_count=len(checked) + len(failed),
        )
