"""Adaptery wyszukiwania po jednostce: lokalny rejestr PRG (PostgreSQL) i rejestr działek ULDK (#330)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Final

from pyproj import Transformer
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import SessionLocal
from app.modules.location.application.units import (
    ParcelRegistryUnavailable,
    UnitIndexStatus,
)
from app.modules.location.domain.normalization import fold_text
from app.modules.location.domain.units import ObrebRef, ParcelRef, UnitRef, teryt_from_identifier
from app.services import uldk

logger = logging.getLogger(__name__)

_TO_2180: Final = Transformer.from_crs("EPSG:4326", "EPSG:2180", always_xy=True)
MAX_OBREBY_PER_UNIT: Final = 2000


class UnitIndexUnavailable(Exception):
    """Lokalny rejestr jednostek PRG jest niedostępny (błąd bazy)."""


class UldkParcelRegistry:
    """Port ``ParcelRegistry`` oparty o ULDK; ``-1 brak wyników`` potwierdzone dwukrotnie = brak działki."""

    async def get_by_id(self, parcel_identifier: str) -> ParcelRef | None:
        try:
            result = await uldk.get_parcel_by_id(parcel_identifier)
        except (uldk.ParcelNotFoundError, uldk.InvalidParcelIdentifierError):
            return None
        except (uldk.UldkServiceUnavailableError, uldk.InvalidUldkResponseError) as exc:
            raise ParcelRegistryUnavailable("ULDK jest niedostępny.") from exc
        return ParcelRef(result.parcel_identifier, teryt_from_identifier(result.parcel_identifier))

    async def get_at_point(self, lon: float, lat: float) -> ParcelRef | None:
        x, y = _TO_2180.transform(lon, lat)
        try:
            result = await uldk.get_parcel_by_xy(x, y)
        except uldk.ParcelNotFoundError:
            return None
        except (uldk.UldkServiceUnavailableError, uldk.InvalidUldkResponseError):
            # Komunikat wyjątku ULDK może zawierać współrzędne — nie przenosimy go dalej ani do logów.
            raise ParcelRegistryUnavailable("ULDK jest niedostępny.") from None
        return ParcelRef(result.parcel_identifier, teryt_from_identifier(result.parcel_identifier))


class PostgresUnitDirectory:
    """Port ``UnitDirectory`` oparty o tabele ``prg_admin_units`` (import: ``prg_units.py``)."""

    def __init__(self, session_factory: sessionmaker[Session] = SessionLocal) -> None:
        self._session_factory = session_factory

    async def search_units(self, query: str, limit: int) -> list[UnitRef]:
        return await asyncio.to_thread(self._search_units, query, limit)

    async def list_obreby(self, unit_code: str) -> list[ObrebRef] | None:
        return await asyncio.to_thread(self._list_obreby, unit_code)

    async def find_obreb(self, obreb_code: str) -> ObrebRef | None:
        return await asyncio.to_thread(self._find_obreb, obreb_code)

    async def status(self) -> UnitIndexStatus:
        return await asyncio.to_thread(self._status)

    def _run(self, statement: str, params: dict[str, object]) -> list[dict[str, object]]:
        try:
            with self._session_factory() as db:
                return [dict(row) for row in db.execute(text(statement), params).mappings().all()]
        except SQLAlchemyError as exc:
            logger.warning("Błąd odczytu rejestru jednostek PRG: %s", type(exc).__name__)
            raise UnitIndexUnavailable from exc

    def _search_units(self, query: str, limit: int) -> list[UnitRef]:
        folded = " ".join(fold_text(query).split())
        tokens = [token for token in folded.split(" ") if token]
        if not tokens:
            return []
        params: dict[str, object] = {"folded": folded, "prefix": f"{folded}%", "limit": limit}
        conditions = []
        for index, token in enumerate(tokens):
            params[f"t{index}"] = f"%{token.replace('%', '').replace('_', '')}%"
            conditions.append(f"search_text LIKE :t{index}")
        rows = self._run(
            f"""
            SELECT code, name, county_name, voivodeship_name
            FROM prg_admin_units
            WHERE level = 'unit' AND {' AND '.join(conditions)}
            ORDER BY (normalized_name LIKE :prefix) DESC,
                     similarity(search_text, :folded) DESC,
                     normalized_name, code
            LIMIT :limit
            """,
            params,
        )
        return [
            UnitRef(str(r["code"]), str(r["name"]), _opt(r["county_name"]), _opt(r["voivodeship_name"]))
            for r in rows
        ]

    def _list_obreby(self, unit_code: str) -> list[ObrebRef] | None:
        known = self._run(
            "SELECT 1 FROM prg_admin_units WHERE level = 'unit' AND code = :code", {"code": unit_code}
        )
        if not known:
            return None
        rows = self._run(
            """
            SELECT code, parent_code, obreb_number, name FROM prg_admin_units
            WHERE level = 'obreb' AND parent_code = :code ORDER BY code LIMIT :cap
            """,
            {"code": unit_code, "cap": MAX_OBREBY_PER_UNIT},
        )
        return [_obreb(r) for r in rows]

    def _find_obreb(self, obreb_code: str) -> ObrebRef | None:
        rows = self._run(
            "SELECT code, parent_code, obreb_number, name FROM prg_admin_units "
            "WHERE level = 'obreb' AND code = :code",
            {"code": obreb_code},
        )
        return _obreb(rows[0]) if rows else None

    def _status(self) -> UnitIndexStatus:
        rows = self._run(
            "SELECT finished_at, counts, source_version FROM prg_admin_unit_imports "
            "WHERE status = 'succeeded' ORDER BY id DESC LIMIT 1",
            {},
        )
        if not rows:
            return UnitIndexStatus(ready=False)
        row = rows[0]
        raw = row["counts"]
        counts: dict[str, Any] = json.loads(raw) if isinstance(raw, str) else dict(raw or {})  # type: ignore[call-overload]
        finished = row["finished_at"]
        return UnitIndexStatus(
            ready=int(counts.get("unit", 0)) > 0 and int(counts.get("obreb", 0)) > 0,
            imported_at=finished.isoformat() if finished else None,  # type: ignore[attr-defined]
            source_version=_opt(row["source_version"]),
            counts={k: int(v) for k, v in counts.items() if isinstance(v, int)},
        )


def _opt(value: object) -> str | None:
    return str(value) if value else None


def _obreb(row: dict[str, object]) -> ObrebRef:
    return ObrebRef(
        code=str(row["code"]),
        unit_code=str(row["parent_code"]),
        number=str(row["obreb_number"]),
        name=str(row["name"]),
    )
