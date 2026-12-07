"""MP-06, przyrost 2 (ADR-037, aneks „Przyrost 2”): eksploatacja cykliczna indeksu aktów MPZP — bez sieci i bez modelu.

* stan „niezweryfikowana od <data>” po 3 kolejnych nieudanych próbach odczytu dokumentu (decyzja właściciela pkt 11),
* dzierżawy kolejki i aktów (``FOR UPDATE SKIP LOCKED``) dla równoległych ``drain-queue``/``recheck``,
* lister aktów gminy z RU na zamrożonych odpowiedziach (``source_contracts/ru_mpzp_acts``), także przez CLI,
* przeniesienie przeglądów na nową wersję aktu z odnośnikiem do decyzji źródłowej i wpisem w dzienniku,
* odsiew fragmentów symboli złożonych (``1KD`` + ``L1/2`` obok ``1KDL1/2``) przy indeksowaniu całego aktu.
"""

from __future__ import annotations

import asyncio
import random
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.modules.planning.api import mpzp_index_cli
from app.modules.planning.domain.mpzp_index import ActIndexSpec
from app.modules.planning.infrastructure.mpzp_index_repository import PostgresMpzpIndexRepository
from app.modules.planning.infrastructure.ru_mpzp_acts import RU_FILTER_IGNORED, RU_TRANSPORT_ERROR
from app.services import mpzp_index, mpzp_index_lister
from tests.mpzp_index_support import FrozenSource, frozen_extraction
from tests.ru_mpzp_fixtures import BIELSKO, GORA_KALWARIA, KRAKOW_DRAFT, WFS_URL, adapter, mount_case

pytestmark = pytest.mark.integration

LEGNICA = "legnica_xxiv_220_16"
CZARNY_BOR = "czarny_bor_lxxxi_420_2024"
NOW = datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)
AS_OF = NOW.date()
BIELSKO_TEXT = "https://brm.bielsko-biala.pl/wp-content/uploads/2021/01/006_uchwala.pdf"


@pytest.fixture()
def db() -> Iterator[Session]:
    prefix = f"mp06b-{uuid.uuid4().hex[:8]}"
    teryt = f"9{random.randint(100000, 999999)}"
    with SessionLocal() as session:
        session.info.update(prefix=prefix, teryt=teryt)
        yield session
        session.rollback()
        for table in ("mpzp_index_acts", "mpzp_index_queue"):
            session.execute(text(f"DELETE FROM {table} WHERE act_key LIKE :p OR teryt = :t"), {"p": f"{prefix}%", "t": teryt})
        session.commit()


def spec_for(db: Session, slug: str, suffix: str = "", **overrides: Any) -> ActIndexSpec:
    arguments: dict[str, Any] = dict(
        act_key=f"{db.info['prefix']}-{slug}{suffix}",
        document_url=f"https://frozen.test/{slug}{suffix}.pdf",
        teryt=db.info["teryt"],
        title=slug,
    )
    arguments.update(overrides)
    return ActIndexSpec(**arguments)


def index(db: Session, source: FrozenSource, spec: ActIndexSpec, *, at: datetime = NOW) -> mpzp_index.IndexOutcome:
    async def go() -> mpzp_index.IndexOutcome:
        return await mpzp_index.index_act(db, spec, fetcher=source.fetch, now=at)

    with frozen_extraction():
        return asyncio.run(go())


def recheck(db: Session, source: FrozenSource, hours: float, **kwargs: Any) -> list[mpzp_index.IndexOutcome]:
    async def go() -> list[mpzp_index.IndexOutcome]:
        return await mpzp_index.recheck_due(
            db, older_than_hours=24, teryt_prefix=db.info["teryt"], fetcher=source.fetch, now=NOW + timedelta(hours=hours), **kwargs
        )

    with frozen_extraction():
        return asyncio.run(go())


def drain(db: Session, source: FrozenSource, **kwargs: Any) -> list[mpzp_index.IndexOutcome]:
    async def go() -> list[mpzp_index.IndexOutcome]:
        return await mpzp_index.drain_queue(db, teryt_prefix=db.info["teryt"], fetcher=source.fetch, now=NOW, **kwargs)

    with frozen_extraction():
        return asyncio.run(go())


