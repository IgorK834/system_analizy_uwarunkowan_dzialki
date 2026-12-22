"""Wspólne narzędzia testów stref ochronnych (#322): zamrożone odpowiedzi WFS CPK, atrapa klienta OGC i niezależny pomiar GML."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

from shapely import from_wkt
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.core.data_sources import get_catalog
from app.modules.analysis.infrastructure.cpk_wfs import CpkWfsSource
from app.modules.imports.composition import OgcContractError
from app.shared.provenance import Provenance

CPK_FIXTURES = Path(__file__).parent / "fixtures/source_contracts/cpk_wfs"
GML = "{http://www.opengis.net/gml/3.2}"
WFS = "{http://www.opengis.net/wfs/2.0}"
LAYERS = ("Zakazy_inwestycyjne_sz", "Zakazy_inwestycyjne", "Prawo_wykonywania_badan", "Plany_Rezerwacji_Terenu")


def cpk_manifest() -> dict:
    return json.loads((CPK_FIXTURES / "manifest.json").read_text(encoding="utf-8"))


def case_wkt(case: str) -> str:
    return cpk_manifest()["cases"][case]["parcel_wkt"]


def raw_layer(case: str, layer: str) -> bytes:
    return (CPK_FIXTURES / case / f"{layer}.xml").read_bytes()


class FrozenOgc:
    """Atrapa ``OgcClient`` odtwarzająca zamrożone odpowiedzi WFS; ``overrides`` podmienia warstwę wyjątkiem albo bajtami."""

    def __init__(self, case: str, overrides: dict[str, object] | None = None) -> None:
        self.case = case
        self.overrides = overrides or {}
        self.requests: list[tuple[str, str]] = []

    def fetch_wfs(self, url, *, type_name, srs_name, extra_params=None, **kw):  # type: ignore[no-untyped-def]
        layer = type_name.split(":")[-1]
        self.requests.append((layer, (extra_params or {}).get("bbox", "")))
        override = self.overrides.get(layer)
        if isinstance(override, BaseException):
            raise override
        payload = override if isinstance(override, bytes) else raw_layer(self.case, layer)
        try:
            root = ElementTree.fromstring(payload)
        except ElementTree.ParseError as exc:
            raise OgcContractError(f"Niepoprawny XML: {exc}", source=Provenance(source_id="cpk_wfs")) from exc
        if not root.tag.endswith("FeatureCollection"):
            raise OgcContractError("Odpowiedź WFS nie jest kolekcją obiektów.", source=Provenance(source_id="cpk_wfs"))
        features = [ElementTree.tostring(next(iter(member)), encoding="utf-8") for member in root.findall(f"{WFS}member") if len(member)]
        return SimpleNamespace(features=tuple(features), source=SimpleNamespace(content_hash=hashlib.sha256(payload).hexdigest()))


def cpk_source(case: str, overrides: dict[str, object] | None = None) -> tuple[CpkWfsSource, FrozenOgc]:
    client = FrozenOgc(case, overrides)
    return CpkWfsSource(get_catalog().get("cpk_wfs"), client), client  # type: ignore[arg-type]


@dataclass(frozen=True)
class ReferenceZone:
    layer: str
    geometry: BaseGeometry


def reference_zones(case: str) -> list[ReferenceZone]:
    """Obszary odczytane bezpośrednio z GML (bez kodu aplikacji): pierścienie ``posList`` w kolejności (northing, easting)."""
    zones: list[ReferenceZone] = []
    for layer in LAYERS:
        root = ElementTree.fromstring(raw_layer(case, layer))
        for member in root.findall(f"{WFS}member"):
            polygons = []
            for ring_parent in member.iter(f"{GML}exterior"):
                numbers = [float(value) for value in next(ring_parent.iter(f"{GML}posList")).text.split()]
                polygons.append(Polygon([(numbers[i + 1], numbers[i]) for i in range(0, len(numbers), 2)]))
            assert polygons, "obiekt WFS bez pierścienia"
            zones.append(ReferenceZone(layer, unary_union([p.buffer(0) for p in polygons])))
    return zones


def reference_distance(case: str, layer: str, parcel_wkt: str | None = None) -> float | None:
    parcel = from_wkt(parcel_wkt or case_wkt(case))
    geoms = [zone.geometry for zone in reference_zones(case) if zone.layer == layer]
    return float(parcel.distance(unary_union(geoms))) if geoms else None
