"""Przyczyna braku odpowiedzi KIMPZP: która strona zawiodła, komunikat dla użytkownika i brak surowej treści.

Wszystkie odpowiedzi są syntetyczne (``respx``). Żaden przypadek awarii nie może stać się „brakiem planu”.
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import httpx
import pytest
import respx
from shapely.geometry import box

from app.core.settings import settings
from app.modules.planning.infrastructure.kimpzp_feature_info import parse_kimpzp_feature_info
from app.services.mpzp import KIMPZP_MAX_RESPONSE_BYTES, discover_mpzp
from tests.test_failure_injection_analyze import cleanup_rows, make_env  # noqa: F401 - fixtures

SMALL = box(0, 0, 20, 20)
LARGE = box(0, 0, 100, 100)

NATIONAL = "KIMPZP_NATIONAL_SERVICE_ERROR"
MUNICIPAL = "KIMPZP_MUNICIPAL_SERVICE_ERROR"
SERVICE = "KIMPZP_SERVICE_ERROR"

#: Treści, których nie wolno pokazać: surowy komunikat błędu, znaczniki i adresy z parametrami.
FORBIDDEN = ("SUROWY-KOMUNIKAT", "<script", "token=abc", "bbox=", "?service=", "developer.mozilla.org", "haslo")

OMS = "<hr/><?xml version=\"1.0\"?><oms_error><![CDATA[SUROWY-KOMUNIKAT <script>x</script>]]></oms_error>"
SERVICE_EXCEPTION = (
    "<hr/><?xml version=\"1.0\"?><!DOCTYPE ServiceExceptionReport SYSTEM "
    "\"https://login:haslo@gis.gmina.test/geoserver/schemas/wms.dtd?token=abc\">"
    "<ServiceExceptionReport><ServiceException>SUROWY-KOMUNIKAT</ServiceException></ServiceExceptionReport>"
)
SERVER_EXCEPTION = "<hr/><ServerException>SUROWY-KOMUNIKAT</ServerException>"
BARE_EXCEPTION = "<ServiceExceptionReport><ServiceException>SUROWY-KOMUNIKAT</ServiceException></ServiceExceptionReport>"
UNRECOGNIZED = "<html><body><h1>SUROWY-KOMUNIKAT</h1></body></html>"
ACT = (
    "<hr/><html><body><table><tr><th>numer</th><th>symbol</th></tr>"
    "<tr><td>XII/1/20</td><td>MN</td></tr></table></body></html>"
)
NO_RESULT = "<hr/>Testowo: brak wyniku dla wskazanego obszaru"
NO_SERVICE = "<hr/>brak serwisu dla wskazanego obszaru"
WARSAW = "<hr/>m. Warszawa: brak wyniku dla wskazanego obszaru"

Reply = Callable[[httpx.Request], httpx.Response]


def _text(body: str, status: int = 200) -> Reply:
    return lambda request: httpx.Response(status, text=body, request=request)


def _raise(error: type[httpx.TransportError]) -> Reply:
    def reply(request: httpx.Request) -> httpx.Response:
        raise error(f"SUROWY-KOMUNIKAT {request.url}", request=request)

    return reply


# (przypadek, odpowiedź, status, kody powodów, fragmenty komunikatu)
CASES: list[tuple[str, Reply, str, list[str], tuple[str, ...]]] = [
    ("timeout", _raise(httpx.ReadTimeout), "unavailable", [SERVICE, NATIONAL],
     ("Krajowa usługa KIMPZP (GUGiK) nie odpowiedziała", "przekroczony czas", "Ponów analizę", "BIP gminy")),
    ("network", _raise(httpx.ConnectError), "unavailable", [SERVICE, NATIONAL],
     ("Krajowa usługa KIMPZP (GUGiK) nie odpowiedziała", "błąd połączenia")),
    ("http_503", _text("SUROWY-KOMUNIKAT", 503), "unavailable", [SERVICE, NATIONAL], ("błąd HTTP 503",)),
    ("too_large", _text("x" * (KIMPZP_MAX_RESPONSE_BYTES + 1)), "unavailable", [SERVICE, NATIONAL],
     ("przekracza limit rozmiaru",)),
    ("oms_error", _text(OMS), "unavailable", [SERVICE, MUNICIPAL],
     ("usługa gminna za nim zwróciła błąd", "Ponów analizę", "BIP gminy")),
    ("service_exception", _text(SERVICE_EXCEPTION), "unavailable", [SERVICE, MUNICIPAL],
     ("usługa gminna za nim zwróciła błąd", "gis.gmina.test")),
    ("server_exception", _text(SERVER_EXCEPTION), "unavailable", [SERVICE, MUNICIPAL],
     ("usługa gminna za nim zwróciła błąd",)),
    ("bare_exception", _text(BARE_EXCEPTION), "unavailable", [SERVICE], ("nie wynika, czy zawiodła",)),
    ("unrecognized", _text(UNRECOGNIZED), "unknown", ["KIMPZP_UNRECOGNIZED_RESPONSE"],
     ("nierozpoznany format", "BIP gminy")),
    ("empty", _text(""), "unknown", ["KIMPZP_EMPTY_RESPONSE"], ("pustą odpowiedź", "BIP gminy")),
    ("no_coverage", _text(NO_SERVICE), "no_coverage", ["KIMPZP_NO_SERVICE_FOR_AREA"],
     ("brak serwisu dla wskazanego obszaru", "sprawdź MPZP w gminie")),
    ("warsaw", _text(WARSAW), "unknown", ["KIMPZP_NO_RESULT_UNVERIFIED"],
     ("„m. Warszawa”", "nie jest dowód braku planu", "BIP gminy")),
    ("partial_municipal", _text(ACT + SERVICE_EXCEPTION), "available", ["KIMPZP_PARTIAL_SERVICE_ERROR", MUNICIPAL],
     ("lista aktów może być niepełna", "usługa gminna za nim zwróciła błąd", "gis.gmina.test")),
    ("partial_unrecognized", _text(ACT + "<hr/>" + UNRECOGNIZED), "available", ["KIMPZP_UNRECOGNIZED_RESPONSE"],
     ("lista aktów może być niepełna", "nierozpoznany format")),
]
IDS = [case[0] for case in CASES]


def _assert_clean(text: str) -> None:
    for fragment in FORBIDDEN:
        assert fragment not in text, fragment


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "reply", "status", "codes", "fragments"), CASES, ids=IDS)
@respx.mock
async def test_discovery_keeps_the_cause(
    name: str, reply: Reply, status: str, codes: list[str], fragments: tuple[str, ...]
) -> None:
    respx.get(settings.kimpzp_wms_base_url).mock(side_effect=reply)

    result = await discover_mpzp(SMALL)

    assert result.status == status
    assert result.reason_codes == codes
    messages = " ".join([*(issue.message for issue in result.issues), *result.warnings])
    for fragment in fragments:
        assert fragment in messages, fragment
    _assert_clean(messages)
    if status != "no_match":
        assert "Nie znaleziono miejscowego planu" not in messages


@pytest.mark.asyncio
@respx.mock
async def test_failure_of_part_of_the_points_does_not_claim_that_no_point_answered() -> None:
    calls: list[int] = []

    def reply(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ReadTimeout("SUROWY-KOMUNIKAT", request=request)
        return httpx.Response(200, text=NO_RESULT)

    respx.get(settings.kimpzp_wms_base_url).mock(side_effect=reply)

    result = await discover_mpzp(LARGE)

    assert len(calls) > 1
    assert result.status == "unavailable"
    assert result.reason_codes == [SERVICE, NATIONAL]
    message = next(issue.message for issue in result.issues if issue.code == "MPZP_DISCOVERY_UNAVAILABLE")
    assert f"dla 1 z {len(calls)} punktów działki" in message
    assert "żadnego punktu" not in message
    assert not any("Nie znaleziono miejscowego planu" in warning for warning in result.warnings)


@pytest.mark.parametrize(
    "host",
    [
        "schemas.opengis.net",  # standardowy schemat to nie nazwa usługi gminnej
        "www.w3.org",
        "a" * 70 + ".test",  # limit długości
        "zly<b>.test",
        "mapy.geoportal.gov.pl",  # to usługa krajowa, nie gminna
    ],
)
def test_service_name_from_an_untrusted_response_is_filtered(host: str) -> None:
    body = SERVICE_EXCEPTION.replace("login:haslo@gis.gmina.test", host)

    result = parse_kimpzp_feature_info(body)

    assert result.status == "unavailable"
    assert result.failed_services == ()


def test_commune_name_of_an_unverified_no_result_is_kept() -> None:
    result = parse_kimpzp_feature_info(WARSAW)

    assert result.failed_services == ("m. Warszawa",)


@pytest.mark.integration
@pytest.mark.parametrize(
    ("name", "reply", "status", "codes", "fragments"),
    [case for case in CASES if case[0] != "too_large"],
    ids=[name for name in IDS if name != "too_large"],
)
def test_full_analysis_and_report_keep_the_cause(
    name: str,
    reply: Reply,
    status: str,
    codes: list[str],
    fragments: tuple[str, ...],
    make_env,  # noqa: F811
) -> None:
    harness = make_env(source="kimpzp")
    harness.upstream.faults["kimpzp"] = SimpleNamespace(matches=lambda _request: True, apply=reply)  # type: ignore[assignment]

    exchange = harness.post(force_refresh=True)

    assert exchange.status_code == 200, exchange.body
    body = exchange.body
    discovery = body["mpzp_discovery"]
    assert discovery["status"] == status
    assert discovery["reason_codes"] == codes
    channel = next(item for item in body["mpzp_status"]["channels"] if item["channel"] == "kimpzp")
    assert channel["status"] == status
    assert set(codes) <= set(channel["reason_codes"])
    messages = " ".join(item["message"] for item in body["warnings"])
    for fragment in fragments:
        assert fragment in messages, fragment
    assert body["status"] == "partial"
    saved = harness.snapshot(body["analysis_id"])
    assert saved["mpzp_discovery"]["reason_codes"] == codes

    report = harness.report_text(body["analysis_id"], render_pdf=False)

    assert fragments[0].replace(" ", "") in report.replace(" ", "")
    assert "Nieznalezionomiejscowegoplanu" not in report.replace(" ", "")
    _assert_clean(messages)
    for fragment in ("SUROWY-KOMUNIKAT", "token=abc", "haslo@"):
        assert fragment not in report, fragment
