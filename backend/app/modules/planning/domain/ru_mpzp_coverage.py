"""Wykaz gmin zasilających Rejestr Urbanistyczny aktami MPZP (rejestr decyzji właściciela, pkt 3.6; ADR-036 pkt 3).

Kanał ``mpzp_ru`` pyta WFS ``app-mpzp`` o akty w obwiedni działki. Pusta odpowiedź nie rozstrzyga, czy planu brak, czy
gmina nie przekazała planów do RU. Publiczny wykaz RU (``POST /api/public/published/query``, typ
``LOCAL_SPATIAL_DEVELOPMENT_PLAN``) podaje kod TERC gminy każdego opublikowanego aktu; zliczenie aktów per gmina daje
migawkę „które gminy zasilają RU”. Migawkę buduje ``scripts/build_ru_mpzp_coverage.py`` i zapisuje w
``app/data/ru_mpzp_coverage.json``.

Czysta logika (bez HTTP i plików poza ``load_coverage``). Zasady:

* **gmina obecna w wykazie** (≥ 1 akt MPZP) → RU ma jej dane (nie oznacza, że ma wszystkie plany gminy);
* **gmina nieobecna** → RU nie ma żadnego jej planu, więc pusta odpowiedź RU nic nie mówi o planie; to stwierdzenie
  wolno postawić **tylko** na wykazie kompletnym i świeżym (``MAX_AGE_DAYS``) — inaczej stan ``unknown``;
* miasta na prawach powiatu z dzielnicami/delegaturami (rodzaj gminy 8 i 9 w TERYT: Warszawa, Kraków, Łódź, Poznań,
  Wrocław) publikują akty pod kodem miasta (``PPPP01``), a działka ma kod dzielnicy (np. ``146510_8``) — kod dzielnicy
  jest sprawdzany razem z kodem miasta.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Final, Literal

COVERAGE_VERSION: Final[str] = "ru-mpzp-coverage/1"
MAX_AGE_DAYS: Final[int] = 45
DEFAULT_COVERAGE_PATH: Final[Path] = Path(__file__).resolve().parents[3] / "data" / "ru_mpzp_coverage.json"

CoverageState = Literal["publishes", "not_publishing", "unknown"]

_DIGITS = re.compile(r"\D")
_CITY_DISTRICT_KINDS: Final[frozenset[str]] = frozenset({"8", "9"})


@dataclass(frozen=True)
class MunicipalityCoverage:
    terc6: str
    commune: str | None
    acts: int
    binding_acts: int
    latest_publish_date: date | None


@dataclass(frozen=True)
class RuMpzpCoverage:
    fetched_at: datetime
    complete: bool
    incomplete_reason: str | None
    declared_total: int | None
    acts_total: int
    municipalities: Mapping[str, MunicipalityCoverage]

    def age_days(self, today: date) -> int:
        return (today - self.fetched_at.date()).days

    def usable_for_absence(self, today: date) -> bool:
        """Czy wykaz może posłużyć do stwierdzenia, że gminy w nim NIE MA (kompletny i nie starszy niż ``MAX_AGE_DAYS``)."""
        return self.complete and 0 <= self.age_days(today) <= MAX_AGE_DAYS


@dataclass(frozen=True)
class CoverageDecision:
    state: CoverageState
    terc6: str | None
    matched_terc6: str | None
    acts: int
    as_of: date | None
    reason: str


def candidate_terc6(teryt: str | None) -> tuple[str, ...]:
    """Kody 6-cyfrowe do sprawdzenia: kod gminy z TERYT działki i — dla dzielnicy/delegatury — kod miasta (``PPPP01``)."""
    digits = _DIGITS.sub("", teryt or "")
    if len(digits) < 6:
        return ()
    own = digits[:6]
    if len(digits) >= 7 and digits[6] in _CITY_DISTRICT_KINDS:
        city = digits[:4] + "01"
        return (own, city) if city != own else (own,)
    return (own,)


def build_coverage(
    acts: Iterable[Any],
    *,
    fetched_at: datetime,
    complete: bool,
    incomplete_reason: str | None,
    declared_total: int | None,
) -> dict[str, Any]:
    """Zapis migawki (JSON) z wierszy wykazu RU (``RuPublishedAct``: ``terc``, ``commune``, ``legal_status``, …).

    Wiersze o tym samym ``published_act_id`` liczą się raz (wykaz czytany stronami może je powtórzyć).
    """
    seen: set[int] = set()
    per: dict[str, dict[str, Any]] = {}
    for act in acts:
        if act.published_act_id in seen:
            continue
        seen.add(act.published_act_id)
        terc6 = act.terc[:6]
        entry = per.setdefault(terc6, {"commune": act.commune, "acts": 0, "binding_acts": 0, "latest_publish_date": None})
        entry["acts"] += 1
        if act.legal_status == "binding":
            entry["binding_acts"] += 1
        if act.publish_date is not None:
            current = entry["latest_publish_date"]
            if current is None or act.publish_date.isoformat() > current:
                entry["latest_publish_date"] = act.publish_date.isoformat()
        if entry["commune"] is None and act.commune:
            entry["commune"] = act.commune
    return {
        "version": COVERAGE_VERSION,
        "source": "Rejestr Urbanistyczny, POST /api/public/published/query (planType LOCAL_SPATIAL_DEVELOPMENT_PLAN, CURRENT)",
        "fetched_at": fetched_at.isoformat(),
        "complete": complete,
        "incomplete_reason": incomplete_reason,
        "declared_total": declared_total,
        "acts_total": len(seen),
        "municipalities_total": len(per),
        "municipalities": {key: per[key] for key in sorted(per)},
    }


def parse_coverage(payload: Mapping[str, Any]) -> RuMpzpCoverage:
    if payload.get("version") != COVERAGE_VERSION:
        raise ValueError(f"Nieznana wersja wykazu gmin RU: {payload.get('version')!r}.")
    municipalities: dict[str, MunicipalityCoverage] = {}
    for terc6, row in dict(payload.get("municipalities") or {}).items():
        if not re.fullmatch(r"\d{6}", terc6):
            raise ValueError(f"Niepoprawny kod gminy w wykazie RU: {terc6!r}.")
        latest = row.get("latest_publish_date")
        municipalities[terc6] = MunicipalityCoverage(
            terc6=terc6,
            commune=row.get("commune"),
            acts=int(row["acts"]),
            binding_acts=int(row.get("binding_acts") or 0),
            latest_publish_date=date.fromisoformat(latest) if latest else None,
        )
    return RuMpzpCoverage(
        fetched_at=datetime.fromisoformat(str(payload["fetched_at"])),
        complete=bool(payload.get("complete")),
        incomplete_reason=payload.get("incomplete_reason"),
        declared_total=payload.get("declared_total"),
        acts_total=int(payload.get("acts_total") or 0),
        municipalities=municipalities,
    )


def load_coverage(path: Path = DEFAULT_COVERAGE_PATH) -> RuMpzpCoverage | None:
    """Migawka z pliku; brak pliku albo uszkodzony plik → ``None`` (stan ``unknown``, nigdy wyjątek w analizie)."""
    try:
        return parse_coverage(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def municipality_state(coverage: RuMpzpCoverage | None, teryt: str | None, today: date) -> CoverageDecision:
    """Czy gmina działki zasila RU aktami MPZP według migawki wykazu."""
    candidates = candidate_terc6(teryt)
    own = candidates[0] if candidates else None
    if coverage is None:
        return CoverageDecision("unknown", own, None, 0, None, "no_coverage_snapshot")
    as_of = coverage.fetched_at.date()
    if not candidates:
        return CoverageDecision("unknown", None, None, 0, as_of, "no_teryt")
    for terc6 in candidates:
        entry = coverage.municipalities.get(terc6)
        if entry is not None and entry.acts > 0:
            return CoverageDecision("publishes", own, terc6, entry.acts, as_of, "listed")
    if not coverage.complete:
        return CoverageDecision("unknown", own, None, 0, as_of, "coverage_incomplete")
    if not coverage.usable_for_absence(today):
        return CoverageDecision("unknown", own, None, 0, as_of, "coverage_stale")
    return CoverageDecision("not_publishing", own, None, 0, as_of, "not_listed")
