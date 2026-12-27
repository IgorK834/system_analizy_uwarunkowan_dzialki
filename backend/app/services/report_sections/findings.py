"""Sekcja raportu PDF: findings (wydzielone z report.py, #334)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from app.core.planning_compatibility import COMPATIBILITY_STATUS_LABELS_PL
from app.modules.reporting.domain import mpzp_texts as mt
from app.modules.reporting.domain.sections import (
    FINDING_KIND_LABELS,
    QUALITY_SECTIONS,
    SECTION_BY_ID,
    SECTION_STATUS_LABELS,
)
from app.schemas.analyze import AnalyzeResponse, PogResult, TerrainResult
from app.schemas.source import SectionQuality, SectionQualityMatrix
from app.services.section_quality import build_section_quality
from app.services.terrain import terrain_from_snapshot
from app.services.land_cover import land_cover_from_snapshot
from app.shared.labels import label as labels_label
from app.shared.model_reading import MODEL_READING_SHORT
from app.shared.mpzp_status_text import MPZP_RU_IN_FORCE_UNCONFIRMED
from app.shared.data_quality import (
    FRESHNESS_LABELS_PL,
    FRESHNESS_NO_POLICY,
    FreshnessRule,
    evaluate_freshness,
    unknown_freshness,
    format_age_pl,
    reason_label_pl,
)
from app.shared.planning_status import (
    COVERAGE_STATUS_LABELS_PL,
    DATA_AVAILABILITY_LABELS_PL,
    LEGAL_STATUS_LABELS_PL,
    pog_zone_share_note_pl,
)
from app.services.report_sections.common import (
    _ANALYSIS_STATUS_LABELS,
    _area,
    _format_datetime,
    _has_model_reading,
    _meters,
    _plural,
    _sentence,
    _share,
    _warning_context,
)
from app.services.report_sections.infrastructure import (
    _BDOT_STATUS_LABELS,
    _UTILITIES_LABELS,
    _buildings_finding,
    _road_finding,
)
from app.services.report_sections.geology import _geology_finding
from app.services.report_sections.soils import _soils_finding
from app.services.report_sections.special_zones import _special_zones_finding
from app.services.report_sections.nuisances import _nuisances_finding
from app.services.report_sections.landslides import _landslides_finding
from app.services.report_sections.parcel import (
    _additional_finding,
    _egib_finding,
    _market_finding,
)
from app.services.report_sections.risks import (
    _risk_finding,
    _risk_sections,
)
from app.services.report_sections.terrain import (
    _TERRAIN_STATUS_LABELS,
)

# --- 2 i 8. Podsumowanie i macierz jakości --------------------------------------


def _domain_assessments(
    response: AnalyzeResponse,
    quality: SectionQualityMatrix,
    export_at: datetime,
) -> list[dict[str, Any]]:
    """Jeden wiersz na sekcję analizy — ten sam dla podsumowania i macierzy jakości.

    Status, źródło, czas pobrania, wydanie, flaga weryfikacji, świeżość i powody
    pochodzą z zapisanej macierzy (BK-504); raport dokłada tylko treść ustalenia i
    rodzaj. Wiek na dzień eksportu jest liczony osobno (``export_*``) i nie
    zmienia zapisanej oceny.
    """
    findings = {
        "parcel": _parcel_finding(response),
        "mpzp": _mpzp_finding(response),
        "pog": _pog_finding(response.pog),
        "pog_overlays": _overlays_finding(response.pog),
        **{section.section: _risk_finding(section) for section in _risk_sections(response)},
        "terrain": _terrain_finding(response.terrain),
        "utilities": _utilities_finding(response),
        "transport": _road_finding(response.road_context),
        "buildings": _buildings_finding(response.neighbour_buildings),
        "land_cover": (
            "Pokrycie terenu i lasy: "
            + _BDOT_STATUS_LABELS[(response.land_cover or land_cover_from_snapshot(None)).status],
            "computed" if response.land_cover and response.land_cover.status == "available" else None,
        ),
        "egib": _egib_finding(response.egib),
        "landslides": _landslides_finding(response.landslides),
        "geology": _geology_finding(response.geology),
        "soils": _soils_finding(response.soils),
        "special_zones_cpk": _special_zones_finding(response.special_zones, "cpk"),
        "special_zones_cemeteries": _special_zones_finding(response.special_zones, "cemeteries"),
        "special_zones_spa": _special_zones_finding(response.special_zones, "spa"),
        "nuisances_asbestos": _nuisances_finding(response.nuisances),
        "market": _market_finding(response.market),
        "additional": _additional_finding(response.additional_constraints),
        "mpzp_pog_relation": _compatibility_finding(response.pog),
    }
    by_key = {item.section: item for item in quality.sections}
    # Stary snapshot może nie mieć później dodanej sekcji (np. buildings). Nie zmieniamy historycznej macierzy.
    missing = any(spec.key not in by_key for spec in QUALITY_SECTIONS)
    fallbacks = (
        {item.section: item for item in build_section_quality(response, origin="reconstructed").sections}
        if missing
        else {}
    )
    rows: list[dict[str, Any]] = []
    for spec in QUALITY_SECTIONS:
        item = by_key.get(spec.key) or fallbacks[spec.key]
        finding, kind = findings[spec.key]
        rows.append(
            {
                "key": spec.key,
                "domain": spec.label,
                "section": SECTION_BY_ID[spec.report_section].number,
                "status": item.status,
                "status_label": SECTION_STATUS_LABELS[item.status],
                "finding": _sentence(finding),
                "kind": kind,
                "kind_label": FINDING_KIND_LABELS.get(kind or "", "—"),
                "source_id": item.source_id,
                "source_name": labels_label("source", item.source_name) if item.source_name else None,
                "fetched_at": _format_datetime(item.fetched_at) if item.fetched_at else None,
                "data_as_of": item.data_as_of.isoformat() if item.data_as_of else None,
                "data_as_of_reason": item.data_as_of_reason,
                "release": item.data_release_id,
                "version": item.source_version,
                "manual_review": item.manual_review_required,
                "freshness_state": item.freshness.state,
                "freshness_label": FRESHNESS_LABELS_PL[item.freshness.state],
                "freshness_detail": _freshness_detail(item),
                "reason_codes": [{"code": code, "label": reason_label_pl(code)} for code in item.reason_codes],
                "reason": "; ".join(reason_label_pl(code) for code in item.reason_codes) or None,
                "export": _export_age(item, export_at),
            }
        )
    return rows


def _freshness_detail(item: SectionQuality) -> str:
    freshness = item.freshness
    parts = [f"wiek {format_age_pl(freshness.age_seconds)}"]
    if freshness.max_age_days is not None:
        parts.append(f"reguła źródła: {freshness.max_age_days} dni")
    else:
        parts.append("brak reguły wieku")
    # „Brak reguły wieku” jest już w opisie; dopisujemy tylko inne powody (stary
    # pomiar, czas z przyszłości/bez strefy, brak czasu, brak źródła).
    if freshness.reason_code and freshness.state != "fresh" and freshness.reason_code != FRESHNESS_NO_POLICY:
        parts.append(reason_label_pl(freshness.reason_code))
    return "; ".join(parts)


def _export_age(item: SectionQuality, export_at: datetime) -> dict[str, Any]:
    """Wiek danych na dzień eksportu wg reguły zapisanej z oceną (tylko odczyt)."""
    freshness = item.freshness
    rule = (
        FreshnessRule(
            max_age_days=freshness.max_age_days,
            basis=freshness.basis or "project_decision",
            rationale="reguła zapisana z oceną jakości",
        )
        if freshness.max_age_days is not None
        else None
    )
    timestamp = item.fetched_at
    if freshness.date_basis == "data_as_of":
        timestamp = datetime.combine(item.data_as_of, datetime.min.time(), timezone.utc) if item.data_as_of else None
    verdict = evaluate_freshness(timestamp, export_at, rule)
    if timestamp is None and freshness.date_basis == "data_as_of":
        verdict = unknown_freshness("FRESHNESS_NO_DATA_AS_OF", rule)
    return {
        "state": verdict.state,
        "label": FRESHNESS_LABELS_PL[verdict.state],
        "age": format_age_pl(verdict.age_seconds),
        "stale": verdict.state == "stale",
        "note": (
            "starsze niż reguła wieku źródła w dniu eksportu"
            if verdict.state == "stale"
            else reason_label_pl(verdict.reason_code)
            if verdict.reason_code
            else "w granicach reguły wieku źródła"
        ),
    }


def _quality_context(
    response: AnalyzeResponse,
    quality: SectionQualityMatrix,
    rows: list[dict[str, Any]],
    export_at: datetime,
) -> dict[str, Any]:
    stale_rows = [row for row in rows if row["export"]["stale"]]
    used_statuses = {row["status"] for row in rows}
    used_freshness = {row["freshness_state"] for row in rows}
    legend = quality.legend
    return {
        "rows": rows,
        "matrix_sha256": quality.matrix_sha256,
        "policy_version": quality.policy_version,
        "reference_at": _format_datetime(quality.reference_at),
        "origin": quality.origin,
        "integrity_ok": quality.integrity_ok(),
        "legend": {
            "statuses": [
                {"id": item.id, "label": item.label, "description": item.description, "used": item.id in used_statuses}
                for item in legend.statuses
            ],
            "freshness": [
                {"id": item.id, "label": item.label, "description": item.description, "used": item.id in used_freshness}
                for item in legend.freshness
            ],
        },
        "export_at": _format_datetime(export_at),
        "export_stale": [row["domain"] for row in stale_rows],
        "warnings": [_warning_context(warning) for warning in response.warnings],
    }


def _parcel_finding(response: AnalyzeResponse) -> tuple[str, str | None]:
    parcel = response.parcel
    if parcel is None:
        return "Nie ustalono geometrii działki.", None
    return (
        f"Pole {_area(parcel.metrics.area_sqm)}, obwód {_meters(parcel.metrics.perimeter_m, 2)}.",
        "computed",
    )


def _mpzp_finding(response: AnalyzeResponse) -> tuple[str, str | None]:
    zones = response.mpzp_zones
    if response.manual_zone_required:
        return "Analiza wstrzymana — symbol strefy wymaga ręcznego podania.", "manual"
    if not zones:
        state = response.mpzp_status
        label = f" Stan ustalenia MPZP: {state.label}." if state is not None else ""
        acts = [act.resolution_number or act.act_identifier or "akt bez numeru" for act in response.mpzp_acts]
        listed = f" Akty: {', '.join(acts)}." if acts else ""
        return f"Brak stref MPZP w wyniku.{label}{listed}", None
    parts = [
        f"{zone.zone_symbol} ({_share(zone.intersection_pct) if zone.intersection_pct is not None else 'udział nieustalony'})"
        for zone in zones
    ]
    manual = any(zone.assignment_method == "manual_user_input" for zone in zones)
    state = response.mpzp_status
    caveat = (
        f" Uwaga: {mt.UNCONFIRMED_NOTE}."
        if state is not None and MPZP_RU_IN_FORCE_UNCONFIRMED in state.reason_codes
        else ""
    )
    dominant = mt.dominant_note(response)
    if dominant:
        caveat += f" {dominant}"
    return (
        f"{len(zones)} {_plural(len(zones), 'strefa', 'strefy', 'stref')}: {', '.join(parts)}.{caveat}",
        "manual" if manual else "source_fact",
    )


def _pog_finding(pog: PogResult | None) -> tuple[str, str | None]:
    if pog is None:
        return "Snapshot nie zawiera wyniku POG.", None
    zones = (
        ", ".join(f"{zone.symbol or zone.type} ({_share(zone.area_pct)})" for zone in pog.zones)
        or "brak stref przecinających działkę w danych"
    )
    parts = [f"Status aktu: {LEGAL_STATUS_LABELS_PL[pog.legal_status]}. Strefy: {zones}."]
    reason_parts = []
    if pog.legal_status != "binding":
        reason_parts.append(LEGAL_STATUS_LABELS_PL[pog.legal_status])
    if pog.coverage_status != "available":
        reason_parts.append(COVERAGE_STATUS_LABELS_PL[pog.coverage_status])
        share_note = pog_zone_share_note_pl(zone.area_pct for zone in (*pog.zones, *pog.topological_slivers))
        if share_note:
            reason_parts.append(share_note)
    if pog.data_availability != "current":
        reason_parts.append(DATA_AVAILABILITY_LABELS_PL[pog.data_availability])
    if reason_parts:
        parts.append("Zastrzeżenia: " + "; ".join(reason_parts) + ".")
    return " ".join(parts), "source_fact"


def _overlays_finding(pog: PogResult | None) -> tuple[str, str | None]:
    if pog is None:
        return "Nie ustalono (brak wyniku POG).", None
    parts = [
        f"OUZ: {_overlay_brief(pog.ouz, pog)}",
        f"OZS: {_overlay_brief(pog.downtown_areas, pog)}",
        f"OSDIS: {_overlay_brief(pog.social_infrastructure_standard_areas, pog)}",
    ]
    return "; ".join(parts) + ".", "computed"


def _overlay_brief(items: list[Any], pog: PogResult) -> str:
    if items:
        return ", ".join(f"{item.symbol or item.label or item.id} {_share(item.area_pct)}" for item in items)
    if pog.coverage_status in {"available", "no_act_confirmed"}:
        return "brak obszaru przecinającego działkę"
    return "nie ustalono"


def _terrain_finding(terrain: TerrainResult | None) -> tuple[str, str | None]:
    terrain = terrain or terrain_from_snapshot(None)
    if terrain.status == "available":
        return (
            f"Deniwelacja {_meters(terrain.height_difference_m)} (Hmin {_meters(terrain.min_height_m)}, "
            f"Hmax {_meters(terrain.max_height_m)}).",
            "computed",
        )
    return (
        f"{_TERRAIN_STATUS_LABELS[terrain.status]} — deniwelacja nieznana, nie oznacza to płaskiego terenu.",
        None,
    )


def _utilities_finding(response: AnalyzeResponse) -> tuple[str, str | None]:
    preview = response.utilities_preview
    buffers = len(response.infrastructure)
    suffix = f" Bufory techniczne sieci: {buffers} (przybliżenie)." if buffers else ""
    if preview is None:
        return "Nie sprawdzono pokrycia KIUT." + suffix + " Brak danych nie oznacza braku sieci.", None
    return f"{_UTILITIES_LABELS[preview.coverage_status]}.{suffix}", "source_fact"


def _compatibility_finding(pog: PogResult | None) -> tuple[str, str | None]:
    assessment = pog.compatibility_assessment if pog else None
    if assessment is None:
        return "Nie wykonano oceny relacji MPZP–POG.", None
    return (
        f"{COMPATIBILITY_STATUS_LABELS_PL[assessment.status]} — analiza informacyjna, nie opinia prawna.",
        "computed",
    )


def _manual_flags(response: AnalyzeResponse) -> list[str]:
    flags = []
    if response.status != "complete":
        flags.append(f"Status analizy: {_ANALYSIS_STATUS_LABELS.get(response.status, response.status)}.")
    if any(zone.assignment_method == "manual_user_input" for zone in response.mpzp_zones):
        flags.append("Symbol strefy MPZP podano ręcznie — parametry zależne wymagają weryfikacji.")
    if _has_model_reading(response):
        flags.append(f"Część parametrów MPZP to {MODEL_READING_SHORT} — wymaga potwierdzenia w uchwale.")
    if response.manual_zone_required:
        flags.append("Analiza oczekuje na ręczne podanie symbolu strefy MPZP.")
    return flags
