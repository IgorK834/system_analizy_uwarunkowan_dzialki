"""Adaptery usług Narodowego Instytutu Dziedzictwa (NID) dla portów kontekstu zabytków (#314, ADR-063).

Kontrakt potwierdzony realnymi zapytaniami 2026-12-21 (``tests/fixtures/source_contracts/nid_heritage/``):

1. **WFS (Pomniki Historii, Światowe Dziedzictwo) ignoruje filtr BBOX.** Z ``BBOX=minE,minN,maxE,maxN`` usługa zwraca całą warstwę, a
   z ``…,urn:ogc:def:crs:EPSG::2180`` — wyjątek ``GetCSFForEPSG: Invalid inputs`` (HTTP 200). Warstwy są małe (387 i 68 obiektów,
   ok. 2 MB i 0,5 MB), więc adapter pobiera całą warstwę, trzyma ją w pamięci procesu przez ``heritage_layer_cache_ttl_seconds``
   i liczy przecięcie lokalnie na geometrii w EPSG:2180. Błąd nigdy nie trafia do pamięci podręcznej.
2. **Kolejność osi.** Mimo skróconego ``srsName="EPSG:2180"`` współrzędne są w kolejności EPSG (northing, easting) — odwrotnie niż
   w kanonicznej geometrii z ULDK. Adapter zawsze zamienia osie. Ta sama kolejność obowiązuje w ``BBOX`` WMS 1.3.0.
3. **Geometria jest mieszana:** Polygon (także z pierścieniami wewnętrznymi i pierścieniem z ``curveMember``/``Arc``), LineString
   i Point. Obiekt, którego geometrii nie da się odczytać, unieważnia całą warstwę (``CONTRACT_VIOLATION``) — pominięcie obiektu
   wyglądałoby jak brak ochrony.
4. **WMS (rejestr zabytków nieruchomych i archeologicznych) nie ma WFS.** GetFeatureInfo zwraca atrybuty obiektu pod pikselem, bez
   geometrii; nazwy atrybutów różnią się wielkością liter między usługami (``INSPIREID`` vs ``inspireID``). Odpowiedź bez obiektów
   to pusta ``FeatureCollection``; wyjątek usługi (``ServiceExceptionReport``) bywa zwracany z HTTP 200.

Transport: tylko HTTPS i allowlista hosta, timeout, limit bajtów, jedno ponowienie przy błędach przejściowych.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, Final
from xml.etree import ElementTree

import httpx
from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, MultiPoint, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry

from app.core.settings import settings
from app.modules.analysis.application.heritage import HeritageSourceError, ProbeResult, VectorLayer
from app.modules.analysis.domain.heritage import (
    REASON_CONTRACT_VIOLATION,
    REASON_HTTP_ERROR,
    REASON_INVALID_RESPONSE,
    REASON_SERVICE_TIMEOUT,
    HeritageRecord,
    RegisterSpec,
    SourceProvenance,
)
from app.shared.safe_xml import fromstring_safe

ALLOWED_HOSTS: Final[frozenset[str]] = frozenset({"usluga.zabytek.gov.pl"})
MAX_ATTEMPTS: Final[int] = 2
_RETRYABLE: Final[frozenset[int]] = frozenset({429, 500, 502, 503, 504})
PROBE_CONCURRENCY: Final[int] = 4
PROBE_HALF_WINDOW_M: Final[float] = 10.0
PROBE_PIXELS: Final[int] = 20
_ARC_SEGMENTS: Final[int] = 24
_TO_WGS84 = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)

_layer_cache: dict[str, tuple[float, VectorLayer]] = {}
_layer_locks: dict[str, asyncio.Lock] = {}


def reset_layer_cache() -> None:
    """Czyści pamięć podręczną warstw (testy i ``force_refresh``)."""
    _layer_cache.clear()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(elem: ElementTree.Element, name: str) -> list[ElementTree.Element]:
    return [child for child in elem if _local(child.tag) == name]


def _first(elem: ElementTree.Element, name: str) -> ElementTree.Element | None:
    found = _children(elem, name)
    return found[0] if found else None


# --- transport ----------------------------------------------------------------------------------------------------


def _provenance(url: str, fetched_at: datetime, status: int | None, body: bytes | None, *, failed: bool = False) -> SourceProvenance:
    return SourceProvenance(url, fetched_at, status, hashlib.sha256(body).hexdigest() if body is not None else None, failed)


async def _get(client: httpx.AsyncClient, url: str, params: dict[str, Any]) -> tuple[bytes, SourceProvenance]:
    parsed = httpx.URL(url)
    attempted = datetime.now(timezone.utc)
    full_url = str(httpx.URL(url, params=params))
    if parsed.scheme != "https" or parsed.host not in ALLOWED_HOSTS:
        raise HeritageSourceError(REASON_INVALID_RESPONSE, "Adres usługi NID nie należy do allowlisty HTTPS.", _provenance(full_url, attempted, None, None, failed=True))
    for attempt in range(MAX_ATTEMPTS):
        last = attempt + 1 >= MAX_ATTEMPTS
        try:
            response = await client.get(url, params=params, timeout=settings.heritage_timeout_seconds)
        except httpx.TimeoutException as exc:
            if not last:
                await asyncio.sleep(0.2 * (attempt + 1))
                continue
            raise HeritageSourceError(REASON_SERVICE_TIMEOUT, str(exc), _provenance(full_url, attempted, None, None, failed=True)) from exc
        except httpx.HTTPError as exc:
            if not last:
                await asyncio.sleep(0.2 * (attempt + 1))
                continue
            raise HeritageSourceError(REASON_HTTP_ERROR, type(exc).__name__, _provenance(full_url, attempted, None, None, failed=True)) from exc
        body = response.content
        if response.status_code in _RETRYABLE and not last:
            await asyncio.sleep(0.2 * (attempt + 1))
            continue
        if response.status_code >= 400:
            raise HeritageSourceError(REASON_HTTP_ERROR, f"HTTP {response.status_code}", _provenance(full_url, attempted, response.status_code, body, failed=True))
        if len(body) > settings.heritage_max_response_bytes:
            raise HeritageSourceError(REASON_INVALID_RESPONSE, "Odpowiedź NID przekracza limit rozmiaru.", _provenance(full_url, attempted, response.status_code, None, failed=True))
        return body, _provenance(full_url, attempted, response.status_code, body)
    raise HeritageSourceError(REASON_HTTP_ERROR)  # pragma: no cover - pętla zawsze zwraca lub rzuca


def _parse_xml(body: bytes, provenance: SourceProvenance) -> ElementTree.Element:
    try:
        return fromstring_safe(body.decode("utf-8", errors="strict"))
    except (ElementTree.ParseError, UnicodeDecodeError) as exc:
        raise HeritageSourceError(REASON_INVALID_RESPONSE, "Odpowiedź NID nie jest poprawnym XML.", _failed(provenance)) from exc


def _failed(provenance: SourceProvenance) -> SourceProvenance:
    return SourceProvenance(provenance.url, provenance.fetched_at, provenance.response_status, provenance.sha256, True)


def _raise_if_exception(root: ElementTree.Element, provenance: SourceProvenance) -> None:
    if _local(root.tag) in {"ExceptionReport", "ServiceExceptionReport"}:
        raise HeritageSourceError(REASON_INVALID_RESPONSE, "Usługa NID zwróciła raport wyjątku.", _failed(provenance))


# --- geometria GML (kolejność osi northing, easting) ---------------------------------------------------------------


class GeometryContractError(ValueError):
    """Geometria niezgodna z kontraktem usługi (nieznany element, układ inny niż EPSG:2180, współrzędne poza Polską)."""


def _pairs(text: str | None) -> list[tuple[float, float]]:
    values = (text or "").split()
    if len(values) < 2 or len(values) % 2:
        raise GeometryContractError("Nieparzysta liczba współrzędnych w posList/pos.")
    try:
        numbers = [float(value) for value in values]
    except ValueError as exc:
        raise GeometryContractError("Współrzędna nie jest liczbą.") from exc
    if not all(math.isfinite(value) for value in numbers):
        raise GeometryContractError("Współrzędna nie jest skończona.")
    return [(numbers[i + 1], numbers[i]) for i in range(0, len(numbers), 2)]  # (northing, easting) -> (easting, northing)


def _check_srs(elem: ElementTree.Element) -> None:
    srs = elem.get("srsName")
    if srs is not None and "2180" not in srs:
        raise GeometryContractError(f"Układ {srs!r} jest inny niż EPSG:2180.")


def _arc(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Łuk koła przez trzy punkty (``circularArc3Points``) jako łamana; współliniowe punkty to odcinek."""
    if len(points) != 3:
        return points
    (x1, y1), (x2, y2), (x3, y3) = points
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-9:
        return [points[0], points[2]]
    ux = ((x1**2 + y1**2) * (y2 - y3) + (x2**2 + y2**2) * (y3 - y1) + (x3**2 + y3**2) * (y1 - y2)) / d
    uy = ((x1**2 + y1**2) * (x3 - x2) + (x2**2 + y2**2) * (x1 - x3) + (x3**2 + y3**2) * (x2 - x1)) / d
    radius = math.hypot(x1 - ux, y1 - uy)
    a1, a2, a3 = (math.atan2(y1 - uy, x1 - ux), math.atan2(y2 - uy, x2 - ux), math.atan2(y3 - uy, x3 - ux))
    sweep = (a3 - a1) % (2 * math.pi)
    if not ((a2 - a1) % (2 * math.pi) < sweep):
        sweep -= 2 * math.pi
    return [(ux + radius * math.cos(a1 + sweep * i / _ARC_SEGMENTS), uy + radius * math.sin(a1 + sweep * i / _ARC_SEGMENTS)) for i in range(_ARC_SEGMENTS + 1)]


