"""Wspólne narzędzia testów zagrożeń i uciążliwości (#319): zamrożone odpowiedzi WFS Bazy Azbestowej, atrapa klienta OGC, niezależny pomiar GML."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

from shapely import from_wkt
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.core.data_sources import get_catalog
from app.modules.analysis.infrastructure.asbestos_wfs import AsbestosWfsSource
from app.modules.imports.composition import OgcContractError
from app.shared.provenance import Provenance

FIXTURES = Path(__file__).parent / "fixtures/source_contracts/bazaazbestowa_wfs"
GML = "{http://www.opengis.net/gml/3.2}"
WFS = "{http://www.opengis.net/wfs/2.0}"
LAYERS = ("wyroby_dzialki", "budynki_z_azbestem")
HOLDERS = {"wyroby_dzialki": "geom_dzialki", "budynki_z_azbestem": "geom_obiektu"}
PROV = Provenance(source_id="bazaazbestowa_wfs")


def manifest() -> dict:
    return json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))


def case_wkt(case: str) -> str:
    return manifest()["cases"][case]["parcel_wkt"]


def raw(case: str, name: str) -> bytes:
    return (FIXTURES / case / f"{name}.xml").read_bytes()


def _members(payload: bytes) -> tuple[ElementTree.Element, list[bytes]]:
    try:
        root = ElementTree.fromstring(payload)
    except ElementTree.ParseError as exc:
        raise OgcContractError(f"Niepoprawny XML: {exc}", source=PROV) from exc
    if not root.tag.endswith("FeatureCollection"):
        raise OgcContractError("Odpowiedź WFS nie jest kolekcją obiektów.", source=PROV)
    return root, [ElementTree.tostring(next(iter(m)), encoding="utf-8") for m in root.findall(f"{WFS}member") if len(m)]


class FrozenOgc:
    """Atrapa ``OgcClient`` odtwarzająca zamrożone odpowiedzi; ``overrides`` (warstwa albo ``commune``) podmienia je wyjątkiem lub bajtami."""

    def __init__(self, case: str, overrides: dict[str, object] | None = None) -> None:
        self.case = case
        self.overrides = overrides or {}
        self.requests: list[tuple[str, dict[str, str]]] = []

    def _payload(self, key: str) -> bytes:
        override = self.overrides.get(key)
        if isinstance(override, BaseException):
            raise override
        return override if isinstance(override, bytes) else raw(self.case, key)

    def fetch_wfs(self, url, *, type_name, srs_name, extra_params=None, **kw):  # type: ignore[no-untyped-def]
        layer = type_name.split(":")[-1]
        self.requests.append((layer, dict(extra_params or {})))
        payload = self._payload(layer)
        _, members = _members(payload)
        return SimpleNamespace(features=tuple(members), source=SimpleNamespace(content_hash=hashlib.sha256(payload).hexdigest()))

    def fetch_wfs_page(self, url, *, type_name, srs_name, start, count, extra_params=None, **kw):  # type: ignore[no-untyped-def]
        self.requests.append(("commune", dict(extra_params or {})))
        payload = self._payload("commune")
        root, members = _members(payload)
        matched = root.get("numberMatched")
        return members, (int(matched) if matched and matched.isdigit() else None)


def asbestos_source(case: str, overrides: dict[str, object] | None = None, *, commune_case: str | None = None) -> tuple[AsbestosWfsSource, FrozenOgc]:
    client = FrozenOgc(commune_case or case, overrides)
    if commune_case:  # warstwy z jednego przypadku, pokrycie gminy z innego
        original = client._payload  # noqa: SLF001

        def payload(key: str) -> bytes:
            if key == "commune" and key not in client.overrides:
                return raw(commune_case, "commune")
            client.case = case
            return original(key)

        client._payload = payload  # type: ignore[method-assign]  # noqa: SLF001
    return AsbestosWfsSource(get_catalog().get("bazaazbestowa_wfs"), client), client  # type: ignore[arg-type]


def reference_geometries(case: str, layer: str) -> list[tuple[str | None, BaseGeometry]]:
    """Obrysy odczytane bezpośrednio z GML (bez kodu aplikacji): pierścienie ``posList`` w kolejności (northing, easting)."""
    root = ElementTree.fromstring(raw(case, layer))
    found: list[tuple[str | None, BaseGeometry]] = []
    for member in root.findall(f"{WFS}member"):
        parcel_id = None
        for el in member.iter():
            if el.tag.endswith("}nr_dzialki"):
                parcel_id = el.text
        polygons = []
        for ring_parent in member.iter(f"{GML}exterior"):
            numbers = [float(v) for v in next(ring_parent.iter(f"{GML}posList")).text.split()]
            polygons.append(Polygon([(numbers[i + 1], numbers[i]) for i in range(0, len(numbers), 2)]))
        assert polygons
        found.append((parcel_id, unary_union([p.buffer(0) for p in polygons])))
    return found


def reference_distance(case: str, layer: str) -> float | None:
    parcel = from_wkt(case_wkt(case))
    geoms = [g for _, g in reference_geometries(case, layer)]
    return float(parcel.distance(unary_union(geoms))) if geoms else None
