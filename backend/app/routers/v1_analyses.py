"""Publiczne API analiz ``/api/v1`` (#348, ADR-066): zlecenia pojedyncze, analiza wsadowa z CSV/JSON i zużycie klucza.

Wszystkie endpointy wymagają klucza API (``Authorization: Bearer dzk_…`` albo ``X-API-Key``) z odpowiednim zakresem i liczą
się do limitu żądań klucza. Analiza idzie przez tę samą kolejkę i workera co ``POST /analyze`` (ADR-045); klucz widzi tylko
własne zlecenia i partie (cudze i nieistniejące dają to samo 404). Odpowiedzi mają ``Cache-Control: private, no-store``.
"""

from __future__ import annotations

import asyncio
import io
import uuid
from collections.abc import Iterator
from typing import IO, Annotated

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.core.request_id import get_request_id
from app.core.response_headers import SENSITIVE_RESPONSE_HEADERS
from app.core.settings import settings
from app.db.session import get_db
from app.models.analysis import Analysis
from app.modules.analysis.application.batch import (
    BatchInputError,
    BatchItemInput,
    BatchNotFinishedError,
    BatchService,
    BatchTooLargeError,
    BatchView,
    parse_csv,
)
from app.modules.analysis.batch_composition import batch_service
from app.modules.analysis.infrastructure.job_store import SqlAnalysisJobStore
from app.modules.identity.domain.api_key import (
    SCOPE_ANALYSES_READ,
    SCOPE_ANALYSES_WRITE,
    SCOPE_BATCHES_READ,
    SCOPE_BATCHES_WRITE,
    ApiPrincipal,
)
from app.routers.api_auth import api_v1_ip_limit, require_api_scope, require_api_scope_any, submission_limits
from app.schemas.analysis_job import AnalysisJobStatus
from app.schemas.analyze import AnalyzeInputRequest, ErrorResponse
from app.schemas.public_api import (
    BatchItemResponse,
    BatchLinks,
    BatchRequest,
    BatchResponse,
    ItemErrorModel,
    PublicAnalysisAccepted,
    UsageResponse,
)
from app.services.analysis_jobs import build_job_status, get_job_store
from app.services.analysis_retention import not_found_error, touch_analysis
from app.services.batch_export import build_results_zip, build_summary_csv
from app.services.persistence import build_analyze_response_from_analysis
from app.services.report import AnalysisReportNotFoundError, AnalysisReportRenderError, generate_analysis_report_pdf

router = APIRouter(
    prefix="/api/v1",
    tags=["public-api"],
    dependencies=[Depends(api_v1_ip_limit)],
    responses={
        401: {"model": ErrorResponse, "description": "Brak, błędny, wygasły albo odwołany klucz API."},
        403: {"model": ErrorResponse, "description": "Klucz nie ma wymaganego zakresu."},
        429: {"model": ErrorResponse, "description": "Limit żądań, dobowy budżet analiz albo limit aktywnych zadań klucza."},
    },
)

Service = Annotated[BatchService, Depends(batch_service)]
IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        description=(
            "Opcjonalny klucz idempotencji (1–128 znaków ``A-Za-z0-9._:~-``). Powtórzenie z tą samą treścią zwraca to samo "
            "zlecenie/partię (nagłówek ``Idempotent-Replayed: true``), z inną treścią daje 409."
        ),
    ),
]
JobId = Annotated[str, Path(min_length=32, max_length=36, pattern=r"^[0-9a-fA-F-]+$", description="Identyfikator zlecenia (UUID).")]
BatchId = Annotated[str, Path(min_length=32, max_length=36, pattern=r"^[0-9a-fA-F-]+$", description="Identyfikator partii (UUID).")]

_NO_STORE = SENSITIVE_RESPONSE_HEADERS
_JOB_NOT_FOUND = "Zlecenie analizy nie istnieje albo zostało usunięte."
_BATCH_NOT_FOUND = "Partia nie istnieje albo została usunięta."
_BATCH_HEADERS = {"Referrer-Policy": "no-referrer", "Cache-Control": "private, no-store"}


