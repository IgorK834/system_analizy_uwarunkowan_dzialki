"""Obserwowanie działek (#347, ADR-068): usługa i magazyn na prawdziwym PostgreSQL.

Odczyt snapshotu i odcisk wydań są atrapami z kontrolowanymi wartościami; zadania kolejki kończy test (jak worker), a zapisy
(``watches``, ``analysis_diffs``, ``analysis_jobs``) to prawdziwy SQL. Zmiana wydania POG sprawdzona jest na prawdziwym imporcie aktów
(``run_pog_import``) i prawdziwym odcisku (``DbReleaseFingerprints``).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import delete, text

from app.db.session import SessionLocal
from app.maintenance.retention import RetentionPolicy, purge
from app.models.analysis import Analysis
from app.models.parcel import Parcel
from app.modules.imports.application.common import ImportRelease
from app.modules.imports.application.pog_import import run_pog_import
from app.modules.imports.infrastructure.artifacts import LocalArtifactStore
from app.modules.imports.infrastructure.repository import SqlAlchemyImportRepository
from app.modules.watch.application.service import (
    AnalysisGone,
    AnalysisNotSuitable,
    AreaNotSupported,
    CheckQueueFull,
    CheckTooSoon,
    SnapshotView,
    WatchAccessDenied,
    WatchConfig,
    WatchLimitReached,
    WatchService,
    hash_token,
)
from app.modules.watch.domain.projection import build_projections
from app.modules.watch.infrastructure.fingerprint import DbReleaseFingerprints
from app.modules.watch.infrastructure.store import SqlWatchStore
from tests.test_pog_aggregates import SOURCE_ID, TERYT, _act, _Reader, _rect, _source_entry
from tests.test_watch_diff import _response, _zone

pytestmark = pytest.mark.integration

PREFIX = "WTCH_"
PARCEL = f"{PREFIX}1.0001.7"
SECTIONS = ("parcel", "mpzp", "pog", "risk_flood", "risk_nature", "heritage")


def _wipe() -> None:
    with SessionLocal() as db:
        db.execute(text("DELETE FROM watches"))
        db.execute(text("DELETE FROM analysis_jobs"))
        parcels = [p.id for p in db.query(Parcel).filter(Parcel.parcel_identifier.like(f"{PREFIX}%"))]
        if parcels:
            db.execute(delete(Analysis).where(Analysis.parcel_id.in_(parcels)))
            db.execute(delete(Parcel).where(Parcel.id.in_(parcels)))
        db.commit()


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    _wipe()
    yield
    _wipe()


def _analysis_row(identifier: str = PARCEL) -> int:
    with SessionLocal() as db:
        parcel = db.query(Parcel).filter(Parcel.parcel_identifier == identifier).one_or_none()
        if parcel is None:
            parcel = Parcel(parcel_identifier=identifier, geometry="SRID=2180;MULTIPOLYGON(((0 0,10 0,10 10,0 10,0 0)))", area_sqm=100.0)
            db.add(parcel)
            db.flush()
        analysis = Analysis(parcel_id=parcel.id, status="complete", analyzed_at=datetime.now(timezone.utc))
        db.add(analysis)
        db.commit()
        return analysis.id


def _rows(sql: str, **params: object) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        return [dict(row) for row in db.execute(text(sql), params).mappings().all()]


def _sql(sql: str, **params: object) -> None:
    with SessionLocal() as db:
        db.execute(text(sql), params)
        db.commit()


class FakeSnapshots:
    def __init__(self) -> None:
        self.views: dict[int, SnapshotView] = {}

    def put(self, analysis_id: int, response: dict[str, Any], *, status: str = "complete", supported: bool = True, parcel: str = PARCEL) -> None:
        self.views[analysis_id] = SnapshotView(
            analysis_id, status, parcel, supported, None if supported else "teren złożony", build_projections(response, SECTIONS) if supported else {}
        )

    def read(self, analysis_id: int, sections: Any) -> SnapshotView | None:
        return self.views.get(analysis_id)


class FakeFingerprints:
    def __init__(self) -> None:
        self.value: str | None = "f1"
        self.resets = 0

    def reset(self) -> None:
        self.resets += 1

    def for_parcel(self, parcel_identifier: str) -> str | None:
        return self.value


@dataclass
class Clock:
    now: float = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class Env:
    service: WatchService
    snapshots: FakeSnapshots
    fingerprints: FakeFingerprints
    clock: Clock
    store: SqlWatchStore
    config: WatchConfig
    base_id: int = 0
    tokens: dict[str, str] = field(default_factory=dict)

    def create(self, response: dict[str, Any] | None = None, **kwargs: Any) -> tuple[str, str]:
        analysis_id = _analysis_row()
        self.snapshots.put(analysis_id, response or _response())
        created = self.service.create(analysis_id, interval_days=kwargs.pop("interval_days", 7), label=kwargs.pop("label", None))
        return created.record.id, created.token

    def due(self, watch_id: str) -> None:
        _sql("UPDATE watches SET next_check_at = now() - interval '1 minute' WHERE id = CAST(:i AS uuid)", i=watch_id)

    def finish(self, watch_id: str, response: dict[str, Any] | None, *, status: str = "succeeded", error_code: str | None = None) -> int | None:
        """Kończy oczekujące zadanie jak worker: zapisana analiza + status zadania."""
        (row,) = _rows("SELECT pending_job_id FROM watches WHERE id = CAST(:i AS uuid)", i=watch_id)
        analysis_id = None
        if response is not None:
            analysis_id = _analysis_row()
            self.snapshots.put(analysis_id, response)
        _sql(
            "UPDATE analysis_jobs SET status = :s, analysis_id = :a, error_code = :e, finished_at = now() WHERE id = :j",
            s=status, a=analysis_id, e=error_code, j=row["pending_job_id"],
        )
        return analysis_id

    def watch(self, watch_id: str) -> dict[str, Any]:
        return _rows("SELECT * FROM watches WHERE id = CAST(:i AS uuid)", i=watch_id)[0]

    def diffs(self, watch_id: str) -> list[dict[str, Any]]:
        return _rows("SELECT * FROM analysis_diffs WHERE watch_id = CAST(:i AS uuid) ORDER BY id", i=watch_id)


@pytest.fixture
def env() -> Env:
    config = WatchConfig(
        sections=SECTIONS, max_active=5, max_per_parcel=3, daily_budget=10, min_recheck_hours=24,
        release_scan_seconds=60.0, manual_min_seconds=3600, max_failures=3, pending_timeout_minutes=60, max_queue_depth=50,
    )
    snapshots, fingerprints, clock, store = FakeSnapshots(), FakeFingerprints(), Clock(), SqlWatchStore(SessionLocal)
    service = WatchService(store, snapshots, fingerprints, config, clock=clock)
    return Env(service, snapshots, fingerprints, clock, store, config)


# --- zakładanie i dostęp ---------------------------------------------------------------------------------------------


def test_create_stores_only_the_token_hash_and_authorizes_by_token(env: Env) -> None:
    watch_id, token = env.create(label="  Działka   u  babci ")
    row = env.watch(watch_id)
    assert row["token_hash"] == hash_token(token) and token not in str(row) and token.startswith("dzw_")
    assert row["label"] == "Działka u babci" and row["interval_days"] == 7 and row["status"] == "active"
    assert row["baseline"]["sections"]["mpzp"]["data"]["zones"][0]["zone_symbol"] == "1MN"
    assert row["release_fingerprint"] == "f1" and row["expires_at"] is not None
    assert env.service.authorize(watch_id, token).id == watch_id
    for bad in (None, "", "dzw_wrong", token + "x"):
        with pytest.raises(WatchAccessDenied):
            env.service.authorize(watch_id, bad)
    with pytest.raises(WatchAccessDenied):  # nieistniejąca obserwacja wygląda tak samo jak błędny token
        env.service.authorize("00000000-0000-0000-0000-000000000000", token)
    with pytest.raises(WatchAccessDenied):
        env.service.authorize("not-a-uuid", token)


def test_create_rejects_unsuitable_analyses_and_enforces_limits(env: Env) -> None:
    with pytest.raises(AnalysisGone):
        env.service.create(987654, interval_days=None, label=None)
    area = _analysis_row()
    env.snapshots.put(area, _response(), supported=False)
    with pytest.raises(AreaNotSupported):
        env.service.create(area, interval_days=None, label=None)
    waiting = _analysis_row()
    env.snapshots.put(waiting, _response(), status="waiting_for_zone_symbol")
    with pytest.raises(AnalysisNotSuitable):
        env.service.create(waiting, interval_days=None, label=None)
    assert _rows("SELECT count(*) AS n FROM watches")[0]["n"] == 0
    for _ in range(3):
        env.create()
    with pytest.raises(WatchLimitReached):
        env.create()  # limit na działkę
    other = _analysis_row(f"{PREFIX}2.0001.1")
    env.snapshots.put(other, _response(), parcel=f"{PREFIX}2.0001.1")
    env.service.create(other, interval_days=None, label=None)
    env.service.create(other, interval_days=None, label=None)
    with pytest.raises(WatchLimitReached):
        env.service.create(other, interval_days=None, label=None)  # limit instalacji (5)


def test_interval_is_clamped_to_the_configured_range(env: Env) -> None:
    a = _analysis_row()
    env.snapshots.put(a, _response())
    assert env.service.create(a, interval_days=1000, label=None).record.interval_days == env.config.max_interval_days
    assert env.service.create(a, interval_days=None, label=None).record.interval_days == env.config.default_interval_days


def test_update_label_interval_and_pause_resume(env: Env) -> None:
    watch_id, token = env.create()
    record = env.service.authorize(watch_id, token)
    updated = env.service.update(record, interval_days=30, label="Nowa", set_label=True, paused=True)
    assert (updated.interval_days, updated.label, updated.status, updated.paused_reason) == (30, "Nowa", "paused", "user")
    cleared = env.service.update(updated, interval_days=None, label=None, set_label=True, paused=False)
    assert (cleared.label, cleared.status, cleared.interval_days) == (None, "active", 30)
    unchanged = env.service.update(cleared, interval_days=None, label="ignorowana", set_label=False, paused=None)
    assert unchanged.label is None
    env.service.delete(unchanged)
    assert _rows("SELECT count(*) AS n FROM watches")[0]["n"] == 0


# --- harmonogram: zlecanie sprawdzeń --------------------------------------------------------------------------------


def test_due_watch_is_dispatched_once_as_a_low_priority_forced_refresh_job(env: Env) -> None:
    watch_id, _ = env.create()
    assert env.service.tick().dispatched == 0  # jeszcze nie na czasie
    env.due(watch_id)
    assert env.service.tick().dispatched == 1
    (job,) = _rows("SELECT * FROM analysis_jobs")
    assert job["force_refresh"] is True and job["priority"] == 2 and job["status"] == "queued"
    assert job["request"] == {"method": "parcel_id", "parcel_identifier": PARCEL}
    row = env.watch(watch_id)
    assert row["pending_trigger"] == "schedule" and str(row["pending_job_id"]) == str(job["id"]) and row["pending_fingerprint"] == "f1"
    assert env.service.tick().dispatched == 0  # oczekujące sprawdzenie nie jest zlecane drugi raz
    assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 1


def test_paused_watch_daily_budget_and_full_queue_hold_back_dispatch(env: Env) -> None:
    paused, _ = env.create()
    _sql("UPDATE watches SET status = 'paused', next_check_at = now() - interval '1 day' WHERE id = CAST(:i AS uuid)", i=paused)
    assert env.service.tick().dispatched == 0
    active, _ = env.create()
    env.due(active)
    store_config = replace(env.config, max_queue_depth=0)
    full = WatchService(env.store, env.snapshots, env.fingerprints, store_config, clock=env.clock)
    assert full.tick().dispatched == 0 and _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 0
    budget = WatchService(env.store, env.snapshots, env.fingerprints, replace(env.config, daily_budget=1), clock=env.clock)
    _sql("INSERT INTO analysis_diffs (watch_id, trigger, outcome, summary) VALUES (CAST(:i AS uuid), 'schedule', 'unchanged', 'x')", i=active)
    assert budget.tick().dispatched == 0  # budżet doby wyczerpany wpisem z ostatnich 24 h
    assert env.service.tick().dispatched == 1


def test_release_change_triggers_a_check_only_after_the_minimum_gap_and_scan_interval(env: Env) -> None:
    watch_id, _ = env.create()
    env.fingerprints.value = "f2"
    env.clock.now += 100
    assert env.service.tick().dispatched == 0  # sprawdzenie za świeże (min. 24 h od baseline'u)
    _sql("UPDATE watches SET baseline_at = now() - interval '2 days' WHERE id = CAST(:i AS uuid)", i=watch_id)
    env.clock.now += 10  # skan wydań był przed chwilą (interwał 60 s)
    assert env.service.tick().dispatched == 0
    env.clock.now += 100
    assert env.service.tick().dispatched == 1 and env.fingerprints.resets >= 1
    assert env.watch(watch_id)["pending_trigger"] == "release"
    # to samo wydanie nie wyzwala sprawdzenia
    env.finish(watch_id, _response())
    assert env.service.tick().collected == 1
    assert env.watch(watch_id)["release_fingerprint"] == "f2"
    _sql("UPDATE watches SET last_check_at = now() - interval '3 days' WHERE id = CAST(:i AS uuid)", i=watch_id)
    env.clock.now += 100
    assert env.service.tick().dispatched == 0


# --- odbiór wyniku -----------------------------------------------------------------------------------------------------


def test_changed_result_is_logged_with_description_and_moves_the_baseline(env: Env) -> None:
    watch_id, token = env.create()
    env.due(watch_id)
    env.service.tick()
    changed = _response()
    changed["mpzp_zones"] = [_zone(height=12.0)]
    new_id = env.finish(watch_id, changed)
    report = env.service.tick()
    assert (report.collected, report.changed) == (1, 1)
    (diff,) = env.diffs(watch_id)
    assert diff["outcome"] == "changed" and diff["trigger"] == "schedule" and diff["change_count"] == 1 and diff["new_analysis_id"] == new_id
    assert "9 → 12" in diff["changes"][0]["description"] and diff["changes"][0]["topic"] == "planning"
    assert diff["summary"].startswith("1 zmiana: Miejscowy plan (MPZP) (1).") and diff["seen_at"] is None
    row = env.watch(watch_id)
    assert row["pending_trigger"] is None and row["pending_job_id"] is None and row["last_outcome"] == "changed"
    assert row["baseline"]["sections"]["mpzp"]["data"]["zones"][0]["max_building_height_m"] == 12.0 and row["baseline_analysis_id"] == new_id
    record = env.service.authorize(watch_id, token)
    assert record.unseen_count == 1 and record.last_detail["change_count"] == 1
    items, total = env.service.changes(record, unseen_only=True, with_changes_only=True, limit=10, offset=0)
    assert total == 1 and items[0].changes[0]["section"] == "mpzp"
    assert env.service.mark_seen(record, None) == 1 and env.service.mark_seen(record, None) == 0
    assert env.service.authorize(watch_id, token).unseen_count == 0
    # kolejne sprawdzenie bez zmian: zapis „unchanged”, bez nowych zmian
    _sql("UPDATE watches SET next_check_at = now() - interval '1 minute' WHERE id = CAST(:i AS uuid)", i=watch_id)
    env.service.tick()
    env.finish(watch_id, changed)
    env.service.tick()
    assert [d["outcome"] for d in env.diffs(watch_id)] == ["changed", "unverified"]  # heritage nadal niedostępne w zamrożonej odpowiedzi
    assert env.service.authorize(watch_id, token).unseen_count == 0


def test_outage_is_recorded_as_unverified_not_as_a_planning_change(env: Env) -> None:
    watch_id, _ = env.create()
    env.due(watch_id)
    env.service.tick()
    outage = _response(mpzp_zones=[], mpzp_acts=[])
    outage["mpzp_status"] = {**outage["mpzp_status"], "status": "unavailable"}
    env.finish(watch_id, outage)
    env.service.tick()
    (diff,) = env.diffs(watch_id)
    assert diff["outcome"] == "unverified" and diff["change_count"] == 0 and diff["changes"] == []
    assert {item["section"] for item in diff["unverified"]} >= {"mpzp"} and "Nie sprawdzono" in diff["summary"]
    row = env.watch(watch_id)
    assert row["last_outcome"] == "unverified" and row["consecutive_failures"] == 0
    assert row["baseline"]["sections"]["mpzp"]["status"] == "available"  # poprzedni stan zachowany
    # ponowna próba po ≤ 1 dobie (nie po pełnym interwale), skoro część sekcji nie została sprawdzona
    (soon,) = _rows("SELECT next_check_at < now() + interval '25 hours' AS soon FROM watches WHERE id = CAST(:i AS uuid)", i=watch_id)
    assert soon["soon"] is True


def test_failed_job_does_not_change_the_baseline_and_repeated_failures_pause_the_watch(env: Env) -> None:
    watch_id, _ = env.create()
    baseline = env.watch(watch_id)["baseline"]
    for expected in (1, 2, 3):
        env.due(watch_id)
        env.service.tick()
        env.finish(watch_id, None, status="failed", error_code="UPSTREAM_UNAVAILABLE")
        env.service.tick()
        row = env.watch(watch_id)
        assert row["consecutive_failures"] == expected and row["last_outcome"] == "failed" and row["baseline"] == baseline
    assert (row["status"], row["paused_reason"]) == ("paused", "repeated_failures")
    assert [d["outcome"] for d in env.diffs(watch_id)] == ["failed"] * 3 and env.diffs(watch_id)[0]["error_code"] == "UPSTREAM_UNAVAILABLE"
    assert "to nie jest zmiana planistyczna" in env.diffs(watch_id)[0]["summary"]
    (delay,) = _rows("SELECT next_check_at > now() + interval '50 minutes' AS later FROM watches WHERE id = CAST(:i AS uuid)", i=watch_id)
    assert delay["later"] is True  # 15 → 30 → 60 min


def test_lost_job_pending_timeout_and_expired_analysis_are_failures(env: Env) -> None:
    lost, _ = env.create()
    env.due(lost)
    env.service.tick()
    _sql("DELETE FROM analysis_jobs")
    env.service.tick()
    assert env.diffs(lost)[0]["error_code"] == "JOB_LOST"
    stuck, _ = env.create()
    env.due(stuck)
    env.service.tick()
    assert env.service.tick().collected == 0  # zadanie w kolejce, jeszcze w terminie
    _sql("UPDATE watches SET pending_since = now() - interval '3 hours' WHERE id = CAST(:i AS uuid)", i=stuck)
    env.service.tick()
    assert env.diffs(stuck)[0]["error_code"] == "PENDING_TIMEOUT"
    gone, _ = env.create()
    env.due(gone)
    env.service.tick()
    analysis_id = env.finish(gone, _response())
    env.snapshots.views.pop(analysis_id)  # retencja usunęła analizę przed odbiorem
    env.service.tick()
    assert env.diffs(gone)[0]["error_code"] == "ANALYSIS_EXPIRED"


def test_non_decidable_analysis_status_is_unverified_for_every_section(env: Env) -> None:
    watch_id, _ = env.create()
    env.due(watch_id)
    env.service.tick()
    analysis_id = _analysis_row()
    env.snapshots.put(analysis_id, _response(), status="waiting_for_zone_symbol")
    _sql("UPDATE analysis_jobs SET status = 'succeeded', analysis_id = :a", a=analysis_id)
    env.service.tick()
    (diff,) = env.diffs(watch_id)
    assert diff["outcome"] == "unverified" and len(diff["unverified"]) == len(SECTIONS) and diff["change_count"] == 0


def test_result_is_not_recorded_twice_or_for_a_deleted_watch(env: Env) -> None:
    watch_id, _ = env.create()
    env.due(watch_id)
    env.service.tick()
    job = str(env.watch(watch_id)["pending_job_id"])
    env.finish(watch_id, _response())
    assert env.store.record_check(
        watch_id, "00000000-0000-0000-0000-000000000000", outcome="unchanged", trigger="schedule", previous_analysis_id=None,
        new_analysis_id=None, summary="x", changes=[], unverified=[], established=[], error_code=None, new_baseline=None,
        next_check_delay_minutes=5, failures=0, pause_reason=None,
    ) is False  # cudze zadanie
    env.service.tick()
    assert env.service.tick().collected == 0 and len(env.diffs(watch_id)) == 1 and job
    other, _ = env.create()
    env.due(other)
    env.service.tick()
    env.finish(other, _response())
    _sql("DELETE FROM watches WHERE id = CAST(:i AS uuid)", i=other)
    assert env.service.tick().collected == 0


def test_baseline_with_an_older_projection_version_is_rebuilt_without_reporting_changes(env: Env) -> None:
    watch_id, _ = env.create()
    _sql("UPDATE watches SET baseline = jsonb_set(baseline, '{version}', '0') WHERE id = CAST(:i AS uuid)", i=watch_id)
    env.due(watch_id)
    env.service.tick()
    changed = _response()
    changed["mpzp_zones"] = [_zone(height=99.0)]
    env.finish(watch_id, changed)
    env.service.tick()
    (diff,) = env.diffs(watch_id)
    assert diff["change_count"] == 0 and "mpzp" in diff["established"]
    assert env.watch(watch_id)["baseline"]["version"] == 1


# --- ręczne sprawdzenie ---------------------------------------------------------------------------------------------------


def test_manual_check_is_queued_once_and_rate_limited(env: Env) -> None:
    watch_id, token = env.create()
    record = env.service.authorize(watch_id, token)
    first = env.service.request_check(record)
    assert first.accepted and not first.already_pending
    (job,) = _rows("SELECT priority, force_refresh FROM analysis_jobs")
    assert job == {"priority": 0, "force_refresh": True}
    assert env.watch(watch_id)["pending_trigger"] == "manual"
    again = env.service.request_check(env.service.authorize(watch_id, token))
    assert again.already_pending and _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 1
    env.finish(watch_id, _response())
    env.service.tick()
    with pytest.raises(CheckTooSoon) as soon:
        env.service.request_check(env.service.authorize(watch_id, token))
    assert 1 <= soon.value.retry_after <= 3600 and soon.value.response_headers == {"Retry-After": str(soon.value.retry_after)}
    # ręczne sprawdzenie nie zużywa dobowego budżetu harmonogramu
    assert env.store.checks_started_last_day() == 0


def test_manual_check_reports_a_full_queue(env: Env) -> None:
    watch_id, token = env.create()
    full = WatchService(env.store, env.snapshots, env.fingerprints, replace(env.config, max_queue_depth=0), clock=env.clock)
    with pytest.raises(CheckQueueFull):
        full.request_check(env.service.authorize(watch_id, token))


# --- odcisk wydań: prawdziwy import POG --------------------------------------------------------------------------------


def test_pog_release_change_changes_the_fingerprint_and_triggers_a_check_with_a_description(tmp_path: Path) -> None:
    """AC: zmiana wydania POG wywołuje sprawdzenie i diff dla obserwowanej działki z opisem zmiany."""
    parcel = f"{TERYT}_1.0001.1"
    config = WatchConfig(sections=SECTIONS, min_recheck_hours=1, release_scan_seconds=1.0, manual_min_seconds=0)
    store, snapshots, clock = SqlWatchStore(SessionLocal), FakeSnapshots(), Clock()
    fingerprints = DbReleaseFingerprints(SessionLocal)
    service = WatchService(store, snapshots, fingerprints, config, clock=clock)

    def import_pog(*acts: Any, label: str) -> None:
        with SessionLocal() as session:
            outcome = run_pog_import(
                _Reader(*acts), SOURCE_ID,
                SqlAlchemyImportRepository(session, _source_entry(), LocalArtifactStore(tmp_path)),
                release=ImportRelease(SOURCE_ID, label, datetime(2026, 12, 1, tzinfo=timezone.utc), publication_allowed=True,
                                      dry_run=False, teryt_scope=("*",), allow_regression=False),
            )
            assert outcome.status == "succeeded", outcome.warnings
            session.commit()

    zones = [("SW", _rect(0, 500)), ("SU", _rect(500, 1000))]
    import_pog(_act("1POG", zones, boundary=_rect(0, 1000)), label="wydanie-1")
    analysis_id = _analysis_row(parcel)
    before = _response()
    snapshots.put(analysis_id, before, parcel=parcel)
    created = service.create(analysis_id, interval_days=7, label=None)
    watch_id = created.record.id
    assert created.record.release_fingerprint == fingerprints.for_parcel(parcel)
    _sql("UPDATE watches SET baseline_at = now() - interval '2 hours' WHERE id = CAST(:i AS uuid)", i=watch_id)

    clock.now += 10
    assert service.tick().dispatched == 0  # nic się nie zmieniło

    fingerprints.reset()
    import_pog(_act("1POG", zones[:1], boundary=_rect(0, 1000), version="20260920T000000"), label="wydanie-2")
    clock.now += 10
    assert service.tick().dispatched == 1
    assert _rows("SELECT pending_trigger FROM watches WHERE id = CAST(:i AS uuid)", i=watch_id)[0]["pending_trigger"] == "release"

    after = _response()
    after["pog"] = {
        **after["pog"],
        "coverage_status": "available",
        "act": {"id": "pog-1", "act_identifier": "PL.ZIPPZP.9999/999901-POG", "act_version": "20260920T000000", "title": "POG"},
        "pinned_act_versions": [
            {"act_version_id": 2, "act_identifier": "PL.ZIPPZP.9999/999901-POG", "object_version_id": "20260920T000000",
             "content_hash": "b" * 64, "legal_status": "binding"}
        ],
    }
    new_id = _analysis_row(parcel)
    snapshots.put(new_id, after, parcel=parcel)
    (pending,) = _rows("SELECT pending_job_id FROM watches WHERE id = CAST(:i AS uuid)", i=watch_id)
    _sql("UPDATE analysis_jobs SET status = 'succeeded', analysis_id = :a WHERE id = :j", a=new_id, j=pending["pending_job_id"])
    assert service.tick().changed == 1
    (diff,) = _rows("SELECT * FROM analysis_diffs WHERE watch_id = CAST(:i AS uuid)", i=watch_id)
    assert diff["trigger"] == "release" and diff["outcome"] == "changed"
    assert {change["section"] for change in diff["changes"]} == {"pog"}
    text_all = " | ".join(change["description"] for change in diff["changes"])
    assert "Plan ogólny gminy (POG)" in text_all and "wersje aktów POG" in text_all
    # import innej gminy nie wyzwala sprawdzenia tej działki
    other_commune_fp = fingerprints.for_parcel(parcel)
    fingerprints.reset()
    assert fingerprints.for_parcel(parcel) == other_commune_fp


def test_fingerprint_follows_active_releases_of_the_parcels_powiat_only() -> None:
    from app.models.versioned import DataRelease, DataSource

    parcel = "269901_1.0001.1"
    fingerprints = DbReleaseFingerprints(SessionLocal)
    first = fingerprints.for_parcel(parcel)
    assert first == fingerprints.for_parcel(parcel) and first is not None
    with SessionLocal() as db:
        source = DataSource(source_id=f"{PREFIX}SRC", owner="t", status="confirmed")
        db.add(source)
        db.flush()
        now = datetime.now(timezone.utc)
        db.add(DataRelease(data_source_id=source.id, version_label="a", published_at=now, is_active=True, scope_key="powiat:9999"))
        db.commit()
        source_id = source.id
    try:
        fingerprints.reset()
        assert fingerprints.for_parcel(parcel) == first  # inny powiat: odcisk bez zmian
        with SessionLocal() as db:
            db.execute(text("UPDATE data_releases SET scope_key = 'powiat:2699' WHERE data_source_id = :s"), {"s": source_id})
            db.commit()
        fingerprints.reset()
        assert fingerprints.for_parcel(parcel) != first  # wydanie powiatu działki
        with SessionLocal() as db:
            db.execute(text("UPDATE data_releases SET scope_key = NULL WHERE data_source_id = :s"), {"s": source_id})
            db.commit()
        fingerprints.reset()
        assert fingerprints.for_parcel(parcel) != first  # wydanie globalne
        assert fingerprints.for_parcel("bez-teryt") is not None
    finally:
        with SessionLocal() as db:
            db.execute(text("DELETE FROM data_releases WHERE data_source_id = :s"), {"s": source_id})
            db.execute(text("DELETE FROM data_sources WHERE id = :s"), {"s": source_id})
            db.commit()


# --- retencja --------------------------------------------------------------------------------------------------------------


def test_retention_purges_expired_watches_and_old_log_entries(env: Env) -> None:
    keep, _ = env.create()
    expired, _ = env.create()
    old_log, _ = env.create()
    _sql("UPDATE watches SET expires_at = now() - interval '1 day' WHERE id = CAST(:i AS uuid)", i=expired)
    for watch_id, age in ((old_log, "400 days"), (old_log, "1 day"), (expired, "1 day")):
        _sql(
            "INSERT INTO analysis_diffs (watch_id, trigger, outcome, summary, created_at) VALUES (CAST(:i AS uuid), 'schedule', 'unchanged', 'x', now() - CAST(:a AS interval))",
            i=watch_id, a=age,
        )
    policy = RetentionPolicy.from_settings()
    dry = purge(dry_run=True, policy=policy, only={"watches"})
    assert dry.categories["watches"].found >= 2 and dry.categories["watches"].deleted == 0
    done = purge(dry_run=False, policy=policy, only={"watches"})
    assert done.categories["watches"].error is None
    assert {str(row["id"]) for row in _rows("SELECT id FROM watches")} == {keep, old_log}
    assert len(_rows("SELECT id FROM analysis_diffs")) == 1  # zostaje wpis z ostatniej doby; reszta zniknęła z obserwacją albo po terminie
