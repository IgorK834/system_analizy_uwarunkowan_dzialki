"""Limity zasobów OCR i dużych dokumentów (AU-408 / #345).

Maszyneria limitów (czas, pamięć, CPU, kolejka, kill grupy procesów) jest testowana na podstawionych
obciążeniach procesu potomnego (``sleep``/alokacja/pętla CPU), a ścieżka dokumentowa — na syntetycznym
dużym skanie wygenerowanym w ``tmp_path`` (nie jest commitowany).
"""

from __future__ import annotations

import asyncio
import io
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import fitz
import pytest

from app.core.metrics import upstream_metrics
from app.modules.documents.infrastructure.ocr_tesseract import (
    TesseractOcrProvider,
    _OcrPayload,
    _ocr_pdf_sync,
)
from app.modules.documents.infrastructure.worker import (
    DocumentLimitError,
    DocumentMemoryLimitError,
    DocumentPageLimitError,
    DocumentPixelLimitError,
    DocumentWorkerBusyError,
    DocumentWorkerCrashedError,
    DocumentWorkerError,
    DocumentWorkerTimeoutError,
    ProcessDocumentWorker,
    WorkerLimits,
)
from app.schemas.source import SourceMetadata
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser import parse_mpzp_document
from app.services.mpzp_parser_extract import (
    OcrExtractionResult,
    OcrPageResult,
    extract_document_text,
)

LINUX = sys.platform.startswith("linux")


# --- Obciążenia procesu potomnego (muszą być na poziomie modułu: spawn je importuje) ---


def _sleep(seconds: float) -> str:
    time.sleep(seconds)
    return "done"


def _spawn_grandchild_and_sleep(pid_file: str) -> None:
    # Naśladuje ``tesseract`` uruchamiany jako podproces: po timeoutcie ma zginąć razem z dzieckiem.
    child = subprocess.Popen(["sleep", "60"])
    Path(pid_file).write_text(str(child.pid))
    time.sleep(60)


def _allocate_gib(gib: int) -> int:
    block = bytearray(gib * 1024**3)
    return len(block)


def _burn_cpu() -> None:
    while True:
        sum(range(10_000))


def _interval(path: str, hold: float) -> str:
    started = time.time()
    time.sleep(hold)
    with open(path, "a") as handle:
        handle.write(f"{started} {time.time()}\n")
    return path


def _crunch(seconds: float) -> int:
    end = time.monotonic() + seconds
    total = 0
    while time.monotonic() < end:
        total += sum(range(50_000))
    return total


def _fast_worker(**overrides: float | int) -> ProcessDocumentWorker:
    return ProcessDocumentWorker(WorkerLimits(**overrides))  # type: ignore[arg-type]


async def _run_or_skip(worker: ProcessDocumentWorker, function, *args):
    try:
        return await worker.run(function, *args)
    except PermissionError:  # pragma: no cover - sandbox bez semaforów multiprocessing
        pytest.skip("Sandbox hosta blokuje semafory multiprocessing.")


# --- Czas, pamięć, CPU, kill grupy ---


@pytest.mark.asyncio
async def test_wall_clock_timeout_raises_limit_error_and_records_metric() -> None:
    worker = _fast_worker(timeout_seconds=1.0)
    upstream_metrics.reset()
    started = time.monotonic()
    with pytest.raises(DocumentWorkerTimeoutError):
        await _run_or_skip(worker, _sleep, 60.0)
    assert time.monotonic() - started < 30
    assert upstream_metrics.snapshot()["ocr.outcome.timeout"] == 1


