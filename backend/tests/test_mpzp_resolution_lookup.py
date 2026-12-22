"""Szukanie uchwały po numerze w torze analizy: usługa z budżetem, wzbogacenie aktów, kandydat dokumentu i kontrakt (Task 28.10)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from app.modules.planning.application.resolution_lookup import (
    CatalogContractError,
    CatalogListing,
    CatalogUnavailable,
    LookupLimits,
    ResolutionLookupService,
)
from app.modules.planning.domain.mpzp_acts import RuDocumentRecord
from app.modules.planning.domain.resolution_lookup import (
    GAZETTE_LOOKUP_NOT_PERMITTED,
    LOOKUP_COMMUNE_NOT_IN_RU,
    LOOKUP_INTERNAL_ERROR,
    LOOKUP_LINK_NOT_A_DOCUMENT,
    LOOKUP_MATCHED,
    LOOKUP_NUMBER_NOT_IN_RU,
    LOOKUP_SCAN_INCOMPLETE,
    ActDocuments,
    LookupQuery,
    RuListedAct,
)
from app.modules.planning.domain.ru_mpzp_coverage import RuMpzpCoverage
from app.schemas.analyze import MpzpDocumentSelection
from app.services import mpzp_acts as acts_service
from app.services.mpzp_document_candidate import select_document_candidate
from app.services.mpzp_resolution_lookup import enrich_resolution_with_lookup, needs_lookup
from tests.test_mpzp_acts_service import AS_OF, _discovery, _kimpzp_act

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
LISTING_URL = "https://rejestr-urbanistyczny.gov.pl/api/public/published/query"
ACT_PATH = "PL.ZIPPZP.1/026201-MPZP/ACT"


def _listed(act_id: int, *, title: str = "Plan", valid_from: date | None = date(2009, 9, 1)) -> RuListedAct:
    return RuListedAct(
        published_act_id=act_id, terc="026201", title=title, status_text="prawnie wiążący lub realizowany",
        legal_status="binding", valid_from=valid_from, publish_date=date(2026, 12, 10), commune="Legnica",
    )


def _document(number: str, *, relation: str = "uchwala", link: str | None = "https://bip.legnica.example/u.pdf") -> RuDocumentRecord:
    return RuDocumentRecord(
        identifier=f"D_{number}", title=f"Uchwała nr {number} Rady Miejskiej Legnicy z dnia 23 lipca 2009 r. w sprawie",
        number=number, links=(link,) if link else (), relations=((relation, ACT_PATH),),
    )


class FakeCatalog:
    def __init__(self, documents: dict[int, tuple[RuDocumentRecord, ...]], **flags: object) -> None:
        self.documents = documents
        self.acts = tuple(_listed(act_id) for act_id in documents)
        self.cache: dict[int, ActDocuments] = {}
        self.fetched: list[int] = []
        self.flags = flags
        self.parcel_calls: list[str] = []

    def list_commune_acts(self, terc6: str) -> CatalogListing:
        if self.flags.get("listing_error"):
            raise self.flags["listing_error"]  # type: ignore[misc]
        return CatalogListing(
            acts=self.acts if terc6 == "026201" else (), complete=not self.flags.get("incomplete"), url=LISTING_URL, fetched_at=NOW
        )

    def parcel_act_ids(self, parcel_identifier: str) -> frozenset[int]:
        self.parcel_calls.append(parcel_identifier)
        if self.flags.get("parcel_error"):
            raise CatalogContractError("parcel_listing_contract")
        return frozenset(self.flags.get("parcel_ids", ()))  # type: ignore[arg-type]

    def cached_documents(self, published_act_id: int) -> ActDocuments | None:
        return self.cache.get(published_act_id)

    def fetch_act_documents(self, act: RuListedAct) -> ActDocuments:
        self.fetched.append(act.published_act_id)
        if act.published_act_id in self.flags.get("failing", ()):  # type: ignore[operator]
            raise CatalogUnavailable("download_transport")
        result = ActDocuments(
            published_act_id=act.published_act_id, act_identifier=ACT_PATH, documents=self.documents[act.published_act_id],
            url=f"https://rejestr-urbanistyczny.gov.pl/api/public/published/{act.published_act_id}/download",
            sha256="b" * 64, fetched_at=NOW,
        )
        self.cache[act.published_act_id] = result
        return result


def _service(catalog: FakeCatalog, **kwargs: object) -> ResolutionLookupService:
    return ResolutionLookupService(catalog, limits=LookupLimits(**kwargs) if kwargs else None)  # type: ignore[arg-type]


QUERY = LookupQuery("XLI/366/09", "0262011", resolution_date=date(2009, 7, 23))


# --- usługa ---------------------------------------------------------------------------------------------------


def test_unique_match_is_found_and_cached_documents_are_not_downloaded_again() -> None:
    catalog = FakeCatalog({1: (_document("XLI/365/09"),), 2: (_document("XLI/366/09"),)})
    service = _service(catalog)
    first = service.lookup(QUERY)
    assert first.status == "found" and first.selected is not None and first.selected.published_act_id == 2
    assert first.document_url == "https://bip.legnica.example/u.pdf" and first.reason_code == LOOKUP_MATCHED
    fetched = list(catalog.fetched)
    assert service.lookup(QUERY).selected == first.selected and catalog.fetched == fetched


def test_download_budget_is_respected_and_the_partial_result_is_unknown() -> None:
    catalog = FakeCatalog({index: (_document(f"X/{index}/09"),) for index in range(1, 31)})
    result = _service(catalog, max_downloads=5).lookup(QUERY)
    assert result.status == "unknown" and result.reason_code == LOOKUP_SCAN_INCOMPLETE
    assert len(catalog.fetched) == 5 and result.examined_acts == 5 and result.listed_acts == 30


def test_time_budget_stops_downloading() -> None:
    ticks = iter([0.0, 0.0, 100.0, 100.0, 100.0, 100.0])
    catalog = FakeCatalog({index: (_document(f"X/{index}/09"),) for index in range(1, 6)})
    service = ResolutionLookupService(catalog, limits=LookupLimits(max_downloads=50, budget_seconds=10.0),
                                      clock=lambda: next(ticks, 100.0))
    result = service.lookup(QUERY)
    assert result.status == "unknown" and len(catalog.fetched) == 1


def test_match_found_early_only_completes_the_plausible_remaining_acts() -> None:
    documents = {index: (_document(f"X/{index}/09"),) for index in range(1, 21)}
    documents[7] = (_document("XLI/366/09"),)
    catalog = FakeCatalog(documents, parcel_ids={7})
    result = _service(catalog, max_downloads=12).lookup(replace(QUERY, parcel_identifier="026201_1.0010.410/1"))
    assert result.status == "found" and result.selected.published_act_id == 7  # type: ignore[union-attr]
    assert catalog.parcel_calls == ["026201_1.0010.410/1"]
    assert catalog.fetched[0] == 7  # akt wskazany przez RU dla działki jest przeglądany jako pierwszy
    assert result.examined_acts < result.listed_acts and "MPZP_LOOKUP_PARTIAL_SCAN" in result.reason_codes


def test_parcel_priority_is_not_requested_for_a_short_listing_and_its_failure_is_ignored() -> None:
    short = FakeCatalog({1: (_document("XLI/366/09"),)})
    assert _service(short).lookup(replace(QUERY, parcel_identifier="x")).status == "found" and short.parcel_calls == []
    long = FakeCatalog({index: (_document(f"X/{index}/09"),) for index in range(1, 30)}, parcel_error=True)
    assert _service(long, max_downloads=3).lookup(replace(QUERY, parcel_identifier="x")).status == "unknown"


def test_failed_download_without_a_match_is_unavailable_and_with_a_match_still_found_but_partial() -> None:
    catalog = FakeCatalog({1: (_document("X/1/09"),), 2: (_document("X/2/09"),)}, failing={1})
    assert _service(catalog).lookup(QUERY).status == "unavailable"
    catalog = FakeCatalog({1: (_document("X/1/09"),), 2: (_document("XLI/366/09"),)}, failing={1})
    result = _service(catalog).lookup(QUERY)
    assert result.status == "found" and "MPZP_LOOKUP_PARTIAL_SCAN" in result.reason_codes and (result.confidence or 1) < 0.85


def test_listing_errors_never_become_no_match() -> None:
    assert _service(FakeCatalog({}, listing_error=CatalogUnavailable("listing_transport"))).lookup(QUERY).status == "unavailable"
    assert _service(FakeCatalog({}, listing_error=CatalogContractError("listing_contract"))).lookup(QUERY).status == "unknown"
    assert _service(FakeCatalog({}, incomplete=True)).lookup(QUERY).status == "unknown"


def test_internal_error_is_unknown_and_never_raises() -> None:
    class Broken(FakeCatalog):
        def list_commune_acts(self, terc6: str) -> CatalogListing:
            raise RuntimeError("boom")

    result = _service(Broken({})).lookup(QUERY)
    assert result.status == "unknown" and result.reason_code == LOOKUP_INTERNAL_ERROR


def test_city_district_teryt_also_lists_the_city_code() -> None:
    seen: list[str] = []

    class Recording(FakeCatalog):
        def list_commune_acts(self, terc6: str) -> CatalogListing:
            seen.append(terc6)
            return CatalogListing(acts=(), complete=True, url=LISTING_URL, fetched_at=NOW)

    result = _service(Recording({})).lookup(LookupQuery("XLI/366/09", "1465108"))  # dzielnica Warszawy (rodzaj 8)
    assert seen == ["146510", "146501"] and result.status == "no_coverage"


def test_snapshot_without_the_commune_short_circuits_without_network() -> None:
    from app.modules.planning.domain.ru_mpzp_coverage import MunicipalityCoverage

    coverage = RuMpzpCoverage(
        fetched_at=datetime(2026, 12, 20, tzinfo=timezone.utc), complete=True, incomplete_reason=None, declared_total=1,
        acts_total=1, municipalities={"999999": MunicipalityCoverage("999999", "Inna", 1, 1, date(2026, 12, 1))},
    )
    catalog = FakeCatalog({1: (_document("XLI/366/09"),)})
    service = ResolutionLookupService(catalog, coverage=lambda: coverage, today=lambda: date(2026, 12, 22))
    result = service.lookup(QUERY)
    assert result.status == "no_coverage" and result.reason_code == LOOKUP_COMMUNE_NOT_IN_RU and catalog.fetched == []
    stale = ResolutionLookupService(catalog, coverage=lambda: coverage, today=lambda: date(2027, 3, 1))
    assert stale.lookup(QUERY).status == "found"  # wykaz gmin starszy niż 45 dni nie dowodzi nieobecności


def test_no_match_for_a_number_that_is_absent_after_a_complete_scan() -> None:
    result = _service(FakeCatalog({1: (_document("X/1/09"),)})).lookup(QUERY)
    assert result.status == "no_match" and result.reason_code == LOOKUP_NUMBER_NOT_IN_RU


# --- wzbogacenie aktów w analizie ------------------------------------------------------------------------------


def _resolution(*, text_url: str | None = None, number: str = "XLI/366/09", **kwargs: object):  # noqa: ANN202
    act = _kimpzp_act(number, text_url=text_url, valid_from=date(2009, 9, 1), zone_symbols=("MU9.9",), **kwargs)
    # KimpzpAct bez adresu: ``text_url=None`` oznacza brak linku (``www_url`` też brak)
    return acts_service.resolve_mpzp_acts(_discovery([act]), acts_service.RuChannelResult(queried=False), as_of=AS_OF)


def _enrich(resolution, catalog: FakeCatalog, **kwargs: object):  # noqa: ANN001, ANN202
    return asyncio.run(enrich_resolution_with_lookup(resolution, teryt="0262011", service=_service(catalog), **kwargs))


def test_needs_lookup_only_for_in_force_acts_with_a_number_and_without_a_text_address() -> None:
    assert needs_lookup(_resolution().records[0])
    assert not needs_lookup(_resolution(text_url="https://bip.example.gov.pl/u.pdf").records[0])
    not_binding = replace(_resolution().records[0], legal_status="not_binding")
    assert not needs_lookup(not_binding)
    assert not needs_lookup(replace(_resolution().records[0], resolution_number=None))
    assert not needs_lookup(replace(_resolution().records[0], document_kind="commencement"))


def test_found_document_feeds_the_candidate_with_channel_provenance_and_the_same_address_gates() -> None:
    resolution = _resolution()
    assert select_document_candidate(resolution).outcome == "no_document"
    enriched, sources, warnings = _enrich(resolution, FakeCatalog({1: (_document("XLI/366/09"),)}), parcel_identifier=None)
    candidate = select_document_candidate(enriched)
    assert candidate.outcome == "ready" and candidate.url == "https://bip.legnica.example/u.pdf"
    assert candidate.url_channel == "mpzp_ru" and LOOKUP_MATCHED in candidate.reason_codes
    record = enriched.records[0]
    assert record.document_lookup is not None and record.document_lookup.channel == "ru_by_number"
    assert [attempt[0] for attempt in record.document_lookup.attempts] == ["ru_by_number"]  # dziennik pominięty, bo RU dało adres
    assert warnings[0].severity == "info" and warnings[0].code == LOOKUP_MATCHED
    assert sources[0].source_id == "mpzp_ru" and sources[0].artifact_sha256 == "b" * 64
    assert sources[0].source_url.endswith("/1/download")  # type: ignore[union-attr]
    # kontrakt: ``document_selection`` niesie dowód (kanał, numer pozycji wykazu, dokument, pewność)
    selection = acts_service.document_selection_model(candidate)
    assert isinstance(selection, MpzpDocumentSelection) and selection.document_lookup is not None
    lookup = selection.document_lookup
    assert lookup.channel == "ru_by_number" and lookup.status == "found" and lookup.matches[0].published_act_id == 1
    assert lookup.matches[0].document_identifier == "D_XLI/366/09" and lookup.confidence_label in {"high", "medium"}
    assert lookup.listing_url == LISTING_URL and selection.document_channel == "mpzp_ru"


def test_found_without_a_usable_link_keeps_no_document_and_states_why() -> None:
    link = "https://rejestr-urbanistyczny.gov.pl/repository/7a8f4ff0-9552-428f-a2e6-2b022c584993"
    enriched, _sources, warnings = _enrich(
        _resolution(), FakeCatalog({1: (_document("XLI/366/09", link=link),)}), parcel_identifier=None
    )
    candidate = select_document_candidate(enriched)
    assert candidate.outcome == "no_document" and candidate.url is None
    assert LOOKUP_LINK_NOT_A_DOCUMENT in candidate.reason_codes and "Szukanie uchwały po numerze" in (candidate.message or "")
    assert warnings[0].severity == "warning"
    lookup = acts_service.document_selection_model(candidate).document_lookup
    assert lookup is not None and lookup.status == "found" and lookup.document_url is None
    assert [item[0] for item in enriched.records[0].document_lookup.attempts] == ["ru_by_number", "gazette_by_number"]  # type: ignore[union-attr]


def test_ambiguous_match_selects_nothing_and_the_candidate_explains_it() -> None:
    catalog = FakeCatalog({1: (_document("XLI/366/09"),), 2: (_document("XLI/366/09"),)})
    enriched, _sources, _warnings = _enrich(_resolution(), catalog, parcel_identifier=None)
    candidate = select_document_candidate(enriched)
    assert candidate.outcome == "no_document" and candidate.url is None
    assert "MPZP_LOOKUP_AMBIGUOUS" in candidate.reason_codes and "nie wybiera dokumentu automatycznie" in (candidate.message or "")
    lookup = acts_service.document_selection_model(candidate).document_lookup
    assert lookup is not None and lookup.status == "ambiguous" and len(lookup.matches) == 2


@pytest.mark.parametrize(
    ("flags", "status"),
    [({"listing_error": CatalogUnavailable("listing_transport")}, "unavailable"),
     ({"listing_error": CatalogContractError("listing_contract")}, "unknown")],
)
def test_source_failures_are_explicit_statuses_with_the_gazette_channel_unavailable(flags: dict[str, object], status: str) -> None:
    enriched, sources, warnings = _enrich(_resolution(), FakeCatalog({}, **flags), parcel_identifier=None)
    record = enriched.records[0]
    assert record.document_lookup is not None and record.document_lookup.status == status
    assert record.document_lookup.attempts[-1] == ("gazette_by_number", "unavailable", GAZETTE_LOOKUP_NOT_PERMITTED)
    assert GAZETTE_LOOKUP_NOT_PERMITTED in record.reason_codes and warnings[0].severity == "warning"
    assert sources[0].manual_review_required and sources[0].confidence <= 0.3
    candidate = select_document_candidate(enriched)
    assert candidate.outcome == "no_document" and candidate.url is None


def test_no_match_in_ru_is_reported_with_a_code_and_never_as_no_plan() -> None:
    enriched, _sources, _warnings = _enrich(_resolution(), FakeCatalog({1: (_document("X/1/09"),)}), parcel_identifier=None)
    candidate = select_document_candidate(enriched)
    assert candidate.outcome == "no_document" and LOOKUP_NUMBER_NOT_IN_RU in candidate.reason_codes
    assert "nie jest dowód braku planu" in (candidate.message or "")
    # stan MPZP nie zmienia się na „brak planu”: akt z KIMPZP nadal jest wskazany
    status = acts_service.build_mpzp_status(enriched, has_zones=False, manual_zone_required=True)
    assert status.status != "no_match"


def test_records_with_a_text_address_are_left_untouched() -> None:
    resolution = _resolution(text_url="https://bip.example.gov.pl/u.pdf")
    enriched, sources, warnings = _enrich(resolution, FakeCatalog({}), parcel_identifier=None)
    assert enriched is resolution and sources == [] and warnings == []


def test_disabled_configuration_leaves_the_resolution_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import mpzp_resolution_lookup as module

    monkeypatch.setattr(module, "ru_resolution_lookup_service", lambda: None)
    resolution = _resolution()
    out, sources, warnings = asyncio.run(enrich_resolution_with_lookup(resolution, teryt="0262011"))
    assert out is resolution and sources == [] and warnings == []


def test_lookup_errors_never_break_the_analysis() -> None:
    class Exploding:
        def lookup(self, query: LookupQuery):  # noqa: ANN201
            raise RuntimeError("boom")

    resolution = _resolution()
    out, sources, warnings = asyncio.run(
        enrich_resolution_with_lookup(resolution, teryt="0262011", service=Exploding())  # type: ignore[arg-type]
    )
    assert out is resolution and sources == [] and warnings[0].code == LOOKUP_INTERNAL_ERROR
