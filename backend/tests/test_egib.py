"""AU-212: nieosobowe dane ewidencyjne (EGiB) — parsery, adapter powiatowego WFS, awarie i brak kontraktu.

Odpowiedzi usług pochodzą z zamrożonych, rzeczywistych zapytań (``tests/fixtures/source_contracts/egib``): w obu
sprawdzonych powiatach atrybuty powierzchni i klasoużytków są puste, więc rzeczywisty wynik to ``unknown`` z kodem
``EGIB_ATTRIBUTES_EMPTY`` — nie „brak użytku”. Rekordy z wartościami są SYNTETYCZNE (wartości wstawione do rzeczywistej
struktury) i służą wyłącznie testom parsera.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.core.data_sources import DataSourceEntry, parse_catalog
from app.modules.analysis import composition
from app.modules.analysis.application.egib import (
    EgibServiceError,
    ParcelRef,
    analyze_egib,
    powiat_code,
)
from app.modules.analysis.domain.egib import (
    ALLOWED_ATTRIBUTES,
    EGIB_SOURCE_ID,
    PERSONAL_DATA_ATTRIBUTES,
    EgibRecord,
    keep_allowed_attributes,
    parse_land_use,
    parse_official_area_sqm,
)
from app.modules.analysis.infrastructure.egib_wfs import PowiatWfsEgibService
from app.modules.imports.infrastructure.ogc_client import OgcClient
from app.services.egib import build_egib_result, egib_from_snapshot, egib_warnings, missing_egib, not_applicable_egib

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "source_contracts" / "egib"
NOW = datetime(2026, 10, 28, 12, 0, tzinfo=timezone.utc)
WARSAW_ID, LEGNICA_ID = "146510_8.0502.1/3", "026201_1.0004.473"
WARSAW_URL, LEGNICA_URL = "https://wms2.um.warszawa.pl/geoserver/wfs/wfs", "https://wms.legnica.eu/iip/ows"


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _entry(*, area_unit: str | None = "m2") -> DataSourceEntry:
    """Katalog testowy: źródło ze POTWIERDZONYM kontraktem dla Warszawy i Legnicy (produkcyjny katalog go nie ma)."""
    units = {"POLE_EWIDENCYJNE": area_unit} if area_unit else {}
    resource = lambda role, url, type_name, crs: {  # noqa: E731
        "role": role, "access_type": "wfs", "url": url, "type_name": type_name, "source_crs": crs, "field_units": units,
    }
    catalog = parse_catalog(
        {
            "schema_version": "1.0",
            "sources": [
                {
                    "source_id": EGIB_SOURCE_ID, "name": "test", "owner": "test", "status": "production",
                    "production_ready": True, "contract_confirmed": True, "access_type": "wfs",
                    "type_names": ["wfs:dzialki"], "source_crs": "EPSG:2180", "target_crs": "EPSG:2180",
                    "capabilities_url": "https://wms2.um.warszawa.pl/geoserver/wfs/wfs?service=WFS&request=GetCapabilities",
                    "protocol_version": "2.0.0", "teryt_scope": ["1465", "0262"], "license": "test", "attribution": "test",
                    "expected_update_interval": "unknown", "sla": "unknown", "last_manual_verification": "2026-10-28",
                    "resources": [
                        resource("parcels_1465", WARSAW_URL, "wfs:dzialki", "EPSG:2178"),
                        resource("parcels_0262", LEGNICA_URL, "ms:dzialki", "EPSG:2176"),
                    ],
                }
            ],
        }
    )
    return catalog.get(EGIB_SOURCE_ID)


class _Responder:
    """Podmienia transport HTTP klienta OGC i zapamiętuje żądania (w tym filtr i listę atrybutów)."""

    def __init__(self, routes: dict[str, httpx.Response | Exception]) -> None:
        self.routes = routes
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        outcome = self.routes[request.url.host]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _client(responder: _Responder) -> OgcClient:
    return OgcClient.for_urls(
        source_id=EGIB_SOURCE_ID,
        urls=[WARSAW_URL, LEGNICA_URL],
        config_overrides={"retries": 0, "backoff_seconds": 0.0},
        client=httpx.Client(transport=httpx.MockTransport(responder), follow_redirects=False),
        resolver=lambda _host: ("93.184.216.34",),
    )


def _xml(content: bytes | str, status: int = 200) -> httpx.Response:
    data = content.encode() if isinstance(content, str) else content
    return httpx.Response(status, content=data, headers={"content-type": "application/xml"})


def _synthetic(area: str = "1199", land_use: str = "R IVa 0.0800; B 0.0399", extra: str = "") -> bytes:
    """Rzeczywista struktura odpowiedzi Legnicy z wstawionymi wartościami atrybutów (SYNTETYCZNE)."""
    text = _fixture("legnica_dzialki_getfeature_empty_attributes.xml").decode()
    text = text.replace("<ms:POLE_EWIDENCYJNE></ms:POLE_EWIDENCYJNE>", f"<ms:POLE_EWIDENCYJNE>{area}</ms:POLE_EWIDENCYJNE>")
    text = text.replace(
        "<ms:KLASOUZYTKI_EGIB></ms:KLASOUZYTKI_EGIB>", f"<ms:KLASOUZYTKI_EGIB>{land_use}</ms:KLASOUZYTKI_EGIB>{extra}"
    )
    return text.encode()


# --- Domena -----------------------------------------------------------------------------------------------------


def test_allow_list_drops_personal_attributes_and_reports_only_their_names() -> None:
    kept, ignored = keep_allowed_attributes(
        {"ID_DZIALKI": "x", "POLE_EWIDENCYJNE": "1", "GRUPA_REJESTROWA": "OSOBY FIZYCZNE", "WLASCICIEL": "Jan Kowalski"}
    )
    assert set(kept) == {"ID_DZIALKI", "POLE_EWIDENCYJNE"}
    assert ignored == ("GRUPA_REJESTROWA", "WLASCICIEL")
    assert not set(ALLOWED_ATTRIBUTES) & set(PERSONAL_DATA_ATTRIBUTES)


@pytest.mark.parametrize(
    ("raw", "unit", "expected"),
    [("1199", "m2", 1199.0), ("0,1199", "ha", 1199.0), ("0.1199", "ha", 1199.0), (" 12 ", "m2", 12.0),
     ("1199", None, None), ("1199", "acre", None), ("", "m2", None), (None, "m2", None), ("12abc", "m2", None),
     ("1 199", "m2", None), ("-5", "m2", None)],
)
def test_official_area_requires_a_number_and_a_confirmed_unit(raw, unit, expected) -> None:
    assert parse_official_area_sqm(raw, unit) == expected


def test_land_use_tokens_are_recognized_only_against_the_dictionary() -> None:
    tokens = parse_land_use("RIVa-0.0800; R IVb 0.01; Ls; dr; PsV; B; Ł III; Xyz 5; ")
    by_raw = {token.raw: token for token in tokens}
    assert (by_raw["RIVa-0.0800"].use_code, by_raw["RIVa-0.0800"].soil_class) == ("R", "IVa")
    assert (by_raw["R IVb 0.01"].use_code, by_raw["R IVb 0.01"].soil_class) == ("R", "IVb")
    assert (by_raw["Ls"].use_code, by_raw["Ls"].soil_class) == ("Ls", None)
    assert by_raw["dr"].use_code == "dr"
    assert (by_raw["PsV"].use_code, by_raw["PsV"].soil_class) == ("Ps", "V")
    assert by_raw["Ł III"].soil_class == "III"
    assert by_raw["Xyz 5"].recognized is False and by_raw["Xyz 5"].soil_class is None
    assert len(tokens) == 8  # pusty człon nie jest tokenem
    assert parse_land_use(None) == [] and parse_land_use("   ") == []


# --- Adapter na zamrożonych odpowiedziach -----------------------------------------------------------------------


def test_real_frozen_responses_have_empty_attributes_and_yield_unknown_not_absence() -> None:
    responder = _Responder(
        {
            "wms2.um.warszawa.pl": _xml(_fixture("warsaw_dzialki_getfeature_empty_attributes.xml")),
            "wms.legnica.eu": _xml(_fixture("legnica_dzialki_getfeature_empty_attributes.xml")),
        }
    )
    service = PowiatWfsEgibService(_entry(), _client(responder))
    outcome = analyze_egib(service, [ParcelRef(WARSAW_ID, 1000.0), ParcelRef(LEGNICA_ID, 500.0)], now=NOW)
    assert outcome.status == "unknown" and outcome.reason_code == "EGIB_ATTRIBUTES_EMPTY"
    assert {item.status for item in outcome.parcels} == {"unknown"}
    assert all(item.record is not None and not item.record.has_information for item in outcome.parcels)
    result = build_egib_result(outcome)
    assert result.status == "unknown" and all(p.official_area_sqm is None and p.land_use == [] for p in result.parcels)
    assert result.source and result.source.source_id == EGIB_SOURCE_ID and result.source.manual_review_required


def test_request_lists_only_allowed_attributes_and_uses_a_namespace_free_filter() -> None:
    responder = _Responder({"wms.legnica.eu": _xml(_fixture("legnica_dzialki_getfeature_empty_attributes.xml"))})
    PowiatWfsEgibService(_entry(), _client(responder)).fetch("0262", LEGNICA_ID)
    params = responder.requests[0].url.params
    assert set(params["PROPERTYNAME"].split(",")) == set(ALLOWED_ATTRIBUTES)
    assert not any(name in params["PROPERTYNAME"] for name in PERSONAL_DATA_ATTRIBUTES)
    assert "GEOMETRY" not in params["PROPERTYNAME"].upper()
    assert params["typeNames"] == "ms:dzialki" and params["srsName"] == "EPSG:2176"
    assert params["sortBy"] == "ID_DZIALKI"  # GeoServer odrzuca startIndex bez sortBy (400)
    assert params["startIndex"] == "0" and params["count"] == "100"
    assert "http://" not in params["FILTER"]  # nginx Legnicy zwraca 403 dla filtra z adresem
    assert LEGNICA_ID in params["FILTER"]


def test_no_record_from_a_service_that_answered_is_no_match() -> None:
    responder = _Responder({"wms.legnica.eu": _xml(_fixture("legnica_dzialki_getfeature_no_match.xml"))})
    outcome = analyze_egib(PowiatWfsEgibService(_entry(), _client(responder)), [ParcelRef("026201_9.9999.1", 1.0)], now=NOW)
    assert outcome.status == "no_match" and outcome.reason_code == "EGIB_PARCEL_NOT_IN_SERVICE"
    result = build_egib_result(outcome)
    assert result.parcels[0].official_area_sqm is None  # nigdy 0


def test_synthetic_values_are_parsed_with_the_catalog_unit_and_compared_with_geometry() -> None:
    responder = _Responder({"wms.legnica.eu": _xml(_synthetic())})
    outcome = analyze_egib(PowiatWfsEgibService(_entry(), _client(responder)), [ParcelRef(LEGNICA_ID, 1201.5)], now=NOW)
    assert outcome.status == "available"
    parcel = build_egib_result(outcome).parcels[0]
    assert parcel.official_area_sqm == 1199.0 and parcel.area_unit == "m2"
    assert parcel.area_difference_sqm == pytest.approx(2.5)
    assert [(t.use_code, t.soil_class) for t in parcel.land_use] == [("R", "IVa"), ("B", None)]
    assert parcel.land_use_raw == "R IVa 0.0800; B 0.0399" and parcel.updated_at_raw == "2026-10-27 21:34:22"


def test_area_without_a_confirmed_unit_is_kept_raw_and_flagged_not_converted() -> None:
    responder = _Responder({"wms.legnica.eu": _xml(_synthetic(area="0,1199"))})
    outcome = analyze_egib(PowiatWfsEgibService(_entry(area_unit=None), _client(responder)), [ParcelRef(LEGNICA_ID, 1.0)], now=NOW)
    result = build_egib_result(outcome)
    parcel = result.parcels[0]
    assert parcel.official_area_sqm is None and parcel.official_area_raw == "0,1199" and parcel.area_difference_sqm is None
    assert any("EGIB_AREA_UNIT_UNKNOWN" in warning for warning in result.warnings)


def test_unrecognized_classification_is_kept_raw_and_flagged() -> None:
    responder = _Responder({"wms.legnica.eu": _xml(_synthetic(land_use="Qq 9"))})
    result = build_egib_result(analyze_egib(PowiatWfsEgibService(_entry(), _client(responder)), [ParcelRef(LEGNICA_ID, 1.0)], now=NOW))
    assert result.parcels[0].land_use[0].recognized is False
    assert any("EGIB_CLASSIFICATION_UNPARSED" in warning for warning in result.warnings)


def test_personal_attributes_returned_by_a_misbehaving_service_never_reach_the_result() -> None:
    extra = "<ms:GRUPA_REJESTROWA>OSOBY FIZYCZNE</ms:GRUPA_REJESTROWA><ms:WLASCICIEL>Jan Kowalski</ms:WLASCICIEL>"
    responder = _Responder({"wms.legnica.eu": _xml(_synthetic(extra=extra))})
    outcome = analyze_egib(PowiatWfsEgibService(_entry(), _client(responder)), [ParcelRef(LEGNICA_ID, 1.0)], now=NOW)
    serialized = build_egib_result(outcome).model_dump_json()
    assert "OSOBY FIZYCZNE" not in serialized and "Kowalski" not in serialized
    assert "GRUPA_REJESTROWA" in serialized  # tylko NAZWA odrzuconego atrybutu, w ostrzeżeniu
    assert outcome.parcels[0].record.ignored_attributes == ("GRUPA_REJESTROWA", "WLASCICIEL")


# --- Awarie: zawsze unavailable/unknown, nigdy „brak ograniczenia” ----------------------------------------------------


@pytest.mark.parametrize(
    ("response", "status", "reason"),
    [
        (httpx.ReadTimeout("limit czasu"), "unavailable", "EGIB_SERVICE_TIMEOUT"),
        (httpx.ConnectError("odmowa"), "unavailable", "EGIB_SERVICE_ERROR"),
        (_xml("<html>Bad Gateway</html>", 502), "unavailable", "EGIB_SERVICE_ERROR"),
        (_xml("<html>403 Forbidden</html>", 403), "unavailable", "EGIB_SERVICE_ERROR"),
        (_xml(b""), "unavailable", "EGIB_CONTRACT_MISMATCH"),
        (_xml("to nie jest XML"), "unavailable", "EGIB_CONTRACT_MISMATCH"),
        (_xml('<?xml version="1.0"?><ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1"><ows:Exception exceptionCode="NoApplicableCode"/></ows:ExceptionReport>'), "unavailable", "EGIB_CONTRACT_MISMATCH"),
    ],
)
def test_failure_injection_never_becomes_no_match_or_available(response, status, reason) -> None:
    responder = _Responder({"wms.legnica.eu": response})
    outcome = analyze_egib(PowiatWfsEgibService(_entry(), _client(responder)), [ParcelRef(LEGNICA_ID, 1.0)], now=NOW)
    assert outcome.status == status and outcome.reason_code == reason, outcome
    result = build_egib_result(outcome)
    assert result.parcels[0].official_area_sqm is None and result.parcels[0].land_use == []
    assert egib_warnings(result)  # awaria usługi jest widocznym ostrzeżeniem


def test_schema_change_record_without_identifier_is_a_contract_mismatch() -> None:
    text = _fixture("legnica_dzialki_getfeature_empty_attributes.xml").decode().replace("ID_DZIALKI", "ID_NOWE")
    outcome = analyze_egib(PowiatWfsEgibService(_entry(), _client(_Responder({"wms.legnica.eu": _xml(text)}))), [ParcelRef(LEGNICA_ID, 1.0)], now=NOW)
    assert (outcome.status, outcome.reason_code) == ("unavailable", "EGIB_CONTRACT_MISMATCH")


def test_two_records_for_one_identifier_are_a_contract_mismatch() -> None:
    text = _fixture("legnica_dzialki_getfeature_empty_attributes.xml").decode()
    member = text[text.index("<wfs:member>"): text.index("</wfs:member>") + len("</wfs:member>")]
    doubled = text.replace(member, member + member.replace("dzialki.500018394", "dzialki.9"))
    outcome = analyze_egib(PowiatWfsEgibService(_entry(), _client(_Responder({"wms.legnica.eu": _xml(doubled)}))), [ParcelRef(LEGNICA_ID, 1.0)], now=NOW)
    assert (outcome.status, outcome.reason_code) == ("unavailable", "EGIB_CONTRACT_MISMATCH")


def test_unexpected_adapter_error_is_unknown() -> None:
    class Broken:
        def covers(self, _p): return True
        def area_unit(self, _p): return None
        def source_url(self, _p): return None
        def fetch(self, _p, _i): raise RuntimeError("niespodziewany błąd")

    outcome = analyze_egib(Broken(), [ParcelRef(LEGNICA_ID, 1.0)], now=NOW)
    assert (outcome.status, outcome.reason_code) == ("unknown", "UNEXPECTED_ERROR")


def test_filter_rejects_unsafe_identifiers_before_any_request() -> None:
    responder = _Responder({"wms.legnica.eu": _xml(b"")})
    with pytest.raises(EgibServiceError) as caught:
        PowiatWfsEgibService(_entry(), _client(responder)).fetch("0262", "x'] OR 1=1 --")
    assert caught.value.reason_code == "EGIB_CONTRACT_MISMATCH" and responder.requests == []


# --- Przypadek użycia: pokrycie i agregacja ----------------------------------------------------------------------


def test_without_a_port_or_for_an_uncovered_powiat_the_status_is_no_coverage() -> None:
    assert powiat_code(WARSAW_ID) == "1465"
    outcome = analyze_egib(None, [ParcelRef(WARSAW_ID, 1.0)], now=NOW)
    assert (outcome.status, outcome.reason_code, outcome.fetched_at) == ("no_coverage", "EGIB_CONTRACT_REQUIRED", None)
    responder = _Responder({})
    other = analyze_egib(PowiatWfsEgibService(_entry(), _client(responder)), [ParcelRef("141801_4.0701.23/8", 1.0)], now=NOW)
    assert other.status == "no_coverage" and responder.requests == []  # powiat bez zasobu: żadnego żądania


def test_section_status_is_the_worst_parcel_status_without_hiding_data() -> None:
    responder = _Responder({"wms.legnica.eu": _xml(_synthetic()), "wms2.um.warszawa.pl": httpx.ReadTimeout("limit czasu")})
    outcome = analyze_egib(
        PowiatWfsEgibService(_entry(), _client(responder)),
        [ParcelRef(LEGNICA_ID, 1.0), ParcelRef(WARSAW_ID, 1.0)],
        now=NOW,
    )
    assert outcome.status == "unavailable"
    assert [p.status for p in outcome.parcels] == ["available", "unavailable"]
    result = build_egib_result(outcome)
    assert result.parcels[0].official_area_sqm == 1199.0 and result.parcels[1].official_area_sqm is None
    assert not analyze_egib(None, [], now=NOW).parcels


# --- Kompozycja: katalog jest jedynym przełącznikiem -------------------------------------------------------------


def test_production_catalog_has_no_confirmed_contract_so_no_request_is_made() -> None:
    def boom(**_kwargs):
        raise AssertionError("zapytanie do usługi powiatu bez potwierdzonego kontraktu")

    original = composition.build_ogc_client
    composition.build_ogc_client = boom
    try:
        outcome = composition.analyze_egib_section([ParcelRef(WARSAW_ID, 1.0), ParcelRef(LEGNICA_ID, 1.0)])
    finally:
        composition.build_ogc_client = original
    assert (outcome.status, outcome.reason_code) == ("no_coverage", "EGIB_CONTRACT_REQUIRED")


def test_confirmed_catalog_routes_through_the_adapter_and_closes_its_client() -> None:
    responder = _Responder({"wms.legnica.eu": _xml(_synthetic())})
    catalog = parse_catalog({"schema_version": "1.0", "sources": [_entry().model_dump(mode="json")]})
    outcome = composition.analyze_egib_section([ParcelRef(LEGNICA_ID, 1.0)], catalog=catalog, client=_client(responder))
    assert outcome.status == "available" and len(responder.requests) == 1


def test_adapter_construction_failure_is_unknown() -> None:
    catalog = parse_catalog({"schema_version": "1.0", "sources": [_entry().model_dump(mode="json")]})

    def broken(**_kwargs):
        raise ValueError("konfiguracja")

    original = composition.build_ogc_client
    composition.build_ogc_client = broken
    try:
        outcome = composition.analyze_egib_section([ParcelRef(LEGNICA_ID, 1.0)], catalog=catalog)
    finally:
        composition.build_ogc_client = original
    assert (outcome.status, outcome.reason_code) == ("unknown", "UNEXPECTED_ERROR")


# --- Kontrakt wyniku i odczyt historyczny ------------------------------------------------------------------------


def test_snapshot_without_the_section_reads_as_unknown_never_as_absence() -> None:
    result = egib_from_snapshot(None)
    assert (result.status, result.reason_code, result.parcels) == ("unknown", "SECTION_NOT_RECORDED", [])
    broken = egib_from_snapshot({"status": "available"})
    assert (broken.status, broken.reason_code) == ("unavailable", "SNAPSHOT_SCHEMA_INVALID")
    roundtrip = egib_from_snapshot(build_egib_result(analyze_egib(None, [ParcelRef(WARSAW_ID, 1.0)], now=NOW)).model_dump(mode="json"))
    assert roundtrip.status == "no_coverage"


def test_polygon_section_is_reported_as_not_applicable_in_the_report_not_as_a_missing_contract() -> None:
    from app.services.report import _egib_context, _egib_finding

    result = not_applicable_egib()
    assert _egib_context(result)["status"] == "nie dotyczy"
    assert _egib_finding(result)[0] == "Dane ewidencyjne (EGiB): nie dotyczy"
    contract = build_egib_result(analyze_egib(None, [ParcelRef(WARSAW_ID, 1.0)], now=NOW))
    assert _egib_context(contract)["status"] == "brak pokrycia"
    assert "brak potwierdzonego kontraktu" in _egib_context(contract)["reason"]
    assert _egib_finding(None)[0].endswith("zapis sprzed tej sekcji — nie ustalono")


def test_polygon_is_not_a_parcel() -> None:
    result = not_applicable_egib()
    assert (result.status, result.reason_code) == ("no_coverage", "EGIB_POLYGON_NOT_A_PARCEL")
    assert egib_warnings(result) == []  # stały stan sekcji, nie awaria
    assert missing_egib("unavailable", "UNEXPECTED_ERROR").source is not None


def test_result_contract_rejects_values_without_available_status() -> None:
    from pydantic import ValidationError

    from app.schemas.egib import EgibParcelRecord, EgibResult

    with pytest.raises(ValidationError):
        EgibParcelRecord(parcel_identifier="x", status="unknown", reason_code="EGIB_ATTRIBUTES_EMPTY", official_area_sqm=0.0)
    with pytest.raises(ValidationError):
        EgibParcelRecord(parcel_identifier="x", status="unavailable")
    with pytest.raises(ValidationError):
        EgibResult(status="available", reason_code=None, parcels=[], source=None)
    assert EgibRecord("x", None, None, None).has_information is False
