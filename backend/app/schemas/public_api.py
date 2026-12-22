"""Kontrakt publicznego API ``/api/v1`` (#348, ADR-066): zlecenia analiz, partie i klucze API.

Nie zmienia ``AnalyzeResponse`` ani ``AnalysisJobStatus``: odczyt zlecenia zwraca ten sam obiekt co ``GET /analyze/jobs/{id}``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.analysis_job import JobStatusName

ItemStatusName = Literal["pending", "queued", "running", "succeeded", "failed", "cancelled", "rejected", "expired"]
BatchStatusName = Literal["processing", "completed", "completed_with_errors", "failed", "cancelled"]
ScopeName = Literal["analyses:read", "analyses:write", "batches:read", "batches:write"]


class PublicAnalysisAccepted(BaseModel):
    job_id: str = Field(description="Identyfikator zlecenia (UUID); stan: ``GET /api/v1/analyses/{job_id}``.")
    status: JobStatusName
    status_url: str
    created_at: datetime
    idempotent_replay: bool = Field(
        default=False, description="``true``, gdy ten sam ``Idempotency-Key`` z tą samą treścią zwrócił istniejące zlecenie."
    )


class BatchItemInputModel(BaseModel):
    parcel_identifier: str = Field(
        max_length=200,
        description="Identyfikator działki w formacie ULDK (5–50 znaków), np. ``141801_4.0701.23/8``.",
        examples=["141801_4.0701.23/8"],
    )
    ref: str | None = Field(default=None, max_length=400, description="Twoja referencja elementu (do 120 znaków), zwracana w wynikach.")


class BatchRequest(BaseModel):
    items: list[BatchItemInputModel] = Field(
        min_length=1, max_length=1000, description="Działki do analizy; limit zależy od klucza (domyślnie 50, sufit instalacji 100)."
    )
    label: str | None = Field(default=None, max_length=400, description="Opcjonalna etykieta partii (do 120 znaków).")


class ItemErrorModel(BaseModel):
    code: str = Field(description="Stały kod błędu, ten sam co w odpowiedzi synchronicznej (np. ``PARCEL_NOT_FOUND``).")
    detail: str
    http_status: int | None = Field(default=None, description="Status HTTP, jaki dałaby analiza synchroniczna.")


class BatchItemResponse(BaseModel):
    index: int = Field(description="Pozycja elementu w partii (od 0).")
    ref: str | None = None
    parcel_identifier: str | None = None
    status: ItemStatusName = Field(
        description=(
            "``pending`` (czeka na wolne miejsce w limicie klucza), ``queued``/``running``, ``succeeded``, ``failed`` "
            "(błąd analizy — to NIE jest brak ograniczeń), ``cancelled``, ``rejected`` (odrzucony przy przyjęciu), "
            "``expired`` (wynik usunięty przez retencję)."
        )
    )
    job_id: str | None = None
    analysis_id: int | None = None
    error: ItemErrorModel | None = None


class BatchLinks(BaseModel):
    status: str
    summary_csv: str
    results_zip: str


class BatchResponse(BaseModel):
    batch_id: str
    label: str | None = None
    status: BatchStatusName
    finished: bool
    created_at: datetime
    item_count: int
    counts: dict[str, int] = Field(description="Liczba elementów w każdym statusie.")
    items: list[BatchItemResponse]
    idempotent_replay: bool = False
    links: BatchLinks


class UsageResponse(BaseModel):
    key_id: str
    name: str
    scopes: list[str]
    rate_limit_per_minute: int
    daily_quota: int
    used_last_24h: int
    max_active_jobs: int
    active_jobs: int
    max_batch_items: int


# --- administracja kluczami (``X-Admin-Key``) -----------------------------------------------------------------------------


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120, description="Nazwa klienta albo integracji (do audytu).")
    scopes: list[ScopeName] = Field(default_factory=lambda: ["analyses:read", "analyses:write"], min_length=1)
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=100_000, description="Domyślnie ``API_KEY_DEFAULT_RATE_LIMIT_PER_MINUTE``.")
    daily_quota: int | None = Field(default=None, ge=0, le=10_000_000, description="Analiz na 24 h; domyślnie ``API_KEY_DEFAULT_DAILY_QUOTA``.")
    max_active_jobs: int | None = Field(default=None, ge=1, le=100)
    max_batch_items: int | None = Field(default=None, ge=1, le=1000)
    expires_at: datetime | None = Field(default=None, description="Opcjonalny termin wygaśnięcia klucza.")


class ApiKeyUpdate(BaseModel):
    scopes: list[ScopeName] | None = Field(default=None, min_length=1)
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=100_000)
    daily_quota: int | None = Field(default=None, ge=0, le=10_000_000)
    max_active_jobs: int | None = Field(default=None, ge=1, le=100)
    max_batch_items: int | None = Field(default=None, ge=1, le=1000)
    expires_at: datetime | None = Field(default=None, description="Nowy termin; ``null`` przy ``clear_expiry=true`` zdejmuje termin.")
    clear_expiry: bool = False


class ApiKeyInfo(BaseModel):
    key_id: str
    name: str
    scopes: list[str]
    rate_limit_per_minute: int
    daily_quota: int
    max_active_jobs: int
    max_batch_items: int
    created_at: datetime
    created_by: str
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    revoked_by: str | None = None
    last_used_at: datetime | None = None


class ApiKeyIssued(ApiKeyInfo):
    api_key: str = Field(
        description="Pełny klucz. Pokazany WYŁĄCZNIE w tej odpowiedzi — w bazie jest tylko jego skrót SHA-256; zapisz go od razu."
    )
