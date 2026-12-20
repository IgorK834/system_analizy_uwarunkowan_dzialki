"""Przypadek użycia: linie energetyczne w otoczeniu działki (#391, Task 24.14).

Warstwa aplikacyjna zna wyłącznie port indeksu linii — lokalne wydanie BDOT10k w PostGIS dostarcza infrastruktura. Wynik
zawsze niesie provenance i metadane wyszukiwania, także gdy linii nie znaleziono albo zapytanie się nie powiodło:

* ``available`` — w promieniu wyszukiwania jest co najmniej jedna istniejąca linia;
* ``no_match`` — pusty OGRANICZONY promień (``SEARCH_RADIUS_EXHAUSTED``); to NIE jest dowód, że linii nie ma, bo BDOT10k
  nie zawiera wszystkich linii (zwłaszcza kablowych);
* ``no_coverage`` — brak aktywnego wydania dla działki albo wydanie nie zawiera klasy linii; to nigdy „brak linii”;
* ``unavailable`` — timeout, błąd bazy, pusta partycja mimo deklarowanych obiektów.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

from app.modules.analysis.application.bdot_ports import BdotIndexError, BdotReleaseLocator
from app.modules.analysis.domain.bdot import (
    BDOT10K_SOURCE_ID,
    REASON_NO_ACTIVE_RELEASE,
    REASON_OUTSIDE_COVERAGE,
    REASON_SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE,
    BdotReleaseRef,
)
from app.modules.analysis.domain.powerlines import (
    REASON_CLASS_NOT_IMPORTED,
    REASON_SEARCH_RADIUS_EXHAUSTED,
    PowerLineCandidate,
    PowerLineSearchPlan,
    PowerLineStatus,
    PowerLineSummary,
    sort_candidates,
    summarize,
)
from app.shared.provenance import Provenance

POWER_LINES_SOURCE_ID = BDOT10K_SOURCE_ID
_OPERATION = "PostGIS:ST_DWithin+ST_Distance(bdot_powerlines)"


class PowerLineIndex(BdotReleaseLocator, Protocol):
    """Port indeksu przestrzennego osi linii energetycznych (EPSG:2180)."""

    def class_imported(self, release: BdotReleaseRef) -> bool:
        """Czy wydanie zawiera kompletnie zaimportowaną klasę linii (``class_stats.powerlines.complete``)."""
        ...

    def lines(
        self, release: BdotReleaseRef, parcel_wkt: str, radius_m: float, limit: int
    ) -> list[PowerLineCandidate]:
        """Istniejące linie w odległości najwyżej ``radius_m`` od działki, od najbliższej; do ``limit``."""
        ...


@dataclass(frozen=True)
class PowerLinesOutcome:
    """Wynik sekcji linii energetycznych z metadanymi wyszukiwania i provenance."""

    status: PowerLineStatus
    provenance: Provenance
    plan: PowerLineSearchPlan
    reason_code: str | None = None
    lines: tuple[PowerLineCandidate, ...] = ()
    summary: PowerLineSummary | None = None
    truncated: bool = False
    search_area_within_coverage: bool | None = None
    release: BdotReleaseRef | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)


def find_power_lines(parcel_wkt: str, index: PowerLineIndex, plan: PowerLineSearchPlan) -> PowerLinesOutcome:
    """Linie w promieniu od działki; błąd źródła ani brak pokrycia nigdy nie stają się „brakiem linii”."""
    started = datetime.now(timezone.utc)
    release: BdotReleaseRef | None = None
    try:
        release = index.release_for(parcel_wkt)
        if release is None:
            if not index.has_active_releases():
                return _outcome(
                    "no_coverage",
                    plan,
                    started,
                    release,
                    reason_code=REASON_NO_ACTIVE_RELEASE,
                    warnings=(
                        "Brak aktywnego wydania danych BDOT10k — linii energetycznych nie sprawdzono. "
                        "Nie oznacza to braku linii.",
                    ),
                )
            return _outcome(
                "no_coverage",
                plan,
                started,
                release,
                reason_code=REASON_OUTSIDE_COVERAGE,
                warnings=(
                    "Działka leży poza zasięgiem zaimportowanych powiatów BDOT10k — linii energetycznych nie "
                    "sprawdzono. Nie oznacza to braku linii.",
                ),
            )
        if not index.class_imported(release):
            return _outcome(
                "no_coverage",
                plan,
                started,
                release,
                reason_code=REASON_CLASS_NOT_IMPORTED,
                warnings=(
                    "Wydanie BDOT10k tego powiatu nie zawiera klasy linii energetycznych (OT_SULN_L) — linii nie "
                    "sprawdzono. Nie oznacza to braku linii.",
                ),
            )

        fetched = index.lines(release, parcel_wkt, plan.radius_m, plan.candidate_limit + 1)
        truncated = len(fetched) > plan.candidate_limit
        listed = sort_candidates(fetched)[: plan.candidate_limit]
        covered = index.coverage(release, parcel_wkt, plan.radius_m).search_area_covered
        warnings: list[str] = []
        if not covered:
            warnings.append(
                f"Promień {plan.radius_m:g} m wykracza poza zasięg zaimportowanego powiatu — linie poza zasięgiem "
                "nie zostały sprawdzone."
            )
        if not listed:
            warnings.append(
                f"Nie znaleziono istniejących linii energetycznych BDOT10k w promieniu {plan.radius_m:g} m. "
                "Brak kandydata w ograniczonym zasięgu nie dowodzi braku linii."
            )
            return _outcome(
                "no_match",
                plan,
                started,
                release,
                reason_code=REASON_SEARCH_RADIUS_EXHAUSTED if covered else REASON_SEARCH_AREA_PARTIALLY_OUTSIDE_COVERAGE,
                summary=summarize([]),
                search_area_within_coverage=covered,
                warnings=tuple(warnings),
            )
        if truncated:
            warnings.append(
                f"W promieniu {plan.radius_m:g} m jest więcej niż {plan.candidate_limit} linii — pokazano "
                f"{plan.candidate_limit} najbliższych; zestawienie liczy tylko pokazane."
            )
        return _outcome(
            "available",
            plan,
            started,
            release,
            lines=tuple(listed),
            summary=summarize(listed),
            truncated=truncated,
            search_area_within_coverage=covered,
            warnings=tuple(warnings),
        )
    except BdotIndexError as exc:
        return _outcome(
            "unavailable",
            plan,
            started,
            release,
            reason_code=exc.reason_code,
            error_code=exc.reason_code,
            warnings=(
                f"Zapytanie o linie energetyczne nie powiodło się ({exc.reason_code}) — odległości nie policzono.",
            ),
        )


def _outcome(
    status: PowerLineStatus,
    plan: PowerLineSearchPlan,
    started: datetime,
    release: BdotReleaseRef | None,
    *,
    reason_code: str | None = None,
    lines: tuple[PowerLineCandidate, ...] = (),
    summary: PowerLineSummary | None = None,
    truncated: bool = False,
    search_area_within_coverage: bool | None = None,
    error_code: str | None = None,
    warnings: tuple[str, ...] = (),
) -> PowerLinesOutcome:
    return PowerLinesOutcome(
        status=status,
        reason_code=reason_code,
        provenance=Provenance(
            source_id=POWER_LINES_SOURCE_ID,
            fetched_at=started,
            data_release_id=release.data_release_id if release else None,
            operation=_OPERATION,
            complete=status in {"available", "no_match"},
            error_code=error_code,
        ),
        plan=plan,
        lines=lines,
        summary=summary,
        truncated=truncated,
        search_area_within_coverage=search_area_within_coverage,
        release=release,
        warnings=warnings,
    )
