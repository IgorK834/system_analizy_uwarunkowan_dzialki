"""#322: wstrzykiwanie awarii — timeout, pusta odpowiedź, wyjątek usługi, zmiana schematu i obcięcie nigdy nie dają „brak ograniczenia”."""

from __future__ import annotations

import pytest

from app.modules.analysis.application.bdot_ports import BdotIndexError, BdotIndexTimeout
from app.modules.analysis.application.special_zones import (
    analyze_cemeteries,
    analyze_cpk,
    analyze_spa,
)
from app.modules.analysis.domain.bdot import BdotReleaseRef, CoverageCheck
from app.modules.imports.composition import OgcContractError, OgcError, OgcLimitError, OgcTransportError
from app.shared.provenance import Provenance
from tests.special_zones_support import case_wkt, cpk_source, raw_layer

PROV = Provenance(source_id="cpk_wfs")

EXCEPTION_REPORT = (
    b"<?xml version='1.0' encoding='UTF-8'?><ows:ExceptionReport xmlns:ows='http://www.opengis.net/ows/1.1' version='2.0.0'>"
    b"<ows:Exception exceptionCode='InvalidParameterValue'><ows:ExceptionText>msWFSGetFeature</ows:ExceptionText></ows:Exception></ows:ExceptionReport>"
)
EMPTY_COLLECTION = (
    b"<?xml version='1.0' encoding='UTF-8'?><wfs:FeatureCollection xmlns:wfs='http://www.opengis.net/wfs/2.0' numberMatched='0' numberReturned='0'/>"
)
CASE = "baranow_zaby_83"


def cpk(overrides: dict[str, object]):  # type: ignore[no-untyped-def]
    source, _ = cpk_source(CASE, overrides)
    return analyze_cpk(source, case_wkt(CASE), radius_m=500.0, candidate_limit=50)


ALL = ("Zakazy_inwestycyjne_sz", "Zakazy_inwestycyjne", "Prawo_wykonywania_badan", "Plany_Rezerwacji_Terenu")


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (OgcTransportError("Przekroczono limit czasu (timeout)", source=PROV), "SPECIAL_ZONES_CPK_SERVICE_TIMEOUT"),
        (OgcTransportError("HTTP 503", source=PROV), "SPECIAL_ZONES_CPK_SERVICE_ERROR"),
        (OgcContractError("zła kolekcja", source=PROV), "SPECIAL_ZONES_CPK_CONTRACT_MISMATCH"),
        (OgcError("inny błąd", source=PROV), "SPECIAL_ZONES_CPK_SERVICE_ERROR"),
        (OgcLimitError("limit bajtów", source=PROV), "SPECIAL_ZONES_CPK_RESPONSE_TRUNCATED"),
    ],
)
def test_all_layers_failing_is_unavailable_never_no_match(error: Exception, reason: str) -> None:
    outcome = cpk({layer: error for layer in ALL})
    assert outcome.status == "unavailable" and outcome.reason_code == reason and outcome.items == ()
    assert len(outcome.layers_failed) == 4 and outcome.summary is None  # brak zestawienia: null, nie zero obszarów


def test_one_failed_layer_keeps_the_others_and_marks_the_result_partial() -> None:
    outcome = cpk({"Plany_Rezerwacji_Terenu": OgcTransportError("timeout", source=PROV)})
    assert outcome.status == "available" and outcome.reason_code == "SPECIAL_ZONES_CPK_PARTIAL"
    assert outcome.layers_failed == (("Plany_Rezerwacji_Terenu", "SPECIAL_ZONES_CPK_SERVICE_TIMEOUT"),)
    assert any(item.feature.kind == "pre_emption" for item in outcome.items)
    assert outcome.warnings and "nie oznacza braku obszaru" in outcome.warnings[0]


def test_no_hit_with_one_failed_layer_is_not_no_match() -> None:
    source, _ = cpk_source("gora_kalwaria_23_8", {"Zakazy_inwestycyjne_sz": OgcTransportError("HTTP 500", source=PROV)})
    outcome = analyze_cpk(source, case_wkt("gora_kalwaria_23_8"), radius_m=500.0, candidate_limit=50)
    assert outcome.status == "unavailable" and outcome.reason_code == "SPECIAL_ZONES_CPK_SERVICE_ERROR"


def test_exception_report_and_schema_changes_are_contract_mismatches() -> None:
    assert cpk({layer: EXCEPTION_REPORT for layer in ALL}).status == "unavailable"
    renamed = raw_layer(CASE, "Zakazy_inwestycyjne_sz").replace(b"ms:Zakazy_inwestycyjne_sz", b"ms:Zmieniona_nazwa")
    changed = cpk({"Zakazy_inwestycyjne_sz": renamed})
    assert ("Zakazy_inwestycyjne_sz", "SPECIAL_ZONES_CPK_CONTRACT_MISMATCH") in changed.layers_failed
    no_geometry = raw_layer(CASE, "Zakazy_inwestycyjne_sz").replace(b"msGeometry", b"inneGeometry")
    assert ("Zakazy_inwestycyjne_sz", "SPECIAL_ZONES_CPK_CONTRACT_MISMATCH") in cpk({"Zakazy_inwestycyjne_sz": no_geometry}).layers_failed
    broken = raw_layer(CASE, "Zakazy_inwestycyjne_sz").replace(b"<gml:posList srsDimension=\"2\">", b"<gml:posList srsDimension=\"2\">1 2 3 ", 1)
    assert cpk({"Zakazy_inwestycyjne_sz": broken}).layers_failed  # nieparzysta liczba współrzędnych


