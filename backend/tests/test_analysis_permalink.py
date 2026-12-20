"""#332: ``GET /analyze/{id}`` — odczyt zapisanej analizy ze snapshotu (permalink), tokeny i wygasanie."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box

from app.core import access_control
from app.core.access_control import ANALYSIS_ACCESS_DENIED_DETAIL, make_analysis_token
from app.db.session import SessionLocal
from app.main import app
from app.services.analysis_snapshot import SNAPSHOT_HASH_HEADER, snapshot_digest
from app.services.persistence import save_analysis
from tests.test_persistence import (  # noqa: F401  (fixture autouse sprzątający wiersze)
    _PARCEL_PREFIX,
    _context_result,
    _rich_response,
    cleanup_persistence_rows,
)

pytestmark = pytest.mark.integration

client = TestClient(app)


@pytest.fixture
def analysis_id(cleanup_persistence_rows) -> int:  # noqa: F811
    with SessionLocal() as db:
        analysis = save_analysis(
            _rich_response(),
            f"{_PARCEL_PREFIX}RICH",
            box(500000, 200000, 500100, 200100),
            db,
            context_result=_context_result(),
        )
        return analysis.id


def _get(analysis_id: int, token: str):
    return client.get(f"/analyze/{analysis_id}", headers={"X-Analysis-Token": token})


def test_saved_analysis_is_read_from_the_snapshot_with_a_stable_hash(analysis_id: int) -> None:
    first = _get(analysis_id, make_analysis_token(analysis_id))
    second = _get(analysis_id, make_analysis_token(analysis_id, ttl_seconds=3600))

    assert first.status_code == 200
    body = first.json()
    assert body["analysis_id"] == analysis_id
    assert body["parcel"]["parcel_identifier"] == f"{_PARCEL_PREFIX}RICH"
    # Ten sam snapshot, inny token => ten sam skrót; skrót odpowiada treści bez access_token.
    assert first.headers[SNAPSHOT_HASH_HEADER] == second.headers[SNAPSHOT_HASH_HEADER]
    assert first.headers[SNAPSHOT_HASH_HEADER] == snapshot_digest(body)
    assert first.headers["Referrer-Policy"] == "no-referrer"
    assert first.headers["Cache-Control"] == "private, no-store"


def test_returned_token_never_outlives_the_presented_one(analysis_id: int) -> None:
    short = make_analysis_token(analysis_id, ttl_seconds=600)
    body = _get(analysis_id, short).json()

    returned = access_control.check_analysis_token(analysis_id, body["access_token"])
    presented = access_control.check_analysis_token(analysis_id, short)
    assert returned.valid and returned.expires_at == presented.expires_at


def test_invalid_expired_or_foreign_token_gets_the_same_403_without_data(analysis_id: int) -> None:
    expired = make_analysis_token(analysis_id, expires_at=int(time.time()) - 10)
    responses = [
        client.get(f"/analyze/{analysis_id}"),
        _get(analysis_id, "v2.garbage"),
        _get(analysis_id, expired),
        _get(analysis_id, make_analysis_token(analysis_id + 1)),
        _get(analysis_id + 100000, make_analysis_token(analysis_id)),
    ]
    for response in responses:
        assert response.status_code == 403
        assert response.json()["detail"] == ANALYSIS_ACCESS_DENIED_DETAIL
        assert "parcel" not in response.json()
        assert response.headers["Referrer-Policy"] == "no-referrer"


def test_unknown_analysis_with_a_valid_token_is_404_not_500() -> None:
    response = _get(987654321, make_analysis_token(987654321))
    assert response.status_code == 404


def test_share_link_token_opens_the_analysis(analysis_id: int) -> None:
    owner = make_analysis_token(analysis_id)
    link = client.post(
        f"/analyze/{analysis_id}/links", json={"purpose": "share"}, headers={"X-Analysis-Token": owner}
    ).json()
    response = client.get(f"/analyze/{analysis_id}", headers={"X-Analysis-Token": link["access_token"]})
    assert response.status_code == 200
    assert response.json()["analysis_id"] == analysis_id
