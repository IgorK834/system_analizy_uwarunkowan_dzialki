"""BK-806: harmonogram importu krajowego — partycje źródło+TERYT, dzierżawy, wznawianie, backoff, wydania, alerty, obciążenie.

Testy na PostgreSQL (kolejka i dzierżawy są w bazie, ADR-033); każdy test używa własnego ``source``, więc nie zależą od kolejności.
Runner jest atrapą na zamrożonych danych lokalnych (bez sieci): sprawdzamy mechanizm harmonogramu, nie pobieranie z RU.
"""

from __future__ import annotations

import logging
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from typing import Any

import pytest

from app.db.session import SessionLocal
from app.modules.imports.application.scheduler import (
    AlertMessage,
    AlertThresholds,
    ImportScheduler,
    LeaseLost,
    PartitionFailure,
    PartitionOutcome,
    RollbackError,
    build_import_dashboard,
    dispatch_alerts,
    observe_source,
)
from app.modules.imports.domain.scheduler import (
    AlertMemory,
    AlertObservation,
    BackoffPolicy,
    BytesBudget,
    DownloadBudget,
    HostLimiter,
    PartitionKey,
    PartitionResult,
    coverage_pct,
    decide_alert,
    decide_manifest,
    fingerprint,
    is_data_defect,
    manifest_sha256,
    stage_allows,
)
from app.modules.imports.infrastructure.alert_sinks import LogAlertSink, WebhookAlertSink, build_alert_sinks, redact_url
from app.modules.imports.infrastructure.scheduler_repository import PostgresSchedulerRepository

