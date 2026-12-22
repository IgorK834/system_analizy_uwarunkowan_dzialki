"""Obserwowanie działek (#347, ADR-068): ``/watches``.

Obserwację zakłada ktoś, kto ma token analizy (``X-Analysis-Token``) — to dowód dostępu do zapisanego wyniku. Odpowiedź niesie
token obserwacji (JEDEN raz), którym czyta się dziennik zmian (``X-Watch-Token``), zmienia ustawienia, zleca sprawdzenie i usuwa
obserwację. Powiadomienia to lista zmian w aplikacji (bez poczty i webhooków). Odpowiedź ``403`` jest jednakowa dla błędnego tokenu
i nieistniejącej obserwacji.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Header, Path, Query, Response

from app.core.access_control import ANALYSIS_TOKEN_HEADER, ensure_analysis_access
from app.core.rate_limit import rate_limit
from app.core.settings import settings
from app.modules.watch.application.service import DiffRecord, WatchRecord, WatchService
from app.modules.watch.composition import watch_service
from app.schemas.analyze import ErrorResponse
from app.schemas.watch import (
    CheckAccepted,
    ChangeItem,
    MarkSeenRequest,
    MarkSeenResponse,
    UnverifiedSection,
    WatchChangeEntry,
    WatchChangeList,
    WatchCreated,
    WatchCreateRequest,
    WatchInfo,
    WatchUpdateRequest,
)

WATCH_TOKEN_HEADER = "X-Watch-Token"

_limit = rate_limit(settings.rate_limit_data_per_minute, name="watches")

router = APIRouter(
    prefix="/watches",
    tags=["watches"],
    dependencies=[Depends(_limit)],
    responses={
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)

Service = Annotated[WatchService, Depends(watch_service)]
WatchId = Annotated[str, Path(min_length=32, max_length=36, pattern=r"^[0-9a-fA-F-]+$", description="Identyfikator obserwacji (UUID).")]
TokenHeader = Annotated[
    str | None,
    Header(alias=WATCH_TOKEN_HEADER, description="Token obserwacji z odpowiedzi na jej założenie (nie trafia do adresu ani do logów)."),
]
AnalysisTokenHeader = Annotated[
    str | None, Header(alias=ANALYSIS_TOKEN_HEADER, description="Token dostępu do analizy z pola ``access_token`` jej odpowiedzi.")
]


def _info(record: WatchRecord, sections: tuple[str, ...]) -> dict[str, object]:
    detail = record.last_detail or {}
    return {
        "watch_id": record.id,
        "parcel_identifier": record.parcel_identifier,
        "label": record.label,
        "status": record.status,
        "paused_reason": record.paused_reason,
        "interval_days": record.interval_days,
        "created_at": record.created_at,
        "expires_at": record.expires_at,
        "next_check_at": record.next_check_at,
        "last_check_at": record.last_check_at,
        "last_outcome": record.last_outcome,
        "last_summary": detail.get("summary"),
        "last_unverified": [UnverifiedSection(**item) for item in detail.get("unverified", [])],
        "last_error_code": detail.get("error_code"),
        "check_pending": record.pending_trigger is not None,
        "unseen_changes": record.unseen_count,
        "consecutive_failures": record.consecutive_failures,
        "sections": list(sections),
    }


def _entry(diff: DiffRecord) -> WatchChangeEntry:
    return WatchChangeEntry(
        id=diff.id,
        created_at=diff.created_at,
        trigger=diff.trigger,  # type: ignore[arg-type]
        outcome=diff.outcome,  # type: ignore[arg-type]
        summary=diff.summary,
        change_count=diff.change_count,
        changes=[ChangeItem(**item) for item in diff.changes],
        unverified=[UnverifiedSection(**item) for item in diff.unverified],
        established_sections=list(diff.established),
        previous_analysis_id=diff.previous_analysis_id,
        new_analysis_id=diff.new_analysis_id,
        error_code=diff.error_code,
        seen=diff.seen_at is not None or diff.change_count == 0,
    )


def _authorized(service: WatchService, watch_id: str, token: str | None) -> WatchRecord:
    return service.authorize(watch_id.lower(), token)


@router.post(
    "",
    status_code=201,
    response_model=WatchCreated,
    description=(
        "Zakłada obserwację pojedynczej działki na podstawie zapisanej analizy (baseline). Wymaga ``X-Analysis-Token``. Odpowiedź niesie "
        "``watch_token`` JEDEN raz. Teren złożony (kilka działek, wielokąt) i analiza wstrzymana (oczekująca na symbol strefy) nie są "
        "obsługiwane."
    ),
)
async def create_watch(
    body: Annotated[WatchCreateRequest, Body()],
    service: Service,
    x_analysis_token: AnalysisTokenHeader = None,
) -> WatchCreated:
    # Kontrola dostępu poprzedza odczyt bazy: 403 jest jednakowe dla analizy istniejącej i nieistniejącej.
    ensure_analysis_access(body.analysis_id, x_analysis_token)
    created = await asyncio.to_thread(
        lambda: service.create(body.analysis_id, interval_days=body.interval_days, label=body.label)
    )
    return WatchCreated(**_info(created.record, service.config.sections), watch_token=created.token)  # type: ignore[arg-type]


@router.get("/{watch_id}", response_model=WatchInfo, description="Stan obserwacji: ostatnie sprawdzenie, następne, niesprawdzone sekcje.")
async def get_watch(watch_id: WatchId, service: Service, x_watch_token: TokenHeader = None) -> WatchInfo:
    record = await asyncio.to_thread(_authorized, service, watch_id, x_watch_token)
    return WatchInfo(**_info(record, service.config.sections))  # type: ignore[arg-type]


@router.patch("/{watch_id}", response_model=WatchInfo, description="Zmiana interwału, nazwy albo wstrzymanie/wznowienie obserwacji.")
async def update_watch(
    watch_id: WatchId, body: WatchUpdateRequest, service: Service, x_watch_token: TokenHeader = None
) -> WatchInfo:
    record = await asyncio.to_thread(_authorized, service, watch_id, x_watch_token)
    updated = await asyncio.to_thread(
        lambda: service.update(
            record,
            interval_days=body.interval_days,
            label=body.label,
            set_label="label" in body.model_fields_set,
            paused=body.paused,
        )
    )
    return WatchInfo(**_info(updated, service.config.sections))  # type: ignore[arg-type]


@router.delete("/{watch_id}", status_code=204, description="Usuwa obserwację razem z dziennikiem zmian.")
async def delete_watch(watch_id: WatchId, service: Service, x_watch_token: TokenHeader = None) -> Response:
    record = await asyncio.to_thread(_authorized, service, watch_id, x_watch_token)
    await asyncio.to_thread(service.delete, record)
    return Response(status_code=204)


@router.get(
    "/{watch_id}/changes",
    response_model=WatchChangeList,
    description=(
        "Dziennik sprawdzeń od najnowszego. ``changes_only=true`` zostawia tylko zapisy ze zmianami; ``unseen_only=true`` — tylko nieprzeczytane "
        "zmiany. Zapis ``unverified`` oznacza, że część sekcji nie została sprawdzona (źródło niedostępne) — to nie jest zmiana ani brak ograniczeń."
    ),
)
async def list_changes(
    watch_id: WatchId,
    service: Service,
    x_watch_token: TokenHeader = None,
    changes_only: bool = Query(False),
    unseen_only: bool = Query(False),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> WatchChangeList:
    record = await asyncio.to_thread(_authorized, service, watch_id, x_watch_token)
    items, total = await asyncio.to_thread(
        lambda: service.changes(record, unseen_only=unseen_only, with_changes_only=changes_only, limit=limit, offset=offset)
    )
    return WatchChangeList(items=[_entry(item) for item in items], total=total, limit=limit, offset=offset)


@router.post("/{watch_id}/changes/seen", response_model=MarkSeenResponse, description="Oznacza zmiany jako przeczytane.")
async def mark_seen(
    watch_id: WatchId, service: Service, body: MarkSeenRequest | None = None, x_watch_token: TokenHeader = None
) -> MarkSeenResponse:
    record = await asyncio.to_thread(_authorized, service, watch_id, x_watch_token)
    marked = await asyncio.to_thread(service.mark_seen, record, body.up_to_id if body else None)
    return MarkSeenResponse(marked=marked)


@router.post(
    "/{watch_id}/check",
    status_code=202,
    response_model=CheckAccepted,
    description=(
        "Zleca ponowną analizę teraz (nie częściej niż co ``WATCH_MANUAL_MIN_SECONDS``; 429 z ``Retry-After``). Wynik pojawia się w dzienniku "
        "po zakończeniu analizy (``check_pending`` w stanie obserwacji)."
    ),
)
async def request_check(watch_id: WatchId, service: Service, x_watch_token: TokenHeader = None) -> CheckAccepted:
    record = await asyncio.to_thread(_authorized, service, watch_id, x_watch_token)
    outcome = await asyncio.to_thread(service.request_check, record)
    return CheckAccepted(status="already_pending" if outcome.already_pending else "queued")
