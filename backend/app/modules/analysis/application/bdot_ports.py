"""Wspólne porty i błędy indeksów BDOT10k (drogi, zabudowa) — warstwa aplikacji modułu ``analysis``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from app.modules.analysis.domain.bdot import (
    REASON_DATABASE_ERROR,
    REASON_QUERY_TIMEOUT,
    BdotReleaseRef,
    CoverageCheck,
)


class BdotIndexError(RuntimeError):
    """Kontrolowana niedostępność indeksu (baza, konfiguracja) — wynik sekcji to ``unavailable``."""

    reason_code: str = REASON_DATABASE_ERROR

    def __init__(self, message: str, reason_code: str | None = None) -> None:
        super().__init__(message)
        if reason_code is not None:
            self.reason_code = reason_code


class BdotIndexTimeout(BdotIndexError):
    """Zapytanie przestrzenne przekroczyło limit czasu."""

    reason_code = REASON_QUERY_TIMEOUT


class BdotReleaseLocator(Protocol):
    """Wybór wydania i kontrola pokrycia; wspólne dla wszystkich klas obiektów BDOT10k."""

    def releases_for(self, parcel_wkt: str, radius_m: float) -> tuple[BdotReleaseRef, ...]:
        """Aktywne wydania w promieniu ``radius_m`` od działki; pierwsze zawiera jej punkt reprezentatywny.

        Pusta krotka: punkt reprezentatywny działki nie leży w żadnym wydaniu (ani na styku dwóch).
        """
        ...

    def has_active_releases(self) -> bool:
        """Czy w ogóle istnieje aktywne wydanie (odróżnia „brak importu” od „poza zasięgiem”)."""
        ...

    def coverage(self, releases: Sequence[BdotReleaseRef], parcel_wkt: str, radius_m: float) -> CoverageCheck:
        """Czy działka i jej otoczenie o promieniu ``radius_m`` leżą w całości w sumie zasięgów wydań."""
        ...
