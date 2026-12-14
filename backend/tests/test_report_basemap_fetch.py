"""Podkład ortofotomapy w snapshocie raportu (#334): pobranie kafli, zszycie, reprojekcja, ścieżki awarii, determinizm."""

from __future__ import annotations

import asyncio
import hashlib
import io
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.core.settings import settings
from app.services import report_basemap_fetch as fetch_module
from app.services.report_basemap_fetch import (
    choose_zoom,
    fetch_report_basemap,
    neutral_reference,
    tile_range,
)
from app.services.report_map_basemap import load_basemap_image
from app.services.report_map_snapshot import compute_report_frame
from app.services.wms_tiles import TileOutOfCoverageError, WmsTileUnavailableError
from tests.report_map_reference import load_fixture

FIXTURES = Path(__file__).parent / "fixtures" / "source_contracts"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)


def _frame() -> dict[str, float]:
    response, parcel = load_fixture("multizone")
    return compute_report_frame(response, parcel)


def _getter(content: bytes):
    async def get_tile(z: int, x: int, y: int) -> SimpleNamespace:
        return SimpleNamespace(content=content)

    return get_tile


def _run(**kwargs):
    return asyncio.run(fetch_report_basemap(_frame(), now=NOW, **kwargs))


def test_success_builds_artifact_reference_with_provenance() -> None:
    tile = (FIXTURES / "orto_wmts_tile_krakow_z19.jpg").read_bytes()
    result = _run(get_tile=_getter(tile))
    ref = result.reference
    assert ref["mode"] == "artifact" and result.png is not None
    assert ref["sha256"] == hashlib.sha256(result.png).hexdigest()
    assert ref["crs"] == "EPSG:2180" and ref["source_id"] == "orto_wmts"
    assert ref["attribution"] == "Ortofotomapa: GUGiK, Geoportal.gov.pl"
    assert ref["license"] and ref["fetched_at"].startswith("2026-12-13T10:00:00")
    assert ref["tile_count"] == len(ref["tiles"]) >= 1
    assert all(len(t["sha256"]) == 64 for t in ref["tiles"])
    image = Image.open(io.BytesIO(result.png))
    assert image.size == (ref["width_px"], ref["height_px"])
    # Kadr leży w EPSG:2180: obraz ma ten sam stosunek boków co kadr.
    frame = _frame()
    assert image.width / image.height == pytest.approx(
        (frame["max_x"] - frame["min_x"]) / (frame["max_y"] - frame["min_y"]), rel=0.02
    )


def test_fetch_is_deterministic_for_identical_tiles() -> None:
    tile = (FIXTURES / "orto_wmts_tile_krakow_z19.jpg").read_bytes()
    assert _run(get_tile=_getter(tile)).png == _run(get_tile=_getter(tile)).png


def test_stored_artifact_is_loaded_back_with_sha_check() -> None:
    tile = (FIXTURES / "orto_wmts_tile_krakow_z19.jpg").read_bytes()
    result = _run(get_tile=_getter(tile))
    frame = _frame()
    loaded = load_basemap_image(result.reference, frame, "", stored_png=result.png)
    assert loaded is not None
    tampered = load_basemap_image(result.reference, frame, "", stored_png=result.png[:-8] + b"00000000")
    assert getattr(tampered, "image", None) is None or tampered != loaded


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (TileOutOfCoverageError("poza zasięgiem"), "no_coverage"),
        (WmsTileUnavailableError("503"), "source_unavailable"),
        (asyncio.TimeoutError(), "source_unavailable"),
    ],
)
def test_source_failures_become_explicit_unavailable_reference(error: Exception, reason: str) -> None:
    async def failing(z: int, x: int, y: int):
        raise error

    result = _run(get_tile=failing)
    assert result.png is None
    assert result.reference["mode"] == "unavailable" and result.reference["reason_code"] == reason
    assert result.reference["attempted_at"].startswith("2026-12-13")


def test_transparent_tile_outside_poland_is_no_coverage() -> None:
    tile = (FIXTURES / "orto_wmts_tile_outside_poland_z14.png").read_bytes()
    result = _run(get_tile=_getter(tile))
    assert result.png is None and result.reference["reason_code"] == "no_coverage"


def test_garbage_tile_is_invalid_tiles_not_an_exception() -> None:
    result = _run(get_tile=_getter(b"<xml>not an image</xml>"))
    assert result.png is None and result.reference["reason_code"] == "invalid_tiles"


def test_timeout_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "report_map_basemap_timeout_seconds", 0.05)

    async def slow(z: int, x: int, y: int):
        await asyncio.sleep(1)

    result = _run(get_tile=slow)
    assert result.reference["mode"] == "unavailable"


def test_catalog_gate_blocks_source_not_allowed_for_report(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch_module, "_catalog_entry", lambda: None)
    called: list[int] = []

    async def getter(z: int, x: int, y: int):
        called.append(z)
        raise AssertionError("nie wolno pobierać kafli bez zgody katalogu")

    result = _run(get_tile=getter)
    assert result.reference == neutral_reference("not_allowed") and called == []


def test_zoom_respects_tile_budget_and_resolution() -> None:
    frame = _frame()
    zoom, x0, y0, x1, y1 = choose_zoom(frame, min_zoom=0, max_zoom=19, max_tiles=16)
    assert (x1 - x0 + 1) * (y1 - y0 + 1) <= 16
    assert tile_range(frame, zoom) == (x0, y0, x1, y1)
    low, *_ = choose_zoom(frame, min_zoom=0, max_zoom=19, max_tiles=1)
    assert low <= zoom
