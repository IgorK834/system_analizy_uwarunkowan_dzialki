"""Obserwowanie działek (#347, ADR-068): HTTP, kontrola dostępu i pełny przepływ z prawdziwym workerem.

Analiza to prawdziwy przebieg orkiestratora na zamrożonych odpowiedziach ULDK/KIMPZP/NMT (w tym awaria MPZP z zamrożonej odpowiedzi
KIMPZP); worker ponownie analizuje działkę w tle (``force_refresh``), a obserwacja porównuje dwa PRAWDZIWE wyniki.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.access_control import make_analysis_token
from app.core.settings import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.watch import composition
from tests.test_analysis_singleflight import (  # noqa: F401 - fixtures: ``upstreams`` i autouse ``_isolated``
    PARCEL_ID,
    PARCEL_REQUEST,
    Upstreams,
    _isolated,
    upstreams,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _watch_env(_isolated: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:  # noqa: F811
    monkeypatch.setattr(settings, "rate_limit_enabled", False)
    monkeypatch.setattr(settings, "watch_manual_min_seconds", 0)
    monkeypatch.setattr(settings, "watch_tick_interval_seconds", 0.05)
    monkeypatch.setattr(settings, "watch_enabled", True)
    monkeypatch.setattr(settings, "analysis_embedded_worker", True)
    monkeypatch.setattr(settings, "analysis_worker_poll_seconds", 0.05)
    monkeypatch.setattr(settings, "analysis_worker_tick_seconds", 0.05)
    monkeypatch.setattr(settings, "api_batch_dispatch_interval_seconds", 0.05)

    def wipe() -> None:
        with SessionLocal() as db:
            db.execute(text("DELETE FROM watches"))
            db.execute(text("DELETE FROM analysis_jobs"))
            db.commit()

    wipe()
    yield
    wipe()


def _rows(sql: str, **params: object) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        return [dict(row) for row in db.execute(text(sql), params).mappings().all()]


def _analyze(client: TestClient) -> dict[str, Any]:
    response = client.post("/analyze?wait=true", json=PARCEL_REQUEST)
    assert response.status_code == 200, response.text
    return response.json()


def _start(client: TestClient, analysis: dict[str, Any], **body: Any) -> tuple[dict[str, Any], dict[str, str]]:
    created = client.post(
        "/watches", json={"analysis_id": analysis["analysis_id"], **body}, headers={"X-Analysis-Token": analysis["access_token"]}
    )
    assert created.status_code == 201, created.text
    payload = created.json()
    return payload, {"X-Watch-Token": payload["watch_token"]}


def _wait_check(client: TestClient, watch_id: str, headers: dict[str, str], *, since: int = 0, timeout: float = 40.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.get(f"/watches/{watch_id}", headers=headers).json()
        if not state["check_pending"] and client.get(f"/watches/{watch_id}/changes", headers=headers).json()["total"] > since:
            return state
        time.sleep(0.1)
    raise AssertionError("sprawdzenie obserwacji nie zakończyło się w terminie")


# --- kontrakt HTTP i dostęp ---------------------------------------------------------------------------------------------


def test_watch_lifecycle_over_http_and_uniform_access_denial(upstreams: Upstreams) -> None:  # noqa: F811
    with TestClient(app) as client:
        analysis = _analyze(client)
        denied = {
            "no token": client.post("/watches", json={"analysis_id": analysis["analysis_id"]}),
            "token of another analysis": client.post(
                "/watches", json={"analysis_id": analysis["analysis_id"]}, headers={"X-Analysis-Token": make_analysis_token(analysis["analysis_id"] + 1)}
            ),
            "nonexistent analysis": client.post("/watches", json={"analysis_id": 99_999_999}, headers={"X-Analysis-Token": make_analysis_token(1)}),
        }
        assert {name: (r.status_code, r.json()["detail"]) for name, r in denied.items()} == {
            name: (403, "Brak dostępu do tej analizy.") for name in denied
        }
        assert client.post("/watches", json={"analysis_id": 0}, headers={"X-Analysis-Token": "x"}).status_code == 422

        created, headers = _start(client, analysis, label="  Kraków  ", interval_days=14)
        watch_id = created["watch_id"]
        assert created["parcel_identifier"] == PARCEL_ID and created["label"] == "Kraków" and created["interval_days"] == 14
        assert created["watch_token"].startswith("dzw_") and "mpzp" in created["sections"] and created["check_pending"] is False
        assert created["unseen_changes"] == 0 and created["last_outcome"] is None and created["status"] == "active"
        (row,) = _rows("SELECT token_hash, baseline FROM watches")
        assert created["watch_token"] not in str(row) and row["baseline"]["sections"]["pog"]["status"] == "available"

        state = client.get(f"/watches/{watch_id}", headers=headers)
        assert state.status_code == 200 and "watch_token" not in state.json()
        assert client.get(f"/watches/{watch_id}/changes", headers=headers).json() == {"items": [], "total": 0, "limit": 20, "offset": 0}
        # jednolite 403: bez tokenu, błędny token, token innej obserwacji, nieistniejąca obserwacja
        other, other_headers = _start(client, analysis)
        for call in (
            lambda: client.get(f"/watches/{watch_id}"),
            lambda: client.get(f"/watches/{watch_id}", headers={"X-Watch-Token": "dzw_zly"}),
            lambda: client.get(f"/watches/{watch_id}", headers=other_headers),
            lambda: client.get("/watches/00000000-0000-0000-0000-000000000000", headers=headers),
            lambda: client.delete(f"/watches/{watch_id}", headers=other_headers),
            lambda: client.post(f"/watches/{watch_id}/check", headers=other_headers),
            lambda: client.patch(f"/watches/{watch_id}", json={"paused": True}, headers=other_headers),
            lambda: client.post(f"/watches/{watch_id}/changes/seen", headers=other_headers),
        ):
            response = call()
            assert response.status_code == 403 and response.json()["error"] == "WATCH_ACCESS_DENIED", response.text
        assert client.get("/watches/not-a-uuid", headers=headers).status_code == 422

        patched = client.patch(f"/watches/{watch_id}", json={"paused": True, "interval_days": 30, "label": None}, headers=headers)
        assert patched.status_code == 200
        body = patched.json()
        assert (body["status"], body["paused_reason"], body["interval_days"], body["label"]) == ("paused", "user", 30, None)
        assert client.patch(f"/watches/{watch_id}", json={"paused": False}, headers=headers).json()["status"] == "active"

        assert client.delete(f"/watches/{watch_id}", headers=headers).status_code == 204
        assert client.get(f"/watches/{watch_id}", headers=headers).status_code == 403
        assert client.get(f"/watches/{other['watch_id']}", headers=other_headers).status_code == 200  # druga obserwacja nietknięta


def test_watching_a_waiting_analysis_or_a_missing_one_is_refused_with_a_clear_code(upstreams: Upstreams) -> None:  # noqa: F811
    with TestClient(app) as client:
        analysis = _analyze(client)
        with SessionLocal() as db:
            db.execute(text("UPDATE analyses SET status = 'waiting_for_zone_symbol' WHERE id = :i"), {"i": analysis["analysis_id"]})
            db.commit()
        waiting = client.post("/watches", json={"analysis_id": analysis["analysis_id"]}, headers={"X-Analysis-Token": analysis["access_token"]})
        assert waiting.status_code == 409 and waiting.json()["error"] == "WATCH_ANALYSIS_NOT_SUITABLE"
        missing = analysis["analysis_id"] + 1_000_000  # prawidłowy token, ale analizy nie ma (np. usunęła ją retencja)
        gone = client.post("/watches", json={"analysis_id": missing}, headers={"X-Analysis-Token": make_analysis_token(missing)})
        assert gone.status_code == 404 and gone.json()["error"] == "WATCH_ANALYSIS_GONE"


def test_limits_over_http_return_429_and_manual_check_rate_limit_sends_retry_after(upstreams: Upstreams, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "watch_max_per_parcel", 1)
    monkeypatch.setattr(settings, "watch_manual_min_seconds", 3600)
    monkeypatch.setattr(settings, "analysis_embedded_worker", False)
    with TestClient(app) as client:
        analysis = _analyze(client)
        created, headers = _start(client, analysis)
        again = client.post("/watches", json={"analysis_id": analysis["analysis_id"]}, headers={"X-Analysis-Token": analysis["access_token"]})
        assert again.status_code == 429 and again.json()["error"] == "WATCH_LIMIT_REACHED"
        first = client.post(f"/watches/{created['watch_id']}/check", headers=headers)
        assert first.status_code == 202 and first.json() == {"status": "queued"}
        assert client.post(f"/watches/{created['watch_id']}/check", headers=headers).json() == {"status": "already_pending"}
        assert client.get(f"/watches/{created['watch_id']}", headers=headers).json()["check_pending"] is True


def test_openapi_documents_the_watch_routes() -> None:
    schema = app.openapi()
    for route in ("/watches", "/watches/{watch_id}", "/watches/{watch_id}/changes", "/watches/{watch_id}/changes/seen", "/watches/{watch_id}/check"):
        assert route in schema["paths"], route
    assert "WatchCreated" in schema["components"]["schemas"] and "watch_token" in schema["components"]["schemas"]["WatchCreated"]["properties"]


# --- pełny przepływ: prawdziwy worker i dwa prawdziwe wyniki -----------------------------------------------------------


def test_two_real_analyses_of_the_same_parcel_do_not_produce_false_changes_and_a_real_difference_is_described(upstreams: Upstreams) -> None:  # noqa: F811
    with TestClient(app) as client:  # lifespan uruchamia wbudowanego workera z pętlą obserwacji
        analysis = _analyze(client)
        created, headers = _start(client, analysis)
        watch_id = created["watch_id"]
        assert client.post(f"/watches/{watch_id}/check", headers=headers).status_code == 202
        state = _wait_check(client, watch_id, headers)
        log = client.get(f"/watches/{watch_id}/changes", headers=headers).json()
        (entry,) = log["items"]
        # dwie prawdziwe analizy: brak zmian; źródła, które nie odpowiedziały (MPZP z zamrożonego błędu KIMPZP), są niesprawdzone
        assert entry["trigger"] == "manual" and entry["change_count"] == 0 and entry["changes"] == []
        assert entry["outcome"] == "unverified" and state["last_outcome"] == "unverified" and state["unseen_changes"] == 0
        unverified = {item["section"] for item in entry["unverified"]}
        assert "mpzp" in unverified and "risk_flood" not in unverified and entry["new_analysis_id"] != entry["previous_analysis_id"]
        assert "Nie sprawdzono" in entry["summary"] and state["last_unverified"]

        # prawdziwa różnica: baseline pamięta inne pokrycie POG i niższe pole działki
        with SessionLocal() as db:
            db.execute(
                text(
                    "UPDATE watches SET baseline = jsonb_set(jsonb_set(baseline, '{sections,pog,data,coverage_status}', '\"available\"'), "
                    "'{sections,parcel,data,metrics,area_sqm}', '1000') WHERE id = CAST(:i AS uuid)"
                ),
                {"i": watch_id},
            )
            db.commit()
        assert client.post(f"/watches/{watch_id}/check", headers=headers).status_code == 202
        state = _wait_check(client, watch_id, headers, since=1)
        assert state["last_outcome"] == "changed" and state["unseen_changes"] == 1
        latest = client.get(f"/watches/{watch_id}/changes?changes_only=true&unseen_only=true", headers=headers).json()["items"][0]
        sections = {change["section"] for change in latest["changes"]}
        assert sections == {"pog", "parcel"} and latest["change_count"] == 2
        descriptions = " | ".join(change["description"] for change in latest["changes"])
        assert "pokrycie danymi: available → partial" in descriptions and "pole [m²]: 1000 →" in descriptions
        assert {change["topic"] for change in latest["changes"]} == {"planning", "parcel"}
        marked = client.post(f"/watches/{watch_id}/changes/seen", headers=headers, json={"up_to_id": latest["id"]})
        assert marked.json() == {"marked": 1} and client.get(f"/watches/{watch_id}", headers=headers).json()["unseen_changes"] == 0


def test_a_source_outage_between_checks_is_not_reported_as_a_change(upstreams: Upstreams) -> None:  # noqa: F811
    with TestClient(app) as client:
        analysis = _analyze(client)
        created, headers = _start(client, analysis)
        watch_id = created["watch_id"]
        flood_before = _rows("SELECT baseline->'sections'->'risk_flood' AS f FROM watches")[0]["f"]
        assert flood_before["status"] == "available"

        async def outage(*_args: object, **_kwargs: object) -> object:
            raise httpx.ConnectError("ISOK nie odpowiada")

        upstreams.seams["isok"].side_effect = outage
        assert client.post(f"/watches/{watch_id}/check", headers=headers).status_code == 202
        state = _wait_check(client, watch_id, headers)
        (entry,) = client.get(f"/watches/{watch_id}/changes", headers=headers).json()["items"]
        assert entry["change_count"] == 0 and entry["outcome"] == "unverified"
        assert "risk_flood" in {item["section"] for item in entry["unverified"]} and state["unseen_changes"] == 0
        # poprzedni, rozstrzygalny stan powodzi pozostaje w baseline'ie (awaria nie jest „brakiem zagrożenia”)
        assert _rows("SELECT baseline->'sections'->'risk_flood' AS f FROM watches")[0]["f"] == flood_before


# --- pętla workera ------------------------------------------------------------------------------------------------------


def test_tick_hook_is_disabled_by_setting_and_survives_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "watch_enabled", False)
    assert composition.watch_tick_hook() is None
    monkeypatch.setattr(settings, "watch_enabled", True)
    monkeypatch.setattr(settings, "watch_tick_interval_seconds", 3600)
    calls: list[int] = []

    class Boom:
        def tick(self) -> None:
            calls.append(1)
            raise RuntimeError("baza niedostępna")

    monkeypatch.setattr(composition, "watch_service", lambda: Boom())
    hook = composition.watch_tick_hook()
    assert hook is not None
    assert hook() is None and hook() is None  # błąd jest połknięty, a drugi obieg mieści się w interwale
    assert calls == [1]
