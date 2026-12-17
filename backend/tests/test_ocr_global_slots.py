"""Globalny limit równoległości OCR między procesami (#381, D-10).

Sloty to sesyjne blokady doradcze PostgreSQL. Test dwóch procesów uruchamia dwa prawdziwe procesy systemowe
(``spawn``), z których każdy ma własny worker, własny semafor i własne połączenia z bazą; zadania to
podstawione obciążenia procesu potomnego (``sleep``), więc sprawdza się samą maszynerię limitu, a nie tesseract.
"""

from __future__ import annotations

import asyncio
import logging
import multiprocessing
import os
import time
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from app.core.metrics import upstream_metrics
from app.db.session import advisory_lock_engine
from app.modules.documents.infrastructure import ocr_slots
from app.modules.documents.infrastructure.ocr_slots import slot_key
from app.modules.documents.infrastructure.worker import (
    DocumentWorkerBusyError,
    DocumentWorkerCrashedError,
    ProcessDocumentWorker,
    WorkerLimits,
)

pytestmark = pytest.mark.integration



# --- Obciążenia procesu potomnego (poziom modułu: spawn je importuje) ---


def _interval(path: str, hold: float) -> str:
    started = time.time()
    time.sleep(hold)
    with open(path, "a") as handle:
        handle.write(f"{started} {time.time()}\n")
    return "done"


def _sleep(seconds: float) -> str:
    time.sleep(seconds)
    return "done"


def _die() -> None:
    os._exit(1)  # naśladuje zabicie dziecka przez SIGKILL/limit CPU


def _worker(*, concurrency: int = 1, queue: float = 60.0, enabled: bool = True) -> ProcessDocumentWorker:
    return ProcessDocumentWorker(
        WorkerLimits(
            max_concurrency=concurrency,
            queue_timeout_seconds=queue,
            timeout_seconds=60.0,
            global_limit=enabled,
            slot_poll_seconds=0.05,
        )
    )


def _process_main(log: str, jobs: int, hold: float, enabled: bool) -> None:
    """Treść jednego procesu aplikacji: własny worker (``OCR_MAX_CONCURRENCY=1``) i kilka zadań naraz."""

    async def go() -> None:
        worker = _worker(enabled=enabled)
        await asyncio.gather(*(worker.run(_interval, log, hold) for _ in range(jobs)))

    asyncio.run(go())


def _read_intervals(path: Path) -> list[tuple[float, float]]:
    return sorted(tuple(map(float, line.split())) for line in path.read_text().splitlines())  # type: ignore[misc]


def _overlaps(intervals: list[tuple[float, float]]) -> bool:
    return any(start_b < end_a - 0.01 for (_, end_a), (start_b, _) in zip(intervals, intervals[1:]))