def _canonical(value: str, not_found: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise HTTPException(status_code=404, detail=not_found) from None


async def _owned_job(service: BatchService, principal: ApiPrincipal, job_id: str) -> str:
    canonical = _canonical(job_id, _JOB_NOT_FOUND)
    if not await asyncio.to_thread(service.owns_job, principal.id, canonical):
        raise HTTPException(status_code=404, detail=_JOB_NOT_FOUND)
    return canonical


def _etag(version: int) -> str:
    return f'W/"{version}"'


# --- pojedyncze analizy ---------------------------------------------------------------------------------------------------


@router.post(
    "/analyses",
    status_code=202,
    response_model=PublicAnalysisAccepted,
    responses={
        200: {"model": PublicAnalysisAccepted, "description": "Powtórzenie z tym samym ``Idempotency-Key`` — istniejące zlecenie."},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    description=(
        "Zleca analizę (te same metody wejścia co ``POST /analyze``: ``map``, ``address``, ``parcel_id``, ``parcels``, ``polygon``) "
        "w kolejce workera; wynik odbierasz przez ``GET /api/v1/analyses/{job_id}``. Wymaga zakresu ``analyses:write``. Zlecenie "
        "liczy się do dobowego budżetu i limitu aktywnych zadań klucza (429 ``QUOTA_EXCEEDED`` / ``CONCURRENCY_LIMIT``). "
        "Przykład: ``curl -X POST $API/api/v1/analyses -H 'Authorization: Bearer $KEY' -H 'Idempotency-Key: abc-1' "
        "-H 'Content-Type: application/json' -d '{\"method\":\"parcel_id\",\"parcel_identifier\":\"141801_4.0701.23/8\"}'``."
    ),
)
async def create_analysis(
    request: Annotated[AnalyzeInputRequest, Body(discriminator="method", title="AnalyzeRequest")],
    response: Response,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_ANALYSES_WRITE))],
    service: Service,
    idempotency_key: IdempotencyKey = None,
    store: SqlAnalysisJobStore = Depends(get_job_store),
) -> JSONResponse:
    if not settings.analysis_async_enabled:
        raise HTTPException(status_code=503, detail="Publiczne API wymaga kolejki zadań (ANALYSIS_ASYNC_ENABLED=true).")
    submission = await asyncio.to_thread(
        lambda: service.submit_single(
            principal.id,
            submission_limits(principal),
            request.model_dump(mode="json"),
            idempotency_key=idempotency_key,
            request_id=get_request_id(),
        )
    )
    record = await asyncio.to_thread(store.get, submission.job_id)
    status_url = f"/api/v1/analyses/{submission.job_id}"
    body = PublicAnalysisAccepted(
        job_id=submission.job_id,
        status=record.status if record is not None else "queued",  # type: ignore[arg-type]
        status_url=status_url,
        created_at=submission.created_at,
        idempotent_replay=submission.idempotent_replay,
    )
    headers = {"Location": status_url, "Retry-After": "1", **_NO_STORE}
    if submission.idempotent_replay:
        headers["Idempotent-Replayed"] = "true"
    return JSONResponse(body.model_dump(mode="json"), status_code=200 if submission.idempotent_replay else 202, headers=headers)


@router.get(
    "/analyses/{job_id}",
    response_model=AnalysisJobStatus,
    responses={304: {"description": "Stan bez zmian od wersji z ``If-None-Match``."}, 404: {"model": ErrorResponse}},
    description=(
        "Stan zlecenia: ``status``, ``sections`` (postęp), ``partial_results`` i po sukcesie pełny ``result`` (``AnalyzeResponse`` "
        "z ``access_token`` do raportu PDF/pakietu audytowego), po porażce ``error`` z kodem jak w odpowiedzi synchronicznej. "
        "Wymaga zakresu ``analyses:read``; cudze i nieistniejące zlecenia to to samo 404. ``ETag``/``If-None-Match`` jak przy pollingu "
        "``/analyze/jobs``. Zlecenia są przechowywane ``RETENTION_ANALYSIS_JOB_HOURS`` (domyślnie 24 h) po zakończeniu."
    ),
)
async def get_analysis(
    job_id: JobId,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_ANALYSES_READ))],
    service: Service,
    if_none_match: Annotated[str | None, Header()] = None,
    store: SqlAnalysisJobStore = Depends(get_job_store),
    db: Session = Depends(get_db),
) -> Response:
    canonical = await _owned_job(service, principal, job_id)
    record = await asyncio.to_thread(store.get, canonical)
    if record is None:
        raise HTTPException(status_code=404, detail=_JOB_NOT_FOUND)
    headers = {"ETag": _etag(record.version), **_NO_STORE}
    if if_none_match is not None and if_none_match.strip() == _etag(record.version):
        return Response(status_code=304, headers=headers)
    body = await asyncio.to_thread(build_job_status, record, db)
    return JSONResponse(body.model_dump(mode="json"), headers=headers)


