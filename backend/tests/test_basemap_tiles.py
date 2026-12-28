"""#343 (ADR-047): proxy z cache podkładu „Mapa” zgodny z polityką użycia kafli OSM.

Kafel i nagłówki pochodzą z rzeczywistej odpowiedzi ``tile.openstreetmap.org`` zamrożonej 2026-12-20
(``tests/fixtures/source_contracts/osm_tile_krakow_z14.*``). Żaden test nie łączy się z siecią (``respx``).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.core.settings import Settings, settings
from app.main import app
from app.routers.map_tiles import _get_basemap_proxy
from app.services import basemap_tiles
from app.services.basemap_tiles import (
    BasemapConfigurationError,
    BasemapTileProxy,
    parse_cache_control,
    upstream_host,
    validate_upstream_template,
)
from app.services.wms_tiles import InvalidTileCoordinatesError, TileOutOfCoverageError, WmsTileUnavailableError

FIXTURES = Path(__file__).parent / "fixtures" / "source_contracts"
TILE = (FIXTURES / "osm_tile_krakow_z14.png").read_bytes()
FROZEN = json.loads((FIXTURES / "osm_tile_krakow_z14.headers.json").read_text(encoding="utf-8"))["headers"]
Z, X, Y = 14, 8816, 5684
URL = f"https://tile.openstreetmap.org/{Z}/{X}/{Y}.png"
UPSTREAM_HEADERS = {k: v for k, v in FROZEN.items() if k in {"etag", "cache-control", "content-type"}}


def _settings(cache_dir: Path, **updates: object) -> Settings:
    values: dict[str, object] = {"map_tile_cache_dir": str(cache_dir), "map_tile_upstream_connect_timeout_seconds": 0.5}
    values.update(updates)
    return Settings(_env_file=None, **values)


def _proxy(tmp_path: Path, **updates: object) -> BasemapTileProxy:
    return BasemapTileProxy(_settings(tmp_path, **updates))


def _ok() -> httpx.Response:
    return httpx.Response(200, content=TILE, headers=UPSTREAM_HEADERS)


def _expire(proxy: BasemapTileProxy, *, stale_until: float | None = None) -> None:
    meta = proxy._meta_path(proxy._tile_path(Z, X, Y))
    data = json.loads(meta.read_text(encoding="utf-8"))
    data["expires_at"] = time.time() - 1
    if stale_until is not None:
        data["stale_until"] = stale_until
    meta.write_text(json.dumps(data), encoding="utf-8")


# --- Cache-Control -------------------------------------------------------------------------------------------------


def test_frozen_osm_headers_are_parsed_as_the_policy_requires() -> None:
    ttl, stale = parse_cache_control(FROZEN["cache-control"], min_ttl=3600, max_ttl=604_800, stale_cap=604_800)
    assert (ttl, stale) == (19_792, 604_800)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (None, (3600, 100)),
        ("public", (3600, 100)),
        ("max-age=10", (3600, 100)),
        ("max-age=99999999", (7200, 100)),
        ("max-age=5000, stale-if-error=30", (5000, 30)),
        ("MAX-AGE=5000, stale-if-error=999999", (5000, 100)),
    ],
)
def test_ttl_is_clamped_to_the_configured_range(header: str | None, expected: tuple[int, int]) -> None:
    assert parse_cache_control(header, min_ttl=3600, max_ttl=7200, stale_cap=100) == expected


# --- polityka: identyfikacja, cache, brak prefetchu ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_miss_then_hit_sends_one_identified_request_and_nothing_else(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path, basemap_user_agent="dzialki-test", basemap_contact_url="https://dzialki.example.pl")
    with respx.mock(assert_all_called=True) as router:
        route = router.get(URL).mock(return_value=_ok())
        first = await proxy.get_tile(Z, X, Y)
        second = await proxy.get_tile(Z, X, Y)
        assert route.call_count == 1, "drugie żądanie ma wyjść z cache"
        assert len(router.calls) == 1, "żadnego prefetchu sąsiednich kafli"
    assert (first.cache_status, second.cache_status) == ("MISS", "HIT")
    assert first.content == second.content == TILE and first.etag == second.etag
    user_agent = route.calls[0].request.headers["user-agent"]
    assert user_agent.startswith("dzialki-test/") and "https://dzialki.example.pl" in user_agent
    assert "@" not in user_agent, "User-Agent nie może zawierać adresu e-mail ani danych osobowych"
    await proxy.aclose()


@pytest.mark.asyncio
async def test_expired_tile_is_revalidated_with_if_none_match_and_304_keeps_it(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path)
    with respx.mock() as router:
        route = router.get(URL).mock(side_effect=[_ok(), httpx.Response(304, headers={"cache-control": "max-age=7200"})])
        await proxy.get_tile(Z, X, Y)
        _expire(proxy)
        again = await proxy.get_tile(Z, X, Y)
        assert route.call_count == 2
        assert route.calls[1].request.headers["if-none-match"] == FROZEN["etag"]
    assert again.content == TILE
    refreshed = json.loads(proxy._meta_path(proxy._tile_path(Z, X, Y)).read_text(encoding="utf-8"))
    assert refreshed["expires_at"] > time.time() + 3000
    await proxy.aclose()


@pytest.mark.asyncio
async def test_upstream_failure_serves_the_stale_tile_but_never_invents_one(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path)
    with respx.mock() as router:
        router.get(URL).mock(side_effect=[_ok(), httpx.ConnectError("boom")])
        router.get(f"https://tile.openstreetmap.org/{Z}/{X}/{Y + 1}.png").mock(side_effect=httpx.ConnectError("boom"))
        await proxy.get_tile(Z, X, Y)
        _expire(proxy)
        stale = await proxy.get_tile(Z, X, Y)
        assert stale.cache_status == "STALE" and stale.content == TILE
        with pytest.raises(WmsTileUnavailableError):
            await proxy.get_tile(Z, X, Y + 1)
    await proxy.aclose()


@pytest.mark.asyncio
async def test_tile_past_stale_if_error_is_not_served(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path)
    with respx.mock() as router:
        router.get(URL).mock(side_effect=[_ok(), httpx.ConnectError("boom")])
        await proxy.get_tile(Z, X, Y)
        _expire(proxy, stale_until=time.time() - 5)
        with pytest.raises(WmsTileUnavailableError):
            await proxy.get_tile(Z, X, Y)
    await proxy.aclose()


@pytest.mark.asyncio
async def test_concurrent_requests_for_one_tile_make_a_single_upstream_call(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path)

    async def slow(_: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.05)
        return _ok()

    with respx.mock() as router:
        route = router.get(URL).mock(side_effect=slow)
        results = await asyncio.gather(*(proxy.get_tile(Z, X, Y) for _ in range(8)))
        assert route.call_count == 1
    assert {item.cache_status for item in results} <= {"MISS", "HIT"}
    await proxy.aclose()


@pytest.mark.asyncio
async def test_upstream_budget_per_minute_limits_cold_cache_traffic(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path, basemap_upstream_max_per_minute=2)
    with respx.mock() as router:
        route = router.get(url__regex=r"https://tile\.openstreetmap\.org/14/\d+/5684\.png").mock(return_value=_ok())
        await proxy.get_tile(Z, 8816, Y)
        await proxy.get_tile(Z, 8817, Y)
        with pytest.raises(WmsTileUnavailableError):
            await proxy.get_tile(Z, 8818, Y)
        assert route.call_count == 2, "po wyczerpaniu budżetu nie ma żądań do upstreamu"
        hit = await proxy.get_tile(Z, 8816, Y)
        assert hit.cache_status == "HIT", "kafle z cache są podawane mimo wyczerpanego budżetu"
    await proxy.aclose()


@pytest.mark.asyncio
async def test_concurrency_never_exceeds_the_configured_connections(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path, basemap_upstream_max_concurrency=2)
    active = peak = 0

    async def handler(_: httpx.Request) -> httpx.Response:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.03)
        active -= 1
        return _ok()

    with respx.mock() as router:
        router.get(url__regex=r"https://tile\.openstreetmap\.org/14/\d+/5684\.png").mock(side_effect=handler)
        await asyncio.gather(*(proxy.get_tile(Z, 8800 + i, Y) for i in range(8)))
    assert peak <= 2
    await proxy.aclose()


# --- odpowiedzi upstreamu ------------------------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"<html>blocked</html>", headers={"content-type": "text/html"}),
        httpx.Response(200, content=b""),
        httpx.Response(403, content=b"Access blocked"),
        httpx.Response(429, content=b"slow down"),
        httpx.Response(500),
        httpx.Response(302, headers={"location": "https://evil.example/x.png"}),
    ],
)
async def test_non_image_error_and_redirect_responses_are_never_cached(tmp_path: Path, response: httpx.Response) -> None:
    proxy = _proxy(tmp_path)
    with respx.mock() as router:
        router.get(URL).mock(return_value=response)
        with pytest.raises(WmsTileUnavailableError):
            await proxy.get_tile(Z, X, Y)
    assert not proxy._tile_path(Z, X, Y).exists()
    await proxy.aclose()


@pytest.mark.asyncio
async def test_upstream_404_is_out_of_coverage_not_an_outage(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path)
    with respx.mock() as router:
        router.get(URL).mock(return_value=httpx.Response(404))
        with pytest.raises(TileOutOfCoverageError):
            await proxy.get_tile(Z, X, Y)
    await proxy.aclose()


@pytest.mark.asyncio
async def test_corrupted_cache_entry_is_refetched(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path)
    with respx.mock() as router:
        route = router.get(URL).mock(return_value=_ok())
        await proxy.get_tile(Z, X, Y)
        proxy._meta_path(proxy._tile_path(Z, X, Y)).write_text("{not json", encoding="utf-8")
        again = await proxy.get_tile(Z, X, Y)
        assert route.call_count == 2 and again.cache_status == "MISS"
    await proxy.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize(("z", "x", "y"), [(-1, 0, 0), (20, 0, 0), (3, 8, 0), (3, 0, -1), (0, 1, 0)])
async def test_coordinates_outside_the_grid_are_rejected_before_any_request(tmp_path: Path, z: int, x: int, y: int) -> None:
    proxy = _proxy(tmp_path)
    with respx.mock(assert_all_called=False) as router:
        with pytest.raises(InvalidTileCoordinatesError):
            await proxy.get_tile(z, x, y)
        assert not router.calls
    await proxy.aclose()


# --- konfiguracja dostawcy i sekrety -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("template", "has_key"),
    [
        ("http://tiles.example/{z}/{x}/{y}.png", False),
        ("https://tiles.example/{z}/{x}.png", False),
        ("https://tiles.example/{z}/{x}/{y}.png?k={secret}", False),
        ("https://tiles.example/{z}/{x}/{y}.png?key={key}", False),
        ("https://user:pass@tiles.example/{z}/{x}/{y}.png", False),
        ("ftp://tiles.example/{z}/{x}/{y}.png", False),
    ],
)
def test_invalid_provider_templates_are_refused(template: str, has_key: bool) -> None:
    with pytest.raises(BasemapConfigurationError):
        validate_upstream_template(template, has_key=has_key)


def test_valid_templates_and_host() -> None:
    validate_upstream_template("https://tiles.example/{z}/{x}/{y}.png?key={key}", has_key=True)
    assert upstream_host("https://TILE.openstreetmap.org/{z}/{x}/{y}.png") == "tile.openstreetmap.org"


@pytest.mark.asyncio
async def test_commercial_provider_key_comes_from_a_file_and_never_reaches_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    key_file = tmp_path / "basemap_key"
    key_file.write_text("SECRET-KEY-123\n", encoding="utf-8")
    proxy = _proxy(
        tmp_path / "cache",
        basemap_upstream_url_template="https://tiles.provider.example/{z}/{x}/{y}.png?key={key}",
        basemap_upstream_api_key_file=str(key_file),
    )
    caplog.set_level(logging.DEBUG)
    with respx.mock() as router:
        route = router.get(url__startswith="https://tiles.provider.example/").mock(
            side_effect=[httpx.ConnectError("boom to https://tiles.provider.example/?key=SECRET-KEY-123"), _ok()]
        )
        with pytest.raises(WmsTileUnavailableError):
            await proxy.get_tile(Z, X, Y)
        await proxy.get_tile(Z, X, Y + 1)
        assert str(route.calls[1].request.url).endswith(f"/{Z}/{X}/{Y + 1}.png?key=SECRET-KEY-123")
    assert "SECRET-KEY-123" not in caplog.text
    await proxy.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("template", [
    "https://tiles.provider.example/{z}/{x}/{y}.png?key={key}",
    "https://tiles.provider.example/{z}/{x}/{y}.png?nietypowa-nazwa={key}",
    "https://tiles.provider.example/{key}/{z}/{x}/{y}.png",
])
async def test_provider_key_is_masked_by_the_http_client_logger_itself(tmp_path: Path, template: str) -> None:
    """Bez filtra handlera aplikacji i niezależnie od miejsca klucza w adresie: klient HTTP loguje adres już bez klucza."""
    secret = "TAJNY/KLUCZ+456"
    proxy = _proxy(tmp_path / "cache", basemap_upstream_url_template=template, basemap_upstream_api_key=secret)
    lines: list[str] = []

    class Collector(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(record.getMessage())

    client_logger = logging.getLogger("httpx")
    collector, level, propagate = Collector(), client_logger.level, client_logger.propagate
    client_logger.addHandler(collector)
    client_logger.setLevel(logging.INFO)
    client_logger.propagate = False
    try:
        with respx.mock() as router:
            router.get(url__startswith="https://tiles.provider.example/").mock(return_value=_ok())
            await proxy.get_tile(Z, X, Y)
    finally:
        client_logger.removeHandler(collector)
        client_logger.setLevel(level)
        client_logger.propagate = propagate
        await proxy.aclose()

    text = "\n".join(lines)
    assert "tiles.provider.example" in text and "<redacted>" in text  # wpis powstał, więc test nie jest pusty
    assert "TAJNY" not in text and "KLUCZ" not in text


def test_empty_template_falls_back_to_osm_and_missing_key_file_is_a_configuration_error(tmp_path: Path) -> None:
    proxy = _proxy(tmp_path, basemap_upstream_url_template="")
    assert proxy._upstream_url(1, 0, 1) == "https://tile.openstreetmap.org/1/0/1.png"
    with pytest.raises(BasemapConfigurationError):
        _proxy(tmp_path, basemap_upstream_api_key_file=str(tmp_path / "missing"))


def test_cache_is_separated_per_provider(tmp_path: Path) -> None:
    osm = _proxy(tmp_path)
    other = _proxy(tmp_path, basemap_upstream_url_template="https://tiles.provider.example/{z}/{x}/{y}.png")
    assert osm._tile_path(1, 0, 0) != other._tile_path(1, 0, 0)
    assert osm.cache_dir == other.cache_dir == tmp_path / "osm", "pod katalogiem czyszczonym przez retencję (#342)"


# --- endpoint -------------------------------------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path):
    proxy = _proxy(tmp_path)
    app.dependency_overrides[_get_basemap_proxy] = lambda: proxy
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_endpoint_serves_the_tile_with_cache_headers_and_conditional_requests(client: TestClient) -> None:
    with respx.mock(assert_all_called=False) as router:
        route = router.get(URL).mock(return_value=_ok())
        first = client.get(f"/api/v1/map/tiles/osm/{Z}/{X}/{Y}.png")
        assert first.status_code == 200 and first.content == TILE
        assert first.headers["content-type"] == "image/png"
        assert first.headers["x-tile-cache"] == "MISS"
        assert "max-age=86400" in first.headers["cache-control"]
        second = client.get(f"/api/v1/map/tiles/osm/{Z}/{X}/{Y}.png", headers={"if-none-match": first.headers["etag"]})
        assert second.status_code == 304
        assert route.call_count == 1


def test_endpoint_error_mapping(client: TestClient) -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get(URL).mock(return_value=httpx.Response(500))
        assert client.get(f"/api/v1/map/tiles/osm/{Z}/{X}/{Y}.png").status_code == 503
        router.get(f"https://tile.openstreetmap.org/{Z}/1/1.png").mock(return_value=httpx.Response(404))
        assert client.get(f"/api/v1/map/tiles/osm/{Z}/1/1.png").status_code == 404
    assert client.get("/api/v1/map/tiles/osm/25/0/0.png").status_code == 422
    assert client.get("/api/v1/map/tiles/osm/3/9/0.png").status_code == 422


def test_unconfigured_provider_gives_503_not_500(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "basemap_upstream_url_template", "http://insecure.example/{z}/{x}/{y}.png")
    monkeypatch.setattr(basemap_tiles, "_proxy", None)
    response = TestClient(app).get("/api/v1/map/tiles/osm/1/0/0.png")
    assert response.status_code == 503 and response.headers["cache-control"] == "no-store"


def test_unknown_source_stays_422(client: TestClient) -> None:
    assert client.get("/api/v1/map/tiles/nieznane/1/0/0.png").status_code == 422


def test_client_from_another_event_loop_is_dropped_not_closed_in_a_closed_loop(tmp_path: Path) -> None:
    """Klient httpx z pętli poprzedniego cyklu życia aplikacji nie jest zamykany w nowej pętli (``Event loop is closed``)."""
    proxy = _proxy(tmp_path)

    async def create() -> httpx.AsyncClient:
        return proxy._get_client()

    old_client = asyncio.run(create())  # pętla zamyka się po asyncio.run
    assert proxy._client is old_client

    async def next_lifespan() -> tuple[httpx.AsyncClient, bool]:
        new_client = proxy._get_client()
        await proxy.aclose()
        return new_client, proxy._client is None

    new_client, closed = asyncio.run(next_lifespan())
    assert new_client is not old_client and closed and new_client.is_closed
    asyncio.run(proxy.aclose())  # bez klienta — nic do zamknięcia
