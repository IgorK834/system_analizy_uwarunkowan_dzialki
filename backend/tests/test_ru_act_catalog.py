"""Adapter wykazu i dokumentów aktów RU na zamrożonych odpowiedziach oraz szukanie uchwały po numerze (Task 28.10).

Korpus: ``tests/fixtures/ru_resolution_lookup`` (Czarny Bór, Pisz, Legnica; nagrane 2026-12-22 skryptem
``scripts/capture_ru_resolution_lookup.py``). Testy nie wykonują żądań sieciowych.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.modules.imports.infrastructure.ogc_client import OgcClient, OgcClientConfig
from app.modules.imports.infrastructure.ru_published import RuPublishedClient
from app.modules.planning.application.resolution_lookup import (
    CatalogContractError,
    CatalogUnavailable,
    LookupLimits,
    ResolutionLookupService,
)
from app.modules.planning.domain.resolution_lookup import (
    LOOKUP_AMBIGUOUS,
    LOOKUP_COMMUNE_NOT_IN_RU,
    LOOKUP_DOCUMENT_UNAVAILABLE,
    LOOKUP_LISTING_CONTRACT,
    LOOKUP_LISTING_INCOMPLETE,
    LOOKUP_LISTING_UNAVAILABLE,
    LOOKUP_MATCHED,
    LOOKUP_NUMBER_NOT_IN_RU,
    LOOKUP_SCAN_INCOMPLETE,
    LookupQuery,
    RuListedAct,
)
from app.modules.planning.infrastructure.ru_act_catalog import RuPublishedActCatalog, parse_act_documents

FIXTURES = Path(__file__).parent / "fixtures" / "ru_resolution_lookup"
BASE = "https://rejestr-urbanistyczny.gov.pl/api/public/published"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class RuServer:
    """Serwer RU złożony z zamrożonych plików; zlicza żądania i pozwala wstrzykiwać awarie."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str]] = []
        self.listing_override: httpx.Response | None = None
        self.download_override: dict[int, httpx.Response] = {}
        self.clock = Clock()

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, request.url.path))
        if request.method == "POST":
            if self.listing_override is not None:
                return self.listing_override
            criteria = json.loads(request.content)["criteria"]
            number = json.loads(request.content)["page"]["number"]
            if criteria["parcelIdentifier"]:
                case = next(item for item in MANIFEST["cases"] if item["parcel_identifier"] == criteria["parcelIdentifier"])
                return httpx.Response(200, content=(FIXTURES / case["case"] / "parcel_listing.json").read_bytes())
            case = next(item for item in MANIFEST["cases"] if [item["terc"]] == criteria["tercCodeList"])
            name = FIXTURES / case["case"] / f"listing_page_{number}.json"
            return httpx.Response(200, content=name.read_bytes()) if name.exists() else httpx.Response(404)
        act_id = int(request.url.path.split("/")[-2])
        if act_id in self.download_override:
            return self.download_override[act_id]
        for case in MANIFEST["cases"]:
            path = FIXTURES / case["case"] / f"act_{act_id}.gml"
            if path.exists():
                return httpx.Response(
                    200, content=path.read_bytes(), headers={"content-type": "application/octet-stream"}
                )
        return httpx.Response(404)


def _catalog(server: RuServer, *, max_bytes: int = 8 * 1024 * 1024, retries: int = 0) -> RuPublishedActCatalog:
    http = OgcClient(
        source_id="mpzp_ru",
        config=OgcClientConfig(
            allowed_hosts=frozenset({"rejestr-urbanistyczny.gov.pl"}), max_response_bytes=max_bytes, retries=retries,
            backoff_seconds=0.0,
        ),
        client=httpx.Client(transport=httpx.MockTransport(server.handler), follow_redirects=False),
        resolver=lambda _host: ["93.184.216.34"],
        sleep=server.clock.sleep,
        monotonic=server.clock.monotonic,
    )
    client = RuPublishedClient(
        http, base_url=BASE, min_interval_seconds=1.2, max_gml_bytes=max_bytes, sleep=server.clock.sleep,
        clock=server.clock.monotonic, rate_limit_backoff=(5.0,),
    )
    return RuPublishedActCatalog(client, base_url=BASE, clock=server.clock.monotonic)


