"""MP-06 (ADR-037): API kolejki przeglądu indeksu aktów — tylko z kluczem administracyjnym, decyzja z uzasadnieniem i dziennikiem."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.settings import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.planning.domain.mpzp_index import ActIndexSpec
from app.modules.planning.infrastructure.mpzp_index_repository import PostgresMpzpIndexRepository
from app.services import mpzp_index
from tests.mpzp_index_support import FrozenSource, frozen_extraction

pytestmark = pytest.mark.integration
HEADERS = {"X-Admin-Key": "klucz-przegladu"}
BASE = "/api/v1/operations/mpzp-review"


@pytest.fixture()
def indexed(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setattr(settings, "admin_api_keys", "anna:klucz-przegladu")
    key = f"mp06-api-{uuid.uuid4().hex[:8]}"
    slug = "czarny_bor_lxxxi_420_2024"
    source = FrozenSource()
    spec = ActIndexSpec(act_key=key, document_url=f"https://frozen.test/{slug}.pdf", teryt="1261059")
    source.register(spec.document_url, slug)
    with SessionLocal() as db, frozen_extraction():
        asyncio.run(mpzp_index.index_act(db, spec, fetcher=source.fetch, now=datetime(2026, 11, 24, tzinfo=timezone.utc)))
    yield key
    with SessionLocal() as db:
        db.execute(text("DELETE FROM mpzp_index_acts WHERE act_key = :k"), {"k": key})
        db.commit()


def test_endpoints_are_closed_without_a_valid_admin_key(indexed: str, monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    assert client.get(f"{BASE}/queue").status_code in {401, 403}
    assert client.get(f"{BASE}/queue", headers={"X-Admin-Key": "zly"}).status_code in {401, 403}
    assert client.post(f"{BASE}/values/1/decision", json={"action": "approve", "reason": "ok ok"}).status_code in {401, 403}
    monkeypatch.setattr(settings, "admin_api_keys", "")
    assert client.get(f"{BASE}/queue", headers=HEADERS).status_code == 403  # fail closed
    assert client.post(f"{BASE}/values/1/decision", headers=HEADERS, json={"action": "approve", "reason": "ok ok"}).status_code == 403


def test_queue_lists_contested_values_with_evidence_and_decision_is_logged_under_the_key_operator(indexed: str) -> None:
    client = TestClient(app)
    body = client.get(f"{BASE}/queue", params={"teryt_prefix": "1261059", "limit": 200}, headers=HEADERS).json()
    entries = [item for item in body["entries"] if item["act_key"] == indexed]
    assert len(entries) == 3 and body["counts"]["needs_review"] >= 3
    entry = next(item for item in entries if "conflict" in item["review_flags"])
    assert entry["parameter_name"] == "roof_angle_max_deg" and "conflict" in entry["review_flags"]
    assert entry["quote"] and entry["page_number"] == 8 and entry["char_start"] is not None and entry["document_url"].startswith("https://")

    refused = client.post(f"{BASE}/values/{entry['value_id']}/decision", headers=HEADERS, json={"action": "approve", "reason": "x"})
    assert refused.status_code == 422  # krótsze niż 3 znaki
    bad_correction = client.post(
        f"{BASE}/values/{entry['value_id']}/decision", headers=HEADERS, json={"action": "correct", "reason": "popraw", "normalized_value": "tekst"}
    )
    assert bad_correction.status_code == 422 and "typ" in bad_correction.json()["detail"]

    ok = client.post(
        f"{BASE}/values/{entry['value_id']}/decision",
        headers=HEADERS,
        json={"action": "correct", "reason": "OCR: dwie cyfry zamienione", "normalized_value": 40, "unit": "deg"},
    )
    assert ok.status_code == 200 and ok.json() == {"value_id": entry["value_id"], "from_status": "needs_review", "to_status": "reviewed"}
    with SessionLocal() as db:
        events = PostgresMpzpIndexRepository(db).review_events(entry["value_id"])
    assert [(e["actor"], e["action"], e["reason"]) for e in events] == [("anna", "correct", "OCR: dwie cyfry zamienione")]
    again = client.get(f"{BASE}/queue", params={"teryt_prefix": "1261059", "limit": 200}, headers=HEADERS).json()
    assert entry["value_id"] not in {item["value_id"] for item in again["entries"]}


def test_missing_value_is_a_conflict(indexed: str) -> None:
    client = TestClient(app)
    response = client.post(f"{BASE}/values/999999999/decision", headers=HEADERS, json={"action": "reject", "reason": "brak takiej"})
    assert response.status_code == 409


def test_evidence_image_needs_the_admin_key_and_is_404_for_a_text_pdf_value(indexed: str) -> None:
    client = TestClient(app)
    assert client.get(f"{BASE}/values/1/evidence.png").status_code in {401, 403}
    body = client.get(f"{BASE}/queue", params={"teryt_prefix": "1261059", "limit": 200}, headers=HEADERS).json()
    value_id = next(item["value_id"] for item in body["entries"] if item["act_key"] == indexed)
    response = client.get(f"{BASE}/values/{value_id}/evidence.png", headers=HEADERS)
    assert response.status_code == 404 and "skanu" in response.json()["detail"]
    assert client.get(f"{BASE}/values/999999999/evidence.png", headers=HEADERS).status_code == 404


def test_queue_sorts_by_page_quality_and_act_traffic_and_exposes_evidence_fields(indexed: str) -> None:
    """#377: sortowanie po stronie serwera (stronicowanie nie psuje kolejności) i pola do wyświetlenia w UI."""
    client = TestClient(app)
    params = {"teryt_prefix": "1261059", "limit": 200}
    # Dwie sprzeczne wartości; trzecia pozycja aktu (minimum pod progiem pewności) nie bierze udziału w sprawdzaniu kolejności.
    listed = [item for item in client.get(f"{BASE}/queue", params=params, headers=HEADERS).json()["entries"] if item["act_key"] == indexed]
    assert len(listed) == 3
    base = [item for item in listed if "conflict" in item["review_flags"]]
    assert len(base) == 2 and base[0]["act_request_count"] == 0 and base[0]["page_quality"] is None and base[0]["has_evidence"] is False
    first, second = base[0]["value_id"], base[1]["value_id"]
    with SessionLocal() as db:
        db.execute(text("UPDATE mpzp_index_versions SET extraction_method = 'ocr' WHERE id = :v"), {"v": base[0]["version_id"]})
        db.execute(text("UPDATE mpzp_index_values SET review_flags = '[\"ocr_page_weak\"]'::jsonb WHERE id = :i"), {"i": first})
        db.execute(
            text(
                "UPDATE mpzp_index_values SET review_flags = '[\"ocr_page_unreadable\"]'::jsonb, "
                "payload = payload || '{\"evidence_region\": {\"page_number\": 8, \"top\": 10, \"height\": 20}}'::jsonb WHERE id = :i"
            ),
            {"i": second},
        )
        db.execute(
            text("INSERT INTO mpzp_index_queue (act_key, teryt, spec, reason, request_count) VALUES (:k, '1261059', '{}'::jsonb, 'test', 7)"),
            {"k": indexed},
        )
        db.commit()
    try:
        by_quality = client.get(f"{BASE}/queue", params={**params, "sort": "page_quality"}, headers=HEADERS).json()["entries"]
        mine = [item for item in by_quality if item["act_key"] == indexed and item["value_id"] in {first, second}]
        assert [item["value_id"] for item in mine] == [second, first]
        assert [item["page_quality"] for item in mine] == ["unreadable", "weak"]
        assert [item["has_evidence"] for item in mine] == [True, False]
        assert {item["act_request_count"] for item in mine} == {7} and {item["extraction_method"] for item in mine} == {"ocr"}
        by_traffic = client.get(f"{BASE}/queue", params={**params, "sort": "act_traffic"}, headers=HEADERS).json()["entries"]
        assert by_traffic[0]["act_key"] == indexed  # jedyny akt z ruchem jest pierwszy
        paged = client.get(f"{BASE}/queue", params={**params, "sort": "page_quality", "limit": 1}, headers=HEADERS).json()["entries"]
        assert [item["value_id"] for item in paged] == [second] or paged[0]["page_quality"] == "unreadable"
        assert client.get(f"{BASE}/queue", params={"sort": "losowo"}, headers=HEADERS).status_code == 422
    finally:
        with SessionLocal() as db:
            db.execute(text("DELETE FROM mpzp_index_queue WHERE act_key = :k"), {"k": indexed})
            db.commit()
