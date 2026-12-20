"""AU-211: analiza terenu z kilku działek albo narysowanego wielokąta.

Kryteria: ``23/7 + 23/8`` daje 2399 m² ± 1 m²; wielokąt nieprawidłowy → 422; testy odporności i limitów (≤ 20 działek,
≤ 100 ha, ≤ 500 wierzchołków). Działki pochodzą z zamrożonych, rzeczywistych odpowiedzi ULDK
(``tests/fixtures/parcels/responses/gora_kalwaria_23``); ULDK jest podmieniany przez ``respx``, reszta ścieżki
(sklejanie geometrii, klucz SHA-256, orkiestrator, zapis w PostGIS, cache, eksport, raport, paczka audytowa) jest realna.
"""

from __future__ import annotations

import dataclasses
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx
from pydantic import ValidationError
from shapely.geometry import Polygon
from sqlalchemy import delete, select

from app.core.access_control import make_analysis_token
from app.db.session import SessionLocal
from app.models.analysis import Analysis
from app.models.analysis_pending_document import AnalysisPendingDocument
from app.models.infrastructure import Infrastructure
from app.models.mpzp_parameter import MpzpParameter
from app.models.mpzp_zone import MpzpZone
from app.models.parcel import Parcel
from app.models.pog_data import PogData
from app.models.risk import Risk
from app.models.source_record import SourceRecord
from app.schemas.analyze import ParcelsAnalyzeRequest, PolygonAnalyzeRequest
from app.schemas.area import AREA_MAX_PARCELS, AREA_MAX_VERTICES, normalize_polygon_geojson
from app.services.area_composition import (
    area_composition_from_snapshot,
    parcels_display_name,
    short_parcel_label,
)
from app.services.area_geometry import (
    AreaLimitExceededError,
    InvalidAreaGeometryError,
    area_geometry_sha256,
    polygon_geometry_from_geojson,
    union_parts,
)
from app.services.geometry import CoordinatesOutsidePolandError, boundary_points, calculate_geometry_metrics
from app.services.initiation import resolve_parcel
from app.services.uldk import ParcelNotFoundError, UldkServiceUnavailableError
from tests import test_terrain_e2e as base
from tests.test_terrain_e2e import _nmt, _write_evidence, client

ULDK_URL = "https://uldk.gugik.gov.pl/"
ULDK_DIR = Path(__file__).resolve().parent / "fixtures" / "parcels" / "responses" / "gora_kalwaria_23"
ID_7, ID_8 = "141801_4.0701.23/7", "141801_4.0701.23/8"


def _frozen(number: int) -> str:
    return (ULDK_DIR / f"uldk_23_{number}.txt").read_text("utf-8")


FROZEN = {ID_7: _frozen(7), ID_8: _frozen(8)}


def _uldk_handler(extra: dict[str, str] | None = None):
    responses = {**FROZEN, **(extra or {})}

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if params.get("request") == "GetParcelByXY":
            return httpx.Response(200, text=FROZEN[ID_8])
        return httpx.Response(200, text=responses.get(params.get("id", ""), "-1 brak wyników"))

    return handler


def _square(lon: float, lat: float, size: float) -> dict:
    return {
        "type": "Polygon",
        "coordinates": [[[lon, lat], [lon + size, lat], [lon + size, lat + size], [lon, lat + size], [lon, lat]]],
    }


def _ring_wgs84(number: int) -> list[list[float]]:
    from tests.test_exports import _parcel

    _, geometry = _parcel(number)
    return [[p.lon, p.lat] for p in boundary_points(geometry)]


def _closed(ring: list[list[float]]) -> list[list[float]]:
    return [*ring, ring[0]]


# --- Model żądania: limity i walidacja ----------------------------------------------------------------------------