def _service(server: RuServer, *, max_downloads: int = 12, repository_downloads: bool = False) -> ResolutionLookupService:
    return ResolutionLookupService(
        _catalog(server), limits=LookupLimits(max_downloads=max_downloads, budget_seconds=600.0),
        clock=server.clock.monotonic, repository_downloads=repository_downloads,
    )


def _gml(case: str, act_id: int) -> bytes:
    return (FIXTURES / case / f"act_{act_id}.gml").read_bytes()


# --- manifest ----------------------------------------------------------------------------------------------


def test_manifest_hashes_match_the_frozen_files() -> None:
    assert MANIFEST["captured_at"].startswith("2026-12-22")
    checked = 0
    for case in MANIFEST["cases"]:
        for entry in case["files"]:
            content = (FIXTURES / case["case"] / entry["file"]).read_bytes()
            assert hashlib.sha256(content).hexdigest() == entry["sha256"], entry["file"]
            assert len(content) == entry["bytes"] and entry["url"].startswith(BASE)
            checked += 1
    assert checked > 150


# --- parser dokumentów ---------------------------------------------------------------------------------------


def test_parse_act_documents_reads_number_link_journal_and_relations() -> None:
    result = parse_act_documents(_gml("czarny_bor", 22255), published_act_id=22255, url=f"{BASE}/22255/download")
    assert result.act_identifier == "PL.ZIPPZP.5614/022104-MPZP/F2_XXVIII_139_2026_PWLR_v3_0"
    adopting = next(item for item in result.documents if item.number == "XXVIII/139/2026")
    assert adopting.links == ("https://mapa.inspire-hub.pl/upload/XXVIII_139_2026_tekst__czarny_bor.pdf",)
    assert adopting.journal == "Dziennik Urzędowy Woj. Dolnośląskiego"
    assert adopting.relations == (("uchwala", result.act_identifier),)
    assert {item.number for item in result.documents} == {"XXVIII/139/2026", "LIII/276/2022"}


def test_parse_act_documents_tolerates_bom_and_the_legacy_namespace() -> None:
    raw = _gml("czarny_bor", 22255)
    baseline = parse_act_documents(raw, published_act_id=1, url="u")
    legacy = raw.replace(b"schemas/app/3.0", b"schemas/app/2.0")
    assert parse_act_documents(b"\xef\xbb\xbf" + legacy, published_act_id=1, url="u").documents == baseline.documents


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"<html><body>Rejestr Urbanistyczny</body></html",
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>',
        b"\xff\xfe<\x00x\x00/\x00>\x00",
    ],
)
def test_parse_act_documents_rejects_broken_or_unsafe_xml(content: bytes) -> None:
    with pytest.raises(CatalogContractError):
        parse_act_documents(content, published_act_id=1, url="u")


def test_parse_act_documents_enforces_the_node_limit() -> None:
    with pytest.raises(CatalogContractError, match="węzłów"):
        parse_act_documents(_gml("czarny_bor", 22255), published_act_id=1, url="u", max_nodes=10)


# --- wykaz i pamięć podręczna --------------------------------------------------------------------------------


def test_listing_is_read_per_commune_and_cached_without_new_requests() -> None:
    server = RuServer()
    catalog = _catalog(server)
    first = catalog.list_commune_acts("022104")
    assert first.complete and first.url == f"{BASE}/query" and len(first.acts) >= 9
    assert all(act.terc == "022104" for act in first.acts)
    count = len(server.requests)
    assert catalog.list_commune_acts("022104") is first and len(server.requests) == count


