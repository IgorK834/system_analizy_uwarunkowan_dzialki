"""Endpointy: gmina -> obręb -> numer działki (weryfikacja w ULDK) i działka w moim położeniu (#330, AU-304).

Lista gmin i obrębów pochodzi z lokalnego rejestru PRG (bez zapytań zewnętrznych przy pisaniu). Numer działki jest
potwierdzany w ULDK, a przy braku zwracane są istniejące numery z sąsiedztwa. Położenie użytkownika przychodzi w ciele
POST (nie w adresie URL, który trafia do logów dostępu), nie jest logowane ani zapisywane.
"""

from __future__ import annotations

import re

from typing import Any

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse

from app.core.rate_limit import rate_limit
from app.core.settings import settings
from app.modules.location.api.schemas import SourceInfo
from app.modules.location.api.units_schemas import (
    LocateRequest,
    LocateResponse,
    ObrebItem,
    ObrebListResponse,
    ParcelByUnitResponse,
    UnitIndexStatusResponse,
    UnitItem,
    UnitSearchResponse,
)
from app.modules.location.application.units import (
    InvalidParcelNumber,
    ParcelRegistryUnavailable,
    UnknownObreb,
)
from app.modules.location.composition import (
    UnitIndexUnavailable,
    build_parcel_by_unit_service,
    units_source_info,
)
from app.modules.location.domain.units import OBREB_CODE_RE, UNIT_CODE_RE, ObrebRef
from app.schemas.analyze import ErrorResponse

router = APIRouter(prefix="/api/v1/search", tags=["search"])

_units_limit = rate_limit(settings.rate_limit_address_search_per_minute, name="search_units")
_units_read_limit = rate_limit(settings.rate_limit_data_per_minute, name="search_units_read")
# Weryfikacja i geolokalizacja wołają ULDK (do kilkunastu zapytań na wywołanie przy podpowiedziach).
_verify_limit = rate_limit(settings.rate_limit_geocode_per_minute, name="search_parcel_by_unit")
_locate_limit = rate_limit(settings.rate_limit_geocode_per_minute, name="search_parcel_locate")

# Wskazówka dla użytkownika: duży błąd GPS (np. 3 km z lokalizacji po IP) nie wskazuje działki.
LOW_ACCURACY_THRESHOLD_M = 50.0
_DIGITS = re.compile(r"\d+")


def _error(status_code: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(error=code, detail=detail, section="search").model_dump(),
    )


def _obreb_item(obreb: ObrebRef) -> ObrebItem:
    return ObrebItem(code=obreb.code, number=obreb.number, name=obreb.name, label=obreb.label)


_ERRORS: dict[int | str, dict[str, Any]] = {422: {"model": ErrorResponse}, 429: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}


@router.get(
    "/units/status",
    response_model=UnitIndexStatusResponse,
    dependencies=[Depends(_units_read_limit)],
    responses=_ERRORS,
    description="Gotowość lokalnego rejestru gmin i obrębów PRG (import: tools w module location).",
)
async def unit_index_status() -> JSONResponse | UnitIndexStatusResponse:
    try:
        status = await build_parcel_by_unit_service().index_status()
    except UnitIndexUnavailable:
        return _error(503, "INDEX_UNAVAILABLE", "Nie udało się sprawdzić rejestru gmin i obrębów.")
    return UnitIndexStatusResponse(
        ready=status.ready,
        imported_at=status.imported_at,
        source_version=status.source_version,
        counts=status.counts,
        source=units_source_info(),
    )


@router.get(
    "/units",
    response_model=UnitSearchResponse,
    dependencies=[Depends(_units_limit)],
    responses=_ERRORS,
    description="Autouzupełnianie gmin (jednostek ewidencyjnych PRG) z lokalnego rejestru.",
)
async def search_units(
    q: str = Query(min_length=2, max_length=100, description="Początek nazwy gminy."),
    limit: int = Query(10, ge=1, le=20),
) -> JSONResponse | UnitSearchResponse:
    try:
        units = await build_parcel_by_unit_service().search_units(q, limit)
    except UnitIndexUnavailable:
        return _error(503, "INDEX_UNAVAILABLE", "Rejestr gmin i obrębów jest chwilowo niedostępny.")
    return UnitSearchResponse(
        query=q.strip(),
        results=[
            UnitItem(
                code=u.code,
                name=u.name,
                county_name=u.county_name,
                voivodeship_name=u.voivodeship_name,
                label=u.label,
            )
            for u in units
        ],
        total_returned=len(units),
    )