@router.delete(
    "/analyses/{job_id}",
    response_model=AnalysisJobStatus,
    responses={404: {"model": ErrorResponse}},
    description="Anuluje zlecenie (jak ``DELETE /analyze/jobs/{id}``; idempotentne). Wymaga zakresu ``analyses:write``.",
)
async def cancel_analysis(
    job_id: JobId,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_ANALYSES_WRITE))],
    service: Service,
    store: SqlAnalysisJobStore = Depends(get_job_store),
    db: Session = Depends(get_db),
) -> Response:
    canonical = await _owned_job(service, principal, job_id)
    record = await asyncio.to_thread(store.request_cancel, canonical)
    if record is None:
        raise HTTPException(status_code=404, detail=_JOB_NOT_FOUND)
    body = await asyncio.to_thread(build_job_status, record, db)
    return JSONResponse(body.model_dump(mode="json"), headers={"ETag": _etag(record.version), **_NO_STORE})


@router.get(
    "/analyses/{job_id}/report.pdf",
    responses={200: {"content": {"application/pdf": {}}}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    response_class=StreamingResponse,
    description=(
        "Raport PDF ukończonego zlecenia (ten sam, który daje ``GET /report/{analysis_id}``), bez osobnego tokenu analizy. "
        "409 ``ANALYSIS_NOT_READY``, gdy zlecenie jeszcze trwa albo zakończyło się błędem. Wymaga zakresu ``analyses:read``."
    ),
)
async def get_analysis_report(
    job_id: JobId,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_ANALYSES_READ))],
    service: Service,
    store: SqlAnalysisJobStore = Depends(get_job_store),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    canonical = await _owned_job(service, principal, job_id)
    record = await asyncio.to_thread(store.get, canonical)
    if record is None:
        raise HTTPException(status_code=404, detail=_JOB_NOT_FOUND)
    if record.status != "succeeded" or record.analysis_id is None:
        raise HTTPException(status_code=409, detail="Raport jest dostępny po ukończeniu zlecenia (status succeeded).")
    analysis_id = record.analysis_id
    try:
        pdf = await asyncio.to_thread(generate_analysis_report_pdf, analysis_id, db)
    except AnalysisReportNotFoundError as exc:
        raise not_found_error(db, analysis_id) from exc
    except AnalysisReportRenderError as exc:
        raise HTTPException(status_code=500, detail="Nie udało się wygenerować raportu PDF.") from exc
    await asyncio.to_thread(touch_analysis, db, analysis_id)
    return StreamingResponse(
        io.BytesIO(pdf),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="raport_analizy_{analysis_id}.pdf"', **_NO_STORE},
    )


# --- zużycie klucza -------------------------------------------------------------------------------------------------------


@router.get(
    "/usage",
    response_model=UsageResponse,
    description="Limity i bieżące zużycie klucza: analizy w ostatnich 24 h względem budżetu oraz aktywne zadania. Nie wymaga zakresu.",
)
async def get_usage(
    principal: Annotated[ApiPrincipal, Depends(require_api_scope_any())],
    service: Service,
) -> JSONResponse:
    usage = await asyncio.to_thread(service.usage, principal.id, submission_limits(principal))
    body = UsageResponse(
        key_id=principal.key_id,
        name=principal.name,
        scopes=sorted(principal.scopes),
        rate_limit_per_minute=principal.limits.rate_limit_per_minute,
        daily_quota=usage.daily_quota,
        used_last_24h=usage.used_last_24h,
        max_active_jobs=usage.max_active_jobs,
        active_jobs=usage.active_jobs,
        max_batch_items=min(principal.limits.max_batch_items, settings.api_batch_max_items),
    )
    return JSONResponse(body.model_dump(mode="json"), headers=_NO_STORE)


