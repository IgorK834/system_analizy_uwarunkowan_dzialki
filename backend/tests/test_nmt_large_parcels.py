"""Działki, dla których sekcja terenu zawodziła za każdym razem (t408).

Geometrie są syntetyczne; teksty błędów i limit 100 000 m² odpowiadają zachowaniu usługi
potwierdzonemu zapytaniami z 2026-12-24.
"""

from __future__ import annotations

import asyncio
import math
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
import respx
import shapely
from shapely import wkt
from shapely.geometry import MultiPolygon, Polygon, box

from app.core.settings import settings
from app.modules.analysis.application.terrain import ReliefOutcome
from app.services import nmt
from app.services.context import (
    ContextResult,
    ContextSectionResult,
    _finalize_section,
    complete_nmt_section,
)
from app.services.nmt import (
    REASON_AREA_LIMIT,
    REASON_HTTP_ERROR,
    REASON_PARTIAL_COVERAGE,
    REASON_REPORTED_ERROR,
    REASON_TIMEOUT,
    NmtServiceUnavailableError,
    TerrainExtremes,
    TerrainNoCoverage,
    fetch_terrain_extremes,
    fetch_terrain_extremes_in_parts,
    partition_for_service,
)
from app.services.terrain import build_terrain_result, raster_has_heights
from app.shared.labels import label
from app.shared.provenance import Provenance

X, Y = 500_000.0, 500_000.0
LARGE = box(X, Y, X + 1000, Y + 400)  # 40 ha
NO_DATA = ("2500", "0")


def _body(part, hmin: str, hmax: str, *, points: int = 900, grid: int = 10) -> str:
    return (
        f"Polygon area:\t{part.area}\nPoints count:\t{points}\nGrid size [m]:\t{grid}\n"
        f"Hmin:\t{hmin}\nHmax:\t{hmax}\n"
    )


def _sent_polygon(request: httpx.Request):
    raw = request.content.decode() if request.method == "POST" else request.url.query.decode()
    return wkt.loads(parse_qs(raw)["polygon"][0])


def _heights_by_x(request: httpx.Request) -> httpx.Response:
    """Teren rosnący ku wschodowi: każda część ma własne skrajne wartości."""
    part = _sent_polygon(request)
    min_x, _, max_x, _ = part.bounds
    return httpx.Response(
        200, text=_body(part, f"{100 + (min_x - X) / 100:.2f}", f"{100 + (max_x - X) / 100:.2f}")
    )


def _mock(side_effect) -> tuple[respx.Route, respx.Route]:
    return (
        respx.get(settings.nmt_base_url).mock(side_effect=side_effect),
        respx.post(settings.nmt_base_url).mock(side_effect=side_effect),
    )


def _circle(vertices: int, radius: float) -> Polygon:
    return Polygon(
        [
            (X + radius * math.cos(2 * math.pi * i / vertices), Y + radius * math.sin(2 * math.pi * i / vertices))
            for i in range(vertices)
        ]
    )


@pytest.mark.asyncio
@respx.mock
async def test_parcel_over_limit_is_not_sent_and_has_permanent_reason() -> None:
    get, post = _mock(_heights_by_x)

    with pytest.raises(NmtServiceUnavailableError) as caught:
        await fetch_terrain_extremes(LARGE)

    assert caught.value.reason_code == REASON_AREA_LIMIT
    assert caught.value.source_metadata.response_status is None
    assert not get.called and not post.called


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(("vertices", "method"), [(20, "GET"), (400, "POST")])
async def test_long_polygon_goes_as_post_with_identical_wkt(vertices: int, method: str) -> None:
    get, post = _mock(_heights_by_x)
    geometry = _circle(vertices, 100)

    await fetch_terrain_extremes(geometry)

    request = (get if method == "GET" else post).calls.last.request
    assert get.called == (method == "GET") and post.called == (method == "POST")
    assert _sent_polygon(request).equals_exact(wkt.loads(geometry.wkt), 0)


@pytest.mark.asyncio
@respx.mock
async def test_very_long_query_no_longer_raises_invalid_url(caplog: pytest.LogCaptureFixture) -> None:
    """Ponad 65 536 znaków: httpx.URL rzucał InvalidURL, a sekcja kończyła się UNEXPECTED_ERROR."""
    _, post = _mock(_heights_by_x)
    geometry = _circle(4436, 100)
    assert len(geometry.wkt) > 65_536

    with caplog.at_level("DEBUG", logger="app.services.nmt"):
        result = await fetch_terrain_extremes(geometry)

    assert isinstance(result, TerrainExtremes)
    assert post.call_count == 1


@pytest.mark.parametrize(
    "geometry",
    [
        LARGE,
        Polygon(box(X, Y, X + 900, Y + 900).exterior, [box(X + 100, Y + 100, X + 800, Y + 800).exterior.coords]),
        MultiPolygon([box(X, Y, X + 500, Y + 500), box(X + 900, Y, X + 910, Y + 10)]),
        Polygon([(X, Y), (X + 2000, Y + 30), (X + 2000, Y + 130), (X + 100, Y + 100), (X + 90, Y + 900), (X, Y + 900)]),
    ],
    ids=["rectangle", "hole", "multipolygon", "concave"],
)
def test_partition_covers_the_parcel_exactly_within_the_limit(geometry) -> None:
    parts = partition_for_service(geometry)

    assert all(part.area <= nmt.SERVICE_AREA_LIMIT_M2 for part in parts)
    assert shapely.union_all(parts).symmetric_difference(geometry).area < 1e-3
    assert sum(part.area for part in parts) == pytest.approx(geometry.area, abs=1e-3)