def _curve_points(elem: ElementTree.Element) -> list[tuple[float, float]]:
    """Punkty LineString / Curve (segmenty LineStringSegment i Arc) w kolejności dokumentu."""
    name = _local(elem.tag)
    _check_srs(elem)
    if name == "LineString" or name == "LineStringSegment":
        pos_list = _first(elem, "posList")
        if pos_list is not None:
            return _pairs(pos_list.text)
        return [pair for pos in _children(elem, "pos") for pair in _pairs(pos.text)]
    if name == "Arc":
        pos_list = _first(elem, "posList")
        return _arc(_pairs(pos_list.text if pos_list is not None else None))
    if name == "Curve":
        segments = _first(elem, "segments")
        if segments is None:
            raise GeometryContractError("Curve bez segments.")
        points: list[tuple[float, float]] = []
        for segment in segments:
            points.extend(_curve_points(segment))
        return points
    raise GeometryContractError(f"Nieobsługiwany element krzywej {name!r}.")


def _ring(elem: ElementTree.Element) -> list[tuple[float, float]]:
    name = _local(elem.tag)
    if name == "LinearRing":
        pos_list = _first(elem, "posList")
        return _pairs(pos_list.text if pos_list is not None else None)
    if name == "Ring":
        points: list[tuple[float, float]] = []
        for member in _children(elem, "curveMember"):
            for curve in member:
                part = _curve_points(curve)
                points.extend(part[1:] if points and part and points[-1] == part[0] else part)
        return points
    raise GeometryContractError(f"Nieobsługiwany pierścień {name!r}.")


