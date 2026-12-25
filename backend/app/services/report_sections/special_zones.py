"""Raport PDF: strefy ochronne i ograniczenia specjalne (#322, AU-216, ADR-069) — kontekst szablonu, ustalenie i ograniczenia.

Sekcja jest skrótem zapisu analizy dla jej autora: tabela podwarstw (CPK, cmentarze, uzdrowiska, tereny zamknięte) z jawnym statusem
każdej oraz listy znalezionych obiektów. Odległości są zaokrąglone do 10 m, a położenie to pasmo ±10 m — bez pola i udziału przecięcia.
"""

from __future__ import annotations

from typing import Any, Final

from app.modules.reporting.domain.sections import NOT_SPECIFIED
from app.schemas.special_zones import SpecialZonesResult
from app.services.report_sections.common import _format_date, _meters, _source_brief
from app.services.special_zones import special_zones_from_snapshot
from app.shared.data_quality import reason_label_pl
from app.shared.labels import label

_PDF_ROWS: Final[int] = 8
_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "znaleziono co najmniej jeden obszar, cmentarz albo wpis rejestru",
    "no_match": "nic nie znaleziono (nie dowodzi braku ograniczenia)",
    "no_coverage": "brak pokrycia źródłem",
    "unavailable": "źródło niedostępne",
    "unknown": "nie ustalono (zapis sprzed sekcji)",
}
_BLOCK_STATUS: Final[dict[str, str]] = {
    "available": "znaleziono",
    "no_match": "nie znaleziono w promieniu",
    "no_coverage": "nie sprawdzono (brak pokrycia źródłem)",
    "unavailable": "nie sprawdzono (źródło niedostępne)",
    "unknown": "nie ustalono",
}
_NEAR_LABEL: Final[str] = "50 m"
_PRESENCE_LABEL: Final[str] = "300 m"


def _distance(item_relation: str, distance_m: float | None) -> str:
    if distance_m is None:
        return "w pasie ±10 m" if item_relation == "within_or_near" else NOT_SPECIFIED
    return f"ok. {_meters(distance_m, 0)}"

_LAYER_KIND: Final[dict[str, str]] = {
    "Zakazy_inwestycyjne_sz": "pre_emption",
    "Zakazy_inwestycyjne": "investment_ban",
    "Prawo_wykonywania_badan": "survey_right",
    "Plany_Rezerwacji_Terenu": "reservation_plan",
}


def _layer_kind_label(layer: str) -> str:
    """Nazwa techniczna warstwy WFS nie trafia do raportu; pokazujemy rodzaj obszaru."""
    return label("special_zones_cpk_kind", _LAYER_KIND.get(layer, ""))


def _special_zones_finding(section: SpecialZonesResult | None, block_key: str) -> tuple[str, str | None]:
    """Ustalenie jednej podwarstwy (wiersz macierzy jakości): ``cpk``, ``cemeteries`` albo ``spa``."""
    section = section or special_zones_from_snapshot(None)
    if block_key == "cpk":
        block = section.cpk
        if block is None:
            return f"Obszary Portu Polska (CPK): {_STATUS_LABELS[section.status]}", None
        text = f"Obszary Portu Polska (CPK): {_BLOCK_STATUS[block.status]}"
        if block.summary is not None and block.items:
            text += (
                f" ({block.summary.count}; prawo pierwokupu w obszarze lub w paśmie ±10 m: "
                f"{'tak' if block.summary.pre_emption_within_or_near else 'nie'})"
            )
    elif block_key == "cemeteries":
        block = section.cemeteries
        if block is None:
            return f"Cmentarze (BDOT10k): {_STATUS_LABELS[section.status]}", None
        text = f"Cmentarze (BDOT10k): {_BLOCK_STATUS[block.status]}"
        if block.summary is not None and block.items:
            text += (
                f" ({block.summary.count}; próg {_NEAR_LABEL}: {label('special_zones_threshold_state', block.summary.near_state or '')}; "
                f"próg {_PRESENCE_LABEL}: {label('special_zones_threshold_state', block.summary.presence_state or '')})"
            )
    else:
        block = section.spa
        if block is None:
            return f"Uzdrowiska (rejestr Ministra Zdrowia): {_STATUS_LABELS[section.status]}", None
        text = f"Uzdrowiska (rejestr Ministra Zdrowia): {_BLOCK_STATUS[block.status]}"
        if block.items:
            text += " (gmina w rejestrze; położenie względem stref A, B, C nieustalone)"
    if block.status != "available":
        text += ". Brak wyniku nie dowodzi braku ograniczenia"
    return text, ("computed" if block.status == "available" else None)


