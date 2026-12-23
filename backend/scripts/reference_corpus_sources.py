"""Wspólne funkcje narzędzi rozszerzenia korpusu referencyjnego (AU-608, #359).

Niezależne od kodu aplikacji: tylko biblioteka standardowa, Shapely, pyproj, ``curl`` i bezpieczny parser XML
(``app.shared.safe_xml``, bez logiki domenowej). Geometrie GML są czytane tutaj od nowa, żeby wartości oczekiwane
nie pochodziły z adapterów, które mają sprawdzać. Weryfikacja TLS jest zawsze włączona (systemowy magazyn CA).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from shapely.geometry import MultiPolygon, Point, Polygon  # noqa: E402
from shapely.geometry.base import BaseGeometry  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from app.shared.safe_xml import fromstring_safe  # noqa: E402

ULDK_URL = "https://uldk.gugik.gov.pl/"
RU_POG_WFS = "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-pog/wfs"
RU_PUBLISHED = "https://rejestr-urbanistyczny.gov.pl/api/public/published/query"
KIMPZP_URL = "https://mapy.geoportal.gov.pl/wss/ext/KrajowaIntegracjaMiejscowychPlanowZagospodarowaniaPrzestrzennego"
ISOK_URL = "https://wody.isok.gov.pl/wss/INSPIRE/INSPIRE_NZ_HY_MZPMRP_WFS"
GDOS_URL = "https://sdi.gdos.gov.pl/wfs"
NMT_URL = "https://services.gugik.gov.pl/nmt/"
ALLOWED_HOSTS = frozenset(
    urlsplit(url).hostname for url in (ULDK_URL, RU_POG_WFS, KIMPZP_URL, ISOK_URL, GDOS_URL, NMT_URL)
)
USER_AGENT = "parcel-corpus-capture/1.0"
PAUSE_SECONDS = 1.3
_last_request: dict[str, float] = {}


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch(
    cache: Path, url: str, params: dict[str, str] | None = None, *, retries: int = 3, timeout: int = 120
) -> tuple[dict, bytes]:
    """GET przez ``curl`` z pamięcią na dysku; udane odpowiedzi (HTTP 200) nie są pobierane ponownie.

    Zwraca (metadane, treść). Metadane: ``url``, ``status``, ``captured_at``, ``sha256``, ``bytes``. Porażka nie jest
    zamieniana na pustą odpowiedź — wywołujący musi sprawdzić ``status``.
    """
    if params:
        url = f"{url}?{urlencode(params)}"
    host = urlsplit(url).hostname
    if host not in ALLOWED_HOSTS:
        raise ValueError(f"Host spoza allowlisty: {host}")
    cache.mkdir(parents=True, exist_ok=True)
    key = sha256(url.encode())[:24]
    body, meta_path = cache / f"{key}.bin", cache / f"{key}.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
        if meta["status"] == 200:
            return meta, body.read_bytes()
    status = 0
    for attempt in range(retries):
        wait = PAUSE_SECONDS - (time.monotonic() - _last_request.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        result = subprocess.run(
            ["curl", "-sS", "-m", str(timeout), "-A", USER_AGENT, "-o", str(body), "-w", "%{http_code}", url],
            capture_output=True,
            text=True,
            check=False,
        )
        _last_request[host] = time.monotonic()
        status = int(result.stdout) if result.stdout.isdigit() and result.returncode == 0 else 0
        if status == 200:
            break
        if attempt < retries - 1:
            time.sleep(10 * (attempt + 1))
    data = body.read_bytes() if body.exists() else b""
    meta = {"url": url, "status": status, "captured_at": now(), "sha256": sha256(data), "bytes": len(data)}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False))
    return meta, data


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


# URN i forma HTTP wymuszają kolejność osi rejestru EPSG: dla 2180 (północ, wschód).
_AXIS_NORTH_FIRST = re.compile(r"(urn:ogc:def:crs:EPSG|opengis\.net/def/crs/EPSG)", re.IGNORECASE)


def _positions(element: ElementTree.Element, swap: bool) -> list[tuple[float, float]]:
    values: list[float] = []
    for node in element.iter():
        if local(node.tag) in {"posList", "pos"} and node.text:
            values.extend(float(value) for value in node.text.split())
    pairs = list(zip(values[0::2], values[1::2], strict=True))
    return [(y, x) for x, y in pairs] if swap else pairs


def parse_geometry(feature: ElementTree.Element, default_srs: str | None = None) -> BaseGeometry | None:
    """Geometria obiektu GML 3.2 w EPSG:2180 w kolejności (wschód, północ); inny CRS jest błędem."""
    srs = next((node.get("srsName") for node in feature.iter() if node.get("srsName")), default_srs)
    polygons: list[Polygon] = []
    points: list[Point] = []
    for node in feature.iter():
        name = local(node.tag)
        node_srs = node.get("srsName") or srs
        if name in {"Polygon", "PolygonPatch"}:
            if node_srs is None or "2180" not in node_srs:
                raise ValueError(f"Nieoczekiwany układ geometrii: {node_srs!r}")
            swap = bool(_AXIS_NORTH_FIRST.search(node_srs))
            exterior = [child for child in node if local(child.tag) == "exterior"]
            if not exterior:
                continue
            holes = [_positions(child, swap) for child in node if local(child.tag) == "interior"]
            polygons.append(Polygon(_positions(exterior[0], swap), [hole for hole in holes if len(hole) >= 4]))
        elif name == "Point" and node_srs and "2180" in node_srs:
            swap = bool(_AXIS_NORTH_FIRST.search(node_srs))
            points.extend(Point(pair) for pair in _positions(node, swap))
    if polygons:
        parts = [polygon if polygon.is_valid else polygon.buffer(0) for polygon in polygons]
        flat: list[Polygon] = []
        for part in parts:
            flat.extend(part.geoms if isinstance(part, MultiPolygon) else [part])
        return unary_union(flat)
    return unary_union(points) if points else None


def wfs_features(data: bytes) -> tuple[list[tuple[str, ElementTree.Element]], int | None]:
    """(nazwa typu, element obiektu) dla każdego ``wfs:member``; ``ExceptionReport`` jest błędem, nie pustką."""
    root = fromstring_safe(data)
    if "Exception" in local(root.tag):
        raise ValueError("Usługa zwróciła ExceptionReport: " + " ".join(root.itertext())[:200])
    if local(root.tag) != "FeatureCollection":
        raise ValueError(f"Nieoczekiwany korzeń odpowiedzi: {local(root.tag)}")
    matched = root.get("numberMatched")
    features = [
        (local(child.tag), child)
        for member in root
        if local(member.tag) == "member"
        for child in member
    ]
    return features, int(matched) if matched and matched.isdigit() else None
