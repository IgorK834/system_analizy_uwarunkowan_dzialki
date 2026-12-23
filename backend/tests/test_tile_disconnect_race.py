"""Kafel gotowy w chwili, gdy ``is_disconnected()`` jest w trakcie sprawdzania, nie może zawiesić żądania.

``Request.is_disconnected()`` czyta ASGI ``receive`` wewnątrz anulowanego ``anyio.CancelScope``. Natywne
``Task.cancel()`` trafiające w to okno bywa pochłaniane przez zakres anyio, więc zadanie odpytujące o
rozłączenie działało dalej, a gotowy kafel nie był odsyłany, dopóki klient się nie rozłączył.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi import Request

from app.routers.map_tiles import _load_tile_until_disconnect


def _connected_request() -> Request:
    """Żądanie klienta, który się nie rozłącza: ``receive`` nie dostarcza kolejnej wiadomości (jak w uvicorn po treści GET)."""

    async def receive() -> dict[str, object]:
        await asyncio.Event().wait()
        raise AssertionError("nieosiągalne")

    return Request({"type": "http", "method": "GET", "path": "/", "headers": []}, receive)


class _ProxyReadyAfter:
    """Kafel gotowy po ``loop_iterations`` obiegach pętli, czyli w różnych fazach pierwszego sprawdzenia rozłączenia."""

    def __init__(self, loop_iterations: int) -> None:
        self._loop_iterations = loop_iterations

    async def get_tile(self, z: int, x: int, y: int) -> str:
        for _ in range(self._loop_iterations):
            await asyncio.sleep(0)
        return "tile"


@pytest.mark.parametrize("loop_iterations", range(8))
def test_ready_tile_is_returned_whatever_phase_the_disconnect_poll_is_in(loop_iterations: int) -> None:
    async def scenario() -> object:
        proxy = _ProxyReadyAfter(loop_iterations)
        return await asyncio.wait_for(_load_tile_until_disconnect(_connected_request(), proxy, 1, 1, 1), timeout=2)

    assert asyncio.run(scenario()) == "tile"


def test_disconnected_client_cancels_the_tile_fetch() -> None:
    cancelled = False

    class _SlowProxy:
        async def get_tile(self, z: int, x: int, y: int) -> str:
            nonlocal cancelled
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled = True
                raise
            return "tile"

    async def receive() -> dict[str, object]:
        return {"type": "http.disconnect"}

    async def scenario() -> object:
        request = Request({"type": "http", "method": "GET", "path": "/", "headers": []}, receive)
        return await asyncio.wait_for(_load_tile_until_disconnect(request, _SlowProxy(), 1, 1, 1), timeout=2)

    assert asyncio.run(scenario()) is None
    assert cancelled


def test_cancelled_handler_leaves_no_task_behind() -> None:
    async def scenario() -> int:
        class _SlowProxy:
            async def get_tile(self, z: int, x: int, y: int) -> str:
                await asyncio.sleep(60)
                return "tile"

        handler = asyncio.create_task(_load_tile_until_disconnect(_connected_request(), _SlowProxy(), 1, 1, 1))
        await asyncio.sleep(0.12)
        handler.cancel()
        with pytest.raises(asyncio.CancelledError):
            await handler
        await asyncio.sleep(0.2)
        return len(asyncio.all_tasks()) - 1

    assert asyncio.run(scenario()) == 0