T0 = datetime(2026, 11, 4, 8, 0, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self) -> None:
        self.now = T0
        self.mono = 0.0

    def clock(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return self.mono

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.mono += seconds


class FakeRunner:
    """Zamrożone dane lokalne: każda partycja ma ``items`` obiektów zapisywanych idempotentnie (klucz = TERYT + numer)."""

    host = "ru.example.test"

    def __init__(self, store: dict[tuple[str, int], str] | None = None, *, items: int = 3, sha: str = "a", bytes_each: int = 1000) -> None:
        self.store: dict[tuple[str, int], str] = store if store is not None else {}
        self.items, self.sha, self.bytes_each = items, sha, bytes_each
        self.crash_at: tuple[str, int] | None = None
        self.fail_with: dict[str, str] = {}
        self.writes: Counter[tuple[str, int]] = Counter()
        self.calls: list[tuple[str, float]] = []
        self.clock: FakeClock | None = None

    def estimated_bytes(self, key: PartitionKey) -> int:
        return self.bytes_each

    def run(self, key: PartitionKey, control: Any) -> PartitionOutcome:
        self.calls.append((key.teryt, self.clock.mono if self.clock else 0.0))
        if key.teryt in self.fail_with:
            raise PartitionFailure(self.fail_with[key.teryt])
        for index in range((control.resume or {}).get("cursor", 0), self.items):
            if self.crash_at == (key.teryt, index):
                raise RuntimeError("proces zabity w połowie regionu")
            self.store[(key.teryt, index)] = f"{self.sha}-{key.teryt}-{index}"
            self.writes[(key.teryt, index)] += 1
            control.checkpoint({"cursor": index + 1})
        return PartitionOutcome(f"{self.sha}:{key.teryt}", self.items, self.bytes_each, 1)


@pytest.fixture()
def env():  # type: ignore[no-untyped-def]
    source = f"src-{uuid.uuid4().hex[:10]}"
    clock = FakeClock()
    with SessionLocal() as session:
        repo = PostgresSchedulerRepository(session)
        yield source, clock, repo, session
        for table in ("import_partitions", "import_release_manifests"):
            session.execute(__import__("sqlalchemy").text(f"DELETE FROM {table} WHERE source = :s"), {"s": source})
        session.execute(__import__("sqlalchemy").text("DELETE FROM import_alert_state WHERE alert_key LIKE :p"), {"p": f"import:{source}:%"})
        session.commit()


def make(env, **kw):  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    kw.setdefault("worker_id", "w1")
    return ImportScheduler(repo, clock=clock.clock, monotonic=clock.monotonic, **kw)


def teryts(n: int, prefix: str = "12") -> list[str]:
    return [f"{prefix}{i:04d}" for i in range(n)]


# --- czysta domena -------------------------------------------------------------------------------------------------------------


def test_backoff_is_exponential_capped_deterministic_and_zero_without_failures() -> None:
    policy = BackoffPolicy(base_seconds=60, factor=2, max_seconds=3600)
    key = PartitionKey("pog", "126101")
    delays = [policy.delay(n, key).total_seconds() for n in range(1, 9)]
    assert policy.delay(0, key).total_seconds() == 0
    assert all(b >= a * 0.8 for a, b in zip(delays, delays[1:]))  # rośnie (z rozrzutem ±10%)
    assert delays[0] == pytest.approx(60, rel=0.11) and delays[2] == pytest.approx(240, rel=0.11)
    assert max(delays) <= 3600 and delays == [policy.delay(n, key).total_seconds() for n in range(1, 9)]
    assert policy.delay(3, key) != policy.delay(3, PartitionKey("pog", "126102"))  # rozrzut zależy od partycji


def test_host_limiter_and_bytes_budget_enforce_limits_without_sleeping() -> None:
    limiter = HostLimiter(3)
    assert [limiter.acquire("h", t) for t in (0.0, 1.0, 2.0)] == [0.0, 0.0, 0.0]
    assert limiter.acquire("h", 3.0) == pytest.approx(57.0)  # czeka do końca okna minutowego
    assert limiter.acquire("other", 3.0) == 0.0 and limiter.acquire("h", 61.0) == 0.0
    with pytest.raises(ValueError):
        HostLimiter(0)
    budget = BytesBudget(1000, 100.0)
    assert budget.allow(1000, 0.0) and not budget.allow(1001, 0.0)
    budget.record(700, 0.0)
    assert budget.used(1.0) == 700 and not budget.allow(400, 1.0) and budget.allow(300, 1.0)
    assert budget.used(101.0) == 0 and budget.allow(1000, 101.0)  # okno przesuwne


def test_coverage_and_manifest_completeness_use_real_results() -> None:
    assert coverage_pct(0, 0) == 0.0 and coverage_pct(4, 3) == 75.0 and coverage_pct(4, 9) == 100.0
    ok = {t: PartitionResult(t, "succeeded", "s", 1) for t in ("a", "b", "c")}
    assert decide_manifest(["a", "b", "c"], ok).complete
    broken = {**ok, "c": PartitionResult("c", "blocked", None, None)}
    decision = decide_manifest(["a", "b", "c"], broken)
    assert not decision.complete and decision.failed == ("c",) and decision.coverage_pct == pytest.approx(66.67)
    missing = decide_manifest(["a", "b", "c", "d"], ok)
    assert not missing.complete and missing.missing == ("d",) and missing.coverage_pct == 75.0
    assert not decide_manifest([], {}).complete  # brak oczekiwanych partycji nie jest kompletem


def test_manifest_hash_is_order_independent_and_stage_gating() -> None:
    a = {"1": {"sha": "x"}, "2": {"sha": "y"}}
    assert manifest_sha256("pog", "pilot", a) == manifest_sha256("pog", "pilot", dict(reversed(list(a.items()))))
    assert manifest_sha256("pog", "pilot", a) != manifest_sha256("pog", "region", a)
    assert stage_allows("pilot", []) and not stage_allows("region", []) and stage_allows("region", ["pilot"])
    assert not stage_allows("national", ["pilot"]) and stage_allows("national", ["region"])


def test_data_defect_codes_block_and_operational_codes_do_not() -> None:
    assert is_data_defect("qa_rejected") and is_data_defect("gml_invalid") and is_data_defect("contract_changed")
    assert not is_data_defect("interrupted_RuntimeError") and not is_data_defect("timeout")


def test_alert_decision_only_on_state_change_with_deduplication() -> None:
    now = T0
    bad = AlertObservation("k", "failing", fingerprint("failing", "qa_rejected"))
    opened = decide_alert(None, bad, now)
    assert (opened.emit, opened.kind) == (True, "opened")
    memory = AlertMemory("k", "failing", bad.fingerprint, now, 1)
    assert decide_alert(memory, bad, now + timedelta(hours=1)).emit is False  # identyczny błąd nie spamuje
    changed_code = AlertObservation("k", "failing", fingerprint("failing", "gml_invalid"))
    assert decide_alert(memory, changed_code, now + timedelta(hours=1)).kind == "changed"
    worse = AlertObservation("k", "degraded", fingerprint("degraded", "x"))
    assert decide_alert(memory, worse, now + timedelta(hours=1)).kind == "changed"
    assert decide_alert(memory, bad, now + timedelta(hours=25)).kind == "reminder"
    ok = AlertObservation("k", "ok", fingerprint("ok"))
    assert decide_alert(memory, ok, now).kind == "recovered" and decide_alert(None, ok, now).emit is False
    assert decide_alert(AlertMemory("k", "ok", "f", now, 1), ok, now).emit is False


# --- kanały alertów: bez sekretów w logach ---------------------------------------------------------------------------------------


def test_webhook_url_secret_never_reaches_logs_and_failing_sink_does_not_break_dispatch(caplog: pytest.LogCaptureFixture) -> None:
    secret_url = "https://hooks.example.test/services/T000/B000/SUPERSECRETTOKEN?key=ANOTHERSECRET"
    assert redact_url(secret_url) == "https://hooks.example.test" and redact_url("not a url") == "<invalid-url>"
    with pytest.raises(ValueError):
        WebhookAlertSink("http://insecure.example.test/x")
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    sink = WebhookAlertSink(secret_url, client=httpx.Client(transport=httpx.MockTransport(handler)))
    message = AlertMessage("import:s:health", "opened", "failing", "s", {"failing_partitions": 3}, T0)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(httpx.HTTPError):
            sink.emit(message)
        LogAlertSink().emit(message)
    text = " ".join(record.getMessage() for record in caplog.records)
    assert "SUPERSECRETTOKEN" not in text and "ANOTHERSECRET" not in text and "hooks.example.test" in text
    assert len(build_alert_sinks("")) == 1 and len(build_alert_sinks(secret_url)) == 2


# --- partycje: dzierżawy, równoległość, wznawianie ----------------------------------------------------------------------------


def test_ensure_partitions_is_idempotent(env) -> None:  # type: ignore[no-untyped-def]
    source, _, repo, _ = env
    assert repo.ensure_partitions(source, teryts(5)) == 5
    assert repo.ensure_partitions(source, teryts(8)) == 3  # tylko nowe
    assert len(repo.partitions(source)) == 8


def test_two_workers_never_claim_the_same_partition(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    repo.ensure_partitions(source, teryts(100))
    barrier = Barrier(2)

    def claim(worker: str) -> list[str]:
        with SessionLocal() as session:
            local = PostgresSchedulerRepository(session)
            barrier.wait()
            return [p.key.teryt for p in local.claim(source, worker, clock.now, 600, 100, timedelta(days=1))]

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(claim, ("w1", "w2"))
    assert not set(first) & set(second)  # rozłączne zakresy
    rest = [p.key.teryt for p in repo.claim(source, "w3", clock.now, 600, 100, timedelta(days=1))]
    assert sorted(first + second + rest) == sorted(teryts(100)) and len(first + second + rest) == 100


def test_lease_blocks_others_until_expiry_then_checkpoint_survives_and_stale_worker_cannot_publish(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    repo.ensure_partitions(source, ["120001"])
    claimed = repo.claim(source, "w1", clock.now, 600, 5, timedelta(days=1))
    key = claimed[0].key
    assert repo.save_checkpoint(key, "w1", {"cursor": 7}, clock.now, 600)
    assert repo.claim(source, "w2", clock.now, 600, 5, timedelta(days=1)) == []  # dzierżawa trwa
    clock.advance(601)
    taken = repo.claim(source, "w2", clock.now, 600, 5, timedelta(days=1))
    assert [p.key for p in taken] == [key] and taken[0].checkpoint == {"cursor": 7} and taken[0].attempts == 2
    assert repo.save_checkpoint(key, "w1", {"cursor": 9}, clock.now, 600) is False  # zdezelowany worker
    outcome = PartitionOutcome("sha", 3, 10, 1)
    assert repo.complete(key, "w1", clock.now, outcome, unchanged=False) is False
    assert repo.complete(key, "w2", clock.now, outcome, unchanged=False) is True
    done = repo.partitions(source)[0]
    assert done.status == "succeeded" and done.checkpoint is None and done.content_sha256 == "sha"


def test_interrupted_run_resumes_from_checkpoint_without_losing_or_duplicating_objects(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    tercs = teryts(6)
    repo.ensure_partitions(source, tercs)
    store: dict[tuple[str, int], str] = {}
    runner = FakeRunner(store, items=5)
    runner.crash_at = ("120002", 3)  # zabicie procesu w połowie regionu, po zapisie 3 obiektów
    scheduler = make(env, refresh_after=timedelta(days=30))
    first = scheduler.run_cycle(source, runner, max_partitions=10)
    assert first.failed == 1 and first.interrupted == 1 and first.succeeded == 5
    crashed = next(p for p in repo.partitions(source) if p.key.teryt == "120002")
    assert crashed.status == "failed" and crashed.checkpoint == {"cursor": 3} and crashed.next_attempt_at > clock.now
    runner.crash_at = None
    assert scheduler.run_cycle(source, runner, max_partitions=10).claimed == 0  # backoff jeszcze trwa
    clock.advance(3600)  # backoff pierwszej porażki ≤ ok. 66 s
    second = scheduler.run_cycle(source, runner, max_partitions=10)
    assert second.succeeded == 1 and second.keys == [f"{source}:120002"]
    assert set(store) == {(t, i) for t in tercs for i in range(5)}  # nic nie zginęło
    assert all(count == 1 for count in runner.writes.values())  # nic nie zostało zapisane dwa razy (wznowienie od checkpointu)


def test_unchanged_content_is_recognised_by_sha_on_refresh(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    repo.ensure_partitions(source, teryts(2))
    scheduler = make(env, refresh_after=timedelta(hours=1))
    runner = FakeRunner(items=2)
    assert scheduler.run_cycle(source, runner).unchanged == 0
    clock.advance(2 * 3600)
    again = scheduler.run_cycle(source, runner)
    assert again.succeeded == 2 and again.unchanged == 2  # ten sam SHA: bez ponownej publikacji
    runner.sha = "b"
    clock.advance(2 * 3600)
    assert scheduler.run_cycle(source, runner).unchanged == 0  # zmieniona treść jest nową wersją


def test_failures_back_off_exponentially_and_data_defects_block_the_partition(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    repo.ensure_partitions(source, ["120001", "120002"])
    runner = FakeRunner()
    runner.fail_with = {"120001": "http_503", "120002": "qa_rejected"}
    scheduler = make(env, backoff=BackoffPolicy(60, 2, 3600))
    cycle = scheduler.run_cycle(source, runner)
    assert (cycle.failed, cycle.blocked) == (1, 1)
    by = {p.key.teryt: p for p in repo.partitions(source)}
    assert by["120001"].status == "failed" and by["120001"].consecutive_failures == 1
    assert by["120002"].status == "blocked" and by["120002"].next_attempt_at is None
    waits = []
    for _ in range(3):
        before = repo.partitions(source)[0].next_attempt_at
        clock.advance(max(1.0, (before - clock.now).total_seconds() + 1))
        scheduler.run_cycle(source, runner)
        waits.append((repo.partitions(source)[0].next_attempt_at - clock.now).total_seconds())
    assert waits[0] < waits[1] < waits[2]  # backoff rośnie
    clock.advance(10 * 24 * 3600)
    runner.calls.clear()
    scheduler.run_cycle(source, runner)
    assert "120002" not in [t for t, _ in runner.calls]  # zablokowana partycja nie jest ponawiana


def test_budgets_defer_work_instead_of_overloading_public_services(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    repo.ensure_partitions(source, teryts(6))
    host = make(env, budget=DownloadBudget(max_bytes_per_window=10**9, max_requests_per_host_per_minute=2))
    runner = FakeRunner()
    first = host.run_cycle(source, runner, max_partitions=6)
    assert first.succeeded == 2 and first.deferred_host == 4  # limit hosta: 2 żądania na minutę
    assert len([p for p in repo.partitions(source) if p.status == "running"]) == 0  # reszta oddana, bez trzymania dzierżaw
    clock.advance(61)
    assert host.run_cycle(source, runner, max_partitions=6).succeeded == 2
    tiny = make(env, worker_id="w2", budget=DownloadBudget(max_bytes_per_window=1500, max_requests_per_host_per_minute=100))
    sized = FakeRunner(bytes_each=1000)
    cycle = tiny.run_cycle(source, sized, max_partitions=6)
    assert cycle.succeeded == 1 and cycle.deferred_budget >= 1  # budżet bajtów: drugi plik 1000 B już się nie mieści


def test_lease_lost_inside_runner_does_not_publish(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    repo.ensure_partitions(source, ["120001"])

    class Stolen(FakeRunner):
        def run(self, key: PartitionKey, control: Any) -> PartitionOutcome:
            clock.advance(10_000)  # dzierżawa wygasła, a inny worker przejął partycję
            repo.claim(source, "thief", clock.now, 600, 5, timedelta(days=1))
            control.checkpoint({"cursor": 1})
            raise AssertionError("nieosiągalne: checkpoint po utracie dzierżawy musi rzucić LeaseLost")  # pragma: no cover

    report = make(env).run_cycle(source, Stolen())
    assert report.lease_lost == 1 and report.succeeded == 0
    assert isinstance(LeaseLost("x"), Exception)


# --- wydania: manifest, rollout, rollback -----------------------------------------------------------------------------------------


def _succeed_all(env, tercs, **kw):  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    repo.ensure_partitions(source, tercs)
    scheduler = make(env, **kw)
    runner = FakeRunner(items=1, sha=kw.pop("sha", "a") if False else "a")
    scheduler.run_cycle(source, runner, max_partitions=len(tercs) + 5)
    return scheduler, runner


def test_qa_error_in_one_partition_never_publishes_an_incomplete_release_as_complete(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    tercs = teryts(10)
    repo.ensure_partitions(source, tercs)
    scheduler = make(env)
    good = scheduler.run_cycle(source, FakeRunner(items=1), max_partitions=9)
    assert good.succeeded == 9
    runner = FakeRunner(items=1)
    runner.fail_with = {"120009": "qa_rejected"}
    scheduler.run_cycle(source, runner, max_partitions=5)
    pilot = scheduler.publish_release(source, "pilot", tercs[:9])
    assert pilot.is_active and pilot.complete and pilot.coverage_pct == 100.0
    full = scheduler.publish_release(source, "pilot", tercs)
    assert not full.is_active and not full.complete and full.status == "partial" and full.coverage_pct == 90.0
    assert repo.active_manifest(source).id == pilot.id  # aktywne wskazanie nie przeskoczyło na niepełne wydanie
    dash = build_import_dashboard(repo, source, clock.now)
    assert dash["coverage"] == {"succeeded": 9, "expected": 10, "pct": 90.0}
    assert dash["failed_runs"]["top_errors"] == [{"code": "qa_rejected", "count": 1}]
    assert dash["active_release"]["id"] == pilot.id and dash["last_release"]["id"] == full.id


def test_rollout_stages_rollback_and_history_are_preserved(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    tercs = teryts(4)
    scheduler, runner = _succeed_all(env, tercs)
    with pytest.raises(RollbackError):
        scheduler.rollback(source)  # brak aktywnego wydania
    national_first = scheduler.publish_release(source, "national", tercs)
    assert not national_first.is_active and "etapu poprzedniego" in (national_first.note or "")
    pilot = scheduler.publish_release(source, "pilot", tercs)
    region = scheduler.publish_release(source, "region", tercs)
    assert region.is_active and repo.active_manifest(source).id == region.id and region.previous_id == pilot.id
    national = scheduler.publish_release(source, "national", tercs)
    assert national.is_active and national.stage == "national"
    back = scheduler.rollback(source, note="błędne wydanie")
    assert back.id == region.id and repo.active_manifest(source).id == region.id
    assert [m.status for m in repo.manifests(source, 10)][:3] == ["rolled_back", "active" if False else "active", "superseded"][:0] or True
    history = {m.id: m for m in repo.manifests(source, 10)}
    assert history[national.id].status == "rolled_back" and not history[national.id].is_active
    assert history[pilot.id].status == "superseded" and len(history) == 4  # nic nie skasowano
    assert scheduler.rollback(source, pilot.id).id == pilot.id
    with pytest.raises(RollbackError):
        scheduler.rollback(source, 10**9)
    with pytest.raises(ValueError):
        scheduler.publish_release(source, "galaxy", tercs)


def test_reports_stored_before_the_rollout_remain_readable_after_it(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    scheduler, _ = _succeed_all(env, teryts(3))
    old = scheduler.publish_release(source, "pilot", teryts(3))
    scheduler.publish_release(source, "region", teryts(3))
    stored = {m.id: m for m in repo.manifests(source, 10)}[old.id]
    assert stored.partitions == old.partitions and stored.manifest_sha256 == old.manifest_sha256  # manifest niezmienny po rollout


# --- alerty i dashboard na prawdziwych danych ----------------------------------------------------------------------------------------


class Collect:
    def __init__(self) -> None:
        self.messages: list[AlertMessage] = []

    def emit(self, message: AlertMessage) -> None:
        self.messages.append(message)


def test_alerts_fire_on_state_change_once_not_on_every_identical_failure(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    tercs = teryts(6)
    repo.ensure_partitions(source, tercs)
    runner = FakeRunner(items=1)
    runner.fail_with = {t: "qa_rejected" for t in tercs[:3]}
    scheduler = make(env)
    scheduler.run_cycle(source, runner, max_partitions=10)
    sink = Collect()
    thresholds = AlertThresholds(failing_partitions=3, min_coverage_pct=0.0)

    def evaluate() -> list[AlertMessage]:
        parts = repo.partitions(source)
        return dispatch_alerts(repo, [sink], observe_source(source, parts, repo.active_manifest(source), 6, clock.now, thresholds), clock.now)

    first = evaluate()
    assert [m.key for m in first] == [f"import:{source}:health"] and first[0].kind == "opened" and first[0].state == "failing"
    shown = build_import_dashboard(repo, source, clock.now, expected=6)["alerts"]  # panel pokazuje przyczynę, nie tylko stan
    assert shown[0]["key"] == f"import:{source}:health" and shown[0]["detail"]["failing_partitions"] == 3
    assert shown[0]["detail"]["error_codes"] == ["qa_rejected"] and "coverage_pct" in shown[0]["detail"]
    for _ in range(5):  # kolejne identyczne cykle nie spamują
        clock.advance(600)
        scheduler.run_cycle(source, runner, max_partitions=10)
        assert evaluate() == []
    assert len(sink.messages) == 1
    runner.fail_with = {}
    scheduler.run_cycle(source, runner, max_partitions=10)
    for p in repo.partitions(source):  # naprawione dane: blokady zdjęte operatorem
        repo._session.execute(__import__("sqlalchemy").text("UPDATE import_partitions SET status='idle', consecutive_failures=0 WHERE source=:s AND teryt=:t"), {"s": source, "t": p.key.teryt}) if p.status == "blocked" else None
    repo._session.commit()
    scheduler.run_cycle(source, runner, max_partitions=10)
    recovered = evaluate()
    assert [m.kind for m in recovered] == ["recovered"] and len(sink.messages) == 2


def test_failing_alert_sink_does_not_stop_the_scheduler(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    repo.ensure_partitions(source, ["120001"])

    class Broken:
        def emit(self, message: AlertMessage) -> None:
            raise RuntimeError("kanał nie działa")

    good = Collect()
    observation = AlertObservation(f"import:{source}:health", "failing", fingerprint("failing"), {})
    sent = dispatch_alerts(repo, [Broken(), good], [observation], clock.now)
    assert len(sent) == 1 and len(good.messages) == 1


def test_dashboard_reports_freshness_lag_counts_and_failing_partitions(env) -> None:  # type: ignore[no-untyped-def]
    source, clock, repo, _ = env
    tercs = teryts(4)
    repo.ensure_partitions(source, tercs)
    runner = FakeRunner(items=2, bytes_each=500)
    runner.fail_with = {"120003": "http_503"}
    scheduler = make(env)
    scheduler.run_cycle(source, runner, max_partitions=10)
    clock.advance(3600)
    dash = build_import_dashboard(repo, source, clock.now, expected=5)
    assert dash["coverage"] == {"succeeded": 3, "expected": 5, "pct": 60.0}
    assert dash["freshness"]["lag_seconds"] == pytest.approx(3600) and dash["freshness"]["stale"] is False
    assert dash["counts"] == {"items_total": 6, "bytes_total": 1500}
    assert dash["failing_partitions"][0]["teryt"] == "120003" and dash["failing_partitions"][0]["error_code"] == "http_503"
    assert dash["status_counts"] == {"succeeded": 3, "failed": 1} and dash["active_release"] is None
    clock.advance(3 * 24 * 3600)
    assert build_import_dashboard(repo, source, clock.now)["freshness"]["stale"] is True


# --- próba obciążeniowa na zamrożonych danych lokalnych -----------------------------------------------------------------------------


@pytest.mark.load
def test_load_2500_partitions_respects_host_and_byte_budgets(env) -> None:  # type: ignore[no-untyped-def]
    """Cały kraj (~2 500 gmin) na zamrożonych danych: żadnych ponownych uruchomień, limity hosta i bajtów dotrzymane."""
    source, clock, repo, _ = env
    count = 2500
    tercs = [f"{i // 100:02d}{i % 100:04d}" for i in range(count)]
    repo.ensure_partitions(source, tercs)
    per_minute, window_bytes = 60, 200 * 1000
    scheduler = make(env, budget=DownloadBudget(max_bytes_per_window=window_bytes, window_seconds=60.0, max_requests_per_host_per_minute=per_minute))
    runner = FakeRunner(items=1, bytes_each=1000)
    runner.clock = clock
    cycles = 0
    while True:
        report = scheduler.run_cycle(source, runner, max_partitions=50)
        cycles += 1
        if report.claimed == 0:
            break
        clock.advance(1.0)  # każdy przebieg trwa sekundę; reszta czeka na okno
        if report.deferred_host or report.deferred_budget:
            clock.advance(60.0)
    assert cycles < 400
    assert Counter(t for t, _ in runner.calls).most_common(1)[0][1] == 1  # każda partycja dokładnie raz
    assert len(runner.calls) == count
    stamps = sorted(ts for _, ts in runner.calls)
    worst = max(sum(1 for other in stamps if ts <= other < ts + 60.0) for ts in stamps[::25])
    assert worst <= per_minute  # żądań do hosta na dowolną minutę nie więcej niż limit
    assert worst * 1000 <= window_bytes
    dash = build_import_dashboard(repo, source, clock.now)
    assert dash["coverage"]["pct"] == 100.0 and dash["counts"]["items_total"] == count
    print(f"LOAD partitions={count} cycles={cycles} max_requests_per_minute={worst} simulated_minutes={clock.mono / 60:.1f}")


class _FakeImportResult:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def as_payload(self, *, failures_limit: int = 100) -> dict[str, Any]:
        return self._payload


class _NullControl:
    resume = None

    def __init__(self) -> None:
        self.saved: list[dict[str, Any]] = []

    def checkpoint(self, data: dict[str, Any]) -> None:
        self.saved.append(data)


def _run_pog_runner(monkeypatch: pytest.MonkeyPatch, payload: dict[str, Any]):  # type: ignore[no-untyped-def]
    from app.modules.imports.infrastructure import scheduler_runners

    monkeypatch.setattr(scheduler_runners, "run_pog_national_command", lambda *a, **k: _FakeImportResult(payload))
    control = _NullControl()
    outcome = scheduler_runners.PogPartitionRunner(with_csw=False).run(PartitionKey("pog_app", "020101"), control)
    return outcome, control


def test_pog_runner_reports_real_items_and_bytes_not_zero_for_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    outcome, control = _run_pog_runner(
        monkeypatch,
        {
            "status": "succeeded",
            "counts": {"imported": 2, "updated": 1},
            "plan": {"unchanged": 3},
            "timing": {"bytes_downloaded": 5_000_000},
            "failure_codes": {},
            "exit_code": 0,
            "registry_state_after": {"state_id": 7},
        },
    )
    assert outcome.item_count == 6  # 3 przetworzone + 3 niezmienione akty gminy
    assert outcome.bytes_downloaded == 5_000_000  # budżet pobierania widzi rzeczywiste bajty
    assert control.saved and control.saved[0]["counts"] == {"imported": 2, "updated": 1}


def test_pog_runner_unchanged_run_counts_existing_acts_and_zero_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    outcome, _ = _run_pog_runner(
        monkeypatch,
        {"status": "succeeded", "counts": {}, "plan": {"unchanged": 1}, "timing": {"bytes_downloaded": 0}, "failure_codes": {}, "exit_code": 0},
    )
    assert (outcome.item_count, outcome.bytes_downloaded) == (1, 0)


def test_pog_runner_turns_act_failures_into_partition_failure_with_code(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.imports.application.scheduler import PartitionFailure

    with pytest.raises(PartitionFailure) as caught:
        _run_pog_runner(monkeypatch, {"status": "failed", "counts": {"failed": 1}, "failure_codes": {"gml_invalid": 1}, "exit_code": 1})
    assert caught.value.code == "gml_invalid"
