"""Regresje błędów znalezionych przez macierz awarii ``/analyze`` (BK-604, #352).

Każdy test odtwarza wejście, które przed poprawką dawało fałszywy „brak wyniku” albo poprawnie wyglądający, lecz błędny
wynik; pełna ścieżka ``/analyze`` jest pokryta w ``test_failure_injection_analyze.py``.
"""

from __future__ import annotations

import pytest

from app.modules.planning.infrastructure.kimpzp_feature_info import parse_kimpzp_feature_info
from app.services import uldk
from app.services.gml import GmlResponseError, parse_feature_collection
from app.services.kiut_coverage import _parse_html


def test_kimpzp_truncated_table_is_unknown_not_a_plan() -> None:
    result = parse_kimpzp_feature_info("<html><body><table><tr><th>a</th></tr><tr><td>1</td>")
    assert result.status == "unknown"


def test_kimpzp_gateway_error_page_is_not_no_match() -> None:
    result = parse_kimpzp_feature_info("<html><body><h1>502 Bad Gateway</h1></body></html>")
    assert result.status == "unknown"


def test_gml_non_wfs_xml_is_not_proof_of_no_features() -> None:
    page = '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Gateway Timeout</h1></body></html>'
    with pytest.raises(GmlResponseError):
        parse_feature_collection(page)


def test_gml_empty_feature_collection_is_still_valid_empty() -> None:
    empty = (
        '<?xml version="1.0"?><wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'numberMatched="0" numberReturned="0"/>'
    )
    assert parse_feature_collection(empty) == []


def test_uldk_geometry_in_foreign_crs_is_rejected() -> None:
    text = "0\n12|SRID=4326;POLYGON((19 50,19.1 50,19.1 50.1,19 50))|12\n"
    with pytest.raises(uldk.InvalidUldkResponseError):
        uldk._parse_uldk_response(text, "test")


def test_kiut_truncated_html_is_not_a_negative_answer() -> None:
    assert _parse_html("<html><body><table class='featureInfo'><tr><th>x</th></tr><tr><td>1") is None


# --- #387: awaria bazy dla źródeł lokalnych -----------------------------------------------------------------------

_PARCEL_WKT = "POLYGON((637000 486000,637100 486000,637100 486100,637000 486100,637000 486000))"


def _install_bdot(tmp_path):  # type: ignore[no-untyped-def]
    from app.db.session import SessionLocal
    from tests.bdot_support import import_package, purge_bdot

    with SessionLocal() as db:
        purge_bdot(db)
        assert import_package(db, "1465", tmp_path).status == "succeeded"


def _purge_bdot() -> None:
    from app.db.session import SessionLocal
    from tests.bdot_support import purge_bdot

    with SessionLocal() as db:
        purge_bdot(db)


@pytest.mark.integration
def test_release_with_declared_roads_but_empty_partition_is_unavailable_not_no_road(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from shapely import from_wkt
    from sqlalchemy import text

    from app.db.session import SessionLocal
    from app.modules.analysis.composition import analyze_road_context

    parcel = from_wkt(_PARCEL_WKT)
    _install_bdot(tmp_path)
    try:
        with SessionLocal() as db:
            assert analyze_road_context(db, parcel).status == "available"
            db.execute(text("DELETE FROM bdot_roads"))
            db.commit()
            outcome = analyze_road_context(db, parcel)
        assert outcome.status == "unavailable" and outcome.reason_code == "EMPTY_PARTITION"
    finally:
        _purge_bdot()


@pytest.mark.integration
def test_release_with_declared_buildings_but_empty_partition_is_unavailable_not_no_buildings(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from shapely import from_wkt
    from sqlalchemy import text

    from app.db.session import SessionLocal
    from app.modules.analysis.composition import analyze_building_context

    parcel = from_wkt(_PARCEL_WKT)
    _install_bdot(tmp_path)
    try:
        with SessionLocal() as db:
            assert analyze_building_context(db, parcel).status == "available"
            db.execute(text("DELETE FROM bdot_buildings"))
            db.commit()
            outcome = analyze_building_context(db, parcel)
        assert outcome.status == "unavailable" and outcome.reason_code == "EMPTY_PARTITION"
    finally:
        _purge_bdot()


@pytest.mark.integration
def test_accessibility_with_active_release_but_no_road_rows_is_unavailable_not_no_network(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import text

    from app.db.session import SessionLocal
    from app.modules.analysis.infrastructure.accessibility_bdot import ProviderUnavailable, load_bdot_accessibility

    _install_bdot(tmp_path)
    try:
        assert load_bdot_accessibility(SessionLocal, (637050.0, 486050.0)) is not None
        with SessionLocal() as db:
            db.execute(text("DELETE FROM bdot_roads"))
            db.execute(text("DELETE FROM bdot_network_features"))
            db.commit()
        with pytest.raises(ProviderUnavailable):
            load_bdot_accessibility(SessionLocal, (637050.0, 486050.0))
    finally:
        _purge_bdot()