def test_truncated_xml_is_a_failure_not_an_empty_layer() -> None:
    truncated = raw_layer(CASE, "Zakazy_inwestycyjne_sz")[:2000]
    outcome = cpk({"Zakazy_inwestycyjne_sz": truncated})
    assert outcome.layers_failed and outcome.layers_failed[0][0] == "Zakazy_inwestycyjne_sz"


def test_valid_empty_collections_are_a_checked_no_match() -> None:
    outcome = cpk({layer: EMPTY_COLLECTION for layer in ALL})
    assert outcome.status == "no_match" and outcome.reason_code == "SPECIAL_ZONES_NO_FEATURES_IN_RADIUS" and outcome.layers_failed == ()


def test_missing_port_or_geometry_is_not_a_negative_result() -> None:
    assert analyze_cpk(None, case_wkt(CASE), radius_m=500.0, candidate_limit=50).status == "unavailable"
    source, _ = cpk_source(CASE)
    assert analyze_cpk(source, None, radius_m=500.0, candidate_limit=50).status == "unknown"
    assert analyze_cpk(source, "POLYGON EMPTY", radius_m=500.0, candidate_limit=50).status == "unavailable"


def test_unexpected_adapter_error_is_unknown() -> None:
    class Boom:
        source_url = "x"

        def fetch(self, wkt, radius):  # type: ignore[no-untyped-def]
            raise RuntimeError("niespodziewane")

    assert analyze_cpk(Boom(), case_wkt(CASE), radius_m=500.0, candidate_limit=50).status == "unknown"


# --- cmentarze ---------------------------------------------------------------------------------------------------------------

RELEASE = BdotReleaseRef(data_release_id=1, version_label="t", teryt_powiat="0262")


class FakeIndex:
    def __init__(self, *, release=RELEASE, active=True, imported=True, error: Exception | None = None, features=(), covered=True) -> None:  # type: ignore[no-untyped-def]
        self.release, self.active, self.imported, self.error, self.features, self.covered = release, active, imported, error, features, covered

    def releases_for(self, wkt, radius):  # type: ignore[no-untyped-def]
        if self.error and isinstance(self.error, BdotIndexError) and not self.imported:
            raise self.error
        return (self.release,) if self.release else ()

    def has_active_releases(self) -> bool:
        return self.active

    def coverage(self, release, wkt, radius):  # type: ignore[no-untyped-def]
        return CoverageCheck(parcel_covered=True, search_area_covered=self.covered)

    def cemetery_class_imported(self, release) -> bool:  # type: ignore[no-untyped-def]
        return self.imported

    def cemeteries(self, release, wkt, radius, limit):  # type: ignore[no-untyped-def]
        if self.error:
            raise self.error
        return list(self.features)


WKT = "POLYGON((0 0,20 0,20 20,0 20,0 0))"


def test_cemeteries_without_release_or_class_are_no_coverage_not_no_match() -> None:
    none_active = analyze_cemeteries(WKT, FakeIndex(release=None, active=False), radius_m=300.0, candidate_limit=10)
    assert none_active.status == "no_coverage" and none_active.reason_code == "SPECIAL_ZONES_CEMETERIES_NO_BDOT_RELEASE"
    outside = analyze_cemeteries(WKT, FakeIndex(release=None), radius_m=300.0, candidate_limit=10)
    assert outside.status == "no_coverage" and outside.reason_code == "SPECIAL_ZONES_CEMETERIES_OUTSIDE_COVERAGE"
    old = analyze_cemeteries(WKT, FakeIndex(imported=False), radius_m=300.0, candidate_limit=10)
    assert old.status == "no_coverage" and old.reason_code == "SPECIAL_ZONES_CEMETERIES_CLASS_NOT_IMPORTED"
    assert "Nie oznacza to braku cmentarza" in old.warnings[0]


@pytest.mark.parametrize("error", [BdotIndexError("db"), BdotIndexTimeout("timeout")])
def test_cemetery_query_errors_are_unavailable_with_the_reason_code(error: BdotIndexError) -> None:
    outcome = analyze_cemeteries(WKT, FakeIndex(error=error), radius_m=300.0, candidate_limit=10)
    assert outcome.status == "unavailable" and outcome.reason_code == error.reason_code and outcome.items == ()
    assert outcome.summary is None


def test_empty_result_in_covered_area_is_no_match_and_partial_coverage_is_flagged() -> None:
    covered = analyze_cemeteries(WKT, FakeIndex(), radius_m=300.0, candidate_limit=10)
    assert covered.status == "no_match" and covered.reason_code == "SPECIAL_ZONES_NO_FEATURES_IN_RADIUS"
    assert "nie dowodzi braku cmentarza" in covered.warnings[-1]
    partial = analyze_cemeteries(WKT, FakeIndex(covered=False), radius_m=300.0, candidate_limit=10)
    assert partial.status == "no_match" and partial.reason_code == "SPECIAL_ZONES_CEMETERIES_PARTIAL_COVERAGE"
    assert analyze_cemeteries(WKT, None, radius_m=300.0, candidate_limit=10).status == "unavailable"
    assert analyze_cemeteries(None, FakeIndex(), radius_m=300.0, candidate_limit=10).status == "unknown"


# --- uzdrowiska --------------------------------------------------------------------------------------------------------------


def test_spa_without_register_or_commune_is_not_a_negative_result() -> None:
    class Broken:
        def lookup(self, code):  # type: ignore[no-untyped-def]
            raise ValueError("uszkodzony plik")

    assert analyze_spa(None, "121011").status == "unavailable"
    assert analyze_spa(Broken(), "121011").status == "unavailable"
    unknown = analyze_spa(Broken(), None)
    assert unknown.status == "unknown" and unknown.reason_code == "SPECIAL_ZONES_SPA_COMMUNE_UNKNOWN"
