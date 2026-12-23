"""Sekcja raportu PDF: risks (wydzielone z report.py, #334)."""

from __future__ import annotations

from typing import Any, Literal
from app.modules.analysis.domain.environment import BELOW_PRINTED_DISTANCE_TEXT, is_below_printed_distance
from app.schemas.analyze import AnalyzeResponse, RiskResult, RiskSectionResult
from app.services.risks import risk_sections_from_snapshot
from app.services.report_sections.common import (
    _area,
    _confidence_context,
    _meters,
    _share,
    _source_brief,
)

def _gap(value: float) -> str:
    """Odległość od działki; dodatnia nigdy nie jest drukowana jako 0,0 m."""
    return BELOW_PRINTED_DISTANCE_TEXT if is_below_printed_distance(value) else _meters(value, 1)


def _risk_sections(response: AnalyzeResponse) -> list[RiskSectionResult]:
    sections = {section.section: section for section in response.risk_sections}
    if not sections:
        sections = {section.section: section for section in risk_sections_from_snapshot(None)}
    return [sections[name] for name in _RISK_SECTION_NAMES if name in sections]


def _risk_finding(section: RiskSectionResult) -> tuple[str, str | None]:
    if section.status == "available":
        finding = RISK_RELATION_LABELS[section.relation]
        if section.union_intersection_pct is not None and section.relation == "intersection":
            finding += f" — łącznie {_area(section.union_intersection_area_sqm)} ({_share(section.union_intersection_pct)} działki)"
        elif section.nearest_distance_m is not None:
            finding += f" — najbliższy obiekt {_gap(section.nearest_distance_m)} od granicy działki"
        return finding + ".", "computed"
    return "Nie ustalono — brak obiektów nie oznacza braku ograniczeń.", None


# --- 5. Środowisko -----------------------------------------------------------------


RISK_SECTION_TITLES: dict[str, str] = {
    "flood": "Zagrożenie powodziowe (ISOK)",
    "nature": "Przyroda i obiekty środowiskowe (GDOŚ)",
}
RISK_STATUS_LABELS: dict[str, str] = {
    "available": "sprawdzono",
    "unavailable": "źródło niedostępne",
    "error": "błąd sprawdzenia",
    "unknown": "brak informacji w zapisanym wyniku",
}
RISK_RELATION_LABELS: dict[str, str] = {
    "no_match": "brak obiektów przecinających działkę",
    "none_within_radius": "brak obiektów w sprawdzonych promieniach",
    "near": "najbliższe obiekty poza działką, w sprawdzonym promieniu",
    "boundary_only": "wyłącznie styk z granicą działki (bez wspólnej powierzchni)",
    "intersection": "obiekty przecinają działkę",
    "unknown": "nieustalona",
}
RISK_STATUS_NOTES: dict[str, str] = {
    "unavailable": (
        "Nie udało się sprawdzić źródła. Brak obiektów w tej sekcji NIE oznacza braku ryzyka ani ograniczeń."
    ),
    "error": (
        "Sprawdzenie zakończyło się nieoczekiwanym błędem. Brak obiektów NIE oznacza braku ryzyka ani ograniczeń."
    ),
    "unknown": (
        "Zapis sprzed strukturalnych sekcji ryzyka nie zawiera statusu "
        "sprawdzenia — brak obiektów nie potwierdza braku ryzyka."
    ),
}
_SEVERITY_LABELS_PL: dict[str, str] = {"low": "niski", "medium": "średni", "high": "wysoki"}
_RISK_SECTION_NAMES: tuple[Literal["flood", "nature"], ...] = ("flood", "nature")


def _risk_section_name(item: RiskResult) -> str:
    if item.section is not None:
        return item.section
    return "flood" if item.risk_type in {"flood", "flood_zone"} else "nature"


def _risk_sections_context(response: AnalyzeResponse) -> list[dict[str, Any]]:
    """Sekcje ryzyka ze statusem niezależnym od listy obiektów (BK-303)."""
    return [
        _risk_section_context(
            section,
            [item for item in response.risks if _risk_section_name(item) == section.section],
        )
        for section in _risk_sections(response)
    ]


def _risk_section_context(section: RiskSectionResult, items: list[RiskResult]) -> dict[str, Any]:
    return {
        "name": section.section,
        "number": 1 if section.section == "flood" else 2,
        "title": RISK_SECTION_TITLES[section.section],
        "status": section.status,
        "status_label": RISK_STATUS_LABELS[section.status],
        "note": RISK_STATUS_NOTES.get(section.status),
        "reason_code": section.reason_code,
        "relation_label": RISK_RELATION_LABELS[section.relation],
        "feature_count": section.feature_count,
        "intersecting_count": section.intersecting_feature_count,
        "boundary_count": section.boundary_feature_count,
        "near_count": section.near_feature_count,
        "nearest_distance": (
            _gap(section.nearest_distance_m) if section.nearest_distance_m is not None else None
        ),
        "union_area": _area(section.union_intersection_area_sqm)
        if section.union_intersection_area_sqm is not None
        else None,
        "union_pct": _share(section.union_intersection_pct) if section.union_intersection_pct is not None else None,
        "source": _source_brief(section.source) if section.source else None,
        "warnings": list(section.warnings),
        "proximities": [
            {
                "label": item.label,
                "layer_name": item.layer_name,
                "status": item.status,
                "result": (
                    "przecięcie (0 m)"
                    if item.status == "intersection"
                    else f"{_gap(item.distance_m)} od granicy działki"
                    if item.status == "near" and item.distance_m is not None
                    else f"brak obiektu w promieniu {_meters(item.search_radius_m, 0)}"
                ),
                "distance": (_gap(item.distance_m) if item.distance_m is not None else None),
                "radius": _meters(item.search_radius_m, 0),
                "name": item.name,
                "feature_id": item.feature_id,
                "probability_class": item.probability_class,
                "return_period": (f"{item.return_period_years} lat" if item.return_period_years is not None else None),
                "informational_only": item.informational_only,
            }
            for item in section.proximities
        ],
        "preliminary_assessment": (
            {
                "status": section.preliminary_assessment.status,
                "method": section.preliminary_assessment.method,
                "reason_code": section.preliminary_assessment.reason_code,
                "value": section.preliminary_assessment.value,
                "note": section.preliminary_assessment.note,
                "source_layers": ", ".join(section.preliminary_assessment.source_layers),
            }
            if section.preliminary_assessment is not None
            else None
        ),
        "features": [_risk_context(item) for item in items],
    }


def _risk_context(item: RiskResult) -> dict[str, Any]:
    return {
        "risk_type": item.risk_type,
        "feature_id": item.feature_id,
        "probability_class": item.probability_class,
        "return_period": (f"{item.return_period_years} lat" if item.return_period_years is not None else None),
        "protection_type": item.protection_type,
        "name": item.name,
        "severity": _SEVERITY_LABELS_PL.get(item.severity or "", item.severity),
        "area": _area(item.intersection_area_sqm) if item.intersection_area_sqm is not None else None,
        "pct": _share(item.intersection_pct) if item.intersection_pct is not None else None,
        "touches_boundary": item.touches_boundary,
        "proximity_status": item.proximity_status,
        "distance": _gap(item.distance_m) if item.distance_m is not None else None,
        "search_radius": (_meters(item.search_radius_m, 0) if item.search_radius_m is not None else None),
        "layer_name": item.layer_name,
        "informational_only": item.informational_only,
        "description": item.description,
        "warnings": list(item.warnings),
        "confidence": _confidence_context(item.source),
    }
