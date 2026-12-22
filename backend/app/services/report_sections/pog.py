"""Sekcja raportu PDF: pog (wydzielone z report.py, #334)."""

from __future__ import annotations

from typing import Any
from app.core.planning_compatibility import COMPATIBILITY_STATUS_LABELS_PL
from app.core.report_config import pog_zone_layer_style, report_pog_style
from app.schemas.analyze import PogResult
from app.services.pog_provenance import RELATION_LABELS_PL
from app.shared.labels import label as labels_label, load_labels
from app.shared.planning_status import (
    COVERAGE_STATUS_LABELS_PL,
    DATA_AVAILABILITY_LABELS_PL,
    LEGAL_STATUS_LABELS_PL,
    pog_status_notes_pl,
)
from app.services.report_sections.common import (
    _area,
    _confidence_context,
    _format_bool,
    _format_date,
    _format_datetime,
    _format_percent,
    _format_trimmed,
    _share,
    _shares_sum,
    _source_brief,
    _unit_suffix,
)
from app.services.report_sections.mpzp import (
    _MPZP_ASSIGNMENT_LABELS,
)

# --- 4. POG ----------------------------------------------------------------------


_POG_PARAMETER_COLUMNS: tuple[tuple[str, str, str | None], ...] = (
    ("max_overground_floor_area_ratio", "Maks. nadziemna intensywność zabudowy", None),
    ("max_building_height_m", "Maks. wysokość zabudowy", "m"),
    ("max_building_coverage_pct", "Maks. udział powierzchni zabudowy", "%"),
    ("min_biologically_active_pct", "Min. udział powierzchni biologicznie czynnej", "%"),
)


def _pog_context(pog: PogResult | None) -> dict[str, Any] | None:
    if pog is None:
        return None
    evidence = pog.legal_status_evidence
    coverage_evidence = pog.coverage_evidence
    binding = pog.legal_status == "binding"
    return {
        "schema_version": pog.schema_version,
        "binding": binding,
        "legal_status": pog.legal_status,
        "legal_status_label": LEGAL_STATUS_LABELS_PL[pog.legal_status],
        "coverage_status": pog.coverage_status,
        "coverage_status_label": COVERAGE_STATUS_LABELS_PL[pog.coverage_status],
        "data_availability_label": DATA_AVAILABILITY_LABELS_PL[pog.data_availability],
        "status_confirmed_at": (_format_datetime(pog.status_confirmed_at) if pog.status_confirmed_at else None),
        "status_evidence": (
            {
                "source_name": labels_label("source", evidence.source_name),
                "official": evidence.official,
                "source_id": evidence.source_id,
                "raw_value": evidence.raw_value,
                "reference": evidence.reference,
                "confirmed_at": _format_datetime(evidence.confirmed_at) if evidence.confirmed_at else None,
            }
            if evidence is not None
            else None
        ),
        "coverage_evidence": (
            {
                "source_name": labels_label("source", coverage_evidence.source_name),
                "official": coverage_evidence.official,
                "source_id": coverage_evidence.source_id,
                "raw_value": coverage_evidence.raw_value,
                "reference": coverage_evidence.reference,
                "confirmed_at": (
                    _format_datetime(coverage_evidence.confirmed_at) if coverage_evidence.confirmed_at else None
                ),
            }
            if coverage_evidence is not None
            else None
        ),
        "status_notes": pog_status_notes_pl(
            pog.legal_status, pog.coverage_status, pog.data_availability, pog.status_confirmed_at
        ),
        "legacy_zone": (
            {
                "zone": pog.zone_type or pog.planning_zone,
                "area_ratio": _share(pog.area_ratio * 100.0) if pog.area_ratio is not None else None,
            }
            if not pog.zones and (pog.zone_type or pog.planning_zone)
            else None
        ),
        "uchwala_nr": pog.uchwala_nr,
        "uchwala_date": _format_date(pog.uchwala_date),
        "manual_review_required": pog.manual_review_required,
        "confidence": _confidence_context(pog.source),
        "zones": [_pog_zone_row(zone, pog) for zone in pog.zones],
        "zones_sum": _shares_sum([zone.area_pct for zone in pog.zones]),
        "slivers_note": _slivers_note(pog),
        "zones_empty_reason": (
            None
            if pog.zones
            else f"Brak stref przecinających działkę w danych POG (zakres danych: "
            f"{COVERAGE_STATUS_LABELS_PL[pog.coverage_status]}). Nie oznacza to braku planu."
        ),
        "overlays": [
            _overlay_group(
                "ouz",
                "Tabela 4.4. Obszar uzupełnienia zabudowy (OUZ)",
                pog.ouz,
                pog,
                decision=_membership(pog.in_ouz, pog),
                decision_label="Działka w OUZ (decyzja wg jawnych progów)",
                total=(pog.ouz_intersection_area_sqm, pog.ouz_intersection_pct),
                touches=pog.touches_ouz_boundary if _absence_established(pog) or pog.in_ouz else None,
            ),
            _overlay_group(
                "downtown",
                "Tabela 4.5. Obszar zabudowy śródmiejskiej (OZS)",
                pog.downtown_areas,
                pog,
                decision=_membership(pog.in_downtown_area, pog),
                decision_label="Działka w OZS",
            ),
            _overlay_group(
                "social",
                "Tabela 4.6. Obszar standardów dostępności infrastruktury społecznej (OSDIS)",
                pog.social_infrastructure_standard_areas,
                pog,
            ),
        ],
        "act": _pog_act_context(pog.act, binding),
    }