@pytest.mark.asyncio
@respx.mock
async def test_parts_combine_min_of_mins_and_max_of_maxes_with_provenance() -> None:
    get, post = _mock(_heights_by_x)

    result = await fetch_terrain_extremes_in_parts(LARGE)

    assert isinstance(result, TerrainExtremes)
    assert (result.min_height_m, result.max_height_m, result.height_difference_m) == (100.0, 110.0, 10.0)
    assert result.part_count == get.call_count + post.call_count == 5
    assert (result.grid_size_m, result.sampled_points) == (10.0, 4500)
    url = result.source_metadata.source_url
    assert f"part_count={result.part_count}" in url and "polygon_sha256=" in url
    assert "POLYGON" not in url


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    ("reply", "reason", "calls_for_bad_part"),
    [
        (httpx.Response(503), REASON_HTTP_ERROR, 2),
        (httpx.Response(429), REASON_HTTP_ERROR, 1),
        (httpx.ReadTimeout("x"), REASON_TIMEOUT, 2),
        (httpx.Response(200, text="error\tNiepoprawny poligon\n"), REASON_REPORTED_ERROR, 1),
    ],
    ids=["503-retried", "429-not-retried", "timeout-retried", "reported"],
)
async def test_one_failed_part_makes_the_whole_section_unavailable(reply, reason, calls_for_bad_part) -> None:
    bad_calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        if _sent_polygon(request).bounds[0] == X:
            bad_calls.append(1)
            if isinstance(reply, Exception):
                raise reply
            return reply
        return _heights_by_x(request)

    _mock(respond)

    with pytest.raises(NmtServiceUnavailableError) as caught:
        await fetch_terrain_extremes_in_parts(LARGE)

    assert caught.value.reason_code == reason
    assert len(bad_calls) == calls_for_bad_part


@pytest.mark.asyncio
@respx.mock
async def test_single_transient_failure_is_retried() -> None:
    seen: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        key = _sent_polygon(request).wkt
        seen.append(key)
        return httpx.Response(502) if len(seen) == 1 else _heights_by_x(request)

    _mock(respond)

    result = await fetch_terrain_extremes_in_parts(LARGE)

    assert result.max_height_m == 110.0
    assert len(seen) == result.part_count + 1


@pytest.mark.asyncio
@respx.mock
async def test_all_parts_without_data_is_no_coverage_not_flat_terrain() -> None:
    _mock(lambda request: httpx.Response(200, text=_body(_sent_polygon(request), *NO_DATA)))

    result = await fetch_terrain_extremes_in_parts(LARGE)

    assert isinstance(result, TerrainNoCoverage)
    assert result.warnings and "płaskiego" in result.warnings[0]


@pytest.mark.asyncio
@respx.mock
async def test_some_parts_without_data_is_unavailable_not_a_partial_range() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        part = _sent_polygon(request)
        if part.bounds[0] == X:
            return httpx.Response(200, text=_body(part, *NO_DATA))
        return _heights_by_x(request)

    _mock(respond)

    with pytest.raises(NmtServiceUnavailableError) as caught:
        await fetch_terrain_extremes_in_parts(LARGE)

    assert caught.value.reason_code == REASON_PARTIAL_COVERAGE


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(("side_m", "expected"), [(0.5, "ok"), (20.0, REASON_PARTIAL_COVERAGE)])
async def test_unsampled_crumb_is_ignored_but_a_real_part_is_not(side_m: float, expected: str) -> None:
    geometry = MultiPolygon([box(X, Y, X + 400, Y + 400), box(X + 900, Y, X + 900 + side_m, Y + side_m)])

    def respond(request: httpx.Request) -> httpx.Response:
        part = _sent_polygon(request)
        if part.bounds[0] >= X + 900:
            return httpx.Response(200, text=_body(part, *NO_DATA, points=0, grid=0))
        return _heights_by_x(request)

    _mock(respond)

    if expected == "ok":
        assert isinstance(await fetch_terrain_extremes_in_parts(geometry), TerrainExtremes)
    else:
        with pytest.raises(NmtServiceUnavailableError) as caught:
            await fetch_terrain_extremes_in_parts(geometry)
        assert caught.value.reason_code == expected


@pytest.mark.asyncio
@respx.mock
async def test_parcel_needing_too_many_parts_sends_nothing() -> None:
    get, post = _mock(_heights_by_x)

    with pytest.raises(NmtServiceUnavailableError) as caught:
        await fetch_terrain_extremes_in_parts(box(X, Y, X + 4000, Y + 3000))  # 1200 ha

    assert caught.value.reason_code == REASON_AREA_LIMIT
    assert not get.called and not post.called


