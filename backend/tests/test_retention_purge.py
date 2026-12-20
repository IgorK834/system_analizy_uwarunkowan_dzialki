"""Retencja danych i czyszczenie (#342, ADR-042): ``python -m app.maintenance purge``.

Testy z bazą używają prawdziwego PostgreSQL (migracja 051); pliki kafli i artefaktów żyją wyłącznie w ``tmp_path``.
Każdy test sprząta własne wiersze, a progi domyślne nie dotykają świeżych danych innych testów.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.access_control import make_analysis_token
from app.db.session import SessionLocal, advisory_lock_engine, engine
from app.main import app
from app.maintenance import __main__ as maintenance_cli
from app.maintenance.retention import (
    LOCK_KEY,
    PurgeLockBusyError,
    RetentionPolicy,
    purge,
)
from app.models.analysis import Analysis
from app.models.analysis_pending_document import AnalysisPendingDocument
from app.models.mpzp_parameter import MpzpParameter
from app.models.mpzp_zone import MpzpZone
from app.models.parcel import Parcel
from app.models.source_record import SourceRecord

pytestmark = pytest.mark.integration

client = TestClient(app)
WKT = "SRID=2180;MULTIPOLYGON(((0 0,10 0,10 10,0 10,0 0)))"
OLD = datetime.now(timezone.utc) - timedelta(days=400)
RECENT = datetime.now(timezone.utc) - timedelta(days=5)


def _policy(**changes: int) -> RetentionPolicy:
    return replace(RetentionPolicy(365, 45, 1, 30, 24, 180, 2), **changes)


def _make_analysis(
    analyzed_at: datetime,
    *,
    last_accessed_at: datetime | None = None,
    with_children: bool = True,
) -> tuple[int, int]:
    with SessionLocal() as db:
        parcel = Parcel(parcel_identifier=f"ret-{uuid.uuid4().hex[:12]}", geometry=WKT, area_sqm=100.0)
        db.add(parcel)
        db.flush()
        analysis = Analysis(
            parcel_id=parcel.id, status="partial", analyzed_at=analyzed_at, last_accessed_at=last_accessed_at
        )
        db.add(analysis)
        db.flush()
        if with_children:
            zone = MpzpZone(analysis_id=analysis.id, zone_symbol="MN")
            db.add(zone)
            db.flush()
            db.add(MpzpParameter(mpzp_zone_id=zone.id, parameter_name="max_height"))
            db.add(SourceRecord(analysis_id=analysis.id, source_name="ULDK"))
            db.add(
                AnalysisPendingDocument(
                    analysis_id=analysis.id,
                    requested_url="https://example.test/a.pdf",
                    media_type="application/pdf",
                    content=b"%PDF",
                    content_sha256="a" * 64,
                    size_bytes=4,
                )
            )
        db.commit()
        return analysis.id, parcel.id


def _cleanup(analysis_ids: list[int], parcel_ids: list[int]) -> None:
    with engine.begin() as connection:
        for table in ("analysis_pending_documents", "source_records", "mpzp_zones"):
            if table == "mpzp_zones":
                connection.execute(
                    text("DELETE FROM mpzp_parameters WHERE mpzp_zone_id IN (SELECT id FROM mpzp_zones WHERE analysis_id = ANY(:ids))"),
                    {"ids": analysis_ids},
                )
            connection.execute(text(f"DELETE FROM {table} WHERE analysis_id = ANY(:ids)"), {"ids": analysis_ids})  # noqa: S608
        connection.execute(text("DELETE FROM analyses WHERE id = ANY(:ids)"), {"ids": analysis_ids})
        connection.execute(text("DELETE FROM analysis_tombstones WHERE analysis_id = ANY(:ids)"), {"ids": analysis_ids})
        connection.execute(text("DELETE FROM parcels WHERE id = ANY(:ids)"), {"ids": parcel_ids})


@pytest.fixture
def analyses():
    created: list[tuple[int, int]] = []

    def make(*args, **kwargs) -> int:
        analysis_id, parcel_id = _make_analysis(*args, **kwargs)
        created.append((analysis_id, parcel_id))
        return analysis_id

    yield make
    if created:
        _cleanup([a for a, _ in created], [p for _, p in created])


def _count(table: str, where: str, **params) -> int:
    with engine.connect() as connection:
        return int(connection.execute(text(f"SELECT count(*) FROM {table} WHERE {where}"), params).scalar_one())  # noqa: S608


# --- analizy ---------------------------------------------------------------------------------------------------


def test_dry_run_reports_counts_and_changes_nothing(analyses) -> None:
    idle = analyses(OLD)
    analyses(RECENT)

    report = purge(dry_run=True, policy=_policy(), only={"analyses"})

    assert report.dry_run is True
    assert report.categories["analyses"].found >= 1
    assert report.categories["analyses"].deleted == 0
    assert _count("analyses", "id = :id", id=idle) == 1
    assert _count("analysis_tombstones", "analysis_id = :id", id=idle) == 0


def test_purge_removes_idle_analyses_with_children_and_keeps_accessed_and_recent(analyses) -> None:
    idle = [analyses(OLD) for _ in range(3)]  # partia 2 => dwie transakcje
    accessed = analyses(OLD, last_accessed_at=RECENT)
    recent = analyses(RECENT)
    with engine.connect() as connection:
        parcel_id = connection.execute(text("SELECT parcel_id FROM analyses WHERE id = :id"), {"id": idle[0]}).scalar_one()

    report = purge(dry_run=False, policy=_policy(), only={"analyses"})

    assert report.categories["analyses"].deleted >= 3
    assert report.failed is False
    for analysis_id in idle:
        assert _count("analyses", "id = :id", id=analysis_id) == 0
        assert _count("analysis_tombstones", "analysis_id = :id", id=analysis_id) == 1
        assert _count("source_records", "analysis_id = :id", id=analysis_id) == 0
        assert _count("mpzp_zones", "analysis_id = :id", id=analysis_id) == 0
        assert _count("analysis_pending_documents", "analysis_id = :id", id=analysis_id) == 0
    assert _count("analyses", "id = ANY(:ids)", ids=[accessed, recent]) == 2
    assert _count("mpzp_parameters", "mpzp_zone_id IN (SELECT id FROM mpzp_zones WHERE analysis_id = :id)", id=accessed) == 1
    assert _count("parcels", "id = :id", id=parcel_id) == 1  # działka (dane publiczne) zostaje


def test_expired_analysis_gives_404_with_explicit_message_on_every_endpoint(analyses) -> None:
    analysis_id = analyses(OLD)
    purge(dry_run=False, policy=_policy(), only={"analyses"})
    token = make_analysis_token(analysis_id)

    responses = [
        client.get(f"/report/{analysis_id}?access_token={token}"),
        client.get(f"/report/{analysis_id}/annex?access_token={token}"),
        client.get(f"/report/{analysis_id}/audit.zip?access_token={token}"),
        client.post(f"/analyze/{analysis_id}/links", headers={"X-Analysis-Token": token}),
        client.get(f"/analyze/{analysis_id}/pending-document", headers={"X-Analysis-Token": token}),
        client.get(f"/analyze/{analysis_id}", headers={"X-Analysis-Token": token}),
        client.post(
            "/analyze/resume", json={"analysis_id": analysis_id, "access_token": token, "zone_symbol": "230_U"}
        ),
    ]

    for response in responses:
        assert response.status_code == 404, response.request.url
        body = response.json()
        assert body["error"] == "ANALYSIS_EXPIRED"
        assert "wygasła" in body["detail"]
        assert body["request_id"]
        assert response.headers["X-Request-ID"] == body["request_id"]


def test_unknown_analysis_keeps_plain_not_found() -> None:
    unknown = 2_000_000_000
    response = client.get(f"/report/{unknown}?access_token={make_analysis_token(unknown)}")

    assert response.status_code == 404
    assert response.json()["error"] == "NOT_FOUND"


def test_read_marks_last_access_at_most_once_a_day(analyses) -> None:
    analysis_id = analyses(RECENT, with_children=False)
    token = make_analysis_token(analysis_id)
    assert _count("analyses", "id = :id AND last_accessed_at IS NULL", id=analysis_id) == 1

    assert client.post(f"/analyze/{analysis_id}/links", headers={"X-Analysis-Token": token}).status_code == 200
    with engine.connect() as connection:
        first = connection.execute(text("SELECT last_accessed_at FROM analyses WHERE id = :id"), {"id": analysis_id}).scalar_one()
    assert first is not None

    assert client.post(f"/analyze/{analysis_id}/links", headers={"X-Analysis-Token": token}).status_code == 200
    with engine.connect() as connection:
        second = connection.execute(text("SELECT last_accessed_at FROM analyses WHERE id = :id"), {"id": analysis_id}).scalar_one()
    assert second == first  # bez zapisu przy każdym odczycie


def test_read_extends_retention(analyses) -> None:
    analysis_id = analyses(OLD, with_children=False)
    token = make_analysis_token(analysis_id)

    assert client.post(f"/analyze/{analysis_id}/links", headers={"X-Analysis-Token": token}).status_code == 200
    purge(dry_run=False, policy=_policy(), only={"analyses"})

    assert _count("analyses", "id = :id", id=analysis_id) == 1


# --- blokada, CLI --------------------------------------------------------------------------------------------------


def test_second_purge_is_refused_while_the_lock_is_held_but_dry_run_is_not(capsys: pytest.CaptureFixture[str]) -> None:
    holder = advisory_lock_engine().connect()
    try:
        assert holder.execute(text("SELECT pg_try_advisory_lock(hashtextextended(:k, 0))"), {"k": LOCK_KEY}).scalar()

        with pytest.raises(PurgeLockBusyError):
            purge(dry_run=False, policy=_policy(), only={"rate_limit_counters"})
        assert purge(dry_run=True, policy=_policy(), only={"rate_limit_counters"}).categories["rate_limit_counters"].deleted == 0

        assert maintenance_cli.main(["purge", "--only", "rate_limit_counters"]) == maintenance_cli.EXIT_LOCK_BUSY
        assert json.loads(capsys.readouterr().out)["lock_acquired"] is False
    finally:
        holder.close()

    assert purge(dry_run=False, policy=_policy(), only={"rate_limit_counters"}).failed is False  # blokada zwolniona


def test_cli_prints_one_json_line_and_validates_thresholds(capsys: pytest.CaptureFixture[str]) -> None:
    assert maintenance_cli.main(["purge", "--dry-run", "--only", "analyses", "--only", "tile_cache"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["dry_run"] is True
    assert set(output["categories"]) == {"analyses", "tile_cache"}
    assert output["categories"]["analyses"]["deleted"] == 0

    assert maintenance_cli.main(["purge", "--dry-run", "--analysis-days", "0"]) == 2
    with pytest.raises(ValueError):
        purge(dry_run=True, only={"nie-ma"})


def test_failing_category_does_not_stop_the_others(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from app.maintenance import retention

    def boom(*_args, **_kwargs):
        raise RuntimeError("awaria")

    monkeypatch.setattr(retention, "_purge_analyses", boom)
    report = purge(dry_run=True, policy=_policy(), only={"analyses", "tile_cache"}, tile_cache_dir=tmp_path)

    assert report.failed is True
    assert report.categories["analyses"].error == "RuntimeError"
    assert report.categories["tile_cache"].error is None


# --- tabele pomocnicze ---------------------------------------------------------------------------------------------


def test_stale_rate_limit_counters_and_llm_cache_are_purged() -> None:
    tag = uuid.uuid4().hex[:10]
    with engine.begin() as connection:
        for index, age in enumerate(("2 days", "2 days", "2 days", "1 minute")):
            connection.execute(
                text("INSERT INTO rate_limit_counters VALUES (:p, :c, now() - CAST(:age AS interval), 1)"),
                {"p": f"ret-{tag}", "c": f"c{index}", "age": age},
            )
        for key, age in ((f"old-{tag}", "400 days"), (f"new-{tag}", "1 day")):
            connection.execute(
                text(
                    "INSERT INTO mpzp_llm_extractions (cache_key, document_sha256, block_sha256, prompt_version, "
                    "schema_version, model_id, params_hash, status, created_at) "
                    "VALUES (:k, 'd', 'b', 'p', 's', 'm', 'h', 'ok', now() - CAST(:age AS interval))"
                ),
                {"k": key, "age": age},
            )
    try:
        dry = purge(dry_run=True, policy=_policy(), only={"rate_limit_counters", "llm_cache"})
        assert dry.categories["rate_limit_counters"].found >= 3
        assert dry.categories["llm_cache"].found >= 1
        assert _count("rate_limit_counters", "policy = :p", p=f"ret-{tag}") == 4

        report = purge(dry_run=False, policy=_policy(), only={"rate_limit_counters", "llm_cache"})

        assert report.categories["rate_limit_counters"].deleted >= 3
        assert _count("rate_limit_counters", "policy = :p", p=f"ret-{tag}") == 1
        assert _count("mpzp_llm_extractions", "cache_key = :k", k=f"old-{tag}") == 0
        assert _count("mpzp_llm_extractions", "cache_key = :k", k=f"new-{tag}") == 1
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM rate_limit_counters WHERE policy = :p"), {"p": f"ret-{tag}"})
            connection.execute(text("DELETE FROM mpzp_llm_extractions WHERE cache_key LIKE :k"), {"k": f"%-{tag}"})


# --- pliki -----------------------------------------------------------------------------------------------------


def _file(path: Path, age_days: float, size: int = 10) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    stamp = time.time() - age_days * 86_400
    os.utime(path, (stamp, stamp))
    return path


def test_tile_cache_removes_only_expired_files_and_spares_terrain_store(tmp_path: Path) -> None:
    old = _file(tmp_path / "ortofoto" / "v1" / "12" / "1" / "2.jpg", 60, 100)
    fresh = _file(tmp_path / "ortofoto" / "v1" / "12" / "1" / "3.jpg", 1)
    terrain = _file(tmp_path / "terrain" / "release" / "9" / "1" / "1.png", 400)

    dry = purge(dry_run=True, policy=_policy(), only={"tile_cache"}, tile_cache_dir=tmp_path, protected_tile_dir=tmp_path / "terrain")
    assert dry.categories["tile_cache"].found == 1 and dry.categories["tile_cache"].deleted == 0
    assert old.exists()

    report = purge(dry_run=False, policy=_policy(), only={"tile_cache"}, tile_cache_dir=tmp_path, protected_tile_dir=tmp_path / "terrain")

    tiles = report.categories["tile_cache"]
    assert (tiles.found, tiles.deleted, tiles.bytes_freed) == (1, 1, 100)
    assert not old.exists() and fresh.exists() and terrain.exists()


def test_missing_tile_cache_directory_is_not_an_error(tmp_path: Path) -> None:
    report = purge(dry_run=False, policy=_policy(), only={"tile_cache"}, tile_cache_dir=tmp_path / "nie-ma")

    assert report.failed is False and report.categories["tile_cache"].found == 0


def _artifact_fixture(store: Path):
    """Źródło z 4 wydaniami (r4 aktywne), artefakt na każde wydanie, współdzielony r1+r4 i osierocony."""
    tag = uuid.uuid4().hex[:10]
    old = datetime.now(timezone.utc) - timedelta(days=100)
    ids: dict[str, int] = {}
    with engine.begin() as connection:
        ids["source"] = connection.execute(
            text("INSERT INTO data_sources (source_id, owner, status) VALUES (:s, 'test', 'active') RETURNING id"),
            {"s": f"ret-{tag}"},
        ).scalar_one()
        ids["parcels"] = []
        releases = []
        for index in range(1, 5):
            releases.append(
                connection.execute(
                    text(
                        "INSERT INTO data_releases (data_source_id, version_label, published_at, is_active) "
                        "VALUES (:s, :v, :p, :a) RETURNING id"
                    ),
                    {"s": ids["source"], "v": f"v{index}", "p": old + timedelta(days=index), "a": index == 4},
                ).scalar_one()
            )
        ids["releases"] = releases  # type: ignore[assignment]
        names = {"a1": [0], "a2": [1], "a3": [2], "a4": [3], "shared": [0, 3], "orphan": []}
        for name, release_indexes in names.items():
            path = _file(store / f"ret-{tag}" / name / "data.bin", 100, 50)
            artifact_id = connection.execute(
                text(
                    "INSERT INTO source_artifacts (data_source_id, uri, content_hash, size_bytes, fetched_at) "
                    "VALUES (:s, :u, :h, 50, :f) RETURNING id"
                ),
                {"s": ids["source"], "u": str(path), "h": f"{name}-{tag}", "f": old},
            ).scalar_one()
            ids[name] = path  # type: ignore[assignment]
            for position in release_indexes:
                parcel_id = connection.execute(
                    text("INSERT INTO parcels (parcel_identifier, geometry, area_sqm) VALUES (:i, ST_GeomFromText(:g, 2180), 1) RETURNING id"),
                    {"i": f"ret-art-{name}{position}-{tag}", "g": WKT.split(";", 1)[1]},
                ).scalar_one()
                ids["parcels"].append(parcel_id)
                connection.execute(
                    text(
                        "INSERT INTO parcel_versions (parcel_id, geometry, source_artifact_id, data_release_id, valid_from, "
                        "published_at, content_hash) VALUES (:p, ST_GeomFromText(:g, 2180), :a, :r, now(), now(), :h)"
                    ),
                    {"p": parcel_id, "g": WKT.split(";", 1)[1], "a": artifact_id, "r": releases[position], "h": f"{name}{position}-{tag}"},
                )
    return ids


def _drop_artifact_fixture(ids: dict) -> None:
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM parcel_versions WHERE parcel_id = ANY(:p)"), {"p": ids["parcels"]})
        connection.execute(text("DELETE FROM source_artifacts WHERE data_source_id = :s"), {"s": ids["source"]})
        connection.execute(text("DELETE FROM data_releases WHERE data_source_id = :s"), {"s": ids["source"]})
        connection.execute(text("DELETE FROM data_sources WHERE id = :s"), {"s": ids["source"]})
        connection.execute(text("DELETE FROM parcels WHERE id = ANY(:p)"), {"p": ids["parcels"]})


def test_import_artifacts_keep_active_release_plus_n_and_shared_files(tmp_path: Path) -> None:
    ids = _artifact_fixture(tmp_path)
    try:
        dry = purge(dry_run=True, policy=_policy(artifact_keep_releases=1), only={"import_artifacts"}, artifact_dir=tmp_path)
        assert (dry.categories["import_artifacts"].found, dry.categories["import_artifacts"].deleted) == (2, 0)
        assert all(ids[name].exists() for name in ("a1", "a2", "a3", "a4", "shared", "orphan"))

        report = purge(dry_run=False, policy=_policy(artifact_keep_releases=1), only={"import_artifacts"}, artifact_dir=tmp_path)

        artifacts = report.categories["import_artifacts"]
        assert (artifacts.found, artifacts.deleted, artifacts.bytes_freed) == (2, 2, 100)
        # r4 aktywne i r3 (N=1) zostają; a1/a2 odwołują się tylko do starszych wydań; współdzielony i osierocony zostają
        assert not ids["a1"].exists() and not ids["a2"].exists()
        assert ids["a3"].exists() and ids["a4"].exists() and ids["shared"].exists() and ids["orphan"].exists()
        assert not ids["a1"].parent.exists()  # pusty katalog skrótu usunięty
        assert _count("source_artifacts", "data_source_id = :s", s=ids["source"]) == 6  # wiersze (pochodzenie) zostają

        again = purge(dry_run=False, policy=_policy(artifact_keep_releases=1), only={"import_artifacts"}, artifact_dir=tmp_path)
        assert again.categories["import_artifacts"].found == 0  # idempotentne
    finally:
        _drop_artifact_fixture(ids)


def test_import_artifacts_outside_the_store_and_recent_ones_are_never_deleted(tmp_path: Path) -> None:
    store = tmp_path / "store"
    store.mkdir()
    ids = _artifact_fixture(store)
    try:
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        report = purge(dry_run=False, policy=_policy(artifact_keep_releases=0), only={"import_artifacts"}, artifact_dir=elsewhere)
        assert report.categories["import_artifacts"].deleted == 0
        report = purge(
            dry_run=False, policy=_policy(artifact_keep_releases=0, artifact_min_age_days=200), only={"import_artifacts"}, artifact_dir=store
        )
        assert report.categories["import_artifacts"].deleted == 0  # za młode wobec progu minimalnego wieku
        assert all(ids[name].exists() for name in ("a1", "a2", "a3", "a4", "shared"))
    finally:
        _drop_artifact_fixture(ids)


def test_expiry_lookup_never_turns_a_missing_analysis_into_a_server_error() -> None:
    from fastapi import HTTPException

    from app.services.analysis_retention import not_found_error, touch_analysis

    class _NoEngine:  # sesja bez silnika (np. atrapa w testach) i awaria zapytania
        def get_bind(self):
            raise RuntimeError("brak silnika")

    error = not_found_error(_NoEngine(), 5)  # type: ignore[arg-type]
    assert isinstance(error, HTTPException) and error.status_code == 404
    touch_analysis(_NoEngine(), 5)  # type: ignore[arg-type]  # nie rzuca


def test_finished_analysis_jobs_are_purged_after_the_threshold_but_active_ones_stay() -> None:
    tag = uuid.uuid4().hex[:10]
    ids: dict[str, str] = {}
    with engine.begin() as connection:
        for name, status, age in (
            ("old_done", "succeeded", "3 days"),
            ("old_failed", "failed", "3 days"),
            ("fresh_done", "succeeded", "1 hour"),
            ("old_running", "running", "3 days"),
        ):
            ids[name] = str(
                connection.execute(
                    text(
                        "INSERT INTO analysis_jobs (status, request, finished_at) "
                        "VALUES (:s, CAST(:r AS jsonb), CASE WHEN :s = 'running' THEN NULL ELSE now() - CAST(:a AS interval) END) "
                        "RETURNING id"
                    ),
                    {"s": status, "r": f'{{"tag": "{tag}"}}', "a": age},
                ).scalar_one()
            )
    try:
        dry = purge(dry_run=True, policy=_policy(analysis_job_hours=24), only={"analysis_jobs"})
        assert dry.categories["analysis_jobs"].found >= 2
        assert _count("analysis_jobs", "id = CAST(:i AS uuid)", i=ids["old_done"]) == 1

        report = purge(dry_run=False, policy=_policy(analysis_job_hours=24), only={"analysis_jobs"})

        assert report.categories["analysis_jobs"].deleted >= 2
        assert _count("analysis_jobs", "id = CAST(:i AS uuid)", i=ids["old_done"]) == 0
        assert _count("analysis_jobs", "id = CAST(:i AS uuid)", i=ids["old_failed"]) == 0
        assert _count("analysis_jobs", "id = CAST(:i AS uuid)", i=ids["fresh_done"]) == 1
        assert _count("analysis_jobs", "id = CAST(:i AS uuid)", i=ids["old_running"]) == 1
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM analysis_jobs WHERE request->>'tag' = :t"), {"t": tag})
