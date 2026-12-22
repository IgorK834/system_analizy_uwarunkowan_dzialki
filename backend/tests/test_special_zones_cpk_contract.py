"""#322: kontrakt WFS „Port Polska (CPK)” GUGiK na zamrożonych, rzeczywistych odpowiedziach (2026-12-22).

Wartości oczekiwane liczy test niezależnie od aplikacji: pierścienie ``gml:posList`` czytane ElementTree (kolejność osi EPSG:2180:
northing, easting) i odległości Shapely. Sprawdzamy też, że zamrożone pliki zgadzają się z sumami SHA-256 w manifeście.
"""

from __future__ import annotations

import hashlib

import pytest
from shapely import from_wkt

from app.modules.analysis.application.special_zones import analyze_cpk
from app.modules.analysis.domain.special_zones import CPK_LAYER_KINDS, POSITIONAL_TOLERANCE_M, round_distance_m
from tests.special_zones_support import (
    CPK_FIXTURES,
    LAYERS,
    case_wkt,
    cpk_manifest,
    cpk_source,
    raw_layer,
    reference_distance,
    reference_zones,
)

CASES = list(cpk_manifest()["cases"])
RADIUS = 500.0


def run(case: str, overrides=None):  # type: ignore[no-untyped-def]
    source, client = cpk_source(case, overrides)
    return analyze_cpk(source, case_wkt(case), radius_m=RADIUS, candidate_limit=50), client


def test_frozen_files_match_the_manifest_hashes() -> None:
    for name, case in cpk_manifest()["cases"].items():
        assert set(case["sha256"]) == {f"{layer}.xml" for layer in LAYERS}
        for file_name, digest in case["sha256"].items():
            assert hashlib.sha256((CPK_FIXTURES / name / file_name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("case", CASES)
def test_every_layer_is_requested_with_a_northing_first_bbox_covering_the_radius(case: str) -> None:
    _, client = run(case)
    assert sorted(layer for layer, _ in client.requests) == sorted(LAYERS)
    parcel = from_wkt(case_wkt(case))
    min_e, min_n, max_e, max_n = parcel.buffer(RADIUS).bounds
    for _, bbox in client.requests:
        n1, e1, n2, e2, srs = bbox.split(",")
        assert srs == "urn:ogc:def:crs:EPSG::2180"
        assert (float(n1), float(e1), float(n2), float(e2)) == (round(min_n, 1), round(min_e, 1), round(max_n, 1), round(max_e, 1))


@pytest.mark.parametrize("case", CASES)
def test_relation_and_rounded_distance_match_the_independent_gml_measurement(case: str) -> None:
    outcome, _ = run(case)
    parcel_wkt = case_wkt(case)
    expected: dict[str, float] = {}
    for layer in LAYERS:
        distance = reference_distance(case, layer, parcel_wkt)
        if distance is not None and distance <= RADIUS:
            expected[layer] = distance
    got = {item.feature.layer: item for item in outcome.items}
    assert set(got) == set(expected)
    for layer, distance in expected.items():
        item = got[layer]
        assert item.feature.kind == CPK_LAYER_KINDS[layer]
        if distance <= POSITIONAL_TOLERANCE_M:
            assert item.relation == "within_or_near" and item.distance_m is None
        else:
            assert item.relation == "outside" and item.distance_m == round_distance_m(distance)
            assert item.distance_m % 10 == 0 and item.distance_m >= 10
    assert outcome.status == ("available" if expected else "no_match")
    assert outcome.reason_code in {None, "SPECIAL_ZONES_NO_FEATURES_IN_RADIUS"}


def test_real_cases_cover_each_layer_kind_and_the_documented_positions() -> None:
    inside, _ = run("baranow_zaby_83")
    kinds = {item.feature.kind: item for item in inside.items}
    assert kinds["pre_emption"].relation == "within_or_near" and inside.summary.pre_emption_within_or_near is True
    assert "survey_right" in kinds  # obszar prawa badań obejmuje cały rejon
    near, _ = run("zakazy_sz_34m")
    pre34 = next(item for item in near.items if item.feature.kind == "pre_emption")
    assert pre34.relation == "outside" and pre34.distance_m == 30.0  # 34,0 m (pomiar niezależny) -> 30 m
    far, _ = run("zakazy_sz_114m")
    pre114 = next(item for item in far.items if item.feature.kind == "pre_emption")
    assert pre114.relation == "outside" and pre114.distance_m == 110.0 and far.summary.pre_emption_within_or_near is False
    band, _ = run("teresin_ludwikow_65")  # 7,3 m od granicy: w pasie tolerancji, bez odległości (null, nie 0)
    pre7 = next(item for item in band.items if item.feature.kind == "pre_emption")
    assert pre7.relation == "within_or_near" and pre7.distance_m is None
    assert run("sochaczew_kozuszki_176_2")[0].summary.counts_by_kind["investment_ban"] >= 1
    plan = run("wieruszow_mirkow_932")[0]
    assert {item.feature.kind for item in plan.items} == {"reservation_plan"}
    assert plan.items[0].relation == "outside" and plan.items[0].distance_m == 70.0
    assert plan.items[0].feature.legal_basis and "Zarządzenie Wojewody" in plan.items[0].feature.title


def test_parcel_straddling_the_boundary_is_within_or_near_and_has_clipped_geometry() -> None:
    outcome, _ = run("teresin_seroki_205")
    pre = next(item for item in outcome.items if item.feature.kind == "pre_emption")
    assert pre.relation == "within_or_near" and pre.distance_m is None
    parcel = from_wkt(case_wkt("teresin_seroki_205"))
    assert pre.clipped.intersects(parcel) and not pre.clipped.is_empty
    zone = next(z for z in reference_zones("teresin_seroki_205") if z.layer == "Zakazy_inwestycyjne_sz")
    assert parcel.intersects(zone.geometry)  # niezależnie potwierdzone: obrys faktycznie przecina obszar


def test_no_features_in_radius_is_no_match_and_a_checked_request_not_an_error() -> None:
    outcome, client = run("gora_kalwaria_23_8")
    assert outcome.status == "no_match" and outcome.items == () and outcome.layers_failed == ()
    assert outcome.summary is not None and outcome.summary.count == 0
    assert len(client.requests) == 4 and outcome.request_count == 4 and outcome.artifact_sha256


def test_items_carry_source_attributes_without_own_classification() -> None:
    outcome, _ = run("baranow_zaby_83")
    pre = next(item for item in outcome.items if item.feature.kind == "pre_emption").feature
    assert pre.annex == "3, 4" and "ART. 29B" in (pre.legal_basis or "").upper()
    assert pre.title and pre.title.startswith("granice obszaru")
    assert raw_layer("baranow_zaby_83", "Zakazy_inwestycyjne_sz")  # surowa odpowiedź jest zamrożona
