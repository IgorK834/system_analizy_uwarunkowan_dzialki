"""``POST /analyze`` jako zadanie asynchroniczne (#338, ADR-045): 202 + token zadania, odczyt, anulowanie, SSE i pełny przepływ.

Pierwsza część sprawdza kontrakt HTTP bez workera (zadanie zostaje w kolejce). Druga uruchamia pętlę workera w procesie API
(``ANALYSIS_EMBEDDED_WORKER``) na zamrożonych odpowiedziach ULDK/KIMPZP/NMT z ``tests/test_analysis_singleflight.py`` — ta sama
analiza co przy ``?wait=true``, ale policzona przez kolejkę.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Iterator
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.access_control import check_analysis_token, make_analysis_token, make_job_token
from app.core.settings import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.analysis.application.jobs import SECTION_KEYS
from tests.test_analysis_singleflight import (  # noqa: F401 - fixtures: ``upstreams`` i autouse ``_isolated``
    PARCEL_ID,
    PARCEL_REQUEST,
    Upstreams,
    _analysis_rows,
    _fixture,
    _isolated,
    upstreams,
)

pytestmark = pytest.mark.integration

MAP_REQUEST = {"method": "map", "lon": 21.0, "lat": 52.2}


@pytest.fixture(autouse=True)
def _clean_jobs() -> Iterator[None]:
    def wipe() -> None:
        with SessionLocal() as db:
            db.execute(text("DELETE FROM analysis_jobs"))
            db.commit()

    wipe()
    yield
    wipe()


def _rows(sql: str, **params: object) -> list[dict]:
    with SessionLocal() as db:
        return [dict(row) for row in db.execute(text(sql), params).mappings().all()]


def _post(client: TestClient, payload: dict = MAP_REQUEST, query: str = "") -> httpx.Response:
    return client.post(f"/analyze{query}", json=payload)


def _headers(token: str) -> dict[str, str]:
    return {"X-Analysis-Token": token}


def _poll(client: TestClient, accepted: dict, *, timeout: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout
    body: dict = {}
    while time.monotonic() < deadline:
        response = client.get(accepted["status_url"], headers=_headers(accepted["access_token"]))
        assert response.status_code == 200, response.text
        body = response.json()
        if body["status"] in {"succeeded", "failed", "cancelled"}:
            return body
        time.sleep(0.1)
    raise AssertionError(f"zadanie nie zakończyło się w {timeout} s: {body.get('status')} {body.get('sections')}")


# --- kontrakt HTTP bez workera ---------------------------------------------------------------------------------------


def test_post_returns_202_with_a_job_token_and_runs_nothing_itself() -> None:
    analyses_before = _rows("SELECT count(*) AS n FROM analyses")[0]["n"]
    with TestClient(app) as client:
        response = _post(client)
    assert response.status_code == 202, response.text
    body = response.json()
    job_id = body["job_id"]
    assert body["status"] == "queued" and body["status_url"] == f"/analyze/jobs/{job_id}"
    assert body["events_url"] == f"/analyze/jobs/{job_id}/events"
    assert response.headers["location"] == body["status_url"] and response.headers["retry-after"] == "1"
    assert "no-store" in response.headers["cache-control"] and response.headers["referrer-policy"] == "no-referrer"
    assert datetime.fromisoformat(body["expires_at"]) > datetime.fromisoformat(body["created_at"])
    (row,) = _rows("SELECT status, request, force_refresh, request_id FROM analysis_jobs WHERE id = :id", id=job_id)
    assert row["status"] == "queued" and row["request"] == MAP_REQUEST and row["force_refresh"] is False
    assert row["request_id"] == response.headers["x-request-id"]
    assert _rows("SELECT count(*) AS n FROM analyses")[0]["n"] == analyses_before  # nic nie policzono w żądaniu


def test_force_refresh_is_stored_with_the_job() -> None:
    with TestClient(app) as client:
        response = _post(client, MAP_REQUEST, "?force_refresh=true")
    assert response.status_code == 202
    assert _rows("SELECT force_refresh FROM analysis_jobs")[0]["force_refresh"] is True


def test_invalid_requests_are_still_rejected_synchronously() -> None:
    with TestClient(app) as client:
        assert _post(client, {"method": "map", "lon": 999, "lat": 50.0}).status_code == 422
        assert _post(client, {"method": "invalid_method"}).status_code == 422
    assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 0


def test_job_reads_and_cancellation_require_the_job_token() -> None:
    with TestClient(app) as client:
        accepted = _post(client).json()
        url, token, job_id = accepted["status_url"], accepted["access_token"], accepted["job_id"]
        unknown = "00000000-0000-4000-8000-000000000000"
        other_token, _ = make_job_token(unknown)
        denied_bodies = []
        for path in (url, url + "/events"):
            for headers in ({}, _headers("v2.1.x.y"), _headers(other_token), _headers(make_analysis_token(1))):
                response = client.get(path, headers=headers)
                assert response.status_code == 403, (path, headers)
                denied_bodies.append(response.json()["detail"])
        assert client.delete(url).status_code == 403
        assert client.delete(url, headers=_headers(other_token)).status_code == 403
        # Treść 403 jest stała i identyczna dla zadania istniejącego i nieistniejącego.
        assert client.get(f"/analyze/jobs/{unknown}").json()["detail"] == denied_bodies[0]
        assert set(denied_bodies) == {denied_bodies[0]}
        assert _rows("SELECT status FROM analysis_jobs WHERE id = :id", id=job_id)[0]["status"] == "queued"
        # Token zadania działa w nagłówku i w parametrze; nie otwiera analizy ani raportu.
        assert client.get(url, headers=_headers(token)).status_code == 200
        assert client.get(url, params={"access_token": token}).status_code == 200
        assert client.get("/analyze/1", headers=_headers(token)).status_code == 403
        assert client.get("/report/1", headers=_headers(token)).status_code in {403, 404, 422}
        assert check_analysis_token(1, token).valid is False
        # Poprawny token nieistniejącego zadania daje 404, nie 500.
        assert client.get(f"/analyze/jobs/{unknown}", headers=_headers(other_token)).status_code == 404
        assert client.delete(f"/analyze/jobs/{unknown}", headers=_headers(other_token)).status_code == 404
        assert client.get("/analyze/jobs/not-a-uuid-at-all-not-a-uuid-xx", headers=_headers(token)).status_code in {403, 422}


def test_job_status_lists_every_section_and_supports_conditional_reads() -> None:
    with TestClient(app) as client:
        accepted = _post(client).json()
        response = client.get(accepted["status_url"], headers=_headers(accepted["access_token"]))
        body = response.json()
        assert response.status_code == 200 and body["status"] == "queued" and body["result"] is None
        assert [s["key"] for s in body["sections"]] == list(SECTION_KEYS)
        assert {s["status"] for s in body["sections"]} == {"pending"} and all(s["label"] for s in body["sections"])
        assert body["partial_results"] == {} and body["error"] is None and body["first_section_at"] is None
        assert "no-store" in response.headers["cache-control"]
        etag = response.headers["etag"]
        unchanged = client.get(accepted["status_url"], headers={**_headers(accepted["access_token"]), "If-None-Match": etag})
        assert unchanged.status_code == 304 and unchanged.content == b"" and unchanged.headers["etag"] == etag
        client.delete(accepted["status_url"], headers=_headers(accepted["access_token"]))
        changed = client.get(accepted["status_url"], headers={**_headers(accepted["access_token"]), "If-None-Match": etag})
        assert changed.status_code == 200 and changed.json()["status"] == "cancelled"


def test_cancelling_a_queued_job_through_the_api_is_idempotent() -> None:
    with TestClient(app) as client:
        accepted = _post(client).json()
        headers = _headers(accepted["access_token"])
        first = client.delete(accepted["status_url"], headers=headers)
        again = client.delete(accepted["status_url"], headers=headers)
    assert first.status_code == 200 and first.json()["status"] == "cancelled" and first.json()["finished_at"]
    assert again.status_code == 200 and again.json()["status"] == "cancelled"


def test_post_p95_time_to_first_response_is_well_under_one_second() -> None:
    durations = []
    with TestClient(app) as client:
        for index in range(40):
            started = time.perf_counter()
            response = _post(client, {"method": "map", "lon": 21.0 + index / 1000, "lat": 52.2})
            durations.append(time.perf_counter() - started)
            assert response.status_code == 202
    durations.sort()
    p95 = durations[int(len(durations) * 0.95) - 1]
    assert p95 <= 1.0, f"p95 = {p95:.3f} s"
    assert p95 < 0.5  # zapas: samo zlecenie to jeden INSERT i jeden COUNT

    # SLO czasu do pierwszej odpowiedzi jest mierzone metryką (#338): każde przyjęcie zadania trafia do histogramu.
    from app.core import metrics

    samples = {sample.name: sample.value for family in metrics.registry.collect() for sample in family.samples if sample.labels.get("result") == "accepted"}
    assert samples["dzialki_analysis_first_response_seconds_count"] >= 40


def test_queue_depth_limit_returns_503_with_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "analysis_job_queue_max_depth", 2)
    with TestClient(app) as client:
        assert _post(client).status_code == 202
        assert _post(client).status_code == 202
        full = _post(client)
    assert full.status_code == 503 and full.json()["error"] == "QUEUE_FULL"
    assert full.headers["retry-after"] == "5" and full.json()["request_id"]


def test_the_kill_switch_restores_the_synchronous_response(upstreams: Upstreams, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "analysis_async_enabled", False)
    with TestClient(app) as client:
        response = _post(client, PARCEL_REQUEST)
    assert response.status_code == 200 and response.json()["analysis_id"]
    assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == 0


# --- pełny przepływ przez kolejkę i worker ---------------------------------------------------------------------------


@pytest.fixture
def embedded_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "analysis_embedded_worker", True)
    monkeypatch.setattr(settings, "analysis_worker_poll_seconds", 0.05)
    monkeypatch.setattr(settings, "analysis_worker_tick_seconds", 0.05)


def test_a_job_produces_the_same_analysis_as_the_synchronous_call(upstreams: Upstreams, embedded_worker: None) -> None:  # noqa: F811
    with TestClient(app) as client:
        accepted_response = _post(client, PARCEL_REQUEST)
        assert accepted_response.status_code == 202
        accepted = accepted_response.json()
        done = _poll(client, accepted)

        assert done["status"] == "succeeded" and done["error"] is None
        assert [s["status"] for s in done["sections"]] == ["done"] * len(SECTION_KEYS)
        result = done["result"]
        assert result["analysis_id"] == done["analysis_id"] and result["parcel"]["parcel_identifier"] == PARCEL_ID
        assert check_analysis_token(result["analysis_id"], result["access_token"]).valid
        # Wyniki cząstkowe niosą te same fragmenty co wynik końcowy.
        partials = done["partial_results"]
        assert {"parcel", "environment", "mpzp", "pog"} <= set(partials)
        # Geometria działki: wynik cząstkowy to odpowiedź orkiestratora (Polygon), wynik końcowy — odtworzenie z zapisu (jak
        # permalink i trafienie w cache; PostGIS zwraca MultiPolygon), więc porównujemy tożsamość i pola liczbowe.
        early = partials["parcel"]["parcel"]
        assert {k: v for k, v in early.items() if k != "geometry_geojson"} == {
            k: v for k, v in result["parcel"].items() if k != "geometry_geojson"
        }
        assert partials["environment"]["infrastructure"] == result["infrastructure"]
        assert partials["environment"]["risks"] == result["risks"]
        assert partials["mpzp"]["mpzp_zones"] == result["mpzp_zones"]
        assert partials["pog"]["pog"] == result["pog"]
        # Czas do pierwszej sekcji mieści się w SLO (<= 3 s od zlecenia).
        created, first = datetime.fromisoformat(done["created_at"]), datetime.fromisoformat(done["first_section_at"])
        assert 0 <= (first - created).total_seconds() <= 3.0
        assert datetime.fromisoformat(done["started_at"]) <= first <= datetime.fromisoformat(done["finished_at"])
        # Wynik jest ten sam, który zwróci odczyt zapisanej analizy (permalink), z tokenem analizy.
        saved = client.get(f"/analyze/{result['analysis_id']}", headers=_headers(result["access_token"]))
        assert saved.status_code == 200
        assert {k: v for k, v in saved.json().items() if k != "access_token"} == {
            k: v for k, v in result.items() if k != "access_token"
        }
        assert _analysis_rows() == 1

        # Druga prośba o tę samą działkę to trafienie w cache: 200 od razu, bez zadania i bez nowych wywołań źródeł.
        jobs_before = _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"]
        calls = upstreams.calls()
        cached = _post(client, PARCEL_REQUEST)
        assert cached.status_code == 200 and cached.json()["analysis_id"] == result["analysis_id"]
        assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == jobs_before
        assert upstreams.calls() == calls

        # ``?wait=true`` zachowuje odpowiedź synchroniczną (także z wymuszonym odświeżeniem) i nie tworzy zadania.
        refreshed = _post(client, PARCEL_REQUEST, "?force_refresh=true&wait=true")
        assert refreshed.status_code == 200 and refreshed.json()["analysis_id"] != result["analysis_id"]
        assert _rows("SELECT count(*) AS n FROM analysis_jobs")[0]["n"] == jobs_before


def test_force_refresh_job_computes_a_new_analysis(upstreams: Upstreams, embedded_worker: None) -> None:  # noqa: F811
    with TestClient(app) as client:
        first = _poll(client, _post(client, PARCEL_REQUEST).json())
        second = _poll(client, _post(client, PARCEL_REQUEST, "?force_refresh=true").json())
    assert first["status"] == second["status"] == "succeeded"
    assert second["analysis_id"] != first["analysis_id"] and _analysis_rows() == 2


def test_event_stream_reports_progress_and_ends_with_the_result(upstreams: Upstreams, embedded_worker: None) -> None:  # noqa: F811
    with TestClient(app) as client:
        accepted = _post(client, PARCEL_REQUEST).json()
        events: list[tuple[str, dict]] = []
        with client.stream("GET", accepted["events_url"], params={"access_token": accepted["access_token"]}) as stream:
            assert stream.status_code == 200
            assert stream.headers["content-type"].startswith("text/event-stream")
            assert stream.headers["x-accel-buffering"] == "no" and "no-store" in stream.headers["cache-control"]
            name = ""
            for line in stream.iter_lines():
                if line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: "):
                    events.append((name, json.loads(line[6:])))
                    if name in {"done", "error"}:
                        break
    names = [name for name, _ in events]
    assert names[-1] == "done" and names.count("done") == 1 and set(names[:-1]) <= {"progress"}
    versions = [payload["version"] for _, payload in events]
    assert versions == sorted(versions) and len(set(versions)) == len(versions)
    final = events[-1][1]
    assert final["status"] == "succeeded" and final["result"]["parcel"]["parcel_identifier"] == PARCEL_ID
    assert all(payload["result"] is None for name, payload in events[:-1])


def test_event_stream_requires_the_job_token_and_resumes_without_replaying_old_versions() -> None:
    with TestClient(app) as client:
        accepted = _post(client).json()
        assert client.get(accepted["events_url"]).status_code == 403
        client.delete(accepted["status_url"], headers=_headers(accepted["access_token"]))
        record = client.get(accepted["status_url"], headers=_headers(accepted["access_token"])).json()
        with client.stream(
            "GET", accepted["events_url"], headers={**_headers(accepted["access_token"]), "Last-Event-ID": str(record["version"])}
        ) as stream:
            body = "".join(stream.iter_text())
    assert "event: done" in body and '"status": "cancelled"' in body  # stan końcowy zawsze jest dostarczany


def test_unknown_parcel_fails_the_job_with_the_error_of_the_synchronous_api(upstreams: Upstreams, embedded_worker: None) -> None:  # noqa: F811
    upstreams.routes["uldk"].mock(
        return_value=httpx.Response(200, text=_fixture("uldk", "brak_wynikow_nieistniejaca_dzialka.txt"))
    )
    with TestClient(app) as client:
        accepted_response = _post(client, {"method": "map", "lon": 21.0, "lat": 52.2})
        done = _poll(client, accepted_response.json())
        sync = _post(client, {"method": "map", "lon": 21.0, "lat": 52.2}, "?wait=true")
    assert done["status"] == "failed" and done["result"] is None
    error = done["error"]
    assert (error["error"], error["http_status"]) == (sync.json()["error"], sync.status_code) == ("PARCEL_NOT_FOUND", 404)
    assert error["detail"] == sync.json()["detail"]
    assert error["request_id"] == accepted_response.headers["x-request-id"]
    assert done["sections"][0]["status"] in {"running", "failed", "pending"} and "done" not in {
        s["status"] for s in done["sections"]
    }


def test_a_running_job_can_be_cancelled_through_the_api(upstreams: Upstreams, embedded_worker: None) -> None:  # noqa: F811
    # ISOK odpowiada po 30 s: analiza zdąży ukończyć sekcję działki, a anulujemy ją w trakcie sekcji środowiska.
    async def slow(*_args: object, **_kwargs: object) -> list:
        await asyncio.sleep(30)
        return []

    upstreams.seams["isok"].side_effect = slow
    with TestClient(app) as client:
        accepted = _post(client, PARCEL_REQUEST).json()
        headers = _headers(accepted["access_token"])
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            body = client.get(accepted["status_url"], headers=headers).json()
            if body["status"] == "running" and body["sections"][0]["status"] == "done":
                break
            time.sleep(0.05)
        else:
            raise AssertionError(f"zadanie nie ruszyło: {body['status']}")
        assert body["partial_results"]["parcel"]["parcel"]["parcel_identifier"] == PARCEL_ID  # wynik cząstkowy przed końcem
        cancel = client.delete(accepted["status_url"], headers=headers)
        assert cancel.status_code == 200
        final = _poll(client, accepted, timeout=15)
    assert final["status"] == "cancelled" and final["result"] is None and final["analysis_id"] is None
    assert "cancelled" in {s["status"] for s in final["sections"]} and _analysis_rows() == 0
