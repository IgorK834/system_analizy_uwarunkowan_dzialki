"""#330 (AU-304): import jednostek PRG, wyszukiwanie gmina -> obręb -> numer i działka w moim położeniu.

Odpowiedzi PRG WFS i ULDK pochodzą z zamrożonych, rzeczywistych zapytań (``tests/fixtures/prg_units``,
``tests/fixtures/uldk_units``); testy nie używają sieci.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from shapely.geometry import shape

from app.main import app
from app.modules.analysis.domain.egib import PERSONAL_FIELD_PATTERN
from app.modules.location.api import units_router
from app.modules.location.application.units import (
    InvalidParcelNumber,
    ParcelByUnitService,
    ParcelRegistryUnavailable,
    UnitIndexStatus,
    UnknownObreb,
)
from app.modules.location.domain.units import (
    ObrebRef,
    ParcelRef,
    UnitRef,
    neighbour_numbers,
    normalize_parcel_number,
)
from app.modules.location.infrastructure import prg_units
from app.modules.location.infrastructure.prg_units import (
    PrgUnitsImportError,
    UnitRecord,
    build_rows,
    collect_level,
    parse_units_page,
)
from app.modules.location.infrastructure.units_adapters import UldkParcelRegistry
from app.services import uldk
from tests.repo_structure import find_repo_root

FIXTURES = Path(__file__).parent / "fixtures"
PRG = FIXTURES / "prg_units"
ULDK_IDS: dict[str, str] = json.loads((FIXTURES / "uldk_units" / "by_id_141801_4_0701.json").read_text("utf-8"))["by_id"]
ULDK_XY: dict[str, dict[str, object]] = json.loads((FIXTURES / "uldk_units" / "by_xy.json").read_text("utf-8"))["by_xy"]
GK_UNIT = "141801_4"
GK_OBREB = "141801_4.0701"
ULDK_URL = "https://uldk.gugik.gov.pl/"


# --- import PRG ---------------------------------------------------------------------------------------------------


def _page(name: str) -> bytes:
    return (PRG / name).read_bytes()


_LEVEL_FILES = {
    "voivodeship": "a01_wojewodztwa.xml",
    "county": "a02_powiaty_woj14.xml",
    "unit": "a05_jednostki_pow1418.xml",
    "obreb": "a06_obreby_141801.xml",
}


def _fixture_fetch(level: str, start: int) -> bytes:
    # Zamrożone odpowiedzi mieszczą się w jednej stronie; kolejne strony są puste jak w prawdziwym WFS.
    if start > 0:
        return b'<?xml version="1.0"?><wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="0"/>'
    return _page(_LEVEL_FILES[level])


def test_parse_real_pages_extract_codes_names_and_versions() -> None:
    units = parse_units_page(_page("a05_jednostki_pow1418.xml"), "unit")
    by_code = {r.code: r for r in units.records}
    assert units.number_matched == 10 and units.skipped == 0
    assert by_code[GK_UNIT].name == "Góra Kalwaria - miasto"
    assert by_code["141801_5"].name == "Góra Kalwaria - obszar wiejski"
    obreby = parse_units_page(_page("a06_obreby_141801.xml"), "obreb")
    assert len(obreby.records) == 76
    record = next(r for r in obreby.records if r.code == GK_OBREB)
    assert record.obreb_number == "0701" and record.parent_code == GK_UNIT
    assert record.source_version  # IIP_WERSJA z odpowiedzi


def test_parse_skips_rows_with_bad_code_or_expired_validity() -> None:
    xml = (
        b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ms="x" numberMatched="3">'
        b"<wfs:member><ms:A><ms:JPT_KOD_JE>141801_4</ms:JPT_KOD_JE><ms:JPT_NAZWA_>Ok</ms:JPT_NAZWA_></ms:A></wfs:member>"
        b"<wfs:member><ms:A><ms:JPT_KOD_JE>zly</ms:JPT_KOD_JE><ms:JPT_NAZWA_>X</ms:JPT_NAZWA_></ms:A></wfs:member>"
        b"<wfs:member><ms:A><ms:JPT_KOD_JE>141802_4</ms:JPT_KOD_JE><ms:JPT_NAZWA_>Stara</ms:JPT_NAZWA_>"
        b"<ms:WAZNY_DO>2020-01-01T00:00:00</ms:WAZNY_DO></ms:A></wfs:member>"
        b"</wfs:FeatureCollection>"
    )
    page = parse_units_page(xml, "unit")
    assert [r.code for r in page.records] == ["141801_4"] and page.skipped == 2


@pytest.mark.parametrize(
    "xml",
    [
        b"nie xml",
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>',
        b'<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1"/>',
        b"<html/>",
    ],
)
def test_parse_rejects_non_feature_collections(xml: bytes) -> None:
    with pytest.raises(PrgUnitsImportError):
        parse_units_page(xml, "unit")


def test_collect_level_detects_truncated_response() -> None:
    xml = _page("a05_jednostki_pow1418.xml").replace(b'numberMatched="10"', b'numberMatched="3227"')
    with pytest.raises(PrgUnitsImportError, match="obcięta"):
        collect_level("unit", lambda level, start: xml if start == 0 else _fixture_fetch(level, start))


def test_collect_level_pages_through_all_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prg_units, "PAGE_SIZE", 4)
    full = parse_units_page(_page("a05_jednostki_pow1418.xml"), "unit").records
    calls: list[int] = []

    def fetch(level: str, start: int) -> bytes:
        calls.append(start)
        chunk = full[start : start + 4]
        members = "".join(
            f"<wfs:member><ms:A><ms:JPT_KOD_JE>{r.code}</ms:JPT_KOD_JE><ms:JPT_NAZWA_>{r.name}</ms:JPT_NAZWA_></ms:A></wfs:member>"
            for r in chunk
        )
        return (
            f'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ms="x" numberMatched="10">{members}'
            "</wfs:FeatureCollection>"
        ).encode()

    records, skipped = collect_level("unit", fetch)
    assert calls == [0, 4, 8] and len(records) == 10 and skipped == 0


def test_build_rows_denormalizes_county_and_voivodeship_and_drops_orphan_obreby() -> None:
    by_level = {level: parse_units_page(_page(name), level).records for level, name in _LEVEL_FILES.items()}
    by_level["obreb"].append(UnitRecord("obreb", "999999_1.0001", "Sierota", None, None))
    rows = build_rows(by_level)
    unit = next(r for r in rows if r["code"] == GK_UNIT)
    assert unit["county_name"] == "powiat piaseczyński" and unit["voivodeship_name"] == "mazowieckie"
    assert unit["search_text"] == "gora kalwaria - miasto powiat piaseczynski"
    assert not any(r["code"] == "999999_1.0001" for r in rows)
    assert sum(1 for r in rows if r["level"] == "obreb") == 76


def test_importer_aborts_without_touching_database_when_layer_is_too_small() -> None:
    importer = prg_units.PrgUnitsImporter(
        session_factory=lambda: pytest.fail("baza nie może być użyta przy niekompletnym imporcie"),  # type: ignore[arg-type]
        fetch=_fixture_fetch,
    )
    with pytest.raises(PrgUnitsImportError, match="oczekiwano co najmniej"):
        importer.sync()


@respx.mock
def test_fetch_page_requests_only_attributes_from_the_official_host() -> None:
    route = respx.get(prg_units.WFS_URL).mock(return_value=httpx.Response(200, content=_page("a05_jednostki_pow1418.xml")))
    with httpx.Client() as client:
        assert prg_units.fetch_page(client, "unit", 2000)
    query = route.calls.last.request.url.params
    assert query["typeNames"] == "ms:A05_Granice_jednostek_ewidencyjnych"
    assert query["startIndex"] == "2000" and query["sortBy"] == "JPT_ID" and "propertyName" in query


@respx.mock
def test_fetch_page_maps_http_errors_to_import_error() -> None:
    respx.get(prg_units.WFS_URL).mock(return_value=httpx.Response(503))
    with httpx.Client() as client, pytest.raises(PrgUnitsImportError):
        prg_units.fetch_page(client, "obreb", 0)


def test_fetch_page_refuses_foreign_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prg_units, "WFS_URL", "https://polska.e-mapa.net/wfs")
    with httpx.Client() as client, pytest.raises(PrgUnitsImportError, match="oficjalnego hosta"):
        prg_units.fetch_page(client, "unit", 0)


# --- domena -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("23/8", "23/8"), (" 23 / 8 ", "23/8"), ("023/08", "23/8"), ("23\\8", "23/8"), ("1043", "1043"), ("431/66", "431/66")],
)
def test_normalize_parcel_number_accepts_common_spellings(raw: str, expected: str) -> None:
    assert normalize_parcel_number(raw) == expected


@pytest.mark.parametrize("raw", ["", "abc", "23/", "/8", "1/2/3/4", "23.8", "1234567", "23;DROP"])
def test_normalize_parcel_number_rejects_invalid(raw: str) -> None:
    assert normalize_parcel_number(raw) is None


def test_neighbour_numbers_are_closest_first_and_exclude_input() -> None:
    assert neighbour_numbers("23/8")[:4] == ["23/7", "23/9", "23/6", "23/10"]
    assert "23" in neighbour_numbers("23/8") and "23/8" not in neighbour_numbers("23/8")
    assert neighbour_numbers("1") == ["2", "3", "4"]
    assert len(neighbour_numbers("500/20", limit=3)) == 3


def test_obreb_label_does_not_repeat_number_spelled_differently() -> None:
    assert ObrebRef(GK_OBREB, GK_UNIT, "0701", "07-01").label == "0701"
    assert ObrebRef("061301_2.0004", "061301_2", "0004", "CHMIELÓW").label == "0004 — CHMIELÓW"


# --- serwis z zamrożonym ULDK -------------------------------------------------------------------------------------


class _Directory:
    def __init__(self, obreby: list[ObrebRef], ready: bool = True) -> None:
        self._obreby = {o.code: o for o in obreby}
        self._ready = ready

    async def search_units(self, query: str, limit: int) -> list[UnitRef]:
        return []

    async def list_obreby(self, unit_code: str) -> list[ObrebRef] | None:
        found = [o for o in self._obreby.values() if o.unit_code == unit_code]
        return found or None  # jak adapter: nieznana jednostka to None, nie pusta lista

    async def find_obreb(self, obreb_code: str) -> ObrebRef | None:
        return self._obreby.get(obreb_code)

    async def status(self) -> UnitIndexStatus:
        return UnitIndexStatus(ready=self._ready)


GK_OBREB_REF = ObrebRef(GK_OBREB, GK_UNIT, "0701", "07-01")


@pytest.fixture(autouse=True)
def _no_uldk_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(uldk, "ULDK_BACKOFF_S", 0.0)
    monkeypatch.setattr(uldk, "ULDK_NO_RESULTS_RETRY_DELAY_S", 0.0)


def _mock_uldk_by_id() -> respx.Route:
    def respond(request: httpx.Request) -> httpx.Response:
        body = ULDK_IDS.get(request.url.params["id"])
        return httpx.Response(200, text=body if body is not None else "-1 brak wyników\n")

    return respx.get(ULDK_URL).mock(side_effect=respond)


@respx.mock
async def test_gora_kalwaria_0701_23_8_is_confirmed_by_uldk() -> None:
    _mock_uldk_by_id()
    service = ParcelByUnitService(_Directory([GK_OBREB_REF]), UldkParcelRegistry())
    result = await service.verify(GK_OBREB, "23/8")
    assert result.status == "available"
    assert result.parcel_identifier == "141801_4.0701.23/8"
    assert result.teryt == "1418014"  # z jednostki ewidencyjnej; trzecie pole ULDK powtarza tu identyfikator
    assert result.obreb == GK_OBREB_REF and result.suggestions == []


@respx.mock
async def test_missing_number_returns_only_numbers_confirmed_by_uldk() -> None:
    _mock_uldk_by_id()
    service = ParcelByUnitService(_Directory([GK_OBREB_REF]), UldkParcelRegistry())
    result = await service.verify(GK_OBREB, "23/12")
    assert result.status == "no_match" and result.parcel_identifier == "141801_4.0701.23/12"
    # 23/11, 23/10, 23/9 istnieją; 23/13, 23/14 nie (rzeczywiste odpowiedzi); 23 i 23/12 nie są sugestiami.
    assert result.suggestions == ["23/11", "23/10", "23/9"]
    assert result.suggestions_complete is True


@respx.mock
async def test_uldk_outage_is_never_reported_as_no_match() -> None:
    respx.get(ULDK_URL).mock(return_value=httpx.Response(503))
    service = ParcelByUnitService(_Directory([GK_OBREB_REF]), UldkParcelRegistry())
    with pytest.raises(ParcelRegistryUnavailable):
        await service.verify(GK_OBREB, "23/8")


@respx.mock
async def test_suggestion_outage_keeps_no_match_but_marks_it_incomplete() -> None:
    state = {"calls": 0}

    def respond(request: httpx.Request) -> httpx.Response:
        state["calls"] += 1
        if request.url.params["id"].endswith(".23/12"):
            return httpx.Response(200, text=ULDK_IDS["141801_4.0701.23/12"])
        return httpx.Response(503)

    respx.get(ULDK_URL).mock(side_effect=respond)
    service = ParcelByUnitService(_Directory([GK_OBREB_REF]), UldkParcelRegistry())
    result = await service.verify(GK_OBREB, "23/12")
    assert result.status == "no_match" and result.suggestions == [] and result.suggestions_complete is False


async def test_unknown_obreb_is_rejected_when_index_is_ready_and_skipped_when_not() -> None:
    registry = _StubRegistry({"141801_4.0799.5": ParcelRef("141801_4.0799.5", "1418014")})
    with pytest.raises(UnknownObreb):
        await ParcelByUnitService(_Directory([GK_OBREB_REF]), registry).verify("141801_4.0799", "5")
    result = await ParcelByUnitService(_Directory([], ready=False), registry).verify("141801_4.0799", "5")
    assert result.status == "available" and result.unit_index_checked is False


async def test_invalid_number_is_rejected_before_any_lookup() -> None:
    service = ParcelByUnitService(_Directory([GK_OBREB_REF]), _StubRegistry({}))
    with pytest.raises(InvalidParcelNumber):
        await service.verify(GK_OBREB, "23;8")


class _StubRegistry:
    def __init__(self, parcels: dict[str, ParcelRef]) -> None:
        self._parcels = parcels
        self.points: list[tuple[float, float]] = []

    async def get_by_id(self, parcel_identifier: str) -> ParcelRef | None:
        return self._parcels.get(parcel_identifier)

    async def get_at_point(self, lon: float, lat: float) -> ParcelRef | None:
        self.points.append((lon, lat))
        return next(iter(self._parcels.values()), None)


# --- 10 działek z korpusu referencyjnego przez nową ścieżkę --------------------------------------------------------


def _corpus_cases() -> list[dict[str, object]]:
    manifest = json.loads((find_repo_root() / "backend/tests/fixtures/reference_corpus/manifest.json").read_text("utf-8"))
    return list(manifest["cases"])


def _corpus_uldk_body(case: dict[str, object]) -> str:
    artifacts = FIXTURES / "reference_corpus" / "artifacts" / "parcels"
    path = artifacts / f"{case['case_id']}.geojson"
    wkt = shape(json.loads(path.read_text("utf-8"))["geometry"]).wkt
    identifier = str(case["parcel_identifier"])
    return f"0\n{identifier}|SRID=2180;{wkt}|{identifier}\n"


async def test_ten_corpus_parcels_resolve_through_unit_obreb_number_path() -> None:
    cases = _corpus_cases()
    # co trzecia działka z 30: różne miasta i różna postać numeru (z ułamkiem i bez)
    chosen = cases[::3][:10]
    assert len(chosen) == 10
    bodies = {str(c["parcel_identifier"]): _corpus_uldk_body(c) for c in chosen}
    obreby = []
    for case in chosen:
        unit_code, obreb_number, _ = str(case["parcel_identifier"]).split(".", 2)
        obreby.append(ObrebRef(f"{unit_code}.{obreb_number}", unit_code, obreb_number, obreb_number))

    outcomes: list[tuple[str, str]] = []
    with respx.mock:
        respx.get(ULDK_URL).mock(
            side_effect=lambda request: httpx.Response(200, text=bodies[request.url.params["id"]])
        )
        service = ParcelByUnitService(_Directory(obreby), UldkParcelRegistry())
        for case in chosen:
            obreb_code, number = str(case["parcel_identifier"]).rsplit(".", 1)
            result = await service.verify(obreb_code, number)
            outcomes.append((result.status, result.parcel_identifier))
    assert outcomes == [("available", str(c["parcel_identifier"])) for c in chosen]


# --- geolokalizacja ------------------------------------------------------------------------------------------------


@respx.mock
async def test_locate_resolves_parcel_by_point_and_reports_no_match_over_the_sea() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.params["request"] == "GetParcelByXY"
        assert request.url.params["xy"].endswith(",2180")
        x = float(request.url.params["xy"].split(",")[0])
        key = "gora_kalwaria_23_8" if x > 600000 else "baltyk"
        return httpx.Response(200, text=str(ULDK_XY[key]["response"]))

    respx.get(ULDK_URL).mock(side_effect=respond)
    service = ParcelByUnitService(_Directory([GK_OBREB_REF]), UldkParcelRegistry())
    found = await service.locate(float(ULDK_XY["gora_kalwaria_23_8"]["lat"]), float(ULDK_XY["gora_kalwaria_23_8"]["lon"]))  # type: ignore[arg-type]
    assert found.status == "available" and found.parcel_identifier == "141801_4.0701.23/8"
    assert found.obreb == GK_OBREB_REF
    sea = await service.locate(54.9, 18.5)
    assert sea.status == "no_match" and sea.parcel_identifier is None


async def test_locate_outside_poland_makes_no_uldk_call() -> None:
    registry = _StubRegistry({})
    result = await ParcelByUnitService(_Directory([]), registry).locate(48.8566, 2.3522)
    assert result.status == "no_coverage" and registry.points == []


# --- API ----------------------------------------------------------------------------------------------------------


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _install(monkeypatch: pytest.MonkeyPatch, service: ParcelByUnitService) -> None:
    monkeypatch.setattr(units_router, "build_parcel_by_unit_service", lambda: service)


def test_api_parcel_by_unit_available_and_no_match(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    registry = _StubRegistry({"141801_4.0701.23/8": ParcelRef("141801_4.0701.23/8", "1418014")})
    _install(monkeypatch, ParcelByUnitService(_Directory([GK_OBREB_REF]), registry))
    ok = client.get("/api/v1/search/parcels/by-unit", params={"obreb": GK_OBREB, "number": "23 / 8"})
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "available" and body["parcel_identifier"] == "141801_4.0701.23/8"
    assert body["obreb"]["label"] == "0701" and body["source"]["source_id"] == "uldk"
    miss = client.get("/api/v1/search/parcels/by-unit", params={"obreb": GK_OBREB, "number": "99999"})
    assert miss.status_code == 200 and miss.json()["status"] == "no_match"


@pytest.mark.parametrize(
    ("params", "status", "code"),
    [
        ({"obreb": "zle", "number": "1"}, 422, "VALIDATION_ERROR"),
        ({"obreb": GK_OBREB, "number": "a/b"}, 422, "VALIDATION_ERROR"),
        ({"obreb": "141801_4.0799", "number": "1"}, 404, "OBREB_NOT_FOUND"),
    ],
)
def test_api_parcel_by_unit_errors(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, params: dict[str, str], status: int, code: str
) -> None:
    _install(monkeypatch, ParcelByUnitService(_Directory([GK_OBREB_REF]), _StubRegistry({})))
    response = client.get("/api/v1/search/parcels/by-unit", params=params)
    assert response.status_code == status and response.json()["error"] == code


def test_api_parcel_by_unit_reports_uldk_outage_as_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    class Down(_StubRegistry):
        async def get_by_id(self, parcel_identifier: str) -> ParcelRef | None:
            raise ParcelRegistryUnavailable

    _install(monkeypatch, ParcelByUnitService(_Directory([GK_OBREB_REF]), Down({})))
    response = client.get("/api/v1/search/parcels/by-unit", params={"obreb": GK_OBREB, "number": "1"})
    assert response.status_code == 503 and response.json()["error"] == "SOURCE_UNAVAILABLE"
    assert "Traceback" not in response.text


def test_api_units_endpoints(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    class Directory(_Directory):
        async def search_units(self, query: str, limit: int) -> list[UnitRef]:
            return [UnitRef(GK_UNIT, "Góra Kalwaria - miasto", "powiat piaseczyński", "mazowieckie")]

        async def status(self) -> UnitIndexStatus:
            return UnitIndexStatus(ready=True, imported_at="2026-12-20T20:00:00+00:00", counts={"unit": 3227})

    _install(monkeypatch, ParcelByUnitService(Directory([GK_OBREB_REF]), _StubRegistry({})))
    units = client.get("/api/v1/search/units", params={"q": "gora"}).json()
    assert units["results"][0]["code"] == GK_UNIT and "powiat piaseczyński" in units["results"][0]["label"]
    obreby = client.get(f"/api/v1/search/units/{GK_UNIT}/obreby").json()
    assert [o["code"] for o in obreby["obreby"]] == [GK_OBREB]
    assert client.get("/api/v1/search/units/141899_4/obreby").status_code == 404
    assert client.get("/api/v1/search/units/zle/obreby").status_code == 422
    assert client.get("/api/v1/search/units", params={"q": "g"}).status_code == 422
    status = client.get("/api/v1/search/units/status").json()
    assert status["ready"] is True and status["counts"] == {"unit": 3227}
    assert status["source"]["source_id"] == "prg_admin_units"


def test_api_locate_returns_candidate_for_confirmation_and_flags_low_accuracy(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = _StubRegistry({"141801_4.0701.23/8": ParcelRef("141801_4.0701.23/8", "1418014")})
    _install(monkeypatch, ParcelByUnitService(_Directory([GK_OBREB_REF]), registry))
    precise = client.post("/api/v1/search/parcels/locate", json={"lat": 51.98913, "lon": 21.21648, "accuracy_m": 8})
    assert precise.status_code == 200 and precise.json()["low_accuracy"] is False
    assert precise.json()["parcel_identifier"] == "141801_4.0701.23/8"
    coarse = client.post("/api/v1/search/parcels/locate", json={"lat": 51.98913, "lon": 21.21648, "accuracy_m": 4000})
    assert coarse.json()["low_accuracy"] is True
    abroad = client.post("/api/v1/search/parcels/locate", json={"lat": 48.85, "lon": 2.35})
    assert abroad.json()["status"] == "no_coverage" and abroad.json()["parcel_identifier"] is None
    assert client.post("/api/v1/search/parcels/locate", json={"lat": 95, "lon": 21}).status_code == 422


def test_locate_never_logs_or_echoes_coordinates(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class Down(_StubRegistry):
        async def get_at_point(self, lon: float, lat: float) -> ParcelRef | None:
            raise ParcelRegistryUnavailable

    _install(monkeypatch, ParcelByUnitService(_Directory([]), Down({})))
    with caplog.at_level(logging.DEBUG):
        response = client.post("/api/v1/search/parcels/locate", json={"lat": 51.987654, "lon": 21.234567})
    assert response.status_code == 503
    assert "51.987654" not in response.text and "21.234567" not in response.text
    assert "51.987654" not in caplog.text and "21.234567" not in caplog.text


@respx.mock
async def test_uldk_adapter_failure_text_does_not_leak_coordinates(caplog: pytest.LogCaptureFixture) -> None:
    respx.get(ULDK_URL).mock(return_value=httpx.Response(200, text="-1 błąd wewnętrzny punkt (652144.5, 460420.5)\n"))
    with caplog.at_level(logging.DEBUG), pytest.raises(ParcelRegistryUnavailable) as raised:
        await UldkParcelRegistry().get_at_point(21.2164, 51.9891)
    assert "652144" not in str(raised.value) and "460420" not in str(raised.value)
    assert "652144" not in caplog.text and "51.9891" not in caplog.text
    assert raised.value.__cause__ is None


def _property_names(node: object) -> set[str]:
    names: set[str] = set()
    if isinstance(node, dict):
        props = node.get("properties")
        if isinstance(props, dict):
            names |= set(props)
        for value in node.values():
            names |= _property_names(value)
    elif isinstance(node, list):
        for item in node:
            names |= _property_names(item)
    return names


def test_new_routes_expose_no_personal_field_names() -> None:
    schema = app.openapi()
    paths = {p: v for p, v in schema["paths"].items() if "/search/units" in p or "/search/parcels" in p}
    assert len(paths) == 5
    names = _property_names({"paths": paths, "components": schema["components"]})
    assert {"accuracy_m", "parcel_identifier", "obreb"} <= names
    assert {n for n in names if re.search(PERSONAL_FIELD_PATTERN, n, re.IGNORECASE)} == set()
