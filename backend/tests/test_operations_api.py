"""BK-806: panel operacyjny — dostęp tylko z kluczem administracyjnym, dashboard, publikacja i wycofanie wydań."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.settings import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.imports.application.scheduler import PartitionOutcome
from app.modules.imports.infrastructure.scheduler_repository import PostgresSchedulerRepository

pytestmark = pytest.mark.integration
HEADERS = {"X-Admin-Key": "klucz-ops"}


@pytest.fixture()
def source(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(settings, "admin_api_keys", "ops:klucz-ops")
    name = f"op-{uuid.uuid4().hex[:8]}"
    yield name
    with SessionLocal() as db:
        for table in ("import_partitions", "import_release_manifests"):
            db.execute(text(f"DELETE FROM {table} WHERE source = :s"), {"s": name})
        db.execute(text("DELETE FROM import_alert_state WHERE alert_key LIKE :p"), {"p": f"import:{name}:%"})
        db.commit()


def _seed(source: str, done: int, total: int) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        repo = PostgresSchedulerRepository(db)
        tercs = [f"12{i:04d}" for i in range(total)]
        repo.ensure_partitions(source, tercs)
        for partition in repo.claim(source, "seed", now, 600, done, __import__("datetime").timedelta(days=1)):
            repo.complete(partition.key, "seed", now, PartitionOutcome(f"sha-{partition.key.teryt}", 2, 100, 1), unchanged=False)


def test_endpoints_are_closed_without_a_valid_admin_key(source: str, monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    assert client.get("/api/v1/operations/imports", params={"source": source}).status_code in {401, 403}
    assert client.get("/api/v1/operations/imports", params={"source": source}, headers={"X-Admin-Key": "zly"}).status_code in {401, 403}
    monkeypatch.setattr(settings, "admin_api_keys", "")
    assert client.get("/api/v1/operations/imports", params={"source": source}, headers=HEADERS).status_code == 403  # fail closed
    assert client.post("/api/v1/operations/imports/rollback", json={"source": source, "reason": "test"}).status_code in {401, 403}


def test_dashboard_shows_real_coverage_and_publish_rollback_cycle(source: str) -> None:
    client = TestClient(app)
    _seed(source, done=3, total=4)
    dash = client.get("/api/v1/operations/imports", params={"source": source}, headers=HEADERS).json()
    assert dash["coverage"] == {"succeeded": 3, "expected": 4, "pct": 75.0}
    assert dash["counts"]["items_total"] == 6 and dash["active_release"] is None

    partial = client.post("/api/v1/operations/imports/publish", json={"source": source, "stage": "pilot"}, headers=HEADERS).json()
    assert partial["active"] is False and partial["complete"] is False and partial["coverage_pct"] == 75.0
    assert client.get("/api/v1/operations/imports", params={"source": source}, headers=HEADERS).json()["active_release"] is None

    _seed_rest = SessionLocal()
    with _seed_rest as db:
        repo = PostgresSchedulerRepository(db)
        now = datetime.now(timezone.utc)
        for p in repo.claim(source, "seed2", now, 600, 5, __import__("datetime").timedelta(days=1)):
            if p.status == "running" and p.last_success_at is None:
                repo.complete(p.key, "seed2", now, PartitionOutcome("sha-last", 1, 1, 1), unchanged=False)
    first = client.post("/api/v1/operations/imports/publish", json={"source": source, "stage": "pilot"}, headers=HEADERS).json()
    assert first["active"] is True and first["complete"] is True and first["coverage_pct"] == 100.0
    second = client.post("/api/v1/operations/imports/publish", json={"source": source, "stage": "region", "note": "etap regionu"}, headers=HEADERS).json()
    assert second["active"] is True
    back = client.post("/api/v1/operations/imports/rollback", json={"source": source, "reason": "wadliwe wydanie"}, headers=HEADERS)
    assert back.status_code == 200 and back.json()["active_manifest_id"] == first["manifest_id"]
    dash = client.get("/api/v1/operations/imports", params={"source": source}, headers=HEADERS).json()
    assert dash["active_release"]["id"] == first["manifest_id"] and len(dash["releases"]) == 3  # historia zostaje
    nothing = client.post("/api/v1/operations/imports/rollback", json={"source": source, "reason": "jeszcze raz"}, headers=HEADERS)
    assert nothing.status_code == 409


def test_input_validation_rejects_bad_source_and_stage(source: str) -> None:
    client = TestClient(app)
    assert client.get("/api/v1/operations/imports", params={"source": "../etc"}, headers=HEADERS).status_code == 422
    assert client.post("/api/v1/operations/imports/publish", json={"source": source, "stage": "galaxy"}, headers=HEADERS).status_code == 422
    assert client.post("/api/v1/operations/imports/rollback", json={"source": source, "reason": "x"}, headers=HEADERS).status_code == 422
