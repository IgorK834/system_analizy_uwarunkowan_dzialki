"""Symbole stref z usługi planów miasta w analizie działki (ADR-076): pobranie, ocena i kształt odpowiedzi API."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Final

from shapely.geometry.base import BaseGeometry

from app.modules.planning.application.ports import MunicipalZoneSymbolsSource
from app.modules.planning.composition import municipal_zone_symbols_source
from app.modules.planning.domain.mpzp_act_chain import DOMINANT_ACT_MIN_SHARE_PCT
from app.modules.planning.domain.municipal_zone_symbols import (
    MunicipalSymbolsEvaluation,
    ZoneSymbolsResponse,
    evaluate_zone_symbols,
)
from app.schemas.analyze import MpzpMunicipalSymbol, MpzpMunicipalSymbols, SourceMetadata, WarningMessage
from app.services.dataset_dates import aggregate_dataset_dates, dataset_date
from app.services.mpzp_document_candidate import select_document_candidate
from app.services.mpzp_acts import MpzpActsResolution

logger = logging.getLogger(__name__)

_CODE_PREFIX: Final[str] = "MPZP_MUNICIPAL_SYMBOL_"
_NOT_READ: Final[str] = " Symbol jest tylko informacją — parametrów nie odczytano."
_MESSAGES: Final[dict[str, str]] = {
    "matched": "Plan w usłudze miasta ma ten sam numer uchwały co plan ustalony dla działki.",
    "plan_mismatch": "Plan w usłudze miasta ma inny numer uchwały niż plan ustalony dla działki." + _NOT_READ,
    "plan_id_missing": "Nie można potwierdzić, z którego planu pochodzi symbol (brak numeru uchwały albo symbolu)." + _NOT_READ,
    "act_not_determined": "Dla działki nie ustalono jednego planu (brak aktu albo kilka aktów)." + _NOT_READ,
    "several_plans": "Usługa miasta pokazuje na działce więcej niż jeden plan miejscowy." + _NOT_READ,
    "no_data": "Usługa miasta nie zwróciła wydzieleń dla działki. To nie oznacza braku planu ani braku ograniczeń.",
    "unavailable": (
        "Usługa planów miasta nie odpowiedziała poprawnie — symbolu strefy nie ustalono. To nie oznacza braku planu."
    ),
}
_BOUNDARY_ONLY: Final[str] = " Udziały poniżej 0,5% to styk z granicą wydzielenia i nie są czytane."
_SEVERAL_SYMBOLS: Final[str] = " Działka leży w kilku strefach — żadna nie jest wybierana; udziały podano osobno."


@dataclass(frozen=True)
class MunicipalSymbolsRead:
    resolution: MpzpActsResolution
    section: MpzpMunicipalSymbols
    warning: WarningMessage


async def fetch_municipal_zone_symbols(
    parcel: BaseGeometry, unit_code: str | None, *, source: MunicipalZoneSymbolsSource | None = None
) -> tuple[MunicipalZoneSymbolsSource, ZoneSymbolsResponse] | None:
    """``None`` = gmina bez usługi (żadne żądanie nie wychodzi). Błąd usługi wraca w odpowiedzi."""
    try:
        active = source or municipal_zone_symbols_source(unit_code)
        if active is None:
            return None
        return active, await asyncio.to_thread(active.fetch, parcel)
    except Exception:  # noqa: BLE001 - dodatkowe źródło nigdy nie przerywa analizy
        logger.exception("municipal_zone_symbols_fetch_error")
        return None


def apply_municipal_zone_symbols(
    parcel: BaseGeometry,
    fetched: tuple[MunicipalZoneSymbolsSource, ZoneSymbolsResponse],
    resolution: MpzpActsResolution,
) -> MunicipalSymbolsRead:
    """Ocenia symbole względem aktu działki; przy zgodności i braku symbolu z KIMPZP dodaje je do ``resolution``."""
    source, response = fetched
    candidate = select_document_candidate(resolution)
    act_number = candidate.act.resolution_number if candidate.act else None
    evaluation = evaluate_zone_symbols(
        parcel, response, act_determined=candidate.act is not None, act_number=act_number
    )
    used: tuple[str, ...] = ()
    if evaluation.readable_symbols and not candidate.symbols and candidate.url:
        resolution = replace(resolution, municipal_zone_symbols=evaluation.readable_symbols)
        used = evaluation.readable_symbols
    section = _section(source, response, evaluation, act_number, used, candidate.symbols, candidate.url)
    warning = WarningMessage(
        code=section.reason_code,
        message=section.message,
        severity="info" if evaluation.status == "matched" else "warning",
        source_name="mpzp",
    )
    return MunicipalSymbolsRead(resolution, section, warning)


def _section(
    source: MunicipalZoneSymbolsSource,
    response: ZoneSymbolsResponse,
    evaluation: MunicipalSymbolsEvaluation,
    act_number: str | None,
    used: tuple[str, ...],
    other_symbols: tuple[str, ...],
    document_url: str | None,
) -> MpzpMunicipalSymbols:
    entry = source.entry
    fetched_at = response.fetched_at or datetime.now(timezone.utc)
    message = _MESSAGES[evaluation.status]
    if evaluation.status == "matched":
        if used:
            message += (
                " Parametry odczytano z tekstu uchwały dla symboli: " + ", ".join(used) + " — sprawdź je z rysunkiem planu."
            )
        elif other_symbols:
            message += " Do odczytu użyto symboli z KIMPZP; symbole z usługi miasta są informacją porównawczą."
        elif not document_url:
            message += " Brak adresu tekstu uchwały, więc parametrów nie odczytano."
    if len({item.symbol for item in evaluation.symbols if not item.boundary_contact}) > 1:
        message += _SEVERAL_SYMBOLS
    if evaluation.symbols and evaluation.covered_pct < DOMINANT_ACT_MIN_SHARE_PCT:
        covered = f"{evaluation.covered_pct:.2f}".replace(".", ",")
        message += f" Wydzielenia usługi obejmują {covered}% działki; dla reszty działki symbolu nie ustalono."
    if any(item.boundary_contact for item in evaluation.symbols):
        message += _BOUNDARY_ONLY
    version = (
        f"; wersja planu w usłudze z {evaluation.version_date:%d.%m.%Y}" if evaluation.version_date else ""
    )
    notice = (
        f"{entry.attribution} Pozyskano {fetched_at:%d.%m.%Y}{version}. Informacja została przetworzona (udziały "
        f"obliczono przez przecięcie wydzieleń z działką). {entry.owner} nie ponosi odpowiedzialności za skutki jej "
        "ponownego wykorzystania. Wiążący jest tekst i rysunek uchwały."
    )
    return MpzpMunicipalSymbols(
        status=evaluation.status,
        reason_code=_CODE_PREFIX + evaluation.status.upper(),
        message=message,
        notice=notice,
        act_resolution_number=act_number,
        symbols=[
            MpzpMunicipalSymbol(
                symbol=item.symbol,
                share_pct=item.share_pct,
                resolution_number=item.resolution_number,
                matches_act=item.matches_act,
                boundary_contact=item.boundary_contact,
                used_for_reading=item.symbol in used and item.matches_act,
                legend=item.legend,
            )
            for item in evaluation.symbols
        ],
        source=SourceMetadata(
            **aggregate_dataset_dates([dataset_date(evaluation.version_date, "wersja planu w usłudze miasta")]),
            source_id=entry.source_id,
            source_name=entry.name,
            source_url=source.source_url,
            fetched_at=fetched_at,
            confidence=0.6 if evaluation.status == "matched" else 0.3,
            manual_review_required=True,
        ),
    )