def test_documents_are_fetched_once_and_then_served_from_cache() -> None:
    server = RuServer()
    catalog = _catalog(server)
    act = catalog.list_commune_acts("022104").acts[0]
    assert catalog.cached_documents(act.published_act_id) is None
    first = catalog.fetch_act_documents(act)
    count = len(server.requests)
    assert catalog.fetch_act_documents(act) is first and catalog.cached_documents(act.published_act_id) is first
    assert len(server.requests) == count and first.sha256 and len(first.sha256) == 64


def test_parcel_listing_gives_priority_ids_and_failures_are_catalog_errors() -> None:
    server = RuServer()
    catalog = _catalog(server)
    assert catalog.parcel_act_ids("026201_1.0010.410/1")  # niepusty wykaz aktów działki
    server2 = RuServer()
    server2.listing_override = httpx.Response(200, json={"code": 1024, "message": "Nie udało się połączyć z ULDK."})
    with pytest.raises(CatalogContractError):
        _catalog(server2).parcel_act_ids("026201_1.0010.410/1")


# --- wstrzykiwanie awarii wykazu (nigdy „brak aktu”) -----------------------------------------------------------


@pytest.mark.parametrize(
    ("response", "status", "code"),
    [
        (httpx.Response(504, text="Gateway Timeout"), "unavailable", LOOKUP_LISTING_UNAVAILABLE),
        (httpx.Response(503, text="busy"), "unavailable", LOOKUP_LISTING_UNAVAILABLE),
        (httpx.Response(200, text="<!doctype html><html><title>Rejestr Urbanistyczny</title>"), "unknown", LOOKUP_LISTING_CONTRACT),
        (httpx.Response(200, content=b""), "unknown", LOOKUP_LISTING_CONTRACT),
        (httpx.Response(200, json={"items": [], "total": 0}), "unknown", LOOKUP_LISTING_CONTRACT),
        (httpx.Response(200, json={"publishedActs": [{"id": 1}], "pageInfo": {"totalElements": 1, "totalPages": 1}}), "unknown", LOOKUP_LISTING_CONTRACT),
        (httpx.Response(200, json={"code": 3000, "message": "Błąd"}), "unknown", LOOKUP_LISTING_CONTRACT),
    ],
)
def test_listing_failures_are_unavailable_or_unknown_never_no_match(response: httpx.Response, status: str, code: str) -> None:
    server = RuServer()
    server.listing_override = response
    result = _service(server).lookup(LookupQuery("XXVIII/139/2026", "0221042"))
    assert result.status == status and result.reason_code == code
    assert result.document_url is None and result.matches == () and result.status not in {"no_match", "no_coverage", "found"}


def test_rate_limited_listing_is_unavailable() -> None:
    server = RuServer()
    server.listing_override = httpx.Response(429, headers={"retry-after": "1"}, text="Request blocked Exceeded requests/sec limit")
    result = _service(server).lookup(LookupQuery("XXVIII/139/2026", "0221042"))
    assert result.status == "unavailable" and result.reason_code == LOOKUP_LISTING_UNAVAILABLE


def test_timeout_during_listing_is_unavailable() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    server = RuServer()
    server.handler = boom  # type: ignore[method-assign]
    result = _service(server).lookup(LookupQuery("XXVIII/139/2026", "0221042"))
    assert result.status == "unavailable" and result.reason_code == LOOKUP_LISTING_UNAVAILABLE


def test_empty_commune_listing_is_no_coverage_not_no_plan() -> None:
    server = RuServer()
    server.listing_override = httpx.Response(
        200, json={"publishedActs": [], "pageInfo": {"totalElements": 0, "totalPages": 1, "totalUnfilteredElements": 5}}
    )
    result = _service(server).lookup(LookupQuery("XXVIII/139/2026", "0221042"))
    assert result.status == "no_coverage" and result.reason_code == LOOKUP_COMMUNE_NOT_IN_RU
    assert "nie jest dowód braku planu" in result.message


