"""Kontrakt gleb (#321, AU-215): zamrożone odpowiedzi WMS Mapy glebowo-rolniczej GUGiK, statusy rozłączne i wstrzykiwanie awarii.

Dowody klimatu (``contract_required``) są tu sprawdzone razem z katalogiem: źródło ``imgw_climate_normals`` nie może zostać uruchomione.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from shapely import from_wkt

from app.core.data_sources import SourceNotRunnableError, ensure_source_runnable, get_catalog
from app.modules.analysis.application.heritage import probe_points
from app.modules.analysis.application.soils import analyze_soils
from app.modules.analysis.infrastructure.soils_wms import SoilsWmsSource, parse_probe
from app.modules.imports.composition import OgcContractError, OgcTransportError
from app.shared.provenance import Provenance

ROOT = Path(__file__).parent / "fixtures" / "source_contracts"
FIXTURES = ROOT / "soil_agri_wms"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
MAX_POINTS = MANIFEST["max_points"]
EMPTY = b'<?xml version="1.0"?><FeatureInfoResponse xmlns="http://www.esri.com/wms"></FeatureInfoResponse>'
EXTENT_ONLY = (
    b'<?xml version="1.0"?><FeatureInfoResponse xmlns="http://www.esri.com/wms">'
    b'<FIELDS SYS_ID="1" Shape="Polygon" ESRI_OID="1"></FIELDS></FeatureInfoResponse>'
)


@dataclass
class _Http:
    content: bytes
    source: Provenance


class FakeSoils:
    """Podstawia zamrożone odpowiedzi n-tego żądania (kolejność punktów jak w manifeście); ``responses`` i ``errors`` wstrzykują awarie."""

    def __init__(self, case: str | None, *, responses: dict[int, bytes] | None = None, errors: dict[int, Exception] | None = None,
                 default: bytes | None = None) -> None:
        self.dir = FIXTURES / case if case else None
        self.responses = responses or {}
        self.errors = errors or {}
        self.default = default
        self.calls: list[dict[str, str]] = []

    def fetch_resource(self, url: str, *, params: dict[str, str] | None = None, operation: str = "HTTP", **_: object) -> _Http:
        index = len(self.calls)
        self.calls.append(dict(params or {}))
        if index in self.errors:
            raise self.errors[index]
        if index in self.responses:
            content = self.responses[index]
        elif self.default is not None:
            content = self.default
        else:
            assert self.dir is not None
            content = (self.dir / f"point_{index}.xml").read_bytes()
        return _Http(content, Provenance(source_id="geoportal_soil_agri_wms", content_hash="0" * 64))


def _source(fake: FakeSoils) -> SoilsWmsSource:
    return SoilsWmsSource(get_catalog().get("geoportal_soil_agri_wms"), fake)  # type: ignore[arg-type]


def _run(case: str, fake: FakeSoils | None = None):  # type: ignore[no-untyped-def]
    fake = fake or FakeSoils(case)
    return analyze_soils(_source(fake), MANIFEST["cases"][case]["parcel_wkt"], max_points=MAX_POINTS)


def _outside(fake: FakeSoils):  # type: ignore[no-untyped-def]
    wkt = "POLYGON((480000 760000,480030 760000,480030 760030,480000 760030,480000 760000))"
    return analyze_soils(_source(fake), wkt, max_points=MAX_POINTS)


def test_gora_kalwaria_23_8_has_one_contour_in_every_probe_point() -> None:
    outcome = _run("gora_kalwaria_23_8")
    assert outcome.status == "available" and outcome.reason_code is None
    assert outcome.points_total == outcome.points_checked == len(MANIFEST["cases"]["gora_kalwaria_23_8"]["points_epsg2180"])
    assert len(outcome.contours) == 1
    contour = outcome.contours[0]
    assert (contour.complex_code, contour.type_subtype, contour.substrate) == ("6", "Bk", ("ps",))
    assert contour.source_study == "Mgr5000" and contour.currency_date == "01.01.1966"
    assert contour.flooded_area is False and contour.local_id == contour.contour_id
    assert outcome.hits[contour.contour_id] == outcome.points_checked
    assert outcome.provenance is not None and outcome.provenance.request_count == outcome.points_total


def test_contour_id_is_stable_lokalnyid_not_esri_oid() -> None:
    ids = {parse_probe((FIXTURES / "gora_kalwaria_23_8" / f"point_{i}.xml").read_bytes())[0][0].contour_id for i in range(3)}
    assert len(ids) == 1
    assert "-" in next(iter(ids))  # UUID, nie liczba ESRI_OID


@pytest.mark.parametrize("case,code", [("warszawa_plasko", "Tnk"), ("krakow_zakrzowek", "Tz")])
def test_other_corpus_parcels_return_codes_verbatim(case: str, code: str) -> None:
    outcome = _run(case)
    assert outcome.status == "available"
    assert outcome.contours[0].complex_code == code
    assert outcome.contours[0].currency_date is None  # „Null” w usłudze to brak, nie tekst


def test_overlapping_contours_are_listed_distinct_with_point_counts() -> None:
    outcome = _run("zakopane_stok")
    codes = {item.complex_code for item in outcome.contours}
    assert codes == {"Ls", "Tz"}
    ls = next(item for item in outcome.contours if item.complex_code == "Ls")
    tz = next(item for item in outcome.contours if item.complex_code == "Tz")
    assert outcome.hits[ls.contour_id] > outcome.hits[tz.contour_id] >= 1


@pytest.mark.parametrize("case", ["outside_baltic", "outside_czechia"])
def test_point_outside_coverage_is_no_coverage_not_no_soil(case: str) -> None:
    fake = FakeSoils(case, default=EMPTY)
    outcome = _outside(fake)
    assert outcome.status == "no_coverage" and outcome.reason_code == "SOILS_POINTS_OUTSIDE_COVERAGE"
    assert outcome.contours == ()
    assert parse_probe((FIXTURES / case / "point_0.xml").read_bytes()) == ((), False)


def test_point_inside_extent_without_contour_is_no_match() -> None:
    outcome = _outside(FakeSoils(None, default=EXTENT_ONLY))
    assert outcome.status == "no_match" and outcome.reason_code == "SOILS_NO_CONTOUR_UNDER_POINTS"


def test_request_uses_epsg2180_northing_easting_bbox_and_both_layers() -> None:
    fake = FakeSoils("gora_kalwaria_23_8")
    _run("gora_kalwaria_23_8", fake)
    first = fake.calls[0]
    assert first["VERSION"] == "1.3.0" and first["CRS"] == "EPSG:2180" and first["QUERY_LAYERS"] == "0,1"
    min_n, min_e, max_n, max_e = (float(v) for v in first["BBOX"].split(","))
    easting, northing = MANIFEST["cases"]["gora_kalwaria_23_8"]["points_epsg2180"][0]
    assert (min_n + max_n) / 2 == pytest.approx(northing, abs=0.01) and (min_e + max_e) / 2 == pytest.approx(easting, abs=0.01)
    assert max_n - min_n == pytest.approx(20.0) and max_e - min_e == pytest.approx(20.0)
    assert len(fake.calls) == len(probe_points(from_wkt(MANIFEST["cases"]["gora_kalwaria_23_8"]["parcel_wkt"]), MAX_POINTS))


def test_manifest_hashes_match_files() -> None:
    import hashlib

    for case, data in MANIFEST["cases"].items():
        for name, digest in data["sha256"].items():
            assert hashlib.sha256((FIXTURES / case / name).read_bytes()).hexdigest() == digest, (case, name)


# --- wstrzykiwanie awarii: nigdy „brak gleb” ------------------------------------------------------------------------------


def _error(kind: str) -> Exception:
    source = Provenance(source_id="geoportal_soil_agri_wms")
    return OgcTransportError("timeout", source=source) if kind == "timeout" else OgcTransportError("HTTP 500", source=source)


def test_total_outage_is_unavailable_with_reason_and_stops_after_two_failures() -> None:
    fake = FakeSoils("gora_kalwaria_23_8", errors={i: _error("http") for i in range(20)})
    outcome = _run("gora_kalwaria_23_8", fake)
    assert outcome.status == "unavailable" and outcome.reason_code == "SOILS_SERVICE_ERROR" and outcome.contours == ()
    assert len(fake.calls) == 2  # po dwóch kolejnych awariach nie męczymy usługi
    assert outcome.points_checked == 0 and "niepełny" in outcome.warnings[0]


def test_timeout_has_its_own_reason_code() -> None:
    outcome = _run("gora_kalwaria_23_8", FakeSoils("gora_kalwaria_23_8", errors={i: _error("timeout") for i in range(20)}))
    assert outcome.status == "unavailable" and outcome.reason_code == "SOILS_SERVICE_TIMEOUT"


def test_partial_outage_with_contour_is_available_but_flagged_incomplete() -> None:
    outcome = _run("gora_kalwaria_23_8", FakeSoils("gora_kalwaria_23_8", errors={0: _error("http")}))
    assert outcome.status == "available" and outcome.reason_code == "SOILS_PROBE_PARTIAL"
    assert outcome.points_checked == outcome.points_total - 1
    assert any("niepełny" in warning for warning in outcome.warnings)


def test_partial_outage_without_contour_is_unavailable_not_no_match() -> None:
    fake = FakeSoils(None, default=EXTENT_ONLY, errors={0: _error("http")})
    outcome = _outside(fake)
    assert outcome.status == "unavailable"


@pytest.mark.parametrize(
    "body",
    [b"<html>not xml", b"", b'<ServiceExceptionReport><ServiceException>x</ServiceException></ServiceExceptionReport>',
     b'<?xml version="1.0"?><FeatureInfoResponse xmlns="http://www.esri.com/wms"><FIELDS KOMPLEKS="6"></FIELDS></FeatureInfoResponse>'],
)
def test_contract_changes_are_unavailable_contract_mismatch(body: bytes) -> None:
    outcome = _run("gora_kalwaria_23_8", FakeSoils("gora_kalwaria_23_8", default=body))
    assert outcome.status == "unavailable" and outcome.reason_code == "SOILS_CONTRACT_MISMATCH" and outcome.contours == ()


def test_client_contract_error_is_contract_mismatch() -> None:
    error = OgcContractError("zła odpowiedź", source=Provenance(source_id="geoportal_soil_agri_wms"))
    outcome = _run("gora_kalwaria_23_8", FakeSoils("gora_kalwaria_23_8", errors={i: error for i in range(20)}))
    assert outcome.status == "unavailable" and outcome.reason_code == "SOILS_CONTRACT_MISMATCH"


def test_missing_port_unknown_geometry_and_unexpected_error() -> None:
    assert analyze_soils(None, "POINT(1 1)", max_points=9).reason_code == "SOILS_SOURCE_NOT_RUNNABLE"
    fake = FakeSoils("gora_kalwaria_23_8")
    assert analyze_soils(_source(fake), None, max_points=9).status == "unknown"
    assert analyze_soils(_source(fake), "POLYGON EMPTY", max_points=9).status == "unknown"
    assert analyze_soils(_source(fake), "nie-wkt", max_points=9).status == "unknown"


# --- katalog: gleby uruchamialne, klimat nie ------------------------------------------------------------------------------


def test_catalog_soils_confirmed_and_climate_contract_required() -> None:
    soils = get_catalog().get("geoportal_soil_agri_wms")
    assert soils.contract_confirmed and soils.redistribution == "unconfirmed" and soils.last_manual_verification is not None
    assert ensure_source_runnable("geoportal_soil_agri_wms").source_id == "geoportal_soil_agri_wms"
    climate = get_catalog().get("imgw_climate_normals")
    assert climate.status.value == "contract_required" and climate.contract_confirmed is False and climate.production_ready is False
    assert climate.redistribution == "unconfirmed"
    with pytest.raises(SourceNotRunnableError):
        ensure_source_runnable("imgw_climate_normals")


def test_climate_evidence_documents_missing_machine_readable_contract() -> None:
    evidence = json.loads((ROOT / "climate_imgw" / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["machine_readable_normals"] is False and evidence["station_coordinates_in_public_dataset"] is False
    assert evidence["retrieved_on"] == "2026-12-22"
    assert any("stacji synoptycznych" in source.get("intro_excerpt", "") for source in evidence["sources"])
    assert any("umowy" in source["statement"] for source in evidence["sources"])