def _slivers_note(pog: PogResult) -> str | None:
    """Nota pod tabelą stref: ile artefaktów styku sąsiednich stref pominięto (zachowane w zapisie analizy)."""
    slivers = pog.topological_slivers
    if not slivers:
        return None
    area = sum(zone.area_sqm for zone in slivers)
    share = sum(zone.area_pct for zone in slivers)
    noun = "artefakt" if len(slivers) == 1 else "artefakty" if len(slivers) < 5 else "artefaktów"
    return (
        f"Pominięto {len(slivers)} {noun} styku sąsiednich stref (łącznie {area:.2f} m², {share:.2f}% działki) — "
        "nie są strefami planistycznymi działki i nie wchodzą do tabeli ani do sumy udziałów wierszy; "
        "zachowano je w zapisie analizy z flagą `topological_sliver`."
    )


def _pog_zone_row(zone: Any, pog: PogResult) -> dict[str, Any]:
    parameters = []
    for field, label, unit in _POG_PARAMETER_COLUMNS:
        value = getattr(zone, field)
        parameters.append(
            {
                "label": label,
                "value": (f"{_format_trimmed(float(value), 3)}{_unit_suffix(unit)}" if value is not None else None),
            }
        )
    return {
        "id": zone.id,
        "symbol": zone.symbol,
        "type": zone.type,
        "label": zone.label,
        "area": _area(zone.area_sqm),
        "share": _share(zone.area_pct),
        "is_dominant": pog.dominant_zone_id is not None and pog.dominant_zone_id == zone.id,
        "parameters": parameters,
        "primary_profile": [_profile(profile) for profile in zone.primary_profile],
        "additional_profiles": [_profile(profile) for profile in zone.additional_profiles],
        "feature_version": zone.feature_version,
        "gml_url": zone.gml_url if zone.gml_url_verified else None,
        "source": _source_brief(zone.source) if zone.source else None,
        "swatch": _zone_swatch(zone.type, pog),
        "status_label": LEGAL_STATUS_LABELS_PL[pog.legal_status],
        "binding": pog.legal_status == "binding",
    }


def _zone_swatch(code: str | None, pog: PogResult) -> str | None:
    """Kolor strefy ze stylu zapisanego w analizie (BK-403) — ten sam co na mapie."""
    style = report_pog_style(pog)
    if style is None:
        return None
    rgb = pog_zone_layer_style(code, style).fill_rgb
    return "#%02x%02x%02x" % rgb if rgb else None