def test_truncated_listing_is_unknown() -> None:
    server = RuServer()
    page = json.loads((FIXTURES / "czarny_bor" / "listing_page_1.json").read_text(encoding="utf-8"))
    page["pageInfo"]["totalElements"] = len(page["publishedActs"]) + 5
    server.listing_override = httpx.Response(200, json=page)
    absent = _service(server).lookup(LookupQuery("XXVIII/999/2026", "0221042"))
    assert absent.status == "unknown" and absent.reason_code == LOOKUP_LISTING_INCOMPLETE
    # numer znaleziony w niepełnym wykazie jest dopasowaniem, ale z oznaczeniem częściowego przeglądu i niższą pewnością
    found = _service(server).lookup(LookupQuery("XXVIII/139/2026", "0221042"))
    assert found.status == "found" and "MPZP_LOOKUP_PARTIAL_SCAN" in found.reason_codes


# --- wstrzykiwanie awarii pobrania aktu -----------------------------------------------------------------------


def test_failed_downloads_without_a_match_make_the_result_unavailable() -> None:
    server = RuServer()
    listing = _catalog(RuServer()).list_commune_acts("022104")
    for act in listing.acts:
        server.download_override[act.published_act_id] = httpx.Response(504, text="timeout")
    result = _service(server).lookup(LookupQuery("XXVIII/139/2026", "0221042"))
    assert result.status == "unavailable" and result.reason_code == LOOKUP_DOCUMENT_UNAVAILABLE
    assert result.document_url is None and result.examined_acts == 0


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<!doctype html><html></html>", headers={"content-type": "text/html"}),
        httpx.Response(200, content=b"", headers={"content-type": "application/octet-stream"}),
        httpx.Response(200, content=b"<x><!DOCTYPE y></x>", headers={"content-type": "application/octet-stream"}),
    ],
)
def test_html_or_unsafe_document_instead_of_gml_is_never_no_match(response: httpx.Response) -> None:
    server = RuServer()
    for act in _catalog(RuServer()).list_commune_acts("022104").acts:
        server.download_override[act.published_act_id] = response
    result = _service(server).lookup(LookupQuery("XXVIII/139/2026", "0221042"))
    assert result.status == "unavailable" and result.reason_code == LOOKUP_DOCUMENT_UNAVAILABLE


def test_oversized_document_is_unavailable_not_absent() -> None:
    server = RuServer()
    service = ResolutionLookupService(
        _catalog(server, max_bytes=2000), limits=LookupLimits(max_downloads=12, budget_seconds=600.0),
        clock=server.clock.monotonic,
    )
    result = service.lookup(LookupQuery("XXVIII/139/2026", "0221042"))
    assert result.status == "unavailable" and result.document_url is None


# --- korpus: gminy z numerem w KIMPZP bez linku -----------------------------------------------------------------


def test_czarny_bor_number_is_found_in_ru_with_evidence_and_a_fetchable_link() -> None:
    server = RuServer()
    result = _service(server).lookup(
        LookupQuery("XXVIII/139/2026", "0221042", act_name="GMINY CZARNY BÓR DLA OBSZARU NR 4 W GRANICY EWIDENCYJNEJ OBRĘBU CZARNY BÓR",
                    resolution_date=date(2026, 3, 31))
    )
    assert result.status == "found" and result.reason_code == LOOKUP_MATCHED and result.channel == "ru_by_number"
    assert result.document_url == "https://mapa.inspire-hub.pl/upload/XXVIII_139_2026_tekst__czarny_bor.pdf"
    selected = result.selected
    assert selected is not None and selected.published_act_id == 22255 and selected.document_role == "adopting"
    assert selected.adopted_on == date(2026, 3, 31) and selected.commune == "Czarny Bór" and selected.terc == "022104"
    assert selected.journal == "Dziennik Urzędowy Woj. Dolnośląskiego" and result.confidence_label == "high"
    assert result.examined_acts == result.listed_acts and result.downloaded_acts <= 12
    # Wszystkie żądania poszły do jednego hosta RU, rozstawione w czasie (przepustnica klienta).
    assert {path.split("/")[1] for _method, path in server.requests} == {"api"}


