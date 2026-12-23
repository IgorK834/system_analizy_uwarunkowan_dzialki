"""Styk na poziomie szumu liczbowego (ISOK/GDOŚ) oraz przejściowe raporty wyjątku GDOŚ z HTTP 200.

Geometrie są syntetyczne (kwadrat w EPSG:2180), odpowiedzi XML napisane ręcznie.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest
import respx
from shapely.geometry import box

from app.core.settings import settings
from app.services import gdos
from app.services.context import _finalize_section
from app.services.gdos import GdosServiceUnavailableError, fetch_nature_protection_section
from app.services.isok import fetch_flood_risk_section
from app.services.risks import build_risk_section, flood_risk_result, nature_risk_result
from tests.risk_fixtures import EMPTY_COLLECTION, Zone, gdos_collection, isok_collection, mock_gdos, mock_isok

PARCEL = box(637000, 486000, 637100, 486100)
EAST = 637100.0
ECO = "GDOS:UzytkiEkologiczne"


def _zone(gap: float, **kwargs) -> Zone:
    return Zone("Z-1", (EAST + gap, 486000.0, EAST + gap + 50.0, 486100.0), **kwargs)


async def _outcome(name: str, gap: float):
    with respx.mock(assert_all_called=False) as router:
        if name == "flood":
            mock_isok(router, isok_collection(_zone(gap, likelihood="scenariusz Q 1% (raz na 100 lat)", return_period="100")))
            return await fetch_flood_risk_section(PARCEL)
        mock_gdos(router, {ECO: gdos_collection("UzytkiEkologiczne", _zone(gap, name="Testowy"))})
        return await fetch_nature_protection_section(PARCEL)


async def _published(name: str, gap: float):
    outcome = await _outcome(name, gap)
    build = flood_risk_result if name == "flood" else nature_risk_result
    section = build_risk_section(name, _finalize_section("isok" if name == "flood" else "gdos", outcome), PARCEL)
    return [build(feature) for feature in outcome.features], section


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["flood", "nature"])
@pytest.mark.parametrize("gap", [1.2e-10, 1e-7, 0.0003, 0.0007, 0.00099])
async def test_contact_below_tolerance_is_boundary_touch(name: str, gap: float) -> None:
    (risk,), section = await _published(name, gap)

    assert (risk.proximity_status, risk.distance_m, risk.touches_boundary) == ("intersection", 0.0, True)
    assert risk.intersection_area_sqm == 0.0 and risk.severity == "low"
    assert risk.geometry_geojson is not None
    properties = risk.geometry_geojson["properties"]
    assert (properties["proximity_status"], properties["distance_m"]) == ("intersection", 0.0)
    assert section.relation == "boundary_only" and section.boundary_feature_count == 1
    assert section.nearest_distance_m == 0.0
    measured = [item for item in section.proximities if item.distance_m is not None]
    assert measured and all((item.status, item.distance_m) == ("intersection", 0.0) for item in measured)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["flood", "nature"])
@pytest.mark.parametrize("gap", [0.0011, 0.004, 0.3])
async def test_real_gap_stays_near_with_positive_distance_everywhere(name: str, gap: float) -> None:
    (risk,), section = await _published(name, gap)

    assert risk.proximity_status == "near" and risk.distance_m == pytest.approx(gap, abs=5e-4)
    assert risk.distance_m > 0 and risk.geometry_geojson["properties"]["distance_m"] == risk.distance_m
    assert section.relation == "near" and section.nearest_distance_m == risk.distance_m
    measured = [item for item in section.proximities if item.distance_m is not None]
    assert measured and all(item.status == "near" and item.distance_m == risk.distance_m for item in measured)
    assert "0,0 m" not in risk.description
    if gap < 0.05:
        assert "mniej niż 0,1 m" in risk.description


# --- ows:ExceptionReport z HTTP 200 -----------------------------------------


def _report(text: str, code: str = "NoApplicableCode") -> str:
    return (
        '<ows:ExceptionReport version="2.0.0" xmlns:ows="http://www.opengis.net/ows/1.1">'
        f'<ows:Exception exceptionCode="{code}"><ows:ExceptionText>{text}</ows:ExceptionText></ows:Exception>'
        "</ows:ExceptionReport>"
    )


TRANSIENT = _report("java.util.ConcurrentModificationException\nnull")


def _by_layer(faulty: str, responses: list[str], calls: dict[str, int]):
    def respond(request: httpx.Request) -> httpx.Response:
        layer = request.url.params["typeNames"]
        calls[layer] = calls.get(layer, 0) + 1
        if layer == faulty and calls[layer] <= len(responses):
            return httpx.Response(200, text=responses[calls[layer] - 1])
        return httpx.Response(200, text=EMPTY_COLLECTION)

    return respond


async def _run(responses: list[str], calls: dict[str, int]):
    with respx.mock(assert_all_called=False) as router:
        router.get(url__startswith=settings.gdos_wfs_base_url).mock(side_effect=_by_layer(ECO, responses, calls))
        return await fetch_nature_protection_section(PARCEL)


@pytest.mark.asyncio
async def test_transient_exception_report_is_retried_and_section_stays_complete() -> None:
    calls: dict[str, int] = {}

    section = await _run([TRANSIENT, TRANSIENT], calls)

    assert calls[ECO] == 3
    assert len(section.proximities) == len(gdos.GDOS_PROTECTION_LAYERS)


@pytest.mark.asyncio
async def test_persistent_transient_report_is_bounded_and_unavailable() -> None:
    calls: dict[str, int] = {}

    with pytest.raises(GdosServiceUnavailableError) as raised:
        await _run([TRANSIENT] * 10, calls)

    assert calls[ECO] == gdos.GDOS_MAX_ATTEMPTS == 3
    assert raised.value.reason_code == "INVALID_RESPONSE"
    section = build_risk_section("nature", _finalize_section("gdos", raised.value), PARCEL)
    assert section.status == "unavailable" and section.relation == "unknown" and section.feature_count is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "report",
    [
        _report("Join filter inconsistent with regard to feature types"),
        _report("Missing typeNames parameter", "MissingParameterValue"),
        _report("Invalid parameter bbox", "InvalidParameterValue"),
    ],
)
async def test_permanent_exception_report_is_not_retried(report: str) -> None:
    calls: dict[str, int] = {}

    with pytest.raises(GdosServiceUnavailableError) as raised:
        await _run([report] * 10, calls)

    assert calls[ECO] == 1 and raised.value.reason_code == "INVALID_RESPONSE"


@pytest.mark.asyncio
async def test_layer_requests_are_limited_and_pending_ones_cancelled_after_failure() -> None:
    active = peak = 0
    calls: list[str] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal active, peak
        layer = request.url.params["typeNames"]
        calls.append(layer)
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        failing = layer == next(iter(gdos.GDOS_PROTECTION_LAYERS))
        return httpx.Response(200, text=_report("Invalid parameter") if failing else EMPTY_COLLECTION)

    with respx.mock(assert_all_called=False) as router:
        router.get(url__startswith=settings.gdos_wfs_base_url).mock(side_effect=respond)
        with pytest.raises(GdosServiceUnavailableError):
            await fetch_nature_protection_section(PARCEL)
        sent = len(calls)
        await asyncio.sleep(0.1)

    assert peak == gdos.GDOS_MAX_CONCURRENT_LAYERS == 2
    assert len(calls) == sent < len(gdos.GDOS_PROTECTION_LAYERS)


@pytest.mark.asyncio
async def test_section_deadline_ends_as_explicit_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gdos, "GDOS_SECTION_DEADLINE_S", 0.05)

    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200, text=EMPTY_COLLECTION)

    with respx.mock(assert_all_called=False) as router:
        router.get(url__startswith=settings.gdos_wfs_base_url).mock(side_effect=hang)
        with pytest.raises(GdosServiceUnavailableError) as raised:
            await fetch_nature_protection_section(PARCEL)

    assert raised.value.reason_code == "SERVICE_TIMEOUT"
    assert raised.value.source_metadata is not None and raised.value.source_metadata.manual_review_required is True