def _polygon(elem: ElementTree.Element) -> Polygon:
    _check_srs(elem)
    exterior = _first(elem, "exterior")
    if exterior is None or len(exterior) != 1:
        raise GeometryContractError("Polygon bez pierścienia zewnętrznego.")
    shell = _ring(exterior[0])
    holes = [_ring(interior[0]) for interior in _children(elem, "interior") if len(interior) == 1]
    polygon = Polygon(shell, holes)
    if polygon.is_empty:
        raise GeometryContractError("Pusty poligon.")
    if not polygon.is_valid:
        from shapely import make_valid

        repaired = make_valid(polygon)
        if repaired.is_empty:
            raise GeometryContractError("Nieprawidłowy poligon.")
        return repaired  # type: ignore[return-value]
    return polygon


def parse_geometry(elem: ElementTree.Element) -> BaseGeometry:
    """Geometria cechy (EPSG:2180, kolejność osi northing/easting zamieniona na easting/northing)."""
    name = _local(elem.tag)
    _check_srs(elem)
    if name == "Point":
        pos = _first(elem, "pos")
        pairs = _pairs(pos.text if pos is not None else None)
        return Point(pairs[0])
    if name in {"LineString", "Curve"}:
        return LineString(_curve_points(elem))
    if name == "Polygon":
        return _polygon(elem)
    if name in {"MultiSurface", "MultiPolygon"}:
        flat: list[Polygon] = []
        for container in _children(elem, "surfaceMember") + _children(elem, "polygonMember"):
            item = parse_geometry(container[0])
            flat.extend(item.geoms if hasattr(item, "geoms") else [item])  # type: ignore[attr-defined]
        return MultiPolygon(flat)
    if name in {"MultiCurve", "MultiLineString"}:
        return MultiLineString([LineString(_curve_points(member[0])) for member in _children(elem, "curveMember") + _children(elem, "lineStringMember")])
    if name == "MultiPoint":
        return MultiPoint([parse_geometry(member[0]) for member in _children(elem, "pointMember")])
    raise GeometryContractError(f"Nieobsługiwany typ geometrii {name!r}.")