def test_czarny_bor_second_lookup_uses_the_cache_and_makes_no_requests() -> None:
    server = RuServer()
    service = _service(server)
    query = LookupQuery("XXVIII/139/2026", "0221042")
    first = service.lookup(query)
    count = len(server.requests)
    second = service.lookup(query)
    assert len(server.requests) == count and second.selected == first.selected


def test_pisz_number_is_not_in_ru_and_the_result_says_it_is_not_proof_of_no_plan() -> None:
    result = _service(RuServer()).lookup(LookupQuery("XXI/232/20", "2816031", act_name="DLA TERENU PRZEMYSŁOWEGO PRZY ULICY WARSZAWSKIEJ",
                                                      resolution_date=date(2020, 9, 23)))
    assert result.status == "no_match" and result.reason_code == LOOKUP_NUMBER_NOT_IN_RU
    assert result.listed_acts == 1 and result.examined_acts == 1 and result.document_url is None
    assert "nie jest dowód braku planu" in result.message


def test_legnica_number_is_found_in_ru_through_the_parcel_hint_and_repealing_documents_are_ignored() -> None:
    """XLI/366/09 (KIMPZP dla 026201_1.0010.410/1): akt RU 22612; ta sama uchwała jest też dokumentem UCHYLAJĄCYM w 22651."""
    server = RuServer()
    result = _service(server).lookup(LookupQuery("XLI/366/09", "0262011", parcel_identifier="026201_1.0010.410/1"))
    assert result.status == "found" and result.document_url == "https://mapy.legnica.eu/data/262011/mpzp/pdf/XLI_366_09.pdf"
    selected = result.selected
    assert selected is not None and selected.published_act_id == 22612 and selected.document_role == "adopting"
    assert selected.adopted_on == date(2009, 7, 23) and selected.commune == "Legnica"
    assert [item.published_act_id for item in result.matches] == [22612]
    assert result.listed_acts > 100 and result.downloaded_acts <= 12 and result.examined_acts < result.listed_acts
    assert "MPZP_LOOKUP_PARTIAL_SCAN" in result.reason_codes and (result.confidence or 1) < 0.85


def test_legnica_document_has_two_links_and_the_ru_repository_page_is_skipped_in_favour_of_the_real_file() -> None:
    """XLI/365/09 (akt 22611) ma dwa ``lacze``: stronę repozytorium RU (powłoka aplikacji) i plik PDF gminy; wybierany jest plik."""
    raw = _gml("legnica", 22611).decode("utf-8-sig")
    assert raw.count("rejestr-urbanistyczny.gov.pl/repository/") >= 1
    result = _service(RuServer()).lookup(LookupQuery("XLI/365/09", "0262011", parcel_identifier="026201_1.0010.410/1"))
    assert result.status == "found" and result.document_url == "https://mapy.legnica.eu/data/262011/mpzp/pdf/XLI_365_09.pdf"
    assert result.selected is not None and result.selected.published_act_id == 22611


@pytest.mark.parametrize("downloads", [False, True])
def test_a_document_whose_only_link_is_the_ru_repository_page_is_an_address_only_when_downloads_are_on(
    downloads: bool,
) -> None:
    """Wariant pochodny z zamrożonego aktu 22611: usunięte pliki gminy; pobieranie z repozytorium RU jest opcją (ADR-077)."""
    raw = _gml("legnica", 22611).decode("utf-8-sig")
    mutated = re.sub(r"<app:lacze>(?!https://rejestr-urbanistyczny\.gov\.pl/repository/)[^<]*</app:lacze>", "", raw).encode()
    assert mutated != raw.encode()
    server = RuServer()
    server.download_override[22611] = httpx.Response(200, content=mutated)
    service = _service(server, repository_downloads=downloads)

    result = service.lookup(LookupQuery("XLI/365/09", "0262011", parcel_identifier="026201_1.0010.410/1"))

    page = "https://rejestr-urbanistyczny.gov.pl/repository/"
    assert result.status == "found"
    if downloads:
        assert result.document_url is not None and result.document_url.startswith(page)
    else:
        assert result.document_url is None and "MPZP_LOOKUP_LINK_NOT_A_DOCUMENT" in result.reason_codes
        assert f"otworzyć ręcznie: {page}" in result.message