def test_parcels_request_normalizes_and_enforces_count_limits() -> None:
    request = ParcelsAnalyzeRequest(method="parcels", parcel_identifiers=[f" {ID_7} ", ID_8], label="  Dwie   działki ")
    assert request.parcel_identifiers == [ID_7, ID_8] and request.label == "Dwie działki"
    with pytest.raises(ValidationError, match="co najmniej 2"):
        ParcelsAnalyzeRequest(method="parcels", parcel_identifiers=[ID_7])
    too_many = [f"141801_4.0701.{n}" for n in range(1, AREA_MAX_PARCELS + 2)]
    with pytest.raises(ValidationError, match=f"limit to {AREA_MAX_PARCELS}"):
        ParcelsAnalyzeRequest(method="parcels", parcel_identifiers=too_many)
    assert len(ParcelsAnalyzeRequest(method="parcels", parcel_identifiers=too_many[:AREA_MAX_PARCELS]).parcel_identifiers) == 20
    with pytest.raises(ValidationError, match="nie mogą się powtarzać"):
        ParcelsAnalyzeRequest(method="parcels", parcel_identifiers=[ID_7, ID_7])
    with pytest.raises(ValidationError, match="od 5 do 50"):
        ParcelsAnalyzeRequest(method="parcels", parcel_identifiers=[ID_7, "x"])
    with pytest.raises(ValidationError, match="sterujących"):
        ParcelsAnalyzeRequest(method="parcels", parcel_identifiers=[ID_7, ID_8], label="a\x00b")


