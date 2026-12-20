"""Odczyt zapisanej analizy jako permalink (#332): treść snapshotu i jej skrót.

``GET /analyze/{id}`` zwraca ``AnalyzeResponse`` odtworzony z bazy. Skrót SHA-256 liczony jest po kanonicznym JSON
(klucze posortowane, bez białych znaków) **bez** pola ``access_token`` — token jest wyliczany przy każdej odpowiedzi
i zależy od terminu, więc kolejne odczyty tego samego snapshotu mają ten sam skrót, a różny token go nie zmienia.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Final

from app.schemas.analyze import AnalyzeResponse

SNAPSHOT_HASH_HEADER: Final[str] = "X-Snapshot-SHA256"


def snapshot_digest(payload: dict[str, Any]) -> str:
    """SHA-256 (hex) kanonicznej treści analizy bez pola ``access_token``."""
    content = {key: value for key, value in payload.items() if key != "access_token"}
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def snapshot_payload(response: AnalyzeResponse, access_token: str) -> tuple[dict[str, Any], str]:
    """Treść JSON odpowiedzi z podmienionym tokenem oraz skrót snapshotu."""
    payload = response.model_dump(mode="json")
    digest = snapshot_digest(payload)
    payload["access_token"] = access_token
    return payload, digest