def source_with(spec: ActIndexSpec, slug: str, **kwargs: Any) -> FrozenSource:
    source = FrozenSource()
    source.register(spec.document_url, slug, **kwargs)
    return source


def act_row(db: Session, act_key: str) -> dict[str, Any]:
    db.rollback()
    row = db.execute(
        text("SELECT consecutive_failures, last_failure_at, last_failure_error, unverified_since, last_checked_at FROM mpzp_index_acts WHERE act_key = :k"),
        {"k": act_key},
    ).mappings().one()
    return dict(row)


def version_statuses(db: Session, act_key: str) -> list[str]:
    db.rollback()
    return [
        row[0]
        for row in db.execute(
            text("SELECT v.status FROM mpzp_index_versions v JOIN mpzp_index_acts a ON a.id = v.act_id WHERE a.act_key = :k ORDER BY v.id"),
            {"k": act_key},
        )
    ]


# --- 1. niedostępny dokument: „niezweryfikowana od …” (decyzja pkt 11) --------------------------------------------------


def test_three_failed_rechecks_mark_the_version_unverified_without_invalidating_it(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    assert index(db, source_with(spec, LEGNICA), spec).action == "new_act"
    outcomes = [recheck(db, FrozenSource(), hours)[0] for hours in (25, 50, 75)]  # dokument niedostępny
    assert [item.action for item in outcomes] == ["failed", "failed", "failed"]
    assert [item.consecutive_failures for item in outcomes] == [1, 2, 3]
    assert [item.unverified_since for item in outcomes] == [None, None, NOW]  # data ostatniego UDANEGO sprawdzenia
    assert version_statuses(db, spec.act_key) == ["active"]  # dokument niedostępny nie unieważnia wersji
    row = act_row(db, spec.act_key)
    assert row["consecutive_failures"] == 3 and row["unverified_since"] == NOW and row["last_failure_error"] == "fetch:MpzpDocumentFetchError"

    read = mpzp_index.read_indexed_act(db, spec.act_key)
    assert read is not None and read.info.version.unverified_since == NOW
    refs = [ref for group in read.info.refs.values() for ref in group]
    assert refs and all(ref.unverified_since == NOW and ref.verification_label == "niezweryfikowana od 2026-11-25" for ref in refs)
    assert {warning.code for warning in read.warnings} == {"MPZP_INDEX_SERVED", "MPZP_INDEX_UNVERIFIED"}
    unverified = next(warning for warning in read.warnings if warning.code == "MPZP_INDEX_UNVERIFIED")
    assert "niezweryfikowana od 2026-11-25" in unverified.message and unverified.severity == "warning"


def test_one_or_two_failures_leave_the_version_verified(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    index(db, source_with(spec, LEGNICA), spec)
    for hours in (25, 50):
        recheck(db, FrozenSource(), hours)
    read = mpzp_index.read_indexed_act(db, spec.act_key)
    assert read is not None and read.info.version.unverified_since is None
    assert {warning.code for warning in read.warnings} == {"MPZP_INDEX_SERVED"}
    assert all(ref.unverified_since is None and ref.verification_label is None for group in read.info.refs.values() for ref in group)


def test_a_successful_read_removes_the_unverified_state_and_resets_the_counter(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    source = source_with(spec, LEGNICA)
    index(db, source, spec)
    for hours in (25, 50, 75):
        recheck(db, FrozenSource(), hours)
    (outcome,) = recheck(db, source, 100)
    assert outcome.action == "unchanged"
    row = act_row(db, spec.act_key)
    assert (row["consecutive_failures"], row["unverified_since"], row["last_failure_at"], row["last_failure_error"]) == (0, None, None, None)
    assert row["last_checked_at"] == NOW + timedelta(hours=100)
    read = mpzp_index.read_indexed_act(db, spec.act_key)
    assert read is not None and read.info.version.unverified_since is None
    assert {warning.code for warning in read.warnings} == {"MPZP_INDEX_SERVED"}


def test_failures_must_be_consecutive_a_success_between_them_restarts_the_count(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    source = source_with(spec, LEGNICA)
    index(db, source, spec)
    recheck(db, FrozenSource(), 25)
    recheck(db, FrozenSource(), 50)
    recheck(db, source, 75)  # udany odczyt
    (outcome,) = recheck(db, FrozenSource(), 100)
    assert outcome.consecutive_failures == 1 and outcome.unverified_since is None


def test_a_failed_attempt_counts_as_an_attempt_so_recheck_is_not_repeated_within_24_hours(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    index(db, source_with(spec, LEGNICA), spec)
    assert [item.consecutive_failures for item in recheck(db, FrozenSource(), 25)] == [1]
    assert recheck(db, FrozenSource(), 26) == []  # godzinę po porażce: jeszcze nie ma czego ponawiać
    assert [item.consecutive_failures for item in recheck(db, FrozenSource(), 50)] == [2]


def test_a_changed_document_after_failures_creates_a_new_version_and_clears_the_state(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    index(db, source_with(spec, LEGNICA), spec)
    for hours in (25, 50, 75):
        recheck(db, FrozenSource(), hours)
    changed = source_with(spec, LEGNICA, edit=lambda pages: [*pages, "Strona dodana po zmianie dokumentu."])
    (outcome,) = recheck(db, changed, 100)
    assert outcome.action == "new_version" and outcome.invalidated_reason == "document_changed"
    assert act_row(db, spec.act_key)["unverified_since"] is None
    assert version_statuses(db, spec.act_key) == ["invalidated", "active"]


# --- 2. dzierżawy -------------------------------------------------------------------------------------------------------


def enqueue_many(db: Session, count: int) -> list[ActIndexSpec]:
    repo = PostgresMpzpIndexRepository(db)
    specs = [spec_for(db, "kolejka", f"-{index}") for index in range(count)]
    for position, spec in enumerate(specs):
        for _ in range(position + 1):  # ruch rośnie z numerem: ostatni akt ma największy
            repo.enqueue(spec, "requested", NOW)
    return specs


def claim(session: Session, prefix: str, owner: str, *, limit: int = 2, at: datetime = NOW, ttl: int = 1800) -> list[str]:
    items = PostgresMpzpIndexRepository(session).claim_queue(
        limit, prefix, owner=owner, lease_until=at + timedelta(seconds=ttl), now=at
    )
    return [item.act_key for item in items]


def test_two_claims_take_different_queue_entries_most_requested_first(db: Session) -> None:
    specs = enqueue_many(db, 4)
    with SessionLocal() as other:
        first = claim(db, db.info["teryt"], "A")
        second = claim(other, db.info["teryt"], "B")
        third = claim(other, db.info["teryt"], "B")
    assert first == [specs[3].act_key, specs[2].act_key]
    assert second == [specs[1].act_key, specs[0].act_key]
    assert third == []


def test_claim_skips_rows_locked_by_another_transaction_instead_of_waiting(db: Session) -> None:
    specs = enqueue_many(db, 3)
    with SessionLocal() as locker, SessionLocal() as other:
        locker.execute(text("SELECT id FROM mpzp_index_queue WHERE act_key = :k FOR UPDATE"), {"k": specs[2].act_key})  # bez commitu
        other.execute(text("SET lock_timeout = '3s'"))
        claimed = claim(other, db.info["teryt"], "B", limit=3)
        locker.rollback()
    assert claimed == [specs[1].act_key, specs[0].act_key]


def test_an_expired_lease_can_be_taken_over_but_a_live_one_cannot(db: Session) -> None:
    (spec,) = enqueue_many(db, 1)
    assert claim(db, db.info["teryt"], "A", ttl=1800) == [spec.act_key]
    assert claim(db, db.info["teryt"], "B", at=NOW + timedelta(minutes=29)) == []
    assert claim(db, db.info["teryt"], "B", at=NOW + timedelta(minutes=31)) == [spec.act_key]  # proces A padł


def test_finish_with_a_foreign_lease_does_nothing(db: Session) -> None:
    (spec,) = enqueue_many(db, 1)
    repo = PostgresMpzpIndexRepository(db)
    claim(db, db.info["teryt"], "A")
    assert repo.finish_queue(spec.act_key, ok=True, error=None, now=NOW, owner="B") is False
    assert repo.queue_lease(spec.act_key)[0] == "A"
    assert repo.finish_queue(spec.act_key, ok=True, error=None, now=NOW, owner="A") is True
    assert repo.queue_lease(spec.act_key) == (None, None)  # wpis zakończony, nie oczekuje


def test_recheck_claims_are_disjoint_and_respect_live_leases(db: Session) -> None:
    repo = PostgresMpzpIndexRepository(db)
    specs = [spec_for(db, "akt", f"-{index}") for index in range(3)]
    for spec in specs:
        repo.upsert_act(spec, NOW)
    older = NOW + timedelta(hours=1)
    with SessionLocal() as other:
        first = repo.claim_acts_for_recheck(older, 2, db.info["teryt"], owner="A", lease_until=NOW + timedelta(minutes=30), now=NOW)
        second = PostgresMpzpIndexRepository(other).claim_acts_for_recheck(
            older, 5, db.info["teryt"], owner="B", lease_until=NOW + timedelta(minutes=30), now=NOW
        )
    assert len(first) == 2 and len(second) == 1
    assert {item.act_key for item in first}.isdisjoint({item.act_key for item in second})


def test_drain_hands_back_an_act_that_recheck_holds_and_processes_it_later(db: Session) -> None:
    spec = spec_for(db, CZARNY_BOR)
    source = source_with(spec, CZARNY_BOR)
    repo = PostgresMpzpIndexRepository(db)
    repo.enqueue(spec, "requested", NOW)
    assert repo.lease_act(spec, "recheck-proces", NOW + timedelta(minutes=30), NOW) is not None
    (skipped,) = drain(db, source, lease_owner="drain-proces")
    assert skipped.action == "skipped_leased" and source.fetches == []
    assert repo.queue_lease(spec.act_key) == (None, None) and [item.act_key for item in repo.pending_queue(10, db.info["teryt"])] == [spec.act_key]
    act_id = repo.get_act(spec.act_key)
    assert act_id is not None
    repo.release_act(act_id.id, "recheck-proces")
    (done,) = drain(db, source, lease_owner="drain-proces")
    assert done.action == "new_act" and repo.act_lease(spec.act_key) == (None, None)
    assert repo.pending_queue(10, db.info["teryt"]) == []


def test_two_parallel_drains_index_each_act_exactly_once(db: Session) -> None:
    source = FrozenSource()
    specs = [spec_for(db, CZARNY_BOR, f"-{index}") for index in range(3)]
    repo = PostgresMpzpIndexRepository(db)
    for spec in specs:
        source.register(spec.document_url, CZARNY_BOR)
        repo.enqueue(spec, "requested", NOW)
    teryt = db.info["teryt"]

    def worker(name: str) -> list[mpzp_index.IndexOutcome]:
        async def go() -> list[mpzp_index.IndexOutcome]:
            with SessionLocal() as session:
                return await mpzp_index.drain_queue(
                    session, limit=2, teryt_prefix=teryt, fetcher=source.fetch, now=NOW, lease_owner=name
                )

        return asyncio.run(go())

    with frozen_extraction(), ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result() for future in [pool.submit(worker, "A"), pool.submit(worker, "B")]]
    outcomes = [item for result in results for item in result]
    assert sorted(item.act_key for item in outcomes if item.action == "new_act") == sorted(spec.act_key for spec in specs)
    assert sorted(source.fetches) == sorted(spec.document_url for spec in specs)  # każdy dokument pobrany raz
    assert repo.pending_queue(10, teryt) == []


# --- 3. lister aktów gminy z RU ------------------------------------------------------------------------------------------


@pytest.fixture()
def ru_cleanup() -> Iterator[None]:
    def clean() -> None:
        with SessionLocal() as session:
            session.execute(text("DELETE FROM mpzp_index_queue WHERE teryt = '246101'"))
            session.execute(text("DELETE FROM mpzp_index_acts WHERE teryt = '246101'"))
            session.commit()

    clean()
    yield
    clean()


def list_from_ru(slug: str, teryt: str) -> tuple[mpzp_index_lister.MunicipalityListing, list[httpx.Request]]:
    with respx.mock(assert_all_called=False) as router:
        mount_case(router, slug)
        listing = asyncio.run(mpzp_index_lister.list_municipality_acts(teryt, source=adapter(), as_of=AS_OF))
        return listing, [call.request for call in router.calls]


def test_lister_returns_the_binding_act_of_the_municipality_with_its_document_link() -> None:
    listing, requests = list_from_ru(BIELSKO, "246101")
    assert listing.ok and listing.error_code is None and len(listing.specs) == 1
    (spec,) = listing.specs
    assert spec.document_url == BIELSKO_TEXT and spec.teryt == "246101"
    assert spec.act_key == "LIII/749/1998"  # ten sam klucz co ``bounded_act_identifier(plan_id, url)`` w analizie
    assert spec.ru_identifier == "PL.ZIPPZP.2617/246101-MPZP/006_G_1-2"
    assert [item.identifier for item in spec.amending_documents] == ["XLIV/1038/2022"]
    assert listing.stats["found"] == 1 and listing.stats["in_force"] == 1 and listing.stats["listed"] == 1
    # zapytanie idzie z filtrem po przestrzeni nazw TERYT, bez bbox działki
    first = requests[0].url.params
    assert "bbox" not in first and "246101-MPZP" in first["filter"] and first["typeNames"].endswith("AktPlanowaniaPrzestrzennego")


@pytest.mark.parametrize(("slug", "teryt", "skipped_key"), [(KRAKOW_DRAFT, "126101", "skipped_not_yet_binding"), (GORA_KALWARIA, "141801", "skipped_not_yet_binding")])
def test_lister_skips_drafts_and_counts_them(slug: str, teryt: str, skipped_key: str) -> None:
    listing, _requests = list_from_ru(slug, teryt)
    assert listing.ok and listing.specs == ()
    assert listing.stats["found"] == 1 and listing.stats[skipped_key] == 1 and listing.stats["in_force"] == 0


def test_lister_drops_acts_of_other_municipalities_and_flags_the_ignored_filter() -> None:
    with respx.mock(assert_all_called=False) as router:
        mount_case(router, GORA_KALWARIA)  # serwer „ignoruje filtr” i zwraca akt innej gminy
        response = adapter().fetch_municipality_acts("246101")
    assert response.acts == () and RU_FILTER_IGNORED in response.issues and response.error_code is None


def test_lister_error_is_not_an_empty_municipality() -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get(WFS_URL).mock(return_value=httpx.Response(503, content=b"unavailable"))
        listing = asyncio.run(mpzp_index_lister.list_municipality_acts("246101", source=adapter(), as_of=AS_OF))
    assert listing.error_code == RU_TRANSPORT_ERROR and not listing.ok and listing.specs == ()
    payload = mpzp_index_lister.listing_payload(listing, None)
    assert payload["error"]["code"] == RU_TRANSPORT_ERROR and payload["complete"] is False


def test_lister_without_the_source_reports_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.modules.planning.composition.ru_mpzp_acts_source", lambda *args, **kwargs: None)
    listing = asyncio.run(mpzp_index_lister.list_municipality_acts("246101", as_of=AS_OF))
    assert listing.error_code == "MPZP_RU_SOURCE_UNAVAILABLE" and not listing.ok


def test_enqueue_adds_acts_once_and_skips_those_already_indexed(db: Session, ru_cleanup: None) -> None:
    listing, _ = list_from_ru(BIELSKO, "246101")
    repo = PostgresMpzpIndexRepository(db)
    first = mpzp_index_lister.enqueue_listing(db, listing, now=NOW)
    second = mpzp_index_lister.enqueue_listing(db, listing, now=NOW)
    assert (first.queued, first.already_queued, first.already_indexed) == (1, 0, 0)
    assert (second.queued, second.already_queued, second.already_indexed) == (0, 1, 0)
    (item,) = repo.pending_queue(10, "246101")
    assert item.reason == "ru_listing" and item.spec.document_url == BIELSKO_TEXT and item.request_count == 2

    source = FrozenSource()
    source.register(BIELSKO_TEXT, CZARNY_BOR)
    with frozen_extraction():
        (done,) = asyncio.run(mpzp_index.drain_queue(db, teryt_prefix="246101", fetcher=source.fetch, now=NOW))
    assert done.action == "new_act"
    third = mpzp_index_lister.enqueue_listing(db, listing, now=NOW)
    assert (third.queued, third.already_indexed) == (0, 1)


def test_cli_lists_a_municipality_into_the_queue_and_dry_run_does_not(db: Session, ru_cleanup: None) -> None:
    with respx.mock(assert_all_called=False) as router:
        mount_case(router, BIELSKO)
        code, payload = mpzp_index_cli.run(["index", "--teryt", "246101", "--dry-run"], session_factory=SessionLocal, ru_source=adapter())
        assert code == 0 and payload["dry_run"] is True and "queue" not in payload and len(payload["acts"]) == 1
        assert PostgresMpzpIndexRepository(db).pending_queue(10, "246101") == []
        code, payload = mpzp_index_cli.run(["index", "--teryt", "246101"], session_factory=SessionLocal, ru_source=adapter())
    assert code == 0 and payload["queue"] == {"queued": 1, "already_queued": 0, "already_indexed": 0}
    assert payload["acts"][0]["document_url"] == BIELSKO_TEXT
    assert [item.reason for item in PostgresMpzpIndexRepository(db).pending_queue(10, "246101")] == ["ru_listing"]


def test_cli_listing_error_has_exit_code_1_and_queues_nothing(db: Session, ru_cleanup: None) -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get(WFS_URL).mock(return_value=httpx.Response(503, content=b"unavailable"))
        code, payload = mpzp_index_cli.run(["index", "--teryt", "246101"], session_factory=SessionLocal, ru_source=adapter())
    assert code == 1 and payload["error"]["code"] == RU_TRANSPORT_ERROR and "queue" not in payload


@pytest.mark.parametrize("argv", [["index"], ["index", "--teryt", "1261059"], ["index", "--teryt", "12610"], ["index", "--act-key", "x"]])
def test_cli_index_requires_a_six_digit_teryt_or_an_act(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        mpzp_index_cli.run(argv, session_factory=SessionLocal)
    assert raised.value.code == 2


def test_cli_stats_reports_queue_leases_and_operational_counters(db: Session) -> None:
    (spec,) = enqueue_many(db, 1)
    claim(db, db.info["teryt"], "A")
    code, payload = mpzp_index_cli.run(["stats"], session_factory=SessionLocal)
    assert code == 0 and payload["queue_leased"] >= 1 and payload["queue"]["pending"] >= 1
    assert {"review_counts", "acts", "versions_unverified", "skipped_symbols", "reviews_carried", "acts_failing"} <= set(payload)
    assert spec.act_key


# --- 4. przeniesienie przeglądów na nową wersję aktu ------------------------------------------------------------------


def value_of(db: Session, version_id: int, symbol: str, parameter: str) -> Any:
    db.rollback()
    zone = next(item for item in PostgresMpzpIndexRepository(db).zones(version_id) if item.zone_symbol == symbol)
    return next(value for value in zone.values if value.parameter_name == parameter)


def add_page(pages: list[str]) -> list[str]:
    return [*pages, "Strona informacyjna dodana po zmianie dokumentu."]


def test_review_moves_to_the_new_version_when_the_reading_is_identical(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    first = index(db, source_with(spec, LEGNICA), spec)
    old_approved = value_of(db, first.version_id or 0, "1MW", "max_intensity")
    old_corrected = value_of(db, first.version_id or 0, "1MN", "max_intensity")
    mpzp_index.review_value(db, old_approved.id, action="approve", actor="anna", reason="zgodne z cytatem", now=NOW)
    mpzp_index.review_value(db, old_corrected.id, action="correct", actor="jan", reason="OCR przekręcił liczbę", correction={"normalized_value": 1.1}, now=NOW)

    second = index(db, source_with(spec, LEGNICA, edit=add_page), spec, at=NOW + timedelta(days=1))
    assert second.action == "new_version" and second.reviews_carried == 2 and second.reviews_not_carried == 0

    approved = value_of(db, second.version_id or 0, "1MW", "max_intensity")
    assert approved.review_status == "reviewed" and approved.carried_from_value_id == old_approved.id
    assert (approved.reviewed_by, approved.review_reason) == ("anna", "zgodne z cytatem") and approved.correction is None
    corrected = value_of(db, second.version_id or 0, "1MN", "max_intensity")
    assert corrected.review_status == "reviewed" and corrected.carried_from_value_id == old_corrected.id
    assert corrected.correction == {"normalized_value": 1.1} and corrected.payload["normalized_value"] == old_corrected.payload["normalized_value"]

    repo = PostgresMpzpIndexRepository(db)
    (event,) = repo.review_events(approved.id)
    assert (event["action"], event["actor"], event["from_status"], event["to_status"]) == ("carry", "system", "auto", "reviewed")
    assert f"wartość #{old_approved.id}" in event["reason"] and "anna" in event["reason"] and "zgodne z cytatem" in event["reason"]
    assert event["correction"] is None and repo.review_events(corrected.id)[0]["correction"] == {"normalized_value": 1.1}
    # nieprzejrzane wartości zostają przy statusie początkowym
    untouched = [
        value for zone in repo.zones(second.version_id or 0) for value in zone.values if value.id not in {approved.id, corrected.id}
    ]
    assert untouched and all(value.carried_from_value_id is None and value.review_status in {"auto", "needs_review"} for value in untouched)

    read = mpzp_index.read_indexed_act(db, spec.act_key)
    assert read is not None
    served = next(p for zone in read.parsed.zones if zone.zone_symbol == "1MN" for p in zone.parameters if p.name == "max_intensity")
    assert served.normalized_value == 1.1  # poprawka recenzenta obowiązuje w nowej wersji
    refs = [ref for group in read.info.refs.values() for ref in group if ref.review_carried_from is not None]
    assert {ref.review_carried_from for ref in refs} == {old_approved.id, old_corrected.id}
    assert all(ref.review_status == "reviewed" for ref in refs)


def test_whitespace_only_change_of_the_source_keeps_the_decision(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    first = index(db, source_with(spec, LEGNICA), spec)
    old = value_of(db, first.version_id or 0, "1MN", "max_intensity")
    mpzp_index.review_value(db, old.id, action="approve", actor="anna", reason="zgodne z cytatem", now=NOW)
    respaced = source_with(spec, LEGNICA, edit=lambda pages: [page.replace("§ 3.", "§  3.").replace("Dla terenu", "Dla\n terenu") for page in pages])
    second = index(db, respaced, spec, at=NOW + timedelta(days=1))
    assert second.action == "new_version" and second.reviews_carried >= 1
    assert value_of(db, second.version_id or 0, "1MN", "max_intensity").carried_from_value_id == old.id


def test_review_does_not_move_when_the_value_changed_and_the_value_returns_to_the_queue(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    first = index(db, source_with(spec, LEGNICA), spec)
    changed_old = value_of(db, first.version_id or 0, "1MW", "max_intensity")  # 1,25 → 1,40 w nowej wersji
    steady_old = value_of(db, first.version_id or 0, "1MN", "max_intensity")
    for item in (changed_old, steady_old):
        mpzp_index.review_value(db, item.id, action="approve", actor="anna", reason="zgodne z cytatem", now=NOW)

    edit = lambda pages: [page.replace("0,40 – 1,25", "0,40 – 1,40", 1) for page in pages]  # noqa: E731
    second = index(db, source_with(spec, LEGNICA, edit=edit), spec, at=NOW + timedelta(days=1))
    assert second.reviews_not_carried == 1 and second.reviews_carried >= 1

    denied = value_of(db, second.version_id or 0, "1MW", "max_intensity")
    assert denied.payload["normalized_value"] == 1.4
    assert denied.review_status == "needs_review" and "review_not_carried" in denied.review_flags and denied.carried_from_value_id is None
    (event,) = PostgresMpzpIndexRepository(db).review_events(denied.id)
    assert (event["action"], event["actor"], event["to_status"]) == ("carry_denied", "system", "needs_review")
    assert "wartością" in event["reason"] and f"wartość #{changed_old.id}" in event["reason"]
    queue = PostgresMpzpIndexRepository(db).review_queue(limit=500, teryt_prefix=db.info["teryt"])
    assert denied.id in [entry.value_id for entry in queue]
    assert value_of(db, second.version_id or 0, "1MN", "max_intensity").carried_from_value_id == steady_old.id
    # decyzja źródłowa zostaje nietknięta w unieważnionej wersji
    assert value_of(db, first.version_id or 0, "1MW", "max_intensity").review_status == "reviewed"


def test_rejected_values_are_not_carried_and_get_no_journal_entry(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    first = index(db, source_with(spec, LEGNICA), spec)
    old = value_of(db, first.version_id or 0, "1MN", "max_intensity")
    mpzp_index.review_value(db, old.id, action="reject", actor="anna", reason="to nie parametr strefy", now=NOW)
    second = index(db, source_with(spec, LEGNICA, edit=add_page), spec, at=NOW + timedelta(days=1))
    assert second.reviews_carried == 0 and second.reviews_not_carried == 0
    new = value_of(db, second.version_id or 0, "1MN", "max_intensity")
    assert new.review_status in {"auto", "needs_review"} and PostgresMpzpIndexRepository(db).review_events(new.id) == []


# --- 5. fałszywe symbole w indeksie ---------------------------------------------------------------------------------------


FAKE_LEGNICA = {"1KD", "2KD", "3KD", "L1/2", "D1/2"}


def stored_symbols(db: Session, version_id: int) -> set[str]:
    db.rollback()
    return {zone.zone_symbol for zone in PostgresMpzpIndexRepository(db).zones(version_id)}


def test_index_keeps_whole_symbols_and_skips_fragments_with_a_counter(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    outcome = index(db, source_with(spec, LEGNICA), spec)
    symbols = stored_symbols(db, outcome.version_id or 0)
    assert {"1MW", "1MN", "1E", "1KDL1/2", "2KDL1/2", "3KDD1/2", "1KDW"} <= symbols and not symbols & FAKE_LEGNICA
    assert outcome.skipped_symbols == 5 and set(outcome.skipped_symbol_list) == FAKE_LEGNICA
    repo = PostgresMpzpIndexRepository(db)
    stored = repo.skipped_symbols(outcome.version_id or 0)
    assert {item["symbol"] for item in stored} == FAKE_LEGNICA and {item["reason"] for item in stored} == {"fragment_of_compound_symbol"}
    assert repo.stats()["skipped_symbols"] >= 5


def test_analysis_asking_for_a_whole_symbol_is_served_and_for_a_fragment_falls_back_to_the_request_path(db: Session) -> None:
    spec = spec_for(db, LEGNICA)
    index(db, source_with(spec, LEGNICA), spec)
    assert mpzp_index.read_indexed_act(db, spec.act_key, ["1KD L1/2", "1KDW"]) is not None  # zapis ze spacją = ten sam symbol
    assert mpzp_index.read_indexed_act(db, spec.act_key, ["L1/2"]) is None  # fragment: pudło → tor w żądaniu + kolejka


def test_symbol_requested_by_the_analysis_is_kept_even_if_it_looks_like_a_fragment(db: Session) -> None:
    spec = spec_for(db, LEGNICA, symbols_hint=("L1/2",))
    outcome = index(db, source_with(spec, LEGNICA), spec)
    symbols = stored_symbols(db, outcome.version_id or 0)
    assert "L1/2" in symbols and "1KD" not in symbols and outcome.skipped_symbols == 4


def test_documents_without_fragments_have_no_skipped_symbols(db: Session) -> None:
    spec = spec_for(db, CZARNY_BOR)
    outcome = index(db, source_with(spec, CZARNY_BOR), spec)
    assert outcome.skipped_symbols == 0 and PostgresMpzpIndexRepository(db).skipped_symbols(outcome.version_id or 0) == []
