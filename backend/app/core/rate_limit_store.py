"""Wspólny magazyn liczników limitera w PostgreSQL (#339, ADR-041).

Jeden wiersz ``rate_limit_counters`` na parę (polityka, klient) z początkiem okna stałego i licznikiem. Zwiększenie
to jedno atomowe ``INSERT … ON CONFLICT DO UPDATE``: blokada wiersza szereguje równoległe żądania z wielu workerów
i kontenerów, a czas okna pochodzi z zegara bazy (``now()``), więc nie zależy od zegarów hostów. Tabela jest
``UNLOGGED`` (bez WAL — po awarii bazy liczniki startują od zera, co dla limitu jest bezpieczne).

Połączenia: osobny, mały silnik (``AUTOCOMMIT``, własne limity czasu), żeby limiter nie zabierał połączeń puli
żądań i nie czekał na nie. Po błędzie (brak połączenia, przekroczony czas) magazyn jest „otwartym obwodem” przez
``RATE_LIMIT_DB_COOLDOWN_SECONDS`` i zwraca ``None`` bez kolejnych prób — wywołujący przechodzi na licznik lokalny.
"""

from __future__ import annotations

import logging
import math
import random
import threading
import time
from functools import lru_cache
from typing import Final

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import QueuePool

from app.core.settings import settings

logger = logging.getLogger(__name__)

# Pula limitera liczy się do budżetu połączeń (``app/core/startup_checks.py``).
RATE_LIMIT_POOL_SIZE: Final[int] = 2
RATE_LIMIT_POOL_OVERFLOW: Final[int] = 2
_KEY_MAX_LENGTH: Final[int] = 80
_CLEANUP_PROBABILITY: Final[float] = 1 / 500
_CLEANUP_AGE_SECONDS: Final[int] = 3600

_HIT_SQL = text(
    """
    INSERT INTO rate_limit_counters AS c (policy, client_key, window_start, hits)
    VALUES (:policy, :key, now(), 1)
    ON CONFLICT (policy, client_key) DO UPDATE SET
        window_start = CASE WHEN c.window_start <= now() - make_interval(secs => :window)
                            THEN now() ELSE c.window_start END,
        hits = CASE WHEN c.window_start <= now() - make_interval(secs => :window)
                    THEN 1 ELSE c.hits + 1 END
    RETURNING c.hits,
        GREATEST(0, EXTRACT(EPOCH FROM (c.window_start + make_interval(secs => :window) - now())))
    """
)
_CLEANUP_SQL = text(
    "DELETE FROM rate_limit_counters WHERE window_start < now() - make_interval(secs => :age)"
)


class SharedWindowStore:
    """Liczniki okna stałego we wspólnej tabeli; ``hit`` nigdy nie rzuca wyjątku."""

    def __init__(self, engine: Engine, cooldown_seconds: float) -> None:
        self._engine = engine
        self._cooldown = cooldown_seconds
        self._lock = threading.Lock()
        self._down_until = 0.0

    def hit(self, policy: str, key: str, window_seconds: float) -> tuple[int, float] | None:
        """Zlicza żądanie; zwraca ``(licznik w oknie, sekundy do końca okna)`` albo ``None`` przy awarii bazy."""
        if time.monotonic() < self._down_until:
            return None
        try:
            with self._engine.connect() as connection:
                row = connection.execute(
                    _HIT_SQL,
                    {"policy": policy[:160], "key": key[:_KEY_MAX_LENGTH], "window": window_seconds},
                ).one()
                if random.random() < _CLEANUP_PROBABILITY:
                    connection.execute(_CLEANUP_SQL, {"age": _CLEANUP_AGE_SECONDS})
            return int(row[0]), float(row[1])
        except Exception as exc:  # noqa: BLE001 - baza niedostępna: degradacja do licznika lokalnego, nie 500
            with self._lock:
                already_down = time.monotonic() < self._down_until
                self._down_until = time.monotonic() + self._cooldown
            if not already_down:
                logger.warning(
                    "rate_limit: wspólne liczniki niedostępne (%s), limit liczony lokalnie w procesie przez %.0f s",
                    type(exc).__name__,
                    self._cooldown,
                )
            return None

    def clear(self) -> None:
        """Usuwa wszystkie liczniki (testy, operator)."""
        try:
            with self._engine.connect() as connection:
                connection.execute(text("DELETE FROM rate_limit_counters"))
        except Exception:  # noqa: BLE001
            logger.warning("rate_limit: nie udało się wyczyścić wspólnych liczników", exc_info=True)

    def reset_circuit(self) -> None:
        with self._lock:
            self._down_until = 0.0


@lru_cache(maxsize=1)
def shared_store() -> SharedWindowStore | None:
    """Magazyn dla bieżącej konfiguracji; ``None`` dla dialektu innego niż PostgreSQL (licznik lokalny)."""
    timeout = settings.rate_limit_db_timeout_seconds
    is_postgres = settings.database_url.startswith("postgresql")
    engine = create_engine(
        settings.database_url,
        poolclass=QueuePool,
        pool_size=RATE_LIMIT_POOL_SIZE,
        max_overflow=RATE_LIMIT_POOL_OVERFLOW,
        pool_timeout=timeout,
        isolation_level="AUTOCOMMIT",
        connect_args=(
            {
                "connect_timeout": max(1, math.ceil(timeout)),
                "options": f"-c statement_timeout={int(timeout * 1000)}",
            }
            if is_postgres
            else {}
        ),
    )
    if engine.dialect.name != "postgresql":
        engine.dispose()
        return None
    return SharedWindowStore(engine, settings.rate_limit_db_cooldown_seconds)
