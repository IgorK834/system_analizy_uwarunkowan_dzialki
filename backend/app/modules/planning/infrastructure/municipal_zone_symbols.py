"""Adapter WFS planów miejscowych miasta: wydzielenia z symbolami i numery uchwał planów (ADR-076).

Dwa zapytania ``GetFeature`` po obwiedni działki (wydzielenia i granice planów) przez ``OgcClient``: HTTPS, allowlista
hosta z katalogu, limit bajtów i czasu, bez przekierowań na inne hosty. Obsługiwane WFS 1.1.0 (Wrocław, GML 3.1) i
2.0.0 (Poznań, GML 3.2) w PUWG 2000 z osiami (północ, wschód). Adapter nie zgłasza wyjątków: każdy błąd, raport
wyjątku, niepoprawny kształt albo obcięta lista to ``error_code``, nigdy pusta odpowiedź.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import date, datetime, timezone
from typing import Final
from xml.etree import ElementTree

from pyproj import Transformer
from shapely import make_valid
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform, unary_union

from app.core.data_sources import DataSourceEntry, SourceResource
from app.core.ru_contracts import parse_xml_root
from app.modules.imports.composition import OgcClient, OgcLimitError, OgcTransportError
from app.modules.planning.domain.kimpzp_discovery import resolution_number_from_text
from app.modules.planning.domain.municipal_zone_symbols import ServicePlan, ServiceZone, ZoneSymbolsResponse

logger = logging.getLogger(__name__)

SERVICE_ERROR: Final[str] = "MPZP_MUNICIPAL_SERVICE_ERROR"
SERVICE_TIMEOUT: Final[str] = "MPZP_MUNICIPAL_SERVICE_TIMEOUT"
CONTRACT_ERROR: Final[str] = "MPZP_MUNICIPAL_CONTRACT_ERROR"
LIMIT_EXCEEDED: Final[str] = "MPZP_MUNICIPAL_LIMIT_EXCEEDED"
MAX_FEATURES: Final[int] = 200
_WFS_VERSIONS: Final[dict[str, tuple[str, str]]] = {"1.1.0": ("typeName", "maxFeatures"), "2.0.0": ("typeNames", "count")}
_MEMBER_TAGS: Final[frozenset[str]] = frozenset({"member", "featureMember"})


class _ContractError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _ring(element: ElementTree.Element) -> list[tuple[float, float]]:
    pos_list = next((item.text for item in element.iter() if _local(item.tag) == "posList" and item.text), None)
    if pos_list is None:
        raise ValueError("Pierścień bez posList.")
    numbers = [float(item) for item in pos_list.split()]
    if len(numbers) % 2:
        raise ValueError("Nieparzysta liczba współrzędnych.")
    return [(numbers[i + 1], numbers[i]) for i in range(0, len(numbers), 2)]  # (północ, wschód) → (x, y)


def _geometry(feature: ElementTree.Element) -> BaseGeometry | None:
    polygons = []
    for element in feature.iter():
        if _local(element.tag) != "Polygon":
            continue
        rings = {name: [_ring(child) for child in element if _local(child.tag) == name] for name in ("exterior", "interior")}
        if len(rings["exterior"]) != 1:
            raise ValueError("Wielokąt bez pierścienia zewnętrznego.")
        polygons.append(make_valid(Polygon(rings["exterior"][0], rings["interior"])))
    return unary_union(polygons) if polygons else None


def parse_features(content: bytes) -> list[tuple[dict[str, str], BaseGeometry | None]]:
    """Obiekty kolekcji WFS: atrybuty tekstowe i geometria w układzie usługi (x, y)."""
    try:
        root = parse_xml_root(content, max_nodes=200_000)
        if _local(root.tag) != "FeatureCollection":
            raise _ContractError(CONTRACT_ERROR, f"Oczekiwano FeatureCollection, otrzymano {_local(root.tag)}.")
        features = []
        for member in root:
            if _local(member.tag) not in _MEMBER_TAGS:
                continue
            for feature in member:
                attributes = {
                    _local(child.tag): " ".join(child.text.split())
                    for child in feature
                    if len(child) == 0 and child.text and child.text.strip()
                }
                features.append((attributes, _geometry(feature)))
    except _ContractError:
        raise
    except (ValueError, RuntimeError) as exc:  # RuContractError dziedziczy po RuntimeError/ValueError
        raise _ContractError(CONTRACT_ERROR, str(exc)) from exc
    if len(features) >= MAX_FEATURES:
        raise _ContractError(LIMIT_EXCEEDED, "Lista obiektów jest obcięta limitem zapytania.")
    return features


def _version_date(value: str | None) -> date | None:
    match = re.match(r"(\d{4})(\d{2})(\d{2})T", value or "")
    if not match:
        return None
    try:
        return date(int(match[1]), int(match[2]), int(match[3]))
    except ValueError:
        return None


def _resource(entry: DataSourceEntry, role: str, required: tuple[str, ...]) -> SourceResource:
    found = [item for item in entry.resources if item.role == role]
    if len(found) != 1 or not found[0].type_name or found[0].protocol_version not in _WFS_VERSIONS:
        raise ValueError(f"Katalog {entry.source_id}: zasób {role} wymaga type_name i wersji WFS.")
    if any(name not in found[0].field_mapping for name in required):
        raise ValueError(f"Katalog {entry.source_id}: zasób {role} wymaga pól {', '.join(required)}.")
    return found[0]


class MunicipalWfsZoneSymbols:
    """Implementacja ``MunicipalZoneSymbolsSource`` dla wpisu katalogu ``mpzp_symbols_*``."""

    def __init__(self, entry: DataSourceEntry, client_factory: Callable[[], OgcClient]) -> None:
        self.entry = entry
        self._zones = _resource(entry, "zones", ("symbol", "plan_key"))
        self._plans = _resource(entry, "boundaries", ("plan_key", "resolution"))
        self._client_factory = client_factory
        self.source_url = self._zones.url

    def fetch(self, parcel: BaseGeometry) -> ZoneSymbolsResponse:
        fetched_at = datetime.now(timezone.utc)
        try:
            with self._client_factory() as client:
                return self._read(client, parcel, fetched_at)
        except _ContractError as exc:
            code = exc.code
        except OgcLimitError:
            code = LIMIT_EXCEEDED
        except OgcTransportError as exc:
            code = SERVICE_TIMEOUT if re.search("timeout|timed out|limit czasu", str(exc), re.IGNORECASE) else SERVICE_ERROR
        except Exception:  # noqa: BLE001 - dodatkowe źródło nigdy nie przerywa analizy
            logger.exception("municipal_zone_symbols_error")
            code = SERVICE_ERROR
        logger.warning("municipal_zone_symbols_unavailable", extra={"code": code, "source": self.entry.source_id})
        return ZoneSymbolsResponse(fetched_at=fetched_at, error_code=code)

    def _get(
        self, client: OgcClient, resource: SourceResource, parcel: BaseGeometry
    ) -> list[tuple[dict[str, str], BaseGeometry | None]]:
        type_key, count_key = _WFS_VERSIONS[resource.protocol_version or ""]
        srs = f"urn:ogc:def:crs:EPSG::{resource.source_crs.split(':')[1]}"
        forward = Transformer.from_crs(2180, resource.source_crs, always_xy=True)
        x0, y0, x1, y1 = transform(forward.transform, parcel).bounds
        response = client.fetch_resource(
            resource.url,
            params={
                "service": "WFS",
                "version": resource.protocol_version or "",
                "request": "GetFeature",
                type_key: resource.type_name or "",
                "srsName": srs,
                "bbox": f"{y0:.2f},{x0:.2f},{y1:.2f},{x1:.2f},{srs}",
                count_key: str(MAX_FEATURES),
            },
            operation="WFS:GetFeature",
        )
        return parse_features(response.content)

    def _read(self, client: OgcClient, parcel: BaseGeometry, fetched_at: datetime) -> ZoneSymbolsResponse:
        back = Transformer.from_crs(self._zones.source_crs, 2180, always_xy=True)
        fields = self._zones.field_mapping
        zones: list[ServiceZone] = []
        for attributes, geometry in self._get(client, self._zones, parcel):
            if geometry is None:
                raise _ContractError(CONTRACT_ERROR, "Wydzielenie bez geometrii.")
            symbol = attributes.get(fields["symbol"])
            projected = transform(back.transform, geometry)
            if symbol is None:
                # Wydzielenie bez symbolu na działce oznaczałoby niepełną listę symboli.
                if projected.intersection(parcel).area > 1.0:
                    raise _ContractError(CONTRACT_ERROR, "Wydzielenie na działce bez symbolu.")
                continue
            zones.append(
                ServiceZone(
                    symbol=symbol,
                    plan_key=attributes.get(fields["plan_key"]),
                    geometry=projected,
                    legend=attributes.get(fields.get("legend", "")),
                )
            )
        if not zones:
            return ZoneSymbolsResponse(fetched_at=fetched_at)
        fields = self._plans.field_mapping
        prefix = fields.get("plan_key_prefix", "")
        plans: list[ServicePlan] = []
        for attributes, _ in self._get(client, self._plans, parcel):
            key = attributes.get(fields["plan_key"])
            if key is None or not key.startswith(prefix):
                continue
            value = attributes.get(fields["resolution"])
            plans.append(
                ServicePlan(
                    plan_key=key[len(prefix):],
                    # Tytuł aktu („Uchwała Nr …”) albo sam numer uchwały.
                    resolution_number=resolution_number_from_text(value) or value,
                    version_date=_version_date(attributes.get(fields.get("version", ""))),
                )
            )
        return ZoneSymbolsResponse(zones=tuple(zones), plans=tuple(plans), fetched_at=fetched_at)
