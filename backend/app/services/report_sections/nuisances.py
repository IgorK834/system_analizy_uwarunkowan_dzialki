"""Raport PDF: zagrożenia i uciążliwości (#319, AU-213, ADR-072) — kontekst szablonu, ustalenie i ograniczenia.

Sekcja jest skrótem zapisu analizy dla jej autora: tabela sześciu podsekcji z jawnym statusem każdej oraz lista wpisów Bazy Azbestowej.
Odległość od obrysu działki jest kadastralna (zaokrąglona do 1 m); wpis dotyczy całej działki albo budynku, nie miejsca na działce.
"""

from __future__ import annotations

from typing import Any, Final

from app.modules.reporting.domain.sections import NOT_SPECIFIED
from app.schemas.nuisances import NuisancesResult
from app.services.nuisances import nuisances_from_snapshot
from app.services.report_sections.common import _meters, _source_brief
from app.shared.data_quality import reason_label_pl
from app.shared.labels import label

_PDF_ROWS: Final[int] = 10
_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "znaleziono co najmniej jeden fakt (hałas, powietrze albo wpis azbestu)",
    "no_match": "nic nie znaleziono (nie dowodzi braku zagrożenia)",
    "no_coverage": "brak pokrycia źródłem",
    "unavailable": "źródło niedostępne",
    "unknown": "nie ustalono (zapis sprzed sekcji)",
}
_BLOCK_STATUS: Final[dict[str, str]] = {
    "available": "znaleziono",
    "no_match": "nie znaleziono",
    "no_coverage": "nie sprawdzono (brak pokrycia albo kontraktu źródła)",
    "unavailable": "nie sprawdzono (źródło niedostępne)",
    "unknown": "nie ustalono",
}


def _distance(relation: str, distance_m: float | None) -> str:
    if distance_m is None:
        return "na działce" if relation == "on_parcel" else NOT_SPECIFIED
    return f"ok. {_meters(distance_m, 0)}"


def _nuisances_finding(section: NuisancesResult | None) -> tuple[str, str | None]:
    """Ustalenie podsekcji azbestu (wiersz macierzy jakości)."""
    section = section or nuisances_from_snapshot(None)
    block = section.asbestos
    if block is None:
        return f"Azbest (Baza Azbestowa): {_STATUS_LABELS[section.status]}", None
    text = f"Azbest (Baza Azbestowa): {_BLOCK_STATUS[block.status]}"
    if block.summary is not None and block.items:
        text += f" (wpisów: {block.summary.count}; na działce: {block.summary.on_parcel_count})"
    if block.status != "available":
        text += ". Brak wpisu nie dowodzi braku azbestu"
    return text, ("computed" if block.status == "available" else None)


def _nuisances_context(section: NuisancesResult | None) -> dict[str, Any]:
    section = section or nuisances_from_snapshot(None)
    asb = section.asbestos
    blocks: list[dict[str, Any]] = []
    for key, block in (
        ("noise", section.noise), ("air_quality", section.air_quality), ("asbestos", asb), ("nuisance_objects", section.nuisance_objects),
        ("subsidence", section.subsidence), ("water_stagnation", section.water_stagnation),
    ):
        if block is None:
            continue
        detail = None
        if key == "noise" and block.strongest_lden_class:
            detail = f"najwyższa klasa Lden: {block.strongest_lden_class}"
        elif key == "air_quality" and block.nearest_station:
            detail = f"najbliższa stacja: {block.nearest_station}" + (
                f", {str(block.nearest_station_distance_km).replace('.', ',')} km" if block.nearest_station_distance_km is not None else ""
            )
        blocks.append(
            {
                "key": key, "name": label("nuisances_block", key), "status": block.status, "status_label": _BLOCK_STATUS[block.status],
                "detail": detail, "reason": reason_label_pl(block.reason_code) if block.reason_code else None, "source": _source_brief(block.source),
            }
        )
    return {
        "status": section.status,
        "status_label": _STATUS_LABELS[section.status],
        "reason": reason_label_pl(section.reason_code) if section.reason_code else None,
        "note": section.interpretation_note,
        "blocks": blocks,
        "asbestos_radius": _meters(asb.radius_m) if asb and asb.radius_m else None,
        "asbestos_listed": [
            {
                "kind": label("nuisances_asbestos_kind", item.kind),
                "relation": label("nuisances_relation", item.relation),
                "distance": _distance(item.relation, item.distance_m),
                "urgency": item.urgency_label or (f"stopień {item.urgency_degree}" if item.urgency_degree is not None else NOT_SPECIFIED),
                "planned_year": str(item.planned_removal_year) if item.planned_removal_year is not None else NOT_SPECIFIED,
                "removal_year": str(item.removal_year) if item.removal_year is not None else NOT_SPECIFIED,
            }
            for item in (asb.items[:_PDF_ROWS] if asb else [])
        ],
        "asbestos_total": len(asb.items) if asb else 0,
        "asbestos_shown": min(len(asb.items), _PDF_ROWS) if asb else 0,
        "asbestos_failed_layers": list(asb.layers_failed) if asb else [],
        "not_covered": [label("nuisances_not_covered", key) for key in section.not_covered],
        "warnings": list(section.warnings),
    }


def _nuisances_limitations(section: NuisancesResult | None) -> list[str]:
    """Jedno zwięzłe zastrzeżenie; zawsze mówi, czego sekcja nie sprawdza."""
    section = section or nuisances_from_snapshot(None)
    not_covered = "; ".join(label("nuisances_not_covered", key) for key in section.not_covered)
    prefix = "Zagrożenia i uciążliwości"
    if section.status in {"no_coverage", "unavailable", "unknown"}:
        prefix += f" ({_STATUS_LABELS[section.status]})"
    return [
        f"{prefix}: informacyjnie; baza azbestowa jest zasilana przez gminy, a brak wpisu nie dowodzi braku azbestu ani innego zagrożenia. "
        "Obiektów uciążliwych, osiadania terenu i stagnacji wody nie sprawdzono (brak potwierdzonego kontraktu źródła). "
        f"Poza zakresem: {not_covered}."
    ]