def _in_poland(geometry: BaseGeometry) -> bool:
    minx, miny, maxx, maxy = geometry.bounds
    try:
        lon0, lat0 = _TO_WGS84.transform(minx, miny)
        lon1, lat1 = _TO_WGS84.transform(maxx, maxy)
    except Exception:  # noqa: BLE001
        return False
    return all(14.0 <= lon <= 24.3 and 48.9 <= lat <= 54.9 for lon, lat in ((lon0, lat0), (lon1, lat1)))


# --- atrybuty -----------------------------------------------------------------------------------------------------


def _iso_date(raw: str | None) -> str | None:
    """Data z atrybutu: ``2018-12-10T00:00:00`` (WFS) albo ``02/02/1973`` (WMS) -> ``YYYY-MM-DD``; inaczej ``None``."""
    if not raw:
        return None
    text = raw.strip()
    for fmt, length in (("%Y-%m-%dT%H:%M:%S", 19), ("%Y-%m-%d", 10), ("%d/%m/%Y", 10)):
        try:
            return datetime.strptime(text[:length], fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _clean(value: str | None, limit: int = 300) -> str | None:
    text = " ".join((value or "").split())
    return text[:limit] if text else None


def _percentage(value: str | None) -> float | None:
    try:
        number = float(value) if value is not None else None
    except ValueError:
        return None
    return number if number is not None and 0.0 <= number <= 100.0 else None


def _record(spec: RegisterSpec, attrs: dict[str, str], fallback_id: str, geometry: BaseGeometry | None) -> HeritageRecord:
    lowered = {key.lower(): value for key, value in attrs.items()}
    feature_id = _clean(lowered.get("inspireid"), 120) or fallback_id
    return HeritageRecord(
        register_id=spec.register_id,
        feature_id=feature_id,
        name=_clean(lowered.get("sitename"), 200),
        protection_class=_clean(lowered.get("siteprotectionclassification"), 60),
        record_kind=_clean(lowered.get("nationalmonumentsrecord"), 60),
        legal_foundation_date=_iso_date(lowered.get("legalfoundationdate")),
        legal_foundation_document=_clean(lowered.get("legalfoundationdocument")),
        percentage_under_designation=_percentage(lowered.get("percentageunderdesignation")),
        geometry=geometry,
    )


# --- WFS ----------------------------------------------------------------------------------------------------------


def parse_wfs_layer(body: bytes, spec: RegisterSpec, provenance: SourceProvenance) -> tuple[HeritageRecord, ...]:
    root = _parse_xml(body, provenance)
    _raise_if_exception(root, provenance)
    if _local(root.tag) != "FeatureCollection":
        raise HeritageSourceError(REASON_INVALID_RESPONSE, "Odpowiedź nie jest kolekcją WFS.", _failed(provenance))
    records: list[HeritageRecord] = []
    for member in root.iter():
        if _local(member.tag) != "featureMember":
            continue
        for feature in member:
            attrs: dict[str, str] = {}
            geometry: BaseGeometry | None = None
            for prop in feature:
                if _local(prop.tag) == "GEOMETRY":
                    try:
                        geometry = parse_geometry(prop[0])
                    except (GeometryContractError, IndexError, ValueError) as exc:
                        raise HeritageSourceError(REASON_CONTRACT_VIOLATION, f"Geometria obiektu: {exc}", _failed(provenance)) from exc
                elif len(prop) == 0 and prop.text:
                    attrs[_local(prop.tag)] = prop.text
            if geometry is None or geometry.is_empty or not _in_poland(geometry):
                raise HeritageSourceError(REASON_CONTRACT_VIOLATION, "Obiekt bez geometrii albo poza obszarem Polski.", _failed(provenance))
            gml_id = next((value for key, value in feature.attrib.items() if _local(key) == "id"), "")
            records.append(_record(spec, attrs, gml_id or f"{spec.register_id}:{len(records)}", geometry))
    if not records:
        # Warstwy rejestrowe nie bywają puste (387 i 68 obiektów): pusta odpowiedź to zmiana kontraktu, nie „brak zabytków”.
        raise HeritageSourceError(REASON_CONTRACT_VIOLATION, "Warstwa rejestru nie zawiera obiektów.", _failed(provenance))
    return tuple(records)


class NidWfsVectorAdapter:
    """Port ``HeritageVectorPort``: cała warstwa WFS NID z krótką pamięcią podręczną w procesie."""

    def __init__(self, client: httpx.AsyncClient, base_url: str | None = None) -> None:
        self._client = client
        self._base = (base_url or settings.heritage_wfs_base_url).rstrip("/")

    async def fetch_layer(self, spec: RegisterSpec) -> VectorLayer:
        ttl = settings.heritage_layer_cache_ttl_seconds
        cached = _layer_cache.get(spec.register_id)
        if cached is not None and time.monotonic() - cached[0] < ttl:
            return cached[1]
        lock = _layer_locks.setdefault(spec.register_id, asyncio.Lock())
        async with lock:
            cached = _layer_cache.get(spec.register_id)
            if cached is not None and time.monotonic() - cached[0] < ttl:
                return cached[1]
            params = {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": spec.layer}
            body, provenance = await _get(self._client, f"{self._base}/{spec.service}/service.svc/get", params)
            layer = VectorLayer(parse_wfs_layer(body, spec, provenance), provenance)
            if ttl > 0:
                _layer_cache[spec.register_id] = (time.monotonic(), layer)
            return layer


# --- WMS GetFeatureInfo -------------------------------------------------------------------------------------------


def parse_probe_response(body: bytes, spec: RegisterSpec, provenance: SourceProvenance) -> tuple[HeritageRecord, ...]:
    root = _parse_xml(body, provenance)
    _raise_if_exception(root, provenance)
    if _local(root.tag) != "FeatureCollection":
        raise HeritageSourceError(REASON_INVALID_RESPONSE, "Odpowiedź GetFeatureInfo nie jest kolekcją.", _failed(provenance))
    records: list[HeritageRecord] = []
    for layer in root.iter():
        if _local(layer.tag) != "Layer":
            continue
        attrs = {item.get("Name", ""): (item.text or "") for item in layer if _local(item.tag) == "Attribute"}
        lowered = {key.lower() for key in attrs}
        if not {"inspireid", "sitename"} <= lowered:
            raise HeritageSourceError(REASON_CONTRACT_VIOLATION, "Brak oczekiwanych atrybutów obiektu rejestru.", _failed(provenance))
        records.append(_record(spec, attrs, f"{spec.register_id}:{len(records)}", None))
    return tuple(records)


class NidWmsProbeAdapter:
    """Port ``HeritageProbePort``: GetFeatureInfo WMS 1.3.0 pod punktami działki (okno 20 x 20 m, piksel 1 m)."""

    def __init__(self, client: httpx.AsyncClient, base_url: str | None = None) -> None:
        self._client = client
        self._base = (base_url or settings.heritage_wfs_base_url).rstrip("/")

    async def probe(self, spec: RegisterSpec, points: Sequence[tuple[float, float]]) -> ProbeResult:
        url = f"{self._base}/{spec.service}/service.svc/get"
        semaphore = asyncio.Semaphore(PROBE_CONCURRENCY)

        async def one(x: float, y: float) -> tuple[tuple[HeritageRecord, ...], SourceProvenance]:
            half = PROBE_HALF_WINDOW_M
            params = {
                "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetFeatureInfo", "LAYERS": spec.layer, "QUERY_LAYERS": spec.layer,
                "STYLES": "", "CRS": "EPSG:2180", "BBOX": f"{y - half:.3f},{x - half:.3f},{y + half:.3f},{x + half:.3f}",
                "WIDTH": PROBE_PIXELS, "HEIGHT": PROBE_PIXELS, "I": PROBE_PIXELS // 2, "J": PROBE_PIXELS // 2,
                "INFO_FORMAT": "text/xml", "FEATURE_COUNT": 20,
            }
            async with semaphore:
                body, provenance = await _get(self._client, url, params)
            return parse_probe_response(body, spec, provenance), provenance

        results = await asyncio.gather(*(one(x, y) for x, y in points), return_exceptions=True)
        errors = [item for item in results if isinstance(item, BaseException)]
        if errors:
            first = errors[0]
            if isinstance(first, HeritageSourceError):
                raise first
            raise HeritageSourceError(REASON_INVALID_RESPONSE, type(first).__name__)
        records: dict[str, HeritageRecord] = {}
        last: SourceProvenance | None = None
        for found, provenance in results:  # type: ignore[misc]
            last = provenance
            for record in found:
                records.setdefault(record.feature_id, record)
        if last is None:
            raise HeritageSourceError(REASON_INVALID_RESPONSE, "Brak punktów próbkowania.")
        return ProbeResult(tuple(records.values()), len(points), last)

