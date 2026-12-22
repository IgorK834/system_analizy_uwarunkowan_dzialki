"""Publiczne API ``/api/v1`` (#348, ADR-066): klucze, limity, partie, idempotencja i raport zbiorczy na prawdziwym PostgreSQL.

Pierwsza część sprawdza kontrakt HTTP bez workera (zlecenia zostają w kolejce). Dalej partia 30 działek przechodzi przez
dyspozytora i pętlę workera z atrapą analizy (zapisana analiza z zamrożonych odpowiedzi źródeł), a na końcu pełny przepływ
z prawdziwym workerem i zamrożonymi ULDK/KIMPZP/NMT: element udany, element nieistniejącej działki i element odrzucony.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import logging
import threading
import time
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.rate_limit import reset_all_rate_limiters, reset_shared_rate_limit_counters
from app.core.settings import settings
from app.db.session import SessionLocal
from app.main import app
from app.maintenance.retention import RetentionPolicy, purge
from app.modules.analysis.application.jobs import ClaimedAnalysisJob
from app.modules.analysis.batch_composition import batch_service
from app.modules.analysis.infrastructure.job_store import SqlAnalysisJobStore
from app.modules.analysis.worker import AnalysisWorker, WorkerConfig
from app.modules.analysis.worker_runtime import classify_error
from app.services.uldk import ParcelNotFoundError
from tests.test_analysis_singleflight import (  # noqa: F401 - fixtures: ``upstreams`` i autouse ``_isolated``
    PARCEL_ID,
    PARCEL_REQUEST,
    Upstreams,
    _fixture,
    _isolated,
    upstreams,
)

pytestmark = pytest.mark.integration

ADMIN = {"X-Admin-Key": "admin-secret-for-tests"}
BATCH = {"items": [{"parcel_identifier": "141801_4.0701.23/8", "ref": "A-1"}, {"parcel_identifier": "141801_4.0701.23/7"}]}


@pytest.fixture(autouse=True)
def _api_env(_isolated: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:  # noqa: F811 - po ``_isolated``, który wyłącza limiter
    monkeypatch.setattr(settings, "admin_api_keys", "ops:admin-secret-for-tests")
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_backend", "memory")
    monkeypatch.setattr(settings, "rate_limit_api_v1_per_minute", 100_000)
    reset_all_rate_limiters()

    def wipe() -> None:
        with SessionLocal() as db:
            for table in ("api_jobs", "api_batches", "analysis_jobs", "api_keys"):
                db.execute(text(f"DELETE FROM {table}"))  # noqa: S608
            db.commit()

    wipe()
    yield
    wipe()
    reset_all_rate_limiters()
    reset_shared_rate_limit_counters()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _rows(sql: str, **params: object) -> list[dict]:
    with SessionLocal() as db:
        return [dict(row) for row in db.execute(text(sql), params).mappings().all()]


def _issue(client: TestClient, **fields: object) -> tuple[dict[str, str], str]:
    body = {"name": "Bank X", "scopes": ["analyses:read", "analyses:write", "batches:read", "batches:write"], **fields}
    response = client.post("/api/v1/admin/api-keys", json=body, headers=ADMIN)
    assert response.status_code == 201, response.text
    payload = response.json()
    return {"Authorization": f"Bearer {payload['api_key']}"}, payload["key_id"]


# --- klucze: wydanie, przechowywanie, odwołanie --------------------------------------------------------------------------


def test_admin_issues_a_key_once_and_the_database_keeps_only_its_hash(client: TestClient) -> None:
    response = client.post("/api/v1/admin/api-keys", json={"name": "  Bank   X "}, headers=ADMIN)
    assert response.status_code == 201
    issued = response.json()
    key = issued["api_key"]
    assert key.startswith(f"dzk_{issued['key_id']}_") and issued["name"] == "Bank X" and issued["created_by"] == "ops"
    assert issued["scopes"] == ["analyses:read", "analyses:write"]
    assert (issued["rate_limit_per_minute"], issued["daily_quota"], issued["max_active_jobs"], issued["max_batch_items"]) == (
        settings.api_key_default_rate_limit_per_minute,
        settings.api_key_default_daily_quota,
        settings.api_key_default_max_active_jobs,
        settings.api_key_default_max_batch_items,
    )
    (row,) = _rows("SELECT * FROM api_keys")
    assert row["key_hash"] == hashlib.sha256(key.encode()).hexdigest() and key not in json.dumps(row, default=str)
    listing = client.get("/api/v1/admin/api-keys", headers=ADMIN)
    assert listing.status_code == 200 and key not in listing.text and "key_hash" not in listing.text and "api_key" not in listing.text
    assert "no-store" in listing.headers["cache-control"]


def test_admin_endpoints_fail_closed_without_the_admin_key(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get("/api/v1/admin/api-keys").status_code == 401
    assert client.post("/api/v1/admin/api-keys", json={"name": "x"}, headers={"X-Admin-Key": "wrong"}).status_code == 401
    monkeypatch.setattr(settings, "admin_api_keys", "")
    assert client.get("/api/v1/admin/api-keys", headers=ADMIN).status_code == 403
    assert _rows("SELECT count(*) AS n FROM api_keys")[0]["n"] == 0


def test_admin_validates_scopes_and_limits(client: TestClient) -> None:
    assert client.post("/api/v1/admin/api-keys", json={"name": "x", "scopes": ["root"]}, headers=ADMIN).status_code == 422
    assert client.post("/api/v1/admin/api-keys", json={"name": "x", "rate_limit_per_minute": 0}, headers=ADMIN).status_code == 422
    assert client.post("/api/v1/admin/api-keys", json={"name": "   "}, headers=ADMIN).status_code == 422
    bad = client.post("/api/v1/admin/api-keys", json={"name": "x", "daily_quota": -1}, headers=ADMIN)
    assert bad.json()["error"] == "VALIDATION_ERROR" and "daily_quota" in bad.json()["detail"]


def test_revoking_a_key_takes_effect_immediately_and_is_idempotent(client: TestClient) -> None:
    headers, key_id = _issue(client)
    assert client.get("/api/v1/usage", headers=headers).status_code == 200
    first = client.delete(f"/api/v1/admin/api-keys/{key_id}", headers=ADMIN)
    assert first.status_code == 200 and first.json()["revoked_at"] and first.json()["revoked_by"] == "ops"
    denied = client.get("/api/v1/usage", headers=headers)
    assert denied.status_code == 401 and denied.json()["error"] == "UNAUTHORIZED" and denied.headers["www-authenticate"] == "Bearer"
    again = client.delete(f"/api/v1/admin/api-keys/{key_id}", headers=ADMIN)
    assert again.json()["revoked_at"] == first.json()["revoked_at"]
    assert client.delete("/api/v1/admin/api-keys/aaaaaaaaaaaa", headers=ADMIN).status_code == 404
    assert client.delete("/api/v1/admin/api-keys/short", headers=ADMIN).status_code == 422


def test_admin_updates_limits_and_scopes_and_expiry(client: TestClient) -> None:
    headers, key_id = _issue(client)
    updated = client.patch(
        f"/api/v1/admin/api-keys/{key_id}",
        json={"daily_quota": 7, "scopes": ["analyses:read"], "expires_at": "2099-01-01T00:00:00Z"},
        headers=ADMIN,
    )
    assert updated.status_code == 200 and updated.json()["daily_quota"] == 7 and updated.json()["scopes"] == ["analyses:read"]
    assert updated.json()["rate_limit_per_minute"] == settings.api_key_default_rate_limit_per_minute  # reszta bez zmian
    assert client.get("/api/v1/usage", headers=headers).json()["daily_quota"] == 7
    assert client.post("/api/v1/batches", json=BATCH, headers=headers).status_code == 403  # zakres zdjęty
    cleared = client.patch(f"/api/v1/admin/api-keys/{key_id}", json={"clear_expiry": True}, headers=ADMIN)
    assert cleared.json()["expires_at"] is None
    assert client.patch("/api/v1/admin/api-keys/aaaaaaaaaaaa", json={"daily_quota": 1}, headers=ADMIN).status_code == 404
    client.patch(f"/api/v1/admin/api-keys/{key_id}", json={"expires_at": "2000-01-01T00:00:00Z"}, headers=ADMIN)
    assert client.get("/api/v1/usage", headers=headers).status_code == 401  # wygasły klucz


# --- uwierzytelnianie i zakresy -------------------------------------------------------------------------------------------


def test_requests_without_a_valid_key_are_401_with_one_message(client: TestClient) -> None:
    _, key_id = _issue(client)
    bodies = set()
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Basic abc"}, {"X-API-Key": "dzk_" + "a" * 12 + "_" + "b" * 43}):
        response = client.get("/api/v1/usage", headers=headers)
        assert response.status_code == 401 and response.json()["error"] == "UNAUTHORIZED"
        bodies.add(response.json()["detail"])
    assert len(bodies) == 1


def test_key_is_accepted_in_x_api_key_but_never_in_the_url(client: TestClient) -> None:
    headers, _ = _issue(client)
    key = headers["Authorization"].removeprefix("Bearer ")
    assert client.get("/api/v1/usage", headers={"X-API-Key": key}).status_code == 200
    for name in ("api_key", "apikey", "key", "access_token"):
        response = client.get(f"/api/v1/usage?{name}={key}", headers=headers)
        assert response.status_code == (400 if name != "access_token" else 200)
    rejected = client.get(f"/api/v1/usage?api_key={key}")
    assert rejected.status_code == 400 and key not in rejected.text and "nagłówku" in rejected.json()["detail"]


def test_scopes_are_enforced_per_endpoint(client: TestClient) -> None:
    reader, _ = _issue(client, scopes=["analyses:read"])
    assert client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers=reader).status_code == 403
    assert client.post("/api/v1/batches", json=BATCH, headers=reader).status_code == 403
    assert client.get("/api/v1/batches/" + "0" * 8 + "-0000-0000-0000-" + "0" * 12, headers=reader).status_code == 403
    denied = client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers=reader)
    assert denied.json()["error"] == "INSUFFICIENT_SCOPE" and "analyses:write" in denied.json()["detail"]
    assert client.get("/api/v1/usage", headers=reader).status_code == 200  # zużycie nie wymaga zakresu


def test_the_key_value_never_reaches_logs_or_error_bodies(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    headers, _ = _issue(client)
    key = headers["Authorization"].removeprefix("Bearer ")
    secret = key.split("_", 2)[2]
    client.get("/api/v1/usage", headers=headers)
    client.get("/api/v1/analyses/not-a-uuid", headers=headers)
    bad = client.get("/api/v1/usage", headers={"Authorization": "Bearer " + key[:-2] + "zz"})
    assert bad.status_code == 401 and secret not in bad.text
    assert secret not in caplog.text


def test_public_responses_are_never_cached_and_cors_follows_the_app_configuration(client: TestClient) -> None:
    headers, _ = _issue(client)
    response = client.get("/api/v1/usage", headers=headers)
    assert response.headers["cache-control"] == "private, no-store" and response.headers["referrer-policy"] == "no-referrer"
    assert client.get("/api/v1/usage").headers["cache-control"] == "private, no-store"  # także odpowiedź błędu
    origin = settings.backend_cors_origins[0]
    preflight = client.options(
        "/api/v1/analyses",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,idempotency-key"},
    )
    assert preflight.status_code == 200 and preflight.headers["access-control-allow-origin"] == origin
    foreign = client.options(
        "/api/v1/analyses", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    )
    assert "access-control-allow-origin" not in foreign.headers


# --- limity ------------------------------------------------------------------------------------------------------------------


def test_requests_per_minute_are_limited_per_key_not_per_client(client: TestClient) -> None:
    slow, _ = _issue(client, name="slow", rate_limit_per_minute=2)
    fast, _ = _issue(client, name="fast", rate_limit_per_minute=50)
    assert [client.get("/api/v1/usage", headers=slow).status_code for _ in range(2)] == [200, 200]
    limited = client.get("/api/v1/usage", headers=slow)
    assert limited.status_code == 429 and limited.json()["error"] == "RATE_LIMITED" and int(limited.headers["retry-after"]) >= 1
    assert limited.headers["ratelimit-limit"] == "2"
    assert client.get("/api/v1/usage", headers=fast).status_code == 200  # drugi klucz z tego samego adresu nie jest dotknięty


def test_the_ip_limit_runs_before_the_key_is_checked(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.routers.api_auth import api_v1_ip_limit

    monkeypatch.setattr(api_v1_ip_limit.limiter, "_limit", 2)  # type: ignore[attr-defined]
    api_v1_ip_limit.limiter.reset()  # type: ignore[attr-defined]
    assert [client.get("/api/v1/usage").status_code for _ in range(2)] == [401, 401]
    assert client.get("/api/v1/usage").status_code == 429


def test_daily_quota_rejects_the_whole_batch_and_creates_nothing(client: TestClient) -> None:
    headers, key_id = _issue(client, daily_quota=3)
    assert client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers=headers).status_code == 202
    over = client.post("/api/v1/batches", json={"items": [{"parcel_identifier": f"141801_4.0701.23/{n}"} for n in range(1, 4)]}, headers=headers)
    assert over.status_code == 429 and over.json()["error"] == "QUOTA_EXCEEDED" and int(over.headers["retry-after"]) >= 1
    assert "3" in over.json()["detail"]
    assert _rows("SELECT count(*) AS n FROM api_batches")[0]["n"] == 0
    exact = client.post("/api/v1/batches", json={"items": [{"parcel_identifier": f"141801_4.0701.23/{n}"} for n in range(1, 3)]}, headers=headers)
    assert exact.status_code == 202
    usage = client.get("/api/v1/usage", headers=headers).json()
    assert (usage["used_last_24h"], usage["daily_quota"]) == (3, 3)
    last = client.post("/api/v1/analyses", json={"method": "map", "lon": 21.0, "lat": 52.2}, headers=headers)
    assert last.status_code == 429 and last.json()["error"] == "QUOTA_EXCEEDED"


def test_rejected_items_do_not_use_the_daily_quota(client: TestClient) -> None:
    headers, _ = _issue(client, daily_quota=1)
    response = client.post(
        "/api/v1/batches", json={"items": [{"parcel_identifier": "x"}, {"parcel_identifier": "141801_4.0701.23/8"}]}, headers=headers
    )
    assert response.status_code == 202
    assert [i["status"] for i in response.json()["items"]] == ["rejected", "pending"]
    assert client.get("/api/v1/usage", headers=headers).json()["used_last_24h"] == 1


def test_concurrency_limit_applies_to_single_analyses(client: TestClient) -> None:
    headers, _ = _issue(client, max_active_jobs=1)
    first = client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers=headers)
    assert first.status_code == 202
    second = client.post("/api/v1/analyses", json={"method": "map", "lon": 21.0, "lat": 52.2}, headers=headers)
    assert second.status_code == 429 and second.json()["error"] == "CONCURRENCY_LIMIT" and second.headers["retry-after"]
    assert client.delete(first.json()["status_url"], headers=headers).status_code == 200  # anulowane zadanie zwalnia miejsce
    assert client.post("/api/v1/analyses", json={"method": "map", "lon": 21.0, "lat": 52.2}, headers=headers).status_code == 202


# --- pojedyncze analizy --------------------------------------------------------------------------------------------------


def test_single_analysis_is_queued_and_visible_only_to_its_key(client: TestClient) -> None:
    owner, _ = _issue(client, name="owner")
    other, _ = _issue(client, name="other")
    created = client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers=owner)
    assert created.status_code == 202, created.text
    body = created.json()
    job_id = body["job_id"]
    assert body["status"] == "queued" and body["status_url"] == f"/api/v1/analyses/{job_id}" and body["idempotent_replay"] is False
    assert created.headers["location"] == body["status_url"] and "no-store" in created.headers["cache-control"]
    (job,) = _rows("SELECT status, request, priority FROM analysis_jobs WHERE id = :id", id=job_id)
    assert job["status"] == "queued" and job["request"] == PARCEL_REQUEST and job["priority"] == 0

    status = client.get(body["status_url"], headers=owner)
    assert status.status_code == 200 and status.json()["status"] == "queued" and len(status.json()["sections"]) == 6
    etag = status.headers["etag"]
    assert client.get(body["status_url"], headers={**owner, "If-None-Match": etag}).status_code == 304
    # cudze i nieistniejące zlecenie wyglądają tak samo
    foreign = client.get(body["status_url"], headers=other)
    missing = client.get("/api/v1/analyses/" + "1" * 8 + "-1111-1111-1111-" + "1" * 12, headers=other)
    assert foreign.status_code == missing.status_code == 404 and foreign.json()["detail"] == missing.json()["detail"]
    assert client.delete(body["status_url"], headers=other).status_code == 404
    assert client.get("/api/v1/analyses/" + "z" * 36, headers=owner).status_code == 422
    assert client.get(f"{body['status_url']}/report.pdf", headers=other).status_code == 404
    not_ready = client.get(f"{body['status_url']}/report.pdf", headers=owner)
    assert not_ready.status_code == 409
    cancelled = client.delete(body["status_url"], headers=owner)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert client.delete(body["status_url"], headers=owner).json()["status"] == "cancelled"  # idempotentne


def test_single_analysis_is_idempotent_per_key_and_rejects_a_changed_body(client: TestClient) -> None:
    headers, _ = _issue(client)
    other, _ = _issue(client, name="other")
    first = client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers={**headers, "Idempotency-Key": "run-1"})
    assert first.status_code == 202
    replay = client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers={**headers, "Idempotency-Key": "run-1"})
    assert replay.status_code == 200 and replay.json()["job_id"] == first.json()["job_id"]
    assert replay.json()["idempotent_replay"] is True and replay.headers["idempotent-replayed"] == "true"
    assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 1
    assert client.get("/api/v1/usage", headers=headers).json()["used_last_24h"] == 1  # powtórzenie nie zużywa budżetu
    changed = client.post("/api/v1/analyses", json={"method": "map", "lon": 21.0, "lat": 52.2}, headers={**headers, "Idempotency-Key": "run-1"})
    assert changed.status_code == 409 and changed.json()["error"] == "IDEMPOTENCY_KEY_REUSED"
    # ten sam klucz idempotencji innego klucza API to inne zlecenie
    foreign = client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers={**other, "Idempotency-Key": "run-1"})
    assert foreign.status_code == 202 and foreign.json()["job_id"] != first.json()["job_id"]
    bad = client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers={**headers, "Idempotency-Key": "bad key"})
    assert bad.status_code == 422 and bad.json()["error"] == "INVALID_BATCH_INPUT" and "Idempotency-Key" in bad.json()["detail"]


def test_parallel_idempotent_posts_create_exactly_one_job(client: TestClient) -> None:
    headers, _ = _issue(client)
    results: list[int] = []

    def post() -> None:
        results.append(client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers={**headers, "Idempotency-Key": "same"}).status_code)

    threads = [threading.Thread(target=post) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [200] * 5 + [202]
    assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 1


def test_parallel_requests_cannot_overspend_the_daily_quota(client: TestClient) -> None:
    headers, _ = _issue(client, daily_quota=3, max_active_jobs=20, rate_limit_per_minute=1000)
    results: list[int] = []

    def post(n: int) -> None:
        body = {"method": "parcel_id", "parcel_identifier": f"141801_4.0701.23/{n}"}
        results.append(client.post("/api/v1/analyses", json=body, headers=headers).status_code)

    threads = [threading.Thread(target=post, args=(n,)) for n in range(1, 9)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [202] * 3 + [429] * 5
    assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 3


def test_the_queue_kill_switch_makes_the_public_api_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    headers, _ = _issue(client)
    monkeypatch.setattr(settings, "analysis_async_enabled", False)
    assert client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers=headers).status_code == 503
    assert client.post("/api/v1/batches", json=BATCH, headers=headers).status_code == 503


def test_invalid_analysis_bodies_get_a_precise_422(client: TestClient) -> None:
    headers, _ = _issue(client)
    response = client.post("/api/v1/analyses", json={"method": "parcel_id", "parcel_identifier": "x"}, headers=headers)
    assert response.status_code == 422 and response.json()["error"] == "VALIDATION_ERROR" and "parcel_identifier" in response.json()["detail"]
    assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 0


# --- partie: przyjęcie, odrzucenia, dyspozytor --------------------------------------------------------------------------------


def test_batch_marks_bad_items_individually_and_dispatches_within_the_active_job_limit(client: TestClient) -> None:
    headers, _ = _issue(client, max_active_jobs=2)
    items = [
        {"parcel_identifier": "141801_4.0701.23/8", "ref": "A-1"},
        {"parcel_identifier": "abc"},
        {"parcel_identifier": "141801_4.0701.23/8", "ref": "dup"},
        {"parcel_identifier": "141801_4.0701.23/7"},
        {"parcel_identifier": "141801_4.0701.23/6"},
    ]
    created = client.post("/api/v1/batches", json={"items": items, "label": "Portfel Q4"}, headers=headers)
    assert created.status_code == 202, created.text
    body = created.json()
    assert body["status"] == "processing" and body["finished"] is False and body["label"] == "Portfel Q4"
    assert [i["status"] for i in body["items"]] == ["pending", "rejected", "rejected", "pending", "pending"]
    assert [i["error"]["code"] for i in body["items"] if i["error"]] == ["INVALID_PARCEL_IDENTIFIER", "DUPLICATE_IN_BATCH"]
    assert body["counts"] == {"pending": 3, "rejected": 2} and body["item_count"] == 5
    assert created.headers["location"] == f"/api/v1/batches/{body['batch_id']}" and "no-store" in created.headers["cache-control"]
    assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 0  # nic nie wchodzi do kolejki przed dyspozytorem

    service = batch_service()
    assert service.dispatch_pending(max_queue_depth=200) == 2  # limit aktywnych zadań klucza
    assert service.dispatch_pending(max_queue_depth=200) == 0  # nic więcej, dopóki aktywne zadania trwają
    jobs = _rows("SELECT status, priority, request FROM analysis_jobs")
    assert len(jobs) == 2 and {job["priority"] for job in jobs} == {1} and {job["status"] for job in jobs} == {"queued"}
    view = client.get(f"/api/v1/batches/{body['batch_id']}", headers=headers).json()
    assert [i["status"] for i in view["items"]] == ["queued", "rejected", "rejected", "queued", "pending"]
    # zadanie kończy się → miejsce wraca do klucza, dyspozytor wstawia kolejny element
    with SessionLocal() as db:
        db.execute(text("UPDATE analysis_jobs SET status = 'failed', error_code = 'X', finished_at = now() WHERE id = (SELECT id FROM analysis_jobs LIMIT 1)"))
        db.commit()
    assert service.dispatch_pending(max_queue_depth=200) == 1
    assert client.get("/api/v1/usage", headers=headers).json()["active_jobs"] == 2


def test_dispatcher_respects_the_global_queue_depth_and_keeps_fifo_order(client: TestClient) -> None:
    headers, _ = _issue(client, max_active_jobs=10)
    created = client.post("/api/v1/batches", json={"items": [{"parcel_identifier": f"141801_4.0701.23/{n}"} for n in range(1, 6)]}, headers=headers)
    assert created.status_code == 202
    service = batch_service()
    assert service.dispatch_pending(max_queue_depth=2) == 2
    assert service.dispatch_pending(max_queue_depth=2) == 0
    queued = {row["request"]["parcel_identifier"] for row in _rows("SELECT request FROM analysis_jobs")}
    assert queued == {"141801_4.0701.23/1", "141801_4.0701.23/2"}  # kolejność z partii


def test_concurrent_dispatchers_never_double_enqueue_an_item(client: TestClient) -> None:
    headers, _ = _issue(client, max_active_jobs=5)
    items = [{"parcel_identifier": f"141801_4.0701.23/{n}"} for n in range(1, 21)]
    assert client.post("/api/v1/batches", json={"items": items}, headers=headers).status_code == 202
    totals: list[int] = []

    def run() -> None:
        service = batch_service()
        for _ in range(5):
            totals.append(service.dispatch_pending(max_queue_depth=200))

    threads = [threading.Thread(target=run) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sum(totals) == 5  # limit aktywnych zadań klucza obowiązuje łącznie dla wszystkich dyspozytorów
    requests = [row["request"]["parcel_identifier"] for row in _rows("SELECT request FROM analysis_jobs")]
    assert len(requests) == 5 == len(set(requests))
    assert _rows("SELECT count(*) AS n FROM api_jobs WHERE job_id IS NOT NULL")[0]["n"] == 5


def test_batch_jobs_yield_to_interactive_jobs_in_the_queue(client: TestClient) -> None:
    headers, _ = _issue(client)
    client.post("/api/v1/batches", json={"items": [{"parcel_identifier": "141801_4.0701.23/8"}]}, headers=headers)
    batch_service().dispatch_pending(max_queue_depth=200)
    interactive = client.post("/analyze", json=PARCEL_REQUEST)  # interaktywne zadanie jest NOWSZE od zadania partii
    assert interactive.status_code == 202
    claimed = SqlAnalysisJobStore(SessionLocal).claim_next(worker_id="w1", lease_seconds=30)
    assert claimed is not None and claimed.job_id == interactive.json()["job_id"]


def test_batch_idempotency_replays_the_same_batch_and_rejects_a_changed_one(client: TestClient) -> None:
    headers, _ = _issue(client)
    first = client.post("/api/v1/batches", json=BATCH, headers={**headers, "Idempotency-Key": "q4-portfolio"})
    replay = client.post("/api/v1/batches", json=BATCH, headers={**headers, "Idempotency-Key": "q4-portfolio"})
    assert first.status_code == 202 and replay.status_code == 200
    assert replay.json()["batch_id"] == first.json()["batch_id"] and replay.json()["idempotent_replay"] is True
    assert replay.headers["idempotent-replayed"] == "true"
    assert _rows("SELECT count(*) AS n FROM api_batches")[0]["n"] == 1 and _rows("SELECT count(*) AS n FROM api_jobs")[0]["n"] == 2
    assert client.get("/api/v1/usage", headers=headers).json()["used_last_24h"] == 2
    changed = client.post("/api/v1/batches", json={"items": BATCH["items"][:1]}, headers={**headers, "Idempotency-Key": "q4-portfolio"})
    assert changed.status_code == 409 and changed.json()["error"] == "IDEMPOTENCY_KEY_REUSED"
    without_key = client.post("/api/v1/batches", json=BATCH, headers=headers)
    assert without_key.status_code == 202 and without_key.json()["batch_id"] != first.json()["batch_id"]


def test_batch_size_limits_are_per_key_and_capped_by_the_installation(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    headers, _ = _issue(client, max_batch_items=3)
    items = [{"parcel_identifier": f"141801_4.0701.23/{n}"} for n in range(1, 5)]
    big = client.post("/api/v1/batches", json={"items": items}, headers=headers)
    assert big.status_code == 422 and big.json()["error"] == "BATCH_TOO_LARGE" and "3" in big.json()["detail"]
    assert client.post("/api/v1/batches", json={"items": items[:3]}, headers=headers).status_code == 202
    monkeypatch.setattr(settings, "api_batch_max_items", 2)  # sufit instalacji przeważa nad limitem klucza
    assert client.post("/api/v1/batches", json={"items": items[:3]}, headers=headers).json()["error"] == "BATCH_TOO_LARGE"
    assert client.post("/api/v1/batches", json={"items": []}, headers=headers).status_code == 422
    assert client.get("/api/v1/usage", headers=headers).json()["max_batch_items"] == 2


def test_batch_csv_upload_handles_semicolons_bom_and_reports_input_errors(client: TestClient) -> None:
    headers, _ = _issue(client)
    csv_body = "\ufeffidentyfikator;ref\r\n141801_4.0701.23/8;A-1\r\n141801_4.0701.23/7;A-2\r\n".encode()
    created = client.post("/api/v1/batches/csv?label=z%20pliku", content=csv_body, headers={**headers, "Content-Type": "text/csv"})
    assert created.status_code == 202, created.text
    assert [(i["ref"], i["parcel_identifier"]) for i in created.json()["items"]] == [("A-1", "141801_4.0701.23/8"), ("A-2", "141801_4.0701.23/7")]
    assert created.json()["label"] == "z pliku"
    no_header = client.post("/api/v1/batches/csv", content=b"a,b\n1,2\n", headers={**headers, "Content-Type": "text/csv"})
    assert no_header.status_code == 422 and no_header.json()["error"] == "INVALID_BATCH_INPUT"
    not_utf8 = client.post("/api/v1/batches/csv", content=b"\xff\xfe\x00", headers={**headers, "Content-Type": "text/csv"})
    assert not_utf8.status_code == 422


def test_batch_csv_size_limit_is_enforced_before_the_body_is_buffered(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    headers, _ = _issue(client)
    monkeypatch.setattr(settings, "api_batch_csv_max_bytes", 1024)
    huge = "parcel_id\n" + "141801_4.0701.23/8\n" * 500
    declared = client.post("/api/v1/batches/csv", content=huge.encode(), headers={**headers, "Content-Type": "text/csv"})
    assert declared.status_code == 422 and declared.json()["error"] == "INVALID_BATCH_INPUT"
    chunked = client.post("/api/v1/batches/csv", content=iter([huge.encode()[:700], huge.encode()[700:]]), headers={**headers, "Content-Type": "text/csv"})
    assert chunked.status_code == 422 and chunked.json()["error"] == "INVALID_BATCH_INPUT"
    assert _rows("SELECT count(*) AS n FROM api_batches")[0]["n"] == 0


def test_batches_are_private_to_their_key(client: TestClient) -> None:
    owner, _ = _issue(client, name="owner")
    other, _ = _issue(client, name="other")
    batch_id = client.post("/api/v1/batches", json=BATCH, headers=owner).json()["batch_id"]
    for path in (f"/api/v1/batches/{batch_id}", f"/api/v1/batches/{batch_id}/summary.csv", f"/api/v1/batches/{batch_id}/results.zip"):
        assert client.get(path, headers=other).status_code == 404
    assert client.delete(f"/api/v1/batches/{batch_id}", headers=other).status_code == 404
    assert client.get(f"/api/v1/batches/{batch_id}", headers=owner).status_code == 200
    assert client.get("/api/v1/batches/" + "2" * 8 + "-2222-2222-2222-" + "2" * 12, headers=owner).status_code == 404
    assert client.get("/api/v1/batches/not-a-uuid", headers=owner).status_code == 422


def test_cancelling_a_batch_cancels_pending_and_running_items_and_keeps_rejections(client: TestClient) -> None:
    headers, _ = _issue(client, max_active_jobs=1)
    items = [{"parcel_identifier": "141801_4.0701.23/8"}, {"parcel_identifier": "zz"}, {"parcel_identifier": "141801_4.0701.23/7"}]
    batch_id = client.post("/api/v1/batches", json={"items": items}, headers=headers).json()["batch_id"]
    batch_service().dispatch_pending(max_queue_depth=200)
    cancelled = client.delete(f"/api/v1/batches/{batch_id}", headers=headers)
    assert cancelled.status_code == 200
    assert [i["status"] for i in cancelled.json()["items"]] == ["cancelled", "rejected", "cancelled"]
    assert cancelled.json()["status"] == "cancelled" and cancelled.json()["finished"] is True
    assert batch_service().dispatch_pending(max_queue_depth=200) == 0
    again = client.delete(f"/api/v1/batches/{batch_id}", headers=headers)
    assert again.status_code == 200 and again.json()["status"] == "cancelled"
    assert client.get("/api/v1/usage", headers=headers).json()["used_last_24h"] == 1  # anulowany oczekujący element zwalnia budżet


def test_revoking_a_key_cancels_its_pending_batch_items(client: TestClient) -> None:
    headers, key_id = _issue(client, max_active_jobs=1)
    batch_id = client.post("/api/v1/batches", json=BATCH, headers=headers).json()["batch_id"]
    batch_service().dispatch_pending(max_queue_depth=200)
    client.delete(f"/api/v1/admin/api-keys/{key_id}", headers=ADMIN)
    assert batch_service().dispatch_pending(max_queue_depth=200) == 0
    items = _rows("SELECT job_id, cancelled_at FROM api_jobs WHERE batch_id = :b ORDER BY item_index", b=batch_id)
    assert items[0]["job_id"] is not None and items[0]["cancelled_at"] is None  # trwające zadanie dokończy się
    assert items[1]["job_id"] is None and items[1]["cancelled_at"] is not None
    assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 1


def test_expired_jobs_turn_batch_items_into_expired_not_into_success(client: TestClient) -> None:
    headers, _ = _issue(client)
    batch_id = client.post("/api/v1/batches", json={"items": [{"parcel_identifier": "141801_4.0701.23/8"}]}, headers=headers).json()["batch_id"]
    batch_service().dispatch_pending(max_queue_depth=200)
    with SessionLocal() as db:
        db.execute(text("DELETE FROM analysis_jobs"))
        db.commit()
    (item,) = client.get(f"/api/v1/batches/{batch_id}", headers=headers).json()["items"]
    assert item["status"] == "expired" and item["error"]["code"] == "RESULT_EXPIRED" and item["job_id"] is None


def test_retention_removes_old_api_batches_and_single_jobs_only(client: TestClient) -> None:
    headers, _ = _issue(client)
    old = client.post("/api/v1/batches", json=BATCH, headers=headers).json()["batch_id"]
    fresh = client.post("/api/v1/batches", json=BATCH, headers=headers).json()["batch_id"]
    client.post("/api/v1/analyses", json=PARCEL_REQUEST, headers=headers)
    client.post("/api/v1/analyses", json={"method": "map", "lon": 21.0, "lat": 52.2}, headers=headers)
    with SessionLocal() as db:
        db.execute(text("UPDATE api_batches SET created_at = now() - interval '40 days' WHERE id = CAST(:b AS uuid)"), {"b": old})
        db.execute(text("UPDATE api_jobs SET created_at = now() - interval '40 days' WHERE batch_id = CAST(:b AS uuid)"), {"b": old})
        db.execute(text("UPDATE api_jobs SET created_at = now() - interval '40 days' WHERE id = (SELECT min(id) FROM api_jobs WHERE batch_id IS NULL)"))
        db.commit()
    policy = RetentionPolicy.from_settings()
    dry = purge(dry_run=True, policy=policy, only={"api_jobs"})
    assert dry.categories["api_jobs"].found == 2 and _rows("SELECT count(*) AS n FROM api_jobs")[0]["n"] == 6
    report = purge(dry_run=False, policy=policy, only={"api_jobs"})
    assert report.categories["api_jobs"].deleted == 2 and not report.failed  # partia (z elementami przez CASCADE) i jedno zlecenie
    assert _rows("SELECT count(*) AS n FROM api_jobs")[0]["n"] == 3
    assert {row["batch_id"] and str(row["batch_id"]) for row in _rows("SELECT batch_id FROM api_jobs")} == {fresh, None}
    assert _rows("SELECT count(*) AS n FROM api_keys")[0]["n"] == 1  # klucze zostają


# --- przepływ przez worker: partia 30 działek z raportem zbiorczym -----------------------------------------------------------


@contextmanager
def _running_worker(runner: Callable[[ClaimedAnalysisJob], object], *, concurrency: int = 2) -> Iterator[AnalysisWorker]:
    """Pętla workera w osobnym wątku (z dyspozytorem partii, jak ``build_worker``)."""
    batches = batch_service()
    worker = AnalysisWorker(
        SqlAnalysisJobStore(SessionLocal),
        runner,  # type: ignore[arg-type]
        classify_error,
        WorkerConfig(concurrency=concurrency, poll_seconds=0.02, tick_seconds=0.02, lease_seconds=5.0),
        housekeeping=lambda: batches.dispatch_pending(max_queue_depth=settings.analysis_job_queue_max_depth),
        housekeeping_interval_seconds=0.02,
    )
    state: dict[str, object] = {}
    ready = threading.Event()

    def main() -> None:
        async def run() -> None:
            stop = asyncio.Event()
            state["stop"], state["loop"] = stop, asyncio.get_running_loop()
            ready.set()
            await worker.run(stop)

        asyncio.run(run())

    thread = threading.Thread(target=main, daemon=True)
    thread.start()
    assert ready.wait(5)
    try:
        yield worker
    finally:
        state["loop"].call_soon_threadsafe(state["stop"].set)  # type: ignore[attr-defined]
        thread.join(15)


def _wait_batch(client: TestClient, headers: dict[str, str], batch_id: str, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    body: dict = {}
    while time.monotonic() < deadline:
        body = client.get(f"/api/v1/batches/{batch_id}", headers=headers).json()
        if body["finished"]:
            return body
        time.sleep(0.05)
    raise AssertionError(f"partia nie zakończyła się: {body.get('counts')}")


def _saved_analysis_id(client: TestClient) -> int:
    response = client.post("/analyze?wait=true", json=PARCEL_REQUEST)
    assert response.status_code == 200, response.text
    return int(response.json()["analysis_id"])


def test_a_batch_of_thirty_parcels_ends_with_a_summary_report_within_the_key_limits(
    client: TestClient, upstreams: Upstreams  # noqa: F811
) -> None:
    analysis_id = _saved_analysis_id(client)
    headers, _ = _issue(client, max_active_jobs=3, daily_quota=100)
    failing = "146510_8.0502.1/17"
    identifiers = [f"146510_8.0502.1/{n}" for n in range(1, 31)]
    items = [{"parcel_identifier": value, "ref": "=HYPERLINK(2)" if n == 2 else f"P-{n:02d}"} for n, value in enumerate(identifiers, 1)]
    peak = {"active": 0}
    stop_watch = threading.Event()

    def watch() -> None:
        while not stop_watch.is_set():
            active = _rows("SELECT count(*) AS n FROM analysis_jobs WHERE status IN ('queued', 'running')")[0]["n"]
            peak["active"] = max(peak["active"], active)
            time.sleep(0.005)

    async def runner(job: ClaimedAnalysisJob) -> int:
        await asyncio.sleep(0.02)
        if job.request["parcel_identifier"] == failing:
            raise ParcelNotFoundError("Nie znaleziono działki.")
        return analysis_id

    created = client.post("/api/v1/batches", json={"items": items, "label": "korpus 30"}, headers=headers)
    assert created.status_code == 202 and created.json()["item_count"] == 30
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    with _running_worker(runner):
        done = _wait_batch(client, headers, created.json()["batch_id"])
    stop_watch.set()
    watcher.join(2)

    assert peak["active"] <= 3  # limit aktywnych zadań klucza nie został przekroczony ani na chwilę
    assert done["status"] == "completed_with_errors" and done["counts"] == {"succeeded": 29, "failed": 1}
    failed = next(item for item in done["items"] if item["status"] == "failed")
    assert failed["parcel_identifier"] == failing and failed["error"]["code"] == "PARCEL_NOT_FOUND" and failed["error"]["http_status"] == 404
    assert failed["analysis_id"] is None  # błąd źródła nigdy nie staje się „brakiem ograniczeń”
    assert {item["analysis_id"] for item in done["items"] if item["status"] == "succeeded"} == {analysis_id}

    summary = client.get(done["links"]["summary_csv"], headers=headers)
    assert summary.status_code == 200 and summary.headers["content-type"].startswith("text/csv")
    assert summary.content.startswith(b"\xef\xbb\xbf") and summary.headers["x-content-type-options"] == "nosniff"
    rows = list(csv.DictReader(io.StringIO(summary.content.decode("utf-8-sig"))))
    assert len(rows) == 30 and [r["index"] for r in rows] == [str(n) for n in range(30)]
    by_status = {r["status"] for r in rows}
    assert by_status == {"succeeded", "failed"}
    bad = next(r for r in rows if r["status"] == "failed")
    assert (bad["error_code"], bad["analysis_status"], bad["risk_sections"]) == ("PARCEL_NOT_FOUND", "", "")
    good = next(r for r in rows if r["status"] == "succeeded")
    assert good["analysis_status"] in {"complete", "partial"} and ":" in good["job_sections"] and good["completeness"].count("/") == 1
    assert rows[1]["ref"] == "'=HYPERLINK(2)"  # komórka zaczynająca się od formuły dostaje apostrof
    assert not any(cell.startswith(("=", "+", "-", "@")) for r in rows for cell in r.values())

    archive = client.get(done["links"]["results_zip"] + "?include_reports=false", headers=headers)
    assert archive.status_code == 200 and archive.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(archive.content)) as zf:
        names = set(zf.namelist())
        manifest = json.loads(zf.read("manifest.json"))
        assert {"summary.csv", "manifest.json"} <= names and sum(n.endswith("analysis.json") for n in names) == 29
        assert manifest["schema"] == "batch-results/1" and manifest["batch_status"] == "completed_with_errors" and len(manifest["items"]) == 30
        for entry in manifest["items"]:
            for file in entry["files"]:
                assert hashlib.sha256(zf.read(file["path"])).hexdigest() == file["sha256"]
        assert "access_token" not in zf.read("items/000/analysis.json").decode()
        failed_entry = next(e for e in manifest["items"] if e["status"] == "failed")
        assert failed_entry["error"]["code"] == "PARCEL_NOT_FOUND" and failed_entry["files"] == []
        assert zf.read("summary.csv") == summary.content  # to samo zestawienie co endpoint CSV


def test_results_zip_waits_for_the_batch_and_bounds_the_pdf_count(client: TestClient, upstreams: Upstreams, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    analysis_id = _saved_analysis_id(client)
    headers, _ = _issue(client, max_active_jobs=10)
    items = [{"parcel_identifier": f"146510_8.0502.1/{n}"} for n in range(1, 4)]
    batch = client.post("/api/v1/batches", json={"items": items}, headers=headers).json()
    early = client.get(batch["links"]["results_zip"], headers=headers)
    assert early.status_code == 409 and early.json()["error"] == "BATCH_NOT_FINISHED"
    partial = client.get(batch["links"]["results_zip"] + "?partial=true&include_reports=false", headers=headers)
    assert partial.status_code == 200
    with zipfile.ZipFile(io.BytesIO(partial.content)) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["finished"] is False and {e["status"] for e in manifest["items"]} == {"pending"}

    async def runner(job: ClaimedAnalysisJob) -> int:
        return analysis_id

    with _running_worker(runner):
        done = _wait_batch(client, headers, batch["batch_id"])
    assert done["status"] == "completed"
    monkeypatch.setattr(settings, "api_batch_zip_max_items_with_reports", 2)
    too_many = client.get(batch["links"]["results_zip"], headers=headers)
    assert too_many.status_code == 422 and too_many.json()["error"] == "BATCH_TOO_LARGE" and "include_reports=false" in too_many.json()["detail"]
    monkeypatch.setattr(settings, "api_batch_zip_max_items_with_reports", 5)
    full = client.get(batch["links"]["results_zip"], headers=headers)
    assert full.status_code == 200
    with zipfile.ZipFile(io.BytesIO(full.content)) as zf:
        pdfs = [n for n in zf.namelist() if n.endswith("report.pdf")]
        assert len(pdfs) == 3 and all(zf.read(n).startswith(b"%PDF") for n in pdfs)


def test_end_to_end_with_the_real_worker_reports_each_item_on_its_own(client: TestClient, upstreams: Upstreams, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "analysis_embedded_worker", True)
    monkeypatch.setattr(settings, "analysis_worker_poll_seconds", 0.05)
    monkeypatch.setattr(settings, "analysis_worker_tick_seconds", 0.05)
    monkeypatch.setattr(settings, "api_batch_dispatch_interval_seconds", 0.05)
    missing = "146510_8.0502.1/999"
    good_body = _fixture("uldk", "poprawna_146510_8.0502.1_3.txt")
    none_body = _fixture("uldk", "brak_wynikow_nieistniejaca_dzialka.txt")

    def uldk(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=none_body if request.url.params.get("id") == missing else good_body)

    upstreams.routes["uldk"].mock(side_effect=uldk)
    headers, _ = _issue(client)
    items = [{"parcel_identifier": PARCEL_ID, "ref": "ok"}, {"parcel_identifier": missing, "ref": "brak"}, {"parcel_identifier": "x", "ref": "zły"}]
    with TestClient(app) as running:  # lifespan uruchamia wbudowanego workera z dyspozytorem
        created = running.post("/api/v1/batches", json={"items": items}, headers=headers)
        assert created.status_code == 202
        done = _wait_batch(running, headers, created.json()["batch_id"])
        by_ref = {item["ref"]: item for item in done["items"]}
        assert done["status"] == "completed_with_errors" and done["counts"] == {"succeeded": 1, "failed": 1, "rejected": 1}
        assert by_ref["ok"]["status"] == "succeeded" and by_ref["ok"]["analysis_id"]
        assert (by_ref["brak"]["status"], by_ref["brak"]["error"]["code"]) == ("failed", "PARCEL_NOT_FOUND")
        assert (by_ref["zły"]["status"], by_ref["zły"]["error"]["code"]) == ("rejected", "INVALID_PARCEL_IDENTIFIER")
        job_id = by_ref["ok"]["job_id"]
        status = running.get(f"/api/v1/analyses/{job_id}", headers=headers).json()
        assert status["status"] == "succeeded" and status["result"]["analysis_id"] == by_ref["ok"]["analysis_id"]
        report = running.get(f"/api/v1/analyses/{job_id}/report.pdf", headers=headers)
        assert report.status_code == 200 and report.content.startswith(b"%PDF") and "no-store" in report.headers["cache-control"]
        archive = running.get(done["links"]["results_zip"], headers=headers)
        with zipfile.ZipFile(io.BytesIO(archive.content)) as zf:
            assert {"items/000/analysis.json", "items/000/report.pdf", "summary.csv", "manifest.json"} <= set(zf.namelist())
            assert not any(n.startswith("items/001") or n.startswith("items/002") for n in zf.namelist())


def test_a_failing_housekeeping_callback_does_not_stop_the_worker() -> None:
    calls = {"n": 0}

    def boom() -> None:
        calls["n"] += 1
        raise RuntimeError("baza niedostępna")

    async def runner(job: ClaimedAnalysisJob) -> int | None:
        return None

    store = SqlAnalysisJobStore(SessionLocal)
    job_id = store.enqueue({"method": "map", "lon": 21.0, "lat": 52.2}, force_refresh=False, request_id=None, max_attempts=2)
    worker = AnalysisWorker(
        store, runner, classify_error, WorkerConfig(concurrency=1, poll_seconds=0.02, tick_seconds=0.02, lease_seconds=5.0),
        housekeeping=boom, housekeeping_interval_seconds=0.01,
    )

    async def go() -> None:
        stop = asyncio.Event()
        task = asyncio.create_task(worker.run(stop))
        for _ in range(200):
            await asyncio.sleep(0.02)
            if calls["n"] >= 3 and _rows("SELECT status FROM analysis_jobs WHERE id = :i", i=job_id)[0]["status"] == "succeeded":
                break
        stop.set()
        await task

    asyncio.run(go())
    assert calls["n"] >= 3 and _rows("SELECT status FROM analysis_jobs WHERE id = :i", i=job_id)[0]["status"] == "succeeded"


def test_openapi_documents_the_public_api(client: TestClient) -> None:
    schema = app.openapi()
    paths = schema["paths"]
    for route in (
        "/api/v1/analyses", "/api/v1/analyses/{job_id}", "/api/v1/analyses/{job_id}/report.pdf", "/api/v1/batches", "/api/v1/batches/csv",
        "/api/v1/batches/{batch_id}", "/api/v1/batches/{batch_id}/summary.csv", "/api/v1/batches/{batch_id}/results.zip", "/api/v1/usage",
        "/api/v1/admin/api-keys", "/api/v1/admin/api-keys/{key_id}",
    ):
        assert route in paths, route
    assert {"ApiKeyBearer", "ApiKeyHeader"} <= set(schema["components"]["securitySchemes"])
    assert "text/csv" in paths["/api/v1/batches/csv"]["post"]["requestBody"]["content"]
    post = paths["/api/v1/batches"]["post"]
    assert "curl" in post["description"] and {"200", "202", "409", "422", "429"} <= set(post["responses"])
    assert {"202", "409"} <= set(paths["/api/v1/analyses"]["post"]["responses"])
