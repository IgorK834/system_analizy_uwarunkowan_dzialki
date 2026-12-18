from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.settings import settings
from app.core.startup_checks import detected_workers, pool_sizing


# Kontenery bazy i backendu mogą restartować się niezależnie, więc sprawdzamy
# połączenie przed użyciem i unikamy pracy na przeterminowanych socketach.
# #339: pula wymiarowana liczbą procesów API (budżet połączeń: ``app/core/startup_checks.py``).
_pool_size, _max_overflow = pool_sizing(settings, detected_workers())
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=_pool_size,
    max_overflow=_max_overflow,
    pool_timeout=settings.db_pool_timeout_seconds,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@lru_cache(maxsize=1)
def advisory_lock_engine() -> Engine:
    """Silnik dla sesyjnych blokad doradczych single-flight (AU-007).

    Blokada trzyma jedno połączenie przez cały czas analizy (14–26 s i więcej), więc połączenia są poza
    pulą żądań (``NullPool``: otwarte na czas blokady, zamykane przy jej zdjęciu) i w trybie
    ``AUTOCOMMIT`` — bez otwartej transakcji. Silnik nie utrzymuje połączeń, gdy nikt nie czeka.
    """
    return create_engine(
        settings.database_url, poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
