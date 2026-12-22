"""Zasady harmonogramu obserwacji (#347, ADR-068): ponawianie po błędzie i dopuszczalne interwały — bez bazy i zegara."""

from __future__ import annotations

from typing import Final

RETRY_BASE_MINUTES: Final[int] = 15
RETRY_MAX_MINUTES: Final[int] = 24 * 60

OUTCOME_CHANGED: Final[str] = "changed"
OUTCOME_UNCHANGED: Final[str] = "unchanged"
OUTCOME_UNVERIFIED: Final[str] = "unverified"
OUTCOME_FAILED: Final[str] = "failed"
OUTCOMES: Final[tuple[str, ...]] = (OUTCOME_CHANGED, OUTCOME_UNCHANGED, OUTCOME_UNVERIFIED, OUTCOME_FAILED)

TRIGGER_SCHEDULE: Final[str] = "schedule"
TRIGGER_RELEASE: Final[str] = "release"
TRIGGER_MANUAL: Final[str] = "manual"
TRIGGERS: Final[tuple[str, ...]] = (TRIGGER_SCHEDULE, TRIGGER_RELEASE, TRIGGER_MANUAL)


def retry_delay_minutes(consecutive_failures: int) -> int:
    """Opóźnienie kolejnej próby po błędzie sprawdzenia: 15 min, 30, 60, … do doby (wykładniczo)."""
    if consecutive_failures <= 0:
        return 0
    return min(RETRY_BASE_MINUTES * 2 ** (consecutive_failures - 1), RETRY_MAX_MINUTES)


def clamp_interval(days: int, *, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, days))
