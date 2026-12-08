"""Adaptery wejścia/wyjścia zasilenia demo: podproces z poleceniem importu i klient HTTP publicznego API."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from typing import Any

import httpx

from app.demo_seed.runner import ApiError, CommandResult

MAX_RATE_LIMIT_RETRIES = 3
MAX_RETRY_AFTER_SECONDS = 65.0


def subprocess_runner(arguments: Sequence[str]) -> CommandResult:
    """Uruchamia polecenie importu: stderr (postęp) przechodzi na stderr tego procesu, stdout jest zbierany."""
    command = [sys.executable if arguments[0] == "python" else arguments[0], *arguments[1:]]
    completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=None, text=True, check=False)  # noqa: S603
    return CommandResult(completed.returncode, completed.stdout)


class HttpApi:
    """Klient JSON API backendu z jednym ponowieniem rozsądnym dla limitu 429 (``Retry-After``)."""

    def __init__(
        self,
        base_url: str,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 60.0,
    ) -> None:
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
        self._sleep = sleep

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            try:
                response = self._client.get(path, params=params)
            except httpx.HTTPError as exc:
                raise ApiError(f"{path}: {type(exc).__name__}") from exc
            if response.status_code == 429 and attempt < MAX_RATE_LIMIT_RETRIES:
                self._sleep(_retry_after(response))
                continue
            if response.status_code != 200:
                raise ApiError(f"{path}: HTTP {response.status_code}")
            try:
                return response.json()
            except ValueError as exc:
                raise ApiError(f"{path}: odpowiedź nie jest JSON-em") from exc
        raise ApiError(f"{path}: limit zapytań (429)")  # pragma: no cover - pętla zawsze zwraca albo zgłasza wcześniej


def _retry_after(response: httpx.Response) -> float:
    try:
        value = float(response.headers.get("Retry-After", ""))
    except ValueError:
        value = 60.0
    return min(max(value, 1.0), MAX_RETRY_AFTER_SECONDS)
