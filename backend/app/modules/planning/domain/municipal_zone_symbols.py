"""Symbole stref z otwartych usług planów miejscowych miasta — ocena dla działki (ADR-076).

Czysta logika: udział działki w wydzieleniach usługi i porównanie planu usługi z aktem ustalonym z RU/KIMPZP.
Symbol służy do odczytu parametrów wyłącznie, gdy numer uchwały planu z usługi jest numerem tego aktu. W każdym
innym przypadku jest informacją z zastrzeżeniem. Pusta odpowiedź i błąd usługi nigdy nie znaczą „brak planu”.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Final, Literal

from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.modules.planning.domain.kimpzp_discovery import normalize_resolution_number, resolution_key
from app.modules.planning.domain.mpzp_act_chain import DOMINANT_ACT_MIN_SHARE_PCT
from app.shared.zone_symbol import canonicalize_zone_symbol, validate_zone_symbol

# Udział poniżej progu to styk z granicą (niedokładność rysunków): symbol jest wypisany, ale nieczytany.
BOUNDARY_CONTACT_PCT: Final[float] = 0.5
# Plan usługi inny niż ustalony akt na większej części działki niż ta, którą dopuszcza reguła aktu dominującego,
# oznacza kilka planów: parametrów się nie czyta.
OTHER_PLAN_LIMIT_PCT: Final[float] = 100.0 - DOMINANT_ACT_MIN_SHARE_PCT
_MIN_AREA_SQM: Final[float] = 0.01

MunicipalSymbolStatus = Literal[
    "matched", "plan_mismatch", "plan_id_missing", "act_not_determined", "several_plans", "no_data", "unavailable"
]


@dataclass(frozen=True)
class ServiceZone:
    symbol: str
    plan_key: str | None
    geometry: BaseGeometry  # EPSG:2180
    legend: str | None = None


@dataclass(frozen=True)
class ServicePlan:
    plan_key: str
    resolution_number: str | None
    version_date: date | None = None


@dataclass(frozen=True)
class ZoneSymbolsResponse:
    """Odpowiedź adaptera; ``error_code`` oznacza, że wynik jest niepełny i nie wolno z niego niczego czytać."""

    zones: tuple[ServiceZone, ...] = ()
    plans: tuple[ServicePlan, ...] = ()
    fetched_at: datetime | None = None
    error_code: str | None = None


@dataclass(frozen=True)
class SymbolShare:
    symbol: str
    share_pct: float
    resolution_number: str | None
    matches_act: bool
    boundary_contact: bool
    valid_symbol: bool
    legend: str | None = None


@dataclass(frozen=True)
class MunicipalSymbolsEvaluation:
    status: MunicipalSymbolStatus
    symbols: tuple[SymbolShare, ...] = ()
    # Symbole, dla których wolno czytać parametry z tekstu ustalonego aktu (puste poza ``matched``).
    readable_symbols: tuple[str, ...] = ()
    error_code: str | None = None
    version_date: date | None = None
    # Część działki objęta jakimkolwiek wydzieleniem usługi [%]; reszta nie ma w niej symbolu.
    covered_pct: float = 0.0


def _shares(
    parcel: BaseGeometry, response: ZoneSymbolsResponse, act_number: str | None
) -> tuple[list[SymbolShare], dict[str | None, float], date | None, float]:
    plans: dict[str, set[ServicePlan]] = {}
    for plan in response.plans:
        plans.setdefault(plan.plan_key, set()).add(plan)

    def plan_for(key: str | None) -> ServicePlan | None:
        found = plans.get(key or "", set())
        numbers = {normalize_resolution_number(item.resolution_number) for item in found}
        # Jeden klucz planu z różnymi numerami uchwał nie identyfikuje planu.
        return next(iter(found)) if len(numbers) == 1 else None

    grouped: dict[tuple[str, str | None], list[tuple[BaseGeometry, ServiceZone]]] = {}
    for zone in response.zones:
        part = zone.geometry.intersection(parcel)
        if part.area > _MIN_AREA_SQM:
            grouped.setdefault((zone.symbol, zone.plan_key), []).append((part, zone))

    result: list[SymbolShare] = []
    by_plan: dict[str | None, list[BaseGeometry]] = {}
    version: date | None = None
    for (symbol, key), items in grouped.items():
        area = unary_union([part for part, _ in items])
        share = min(100.0, area.area / parcel.area * 100.0)
        found = plan_for(key)
        number = normalize_resolution_number(found.resolution_number) if found else None
        matches = bool(number and act_number and resolution_key(number) == resolution_key(act_number))
        by_plan.setdefault(resolution_key(number) if number else None, []).append(area)
        if matches and found and found.version_date:
            version = found.version_date
        try:
            validate_zone_symbol(symbol)
            valid = True
        except ValueError:
            valid = False
        result.append(
            SymbolShare(
                symbol=canonicalize_zone_symbol(symbol)[:50] if valid else symbol[:50],
                share_pct=round(share, 2),
                resolution_number=number,
                matches_act=matches,
                boundary_contact=share < BOUNDARY_CONTACT_PCT,
                valid_symbol=valid,
                legend=next((zone.legend for _, zone in items if zone.legend), None),
            )
        )
    plan_shares = {key: unary_union(parts).area / parcel.area * 100.0 for key, parts in by_plan.items()}
    result.sort(key=lambda item: (-item.share_pct, item.symbol))
    everything = [part for items in grouped.values() for part, _ in items]
    covered = min(100.0, unary_union(everything).area / parcel.area * 100.0) if everything else 0.0
    return result, plan_shares, version, round(covered, 2)


def evaluate_zone_symbols(
    parcel: BaseGeometry,
    response: ZoneSymbolsResponse,
    *,
    act_determined: bool,
    act_number: str | None,
) -> MunicipalSymbolsEvaluation:
    """Udziały symboli na działce i decyzja, czy wolno po nich czytać parametry."""
    number = normalize_resolution_number(act_number) if act_determined else None
    symbols, plan_shares, version, covered = _shares(parcel, response, number)
    listed = tuple(symbols)

    def result(status: MunicipalSymbolStatus, readable: tuple[str, ...] = ()) -> MunicipalSymbolsEvaluation:
        return MunicipalSymbolsEvaluation(
            status, listed, readable, error_code=response.error_code, version_date=version, covered_pct=covered
        )

    if response.error_code:
        return result("unavailable")
    if not listed:
        return result("no_data")
    if not act_determined:
        return result("act_not_determined")
    significant = [item for item in listed if not item.boundary_contact]
    if number is None or not significant or any(item.resolution_number is None for item in significant):
        return result("plan_id_missing")
    own = resolution_key(number)
    if not any(item.matches_act for item in significant):
        return result("plan_mismatch")
    if any(share > OTHER_PLAN_LIMIT_PCT for key, share in plan_shares.items() if key != own):
        return result("several_plans")
    readable = tuple(dict.fromkeys(item.symbol for item in significant if item.matches_act and item.valid_symbol))
    return result("matched", readable) if readable else result("plan_id_missing")
