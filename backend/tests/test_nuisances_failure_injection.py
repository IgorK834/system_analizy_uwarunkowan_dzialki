"""#319: wstrzykiwanie awarii — timeout, pusta odpowiedź, wyjątek usługi, zmiana schematu i obcięcie nigdy nie dają „brak azbestu”."""

from __future__ import annotations

import pytest

from app.modules.analysis.application.nuisances import NuisancesServiceError, analyze_asbestos
from app.modules.imports.composition import OgcContractError, OgcError, OgcLimitError, OgcTransportError
from tests.nuisances_support import PROV, LAYERS, asbestos_source, case_wkt, raw

EXCEPTION_REPORT = (
    b"<?xml version='1.0' encoding='UTF-8'?><ows:ExceptionReport xmlns:ows='http://www.opengis.net/ows/1.1' version='2.0.0'>"
    b"<ows:Exception exceptionCode='InvalidParameterValue'><ows:ExceptionText>x</ows:ExceptionText></ows:Exception></ows:ExceptionReport>"
)
CASE = "bytom_1439"


def run(overrides: dict[str, object], case: str = CASE, commune: str | None = "240406"):  # type: ignore[no-untyped-def]
    source, _ = asbestos_source(case, overrides)
    return analyze_asbestos(source, case_wkt(case), commune, None, radius_m=100.0, candidate_limit=50)


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (OgcTransportError("Przekroczono limit czasu (timeout)", source=PROV), "NUISANCES_ASBESTOS_SERVICE_TIMEOUT"),
        (OgcTransportError("HTTP 503", source=PROV), "NUISANCES_ASBESTOS_SERVICE_ERROR"),
        (OgcContractError("zła kolekcja", source=PROV), "NUISANCES_ASBESTOS_CONTRACT_MISMATCH"),
        (OgcError("inny błąd", source=PROV), "NUISANCES_ASBESTOS_SERVICE_ERROR"),
        (OgcLimitError("limit bajtów", source=PROV), "NUISANCES_ASBESTOS_RESPONSE_TRUNCATED"),
    ],
)
def test_all_layers_failing_is_unavailable_never_no_match(error: Exception, reason: str) -> None:
    outcome = run({layer: error for layer in LAYERS}, case="gmina_far_384", commune="240406")
    assert outcome.status == "unavailable" and outcome.reason_code == reason and outcome.items == ()
    assert outcome.summary is None and len(outcome.layers_failed) == 2


def test_one_failed_layer_keeps_the_other_and_marks_the_result_partial() -> None:
    outcome = run({"budynki_z_azbestem": OgcTransportError("timeout", source=PROV)})
    assert outcome.status == "available" and outcome.reason_code == "NUISANCES_ASBESTOS_PARTIAL"
    assert outcome.layers_failed == (("budynki_z_azbestem", "NUISANCES_ASBESTOS_SERVICE_TIMEOUT"),)
    assert outcome.items and any("nie oznacza braku azbestu" in w for w in outcome.warnings)


def test_no_hit_with_one_failed_layer_is_not_no_match() -> None:
    outcome = run({"wyroby_dzialki": OgcTransportError("HTTP 500", source=PROV)}, case="gmina_far_384")
    assert outcome.status == "unavailable" and outcome.reason_code == "NUISANCES_ASBESTOS_SERVICE_ERROR"


def test_exception_report_and_schema_changes_are_contract_mismatches() -> None:
    assert run({layer: EXCEPTION_REPORT for layer in LAYERS}).status == "unavailable"
    renamed = raw(CASE, "wyroby_dzialki").replace(b"Q1:wyroby_dzialki ", b"Q1:zmieniona ")
    assert ("wyroby_dzialki", "NUISANCES_ASBESTOS_CONTRACT_MISMATCH") in run({"wyroby_dzialki": renamed}).layers_failed
    no_geometry = raw(CASE, "wyroby_dzialki").replace(b"geom_dzialki", b"inna_geometria")
    assert ("wyroby_dzialki", "NUISANCES_ASBESTOS_CONTRACT_MISMATCH") in run({"wyroby_dzialki": no_geometry}).layers_failed
    odd = raw(CASE, "wyroby_dzialki").replace(b"<gml:posList>", b"<gml:posList>1 2 3 ", 1)
    assert run({"wyroby_dzialki": odd}).layers_failed  # nieparzysta liczba współrzędnych


def test_truncated_xml_and_non_xml_are_failures_not_empty_layers() -> None:
    for payload in (raw(CASE, "wyroby_dzialki")[:1500], b"<html>Bad Gateway</html>", b""):
        outcome = run({"wyroby_dzialki": payload, "budynki_z_azbestem": payload}, case="gmina_far_384")
        assert outcome.status == "unavailable" and outcome.items == (), payload[:20]


def test_commune_lookup_failure_is_unknown_not_no_match() -> None:
    outcome = run({"commune": OgcTransportError("HTTP 502", source=PROV)}, case="gmina_far_384")
    assert outcome.status == "unknown" and outcome.reason_code == "NUISANCES_ASBESTOS_COVERAGE_UNCHECKED"
    assert any("nie oznacza braku azbestu" in w for w in outcome.warnings)
    missing = raw("gmina_far_384", "commune").replace(b'numberMatched="1413"', b"")
    assert run({"commune": missing}, case="gmina_far_384").status == "unknown"


def test_a_failure_with_items_in_the_other_layer_still_reports_the_items() -> None:
    outcome = run({"budynki_z_azbestem": EXCEPTION_REPORT})
    assert outcome.status == "available" and outcome.items


def test_missing_port_unexpected_error_and_empty_geometry() -> None:
    assert analyze_asbestos(None, case_wkt(CASE), "240406", None, radius_m=100.0, candidate_limit=5).status == "unavailable"
    source, _ = asbestos_source(CASE)
    assert analyze_asbestos(source, None, "240406", None, radius_m=100.0, candidate_limit=5).status == "unknown"
    assert analyze_asbestos(source, "POLYGON EMPTY", "240406", None, radius_m=100.0, candidate_limit=5).status == "unavailable"

    class Boom:
        source_url = "x"

        def fetch(self, *a, **k):  # type: ignore[no-untyped-def]
            raise RuntimeError("boom")

    out = analyze_asbestos(Boom(), case_wkt(CASE), "240406", None, radius_m=100.0, candidate_limit=5)  # type: ignore[arg-type]
    assert out.status == "unknown" and out.reason_code == "UNEXPECTED_ERROR"

    class Err:
        source_url = "x"

        def fetch(self, *a, **k):  # type: ignore[no-untyped-def]
            raise NuisancesServiceError("NUISANCES_ASBESTOS_SERVICE_ERROR")

    assert analyze_asbestos(Err(), case_wkt(CASE), "240406", None, radius_m=100.0, candidate_limit=5).status == "unavailable"  # type: ignore[arg-type]