def _profile(profile: Any) -> dict[str, str]:
    return {
        "code": profile.code,
        # Etykieta ze wspólnego słownika (jedna nazwa profilu w UI i PDF); nazwa z danych, gdy słownik jej nie zna.
        "label": (
            labels_label("profile", profile.code)
            if load_labels().has("profile", profile.code)
            else (profile.label or labels_label("profile", profile.code))
        ),
        "dictionary": profile.dictionary_source,
    }


def _absence_established(pog: PogResult) -> bool:
    """Czy zakres danych POG pozwala stwierdzić BRAK obszaru na działce (a nie tylko brak danych)."""
    return pog.coverage_status in {"available", "no_act_confirmed"}


def _membership(inside: bool, pog: PogResult) -> str:
    """Położenie w OUZ/OZS: ``False`` w wyniku oznacza też „nie ustalono”, więc „nie” wymaga pełnego zakresu danych."""
    return _format_bool(inside) if inside or _absence_established(pog) else "nie ustalono"


def _overlay_group(
    group_id: str,
    title: str,
    items: list[Any],
    pog: PogResult,
    *,
    decision: str | None = None,
    decision_label: str | None = None,
    total: tuple[float | None, float | None] | None = None,
    touches: bool | None = None,
) -> dict[str, Any]:
    empty = None
    if not items and total and total[0] is not None:
        empty = (
            "Snapshot nie zawiera listy obiektów (zapis sprzed kontraktu wszystkich obszarów) — "
            "powyżej wartości łączne."
        )
    elif not items:
        empty = (
            "Sprawdzono — brak obszaru przecinającego działkę."
            if _absence_established(pog)
            else "Nie ustalono — zakres danych POG nie pozwala stwierdzić braku obszaru "
            f"({COVERAGE_STATUS_LABELS_PL[pog.coverage_status]})."
        )
    return {
        "id": group_id,
        "title": title,
        "rows": [
            {
                "id": item.id,
                "symbol": item.symbol,
                "label": item.label,
                "area": _area(item.area_sqm),
                "share": _share(item.area_pct),
                "touches_boundary": _format_bool(item.touches_boundary),
                "feature_version": item.feature_version,
                "gml_url": item.gml_url if item.gml_url_verified else None,
                "source": _source_brief(item.source) if item.source else None,
            }
            for item in items
        ],
        "empty_reason": empty,
        "decision": decision,
        "decision_label": decision_label,
        "total_area": _area(total[0]) if total and total[0] is not None else None,
        "total_share": _share(total[1]) if total and total[1] is not None else None,
        "touches": _format_bool(touches) if touches is not None else None,
    }


