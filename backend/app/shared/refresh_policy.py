"""Polityka ``force_refresh`` wobec ujemnych wpisów cache źródeł (#383, D-16).

Zapamiętana awaria albo niepewność źródła (np. ``unknown`` pokrycia KIUT, błąd Rejestru Urbanistycznego) chroni źródło
przed lawiną ponowień, ale nie może blokować świadomego odświeżenia. Żądanie z ``force_refresh=true`` ustawia znacznik
w ``ContextVar`` (propaguje się do zadań ``asyncio`` i wątków ``asyncio.to_thread``), a cache'e źródeł pomijają wtedy
wyłącznie wpisy **ujemne**. Wpisy dodatnie, limity zapytań i single-flight działają bez zmian, a zwykłe żądania w oknie
TTL nadal są chronione.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Final

_BYPASS_NEGATIVE_CACHE: Final[ContextVar[bool]] = ContextVar("bypass_negative_cache", default=False)


def negative_cache_bypassed() -> bool:
    """Czy bieżące żądanie (``force_refresh``) ma pomijać ujemne wpisy cache źródeł."""
    return _BYPASS_NEGATIVE_CACHE.get()


@contextmanager
def negative_cache_bypass(enabled: bool) -> Iterator[None]:
    """Włącza (``enabled=True``) pomijanie ujemnych wpisów cache na czas bloku."""
    token = _BYPASS_NEGATIVE_CACHE.set(enabled)
    try:
        yield
    finally:
        _BYPASS_NEGATIVE_CACHE.reset(token)
