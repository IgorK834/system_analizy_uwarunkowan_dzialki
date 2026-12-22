"""Kontrakt obserwowania działek (#347, ADR-068): ``/watches``. Nie zmienia ``AnalyzeResponse``."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

WatchStatusName = Literal["active", "paused"]
CheckOutcomeName = Literal["changed", "unchanged", "unverified", "failed"]
CheckTriggerName = Literal["schedule", "release", "manual"]
ChangeKindName = Literal["added", "removed", "changed"]


class WatchCreateRequest(BaseModel):
    analysis_id: int = Field(gt=0, description="Zapisana analiza pojedynczej działki, od której zaczyna się obserwacja (baseline).")
    interval_days: int | None = Field(
        default=None, ge=1, le=365, description="Co ile dni sprawdzać (w granicach ``WATCH_MIN/MAX_INTERVAL_DAYS``); domyślnie ``WATCH_DEFAULT_INTERVAL_DAYS``."
    )
    label: str | None = Field(default=None, max_length=400, description="Własna nazwa obserwacji (do 120 znaków).")


class WatchUpdateRequest(BaseModel):
    interval_days: int | None = Field(default=None, ge=1, le=365)
    label: str | None = Field(default=None, max_length=400, description="Nowa nazwa; ``null`` (jawnie) usuwa nazwę.")
    paused: bool | None = Field(default=None, description="``true`` wstrzymuje sprawdzanie, ``false`` je wznawia.")


class UnverifiedSection(BaseModel):
    section: str
    section_label: str
    path: str = Field(description="Podsekcja (pusta = cała sekcja).")
    reason: str = Field(description="Powód: ``unavailable`` | ``unknown`` | ``error`` — źródło nie odpowiedziało; to NIE jest zmiana.")
    side: Literal["current", "baseline"]


class WatchInfo(BaseModel):
    watch_id: str
    parcel_identifier: str
    label: str | None = None
    status: WatchStatusName
    paused_reason: str | None = Field(default=None, description="``user`` albo ``repeated_failures`` (kolejne nieudane sprawdzenia).")
    interval_days: int
    created_at: datetime
    expires_at: datetime | None = None
    next_check_at: datetime | None = None
    last_check_at: datetime | None = None
    last_outcome: CheckOutcomeName | None = None
    last_summary: str | None = None
    last_unverified: list[UnverifiedSection] = Field(default_factory=list)
    last_error_code: str | None = None
    check_pending: bool = Field(description="Trwa ponowna analiza zlecona przez tę obserwację.")
    unseen_changes: int = Field(description="Liczba zapisów ze zmianami, które nie zostały oznaczone jako przeczytane.")
    consecutive_failures: int
    sections: list[str] = Field(description="Sekcje porównywane przy każdym sprawdzeniu (``WATCH_SECTIONS``).")


class WatchCreated(WatchInfo):
    watch_token: str = Field(description="Token obserwacji (nagłówek ``X-Watch-Token``). Zwracany JEDEN raz; w bazie jest tylko jego skrót.")


class ChangeItem(BaseModel):
    section: str
    section_label: str
    topic: Literal["planning", "risk", "parcel", "context"]
    path: str
    kind: ChangeKindName
    before: Any = None
    after: Any = None
    description: str


class WatchChangeEntry(BaseModel):
    id: int
    created_at: datetime
    trigger: CheckTriggerName
    outcome: CheckOutcomeName
    summary: str
    change_count: int
    changes: list[ChangeItem]
    unverified: list[UnverifiedSection]
    established_sections: list[str] = Field(
        description="Sekcje sprawdzone po raz pierwszy (brak poprzedniego, rozstrzygalnego stanu) — nie są zmianą."
    )
    previous_analysis_id: int | None = None
    new_analysis_id: int | None = None
    error_code: str | None = None
    seen: bool


class WatchChangeList(BaseModel):
    items: list[WatchChangeEntry]
    total: int
    limit: int
    offset: int


class MarkSeenRequest(BaseModel):
    up_to_id: int | None = Field(default=None, gt=0, description="Oznacza zapisy do tego numeru włącznie; pominięte = wszystkie.")


class MarkSeenResponse(BaseModel):
    marked: int


class CheckAccepted(BaseModel):
    status: Literal["queued", "already_pending"]