# --- analiza wsadowa --------------------------------------------------------------------------------------------------------


def _batch_body(view: BatchView) -> BatchResponse:
    base = f"/api/v1/batches/{view.id}"
    return BatchResponse(
        batch_id=view.id,
        label=view.label,
        status=view.status,  # type: ignore[arg-type]
        finished=view.finished,
        created_at=view.created_at,
        item_count=len(view.items),
        counts=view.counts,
        items=[
            BatchItemResponse(
                index=item.index,
                ref=item.ref,
                parcel_identifier=item.parcel_identifier,
                status=item.status,  # type: ignore[arg-type]
                job_id=item.job_id,
                analysis_id=item.analysis_id,
                error=ItemErrorModel(code=item.error.code, detail=item.error.detail, http_status=item.error.http_status)
                if item.error
                else None,
            )
            for item in view.items
        ],
        idempotent_replay=view.idempotent_replay,
        links=BatchLinks(status=base, summary_csv=f"{base}/summary.csv", results_zip=f"{base}/results.zip"),
    )


def _batch_response(view: BatchView, status_code: int = 200) -> JSONResponse:
    headers = dict(_BATCH_HEADERS)
    if view.idempotent_replay:
        headers["Idempotent-Replayed"] = "true"
    if status_code == 202:
        headers["Location"] = f"/api/v1/batches/{view.id}"
        headers["Retry-After"] = "5"
    return JSONResponse(_batch_body(view).model_dump(mode="json"), status_code=status_code, headers=headers)


async def _submit_batch(
    service: BatchService,
    principal: ApiPrincipal,
    inputs: list[BatchItemInput],
    label: str | None,
    idempotency_key: str | None,
) -> JSONResponse:
    if not settings.analysis_async_enabled:
        raise HTTPException(status_code=503, detail="Analiza wsadowa wymaga kolejki zadań (ANALYSIS_ASYNC_ENABLED=true).")
    view = await asyncio.to_thread(
        lambda: service.submit_batch(
            principal.id,
            submission_limits(principal),
            inputs,
            label=label,
            idempotency_key=idempotency_key,
            request_id=get_request_id(),
        )
    )
    return _batch_response(view, 200 if view.idempotent_replay else 202)


_BATCH_POST_RESPONSES = {
    200: {"model": BatchResponse, "description": "Powtórzenie z tym samym ``Idempotency-Key`` — istniejąca partia."},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}


@router.post(
    "/batches",
    status_code=202,
    response_model=BatchResponse,
    responses=_BATCH_POST_RESPONSES,
    description=(
        "Zleca partię działek (JSON). Każdy element to osobne zlecenie w kolejce workera — z niższym priorytetem niż analizy "
        "interaktywne i w granicach limitu aktywnych zadań klucza (nadmiar czeka jako ``pending``). Zły element (np. za krótki "
        "identyfikator, duplikat) dostaje status ``rejected`` z kodem i nie psuje partii; błąd analizy elementu to ``failed`` z kodem "
        "błędu, nigdy „brak ograniczeń”. Za duża partia to 422 ``BATCH_TOO_LARGE``, wyczerpany dobowy budżet — 429 ``QUOTA_EXCEEDED`` "
        "(nic nie zostaje utworzone). Wymaga zakresu ``batches:write``. Przykład: ``curl -X POST $API/api/v1/batches "
        "-H 'Authorization: Bearer $KEY' -H 'Content-Type: application/json' -H 'Idempotency-Key: partia-2026-12-21' "
        "-d '{\"items\":[{\"parcel_identifier\":\"141801_4.0701.23/8\",\"ref\":\"A-1\"}]}'``."
    ),
)
async def create_batch(
    payload: BatchRequest,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_BATCHES_WRITE))],
    service: Service,
    idempotency_key: IdempotencyKey = None,
) -> JSONResponse:
    inputs = [BatchItemInput(index=i, parcel_identifier=item.parcel_identifier, ref=item.ref) for i, item in enumerate(payload.items)]
    return await _submit_batch(service, principal, inputs, payload.label, idempotency_key)


