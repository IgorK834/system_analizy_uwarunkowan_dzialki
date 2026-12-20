"""Postęp analizy dla zadań asynchronicznych (#338, ADR-045).

Orkiestrator nie zna kolejki zadań: ``stage()`` (``app/core/timing.py``) zgłasza początek i koniec etapu, a
``publish_partial`` — wynik cząstkowy sekcji, do ujścia związanego z bieżącym kontekstem (``ContextVar``). Poza zadaniem
(``POST /analyze?wait=true``, testy, skrypty) ujścia nie ma i każde wywołanie kosztuje jedno odczytanie ``ContextVar``.

``asyncio.gather``/``create_task`` i ``asyncio.to_thread`` kopiują kontekst, więc etapy z zadań współbieżnych i wątków
roboczych trafiają do tego samego ujścia; ujście musi być bezpieczne wątkowo i nie może blokować.
"""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar, Token
from typing import Any, Protocol


class ProgressSink(Protocol):
    def stage_started(self, name: str) -> None: ...

    def stage_finished(self, name: str, completed: bool) -> None: ...

    def partial(self, section: str, data: dict[str, Any]) -> None: ...


_sink_var: ContextVar[ProgressSink | None] = ContextVar("analysis_progress_sink", default=None)


def bind_progress(sink: ProgressSink) -> Token[ProgressSink | None]:
    return _sink_var.set(sink)


def unbind_progress(token: Token[ProgressSink | None]) -> None:
    _sink_var.reset(token)


def current_progress() -> ProgressSink | None:
    return _sink_var.get()


def stage_started(name: str) -> None:
    sink = _sink_var.get()
    if sink is not None:
        sink.stage_started(name)


def stage_finished(name: str, completed: bool = True) -> None:
    sink = _sink_var.get()
    if sink is not None:
        sink.stage_finished(name, completed)


def publish_partial(section: str, build: Callable[[], dict[str, Any]]) -> None:
    """Zgłasza wynik cząstkowy sekcji; ``build`` jest wywoływane tylko, gdy istnieje ujście (bez kosztu serializacji poza zadaniem).

    Błąd budowania wyniku cząstkowego nigdy nie przerywa analizy — to dodatek do postępu, nie część wyniku.
    """
    sink = _sink_var.get()
    if sink is None:
        return
    try:
        sink.partial(section, build())
    except Exception:  # noqa: BLE001 - postęp jest best-effort
        return
