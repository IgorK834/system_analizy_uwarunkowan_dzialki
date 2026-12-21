"""Zabytki i ochrona archeologiczna z rejestrów NID (#314, ADR-063): adaptery na zamrożonych, realnych odpowiedziach usług.

Fixtures: ``tests/fixtures/source_contracts/nid_heritage`` (skrypt ``scripts/capture_nid_heritage_fixtures.py``). Wartości
oczekiwane dla działek korpusu policzono niezależnie od adaptera (regex na surowym GML + Shapely), a statusy sprawdzono w
macierzy awarii: timeout, HTTP 5xx, pusta odpowiedź i zmiana schematu kończą się ``unavailable``, nigdy ``no_match``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from pydantic import ValidationError
from shapely.geometry import Polygon, shape

from app.core.settings import settings
from app.modules.analysis.application.heritage import (
    HeritageSourceError,
    find_heritage,
    probe_points,
)
from app.modules.analysis.domain.heritage import (
    HERITAGE_DISCLAIMER,
    REGISTER_BY_ID,
    HeritageSearchPlan,
    SourceProvenance,
)
from app.modules.analysis.infrastructure import heritage_nid
from app.modules.analysis.infrastructure.heritage_nid import (
    NidWfsVectorAdapter,
    NidWmsProbeAdapter,
    parse_probe_response,
    parse_wfs_layer,
    reset_layer_cache,
)
from app.schemas.heritage import HeritageResult
from app.services.heritage import (
    build_heritage,
    disabled_heritage,
    failed_heritage,
    heritage_from_snapshot,
    heritage_sources,
    heritage_warnings,
)
from tests.docker_compose_config import find_repo_root

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "source_contracts" / "nid_heritage"
CORPUS = Path(__file__).resolve().parent / "fixtures" / "reference_corpus" / "artifacts" / "parcels"
BASE = "https://usluga.zabytek.gov.pl"
PLAN = HeritageSearchPlan(radius_m=500.0, probe_max_points=12)
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text("utf-8"))
PROVENANCE = SourceProvenance("https://usluga.zabytek.gov.pl/x", __import__("datetime").datetime(2026, 12, 21), 200, "0" * 64)

KRAKOW_CENTRE = "real-005-126105-9-0001-580-4"
KRAKOW_SMALL = "real-006-126105-9-0001-49-2"
WARSAW_PARTIAL = "real-001-146510-8-0502-1-3"
KRAKOW_NEAR_UNESCO = "real-008-126105-9-0119-181-10"
FAR_AWAY = "real-017-281603-4-0001-496-5"
KATOWICE = "real-009-246101-1-0056-155-3"


def _bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _parcel(case: str) -> Any:
    return shape(json.loads((CORPUS / f"{case}.geojson").read_text("utf-8"))["geometry"])


def _probe_map() -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    for probe in MANIFEST["probes"]:
        for response in probe["responses"]:
            out[(response["register"], response["bbox"])] = response["file"]
    return out


def _mock_nid(router: respx.MockRouter, *, wfs: bool = True, wms: bool = True) -> None:
    """Zamrożone odpowiedzi: WFS (przycięte warstwy) i WMS GetFeatureInfo (wg BBOX); nieznane okno to pusta kolekcja nie istnieje."""
    if wfs:
        router.get(f"{BASE}/INSPIRE_WFS_MHD/service.svc/get").mock(
            return_value=httpx.Response(200, content=_bytes("monuments_of_history_getfeature_trimmed.xml"))
        )
        router.get(f"{BASE}/INSPIRE_WFS_WHD/service.svc/get").mock(
            return_value=httpx.Response(200, content=_bytes("world_heritage_getfeature_trimmed.xml"))
        )
    if wms:
        probes = _probe_map()
        for register, service in (("immovable_register", "INSPIRE_IMD"), ("archaeological_register", "INSPIRE_AMD")):

            def handler(request: httpx.Request, register: str = register) -> httpx.Response:
                bbox = request.url.params["BBOX"]
                name = probes.get((register, bbox))
                if name is None:
                    raise AssertionError(f"niezamrożone okno GetFeatureInfo {register} {bbox}")
                return httpx.Response(200, content=_bytes(name))

            router.get(f"{BASE}/{service}/service.svc/get").mock(side_effect=handler)


async def _run(case: str, *, wfs: bool = True, wms: bool = True, plan: HeritageSearchPlan = PLAN):
    async with httpx.AsyncClient() as client:
        return await find_heritage(
            _parcel(case).wkt, NidWfsVectorAdapter(client) if wfs else None, NidWmsProbeAdapter(client) if wms else None, plan
        )


@pytest.fixture(autouse=True)
def _fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(heritage_nid.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(settings, "heritage_layer_cache_ttl_seconds", 3600.0)
    reset_layer_cache()


# --- wartości oczekiwane policzone niezależnie od adaptera -----------------------------------------------------------------


def _naive_polygon(xml: str, site_name: str) -> Polygon:
    """Pierścień zewnętrzny pierwszego poligonu o danej nazwie: regex na surowym GML, osie (northing, easting) zamienione ręcznie."""
    for member in re.findall(r"<gml:featureMember>.*?</gml:featureMember>", xml, re.S):
        if f">{site_name}" in member and "<gml:Polygon" in member:
            numbers = [float(v) for v in re.search(r"<gml:exterior>.*?<gml:posList[^>]*>([^<]*)", member, re.S).group(1).split()]  # type: ignore[union-attr]
            return Polygon([(numbers[i + 1], numbers[i]) for i in range(0, len(numbers), 2)])
    raise AssertionError(site_name)


def test_independent_measurement_matches_adapter_for_warsaw_partial_overlap() -> None:
    xml = _bytes("monuments_of_history_getfeature_trimmed.xml").decode()
    zone = _naive_polygon(xml, "Warszawa - historyczny zespół miasta")
    parcel = _parcel(WARSAW_PARTIAL)
    expected_share = parcel.intersection(zone).area / parcel.area
    records = parse_wfs_layer(xml.encode(), REGISTER_BY_ID["monuments_of_history"], PROVENANCE)
    record = next(r for r in records if r.name and r.name.startswith("Warszawa - historyczny"))
    assert record.geometry is not None
    assert record.geometry.symmetric_difference(zone).area < 1e-3 * zone.area  # ten sam kształt (zamiana osi)
    assert expected_share == pytest.approx(0.0625, abs=1e-4)


@respx.mock
async def test_krakow_centre_intersects_pomnik_historii_and_unesco_and_krz_probe_hits() -> None:
    _mock_nid(respx.mock)
    outcome = await _run(KRAKOW_CENTRE)
    assert outcome.status == "available"
    by_register = {}
    for item in outcome.features:
        by_register.setdefault(item.record.register_id, []).append(item)
    mhd = by_register["monuments_of_history"][0]
    assert mhd.record.name and mhd.record.name.startswith("Kraków - historyczny zespół")
    assert mhd.relation == "intersects" and mhd.distance_m == 0.0 and mhd.overlap_share == pytest.approx(1.0, abs=1e-6)
    assert by_register["world_heritage"][0].record.name == "Historyczne centrum Krakowa"
    # KRZ z usługi WMS: bez geometrii, więc relacja to ``point_probe`` i ``distance_m`` jest null (nie 0).
    krz = by_register["archaeological_register"][0]
    assert krz.relation == "point_probe" and krz.distance_m is None and krz.geometry_wkt is None
    assert krz.record.name == "Kraków-Stare Miasto, st. 2" and krz.record.protection_class == "archaeological"
    assert by_register["immovable_register"][0].record.legal_foundation_date is not None


@respx.mock
async def test_warsaw_parcel_is_partly_inside_monument_zone_and_far_from_unesco() -> None:
    _mock_nid(respx.mock)
    outcome = await _run(WARSAW_PARTIAL)
    mhd = next(f for f in outcome.features if f.record.register_id == "monuments_of_history")
    assert mhd.relation == "intersects" and mhd.overlap_share == pytest.approx(0.0625, abs=1e-3)
    assert not any(f.record.register_id == "world_heritage" for f in outcome.features)  # UNESCO 1,6 km — poza promieniem 500 m
    assert outcome.summary is not None and outcome.summary.nearest_distance_m == 0.0


@respx.mock
async def test_unesco_listed_with_distance_inside_radius_but_not_touching() -> None:
    _mock_nid(respx.mock)
    outcome = await _run(KRAKOW_NEAR_UNESCO)
    unesco = next(f for f in outcome.features if f.record.register_id == "world_heritage")
    assert unesco.relation == "disjoint" and unesco.distance_m == pytest.approx(64.0, abs=0.1)
    assert unesco.geometry_wkt is not None  # geometria przycięta do promienia (do mapy)


@respx.mock
async def test_far_parcel_is_no_match_but_always_marked_indicative() -> None:
    _mock_nid(respx.mock)
    outcome = await _run(FAR_AWAY)
    assert outcome.status == "no_match"
    assert outcome.reason_code == "REGISTER_WMS_POINT_PROBE_ONLY"
    assert outcome.features == () and outcome.summary is not None and outcome.summary.nearest_distance_m is None
    section = build_heritage(outcome)
    assert section.status == "no_match" and section.interpretation_note == HERITAGE_DISCLAIMER
    assert {c.register_id for c in section.registers} == set(REGISTER_BY_ID)


@respx.mock
async def test_radius_limits_what_is_listed_but_not_what_is_downloaded() -> None:
    _mock_nid(respx.mock)
    small = await _run(KRAKOW_NEAR_UNESCO, plan=HeritageSearchPlan(radius_m=50.0, probe_max_points=12))
    assert not any(f.record.register_id == "world_heritage" for f in small.features)  # 64 m > 50 m


# --- cache warstw WFS --------------------------------------------------------------------------------------------------------


@respx.mock
async def test_wfs_layers_are_cached_between_analyses_and_errors_are_not() -> None:
    _mock_nid(respx.mock, wms=False)
    await _run(KRAKOW_CENTRE, wms=False)
    await _run(WARSAW_PARTIAL, wms=False)
    calls = [c for c in respx.mock.calls if "INSPIRE_WFS_MHD" in str(c.request.url)]
    assert len(calls) == 1
    reset_layer_cache()
    respx.mock.get(f"{BASE}/INSPIRE_WFS_MHD/service.svc/get").mock(return_value=httpx.Response(503))
    first = await _run(KRAKOW_CENTRE, wms=False)
    assert first.status in {"available", "unavailable"}
    broken = next(c for c in first.checks if c.register_id == "monuments_of_history")
    assert broken.status == "unavailable" and broken.reason_code == "SERVICE_HTTP_ERROR"
    respx.mock.get(f"{BASE}/INSPIRE_WFS_MHD/service.svc/get").mock(
        return_value=httpx.Response(200, content=_bytes("monuments_of_history_getfeature_trimmed.xml"))
    )
    again = await _run(KRAKOW_CENTRE, wms=False)  # po powrocie usługi błąd nie został w pamięci
    assert next(c for c in again.checks if c.register_id == "monuments_of_history").status == "checked"


# --- failure injection: nigdy „brak ograniczeń” -------------------------------------------------------------------------------


def _inject(router: respx.MockRouter, service: str, how: str) -> None:
    url = f"{BASE}/{service}/service.svc/get"
    if how == "timeout":
        router.get(url).mock(side_effect=httpx.ReadTimeout("timeout"))
    elif how == "http500":
        router.get(url).mock(return_value=httpx.Response(500, text="boom"))
    elif how == "exception_report":
        router.get(url).mock(return_value=httpx.Response(200, content=_bytes("wfs_bbox_urn_exception.xml")))
    elif how == "empty":
        router.get(url).mock(return_value=httpx.Response(200, content=b""))
    elif how == "empty_collection":
        router.get(url).mock(return_value=httpx.Response(200, text='<gmgml:FeatureCollection xmlns:gmgml="urn:x" numberOfFeatures="0"/>'))
    elif how == "html_gateway":
        router.get(url).mock(return_value=httpx.Response(200, text="<html><body>Bad Gateway</body></html>"))
    elif how == "not_xml":
        router.get(url).mock(return_value=httpx.Response(200, text="not xml at all"))
    elif how == "schema_change":
        body = _bytes("monuments_of_history_getfeature_trimmed.xml").decode().replace("<gml:posList", "<gml:foo")
        router.get(url).mock(return_value=httpx.Response(200, text=body))
    else:  # pragma: no cover
        raise AssertionError(how)


@pytest.mark.parametrize("how", ["timeout", "http500", "exception_report", "empty", "empty_collection", "html_gateway", "not_xml", "schema_change"])
@respx.mock
async def test_any_wfs_failure_on_a_clean_parcel_is_unavailable_never_no_match(how: str) -> None:
    _mock_nid(respx.mock, wfs=False)
    respx.mock.get(f"{BASE}/INSPIRE_WFS_WHD/service.svc/get").mock(
        return_value=httpx.Response(200, content=_bytes("world_heritage_getfeature_trimmed.xml"))
    )
    _inject(respx.mock, "INSPIRE_WFS_MHD", how)
    outcome = await _run(FAR_AWAY)
    assert outcome.status == "unavailable"
    assert outcome.reason_code in {"SERVICE_TIMEOUT", "SERVICE_HTTP_ERROR", "INVALID_RESPONSE", "CONTRACT_VIOLATION"}
    section = build_heritage(outcome)
    assert section.status == "unavailable" and section.summary is None and section.objects == []
    assert section.source is not None and section.source.manual_review_required


@pytest.mark.parametrize("how", ["timeout", "http500", "empty", "html_gateway", "not_xml"])
@respx.mock
async def test_wms_failure_on_a_clean_parcel_is_unavailable(how: str) -> None:
    _mock_nid(respx.mock, wms=False)
    _inject(respx.mock, "INSPIRE_IMD", how)
    _inject(respx.mock, "INSPIRE_AMD", how)
    outcome = await _run(FAR_AWAY)
    assert outcome.status == "unavailable"
    assert {c.register_id for c in outcome.checks if c.status == "unavailable"} == {"immovable_register", "archaeological_register"}


@respx.mock
async def test_wms_service_exception_report_is_unavailable() -> None:
    _mock_nid(respx.mock, wms=False)
    for service in ("INSPIRE_IMD", "INSPIRE_AMD"):
        respx.mock.get(f"{BASE}/{service}/service.svc/get").mock(
            return_value=httpx.Response(200, text='<ServiceExceptionReport version="1.3.0"><ServiceException>x</ServiceException></ServiceExceptionReport>')
        )
    assert (await _run(FAR_AWAY)).status == "unavailable"


@respx.mock
async def test_partial_failure_keeps_found_objects_and_names_the_unchecked_register() -> None:
    _mock_nid(respx.mock, wms=False)
    _inject(respx.mock, "INSPIRE_IMD", "timeout")
    _inject(respx.mock, "INSPIRE_AMD", "http500")
    outcome = await _run(KRAKOW_CENTRE)
    assert outcome.status == "available" and outcome.reason_code in {"SERVICE_TIMEOUT", "SERVICE_HTTP_ERROR"}
    section = build_heritage(outcome)
    assert {c.register_id for c in section.registers if c.status == "unavailable"} == {"immovable_register", "archaeological_register"}
    assert any("Nie sprawdzono" in message for message in section.warnings)
    codes = [w.code for w in heritage_warnings(section)]
    assert codes and all(code.startswith("HERITAGE_") for code in codes)
    assert [w.severity for w in heritage_warnings(section)] == ["warning"] * len(codes)


@respx.mock
async def test_missing_ports_are_unavailable_not_empty() -> None:
    outcome = await _run(FAR_AWAY, wfs=False, wms=False)
    assert outcome.status == "unavailable" and outcome.reason_code == "SOURCE_NOT_RUNNABLE"


@respx.mock
async def test_unexpected_adapter_exception_is_unavailable() -> None:
    class Boom:
        async def fetch_layer(self, spec: Any) -> Any:
            raise RuntimeError("boom")

    outcome = await find_heritage(_parcel(FAR_AWAY).wkt, Boom(), None, PLAN)  # type: ignore[arg-type]
    assert outcome.status == "unavailable" and outcome.reason_code in {"UNEXPECTED_ERROR", "SOURCE_NOT_RUNNABLE"}


async def test_empty_parcel_geometry_is_rejected() -> None:
    with pytest.raises(ValueError):
        await find_heritage("POLYGON EMPTY", None, None, PLAN)


@respx.mock
async def test_host_outside_allowlist_is_refused_without_a_request() -> None:
    async with httpx.AsyncClient() as client:
        adapter = NidWfsVectorAdapter(client, base_url="https://evil.example.com")
        with pytest.raises(HeritageSourceError) as error:
            await adapter.fetch_layer(REGISTER_BY_ID["monuments_of_history"])
    assert error.value.reason_code == "INVALID_RESPONSE"
    assert len(respx.mock.calls) == 0


# --- parsery na realnych odpowiedziach ---------------------------------------------------------------------------------------


def test_wfs_parser_reads_mixed_geometry_including_arc_ring_and_swaps_axes() -> None:
    records = parse_wfs_layer(_bytes("monuments_of_history_getfeature_trimmed.xml"), REGISTER_BY_ID["monuments_of_history"], PROVENANCE)
    kinds = {r.geometry.geom_type for r in records if r.geometry is not None}
    assert {"Polygon", "Point", "LineString"} <= kinds
    przemysl = next(r for r in records if r.name == "Twierdza Przemyśl" and r.geometry is not None and r.geometry.geom_type == "Polygon" and len(r.geometry.interiors) > 0)
    # Przemyśl leży we wschodniej Polsce: easting ~7,7e5, northing ~2,3e5 (po zamianie osi), nie odwrotnie.
    minx, miny, maxx, maxy = przemysl.geometry.bounds  # type: ignore[union-attr]
    assert 700_000 < minx < maxx < 800_000 and 200_000 < miny < maxy < 260_000
    assert przemysl.legal_foundation_date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", przemysl.legal_foundation_date)
    assert all(r.feature_id and r.percentage_under_designation == 100.0 for r in records)


def test_arc_ring_member_is_interpolated_not_dropped() -> None:
    records = parse_wfs_layer(_bytes("monuments_of_history_getfeature_trimmed.xml"), REGISTER_BY_ID["monuments_of_history"], PROVENANCE)
    ring = [r for r in records if r.feature_id.endswith("PH.15496") and r.geometry is not None and r.geometry.geom_type == "Polygon"]
    assert len(ring) == 1 and ring[0].geometry.area > 1_000  # type: ignore[union-attr]
    # Pierścień zewnętrzny złożony z odcinka i dwóch łuków jest zamknięty i niepusty: łuki dodają punkty pośrednie.
    assert len(ring[0].geometry.exterior.coords) > 100  # type: ignore[union-attr]


def test_world_heritage_parser_and_capabilities_contract() -> None:
    records = parse_wfs_layer(_bytes("world_heritage_getfeature_trimmed.xml"), REGISTER_BY_ID["world_heritage"], PROVENANCE)
    assert any(r.name == "Historyczne centrum Krakowa" for r in records)
    for name in ("monuments_of_history", "world_heritage"):
        caps = _bytes(f"{name}_getcapabilities.xml").decode()
        assert "EPSG:2180" in caps and REGISTER_BY_ID[name].layer in caps
    for name in ("immovable_register", "archaeological_register"):
        caps = _bytes(f"{name}_getcapabilities.xml").decode()
        assert REGISTER_BY_ID[name].layer in caps and 'queryable="1"' in caps and "EPSG:2180" in caps


def test_unsupported_srs_and_garbage_geometry_invalidate_the_layer() -> None:
    xml = _bytes("world_heritage_getfeature_trimmed.xml").decode()
    for broken in (xml.replace('srsName="EPSG:2180"', 'srsName="EPSG:4326"'), xml.replace("<gml:pos>", "<gml:pos>x ")):
        with pytest.raises(HeritageSourceError) as error:
            parse_wfs_layer(broken.encode(), REGISTER_BY_ID["world_heritage"], PROVENANCE)
        assert error.value.reason_code == "CONTRACT_VIOLATION"


def test_swapped_axes_would_be_detected_as_outside_poland() -> None:
    # Gdyby usługa przeszła na kolejność (easting, northing), współrzędne po zamianie wyszłyby poza Polskę — unieważnienie warstwy.
    xml = _bytes("world_heritage_getfeature_trimmed.xml").decode()
    swapped = re.sub(
        r"(<gml:pos>)([\d.]+) ([\d.]+)(</gml:pos>)", lambda m: f"{m.group(1)}{m.group(3)} {m.group(2)}{m.group(4)}", xml
    )
    swapped = re.sub(r"(<gml:posList[^>]*>)([^<]*)", lambda m: m.group(1) + " ".join(
        f"{b} {a}" for a, b in zip(m.group(2).split()[::2], m.group(2).split()[1::2])), swapped)
    with pytest.raises(HeritageSourceError) as error:
        parse_wfs_layer(swapped.encode(), REGISTER_BY_ID["world_heritage"], PROVENANCE)
    assert error.value.reason_code == "CONTRACT_VIOLATION"


def test_probe_parser_handles_case_differences_and_empty_collection() -> None:
    imd = parse_probe_response(_bytes(next(n for n in MANIFEST["files"] if n.startswith("gfi_immovable_register_") and b"INSPIREID" in _bytes(n))), REGISTER_BY_ID["immovable_register"], PROVENANCE)
    assert imd and imd[0].name and imd[0].legal_foundation_date and imd[0].geometry is None
    amd = parse_probe_response(_bytes(next(n for n in MANIFEST["files"] if n.startswith("gfi_archaeological_register_") and b"siteName" in _bytes(n))), REGISTER_BY_ID["archaeological_register"], PROVENANCE)
    assert amd[0].protection_class == "archaeological" and amd[0].feature_id.startswith("PL.1.9.ZIPOZ.NID_A")
    empty = next(n for n in MANIFEST["files"] if n.startswith("gfi_") and _bytes(n).count(b"featureMember") == 0)
    assert parse_probe_response(_bytes(empty), REGISTER_BY_ID["immovable_register"], PROVENANCE) == ()


def test_probe_parser_rejects_schema_change() -> None:
    changed = b'<FeatureCollection xmlns:gml="http://www.opengis.net/gml"><gml:featureMember><Layer Name="x"><Attribute Name="other">1</Attribute></Layer></gml:featureMember></FeatureCollection>'
    with pytest.raises(HeritageSourceError) as error:
        parse_probe_response(changed, REGISTER_BY_ID["immovable_register"], PROVENANCE)
    assert error.value.reason_code == "CONTRACT_VIOLATION"


def test_doctype_in_response_is_rejected() -> None:
    hostile = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><FeatureCollection/>'
    with pytest.raises(HeritageSourceError):
        parse_probe_response(hostile, REGISTER_BY_ID["immovable_register"], PROVENANCE)


# --- punkty próbkowania ------------------------------------------------------------------------------------------------------


def test_probe_points_are_inside_or_on_boundary_deterministic_and_capped() -> None:
    parcel = _parcel(KRAKOW_CENTRE)
    points = probe_points(parcel, 12)
    assert 1 < len(points) <= 12 and points == probe_points(parcel, 12)
    from shapely.geometry import Point

    assert all(parcel.buffer(0.01).contains(Point(x, y)) for x, y in points)
    assert len(probe_points(parcel, 3)) == 3 and probe_points(Polygon(), 5) == []


# --- schemat i mapowanie -----------------------------------------------------------------------------------------------------


def _src() -> Any:
    from app.services.heritage import _placeholder_source

    return _placeholder_source()


def test_schema_rejects_contradictory_sections() -> None:
    with pytest.raises(ValidationError):
        HeritageResult(status="available", reason_code=None, source=_src())  # brak obiektów
    with pytest.raises(ValidationError):
        HeritageResult(status="unavailable", reason_code=None, source=_src())
    with pytest.raises(ValidationError):
        HeritageResult(status="no_match", reason_code=None, source=_src())
    with pytest.raises(ValidationError):
        HeritageResult(status="unavailable", reason_code="X", source=None)
    with pytest.raises(ValidationError):
        HeritageResult(status="unavailable", reason_code="X", source=_src(), summary={"count": 0, "in_contact_count": 0, "monuments_of_history_count": 0, "world_heritage_count": 0, "immovable_register_count": 0, "archaeological_register_count": 0})  # type: ignore[arg-type]


def test_legacy_snapshot_is_unknown_and_other_states_are_explicit() -> None:
    legacy = heritage_from_snapshot(None)
    assert legacy.status == "unknown" and legacy.source is None and legacy.objects == []
    assert heritage_warnings(legacy) == [] and heritage_sources(legacy) == []
    assert disabled_heritage().status == "unavailable" and disabled_heritage().reason_code == "FEATURE_DISABLED"
    failed = failed_heritage("ValueError")
    assert failed.status == "unavailable" and failed.reason_code == "UNEXPECTED_ERROR" and "ValueError" in failed.warnings[0]
    restored = heritage_from_snapshot(failed.model_dump(mode="json"))
    assert restored == failed


@respx.mock
async def test_round_trip_through_json_snapshot_keeps_every_field() -> None:
    _mock_nid(respx.mock)
    section = build_heritage(await _run(KRAKOW_CENTRE))
    restored = heritage_from_snapshot(json.loads(section.model_dump_json()))
    assert restored == section
    assert section.source and section.source.source_id == "nid_heritage_wfs" and section.probe_source and section.probe_source.source_id == "nid_heritage_wms"
    assert section.source.artifact_sha256 and len(section.source.artifact_sha256) == 64
    geojson = [o.geometry_geojson for o in section.objects if o.geometry_geojson]
    assert geojson and all(g["geometry"]["type"] in {"Polygon", "MultiPolygon", "Point", "LineString", "MultiLineString", "GeometryCollection"} for g in geojson)
    assert [s.source_id for s in heritage_sources(section)] == ["nid_heritage_wfs", "nid_heritage_wms"]


def test_catalog_entries_declare_the_confirmed_contract() -> None:
    from app.core.data_sources import ensure_source_runnable, load_catalog

    catalog = load_catalog(find_repo_root() / "docs" / "data_sources" / "catalog.yaml")
    wfs, wms = catalog.get("nid_heritage_wfs"), catalog.get("nid_heritage_wms")
    assert ensure_source_runnable("nid_heritage_wfs", catalog) is wfs and ensure_source_runnable("nid_heritage_wms", catalog) is wms
    assert wfs.type_names == [REGISTER_BY_ID["monuments_of_history"].layer, REGISTER_BY_ID["world_heritage"].layer]
    assert wms.layers == [REGISTER_BY_ID["immovable_register"].layer, REGISTER_BY_ID["archaeological_register"].layer]
    assert wfs.source_crs == "EPSG:2180" and wfs.last_manual_verification is not None
    manifest_hashes = {n: v["sha256"] for n, v in MANIFEST["files"].items()}
    import hashlib

    assert all(hashlib.sha256(_bytes(n)).hexdigest() == h for n, h in manifest_hashes.items())
