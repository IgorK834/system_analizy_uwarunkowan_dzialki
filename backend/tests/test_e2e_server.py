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


# --- konteksty P2 (#388, D-18) ---------------------------------------------------------------------------------------------


_P2_PACK = e2e.P2_PACKS[e2e.P2_PACK_KRAKOW]
_KRAKOW_E_N = (567070.0, 244240.0)  # środek działki Kraków, Stare Miasto (EPSG:2180)
_RCN = "https://mapy.geoportal.gov.pl/wss/service/rcn"
_RCN_FILTER = (
    '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0" xmlns:gml="http://www.opengis.net/gml/3.2"><fes:And><fes:BBOX>'
    '<fes:ValueReference>GEOMETRIA</fes:ValueReference><gml:Envelope srsName="urn:ogc:def:crs:EPSG::2180">'
    "<gml:lowerCorner>{n0} {e0}</gml:lowerCorner><gml:upperCorner>{n1} {e1}</gml:upperCorner></gml:Envelope></fes:BBOX></fes:And></fes:Filter>"
)


def _rcn_features(upstream: e2e.FrozenUpstream, east: float, north: float) -> httpx.Response:
    flt = _RCN_FILTER.format(n0=north - 1000, e0=east - 1000, n1=north + 1000, e1=east + 1000)
    return _get(upstream, _RCN, service="WFS", request="GetFeature", typeNames="ms:dzialki", FILTER=flt)


def test_p2_manifest_matches_files_and_hashes() -> None:
    """Każda odpowiedź z manifestu istnieje, a SHA-256 odpowiedzi surowej zgadza się z plikiem (poza RCN, z którego usunięto dane osobowe)."""
    import gzip
    import hashlib
    import json

    from tests import e2e_p2

    directory = e2e_p2.P2_DIR / e2e.P2_PACK_KRAKOW
    manifest = json.loads((directory / "manifest.json").read_text("utf-8"))
    assert manifest["parcel_identifier"] == e2e.KRAKOW_PARCEL_ID
    assert {item["route"] for item in manifest["responses"]} == set(e2e_p2.P2_ROUTES)
    for item in manifest["responses"]:
        data = (directory / item["file"]).read_bytes()
        data = gzip.decompress(data) if item["file"].endswith(".gz") else data
        if item["personal_attributes_removed"]:
            assert item["route"] == "rcn" and len(data) < item["bytes_raw"]
        else:
            assert hashlib.sha256(data).hexdigest() == item["sha256_raw"], item["file"]
    for route, key in _P2_PACK.responses:
        assert route in e2e_p2.P2_ROUTES and key


def test_p2_rcn_response_has_no_personal_or_address_attributes() -> None:
    body = _P2_PACK.responses[("rcn", "features")].body.decode()
    for name in ("TRAN_SPRZEDAJACY", "TRAN_KUPUJACY", "DOK_OZNACZENIE", "DOK_TWORCA", "NIER_OPIS", "DZI_ADRES", "LOK_ADRES", "BUD_ADRES"):
        assert f"<ms:{name}" not in body


def test_p2_krakow_requests_get_frozen_responses_regardless_of_bbox(upstream: e2e.FrozenUpstream) -> None:
    east, north = _KRAKOW_E_N
    for shift in (0.0, 250.0):  # obwiednia nie jest częścią klucza — liczy się warstwa i obszar działki
        response = _rcn_features(upstream, east + shift, north)
        assert response.status_code == 200 and b"ms:dzialki" in response.content
    noise = _get(
        upstream, "https://iip.ekoportal.gov.pl/geoserver/ows", service="WFS", request="GetFeature",
        typeNames="DF4_8_AggRail2017Lden:PL_a_AggRail2017_Lden_Polygon", bbox="244000.0,566750.0,244500.0,567250.0,urn:ogc:def:crs:EPSG::2180",
    )
    assert noise.status_code == 200 and len(noise.content) > 100_000
    geology = _get(
        upstream, "https://cbdgmapa.pgi.gov.pl/arcgis/rest/services/geoinz/geoinz_wfs/MapServer/20/query",
        geometry="566948.55,244120.28,567191.43,244360.52", f="json",
    )
    assert geology.status_code == 200 and geology.json()["features"]
    air = _get(upstream, "https://api.gios.gov.pl/pjp-api/v1/rest/station/findAll", size="500", page="0")
    assert air.status_code == 200
    assert upstream.violations == []
    assert upstream.calls["rcn"] == 2 and upstream.calls["noise"] == 1


def test_p2_parcel_without_pack_is_unavailable_not_a_violation(upstream: e2e.FrozenUpstream) -> None:
    """Warszawa nie ma zestawu P2: 503 (usługa niedostępna), a nie pusty wynik ani naruszenie."""
    warsaw = e2e.CASES[e2e.WARSZAWA_PARCEL_ID].region.centroid  # type: ignore[union-attr]
    response = _rcn_features(upstream, warsaw.x, warsaw.y)
    assert response.status_code == 503
    assert upstream.violations == []


def test_p2_unfrozen_layer_for_a_frozen_parcel_is_violation(upstream: e2e.FrozenUpstream) -> None:
    response = _get(
        upstream, "https://iip.ekoportal.gov.pl/geoserver/ows", service="WFS", request="GetFeature",
        typeNames="DF4_8_Nieznana:Warstwa", bbox="244000.0,566750.0,244500.0,567250.0,urn:ogc:def:crs:EPSG::2180",
    )
    assert response.status_code == e2e.VIOLATION_STATUS
    assert "nie jest zamrożone" in upstream.violations[0]


def test_p2_fault_makes_the_route_unavailable(upstream: e2e.FrozenUpstream) -> None:
    upstream.faults["rcn"] = fm.Fault(e2e._P2_NOT_FROZEN)
    east, north = _KRAKOW_E_N
    assert _rcn_features(upstream, east, north).status_code == 503
    assert upstream.violations == []