def _special_zones_context(section: SpecialZonesResult | None) -> dict[str, Any]:
    section = section or special_zones_from_snapshot(None)
    cpk, cem, spa, closed = section.cpk, section.cemeteries, section.spa, section.closed_areas
    blocks: list[dict[str, Any]] = []
    for key, block in (("cpk", cpk), ("cemeteries", cem), ("spa", spa), ("closed_areas", closed)):
        if block is None:
            continue
        blocks.append(
            {
                "key": key,
                "name": label("special_zones_block", key),
                "status": block.status,
                "status_label": _BLOCK_STATUS[block.status],
                "reason": reason_label_pl(block.reason_code) if block.reason_code else None,
                "source": _source_brief(block.source),
            }
        )
    return {
        "status": section.status,
        "status_label": _STATUS_LABELS[section.status],
        "reason": reason_label_pl(section.reason_code) if section.reason_code else None,
        "note": section.interpretation_note,
        "blocks": blocks,
        "cpk_radius": _meters(cpk.radius_m) if cpk and cpk.radius_m else None,
        "cpk_listed": [
            {
                "kind": label("special_zones_cpk_kind", item.kind),
                "title": item.title or NOT_SPECIFIED,
                "legal_basis": item.legal_basis or NOT_SPECIFIED,
                "annex": item.annex or NOT_SPECIFIED,
                "relation": label("special_zones_relation", item.relation),
                "distance": _distance(item.relation, item.distance_m),
            }
            for item in (cpk.items[:_PDF_ROWS] if cpk else [])
        ],
        "cpk_total": len(cpk.items) if cpk else 0,
        "cpk_shown": min(len(cpk.items), _PDF_ROWS) if cpk else 0,
        "cpk_failed_layers": [_layer_kind_label(layer) for layer in cpk.layers_failed] if cpk else [],
        "cemetery_radius": _meters(cem.radius_m) if cem and cem.radius_m else None,
        "cemetery_listed": [
            {
                "kind": label("special_zones_cemetery_kind", item.kind),
                "relation": label("special_zones_relation", item.relation),
                "distance": _distance(item.relation, item.distance_m),
                "near": label("special_zones_threshold_state", item.near_state),
                "presence": label("special_zones_threshold_state", item.presence_state),
            }
            for item in (cem.items[:_PDF_ROWS] if cem else [])
        ],
        "cemetery_releases": [
            {
                "powiat": item.teryt_powiat,
                "label": item.version_label,
                "data_as_of": _format_date(item.data_as_of) if item.data_as_of else None,
                "sha256": item.package_sha256,
            }
            for item in (cem.releases if cem and len(cem.releases) > 1 else [])
        ],
        "cemetery_total": len(cem.items) if cem else 0,
        "cemetery_shown": min(len(cem.items), _PDF_ROWS) if cem else 0,
        "spa_listed": [
            {
                "kind": label("special_zones_spa_kind", item.kind),
                "name": item.name,
                "commune": item.commune_name or NOT_SPECIFIED,
                "legal_basis": item.legal_basis or NOT_SPECIFIED,
                "zones": " / ".join(
                    f"{name} {str(value).replace('.', ',')} ha"
                    for name, value in (("A", item.zone_a_ha), ("B", item.zone_b_ha), ("C", item.zone_c_ha))
                    if value is not None
                )
                or NOT_SPECIFIED,
            }
            for item in (spa.items if spa else [])
        ],
        "spa_register": spa.register_version if spa and spa.register_version else None,
        "not_covered": [label("special_zones_not_covered", key) for key in section.not_covered],
        "warnings": list(section.warnings),
    }


def _special_zones_limitations(section: SpecialZonesResult | None) -> list[str]:
    """Jedno zwięzłe zastrzeżenie (pełna notatka jest w sekcji 5, gdy ta ma wynik); zawsze mówi, czego sekcja nie sprawdza."""
    section = section or special_zones_from_snapshot(None)
    not_covered = "; ".join(label("special_zones_not_covered", key) for key in section.not_covered)
    prefix = "Strefy ochronne"
    if section.status in {"no_coverage", "unavailable", "unknown"}:
        prefix += f" ({_STATUS_LABELS[section.status]})"
    return [
        f"{prefix}: informacyjnie, położenie jako pasmo ±10 m, odległości do 10 m; brak wpisu nie dowodzi braku ograniczenia. "
        f"Poza zakresem: {not_covered}."
    ]
