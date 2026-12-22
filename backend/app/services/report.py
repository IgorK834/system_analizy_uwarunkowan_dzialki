"""Generator raportu PDF v2 analizy uwarunkowań przestrzennych działki.

Raport (BK-501–503, ADR-010) jest budowany wyłącznie z zapisanego snapshotu
analizy (``build_analyze_response_from_analysis``) i zamrożonego snapshotu map
(``analyses.report_map_snapshot``). Nie uruchamia analizy, nie odpytuje usług
domenowych i nie pobiera WMS: mapy są renderowane lokalnie, a WeasyPrint
dostaje ``url_fetcher`` odrzucający każdy zasób poza ``data:``.

Struktura: dziesięć sekcji z ``reporting.domain.sections`` w stałej kolejności
oraz osobny „Załącznik techniczny” (mapowanie pól API i rejestr źródeł; #334).
Kontekst prezentacyjny sekcji mieszka w ``app.services.report_sections.*``; tu
zostaje orkiestracja: ładowanie snapshotu, renderowanie map, szablon i PDF. Każda wartość jest oznaczona jako
fakt źródłowy, wynik obliczenia, przybliżenie albo dane ręczne; ``null`` jest
pokazywany jako „nie określono” (różne od 0), a brak danych — jawnie, z
powodem. Raport nie zawiera syntetycznego scoringu ani uśredniania parametrów
różnych stref. Szablon HTML (``app/templates/report.html``) jest renderowany
przez Jinja2 z ``autoescape``.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from geoalchemy2.shape import to_shape
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from sqlalchemy.orm import Session
from app.core.timing import stage
from app.core.report_config import REPORT_DISCLAIMER, REPORT_SYSTEM_NAME, REPORT_TITLE
from app.models.analysis import Analysis
from app.modules.reporting.domain.sections import (
    FINDING_KIND_DESCRIPTIONS,
    FINDING_KIND_LABELS,
    NOT_SPECIFIED,
    REPORT_LAYOUT_VERSION,
    REPORT_SECTIONS,
)
from app.schemas.analyze import AnalyzeResponse
from app.services.persistence import build_analyze_response_from_analysis
from app.services.report_map import ReportMaps, render_report_maps
from app.services.report_map_snapshot import build_report_map_snapshot
from app.services.report_summary import build_result_summary
from app.services.section_quality import build_section_quality
from app.shared.labels import label as labels_label, plain_warning, term as terms_term
from app.services.report_sections.common import (
    AnalysisRecordMeta,
    _ANALYSIS_STATUS_LABELS,
    _format_datetime,
    _source_context,
)
from app.services.report_sections.findings import (
    _domain_assessments,
    _manual_flags,
    _quality_context,
)
from app.services.report_sections.landslides import _landslides_context
from app.services.report_sections.heritage import _heritage_context
from app.services.report_sections.geology import _geology_context
from app.services.report_sections.soils import _soils_context
from app.services.report_sections.special_zones import _special_zones_context
from app.services.report_sections.nuisances import _nuisances_context
from app.services.report_sections.infrastructure import (
    _buildings_context,
    _infrastructure_context,
    _land_cover_context,
    _power_lines_context,
    _road_context,
    _utilities_preview_context,
)
from app.services.report_sections.mpzp import (
    _mpzp_section_context,
)
from app.services.report_sections.overview import (
    _completeness_context,
    _maps_context,
)
from app.services.report_sections.parcel import (
    _accessibility_context,
    _additional_context,
    _cover_subject,
    _egib_context,
    _market_context,
    _parcel_context,
    _permits_context,
)
from app.services.report_sections.pog import (
    _compatibility_context,
    _pog_context,
)
from app.services.report_sections.provenance import (
    _build_limitations,
    _field_mapping_context,
    _provenance_context,
)
from app.services.report_sections.risks import (
    _risk_sections_context,
)
from app.services.report_sections.terrain import (
    _terrain_context,
)

# Zgodność wsteczna: testy i narzędzia importują te nazwy z ``app.services.report`` (logika mieszka w ``report_sections``).
from app.services.report_sections.common import _format_trimmed  # noqa: E402, F401
from app.services.report_sections.parcel import _egib_finding  # noqa: E402, F401
from app.services.report_sections.pog import _slivers_note  # noqa: E402, F401
from app.services.report_sections.terrain import _profile_context, _relief_charts  # noqa: E402, F401

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"
REPORT_TEMPLATE_NAME = "report.html"
ANNEX_TEMPLATE_NAME = "report_annex.html"
# 2026-01-01T00:00:00Z — stały znacznik czasu podzbiorów fontów w PDF (patrz ``_html_to_pdf``).
PDF_FONT_TIMESTAMP_EPOCH = "1767225600"


class AnalysisReportNotFoundError(Exception):
    """Analiza o podanym identyfikatorze nie istnieje w bazie."""


class AnalysisReportRenderError(Exception):
    """Nie udało się wygenerować dokumentu PDF z gotowego szablonu HTML."""


@dataclass(frozen=True)
class _LoadedAnalysis:
    response: AnalyzeResponse
    maps: ReportMaps | None
    record: AnalysisRecordMeta


def _load_analysis(analysis_id: int, db: Session) -> _LoadedAnalysis:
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
    return _LoadedAnalysis(response, maps, record)


def generate_analysis_report_pdf(analysis_id: int, db: Session, *, export_at: datetime | None = None) -> bytes:
    """Generuje raport PDF dla zapisanej analizy wyłącznie z jej snapshotu.

    Zgłasza ``AnalysisReportNotFoundError``, gdy analiza nie istnieje, oraz
    ``AnalysisReportRenderError`` przy błędzie samego renderowania PDF. Brak
    danych pojedynczej sekcji nie przerywa generowania — sekcja opisuje powód.

    ``export_at`` (domyślnie teraz) jest punktem odniesienia *dodatkowego*
    ostrzeżenia o wieku danych na dzień eksportu (BK-504) i znacznika „wygenerowano”.
    Nie wpływa na zapisaną macierz jakości ani jej ``matrix_sha256``. Przy tym samym
    ``export_at`` i tym samym środowisku PDF ma identyczne bajty (ADR-039).
    """
    loaded = _load_analysis(analysis_id, db)
    with stage("report_html"):
        html = _render_report_html(
            _build_report_context(loaded.response, loaded.maps, loaded.record, export_at=export_at)
        )
    logger.info("Wygenerowano HTML raportu dla analizy %s", analysis_id)
    with stage("report_pdf_render"):
        return _html_to_pdf(html)


def generate_analysis_annex_pdf(analysis_id: int, db: Session, *, export_at: datetime | None = None) -> bytes:
    """Załącznik techniczny (rejestr źródeł, provenance map, mapowanie pól API) jako osobny PDF z tego samego snapshotu."""
    loaded = _load_analysis(analysis_id, db)
    with stage("report_annex_html"):
        html = _render_annex_html(
            _build_annex_context(loaded.response, loaded.maps, loaded.record, export_at=export_at)
        )
    logger.info("Wygenerowano HTML załącznika technicznego dla analizy %s", analysis_id)
    with stage("report_annex_pdf_render"):
        return _html_to_pdf(html)


def _render_maps(analysis: Analysis, response: AnalyzeResponse) -> ReportMaps | None:
    """Mapy z zamrożonego snapshotu; dla starych analiz — odtworzone lokalnie.

    Awaria renderera nie blokuje raportu: sekcje pokażą powód braku mapy.
    """
    try:
        stored = analysis.report_map_snapshot
        if stored:
            return render_report_maps(stored, from_snapshot=True, basemap_png=analysis.report_basemap_png)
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
        "maps": _maps_context(maps, response),
        "result_summary": build_result_summary(response),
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
        "power_lines": _power_lines_context(response.power_lines),
        "landslides": _landslides_context(response.landslides),
        "heritage": _heritage_context(response.heritage),
        "geology": _geology_context(response.geology),
        "soils": _soils_context(response.soils),
        "special_zones": _special_zones_context(response.special_zones),
        "nuisances": _nuisances_context(response.nuisances),
        "utilities_preview": _utilities_preview_context(response),
        "infrastructure": [_infrastructure_context(item) for item in response.infrastructure],
        "quality": _quality_context(response, quality, domains, export_time),
        "sources": [_source_context(source) for source in response.sources],
        **_message_terms(),
        "limitations": _build_limitations(response, maps),
    }


def _message_terms() -> dict[str, str]:
    """Opisy poziomów komunikatów i metryki pewności (#329) ze wspólnego słownika."""
    return {
        "severity_help": terms_term("warning_severity_help"),
        "confidence_metric": terms_term("confidence_metric"),
        "confidence_help": terms_term("confidence_metric_help"),
    }


ANNEX_TITLE = "Załącznik techniczny do raportu analizy uwarunkowań przestrzennych"


def _build_annex_context(
    response: AnalyzeResponse,
    maps: ReportMaps | None = None,
    record: AnalysisRecordMeta | None = None,
    export_at: datetime | None = None,
) -> dict[str, Any]:
    """Kontekst Załącznika technicznego: rejestr źródeł, provenance (w tym podkładu map) i mapowanie pól API."""
    record = record or AnalysisRecordMeta()
    export_time = export_at or datetime.now(timezone.utc)
    quality = response.section_quality or build_section_quality(response, origin="reconstructed")
    return {
        "title": REPORT_TITLE,
        "annex_title": ANNEX_TITLE,
        "system_name": REPORT_SYSTEM_NAME,
        "layout_version": REPORT_LAYOUT_VERSION,
        "not_specified": NOT_SPECIFIED,
        "generated_at": _format_datetime(export_time),
        "analysis_id": response.analysis_id,
        "analyzed_at": _format_datetime(response.analyzed_at),
        "parcel_identifier": _cover_subject(response),
        "subject_label": "Teren" if response.area_composition is not None else "Działka",
        "sources": [_source_context(source) for source in response.sources],
        **_message_terms(),
        "provenance": _provenance_context(response, maps, record, quality),
        "field_mapping": _field_mapping_context(response),
    }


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


def _render_annex_html(context: dict[str, Any]) -> str:
    """Renderuje szablon Załącznika technicznego (``report_annex.html``)."""
    return _JINJA_ENV.get_template(ANNEX_TEMPLATE_NAME).render(**context)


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

    # Determinizm (#334): fonttools wpisuje do podzbioru fontu bieżący czas (``head.modified``), więc dwa renderingi
    # tego samego HTML miałyby różne bajty. ``SOURCE_DATE_EPOCH`` (reproducible-builds.org) przypina ten znacznik.
    os.environ.setdefault("SOURCE_DATE_EPOCH", PDF_FONT_TIMESTAMP_EPOCH)
    try:
        return HTML(string=html, url_fetcher=_offline_url_fetcher()).write_pdf()
    except Exception as exc:  # noqa: BLE001 - granica: nie ujawniamy detali WeasyPrint
        logger.exception("WeasyPrint nie wygenerował PDF")
        raise AnalysisReportRenderError("Nie udało się wygenerować dokumentu PDF.") from exc
