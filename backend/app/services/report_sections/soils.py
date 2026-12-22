"""Raport PDF: sekcja gleb (Mapa glebowo-rolnicza GUGiK, #321) — kontekst szablonu, ustalenie do podsumowania i ograniczenia."""

from __future__ import annotations

from typing import Any, Final

from app.modules.reporting.domain.sections import NOT_SPECIFIED
from app.schemas.soils import SoilsResult
from app.services.report_sections.common import _source_brief
from app.services.soils import soils_from_snapshot
from app.shared.data_quality import reason_label_pl
from app.shared.labels import label

_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "znaleziono kontury glebowe pod punktami próbkowania działki",
    "no_match": "punkty w zasięgu opracowania, ale bez konturu (nie dowodzi braku gleb)",
    "no_coverage": "punkty działki poza zasięgiem opracowania mapy glebowo-rolniczej",
    "unavailable": "źródło niedostępne",
    "unknown": "zapis sprzed tej sekcji — brak informacji",
}


def _codes(values: list[str]) -> str:
    return ", ".join(values) if values else NOT_SPECIFIED


def _soils_finding(section: SoilsResult | None) -> tuple[str, str | None]:
    section = section or soils_from_snapshot(None)
    text = f"Gleby (Mapa glebowo-rolnicza GUGiK): {_STATUS_LABELS[section.status]}"
    if section.contours:
        first = section.contours[0]
        text += f"; kontur: kompleks {first.complex_code or NOT_SPECIFIED}, typ/podtyp {first.type_subtype or NOT_SPECIFIED}"
        if len(section.contours) > 1:
            text += f" (łącznie {len(section.contours)} różnych konturów)"
    if section.status != "available":
        text += ". Brak danych nie oznacza braku gleb ani braku ograniczeń"
    return text, ("source_fact" if section.status == "available" else None)


def _soils_context(section: SoilsResult | None) -> dict[str, Any]:
    section = section or soils_from_snapshot(None)
    return {
        "status": section.status,
        "status_label": _STATUS_LABELS[section.status],
        "reason": reason_label_pl(section.reason_code) if section.reason_code else None,
        "note": section.interpretation_note,
        "points": (
            f"{section.points_checked} z {section.points_total}" if section.points_total is not None and section.points_checked is not None else NOT_SPECIFIED
        ),
        "contours": [
            {
                "complex": item.complex_code or NOT_SPECIFIED,
                "type": item.type_subtype or NOT_SPECIFIED,
                "substrate": _codes(item.substrate),
                "skeleton": _codes(item.skeleton),
                "organic": _codes(item.organic_soil),
                "study": item.source_study or NOT_SPECIFIED,
                "currency": item.currency_date or NOT_SPECIFIED,
                "flooded": NOT_SPECIFIED if item.flooded_area is None else ("tak" if item.flooded_area else "nie"),
                "points_hit": item.points_hit,
            }
            for item in section.contours
        ],
        "not_covered": [label("soils_not_covered", key) for key in section.not_covered],
        "source": _source_brief(section.source),
        "warnings": list(section.warnings),
    }


def _soils_limitations(section: SoilsResult | None) -> list[str]:
    section = section or soils_from_snapshot(None)
    limitations = [section.interpretation_note]
    if section.status in {"no_match", "no_coverage", "unavailable", "unknown"}:
        limitations.append(f"Gleby: {_STATUS_LABELS[section.status]} — brak danych nie oznacza braku gleb ani braku ograniczeń.")
    limitations.append("Poza zakresem sekcji gleb: " + "; ".join(label("soils_not_covered", key) for key in section.not_covered) + ".")
    return limitations
