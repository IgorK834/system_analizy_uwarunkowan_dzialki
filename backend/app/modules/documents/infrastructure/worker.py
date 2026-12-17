"""Izolowany worker procesowy dla kosztownego PDF/OCR (AU-408).

Każde zadanie działa w osobnym procesie potomnym z limitami zasobów
(``RLIMIT_AS``/``RLIMIT_CPU`` na Linuksie), limitem czasu zegarowego (po nim
cała grupa procesów, razem z podprocesem ``tesseract``, jest zabijana) oraz
ograniczoną współbieżnością: najwyżej ``max_concurrency`` zadań naraz — w procesie
(semafor) i globalnie we wszystkich procesach aplikacji (sloty z blokad doradczych
PostgreSQL, ``ocr_slots``; #381) — kolejne czekają w kolejce co najwyżej
``queue_timeout_seconds`` i dopiero wtedy są odrzucane. Pętla zdarzeń API nigdy nie wykonuje pracy CPU dokumentu.

Każde przekroczenie limitu kończy się wyjątkiem z rodziny
``DocumentLimitError`` — wywołujący zamienia go na wynik ``partial`` z kodem
``DOCUMENT_TOO_EXPENSIVE``; brak tekstu nigdy nie oznacza braku ograniczeń.
"""

from __future__ import annotations

import asyncio
import multiprocessing
import os
import signal
import sys
import time
import weakref
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, TypeVar

from app.core.metrics import upstream_metrics
from app.modules.documents.infrastructure.ocr_slots import GlobalOcrSlots, OcrSlotTimeoutError

T = TypeVar("T")

# Kod powodu widoczny w wyniku dokumentu/parsera (rejestr: mpzp_contract).
DOCUMENT_TOO_EXPENSIVE = "DOCUMENT_TOO_EXPENSIVE"


class DocumentWorkerError(RuntimeError):
    """Kontrolowany błąd izolowanego przetwarzania dokumentu."""


class DocumentLimitError(DocumentWorkerError):
    """Dokument przekroczył limit zasobów — wynik ma być ``DOCUMENT_TOO_EXPENSIVE``."""

    outcome = "limit"


class DocumentWorkerTimeoutError(DocumentLimitError):
    """Worker przekroczył limit czasu."""

    outcome = "timeout"


class DocumentPageLimitError(DocumentLimitError):
    """Dokument przekroczył jawny limit liczby stron."""

    outcome = "pages"


class DocumentPixelLimitError(DocumentLimitError):
    """Strona po rasteryzacji przekroczyłaby limit pikseli (bomba dekompresyjna)."""

    outcome = "pixels"


class DocumentMemoryLimitError(DocumentLimitError):
    """Proces potomny wyczerpał limit pamięci."""

    outcome = "memory"


class DocumentWorkerCrashedError(DocumentLimitError):
    """Proces potomny zginął (zwykle SIGXCPU/SIGKILL z limitu CPU lub pamięci)."""

    outcome = "crashed"


class DocumentWorkerBusyError(DocumentLimitError):
    """Kolejka zadań nie zwolniła miejsca w dozwolonym czasie."""

    outcome = "busy"


@dataclass(frozen=True)
class WorkerLimits:
    """Limity zasobów pojedynczego zadania dokumentowego."""

    timeout_seconds: float = 120.0
    cpu_seconds: int = 90
    max_pages: int = 120
    memory_mb: int = 1536
    max_concurrency: int = 2
    queue_timeout_seconds: float = 60.0
    # Limit pikseli jednej strony po rasteryzacji (A3 w 300 dpi ~ 17 Mpx).
    max_page_pixels: int = 40_000_000
    # Globalny limit między procesami (PostgreSQL, #381). W samym obiekcie domyślnie wyłączony, a włączany
    # z ustawień (``OCR_GLOBAL_LIMIT_ENABLED``), żeby testy jednostkowe workera bez bazy były hermetyczne.
    global_limit: bool = False
    slot_poll_seconds: float = 0.25

    @classmethod
    def from_settings(cls) -> "WorkerLimits":
        from app.core.settings import settings

        return cls(
            timeout_seconds=settings.ocr_timeout_s,
            cpu_seconds=settings.ocr_cpu_s,
            max_pages=settings.ocr_max_pages,
            memory_mb=settings.ocr_memory_mb,
            max_concurrency=settings.ocr_max_concurrency,
            queue_timeout_seconds=settings.ocr_queue_timeout_s,
            max_page_pixels=settings.ocr_max_page_pixels,
            global_limit=settings.ocr_global_limit_enabled,
        )


def _become_group_leader() -> None:
    """Inicjalizator procesu potomnego: własna grupa, by zabić też ``tesseract``."""
    if os.name == "posix":
        try:
            os.setsid()
        except OSError:
            pass


def _run_with_resource_limits(
    function: Callable[..., T],
    args: tuple[Any, ...],
    limits: WorkerLimits,
) -> T:
    # RLIMIT_AS jest wiarygodny w docelowym kontenerze Linux. macOS ma inną
    # semantykę pamięci wirtualnej, dlatego lokalnie pozostaje limit czasu/stron.
    if sys.platform.startswith("linux"):
        import resource

        memory_bytes = limits.memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
        resource.setrlimit(
            resource.RLIMIT_CPU,
            (limits.cpu_seconds, limits.cpu_seconds + 1),
        )
    return function(*args)


