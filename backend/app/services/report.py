"""Generator raportu PDF v2 analizy uwarunkowań przestrzennych działki.

Raport (BK-501–503, ADR-010) jest budowany wyłącznie z zapisanego snapshotu
analizy (``build_analyze_response_from_analysis``) i zamrożonego snapshotu map
(``analyses.report_map_snapshot``). Nie uruchamia analizy, nie odpytuje usług
domenowych i nie pobiera WMS: mapy są renderowane lokalnie, a WeasyPrint
dostaje ``url_fetcher`` odrzucający każdy zasób poza ``data:``.

Struktura: dziesięć sekcji z ``reporting.domain.sections`` w stałej kolejności
oraz załącznik z tabelą mapowania pól API. Każda wartość jest oznaczona jako
fakt źródłowy, wynik obliczenia, przybliżenie albo dane ręczne; ``null`` jest
pokazywany jako „nie określono” (różne od 0), a brak danych — jawnie, z
powodem. Raport nie zawiera syntetycznego scoringu ani uśredniania parametrów
różnych stref. Szablon HTML (``app/templates/report.html``) jest renderowany
przez Jinja2 z ``autoescape``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Final, Iterable, Literal

from geoalchemy2.shape import to_shape
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from sqlalchemy.orm import Session

from app.core.timing import stage
from app.core.planning_compatibility import COMPATIBILITY_STATUS_LABELS_PL
from app.core.report_config import (
    REPORT_DISCLAIMER,
    REPORT_SYSTEM_NAME,
    REPORT_TITLE,
    describe_confidence,
    pog_zone_layer_style,
    report_pog_style,
)
from app.models.analysis import Analysis
from app.modules.reporting.domain import mpzp_texts as mt
from app.modules.reporting.domain.field_mapping import MAPPING_KIND_LABELS
from app.modules.reporting.domain.sections import (
    FINDING_KIND_DESCRIPTIONS,
    FINDING_KIND_LABELS,
    NOT_SPECIFIED,
    QUALITY_SECTIONS,
    REPORT_LAYOUT_VERSION,
    REPORT_SECTIONS,
    SECTION_BY_ID,
    SECTION_STATUS_LABELS,
)
from app.schemas.analyze import (
    BoundaryPointsTable,
    AnalyzeResponse,
    MpzpZoneResult,
    PogResult,
    RiskResult,
    RiskSectionResult,
    TerrainReliefResult,
    TerrainResult,
)
from app.schemas.source import (
    SectionQuality,
    SectionQualityMatrix,
    SourceMetadata,
    WarningMessage,
)
from app.schemas.area import AreaComposition, AreaPartLayer
from app.schemas.egib import EgibResult
from app.schemas.accessibility import AccessibilityResult
from app.schemas.additional import AdditionalConstraintsResult
from app.schemas.permits import PermitsResult
from app.schemas.market import MarketResult
from app.services.geometry import RECTANGLE_DEFINITION, SHAPE_FACTOR_DEFINITION, SHAPE_FACTOR_FORMULA
from app.services.mpzp_contract import PROVISION_LABELS, STATUS_LABELS
from app.services.mpzp_zones import PARSER_TO_API_PARAMETER_MAP
from app.services.persistence import build_analyze_response_from_analysis
from app.services.pog_provenance import RELATION_LABELS_PL
from app.services.report_fields import field_presence
from app.services.report_map import RenderedMap, ReportMaps, format_length_m, render_report_maps
from app.services.report_map_snapshot import build_report_map_snapshot
from app.services.risks import risk_sections_from_snapshot
from app.services.section_quality import build_section_quality
from app.services.terrain import terrain_from_snapshot
from app.services.land_cover import land_cover_from_snapshot
from app.schemas.bdot_context import NeighbourBuildingsResult, RoadContextResult
from app.services.bdot_context import neighbour_buildings_from_snapshot, road_context_from_snapshot
from app.shared.labels import label as labels_label
from app.shared.labels import load_labels, plain_warning
from app.shared.labels import term as terms_term
from app.shared.mpzp_status_text import MPZP_STATUS_MISSING_MESSAGE
from app.shared.model_reading import (
    EXTRACTION_METHOD_LLM_VERIFIED,
    MODEL_READING_DISCLAIMER,
    MODEL_READING_MARK,
    MODEL_READING_SHORT,
    NO_DATA_NOT_NO_RESTRICTION,
    NULL_NOT_ZERO,
    is_model_reading,
)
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
    pog_status_notes_pl,
)

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"
REPORT_TEMPLATE_NAME = "report.html"


class AnalysisReportNotFoundError(Exception):
    """Analiza o podanym identyfikatorze nie istnieje w bazie."""


class AnalysisReportRenderError(Exception):
    """Nie udało się wygenerować dokumentu PDF z gotowego szablonu HTML."""


@dataclass(frozen=True)
class AnalysisRecordMeta:
    """Metadane wiersza analizy spoza kontraktu API (wersje, wydania)."""

    result_contract_version: str | None = None
    data_release_ids: tuple[int, ...] = ()
    cache_signature: str | None = None


def generate_analysis_report_pdf(analysis_id: int, db: Session, *, export_at: datetime | None = None) -> bytes:
    """Generuje raport PDF dla zapisanej analizy wyłącznie z jej snapshotu.

    Zgłasza ``AnalysisReportNotFoundError``, gdy analiza nie istnieje, oraz
    ``AnalysisReportRenderError`` przy błędzie samego renderowania PDF. Brak
    danych pojedynczej sekcji nie przerywa generowania — sekcja opisuje powód.

    ``export_at`` (domyślnie teraz) jest punktem odniesienia *dodatkowego*
    ostrzeżenia o wieku danych na dzień eksportu (BK-504). Nie wpływa na zapisaną
    macierz jakości ani jej ``matrix_sha256``.
    """
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise AnalysisReportNotFoundError(f"Analiza o identyfikatorze {analysis_id} nie istnieje.")

    with stage("report_snapshot_load"):
        response = build_analyze_response_from_analysis(analysis, db)
    with stage("report_maps"):
        maps = _render_maps(analysis, response)
    record = AnalysisRecordMeta(
        result_contract_version=analysis.result_contract_version,
        data_release_ids=tuple(analysis.data_release_ids or ()),
        cache_signature=analysis.cache_signature,
    )
    with stage("report_html"):
        html = _render_report_html(_build_report_context(response, maps, record, export_at=export_at))
    logger.info("Wygenerowano HTML raportu dla analizy %s", analysis_id)
    with stage("report_pdf_render"):
        return _html_to_pdf(html)


def _render_maps(analysis: Analysis, response: AnalyzeResponse) -> ReportMaps | None:
    """Mapy z zamrożonego snapshotu; dla starych analiz — odtworzone lokalnie.

    Awaria renderera nie blokuje raportu: sekcje pokażą powód braku mapy.
    """
    try:
        stored = analysis.report_map_snapshot
        if stored:
            return render_report_maps(stored, from_snapshot=True)
        rebuilt = build_report_map_snapshot(
            response,
            to_shape(analysis.parcel.geometry),
            frozen_at=response.analyzed_at,
        )
        return render_report_maps(rebuilt, from_snapshot=False)
    except Exception:  # noqa: BLE001 - mapa jest opcjonalna (także MapSnapshotError)
        logger.exception("Renderowanie map raportu nie powiodło się")
        return None


# --- Kontekst raportu -------------------------------------------------------------


def _build_report_context(
    response: AnalyzeResponse,
    maps: ReportMaps | None = None,
    record: AnalysisRecordMeta | None = None,
    export_at: datetime | None = None,
) -> dict[str, Any]:
    """Kontekst prezentacyjny dziesięciu sekcji raportu v2."""
    record = record or AnalysisRecordMeta()
    export_time = export_at or datetime.now(timezone.utc)
    # Wynik bez zapisanej macierzy (np. niezapisany) jest oceniany na potrzeby
    # raportu jako odtworzony — raport nie udaje oceny z chwili analizy.
    quality = response.section_quality or build_section_quality(response, origin="reconstructed")
    domains = _domain_assessments(response, quality, export_time)
    map_unavailable = (
        "Nie udało się wygenerować map raportu. Pozostała część raportu jest kompletna." if maps is None else None
    )
    return {
        "title": REPORT_TITLE,
        "system_name": REPORT_SYSTEM_NAME,
        "disclaimer": REPORT_DISCLAIMER,
        "layout_version": REPORT_LAYOUT_VERSION,
        "not_specified": NOT_SPECIFIED,
        "sections": [{"id": item.id, "number": item.number, "title": item.title} for item in REPORT_SECTIONS],
        "section": {item.id: {"number": item.number, "title": item.title} for item in REPORT_SECTIONS},
        "finding_kinds": [
            {"id": key, "label": FINDING_KIND_LABELS[key], "description": FINDING_KIND_DESCRIPTIONS[key]}
            for key in FINDING_KIND_LABELS
        ],
        "generated_at": _format_datetime(export_time),
        "analysis_id": response.analysis_id,
        "status": response.status,
        "status_label": _ANALYSIS_STATUS_LABELS.get(response.status, response.status),
        "completeness": _completeness_context(response),
        "analyzed_at": _format_datetime(response.analyzed_at),
        # Okładka i nagłówek bieżący: dla terenu złożonego czytelna nazwa zamiast klucza ``MULTI-…``/``POLY-…`` (klucz jest w Tabeli 1.1).
        "parcel_identifier": _cover_subject(response),
        "subject_label": "Teren" if response.area_composition is not None else "Działka",
        "manual_zone_declared": any(zone.assignment_method == "manual_user_input" for zone in response.mpzp_zones),
        "map_unavailable": map_unavailable,
        "maps": _maps_context(maps),
        "parcel": _parcel_context(response),
        "egib": _egib_context(response.egib),
        "market": _market_context(response.market),
        "accessibility": _accessibility_context(response.accessibility),
        "permits": _permits_context(response.permits),
        "additional": _additional_context(response.additional_constraints),
        "summary": {
            "rows": domains,
            "manual_flags": _manual_flags(response),
        },
        "mpzp": _mpzp_section_context(response),
        "pog": _pog_context(response.pog),
        "compatibility": _compatibility_context(response.pog.compatibility_assessment if response.pog else None),
        "risk_sections": _risk_sections_context(response),
        "terrain": _terrain_context(response.terrain),
        "land_cover": _land_cover_context(response.land_cover),
        "road": _road_context(response.road_context),
        "buildings": _buildings_context(response.neighbour_buildings),
        "utilities_preview": _utilities_preview_context(response),
        "infrastructure": [_infrastructure_context(item) for item in response.infrastructure],
        "quality": _quality_context(response, quality, domains, export_time),
        "sources": [_source_context(source) for source in response.sources],
        "provenance": _provenance_context(response, maps, record, quality),
        "limitations": _build_limitations(response, maps),
        "field_mapping": _field_mapping_context(response),
    }


_ANALYSIS_STATUS_LABELS: dict[str, str] = {
    "complete": "analiza kompletna — wszystkie sekcje w zakresie sprawdzono",
    "partial": "analiza częściowa — nie wszystkie sekcje w zakresie sprawdzono (szczegóły: pasek kompletności)",
    "waiting_for_user_input": "analiza wstrzymana — wymaga symbolu strefy MPZP",
    "waiting_for_zone_symbol": "analiza wstrzymana — wymaga symbolu strefy MPZP",
    "failed": "analiza zakończona błędem",
}


_COMPLETENESS_STATE_LABELS: Final[dict[str, str]] = {
    "checked": "sprawdzono",
    "missing": "brak",
    "out_of_scope": "poza zakresem",
}
_COMPLETENESS_BASIS_LABELS: Final[dict[str, str]] = {
    "vector_intersection": "przecięcie z lokalnym wektorem stref",
    "document_candidate": "akt i dokument, bez lokalnego wektora",
    "no_match": "kanały odpowiedziały i nie wskazały planu",
}


def _completeness_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    """Pasek kompletności ze strony 1 raportu — ten sam komunikat i te same stany co w API i UI (AU-104)."""
    completeness = response.completeness
    if completeness is None:
        return None
    return {
        "headline": completeness.headline,
        "checked": completeness.checked,
        "total": completeness.total,
        "complete": completeness.complete,
        "rule_version": completeness.rule_version,
        "origin": completeness.origin,
        "notes": list(completeness.notes),
        "sections": [
            {
                "label": item.label,
                "state": item.state,
                "state_label": _COMPLETENESS_STATE_LABELS[item.state],
                "quality_label": SECTION_STATUS_LABELS[item.quality_status],
                "basis": _COMPLETENESS_BASIS_LABELS.get(item.basis or "", None),
                "manual_review": item.manual_review_required,
            }
            for item in completeness.sections
        ],
    }


def _maps_context(maps: ReportMaps | None) -> dict[str, Any]:
    if maps is None:
        return {}
    frame = maps.frame
    bar = frame.get("scale_bar", {})
    common = {
        "config_version": maps.config_version,
        "crs": frame.get("crs", "EPSG:2180"),
        "scale_text": (
            f"podziałka {format_length_m(float(bar['length_m']))}; 1 piksel obrazu = "
            f"{_format_trimmed(float(frame['meters_per_pixel']), 3)} m w terenie"
            if bar
            else None
        ),
        "extent": (
            f"{_format_trimmed(frame['min_x'], 2)}–{_format_trimmed(frame['max_x'], 2)} m (X), "
            f"{_format_trimmed(frame['min_y'], 2)}–{_format_trimmed(frame['max_y'], 2)} m (Y)"
        ),
        "semantic_short": maps.semantic_sha256[:16],
        "from_snapshot": maps.from_snapshot,
        "integrity_ok": maps.integrity_ok,
        "basemap_used": maps.basemap.get("used", False),
        "basemap_license": maps.basemap.get("license"),
        "warnings": maps.warnings,
    }
    return {item.id: {**common, **_rendered_map_context(item, maps)} for item in maps.maps}


def _rendered_map_context(item: RenderedMap, maps: ReportMaps) -> dict[str, Any]:
    return {
        "id": item.id,
        "title": item.title,
        "mode": item.mode,
        "mode_label": item.mode_label,
        "status": item.status,
        "empty_reason": item.empty_reason,
        "data_uri": item.data_uri,
        "png_sha_short": (item.png_sha256 or "")[:16] or None,
        "legend": item.legend,
        "notes": item.notes,
        "data_dates": [_format_iso(value) for value in item.data_dates],
        "data_release_ids": item.data_release_ids,
        "style_version": maps.pog_style_version if item.id == "pog" else None,
        "style_from_analysis": maps.pog_style_from_analysis,
    }


# --- 1. Identyfikacja i geometria ------------------------------------------------


# W PDF tabela wierzchołków jest skrócona (obrys z ULDK bywa bardzo długi); pełna lista jest w plikach do pobrania.
PDF_BOUNDARY_ROWS = 40

_PART_LAYER_REASONS: Final[dict[str, str]] = {
    "ZONES_NOT_ESTABLISHED": "stref nie ustalono",
    "ZONES_WITHOUT_GEOMETRY": "strefy bez geometrii wektorowej — rozbicia nie wyznaczono",
    "SECTION_NOT_AVAILABLE": "sekcja niedostępna",
    "BREAKDOWN_FAILED": "obliczenie rozbicia nie powiodło się",
    "BREAKDOWN_NOT_COMPUTED": "rozbicia nie wyliczono",
}
_GEOMETRY_STATE_LABELS: Final[dict[str, str]] = {
    "valid": "geometria poprawna (OGC)",
    "repaired": "geometria naprawiona przed obliczeniami (wymaga weryfikacji)",
}


def _parcel_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    parcel = response.parcel
    if parcel is None:
        return None
    metrics = parcel.metrics
    return {
        "identifier": parcel.parcel_identifier,
        "source": _source_brief(parcel.source),
        "area": _composition_context(response.area_composition),
        "rows": [
            ("Pole powierzchni działki", _area(metrics.area_sqm), "computed"),
            ("Pole powierzchni działki [ha]", f"{_format_number(metrics.area_ha, 4)} ha", "computed"),
            ("Obwód", _meters(metrics.perimeter_m, 2), "computed"),
            ("Długość (dłuższy bok minimalnego prostokąta obrysu)", _meters(metrics.length_m, 2), "computed"),
            ("Szerokość (krótszy bok minimalnego prostokąta obrysu)", _meters(metrics.width_m, 2), "computed"),
            (
                f"Współczynnik kształtu ({SHAPE_FACTOR_FORMULA})",
                _format_number(metrics.shape_factor, 4) or NOT_SPECIFIED,
                "computed",
            ),
            ("Geometria poprawna (OGC)", _format_bool(metrics.is_valid), "computed"),
            ("Geometria naprawiana przed obliczeniami", _format_bool(metrics.geometry_repaired), "computed"),
            (
                "Szacowany obszar zabudowy po technicznym odsunięciu od granic",
                _area(response.buildable_area_sqm),
                "approximation",
            ),
        ],
        "definitions": [RECTANGLE_DEFINITION, SHAPE_FACTOR_DEFINITION],
        "boundary": _boundary_context(parcel.boundary),
    }


_EGIB_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "dane odczytane",
    "no_match": "usługa nie zwróciła rekordu działki",
    "no_coverage": "brak pokrycia",
    "unavailable": "usługa niedostępna",
    "unknown": "nie ustalono",
}


def _cover_subject(response: AnalyzeResponse) -> str | None:
    parcel = response.parcel
    if parcel is None:
        return None
    composition = response.area_composition
    if composition is None:
        return parcel.parcel_identifier
    name = composition.display_name
    return name if len(name) <= 90 else name[:89] + "…"


def _egib_status_label(status: str, reason: str | None) -> str:
    """Wielokąt użytkownika nie jest działką: sekcja „nie dotyczy”, a nie „brak kontraktu powiatu”."""
    if reason == "EGIB_POLYGON_NOT_A_PARCEL":
        return "nie dotyczy"
    return _EGIB_STATUS_LABELS.get(status, status)


def _egib_context(egib: EgibResult | None) -> dict[str, Any] | None:
    """Tabela 1.5: nieosobowe dane ewidencyjne per działka; pola osobowe nie istnieją w kontrakcie."""
    if egib is None:
        return None
    rows = []
    for item in egib.parcels:
        land_use = "; ".join(
            token.raw if token.recognized else f"{token.raw} (poza słownikiem)" for token in item.land_use
        ) or (item.land_use_raw or NOT_SPECIFIED)
        rows.append(
            {
                "identifier": item.parcel_identifier,
                "status": _egib_status_label(item.status, item.reason_code),
                "reason": reason_label_pl(item.reason_code) if item.reason_code else None,
                "official_area": _area(item.official_area_sqm),
                "geometric_area": _area(item.geometric_area_sqm),
                "difference": _area(item.area_difference_sqm) if item.area_difference_sqm is not None else NOT_SPECIFIED,
                "land_use": land_use,
            }
        )
    return {
        "status": _egib_status_label(egib.status, egib.reason_code),
        "reason": reason_label_pl(egib.reason_code) if egib.reason_code else None,
        "rows": rows,
        "policy": egib.personal_data_policy,
        "note": egib.interpretation_note,
        "warnings": list(egib.warnings),
    }


_MARKET_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "dane odczytane",
    "no_match": "brak transakcji w zakresie zapytania",
    "no_coverage": "brak pokrycia rejestru",
    "unavailable": "usługa niedostępna",
    "unknown": "nie ustalono",
}
_MARKET_EXCLUSIONS: Final[dict[str, str]] = {
    "MARKET_PARTIAL_SHARE": "udział ułamkowy",
    "MARKET_NO_DENOMINATOR_AREA": "brak powierzchni właściwej dla rodzaju",
    "MARKET_NO_PROPERTY_PRICE": "brak ceny nieruchomości",
    "MARKET_RIGHT_NOT_OWNERSHIP": "prawo inne niż własność",
    "MARKET_UNIT_WITH_APPURTENANT_PREMISES": "lokal z pomieszczeniami przynależnymi",
    "MARKET_NOT_FREE_MARKET": "poza wolnym rynkiem",
}


def _price(value: float | None) -> str:
    return NOT_SPECIFIED if value is None else f"{round(value):,}".replace(",", " ") + " PLN/m²"


def _market_context(market: MarketResult | None) -> dict[str, Any] | None:
    """Tabela 1.6: kontekst rynku (RCN) — obserwacje z jawnego zakresu, nie wycena; próba <5 ukrywa statystyki."""
    if market is None:
        return None
    rows = []
    for group in market.groups:
        stats = group.statistics
        rows.append(
            {
                "kind": group.label,
                "denominator": group.denominator,
                "transactions": f"{group.transaction_count} (wolny rynek: {group.free_market_count})",
                "sample": f"{group.priced_count} (min. {group.min_sample_size})",
                "period": (
                    NOT_SPECIFIED
                    if group.period_start is None
                    else f"{group.period_start} – {group.period_end}"
                ),
                "median": _price(stats.median) if stats else None,
                "median_area": f"{round(group.median_area_sqm):,} m²".replace(",", " ") if group.median_area_sqm else None,
                "quartiles": f"{_price(stats.q1)} – {_price(stats.q3)}" if stats else None,
                "range": f"{_price(stats.minimum)} – {_price(stats.maximum)}" if stats else None,
                "hidden": (
                    reason_label_pl(group.hidden_reason) if stats is None and group.hidden_reason else None
                ),
                "excluded": [
                    f"{count} × {_MARKET_EXCLUSIONS.get(code, code)}" for code, count in group.excluded.items()
                ],
                "non_market": [f"{count} × {code}" for code, count in group.non_market.items()],
            }
        )
    query = market.query
    return {
        "status": _MARKET_STATUS_LABELS.get(market.status, market.status),
        "reason": reason_label_pl(market.reason_code) if market.reason_code else None,
        "query": (
            f"promień {query.radius_m:g} m od granicy działki; okno {query.window_months} mies. "
            f"({query.window_start} – {query.window_end}, wg daty dokumentu); ceny {query.price_basis} w {query.currency}, "
            f"jednostka {query.price_unit}, wszystkie powierzchnie w m²; kwantyle: {query.quantile_method}"
            if query
            else None
        ),
        "rows": rows,
        "dedup": (
            f"Z rejestru zwrócono {market.raw_rows} wierszy; złączono {market.duplicates_collapsed} powtórzeń tej samej "
            f"nieruchomości i odrzucono {market.old_versions_dropped} starszych wersji transakcji; transakcje na tej "
            f"działce ({market.same_parcel_transactions}) nie wchodzą do statystyk."
            if market.status == "available"
            else None
        ),
        "source": (
            f"{labels_label('source', market.source.source_name)}"
            + (f", pobrano {market.source.fetched_at.date().isoformat()}" if market.source.fetched_at else "")
            if market.source
            else None
        ),
        "policy": market.personal_data_policy,
        "note": market.interpretation_note,
        "warnings": list(market.warnings),
    }


def _market_finding(market: MarketResult | None) -> tuple[str, str | None]:
    if market is None:
        return "Kontekst rynku (RCN): zapis sprzed tej sekcji — nie ustalono", None
    return f"Kontekst rynku (RCN): {_MARKET_STATUS_LABELS.get(market.status, market.status)}", None


_ADDITIONAL_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "dane odczytane lub obliczone",
    "no_match": "brak przecięcia",
    "no_coverage": "brak pokrycia",
    "unavailable": "usługa niedostępna",
    "unknown": "nie ustalono",
    "research": "research — poza wnioskami",
}


def _hours(value: float) -> str:
    whole = int(value)
    return f"{whole} h {round((value - whole) * 60):02d} min"


def _additional_summary(item: Any) -> list[str]:
    lines: list[str] = []
    for hit in item.hydrogeology:
        depth = (
            f"; głębokość {hit.depth_from_m:g}–{hit.depth_to_m:g} m"
            if hit.depth_from_m is not None and hit.depth_to_m is not None
            else ""
        )
        year = f", rok {hit.documentation_year}" if hit.documentation_year else ""
        lines.append(
            f"{hit.layer_label} nr {hit.number or NOT_SPECIFIED} „{hit.name or NOT_SPECIFIED}” ({hit.rank or NOT_SPECIFIED}, "
            f"{hit.documentation_state or NOT_SPECIFIED}{year}): {_area(hit.overlap_sqm)} = {hit.overlap_share_pct:.1f}% działki{depth}"
        )
    if item.forest is not None:
        forest = item.forest
        share = (
            f"{_area(forest.forest_on_parcel_sqm)} ({forest.forest_on_parcel_share_pct:.1f}% działki)"
            if forest.forest_on_parcel_sqm is not None and forest.forest_on_parcel_share_pct is not None
            else NOT_SPECIFIED
        )
        distance = (
            f"{forest.nearest_forest_distance_m:.0f} m" if forest.nearest_forest_distance_m is not None else NOT_SPECIFIED
        )
        lines.append(f"las na działce: {share}; najbliższy las: {distance}")
    if item.sunlight is not None:
        for day in item.sunlight.days:
            ratio = f"{day.tilt_ratio:.2f}".replace(".", ",") if day.tilt_ratio is not None else NOT_SPECIFIED
            lines.append(
                f"{day.label} ({day.date.day:02d}.{day.date.month:02d}): dzień {_hours(day.day_length_h)}, Słońce w południe "
                f"{day.solar_noon_altitude_deg:.1f}°, współczynnik nachylenia {ratio}"
            )
    return lines


def _additional_context(result: AdditionalConstraintsResult | None) -> dict[str, Any] | None:
    """Tabela 1.9: macierz ośmiu klas; klasy research są jawnie wyłączone z wniosków."""
    if result is None:
        return None
    rows = []
    for item in result.categories:
        rows.append(
            {
                "label": item.label,
                "status": _ADDITIONAL_STATUS_LABELS.get(item.status, item.status),
                "reason": reason_label_pl(item.reason_code) if item.reason_code else None,
                "source": item.source_description,
                "unit": item.unit,
                "scale": item.scale_time,
                "contract": item.contract,
                "license": item.license,
                "summary": _additional_summary(item),
                "limits": item.limitations,
                "assumptions": list(item.sunlight.assumptions) if item.sunlight is not None else [],
                "warnings": list(item.warnings),
            }
        )
    return {"rows": rows, "note": result.interpretation_note, "matrix_version": result.matrix_version, "warnings": list(result.warnings)}


def _minutes(seconds: float | None) -> str:
    return NOT_SPECIFIED if seconds is None else f"{seconds / 60:.1f} min".replace(".", ",")


def _accessibility_context(result: AccessibilityResult | None) -> dict[str, Any] | None:
    """Tabela 1.7: dostępność po sieci; czas trasy i odległość w linii prostej są osobnymi kolumnami."""
    if result is None:
        return None
    modes = []
    for mode in result.modes:
        modes.append(
            {
                "label": mode.label,
                "snap": (
                    f"węzeł {mode.snap.node_id}, {mode.snap.distance_m:.0f} m od punktu startu" if mode.snap else NOT_SPECIFIED
                ),
                "isochrones": [
                    f"{iso.minutes} min: {_area(iso.area_sqm)}, {iso.reachable_nodes} węzłów" for iso in mode.isochrones
                ],
                "routes": [
                    {
                        "name": route.name or route.category,
                        "category": route.category,
                        "straight": f"{route.straight_line_m:.0f} m",
                        "duration": _minutes(route.duration_s) if route.reachable else "brak połączenia",
                        "distance": f"{route.distance_m:.0f} m" if route.distance_m is not None else NOT_SPECIFIED,
                    }
                    for route in mode.poi_routes
                ],
                "assumptions": list(mode.assumptions),
            }
        )
    return {
        "status": _ADDITIONAL_STATUS_LABELS.get(result.status, result.status),
        "reason": reason_label_pl(result.reason_code) if result.reason_code else None,
        "versions": (
            f"silnik {result.engine_version}, sieć {result.network_version}, profil {result.profile_version}"
            + (f", punkty usług {result.poi_version}" if result.poi_version else "")
            if result.engine_version
            else None
        ),
        "modes": modes,
        "report": result.research_report,
        "note": result.interpretation_note,
        "warnings": list(result.warnings),
    }


def _permits_context(result: PermitsResult | None) -> dict[str, Any] | None:
    """Tabela 1.8: pozwolenia — urzędowy link, metoda dopasowania i ograniczenia; niedostępność nie jest brakiem pozwoleń."""
    if result is None:
        return None
    return {
        "status": _ADDITIONAL_STATUS_LABELS.get(result.status, result.status),
        "reason": reason_label_pl(result.reason_code) if result.reason_code else None,
        "url": result.official_url,
        "documents": [
            {
                "id": item.permit_id,
                "authority": item.authority,
                "kind": item.document_kind_label,
                "status": item.status_label,
                "date": item.document_date.isoformat() if item.document_date else NOT_SPECIFIED,
                "match": f"{item.match_method} ({'pewne' if item.confidence == 'high' else 'kandydat'}): {item.match_note}",
                "link": item.official_url or NOT_SPECIFIED,
            }
            for item in result.items
        ],
        "limitations": list(result.limitations),
        "report": result.research_report,
        "note": result.interpretation_note,
        "warnings": list(result.warnings),
    }


def _additional_finding(result: AdditionalConstraintsResult | None) -> tuple[str, str | None]:
    if result is None:
        return "Dodatkowe uwarunkowania: zapis sprzed tej sekcji — nie ustalono", None
    enabled = [item for item in result.categories if item.enablement == "enabled"]
    return (
        f"Dodatkowe uwarunkowania: {sum(1 for i in enabled if i.status in {'available', 'no_match'})} z {len(enabled)} "
        f"włączonych klas ustalono; {len(result.categories) - len(enabled)} klas ma status research",
        None,
    )


def _egib_finding(egib: EgibResult | None) -> tuple[str, str | None]:
    """Wiersz podsumowania (sekcja 2): stan danych ewidencyjnych; brak danych nie jest brakiem użytku."""
    if egib is None:
        return "Dane ewidencyjne (EGiB): zapis sprzed tej sekcji — nie ustalono", None
    label = _egib_status_label(egib.status, egib.reason_code)
    return f"Dane ewidencyjne (EGiB): {label}", ("source_fact" if egib.status == "available" else None)


def _boundary_context(table: BoundaryPointsTable | None) -> dict[str, Any] | None:
    """Tabela 1.3: pierwsze ``PDF_BOUNDARY_ROWS`` wierzchołków z adnotacją; resztę niosą pliki do pobrania."""
    if table is None:
        return None
    shown = table.points[:PDF_BOUNDARY_ROWS]
    return {
        "rows": [
            (
                point.number,
                point.part,
                "zewn." if point.ring == 0 else f"otwór {point.ring}",
                _format_number(point.x_2180_m, 3),
                _format_number(point.y_2180_m, 3),
                f"{point.lon:.8f}".replace(".", ","),
                f"{point.lat:.8f}".replace(".", ","),
                _format_number(point.segment_length_m, 3),
            )
            for point in shown
        ],
        "total": table.point_count,
        "ring_count": table.ring_count,
        "omitted": table.point_count - len(shown),
        "state": _GEOMETRY_STATE_LABELS.get(table.geometry_state, table.geometry_state),
        "source": f"{labels_label('source', table.source_name)}, pobrano {_format_datetime(table.fetched_at) or NOT_SPECIFIED}",
        "annotation": table.annotation,
    }


def _part_layer_text(layer: AreaPartLayer) -> str:
    if layer.status == "available":
        return "; ".join(
            f"{share.symbol or 'bez symbolu'} {_share(share.share_pct)} ({_area(share.area_sqm)})"
            for share in layer.zones
        )
    if layer.status == "no_match":
        return "żadna ustalona strefa nie obejmuje części"
    reason = _PART_LAYER_REASONS.get(layer.reason_code or "") or (
        reason_label_pl(layer.reason_code) if layer.reason_code else "brak powodu"
    )
    return f"nie ustalono — {reason}"


def _composition_context(composition: AreaComposition | None) -> dict[str, Any] | None:
    """Tabela 1.4: skład terenu z kilku działek albo wielokąta; ``None`` dla pojedynczej działki."""
    if composition is None:
        return None
    return {
        "display_name": composition.display_name,
        "kind_label": "teren z kilku działek" if composition.kind == "parcels" else "wielokąt narysowany przez użytkownika",
        "rows": [
            ("Pole sumy geometrii (na niej policzono analizę)", _area(composition.union_area_sqm)),
            ("Suma pól części", _area(composition.parts_area_sum_sqm)),
            ("Nakładanie się części", _area(composition.overlap_area_sqm)),
            ("Liczba rozłącznych płatów", str(composition.component_count)),
            ("Klucz geometrii (SHA-256 znormalizowanej sumy, EPSG:2180)", composition.geometry_sha256),
        ],
        "parts": [
            {
                "index": part.index,
                "label": part.label,
                "area": _area(part.area_sqm),
                "perimeter": _meters(part.perimeter_m, 2),
                "share": _share(part.share_of_sum_pct),
                "mpzp": _part_layer_text(part.mpzp),
                "pog": _part_layer_text(part.pog),
            }
            for part in composition.parts
        ],
        "warnings": list(composition.warnings),
        "limits": (
            f"Limity: {composition.limits.max_parcels} działek, {composition.limits.max_area_ha:.0f} ha, "
            f"{composition.limits.max_vertices} wierzchołków wielokąta."
        ),
    }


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
    return (
        f"{len(zones)} {_plural(len(zones), 'strefa', 'strefy', 'stref')}: {', '.join(parts)}.",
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
            finding += f" — najbliższy obiekt {_meters(section.nearest_distance_m, 1)} od granicy działki"
        return finding + ".", "computed"
    return "Nie ustalono — brak obiektów nie oznacza braku ograniczeń.", None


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


def _has_model_reading(response: AnalyzeResponse) -> bool:
    return any(is_model_reading(parameter) for zone in response.mpzp_zones for parameter in zone.parameters)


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


# --- 3. MPZP ---------------------------------------------------------------------


_MPZP_ASSIGNMENT_LABELS: dict[str, str] = {
    "vector_intersection": "przecięcie z wektorem wydzieleń",
    "document_candidate": "kandydat z discovery/dokumentu (bez wektora)",
    "manual_user_input": "symbol podany ręcznie z mapy rastrowej",
    "legacy": "snapshot sprzed wersjonowania stref",
}
_EXTRACTION_LABELS: dict[str, str] = {
    "pdf_text": "tekst PDF",
    "html": "HTML",
    "ocr": "OCR",
    EXTRACTION_METHOD_LLM_VERIFIED: MODEL_READING_SHORT,
}
# (pole API, etykieta, jednostka prezentacji). Wskaźnik intensywności jest
# bezwymiarowy; kondygnacje są liczbą całkowitą.
MPZP_PARAMETER_ROWS: tuple[tuple[str, str, str | None], ...] = (
    ("max_building_height_m", "Maksymalna wysokość zabudowy", "m"),
    ("max_floors", "Maksymalna liczba kondygnacji nadziemnych", "kondygn."),
    ("max_building_coverage_pct", "Maksymalny udział powierzchni zabudowy", "%"),
    ("min_biologically_active_pct", "Minimalny udział powierzchni biologicznie czynnej", "%"),
    ("max_floor_area_ratio", "Maksymalny wskaźnik intensywności zabudowy", None),
    ("min_floor_area_ratio", "Minimalny wskaźnik intensywności zabudowy", None),
)
_MPZP_TEXT_ROWS: tuple[tuple[str, str], ...] = (
    ("primary_use", "Przeznaczenie podstawowe"),
    ("supplementary_use", "Przeznaczenie uzupełniające"),
)
_UNIT_LABELS: dict[str, str] = {"percent": "%", "m": "m", "%": "%"}


_CONDITION_KIND_LABELS: dict[str, str] = {
    "building_type": "rodzaj zabudowy",
    "roof_type": "rodzaj dachu",
    "subzone": "podstrefa",
    "location": "położenie",
    "other": "inny warunek",
}


def _conditions_text(parameter: Any) -> str:
    return "; ".join(condition.label for condition in parameter.conditions)


class _EvidenceRegistry:
    """Numeruje dowody [E#] i dokumenty [D#] w kolejności pierwszego użycia."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.documents: list[dict[str, Any]] = []
        self._doc_refs: dict[str, str] = {}

    def document_ref(self, sha256: str | None, version_id: int | None) -> str | None:
        if not sha256:
            return None
        if sha256 not in self._doc_refs:
            ref = f"D{len(self._doc_refs) + 1}"
            self._doc_refs[sha256] = ref
            self.documents.append({"ref": ref, "sha256": sha256, "version_id": version_id})
        return self._doc_refs[sha256]

    def add(self, zone: MpzpZoneResult, parameter: Any, label: str) -> str:
        ref = f"E{len(self.rows) + 1}"
        value = parameter.normalized_value
        unit = _UNIT_LABELS.get(parameter.unit or "", parameter.unit)
        self.rows.append(
            {
                "ref": ref,
                "zone": zone.zone_symbol,
                "parameter": label,
                "value": (
                    f"{_format_trimmed(float(value), 3)}{_unit_suffix(unit)}"
                    if isinstance(value, (int, float))
                    else value
                    if value is not None
                    else NOT_SPECIFIED
                ),
                "raw_value": parameter.raw_value,
                "page": parameter.page_number,
                "segment": parameter.segment_id,
                "legal_unit": parameter.legal_unit_id,
                "document_ref": self.document_ref(parameter.document_sha256, parameter.document_version_id),
                "extraction": _EXTRACTION_LABELS.get(parameter.extraction_method or "", parameter.extraction_method),
                "parser_version": parameter.parser_version,
                "confidence": _format_percent(parameter.confidence * 100.0),
                "conflict": parameter.value_kind == "conflict",
                "value_kind": parameter.value_kind,
                "conditions": [
                    {
                        "kind": condition.kind,
                        "kind_label": _CONDITION_KIND_LABELS[condition.kind],
                        "label": condition.label,
                        "quote": condition.quote,
                    }
                    for condition in parameter.conditions
                ],
                "manual_review": parameter.manual_review_required,
                "text": parameter.evidence_text,
                # MP-06 (ADR-037) i MP-11: pochodzenie wartości z indeksu aktów i ślad odwołania — przypis w Tabeli 3.3.
                "index_ref": _index_ref_context(parameter.index_ref),
                "via_reference": _via_reference_context(parameter.via_reference),
                # PV3-18: provenance odczytu modelu — tylko dla wartości z modelu (``ai_candidate``); wartość
                # deterministyczna nie niesie tych pól i nie jest oznaczana jako odczyt modelu.
                "model_reading": is_model_reading(parameter),
                "model": (
                    {
                        "model_id": parameter.model_id,
                        "prompt_version": parameter.prompt_version,
                        "response_sha256": parameter.response_sha256,
                    }
                    if is_model_reading(parameter)
                    else None
                ),
            }
        )
        return ref


def _index_ref_context(ref: Any) -> dict[str, Any] | None:
    """Oznaczenie odczytu z indeksu aktów (MP-06, ADR-037) — te same etykiety co w interfejsie (``mpzpIndexRef.ts``)."""
    if ref is None:
        return None
    read_at = ref.read_at
    read_date = (read_at.astimezone(timezone.utc) if read_at.tzinfo else read_at).date()
    unverified: str | None = None
    if ref.unverified_since is not None:
        since = ref.unverified_since
        since_date = (since.astimezone(timezone.utc) if since.tzinfo else since).date()
        unverified = f"niezweryfikowana od {_format_date(since_date)}"
    elif ref.verification_label:
        unverified = ref.verification_label
    return {
        "label": mt.review_label(ref.review_status, ref.review_label),
        "status": ref.review_status,
        "needs_review": ref.review_status == "needs_review",
        "explanation": mt.REVIEW_EXPLANATIONS.get(ref.review_status, mt.REVIEW_EXPLANATIONS["auto"]),
        "read_at": _format_date(read_date),
        "version_id": ref.version_id,
        "value_id": ref.value_id,
        "document_sha256": ref.document_sha256,
        "unverified": unverified,
        "carried_from": ref.review_carried_from,
    }


def _via_reference_context(trace: Any) -> dict[str, Any] | None:
    """Wartość ustalona przez odwołanie (MP-11): znacznik „z § …” i oba cytaty ze stronami (``mpzpReference.ts``)."""
    if trace is None:
        return None
    return {
        "mark": mt.reference_mark(trace),
        "role": trace.role,
        "role_text": mt.REFERENCE_ROLE_TEXT.get(trace.role, ""),
        "hops": [
            {
                "address": hop.address,
                "from_page": mt.page_text(hop.from_page),
                "from_quote": hop.from_quote,
                "to_page": mt.page_text(hop.to_page),
                "to_quote": hop.to_quote,
            }
            for hop in trace.hops
        ],
    }


def _origin_marks(parameter_rows: list[dict[str, Any]], evidence: list[dict[str, Any]]) -> None:
    """Znaczniki pochodzenia przy wartości w Tabeli 3.2 (pełne dane są w przypisie Tabeli 3.3)."""
    by_ref = {item["ref"]: item for item in evidence}
    for row in parameter_rows:
        marks: list[dict[str, Any]] = []
        for ref in row["refs"]:
            item = by_ref.get(ref)
            if item is None or (item["index_ref"] is None and item["via_reference"] is None):
                continue
            index_ref, via = item["index_ref"], item["via_reference"]
            marks.append(
                {
                    "ref": ref,
                    "review": index_ref["label"] if index_ref else None,
                    "needs_review": bool(index_ref and index_ref["needs_review"]),
                    "unverified": index_ref["unverified"] if index_ref else None,
                    "via": via["mark"] if via else None,
                    "via_role": via["role"] if via else None,
                }
            )
        row["origin"] = marks


def _review_explanations(evidence: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Objaśnienia etykiet przeglądu użytych w evidence (stałe teksty jak w interfejsie)."""
    seen: dict[str, str] = {}
    for item in evidence:
        index_ref = item["index_ref"]
        if index_ref is not None and index_ref["status"] not in seen:
            seen[index_ref["status"]] = index_ref["status"]
    return [
        {"label": mt.REVIEW_LABELS[status], "explanation": mt.REVIEW_EXPLANATIONS[status]}
        for status in mt.REVIEW_LABELS
        if status in seen
    ]


def _mpzp_section_context(response: AnalyzeResponse) -> dict[str, Any]:
    registry = _EvidenceRegistry()
    zones = []
    parameters = []
    for index, zone in enumerate(response.mpzp_zones, start=1):
        zones.append(_mpzp_zone_row(index, zone, registry))
        parameters.extend(_mpzp_parameter_rows(zone, registry))
    _origin_marks(parameters, registry.rows)
    manual = [
        {"zone": zone.zone_symbol, **_manual_selection_context(zone.manual_selection)}
        for zone in response.mpzp_zones
        if zone.manual_selection is not None
    ]
    context = response.manual_zone_context
    return {
        "zones": zones,
        "parameters": parameters,
        "evidence": registry.rows,
        "documents": registry.documents,
        "review_explanations": _review_explanations(registry.rows),
        "manual_selections": manual,
        "waiting": (
            {
                "plan_id": context.plan_id,
                "candidates": ", ".join(context.candidate_zone_symbols) or "brak kandydatów",
                "document_status": context.document_status,
                "document_sha256": context.document.sha256 if context.document else None,
                "document_fetched_at": (
                    _format_datetime(context.document.fetched_at)
                    if context.document and context.document.fetched_at
                    else None
                ),
                "notice": context.notice,
            }
            if response.manual_zone_required and context is not None
            else None
        ),
        "discovery": _mpzp_discovery_context(response),
        "shares_sum": _shares_sum([zone.intersection_pct for zone in response.mpzp_zones]),
        # PV3-18: oznaczenie odczytu automatycznego i komunikaty o braku danych / null — stałe teksty z jednego miejsca.
        "model_reading": {
            "present": _has_model_reading(response),
            "mark": MODEL_READING_MARK,
            "short": MODEL_READING_SHORT,
            "disclaimer": MODEL_READING_DISCLAIMER,
        },
        "no_data_note": f"{NO_DATA_NOT_NO_RESTRICTION} {NULL_NOT_ZERO}",
        # MP-03 (ADR-035): wersja kontraktu stanu parametrów; ``None`` dla odpowiedzi sprzed kontraktu.
        "contract_version": next((zone.contract_version for zone in response.mpzp_zones if zone.contract_version), None),
        # AU-103: komunikat zależy od rozłącznego stanu MPZP — „brak pokrycia”, „nie znaleziono”, „nie sprawdzono”
        # i „wiele planów” nie są już jednym zdaniem.
        "empty_reason": (
            None
            if response.mpzp_zones
            else "Analiza oczekuje na ręczne podanie symbolu strefy MPZP."
            if response.manual_zone_required
            else _mpzp_empty_reason(response)
        ),
        "status": _mpzp_status_context(response),
        "acts": _mpzp_acts_context(response),
        "document_selection": _mpzp_document_selection_context(response),
    }


_PRECEDENCE_LABELS: Final[dict[str, str]] = {
    "applies": "obowiązuje na działce",
    "complementary": "obejmuje inną część działki niż pozostałe akty",
    "superseded": "wyparty przez inny akt",
    "unresolved": "kilka aktów bez rozstrzygnięcia",
    "not_in_force": "nie obowiązuje",
}
_ACT_STATUS_LABELS: Final[dict[str, str]] = {
    "binding": "obowiązujący",
    "not_binding": "utracił moc / nieobowiązujący",
    "not_yet_binding": "projekt lub jeszcze nieobowiązujący",
    "unknown": "status nieustalony",
}
_DOCUMENT_KIND_LABELS: Final[dict[str, str]] = {
    "adopting": "uchwała uchwalająca plan",
    "commencement": "uchwała o przystąpieniu (nie tekst planu)",
    "other": "dokument aktu",
}
_REJECTION_LABELS: Final[dict[str, str]] = {
    "no_overlap": "granica aktu leży poza działką",
    "boundary_touch_only": "akt tylko styka się z działką",
    "below_min_area": "przecięcie poniżej progu (szum granicy)",
    "geometry_unusable": "brak użytecznej granicy aktu",
}
_CHANNEL_AGREEMENT_LABELS: Final[dict[str, str]] = {
    "agree": "kanały wskazują te same akty",
    "mismatch": "kanały wskazują różne akty (MPZP_CHANNEL_MISMATCH)",
    "single_channel": "akt wskazał tylko jeden kanał",
    "none": "żaden kanał nie wskazał aktu",
}


def _mpzp_empty_reason(response: AnalyzeResponse) -> str:
    state = response.mpzp_status
    if state is None:
        return MPZP_STATUS_MISSING_MESSAGE
    return state.message


def _mpzp_status_context(response: AnalyzeResponse) -> dict[str, Any]:
    """Ramka „Stan ustalenia MPZP” (AU-103) — ten sam stan, kod i komunikat co w API i interfejsie."""
    state = response.mpzp_status
    if state is None:
        return {
            "present": False,
            "status": "missing",
            "label": "Brak stanu w zapisie",
            "message": MPZP_STATUS_MISSING_MESSAGE,
            "reason_code": None,
            "reason_codes": None,
            "source": None,
        }
    return {
        "present": True,
        "status": state.status,
        "label": state.label,
        "message": state.message,
        "reason_code": state.reason_code,
        "reason_codes": _reason_labels(state.reason_codes),
        "source": _source_brief(state.source),
        "agreement": _CHANNEL_AGREEMENT_LABELS.get(state.channel_agreement, state.channel_agreement),
        "agreement_code": state.channel_agreement,
        "rule_version": state.precedence_rule_version,
        "channels": [
            {
                "label": channel.label,
                "status": channel.status,
                "status_label": channel.status_label,
                "reason_codes": _reason_labels(channel.reason_codes),
                "acts_found": channel.acts_found,
                "source": _source_brief(channel.source),
            }
            for channel in state.channels
        ],
        "rejected": [
            {
                "number": item.resolution_number,
                "identifier": item.act_identifier,
                "title": item.title,
                "status": _ACT_STATUS_LABELS.get(item.legal_status, item.legal_status),
                "raw_status": item.raw_status,
                "reason": _REJECTION_LABELS.get(item.reason, item.reason),
                "distance": _meters(item.distance_m, 2) if item.distance_m is not None else NOT_SPECIFIED,
            }
            for item in state.rejected_acts
        ],
    }


def _mpzp_document_selection_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    """Tabela 3.8 — wybór dokumentu uchwały i łańcuch aktów (MP-05, ADR-036); ``None`` dla zapisu sprzed MP-05.

    Sformułowania są te same co w interfejsie (``MpzpDocumentSelectionCard``, ``mpzpChain.ts``).
    """
    state = response.mpzp_status
    selection = state.document_selection if state is not None else None
    if selection is None:
        return None
    channel = mt.channel_name(selection.document_channel)
    symbols_channel = mt.channel_name(selection.zone_symbols_channel)
    show_symbols = bool(selection.zone_symbols) or selection.outcome == "document_without_symbol"
    message = mt.OUTCOME_MESSAGES[selection.outcome]
    chain = []
    for act in selection.chain:
        amendments = mt.active_amendments(act.steps)
        details = ", ".join(mt.channel_name(source) or source for source in act.sources) or "źródło nieznane"
        if act.effective_from:
            details += f"; obowiązuje od {_format_date(act.effective_from)}"
        if act.effective_to:
            details += f"; do {_format_date(act.effective_to)}"
        if act.text_channel and act.text_document_url:
            details += f"; adres tekstu: {mt.channel_name(act.text_channel)}"
        chain.append(
            {
                "label": act.label,
                "identifier": act.act_identifier,
                "is_text_act": act.is_text_act,
                "details": details,
                "legal_status": _ACT_STATUS_LABELS.get(act.legal_status, act.legal_status),
                "precedence": _PRECEDENCE_LABELS.get(act.precedence, act.precedence),
                "precedence_code": act.precedence,
                "text_document_url": act.text_document_url,
                "amendments": len(amendments),
                "steps": [
                    {
                        "role": step.role,
                        "state": step.state,
                        "label": mt.step_role_label(step.role)
                        + (f" {step.resolution_number}" if step.resolution_number else ""),
                        "state_label": mt.step_state_label(step.role, step.state),
                        "from": _format_date(step.effective_from),
                        "name": step.name,
                        "channel": mt.channel_name(step.channel),
                        "url": step.document_url,
                    }
                    for step in act.steps
                ],
                "notes": [
                    {"code": code, "text": mt.REASON_CODE_NOTES[code]}
                    for code in act.reason_codes
                    if code in mt.REASON_CODE_NOTES
                ],
            }
        )
    return {
        "outcome": selection.outcome,
        "chain_outcome": selection.chain_outcome,
        "tone": mt.outcome_tone(selection.outcome),
        "label": mt.OUTCOME_LABELS[selection.outcome],
        "message": message,
        "backend_message": selection.message if selection.message and selection.message != message else None,
        "reason_code": selection.reason_code,
        "rule_version": selection.chain_rule_version,
        "text_act": selection.text_act or mt.NO_TEXT_ACT,
        "source": (channel or mt.DOCUMENT_URL_WITHOUT_CHANNEL) if selection.document_url else mt.NO_DOCUMENT_URL,
        "document_url": selection.document_url,
        "symbols": (
            (
                ", ".join(selection.zone_symbols) + (f" ({symbols_channel})" if symbols_channel else "")
                if selection.zone_symbols
                else mt.SYMBOLS_UNKNOWN
            )
            if show_symbols
            else None
        ),
        "as_of": _format_date(selection.as_of),
        "amended": mt.text_may_be_amended(selection),
        "amended_note": mt.AMENDED_TEXT_NOTE,
        "notes": [
            {"code": code, "text": mt.REASON_CODE_NOTES[code]}
            for code in selection.reason_codes
            if code in mt.REASON_CODE_NOTES
        ],
        "chain": chain,
    }


def _mpzp_acts_context(response: AnalyzeResponse) -> list[dict[str, Any]]:
    """Tabela 3.6 — akty MPZP z RU i KIMPZP: udział działki policzony z granicy aktu albo „nie ustalono”."""
    rows: list[dict[str, Any]] = []
    for act in response.mpzp_acts:
        shown_dates = act.legal_status in {"binding", "not_binding"}
        rows.append(
            {
                "number": act.resolution_number,
                "number_basis": act.resolution_number_basis,
                "identifier": act.act_identifier,
                "title": act.title,
                "status": _ACT_STATUS_LABELS.get(act.legal_status, act.legal_status),
                "raw_status": act.raw_status,
                "resolution_date": _format_date(act.resolution_date),
                "valid_from": _format_date(act.effective_from) if shown_dates else None,
                "valid_to": _format_date(act.effective_to),
                "area": _area(act.intersection_area_sqm) if act.intersection_area_sqm is not None else None,
                "share": _share(act.intersection_pct) if act.intersection_pct is not None else None,
                "document_url": act.document_url,
                # MP-05 (ADR-036): kanał, z którego pochodzi adres tekstu aktu (RU albo KIMPZP).
                "document_channel_text": mt.document_channel_text(act.document_url, act.document_channel),
                "document_kind": _DOCUMENT_KIND_LABELS.get(act.document_kind or "", None),
                "legend_url": act.legend_url,
                "drawing_url": act.drawing_url,
                "journal": act.journal,
                "amendments": [
                    {
                        "number": item.resolution_number,
                        "valid_from": _format_date(item.effective_from),
                        "name": item.name,
                        "url": item.document_url,
                    }
                    for item in act.amendments
                ],
                "sources": ", ".join(
                    "KIMPZP" if source == "kimpzp" else "Rejestr Urbanistyczny" for source in act.sources
                ),
                "precedence": _PRECEDENCE_LABELS.get(act.precedence, act.precedence),
                "precedence_code": act.precedence,
                "manual_review": act.manual_review_required,
                "reason_codes": _reason_labels(act.reason_codes),
            }
        )
    return rows


_DISCOVERY_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "KIMPZP wskazało akty w punktach działki",
    "no_match": "usługa gminna nie zwróciła planu w punktach działki (nie dowodzi braku planu)",
    "no_coverage": "KIMPZP nie ma usługi gminnej dla obszaru — brak danych, nie brak planu",
    "unavailable": "usługa MPZP gminy zwróciła błąd — nie ustalono, czy obowiązuje plan",
    "unknown": "nie ustalono (nierozpoznana odpowiedź albo discovery nie zostało wykonane)",
}
_ACT_LEGAL_STATUS_LABELS: Final[dict[str, str]] = {
    "binding": "obowiązujący",
    "not_binding": "nieobowiązujący",
    "unknown": "status nieustalony",
}
_INFORMATIZATION_LABELS: Final[dict[str, str | None]] = {
    "vector": "plan wektorowy",
    "raster": "plan rastrowy",
    "unknown": None,
}
_AMENDMENT_KIND_LABELS: Final[dict[str, str]] = {
    "text_change": "zmiana tekstowa",
    "change": "zmiana",
    "note": "opis zmian",
}


def _mpzp_discovery_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    """Tabela 3.5 — akty wskazane przez KIMPZP (AU-004); ``None`` dla zapisu sprzed AU-004."""
    discovery = response.mpzp_discovery
    if discovery is None:
        return None
    return {
        "status": discovery.status,
        "status_label": _DISCOVERY_STATUS_LABELS.get(discovery.status, discovery.status),
        "reason_codes": _reason_labels(discovery.reason_codes),
        "multiple_acts": discovery.multiple_acts_at_point or discovery.multiple_acts_on_parcel,
        "multiple_at_point": discovery.multiple_acts_at_point,
        "selected_act": discovery.selected_act,
        "points": f"{discovery.sampled_points} (nieudane: {discovery.failed_points})",
        "candidates": ", ".join(discovery.candidate_zone_symbols) or None,
        "source": _source_brief(discovery.source) if discovery.source else None,
        "acts": [
            {
                "number": act.resolution_number,
                "name": act.name,
                "resolution_date": _format_date(act.resolution_date),
                "valid_from": _format_date(act.valid_from),
                "repealed_on": _format_date(act.repealed_on),
                "legal_status": _ACT_LEGAL_STATUS_LABELS.get(act.legal_status, act.legal_status),
                "text_url": act.text_url,
                "legend_url": act.legend_url,
                "drawing_url": act.drawing_url,
                "bip_url": act.bip_url,
                "www_url": act.www_url,
                "journal": act.journal,
                "zone_symbols": ", ".join(act.zone_symbols) or None,
                "informatization": _INFORMATIZATION_LABELS.get(act.informatization),
                "source_format": act.source_format,
                "amendments": [
                    {
                        "kind": _AMENDMENT_KIND_LABELS.get(amendment.kind, amendment.kind),
                        "number": amendment.resolution_number,
                        "valid_from": _format_date(amendment.valid_from),
                        "adopted_on": _format_date(amendment.adopted_on),
                        "text": amendment.raw_text,
                        "name": amendment.name,
                        "url": amendment.document_url,
                        "bip_url": amendment.bip_url,
                    }
                    for amendment in act.amendments
                ],
            }
            for act in discovery.acts
        ],
    }


def _mpzp_zone_row(index: int, zone: MpzpZoneResult, registry: _EvidenceRegistry) -> dict[str, Any]:
    share_known = zone.intersection_pct is not None and zone.intersection_area_sqm is not None
    return {
        "index": index,
        "symbol": zone.zone_symbol,
        "zone_id": zone.zone_id,
        "is_dominant": zone.is_dominant,
        "touches_boundary": zone.touches_boundary,
        "manual_review": zone.manual_review_required or zone.source.manual_review_required,
        "is_manual": zone.assignment_method == "manual_user_input",
        "assignment_label": _MPZP_ASSIGNMENT_LABELS.get(zone.assignment_method, zone.assignment_method),
        "area": _area(zone.intersection_area_sqm) if share_known else None,
        "share": _share(zone.intersection_pct) if share_known else None,
        "share_kind": "computed" if zone.assignment_method == "vector_intersection" else None,
        "act": zone.act_identifier,
        "act_version": zone.act_version,
        "act_version_id": zone.act_version_id,
        "release": zone.data_release_id,
        "document_url": zone.document_url,
        "source": _source_brief(zone.source),
        "confidence": _confidence_context(zone.source),
    }


def _mpzp_parameter_rows(zone: MpzpZoneResult, registry: _EvidenceRegistry) -> list[dict[str, Any]]:
    kind = "manual" if zone.assignment_method == "manual_user_input" else "source_fact"
    by_field: dict[str, list[Any]] = {}
    unmapped: list[Any] = []
    for parameter in zone.parameters:
        field = PARSER_TO_API_PARAMETER_MAP.get(parameter.name, parameter.name)
        if field in {name for name, _, _ in MPZP_PARAMETER_ROWS} | {name for name, _ in _MPZP_TEXT_ROWS}:
            by_field.setdefault(field, []).append(parameter)
        else:
            unmapped.append(parameter)
    rows: list[dict[str, Any]] = []
    for field, label in _MPZP_TEXT_ROWS:
        value = getattr(zone, field)
        candidates = by_field.get(field, [])
        refs = [registry.add(zone, item, label) for item in candidates]
        rows.append(
            _parameter_row(zone, label, value if value else None, None, refs, kind, "ok" if value else "null", field)
        )

    def candidate_text(item: Any, ref: str, unit: str | None, with_condition: bool = False) -> str:
        number = (
            _format_trimmed(float(item.normalized_value), 3)
            if isinstance(item.normalized_value, (int, float))
            else item.normalized_value
        )
        suffix = f" — {_conditions_text(item)}" if with_condition and item.conditions else ""
        return f"{number}{_unit_suffix(unit)}{suffix} [{ref}]"

    def with_model_reading(row: dict[str, Any], model_pairs: list[tuple[Any, str]], unit: str | None) -> dict[str, Any]:
        """Odczyt modelu (PV3-18) jest osobną linią wiersza z oznaczeniem; nie miesza się z wartością deterministyczną."""
        text = "; ".join(
            candidate_text(item, ref, unit, True) for item, ref in model_pairs if item.normalized_value is not None
        )
        if text:
            row["model_candidates"] = text
            if row["status"] == "null":
                # Brak wartości deterministycznej, jest tylko kandydat modelu: wiersz ma własny rodzaj.
                row.update(status="ai_candidate", kind="model_reading", kind_label=FINDING_KIND_LABELS["model_reading"])
        return row

    for field, label, unit in MPZP_PARAMETER_ROWS:
        value = getattr(zone, field)
        candidates = by_field.get(field, [])
        refs = [registry.add(zone, item, label) for item in candidates]
        all_pairs = list(zip(candidates, refs, strict=True))
        # Wartości z modelu językowego (``ai_candidate``) nigdy nie wchodzą do wartości deterministycznej, do
        # warunkowych ani do sprzecznych — mają własną, oznaczoną linię wiersza.
        model_pairs = [(item, ref) for item, ref in all_pairs if is_model_reading(item)]
        pairs = [(item, ref) for item, ref in all_pairs if not is_model_reading(item)]
        conflicting = [(item, ref) for item, ref in pairs if item.value_kind == "conflict"]
        conditional = [(item, ref) for item, ref in pairs if item.value_kind == "conditional"]

        base_text = (
            (str(int(value)) if field == "max_floors" else _format_trimmed(float(value), 3))
            if value is not None
            else None
        )
        conditional_text = "; ".join(
            candidate_text(item, ref, unit, True) for item, ref in conditional if item.normalized_value is not None
        )
        if conflicting:
            options = "; ".join(
                candidate_text(item, ref, unit, True) for item, ref in conflicting if item.normalized_value is not None
            )
            text = f"wymaga weryfikacji — kandydaci: {options}"
            if conditional_text:
                text += f"; warunkowo: {conditional_text}"
            row = _parameter_row(zone, label, text, None, refs, kind, "conflict")
        elif conditional_text:
            head = (
                f"{base_text}{_unit_suffix(unit)}" if base_text is not None else "brak jednej wartości dla całej strefy"
            )
            row = _parameter_row(zone, label, f"{head}; warunkowo: {conditional_text}", None, refs, kind, "conditional")
        else:
            row = _parameter_row(
                zone, label, base_text, unit, refs, kind, "ok" if value is not None else "null", field
            )
        rows.append(with_model_reading(row, model_pairs, unit))
    for parameter in unmapped:
        label = (
            f"Ustalenie opisowe uchwały: {PROVISION_LABELS[parameter.name]}"
            if parameter.name in PROVISION_LABELS
            else f"Inny zapis uchwały: {labels_label('parameter', parameter.name)}"
        )
        ref = registry.add(zone, parameter, label)
        value = parameter.normalized_value
        if is_model_reading(parameter):
            unit = _UNIT_LABELS.get(parameter.unit or "", parameter.unit)
            if value is None:
                rows.append(_parameter_row(zone, label, None, None, [ref], "model_reading", "null"))
                continue
            row = _parameter_row(zone, label, None, None, [ref], "model_reading", "ai_candidate")
            row["model_candidates"] = candidate_text(parameter, ref, unit, True)
            rows.append(row)
            continue
        shown = _format_trimmed(float(value), 3) if isinstance(value, (int, float)) else value
        if shown is not None and parameter.conditions:
            shown = f"{shown}{_unit_suffix(_UNIT_LABELS.get(parameter.unit or '', parameter.unit))} — {_conditions_text(parameter)}"
            rows.append(_parameter_row(zone, label, shown, None, [ref], kind, "conditional"))
            continue
        rows.append(
            _parameter_row(
                zone,
                label,
                shown,
                _UNIT_LABELS.get(parameter.unit or "", parameter.unit),
                [ref],
                kind,
                "ok" if value is not None else "null",
            )
        )
    flat = {name for name, _, _ in MPZP_PARAMETER_ROWS} | {name for name, _ in _MPZP_TEXT_ROWS}
    rows.extend(_contract_only_rows(zone, kind, flat))
    return rows


def _status_item(zone: MpzpZoneResult, field: str) -> Any | None:
    """Pozycja kontraktu stanu (ADR-035) dla pola płaskiego strefy; ``None`` bez kontraktu stanu albo gdy wartość jest."""
    for item in zone.parameter_statuses or []:
        if item.api_field == field and item.status != "stated":
            return item
    return None


def _missing_reason(zone: MpzpZoneResult, field: str) -> str | None:
    """Status i powód braku wartości pola płaskiego strefy (ADR-035); ``None`` bez kontraktu stanu."""
    item = _status_item(zone, field)
    if item is not None and item.reason:
        return f"{STATUS_LABELS[item.status]} — {item.reason}"
    return None


def _contract_context(item: Any | None) -> dict[str, Any] | None:
    """Status parametru z kontraktu (ADR-035, MP-11) z powodem i podpowiedzią — teksty jak w ``mpzpReference.ts``."""
    if item is None:
        return None
    hint = mt.reason_hint(item.reason_code, item.status, item.references_followed)
    return {
        "status": item.status,
        "label": STATUS_LABELS[item.status],
        "reason_code": item.reason_code,
        "reason": item.reason,
        "hint": hint,
        "basis_quote": item.basis_quote if item.status in {"on_drawing", "unresolved"} else None,
        "basis_page": mt.page_text(item.basis_page_number) if item.basis_quote else None,
        "on_drawing": item.status == "on_drawing",
    }


def _contract_only_rows(zone: MpzpZoneResult, kind: str, covered: set[str]) -> list[dict[str, Any]]:
    """Parametry bez pola płaskiego, których nie ustalono (np. linia zabudowy na rysunku planu) — jawny wiersz ze statusem."""
    rows: list[dict[str, Any]] = []
    for item in zone.parameter_statuses or []:
        if item.status == "stated" or (item.api_field is not None and item.api_field in covered):
            continue
        label = labels_label("parameter", item.parameter)
        row = _parameter_row(zone, label, None, None, [], kind, "null", None, status_item=item)
        row["reason"] = None
        rows.append(row)
    return rows


def _parameter_row(
    zone: MpzpZoneResult,
    label: str,
    value: str | None,
    unit: str | None,
    refs: list[str],
    kind: str,
    status: str,
    field: str | None = None,
    status_item: Any | None = None,
) -> dict[str, Any]:
    if status == "null" and status_item is None and field is not None:
        status_item = _status_item(zone, field)
    return {
        "zone": zone.zone_symbol,
        "zone_id": zone.zone_id,
        "parameter": label,
        "value": value,
        "unit": unit,
        "display": (f"{value}{_unit_suffix(unit)}" if value is not None and status == "ok" else value),
        "refs": refs,
        "kind": kind,
        "kind_label": FINDING_KIND_LABELS[kind],
        "status": status,
        # Linia odczytu modelu (PV3-18) z oznaczeniem; ``None`` dla wartości deterministycznych.
        "model_candidates": None,
        # MP-03 (ADR-035): jawny powód braku wartości z kontraktu stanu strefy; ``None``, gdy wartość jest albo strefa
        # nie niesie kontraktu (odpowiedź sprzed ADR-035).
        "reason": _missing_reason(zone, field) if status == "null" and field is not None else None,
        # MP-11: status z kontraktu (w tym ``on_drawing``) z powodem i podpowiedzią; ``None`` bez kontraktu stanu.
        "contract": _contract_context(status_item) if status == "null" else None,
        # Znaczniki pochodzenia wartości (indeks aktów, odwołanie) — uzupełniane po zbudowaniu evidence.
        "origin": [],
    }


def _manual_selection_context(selection: Any) -> dict[str, Any]:
    return {
        "entered_symbol": selection.entered_symbol,
        "plan_id": selection.plan_id,
        "candidates": ", ".join(selection.candidate_zone_symbols) or "brak kandydatów",
        "symbol_in_candidates": selection.symbol_in_candidates,
        "document_url": selection.document_url,
        "document_pinned": selection.document_pinned,
        "document_sha256": selection.document_sha256,
        "document_version_id": selection.document_version_id,
        "document_fetched_at": (
            _format_datetime(selection.document_fetched_at) if selection.document_fetched_at else None
        ),
        "selected_at": _format_datetime(selection.selected_at),
    }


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
                decision=_format_bool(pog.in_ouz),
                decision_label="Działka w OUZ (decyzja wg jawnych progów)",
                total=(pog.ouz_intersection_area_sqm, pog.ouz_intersection_pct),
                touches=pog.touches_ouz_boundary,
            ),
            _overlay_group(
                "downtown",
                "Tabela 4.5. Obszar zabudowy śródmiejskiej (OZS)",
                pog.downtown_areas,
                pog,
                decision=_format_bool(pog.in_downtown_area),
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
            if pog.coverage_status in {"available", "no_act_confirmed"}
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
            _meters(section.nearest_distance_m, 1) if section.nearest_distance_m is not None else None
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
                    else f"{_meters(item.distance_m, 1)} od granicy działki"
                    if item.status == "near" and item.distance_m is not None
                    else f"brak obiektu w promieniu {_meters(item.search_radius_m, 0)}"
                ),
                "distance": (_meters(item.distance_m, 1) if item.distance_m is not None else None),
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
        "distance": _meters(item.distance_m, 1) if item.distance_m is not None else None,
        "search_radius": (_meters(item.search_radius_m, 0) if item.search_radius_m is not None else None),
        "layer_name": item.layer_name,
        "informational_only": item.informational_only,
        "description": item.description,
        "warnings": list(item.warnings),
        "confidence": _confidence_context(item.source),
    }


# --- 6. Teren ----------------------------------------------------------------------


_TERRAIN_STATUS_LABELS: dict[str, str] = {
    "available": "zmierzono",
    "no_coverage": "brak pokrycia danymi NMT",
    "unavailable": "pomiar niedostępny",
    "unknown": "brak informacji w zapisanym wyniku",
}
_TERRAIN_STATUS_NOTES: dict[str, str] = {
    "no_coverage": (
        "Źródło potwierdziło brak danych wysokościowych dla obszaru działki. "
        "Deniwelacja jest nieznana — brak pokrycia nie oznacza płaskiego terenu."
    ),
    "unavailable": (
        "Nie udało się uzyskać danych wysokościowych. Deniwelacja jest nieznana — wynik nie oznacza płaskiego terenu."
    ),
    "unknown": (
        "Zapisany wynik pochodzi sprzed wprowadzenia sekcji rzeźby terenu i nie "
        "zawiera pomiaru NMT. Brak informacji nie oznacza płaskiego terenu."
    ),
}
_ASPECT_LABELS: dict[str, str] = {
    "N": "północna",
    "NE": "północno-wschodnia",
    "E": "wschodnia",
    "SE": "południowo-wschodnia",
    "S": "południowa",
    "SW": "południowo-zachodnia",
    "W": "zachodnia",
    "NW": "północno-zachodnia",
}
_PROFILE_WIDTH = 600.0
_PROFILE_HEIGHT = 150.0
_PROFILE_PADDING = 8.0


def _terrain_context(terrain: TerrainResult | None) -> dict[str, Any]:
    """Sekcja rzeźby terenu — cztery statusy prezentowane rozłącznie."""
    terrain = terrain or terrain_from_snapshot(None)
    note = _TERRAIN_STATUS_NOTES.get(terrain.status)
    if terrain.status == "available" and terrain.height_difference_m == 0:
        note = "Zmierzona deniwelacja wynosi 0 m — w siatce próbkowania teren w obrysie działki jest płaski."
    return {
        "status": terrain.status,
        "status_label": _TERRAIN_STATUS_LABELS[terrain.status],
        "note": note,
        "reason_code": terrain.reason_code,
        "elevation_note": terrain.elevation_note,
        "min_height": _meters(terrain.min_height_m),
        "max_height": _meters(terrain.max_height_m),
        "height_difference": _meters(terrain.height_difference_m),
        "grid_size": _meters(terrain.grid_size_m) if terrain.grid_size_m is not None else None,
        "sampled_points": terrain.sampled_points,
        "source": _terrain_source_context(terrain.source),
        "warnings": list(terrain.warnings),
        "relief": _relief_context(terrain.relief),
    }


def _relief_context(relief: TerrainReliefResult | None) -> dict[str, Any] | None:
    if relief is None:
        return None
    slope = relief.slope
    aspect = relief.aspect
    raster = relief.raster
    return {
        "status": relief.status,
        "status_label": _TERRAIN_STATUS_LABELS[relief.status],
        "reason_code": relief.reason_code,
        "algorithm_version": relief.algorithm_version,
        "slope_classes_version": relief.slope_classes_version,
        "resolution": _meters(relief.resolution_m) if relief.resolution_m is not None else None,
        "valid_share": _share(relief.valid_area_share_pct),
        "valid_pixel_count": relief.valid_pixel_count,
        "parcel_pixel_count": relief.parcel_pixel_count,
        "nodata_pixel_count": relief.nodata_pixel_count,
        "min_height": _meters(relief.min_height_m),
        "max_height": _meters(relief.max_height_m),
        "mean_height": _meters(relief.mean_height_m),
        "slope": (
            [
                ("Średni", slope.mean_deg, slope.mean_pct),
                ("Mediana", slope.median_deg, slope.median_pct),
                ("P90", slope.p90_deg, slope.p90_pct),
                ("Maksymalny", slope.max_deg, slope.max_pct),
            ]
            if slope is not None
            else []
        ),
        "classes": [
            {
                "id": item.class_id,
                "label": item.label,
                "range": (
                    f"{_format_trimmed(item.min_pct, 2)}–{_format_trimmed(item.max_pct, 2)}%"
                    if item.max_pct is not None
                    else f"≥ {_format_trimmed(item.min_pct, 2)}%"
                ),
                "pixels": item.pixel_count,
                "area": _area(item.area_sqm),
                "share": _share(item.share_pct),
            }
            for item in relief.slope_classes
        ],
        "aspect": (
            {
                "status": aspect.status,
                "direction": _ASPECT_LABELS.get(aspect.dominant_direction or "", None),
                "azimuth": _format_trimmed(aspect.mean_azimuth_deg, 1),
                "resultant": _format_trimmed(aspect.resultant_length, 2),
                "non_flat_share": _share(aspect.non_flat_share_pct),
                "flat_threshold": _format_trimmed(aspect.flat_threshold_pct, 1),
                "sectors": [
                    f"{_ASPECT_LABELS.get(key, key)} {_share(value)}"
                    for key, value in sorted(aspect.sector_shares_pct.items())
                ],
            }
            if aspect is not None
            else None
        ),
        "profile": _profile_context(relief),
        "raster": (
            {
                "coverage_id": raster.coverage_id,
                "crs": raster.crs,
                "resolution": _meters(raster.resolution_m),
                "size": f"{raster.width_px} × {raster.height_px} px",
                "bytes": f"{raster.size_bytes:,}".replace(",", " ") + " B",
                "bbox": ", ".join(_format_trimmed(value, 3) or "" for value in raster.bbox),
                "buffer": _meters(raster.buffer_m),
                "vertical_datum": raster.vertical_datum,
                "gdal_version": raster.gdal_version,
                "nodata_value": raster.nodata_value,
                "nodata_policy": raster.nodata_policy,
            }
            if raster is not None
            else None
        ),
        "source": _terrain_source_context(relief.source),
        "warnings": list(relief.warnings),
    }


def _profile_context(relief: TerrainReliefResult) -> dict[str, Any] | None:
    """Profil jako liczby do inline SVG — bez surowego HTML w kontekście."""
    profile = relief.profile
    if profile is None:
        return None
    heights = [sample.height_m for sample in profile.samples if sample.height_m is not None]
    context: dict[str, Any] = {
        "method": profile.method,
        "interpolation": profile.interpolation,
        "crs": profile.crs,
        "start": f"{_format_trimmed(profile.start[0], 3)}, {_format_trimmed(profile.start[1], 3)}",
        "end": f"{_format_trimmed(profile.end[0], 3)}, {_format_trimmed(profile.end[1], 3)}",
        "length": _meters(profile.length_m),
        "step": _meters(profile.step_m),
        "sample_count": len(profile.samples),
        "inside_count": sum(1 for sample in profile.samples if sample.inside_parcel),
        "missing_count": len(profile.samples) - len(heights),
        "width": _PROFILE_WIDTH,
        "height": _PROFILE_HEIGHT,
        "segments": [],
        "min_label": None,
        "max_label": None,
    }
    if not heights or profile.length_m <= 0:
        return context
    low, high = min(heights), max(heights)
    span = high - low or 1.0
    usable_w = _PROFILE_WIDTH - 2 * _PROFILE_PADDING
    usable_h = _PROFILE_HEIGHT - 2 * _PROFILE_PADDING
    segments: list[str] = []
    current: list[str] = []
    for sample in profile.samples:
        if sample.height_m is None:
            if len(current) > 1:
                segments.append(" ".join(current))
            current = []
            continue
        x = _PROFILE_PADDING + usable_w * sample.distance_m / profile.length_m
        y = _PROFILE_PADDING + usable_h * (1 - (sample.height_m - low) / span)
        current.append(f"{x:.1f},{y:.1f}")
    if len(current) > 1:
        segments.append(" ".join(current))
    context.update(segments=segments, min_label=_meters(low), max_label=_meters(high))
    return context


def _terrain_source_context(source: SourceMetadata | None) -> dict[str, Any] | None:
    if source is None:
        return None
    return {
        "name": labels_label("source", source.source_name),
        "version": source.source_version,
        "url": source.source_url,
        "fetched_at": _format_datetime(source.fetched_at) if source.fetched_at else None,
        "response_status": source.response_status,
        "sha256": source.artifact_sha256,
        "confidence": _confidence_context(source),
    }


# --- 7. Infrastruktura ------------------------------------------------------------


_UTILITIES_LABELS: dict[str, str] = {
    "covered": "powiat publikuje dane GESUT w KIUT",
    "not_covered": "KIUT nie potwierdził publikacji danych GESUT przez powiat",
    "unknown": "nie udało się sprawdzić pokrycia powiatu",
}


def _utilities_preview_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    preview = response.utilities_preview
    if preview is None:
        return None
    return {
        "coverage_status": preview.coverage_status,
        "coverage_label": _UTILITIES_LABELS[preview.coverage_status],
        "county_name": preview.county_name,
        "layer_available": _format_bool(preview.layer_available),
        "note": preview.note,
        "source": _source_brief(preview.source),
    }


def _infrastructure_context(item: Any) -> dict[str, Any]:
    return {
        "network_type": item.network_type,
        "buffer": _meters(item.buffer_m, 2),
        "zone_area": _area(item.zone_area_sqm),
        "affects_buildable_area": _format_bool(item.affects_buildable_area),
        "rule_source": item.rule_source,
        "rule_confidence": (
            _format_percent(item.rule_confidence * 100.0) if item.rule_confidence is not None else None
        ),
        "rule_note": item.rule_note,
        "source": _source_brief(item.source),
    }


# --- 7. Droga i zabudowa sąsiednia (BDOT10k, Task 23.2–23.3) -----------------------------------------------------


_BDOT_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "obliczono z lokalnego wydania BDOT10k",
    "no_match": "nic nie znaleziono w ograniczonym zasięgu",
    "no_coverage": "brak pełnego pokrycia zaimportowanymi danymi BDOT10k",
    "unavailable": "źródło niedostępne",
    "unknown": "zapis sprzed tej sekcji — brak informacji",
}
_ROAD_RELATION_LABELS: Final[dict[str, str]] = {
    "intersects": "oś jezdni przecina działkę",
    "touches": "oś jezdni styka się z granicą działki",
    "disjoint": "oś jezdni leży poza działką",
}
_BUILDING_RELATION_LABELS: Final[dict[str, str]] = {
    "on_parcel": "na działce",
    "straddling": "zachodzi na działkę",
    "adjacent": "przylega do działki",
    "neighbour": "sąsiedni",
}
_PDF_BUILDING_ROWS: Final[int] = 25


def _road_finding(road: RoadContextResult | None) -> tuple[str, str | None]:
    road = road or road_context_from_snapshot(None)
    if road.status == "available" and road.nearest is not None:
        nearest = road.nearest
        kind = ", ".join(item for item in (nearest.category, nearest.road_class) if item) or "droga bez opisu w źródle"
        return (
            f"Najbliższa oś jezdni BDOT10k: {_meters(nearest.distance_m, 2)} ({_ROAD_RELATION_LABELS[nearest.relation]}; "
            f"{kind}). {road.interpretation_note}",
            "computed",
        )
    if road.status == "no_match":
        return (
            f"W promieniu {_meters(road.search_radius_m)} nie znaleziono osi jezdni BDOT10k — nie dowodzi to braku drogi. "
            f"{road.interpretation_note}",
            "computed",
        )
    return f"{_BDOT_STATUS_LABELS[road.status]} — nie oznacza braku drogi. {road.interpretation_note}", None


def _buildings_finding(buildings: NeighbourBuildingsResult | None) -> tuple[str, str | None]:
    buildings = buildings or neighbour_buildings_from_snapshot(None)
    if buildings.status in {"available", "no_match"} and buildings.on_parcel is not None:
        first = buildings.buffers[0] if buildings.buffers else None
        text = f"Budynki na działce: {buildings.on_parcel.count} (pokrycie {_format_percent(buildings.on_parcel.coverage_pct)})"
        if first is not None:
            text += f"; w buforze {_meters(first.radius_m)}: {first.count}"
        if buildings.search_area_within_coverage is False:
            text += "; bufor wykracza poza zasięg danych — liczby mogą być zaniżone"
        return text + ". Kontekst istniejącej zabudowy, nie ocena możliwości zabudowy.", "computed"
    return f"{_BDOT_STATUS_LABELS[buildings.status]} — nie oznacza braku budynków.", None


def _bdot_release_context(release: Any) -> dict[str, Any] | None:
    if release is None:
        return None
    return {
        "id": release.data_release_id,
        "label": release.version_label,
        "powiat": release.teryt_powiat,
        "data_as_of": _format_date(release.data_as_of) if release.data_as_of else None,
        "imported_at": _format_datetime(release.imported_at) if release.imported_at else None,
        "sha256": release.package_sha256,
    }


def _road_context(road: RoadContextResult | None) -> dict[str, Any]:
    road = road or road_context_from_snapshot(None)
    nearest = road.nearest
    return {
        "status": road.status,
        "status_label": _BDOT_STATUS_LABELS[road.status],
        "reason_code": road.reason_code,
        "reason": reason_label_pl(road.reason_code) if road.reason_code else None,
        "note": road.interpretation_note,
        "distance_reference": road.distance_reference,
        "search_radius": _meters(road.search_radius_m) if road.search_radius_m else None,
        "max_radius": _meters(road.max_search_radius_m) if road.max_search_radius_m else None,
        "searched_radii": ", ".join(_meters(item) for item in road.searched_radii_m) or None,
        "coverage_complete": road.search_area_within_coverage,
        "nearest": (
            {
                "id": nearest.road_id,
                "distance": _meters(nearest.distance_m, 2),
                "relation": _ROAD_RELATION_LABELS[nearest.relation],
                "category": nearest.category,
                "road_class": nearest.road_class,
                "number": nearest.road_number,
                "street": nearest.street_name,
                "surface": nearest.surface_material,
                "width": _meters(nearest.surface_width_m, 1) if nearest.surface_width_m else None,
                "position": nearest.position,
                "version": nearest.feature_version,
            }
            if nearest is not None
            else None
        ),
        "intersecting": road.intersecting_road_count,
        "touching": road.touching_road_count,
        "release": _bdot_release_context(road.release),
        "source": _source_brief(road.source),
        "warnings": list(road.warnings),
    }


def _buildings_context(buildings: NeighbourBuildingsResult | None) -> dict[str, Any]:
    buildings = buildings or neighbour_buildings_from_snapshot(None)
    on_parcel = buildings.on_parcel
    rows = [
        {
            "radius": _meters(item.radius_m),
            "count": item.count,
            "straddling": item.straddling_parcel_count,
            "footprints": _area(item.footprint_area_in_ring_sqm),
            "union": _area(item.union_area_in_ring_sqm),
            "share": _format_percent(item.built_share_pct),
            "min_distance": _meters(item.min_distance_m, 2),
            "size": (
                f"{_format_number(item.footprint_min_sqm, 1)} / {_format_number(item.footprint_median_sqm, 1)} / "
                f"{_format_number(item.footprint_max_sqm, 1)} m²"
                if item.footprint_median_sqm is not None
                else NOT_SPECIFIED
            ),
        }
        for item in buildings.buffers
    ]
    return {
        "status": buildings.status,
        "status_label": _BDOT_STATUS_LABELS[buildings.status],
        "reason_code": buildings.reason_code,
        "reason": reason_label_pl(buildings.reason_code) if buildings.reason_code else None,
        "note": buildings.interpretation_note,
        "ring_definition": buildings.ring_definition,
        "coverage_complete": buildings.search_area_within_coverage,
        "parcel_area": _area(buildings.parcel_area_sqm),
        "on_parcel": (
            {
                "count": on_parcel.count,
                "area": _area(on_parcel.union_area_in_parcel_sqm),
                "coverage": _format_percent(on_parcel.coverage_pct),
            }
            if on_parcel is not None
            else None
        ),
        "buffers": rows,
        "listed": [
            {
                "id": item.building_id,
                "distance": _meters(item.distance_m, 2),
                "relation": _BUILDING_RELATION_LABELS[item.relation],
                "area": _area(item.footprint_sqm),
                "function": item.general_function or NOT_SPECIFIED,
                "detail": item.predominant_function or item.detailed_function,
                "floors": item.floors if item.floors is not None else NOT_SPECIFIED,
            }
            for item in buildings.buildings[:_PDF_BUILDING_ROWS]
        ],
        "items_total": len(buildings.buildings),
        "items_shown": min(len(buildings.buildings), _PDF_BUILDING_ROWS),
        "items_truncated": buildings.buildings_truncated,
        "listed_radius": _meters(buildings.listed_radius_m) if buildings.listed_radius_m else None,
        "candidates": buildings.candidates_considered,
        "release": _bdot_release_context(buildings.release),
        "source": _source_brief(buildings.source),
        "warnings": list(buildings.warnings),
    }


def _bdot_limitations(road: RoadContextResult | None, buildings: NeighbourBuildingsResult | None) -> list[str]:
    road = road or road_context_from_snapshot(None)
    buildings = buildings or neighbour_buildings_from_snapshot(None)
    limitations = [road.interpretation_note, buildings.interpretation_note]
    if road.status in {"no_coverage", "unavailable", "unknown"}:
        limitations.append(
            f"Droga: {_BDOT_STATUS_LABELS[road.status]} — brak danych nie oznacza braku drogi ani braku dostępu do niej."
        )
    elif road.status == "no_match":
        limitations.append(
            f"Droga: w promieniu {_meters(road.search_radius_m)} nie znaleziono osi jezdni; ograniczony zasięg "
            "wyszukiwania nie dowodzi braku drogi."
        )
    if buildings.status in {"no_coverage", "unavailable", "unknown"}:
        limitations.append(
            f"Zabudowa sąsiednia: {_BDOT_STATUS_LABELS[buildings.status]} — brak danych nie oznacza braku budynków."
        )
    for section in (road, buildings):
        if section.search_area_within_coverage is False:
            limitations.append(
                "Obszar wyszukiwania wykracza poza zasięg zaimportowanego powiatu BDOT10k — wynik dotyczy wyłącznie "
                "pokrytej części otoczenia."
            )
            break
    data_as_of = [item.release.data_as_of for item in (road, buildings) if item.release and item.release.data_as_of]
    if data_as_of:
        limitations.append(
            f"Dane BDOT10k są migawką lokalnego wydania (stan na {_format_date(min(data_as_of))}); mogą nie "
            "odzwierciedlać późniejszych zmian w terenie."
        )
    return list(dict.fromkeys(limitations))


# --- 9. Źródła i provenance --------------------------------------------------------


def _reason_labels(codes: Iterable[str]) -> str | None:
    """Czytelna lista przyczyn (etykiety ze wspólnego słownika) albo ``None`` bez przyczyn."""
    return "; ".join(reason_label_pl(code) for code in codes) or None


def _source_context(source: SourceMetadata) -> dict[str, Any]:
    return {
        "source_name": labels_label("source", source.source_name),
        "source_id": source.source_id,
        "source_version": source.source_version,
        "source_url": source.source_url,
        "data_release_id": source.data_release_id,
        "act_version": source.act_version,
        "artifact_sha256": source.artifact_sha256,
        "fetched_at": _format_datetime(source.fetched_at) if source.fetched_at else None,
        "response_status": (str(source.response_status) if source.response_status is not None else "brak danych"),
        "confidence_pct": _format_percent(source.confidence * 100.0),
        "confidence_label": describe_confidence(source.confidence, source.manual_review_required),
        "manual_review_required": source.manual_review_required,
    }


def _source_brief(source: SourceMetadata | None) -> dict[str, Any] | None:
    if source is None:
        return None
    return {
        "name": labels_label("source", source.source_name),
        "fetched_at": _format_datetime(source.fetched_at) if source.fetched_at else None,
        "response_status": source.response_status,
        "release": source.data_release_id,
        "version": source.source_version,
        "sha256": source.artifact_sha256,
        "confidence": _confidence_context(source),
    }


def _provenance_context(
    response: AnalyzeResponse,
    maps: ReportMaps | None,
    record: AnalysisRecordMeta,
    quality: SectionQualityMatrix | None = None,
) -> dict[str, Any]:
    releases = sorted(
        {
            *record.data_release_ids,
            *(source.data_release_id for source in response.sources if source.data_release_id),
        }
    )
    contracts = [
        ("Kontrakt wyniku analizy", record.result_contract_version),
        ("Układ raportu", REPORT_LAYOUT_VERSION),
        ("Wynik POG", response.pog.schema_version if response.pog else None),
        (
            "Ocena relacji MPZP–POG",
            response.pog.compatibility_assessment.schema_version
            if response.pog and response.pog.compatibility_assessment
            else None,
        ),
        (
            "Sekcje ryzyka",
            ", ".join(sorted({section.schema_version for section in response.risk_sections})) or None,
        ),
        ("Macierz jakości sekcji", quality.schema_version if quality else None),
        (
            "Kompletność analizy (reguła)",
            f"{response.completeness.schema_version} / {response.completeness.rule_version}"
            if response.completeness
            else None,
        ),
        ("Polityka jakości (wersja)", quality.policy_version if quality else None),
        ("Teren (NMT)", response.terrain.schema_version if response.terrain else None),
        ("Pokrycie terenu i lasy (BDOT10k)", response.land_cover.schema_version if response.land_cover else None),
        ("Droga i dostęp do drogi (BDOT10k)", response.road_context.schema_version if response.road_context else None),
        (
            "Zabudowa sąsiednia (BDOT10k)",
            response.neighbour_buildings.schema_version if response.neighbour_buildings else None,
        ),
        (
            "Discovery MPZP (KIMPZP)",
            response.mpzp_discovery.schema_version if response.mpzp_discovery else None,
        ),
        (
            "Stan ustalenia MPZP i reguła pierwszeństwa aktów",
            f"{response.mpzp_status.schema_version}; {response.mpzp_status.precedence_rule_version}"
            if response.mpzp_status
            else None,
        ),
        (
            "Teren — raster",
            response.terrain.relief.schema_version if response.terrain and response.terrain.relief else None,
        ),
    ]
    map_context = None
    if maps is not None:
        map_context = {
            "from_snapshot": maps.from_snapshot,
            "config_version": maps.config_version,
            "pog_theme": maps.pog_theme,
            "pog_style_version": maps.pog_style_version,
            "semantic_sha256": maps.semantic_sha256,
            "stored_semantic_sha256": maps.stored_semantic_sha256,
            "integrity_ok": maps.integrity_ok,
            "environment": maps.environment,
            "basemap": maps.basemap,
            "images": [{"title": item.title, "sha256": item.png_sha256, "status": item.status} for item in maps.maps],
        }
    return {
        "releases": releases,
        "contracts": [(label, value or NOT_SPECIFIED) for label, value in contracts],
        "cache_signature": record.cache_signature,
        "maps": map_context,
    }


def _warning_context(warning: WarningMessage) -> dict[str, Any]:
    labels = {"info": "informacja", "warning": "ostrzeżenie", "error": "błąd"}
    return {
        "code": warning.code,
        "message": warning.message,
        "severity": warning.severity,
        "severity_label": labels.get(warning.severity, warning.severity),
        "source_name": warning.source_name,
        "label": labels_label("reason", warning.code),
    }


def _confidence_context(source: SourceMetadata | None) -> dict[str, Any] | None:
    if source is None:
        return None
    return {
        "pct": _format_percent(source.confidence * 100.0),
        "label": describe_confidence(source.confidence, source.manual_review_required),
        "manual_review_required": source.manual_review_required,
    }


def _field_mapping_context(response: AnalyzeResponse) -> list[dict[str, Any]]:
    rows = []
    for item in field_presence(response):
        mapping = item["mapping"]
        present, missing = item["present"], item["missing"]
        rows.append(
            {
                "pattern": mapping.pattern,
                "section": SECTION_BY_ID[mapping.section].number,
                "element": mapping.element if not mapping.omitted else "pominięte",
                "reason": mapping.omitted_reason,
                "kind": MAPPING_KIND_LABELS[mapping.kind],
                "presence": (
                    "brak obiektu w snapshocie"
                    if present == 0 and missing == 0
                    else f"{present} wart.; null/puste: {missing}"
                ),
            }
        )
    return rows


# --- 10. Ograniczenia --------------------------------------------------------------


def _build_limitations(response: AnalyzeResponse, maps: ReportMaps | None = None) -> list[str]:
    """Ograniczenia wynikające wprost z danych snapshotu i map (bez nowych statusów)."""
    limitations: list[str] = [
        "Raport nie zawiera syntetycznej oceny (scoringu) atrakcyjności inwestycyjnej ani "
        "uśrednionych parametrów różnych stref — każda strefa jest opisana osobno.",
    ]
    if maps is None:
        limitations.append("Nie udało się wygenerować map raportu. Pozostała część raportu jest kompletna.")
    else:
        limitations.extend(maps.warnings)
        if not maps.from_snapshot:
            limitations.append(
                "Analiza sprzed zamrażania map (BK-503): mapy odtworzono z danych snapshotu "
                "analizy przy bieżącej konfiguracji renderowania "
                f"{maps.config_version} — styl mapy może różnić się od widoku z chwili analizy."
            )
    if response.parcel is None:
        limitations.append("Nie ustalono geometrii działki — analiza jest niepełna.")
    else:
        limitations.append(
            "Wierzchołki obrysu (Tabela 1.3) pochodzą z geometrii źródła i są numerowane kolejno; nie są numerowanymi "
            "punktami granicznymi z rejestru EGiB i nie zastępują pomiaru geodezyjnego."
        )
    if response.area_composition is not None:
        limitations.append(
            "Analiza dotyczy sumy geometrii terenu; rozbicie stref na części (Tabela 1.4) jest obliczeniem na "
            "przecięciach w EPSG:2180 i nie zastępuje odrębnej analizy każdej działki."
            + (
                " Wielokąt narysowany przez użytkownika nie jest działką ewidencyjną."
                if response.area_composition.kind == "polygon"
                else ""
            )
        )
    if not response.mpzp_zones:
        state = response.mpzp_status
        limitations.append(
            "Brak stref MPZP w wyniku. "
            + (
                f"Stan ustalenia MPZP: {state.label}. {state.message}"
                if state is not None
                else MPZP_STATUS_MISSING_MESSAGE
            )
        )
    if response.manual_zone_required:
        limitations.append(
            "Gmina nie udostępnia wektorowych danych MPZP. Symbol strefy wymaga "
            "ręcznego odczytania z mapy rastrowej (fallback WMS)."
        )
    if response.pog is None:
        limitations.append(
            "Snapshot nie zawiera wyniku Planu Ogólnego Gminy (POG); brak wyniku nie oznacza braku planu."
        )
    else:
        if response.pog.legal_status != "binding":
            limitations.append(f"Status prawny POG: {LEGAL_STATUS_LABELS_PL[response.pog.legal_status]}.")
        if response.pog.manual_review_required:
            limitations.append("Wynik POG wymaga ręcznej weryfikacji.")

    if response.utilities_preview is None:
        limitations.append(
            "Snapshot nie zawiera wyniku sprawdzenia pokrycia KIUT; brak danych "
            "nie może być interpretowany jako brak sieci."
        )
    elif response.utilities_preview.coverage_status == "unknown":
        limitations.append("Nie udało się sprawdzić pokrycia KIUT. Pusty podgląd nie oznacza braku sieci.")
    elif response.utilities_preview.coverage_status == "not_covered":
        limitations.append(
            "KIUT nie potwierdził publikacji GESUT przez powiat. Nie jest to potwierdzenie braku sieci na działce."
        )
    limitations.append(
        "Transport i dostęp do drogi publicznej nie są analizowane (brak potwierdzonego "
        "kontraktu źródła, BK-305); bliskość geometryczna nie potwierdza prawnego dostępu."
    )

    if any(zone.assignment_method == "document_candidate" for zone in response.mpzp_zones):
        limitations.append(
            "Strefę MPZP przypisano bez wektora wydzieleń (punktowe discovery i "
            "dokument); przypisanie ma obniżoną pewność."
        )
    if any(parameter.value_kind == "conflict" for zone in response.mpzp_zones for parameter in zone.parameters):
        limitations.append(
            "Uchwała zawiera sprzeczne wartości parametrów MPZP; żadna nie została wybrana automatycznie."
        )
    if any(parameter.value_kind == "conditional" for zone in response.mpzp_zones for parameter in zone.parameters):
        limitations.append(
            "Część parametrów MPZP ma wartości zależne od warunków (np. rodzaj dachu, rodzaj zabudowy, "
            "podstrefa); płaskie pole strefy jest puste, gdy uchwała nie podaje jednej wartości dla całej "
            "strefy. Warunki i ich cytaty są w tabeli evidence."
        )
    if _has_model_reading(response):
        limitations.append(
            f"Wartości oznaczone jako {MODEL_READING_MARK} są kandydatami, nie ustaleniami. "
            f"{MODEL_READING_DISCLAIMER} Tabela evidence podaje model, wersję instrukcji i skrót odpowiedzi modelu."
        )
    if any(
        zone.assignment_method == "manual_user_input" or zone.source.source_name.casefold() == "manual_user_input"
        for zone in response.mpzp_zones
    ):
        limitations.append(
            "Symbol strefy podano ręcznie na podstawie podglądu rastrowego (WMS), "
            "bez wektorowej granicy strefy. Każdy parametr zależny od tego symbolu "
            "wymaga weryfikacji w materiale źródłowym, a wynik nie może być pełny."
        )
    if any(zone.intersection_pct is None and not zone.touches_boundary for zone in response.mpzp_zones):
        limitations.append(
            "Udział strefy MPZP w powierzchni działki jest nieustalony (brak "
            "wektorowej granicy strefy) — raport nie przyjmuje, że strefa obejmuje "
            "całą działkę."
        )
    if response.pog is not None and response.pog.compatibility_assessment is not None:
        limitations.append(
            "Ocena relacji MPZP–POG jest analizą informacyjną według jawnej tabeli "
            "reguł; nie stwierdza prawnej możliwości zabudowy."
        )
    if any(
        zone.source.manual_review_required
        and zone.assignment_method != "manual_user_input"
        and zone.source.source_name.casefold() != "manual_user_input"
        for zone in response.mpzp_zones
    ):
        limitations.append(
            "Część parametrów MPZP pochodzi z niepewnego parsera dokumentów i wymaga ręcznej weryfikacji."
        )
    if response.infrastructure:
        limitations.append(
            "Bufory sieci uzbrojenia są przybliżeniem technicznym (reguła konfiguracyjna); "
            "wymagają uzgodnienia z gestorem sieci."
        )
    if any(item.source.manual_review_required for item in response.infrastructure):
        limitations.append("Dane o uzbrojeniu terenu wymagają ręcznej weryfikacji u gestora sieci.")
    if any(item.source.manual_review_required for item in response.risks):
        limitations.append("Dane o ryzykach wymagają ręcznej weryfikacji.")
    if response.buildable_area_sqm is not None:
        limitations.append(
            "Szacowany obszar zabudowy jest przybliżeniem technicznym (odsunięcie od granic), a nie ustaleniem prawnym."
        )

    limitations.extend(_risk_section_limitations(response))
    limitations.extend(_terrain_limitations(response.terrain))
    limitations.extend(_bdot_limitations(response.road_context, response.neighbour_buildings))
    return limitations


def _risk_section_limitations(response: AnalyzeResponse) -> list[str]:
    limitations: list[str] = []
    for section in _risk_sections(response):
        title = RISK_SECTION_TITLES[section.section]
        if section.status in {"unavailable", "error"}:
            limitations.append(
                f"{title}: sprawdzenie nie powiodło się ({reason_label_pl(section.reason_code) if section.reason_code else RISK_STATUS_LABELS.get(section.status, 'brak powodu')}) "
                "— brak obiektów nie oznacza braku ryzyka."
            )
        elif section.status == "unknown":
            limitations.append(f"{title}: zapisany wynik nie zawiera statusu sprawdzenia.")
    return limitations


def _terrain_limitations(terrain: TerrainResult | None) -> list[str]:
    terrain = terrain or terrain_from_snapshot(None)
    limitations: list[str] = []
    if terrain.status == "unknown":
        limitations.append("Zapisany wynik nie zawiera pomiaru NMT — rzeźba terenu jest nieznana.")
    elif terrain.status == "no_coverage":
        limitations.append("Brak pokrycia danymi NMT — deniwelacja nieznana; nie oznacza to płaskiego terenu.")
    elif terrain.status == "unavailable":
        limitations.append("Pomiar NMT był niedostępny — deniwelacja nieznana; nie oznacza to płaskiego terenu.")
    relief = terrain.relief
    if relief is not None and relief.status != "available":
        limitations.append(
            "Spadku, ekspozycji i profilu nie policzono "
            f"({reason_label_pl(relief.reason_code) if relief.reason_code else _TERRAIN_STATUS_LABELS[relief.status]}); "
            "brak statystyk nie oznacza płaskiego terenu."
        )
    elif relief is not None:
        limitations.append(
            "Spadek i ekspozycja pochodzą z rastra NMT metodą Horna "
            f"({relief.algorithm_version}); klasy nachylenia "
            f"({relief.slope_classes_version}) są konwencją systemu, nie normą "
            "prawną, a wynik nie zastępuje mapy do celów projektowych."
        )
    return limitations


# --- Renderowanie HTML i PDF ---------------------------------------------------------


_JINJA_ENV = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(enabled_extensions=("html",), default=True, default_for_string=True),
    trim_blocks=True,
    lstrip_blocks=True,
    undefined=StrictUndefined,
)


def _evidence_reference(value: str | None) -> str:
    """Czytelna postać odnośnika dowodu (``data_release:12;sha256:…``) — bez nazw pól bazy w treści raportu."""
    if not value:
        return ""
    parts = []
    for part in str(value).split(";"):
        key, _, rest = part.partition(":")
        if key == "data_release" and rest:
            parts.append(f"{terms_term('release')} #{rest}")
        elif key == "sha256" and rest:
            parts.append(f"SHA-256: {rest}")
        else:
            parts.append(part)
    return "; ".join(parts)


_JINJA_ENV.filters["lbl"] = lambda value, category: labels_label(category, value)
_JINJA_ENV.filters["evidence_ref"] = _evidence_reference
_JINJA_ENV.filters["plain_warning"] = plain_warning


def _render_report_html(context: dict[str, Any]) -> str:
    """Renderuje szablon ``report.html`` z automatycznym escapowaniem danych."""
    return _JINJA_ENV.get_template(REPORT_TEMPLATE_NAME).render(**context)


def _offline_url_fetcher() -> Any:
    """Fetcher WeasyPrint dopuszczający wyłącznie osadzone ``data:``.

    Raport nie może pobierać zasobów z sieci ani z dysku: mapy i wszystkie
    obrazy są osadzone w HTML. WeasyPrint ≥ 69 przyjmuje obiekt ``URLFetcher``
    z listą protokołów; starsze wersje — funkcję (obsługiwane dla zgodności).
    """
    from weasyprint import urls  # import leniwy: patrz _html_to_pdf

    fetcher_class = getattr(urls, "URLFetcher", None)
    if fetcher_class is not None:
        return fetcher_class(allowed_protocols=("data",), allow_redirects=False)

    def fetch(url: str, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover - WeasyPrint < 69
        if not url.startswith("data:"):
            raise ValueError(f"Raport PDF nie pobiera zasobów zewnętrznych: {url[:40]}")
        return urls.default_url_fetcher(url, *args, **kwargs)

    return fetch


def _html_to_pdf(html: str) -> bytes:
    """Zamienia HTML na PDF przez WeasyPrint (import leniwy — Pango/Cairo w obrazie)."""
    try:
        from weasyprint import HTML  # import leniwy
    except (ImportError, OSError) as exc:  # pragma: no cover - zależne od środowiska
        raise AnalysisReportRenderError("Biblioteka WeasyPrint lub jej zależności systemowe nie są dostępne.") from exc

    try:
        return HTML(string=html, url_fetcher=_offline_url_fetcher()).write_pdf()
    except Exception as exc:  # noqa: BLE001 - granica: nie ujawniamy detali WeasyPrint
        logger.exception("WeasyPrint nie wygenerował PDF")
        raise AnalysisReportRenderError("Nie udało się wygenerować dokumentu PDF.") from exc


# --- Formatowanie (pl-PL; null → „nie określono”, 0 renderowane liczbowo) -----------


def _format_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.strftime("%d.%m.%Y %H:%M")


def _format_iso(value: str) -> str:
    try:
        return _format_datetime(datetime.fromisoformat(value)) or value
    except ValueError:
        return value


def _format_date(value: date | None) -> str | None:
    if value is None:
        return None
    return value.strftime("%d.%m.%Y")


def _format_number(value: float | None, decimals: int = 2) -> str | None:
    """Liczba ze spacją jako separatorem tysięcy i przecinkiem dziesiętnym."""
    if value is None:
        return None
    formatted = f"{value:,.{decimals}f}"
    return formatted.replace(",", " ").replace(".", ",")


def _format_trimmed(value: float | None, max_decimals: int = 3) -> str | None:
    """Liczba bez zbędnych zer (112.3 → 112,3; 0.0 → 0), pl-PL."""
    if value is None:
        return None
    formatted = _format_number(value, decimals=max_decimals) or ""
    if "," in formatted:
        formatted = formatted.rstrip("0").rstrip(",")
    return "0" if formatted in {"-0", ""} else formatted


def _format_percent(value: float | None) -> str | None:
    if value is None:
        return None
    return f"{_format_number(value, decimals=1)}%"


def _area(value: float | None) -> str:
    """Pole z dokładnością prezentacji 0,01 m² (dane źródłowe bez zmian)."""
    return f"{_format_number(value, 2)} m²" if value is not None else NOT_SPECIFIED


def _share(value: float | None) -> str:
    """Udział z dokładnością 0,01% — bez korekty zaokrągleń do sumy 100%."""
    return f"{_format_number(value, 2)}%" if value is not None else NOT_SPECIFIED


def _meters(value: float | None, decimals: int | None = None) -> str:
    if value is None:
        return NOT_SPECIFIED
    number = _format_number(value, decimals) if decimals is not None else _format_trimmed(value)
    return f"{number} m"


def _unit_suffix(unit: str | None) -> str:
    if not unit:
        return ""
    return unit if unit == "%" else f" {unit}"


def _shares_sum(values: list[float | None]) -> dict[str, str] | None:
    """Suma udziałów wierszy i odchylenie od 100% w punktach procentowych."""
    known = [value for value in values if value is not None]
    if len(known) < 2:
        return None
    total = sum(known)
    deviation = round(total - 100.0, 2)
    sign = "" if deviation == 0 else "+" if deviation > 0 else chr(0x2212)
    return {
        "total": _share(total),
        "deviation": f"{sign}{_format_number(abs(deviation), 2)}" + chr(0xA0) + "pp",
        "complete": len(known) == len(values),
    }


def _sentence(text: str) -> str:
    """Pierwsza litera wielka, jedna kropka na końcu (bez „..”)."""
    text = text.strip().rstrip(".")
    return (text[:1].upper() + text[1:] + ".") if text else text


def _format_bool(value: bool) -> str:
    return "tak" if value else "nie"


def _plural(count: int, one: str, few: str, many: str) -> str:
    if count == 1:
        return one
    if count % 10 in {2, 3, 4} and count % 100 not in {12, 13, 14}:
        return few
    return many


def _land_cover_context(value):
    value = value or land_cover_from_snapshot(None)
    return {
        "value": value,
        "status_label": "nieustalony — brak pełnych danych"
        if value.status == "unknown"
        else _BDOT_STATUS_LABELS[value.status],
        "forest_status_label": "nieustalony — brak pełnych danych"
        if value.forest.status == "unknown"
        else _BDOT_STATUS_LABELS[value.forest.status],
        "distance": _meters(value.forest.distance_m, 2) if value.forest.distance_m is not None else NOT_SPECIFIED,
        "source": _source_brief(value.source),
        "release": _bdot_release_context(value.release),
        "zones": [
            {
                "label": label,
                "area": _area(zone.area_sqm),
                "classes": [
                    {"label": c.label, "area": _area(c.area_sqm), "share": _share(c.share_pct)} for c in zone.classes
                ],
                "sum": _share(zone.classified_share_pct),
            }
            for label, zone in (("Na działce", value.parcel), ("W pierścieniu do 200 m", value.surroundings))
            if zone is not None
        ],
        "buffers": [{"radius": b.radius_m, "area": _area(b.overlap_with_parcel_sqm)} for b in value.forest.buffers],
    }
