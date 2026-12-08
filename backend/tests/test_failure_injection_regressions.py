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