def _pog_act_context(act: Any, binding: bool) -> dict[str, Any] | None:
    """Łańcuch provenance aktu; linki wyłącznie dla zweryfikowanych HTTPS."""
    if act is None:
        return None
    metadata = act.metadata
    return {
        "identifier": act.act_identifier or act.id,
        "internal_id": act.id,
        "version": act.act_version or act.version,
        "title": act.title,
        "resolution_number": act.resolution_number,
        "resolution_date": _format_date(act.resolution_date),
        "publication_id": act.publication_id,
        "version_started_at": (_format_datetime(act.version_started_at) if act.version_started_at else None),
        # BK-406: dla projektu nie używamy języka „obowiązuje”.
        "valid_from_label": (
            "Początek obowiązywania wersji (wg APP)" if binding else "Data początkowa w atrybucie APP (akt niewiążący)"
        ),
        "valid_from": _format_date(act.valid_from),
        "valid_to": _format_date(act.valid_to),
        "publication_date": _format_date(act.publication_date),
        "gml_url": act.gml_url if act.gml_url_verified else None,
        "card_url": act.card_url if act.card_url_verified else None,
        "data_release_id": act.data_release_id,
        "release_label": act.release_label,
        "artifact_sha256": act.artifact_sha256,
        "fetched_at": _format_datetime(act.fetched_at) if act.fetched_at else None,
        "metadata": (
            {
                "record_id": metadata.record_id,
                "resource_identifier": metadata.resource_identifier,
                "title": metadata.title,
                "record_sha256": metadata.record_sha256,
                "response_sha256": metadata.response_sha256,
                "publication_date": _format_date(metadata.publication_date),
                "revision_date": _format_date(metadata.revision_date),
                "creation_date": _format_date(metadata.creation_date),
                "date_stamp": _format_date(metadata.date_stamp),
                "fetched_at": _format_datetime(metadata.fetched_at) if metadata.fetched_at else None,
            }
            if metadata is not None
            else None
        ),
        "documents": [
            {
                "title": document.title or document.short_name or document.document_identifier,
                "short_name": document.short_name,
                "identifier": document.document_identifier,
                "identification_number": document.identification_number,
                "publication_id": document.publication_id,
                "version": document.document_version,
                "relation": RELATION_LABELS_PL.get(document.relation or "", document.relation),
                "document_date": _format_date(document.document_date),
                "effective_date": _format_date(document.effective_date),
                "repeal_date": _format_date(document.repeal_date),
                "record_sha256": document.record_sha256,
                "link": document.link if document.link_verified else None,
                "raw_link": None if document.link_verified else document.link,
                "status": document.status,
                "warning": document.warning,
            }
            for document in act.formal_documents
        ],
    }


def _compatibility_context(assessment: Any) -> dict[str, Any] | None:
    """Ocena relacji MPZP–POG jako osobna, informacyjna tabela (BK-205)."""
    if assessment is None:
        return None
    legacy = assessment.legacy_evidence
    return {
        "status": assessment.status,
        "status_label": COMPATIBILITY_STATUS_LABELS_PL[assessment.status],
        "reason_code": assessment.reason_code,
        "as_of": _format_date(assessment.as_of),
        "rule_id": assessment.rule_id,
        "rule_version": assessment.rule_version,
        "aggregation": assessment.aggregation,
        "rationale": assessment.rationale,
        "manual_review_required": assessment.manual_review_required,
        "informational_notice": assessment.informational_notice,
        "sources": [
            {
                "kind": source.kind,
                "label": source.label,
                "reference": source.reference,
                "version": source.version,
                "as_of": _format_date(source.as_of),
            }
            for source in assessment.sources
        ],
        "pairs": [
            {
                "label": f"{pair.mpzp_zone_symbol} × {pair.pog_zone_symbol or pair.pog_zone_type}",
                "ids": f"MPZP {pair.mpzp_zone_id or '—'} / POG {pair.pog_zone_id}",
                "mpzp_method": _MPZP_ASSIGNMENT_LABELS.get(pair.mpzp_assignment_method, pair.mpzp_assignment_method),
                "mpzp_function": pair.mpzp_function,
                "status_label": COMPATIBILITY_STATUS_LABELS_PL[pair.status],
                "rule_result": pair.rule_result,
                "spatial": pair.spatially_identified,
                "overlap": (
                    f"{_area(pair.overlap_area_sqm)}"
                    + (f" ({_share(pair.overlap_pct)})" if pair.overlap_pct is not None else "")
                    if pair.overlap_area_sqm is not None
                    else "nieustalone"
                ),
                "rule": f"{pair.rule_id} v{pair.rule_version}" if pair.rule_id else "brak reguły",
                "source": pair.source,
                "as_of": _format_date(pair.as_of),
                "rationale": pair.rationale,
                "manual_review": pair.manual_review_required,
            }
            for pair in assessment.zone_pairs
        ],
        "legacy": (
            {
                "origin": legacy.origin,
                "conflict": legacy.conflict_with_mpzp,
                "result": legacy.result,
                "reasoning": legacy.reasoning,
                "confidence": (_format_percent(legacy.confidence * 100.0) if legacy.confidence is not None else None),
            }
            if legacy is not None
            else None
        ),
    }
