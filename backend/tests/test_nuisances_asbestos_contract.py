"""#319: kontrakt WFS Bazy Azbestowej (GeoAzbest) na zamrożonych, rzeczywistych odpowiedziach (2026-12-22).

Wartości oczekiwane liczy test niezależnie od aplikacji (``gml:posList`` czytane ElementTree w kolejności osi EPSG:2180: northing, easting; odległości Shapely).
"""

from __future__ import annotations

import hashlib

import pytest
from shapely import from_wkt
from shapely.ops import unary_union

from app.modules.analysis.application.nuisances import analyze_asbestos
from app.modules.analysis.domain.nuisances import ON_PARCEL_MIN_OVERLAP_SQM, round_distance_m
from tests.nuisances_support import (
    FIXTURES,
    LAYERS,
    asbestos_source,
    case_wkt,
    manifest,
    raw,
    reference_distance,
    reference_geometries,
)

CASES = list(manifest()["cases"])
RADIUS = 100.0


def run(case: str, overrides=None, *, identifier: str | None = None, commune: str | None = ...):  # type: ignore[no-untyped-def]
    source, client = asbestos_source(case, overrides)
    teryt = manifest()["cases"][case]["commune"] if commune is ... else commune
    return analyze_asbestos(source, case_wkt(case), teryt, identifier, radius_m=RADIUS, candidate_limit=50), client


def test_frozen_files_match_the_manifest_hashes_and_carry_no_regon() -> None:
    for name, case in {**manifest()["cases"], **manifest()["commune_only"]}.items():
        for file_name, digest in case["sha256"].items():
            content = (FIXTURES / name / file_name).read_bytes()
            assert hashlib.sha256(content).hexdigest() == digest
            assert b"<Q1:regon>000000000<" in content or b"regon" not in content


@pytest.mark.parametrize("case", CASES)
def test_requests_use_a_northing_first_bbox_the_gml32_format_and_a_commune_filter(case: str) -> None:
    _, client = run(case)
    layers = [name for name, _ in client.requests if name != "commune"]
    assert layers == list(LAYERS)
    min_e, min_n, max_e, max_n = from_wkt(case_wkt(case)).buffer(RADIUS).bounds
    for name, params in client.requests:
        assert params["outputFormat"] == "text/xml; subtype=gml/3.2"
        if name == "commune":
            assert params["cql_filter"] == f"teryt='{manifest()['cases'][case]['commune']}'"
        else:
            n1, e1, n2, e2, srs = params["bbox"].split(",")
            assert srs == "urn:ogc:def:crs:EPSG::2180"
            assert (float(n1), float(e1), float(n2), float(e2)) == (round(min_n, 1), round(min_e, 1), round(max_n, 1), round(max_e, 1))


@pytest.mark.parametrize("case", CASES)
def test_relation_and_distance_match_the_independent_gml_measurement(case: str) -> None:
    outcome, _ = run(case)
    parcel = from_wkt(case_wkt(case))
    expected = {}
    for layer in LAYERS:
        for parcel_id, geometry in reference_geometries(case, layer):
            distance = float(parcel.distance(geometry))
            overlap = float(parcel.intersection(geometry).area) if parcel.intersects(geometry) else 0.0
            if overlap >= ON_PARCEL_MIN_OVERLAP_SQM or distance <= RADIUS:
                expected[(layer, round(geometry.area, 3))] = (overlap, distance)
    got = {(item.feature.layer, round(item.feature.geometry.area, 3)): item for item in outcome.items}
    assert set(got) == set(expected)
    for key, (overlap, distance) in expected.items():
        item = got[key]
        if overlap >= ON_PARCEL_MIN_OVERLAP_SQM:
            assert item.relation == "on_parcel" and item.distance_m is None and item.overlap_sqm == round(overlap, 1)
        else:
            assert item.relation == "nearby" and item.distance_m == round_distance_m(distance) and item.distance_m >= 1
    assert outcome.status == ("available" if expected else "no_match")


def test_a_parcel_with_a_record_is_on_parcel_and_the_summary_counts_it() -> None:
    outcome, _ = run("bytom_1439", identifier="240406_5.0011.1439")
    on_parcel = [i for i in outcome.items if i.relation == "on_parcel"]
    assert on_parcel and outcome.summary is not None and outcome.summary.on_parcel_count == len(on_parcel)
    assert outcome.summary.nearest_distance_m is None
    assert any(i.feature.parcel_id == "240406_5.0011.1439" for i in on_parcel)
    assert outcome.commune_records == 1413 and outcome.artifact_sha256 and outcome.request_count == 3


def test_buildings_layer_is_read_with_its_own_geometry_property() -> None:
    outcome, _ = run("building_3131")
    kinds = {i.feature.kind for i in outcome.items}
    assert "building" in kinds
    assert outcome.summary is not None and outcome.summary.counts_by_kind["building"] >= 1
    assert reference_distance("building_3131", "budynki_z_azbestem") is not None


def test_commune_with_records_but_nothing_in_the_radius_is_no_match_not_no_asbestos() -> None:
    outcome, _ = run("gmina_far_384")
    assert outcome.status == "no_match" and outcome.reason_code == "NUISANCES_ASBESTOS_NO_RECORDS_IN_RADIUS"
    assert outcome.items == () and outcome.summary is not None and outcome.summary.count == 0
    assert any("nie dowodzi braku azbestu" in w for w in outcome.warnings)


def test_a_commune_without_any_record_is_no_coverage() -> None:
    source, _ = asbestos_source("gmina_far_384", commune_case="commune_146501_zero")
    outcome = analyze_asbestos(source, case_wkt("gmina_far_384"), "146501", None, radius_m=RADIUS, candidate_limit=50)
    assert outcome.status == "no_coverage" and outcome.reason_code == "NUISANCES_ASBESTOS_COMMUNE_NO_RECORDS"
    assert outcome.commune_records == 0 and outcome.summary is None


def test_unknown_commune_is_unknown_and_a_polygon_without_parcel_id_still_measures() -> None:
    outcome, client = run("gmina_far_384", commune=None)
    assert outcome.status == "unknown" and outcome.reason_code == "NUISANCES_ASBESTOS_COMMUNE_UNKNOWN"
    assert [n for n, _ in client.requests] == list(LAYERS)  # bez zapytania o gminę


def test_the_candidate_limit_truncates_and_says_so() -> None:
    source, _ = asbestos_source("bytom_1439")
    outcome = analyze_asbestos(source, case_wkt("bytom_1439"), "240406", None, radius_m=RADIUS, candidate_limit=2)
    assert outcome.truncated and len(outcome.items) == 2 and outcome.summary is not None and outcome.summary.count > 2
    assert any("najbliższych" in w for w in outcome.warnings)


def test_raw_responses_are_frozen_for_every_case() -> None:
    for case in CASES:
        assert all(raw(case, name) for name in (*LAYERS, "commune"))
    assert unary_union([g for _, g in reference_geometries("bytom_1439", "wyroby_dzialki")]).area > 0
