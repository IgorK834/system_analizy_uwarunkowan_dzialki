"""Testy serwera zamrożonych odpowiedzi dla E2E w przeglądarce (BK-701): katalog działek, blokada żądań spoza zbioru,
awarie wstrzykiwane przez API sterujące i dokumenty."""

from __future__ import annotations

import struct
import zlib

import httpx
import pytest

from tests import e2e_server as e2e
from tests import failure_matrix as fm


def _get(upstream: e2e.FrozenUpstream, url: str, **params: str) -> httpx.Response:
    return upstream(httpx.Request("GET", url, params=params))


@pytest.fixture
def upstream() -> e2e.FrozenUpstream:
    return e2e.FrozenUpstream()


def test_unknown_host_is_violation(upstream: e2e.FrozenUpstream) -> None:
    response = _get(upstream, "https://example.org/dane.json")
    assert response.status_code == e2e.VIOLATION_STATUS
    assert len(upstream.violations) == 1
    assert "example.org" in upstream.violations[0]


def test_unfrozen_parcel_id_is_violation(upstream: e2e.FrozenUpstream) -> None:
    response = _get(upstream, "https://uldk.gugik.gov.pl/", request="GetParcelById", id="999999_9.9999.9/9", result="geom_wkt")
    assert response.status_code == e2e.VIOLATION_STATUS
    assert "nie jest zamrożony" in upstream.violations[0]


def test_frozen_parcel_ids_return_geometry(upstream: e2e.FrozenUpstream) -> None:
    for identifier in (e2e.KRAKOW_PARCEL_ID, e2e.WARSZAWA_PARCEL_ID, e2e.GORA_KALWARIA_PARCEL_ID):
        response = _get(upstream, "https://uldk.gugik.gov.pl/", request="GetParcelById", id=identifier, result="geom_wkt")
        assert response.status_code == 200, identifier
        assert "POLYGON" in response.text.upper()
    assert upstream.violations == []


def test_missing_and_unavailable_parcels(upstream: e2e.FrozenUpstream) -> None:
    missing = _get(upstream, "https://uldk.gugik.gov.pl/", request="GetParcelById", id=e2e.MISSING_PARCEL_ID)
    unavailable = _get(upstream, "https://uldk.gugik.gov.pl/", request="GetParcelById", id=e2e.UNAVAILABLE_PARCEL_ID)
    assert missing.status_code == 200
    assert "POLYGON" not in missing.text.upper()
    assert unavailable.status_code == 503
    assert upstream.violations == []


def test_point_outside_frozen_cells_is_no_result(upstream: e2e.FrozenUpstream) -> None:
    response = _get(upstream, "https://uldk.gugik.gov.pl/", request="GetParcelByXY", xy="100000,100000,2180")
    assert response.status_code == 200
    assert "POLYGON" not in response.text.upper()


def test_malformed_xy_is_violation(upstream: e2e.FrozenUpstream) -> None:
    response = _get(upstream, "https://uldk.gugik.gov.pl/", request="GetParcelByXY", xy="abc")
    assert response.status_code == e2e.VIOLATION_STATUS


def test_unfrozen_address_is_violation(upstream: e2e.FrozenUpstream) -> None:
    response = _get(upstream, "https://services.gugik.gov.pl/uug/", request="GetAddress", address="Nieistniejąca 1, Nigdzie")
    assert response.status_code == e2e.VIOLATION_STATUS


def test_frozen_address_is_served(upstream: e2e.FrozenUpstream) -> None:
    address = next(iter(e2e.UUG_RESPONSES))
    response = _get(upstream, "https://services.gugik.gov.pl/uug/", request="GetAddress", address=address)
    assert response.status_code == 200
    assert upstream.violations == []


def test_fault_is_applied_and_counted(upstream: e2e.FrozenUpstream) -> None:
    fault = fm.fault_for("uldk", "http_5xx")
    assert isinstance(fault, fm.Fault)
    upstream.faults["uldk"] = fault
    response = _get(upstream, "https://uldk.gugik.gov.pl/", request="GetParcelById", id=e2e.KRAKOW_PARCEL_ID)
    assert response.status_code >= 500
    assert upstream.calls["uldk"] == 1
    upstream.reset()
    assert upstream.faults == {} and upstream.calls["uldk"] == 0
    healthy = _get(upstream, "https://uldk.gugik.gov.pl/", request="GetParcelById", id=e2e.KRAKOW_PARCEL_ID)
    assert healthy.status_code == 200


def test_reset_keeps_violations(upstream: e2e.FrozenUpstream) -> None:
    _get(upstream, "https://example.org/")
    upstream.reset()
    assert len(upstream.violations) == 1


def test_document_hosts_serve_pdf(upstream: e2e.FrozenUpstream) -> None:
    host = next(iter(e2e.DOCUMENT_HOSTS))
    response = _get(upstream, f"https://{host}/uchwala.pdf")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")


def test_wms_preview_tile_is_transparent_png(upstream: e2e.FrozenUpstream) -> None:
    host, path = next(iter(sorted(e2e.WMS_PREVIEW_PATHS)))
    response = _get(upstream, f"https://{host}{path}", request="GetMap")
    assert response.status_code == 200
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_transparent_png_is_valid() -> None:
    png = e2e.transparent_png(8)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", png[16:24])
    assert (width, height) == (8, 8)
    idat_at = png.index(b"IDAT")
    length = struct.unpack(">I", png[idat_at - 4 : idat_at])[0]
    raw = zlib.decompress(png[idat_at + 4 : idat_at + 4 + length])
    assert len(raw) == 8 * (1 + 8 * 4)
    assert all(not any(raw[1 + row * 33 : (row + 1) * 33]) for row in range(8))


def test_cases_have_distinct_regions() -> None:
    with_region = {i: c for i, c in e2e.CASES.items() if c.region is not None}
    assert len(with_region) >= 3
    for identifier, case in with_region.items():
        assert case.region is not None
        assert e2e._case_at(case.region.centroid.x, case.region.centroid.y) is case, identifier
