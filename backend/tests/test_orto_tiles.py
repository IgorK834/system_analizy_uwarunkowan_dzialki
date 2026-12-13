"""AU-305: podkład ortofotomapy (WMTS Geoportalu) przez proxy kafli z cache.

Kontrakt usługi i kafle pochodzą z realnych odpowiedzi zamrożonych 2026-12-11
(``tests/fixtures/source_contracts/orto_wmts_*``): przycięty GetCapabilities, dwa kafle JPEG z Krakowa
(z14 i z19), przezroczysty PNG z nagłówkiem ``image/jpeg`` poza Polską oraz ``ExceptionReport``
``TileOutOfRange`` zwrócony z HTTP 200.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from xml.etree import ElementTree

import httpx
import pytest
import respx

from app.core.data_sources import get_catalog
from app.core.settings import Settings
from app.main import app
from app.routers.map_tiles import get_wms_tile_registry
from app.services.wms_tiles import (
    TileOutOfCoverageError,
    WmsPreviewConfigurationError,
    WmsPreviewSource,
    WmsTilePreviewRegistry,
    WmsTileProxy,
    WmsTileUnavailableError,
    load_wms_preview_sources,
)
from app.shared.labels import label

FIXTURES = Path(__file__).parent / "fixtures" / "source_contracts"
ORTO_URL = "https://mapy.geoportal.gov.pl/wss/service/PZGIK/ORTO/WMTS/StandardResolution"
JPEG_Z14 = (FIXTURES / "orto_wmts_tile_krakow_z14.jpg").read_bytes()
JPEG_Z19 = (FIXTURES / "orto_wmts_tile_krakow_z19.jpg").read_bytes()
PNG_OUTSIDE = (FIXTURES / "orto_wmts_tile_outside_poland_z14.png").read_bytes()
XML_OUT_OF_RANGE = (FIXTURES / "orto_wmts_tile_out_of_range.xml").read_bytes()
# Kraków, Rynek: kafle z fixture'ów.
Z14 = (14, 9099, 5552)
Z19 = (19, 291179, 177670)
# Czechy, w prostokącie pokrycia z14, ale poza Polską: usługa oddaje przezroczysty PNG.
Z14_OUTSIDE = (14, 8874, 5563)


def _settings(cache_dir: Path, **updates: object) -> Settings:
    values: dict[str, object] = {
        "map_tile_cache_dir": str(cache_dir),
        "map_tile_upstream_connect_timeout_seconds": 0.5,
    }
    values.update(updates)
    return Settings(_env_file=None, **values)


def _orto(config: Settings | None = None, **updates: object) -> WmsPreviewSource:
    config = config or Settings(_env_file=None)
    source = load_wms_preview_sources(config.wms_preview_sources_path)["orto"]
    from dataclasses import replace

    return replace(source, read_timeout_s=0.5, **updates)  # type: ignore[arg-type]


def _tile_url_params(request: httpx.Request) -> dict[str, str]:
    return dict(request.url.params)


def _capabilities() -> ElementTree.Element:
    return ElementTree.parse(FIXTURES / "orto_wmts_getcapabilities.xml").getroot()


# --- konfiguracja źródła względem zamrożonego GetCapabilities ----------------------------------------------------


def test_orto_source_matches_frozen_getcapabilities() -> None:
    source = load_wms_preview_sources(Settings(_env_file=None).wms_preview_sources_path)["orto"]
    root = _capabilities()
    ns = {"w": "http://www.opengis.net/wmts/1.0", "o": "http://www.opengis.net/ows/1.1"}

    layer = root.find(".//w:Layer", ns)
    assert layer is not None
    assert layer.findtext("o:Identifier", namespaces=ns) == source.layers == "ORTOFOTOMAPA"
    assert layer.findtext("w:Format", namespaces=ns) == "image/jpeg"
    style = layer.find("w:Style", ns)
    assert style is not None and style.findtext("o:Identifier", namespaces=ns) == source.wmts_style
    link = layer.find("w:TileMatrixSetLink", ns)
    assert link is not None and link.findtext("w:TileMatrixSet", namespaces=ns) == source.tile_matrix_set

    limits = []
    for item in link.findall(".//w:TileMatrixLimits", ns):
        zoom = int(item.findtext("w:TileMatrix", namespaces=ns).rsplit(":", 1)[1])  # type: ignore[union-attr]
        limits.append(
            (
                zoom,
                int(item.findtext("w:MinTileRow", namespaces=ns)),  # type: ignore[arg-type]
                int(item.findtext("w:MaxTileRow", namespaces=ns)),  # type: ignore[arg-type]
                int(item.findtext("w:MinTileCol", namespaces=ns)),  # type: ignore[arg-type]
                int(item.findtext("w:MaxTileCol", namespaces=ns)),  # type: ignore[arg-type]
            )
        )
    assert tuple(limits) == source.tile_limits
    assert (source.min_zoom, source.max_zoom) == (0, max(item[0] for item in limits)) == (0, 19)
    assert source.tile_size == 256
    assert source.tile_extension == "jpg"
    assert source.kind == "basemap" and source.protocol == "wmts"
    assert source.source_id == "orto_wmts"
    assert source.max_redirects == 0 and source.allowed_redirect_host_suffixes == ()


def test_orto_matrix_set_is_web_mercator_xyz_grid() -> None:
    """TILEMATRIX=z, TILECOL=x, TILEROW=y: ten sam róg początkowy, kafel 256 px i skala jak w XYZ."""
    ns = {"w": "http://www.opengis.net/wmts/1.0", "o": "http://www.opengis.net/ows/1.1"}
    matrix_set = next(
        item
        for item in _capabilities().findall(".//w:TileMatrixSet", ns)
        if item.findtext("o:Identifier", namespaces=ns) == "EPSG:3857"
    )
    assert matrix_set.findtext("o:SupportedCRS", namespaces=ns) == "urn:ogc:def:crs:EPSG::3857"
    matrices = matrix_set.findall("w:TileMatrix", ns)
    assert len(matrices) == 20
    for zoom, matrix in enumerate(matrices):
        assert matrix.findtext("o:Identifier", namespaces=ns) == f"EPSG:3857:{zoom}"
        assert matrix.findtext("w:TileWidth", namespaces=ns) == "256"
        corner = [float(v) for v in matrix.findtext("w:TopLeftCorner", namespaces=ns).split()]  # type: ignore[union-attr]
        assert corner == pytest.approx([-20037508.3428, 20037508.3428], abs=1e-3)
        scale = float(matrix.findtext("w:ScaleDenominator", namespaces=ns))  # type: ignore[arg-type]
        assert scale == pytest.approx(559082264.0287178 / 2**zoom, rel=1e-9)


def test_orto_licence_in_catalog_and_labels() -> None:
    entry = get_catalog().get("orto_wmts")
    assert entry.access_type.value == "wmts"
    assert entry.license and "Regulamin" in entry.license
    assert "GUGiK" in entry.attribution
    assert label("source", "orto_wmts") == "Ortofotomapa (GUGiK, Geoportal)"
    source = load_wms_preview_sources(Settings(_env_file=None).wms_preview_sources_path)["orto"]
    assert "GUGiK" in source.attribution and "Geoportal" in source.attribution


# --- allowlista hostów (SSRF) -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "base_url",
    [
        "http://mapy.geoportal.gov.pl/wss/service/PZGIK/ORTO/WMTS/StandardResolution",
        "https://mapy.geoportal.gov.pl.evil.example.test/wmts",
        "https://evil.example.test/mapy.geoportal.gov.pl",
        "https://user:pw@mapy.geoportal.gov.pl/wmts",
        "https://geoportal.gov.pl.evil.test/wmts",
        "https://169.254.169.254/latest/meta-data",
    ],
)
def test_registry_file_rejects_upstream_host_outside_allowlist(tmp_path: Path, base_url: str) -> None:
    raw = json.loads(Path(Settings(_env_file=None).wms_preview_sources_path).read_text("utf-8"))
    raw["orto"]["base_url"] = base_url
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(WmsPreviewConfigurationError, match="allowlist"):
        load_wms_preview_sources(path)


def test_registry_file_requires_exactly_the_known_sources(tmp_path: Path) -> None:
    raw = json.loads(Path(Settings(_env_file=None).wms_preview_sources_path).read_text("utf-8"))
    del raw["orto"]
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(WmsPreviewConfigurationError, match="orto"):
        load_wms_preview_sources(path)


@pytest.mark.parametrize(
    "updates",
    [
        {"version": "1.1.1"},
        {"tile_matrix_set": "EPSG:2180"},
        {"wmts_style": " "},
        {"tile_limits": ((5, 3, 1, 0, 0),)},
        {"tile_extension": "gif"},
        {"kind": "layer"},
        {"protocol": "wfs"},
        {"browser_ttl_s": -1},
        {"cache_max_bytes": -1},
    ],
)
def test_wmts_source_rejects_invalid_configuration(updates: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _orto(**updates)


@pytest.mark.asyncio
@respx.mock
async def test_orto_rejects_redirects_even_to_geoportal_hosts(tmp_path: Path) -> None:
    respx.get(ORTO_URL).mock(
        return_value=httpx.Response(302, headers={"location": "https://integracja.gugik.gov.pl/other"})
    )
    other = respx.get("https://integracja.gugik.gov.pl/other").mock(return_value=httpx.Response(200, content=JPEG_Z14))
    proxy = WmsTileProxy(_orto(), _settings(tmp_path))

    with pytest.raises(WmsTileUnavailableError):
        await proxy.get_tile(*Z14)

    assert other.call_count == 0
    assert not list(tmp_path.rglob("*.jpg"))
    await proxy.aclose()


# --- proxy: pobieranie, cache, błędy -----------------------------------------------------------------------------


@pytest.mark.asyncio
@respx.mock
async def test_orto_fetches_real_jpeg_tile_once_with_wmts_kvp_and_caches_it(tmp_path: Path) -> None:
    route = respx.get(ORTO_URL).mock(
        return_value=httpx.Response(200, content=JPEG_Z14, headers={"content-type": "image/jpeg", "etag": '"1a237a21348"'})
    )
    proxy = WmsTileProxy(_orto(), _settings(tmp_path))
    z, x, y = Z14

    first = await proxy.get_tile(z, x, y)
    second = await proxy.get_tile(z, x, y)

    assert first.content == JPEG_Z14 and first.media_type == "image/jpeg"
    assert (first.cache_status, second.cache_status) == ("MISS", "HIT")
    assert second.etag == first.etag
    assert route.call_count == 1
    params = _tile_url_params(route.calls[0].request)
    assert params == {
        "SERVICE": "WMTS",
        "REQUEST": "GetTile",
        "VERSION": "1.0.0",
        "LAYER": "ORTOFOTOMAPA",
        "STYLE": "default",
        "FORMAT": "image/jpeg",
        "TILEMATRIXSET": "EPSG:3857",
        "TILEMATRIX": "EPSG:3857:14",
        "TILEROW": "5552",
        "TILECOL": "9099",
    }
    files = list((tmp_path / "orto").rglob("*.jpg"))
    assert len(files) == 1 and files[0].read_bytes() == JPEG_Z14
    assert not list((tmp_path / "orto").rglob("*.png"))
    await proxy.aclose()


@pytest.mark.asyncio
@respx.mock
async def test_orto_max_zoom_tile_and_png_outside_poland_keep_real_media_type(tmp_path: Path) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        # Usługa kłamie w nagłówku: PNG poza Polską dostaje Content-Type image/jpeg.
        body = JPEG_Z19 if request.url.params["TILEMATRIX"].endswith(":19") else PNG_OUTSIDE
        return httpx.Response(200, content=body, headers={"content-type": "image/jpeg"})

    respx.get(ORTO_URL).mock(side_effect=respond)
    proxy = WmsTileProxy(_orto(), _settings(tmp_path))

    top = await proxy.get_tile(*Z19)
    outside = await proxy.get_tile(*Z14_OUTSIDE)
    outside_again = await proxy.get_tile(*Z14_OUTSIDE)

    assert (top.content, top.media_type) == (JPEG_Z19, "image/jpeg")
    assert (outside.content, outside.media_type) == (PNG_OUTSIDE, "image/png")
    assert outside_again.cache_status == "HIT" and outside_again.media_type == "image/png"
    await proxy.aclose()


@pytest.mark.asyncio
@respx.mock
async def test_orto_zoom_above_service_maximum_is_rejected_without_upstream_call(tmp_path: Path) -> None:
    from app.services.wms_tiles import InvalidTileCoordinatesError

    route = respx.get(ORTO_URL).mock(return_value=httpx.Response(200, content=JPEG_Z14))
    proxy = WmsTileProxy(_orto(), _settings(tmp_path))

    with pytest.raises(InvalidTileCoordinatesError):
        await proxy.get_tile(20, 582358, 355340)
    with pytest.raises(InvalidTileCoordinatesError):
        await proxy.get_tile(-1, 0, 0)
    assert route.call_count == 0
    await proxy.aclose()


@pytest.mark.asyncio
@respx.mock
async def test_orto_tile_outside_capabilities_limits_is_not_requested_upstream(tmp_path: Path) -> None:
    route = respx.get(ORTO_URL).mock(return_value=httpx.Response(200, content=XML_OUT_OF_RANGE))
    proxy = WmsTileProxy(_orto(), _settings(tmp_path))

    # Realny przypadek z 2026-12-11: z14, x=100, y=100 (Atlantyk) — usługa odpowiada TileOutOfRange z HTTP 200.
    with pytest.raises(TileOutOfCoverageError):
        await proxy.get_tile(14, 100, 100)
    # Kafel tuż poza prostokątem pokrycia (kolumna 8819 < 8820).
    with pytest.raises(TileOutOfCoverageError):
        await proxy.get_tile(14, 8819, 5552)
    assert route.call_count == 0
    await proxy.aclose()


@pytest.mark.asyncio
@respx.mock
async def test_orto_upstream_tile_out_of_range_exception_is_not_cached_and_not_a_server_error(tmp_path: Path) -> None:
    source = _orto(tile_limits=())  # bez lokalnej tabeli: rozstrzyga odpowiedź usługi
    route = respx.get(ORTO_URL).mock(
        return_value=httpx.Response(200, content=XML_OUT_OF_RANGE, headers={"content-type": "text/xml;charset=UTF-8"})
    )
    proxy = WmsTileProxy(source, _settings(tmp_path))

    with pytest.raises(TileOutOfCoverageError):
        await proxy.get_tile(14, 100, 100)

    assert route.call_count == 1  # brak ponowień: to nie awaria
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]
    await proxy.aclose()


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<ExceptionReport><Exception exceptionCode='NoApplicableCode'/></ExceptionReport>", headers={"content-type": "text/xml"}),
        httpx.Response(200, text="<html>maintenance</html>", headers={"content-type": "text/html"}),
        httpx.Response(200, content=b"", headers={"content-type": "image/jpeg"}),
        httpx.Response(200, content=b"GIF89a-not-a-supported-tile", headers={"content-type": "image/jpeg"}),
        httpx.Response(500, text="boom"),
        httpx.Response(404, text="nope"),
        httpx.Response(401, text="<html>Unauthorized.</html>"),
        httpx.Response(200, content=b"\xff\xd8\xff" + b"0" * (4 * 1024 * 1024 + 1), headers={"content-type": "image/jpeg"}),
    ],
)
async def test_orto_upstream_failures_are_controlled_and_never_cached(tmp_path: Path, response: httpx.Response) -> None:
    respx.get(ORTO_URL).mock(return_value=response)
    proxy = WmsTileProxy(_orto(), _settings(tmp_path))

    with pytest.raises(WmsTileUnavailableError):
        await proxy.get_tile(*Z14)

    assert not [p for p in tmp_path.rglob("*") if p.is_file()]
    await proxy.aclose()


@pytest.mark.asyncio
@respx.mock
async def test_orto_timeout_and_connection_error_end_in_unavailable(tmp_path: Path) -> None:
    respx.get(ORTO_URL).mock(side_effect=httpx.ReadTimeout("slow"))
    proxy = WmsTileProxy(_orto(), _settings(tmp_path))
    with pytest.raises(WmsTileUnavailableError):
        await proxy.get_tile(*Z14)
    respx.get(ORTO_URL).mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(WmsTileUnavailableError):
        await proxy.get_tile(*Z14)
    await proxy.aclose()


@pytest.mark.asyncio
@respx.mock
async def test_orto_serves_stale_tile_when_upstream_is_down_and_discards_corrupt_cache(tmp_path: Path) -> None:
    respx.get(ORTO_URL).mock(return_value=httpx.Response(200, content=JPEG_Z14, headers={"content-type": "image/jpeg"}))
    proxy = WmsTileProxy(_orto(fresh_ttl_s=60, stale_ttl_s=3600), _settings(tmp_path))
    await proxy.get_tile(*Z14)
    path = next((tmp_path / "orto").rglob("*.jpg"))
    old = time.time() - 600
    os.utime(path, (old, old))
    respx.get(ORTO_URL).mock(return_value=httpx.Response(503, text="down"))

    stale = await proxy.get_tile(*Z14)
    await proxy.wait_for_background_tasks()

    assert stale.cache_status == "STALE" and stale.content == JPEG_Z14
    assert path.read_bytes() == JPEG_Z14  # nieudane odświeżenie nie psuje kafla

    # Uszkodzony plik w cache (np. zapis XML błędu przez starszą wersję) jest usuwany i pobierany od nowa.
    path.write_bytes(XML_OUT_OF_RANGE)
    respx.get(ORTO_URL).mock(return_value=httpx.Response(200, content=JPEG_Z14, headers={"content-type": "image/jpeg"}))
    healed = await proxy.get_tile(*Z14)
    assert healed.cache_status == "MISS" and path.read_bytes() == JPEG_Z14
    await proxy.aclose()


@pytest.mark.asyncio
async def test_orto_prune_removes_oldest_jpeg_tiles_over_the_source_limit(tmp_path: Path) -> None:
    cache = tmp_path / "orto"
    cache.mkdir()
    now = time.time()
    for index in range(4):
        tile = cache / f"{index}.jpg"
        tile.write_bytes(b"\xff\xd8\xff" + b"0" * 1000)
        os.utime(tile, (now - 100 + index, now - 100 + index))
    other = cache / "keep.png"
    other.write_bytes(b"png")

    WmsTileProxy._prune_cache_sync(cache, 2500, 3600, "*.jpg")

    remaining = sorted(path.name for path in cache.glob("*.jpg"))
    assert remaining == ["2.jpg", "3.jpg"]
    assert other.exists()


# --- ustawienia: TTL i rozmiar cache ----------------------------------------------------------------------------------


def test_registry_applies_orto_ttl_and_cache_size_from_settings(tmp_path: Path) -> None:
    config = _settings(
        tmp_path,
        orto_tile_cache_ttl_seconds=100,
        orto_tile_stale_ttl_seconds=50,  # krótszy niż świeży TTL — wartość jest podnoszona, nie odrzucana
        orto_tile_browser_ttl_seconds=7,
        orto_tile_cache_max_bytes=12345,
    )
    registry = WmsTilePreviewRegistry(config)
    source = registry.get("orto").source

    assert (source.fresh_ttl_s, source.stale_ttl_s) == (100, 100)
    assert source.browser_ttl_s == 7 and source.cache_max_bytes == 12345
    # Ustawienia MPZP nie wpływają na ortofotomapę.
    assert registry.get("mpzp").source.fresh_ttl_s == config.map_tile_cache_ttl_seconds
    defaults = Settings(_env_file=None)
    assert defaults.orto_tile_cache_ttl_seconds == 7 * 86_400
    assert defaults.orto_tile_browser_ttl_seconds == 86_400
    assert defaults.orto_tile_cache_max_bytes == 2 * 1024**3


# --- endpoint HTTP ----------------------------------------------------------------------------------------------------


class _Client:
    def __init__(self, registry: WmsTilePreviewRegistry) -> None:
        self.registry = registry

    async def __aenter__(self) -> httpx.AsyncClient:
        app.dependency_overrides[get_wms_tile_registry] = lambda: self.registry
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        return self.client

    async def __aexit__(self, *_exc: object) -> None:
        await self.client.aclose()
        app.dependency_overrides.clear()
        await self.registry.aclose()


@pytest.mark.asyncio
@respx.mock
async def test_orto_endpoint_serves_jpeg_with_cache_headers_etag_and_304(tmp_path: Path) -> None:
    route = respx.get(ORTO_URL).mock(
        return_value=httpx.Response(200, content=JPEG_Z14, headers={"content-type": "image/jpeg", "content-encoding": "identity"})
    )
    registry = WmsTilePreviewRegistry(_settings(tmp_path))
    async with _Client(registry) as client:
        first = await client.get("/api/v1/map/tiles/orto/14/9099/5552.jpg")
        unchanged = await client.get(
            "/api/v1/map/tiles/orto/14/9099/5552.jpg", headers={"If-None-Match": first.headers["etag"]}
        )
        hit = await client.get("/api/v1/map/tiles/orto/14/9099/5552.jpg")

    assert first.status_code == 200 and first.content == JPEG_Z14
    assert first.headers["content-type"] == "image/jpeg"
    assert first.headers["x-tile-cache"] == "MISS" and hit.headers["x-tile-cache"] == "HIT"
    assert "max-age=86400" in first.headers["cache-control"]
    assert "stale-if-error=2592000" in first.headers["cache-control"]
    assert unchanged.status_code == 304 and unchanged.content == b""
    assert unchanged.headers["etag"] == first.headers["etag"]
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_orto_endpoint_png_outside_poland_has_png_content_type(tmp_path: Path) -> None:
    respx.get(ORTO_URL).mock(return_value=httpx.Response(200, content=PNG_OUTSIDE, headers={"content-type": "image/jpeg"}))
    async with _Client(WmsTilePreviewRegistry(_settings(tmp_path))) as client:
        response = await client.get("/api/v1/map/tiles/orto/14/8874/5563.jpg")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == PNG_OUTSIDE


@pytest.mark.asyncio
@respx.mock
async def test_orto_endpoint_errors_are_controlled(tmp_path: Path) -> None:
    respx.get(ORTO_URL).mock(return_value=httpx.Response(200, content=XML_OUT_OF_RANGE))
    async with _Client(WmsTilePreviewRegistry(_settings(tmp_path))) as client:
        out_of_coverage = await client.get("/api/v1/map/tiles/orto/14/100/100.jpg")
        too_deep = await client.get("/api/v1/map/tiles/orto/20/582358/355340.jpg")
        wrong_format_orto = await client.get("/api/v1/map/tiles/orto/14/9099/5552.png")
        wrong_format_wms = await client.get("/api/v1/map/tiles/mpzp/14/9099/5552.jpg")
        unknown_source = await client.get("/api/v1/map/tiles/evil/14/9099/5552.jpg")
        not_a_number = await client.get("/api/v1/map/tiles/orto/14/..%2f..%2fetc/5552.jpg")
        negative = await client.get("/api/v1/map/tiles/orto/14/-1/5552.jpg")
        huge = await client.get("/api/v1/map/tiles/orto/14/99999999999999999999/5552.jpg")
        # Awaria usługi (HTTP 200 z błędem innym niż TileOutOfRange) -> 503, nie 500.
        respx.get(ORTO_URL).mock(return_value=httpx.Response(200, text="<ExceptionReport/>", headers={"content-type": "text/xml"}))
        down = await client.get("/api/v1/map/tiles/orto/14/9099/5552.jpg")

    assert out_of_coverage.status_code == 404
    assert "max-age=3600" in out_of_coverage.headers["cache-control"]
    assert too_deep.status_code == 422
    assert wrong_format_orto.status_code == 404
    assert wrong_format_wms.status_code == 404
    assert unknown_source.status_code == 422
    assert not_a_number.status_code in {404, 422}
    assert negative.status_code in {404, 422}
    assert huge.status_code in {404, 422}
    # Awarie z opóźnieniem (ConnectError, timeout) pokrywają testy proxy; tu ścieżka natychmiastowa, bez odpytywania
    # rozłączenia klienta przez ASGITransport (ta kombinacja potrafi zawiesić test klienta httpx, nie serwer).
    assert down.status_code == 503
    assert down.headers["cache-control"] == "no-store"
    assert "Podkład Ortofotomapa" in down.json()["detail"]


@pytest.mark.asyncio
async def test_preview_sources_endpoint_marks_orto_as_basemap_with_jpg_template(tmp_path: Path) -> None:
    async with _Client(WmsTilePreviewRegistry(_settings(tmp_path))) as client:
        response = await client.get("/api/v1/map/preview-sources")

    payload = {item["source_key"]: item for item in response.json()}
    assert set(payload) == {"mpzp", "pog", "kiut", "orto"}
    orto = payload["orto"]
    assert orto["kind"] == "basemap"
    assert orto["tile_url_template"] == "/api/v1/map/tiles/orto/{z}/{x}/{y}.jpg"
    assert (orto["min_zoom"], orto["max_zoom"], orto["tile_size"]) == (0, 19, 256)
    assert "GUGiK" in orto["attribution"]
    assert "base_url" not in orto and "tile_limits" not in orto
    assert all(payload[key]["kind"] == "overlay" for key in ("mpzp", "pog", "kiut"))
    assert payload["mpzp"]["tile_url_template"].endswith(".png")