@pytest.mark.parametrize(
    ("geometry", "message"),
    [
        ({"type": "Point", "coordinates": [21, 52]}, "Polygon albo MultiPolygon"),
        ({"type": "Polygon", "coordinates": []}, "pierścienia|współrzędnych"),
        ({"type": "Polygon", "coordinates": [[[21, 52], [21.1, 52], [21, 52]]]}, "co najmniej 4 pozycji"),
        ({"type": "Polygon", "coordinates": [[[21, 52], [21.1, 52], [21.1, 52.1], [21, 52.1]]]}, "zamknięty"),
        ({"type": "Polygon", "coordinates": [[[21, 52, 3, 4], [21.1, 52], [21.1, 52.1], [21, 52]]]}, "\\[lon, lat\\]"),
        ({"type": "Polygon", "coordinates": [[[21, "x"], [21.1, 52], [21.1, 52.1], [21, "x"]]]}, "skończonymi liczbami"),
        ({"type": "Polygon", "coordinates": [[[True, 52], [21.1, 52], [21.1, 52.1], [True, 52]]]}, "skończonymi liczbami"),
        ({"type": "Polygon", "coordinates": [[[21, float("nan")], [21.1, 52], [21.1, 52.1], [21, float("nan")]]]}, "skończonymi"),
        ({"type": "Polygon", "coordinates": [[[210, 52], [211, 52], [211, 53], [210, 52]]]}, "poza zakresem WGS84"),
        ({"type": "MultiPolygon", "coordinates": "x"}, "współrzędnych"),
        ({"coordinates": []}, "Polygon albo MultiPolygon"),
    ],
)
def test_polygon_structure_errors_are_value_errors_with_messages(geometry: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        normalize_polygon_geojson(geometry)
    with pytest.raises(ValidationError):
        PolygonAnalyzeRequest(method="polygon", geometry=geometry)


def test_polygon_vertex_limit_counts_vertices_without_the_closing_position() -> None:
    def ring(count: int) -> list[list[float]]:
        points = [[21.0 + i * 1e-6, 52.0 + (i % 2) * 1e-6] for i in range(count)]
        return [*points, points[0]]

    at_limit = {"type": "Polygon", "coordinates": [ring(AREA_MAX_VERTICES)]}
    assert len(normalize_polygon_geojson(at_limit)["coordinates"][0]) == AREA_MAX_VERTICES + 1
    with pytest.raises(ValueError, match=f"więcej niż {AREA_MAX_VERTICES}"):
        normalize_polygon_geojson({"type": "Polygon", "coordinates": [ring(AREA_MAX_VERTICES + 1)]})
    # Limit dotyczy sumy wierzchołków wszystkich pierścieni i wielokątów.
    half = AREA_MAX_VERTICES // 2 + 1
    with pytest.raises(ValueError, match="więcej niż"):
        normalize_polygon_geojson({"type": "MultiPolygon", "coordinates": [[ring(half)], [ring(half)]]})


def test_polygon_normalization_drops_z_and_extra_members() -> None:
    raw = {"type": "Polygon", "bbox": [0, 0, 1, 1], "crs": "x", "coordinates": [[[21, 52, 100], [21.1, 52], [21.1, 52.1], [21, 52, 7]]]}
    assert normalize_polygon_geojson(raw) == {
        "type": "Polygon",
        "coordinates": [[[21.0, 52.0], [21.1, 52.0], [21.1, 52.1], [21.0, 52.0]]],
    }


# --- Geometria: poprawność, limity, klucz -------------------------------------------------------------------------


def test_self_intersecting_polygon_is_rejected_not_repaired() -> None:
    bowtie = {"type": "Polygon", "coordinates": [[[21.0, 52.0], [21.001, 52.001], [21.001, 52.0], [21.0, 52.001], [21.0, 52.0]]]}
    with pytest.raises(InvalidAreaGeometryError, match="przecina sam siebie"):
        polygon_geometry_from_geojson(normalize_polygon_geojson(bowtie))


def test_zero_area_polygon_is_rejected() -> None:
    flat = {"type": "Polygon", "coordinates": [[[21.0, 52.0], [21.001, 52.0], [21.002, 52.0], [21.0, 52.0]]]}
    with pytest.raises(InvalidAreaGeometryError):
        polygon_geometry_from_geojson(normalize_polygon_geojson(flat))


def test_polygon_outside_poland_is_rejected_by_bounds() -> None:
    berlin = normalize_polygon_geojson(_square(13.40, 52.52, 0.001))
    with pytest.raises(CoordinatesOutsidePolandError):
        polygon_geometry_from_geojson(berlin)


def test_area_limit_is_100_hectares() -> None:
    # ~ 0,01° × 0,01° ≈ 0,69 km × 1,11 km ≈ 76 ha (mieści się); 0,012° × 0,012° ≈ 110 ha (przekracza).
    inside = polygon_geometry_from_geojson(normalize_polygon_geojson(_square(21.0, 52.0, 0.01)))
    assert inside.area < 1_000_000.0
    with pytest.raises(AreaLimitExceededError, match="limit to 100 ha"):
        polygon_geometry_from_geojson(normalize_polygon_geojson(_square(21.0, 52.0, 0.012)))


def test_geometry_hash_ignores_ring_start_orientation_and_millimetre_noise() -> None:
    ring = _ring_wgs84(8)
    base_geometry = polygon_geometry_from_geojson(normalize_polygon_geojson({"type": "Polygon", "coordinates": [_closed(ring)]}))
    rotated = polygon_geometry_from_geojson(normalize_polygon_geojson({"type": "Polygon", "coordinates": [_closed(ring[2:] + ring[:2])]}))
    reversed_ring = polygon_geometry_from_geojson(normalize_polygon_geojson({"type": "Polygon", "coordinates": [_closed(ring[::-1])]}))
    noisy = polygon_geometry_from_geojson(
        normalize_polygon_geojson({"type": "Polygon", "coordinates": [_closed([[lon + 1e-10, lat - 1e-10] for lon, lat in ring])]})
    )
    digest = area_geometry_sha256(base_geometry)
    assert len(digest) == 64
    assert area_geometry_sha256(rotated) == area_geometry_sha256(reversed_ring) == area_geometry_sha256(noisy) == digest
    shifted = polygon_geometry_from_geojson(
        normalize_polygon_geojson({"type": "Polygon", "coordinates": [_closed([[lon + 1e-5, lat] for lon, lat in ring])]})
    )
    assert area_geometry_sha256(shifted) != digest  # ~0,7 m przesunięcia to inny teren


def test_union_counts_overlap_once_and_reports_it() -> None:
    a = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    b = Polygon([(5, 0), (15, 0), (15, 10), (5, 10)])
    union, overlap = union_parts([a, b])
    assert union.area == pytest.approx(150.0) and overlap == pytest.approx(50.0)
    union, overlap = union_parts([a, Polygon([(20, 0), (30, 0), (30, 10), (20, 10)])])
    assert union.geom_type == "MultiPolygon" and overlap == 0.0


def test_display_names() -> None:
    assert short_parcel_label(ID_8) == "23/8 (obr. 0701)"
    assert short_parcel_label("niestandardowy") == "niestandardowy"
    assert parcels_display_name([ID_7, ID_8], None) == "Teren z 2 działek: 23/7 (obr. 0701) + 23/8 (obr. 0701)"
    assert parcels_display_name([ID_7, ID_8], "Moje pole") == "Moje pole"
    many = [f"141801_4.0701.{n}" for n in range(1, 8)]
    assert parcels_display_name(many, None).endswith("+ 3 inne")


def test_polygon_display_name_uses_a_decimal_comma_and_prefers_the_label() -> None:
    from app.services.area_composition import polygon_display_name

    assert polygon_display_name(964.69, None) == "Wielokąt użytkownika (0,0965 ha)"
    assert polygon_display_name(964.69, "Plac") == "Plac"


def test_invalid_snapshot_of_composition_is_ignored() -> None:
    assert area_composition_from_snapshot(None) is None
    assert area_composition_from_snapshot({"kind": "parcels"}) is None


# --- Rozstrzyganie terenu z działek (ULDK podmieniony przez respx) -------------------------------------------------


async def _resolve(identifiers: list[str], extra: dict[str, str] | None = None, label: str | None = None):
    with respx.mock(assert_all_called=False) as router:
        router.get(ULDK_URL).mock(side_effect=_uldk_handler(extra))
        return await resolve_parcel(ParcelsAnalyzeRequest(method="parcels", parcel_identifiers=identifiers, label=label))


@pytest.mark.asyncio
async def test_two_parcels_give_2399_square_metres_within_one() -> None:
    lookup = await _resolve([ID_7, ID_8])
    geometry = __import__("shapely").from_wkt(lookup.wkt)
    area = calculate_geometry_metrics(geometry).area_sqm
    assert abs(area - 2399.0) <= 1.0  # kryterium akceptacji AU-211
    assert area == pytest.approx(2398.116, abs=0.01)
    composition = lookup.composition
    assert composition is not None and composition.kind == "parcels"
    assert [part.parcel_identifier for part in composition.parts] == [ID_7, ID_8]
    assert composition.union_area_sqm == pytest.approx(area) and composition.overlap_area_sqm == 0.0
    assert composition.parts_area_sum_sqm == pytest.approx(composition.union_area_sqm, abs=1e-6)
    assert sum(part.share_of_sum_pct for part in composition.parts) == pytest.approx(100.0)
    assert composition.component_count == 1  # wspólna granica 23/7 i 23/8
    assert lookup.parcel_identifier == f"MULTI-{composition.geometry_sha256}" and len(lookup.parcel_identifier) == 70
    assert lookup.teryt and lookup.teryt.startswith("141801")
    assert len(lookup.part_geometries) == 2


@pytest.mark.asyncio
async def test_key_does_not_depend_on_the_order_of_parcels() -> None:
    first = await _resolve([ID_7, ID_8])
    second = await _resolve([ID_8, ID_7])
    assert first.parcel_identifier == second.parcel_identifier
    assert [p.parcel_identifier for p in second.composition.parts] == [ID_8, ID_7]  # skład zachowuje kolejność żądania


@pytest.mark.asyncio
async def test_unknown_parcel_is_not_silently_skipped() -> None:
    with pytest.raises(ParcelNotFoundError, match="141801_4.0701.99/1"):
        await _resolve([ID_7, "141801_4.0701.99/1"])


@pytest.mark.asyncio
async def test_uldk_outage_is_a_service_error_not_a_partial_area(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.uldk.ULDK_BACKOFF_S", 0.0)
    with respx.mock(assert_all_called=False) as router:
        router.get(ULDK_URL).mock(side_effect=httpx.ConnectTimeout("brak odpowiedzi"))
        with pytest.raises(UldkServiceUnavailableError):
            await resolve_parcel(ParcelsAnalyzeRequest(method="parcels", parcel_identifiers=[ID_7, ID_8]))


@pytest.mark.asyncio
async def test_overlapping_parcels_are_unioned_and_flagged() -> None:
    shifted = "0\n141801_4.0701.23/9|SRID=2180;POLYGON((652140 460400,652170 460400,652170 460440,652140 460440,652140 460400))|141801_4.0701.23/9"
    lookup = await _resolve([ID_8, "141801_4.0701.23/9"], {"141801_4.0701.23/9": shifted})
    composition = lookup.composition
    assert composition.overlap_area_sqm > 1.0
    assert composition.union_area_sqm < composition.parts_area_sum_sqm
    assert any("nakładają" in note for note in composition.warnings)


@pytest.mark.asyncio
async def test_disjoint_parcels_report_separate_pieces() -> None:
    far = "0\n141801_4.0701.50|SRID=2180;POLYGON((652400 460400,652430 460400,652430 460430,652400 460430,652400 460400))|141801_4.0701.50"
    lookup = await _resolve([ID_8, "141801_4.0701.50"], {"141801_4.0701.50": far})
    assert lookup.composition.component_count == 2
    assert any("rozłączne płaty" in note for note in lookup.composition.warnings)


@pytest.mark.asyncio
async def test_parcels_from_different_gminas_leave_teryt_unset_with_a_warning() -> None:
    other = "0\n146501_8.0001.1|SRID=2180;POLYGON((637000 486000,637040 486000,637040 486030,637000 486030,637000 486000))|146501_8.0001.1"
    lookup = await _resolve([ID_8, "146501_8.0001.1"], {"146501_8.0001.1": other})
    assert lookup.teryt is None
    assert any("różnych gmin" in note for note in lookup.composition.warnings)


@pytest.mark.asyncio
async def test_parcels_over_100_hectares_are_rejected() -> None:
    huge = "0\n141801_4.0701.60|SRID=2180;POLYGON((650000 460000,651200 460000,651200 461000,650000 461000,650000 460000))|141801_4.0701.60"
    with pytest.raises(AreaLimitExceededError, match="limit to 100 ha"):
        await _resolve([ID_8, "141801_4.0701.60"], {"141801_4.0701.60": huge})


@pytest.mark.asyncio
async def test_polygon_lookup_resolves_gmina_and_describes_the_user_polygon() -> None:
    ring = _closed(_ring_wgs84(8))
    request = PolygonAnalyzeRequest(method="polygon", geometry={"type": "Polygon", "coordinates": [ring]}, label="Mój obszar")
    with respx.mock(assert_all_called=False) as router:
        router.get(ULDK_URL).mock(side_effect=_uldk_handler())
        lookup = await resolve_parcel(request)
    composition = lookup.composition
    assert composition.kind == "polygon" and composition.display_name == "Mój obszar"
    assert lookup.parcel_identifier == f"POLY-{composition.geometry_sha256}"
    assert composition.union_area_sqm == pytest.approx(1199.0107, abs=0.01)
    assert lookup.source_metadata.source_name == "user_polygon" and lookup.source_metadata.source_url is None
    assert lookup.teryt and lookup.teryt.startswith("141801")
    assert any("nie jest działką ewidencyjną" in note for note in composition.warnings)


@pytest.mark.asyncio
async def test_polygon_gmina_lookup_failure_degrades_with_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.uldk.ULDK_BACKOFF_S", 0.0)
    request = PolygonAnalyzeRequest(method="polygon", geometry={"type": "Polygon", "coordinates": [_closed(_ring_wgs84(8))]})
    with respx.mock(assert_all_called=False) as router:
        router.get(ULDK_URL).mock(side_effect=httpx.ConnectTimeout("brak odpowiedzi"))
        lookup = await resolve_parcel(request)
    assert lookup.teryt is None
    assert any("Nie ustalono gminy" in note for note in lookup.composition.warnings)


# --- E2E: /analyze → PostGIS → cache → eksport → raport → paczka audytowa ------------------------------------------

def _cleanup_areas() -> None:
    with SessionLocal() as db:
        parcel_ids = select(Parcel.id).where(
            Parcel.parcel_identifier.like("MULTI-%") | Parcel.parcel_identifier.like("POLY-%")
        )
        analysis_ids = select(Analysis.id).where(Analysis.parcel_id.in_(parcel_ids))
        zone_ids = select(MpzpZone.id).where(MpzpZone.analysis_id.in_(analysis_ids))
        db.execute(delete(MpzpParameter).where(MpzpParameter.mpzp_zone_id.in_(zone_ids)))
        for model in (SourceRecord, PogData, MpzpZone, Infrastructure, Risk, AnalysisPendingDocument):
            db.execute(delete(model).where(model.analysis_id.in_(analysis_ids)))
        db.execute(delete(Analysis).where(Analysis.id.in_(analysis_ids)))
        db.execute(delete(Parcel).where(Parcel.id.in_(parcel_ids)))
        db.commit()


@pytest.fixture
def area_db(monkeypatch: pytest.MonkeyPatch):
    _cleanup_areas()
    monkeypatch.setattr(base, "NOW", base.NOW)
    yield
    _cleanup_areas()


def _pog_covering_parcel_8():
    from app.services.pog_fetch import PogVectorFeature

    from tests.test_exports import _parcel

    vectors = base._pog_vectors()
    feature = PogVectorFeature(
        geometry=_parcel(8)[1],
        attributes={"zone_type": "SJ", "feature_id": "pog:SJ"},
        source_crs="EPSG:2180",
        layer_type="planning_zone",
    )
    return dataclasses.replace(vectors, planning_zones=[feature])


def _post_area(payload: dict, *, force_refresh: bool = False):
    """POST /analyze z realnym rozstrzyganiem terenu; ULDK z zamrożonych odpowiedzi, pozostałe źródła zamrożone."""
    patches = list(base._patches("ignored", "POLYGON EMPTY", base._no_mpzp()))[1:]  # bez podmiany resolve_parcel
    patches.append(
        patch(
            "app.services.analysis_orchestrator.fetch_pog_vector_data",
            new=AsyncMock(return_value=_pog_covering_parcel_8()),
        )
    )
    for item in patches:
        item.start()
    try:
        with respx.mock(assert_all_called=False) as router:
            router.get(ULDK_URL).mock(side_effect=_uldk_handler())
            from app.core.settings import settings

            router.get(settings.nmt_base_url).mock(return_value=httpx.Response(200, text=_nmt("nmt_getminmaxbypolygon.txt")))
            return client.post("/analyze" + ("?force_refresh=true&wait=true" if force_refresh else "?wait=true"), json=payload)
    finally:
        for item in reversed(patches):
            item.stop()


def _auth(analysis_id: int) -> dict[str, str]:
    return {"X-Analysis-Token": make_analysis_token(analysis_id)}


@pytest.mark.integration
def test_parcels_analysis_end_to_end_with_breakdown_cache_exports_and_audit(area_db) -> None:
    response = _post_area({"method": "parcels", "parcel_identifiers": [ID_7, ID_8]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["parcel"]["parcel_identifier"].startswith("MULTI-") and len(body["parcel"]["parcel_identifier"]) == 70
    assert abs(body["parcel"]["metrics"]["area_sqm"] - 2399.0) <= 1.0
    assert body["parcel"]["metrics"]["length_m"] and body["parcel"]["metrics"]["shape_factor"]
    _write_evidence("area_parcels_response.json", body)  # dowód / fixture frontendu (EVIDENCE_OUT)
    boundary = body["parcel"]["boundary"]
    assert boundary["point_count"] == 7 and boundary["truncated"] is False  # 4 + 5 wierzchołków, 2 wspólne scalone
    assert sum(p["segment_length_m"] for p in boundary["points"]) == pytest.approx(
        body["parcel"]["metrics"]["perimeter_m"], abs=1e-6
    )

    composition = body["area_composition"]
    assert composition["kind"] == "parcels" and [p["parcel_identifier"] for p in composition["parts"]] == [ID_7, ID_8]
    part_7, part_8 = composition["parts"]
    # Rozbicie POG: strefa pokrywa wyłącznie 23/8 (policzone niezależnie: przecięcie z geometrią tej działki).
    assert part_7["pog"]["status"] == "no_match"
    assert part_8["pog"]["status"] == "available" and part_8["pog"]["zones"][0]["share_pct"] == pytest.approx(100.0, abs=0.01)
    assert part_8["pog"]["zones"][0]["area_sqm"] == pytest.approx(part_8["area_sqm"], abs=0.01)
    # MPZP nieustalone → rozbicie nieustalone (unknown), a nie zerowy udział.
    assert part_7["mpzp"] == {"status": "unknown", "reason_code": "ZONES_NOT_ESTABLISHED", "zones": []}
    assert not any(w["code"] == "AREA_COMPOSITION" for w in body["warnings"])  # sąsiednie działki: brak uwag

    analysis_id = body["analysis_id"]
    # Ta sama suma w innej kolejności działek to ten sam klucz: trafienie w cache, bez drugiej analizy.
    again = _post_area({"method": "parcels", "parcel_identifiers": [ID_8, ID_7]})
    assert again.status_code == 200 and again.json()["analysis_id"] == analysis_id
    assert again.json()["area_composition"]["geometry_sha256"] == composition["geometry_sha256"]

    # Eksport ze snapshotu: nazwa terenu w pliku, wierzchołki sumy, nagłówki i brak ruchu sieciowego.
    exported = client.get(f"/analyze/{analysis_id}/export/csv?crs=2180", headers=_auth(analysis_id))
    assert exported.status_code == 200 and exported.headers["content-type"].startswith("text/csv")
    assert exported.headers["x-export-sha256"] and exported.headers["cache-control"] == "private, no-store"
    assert f'filename="analiza_{analysis_id}_obrys_punkty_2180.csv"' in exported.headers["content-disposition"]
    assert len(exported.text.strip().splitlines()) == 1 + 7
    cors = client.get(
        f"/analyze/{analysis_id}/export/csv", headers={**_auth(analysis_id), "Origin": "http://localhost:3000"}
    )
    exposed = cors.headers["access-control-expose-headers"]  # przeglądarka musi móc odczytać sumę i nazwę pliku
    assert "X-Export-SHA256" in exposed and "Content-Disposition" in exposed
    gpx = client.get(f"/analyze/{analysis_id}/export/gpx", headers=_auth(analysis_id))
    assert gpx.status_code == 200 and b"Teren z 2 dzia" in gpx.content
    assert client.get(f"/analyze/{analysis_id}/export/gpx?crs=2180", headers=_auth(analysis_id)).status_code == 422
    assert client.get(f"/analyze/{analysis_id}/export/gpx").status_code == 403
    assert client.get(f"/analyze/{analysis_id}/export/shp", headers=_auth(analysis_id)).status_code == 422
    assert client.get("/analyze/999999999/export/csv", headers=_auth(999999999)).status_code == 404

    # Raport PDF: Tabela 1.3 (wierzchołki) i 1.4 (skład terenu) z działkami składowymi i rozbiciem.
    from app.services.report import _build_report_context, _render_report_html
    from app.services.persistence import build_analyze_response_from_analysis

    with SessionLocal() as db:
        html = _render_report_html(_build_report_context(build_analyze_response_from_analysis(db.get(Analysis, analysis_id), db)))
    assert "Tabela 1.3" in html and "Tabela 1.4" in html
    # Okładka i nagłówek: nazwa terenu zamiast klucza geometrii (klucz jest w Tabeli 1.1).
    assert '<th>Teren</th><td><span class="parcel-id">Teren z 2 działek' in html
    import re

    rows = re.findall(r"<tr><td>\d</td><td>141801[^<]*</td>.*?</tr>", html)
    assert len(rows) == 2, rows
    assert "żadna ustalona strefa nie obejmuje części" in rows[0]  # 23/7: POG nie obejmuje części
    assert "SJ 100,00%" in rows[1] and "nie ustalono — stref nie ustalono" in rows[1], rows[1]  # 23/8: POG 100%, MPZP nieustalone
    assert "Współczynnik kształtu" in html

    # Paczka audytowa: warstwa części, katalog exports/ z SHA256SUMS zgodnym z plikami.
    package = client.get(f"/report/{analysis_id}/audit.zip", headers=_auth(analysis_id))
    assert package.status_code == 200
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        names = set(archive.namelist())
        assert "layers/area_parts.geojson" in names and "exports/SHA256SUMS" in names
        sums = archive.read("exports/SHA256SUMS").decode()
        import hashlib

        for line in sums.strip().splitlines():
            digest, name = line.split("  ")
            assert hashlib.sha256(archive.read(f"exports/{name}")).hexdigest() == digest
        manifest = json.loads(archive.read("manifest.json"))
        assert {"exports/obrys_punkty_4326.gpx", "exports/SHA256SUMS"} <= {item["name"] for item in manifest["files"]}
        analysis_json = json.loads(archive.read("analysis.json"))
        assert analysis_json["result"]["area_composition"]["kind"] == "parcels"
        assert analysis_json["result"]["parcel"]["metrics"]["width_m"] > 0


@pytest.mark.integration
def test_polygon_analysis_end_to_end_and_user_geometry_in_audit_without_catalog(area_db) -> None:
    ring = _closed(_ring_wgs84(8))
    response = _post_area({"method": "polygon", "geometry": {"type": "Polygon", "coordinates": [ring]}, "label": "Plac"})
    assert response.status_code == 200, response.text
    body = response.json()
    _write_evidence("area_polygon_response.json", body)  # dowód / fixture frontendu (EVIDENCE_OUT)
    assert body["parcel"]["parcel_identifier"].startswith("POLY-")
    assert body["parcel"]["metrics"]["area_sqm"] == pytest.approx(1199.0107, abs=0.01)
    assert body["parcel"]["source"]["source_name"] == "user_polygon"
    assert "nie jest granicą działki ewidencyjnej" in body["parcel"]["boundary"]["annotation"]
    assert body["area_composition"]["display_name"] == "Plac" and len(body["area_composition"]["parts"]) == 1
    parcel_row = next(s for s in body["section_quality"]["sections"] if s["section"] == "parcel")
    assert parcel_row["status"] == "available" and "USER_SUPPLIED_GEOMETRY" in parcel_row["reason_codes"]
    analysis_id = body["analysis_id"]
    package = client.get(f"/report/{analysis_id}/audit.zip", headers=_auth(analysis_id))
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        assert "exports/obrys_punkty_2180.geojson" in archive.namelist()  # własne dane użytkownika: bez ograniczeń katalogu


@pytest.mark.integration
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        (
            {"method": "polygon", "geometry": {"type": "Polygon", "coordinates": [[[21.0, 52.0], [21.001, 52.001], [21.001, 52.0], [21.0, 52.001], [21.0, 52.0]]]}},
            "przecina sam siebie",
        ),
        ({"method": "polygon", "geometry": _square(21.0, 52.0, 0.012)}, "limit to 100 ha"),
        ({"method": "polygon", "geometry": _square(13.4, 52.5, 0.001)}, "poza granicami Polski"),
        ({"method": "polygon", "geometry": {"type": "Point", "coordinates": [21, 52]}}, "Polygon albo MultiPolygon"),
        ({"method": "parcels", "parcel_identifiers": [ID_7]}, "co najmniej 2"),
        ({"method": "parcels", "parcel_identifiers": [ID_7, ID_7]}, "nie mogą się powtarzać"),
        ({"method": "parcels", "parcel_identifiers": [f"141801_4.0701.{n}" for n in range(1, 22)]}, "limit to 20"),
    ],
)
def test_invalid_areas_are_422_with_a_message_never_500(area_db, payload: dict, needle: str) -> None:
    response = _post_area(payload)
    assert response.status_code == 422, response.text
    assert needle in response.text


@pytest.mark.integration
def test_polygon_over_the_vertex_limit_is_422(area_db) -> None:
    points = [[21.0 + i * 1e-7, 52.0 + (i % 2) * 1e-7] for i in range(AREA_MAX_VERTICES + 1)]
    response = _post_area({"method": "polygon", "geometry": {"type": "Polygon", "coordinates": [[*points, points[0]]]}})
    assert response.status_code == 422 and "500 wierzchołków" in response.text


@pytest.mark.integration
def test_unknown_parcel_in_a_set_is_404_naming_the_parcel(area_db) -> None:
    response = _post_area({"method": "parcels", "parcel_identifiers": [ID_7, "141801_4.0701.99/1"]})
    assert response.status_code == 404 and "141801_4.0701.99/1" in response.text


@pytest.mark.integration
def test_old_snapshot_without_composition_still_reads_as_single_parcel(area_db) -> None:
    """Zapis sprzed AU-211 (NULL w ``area_composition``) odczytuje się jako pojedyncza działka."""
    response = _post_area({"method": "parcels", "parcel_identifiers": [ID_7, ID_8]})
    analysis_id = response.json()["analysis_id"]
    with SessionLocal() as db:
        analysis = db.get(Analysis, analysis_id)
        analysis.area_composition = None
        db.commit()
        from app.services.persistence import build_analyze_response_from_analysis

        reread = build_analyze_response_from_analysis(analysis, db)
    assert reread.area_composition is None and reread.parcel.boundary.point_count == 7
