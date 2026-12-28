"""Proxy z cache dla rastrowego podkładu mapy „Mapa” (#343, ADR-047).

Przeglądarka pobiera kafle wyłącznie z własnej domeny (``/api/v1/map/tiles/osm/{z}/{x}/{y}.png``); to backend łączy
się z upstreamem (domyślnie ``tile.openstreetmap.org``, na produkcji może to być komercyjny albo własny dostawca).
Moduł realizuje wymagania polityki użycia kafli OSM:

* ``User-Agent`` identyfikuje aplikację (``BASEMAP_USER_AGENT`` + publiczny adres projektu), bez danych osobowych;
* cache na dysku zgodny z nagłówkami upstreamu: czas ważności = ``Cache-Control: max-age`` (w przedziale z konfiguracji),
  odświeżanie warunkowe (``If-None-Match``), kafel przeterminowany tylko przy awarii upstreamu (``stale-if-error``);
* brak masowego pobierania: kafle są pobierane wyłącznie na żądanie klienta (żadnego prefetchu ani sąsiednich kafli),
  jedno równoległe pobranie na kafel (single-flight), co najwyżej ``BASEMAP_UPSTREAM_MAX_CONCURRENCY`` równoległych
  połączeń oraz budżet ``BASEMAP_UPSTREAM_MAX_PER_MINUTE`` pobrań na minutę (po wyczerpaniu: kafel z cache albo 503);
* brak przekierowań i adresów z danych wejściowych: URL powstaje z zaufanego szablonu i trzech liczb całkowitych.

Cache leży w ``MAP_TILE_CACHE_DIR/osm`` — tym samym katalogu, który czyści retencja (``RETENTION_TILE_CACHE_DAYS``, ADR-042).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import time
import weakref
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import httpx

from app.core.logging import hide_secret_in_http_client_logs
from app.core.settings import Settings, settings
from app.services.wms_tiles import (
    JPEG_SIGNATURE,
    MAX_TILE_BYTES,
    PNG_SIGNATURE,
    InvalidTileCoordinatesError,
    TileCacheStatus,
    TileOutOfCoverageError,
    TileResult,
    WmsTileUnavailableError,
)

logger = logging.getLogger(__name__)

BASEMAP_SOURCE_KEY: Final[str] = "osm"
DEFAULT_UPSTREAM_TEMPLATE: Final[str] = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
_TEMPLATE_FIELDS: Final[re.Pattern[str]] = re.compile(r"\{(\w+)\}")
_MAX_AGE: Final[re.Pattern[str]] = re.compile(r"(?:^|[\s,])max-age\s*=\s*(\d+)", re.IGNORECASE)
_STALE_IF_ERROR: Final[re.Pattern[str]] = re.compile(r"stale-if-error\s*=\s*(\d+)", re.IGNORECASE)


class BasemapConfigurationError(RuntimeError):
    """Nieprawidłowa konfiguracja dostawcy podkładu (``BASEMAP_*``)."""


def validate_upstream_template(template: str, *, has_key: bool) -> None:
    """Szablon musi być HTTPS bez danych logowania i zawierać dokładnie pola ``{z}/{x}/{y}`` (oraz opcjonalnie ``{key}``)."""

    fields = set(_TEMPLATE_FIELDS.findall(template))
    if not {"z", "x", "y"} <= fields or not fields <= {"z", "x", "y", "key"}:
        raise BasemapConfigurationError("BASEMAP_UPSTREAM_URL_TEMPLATE musi zawierać {z}, {x}, {y} (oraz opcjonalnie {key}).")
    if "key" in fields and not has_key:
        raise BasemapConfigurationError("BASEMAP_UPSTREAM_URL_TEMPLATE używa {key}, ale nie ustawiono klucza dostawcy.")
    url = httpx.URL(template.replace("{", "0").replace("}", ""))
    if url.scheme != "https" or url.userinfo or not url.host:
        raise BasemapConfigurationError("BASEMAP_UPSTREAM_URL_TEMPLATE musi być adresem HTTPS bez danych logowania.")


def upstream_host(template: str) -> str:
    return (httpx.URL(template.replace("{", "0").replace("}", "")).host or "").lower()


@dataclass(frozen=True)
class _Meta:
    expires_at: float
    fetched_at: float
    stale_until: float
    upstream_etag: str | None


@dataclass(frozen=True)
class _Cached:
    content: bytes
    meta: _Meta
    etag: str


def parse_cache_control(value: str | None, *, min_ttl: int, max_ttl: int, stale_cap: int) -> tuple[int, int]:
    """Zwraca ``(ttl, stale_if_error)`` w sekundach; brak ``max-age`` daje dolną granicę, ``no-store`` nie jest pomijane."""

    value = value or ""
    match = _MAX_AGE.search(value)
    ttl = int(match.group(1)) if match else min_ttl
    ttl = max(min_ttl, min(ttl, max_ttl))
    stale_match = _STALE_IF_ERROR.search(value)
    stale = int(stale_match.group(1)) if stale_match else stale_cap
    return ttl, max(0, min(stale, stale_cap))


class BasemapTileProxy:
    """Proxy jednego dostawcy kafli z cache plikowym i ochroną upstreamu zgodną z polityką OSM."""

    def __init__(self, config: Settings = settings) -> None:
        self.config = config
        self.cache_dir = Path(config.map_tile_cache_dir) / BASEMAP_SOURCE_KEY
        self.min_zoom = config.basemap_min_zoom
        self.max_zoom = config.basemap_max_zoom
        self._api_key = self._read_api_key()
        hide_secret_in_http_client_logs(self._api_key)
        self._template = config.basemap_upstream_url_template.strip() or DEFAULT_UPSTREAM_TEMPLATE
        validate_upstream_template(self._template, has_key=bool(self._api_key))
        self._client: httpx.AsyncClient | None = None
        # Pętla zdarzeń, w której powstał klient: połączenia httpx są związane z pętlą, więc po zmianie pętli (np. kolejny
        # cykl życia aplikacji w tym samym procesie) stary klient jest porzucany, a nie zamykany w cudzej, zamkniętej pętli.
        self._client_loop: asyncio.AbstractEventLoop | None = None
        self._semaphore = asyncio.Semaphore(config.basemap_upstream_max_concurrency)
        self._locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()
        self._fetch_times: deque[float] = deque()
        # Wersja cache zależy od dostawcy (host + szablon bez klucza), więc zmiana dostawcy nie podaje kafli poprzedniego.
        self._provider_version = hashlib.sha256(self._template.encode("utf-8")).hexdigest()[:12]

    # --- publiczne API -------------------------------------------------------------------------------------------------

    @property
    def user_agent(self) -> str:
        contact = f" (+{self.config.basemap_contact_url})" if self.config.basemap_contact_url else ""
        return f"{self.config.basemap_user_agent}/{self.config.app_version}{contact}"

    async def get_tile(self, z: int, x: int, y: int) -> TileResult:
        self._validate(z, x, y)
        path = self._tile_path(z, x, y)
        now = time.time()
        cached = await asyncio.to_thread(self._read_cached, path, now)
        if cached and now < cached.meta.expires_at:
            return self._result(cached, "HIT", now)

        async with self._lock_for(f"{z}/{x}/{y}"):
            now = time.time()
            cached = await asyncio.to_thread(self._read_cached, path, now)
            if cached and now < cached.meta.expires_at:
                return self._result(cached, "HIT", now)
            try:
                refreshed = await self._fetch(z, x, y, cached)
            except WmsTileUnavailableError:
                if cached:
                    return self._result(cached, "STALE", time.time())
                raise
            return self._result(refreshed, "MISS", time.time())

    def response_headers(self, result: TileResult) -> dict[str, str]:
        browser_ttl = max(0, self.config.basemap_browser_ttl_seconds)
        return {
            "Cache-Control": f"public, max-age={browser_ttl}, stale-if-error={self.config.basemap_stale_if_error_seconds}",
            "ETag": result.etag,
            "Age": str(max(0, result.age_seconds)),
            "X-Tile-Cache": result.cache_status,
        }

    async def aclose(self) -> None:
        client, loop = self._client, self._client_loop
        self._client = None
        self._client_loop = None
        if client is not None and loop is asyncio.get_running_loop():
            await client.aclose()

    # --- wewnętrzne ----------------------------------------------------------------------------------------------------

    def _read_api_key(self) -> str:
        file_path = self.config.basemap_upstream_api_key_file
        if file_path:
            try:
                return Path(file_path).read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise BasemapConfigurationError("Nie można odczytać pliku klucza dostawcy podkładu.") from exc
        return self.config.basemap_upstream_api_key.strip()

    def _validate(self, z: int, x: int, y: int) -> None:
        if z < self.min_zoom or z > self.max_zoom:
            raise InvalidTileCoordinatesError(f"Obsługiwany zakres zoomu podkładu to {self.min_zoom}–{self.max_zoom}.")
        side = 1 << z
        if not (0 <= x < side and 0 <= y < side):
            raise InvalidTileCoordinatesError("Współrzędne kafla są poza siatką zoomu.")

    def _upstream_url(self, z: int, x: int, y: int) -> str:
        return (
            self._template.replace("{z}", str(z))
            .replace("{x}", str(x))
            .replace("{y}", str(y))
            .replace("{key}", self._api_key)
        )

    def _tile_path(self, z: int, x: int, y: int) -> Path:
        return self.cache_dir / self._provider_version / str(z) / str(x) / f"{y}.png"

    @staticmethod
    def _meta_path(path: Path) -> Path:
        return path.with_suffix(".meta.json")

    def _lock_for(self, key: str) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    def _read_cached(self, path: Path, now: float) -> _Cached | None:
        """Kafel wraz z metadanymi; brak/uszkodzenie metadanych albo kafla = brak w cache (nigdy kafel bez nagłówków)."""

        try:
            raw = json.loads(self._meta_path(path).read_text(encoding="utf-8"))
            meta = _Meta(
                expires_at=float(raw["expires_at"]),
                fetched_at=float(raw["fetched_at"]),
                stale_until=float(raw["stale_until"]),
                upstream_etag=raw.get("upstream_etag"),
            )
            content = path.read_bytes()
            stat = path.stat()
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if not content.startswith((PNG_SIGNATURE, JPEG_SIGNATURE)) or now > meta.stale_until:
            return None
        return _Cached(content=content, meta=meta, etag=self._etag(content, stat.st_size))

    @staticmethod
    def _etag(content: bytes, size: int) -> str:
        return f'"{hashlib.sha256(content).hexdigest()[:24]}-{size}"'

    @staticmethod
    def _write_atomic(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
        try:
            temporary.write_bytes(content)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def _store(self, path: Path, content: bytes, meta: _Meta) -> None:
        self._write_atomic(path, content)
        self._write_atomic(
            self._meta_path(path),
            json.dumps(
                {
                    "expires_at": meta.expires_at,
                    "fetched_at": meta.fetched_at,
                    "stale_until": meta.stale_until,
                    "upstream_etag": meta.upstream_etag,
                }
            ).encode("utf-8"),
        )

    def _result(self, cached: _Cached, status: TileCacheStatus, now: float) -> TileResult:
        return TileResult(
            content=cached.content,
            etag=cached.etag,
            cache_status=status,
            age_seconds=max(0, int(now - cached.meta.fetched_at)),
        )

    def _take_budget(self) -> bool:
        now = time.monotonic()
        while self._fetch_times and now - self._fetch_times[0] >= 60.0:
            self._fetch_times.popleft()
        if len(self._fetch_times) >= self.config.basemap_upstream_max_per_minute:
            return False
        self._fetch_times.append(now)
        return True

    def _get_client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if self._client is not None and self._client_loop is not loop:
            self._client = None  # klient z innej (być może zamkniętej) pętli — jego połączeń nie da się tu użyć ani zamknąć
        if self._client is None:
            self._client_loop = loop
            timeout = self.config.basemap_upstream_timeout_seconds
            connections = self.config.basemap_upstream_max_concurrency
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(timeout, connect=self.config.map_tile_upstream_connect_timeout_seconds),
                follow_redirects=False,
                limits=httpx.Limits(max_connections=connections, max_keepalive_connections=connections),
                headers={"User-Agent": self.user_agent, "Accept": "image/png,image/jpeg"},
            )
        return self._client

    async def _fetch(self, z: int, x: int, y: int, cached: _Cached | None) -> _Cached:
        if not self._take_budget():
            logger.warning("basemap_upstream_budget_exhausted z=%s", z)
            raise WmsTileUnavailableError("Wyczerpano budżet pobrań podkładu z upstreamu.")
        headers = {"If-None-Match": cached.meta.upstream_etag} if cached and cached.meta.upstream_etag else {}
        try:
            async with self._semaphore:
                response = await self._get_client().get(self._upstream_url(z, x, y), headers=headers)
        except asyncio.CancelledError:
            raise
        except httpx.HTTPError as exc:
            # Adres z kluczem dostawcy nie trafia do logów: tylko typ błędu.
            logger.warning("basemap_upstream_failed z=%s error_type=%s", z, type(exc).__name__)
            raise WmsTileUnavailableError("Dostawca kafli podkładu jest niedostępny.") from exc

        now = time.time()
        path = self._tile_path(z, x, y)
        ttl, stale = parse_cache_control(
            response.headers.get("cache-control"),
            min_ttl=self.config.basemap_cache_min_ttl_seconds,
            max_ttl=self.config.basemap_cache_max_ttl_seconds,
            stale_cap=self.config.basemap_stale_if_error_seconds,
        )
        if response.status_code == 304 and cached:
            meta = _Meta(now + ttl, now, now + ttl + stale, cached.meta.upstream_etag)
            await asyncio.to_thread(self._store, path, cached.content, meta)
            return _Cached(cached.content, meta, cached.etag)
        if response.status_code == 404:
            raise TileOutOfCoverageError("Dostawca nie publikuje tego kafla.")
        content = response.content
        if response.status_code != 200 or not content.startswith((PNG_SIGNATURE, JPEG_SIGNATURE)) or len(content) > MAX_TILE_BYTES:
            logger.warning("basemap_upstream_bad_response z=%s status=%s", z, response.status_code)
            raise WmsTileUnavailableError("Dostawca kafli podkładu zwrócił niepoprawną odpowiedź.")
        meta = _Meta(now + ttl, now, now + ttl + stale, response.headers.get("etag"))
        await asyncio.to_thread(self._store, path, content, meta)
        logger.info("basemap_tile_cache_miss z=%s x=%s y=%s ttl=%s", z, x, y, ttl)
        return _Cached(content, meta, self._etag(content, len(content)))


_proxy: BasemapTileProxy | None = None


def get_basemap_proxy() -> BasemapTileProxy:
    """Leniwy singleton (konfiguracja jest sprawdzana przy pierwszym kafelku, błąd daje 503, nie awarię startu)."""

    global _proxy
    if _proxy is None:
        _proxy = BasemapTileProxy()
    return _proxy


async def close_basemap_proxy() -> None:
    global _proxy
    if _proxy is not None:
        await _proxy.aclose()
        _proxy = None
