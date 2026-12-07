"""Strażnik schematu RU/APP (MP-15): porównanie z zamrożonymi kopiami, offline.

Zamrożone fixtures nie są modyfikowane; zmienione kopie powstają w ``tmp_path`` i są serwowane przez
``httpx.MockTransport`` przez prawdziwy ``OgcClient`` (allowlista, limity), bez sieci.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Callable

import httpx
import pytest

from app.modules.imports.infrastructure.ogc_client import OgcClient, OgcClientConfig
from scripts import check_ru_schema_drift as drift

FIXTURES = Path(__file__).parent / "fixtures"
MPZP_CAPS = FIXTURES / "source_contracts/mpzp/ru_mpzp_getcapabilities.xml"
MPZP_DESCRIBE = FIXTURES / "source_contracts/mpzp/ru_mpzp_describe.xml"
POG_CAPS = FIXTURES / "ru/wfs_pog_capabilities_2_0_0.xml"
POG_DESCRIBE = FIXTURES / "ru/wfs_pog_describe_feature_type_3_0.xsd"
SCHEMA = FIXTURES / "ru/planowaniePrzestrzenne_3_0.xsd"
SCHEMA_URL = "https://www.gov.pl/static/zagospodarowanieprzestrzenne/schemas/app/3.0/planowaniePrzestrzenne_3_0.xsd"
NAMESPACE = "https://www.gov.pl/static/zagospodarowanieprzestrzenne/schemas/app/3.0"


class Served:
    """Zawartość, którą wystawia atrapa serwera; pola można podmienić w teście."""

    def __init__(self, tmp_path: Path) -> None:
        self.dir = tmp_path
        self.files = {
            "mpzp_caps": MPZP_CAPS.read_bytes(),
            "mpzp_describe": MPZP_DESCRIBE.read_bytes(),
            "pog_caps": POG_CAPS.read_bytes(),
            "pog_describe": POG_DESCRIBE.read_bytes(),
            "schema": SCHEMA.read_bytes(),
        }
        self.status: dict[str, int] = {}
        self.requests: list[str] = []

    def modify(self, key: str, transform: Callable[[str], str]) -> None:
        original = self.files[key].decode("utf-8")
        changed = transform(original)
        assert changed != original, "modyfikacja nie zmieniła treści"
        path = self.dir / f"{key}.modified"
        path.write_text(changed, encoding="utf-8")
        self.files[key] = path.read_bytes()

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        url = request.url
        if str(url).startswith(SCHEMA_URL):
            key = "schema"
        else:
            service = "mpzp" if "/app-mpzp/" in url.path else "pog"
            kind = "caps" if url.params.get("request") == "GetCapabilities" else "describe"
            key = f"{service}_{kind}"
        status = self.status.get(key, 200)
        if status != 200:
            return httpx.Response(status, content=b"blad")
        return httpx.Response(200, content=self.files[key], headers={"content-type": "text/xml"})

    def client(self) -> OgcClient:
        return OgcClient(
            source_id="test",
            config=OgcClientConfig(allowed_hosts=drift.ALLOWED_HOSTS, retries=0, backoff_seconds=0),
            client=httpx.Client(transport=httpx.MockTransport(self.handler), follow_redirects=False),
            resolver=lambda _host: ["1.1.1.1"],
            sleep=lambda _s: None,
        )


@pytest.fixture(autouse=True)
def _enabled_drift_logger() -> None:
    """Testy migracji (``alembic`` w procesie) wyłączają loggery spoza ``app.*``; ten logger musi działać w każdej kolejności."""
    drift.LOGGER.disabled = False


@pytest.fixture(scope="module")
def baseline() -> dict:
    return drift.load_baselines(FIXTURES)


@pytest.fixture()
def served(tmp_path: Path) -> Served:
    return Served(tmp_path)


def run(served: Served, baseline: dict, *, pog: bool = False) -> dict:
    with served.client() as client:
        return drift.run_check(client, baseline, include_pog=pog)


def codes(report: dict) -> set[str]:
    return {item["code"] for item in report["findings"]}


# --- stan zamrożony -----------------------------------------------------------------------------------------


def test_frozen_baseline_parses_to_known_contract(baseline: dict) -> None:
    caps = baseline["mpzp_capabilities"]
    assert sorted(caps.feature_types) == [
        "AktPlanowaniaPrzestrzennego",
        "DokumentFormalny",
        "RysunekAktuPlanowaniaPrzestrzennego",
    ]
    assert set(caps.feature_types.values()) == {NAMESPACE}
    schema = baseline["schema"]
    assert schema.target_namespace == NAMESPACE
    derived = drift.derived_types(schema)
    assert "StrefaPlanistycznaType" in derived
    assert drift.feature_name("StrefaPlanistycznaType") == "StrefaPlanistyczna"
    # żaden typ pochodny wydzielenia/regulacji nie jest dziś oferowany przez app-mpzp
    assert not ({drift.feature_name(name) for name in derived} & set(caps.feature_types))
    strefa = {e.name: e for e in schema.types["StrefaPlanistycznaType"].elements}
    assert any(element.numeric for element in strefa.values())
    assert baseline["mpzp_describe"].includes == (SCHEMA_URL,)


def test_no_changes_gives_exit_0(served: Served, baseline: dict) -> None:
    report = run(served, baseline, pog=True)
    assert report["findings"] == [] and report["errors"] == []
    assert report["exit_code"] == drift.EXIT_UNCHANGED == 0
    assert report["status"] == "unchanged"
    assert set(report["services"]) == {"app-mpzp", "app-pog", "schema"}
    assert "Brak różnic" in drift.render_text(report)
    json.dumps(report)  # raport jest serializowalny


def test_baseline_fixtures_are_not_modified_by_tests(served: Served) -> None:
    served.modify("mpzp_caps", lambda text: text.replace("DokumentFormalny", "DokumentFormalnyX", 1))
    assert b"DokumentFormalnyX" not in MPZP_CAPS.read_bytes()


# --- capabilities -------------------------------------------------------------------------------------------


def _add_feature_type(name: str) -> Callable[[str], str]:
    block = (
        f'<FeatureType xmlns:app-mpzp="{NAMESPACE}"><Name>app-mpzp:{name}</Name><Title>t</Title>'
        "<DefaultCRS>http://www.opengis.net/def/crs/EPSG/0/2180</DefaultCRS></FeatureType>"
    )
    return lambda text: text.replace("</FeatureTypeList>", block + "</FeatureTypeList>", 1)


def test_new_unrelated_type_is_neutral(served: Served, baseline: dict) -> None:
    served.modify("mpzp_caps", _add_feature_type("PlikZalacznik"))
    report = run(served, baseline)
    assert codes(report) == {"caps.type_added"}
    assert report["exit_code"] == drift.EXIT_NEUTRAL


def test_new_zone_type_in_mpzp_service_is_significant(served: Served, baseline: dict) -> None:
    served.modify("mpzp_caps", _add_feature_type("StrefaPlanistyczna"))
    report = run(served, baseline)
    added = [f for f in report["findings"] if f["code"] == "caps.type_added"]
    assert added and added[0]["severity"] == drift.SEVERITY_MPZP
    assert report["exit_code"] == drift.EXIT_MPZP


def test_new_zone_type_in_pog_service_is_neutral(served: Served, baseline: dict) -> None:
    block = (
        f'<FeatureType xmlns:app-pog="{NAMESPACE}"><Name>app-pog:StrefaTestowa</Name><Title>t</Title>'
        "</FeatureType></FeatureTypeList>"
    )
    served.modify("pog_caps", lambda text: text.replace("</FeatureTypeList>", block, 1))
    # nowy typ POG jest neutralny także wtedy, gdy schemat uznaje go za wydzielenie
    report = run(served, baseline, pog=True)
    assert report["exit_code"] == drift.EXIT_NEUTRAL
    assert {f["scope"] for f in report["findings"]} == {"app-pog"}


def test_namespace_change_in_capabilities_is_significant(served: Served, baseline: dict) -> None:
    served.modify("mpzp_caps", lambda text: text.replace(f'xmlns:app-mpzp="{NAMESPACE}"', f'xmlns:app-mpzp="{NAMESPACE.replace("3.0", "4.0")}"'))
    report = run(served, baseline)
    assert "caps.namespace_changed" in codes(report)
    assert report["exit_code"] == drift.EXIT_MPZP


def test_removed_type_is_significant_for_mpzp(served: Served, baseline: dict) -> None:
    served.modify(
        "mpzp_caps",
        lambda text: text.replace("app-mpzp:RysunekAktuPlanowaniaPrzestrzennego", "app-mpzp:RysunekInny", 1),
    )
    report = run(served, baseline)
    assert {"caps.type_removed", "caps.type_added"} <= codes(report)
    assert report["exit_code"] == drift.EXIT_MPZP


# --- schemat ------------------------------------------------------------------------------------------------


def test_new_numeric_field_in_pog_zone_is_neutral(served: Served, baseline: dict) -> None:
    def add_field(text: str) -> str:
        marker = '<complexType name="StrefaPlanistycznaType">'
        start = text.index(marker)
        sequence = text.index("<sequence>", start) + len("<sequence>")
        return text[:sequence] + '<element name="wskaznikTestowy" type="gml:LengthType"/>' + text[sequence:]

    served.modify("schema", add_field)
    report = run(served, baseline)
    assert codes(report) == {"schema.numeric_element_added"}
    assert report["findings"][0]["subject"] == "StrefaPlanistycznaType.wskaznikTestowy"
    assert report["exit_code"] == drift.EXIT_NEUTRAL


def test_new_field_in_zone_type_offered_by_mpzp_is_significant(served: Served, baseline: dict) -> None:
    def add_field(text: str) -> str:
        marker = '<complexType name="StrefaPlanistycznaType">'
        start = text.index(marker)
        sequence = text.index("<sequence>", start) + len("<sequence>")
        return text[:sequence] + '<element name="wskaznikTestowy" type="decimal"/>' + text[sequence:]

    served.modify("schema", add_field)
    served.modify("mpzp_caps", _add_feature_type("StrefaPlanistyczna"))
    report = run(served, baseline)
    by_code = {f["code"]: f for f in report["findings"]}
    assert by_code["schema.numeric_element_added"]["severity"] == drift.SEVERITY_MPZP
    assert report["exit_code"] == drift.EXIT_MPZP


def test_new_derived_zone_type_in_schema_is_significant(served: Served, baseline: dict) -> None:
    new_type = (
        '<element name="StrefaMpzp" type="app:StrefaMpzpType" substitutionGroup="app:WydzieleniePlanistyczne"/>'
        '<complexType name="StrefaMpzpType"><complexContent><extension base="app:WydzieleniePlanistyczneType">'
        '<sequence><element name="maksWysokosc" type="gml:LengthType"/></sequence>'
        "</extension></complexContent></complexType></schema>"
    )
    served.modify("schema", lambda text: text.replace("</schema>", new_type))
    report = run(served, baseline)
    added = [f for f in report["findings"] if f["code"] == "schema.derived_type_added"]
    assert [f["subject"] for f in added] == ["StrefaMpzpType"]
    assert added[0]["detail"]["numeric_elements"] == ["maksWysokosc"]
    assert report["exit_code"] == drift.EXIT_MPZP
    assert "ISTOTNE DLA MPZP" in drift.render_text(report)


def test_schema_namespace_change_is_significant(served: Served, baseline: dict) -> None:
    served.modify("schema", lambda text: text.replace(f'targetNamespace="{NAMESPACE}"', 'targetNamespace="https://example.invalid/app/4.0"', 1))
    report = run(served, baseline)
    assert "schema.namespace_changed" in codes(report)
    assert report["exit_code"] == drift.EXIT_MPZP


def test_new_field_in_base_type_is_significant(served: Served, baseline: dict) -> None:
    def add_field(text: str) -> str:
        start = text.index('<complexType name="WydzieleniePlanistyczneType"')
        sequence = text.index("<sequence>", start) + len("<sequence>")
        return text[:sequence] + '<element name="powierzchniaMax" type="gml:AreaType"/>' + text[sequence:]

    served.modify("schema", add_field)
    report = run(served, baseline)
    assert report["findings"][0]["severity"] == drift.SEVERITY_MPZP
    assert report["exit_code"] == drift.EXIT_MPZP


# --- błędy pobrania nie są „bez zmian” ----------------------------------------------------------------------


@pytest.mark.parametrize("key", ["mpzp_caps", "mpzp_describe", "schema"])
def test_http_error_gives_exit_3(served: Served, baseline: dict, key: str) -> None:
    served.status[key] = 503
    report = run(served, baseline)
    assert report["exit_code"] == drift.EXIT_FETCH_ERROR == 3
    assert report["status"] == "fetch_error"
    assert report["errors"] and "503" in report["errors"][0]


def test_exception_report_and_garbage_give_exit_3(served: Served, baseline: dict) -> None:
    served.files["mpzp_caps"] = (
        b'<?xml version="1.0"?><ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1">'
        b'<ows:Exception exceptionCode="NoApplicableCode"><ows:ExceptionText>awaria</ows:ExceptionText>'
        b"</ows:Exception></ows:ExceptionReport>"
    )
    assert run(served, baseline)["exit_code"] == 3
    served.files["mpzp_caps"] = b"<html><body>Prace serwisowe</body></html>"
    assert run(served, baseline)["exit_code"] == 3
    served.files["mpzp_caps"] = b"nie xml"
    assert run(served, baseline)["exit_code"] == 3


def test_dtd_in_response_is_rejected(served: Served, baseline: dict) -> None:
    served.files["schema"] = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><schema/>'
    report = run(served, baseline)
    assert report["exit_code"] == 3 and "DTD" in report["errors"][0]


def test_schema_location_outside_allowlist_is_not_fetched(served: Served, baseline: dict) -> None:
    served.modify("mpzp_describe", lambda text: text.replace("https://www.gov.pl/", "https://obcy.example.org/"))
    report = run(served, baseline)
    assert report["exit_code"] == 3
    assert not any("obcy.example.org" in url for url in served.requests)


def test_partial_failure_keeps_findings_but_exit_is_3(served: Served, baseline: dict) -> None:
    served.modify("mpzp_caps", _add_feature_type("PlikZalacznik"))
    served.status["pog_caps"] = 500
    report = run(served, baseline, pog=True)
    assert report["exit_code"] == 3
    assert "caps.type_added" in codes(report)


def test_exit_code_precedence() -> None:
    mpzp = drift.Finding("x", drift.SEVERITY_MPZP, "s", "t", "m")
    neutral = drift.Finding("y", drift.SEVERITY_NEUTRAL, "s", "t", "m")
    assert drift.exit_code_for([], []) == 0
    assert drift.exit_code_for([neutral], []) == 1
    assert drift.exit_code_for([neutral, mpzp], []) == 2
    assert drift.exit_code_for([mpzp], ["awaria"]) == 3


# --- CLI i log operacyjny -----------------------------------------------------------------------------------


def test_main_writes_json_and_returns_exit_code(
    served: Served, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    served.modify("mpzp_caps", _add_feature_type("StrefaPlanistyczna"))
    out = tmp_path / "wynik.json"
    code = drift.main(["--json", str(out), "--baseline-dir", str(FIXTURES)], client_factory=served.client)
    assert code == 2
    report = json.loads(out.read_text("utf-8"))
    assert report["exit_code"] == 2 and report["findings"]
    assert "ISTOTNE DLA MPZP" in capsys.readouterr().out


def test_main_missing_baseline_is_exit_3(tmp_path: Path, served: Served) -> None:
    assert drift.main(["--quiet", "--baseline-dir", str(tmp_path)], client_factory=served.client) == 3


def test_alert_goes_to_operational_log_with_difference(
    served: Served, baseline: dict, caplog: pytest.LogCaptureFixture
) -> None:
    served.modify("mpzp_caps", _add_feature_type("StrefaPlanistyczna"))
    report = run(served, baseline)
    with caplog.at_level(logging.INFO, logger="ru_schema_drift"):
        drift.log_report(report)
    record = caplog.records[-1]
    assert record.levelno == logging.WARNING
    assert "ZMIANA ISTOTNA DLA MPZP" in record.getMessage()
    assert "caps.type_added StrefaPlanistyczna" in record.getMessage()


def test_unchanged_is_logged_as_info(served: Served, baseline: dict, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="ru_schema_drift"):
        drift.log_report(run(served, baseline))
    assert caplog.records[-1].levelno == logging.INFO