async def _read_limited(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise BatchInputError(f"Plik CSV ma {declared} bajtów; limit to {limit}.")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise BatchInputError(f"Plik CSV przekracza limit {limit} bajtów.")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "/batches/csv",
    status_code=202,
    response_model=BatchResponse,
    responses=_BATCH_POST_RESPONSES,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "text/csv": {
                    "schema": {"type": "string"},
                    "example": "parcel_identifier,ref\n141801_4.0701.23/8,A-1\n141801_4.0701.23/7,A-2\n",
                }
            },
        }
    },
    description=(
        "To samo co ``POST /api/v1/batches``, ale ciałem jest plik CSV (``Content-Type: text/csv``, UTF-8, separator ``,`` albo "
        "``;``). Nagłówek jest wymagany: kolumna ``parcel_identifier`` (albo ``identyfikator``) i opcjonalnie ``ref``; puste wiersze "
        "są pomijane. Rozmiar pliku ogranicza ``API_BATCH_CSV_MAX_BYTES``. Etykieta partii: parametr ``label``. Przykład: "
        "``curl -X POST $API/api/v1/batches/csv -H 'Authorization: Bearer $KEY' -H 'Content-Type: text/csv' "
        "--data-binary @dzialki.csv``."
    ),
)
async def create_batch_csv(
    request: Request,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_BATCHES_WRITE))],
    service: Service,
    idempotency_key: IdempotencyKey = None,
    label: Annotated[str | None, Query(max_length=400, description="Etykieta partii (do 120 znaków).")] = None,
) -> JSONResponse:
    raw = await _read_limited(request, settings.api_batch_csv_max_bytes)
    inputs = parse_csv(raw, max_bytes=settings.api_batch_csv_max_bytes, max_rows=settings.api_batch_max_items)
    return await _submit_batch(service, principal, inputs, label, idempotency_key)


async def _owned_batch(service: BatchService, principal: ApiPrincipal, batch_id: str) -> BatchView:
    canonical = _canonical(batch_id, _BATCH_NOT_FOUND)
    view = await asyncio.to_thread(service.get_batch, principal.id, canonical)
    if view is None:
        raise HTTPException(status_code=404, detail=_BATCH_NOT_FOUND)
    return view


@router.get(
    "/batches/{batch_id}",
    response_model=BatchResponse,
    responses={404: {"model": ErrorResponse}},
    description=(
        "Stan partii: status zbiorczy (``processing``, ``completed``, ``completed_with_errors``, ``failed``, ``cancelled``), "
        "liczniki per status i status każdego elementu z kodem błędu. Wymaga zakresu ``batches:read``."
    ),
)
async def get_batch(
    batch_id: BatchId,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_BATCHES_READ))],
    service: Service,
) -> JSONResponse:
    return _batch_response(await _owned_batch(service, principal, batch_id))


@router.delete(
    "/batches/{batch_id}",
    response_model=BatchResponse,
    responses={404: {"model": ErrorResponse}},
    description=(
        "Anuluje partię: oczekujące elementy kończą się jako ``cancelled``, trwające dostają żądanie anulowania, ukończone "
        "zostają bez zmian (idempotentne). Wymaga zakresu ``batches:write``."
    ),
)
async def cancel_batch(
    batch_id: BatchId,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_BATCHES_WRITE))],
    service: Service,
) -> JSONResponse:
    canonical = _canonical(batch_id, _BATCH_NOT_FOUND)
    view = await asyncio.to_thread(service.cancel_batch, principal.id, canonical)
    if view is None:
        raise HTTPException(status_code=404, detail=_BATCH_NOT_FOUND)
    return _batch_response(view)


def _loader(db: Session):  # noqa: ANN202
    def load(analysis_id: int):  # noqa: ANN202
        analysis = db.get(Analysis, analysis_id)
        return build_analyze_response_from_analysis(analysis, db) if analysis is not None else None

    return load


