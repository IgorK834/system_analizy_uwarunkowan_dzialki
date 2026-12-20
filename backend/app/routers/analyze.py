"""Cienka warstwa HTTP dla uruchamiania i ręcznego wznawiania analizy."""

import asyncio
import time
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Path, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access_control import (
    ANALYSIS_TOKEN_HEADER,
    make_job_token,
    ensure_analysis_access,
    issue_link_token,
    require_analysis_token,
    seconds_until,
)
from app.core import metrics
from app.core.rate_limit import rate_limit, rate_limit_refresh
from app.core.request_id import get_request_id
from app.core.settings import settings
from app.db.session import get_db
from app.models.analysis import Analysis
from app.models.analysis_pending_document import AnalysisPendingDocument
from app.core.response_headers import SENSITIVE_RESPONSE_HEADERS
from app.modules.analysis.infrastructure.job_store import SqlAnalysisJobStore
from app.schemas.analysis_job import AnalysisJobAccepted
from app.schemas.analyze import (
    AnalysisLinksRequest,
    AnalysisLinksResponse,
    AnalyzeInputRequest,
    AnalyzeResponse,
    AnalyzeResumeRequest,
    ErrorResponse,
)
from app.services.analysis_retention import not_found_error, touch_analysis
from app.services.analysis_resume import (
    AnalysisResumeDocumentError,
    AnalysisResumeNotFoundError,
    AnalysisResumeStateError,
    resume_analysis_with_zone,
)
from app.services.analysis_jobs import JOBS_PATH, QueueFullError, get_job_store
from app.services.analysis_orchestrator import run_analysis, try_cached_response
from app.services.analysis_snapshot import SNAPSHOT_HASH_HEADER, snapshot_payload
from app.services.persistence import build_analyze_response_from_analysis
from app.services.mpzp_zones import (
    InvalidZoneSymbolError,
)

router = APIRouter(prefix="/analyze", tags=["analyze"])

# Każda analiza odpytuje zewnętrzne usługi GIS; ``force_refresh`` omija cache, więc
# ma osobny, ostrzejszy limit. Zapis pobrany z cache też liczy się do limitu ogólnego.
_analyze_limit = rate_limit(settings.rate_limit_analyze_per_minute)
_refresh_limit = rate_limit_refresh(settings.rate_limit_refresh_per_minute)
_document_limit = rate_limit(settings.rate_limit_report_per_minute)


def authorized_resume_request(
    request: AnalyzeResumeRequest,
    x_analysis_token: Annotated[
        str | None,
        Header(
            alias=ANALYSIS_TOKEN_HEADER,
            description="Token dostępu z odpowiedzi analizy (alternatywa dla pola ``access_token``).",
        ),
    ] = None,
) -> AnalyzeResumeRequest:
    """Zależność: 403, gdy brak poprawnego tokenu analizy (AU-005).

    Wykonuje się przed ``get_db`` i przed jakimkolwiek odczytem bazy, więc 403 jest
    identyczne dla analizy istniejącej i nieistniejącej; 404/409 zwracamy dopiero
    po poprawnym tokenie. Token przyjmujemy w body albo w nagłówku.
    """
    ensure_analysis_access(request.analysis_id, request.access_token, x_analysis_token)
    return request