class ProcessDocumentWorker:
    """Uruchamia jedno zadanie w osobnym procesie z ograniczonymi zasobami."""

    def __init__(self, limits: WorkerLimits | None = None) -> None:
        self.limits = limits or WorkerLimits()
        # Semafor jest związany z pętlą zdarzeń (TestClient/asyncio.run tworzą
        # własne pętle), a limit obowiązuje w obrębie procesu aplikacji.
        self._slots: weakref.WeakKeyDictionary[
            asyncio.AbstractEventLoop, asyncio.Semaphore
        ] = weakref.WeakKeyDictionary()
        self._global_slots = GlobalOcrSlots(
            lambda: self.limits.max_concurrency, self.limits.slot_poll_seconds
        )

    def _semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        semaphore = self._slots.get(loop)
        if semaphore is None:
            semaphore = asyncio.Semaphore(max(1, self.limits.max_concurrency))
            self._slots[loop] = semaphore
        return semaphore

    async def run(
        self,
        function: Callable[..., T],
        *args: Any,
    ) -> T:
        semaphore = self._semaphore()
        deadline = time.monotonic() + self.limits.queue_timeout_seconds
        try:
            if semaphore.locked():
                await asyncio.wait_for(
                    semaphore.acquire(),
                    timeout=self.limits.queue_timeout_seconds,
                )
            else:
                await semaphore.acquire()
        except TimeoutError as exc:
            upstream_metrics.increment("ocr.outcome.busy")
            raise DocumentWorkerBusyError(
                "Kolejka kosztownych dokumentów jest pełna."
            ) from exc
        try:
            if not self.limits.global_limit:
                return await self._measured(function, args)
            # Globalny slot (PostgreSQL) zwalniany w ``finally`` menedżera kontekstu: także przy anulowaniu
            # i awarii procesu potomnego. Czas oczekiwania na semafor wlicza się w ``queue_timeout_seconds``.
            try:
                async with self._global_slots.hold(deadline):
                    return await self._measured(function, args)
            except OcrSlotTimeoutError as exc:
                upstream_metrics.increment("ocr.outcome.busy")
                raise DocumentWorkerBusyError(
                    "Kolejka kosztownych dokumentów jest pełna."
                ) from exc
        finally:
            semaphore.release()

    async def _measured(self, function: Callable[..., T], args: tuple[Any, ...]) -> T:
        started = time.monotonic()
        outcome = "ok"
        try:
            return await self._run_in_child(function, args)
        except DocumentLimitError as exc:
            outcome = exc.outcome
            raise
        except BaseException:
            outcome = "error"
            raise
        finally:
            upstream_metrics.increment("ocr.runs")
            upstream_metrics.increment(
                "ocr.duration_ms_total",
                max(1, int((time.monotonic() - started) * 1000)),
            )
            upstream_metrics.increment(f"ocr.outcome.{outcome}")

    async def _run_in_child(
        self, function: Callable[..., T], args: tuple[Any, ...]
    ) -> T:
        context = multiprocessing.get_context("spawn")
        executor = ProcessPoolExecutor(
            max_workers=1,
            mp_context=context,
            initializer=_become_group_leader,
        )
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(
            executor,
            _run_with_resource_limits,
            function,
            args,
            self.limits,
        )
        try:
            return await asyncio.wait_for(
                future, timeout=self.limits.timeout_seconds
            )
        except TimeoutError as exc:
            future.cancel()
            _terminate_executor_workers(executor)
            raise DocumentWorkerTimeoutError(
                "Przetwarzanie dokumentu przekroczyło limit czasu."
            ) from exc
        except asyncio.CancelledError:
            # Klient rozłączył się / żądanie anulowano: nie zostawiamy procesu.
            _terminate_executor_workers(executor)
            raise
        except DocumentWorkerError:
            raise
        except MemoryError as exc:
            raise DocumentMemoryLimitError(
                "Przetwarzanie dokumentu przekroczyło limit pamięci."
            ) from exc
        except BrokenProcessPool as exc:
            raise DocumentWorkerCrashedError(
                "Proces przetwarzania dokumentu zakończył się nagle "
                "(prawdopodobnie limit CPU lub pamięci)."
            ) from exc
        except Exception as exc:
            raise DocumentWorkerError(
                f"Worker dokumentu zakończył się błędem {type(exc).__name__}."
            ) from exc
        finally:
            # Każde wywołanie ma własny executor. Musimy zaczekać na jego
            # wątek zarządzający i proces, bo pozostawione wątki blokowały
            # późniejsze portale TestClient i w runtime kumulowały zasoby.
            # Oczekiwanie idzie w wątku, by nie blokować pętli zdarzeń.
            await asyncio.to_thread(
                executor.shutdown, wait=True, cancel_futures=True
            )


def _terminate_executor_workers(executor: ProcessPoolExecutor) -> None:
    """Kończy proces po timeout; Python 3.13 nie ma jeszcze publicznego API.

    Zabijana jest cała grupa procesów dziecka (dziecko jest liderem grupy dzięki
    ``_become_group_leader``), żeby osierocony ``tesseract`` nie liczył dalej.
    """
    processes = getattr(executor, "_processes", None)
    if not isinstance(processes, dict):
        return
    for process in processes.values():
        if not process.is_alive():
            continue
        pid = getattr(process, "pid", None)
        if os.name == "posix" and isinstance(pid, int) and pid > 1:
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        process.terminate()


@lru_cache(maxsize=1)
def shared_document_worker() -> ProcessDocumentWorker:
    """Jeden worker (jedna kolejka) dla OCR i ciężkiego parsowania PDF."""
    return ProcessDocumentWorker(WorkerLimits.from_settings())
