"""Migracje bazy jako osobny, bezpieczny krok wdrożenia (#339, ADR-041).

``python -m app.db.migrate`` wykonuje ``alembic upgrade head`` pod sesyjną blokadą doradczą PostgreSQL
(``pg_try_advisory_lock``), więc równoległy start kilku kontenerów (albo usługi ``migrate`` i kontenera, który
nadal migruje w entrypoincie) nigdy nie uruchamia dwóch migracji naraz: pozostałe procesy czekają na zwolnienie
blokady, a potem ``upgrade head`` jest dla nich no-opem (baza jest już na ``head``). Blokada jest trzymana na
osobnym połączeniu (``AUTOCOMMIT``), więc znika razem z procesem — także po awarii w trakcie migracji.

Kody wyjścia: 0 — baza jest na ``head``; 1 — błąd migracji; 2 — nie udało się zdobyć blokady w terminie
(``MIGRATE_LOCK_TIMEOUT_SECONDS``, domyślnie 600 s).
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Final

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.pool import NullPool

from app.core.settings import settings

logger = logging.getLogger("app.db.migrate")

MIGRATION_LOCK_KEY: Final[str] = "alembic-migrations"
_LOCK_SQL: Final = text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))")
_BACKEND_DIR: Final[Path] = Path(__file__).resolve().parents[2]


class MigrationLockTimeoutError(TimeoutError):
    """Inny proces trzyma blokadę migracji dłużej niż termin."""


def _lock_timeout_seconds() -> float:
    return float(os.environ.get("MIGRATE_LOCK_TIMEOUT_SECONDS", "600"))


def acquire_migration_lock(
    database_url: str, timeout_seconds: float, poll_seconds: float = 0.5
) -> Connection:
    """Zdobywa blokadę (odpytywanie do terminu); zwraca połączenie, które ją trzyma."""
    engine = create_engine(database_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    connection = engine.connect()
    deadline = time.monotonic() + timeout_seconds
    try:
        while not connection.execute(_LOCK_SQL, {"key": MIGRATION_LOCK_KEY}).scalar():
            if time.monotonic() >= deadline:
                raise MigrationLockTimeoutError(
                    f"Blokada migracji zajęta dłużej niż {timeout_seconds:.0f} s."
                )
            time.sleep(poll_seconds)
    except BaseException:
        connection.close()
        engine.dispose()
        raise
    return connection


def upgrade_head(database_url: str | None = None, timeout_seconds: float | None = None) -> None:
    """``alembic upgrade head`` pod blokadą doradczą; blokada zwalniana po zakończeniu (także po błędzie)."""
    url = database_url or os.environ.get("ALEMBIC_DATABASE_URL_OVERRIDE") or settings.database_url
    lock = acquire_migration_lock(
        url, _lock_timeout_seconds() if timeout_seconds is None else timeout_seconds
    )
    try:
        logger.info("migrate: blokada zdobyta, upgrade head")
        config = Config(str(_BACKEND_DIR / "alembic.ini"))
        config.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
        command.upgrade(config, "head")
    finally:
        lock.close()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    try:
        upgrade_head()
    except MigrationLockTimeoutError as exc:
        print(f"migrate: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"migrate: błąd migracji: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print("migrate: baza jest na head", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
