"""Kolejka i worker analiz asynchronicznych (#338, ADR-045): postęp per sekcja, dzierżawa, anulowanie, awarie i restart workera.

Kolejka działa na prawdziwym PostgreSQL (``FOR UPDATE SKIP LOCKED``); analizę podmienia atrapa ``runner`` (zdarzenia etapów
i wyniki cząstkowe zgłasza przez ``stage``/``publish_partial``, tak jak orkiestrator). Pełny przepływ na zamrożonych odpowiedziach
źródeł: ``tests/test_analysis_jobs_api.py``.
"""

from __future__ import annotations

import asyncio
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from app.core import access_control, metrics
from app.core.progress import bind_progress, publish_partial, unbind_progress
from app.core.settings import settings
from app.core.timing import stage
from app.db.session import SessionLocal
from app.modules.analysis.application.jobs import (
    ERROR_QUEUE_TIMEOUT,
    ERROR_WORKER_LOST,
    SECTION_KEYS,
    ClaimedAnalysisJob,
    JobProgress,
)
from app.modules.analysis.worker import AnalysisWorker, WorkerConfig
from app.modules.analysis.infrastructure.job_store import SqlAnalysisJobStore
from app.modules.analysis.worker_runtime import classify_error, start_metrics_server
from app.services.initiation import AddressNotFoundError
from app.services.uldk import ParcelNotFoundError

pytestmark = pytest.mark.integration

REQUEST = {"method": "parcel_id", "parcel_identifier": "146510_8.0502.1/3"}
FAST = WorkerConfig(concurrency=2, poll_seconds=0.05, tick_seconds=0.05, lease_seconds=5.0)


@pytest.fixture(autouse=True)
def _clean_jobs() -> Iterator[None]:
    def wipe() -> None:
        with SessionLocal() as db:
            db.execute(text("DELETE FROM analysis_jobs"))
            db.commit()

    wipe()
    yield
    wipe()


@pytest.fixture
def store() -> SqlAnalysisJobStore:
    return SqlAnalysisJobStore(SessionLocal, queue_timeout_seconds=300.0)


def _enqueue(store: SqlAnalysisJobStore, *, max_attempts: int = 2, request_id: str | None = "req-12345678") -> str:
    return store.enqueue(REQUEST, force_refresh=False, request_id=request_id, max_attempts=max_attempts)


def _row(job_id: str) -> dict:
    with SessionLocal() as db:
        return dict(db.execute(text("SELECT * FROM analysis_jobs WHERE id = :id"), {"id": job_id}).mappings().one())


def _expire_lease(job_id: str) -> None:
    with SessionLocal() as db:
        db.execute(text("UPDATE analysis_jobs SET lease_until = now() - interval '1 second' WHERE id = :id"), {"id": job_id})
        db.commit()


