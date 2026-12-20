"""Przypadki użycia: gmina -> obręb -> numer działki z weryfikacją w ULDK oraz „działka w moim położeniu” (#330).

Statusy są rozłączne: ``available`` (ULDK potwierdził działkę), ``no_match`` (ULDK potwierdził brak), ``no_coverage``
(punkt poza Polską). Niedostępność źródła nigdy nie jest „brakiem działki”: ``ParcelRegistryUnavailable`` kończy się
błędem 503 po stronie API. Współrzędne użytkownika żyją tylko w argumentach wywołania — nie są logowane ani zapisywane.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Literal, Protocol

from app.modules.location.domain.units import (
    MAX_SUGGESTION_CANDIDATES,
    OBREB_PREFIX_RE,
    ObrebRef,
    ParcelRef,
    UnitRef,
    compose_parcel_identifier,
    neighbour_numbers,
    normalize_parcel_number,
)

# Obwiednia Polski (WGS84) z zapasem: poza nią zapytanie do ULDK nie ma sensu.
POLAND_LAT_RANGE = (48.9, 55.0)
POLAND_LON_RANGE = (14.0, 24.3)
SUGGESTION_CONCURRENCY = 4


class ParcelRegistryUnavailable(Exception):
    """Rejestr działek (ULDK) jest niedostępny lub zwrócił nieczytelną odpowiedź."""


class InvalidParcelNumber(ValueError):
    """Numer działki nie ma poprawnego formatu."""


class UnknownObreb(LookupError):
    """Kod obrębu nie występuje w lokalnym rejestrze jednostek PRG."""


class ParcelRegistry(Protocol):
    async def get_by_id(self, parcel_identifier: str) -> ParcelRef | None:
        """Zwraca działkę, ``None`` gdy ULDK potwierdza brak; ``ParcelRegistryUnavailable`` przy awarii."""

    async def get_at_point(self, lon: float, lat: float) -> ParcelRef | None:
        """Jak ``get_by_id``, dla punktu WGS84."""


@dataclass(frozen=True)
class UnitIndexStatus:
    ready: bool
    imported_at: str | None = None
    source_version: str | None = None
    counts: dict[str, int] = field(default_factory=dict)


class UnitDirectory(Protocol):
    async def search_units(self, query: str, limit: int) -> list[UnitRef]: ...

    async def list_obreby(self, unit_code: str) -> list[ObrebRef] | None:
        """``None`` gdy jednostki nie ma w indeksie (≠ pusta lista obrębów)."""

    async def find_obreb(self, obreb_code: str) -> ObrebRef | None: ...

    async def status(self) -> UnitIndexStatus: ...


@dataclass(frozen=True)
class ParcelByUnitResult:
    status: Literal["available", "no_match"]
    parcel_identifier: str
    teryt: str | None
    obreb: ObrebRef | None
    suggestions: list[str]
    suggestions_complete: bool
    unit_index_checked: bool


@dataclass(frozen=True)
class LocateResult:
    status: Literal["available", "no_match", "no_coverage"]
    parcel_identifier: str | None = None
    teryt: str | None = None
    obreb: ObrebRef | None = None


class ParcelByUnitService:
    def __init__(self, directory: UnitDirectory, registry: ParcelRegistry) -> None:
        self._directory = directory
        self._registry = registry

    async def search_units(self, query: str, limit: int) -> list[UnitRef]:
        return await self._directory.search_units(query, limit)

    async def list_obreby(self, unit_code: str) -> list[ObrebRef] | None:
        return await self._directory.list_obreby(unit_code)

    async def index_status(self) -> UnitIndexStatus:
        return await self._directory.status()

    async def verify(self, obreb_code: str, number: str) -> ParcelByUnitResult:
        """Składa ``TERYT_obręb.numer`` i potwierdza go w ULDK; przy braku podaje istniejące numery z sąsiedztwa."""
        canonical = normalize_parcel_number(number)
        if canonical is None:
            raise InvalidParcelNumber("Numer działki musi mieć postać np. 23 lub 23/8.")
        index_ready = (await self._directory.status()).ready
        obreb = await self._directory.find_obreb(obreb_code)
        if index_ready and obreb is None:
            raise UnknownObreb(obreb_code)
        identifier = compose_parcel_identifier(obreb_code, canonical)
        found = await self._registry.get_by_id(identifier)
        if found is not None:
            return ParcelByUnitResult(
                "available", found.parcel_identifier, found.teryt, obreb, [], True, index_ready
            )
        suggestions, complete = await self._existing_neighbours(obreb_code, canonical)
        return ParcelByUnitResult("no_match", identifier, None, obreb, suggestions, complete, index_ready)

    async def _existing_neighbours(self, obreb_code: str, number: str) -> tuple[list[str], bool]:
        semaphore = asyncio.Semaphore(SUGGESTION_CONCURRENCY)
        candidates = neighbour_numbers(number, MAX_SUGGESTION_CANDIDATES)

        async def check(candidate: str) -> tuple[str, bool | None]:
            async with semaphore:
                try:
                    found = await self._registry.get_by_id(compose_parcel_identifier(obreb_code, candidate))
                except ParcelRegistryUnavailable:
                    return candidate, None
                return candidate, found is not None

        outcomes = await asyncio.gather(*(check(candidate) for candidate in candidates))
        existing = [candidate for candidate, ok in outcomes if ok]
        complete = all(ok is not None for _, ok in outcomes)
        return existing[:5], complete

    async def locate(self, lat: float, lon: float) -> LocateResult:
        if not (
            POLAND_LAT_RANGE[0] <= lat <= POLAND_LAT_RANGE[1] and POLAND_LON_RANGE[0] <= lon <= POLAND_LON_RANGE[1]
        ):
            return LocateResult("no_coverage")
        found = await self._registry.get_at_point(lon, lat)
        if found is None:
            return LocateResult("no_match")
        obreb = None
        match = OBREB_PREFIX_RE.match(found.parcel_identifier)
        if match:
            obreb = await self._directory.find_obreb(match.group(1))
        return LocateResult("available", found.parcel_identifier, found.teryt, obreb)
