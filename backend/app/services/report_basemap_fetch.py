"""Pobranie podkładu ortofoto do raportu przy zapisie analizy (#334, ADR-039, decyzja właściciela D-01).

Jedyne miejsce raportu, które sięga do sieci — i robi to **przy zamrażaniu snapshotu**, nie przy renderowaniu PDF:

1. z kadru mapy (``frame``, EPSG:2180) wyznaczany jest zoom i zestaw kafli WMTS (siatka EPSG:3857) — bez więcej niż
   ``report_map_basemap_max_tiles`` kafli (uprzejmość wobec usługi publicznej: kafle idą przez ``WmsTileProxy`` z cache);
2. kafle są zszywane w mozaikę i **przeliczane do EPSG:2180** siatką czworokątów (``Image.MESH``, interpolacja
   dwuliniowa) — obliczenia nadal są w 2180, WMTS służy wyłącznie jako obraz;
3. wynik to PNG z SHA-256, zasięgiem, układem, zoomem, licencją, atrybucją i datą pobrania (``reference`` w
   ``render_config.basemap`` snapshotu), a same bajty trafiają do ``analyses.report_basemap_png``.

Raport nigdy nie pobiera kafli: gdy pobranie się nie udało, ``reference`` ma ``mode=unavailable`` z kodem powodu, mapy
rysują się na neutralnym tle, a raport mówi o tym wprost (nie ma cichego braku). Źródło musi mieć w katalogu
``allowed_for_report: true`` — bez tego podkład nie jest pobierany (``mode=neutral``, ``reason_code=not_allowed``).

Moduł jest asynchroniczny (``WmsTileProxy.get_tile``), a część obliczeniowa (zoom, zszywanie, reprojekcja) czysta i
deterministyczna: te same kafle dają te same bajty PNG w tym samym środowisku (Pillow + PROJ).
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Final, Protocol

from PIL import Image
from pyproj import Transformer

from app.core.data_sources import CatalogError, SourceNotFoundError, get_catalog
from app.core.settings import settings

logger = logging.getLogger(__name__)

BASEMAP_SOURCE_ID: Final[str] = "orto_wmts"
BASEMAP_TILE_SOURCE_KEY: Final[str] = "orto"
STORE_ANALYSIS: Final[str] = "analysis"
TILE_SIZE_PX: Final[int] = 256
WEB_MERCATOR_HALF_WORLD_M: Final[float] = 20_037_508.342789244
MESH_CELLS: Final[int] = 16
MAX_FETCH_CONCURRENCY: Final[int] = 4

# Kody powodu braku podkładu (``reference.reason_code``) i ich opisy w raporcie.
REASON_DISABLED: Final[str] = "disabled"
REASON_NOT_ALLOWED: Final[str] = "not_allowed"
REASON_NO_COVERAGE: Final[str] = "no_coverage"
REASON_UNAVAILABLE: Final[str] = "source_unavailable"
REASON_INVALID: Final[str] = "invalid_tiles"
REASON_FRAME: Final[str] = "frame_not_covered"
REASON_LABELS: Final[dict[str, str]] = {
    REASON_DISABLED: "pobieranie podkładu jest wyłączone w konfiguracji",
    REASON_NOT_ALLOWED: "katalog źródeł nie zezwala na użycie ortofotomapy w raporcie",
    REASON_NO_COVERAGE: "ortofotomapa nie obejmuje obszaru działki",
    REASON_UNAVAILABLE: "usługa ortofotomapy była niedostępna albo przekroczono limit czasu",
    REASON_INVALID: "usługa zwróciła nieprawidłowe kafle",
    REASON_FRAME: "zapisany podkład nie obejmuje kadru mapy",
}

_TO_3857 = Transformer.from_crs("EPSG:2180", "EPSG:3857", always_xy=True)
_TO_4326 = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)


class TileLike(Protocol):
    content: bytes


TileGetter = Callable[[int, int, int], Awaitable[TileLike]]


@dataclass(frozen=True)
class ReportBasemap:
    """Wynik pobrania podkładu: opis do snapshotu i (przy sukcesie) bajty PNG."""

    reference: dict[str, Any]
    png: bytes | None = None
    tiles: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    @property
    def used(self) -> bool:
        return self.png is not None


def neutral_reference(reason_code: str) -> dict[str, Any]:
    return {"mode": "neutral", "reason_code": reason_code}


def _unavailable(reason_code: str, attempted_at: datetime) -> ReportBasemap:
    return ReportBasemap(
        reference={
            "mode": "unavailable",
            "source_id": BASEMAP_SOURCE_ID,
            "reason_code": reason_code,
            "attempted_at": _iso(attempted_at),
        }
    )


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


# --- Siatka kafli ----------------------------------------------------------------------------------------------


def tile_resolution_m(zoom: int) -> float:
    """Rozmiar piksela kafla w jednostkach EPSG:3857 (nie w metrach terenu)."""
    return 2.0 * WEB_MERCATOR_HALF_WORLD_M / ((1 << zoom) * TILE_SIZE_PX)


def frame_corners_3857(frame: Mapping[str, float], *, samples: int = 8) -> list[tuple[float, float]]:
    """Punkty brzegu kadru EPSG:2180 przeliczone do EPSG:3857 (brzeg, nie tylko narożniki — kadr jest obrócony)."""
    xs: list[float] = []
    ys: list[float] = []
    for i in range(samples + 1):
        t = i / samples
        x = frame["min_x"] + t * (frame["max_x"] - frame["min_x"])
        y = frame["min_y"] + t * (frame["max_y"] - frame["min_y"])
        xs += [x, x, frame["min_x"], frame["max_x"]]
        ys += [frame["min_y"], frame["max_y"], y, y]
    px, py = _TO_3857.transform(xs, ys)
    return list(zip(px, py))


def tile_range(frame: Mapping[str, float], zoom: int) -> tuple[int, int, int, int]:
    """Zakres kafli ``(x0, y0, x1, y1)`` obejmujący kadr (z zapasem 2 px na interpolację)."""
    points = frame_corners_3857(frame)
    res = tile_resolution_m(zoom)
    margin = 2.0 * res
    min_x = min(p[0] for p in points) - margin
    max_x = max(p[0] for p in points) + margin
    min_y = min(p[1] for p in points) - margin
    max_y = max(p[1] for p in points) + margin
    span = (1 << zoom) * TILE_SIZE_PX * res
    last = (1 << zoom) - 1

    def column(value: float) -> int:
        return min(last, max(0, int(math.floor((value + WEB_MERCATOR_HALF_WORLD_M) / span * (1 << zoom)))))

    def row(value: float) -> int:
        return min(last, max(0, int(math.floor((WEB_MERCATOR_HALF_WORLD_M - value) / span * (1 << zoom)))))

    return column(min_x), row(max_y), column(max_x), row(min_y)


def choose_zoom(frame: Mapping[str, float], *, min_zoom: int, max_zoom: int, max_tiles: int) -> tuple[int, int, int, int, int]:
    """Zoom ``(z, x0, y0, x1, y1)``: najmniejszy dający rozdzielczość nie gorszą niż piksel mapy, ≤ ``max_tiles`` kafli.

    Rozdzielczość terenowa kafla to ``res × cos(φ)`` (EPSG:3857 rozciąga skalę); górną granicą jest ``max_zoom``
    źródła, a dolną liczba kafli — kadr duży wymusza niższy zoom, nie więcej żądań.
    """
    center_x = (frame["min_x"] + frame["max_x"]) / 2.0
    center_y = (frame["min_y"] + frame["max_y"]) / 2.0
    _, lat = _TO_4326.transform(center_x, center_y)
    cos_lat = math.cos(math.radians(lat))
    wanted = frame["meters_per_pixel"]
    needed = math.ceil(math.log2(2.0 * WEB_MERCATOR_HALF_WORLD_M * cos_lat / (TILE_SIZE_PX * wanted)))
    zoom = max(min_zoom, min(max_zoom, needed))
    while True:
        x0, y0, x1, y1 = tile_range(frame, zoom)
        if (x1 - x0 + 1) * (y1 - y0 + 1) <= max_tiles or zoom <= min_zoom:
            return zoom, x0, y0, x1, y1
        zoom -= 1


# --- Zszywanie i reprojekcja -----------------------------------------------------------------------------------


class TileDecodeError(ValueError):
    """Kafel nie jest poprawnym obrazem."""


class TileTransparentError(ValueError):
    """Kafel jest w całości przezroczysty (poza zasięgiem usługi)."""


def decode_tile(content: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(content))
        image.load()
    except (OSError, ValueError) as exc:
        raise TileDecodeError("Kafel nie jest obrazem.") from exc
    if image.width != TILE_SIZE_PX or image.height != TILE_SIZE_PX:
        raise TileDecodeError("Kafel ma nieoczekiwany rozmiar.")
    if image.mode in {"RGBA", "LA", "P"}:
        rgba = image.convert("RGBA")
        if rgba.getchannel("A").getextrema()[1] == 0:
            raise TileTransparentError("Kafel jest przezroczysty.")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def stitch_and_reproject(
    tiles: Mapping[tuple[int, int], Image.Image],
    *,
    zoom: int,
    frame: Mapping[str, float],
    tile_x0: int,
    tile_y0: int,
    tile_x1: int,
    tile_y1: int,
    out_size: tuple[int, int],
) -> Image.Image:
    """Mozaika kafli → obraz w siatce kadru EPSG:2180 (``out_size`` px), deterministyczna."""
    columns = tile_x1 - tile_x0 + 1
    rows = tile_y1 - tile_y0 + 1
    mosaic = Image.new("RGB", (columns * TILE_SIZE_PX, rows * TILE_SIZE_PX), (255, 255, 255))
    for (tx, ty), image in tiles.items():
        mosaic.paste(image, ((tx - tile_x0) * TILE_SIZE_PX, (ty - tile_y0) * TILE_SIZE_PX))
    res = tile_resolution_m(zoom)
    mosaic_left = -WEB_MERCATOR_HALF_WORLD_M + tile_x0 * TILE_SIZE_PX * res
    mosaic_top = WEB_MERCATOR_HALF_WORLD_M - tile_y0 * TILE_SIZE_PX * res
    width, height = out_size
    frame_w = frame["max_x"] - frame["min_x"]
    frame_h = frame["max_y"] - frame["min_y"]

    # Narożniki komórek siatki MESH w pikselach wyniku → współrzędne w mozaice.
    us = [round(width * i / MESH_CELLS) for i in range(MESH_CELLS + 1)]
    vs = [round(height * j / MESH_CELLS) for j in range(MESH_CELLS + 1)]
    xs: list[float] = []
    ys: list[float] = []
    for v in vs:
        for u in us:
            xs.append(frame["min_x"] + u / width * frame_w)
            ys.append(frame["max_y"] - v / height * frame_h)
    gx, gy = _TO_3857.transform(xs, ys)
    source = [((x - mosaic_left) / res, (mosaic_top - y) / res) for x, y in zip(gx, gy)]
    stride = len(us)
    mesh: list[tuple[tuple[int, int, int, int], tuple[float, ...]]] = []
    for j in range(MESH_CELLS):
        for i in range(MESH_CELLS):
            box = (us[i], vs[j], us[i + 1], vs[j + 1])
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            nw, ne = source[j * stride + i], source[j * stride + i + 1]
            sw, se = source[(j + 1) * stride + i], source[(j + 1) * stride + i + 1]
            mesh.append((box, (*nw, *sw, *se, *ne)))
    return mosaic.transform((width, height), Image.Transform.MESH, mesh, resample=Image.Resampling.BILINEAR)


def output_size(frame: Mapping[str, float], zoom: int) -> tuple[int, int]:
    """Rozmiar artefaktu: natywna rozdzielczość kafla, nie większa niż kadr mapy (bez sztucznego powiększania)."""
    center_x = (frame["min_x"] + frame["max_x"]) / 2.0
    center_y = (frame["min_y"] + frame["max_y"]) / 2.0
    _, lat = _TO_4326.transform(center_x, center_y)
    ground = tile_resolution_m(zoom) * math.cos(math.radians(lat))
    width = min(int(frame["width_px"]), max(64, round((frame["max_x"] - frame["min_x"]) / ground)))
    height = min(int(frame["height_px"]), max(64, round((frame["max_y"] - frame["min_y"]) / ground)))
    return width, height


# --- Pobranie --------------------------------------------------------------------------------------------------


def _catalog_entry() -> Any | None:
    try:
        entry = get_catalog().get(BASEMAP_SOURCE_ID)
    except (CatalogError, SourceNotFoundError):
        logger.warning("report_basemap_catalog_unavailable")
        return None
    return entry if entry.allowed_for_report else None


def _default_tile_getter() -> tuple[TileGetter, int, int]:
    from app.services.wms_tiles import wms_tile_registry

    proxy = wms_tile_registry.get(BASEMAP_TILE_SOURCE_KEY)
    return proxy.get_tile, proxy.source.min_zoom, proxy.source.max_zoom


async def fetch_report_basemap(
    frame: Mapping[str, float],
    *,
    get_tile: TileGetter | None = None,
    min_zoom: int = 0,
    max_zoom: int = 19,
    now: datetime | None = None,
) -> ReportBasemap:
    """Pobiera, zszywa i przelicza podkład dla kadru; nigdy nie zgłasza wyjątku (błąd = ``mode=unavailable``)."""
    from app.services.wms_tiles import TileOutOfCoverageError

    attempted_at = now or datetime.now(timezone.utc)
    entry = _catalog_entry()
    if entry is None:
        return ReportBasemap(reference=neutral_reference(REASON_NOT_ALLOWED))
    try:
        if get_tile is None:
            get_tile, min_zoom, max_zoom = _default_tile_getter()
        zoom, x0, y0, x1, y1 = choose_zoom(
            frame, min_zoom=min_zoom, max_zoom=max_zoom, max_tiles=settings.report_map_basemap_max_tiles
        )
        coordinates = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]
        semaphore = asyncio.Semaphore(MAX_FETCH_CONCURRENCY)

        async def one(x: int, y: int) -> tuple[int, int, bytes]:
            async with semaphore:
                result = await get_tile(zoom, x, y)
            return x, y, bytes(result.content)

        raw = await asyncio.wait_for(
            asyncio.gather(*(one(x, y) for x, y in coordinates)),
            timeout=settings.report_map_basemap_timeout_seconds,
        )
        decoded: dict[tuple[int, int], Image.Image] = {}
        tile_records: list[dict[str, Any]] = []
        for x, y, content in raw:
            decoded[(x, y)] = decode_tile(content)
            tile_records.append({"z": zoom, "x": x, "y": y, "sha256": hashlib.sha256(content).hexdigest()})
        size = output_size(frame, zoom)
        image = stitch_and_reproject(
            decoded, zoom=zoom, frame=frame, tile_x0=x0, tile_y0=y0, tile_x1=x1, tile_y1=y1, out_size=size
        )
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=False)
        png = buffer.getvalue()
    except TileOutOfCoverageError:
        return _unavailable(REASON_NO_COVERAGE, attempted_at)
    except TileTransparentError:
        return _unavailable(REASON_NO_COVERAGE, attempted_at)
    except TileDecodeError:
        return _unavailable(REASON_INVALID, attempted_at)
    except Exception:  # noqa: BLE001 - podkład jest opcjonalną prezentacją; błąd = jawny brak, nigdy wyjątek analizy
        logger.warning("report_basemap_fetch_failed", exc_info=True)
        return _unavailable(REASON_UNAVAILABLE, attempted_at)
    reference = {
        "mode": "artifact",
        "store": STORE_ANALYSIS,
        "sha256": hashlib.sha256(png).hexdigest(),
        "bbox": [float(frame["min_x"]), float(frame["min_y"]), float(frame["max_x"]), float(frame["max_y"])],
        "crs": "EPSG:2180",
        "width_px": size[0],
        "height_px": size[1],
        "source_id": BASEMAP_SOURCE_ID,
        "protocol": "WMTS",
        "tile_matrix_set": "EPSG:3857",
        "zoom": zoom,
        "tile_count": len(tile_records),
        "tiles": sorted(tile_records, key=lambda item: (item["y"], item["x"])),
        "license": str(entry.report_basis).strip(),
        "attribution": str(entry.report_attribution).strip(),
        "fetched_at": _iso(attempted_at),
    }
    return ReportBasemap(reference=reference, png=png, tiles=tuple(tile_records))


def basemap_from_stored(reference: Mapping[str, Any] | None, png: bytes | None, frame: Mapping[str, float]) -> ReportBasemap | None:
    """Ponowne użycie zapisanego podkładu (wznowienie analizy): tylko gdy nadal obejmuje cały kadr."""
    if not reference or reference.get("mode") != "artifact" or reference.get("store") != STORE_ANALYSIS or not png:
        return None
    if hashlib.sha256(png).hexdigest() != reference.get("sha256"):
        return None
    min_x, min_y, max_x, max_y = (float(item) for item in reference["bbox"])
    if not (
        min_x <= frame["min_x"] + 1e-6
        and min_y <= frame["min_y"] + 1e-6
        and max_x >= frame["max_x"] - 1e-6
        and max_y >= frame["max_y"] - 1e-6
    ):
        return None
    return ReportBasemap(reference=dict(reference), png=png)


async def prefetch_report_basemap(response: Any, parcel_geometry: Any) -> ReportBasemap | None:
    """Podkład dla analizy przed zapisem; ``None`` gdy funkcja jest wyłączona (snapshot zapisze powód ``disabled``)."""
    from app.services.report_map_snapshot import compute_report_frame

    if not settings.report_map_basemap_enabled:
        return None
    try:
        frame = compute_report_frame(response, parcel_geometry)
    except Exception:  # noqa: BLE001 - brak kadru to brak mapy, nie błąd analizy
        logger.warning("report_basemap_frame_failed", exc_info=True)
        return None
    return await fetch_report_basemap(frame)


def describe_reference(reference: Mapping[str, Any] | None, *, note: str | None = None) -> str | None:
    """Zdanie o braku podkładu dla raportu (``None`` — podkład użyty).

    ``note`` to adnotacja renderera, gdy zapisany artefakt istnieje w snapshocie, ale nie dało się go odczytać
    (brak pliku, inny SHA-256) — wtedy brak podkładu też jest nazwany wprost.
    """
    if note and reference and reference.get("mode") == "artifact":
        return note
    if not reference:
        return "neutralne tło (zapis analizy nie zawiera podkładu)"
    mode = reference.get("mode")
    if mode == "artifact":
        return None
    reason = REASON_LABELS.get(str(reference.get("reason_code")), "powód nieustalony")
    if mode == "unavailable":
        return f"brak podkładu ortofotomapy — nie pobrano go przy zapisie analizy ({reason})"
    return f"neutralne tło — {reason}" if reference.get("reason_code") else "neutralne tło (zapis analizy nie zawiera podkładu)"


__all__: Sequence[str] = (
    "ReportBasemap",
    "basemap_from_stored",
    "choose_zoom",
    "describe_reference",
    "fetch_report_basemap",
    "prefetch_report_basemap",
)
