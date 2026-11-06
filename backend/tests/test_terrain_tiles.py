"""Kafle wysokościowe widoku 3D (BK-801): kodek Terrarium, geometria kafli, adapter NMT, serwis, endpoint HTTP.

Kontrakt zewnętrzny jest testowany na zamrożonej, rzeczywistej odpowiedzi ``GetHByPointList`` (kafel z12 w Krakowie,
``tests/fixtures/terrain_tiles/``); zwykły CI nie wymaga internetu.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.analysis.application.terrain_tiles import FetchBudget, TerrainTileService
from app.modules.analysis.domain.terrain_tiles import (
    MAX_ZOOM,
    MIN_ZOOM,
    REASON_BUDGET_EXHAUSTED,
    REASON_INCOMPLETE,
    REASON_IMPLAUSIBLE,
    REASON_OUTSIDE_DEMO_REGION,
    REASON_SOURCE_UNAVAILABLE,
    REASON_ZOOM_OUT_OF_RANGE,
    SAMPLE_GRID_SIDE,
    TILE_SIZE_PX,
    DemoRegion,
    TerrainTileError,
    TileCoord,
    decode_terrarium,
    encode_terrarium,
    ensure_servable,
    extrusion_height_m,
    resample_bilinear,
    sample_points_3857,
    sample_spacing_m,
    terrarium_rgb_bytes,
    tile_bounds_3857,
    tile_bounds_lonlat,
    validate_samples,
)
from app.modules.analysis.infrastructure.terrain_tiles import (
    DiskTileStore,
    GugikRestElevationSource,
    MemoryTileStore,
    decode_png_rgb,
    demo_region_communes,
    encode_png,
    load_demo_region,
    parse_point_list,
)

FIXTURES = Path(__file__).parent / "fixtures" / "terrain_tiles"
KRAKOW_Z12 = TileCoord(12, 2274, 1388)


def _fixture_body() -> str:
    return (FIXTURES / "krakow_z12_gethbypointlist.txt").read_text(encoding="utf-8")


def _fixture_heights() -> list[float]:
    return [float(row.split()[2]) for row in _fixture_body().split(",")]


class FixtureSource:
    """Źródło wysokości odtwarzające zamrożoną odpowiedź NMT dla kafla Kraków z12."""

    source_id = "nmt"
    vertical_unit = "m"

    def __init__(self) -> None:
        self.calls = 0

    def heights(self, points_3857):  # type: ignore[no-untyped-def]
        self.calls += 1
        return list(_fixture_heights())


def _service(source=None, store=None, budget=None, region=None) -> TerrainTileService:  # type: ignore[no-untyped-def]
    return TerrainTileService(
        source or FixtureSource(),
        store or MemoryTileStore(),
        region or load_demo_region(),
        encode_png,
        release="test-release",
        budget=budget or FetchBudget(10, 60.0),
    )


# --- kodek Terrarium: kontrolne DEM dekoduje poprawne wysokości -----------------------------------------------------


@pytest.mark.parametrize("elevation", [0.0, 10.0, 112.3, 199.25, 2499.5, -0.25, -32768.0])
def test_terrarium_roundtrip_is_within_one_256th_metre(elevation: float) -> None:
    decoded = decode_terrarium(*encode_terrarium(elevation))
    assert abs(decoded - elevation) <= 1 / 256


def test_terrarium_known_channel_values() -> None:
    # 10 m → 32778 = 128·256 + 10 → (128, 10, 0); 0 m → (128, 0, 0)
    assert encode_terrarium(10.0) == (128, 10, 0)
    assert encode_terrarium(0.0) == (128, 0, 0)
    assert decode_terrarium(128, 10, 0) == 10.0
    assert decode_terrarium(127, 255, 255) == pytest.approx(-1 / 256)


def test_terrarium_rejects_values_outside_range_instead_of_clipping() -> None:
    with pytest.raises(TerrainTileError) as exc:
        encode_terrarium(40000.0)
    assert exc.value.reason_code == REASON_IMPLAUSIBLE


def test_control_dem_png_decodes_to_expected_heights() -> None:
    """Kontrolny kafel: stałe 10 m w lewej połowie i 250,5 m w prawej; PNG po dekodowaniu zwraca te wartości."""
    size = TILE_SIZE_PX
    heights = [10.0 if col < size // 2 else 250.5 for _ in range(size) for col in range(size)]
    png = encode_png(terrarium_rgb_bytes(heights), size)
    width, height, rgb = decode_png_rgb(png)
    assert (width, height) == (size, size)
    left = decode_terrarium(*rgb[0:3])
    right_offset = (size - 1) * 3
    right = decode_terrarium(*rgb[right_offset : right_offset + 3])
    assert left == 10.0
    assert right == 250.5


def test_png_encoder_rejects_wrong_buffer_size() -> None:
    with pytest.raises(ValueError):
        encode_png(b"\x00" * 10, 256)


# --- ekstruzja: wysokość względna, null ≠ 0 -------------------------------------------------------------------------


def test_known_height_of_ten_metres_gives_expected_extrusion() -> None:
    assert extrusion_height_m(10.0) == 10.0
    assert extrusion_height_m(0.0) == 0.0  # prawdziwe 0 z planu pozostaje zerem


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), -3.0, True])
def test_missing_or_invalid_height_is_never_zero(value) -> None:  # type: ignore[no-untyped-def]
    assert extrusion_height_m(value) is None


# --- geometria kafli ------------------------------------------------------------------------------------------------


def test_tile_bounds_cover_the_world_at_zoom_zero() -> None:
    min_x, min_y, max_x, max_y = tile_bounds_3857(TileCoord(0, 0, 0))
    assert min_x == pytest.approx(-20037508.34, abs=0.01) and max_x == pytest.approx(20037508.34, abs=0.01)
    assert min_y == pytest.approx(-20037508.34, abs=0.01) and max_y == pytest.approx(20037508.34, abs=0.01)


def test_lonlat_bounds_contain_krakow_rynek() -> None:
    west, south, east, north = tile_bounds_lonlat(KRAKOW_Z12)
    assert west <= 19.937 <= east and south <= 50.0617 <= north


def test_sample_points_start_north_west_and_include_edges() -> None:
    points = sample_points_3857(KRAKOW_Z12)
    min_x, min_y, max_x, max_y = tile_bounds_3857(KRAKOW_Z12)
    assert len(points) == SAMPLE_GRID_SIDE**2
    assert points[0] == (min_x, max_y)
    assert points[SAMPLE_GRID_SIDE - 1][0] == pytest.approx(max_x)
    assert points[-1] == (pytest.approx(max_x), pytest.approx(min_y))


def test_sample_spacing_shrinks_with_zoom() -> None:
    low = sample_spacing_m(TileCoord(10, 0, 0), 50.0)
    high = sample_spacing_m(TileCoord(13, 0, 0), 50.0)
    assert high == pytest.approx(low / 8)
    assert 150 < high < 170  # ok. 160 m przy z13 na szerokości 50° (wartość z metadanych)


def test_resample_preserves_corner_samples_and_is_bilinear() -> None:
    side = 3
    grid = [0.0, 10.0, 20.0, 100.0, 110.0, 120.0, 200.0, 210.0, 220.0]
    out = resample_bilinear(grid, side, 5)
    assert out[0] == 0.0 and out[4] == 20.0 and out[20] == 200.0 and out[24] == 220.0
    assert out[12] == pytest.approx(110.0)  # środek siatki
    assert out[2] == pytest.approx(10.0)


# --- walidacja: brak danych ≠ 0 m -----------------------------------------------------------------------------------


def test_validate_samples_rejects_missing_value_instead_of_zero_filling() -> None:
    values: list[float | None] = [100.0] * SAMPLE_GRID_SIDE**2
    values[7] = None
    with pytest.raises(TerrainTileError) as exc:
        validate_samples(values)
    assert exc.value.reason_code == REASON_INCOMPLETE


def test_validate_samples_rejects_wrong_count_nan_and_implausible() -> None:
    with pytest.raises(TerrainTileError) as short:
        validate_samples([1.0] * 10)
    assert short.value.reason_code == REASON_INCOMPLETE
    with pytest.raises(TerrainTileError) as nan:
        validate_samples([float("nan")] * SAMPLE_GRID_SIDE**2)
    assert nan.value.reason_code == REASON_INCOMPLETE
    with pytest.raises(TerrainTileError) as high:
        validate_samples([9000.0] * SAMPLE_GRID_SIDE**2)
    assert high.value.reason_code == REASON_IMPLAUSIBLE


def test_validate_samples_accepts_real_fixture() -> None:
    values = validate_samples(_fixture_heights())
    assert len(values) == 441 and 199 < min(values) < max(values) < 300


# --- obszar demonstracyjny i zakres powiększeń ----------------------------------------------------------------------


def test_demo_region_contains_only_corpus_communes() -> None:
    communes = demo_region_communes()
    assert {item["name"] for item in communes} == {
        "Czarny Bór", "Legnica", "Kraków", "Warszawa", "Bielsko-Biała", "Pisz", "Ruciane-Nida",
    }
    region = load_demo_region()
    ensure_servable(KRAKOW_Z12, region)  # nie podnosi wyjątku


def test_tile_outside_demo_region_is_refused() -> None:
    gdansk = TileCoord(12, 2252, 1334)  # okolice Gdańska — poza korpusem
    with pytest.raises(TerrainTileError) as exc:
        ensure_servable(gdansk, load_demo_region())
    assert exc.value.reason_code == REASON_OUTSIDE_DEMO_REGION


@pytest.mark.parametrize("zoom", [MIN_ZOOM - 1, MAX_ZOOM + 1, 0])
def test_zoom_outside_range_is_refused(zoom: int) -> None:
    whole_world = DemoRegion((("x", (-180.0, -90.0, 180.0, 90.0)),))
    with pytest.raises(TerrainTileError) as exc:
        ensure_servable(TileCoord(zoom, 0, 0), whole_world)
    assert exc.value.reason_code == REASON_ZOOM_OUT_OF_RANGE


def test_invalid_tile_grid_coordinate_is_refused() -> None:
    with pytest.raises(TerrainTileError):
        ensure_servable(TileCoord(10, 5000, 1), load_demo_region())


# --- adapter REST NMT (zamrożona odpowiedź) -------------------------------------------------------------------------


def test_parse_point_list_real_fixture() -> None:
    heights = parse_point_list(_fixture_body(), 441)
    assert len(heights) == 441 and all(isinstance(item, float) for item in heights)


def test_parse_point_list_rejects_count_mismatch_and_marks_garbage_rows_none() -> None:
    with pytest.raises(TerrainTileError):
        parse_point_list("1 2 3.0,4 5 6.0", 3)
    parsed = parse_point_list("1 2 3.5,4 5 brak,7 8", 3)
    assert parsed == [3.5, None, None]


def test_rest_source_splits_requests_by_url_length_and_joins_in_order() -> None:
    body = _fixture_body().split(",")
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        listing = request.url.params["list"].split(",")
        # Usługa odpowiada w kolejności zapytania; tu odtwarzamy kolejne wiersze zamrożonej odpowiedzi.
        start = sum(len(item.url.params["list"].split(",")) for item in requests[:-1])
        return httpx.Response(200, text=",".join(body[start : start + len(listing)]))

    source = GugikRestElevationSource(
        "https://services.gugik.gov.pl/nmt/", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    heights = source.heights(sample_points_3857(KRAKOW_Z12))
    assert len(requests) == 2  # 433 + 8 punktów; adres ≤ 7000 znaków
    assert all(len(str(item.url)) <= 7200 for item in requests)
    assert heights == _fixture_heights()
    first = requests[0].url.params["list"].split(",")[0].split()
    assert len(first) == 2 and first[0].isdigit() and first[1].isdigit()  # northing easting, całkowite metry


@pytest.mark.parametrize(
    "response",
    [httpx.Response(414, text="Request-URI Too Long"), httpx.Response(500), httpx.Response(200, text="1 2 3.0")],
)
def test_rest_source_failure_is_unavailable_not_zero(response: httpx.Response) -> None:
    source = GugikRestElevationSource(
        "https://services.gugik.gov.pl/nmt/", client=httpx.Client(transport=httpx.MockTransport(lambda _r: response))
    )
    with pytest.raises(TerrainTileError) as exc:
        source.heights(sample_points_3857(KRAKOW_Z12)[:3])
    assert exc.value.reason_code == REASON_SOURCE_UNAVAILABLE


def test_rest_source_transport_error_is_unavailable() -> None:
    def boom(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timeout")

    source = GugikRestElevationSource(
        "https://services.gugik.gov.pl/nmt/", client=httpx.Client(transport=httpx.MockTransport(boom))
    )
    with pytest.raises(TerrainTileError) as exc:
        source.heights(sample_points_3857(KRAKOW_Z12)[:2])
    assert exc.value.reason_code == REASON_SOURCE_UNAVAILABLE


def test_rest_source_rejects_non_http_base_url() -> None:
    with pytest.raises(ValueError):
        GugikRestElevationSource("file:///etc/passwd")


# --- serwis: magazyn, budżet, kafel z rzeczywistych danych ----------------------------------------------------------


def test_service_builds_real_tile_decodes_to_source_heights_and_caches() -> None:
    source = FixtureSource()
    service = _service(source)
    first = service.get_tile(KRAKOW_Z12)
    assert not first.cached and source.calls == 1
    width, height, rgb = decode_png_rgb(first.png)
    assert (width, height) == (256, 256)
    heights = _fixture_heights()
    north_west = decode_terrarium(*rgb[0:3])
    south_east = decode_terrarium(*rgb[-3:])
    assert north_west == pytest.approx(heights[0], abs=1 / 256 + 1e-6)
    assert south_east == pytest.approx(heights[-1], abs=1 / 256 + 1e-6)
    decoded = [decode_terrarium(*rgb[i : i + 3]) for i in range(0, len(rgb), 3)]
    assert min(decoded) >= min(heights) - 0.01 and max(decoded) <= max(heights) + 0.01
    second = service.get_tile(KRAKOW_Z12)
    assert second.cached and second.png == first.png and second.etag == first.etag and source.calls == 1


def test_etag_depends_on_release_pin() -> None:
    store = MemoryTileStore()
    a = _service(store=store).get_tile(KRAKOW_Z12)
    other = TerrainTileService(
        FixtureSource(), store, load_demo_region(), encode_png, release="other-release", budget=FetchBudget(1, 60.0)
    )
    b = other.get_tile(KRAKOW_Z12)
    assert a.png == b.png and a.etag != b.etag


def test_budget_blocks_uncached_builds_but_not_cached_tiles() -> None:
    clock = [0.0]
    budget = FetchBudget(1, 60.0, clock=lambda: clock[0])
    store = MemoryTileStore()
    service = TerrainTileService(FixtureSource(), store, load_demo_region(), encode_png, release="r", budget=budget)
    service.get_tile(KRAKOW_Z12)
    other = TileCoord(12, 2275, 1388)
    with pytest.raises(TerrainTileError) as exc:
        service.get_tile(other)
    assert exc.value.reason_code == REASON_BUDGET_EXHAUSTED
    assert service.get_tile(KRAKOW_Z12).cached  # z magazynu — bez budżetu
    clock[0] = 61.0
    service.get_tile(other)  # okno minęło


def test_budget_validates_parameters() -> None:
    with pytest.raises(ValueError):
        FetchBudget(0, 60.0)
    with pytest.raises(ValueError):
        FetchBudget(1, 0.0)


def test_incomplete_source_never_produces_a_tile() -> None:
    class Gappy(FixtureSource):
        def heights(self, points_3857):  # type: ignore[no-untyped-def]
            values: list[float | None] = list(_fixture_heights())
            values[100] = None
            return values

    store = MemoryTileStore()
    service = _service(Gappy(), store)
    with pytest.raises(TerrainTileError) as exc:
        service.get_tile(KRAKOW_Z12)
    assert exc.value.reason_code == REASON_INCOMPLETE
    assert store.get(KRAKOW_Z12) is None


def test_unexpected_adapter_exception_becomes_unavailable() -> None:
    class Broken(FixtureSource):
        def heights(self, points_3857):  # type: ignore[no-untyped-def]
            raise RuntimeError("boom")

    with pytest.raises(TerrainTileError) as exc:
        _service(Broken()).get_tile(KRAKOW_Z12)
    assert exc.value.reason_code == REASON_SOURCE_UNAVAILABLE


# --- magazyn dyskowy ------------------------------------------------------------------------------------------------


def test_disk_store_roundtrip_manifest_and_release_isolation(tmp_path: Path) -> None:
    store = DiskTileStore(tmp_path, "gugik-nmt-rest-2026-11")
    assert store.get(KRAKOW_Z12) is None
    store.put(KRAKOW_Z12, b"png-bytes")
    assert store.get(KRAKOW_Z12) == b"png-bytes"
    manifest = json.loads((store.base / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["release"] == "gugik-nmt-rest-2026-11" and manifest["source_id"] == "nmt"
    assert DiskTileStore(tmp_path, "gugik-nmt-rest-2027-01").get(KRAKOW_Z12) is None  # inne wydanie = pusty magazyn
    assert not list(store.base.rglob("*.tmp"))


def test_disk_store_survives_unwritable_root(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    store = DiskTileStore(blocker, "r")  # katalog nadrzędny jest plikiem
    store.put(KRAKOW_Z12, b"x")  # nie podnosi wyjątku
    assert store.get(KRAKOW_Z12) is None


def test_disk_store_treats_empty_file_as_miss(tmp_path: Path) -> None:
    store = DiskTileStore(tmp_path, "r")
    store.put(KRAKOW_Z12, b"")
    assert store.get(KRAKOW_Z12) is None


# --- endpoint HTTP ----------------------------------------------------------------------------------------------------


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from app.routers import terrain_tiles as router_module

    service = _service()
    app = FastAPI()
    app.include_router(router_module.router)
    app.dependency_overrides[router_module._service] = lambda: service
    return TestClient(app)


def test_tile_endpoint_returns_terrarium_png_with_provenance_headers(client: TestClient) -> None:
    response = client.get("/api/v1/map/terrain/12/2274/1388.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-terrain-encoding"] == "terrarium"
    assert response.headers["x-terrain-source"] == "nmt"
    assert response.headers["x-terrain-release"] == "test-release"
    assert response.headers["x-terrain-cache"] == "miss"
    again = client.get("/api/v1/map/terrain/12/2274/1388.png", headers={"If-None-Match": response.headers["etag"]})
    assert again.status_code == 304


def test_tile_endpoint_outside_region_and_zoom_is_404_with_code(client: TestClient) -> None:
    outside = client.get("/api/v1/map/terrain/12/2252/1334.png")
    assert outside.status_code == 404 and outside.json()["detail"]["code"] == REASON_OUTSIDE_DEMO_REGION
    zoom = client.get("/api/v1/map/terrain/16/36000/22000.png")
    assert zoom.status_code == 404 and zoom.json()["detail"]["code"] == REASON_ZOOM_OUT_OF_RANGE


def test_tile_endpoint_maps_budget_and_source_errors(client: TestClient) -> None:
    from app.routers import terrain_tiles as router_module

    class Exhausted:
        def get_tile(self, coord: TileCoord):  # type: ignore[no-untyped-def]
            raise TerrainTileError(REASON_BUDGET_EXHAUSTED, "limit")

    client.app.dependency_overrides[router_module._service] = lambda: Exhausted()  # type: ignore[attr-defined]
    busy = client.get("/api/v1/map/terrain/12/2274/1388.png")
    assert busy.status_code == 429 and busy.headers["retry-after"] == "30"

    class Down:
        def get_tile(self, coord: TileCoord):  # type: ignore[no-untyped-def]
            raise TerrainTileError(REASON_SOURCE_UNAVAILABLE, "down")

    client.app.dependency_overrides[router_module._service] = lambda: Down()  # type: ignore[attr-defined]
    assert client.get("/api/v1/map/terrain/12/2274/1388.png").status_code == 503


def test_metadata_documents_units_heights_source_release_and_demo_scope(client: TestClient) -> None:
    body = client.get("/api/v1/map/terrain/metadata").json()
    assert body["encoding"] == "terrarium" and body["vertical_unit"] == "m"
    assert body["tile_url_template"] == "/api/v1/map/terrain/{z}/{x}/{y}.png"
    assert (body["min_zoom"], body["max_zoom"]) == (9, 13)
    assert body["vertical_datum"] is None  # niepotwierdzony dla REST — nie zgadujemy
    assert "nie jest bryłą" in body["label"] or "nie jest bryła" in body["label"] or "nie jest" in body["label"]
    assert "max_building_height_m" in body["heights"]["extrusion"] and "0 m" in body["heights"]["null_policy"]
    assert body["source"]["source_id"] == "nmt" and body["source"]["release"]
    assert body["exaggeration_min"] == 1.0 and body["exaggeration_max"] >= body["exaggeration_default"]
    assert len(body["demo_communes"]) == 7 and "korpusu" in body["demo_region_note"]


def test_disabled_tiles_return_404(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.routers import terrain_tiles as router_module

    monkeypatch.setattr(router_module.settings, "terrain_tiles_enabled", False)
    app = FastAPI()
    app.include_router(router_module.router)
    response = TestClient(app).get("/api/v1/map/terrain/12/2274/1388.png")
    assert response.status_code == 404 and response.json()["detail"]["code"] == "TERRAIN_TILES_DISABLED"


def test_one_tile_height_range_matches_known_krakow_relief() -> None:
    """Rzeczywisty przypadek: kafel obejmuje Kopiec Kościuszki/Wisłę — rozpiętość >50 m i brak zer."""
    heights = _fixture_heights()
    assert max(heights) - min(heights) > 50
    assert all(math.isfinite(item) and item > 0 for item in heights)