async def _wait_for(predicate: Callable[[], bool], timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if await asyncio.to_thread(predicate):
            return
        await asyncio.sleep(0.05)
    raise AssertionError("warunek nie został spełniony w czasie")


def _worker(
    store: SqlAnalysisJobStore,
    runner: Callable[[ClaimedAnalysisJob], Awaitable[int | None]],
    config: WorkerConfig = FAST,
    worker_id: str | None = None,
) -> AnalysisWorker:
    return AnalysisWorker(store, runner, classify_error, config, worker_id=worker_id)


async def _run_worker(worker: AnalysisWorker) -> tuple[asyncio.Event, asyncio.Task[None]]:
    stop = asyncio.Event()
    return stop, asyncio.create_task(worker.run(stop))


# --- postęp per sekcja ---------------------------------------------------------------------------------------------


def test_sections_follow_orchestrator_stages_and_publish_partials() -> None:
    progress = JobProgress()
    token = bind_progress(progress)
    try:
        sections, _, first = progress.take_snapshot() or ({}, {}, None)
        assert [s for s in sections] == list(SECTION_KEYS) and first is None
        assert {s["status"] for s in sections.values()} == {"pending"}
        with stage("geometry"):
            running = progress.take_snapshot()
            assert running is not None and running[0]["parcel"]["status"] == "running"
            publish_partial("parcel", lambda: {"parcel": {"parcel_identifier": "x"}})
        sections, partials, first = progress.take_snapshot() or ({}, {}, None)
        assert sections["parcel"]["status"] == "done" and sections["parcel"]["finished_at"]
        assert partials == {"parcel": {"parcel": {"parcel_identifier": "x"}}} and first is not None
        assert progress.take_snapshot() is None  # bez zmian — nic do zapisu
        assert progress.take_snapshot(force=True) is not None
    finally:
        unbind_progress(token)


def test_mpzp_section_needs_every_required_group_and_accepts_the_paused_path() -> None:
    progress = JobProgress()
    token = bind_progress(progress)
    try:
        for name in ("mpzp_vector_local", "mpzp_discovery_kimpzp"):
            with stage(name):
                pass
        assert (progress.take_snapshot() or ({"mpzp": {}},))[0]["mpzp"]["status"] == "running"  # brak etapu stref
        with stage("mpzp_document_pin"):  # ścieżka analizy wstrzymanej nie liczy stref
            pass
        assert (progress.take_snapshot() or ({"mpzp": {}},))[0]["mpzp"]["status"] == "done"
    finally:
        unbind_progress(token)


def test_failed_stage_does_not_complete_a_section_and_finish_marks_running_sections() -> None:
    progress = JobProgress()
    token = bind_progress(progress)
    try:
        with pytest.raises(RuntimeError):
            with stage("pog_total"):
                raise RuntimeError("awaria etapu")
        snapshot = progress.take_snapshot()
        assert snapshot is not None and snapshot[0]["pog"]["status"] == "running"
        progress.finish("failed")
        snapshot = progress.take_snapshot()
        assert snapshot is not None
        statuses = {key: value["status"] for key, value in snapshot[0].items()}
        assert statuses["pog"] == "failed" and statuses["parcel"] == "pending"
    finally:
        unbind_progress(token)


def test_finish_succeeded_completes_all_sections_and_cancelled_marks_running() -> None:
    done = JobProgress()
    done.finish("succeeded")
    snapshot = done.take_snapshot()
    assert snapshot is not None and {v["status"] for v in snapshot[0].values()} == {"done"} and snapshot[2] is not None
    cancelled = JobProgress()
    cancelled.stage_started("geometry")
    cancelled.finish("cancelled")
    snapshot = cancelled.take_snapshot()
    assert snapshot is not None and snapshot[0]["parcel"]["status"] == "cancelled"


def test_progress_is_visible_from_worker_threads_and_concurrent_tasks() -> None:
    progress = JobProgress()

    async def scenario() -> None:
        token = bind_progress(progress)
        try:
            async def timed(name: str) -> None:
                with stage(name):
                    await asyncio.to_thread(time.sleep, 0.05)

            await asyncio.gather(timed("context_gather"), timed("egib"), timed("bdot_context_local"))
        finally:
            unbind_progress(token)

    asyncio.run(scenario())
    snapshot = progress.take_snapshot()
    assert snapshot is not None
    assert snapshot[0]["environment"]["status"] == "done" and snapshot[0]["local_context"]["status"] == "done"


def test_publish_partial_without_a_sink_does_not_build_the_payload() -> None:
    called = []
    publish_partial("parcel", lambda: called.append(1) or {})
    assert called == []


def test_a_failing_partial_builder_never_breaks_the_analysis() -> None:
    progress = JobProgress()
    token = bind_progress(progress)
    try:
        publish_partial("parcel", lambda: (_ for _ in ()).throw(ValueError("boom")))  # nie rzuca
    finally:
        unbind_progress(token)


# --- kolejka: SKIP LOCKED, dzierżawa, ogrodzenie ---------------------------------------------------------------------


def test_parallel_claims_never_hand_out_the_same_job(store: SqlAnalysisJobStore) -> None:
    ids = {_enqueue(store) for _ in range(6)}
    barrier = threading.Barrier(6)

    def claim(index: int) -> str | None:
        barrier.wait()
        job = store.claim_next(worker_id=f"w{index}", lease_seconds=30)
        return job.job_id if job else None

    with ThreadPoolExecutor(max_workers=6) as pool:
        claimed = list(pool.map(claim, range(6)))
    assert sorted(c for c in claimed if c) == sorted(ids)
    assert store.claim_next(worker_id="w9", lease_seconds=30) is None


def test_claim_is_fifo_and_carries_the_request(store: SqlAnalysisJobStore) -> None:
    first, second = _enqueue(store), _enqueue(store)
    job = store.claim_next(worker_id="w", lease_seconds=30)
    assert job is not None and job.job_id == first and job.request == REQUEST and job.attempt == 1
    assert job.request_id == "req-12345678" and job.force_refresh is False
    nxt = store.claim_next(worker_id="w", lease_seconds=30)
    assert nxt is not None and nxt.job_id == second


def test_expired_lease_returns_the_job_for_another_attempt_and_resets_progress(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store)
    dead = store.claim_next(worker_id="dead", lease_seconds=30)
    assert dead is not None
    progress = JobProgress()
    progress.stage_started("geometry")
    assert store.tick(dead, worker_id="dead", lease_seconds=30, snapshot=progress.take_snapshot()).alive
    assert store.claim_next(worker_id="other", lease_seconds=30) is None  # dzierżawa jeszcze ważna
    _expire_lease(job_id)
    again = store.claim_next(worker_id="other", lease_seconds=30)
    assert again is not None and again.job_id == job_id and again.attempt == 2
    row = _row(job_id)
    assert row["worker_id"] == "other" and row["sections"]["parcel"]["status"] == "pending"


def test_stale_worker_is_fenced_off_after_its_job_was_taken_over(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store)
    old = store.claim_next(worker_id="old", lease_seconds=30)
    assert old is not None
    _expire_lease(job_id)
    new = store.claim_next(worker_id="new", lease_seconds=30)
    assert new is not None
    snapshot = JobProgress().take_snapshot(force=True)
    assert snapshot is not None
    assert store.tick(old, worker_id="old", lease_seconds=30, snapshot=snapshot).alive is False
    assert store.check(old, worker_id="old").alive is False
    assert store.complete(old, worker_id="old", analysis_id=None, snapshot=snapshot) is False
    assert _row(job_id)["status"] == "running"
    assert store.complete(new, worker_id="new", analysis_id=None, snapshot=snapshot) is True


def test_job_whose_attempts_are_exhausted_fails_with_worker_lost(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store, max_attempts=1)
    assert store.claim_next(worker_id="dead", lease_seconds=30) is not None
    _expire_lease(job_id)
    assert store.claim_next(worker_id="other", lease_seconds=30) is None
    row = _row(job_id)
    assert row["status"] == "failed" and row["error_code"] == ERROR_WORKER_LOST and row["finished_at"] is not None
    assert row["error_status"] == 503 and row["error_detail"]


def test_release_hands_the_job_back_without_using_an_attempt(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store, max_attempts=1)
    job = store.claim_next(worker_id="w", lease_seconds=30)
    assert job is not None and store.release(job, worker_id="w")
    row = _row(job_id)
    assert row["status"] == "queued" and row["attempts"] == 0 and row["worker_id"] is None
    again = store.claim_next(worker_id="w2", lease_seconds=30)
    assert again is not None and again.attempt == 1


def test_cancel_queued_is_immediate_running_sets_a_flag_and_finished_is_untouched(store: SqlAnalysisJobStore) -> None:
    queued = _enqueue(store)
    record = store.request_cancel(queued)
    assert record is not None and record.status == "cancelled" and record.finished_at is not None
    assert store.claim_next(worker_id="w", lease_seconds=30) is None

    running_id = _enqueue(store)
    running = store.claim_next(worker_id="w", lease_seconds=30)
    assert running is not None
    flagged = store.request_cancel(running_id)
    assert flagged is not None and flagged.status == "running" and flagged.cancel_requested
    assert store.check(running, worker_id="w").cancel is True
    assert store.request_cancel(running_id).version == flagged.version  # powtórzenie nic nie zmienia

    snapshot = JobProgress().take_snapshot(force=True)
    assert snapshot is not None
    assert store.mark_cancelled(running, worker_id="w", snapshot=snapshot)
    again = store.request_cancel(running_id)
    assert again is not None and again.status == "cancelled"
    assert store.request_cancel("00000000-0000-0000-0000-000000000000") is None
    assert store.request_cancel("not-a-uuid") is None


def test_cancelling_a_running_job_with_a_dead_worker_finishes_it_at_once(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store)
    assert store.claim_next(worker_id="dead", lease_seconds=30) is not None
    _expire_lease(job_id)
    record = store.request_cancel(job_id)
    assert record is not None and record.status == "cancelled"


def test_queued_job_nobody_picked_up_expires_with_a_queue_timeout() -> None:
    impatient = SqlAnalysisJobStore(SessionLocal, queue_timeout_seconds=0.2)
    job_id = _enqueue(impatient)
    assert impatient.get(job_id).status == "queued"  # type: ignore[union-attr]
    time.sleep(0.4)
    record = impatient.get(job_id)
    assert record is not None and record.status == "failed" and record.error_code == ERROR_QUEUE_TIMEOUT
    assert record.error_status == 503


def test_queue_depth_counts_only_active_jobs(store: SqlAnalysisJobStore) -> None:
    first = _enqueue(store)
    _enqueue(store)
    assert store.queue_depth() == 2
    store.request_cancel(first)
    assert store.queue_depth() == 1


# --- worker ----------------------------------------------------------------------------------------------------------


async def test_worker_runs_a_job_to_success_and_records_progress(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store)
    seen: list[ClaimedAnalysisJob] = []

    async def runner(job: ClaimedAnalysisJob) -> int | None:
        seen.append(job)
        with stage("geometry"):
            publish_partial("parcel", lambda: {"parcel": {"parcel_identifier": "146510_8.0502.1/3"}})
        await asyncio.sleep(0.3)  # sekcja pierwsza gotowa, analiza trwa dalej
        with stage("context_gather"):
            await asyncio.sleep(0.1)
        return None

    stop, task = await _run_worker(_worker(store, runner))
    try:
        await _wait_for(lambda: _row(job_id)["status"] == "succeeded")
    finally:
        stop.set()
        await task
    row = _row(job_id)
    assert seen[0].request == REQUEST and seen[0].request_id == "req-12345678"
    assert {section["status"] for section in row["sections"].values()} == {"done"}
    assert row["partials"]["parcel"]["parcel"]["parcel_identifier"] == "146510_8.0502.1/3"
    assert row["first_section_at"] is not None and row["first_section_at"] <= row["finished_at"]
    assert row["version"] >= 3 and row["lease_until"] is None and row["attempts"] == 1


async def test_progress_is_visible_before_the_job_finishes(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store)
    gate = asyncio.Event()

    async def runner(_job: ClaimedAnalysisJob) -> int | None:
        with stage("geometry"):
            publish_partial("parcel", lambda: {"parcel": {"ok": True}})
        await gate.wait()
        return None

    stop, task = await _run_worker(_worker(store, runner))
    try:
        await _wait_for(lambda: _row(job_id)["sections"]["parcel"]["status"] == "done")
        mid = _row(job_id)
        assert mid["status"] == "running" and mid["sections"]["environment"]["status"] == "pending"
        assert mid["partials"]["parcel"] == {"parcel": {"ok": True}}
        gate.set()
        await _wait_for(lambda: _row(job_id)["status"] == "succeeded")
    finally:
        stop.set()
        await task


@pytest.mark.parametrize(
    ("error", "code", "http_status"),
    [
        (ParcelNotFoundError("Nie znaleziono działki."), "PARCEL_NOT_FOUND", 404),
        (AddressNotFoundError("Nie znaleziono adresu."), "ADDRESS_NOT_FOUND", 404),
        (RuntimeError("tajny szczegół SQL"), "INTERNAL_ERROR", 500),
    ],
)
async def test_a_failing_analysis_ends_with_the_error_code_of_the_synchronous_api(
    store: SqlAnalysisJobStore, error: Exception, code: str, http_status: int
) -> None:
    job_id = _enqueue(store)

    async def runner(_job: ClaimedAnalysisJob) -> int | None:
        with stage("geometry"):
            pass
        with stage("context_gather"):
            raise error

    stop, task = await _run_worker(_worker(store, runner))
    try:
        await _wait_for(lambda: _row(job_id)["status"] == "failed")
    finally:
        stop.set()
        await task
    row = _row(job_id)
    assert row["error_code"] == code and row["error_status"] == http_status
    assert "SQL" not in (row["error_detail"] or "")
    assert row["sections"]["parcel"]["status"] == "done" and row["sections"]["environment"]["status"] == "failed"
    assert row["sections"]["pog"]["status"] == "pending"


async def test_cancel_stops_a_running_analysis(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store)
    started, finished = asyncio.Event(), []

    async def runner(_job: ClaimedAnalysisJob) -> int | None:
        started.set()
        try:
            with stage("geometry"):
                await asyncio.sleep(60)
        finally:
            finished.append(True)
        return None

    stop, task = await _run_worker(_worker(store, runner))
    try:
        await started.wait()
        await asyncio.to_thread(store.request_cancel, job_id)
        await _wait_for(lambda: _row(job_id)["status"] == "cancelled")
    finally:
        stop.set()
        await task
    row = _row(job_id)
    assert finished == [True] and row["sections"]["parcel"]["status"] == "cancelled" and row["finished_at"] is not None
    assert row["analysis_id"] is None


async def test_graceful_restart_in_the_middle_of_a_job_does_not_lose_it(store: SqlAnalysisJobStore) -> None:
    """SIGTERM workera: trwająca analiza wraca do kolejki bez zużycia próby, a kolejny worker kończy to samo zadanie."""
    job_id = _enqueue(store, max_attempts=1)
    started = asyncio.Event()

    async def stuck(_job: ClaimedAnalysisJob) -> int | None:
        started.set()
        await asyncio.sleep(60)
        return None

    stop, task = await _run_worker(_worker(store, stuck, worker_id="before-restart"))
    await started.wait()
    stop.set()
    await task
    queued = _row(job_id)
    assert queued["status"] == "queued" and queued["attempts"] == 0 and queued["worker_id"] is None

    async def quick(_job: ClaimedAnalysisJob) -> int | None:
        return None

    stop2, task2 = await _run_worker(_worker(store, quick, worker_id="after-restart"))
    try:
        await _wait_for(lambda: _row(job_id)["status"] == "succeeded")
    finally:
        stop2.set()
        await task2
    assert _row(job_id)["worker_id"] == "after-restart"


async def test_killed_worker_job_is_resumed_after_the_lease_expires(store: SqlAnalysisJobStore) -> None:
    """Zabity proces (SIGKILL) nie zwalnia zadania: po wygaśnięciu dzierżawy kolejny worker wznawia je od początku."""
    job_id = _enqueue(store)
    dead = store.claim_next(worker_id="killed", lease_seconds=0.3)
    assert dead is not None  # worker „zginął” zaraz po odbiorze — nigdy nie przedłużył dzierżawy

    async def runner(_job: ClaimedAnalysisJob) -> int | None:
        with stage("geometry"):
            pass
        return None

    stop, task = await _run_worker(_worker(store, runner, worker_id="survivor"))
    try:
        await _wait_for(lambda: _row(job_id)["status"] == "succeeded")
    finally:
        stop.set()
        await task
    row = _row(job_id)
    assert row["attempts"] == 2 and row["worker_id"] == "survivor" and row["error_code"] is None


async def test_killed_worker_job_fails_with_a_code_when_attempts_run_out(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store, max_attempts=1)
    assert store.claim_next(worker_id="killed", lease_seconds=0.2) is not None

    async def never(_job: ClaimedAnalysisJob) -> int | None:  # pragma: no cover - zadanie nie powinno tu trafić
        raise AssertionError("zadanie z wyczerpanymi próbami nie może być uruchomione")

    stop, task = await _run_worker(_worker(store, never))
    try:
        await _wait_for(lambda: _row(job_id)["status"] == "failed")
    finally:
        stop.set()
        await task
    assert _row(job_id)["error_code"] == ERROR_WORKER_LOST


async def test_worker_that_lost_its_lease_stops_and_never_overwrites_the_new_owner(store: SqlAnalysisJobStore) -> None:
    job_id = _enqueue(store)
    cancelled, started = [], asyncio.Event()

    async def slow(_job: ClaimedAnalysisJob) -> int | None:
        started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        return 123

    # Rzadszy cykl workera "first": jego sprawdzenie dzierżawy blokuje na chwilę wiersz (FOR UPDATE), a ``claim_next`` pomija
    # zablokowane wiersze (SKIP LOCKED) — przy cyklu 50 ms na obciążonej maszynie CI przejęcie prawie zawsze trafiało w blokadę.
    slow_tick = WorkerConfig(concurrency=1, poll_seconds=0.05, tick_seconds=0.5, lease_seconds=5.0)
    stop, task = await _run_worker(_worker(store, slow, slow_tick, worker_id="first"))
    try:
        await started.wait()
        taken = None
        deadline = time.monotonic() + 15.0
        while taken is None and time.monotonic() < deadline:  # "first" może akurat odnowić dzierżawę albo trzymać blokadę — ponów
            await asyncio.to_thread(_expire_lease, job_id)
            taken = await asyncio.to_thread(store.claim_next, worker_id="second", lease_seconds=30)
            if taken is None:
                await asyncio.sleep(0.05)
        assert taken is not None and taken.attempt == 2
        await _wait_for(lambda: bool(cancelled))
    finally:
        stop.set()
        await task
    row = _row(job_id)
    assert row["worker_id"] == "second" and row["status"] == "running" and row["analysis_id"] is None


async def test_each_job_is_processed_exactly_once_by_competing_workers(store: SqlAnalysisJobStore) -> None:
    ids = {_enqueue(store) for _ in range(8)}
    counts: dict[str, int] = {}

    async def runner(job: ClaimedAnalysisJob) -> int | None:
        counts[job.job_id] = counts.get(job.job_id, 0) + 1
        await asyncio.sleep(0.05)
        return None

    one, two = _worker(store, runner, worker_id="a"), _worker(store, runner, worker_id="b")
    stop_a, task_a = await _run_worker(one)
    stop_b, task_b = await _run_worker(two)
    try:
        await _wait_for(lambda: all(_row(i)["status"] == "succeeded" for i in ids))
    finally:
        stop_a.set()
        stop_b.set()
        await asyncio.gather(task_a, task_b)
    assert counts == {job_id: 1 for job_id in ids}


async def test_worker_metrics_record_outcomes_and_time_to_first_section(store: SqlAnalysisJobStore) -> None:
    def total(outcome: str) -> float:
        return metrics.registry.get_sample_value("dzialki_analysis_jobs_total", {"outcome": outcome}) or 0.0

    def first_count() -> float:
        return metrics.registry.get_sample_value("dzialki_analysis_first_section_seconds_count") or 0.0

    before_ok, before_first = total("succeeded"), first_count()
    job_id = _enqueue(store)

    async def runner(_job: ClaimedAnalysisJob) -> int | None:
        with stage("geometry"):
            pass
        await asyncio.sleep(0.2)
        return None

    stop, task = await _run_worker(_worker(store, runner))
    try:
        await _wait_for(lambda: _row(job_id)["status"] == "succeeded")
    finally:
        stop.set()
        await task
    assert total("succeeded") == before_ok + 1
    assert first_count() == before_first + 1  # dokładnie raz na zadanie


# --- tokeny, błędy, metryki procesu ----------------------------------------------------------------------------------


def test_job_token_is_bound_to_the_job_and_distinct_from_analysis_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    job_a, job_b = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    token, exp = access_control.make_job_token(job_a)
    assert access_control.ensure_job_access(job_a, token) == exp
    for wrong in (job_b, "33333333-3333-4333-8333-333333333333"):
        with pytest.raises(Exception) as excinfo:
            access_control.ensure_job_access(wrong, token)
        assert getattr(excinfo.value, "status_code", None) == 403
    analysis_token = access_control.make_analysis_token(7)
    with pytest.raises(Exception):
        access_control.ensure_job_access(job_a, analysis_token)
    assert access_control.check_analysis_token(7, token).valid is False  # token zadania nie otwiera analizy
    with pytest.raises(Exception):
        access_control.ensure_job_access(job_a, None, "")
    real_now = access_control._now
    monkeypatch.setattr(access_control, "_now", lambda: real_now() + settings.analysis_job_token_ttl_seconds + 5)
    with pytest.raises(Exception):
        access_control.ensure_job_access(job_a, token)


def test_describe_exception_matches_the_http_handlers() -> None:
    assert classify_error(ParcelNotFoundError("brak")).code == "PARCEL_NOT_FOUND"
    failure = classify_error(RuntimeError("sekret"))
    assert (failure.code, failure.http_status) == ("INTERNAL_ERROR", 500) and "sekret" not in failure.detail


def test_worker_metrics_endpoint_requires_the_bearer_token() -> None:
    server = start_metrics_server(0, "t" * 20)
    try:
        port = server.server_address[1]
        url = f"http://127.0.0.1:{port}/metrics"
        with pytest.raises(urllib.error.HTTPError) as denied:
            urllib.request.urlopen(url, timeout=3)
        assert denied.value.code == 401
        request = urllib.request.Request(url, headers={"Authorization": "Bearer " + "t" * 20})
        body = urllib.request.urlopen(request, timeout=3).read().decode()
        assert "dzialki_analysis_jobs_total" in body and "dzialki_analysis_first_section_seconds" in body
        with pytest.raises(urllib.error.HTTPError) as missing:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/other", timeout=3)
        assert missing.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
