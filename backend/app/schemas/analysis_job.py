"""Kontrakt zadania analizy asynchronicznej (#338, ADR-045).

Nie zmienia ``AnalyzeResponse``: wynik końcowy zadania to ten sam obiekt, a ``partial_results`` niosą jego fragmenty
(te same kształty pól: ``parcel``, ``infrastructure``, ``risks``, ``mpzp_zones``, ``pog`` …) w miarę ukończenia sekcji.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.analyze import AnalyzeResponse, ErrorResponse

JobStatusName = Literal["queued", "running", "succeeded", "failed", "cancelled"]
SectionStatusName = Literal["pending", "running", "done", "failed", "cancelled"]


class AnalysisJobAccepted(BaseModel):
    """Odpowiedź ``202`` na ``POST /analyze``: identyfikator zadania i token dostępu do jego odczytu."""

    job_id: str = Field(description="Identyfikator zadania (UUID).")
    status: JobStatusName = Field(description="``queued`` tuż po zleceniu.")
    access_token: str = Field(
        description=(
            "Token dostępu do zadania (ten sam model co token analizy: ``X-Analysis-Token`` albo ``?access_token=``), "
            "ważny do ``expires_at``. Nie otwiera raportu ani analizy — po ukończeniu odpowiedź zadania niesie token analizy."
        ),
    )
    expires_at: datetime = Field(description="Koniec ważności tokenu zadania (UTC).")
    status_url: str = Field(description="Ścieżka względem adresu API: stan zadania (``GET``; ``DELETE`` anuluje).")
    events_url: str = Field(description="Ścieżka względem adresu API: strumień zdarzeń SSE stanu zadania.")
    created_at: datetime = Field(description="Chwila zlecenia (UTC).")


class AnalysisJobSectionState(BaseModel):
    key: str = Field(description="Klucz sekcji postępu: parcel, environment, local_context, mpzp, pog, finalize.")
    label: str = Field(description="Nazwa sekcji dla użytkownika.")
    status: SectionStatusName
    started_at: datetime | None = None
    finished_at: datetime | None = None


class AnalysisJobError(ErrorResponse):
    """Błąd zadania w kształcie ``ErrorResponse`` (kod, komunikat, ``request_id`` zlecenia) plus status HTTP, jaki dałaby analiza synchroniczna."""

    http_status: int = Field(description="Status HTTP, który zwróciłoby synchroniczne ``POST /analyze?wait=true``.")


class AnalysisJobStatus(BaseModel):
    """Stan zadania: status, postęp per sekcja, wyniki cząstkowe, a po ukończeniu pełny wynik albo błąd."""

    job_id: str
    status: JobStatusName
    sections: list[AnalysisJobSectionState]
    partial_results: dict[str, Any] = Field(
        description="Wyniki cząstkowe ukończonych sekcji (klucz = sekcja postępu); pełny wynik w ``result``.",
    )
    version: int = Field(description="Licznik zmian stanu (to samo, co ETag): rośnie przy każdym zapisie postępu.")
    analysis_id: int | None = Field(default=None, description="Identyfikator zapisanej analizy po sukcesie.")
    result: AnalyzeResponse | None = Field(
        default=None,
        description="Pełny wynik (``AnalyzeResponse``, z tokenem analizy) po statusie ``succeeded``.",
    )
    error: AnalysisJobError | None = Field(default=None, description="Przyczyna porażki przy statusie ``failed``.")
    cancel_requested: bool = False
    attempts: int = 0
    created_at: datetime
    started_at: datetime | None = None
    first_section_at: datetime | None = Field(
        default=None, description="Chwila ukończenia pierwszej sekcji (pomiar SLO „czas do pierwszej sekcji”)."
    )
    finished_at: datetime | None = None