@router.get(
    "/units/{unit_code}/obreby",
    response_model=ObrebListResponse,
    dependencies=[Depends(_units_read_limit)],
    responses={**_ERRORS, 404: {"model": ErrorResponse}},
    description="Obręby ewidencyjne wskazanej jednostki (kod z /units), posortowane po numerze.",
)
async def list_obreby(unit_code: str = Path(max_length=16)) -> JSONResponse | ObrebListResponse:
    if not UNIT_CODE_RE.fullmatch(unit_code):
        return _error(422, "VALIDATION_ERROR", "Kod jednostki musi mieć postać 141801_4.")
    try:
        obreby = await build_parcel_by_unit_service().list_obreby(unit_code)
    except UnitIndexUnavailable:
        return _error(503, "INDEX_UNAVAILABLE", "Rejestr gmin i obrębów jest chwilowo niedostępny.")
    if obreby is None:
        return _error(404, "UNIT_NOT_FOUND", "Nie znaleziono jednostki w rejestrze gmin.")
    return ObrebListResponse(
        unit_code=unit_code, obreby=[_obreb_item(o) for o in obreby], total_returned=len(obreby)
    )


@router.get(
    "/parcels/by-unit",
    response_model=ParcelByUnitResponse,
    dependencies=[Depends(_verify_limit)],
    responses={**_ERRORS, 404: {"model": ErrorResponse}},
    description=(
        "Składa identyfikator TERYT_obręb.numer i potwierdza go w ULDK. Brak działki to 200 ze statusem no_match "
        "i istniejącymi numerami z sąsiedztwa; awaria ULDK to 503 (nigdy „brak działki”)."
    ),
)
async def parcel_by_unit(
    obreb: str = Query(max_length=16, description="Kod obrębu z /units/{kod}/obreby, np. 141801_4.0701."),
    number: str = Query(min_length=1, max_length=20, description="Numer działki, np. 23/8."),
) -> JSONResponse | ParcelByUnitResponse:
    if not OBREB_CODE_RE.fullmatch(obreb):
        return _error(422, "VALIDATION_ERROR", "Kod obrębu musi mieć postać 141801_4.0701.")
    try:
        result = await build_parcel_by_unit_service().verify(obreb, number)
    except InvalidParcelNumber as exc:
        return _error(422, "VALIDATION_ERROR", str(exc))
    except UnknownObreb:
        return _error(404, "OBREB_NOT_FOUND", "Nie znaleziono obrębu w rejestrze gmin i obrębów.")
    except UnitIndexUnavailable:
        return _error(503, "INDEX_UNAVAILABLE", "Rejestr gmin i obrębów jest chwilowo niedostępny.")
    except ParcelRegistryUnavailable:
        return _error(503, "SOURCE_UNAVAILABLE", "Usługa ULDK jest chwilowo niedostępna. Spróbuj ponownie za chwilę.")
    return ParcelByUnitResponse(
        status=result.status,
        parcel_identifier=result.parcel_identifier,
        teryt=result.teryt,
        obreb=_obreb_item(result.obreb) if result.obreb else None,
        suggestions=result.suggestions,
        suggestions_complete=result.suggestions_complete,
        unit_index_checked=result.unit_index_checked,
        source=SourceInfo(**units_source_info("uldk").model_dump()),
    )


@router.post(
    "/parcels/locate",
    response_model=LocateResponse,
    dependencies=[Depends(_locate_limit)],
    responses=_ERRORS,
    description=(
        "Działka w położeniu z przeglądarki (ULDK GetParcelByXY). Współrzędne są w ciele żądania, nie w URL, "
        "nie są logowane ani zapisywane. Wynik wymaga potwierdzenia użytkownika przed analizą."
    ),
)
async def locate_parcel(payload: LocateRequest) -> JSONResponse | LocateResponse:
    try:
        result = await build_parcel_by_unit_service().locate(payload.lat, payload.lon)
    except UnitIndexUnavailable:
        return _error(503, "INDEX_UNAVAILABLE", "Rejestr gmin i obrębów jest chwilowo niedostępny.")
    except ParcelRegistryUnavailable:
        return _error(503, "SOURCE_UNAVAILABLE", "Usługa ULDK jest chwilowo niedostępna. Spróbuj ponownie za chwilę.")
    return LocateResponse(
        status=result.status,
        parcel_identifier=result.parcel_identifier,
        teryt=result.teryt,
        obreb=_obreb_item(result.obreb) if result.obreb else None,
        accuracy_m=payload.accuracy_m,
        low_accuracy=payload.accuracy_m is not None and payload.accuracy_m > LOW_ACCURACY_THRESHOLD_M,
        source=units_source_info("uldk"),
    )
