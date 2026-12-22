"""Raport PDF: sekcja geologii i wód podziemnych (PIG-PIB, #320) — kontekst szablonu, ustalenie do podsumowania i ograniczenia."""

from __future__ import annotations

from typing import Any, Final

from app.modules.reporting.domain.sections import NOT_SPECIFIED
from app.schemas.geology import GeologyResult
from app.services.geology import geology_from_snapshot
from app.services.report_sections.common import _meters, _source_brief
from app.shared.data_quality import reason_label_pl
from app.shared.labels import label

_PDF_ROWS: Final[int] = 8
_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "znaleziono wydzielenia warunków budowlanych albo obiekty hydrogeologiczne w promieniu",
    "no_match": "nic nie znaleziono w promieniu (nie dowodzi braku wody)",
    "no_coverage": "działka poza wydzieleniami mapy 1:300 000, bez obiektów w promieniu",
    "unavailable": "źródło niedostępne",
    "unknown": "zapis sprzed tej sekcji — brak informacji",
}
_PART_LABELS: Final[dict[str, str]] = {
    "available": "sprawdzone, są dane",
    "no_match": "sprawdzone, brak obiektów w promieniu",
    "no_coverage": "brak pokrycia mapą",
    "unavailable": "nie sprawdzono (źródło niedostępne)",
}


def _pct(value: float) -> str:
    return f"{value:.1f}%".replace(".", ",")


def _depth(value: float | None) -> str:
    return f"{value:.1f} m".replace(".", ",") if value is not None else NOT_SPECIFIED


def _geology_finding(section: GeologyResult | None) -> tuple[str, str | None]:
    section = section or geology_from_snapshot(None)
    text = f"Geologia i wody podziemne (PIG-PIB): {_STATUS_LABELS[section.status]}"
    if section.conditions and section.conditions.items:
        text += f"; warunki budowlane (mapa 1:300 000): {section.conditions.items[0].conditions or NOT_SPECIFIED}"
    if section.objects and section.objects.summary and section.objects.items:
        text += f"; obiekty hydrogeologiczne i otwory w promieniu: {len(section.objects.items)}"
    if section.status != "available":
        text += ". Brak danych nie oznacza dobrych warunków gruntowych ani braku wody"
    return text, ("computed" if section.status == "available" else None)


def _geology_context(section: GeologyResult | None) -> dict[str, Any]:
    section = section or geology_from_snapshot(None)
    conditions, objects = section.conditions, section.objects
    summary = objects.summary if objects else None
    return {
        "status": section.status,
        "status_label": _STATUS_LABELS[section.status],
        "reason": reason_label_pl(section.reason_code) if section.reason_code else None,
        "note": section.interpretation_note,
        "radius": _meters(section.radius_m) if section.radius_m else None,
        "conditions_status": conditions.status if conditions else None,
        "conditions_status_label": _PART_LABELS.get(conditions.status, "") if conditions else None,
        "conditions_reason": reason_label_pl(conditions.reason_code) if conditions and conditions.reason_code else None,
        "conditions_coverage": _pct(conditions.covered_pct) if conditions and conditions.covered_pct is not None else NOT_SPECIFIED,
        "conditions": [
            {
                "series": item.series or NOT_SPECIFIED,
                "area": item.area_description or NOT_SPECIFIED,
                "conditions": item.conditions or NOT_SPECIFIED,
                "overlap": f"{item.overlap_area_sqm:.0f} m² ({_pct(item.overlap_pct)})",
                "study": " ".join(
                    part
                    for part in (item.scale, f"arkusz {item.sheet_name}" if item.sheet_name else None, str(item.year) if item.year else None)
                    if part
                )
                or NOT_SPECIFIED,
            }
            for item in (conditions.items if conditions else [])
        ],
        "objects_status": objects.status if objects else None,
        "objects_status_label": _PART_LABELS.get(objects.status, "") if objects else None,
        "objects_reason": reason_label_pl(objects.reason_code) if objects and objects.reason_code else None,
        "summary": (
            {
                "hydro": summary.hydro_count,
                "boreholes": summary.borehole_count,
                "nearest_hydro": _meters(summary.nearest_hydro_distance_m, 1) if summary.nearest_hydro_distance_m is not None else NOT_SPECIFIED,
                "nearest_borehole": (
                    _meters(summary.nearest_borehole_distance_m, 1) if summary.nearest_borehole_distance_m is not None else NOT_SPECIFIED
                ),
                "deepest": _depth(summary.deepest_m),
                "liquidated": summary.liquidated_count,
            }
            if summary is not None
            else None
        ),
        "listed": [
            {
                "kind": label("geology_object_kind", item.kind),
                "name": item.name or NOT_SPECIFIED,
                "distance": _meters(item.distance_m, 1),
                "depth": _depth(item.depth_m),
                "purpose": item.purpose or NOT_SPECIFIED,
                "stratigraphy": item.stratigraphy or NOT_SPECIFIED,
                "year": item.year or NOT_SPECIFIED,
                "liquidated": NOT_SPECIFIED if item.liquidated is None else ("tak" if item.liquidated else "nie"),
            }
            for item in (objects.items[:_PDF_ROWS] if objects else [])
        ],
        "items_total": len(objects.items) if objects else 0,
        "items_shown": min(len(objects.items), _PDF_ROWS) if objects else 0,
        "not_covered": [label("geology_not_covered", key) for key in section.not_covered],
        "source": _source_brief(section.source),
        "warnings": list(section.warnings),
    }


def _geology_limitations(section: GeologyResult | None) -> list[str]:
    section = section or geology_from_snapshot(None)
    limitations = [section.interpretation_note]
    if section.status in {"no_coverage", "unavailable", "unknown"}:
        limitations.append(
            f"Geologia: {_STATUS_LABELS[section.status]} — brak danych nie oznacza dobrych warunków gruntowych ani braku wód podziemnych."
        )
    limitations.append("Poza zakresem sekcji geologii: " + "; ".join(label("geology_not_covered", key) for key in section.not_covered) + ".")
    return limitations
