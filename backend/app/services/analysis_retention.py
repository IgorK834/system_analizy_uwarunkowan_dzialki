"""Retencja analiz widziana od strony API (#342, ADR-042).

* ``touch_analysis`` — tani znacznik ostatniego odczytu (``analyses.last_accessed_at``): jedno ``UPDATE`` co najwyżej
  raz na dobę na analizę, na osobnym, krótkim połączeniu, więc nie blokuje żądania ani nie kończy się 500.
* ``not_found_error`` — błąd „brak analizy” dla endpointów raportu, załącznika, pakietu, eksportu, linków i wznowienia:
  jeśli analizę usunęło czyszczenie retencji (jest wiersz w ``analysis_tombstones``), odpowiedź to 404 z kodem
  ``ANALYSIS_EXPIRED`` i jawnym komunikatem o wygaśnięciu; w pozostałych przypadkach zwykłe 404.

Samo czyszczenie (``python -m app.maintenance purge``) jest w ``app/maintenance``.
"""

from __future__ import annotations

import logging
from typing import Final

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

NOT_FOUND_DETAIL: Final[str] = "Analiza o podanym identyfikatorze nie istnieje."
EXPIRED_DETAIL: Final[str] = (
    "Analiza wygasła: zgodnie z polityką retencji jej dane zostały usunięte po długim okresie nieużywania. "
    "Uruchom analizę ponownie."
)

_TOUCH_SQL: Final = text(
    "UPDATE analyses SET last_accessed_at = now() WHERE id = :id "
    "AND (last_accessed_at IS NULL OR last_accessed_at < now() - interval '1 day')"
)
_TOMBSTONE_SQL: Final = text("SELECT 1 FROM analysis_tombstones WHERE analysis_id = :id")


class AnalysisExpiredError(Exception):
    """Analiza została usunięta przez czyszczenie retencji (HTTP 404, kod ``ANALYSIS_EXPIRED``)."""

    def __init__(self, message: str = EXPIRED_DETAIL) -> None:
        super().__init__(message)


def touch_analysis(db: Session, analysis_id: int) -> None:
    """Zaznacza odczyt analizy; każdy błąd jest tylko logowany (znacznik nie jest wart awarii żądania)."""
    try:
        bind = db.get_bind()
        if not isinstance(bind, Engine):
            return
        with bind.begin() as connection:
            connection.execute(_TOUCH_SQL, {"id": analysis_id})
    except Exception:  # noqa: BLE001 - znacznik pomocniczy, nigdy nie psuje odpowiedzi
        logger.warning("analysis_touch_failed analysis_id=%s", analysis_id, exc_info=True)


def is_expired(db: Session, analysis_id: int) -> bool:
    """Czy analizę usunięto w ramach retencji; brak tabeli albo błąd bazy = ``False`` (zwykłe 404)."""
    try:
        bind = db.get_bind()
        if not isinstance(bind, Engine):
            return False
        with bind.connect() as connection:
            return connection.execute(_TOMBSTONE_SQL, {"id": analysis_id}).first() is not None
    except Exception:  # noqa: BLE001 - błąd bazy, brak tabeli albo sesja bez silnika: zwykłe 404, nigdy 500
        logger.warning("analysis_tombstone_lookup_failed analysis_id=%s", analysis_id, exc_info=True)
        return False


def not_found_error(db: Session, analysis_id: int) -> Exception:
    """Wyjątek dla nieistniejącej analizy: ``AnalysisExpiredError`` po retencji, inaczej zwykłe 404."""
    if is_expired(db, analysis_id):
        return AnalysisExpiredError()
    return HTTPException(status_code=404, detail=NOT_FOUND_DETAIL)
