"""Raport: zabytki i ochrona archeologiczna z rejestrów NID (#314, ADR-063) — podsekcja sekcji 7 (infrastruktura i otoczenie)."""

from __future__ import annotations

from typing import Any, Final

from app.modules.reporting.domain.sections import NOT_SPECIFIED
from app.schemas.heritage import HeritageResult
from app.services.heritage import heritage_from_snapshot
from app.services.report_sections.common import _format_date, _format_percent, _meters, _source_brief
from app.shared.data_quality import reason_label_pl
from app.shared.labels import label

_PDF_HERITAGE_ROWS: Final[int] = 25
_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "znaleziono obiekty w rejestrach NID",
    "no_match": "nic nie znaleziono w sprawdzonych rejestrach",
    "no_coverage": "brak pokrycia",
    "unavailable": "rejestry niedostępne",
    "unknown": "zapis sprzed tej sekcji — brak informacji",
}


def _heritage_context(heritage: HeritageResult | None) -> dict[str, Any]:
    heritage = heritage or heritage_from_snapshot(None)
    summary = heritage.summary
    return {
        "status": heritage.status,
        "status_label": _STATUS_LABELS[heritage.status],
        "reason_code": heritage.reason_code,
        "reason": reason_label_pl(heritage.reason_code) if heritage.reason_code else None,
        "note": heritage.interpretation_note,
        "probe_note": heritage.probe_note,
        "distance_reference": label("distance_reference", heritage.distance_reference),
        "radius": _meters(heritage.radius_m) if heritage.radius_m else None,
        "summary": (
            {
                "count": summary.count,
                "in_contact": summary.in_contact_count,
                "monuments_of_history": summary.monuments_of_history_count,
                "world_heritage": summary.world_heritage_count,
                "immovable": summary.immovable_register_count,
                "archaeological": summary.archaeological_register_count,
                "nearest": _meters(summary.nearest_distance_m, 2) if summary.nearest_distance_m is not None else NOT_SPECIFIED,
            }
            if summary is not None
            else None
        ),
        "listed": [
            {
                "register": label("heritage_register", item.register_id),
                "name": item.name or NOT_SPECIFIED,
                "relation": label("heritage_relation", item.relation),
                "distance": _meters(item.distance_m, 2) if item.distance_m is not None else NOT_SPECIFIED,
                "share": _format_percent(item.overlap_share * 100.0) if item.overlap_share is not None else NOT_SPECIFIED,
                "protection": label("heritage_protection_class", item.protection_class) if item.protection_class else NOT_SPECIFIED,
                "kind": label("heritage_record_kind", item.record_kind) if item.record_kind else NOT_SPECIFIED,
                "entry_date": _format_date(item.legal_foundation_date) or NOT_SPECIFIED,
                "id": item.feature_id,
            }
            for item in heritage.objects[:_PDF_HERITAGE_ROWS]
        ],
        "items_total": len(heritage.objects),
        "items_shown": min(len(heritage.objects), _PDF_HERITAGE_ROWS),
        "items_truncated": heritage.objects_truncated,
        "registers": [
            {
                "register": label("heritage_register", check.register_id),
                "method": label("heritage_method", check.method),
                "status": label("heritage_check_status", check.status),
                "ok": check.status == "checked",
                "reason": reason_label_pl(check.reason_code) if check.reason_code else None,
                "scope": (
                    f"{check.objects_in_source} obiektów w warstwie"
                    if check.objects_in_source is not None
                    else f"{check.points_probed} punktów działki"
                    if check.points_probed is not None
                    else NOT_SPECIFIED
                ),
            }
            for check in heritage.registers
        ],
        "source": _source_brief(heritage.source),
        "probe_source": _source_brief(heritage.probe_source),
        "warnings": list(heritage.warnings),
    }


def _heritage_limitations(heritage: HeritageResult | None) -> list[str]:
    """Zastrzeżenia do sekcji 10: obowiązkowa uwaga interpretacyjna i skutki niepełnego sprawdzenia rejestrów."""
    if heritage is None:
        return []
    limitations = [heritage.interpretation_note]
    unchecked = [label("heritage_register", c.register_id) for c in heritage.registers if c.status == "unavailable"]
    if heritage.status == "unavailable" or unchecked:
        names = ", ".join(unchecked) if unchecked else "rejestry NID"
        limitations.append(
            f"Zabytki: nie sprawdzono rejestrów ({names}) — usługa NID niedostępna; brak danych nie oznacza braku ochrony zabytków."
        )
    if heritage.status == "unknown":
        limitations.append("Zabytki: zapis sprzed sekcji — brak informacji o zabytkach i ochronie archeologicznej.")
    return limitations

