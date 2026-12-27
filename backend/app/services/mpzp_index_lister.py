"""Lister aktów gminy z Rejestru Urbanistycznego do kolejki indeksu offline (MP-06, przyrost 2, ADR-037).

``mpzp-index index --teryt <6 cyfr>`` pobiera z RU WFS ``app-mpzp`` listę aktów gminy (adapter ``ru_mpzp_acts`` z filtrem po
przestrzeni nazw ``…/<TERYT>-MPZP`` — nie powstał nowy klient), wybiera akty obowiązujące i dla każdego wyznacza adres
dokumentu tą samą funkcją co analiza (``select_document_candidate``), po czym wstawia akty do kolejki indeksowania
(powód ``ru_listing``). Klucz aktu to ``bounded_act_identifier(plan_id, url)`` — ten sam co w analizie, więc wsad i analiza
trafiają w ten sam wiersz.

Akt trafia do kolejki, gdy: obowiązuje (``binding``/``unknown`` na dzień ``as_of``), ma adres dokumentu będący tekstem planu
(nie uchwałą o przystąpieniu) i nie jest już zaindeksowany pod tym samym adresem i tym samym zbiorem aktów zmieniających.
Wynik niesie liczniki powodów pominięcia — odpowiedź RU niepełna albo z błędem NIE jest „gmina bez aktów”.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from typing import Any

from shapely.geometry import Polygon
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.modules.planning.application.ports import RuMunicipalityActsSource
from app.modules.planning.domain.mpzp_acts import ActIntersection, latest_versions, ru_candidates, ru_legal_status
from app.modules.planning.domain.mpzp_index import ActIndexSpec, amendments_fingerprint
from app.modules.planning.infrastructure.mpzp_index_repository import PostgresMpzpIndexRepository
from app.services.mpzp_acts import RuChannelResult, resolve_mpzp_acts
from app.services.mpzp_document_candidate import select_document_candidate
from app.services.mpzp_index import spec_from_analysis
from app.shared.act_identifier import bounded_act_identifier

logger = logging.getLogger(__name__)

LISTING_REASON = "ru_listing"
_IN_FORCE = {"binding", "unknown"}


@dataclass(frozen=True)
class MunicipalityListing:
    """Lista aktów gminy z RU gotowa do kolejki."""

    teryt: str
    specs: tuple[ActIndexSpec, ...] = ()
    stats: dict[str, int] = field(default_factory=dict)
    issues: tuple[str, ...] = ()
    complete: bool = True
    error_code: str | None = None
    error_message: str | None = None

    @property
    def ok(self) -> bool:
        return self.error_code is None and self.complete


@dataclass(frozen=True)
class EnqueueResult:
    queued: int = 0
    already_queued: int = 0
    already_indexed: int = 0


def _fail(teryt: str, code: str, message: str | None, stats: dict[str, int]) -> MunicipalityListing:
    return MunicipalityListing(teryt, stats=stats, complete=False, error_code=code, error_message=message)


def build_listing(teryt: str, source: RuMunicipalityActsSource, as_of: date) -> MunicipalityListing:
    """Lista obowiązujących aktów gminy z adresem dokumentu (blokujące wywołania sieciowe — wołać w wątku)."""
    response = source.fetch_municipality_acts(teryt)
    stats: dict[str, int] = {"found": len(response.acts)}
    if response.error_code is not None:
        return _fail(teryt, response.error_code, response.error_message, stats)
    acts, dropped = latest_versions(response.acts)
    stats["older_versions_dropped"] = len(dropped)
    in_force = []
    for act in acts:
        status, _ = ru_legal_status(act, as_of)
        if status in _IN_FORCE:
            in_force.append(act)
        else:
            stats[f"skipped_{status}"] = stats.get(f"skipped_{status}", 0) + 1
    stats["in_force"] = len(in_force)
    document_paths = [path for act in in_force for _, path in act.document_refs]
    related = source.fetch_related(document_paths, [])
    issues = list(response.issues)
    if related.error_codes or related.unresolved_documents:
        issues.extend(related.error_codes)
        issues.append("MPZP_ACT_DOCUMENT_UNRESOLVED")
    # Lista gminy nie ma działki: zasięg aktu zastępuje przecięcie, żeby rekord przeszedł tę samą ścieżkę wyboru dokumentu co
    # w analizie (``ru_candidates`` pomija akty bez przecięcia). Akt bez użytecznego zasięgu dostaje pusty wielokąt.
    intersections = {
        act.gml_id: ActIntersection(
            area_sqm=round(act.geometry.area, 2) if act.geometry is not None else 0.0,
            pct=100.0 if act.geometry is not None else 0.0,
            geometry=act.geometry if act.geometry is not None else Polygon(),
        )
        for act in in_force
    }
    stats["without_geometry"] = sum(1 for act in in_force if act.geometry is None)
    records = ru_candidates(
        in_force, related.documents, related.drawings, intersections, as_of,
        repository_downloads=settings.ru_repository_download_enabled,
    )
    specs: dict[str, ActIndexSpec] = {}
    for record in records:
        resolution = resolve_mpzp_acts(
            None, RuChannelResult(queried=True, status="available", records=(record,)), as_of=as_of
        )
        candidate = select_document_candidate(resolution, as_of=as_of)
        if not candidate.url or candidate.act is None:
            stats["skipped_no_document_url"] = stats.get("skipped_no_document_url", 0) + 1
            continue
        key = bounded_act_identifier(candidate.plan_id, candidate.url)
        if key in specs:
            stats["duplicates"] = stats.get("duplicates", 0) + 1
            continue
        spec = spec_from_analysis(
            act_key=key, document_url=candidate.url, parcel_identifier="", symbols=(), act=candidate.act
        )
        specs[key] = replace(spec, teryt=teryt)
    stats["listed"] = len(specs)
    return MunicipalityListing(
        teryt,
        specs=tuple(specs.values()),
        stats=stats,
        issues=tuple(dict.fromkeys(issues)),
        complete=response.complete,
    )


async def list_municipality_acts(
    teryt: str, *, source: RuMunicipalityActsSource | None = None, as_of: date | None = None
) -> MunicipalityListing:
    """Lister dla gminy; błąd źródła albo konfiguracji wraca w wyniku (``error_code``), nie wyjątkiem."""
    day = as_of or datetime.now(timezone.utc).date()
    active = source
    if active is None:
        from app.modules.planning.composition import ru_mpzp_acts_source

        candidate = ru_mpzp_acts_source()
        if candidate is None or not isinstance(candidate, RuMunicipalityActsSource):
            return _fail(teryt, "MPZP_RU_SOURCE_UNAVAILABLE", "Kanał RU wyłączony albo niedozwolony w katalogu źródeł.", {})
        active = candidate
    try:
        return await asyncio.to_thread(build_listing, teryt, active, day)
    except Exception as exc:  # noqa: BLE001 - błąd wewnętrzny listera to nie „gmina bez aktów”
        logger.exception("mpzp_index_listing_error")
        return _fail(teryt, "MPZP_INDEX_LISTING_ERROR", type(exc).__name__, {})


def enqueue_listing(
    session: Session, listing: MunicipalityListing, *, now: datetime | None = None
) -> EnqueueResult:
    """Wstawia akty z listy do kolejki indeksowania; zaindeksowane pod tym samym adresem i zmianami aktu — pomija."""
    moment = now or datetime.now(timezone.utc)
    repo = PostgresMpzpIndexRepository(session)
    queued = already_queued = already_indexed = 0
    for spec in listing.specs:
        active = repo.active_version(spec.act_key)
        if (
            active is not None
            and active.document_url == spec.document_url
            and amendments_fingerprint(active.amending_documents) == amendments_fingerprint(spec.amending_documents)
        ):
            already_indexed += 1
            continue
        if repo.enqueue(spec, LISTING_REASON, moment):
            queued += 1
        else:
            already_queued += 1
    return EnqueueResult(queued, already_queued, already_indexed)


def listing_payload(listing: MunicipalityListing, result: EnqueueResult | None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "teryt": listing.teryt,
        "complete": listing.complete,
        "stats": dict(listing.stats),
        "issues": list(listing.issues),
        "acts": [{"act_key": spec.act_key, "document_url": spec.document_url, "title": spec.title} for spec in listing.specs],
    }
    if listing.error_code:
        payload["error"] = {"code": listing.error_code, "message": listing.error_message}
    if result is not None:
        payload["queue"] = {"queued": result.queued, "already_queued": result.already_queued, "already_indexed": result.already_indexed}
    return payload


__all__ = [
    "LISTING_REASON",
    "EnqueueResult",
    "MunicipalityListing",
    "build_listing",
    "enqueue_listing",
    "list_municipality_acts",
    "listing_payload",
]