@router.post(
    "",
    response_model=AnalyzeResponse,
    responses={
        202: {"model": AnalysisJobAccepted, "description": "Analiza zlecona do przetworzenia w tle (wyniki: GET /analyze/jobs/{job_id})."},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
        501: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    dependencies=[Depends(_analyze_limit), Depends(_refresh_limit)],
    description=(
        "Uruchamia analizę uwarunkowań przestrzennych działki albo terenu. Domyślnie (#338) zleca ją procesowi roboczemu i zwraca "
        "202 z ``job_id`` oraz tokenem zadania (stan: ``GET /analyze/jobs/{job_id}``, anulowanie: ``DELETE``, strumień: "
        "``/events``); gotowy, świeży wynik dla żądania po identyfikatorze działki wraca od razu jako 200. ``?wait=true`` zachowuje "
        "odpowiedź synchroniczną (200 z pełnym wynikiem). Obsługuje pięć "
        "metod wejścia: kliknięcie w mapę, adres, identyfikator działki ULDK oraz — dla terenu "
        "złożonego — listę 2–20 działek (``parcels``) albo wielokąt GeoJSON do 500 wierzchołków "
        "(``polygon``); teren ma do 100 ha, wynik dotyczy sumy geometrii i zawiera ``area_composition`` "
        "z rozbiciem na części. Naruszenie limitów albo niepoprawny wielokąt to 422 z komunikatem. "
        "Jeżeli gmina nie udostępnia wektorowych danych MPZP, analiza jest "
        "zapisywana ze statusem oczekującym i wymaga wznowienia przez "
        "POST /analyze/resume z symbolem strefy odczytanym z mapy rastrowej. "
        "Błędy domenowe (brak działki 404, błędne dane wejściowe 422, usługa "
        "zewnętrzna 502/503, odrzucony zapis 503 PERSISTENCE_FAILED) mają ciało "
        "ErrorResponse z kodem i request_id; mapowanie wyjątków na kody jest "
        "w app/routers/error_handlers.py."
    ),
)
async def analyze(
    request: Annotated[
        AnalyzeInputRequest,
        Body(discriminator="method", title="AnalyzeRequest"),
    ],
    force_refresh: bool = Query(
        False,
        description="Pomija świeży cache i uruchamia nową analizę.",
    ),
    wait: bool = Query(
        False,
        description=(
            "Zachowanie synchroniczne (#338): odpowiedź 200 z pełnym wynikiem po zakończeniu analizy (5–200 s). "
            "Dla skryptów, testów i klientów bez pollingu; domyślnie analiza idzie do kolejki (202)."
        ),
    ),
    db: Session = Depends(get_db),
    store: SqlAnalysisJobStore = Depends(get_job_store),
) -> AnalyzeResponse | Response:
    if wait or not settings.analysis_async_enabled:
        return await run_analysis(request, db, force_refresh=force_refresh)
    started = time.perf_counter()
    # Szybka ścieżka: gotowy wynik z cache wraca od razu (200), bez kolejki.
    cached = await try_cached_response(request, db, force_refresh=force_refresh)
    if cached is not None:
        metrics.observe_first_response("cache_hit", time.perf_counter() - started)
        return cached
    accepted = await _enqueue_analysis(request, force_refresh, store)
    metrics.observe_first_response("accepted", time.perf_counter() - started)
    return accepted


async def _enqueue_analysis(
    request: AnalyzeInputRequest, force_refresh: bool, store: SqlAnalysisJobStore
) -> Response:
    """Zleca analizę workerowi: wiersz w ``analysis_jobs`` i 202 z tokenem zadania (jedno krótkie zapytanie)."""
    if await asyncio.to_thread(store.queue_depth) >= settings.analysis_job_queue_max_depth:
        raise QueueFullError("Kolejka analiz jest pełna. Spróbuj ponownie za chwilę.")
    job_id = await asyncio.to_thread(
        store.enqueue,
        request.model_dump(mode="json"),
        force_refresh=force_refresh,
        request_id=get_request_id(),
        max_attempts=settings.analysis_job_max_attempts,
    )
    token, expires_at = make_job_token(job_id)
    accepted = AnalysisJobAccepted(
        job_id=job_id,
        status="queued",
        access_token=token,
        expires_at=datetime.fromtimestamp(expires_at, tz=UTC),
        status_url=f"{JOBS_PATH}/{job_id}",
        events_url=f"{JOBS_PATH}/{job_id}/events",
        created_at=datetime.now(UTC),
    )
    return JSONResponse(
        accepted.model_dump(mode="json"),
        status_code=202,
        headers={"Location": accepted.status_url, "Retry-After": "1", **SENSITIVE_RESPONSE_HEADERS},
    )


@router.post(
    "/resume",
    response_model=AnalyzeResponse,
    responses={
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    dependencies=[Depends(_analyze_limit)],
    description=(
        "Wymaga tokenu dostępu analizy (``access_token`` w body albo nagłówek "
        "``X-Analysis-Token``): bez niego 403 — niezależnie od tego, czy analiza "
        "istnieje; 404/409 tylko po poprawnym tokenie. "
        "Wznawia analizę oczekującą na ręczne podanie symbolu strefy MPZP, "
        "odczytanego przez użytkownika z podglądu rastrowego, gdy gmina nie "
        "udostępnia wektorowych danych MPZP. Parametry są odczytywane wyłącznie "
        "z dokumentu przypiętego przy wstrzymaniu analizy (bez ponownego "
        "pobierania). Wynik zawsze ma status partial, a udział strefy w "
        "powierzchni działki pozostaje nieustalony."
    ),
)
async def analyze_resume(
    request: Annotated[AnalyzeResumeRequest, Depends(authorized_resume_request)],
    db: Session = Depends(get_db),
) -> AnalyzeResponse:
    try:
        return await resume_analysis_with_zone(
            request.analysis_id,
            request.zone_symbol,
            db,
        )
    except AnalysisResumeNotFoundError as exc:
        raise not_found_error(db, request.analysis_id) from exc
    except AnalysisResumeStateError as exc:
        raise HTTPException(
            status_code=409,
            detail="Analiza nie czeka na ręczne podanie strefy.",
        ) from exc
    except InvalidZoneSymbolError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AnalysisResumeDocumentError as exc:
        # Uszkodzony albo nieczytelny artefakt przypięty przy wstrzymaniu: nic
        # nie zapisano, analiza nadal czeka na symbol.
        raise HTTPException(
            status_code=503,
            detail=(
                "Nie udało się odczytać dokumentu MPZP przypiętego przy "
                "wstrzymaniu analizy. Analiza nadal oczekuje na symbol strefy."
            ),
        ) from exc


@router.post(
    "/{analysis_id}/links",
    response_model=AnalysisLinksResponse,
    responses={
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
    dependencies=[Depends(_document_limit)],
    description=(
        "Wydaje krótkotrwały link do raportu PDF i pakietu audytowego ZIP zapisanej analizy "
        "(AU-012). Wymaga ważnego tokenu dostępu (nagłówek ``X-Analysis-Token`` albo "
        "``access_token``): bez niego 403 — niezależnie od tego, czy analiza istnieje; 404 "
        "dopiero po poprawnym tokenie. ``purpose=download`` (domyślnie) daje token na 15 min, "
        "``purpose=share`` na 30 dni; termin nigdy nie przekracza ważności tokenu użytego do "
        "wydania. Odpowiedź ma ``Cache-Control: private, no-store``."
    ),
)
def create_analysis_links(
    analysis_id: Annotated[int, Path(gt=0)],
    presented_expires_at: Annotated[int, Depends(require_analysis_token)],
    request: Annotated[AnalysisLinksRequest | None, Body()] = None,
    db: Session = Depends(get_db),
) -> AnalysisLinksResponse:
    if db.get(Analysis, analysis_id) is None:
        raise not_found_error(db, analysis_id)
    touch_analysis(db, analysis_id)
    purpose = (request or AnalysisLinksRequest()).purpose
    token, expires_at = issue_link_token(
        analysis_id, purpose, presented_expires_at=presented_expires_at
    )
    query = f"?access_token={token}"
    return AnalysisLinksResponse(
        analysis_id=analysis_id,
        purpose=purpose,
        access_token=token,
        expires_at=datetime.fromtimestamp(expires_at, tz=UTC),
        expires_in_seconds=seconds_until(expires_at),
        report_url=f"/report/{analysis_id}{query}",
        audit_package_url=f"/report/{analysis_id}/audit.zip{query}",
    )


@router.get(
    "/{analysis_id}",
    response_model=AnalyzeResponse,
    responses={
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
    dependencies=[Depends(_document_limit)],
    description=(
        "Odczytuje zapisaną analizę (#332, permalink): odtwarza kontrakt ``AnalyzeResponse`` wyłącznie "
        "z zapisanego snapshotu — bez ponownej analizy i bez odpytywania usług zewnętrznych. Wymaga tokenu "
        "dostępu (nagłówek ``X-Analysis-Token`` — zalecane, albo ``access_token``): bez ważnego tokenu 403, "
        "niezależnie od tego, czy analiza istnieje; 404 dopiero po poprawnym tokenie, z kodem "
        "``ANALYSIS_EXPIRED`` dla analizy usuniętej przez retencję. Pole ``access_token`` odpowiedzi nie "
        "jest ważniejsze niż token użyty do odczytu (link nie zamienia się w dłuższy dostęp). Nagłówek "
        "``X-Snapshot-SHA256`` to skrót SHA-256 treści bez pola ``access_token`` — ten sam dla kolejnych "
        "odczytów tego samego snapshotu. ``Referrer-Policy: no-referrer`` i ``Cache-Control: private, no-store``."
    ),
)
def get_saved_analysis(
    analysis_id: Annotated[int, Path(gt=0)],
    presented_expires_at: Annotated[int, Depends(require_analysis_token)],
    db: Session = Depends(get_db),
) -> JSONResponse:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise not_found_error(db, analysis_id)
    response = build_analyze_response_from_analysis(analysis, db)
    touch_analysis(db, analysis_id)
    # Token w odpowiedzi nie może przeżyć tokenu użytego do odczytu (brak eskalacji z krótkiego linku do 30 dni).
    token, _ = issue_link_token(analysis_id, "share", presented_expires_at=presented_expires_at)
    payload, digest = snapshot_payload(response, token)
    return JSONResponse(
        payload,
        headers={SNAPSHOT_HASH_HEADER: digest, **SENSITIVE_RESPONSE_HEADERS},
    )


# Serwowana kopia pochodzi z niezaufanego źródła: bez zgadywania typu, bez
# referera, a HTML wyłącznie jako załącznik z CSP ``sandbox`` (nie renderuje się
# w origin aplikacji). PDF nie dostaje ``sandbox``, bo blokuje on wbudowane
# przeglądarki PDF.
_PENDING_DOCUMENT_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    # AU-012: ``Referrer-Policy: no-referrer`` i ``Cache-Control: private, no-store`` (adres niesie token).
    **SENSITIVE_RESPONSE_HEADERS,
}
_UNTRUSTED_HTML_CSP = "sandbox; default-src 'none'"


@router.get(
    "/{analysis_id}/pending-document",
    responses={
        200: {"content": {"application/pdf": {}, "text/html": {}}},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
    dependencies=[Depends(_document_limit), Depends(require_analysis_token)],
    description=(
        "Zwraca kopię dokumentu uchwały przypiętą przy wstrzymaniu analizy "
        "(BK-204) — dokładnie ten artefakt, z którego resume odczyta parametry. "
        "PDF jest serwowany inline, HTML wyłącznie jako załącznik."
    ),
)
def get_pending_document(
    analysis_id: Annotated[int, Path(gt=0)],
    db: Session = Depends(get_db),
) -> Response:
    if db.get(Analysis, analysis_id) is None:
        raise not_found_error(db, analysis_id)
    document = db.scalar(
        select(AnalysisPendingDocument).where(
            AnalysisPendingDocument.analysis_id == analysis_id
        )
    )
    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Analiza nie ma dokumentu przypiętego przy wstrzymaniu.",
        )
    is_pdf = document.media_type == "application/pdf"
    filename = "uchwala.pdf" if is_pdf else "uchwala.html"
    return Response(
        content=document.content,
        media_type=document.media_type if is_pdf else "application/octet-stream",
        headers={
            **_PENDING_DOCUMENT_HEADERS,
            **({} if is_pdf else {"Content-Security-Policy": _UNTRUSTED_HTML_CSP}),
            "Content-Disposition": (
                f'{"inline" if is_pdf else "attachment"}; filename="{filename}"'
            ),
            "ETag": f'"{document.content_sha256}"',
            "X-Document-SHA256": document.content_sha256,
        },
    )