def _is_dead(pid: int) -> bool:
    """Martwy albo zombie (zabity, ale niezebrany: w kontenerze PID 1 to pytest i nie zbiera sierot)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    stat = Path(f"/proc/{pid}/stat")
    if stat.exists():
        return stat.read_text().rsplit(")", 1)[1].split()[0] == "Z"
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return not state or state.startswith("Z")


async def _wait_until_dead(pid: int) -> bool:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if _is_dead(pid):
            return True
        await asyncio.sleep(0.1)
    return False


@pytest.mark.skipif(not LINUX, reason="RLIMIT_AS jest wiarygodny tylko w kontenerze Linux.")
@pytest.mark.asyncio
async def test_memory_limit_is_reported_as_limit_error_not_a_crash() -> None:
    worker = _fast_worker(memory_mb=1200, timeout_seconds=60.0)
    with pytest.raises(DocumentMemoryLimitError):
        await _run_or_skip(worker, _allocate_gib, 4)


@pytest.mark.skipif(not LINUX, reason="RLIMIT_CPU jest wiarygodny tylko w kontenerze Linux.")
@pytest.mark.asyncio
async def test_cpu_limit_kills_busy_child_before_wall_clock() -> None:
    worker = _fast_worker(cpu_seconds=1, timeout_seconds=60.0)
    started = time.monotonic()
    with pytest.raises(DocumentWorkerCrashedError):
        await _run_or_skip(worker, _burn_cpu)
    assert time.monotonic() - started < 30


@pytest.mark.asyncio
async def test_all_limit_errors_share_one_family_and_ordinary_errors_do_not() -> None:
    for error in (
        DocumentWorkerTimeoutError,
        DocumentPageLimitError,
        DocumentPixelLimitError,
        DocumentMemoryLimitError,
        DocumentWorkerCrashedError,
        DocumentWorkerBusyError,
    ):
        assert issubclass(error, DocumentLimitError)
    assert not issubclass(DocumentWorkerError, DocumentLimitError)


# --- Współbieżność / kolejka ---


@pytest.mark.asyncio
async def test_concurrency_limit_serializes_jobs(tmp_path: Path) -> None:
    log = tmp_path / "intervals.txt"
    worker = _fast_worker(max_concurrency=1, queue_timeout_seconds=60.0, timeout_seconds=60.0)
    await asyncio.gather(*(_run_or_skip(worker, _interval, str(log), 0.4) for _ in range(3)))
    intervals = sorted(tuple(map(float, line.split())) for line in log.read_text().splitlines())
    assert len(intervals) == 3
    for (_, end_a), (start_b, _) in zip(intervals, intervals[1:]):
        assert start_b >= end_a - 0.01, "zadania nie mogą nakładać się przy max_concurrency=1"


@pytest.mark.asyncio
async def test_full_queue_degrades_instead_of_waiting_forever(tmp_path: Path) -> None:
    worker = _fast_worker(max_concurrency=1, queue_timeout_seconds=0.3, timeout_seconds=60.0)
    upstream_metrics.reset()
    first = asyncio.create_task(_run_or_skip(worker, _sleep, 3.0))
    await asyncio.sleep(0.2)  # pierwsze zadanie zajmuje jedyne miejsce
    with pytest.raises(DocumentWorkerBusyError):
        await worker.run(_sleep, 0.0)
    assert await first == "done"
    counters = upstream_metrics.snapshot()
    assert counters["ocr.outcome.busy"] == 1
    assert counters["ocr.outcome.ok"] == 1


@pytest.mark.asyncio
async def test_cancelled_request_kills_child_group_and_frees_the_slot(tmp_path: Path) -> None:
    pid_file = tmp_path / "grandchild.pid"
    worker = _fast_worker(max_concurrency=1, timeout_seconds=120.0)
    task = asyncio.create_task(_run_or_skip(worker, _spawn_grandchild_and_sleep, str(pid_file)))
    deadline = time.monotonic() + 60
    while not pid_file.exists() and time.monotonic() < deadline:
        await asyncio.sleep(0.1)
    assert pid_file.exists(), "dziecko powinno uruchomić podproces (naśladuje tesseract)"
    grandchild = int(pid_file.read_text())
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await _wait_until_dead(grandchild), "osierocony podproces nie może liczyć dalej"
    # Miejsce w kolejce wróciło: kolejne zadanie wykonuje się od razu.
    assert await asyncio.wait_for(_run_or_skip(worker, _sleep, 0.0), timeout=60) == "done"


# --- Pętla zdarzeń pozostaje responsywna ---


@pytest.mark.asyncio
async def test_event_loop_stays_responsive_while_expensive_job_runs() -> None:
    gaps: list[float] = []
    stop = asyncio.Event()

    async def ticker() -> None:
        last = time.monotonic()
        while not stop.is_set():
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    watcher = asyncio.create_task(ticker())
    worker = _fast_worker(timeout_seconds=60.0)
    started = time.monotonic()
    result = await _run_or_skip(worker, _crunch, 1.5)
    elapsed = time.monotonic() - started
    stop.set()
    await watcher
    assert result > 0
    assert elapsed >= 1.5
    # Praca CPU trwała >=1.5 s, a pętla nie zatrzymała się nigdy na dłużej niż ułamek sekundy.
    assert len(gaps) > 20
    assert max(gaps) < 0.5


# --- Limity stron i pikseli (bomby dekompresyjne) ---


def _blank_pdf(pages: int, width: float = 300, height: float = 200) -> bytes:
    document = fitz.open()
    for _ in range(pages):
        document.new_page(width=width, height=height)
    content = document.tobytes()
    document.close()
    return content


def test_page_limit_is_enforced_before_rasterization(monkeypatch) -> None:
    def explode(*args, **kwargs):  # rasteryzacja nie może się zacząć
        raise AssertionError("get_pixmap wywołano mimo przekroczenia limitu stron")

    monkeypatch.setattr(fitz.Page, "get_pixmap", explode)
    with pytest.raises(DocumentPageLimitError):
        _ocr_pdf_sync(_OcrPayload(_blank_pdf(3), "pol", 100, max_pages=2))


def test_tiny_file_with_gigantic_page_is_rejected_by_pixel_limit(monkeypatch) -> None:
    # 14400 x 14400 pt przy 300 dpi to ~3,6 mld pikseli; plik ma kilka kilobajtów.
    content = _blank_pdf(1, 14400, 14400)
    assert len(content) < 10_000

    def explode(*args, **kwargs):
        raise AssertionError("get_pixmap wywołano mimo przekroczenia limitu pikseli")

    monkeypatch.setattr(fitz.Page, "get_pixmap", explode)
    with pytest.raises(DocumentPixelLimitError):
        _ocr_pdf_sync(_OcrPayload(content, "pol", 300, max_page_pixels=40_000_000))


@pytest.mark.asyncio
async def test_provider_dispatches_limits_to_the_child_payload() -> None:
    class Recorder:
        limits = WorkerLimits(max_pages=7, max_page_pixels=123_456)
        payload: _OcrPayload | None = None

        async def run(self, function, payload):
            self.payload = payload
            return OcrExtractionResult(pages=[OcrPageResult(1, "x", 0.9)], engine_version="t", quality_score=0.9)

    recorder = Recorder()
    await TesseractOcrProvider(worker=recorder).extract_text_from_scan(b"%PDF")  # type: ignore[arg-type]
    assert recorder.payload is not None
    assert (recorder.payload.max_pages, recorder.payload.max_page_pixels) == (7, 123_456)


# --- Ścieżka dokumentowa: partial + DOCUMENT_TOO_EXPENSIVE ---


def _blob(content: bytes, name: str = "uchwala.pdf") -> DocumentBlob:
    return DocumentBlob(
        content=content,
        media_type="application/pdf",
        filename=name,
        source_metadata=SourceMetadata(source_name="MPZP_BIP", confidence=0.9, manual_review_required=False),
    )


class _LimitedProvider:
    def __init__(self, error: DocumentLimitError) -> None:
        self.error = error

    async def extract_text_from_scan(self, pdf_bytes: bytes):
        raise self.error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        DocumentPageLimitError("za dużo stron"),
        DocumentPixelLimitError("za dużo pikseli"),
        DocumentWorkerTimeoutError("czas"),
        DocumentMemoryLimitError("pamięć"),
        DocumentWorkerBusyError("kolejka"),
    ],
)
async def test_limit_errors_become_partial_with_document_too_expensive(error: DocumentLimitError) -> None:
    result = await parse_mpzp_document(_blob(_blank_pdf(2)), ["MN1"], _LimitedProvider(error))

    assert result.status == "partial"
    codes = {warning.code for warning in result.warnings}
    assert "DOCUMENT_TOO_EXPENSIVE" in codes
    assert "OCR_FAILED" not in codes
    assert result.document_audit is not None and result.document_audit.manual_review_required is True
    # Brak tekstu NIE jest „brakiem ograniczeń”: nie ma żadnego twierdzenia o treści uchwały.
    assert all(not zone.parameters for zone in result.zones)
    assert "ZONE_NOT_IN_DOCUMENT" not in codes


@pytest.mark.asyncio
async def test_text_layer_page_limit_uses_the_same_code(monkeypatch) -> None:
    monkeypatch.setattr("app.services.mpzp_parser_extract.settings.pdf_text_max_pages", 2)
    extraction = await extract_document_text(_blob(_blank_pdf(3)))
    assert extraction.limit_exceeded == "DOCUMENT_TOO_EXPENSIVE"
    assert extraction.pages == [] and extraction.manual_review_required is True


@pytest.mark.asyncio
async def test_large_pdf_text_layer_is_parsed_in_child_process(monkeypatch) -> None:
    monkeypatch.setattr("app.services.mpzp_parser_extract.settings.pdf_text_child_threshold_bytes", 0)
    worker = _fast_worker(timeout_seconds=60.0)
    monkeypatch.setattr("app.services.mpzp_parser_extract.shared_document_worker", lambda: worker)
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Ustala sie teren MN1. " * 20)
    content = document.tobytes()
    document.close()
    upstream_metrics.reset()

    try:
        extraction = await extract_document_text(_blob(content))
    except PermissionError:  # pragma: no cover
        pytest.skip("Sandbox hosta blokuje semafory multiprocessing.")

    assert extraction.limit_exceeded is None
    assert "MN1" in extraction.pages[0]
    assert upstream_metrics.snapshot()["ocr.outcome.ok"] == 1

    monkeypatch.setattr("app.services.mpzp_parser_extract.settings.pdf_text_max_pages", 0 + 1)
    two_pages = _blank_pdf(2)
    limited = await extract_document_text(_blob(two_pages))
    assert limited.limit_exceeded == "DOCUMENT_TOO_EXPENSIVE"
    assert upstream_metrics.snapshot()["ocr.outcome.pages"] == 1


def _noise_scan_pdf(path: Path, side: int) -> None:
    """Skan-podobny PDF: jeden obraz z nieskompresowanego szumu (nie da się go zmniejszyć)."""
    from PIL import Image

    image = Image.frombytes("L", (side, side), os.urandom(side * side))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=0)
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=buffer.getvalue())
    document.save(path)
    document.close()


@pytest.mark.asyncio
async def test_synthetic_50mb_scan_does_not_block_loop_and_degrades_to_partial(
    tmp_path: Path, monkeypatch
) -> None:
    pdf_path = tmp_path / "skan_50mb.pdf"
    _noise_scan_pdf(pdf_path, 7000)  # ~49 MB szumu
    content = pdf_path.read_bytes()
    assert len(content) > 45 * 1024 * 1024

    # Warstwę tekstową czytamy w wątku (dla czystości testu), OCR w procesie potomnym z krótkim limitem.
    monkeypatch.setattr("app.services.mpzp_parser_extract.settings.pdf_text_child_threshold_bytes", 10**10)
    provider = TesseractOcrProvider(
        worker=_fast_worker(timeout_seconds=1.0, queue_timeout_seconds=5.0),
        limits=WorkerLimits(timeout_seconds=1.0),
    )
    gaps: list[float] = []
    stop = asyncio.Event()

    async def ticker() -> None:
        last = time.monotonic()
        while not stop.is_set():
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    watcher = asyncio.create_task(ticker())
    started = time.monotonic()
    try:
        result = await parse_mpzp_document(_blob(content), ["MN1"], provider)
    except PermissionError:  # pragma: no cover
        stop.set()
        pytest.skip("Sandbox hosta blokuje semafory multiprocessing.")
    elapsed = time.monotonic() - started
    stop.set()
    await watcher

    assert result.status == "partial"
    assert "DOCUMENT_TOO_EXPENSIVE" in {warning.code for warning in result.warnings}
    assert elapsed < 60, "brak zawieszenia"
    # Pętla zdarzeń nie była blokowana na czas parsowania 50 MB ani OCR (próg z zapasem na wolne CI).
    assert max(gaps) < 1.0


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract jest w obrazie backendu, nie na każdym hoście.")
@pytest.mark.asyncio
async def test_real_tesseract_within_limits_still_reads_a_small_scan() -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1200, 300), "white")
    ImageDraw.Draw(image).text((80, 100), "UCHWALA NR 8", fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PDF", resolution=150)

    provider = TesseractOcrProvider(worker=_fast_worker(timeout_seconds=120.0), dpi=200)
    try:
        result = await provider.extract_text_from_scan(buffer.getvalue())
    except PermissionError:  # pragma: no cover
        pytest.skip("Sandbox hosta blokuje semafory multiprocessing.")
    assert result.pages[0].text.strip()
