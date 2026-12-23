"""Udział powyżej 100% z powodu szumu zmiennoprzecinkowego nie może usuwać stref planu ogólnego."""

from __future__ import annotations

import math
import random
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from app.schemas.source import SourceMetadata
from app.services.ouz import calculate_ouz_status
from app.services.persistence import pog_result_from_record
from app.services.pog_analyzer import analyze_pog_vectors, spatial_feature_count, to_pog_result, zones_cover_parcel
from app.services.pog_fetch import PogVectorData, PogVectorFeature
from app.shared.area_share import AREA_SHARE_NOISE_TOLERANCE, area_share
from app.shared.planning_status import PogStatusObservation, StatusEvidence, resolve_pog_status

LEGAL_FORCE = "http://inspire.ec.europa.eu/codelist/ProcessStepGeneralValue/legalForce"


@pytest.fixture(scope="module")
def noisy_case() -> tuple[Polygon, Polygon]:
    """Działka i strefa, która ją w całości zawiera, a iloraz pól z GEOS jest większy od 1.

    Para jest wyszukiwana (stałe ziarno), bo to, które współrzędne dają nadmiar, zależy od wersji GEOS.
    """
    rng = random.Random(20261223)
    for _ in range(5000):
        x, y = rng.uniform(300_000, 700_000), rng.uniform(300_000, 700_000)
        angles = sorted(rng.uniform(0, 2 * math.pi) for _ in range(7))
        parcel = Polygon([(x + 30 * math.cos(a), y + 20 * math.sin(a)) for a in angles])
        # Wierzchołki strefy leżą na przedłużeniach boków działki, więc granice częściowo się pokrywają.
        (ax, ay), (bx, by) = parcel.exterior.coords[0], parcel.exterior.coords[1]
        zone = parcel.union(Polygon([(ax, ay), (bx, by), (2 * bx - x, 2 * by - y), (2 * ax - x, 2 * ay - y)]))
        if zone.geom_type == "Polygon" and parcel.is_valid and parcel.area > 100:
            if parcel.intersection(zone).area / parcel.area > 1.0:
                return parcel, zone
    pytest.fail("Nie znaleziono pary geometrii z ilorazem pól powyżej 1.")


def _feature(geometry: BaseGeometry, layer_type: str, **attributes: object) -> PogVectorFeature:
    return PogVectorFeature(
        geometry=geometry, attributes=attributes, source_crs="EPSG:2180", layer_type=layer_type  # type: ignore[arg-type]
    )


def _data(zone: BaseGeometry) -> PogVectorData:
    return PogVectorData(
        planning_zones=[_feature(zone, "planning_zone", zone_type="SJ")],
        ouz_areas=[_feature(zone, "ouz")],
        downtown_areas=[_feature(zone, "downtown")],
        social_infrastructure_standard_areas=[_feature(zone, "social_infrastructure_standard")],
        app_metadata={},
        status="available",
        wms_fallback_required=False,
        source_metadata=SourceMetadata(
            source_name="POG_APP_VECTOR",
            source_url="https://bip.example.test/pog.gml",
            fetched_at=datetime.now(timezone.utc),
            response_status=200,
            confidence=0.75,
            manual_review_required=False,
        ),
        warnings=[],
    )


def test_parcel_inside_one_zone_keeps_the_zone_when_the_quotient_exceeds_one(
    noisy_case: tuple[Polygon, Polygon],
) -> None:
    parcel, zone = noisy_case
    analysis = analyze_pog_vectors(parcel, _data(zone))
    decision = resolve_pog_status(
        PogStatusObservation(
            source_responded=True,
            checked_at=datetime.now(timezone.utc),
            raw_legal_status=LEGAL_FORCE,
            legal_evidence=StatusEvidence("RU", official=True, raw_value=LEGAL_FORCE),
            act_found=True,
            act_has_spatial_data=True,
            spatial_features_on_parcel=spatial_feature_count(analysis),
            zones_cover_parcel=zones_cover_parcel(analysis),
            response_complete=True,
        )
    )

    result = to_pog_result(analysis, decision)

    assert result.legal_status == "binding" and result.coverage_status == "available"
    assert [(item.type, item.area_pct) for item in result.zones] == [("SJ", 100.0)]
    assert result.area_ratio == 1.0
    assert result.in_ouz is True and result.ouz_intersection_pct == 100.0
    for areas in (result.ouz, result.downtown_areas, result.social_infrastructure_standard_areas):
        assert [item.area_pct for item in areas] == [100.0]
    assert analysis.downtown_intersection_pct == 100.0


def test_ouz_share_is_exactly_one_hundred_percent(noisy_case: tuple[Polygon, Polygon]) -> None:
    parcel, zone = noisy_case
    assert calculate_ouz_status(parcel, [zone]).area_ratio == 100.0


def _legacy_record(ouz_area: float) -> SimpleNamespace:
    return SimpleNamespace(
        result_v2=None, ouz_intersection_area_sqm=ouz_area, source_url=None, fetched_at=None,
        coverage_status="available", legacy_status=None, status="unknown", planning_zone="SJ", zone_type="SJ",
        in_ouz=True, area_ratio=1.0, in_downtown_area=False, uchwala_nr=None, uchwala_date=None,
        manual_review_required=False, compatibility_assessment=None, raw_attributes=None, touches_ouz_boundary=False,
    )


def test_stored_v1_record_with_noisy_ouz_area_can_be_read() -> None:
    area = 1234.5
    result = pog_result_from_record(_legacy_record(math.nextafter(area, math.inf)), [], area)  # type: ignore[arg-type]
    assert result.ouz_intersection_pct == 100.0


def test_material_excess_is_not_hidden() -> None:
    assert area_share(100.01, 100.0) == pytest.approx(1.0001)
    assert area_share(1 + 2 * AREA_SHARE_NOISE_TOLERANCE, 1.0) > 1.0
    with pytest.raises(ValidationError):
        pog_result_from_record(_legacy_record(100.01), [], 100.0)  # type: ignore[arg-type]


@pytest.mark.parametrize(("part", "expected"), [(0.0, 0.0), (0.25, 0.25), (1.0, 1.0), (1.0 + 1e-15, 1.0)])
def test_shares_up_to_one_are_unchanged(part: float, expected: float) -> None:
    assert area_share(part, 1.0) == expected
