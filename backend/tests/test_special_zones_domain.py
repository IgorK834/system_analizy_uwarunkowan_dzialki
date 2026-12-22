"""#322: domena stref ochronnych — pasmo tolerancji, zaokrąglanie odległości, progi cmentarza i zestawienia."""

from __future__ import annotations

import pytest
from shapely.geometry import box

from app.modules.analysis.domain.special_zones import (
    CEMETERY_NEAR_THRESHOLD_M,
    CEMETERY_PRESENCE_THRESHOLD_M,
    POSITIONAL_TOLERANCE_M,
    CemeteryFeature,
    CpkFeature,
    measure_cemeteries,
    measure_cpk,
    round_distance_m,
    summarize_cemeteries,
    summarize_cpk,
    threshold_state,
)

PARCEL = box(0, 0, 20, 20)


def cpk(kind: str, geometry, feature_id: str = "a") -> CpkFeature:
    return CpkFeature(kind=kind, layer="L", feature_id=feature_id, title=None, legal_basis=None, annex=None, geometry=geometry)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("distance", "expected"),
    [(10.01, 10.0), (14.9, 10.0), (15.0, 20.0), (24.99, 20.0), (25.0, 30.0), (123.4, 120.0), (299.9, 300.0)],
)
def test_distance_is_rounded_to_ten_metres_and_never_zero(distance: float, expected: float) -> None:
    assert round_distance_m(distance) == expected
    assert round_distance_m(0.0) == 10.0 and round_distance_m(3.0) == 10.0


@pytest.mark.parametrize(
    ("distance", "threshold", "state"),
    [(0, 50, "within"), (40.0, 50, "within"), (40.01, 50, "threshold_band"), (50, 50, "threshold_band"), (60.0, 50, "threshold_band"),
     (60.01, 50, "beyond"), (290, 300, "within"), (305, 300, "threshold_band"), (311, 300, "beyond")],
)
def test_threshold_state_uses_the_positional_tolerance_both_ways(distance: float, threshold: float, state: str) -> None:
    assert threshold_state(distance, threshold) == state


def test_band_relation_has_no_distance_and_outside_has_a_rounded_one() -> None:
    inside = cpk("pre_emption", box(5, 5, 50, 50), "inside")  # nakłada się na działkę
    touching = cpk("investment_ban", box(25, 0, 40, 20), "touching")  # 5 m od działki (w pasie ±10 m)
    outside = cpk("survey_right", box(52, 0, 80, 20), "outside")  # 32 m
    far = cpk("reservation_plan", box(900, 0, 950, 20), "far")  # poza promieniem
    items = measure_cpk(PARCEL, [far, outside, touching, inside], 500.0)
    assert [i.feature.feature_id for i in items] == ["inside", "touching", "outside"]
    assert [i.relation for i in items] == ["within_or_near", "within_or_near", "outside"]
    assert [i.distance_m for i in items] == [None, None, 30.0]
    summary = summarize_cpk(items)
    assert summary.count == 3 and summary.within_or_near_count == 2 and summary.pre_emption_within_or_near is True
    assert summary.nearest_distance_m is None  # w pasie nie ma odległości; null, nie 0
    only_outside = summarize_cpk([items[2]])
    assert only_outside.nearest_distance_m == 30.0 and only_outside.pre_emption_within_or_near is False
    assert summarize_cpk([]).count == 0 and summarize_cpk([]).nearest_distance_m is None


def test_empty_geometry_is_ignored_and_clipping_never_exceeds_the_window() -> None:
    from shapely.geometry import Polygon

    items = measure_cpk(PARCEL, [cpk("pre_emption", Polygon())], 100.0)
    assert items == []
    wide = measure_cpk(PARCEL, [cpk("pre_emption", box(-5000, -5000, 5000, 5000))], 100.0)[0]
    assert wide.clipped.bounds[0] >= -100.0 - 1e-6 and wide.clipped.bounds[2] <= 120.0 + 1e-6


def test_cemetery_states_for_the_50_and_300_metre_thresholds() -> None:
    def cemetery(distance: float, feature_id: str) -> CemeteryFeature:
        return CemeteryFeature(feature_id=feature_id, kind="cmentarz komunalny", geometry=box(20 + distance, 0, 40 + distance, 20))

    items = measure_cemeteries(
        PARCEL, [cemetery(200.0, "d200"), cemetery(0.0, "d0"), cemetery(55.0, "d55"), cemetery(25.0, "d25"), cemetery(307.0, "d307"), cemetery(400.0, "d400")], CEMETERY_PRESENCE_THRESHOLD_M
    )
    by_id = {i.feature.feature_id: i for i in items}
    assert "d400" not in by_id  # poza promieniem + tolerancją
    assert by_id["d0"].relation == "within_or_near" and by_id["d0"].distance_m is None and by_id["d0"].near_state == "within"
    assert by_id["d25"].near_state == "within" and by_id["d25"].distance_m == 30.0
    assert by_id["d55"].near_state == "threshold_band" and by_id["d55"].presence_state == "within"
    assert by_id["d200"].near_state == "beyond" and by_id["d200"].presence_state == "within"
    assert by_id["d307"].presence_state == "threshold_band"  # 307 m: wewnątrz promienia+tolerancji, ale na granicy progu
    summary = summarize_cemeteries(items)
    assert summary.count == 5 and summary.near_state == "within" and summary.presence_state == "within"
    assert summarize_cemeteries([]).near_state is None
    assert (CEMETERY_NEAR_THRESHOLD_M, CEMETERY_PRESENCE_THRESHOLD_M, POSITIONAL_TOLERANCE_M) == (50.0, 300.0, 10.0)
