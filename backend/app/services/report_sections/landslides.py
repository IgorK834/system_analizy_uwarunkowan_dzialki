"""Raport PDF: sekcja osuwisk i ruchów masowych (SOPO10k, #315) — kontekst szablonu, ustalenie do podsumowania i ograniczenia."""

from __future__ import annotations

from typing import Any, Final

from app.modules.reporting.domain.sections import NOT_SPECIFIED
from app.schemas.landslides import LandslidesResult
from app.services.landslides import landslides_from_snapshot
from app.services.report_sections.common import _meters, _source_brief
from app.shared.data_quality import reason_label_pl
from app.shared.labels import label

_PDF_LANDSLIDE_ROWS: Final[int] = 12
NOT_APPLICABLE_NEAR: Final[str] = "— (w zasięgu lub w pasie ±10 m albo brak stref)"
_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "w promieniu znaleziono strefy osuwisk lub tereny zagrożone",
    "no_match": "nic nie znaleziono w promieniu (nie dowodzi braku osuwiska)",
    "no_coverage": "gmina poza opracowaniem SOPO",
    "unavailable": "źródło niedostępne",
    "unknown": "zapis sprzed tej sekcji — brak informacji",
}


def _distance(value: float | None) -> str:
    """Odległość zaokrąglona do 10 m; ``null`` (pas tolerancji albo brak stref) to „nie dotyczy”, nigdy „0 m”."""
    return f"ok. {_meters(value, 0)}" if value is not None else NOT_APPLICABLE_NEAR


def _landslides_finding(section: LandslidesResult | None) -> tuple[str, str | None]:
    section = section or landslides_from_snapshot(None)
    text = f"Osuwiska i ruchy masowe (SOPO): {_STATUS_LABELS[section.status]}"
    if section.status == "available" and section.summary and section.summary.nearest_distance_m is not None:
        text += f"; najbliższa strefa ok. {_meters(section.summary.nearest_distance_m, 0)} od działki (zaokrąglenie do 10 m)"
    elif section.status == "available" and section.summary and section.summary.within_or_near_count:
        text += "; strefa w zasięgu działki lub w pasie niepewności mapy (±10 m)"
    if section.status in {"no_match", "no_coverage", "unavailable", "unknown"}:
        text += ". Brak danych nie oznacza braku osuwiska"
    return text, ("computed" if section.status == "available" else None)


def _landslides_context(section: LandslidesResult | None) -> dict[str, Any]:
    section = section or landslides_from_snapshot(None)
    summary = section.summary
    return {
        "status": section.status,
        "status_label": _STATUS_LABELS[section.status],
        "reason": reason_label_pl(section.reason_code) if section.reason_code else None,
        "note": section.interpretation_note,
        "radius": _meters(section.radius_m) if section.radius_m else None,
        "summary": (
            {
                "count": summary.count,
                "continuous": summary.continuous_count,
                "periodic": summary.periodic_count,
                "inactive": summary.inactive_count,
                "threatened": summary.threatened_area_count,
                "within_or_near": summary.within_or_near_count,
                "nearest": _distance(summary.nearest_distance_m),
                "nearest_active": _distance(summary.nearest_active_distance_m),
            }
            if summary is not None
            else None
        ),
        "listed": [
            {
                "id": item.landslide_id or item.item_id,
                "kind": label("landslide_kind", item.kind),
                "activity": label("landslide_activity", item.activity_class) if item.activity_class else NOT_SPECIFIED,
                "distance": _distance(item.distance_m),
                "relation": label("landslide_relation", item.relation),
            }
            for item in section.items[:_PDF_LANDSLIDE_ROWS]
        ],
        "items_total": len(section.items),
        "items_shown": min(len(section.items), _PDF_LANDSLIDE_ROWS),
        "communes": [
            f"{c.name or c.teryt} (opracowanie do {c.completion_year or 'nieznany rok'}, aktualność terenowa {c.field_currency or NOT_SPECIFIED})"
            for c in section.communes
        ],
        "parcel_in_register": section.parcel_in_register,
        "source": _source_brief(section.source),
        "warnings": list(section.warnings),
    }


def _landslides_limitations(section: LandslidesResult | None) -> list[str]:
    section = section or landslides_from_snapshot(None)
    limitations = [section.interpretation_note]
    if section.status in {"no_coverage", "unavailable", "unknown"}:
        limitations.append(
            f"Osuwiska: {_STATUS_LABELS[section.status]} — brak danych nie oznacza braku osuwiska ani stabilności terenu."
        )
    return limitations