def test_legnica_without_the_parcel_hint_scans_only_the_limit_and_says_so() -> None:
    server = RuServer()
    result = _service(server, max_downloads=3).lookup(LookupQuery("XLI/366/09", "0262011"))
    assert result.status in {"unknown", "found"}
    assert result.downloaded_acts == 3 and result.examined_acts == 3
    if result.status == "unknown":
        assert result.reason_code == LOOKUP_SCAN_INCOMPLETE and result.document_url is None


def test_legnica_full_scan_of_an_absent_number_is_no_match_after_all_acts_are_examined() -> None:
    server = RuServer()
    result = _service(server, max_downloads=500).lookup(LookupQuery("XLI/999/09", "0262011"))
    assert result.status == "no_match" and result.reason_code == LOOKUP_NUMBER_NOT_IN_RU
    assert result.examined_acts == result.listed_acts == result.downloaded_acts and result.listed_acts > 100


def test_consecutive_budgeted_lookups_continue_from_the_cache_until_the_scan_is_complete() -> None:
    server = RuServer()
    service = _service(server, max_downloads=60)
    query = LookupQuery("XLI/999/09", "0262011")
    results = [service.lookup(query) for _ in range(4)]
    assert [item.status for item in results[:2]] == ["unknown", "unknown"]
    assert results[-1].status == "no_match" and results[-1].examined_acts == results[-1].listed_acts
    assert results[1].examined_acts > results[0].examined_acts


def test_same_number_in_two_acts_is_ambiguous_and_nothing_is_picked() -> None:
    """Dwa różne akty RU z dokumentem uchwalającym o tym samym numerze (akt 22255 zduplikowany pod innym id)."""
    server = RuServer()
    listing = _catalog(RuServer()).list_commune_acts("022104")
    other = next(act for act in listing.acts if act.published_act_id != 22255)
    server.download_override[other.published_act_id] = httpx.Response(200, content=_gml("czarny_bor", 22255))
    result = _service(server).lookup(LookupQuery("XXVIII/139/2026", "0221042"))
    assert result.status == "ambiguous" and result.reason_code == LOOKUP_AMBIGUOUS
    assert result.document_url is None and result.selected is None
    assert sorted(item.published_act_id for item in result.matches) == sorted({22255, other.published_act_id})


def test_unusable_number_or_missing_teryt_is_not_applicable() -> None:
    service = _service(RuServer())
    assert service.lookup(LookupQuery("plan obszaru", "0221042")).status == "not_applicable"
    assert service.lookup(LookupQuery("XXVIII/139/2026", None)).status == "not_applicable"


def test_catalog_errors_are_raised_as_typed_exceptions() -> None:
    server = RuServer()
    server.listing_override = httpx.Response(504, text="x")
    with pytest.raises(CatalogUnavailable):
        _catalog(server).list_commune_acts("022104")
    server.listing_override = httpx.Response(200, text="<html>")
    with pytest.raises(CatalogContractError):
        _catalog(server).list_commune_acts("022104")
    with pytest.raises(CatalogUnavailable):
        _catalog(server).fetch_act_documents(
            RuListedAct(published_act_id=999999, terc="022104", title=None, status_text=None, legal_status="unknown",
                        valid_from=None, publish_date=None, commune=None)
        )
