"""Odcisk wydań danych istotnych dla działki (#347, ADR-068): wyzwalacz „zmienił się import”.

Odcisk to SHA-256 z (a) aktywnych wydań źródeł globalnych i powiatowych właściwych dla działki (``data_releases.scope_key`` pusty
albo ``powiat:<4 cyfry TERYT>``) i (b) numeru ostatniej zmiany rejestru POG w gminie działki (``pog_scope_version``, ADR-026).
Import innej gminy albo innego powiatu nie zmienia odcisku. Wyniki są pamiętane do ``reset()`` (jeden obieg skanowania).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.cache import pog_scope_version

_TERYT = re.compile(r"^(\d{4})(\d{2})")


class DbReleaseFingerprints:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory
        self._memo: dict[str, str | None] = {}

    def reset(self) -> None:
        self._memo.clear()

    def for_parcel(self, parcel_identifier: str) -> str | None:
        match = _TERYT.match(parcel_identifier)
        key = match.group(0) if match else parcel_identifier
        if key in self._memo:
            return self._memo[key]
        powiat = f"powiat:{match.group(1)}" if match else None
        with self._session_factory() as db:
            rows = db.execute(
                text(
                    "SELECT s.source_id, r.id, r.version_label FROM data_releases r "
                    "JOIN data_sources s ON s.id = r.data_source_id "
                    "WHERE r.is_active AND (r.scope_key IS NULL OR r.scope_key = :powiat) ORDER BY s.source_id, r.id"
                ),
                {"powiat": powiat},
            ).all()
            releases = [[str(source_id), int(release_id), str(label)] for source_id, release_id, label in rows]
            payload = {"releases": releases, "pog_state": pog_scope_version(db, parcel_identifier)}
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        self._memo[key] = digest
        return digest
