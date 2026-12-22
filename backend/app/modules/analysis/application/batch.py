"""Analiza wsadowa i zlecenia publicznego API (#348, ADR-066): partia działek jako zadania kolejki z limitami klucza.

Partia (lista identyfikatorów działek, JSON albo CSV) zamienia się w elementy ``api_jobs``. Element czeka (``pending``),
aż dyspozytor wstawi go do kolejki analiz (``analysis_jobs``, priorytet niższy niż interaktywny) w granicach limitu
jednocześnie aktywnych zadań klucza — dzięki temu partia 50 działek nie zajmuje kolejki ani nie wyczerpuje limitu czasu
oczekiwania zadań. Zasady (wspólne reguły produktu):

* jedna zła działka nie psuje partii: element odrzucony przy przyjęciu (``rejected``) albo zakończony błędem (``failed``)
  ma własny status i kod błędu, a błąd źródła nigdy nie staje się „brakiem ograniczeń”;
* powtórzenie żądania z tym samym ``Idempotency-Key`` i tą samą treścią nie tworzy drugiej partii ani drugiego zadania,
  inna treść z tym samym kluczem to 409;
* przekroczenie dobowego budżetu odrzuca całą partię przed utworzeniem czegokolwiek (429), a nie po cichu skraca listę.

Warstwa nie zna bazy: ``BatchStore`` implementuje ``infrastructure/batch_store.py``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final, Protocol

IDENTIFIER_MIN_LENGTH: Final[int] = 5
IDENTIFIER_MAX_LENGTH: Final[int] = 50
REF_MAX_LENGTH: Final[int] = 120
LABEL_MAX_LENGTH: Final[int] = 120
IDEMPOTENCY_KEY_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._:~-]{1,128}$")

_ID_COLUMNS: Final[frozenset[str]] = frozenset(
    {"parcel_identifier", "parcel_id", "identyfikator", "identyfikator_dzialki", "id_dzialki", "dzialka", "działka"}
)
_REF_COLUMNS: Final[frozenset[str]] = frozenset({"ref", "reference", "referencja", "nazwa", "name"})

STATUS_PENDING: Final[str] = "pending"
STATUS_REJECTED: Final[str] = "rejected"
STATUS_EXPIRED: Final[str] = "expired"
ITEM_TERMINAL: Final[frozenset[str]] = frozenset({"succeeded", "failed", "cancelled", STATUS_REJECTED, STATUS_EXPIRED})

REJECT_INVALID_IDENTIFIER: Final[str] = "INVALID_PARCEL_IDENTIFIER"
REJECT_DUPLICATE: Final[str] = "DUPLICATE_IN_BATCH"
REJECT_INVALID_REF: Final[str] = "INVALID_ITEM_REFERENCE"


class BatchInputError(Exception):
    """Niepoprawna treść partii jako całość (422 ``INVALID_BATCH_INPUT``)."""


class BatchTooLargeError(BatchInputError):
    """Więcej elementów niż limit klucza albo sufit instalacji (422 ``BATCH_TOO_LARGE``)."""


class ApiQuotaExceededError(Exception):
    """Dobowy budżet analiz klucza wyczerpany (429 ``QUOTA_EXCEEDED``); ``Retry-After`` = czas do zwolnienia budżetu."""

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.response_headers = {"Retry-After": str(max(1, retry_after))}


class ApiConcurrencyLimitError(Exception):
    """Klucz ma już tyle aktywnych zadań, ile pozwala limit (429 ``CONCURRENCY_LIMIT``)."""

    response_headers = {"Retry-After": "10"}


class IdempotencyConflictError(Exception):
    """``Idempotency-Key`` użyty wcześniej z inną treścią (409 ``IDEMPOTENCY_KEY_REUSED``)."""


class BatchNotFinishedError(Exception):
    """Wyniki partii w toku: pobranie ZIP wymaga zakończenia albo ``partial=true`` (409 ``BATCH_NOT_FINISHED``)."""


@dataclass(frozen=True)
class SubmissionLimits:
    """Limity klucza w chwili zlecenia (z ``ApiPrincipal`` i ustawień instalacji)."""

    daily_quota: int
    max_active_jobs: int
    max_batch_items: int


@dataclass(frozen=True)
class BatchItemInput:
    index: int
    parcel_identifier: str
    ref: str | None = None


@dataclass(frozen=True)
class PreparedItem:
    """Element po walidacji: ``rejected_code`` ustawiony = nie trafi do kolejki, ale zostaje w partii ze statusem ``rejected``."""

    index: int
    parcel_identifier: str | None
    ref: str | None
    request: dict[str, Any] | None
    rejected_code: str | None = None
    rejected_detail: str | None = None


@dataclass(frozen=True)
class ItemError:
    code: str
    detail: str
    http_status: int | None = None


@dataclass(frozen=True)
class BatchItemView:
    index: int
    ref: str | None
    parcel_identifier: str | None
    status: str
    job_id: str | None = None
    analysis_id: int | None = None
    error: ItemError | None = None
    sections: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BatchView:
    id: str
    label: str | None
    created_at: datetime
    items: list[BatchItemView]
    idempotent_replay: bool = False

    @property
    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.items:
            counts[item.status] = counts.get(item.status, 0) + 1
        return counts

    @property
    def status(self) -> str:
        return batch_status([item.status for item in self.items])

    @property
    def finished(self) -> bool:
        return all(item.status in ITEM_TERMINAL for item in self.items)


def batch_status(item_statuses: list[str]) -> str:
    """``processing`` do końca wszystkich elementów; potem ``completed`` (wszystkie udane), ``failed`` (żaden udany),
    ``cancelled`` (wszystkie przyjęte anulowane) albo ``completed_with_errors``."""
    if any(status not in ITEM_TERMINAL for status in item_statuses):
        return "processing"
    succeeded = sum(1 for status in item_statuses if status == "succeeded")
    if item_statuses and succeeded == len(item_statuses):
        return "completed"
    accepted = [status for status in item_statuses if status != STATUS_REJECTED]
    if accepted and all(status == "cancelled" for status in accepted):
        return "cancelled"
    if succeeded == 0:
        return "failed"
    return "completed_with_errors"


@dataclass(frozen=True)
class SingleSubmission:
    job_id: str
    created_at: datetime
    idempotent_replay: bool


@dataclass(frozen=True)
class KeyUsage:
    used_last_24h: int
    daily_quota: int
    active_jobs: int
    max_active_jobs: int


class BatchStore(Protocol):
    """Port zapisu partii; każda metoda to jedna transakcja z blokadą wiersza klucza (``FOR UPDATE``), więc limity nie
    ścigają się między procesami."""

    def create_batch(
        self,
        api_key_id: str,
        limits: SubmissionLimits,
        items: list[PreparedItem],
        *,
        label: str | None,
        idempotency_key: str | None,
        request_sha256: str,
        request_id: str | None,
    ) -> tuple[str, bool]: ...

    def create_single(
        self,
        api_key_id: str,
        limits: SubmissionLimits,
        request: dict[str, Any],
        *,
        idempotency_key: str | None,
        request_sha256: str,
        request_id: str | None,
        max_attempts: int,
    ) -> SingleSubmission: ...

    def get_batch(self, api_key_id: str, batch_id: str) -> BatchView | None: ...

    def cancel_batch(self, api_key_id: str, batch_id: str) -> BatchView | None: ...

    def owns_job(self, api_key_id: str, job_id: str) -> bool: ...

    def usage(self, api_key_id: str, limits: SubmissionLimits) -> KeyUsage: ...

    def dispatch_pending(self, *, max_queue_depth: int, max_attempts: int) -> int: ...


# --- walidacja i parsowanie wejścia ------------------------------------------------------------------------------------


def canonical_hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def check_idempotency_key(value: str | None) -> str | None:
    if value is None:
        return None
    if not IDEMPOTENCY_KEY_PATTERN.fullmatch(value):
        raise BatchInputError("Idempotency-Key ma 1–128 znaków z zestawu A-Z a-z 0-9 . _ : ~ -.")
    return value


def _has_control_chars(value: str) -> bool:
    return any(ord(char) < 32 or ord(char) == 127 for char in value)


def prepare_items(inputs: list[BatchItemInput], *, max_items: int) -> list[PreparedItem]:
    """Waliduje elementy: pusta albo za duża partia to błąd całości, zły element jest odrzucany z kodem (partia trwa dalej)."""
    if not inputs:
        raise BatchInputError("Partia nie zawiera żadnej działki.")
    if len(inputs) > max_items:
        raise BatchTooLargeError(f"Partia ma {len(inputs)} działek; limit dla tego klucza to {max_items}.")
    prepared: list[PreparedItem] = []
    seen: set[str] = set()
    for item in inputs:
        identifier = " ".join(item.parcel_identifier.split())
        ref = item.ref.strip() if item.ref is not None and item.ref.strip() else None
        rejected: tuple[str, str] | None = None
        if not IDENTIFIER_MIN_LENGTH <= len(identifier) <= IDENTIFIER_MAX_LENGTH or _has_control_chars(item.parcel_identifier):
            rejected = (
                REJECT_INVALID_IDENTIFIER,
                f"Identyfikator działki ma mieć od {IDENTIFIER_MIN_LENGTH} do {IDENTIFIER_MAX_LENGTH} znaków, bez znaków sterujących.",
            )
        elif ref is not None and (len(ref) > REF_MAX_LENGTH or _has_control_chars(ref)):
            rejected = (REJECT_INVALID_REF, f"Referencja elementu ma najwyżej {REF_MAX_LENGTH} znaków, bez znaków sterujących.")
        elif identifier in seen:
            rejected = (REJECT_DUPLICATE, "Ten identyfikator występuje już wcześniej w partii; analiza liczona jest raz.")
        if rejected is not None:
            prepared.append(
                PreparedItem(
                    index=item.index,
                    parcel_identifier=identifier[:IDENTIFIER_MAX_LENGTH] if identifier else None,
                    ref=ref[:REF_MAX_LENGTH] if ref else None,
                    request=None,
                    rejected_code=rejected[0],
                    rejected_detail=rejected[1],
                )
            )
            continue
        seen.add(identifier)
        prepared.append(
            PreparedItem(
                index=item.index,
                parcel_identifier=identifier,
                ref=ref,
                request={"method": "parcel_id", "parcel_identifier": identifier},
            )
        )
    return prepared


def batch_request_hash(prepared: list[PreparedItem], label: str | None) -> str:
    return canonical_hash({"label": label, "items": [[item.index, item.parcel_identifier, item.ref] for item in prepared]})


def parse_csv(raw: bytes, *, max_bytes: int, max_rows: int) -> list[BatchItemInput]:
    """CSV z nagłówkiem (``parcel_identifier`` albo ``identyfikator``; opcjonalnie ``ref``), separator ``,`` lub ``;``, UTF-8 z BOM lub bez."""
    if len(raw) > max_bytes:
        raise BatchInputError(f"Plik CSV ma {len(raw)} bajtów; limit to {max_bytes}.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BatchInputError("Plik CSV musi być zakodowany w UTF-8.") from exc
    if "\x00" in text:
        raise BatchInputError("Plik CSV zawiera bajty zerowe.")
    first_line = text.split("\n", 1)[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows = iter(reader)
    try:
        header = next(rows)
    except StopIteration:
        raise BatchInputError("Plik CSV jest pusty.") from None
    names = [cell.strip().lower() for cell in header]
    id_position = next((i for i, name in enumerate(names) if name in _ID_COLUMNS), None)
    if id_position is None:
        raise BatchInputError(
            "Brak kolumny z identyfikatorem działki w nagłówku CSV (dozwolone nazwy: parcel_identifier, parcel_id, identyfikator)."
        )
    ref_position = next((i for i, name in enumerate(names) if name in _REF_COLUMNS), None)
    items: list[BatchItemInput] = []
    for row in rows:
        if not any(cell.strip() for cell in row):
            continue
        if len(items) >= max_rows + 1:  # wystarczy, by wykryć przekroczenie; reszty nie czytamy
            break
        identifier = row[id_position] if id_position < len(row) else ""
        ref = row[ref_position] if ref_position is not None and ref_position < len(row) else None
        items.append(BatchItemInput(index=len(items), parcel_identifier=identifier, ref=ref))
    return items


# --- eksport CSV (odporny na wstrzyknięcie formuły) -----------------------------------------------------------------------

_FORMULA_PREFIXES: Final[tuple[str, ...]] = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value: Any) -> str:
    """Komórka CSV: wartości zaczynające się od znaku formuły dostają apostrof, więc Excel/Calc nie wykona ich jako formuły."""
    if value is None:
        return ""
    text = str(value)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


class BatchService:
    """Przypadki użycia publicznego API analiz: przyjęcie partii i pojedynczej analizy, odczyt, anulowanie."""

    def __init__(self, store: BatchStore, *, installation_max_items: int, max_attempts: int) -> None:
        self._store = store
        self._installation_max_items = installation_max_items
        self._max_attempts = max_attempts

    def effective_max_items(self, limits: SubmissionLimits) -> int:
        return min(limits.max_batch_items, self._installation_max_items)

    def submit_batch(
        self,
        api_key_id: str,
        limits: SubmissionLimits,
        inputs: list[BatchItemInput],
        *,
        label: str | None,
        idempotency_key: str | None,
        request_id: str | None,
    ) -> BatchView:
        idempotency_key = check_idempotency_key(idempotency_key)
        if label is not None and (len(label) > LABEL_MAX_LENGTH or _has_control_chars(label)):
            raise BatchInputError(f"Etykieta partii ma najwyżej {LABEL_MAX_LENGTH} znaków, bez znaków sterujących.")
        prepared = prepare_items(inputs, max_items=self.effective_max_items(limits))
        batch_id, replayed = self._store.create_batch(
            api_key_id,
            limits,
            prepared,
            label=label,
            idempotency_key=idempotency_key,
            request_sha256=batch_request_hash(prepared, label),
            request_id=request_id,
        )
        view = self._store.get_batch(api_key_id, batch_id)
        assert view is not None  # partia właśnie powstała w tej samej bazie
        return BatchView(view.id, view.label, view.created_at, view.items, idempotent_replay=replayed)

    def submit_single(
        self,
        api_key_id: str,
        limits: SubmissionLimits,
        request: dict[str, Any],
        *,
        idempotency_key: str | None,
        request_id: str | None,
    ) -> SingleSubmission:
        return self._store.create_single(
            api_key_id,
            limits,
            request,
            idempotency_key=check_idempotency_key(idempotency_key),
            request_sha256=canonical_hash(request),
            request_id=request_id,
            max_attempts=self._max_attempts,
        )

    def get_batch(self, api_key_id: str, batch_id: str) -> BatchView | None:
        return self._store.get_batch(api_key_id, batch_id)

    def cancel_batch(self, api_key_id: str, batch_id: str) -> BatchView | None:
        return self._store.cancel_batch(api_key_id, batch_id)

    def owns_job(self, api_key_id: str, job_id: str) -> bool:
        return self._store.owns_job(api_key_id, job_id)

    def usage(self, api_key_id: str, limits: SubmissionLimits) -> KeyUsage:
        return self._store.usage(api_key_id, limits)

    def dispatch_pending(self, *, max_queue_depth: int) -> int:
        return self._store.dispatch_pending(max_queue_depth=max_queue_depth, max_attempts=self._max_attempts)
