"""Brak aktu w wykazie RU jest mówiony tylko z datą kompletnego i świeżego wykazu (dane syntetyczne, bez bazy)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from app.routers import pog_coverage


class _Result:
    def __init__(self, value: Any) -> None:
        self._value = value

    def scalar_one(self) -> Any:
        return self._value

    def first(self) -> Any:
        return self._value


class _Db:
    """Gmina bez lokalnych danych i bez aktu w wykazie; ``state`` to (czas synchronizacji, kompletność)."""

    def __init__(self, state: tuple[datetime, str | None] | None) -> None:
        self._state = state

    def execute(self, statement: Any, params: Any = None) -> _Result:
        return _Result(self._state if "last_seen_at" in str(statement) else False)


def _freeze(monkeypatch: pytest.MonkeyPatch, now: datetime) -> None:
    class _Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            return now

    monkeypatch.setattr(pog_coverage, "datetime", _Clock)


@pytest.mark.parametrize(
    ("synced", "listed_on"),
    [
        (datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc), "27.12.2026"),
        (datetime(2026, 12, 27, 23, 30, tzinfo=timezone.utc), "28.12.2026"),  # zima: UTC+1
        (datetime(2026, 7, 27, 22, 30, tzinfo=timezone.utc), "28.07.2026"),  # lato: UTC+2
        (datetime(2026, 12, 27, 22, 30, tzinfo=timezone.utc), "27.12.2026"),
    ],
)
def test_no_act_states_the_warsaw_date_of_the_listing(
    monkeypatch: pytest.MonkeyPatch, synced: datetime, listed_on: str
) -> None:
    _freeze(monkeypatch, synced + timedelta(days=2))  # odczyt dwa dni później nie zmienia daty wykazu
    lookup = pog_coverage.get_pog_commune_state("146501", _Db((synced, "true")))  # type: ignore[arg-type]
    assert lookup.status == "no_act_in_ru" and lookup.catalog_synced_at == synced
    assert lookup.detail == (
        f"W wykazie Rejestru Urbanistycznego z dnia {listed_on} nie ma planu ogólnego tej gminy. "
        "Nie dowodzi to, że gmina go nie uchwaliła."
    )


@pytest.mark.parametrize(
    "state",
    [
        None,  # wykaz nigdy nie zsynchronizowany
        (datetime.now(timezone.utc), "false"),  # wykaz niekompletny
        (datetime.now(timezone.utc), None),  # kompletność nieznana
        (datetime.now(timezone.utc) - timedelta(days=30), "true"),  # przeterminowany
    ],
)
def test_no_absence_claim_without_a_complete_fresh_listing(state: tuple[datetime, str | None] | None) -> None:
    lookup = pog_coverage.get_pog_commune_state("146501", _Db(state))  # type: ignore[arg-type]
    assert lookup.status == "unknown"
    assert "z dnia" not in lookup.detail and "nie ma planu" not in lookup.detail