def _slot_is_free(index: int = 0) -> bool:
    """Czy slot można zająć z osobnego połączenia (czyli nikt go nie trzyma)."""
    from sqlalchemy import text

    with advisory_lock_engine().connect() as connection:
        got = bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"), {"key": slot_key(index)}
            ).scalar()
        )
        if got:
            connection.execute(text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"), {"key": slot_key(index)})
        return got


def _run_two_processes(log: Path, enabled: bool) -> None:
    context = multiprocessing.get_context("spawn")
    processes = [
        context.Process(target=_process_main, args=(str(log), 2, 0.6, enabled), daemon=False) for _ in range(2)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=180)
        assert process.exitcode == 0, f"proces aplikacji zakończył się kodem {process.exitcode}"


@pytest.fixture(autouse=True)
def _clean_metrics():
    upstream_metrics.reset()
    yield


# --- Dwa procesy aplikacji z OCR_MAX_CONCURRENCY=1 ---


def test_two_app_processes_never_run_ocr_concurrently(tmp_path: Path) -> None:
    log = tmp_path / "intervals.txt"
    _run_two_processes(log, enabled=True)
    intervals = _read_intervals(log)
    assert len(intervals) == 4
    assert not _overlaps(intervals), f"OCR w dwóch procesach nałożył się: {intervals}"
    assert _slot_is_free()


def test_without_the_global_limit_two_processes_do_overlap(tmp_path: Path) -> None:
    """Kontrola: ten sam układ bez globalnego limitu nakłada się — test powyżej faktycznie coś dowodzi."""
    log = tmp_path / "intervals.txt"
    _run_two_processes(log, enabled=False)
    assert _overlaps(_read_intervals(log))


@pytest.mark.asyncio
async def test_two_workers_with_separate_connections_serialize_in_one_process(tmp_path: Path) -> None:
    log = tmp_path / "intervals.txt"
    first, second = _worker(), _worker()  # dwa workery = dwa semafory = dwa „procesy” z punktu widzenia limitu lokalnego
    await asyncio.gather(*(w.run(_interval, str(log), 0.4) for w in (first, second, first, second)))
    intervals = _read_intervals(log)
    assert len(intervals) == 4 and not _overlaps(intervals)
    counters = upstream_metrics.snapshot()
    assert counters["ocr.slots.acquired"] == 4 and counters["ocr.slots.released"] == 4


@pytest.mark.asyncio
async def test_k_slots_allow_exactly_k_concurrent_jobs(tmp_path: Path) -> None:
    log = tmp_path / "intervals.txt"
    workers = [_worker(concurrency=2) for _ in range(3)]
    started = time.monotonic()
    await asyncio.gather(*(w.run(_interval, str(log), 0.8) for w in workers))
    elapsed = time.monotonic() - started
    intervals = _read_intervals(log)
    # Trzy zadania przy K=2: dwa naraz, trzecie po nich (dwie „fale”), nigdy trzy naraz.
    assert len(intervals) == 3
    assert intervals[2][0] >= min(intervals[0][1], intervals[1][1]) - 0.05
    assert elapsed >= 1.5


# --- Pełna kolejka ---


@pytest.mark.asyncio
async def test_full_global_queue_degrades_to_busy_like_before() -> None:
    holder, waiter = _worker(), _worker(queue=0.4)
    first = asyncio.create_task(holder.run(_sleep, 2.0))
    await asyncio.sleep(0.5)  # holder zajął jedyny globalny slot
    with pytest.raises(DocumentWorkerBusyError):
        await waiter.run(_sleep, 0.0)
    assert await first == "done"
    counters = upstream_metrics.snapshot()
    assert counters["ocr.outcome.busy"] == 1 and counters["ocr.slots.full"] == 1
    assert _slot_is_free()


@pytest.mark.asyncio
async def test_a_waiting_request_polls_on_one_connection() -> None:
    """Przeciążenie nie może mnożyć połączeń: czekający otwiera jedno i używa go przy każdym odpytaniu."""
    from sqlalchemy import event

    engine = advisory_lock_engine()
    connects: list[int] = []
    queries: list[int] = []

    def on_connect(*_args) -> None:
        connects.append(1)

    def on_execute(*_args) -> None:
        queries.append(1)

    holder = asyncio.create_task(_worker().run(_sleep, 3.0))
    await asyncio.sleep(0.6)  # holder trzyma jedyny slot
    event.listen(engine, "connect", on_connect)
    event.listen(engine, "before_cursor_execute", on_execute)
    try:
        with pytest.raises(DocumentWorkerBusyError):
            await _worker(queue=1.0).run(_sleep, 0.0)
    finally:
        event.remove(engine, "connect", on_connect)
        event.remove(engine, "before_cursor_execute", on_execute)
    assert len(queries) >= 10, f"czekający powinien odpytać wielokrotnie, a odpytał {len(queries)} razy"
    assert len(connects) == 1, f"jedno połączenie na czekającego, a otwarto {len(connects)}"
    assert await holder == "done"
    assert _slot_is_free()


# --- Zwolnienie slotu ---


@pytest.mark.asyncio
async def test_slot_is_released_when_the_request_is_cancelled() -> None:
    worker = _worker()
    task = asyncio.create_task(worker.run(_sleep, 30.0))
    await asyncio.sleep(1.0)
    assert not _slot_is_free(), "w trakcie zadania slot musi być zajęty"
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert _slot_is_free()
    assert await asyncio.wait_for(_worker().run(_sleep, 0.0), timeout=60) == "done"


@pytest.mark.asyncio
async def test_slot_is_released_when_the_child_process_crashes() -> None:
    worker = _worker()
    with pytest.raises(DocumentWorkerCrashedError):
        await worker.run(_die)
    assert _slot_is_free()
    counters = upstream_metrics.snapshot()
    assert counters["ocr.outcome.crashed"] == 1 and counters["ocr.slots.released"] == 1
    assert await asyncio.wait_for(worker.run(_sleep, 0.0), timeout=60) == "done"


@pytest.mark.asyncio
async def test_slot_is_released_when_the_job_raises_an_ordinary_error() -> None:
    worker = _worker()
    with pytest.raises(Exception):
        await worker.run(_interval, "/nonexistent-dir/x.txt", 0.0)
    assert _slot_is_free()


@pytest.mark.asyncio
async def test_cancelling_a_waiting_request_does_not_leak_a_slot_or_connection() -> None:
    holder = _worker()
    first = asyncio.create_task(holder.run(_sleep, 2.0))
    await asyncio.sleep(0.5)
    waiter = asyncio.create_task(_worker().run(_sleep, 0.0))
    await asyncio.sleep(0.3)  # czeka w odpytywaniu o slot
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert await first == "done"
    assert _slot_is_free()
    counters = upstream_metrics.snapshot()
    assert counters["ocr.slots.acquired"] == counters["ocr.slots.released"] == 1


# --- Baza niedostępna: kontrolowana degradacja ---


@pytest.mark.asyncio
async def test_unavailable_database_degrades_to_the_local_semaphore(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    dead = create_engine(
        "postgresql+psycopg2://nobody:x@127.0.0.1:1/none",
        poolclass=NullPool,
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 1},
    )
    monkeypatch.setattr(ocr_slots, "advisory_lock_engine", lambda: dead)
    log = tmp_path / "intervals.txt"
    worker = _worker()
    with caplog.at_level(logging.WARNING, logger=ocr_slots.logger.name):
        results = await asyncio.gather(*(worker.run(_interval, str(log), 0.3) for _ in range(2)))
    assert results == ["done", "done"]  # nie 500 ani Busy: zadania się wykonały
    assert not _overlaps(_read_intervals(log)), "semafor lokalny nadal serializuje zadania"
    assert any("semaforem lokalnym" in record.getMessage() for record in caplog.records)
    assert upstream_metrics.snapshot()["ocr.slots.degraded"] == 2


@pytest.mark.asyncio
async def test_non_postgres_dialect_degrades_without_connecting(monkeypatch: pytest.MonkeyPatch) -> None:
    sqlite = create_engine("sqlite://")
    monkeypatch.setattr(ocr_slots, "advisory_lock_engine", lambda: sqlite)
    assert await _worker().run(_sleep, 0.0) == "done"
    assert upstream_metrics.snapshot()["ocr.slots.degraded"] == 1


@pytest.mark.asyncio
async def test_global_limit_can_be_switched_off() -> None:
    assert await _worker(enabled=False).run(_sleep, 0.0) == "done"
    assert "ocr.slots.acquired" not in upstream_metrics.snapshot()


def test_settings_enable_the_global_limit_by_default() -> None:
    from app.core.settings import Settings

    assert Settings().ocr_global_limit_enabled is True
    assert WorkerLimits.from_settings().global_limit is True