@router.get(
    "/batches/{batch_id}/summary.csv",
    responses={200: {"content": {"text/csv": {}}}, 404: {"model": ErrorResponse}},
    response_class=Response,
    description=(
        "Zbiorczy CSV (UTF-8 z BOM): jeden wiersz na element partii — status, kod błędu, status analizy, kompletność, strefy "
        "MPZP, status POG, ryzyka i status każdej sekcji ryzyk. Dostępny także w trakcie przetwarzania (elementy w toku mają "
        "swój status). Komórki zaczynające się od znaku formuły są poprzedzone apostrofem. Wymaga zakresu ``batches:read``."
    ),
)
def get_batch_summary(
    batch_id: BatchId,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_BATCHES_READ))],
    service: Service,
    db: Session = Depends(get_db),
) -> Response:
    view = _owned_batch_sync(service, principal, batch_id)
    content = build_summary_csv(view, _loader(db))
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="partia-{view.id[:8]}-podsumowanie.csv"',
            "X-Content-Type-Options": "nosniff",
            **_BATCH_HEADERS,
        },
    )


def _owned_batch_sync(service: BatchService, principal: ApiPrincipal, batch_id: str) -> BatchView:
    view = service.get_batch(principal.id, _canonical(batch_id, _BATCH_NOT_FOUND))
    if view is None:
        raise HTTPException(status_code=404, detail=_BATCH_NOT_FOUND)
    return view


def _iter_file(handle: IO[bytes], chunk_size: int = 1 << 20) -> Iterator[bytes]:
    try:
        while chunk := handle.read(chunk_size):
            yield chunk
    finally:
        handle.close()


@router.get(
    "/batches/{batch_id}/results.zip",
    responses={200: {"content": {"application/zip": {}}}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    response_class=StreamingResponse,
    description=(
        "Archiwum wyników partii: ``summary.csv``, ``manifest.json`` (statusy, kody błędów, SHA-256 plików) oraz dla każdego "
        "udanego elementu ``items/<nr>/analysis.json`` i ``report.pdf``. Dopóki partia trwa: 409 ``BATCH_NOT_FINISHED`` — "
        "``partial=true`` pozwala pobrać stan bieżący (elementy w toku bez plików). ``include_reports=false`` pomija PDF-y "
        "(przy więcej niż ``API_BATCH_ZIP_MAX_ITEMS_WITH_REPORTS`` udanych elementach PDF-y wymagają ``false`` — pobierz je osobno "
        "przez ``/api/v1/analyses/{job_id}/report.pdf``). Wymaga zakresu ``batches:read``."
    ),
)
def get_batch_results(
    batch_id: BatchId,
    principal: Annotated[ApiPrincipal, Depends(require_api_scope(SCOPE_BATCHES_READ))],
    service: Service,
    partial: Annotated[bool, Query(description="Pozwól pobrać archiwum przed zakończeniem partii.")] = False,
    include_reports: Annotated[bool, Query(description="Dołącz raporty PDF udanych elementów.")] = True,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    view = _owned_batch_sync(service, principal, batch_id)
    if not view.finished and not partial:
        raise BatchNotFinishedError("Partia jest w toku; poczekaj na zakończenie albo użyj partial=true.")
    succeeded = view.counts.get("succeeded", 0)
    if include_reports and succeeded > settings.api_batch_zip_max_items_with_reports:
        raise BatchTooLargeError(
            f"Archiwum z raportami PDF obsługuje do {settings.api_batch_zip_max_items_with_reports} udanych elementów "
            f"(jest {succeeded}); użyj include_reports=false i pobierz raporty osobno."
        )

    def render(analysis_id: int) -> bytes:
        return generate_analysis_report_pdf(analysis_id, db)

    archive = build_results_zip(view, _loader(db), render if include_reports else None)
    return StreamingResponse(
        _iter_file(archive),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="partia-{view.id[:8]}-wyniki.zip"',
            "X-Content-Type-Options": "nosniff",
            **_BATCH_HEADERS,
        },
    )
