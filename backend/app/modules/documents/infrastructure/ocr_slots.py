"""Globalne sloty OCR między procesami aplikacji (#381, D-10).

Limit ``OCR_MAX_CONCURRENCY`` z #345 działał w obrębie jednego procesu (N workerów uvicorna = N × limit).
Teraz K = ``OCR_MAX_CONCURRENCY`` slotów to K sesyjnych blokad doradczych PostgreSQL
(``pg_try_advisory_lock`` na kluczach ``ocr-slot:0`` … ``ocr-slot:K-1``), więc limit obowiązuje wszystkie
procesy łączące się z jedną bazą.

* Slot to dedykowane połączenie (poza pulą żądań, ``AUTOCOMMIT``) trzymane przez cały czas zadania.
  Blokada jest sesyjna, więc znika razem z połączeniem: zwolnienie w ``finally`` (także przy anulowaniu
  i awarii procesu potomnego), a gdy umrze cały proces aplikacji — przy zamknięciu gniazda przez serwer.
* Oczekiwanie na wolny slot to odpytywanie co ``poll_seconds`` do terminu (``OCR_QUEUE_TIMEOUT_S``) na JEDNYM połączeniu czekającego (przy każdym odpytaniu sprawdzane są wszystkie K kluczy;
  w przeciążeniu nie ma więc otwierania i zamykania połączeń co poll);
  po jego przekroczeniu ``OcrSlotTimeoutError`` (worker zamienia go na ``DOCUMENT_TOO_EXPENSIVE``).
* Baza niedostępna (brak połączenia, błąd zapytania, dialekt inny niż PostgreSQL): kontrolowana degradacja
  do samego semafora lokalnego z ostrzeżeniem w logu i licznikiem ``ocr.slots.degraded`` — nigdy wyjątek.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Final

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.core.metrics import upstream_metrics
from app.db.session import advisory_lock_engine

logger = logging.getLogger(__name__)

SLOT_KEY_NAMESPACE: Final[str] = "ocr-slot:"
_LOCK_SQL: Final = text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))")


def slot_key(index: int) -> str:
    return f"{SLOT_KEY_NAMESPACE}{index}"


class OcrSlotTimeoutError(TimeoutError):
    """Żaden z K slotów nie zwolnił się przed terminem."""


def _close(connection: Connection) -> None:
    try:
        connection.close()  # zamknięcie sesji zwalnia blokadę doradczą
    except Exception:  # noqa: BLE001
        logger.warning("ocr_slots: nie udało się zamknąć połączenia slotu", exc_info=True)


class _Waiter:
    """Jedno połączenie czekającego, używane przez wszystkie próby (bez otwierania go przy każdym odpytaniu).

    Próba biegnie w wątku. Gdy czekający zostanie anulowany w trakcie próby, połączenia nie wolno zamknąć
    spod wątku: ``abandon`` oznacza porzucenie, a zamyka je dopiero wątek po zakończeniu próby.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._connection: Connection | None = None
        self._busy = False
        self._abandoned = False

    def try_acquire(self, slots: int) -> bool:
        """Próbuje zająć któryś z K slotów na własnym połączeniu (otwieranym przy pierwszej próbie)."""
        with self._lock:
            if self._abandoned:
                return False
            self._busy = True
        acquired = False
        try:
            if self._connection is None:
                self._connection = advisory_lock_engine().connect()
            for index in range(slots):
                if self._connection.execute(_LOCK_SQL, {"key": slot_key(index)}).scalar():
                    acquired = True
                    break
            return acquired
        except BaseException:
            self._drop()
            raise
        finally:
            with self._lock:
                self._busy = False
                if self._abandoned:
                    self._drop()
                    acquired = False

    def take(self) -> Connection | None:
        """Przekazuje połączenie z zajętym slotem wywołującemu (od teraz on je zamyka)."""
        with self._lock:
            connection, self._connection = self._connection, None
            return connection

    def abandon(self) -> None:
        """Zamyka połączenie (teraz albo po zakończeniu trwającej próby); wywoływane przy błędzie, terminie, anulowaniu."""
        with self._lock:
            self._abandoned = True
            if not self._busy:
                self._drop()

    def _drop(self) -> None:
        connection, self._connection = self._connection, None
        if connection is not None:
            _close(connection)


class GlobalOcrSlots:
    """Fabryka slotów: ``async with slots.hold(deadline)`` zajmuje jeden z K slotów globalnych."""

    def __init__(self, slots: Callable[[], int], poll_seconds: float = 0.25) -> None:
        self._slots = slots
        self._poll_seconds = poll_seconds

    @asynccontextmanager
    async def hold(self, deadline: float) -> AsyncIterator[None]:
        """Zajmuje slot do ``deadline`` (``time.monotonic``); przy degradacji przechodzi bez blokady."""
        connection = await self._acquire(deadline)
        try:
            yield
        finally:
            if connection is not None:
                _close(connection)
                upstream_metrics.increment("ocr.slots.released")

    async def _acquire(self, deadline: float) -> Connection | None:
        slots = max(1, self._slots())
        if advisory_lock_engine().dialect.name != "postgresql":
            return self._degraded("dialekt bazy nie wspiera blokad doradczych", None)
        waiter = _Waiter()
        try:
            while True:
                try:
                    acquired = await asyncio.to_thread(waiter.try_acquire, slots)
                except Exception as exc:  # noqa: BLE001 - baza niedostępna: degradacja, nie 500
                    return self._degraded("baza niedostępna", exc)
                if acquired:
                    connection = waiter.take()
                    upstream_metrics.increment("ocr.slots.acquired")
                    return connection
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    upstream_metrics.increment("ocr.slots.full")
                    raise OcrSlotTimeoutError("Wszystkie globalne sloty OCR są zajęte.")
                await asyncio.sleep(min(self._poll_seconds, remaining))
        finally:
            waiter.abandon()  # no-op po ``take``; w pozostałych przypadkach zamyka jedyne połączenie czekającego

    @staticmethod
    def _degraded(reason: str, exc: BaseException | None) -> None:
        logger.warning(
            "ocr_slots: %s, globalny limit OCR zastąpiony semaforem lokalnym", reason, exc_info=exc
        )
        upstream_metrics.increment("ocr.slots.degraded")
        return None
