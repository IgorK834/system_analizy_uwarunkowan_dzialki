"""Symbole stref z usług planów miasta (ADR-076). Geometrie, numery i symbole są wymyślone; nazwy pól jak w usługach."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from pyproj import Transformer
from shapely.geometry import box
from shapely.ops import transform

from app.core.data_sources import get_catalog
from app.core.settings import settings
from app.db.session import SessionLocal
from app.modules.imports.infrastructure.ogc_client import OgcClient, OgcClientConfig
from app.modules.planning.composition import municipal_zone_symbols_source
from app.modules.planning.domain.municipal_zone_symbols import (
    ServicePlan,
    ServiceZone,
    ZoneSymbolsResponse,
    evaluate_zone_symbols,
)
from app.modules.planning.infrastructure.municipal_zone_symbols import MunicipalWfsZoneSymbols
from app.schemas.analyze import ParcelIdAnalyzeRequest
from app.services import mpzp_acts as service
from app.services.analysis_orchestrator import run_analysis
from app.services.batch_export import SUMMARY_COLUMNS, _summary_row
from app.services.municipal_zone_symbols import apply_municipal_zone_symbols
from app.services.mpzp_document_candidate import select_document_candidate
from app.models.analysis import Analysis
from app.modules.analysis.application.batch import BatchItemView
from app.services.persistence import build_analyze_response_from_analysis
from app.services.report import _build_report_context, _render_report_html
from tests.test_mpzp_acts_service import AS_OF, _discovery, _kimpzp_act

PARCEL = box(500000, 200000, 500100, 200100)
ACT = "XII/100/20"


def _response(*zones: tuple[str, str, float, float], number: str | None = ACT, other: str = "IX/9/09") -> ZoneSymbolsResponse:
    """Wydzielenia jako pasy działki: (symbol, klucz planu, od %, do %). Plan „1” ma ``number``, plan „2” — ``other``."""
    return ZoneSymbolsResponse(
        zones=tuple(ServiceZone(s, key, box(500000 + a, 200000, 500000 + b, 200100)) for s, key, a, b in zones),
        plans=(ServicePlan("1", number), ServicePlan("2", other)),
    )


def _evaluate(response: ZoneSymbolsResponse, *, determined: bool = True, act: str | None = ACT):
    return evaluate_zone_symbols(PARCEL, response, act_determined=determined, act_number=act)


def test_all_symbols_of_the_matching_plan_are_listed_with_shares_and_boundary_contact_is_not_read() -> None:
    result = _evaluate(_response(("1MW", "1", 0, 70), ("2KD", "1", 70, 99.7), ("3ZP", "1", 99.7, 100)))
    assert result.status == "matched" and result.readable_symbols == ("1MW", "2KD")
    assert [(item.symbol, item.share_pct, item.boundary_contact) for item in result.symbols] == [
        ("1MW", 70.0, False), ("2KD", 29.7, False), ("3ZP", 0.3, True),
    ]


@pytest.mark.parametrize(
    ("response", "kwargs", "status"),
    [
        (_response(("1MW", "1", 0, 100), number="XII/101/20"), {}, "plan_mismatch"),
        (_response(("1MW", "1", 0, 100), number=None), {}, "plan_id_missing"),
        (_response(("1MW", "1", 0, 100)), {"determined": False}, "act_not_determined"),
        (_response(("1MW", "1", 0, 60), ("9U", "2", 60, 100)), {}, "several_plans"),
        (ZoneSymbolsResponse(), {}, "no_data"),
        (ZoneSymbolsResponse(error_code="MPZP_MUNICIPAL_SERVICE_TIMEOUT"), {}, "unavailable"),
    ],
)
def test_nothing_is_readable_without_a_confirmed_plan(response: ZoneSymbolsResponse, kwargs: dict, status: str) -> None:
    result = _evaluate(response, **kwargs)
    assert result.status == status and result.readable_symbols == ()


def _gml(members: str, version: str) -> bytes:
    tag = "gml:featureMember" if version == "1.1.0" else "wfs:member"
    body = "".join(f"<{tag}>{item}</{tag}>" for item in members.split("|"))
    return (
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs" xmlns:gml="http://www.opengis.net/gml" '
        f'xmlns:s="urn:s">{body}</wfs:FeatureCollection>'
    ).encode()


def _polygon(x0: float, x1: float) -> str:
    """Pas działki w EPSG:2177 w kolejności osi usługi (północ, wschód)."""
    to_service = Transformer.from_crs(2180, 2177, always_xy=True)
    shape = transform(to_service.transform, box(x0, 200000, x1, 200100))
    pos = " ".join(f"{y} {x}" for x, y in shape.exterior.coords)
    return (
        "<s:SHAPE><gml:MultiSurface><gml:surfaceMember><gml:Polygon><gml:exterior><gml:LinearRing>"
        f"<gml:posList>{pos}</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></gml:surfaceMember>"
        "</gml:MultiSurface></s:SHAPE>"
    )


def _adapter(city: str, handler) -> MunicipalWfsZoneSymbols:  # type: ignore[no-untyped-def]
    entry = get_catalog().get(f"mpzp_symbols_{city}")

    def factory() -> OgcClient:
        host = entry.resources[0].url.split("/")[2]
        return OgcClient(
            source_id=entry.source_id,
            config=OgcClientConfig(allowed_hosts=frozenset({host}), retries=0),
            client=httpx.Client(transport=httpx.MockTransport(handler)),
            resolver=lambda _host: ["8.8.8.8"],
        )

    return MunicipalWfsZoneSymbols(entry, factory)


@pytest.mark.parametrize(
    ("city", "version", "zone", "plan"),
    [
        (
            "wroclaw", "1.1.0",
            "<s:nr_planu>901</s:nr_planu><s:symbol_terenu>1MW</s:symbol_terenu>",
            f"<s:nr_planu>901</s:nr_planu><s:uchwalenie_uchwala>{ACT}</s:uchwalenie_uchwala>",
        ),
        (
            "poznan", "2.0.0",
            "<s:MPZP_SYM>Zz</s:MPZP_SYM><s:symb_t_o>1MW</s:symb_t_o>",
            "<s:lokalnyId>P_Zz</s:lokalnyId><s:wersjaId>20200301T000000</s:wersjaId>"
            f"<s:tytul>Uchwała Nr {ACT} Rady Miasta z dnia 1 marca 2020 r.</s:tytul>",
        ),
    ],
)
def test_wfs_adapter_joins_zones_with_the_plan_number(city: str, version: str, zone: str, plan: str) -> None:
    requests: list[httpx.QueryParams] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.params)
        attributes = zone if len(requests) == 1 else plan
        return httpx.Response(
            200, headers={"content-type": "text/xml"},
            content=_gml(f"<s:o>{attributes}{_polygon(500000, 500100)}</s:o>", version),
        )

    response = _adapter(city, handler).fetch(PARCEL)
    result = _evaluate(response)
    assert response.error_code is None and result.status == "matched" and result.readable_symbols == ("1MW",)
    assert result.symbols[0].share_pct == pytest.approx(100.0, abs=0.1)
    assert [item["version"] for item in requests] == [version, version]
    if city == "poznan":
        assert result.version_date == date(2020, 3, 1)


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(500),
        httpx.Response(302, headers={"location": "https://example.com/wfs"}),
        httpx.Response(200, content=b'<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1"/>'),
        httpx.Response(200, content=b"<html>blad</html>"),
    ],
)
def test_service_failure_is_an_error_and_never_an_empty_answer(reply: httpx.Response) -> None:
    response = _adapter("wroclaw", lambda _request: reply).fetch(PARCEL)
    assert response.error_code is not None and response.zones == ()


def test_source_exists_only_for_the_two_cities(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "municipal_zone_symbols_enabled", True)
    assert municipal_zone_symbols_source("026401_1.0001.1") is not None
    assert municipal_zone_symbols_source("3064011") is not None
    assert municipal_zone_symbols_source("146101") is None
    monkeypatch.setattr(settings, "municipal_zone_symbols_enabled", False)
    assert municipal_zone_symbols_source("3064011") is None


class _FakeSource:
    source_url = "https://gis1.um.wroc.pl/wfs"

    def __init__(self, response: ZoneSymbolsResponse) -> None:
        self.entry = get_catalog().get("mpzp_symbols_wroclaw")
        self.response = response


def _resolution(*symbols: str) -> service.MpzpActsResolution:
    act = _kimpzp_act(ACT, zone_symbols=symbols)
    return service.resolve_mpzp_acts(_discovery([act]), service.RuChannelResult(queried=False), as_of=AS_OF)


def test_matching_symbol_completes_the_candidate_and_does_not_override_kimpzp() -> None:
    fetched = (_FakeSource(_response(("1MW", "1", 0, 100))), _response(("1MW", "1", 0, 100)))
    read = apply_municipal_zone_symbols(PARCEL, fetched, _resolution())
    candidate = select_document_candidate(read.resolution)
    assert candidate.ready and candidate.symbols == ("1MW",) and candidate.symbols_channel == "municipal_wfs"
    assert read.section.symbols[0].used_for_reading and "MPU" not in read.section.notice
    assert "Urząd Miejski Wrocławia" in read.section.notice and read.warning.severity == "info"

    kept = apply_municipal_zone_symbols(PARCEL, fetched, _resolution("7U"))
    assert select_document_candidate(kept.resolution).symbols == ("7U",)
    assert not kept.section.symbols[0].used_for_reading

    partial = _response(("1MW", "1", 0, 40))
    message = apply_municipal_zone_symbols(PARCEL, (_FakeSource(partial), partial), _resolution()).section.message
    assert "obejmują 40,00% działki" in message


# --- orkiestrator ----------------------------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("outage", [False, True])
async def test_analysis_reads_the_city_symbol_and_an_outage_keeps_the_manual_path(outage: bool) -> None:
    from tests.test_analysis_orchestrator import (
        _PREFIX,
        _cleanup,
        _empty_context,
        _lookup,
        _raster_discovery,
        _unknown_pog_discovery,
    )

    identifier = f"{_PREFIX}CITY_{int(outage)}"
    ru = service.RuChannelResult(queried=False)
    discovery = replace(_raster_discovery(), candidate_zone_symbols=[])
    discovery.acts.append(_kimpzp_act(ACT, text_url="https://bip.example.test/uchwala.pdf"))
    answer = ZoneSymbolsResponse(error_code="MPZP_MUNICIPAL_SERVICE_ERROR") if outage else _response(("1MW", "1", 0, 100))
    parse = AsyncMock(return_value=(None, None, None, []))
    base = "app.services.analysis_orchestrator."
    _cleanup()
    try:
        with (
            patch(base + "resolve_parcel", new=AsyncMock(return_value=_lookup(identifier))),
            patch(base + "analyze_context", new=AsyncMock(return_value=_empty_context())),
            patch(base + "discover_mpzp", new=AsyncMock(return_value=discovery)),
            patch(base + "discover_pog", new=AsyncMock(return_value=_unknown_pog_discovery())),
            patch(base + "fetch_ru_channel", new=AsyncMock(return_value=ru)),
            patch(base + "fetch_municipal_zone_symbols", new=AsyncMock(return_value=(_FakeSource(answer), answer))),
            patch(base + "_pin_pending_document", new=AsyncMock(return_value=(None, []))),
            patch(base + "_parse_document_with_audit", new=parse),
            SessionLocal() as db,
        ):
            response = await run_analysis(ParcelIdAnalyzeRequest(method="parcel_id", parcel_identifier=identifier), db)
        with SessionLocal() as db:
            saved = build_analyze_response_from_analysis(db.get(Analysis, response.analysis_id), db)
        section = saved.mpzp_status.municipal_symbols
        if outage:
            assert response.manual_zone_required and section.status == "unavailable" and section.symbols == []
            parse.assert_not_awaited()
        else:
            assert not response.manual_zone_required and section.status == "matched"
            assert parse.await_args.args[1] == ["1MW"]
            assert saved.mpzp_status.document_selection.zone_symbols_channel == "municipal_wfs"
            # To samo zastrzeżenie i źródło w PDF (szablon) i w zestawieniu CSV.
            html = _render_report_html(_build_report_context(saved, None))
            assert 'data-table="mpzp-municipal-symbols"' in html and "nie ponosi odpowiedzialności" in html
            item = BatchItemView(index=1, ref=None, parcel_identifier=identifier, status="completed")
            cell = _summary_row(item, saved, None)[SUMMARY_COLUMNS.index("mpzp_municipal_symbols")]
            assert "1MW 100.00%" in cell and section.notice in cell
    finally:
        _cleanup()
