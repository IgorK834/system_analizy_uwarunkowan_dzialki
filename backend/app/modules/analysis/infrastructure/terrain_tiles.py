"""Adaptery kafli wysokościowych (BK-801): REST NMT GUGiK ``GetHByPointList``, magazyn dyskowy i kodowanie PNG.

Kontrakt ``GetHByPointList`` sprawdzono realnymi zapytaniami 2026-11-04 (``docs/data_sources/nmt_contracts.md``, sekcja 4):
``GET {nmt}?request=GetHByPointList&list=<N E>,<N E>,…`` w EPSG:2180, **kolejność (northing easting)**, odpowiedź
``<N> <E> <H>`` rozdzielona przecinkami w kolejności zapytania. Limit to długość adresu: 500 punktów o współrzędnych
całkowitych mieści się w żądaniu, 2000 punktów oraz 441 punktów z dziesiętnymi (adres 8,9 tys. znaków) dają HTTP 414.
Dlatego współrzędne są zaokrąglane do 1 m, a punkty dzielone na żądania o adresie do ``MAX_URL_LENGTH`` znaków.
Usługa WCS GRID1 nie odpowiadała tego dnia (puste odpowiedzi), więc kafle nie zależą od niej.

Adapter nie zgaduje: wiersz niedający się sparować z punktem zapytania, nieliczbowa wysokość albo odpowiedź o innej
liczbie wierszy to ``None`` / błąd, nigdy 0 m.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import tempfile
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlsplit

import httpx
from PIL import Image
from pyproj import Transformer

from app.modules.analysis.domain.terrain_tiles import (
    REASON_SOURCE_UNAVAILABLE,
    DemoRegion,
    TerrainTileError,
    TileCoord,
)

logger = logging.getLogger(__name__)

SOURCE_ID: Final[str] = "nmt"
MAX_POINTS_PER_REQUEST: Final[int] = 500
MAX_URL_LENGTH: Final[int] = 7000
MAX_RESPONSE_BYTES: Final[int] = 128 * 1024
_RELEASE_SLUG = re.compile(r"[^A-Za-z0-9._-]+")
_DEMO_REGION_PATH = Path(__file__).resolve().parents[3] / "data" / "terrain_demo_region.json"


def load_demo_region(path: Path | None = None) -> DemoRegion:
    """Wczytuje obwiednie gmin korpusu z pliku danych aplikacji."""
    document: dict[str, Any] = json.loads((path or _DEMO_REGION_PATH).read_text(encoding="utf-8"))
    boxes = tuple(
        (str(item["teryt"]), (float(item["bbox_wgs84"][0]), float(item["bbox_wgs84"][1]),
                              float(item["bbox_wgs84"][2]), float(item["bbox_wgs84"][3])))
        for item in document["communes"]
    )
    return DemoRegion(boxes)


def demo_region_communes(path: Path | None = None) -> list[dict[str, Any]]:
    """Gminy obszaru demonstracyjnego do prezentacji w panelu źródeł (TERYT, nazwa, obwiednia)."""
    document: dict[str, Any] = json.loads((path or _DEMO_REGION_PATH).read_text(encoding="utf-8"))
    return [dict(item) for item in document["communes"]]


class GugikRestElevationSource:
    """Wysokości punktów z REST NMT GUGiK; współrzędne wejściowe EPSG:3857 są przeliczane do EPSG:2180."""

    source_id = SOURCE_ID
    vertical_unit = "m"

    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        parsed = urlsplit(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Adres usługi NMT musi być bezwzględnym URL http(s).")
        self._base_url = base_url if base_url.endswith("/") else base_url + "/"
        self._client = client or httpx.Client(timeout=timeout_seconds, follow_redirects=False)
        self._owns_client = client is None
        self._to_2180 = Transformer.from_crs("EPSG:3857", "EPSG:2180", always_xy=True)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def heights(self, points_3857: Sequence[tuple[float, float]]) -> list[float | None]:
        entries = [self._entry(x, y) for x, y in points_3857]
        result: list[float | None] = []
        for chunk in self._chunks(entries):
            result.extend(self._request(chunk))
        return result

    def _entry(self, x: float, y: float) -> str:
        easting, northing = self._to_2180.transform(x, y)
        return f"{round(northing)}%20{round(easting)}"

    def _chunks(self, entries: Sequence[str]) -> list[list[str]]:
        """Dzieli wpisy tak, by adres żądania nie przekroczył ``MAX_URL_LENGTH`` ani ``MAX_POINTS_PER_REQUEST``."""
        base = len(self._base_url) + len("?request=GetHByPointList&list=")
        chunks: list[list[str]] = []
        current: list[str] = []
        length = base
        for entry in entries:
            added = len(entry) + 1
            if current and (length + added > MAX_URL_LENGTH or len(current) >= MAX_POINTS_PER_REQUEST):
                chunks.append(current)
                current, length = [], base
            current.append(entry)
            length += added
        if current:
            chunks.append(current)
        return chunks

    def _request(self, entries: Sequence[str]) -> list[float | None]:
        url = f"{self._base_url}?request=GetHByPointList&list={','.join(entries)}"
        try:
            response = self._client.get(url)
        except httpx.HTTPError as exc:
            raise TerrainTileError(REASON_SOURCE_UNAVAILABLE, f"Błąd połączenia z usługą NMT: {type(exc).__name__}") from exc
        if response.status_code != 200 or len(response.content) > MAX_RESPONSE_BYTES:
            raise TerrainTileError(REASON_SOURCE_UNAVAILABLE, f"Usługa NMT odpowiedziała HTTP {response.status_code}.")
        return parse_point_list(response.text, len(entries))


def parse_point_list(body: str, expected: int) -> list[float | None]:
    """Parsuje odpowiedź ``GetHByPointList``; liczba wierszy innego rozmiaru niż zapytanie to błąd kontraktu."""
    rows = [row.strip() for row in body.strip().split(",") if row.strip()]
    if len(rows) != expected:
        raise TerrainTileError(REASON_SOURCE_UNAVAILABLE, "Usługa NMT zwróciła inną liczbę punktów niż zapytano.")
    heights: list[float | None] = []
    for row in rows:
        parts = row.split()
        if len(parts) != 3:
            heights.append(None)
            continue
        try:
            heights.append(float(parts[2]))
        except ValueError:
            heights.append(None)
    return heights


def encode_png(rgb: bytes, size: int) -> bytes:
    """PNG RGB ``size × size`` (bez kanału alfa — wartości nie są mieszane z przezroczystością)."""
    if len(rgb) != size * size * 3:
        raise ValueError("Bufor RGB ma nieprawidłowy rozmiar.")
    buffer = io.BytesIO()
    Image.frombytes("RGB", (size, size), rgb).save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def decode_png_rgb(png: bytes) -> tuple[int, int, bytes]:
    """(szerokość, wysokość, bajty RGB) kafla PNG — do kontroli kafli i testów."""
    with Image.open(io.BytesIO(png)) as image:
        rgb = image.convert("RGB")
        return rgb.width, rgb.height, rgb.tobytes()


class DiskTileStore:
    """Kafle PNG na dysku: ``<root>/<release>/<z>/<x>/<y>.png``; inny ``release`` to osobny, nieużywany magazyn."""

    def __init__(self, root: Path, release: str) -> None:
        self._base = root / _RELEASE_SLUG.sub("_", release)
        self._release = release

    @property
    def base(self) -> Path:
        return self._base

    def _path(self, coord: TileCoord) -> Path:
        return self._base / str(coord.z) / str(coord.x) / f"{coord.y}.png"

    def get(self, coord: TileCoord) -> bytes | None:
        try:
            data = self._path(coord).read_bytes()
        except OSError:
            return None
        return data or None

    def put(self, coord: TileCoord, png: bytes) -> None:
        path = self._path(coord)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            manifest = self._base / "manifest.json"
            if not manifest.exists():
                manifest.write_text(
                    json.dumps(
                        {"release": self._release, "source_id": SOURCE_ID, "created_at": datetime.now(timezone.utc).isoformat()},
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
            fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
            with os.fdopen(fd, "wb") as handle:
                handle.write(png)
            os.replace(tmp_name, path)
        except OSError:
            # Magazyn jest optymalizacją: błąd zapisu nie psuje odpowiedzi, kafel zostanie zbudowany ponownie.
            logger.warning("Nie zapisano kafla NMT %s/%s/%s", coord.z, coord.x, coord.y, exc_info=True)


class MemoryTileStore:
    """Magazyn w pamięci (testy i środowiska bez zapisywalnego dysku)."""

    def __init__(self) -> None:
        self._tiles: dict[tuple[int, int, int], bytes] = {}

    def get(self, coord: TileCoord) -> bytes | None:
        return self._tiles.get((coord.z, coord.x, coord.y))

    def put(self, coord: TileCoord, png: bytes) -> None:
        self._tiles[(coord.z, coord.x, coord.y)] = png
