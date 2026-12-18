"""Kontrola konfiguracji startowej API dla wielu procesów (#339, ADR-041).

* ``ACCESS_TOKEN_SECRET`` / ``ACCESS_TOKEN_SECRETS`` jest obowiązkowy, gdy działa więcej niż jeden proces
  (``WEB_CONCURRENCY`` > 1 albo ``--workers N`` w wierszu poleceń) albo profil to ``APP_ENV=production``.
  Pusty klucz oznacza losowy klucz KAŻDEGO procesu: token podpisany przez jednego workera byłby odrzucony przez
  innego (przypadkowe 403) i przepadałby po restarcie.
* Pula połączeń SQLAlchemy jest wymiarowana liczbą procesów: ``procesy × (pool_size + max_overflow +
  połączenia limitera)`` nie może przekroczyć ``DB_CONNECTION_BUDGET`` (domyślnie 80 przy ``max_connections`` = 100
  PostgreSQL). Nie wliczamy połączeń blokad doradczych (single-flight, sloty OCR): są poza pulą i trzymane tylko
  na czas analizy — budżet ma zapas 20 połączeń.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence
from typing import Final

from app.core.rate_limit_store import RATE_LIMIT_POOL_OVERFLOW, RATE_LIMIT_POOL_SIZE
from app.core.settings import Settings, settings

_WORKERS_ARG: Final = re.compile(r"^(?:--workers|-w)(?:=(\d+))?$")
_DEFAULT_POOL_SIZE: Final[int] = 5
_DEFAULT_MAX_OVERFLOW: Final[int] = 10
_RATE_LIMIT_CONNECTIONS: Final[int] = RATE_LIMIT_POOL_SIZE + RATE_LIMIT_POOL_OVERFLOW


class StartupConfigurationError(RuntimeError):
    """Konfiguracja, z którą aplikacja nie może bezpiecznie wystartować."""


def detected_workers(config: Settings = settings, argv: Sequence[str] | None = None) -> int:
    """Liczba procesów API: większa z ``WEB_CONCURRENCY`` i wartości ``--workers N``/``-w N`` z wiersza poleceń.

    Proces potomny uvicorna/gunicorna dziedziczy wiersz poleceń rodzica (``multiprocessing`` spawn), więc
    ``--workers`` jest widoczny także w workerze.
    """
    args = list(sys.argv if argv is None else argv)
    found = config.web_concurrency
    for index, arg in enumerate(args):
        match = _WORKERS_ARG.match(arg)
        if match is None:
            continue
        raw = match.group(1) or (args[index + 1] if index + 1 < len(args) else "")
        if raw.isdigit():
            found = max(found, int(raw))
    return found


def pool_sizing(config: Settings, workers: int) -> tuple[int, int]:
    """``(pool_size, max_overflow)`` pojedynczego procesu: jawne wartości albo wyliczone z budżetu."""
    available = max(0, config.db_connection_budget // max(1, workers) - _RATE_LIMIT_CONNECTIONS)
    derived_pool = min(_DEFAULT_POOL_SIZE, max(1, available // 3))
    derived_overflow = min(_DEFAULT_MAX_OVERFLOW, max(0, available - derived_pool))
    pool = config.db_pool_size if config.db_pool_size is not None else derived_pool
    overflow = config.db_max_overflow if config.db_max_overflow is not None else derived_overflow
    return pool, overflow


def connection_budget_used(config: Settings, workers: int) -> int:
    pool, overflow = pool_sizing(config, workers)
    return workers * (pool + overflow + _RATE_LIMIT_CONNECTIONS)


def check_startup(config: Settings = settings, argv: Sequence[str] | None = None) -> None:
    """Rzuca ``StartupConfigurationError``, gdy start byłby niebezpieczny; woła ją ``app.main`` przy imporcie."""
    workers = detected_workers(config, argv)
    has_secret = bool(config.access_token_secret.strip() or config.access_token_secrets.strip())
    production = config.app_env.strip().lower() in {"production", "prod"}
    if not has_secret and (workers > 1 or production):
        reason = f"{workers} procesach API" if workers > 1 else "profilu APP_ENV=production"
        raise StartupConfigurationError(
            f"ACCESS_TOKEN_SECRET (albo ACCESS_TOKEN_SECRETS) jest wymagany przy {reason}: pusty klucz to losowy klucz "
            "każdego procesu, więc tokeny dostępu byłyby odrzucane przez innych workerów i znikały po restarcie. "
            "Ustaw stały sekret, np. `openssl rand -hex 32`."
        )
    used = connection_budget_used(config, workers)
    if used > config.db_connection_budget:
        pool, overflow = pool_sizing(config, workers)
        raise StartupConfigurationError(
            f"Pula połączeń ({workers} proc. × ({pool} + {overflow} + {_RATE_LIMIT_CONNECTIONS} limiter) = {used}) "
            f"przekracza DB_CONNECTION_BUDGET={config.db_connection_budget}. Zmniejsz DB_POOL_SIZE/DB_MAX_OVERFLOW "
            "albo liczbę procesów, albo podnieś budżet wraz z max_connections bazy."
        )
