"""#319: geometria i zaokrąglanie azbestu oraz kontekst raportu — bez bazy i sieci."""

from __future__ import annotations

import pytest
from shapely.geometry import box

from app.modules.analysis.domain.nuisances import AsbestosFeature, measure_asbestos, round_distance_m, summarize_asbestos
from app.services.nuisances import build_nuisances
from app.services.report_sections.nuisances import _nuisances_context, _nuisances_finding, _nuisances_limitations
from tests.nuisances_support import asbestos_source, case_wkt
from app.modules.analysis.application.nuisances import analyze_asbestos

PARCEL = box(0, 0, 20, 20)


def feature(geometry, kind="parcel_location", parcel_id=None, fid="f", degree=2):  # type: ignore[no-untyped-def]
    layer = "wyroby_dzialki" if kind == "parcel_location" else "budynki_z_azbestem"
    return AsbestosFeature(kind=kind, layer=layer, feature_id=fid, parcel_id=parcel_id, urgency_degree=degree, urgency_label=None,
                           planned_removal_year=None, removal_year=None, geometry=geometry)


@pytest.mark.parametrize(("raw", "expected"), [(0.2, 1.0), (0.49, 1.0), (1.49, 1.0), (1.5, 2.0), (36.6, 37.0), (99.5, 100.0)])
def test_distance_is_rounded_to_one_metre_and_never_zero(raw: float, expected: float) -> None:
    assert round_distance_m(raw) == expected


def test_relation_on_parcel_by_identifier_overlap_or_nearby_within_radius() -> None:
    far = feature(box(500, 500, 510, 510), fid="far")
    near = feature(box(30.4, 0, 40, 20), fid="near")  # 10,4 m od obrysu
    overlap = feature(box(10, 10, 30, 30), fid="overlap")  # 100 m² wspólnego pola
    touching = feature(box(20, 0, 30, 20), fid="touch")  # tylko wspólna krawędź: 0 m² → w sąsiedztwie
    same_id = feature(box(200, 200, 210, 210), parcel_id="140101_1.0001.5", fid="same")  # identyfikator, bez geometrii na działce
    result = measure_asbestos(PARCEL, [far, near, overlap, touching, same_id], 100.0, "140101_1.0001.5")
    by_id = {c.feature.feature_id: c for c in result}
    assert set(by_id) == {"near", "overlap", "touch", "same"}  # „far” poza promieniem
    assert by_id["overlap"].relation == "on_parcel" and by_id["overlap"].distance_m is None and by_id["overlap"].overlap_sqm == 100.0
    assert by_id["same"].relation == "on_parcel" and by_id["same"].overlap_sqm is None
    assert by_id["near"].relation == "nearby" and by_id["near"].distance_m == 10.0 and by_id["near"].overlap_sqm is None
    assert by_id["touch"].relation == "nearby" and by_id["touch"].distance_m == 1.0  # nigdy 0
    assert [c.feature.feature_id for c in result][-1] == "near"  # od najbliższego: na działce, styczny, odległy
    assert [c.relation for c in result][:2] == ["on_parcel", "on_parcel"]  # wpisy na działce zawsze przed stycznymi sąsiadami
    assert all(c.clipped.is_empty or c.clipped.within(PARCEL.buffer(100.0).buffer(0.001)) for c in result)


def test_summary_counts_kinds_and_the_most_urgent_degree_only_for_on_parcel_records() -> None:
    items = measure_asbestos(PARCEL, [feature(box(5, 5, 6, 6), degree=3, fid="a"), feature(box(8, 8, 9, 9), kind="building", degree=1, fid="b"),
                                      feature(box(40, 0, 50, 10), degree=1, fid="c")], 100.0, None)
    summary = summarize_asbestos(items)
    assert summary.count == 3 and summary.on_parcel_count == 2 and summary.counts_by_kind == {"parcel_location": 2, "building": 1}
    assert summary.most_urgent_degree == 1 and summary.nearest_distance_m is None  # są wpisy na działce
    only_near = summarize_asbestos(measure_asbestos(PARCEL, [feature(box(40, 0, 50, 10), fid="c")], 100.0, None))
    assert only_near.nearest_distance_m == 20.0 and only_near.most_urgent_degree is None  # null, nie 0


def test_empty_geometry_is_skipped_and_empty_summary_has_null_values() -> None:
    assert measure_asbestos(PARCEL, [feature(box(0, 0, 0, 0).buffer(0), fid="e")], 100.0, None) == []
    empty = summarize_asbestos([])
    assert empty.count == 0 and empty.nearest_distance_m is None and empty.most_urgent_degree is None


def _section(case: str, commune: str | None = "240406", ident: str | None = None):  # type: ignore[no-untyped-def]
    source, _ = asbestos_source(case)
    return build_nuisances(analyze_asbestos(source, case_wkt(case), commune, ident, radius_m=100.0, candidate_limit=50), None)


def test_report_context_lists_blocks_items_and_the_explicit_not_covered_list() -> None:
    section = _section("bytom_1439", ident="240406_5.0011.1439")
    context = _nuisances_context(section)
    assert [b["key"] for b in context["blocks"]] == ["noise", "air_quality", "asbestos", "nuisance_objects", "subsidence", "water_stagnation"]
    statuses = {b["key"]: b["status"] for b in context["blocks"]}
    assert statuses["asbestos"] == "available" and statuses["subsidence"] == "no_coverage"
    assert context["asbestos_listed"] and context["asbestos_listed"][0]["distance"] == "na działce"
    assert context["asbestos_shown"] == min(context["asbestos_total"], 10) and context["asbestos_radius"]
    assert len(context["not_covered"]) == 3 and all("_" not in item.split(" ")[0] for item in context["not_covered"])
    text, basis = _nuisances_finding(section)
    assert text.startswith("Azbest (Baza Azbestowa): znaleziono") and basis == "computed"
    assert "nie dowodzi braku azbestu" in _nuisances_limitations(section)[0]


def test_report_without_the_section_is_explicit_unknown() -> None:
    finding, basis = _nuisances_finding(None)
    assert "nie ustalono" in finding and basis is None
    context = _nuisances_context(None)
    assert context["status"] == "unknown" and context["asbestos_listed"] == [] and context["asbestos_total"] == 0
    assert "(nie ustalono (zapis sprzed sekcji))" in _nuisances_limitations(None)[0] or "zapis sprzed sekcji" in _nuisances_limitations(None)[0]


def test_report_no_match_says_it_does_not_prove_absence() -> None:
    section = _section("gmina_far_384")
    finding, basis = _nuisances_finding(section)
    assert "nie dowodzi braku azbestu" in finding and basis is None
    assert _nuisances_context(section)["asbestos_listed"] == []


def test_a_touching_neighbour_never_outranks_a_record_on_the_parcel() -> None:
    touching = feature(box(20, 0, 30, 20), fid="a-touch")  # identyfikator wcześniej w porządku alfabetycznym
    on = feature(box(5, 5, 15, 15), fid="z-on")
    assert [c.feature.feature_id for c in measure_asbestos(PARCEL, [touching, on], 100.0, None)] == ["z-on", "a-touch"]