@pytest.mark.asyncio
@respx.mock
async def test_section_deadline_stops_the_remaining_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return _heights_by_x(request)

    _mock(slow)
    monkeypatch.setattr(nmt, "PARTS_DEADLINE_S", 0.05)

    with pytest.raises(NmtServiceUnavailableError) as caught:
        await asyncio.wait_for(fetch_terrain_extremes_in_parts(LARGE), 2)

    assert caught.value.reason_code == REASON_TIMEOUT


@pytest.mark.asyncio
@respx.mock
async def test_limit_reported_by_the_service_gets_the_same_reason() -> None:
    _mock(
        lambda request: httpx.Response(200, text="error:\tPowierzchnia poligonu (50000) większa niż 40000 m2\r\n")
    )

    with pytest.raises(NmtServiceUnavailableError) as caught:
        await fetch_terrain_extremes(box(X, Y, X + 200, Y + 250))

    assert caught.value.reason_code == REASON_AREA_LIMIT


@pytest.mark.asyncio
@respx.mock
async def test_frozen_real_rejection_is_classified_as_the_area_limit() -> None:
    fixtures = Path(__file__).parent / "fixtures" / "parcels" / "long_geometry"
    _mock(
        lambda request: httpx.Response(
            200, text=(fixtures / "real-025-281603-4-0001-431-66.nmt.txt").read_text(encoding="utf-8")
        )
    )

    with pytest.raises(NmtServiceUnavailableError) as caught:
        await fetch_terrain_extremes(box(X, Y, X + 100, Y + 100))

    assert caught.value.reason_code == REASON_AREA_LIMIT


def _context(nmt_section: ContextSectionResult) -> ContextResult:
    empty = ContextSectionResult(section="isok", status="available")
    return ContextResult(kiut=empty, isok=empty, gdos=empty, nmt=nmt_section)


def _over_limit_section() -> ContextSectionResult:
    return _finalize_section("nmt", nmt._area_limit_error("https://example.test/nmt"))


@pytest.mark.asyncio
@respx.mock
async def test_raster_heights_leave_only_the_crosscheck_out_without_extra_requests() -> None:
    get, post = _mock(_heights_by_x)

    result = await complete_nmt_section(_context(_over_limit_section()), LARGE, raster_has_heights=True)

    assert not get.called and not post.called
    assert result.nmt.informational is True
    assert result.nmt.reason_code == REASON_AREA_LIMIT
    assert "Kontroli krzyżowej" in result.nmt.warnings[0]
    assert "tymczasowo" not in result.nmt.warnings[0]


@pytest.mark.asyncio
@respx.mock
async def test_without_raster_heights_the_parts_complete_the_section() -> None:
    _mock(_heights_by_x)

    result = await complete_nmt_section(_context(_over_limit_section()), LARGE, raster_has_heights=False)
    relief = ReliefOutcome(
        "unavailable", "RASTER_TOO_LARGE", provenance=Provenance(source_id="nmt_wcs", complete=False)
    )
    terrain = build_terrain_result(result.nmt, relief)

    assert terrain.status == "available" and terrain.elevation_method == "polygon_service"
    assert terrain.height_difference_m == 10.0
    assert "5 części" in terrain.elevation_note and "mogą wykraczać" in terrain.elevation_note


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    ("geometry", "reply", "reason"),
    [
        (box(X, Y, X + 4000, Y + 3000), httpx.Response(500), REASON_AREA_LIMIT),
        (LARGE, httpx.Response(404), REASON_HTTP_ERROR),
    ],
    ids=["too-large", "rejected"],
)
async def test_permanent_failures_do_not_claim_a_temporary_outage(geometry, reply, reason) -> None:
    _mock(lambda request: reply)

    result = await complete_nmt_section(_context(_over_limit_section()), geometry, raster_has_heights=False)

    assert result.nmt.status == "unavailable" and result.nmt.reason_code == reason
    assert "tymczasowo" not in result.nmt.warnings[0]
    assert result.nmt.informational is False


@pytest.mark.asyncio
async def test_unexpected_error_in_parts_stays_inside_the_section(monkeypatch: pytest.MonkeyPatch) -> None:
    async def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("x")

    monkeypatch.setattr("app.services.context.fetch_terrain_extremes_in_parts", boom)

    result = await complete_nmt_section(_context(_over_limit_section()), LARGE, raster_has_heights=False)

    assert result.nmt.status == "error"


@pytest.mark.asyncio
async def test_other_reasons_are_left_alone() -> None:
    section = ContextSectionResult(section="nmt", status="unavailable", reason_code=REASON_TIMEOUT)
    context = _context(section)

    assert await complete_nmt_section(context, LARGE, raster_has_heights=False) is context
    assert raster_has_heights(None) is False
    assert raster_has_heights(ReliefOutcome("unavailable", "RASTER_TOO_LARGE")) is False


def test_new_reason_codes_have_polish_labels() -> None:
    for code in (REASON_AREA_LIMIT, REASON_PARTIAL_COVERAGE):
        assert label("reason", code) != label("reason", "NIEZNANY_KOD")
