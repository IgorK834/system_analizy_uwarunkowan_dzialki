"""Transakcyjna persystencja wyniku analizy i audyt użytych źródeł.

Moduł zapisuje istniejący kontrakt ``AnalyzeResponse`` i pomija sekcje, które
nie zostały jeszcze podłączone do orkiestratora. Nie próbuje odgadywać statusu
POG ani MPZP przy braku danych. Dokładne ``available/unavailable/error`` można
zapisać wyłącznie dla KIUT, ISOK i GDOŚ, gdy wywołujący przekaże
``ContextResult``.

To minimalny zapis snapshotowy na obecnym schemacie. Nie zastępuje docelowego,
wersjonowanego modelu provenance opisanego w
``ANALIZA_ARCHITEKTURY_I_PLAN.md``.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace
from datetime import datetime
from hashlib import sha256
from typing import Any, Literal, cast

from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import MultiPolygon
from shapely.geometry.base import BaseGeometry
from sqlalchemy import select
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.access_control import make_analysis_token
from app.core.request_id import get_request_id
from app.core.settings import settings
from app.models.analysis import Analysis
from app.models.analysis_pending_document import AnalysisPendingDocument
from app.models.infrastructure import Infrastructure
from app.models.mpzp_parameter import MpzpParameter
from app.models.mpzp_zone import MpzpZone
from app.models.parcel import Parcel
from app.models.pog_data import PogData
from app.models.risk import Risk
from app.models.source_record import SourceRecord
from app.schemas.analyze import (
    AnalyzeResponse,
    InfrastructureResult,
    ManualZoneContext,
    ManualZoneSourceDocument,
    MpzpActGeneralProvisions,
    MpzpActResult,
    MpzpDiscoverySection,
    MpzpStatus,
    MpzpZoneResult,
    PogResult,
    RiskResult,
    UtilitiesPreviewResult,
    WarningMessage,
)
from app.schemas.source import SourceMetadata
from app.services.area_composition import area_composition_from_snapshot
from app.services.egib import egib_from_snapshot
from app.services.accessibility import accessibility_from_snapshot
from app.services.additional_constraints import additional_from_snapshot
from app.services.permits import permits_from_snapshot
from app.services.market import market_from_snapshot, market_sources
from app.services.land_cover import land_cover_from_snapshot
from app.modules.analysis.domain.bdot import BDOT10K_SOURCE_ID
from app.services.power_lines import power_lines_sources
from app.services.bdot_context import (
    neighbour_buildings_from_snapshot,
    road_context_from_snapshot,
    secondary_release_sources,
)
from app.services.power_lines import power_lines_from_snapshot
from app.services.landslides import landslides_from_snapshot
from app.services.heritage import heritage_from_snapshot
from app.services.geology import geology_from_snapshot
from app.services.soils import soils_from_snapshot
from app.services.special_zones import special_zones_from_snapshot
from app.services.nuisances import nuisances_from_snapshot
from app.services.context import ContextResult
from app.services.parcel_response import build_parcel_geometry_response
from app.services.geometry import calculate_geometry_metrics, calculate_technical_setback
from app.services.cache import RESULT_CONTRACT_VERSION, current_cache_signature
from app.services.mpzp_fetch import DocumentBlob
from app.services.risks import risk_sections_from_snapshot
from app.services.terrain import terrain_from_snapshot
from app.services.mpzp_zones import ZONE_SYMBOL_ALLOWED_PATTERN, ZONE_SYMBOL_MAX_LENGTH
from app.shared.act_identifier import bounded_act_identifier
from app.shared.area_share import area_share
from app.shared.zone_symbol import ZONE_SYMBOL_RULES_VERSION
from app.services.report_basemap_fetch import (
    REASON_DISABLED,
    REASON_FRAME,
    STORE_ANALYSIS,
    ReportBasemap,
    basemap_from_stored,
    neutral_reference,
)
from app.services.report_map_snapshot import build_report_map_snapshot, compute_report_frame
from app.services.completeness import (
    build_completeness,
    completeness_from_snapshot,
    completeness_to_snapshot,
)
from app.services.section_quality import (
    build_section_quality,
    quality_from_snapshot,
    quality_to_snapshot,
)
from app.modules.documents.composition import register_document_artifact

logger = logging.getLogger(__name__)

MANUAL_ZONE_NOTICE = (
    "Gmina nie udostępnia wektorowych granic stref MPZP. Porównaj podgląd "
    "rastrowy planu, identyfikator planu i kandydatów symboli, a następnie podaj "
    "symbol strefy. Symbol podany ręcznie nie ustala udziału strefy w "
    "powierzchni działki (pozostaje nieustalony), wynik pozostanie częściowy, a "
    "każdy parametr zależny od tego symbolu będzie wymagał weryfikacji."
)
MANUAL_ZONE_NOTICE_NO_DOCUMENT = (
    " Dokumentu uchwały nie udało się przypiąć przy wstrzymaniu analizy — "
    "parametry strefy nie zostaną odczytane automatycznie."
)


PERSISTENCE_FAILED_MESSAGE = "Nie udało się zapisać wyniku analizy. Podaj kod zgłoszenia operatorowi."
_STATEMENT_TARGET = re.compile(r"^\s*(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+\"?(\w+)\"?", re.IGNORECASE)


class PersistenceError(Exception):
    """Baza odrzuciła zapis wyniku analizy (błąd danych albo naruszone ograniczenie).

    Odpowiada za to dane lub schemat, a nie żądanie klienta ani zewnętrzne źródło, więc
    warstwa HTTP zamienia go na ``503`` z kodem ``PERSISTENCE_FAILED`` — nigdy na surowe ``500``.
    Wyjątek niesie wyłącznie bezpieczny kontekst (typ błędu sterownika, kod SQLSTATE, tabelę),
    bez wartości parametrów, które mogą zawierać geometrię działki.
    """

    def __init__(
        self,
        message: str = PERSISTENCE_FAILED_MESSAGE,
        *,
        operation: str = "save_analysis",
        error_type: str = "unknown",
        sqlstate: str | None = None,
        table: str | None = None,
    ) -> None:
        super().__init__(message)
        self.operation = operation
        self.error_type = error_type
        self.sqlstate = sqlstate
        self.table = table


def persistence_error_from(exc: DBAPIError, *, operation: str, **context: object) -> PersistenceError:
    """Loguje pełny kontekst błędu zapisu (z ``request_id``) i zwraca ``PersistenceError``.

    Do logu trafiają: operacja, typ wyjątku SQLAlchemy i sterownika (np. ``DataError`` /
    ``StringDataRightTruncation``), SQLSTATE, komunikat sterownika (np. ``value too long for
    type character varying(1000)``) i tabela z instrukcji SQL. Nie logujemy parametrów
    instrukcji ani śladu stosu z ``str(exc)`` — zawierają one wartości zapisywanych pól.
    """
    orig = exc.orig
    diagnostics = getattr(orig, "diag", None)
    sqlstate = getattr(orig, "pgcode", None)
    driver_message = getattr(diagnostics, "message_primary", None) or ""
    match = _STATEMENT_TARGET.match(exc.statement or "")
    table = match.group(1) if match else None
    error_type = type(orig).__name__ if orig is not None else type(exc).__name__
    logger.error(
        "persistence_failed request_id=%s operation=%s error=%s driver_error=%s sqlstate=%s "
        "table=%s driver_message=%r %s",
        get_request_id() or "-",
        operation,
        type(exc).__name__,
        error_type,
        sqlstate,
        table,
        driver_message,
        " ".join(f"{key}={value}" for key, value in sorted(context.items())),
    )
    return PersistenceError(operation=operation, error_type=error_type, sqlstate=sqlstate, table=table)


@dataclass(frozen=True)
class SourceRecordData:
    """Niezależny od ORM opis jednego źródła użytego w analizie."""

    source_name: str
    source_url: str | None
    fetched_at: datetime | None
    response_status: str | None
    confidence: float | None
    manual_review_required: bool
    warnings: list[str]
    checksum: str | None
    source_id: str | None = None
    source_version: str | None = None
    artifact_sha256: str | None = None
    data_release_id: int | None = None
    act_version: str | None = None
    dataset_metadata: dict | None = None


_NUMERIC_ZONE_PARAMETERS: tuple[str, ...] = (
    "max_building_height_m",
    "max_floors",
    "min_biologically_active_pct",
    "max_floor_area_ratio",
    "min_floor_area_ratio",
    "max_building_coverage_pct",
)


_PARCEL_SOURCE_NAMES = frozenset({"uldk", "user_polygon"})


def get_or_create_parcel(
    db: Session,
    parcel_identifier: str,
    geometry: BaseGeometry,
) -> Parcel:
    """Zwraca istniejącą działkę albo zapisuje nową geometrię EPSG:2180.

    Kolumna PostGIS ma typ ``MULTIPOLYGON``, dlatego pojedynczy ``Polygon``
    jest opakowywany bez zmiany współrzędnych. Funkcja wykonuje tylko
    ``flush``; granicę transakcji kontroluje wywołujący.
    """
    existing = db.execute(select(Parcel).where(Parcel.parcel_identifier == parcel_identifier)).scalar_one_or_none()
    if existing is not None:
        return existing

    multi_geometry = geometry if geometry.geom_type == "MultiPolygon" else MultiPolygon([geometry])
    parcel = Parcel(
        parcel_identifier=parcel_identifier,
        geometry=from_shape(multi_geometry, srid=2180),
        area_sqm=geometry.area,
    )
    try:
        # Savepoint: równoległy zapis tej samej nowej działki (inny worker, wyłączony single-flight,
        # przekroczony limit blokady) łamie unikalność ``parcel_identifier`` — wtedy używamy wiersza
        # zwycięzcy zamiast kończyć całą analizę błędem zapisu.
        with db.begin_nested():
            db.add(parcel)
            db.flush()
    except IntegrityError:
        concurrent = db.execute(
            select(Parcel).where(Parcel.parcel_identifier == parcel_identifier)
        ).scalar_one_or_none()
        if concurrent is None:
            raise
        return concurrent
    return parcel


def collect_source_records(
    result: AnalyzeResponse,
    context_result: ContextResult | None = None,
) -> list[SourceRecordData]:
    """Zbiera audytowalne źródła obecne w wyniku analizy.

    Bez ``context_result`` nie tworzy sztucznych wpisów KIUT/ISOK/GDOŚ — brak
    sekcji w ``AnalyzeResponse`` nie mówi, czy usługi nie wywołano, czy była
    niedostępna. Analogicznie brak POG albo MPZP nie jest automatycznie
    oznaczany jako ``unavailable``.

    Checksum pozostaje ``None``, ponieważ ``AnalyzeResponse`` nie przenosi
    bajtów ani hasha dokumentu. Wartość wolno uzupełnić dopiero w przepływie,
    który faktycznie ma dostęp do oryginalnego artefaktu.
    """
    records: list[SourceRecordData] = []

    if result.parcel is not None:
        records.append(_source_record_data(result.parcel.source, result))

    records.extend(_source_record_data(source, result) for source in result.sources)
    records.extend(_source_record_data(zone.source, result) for zone in result.mpzp_zones)

    if result.pog is not None and result.pog.source is not None:
        records.append(_source_record_data(result.pog.source, result))

    records.extend(_source_record_data(item.source, result) for item in result.infrastructure)
    if result.utilities_preview is not None:
        records.append(_source_record_data(result.utilities_preview.source, result))
    records.extend(_source_record_data(item.source, result) for item in result.risks)
    records.extend(_terrain_source_records(result))
    records.extend(_bdot_source_records(result))
    records.extend(_heritage_source_records(result))
    records.extend(_special_zones_source_records(result))
    records.extend(_nuisances_source_records(result))
    records.extend(_risk_section_source_records(result))

    if context_result is not None:
        for section in context_result.sections():
            source = section.source_metadata
            response_status = (
                section.status
                if section.status in {"unavailable", "error"}
                else str(source.response_status)
                if source is not None and source.response_status is not None
                else "available"
            )
            if source is not None:
                record = _source_record_data(source, result)
                records.append(
                    replace(
                        record,
                        response_status=response_status,
                        manual_review_required=(record.manual_review_required or section.status != "available"),
                        warnings=list(dict.fromkeys([*record.warnings, *section.warnings])),
                    )
                )
            else:
                records.append(
                    SourceRecordData(
                        source_name=section.section,
                        source_url=None,
                        fetched_at=None,
                        response_status=response_status,
                        confidence=None,
                        manual_review_required=section.status != "available",
                        warnings=list(section.warnings),
                        checksum=None,
                    )
                )

    return _deduplicate_source_records(records)


def save_analysis(
    result: AnalyzeResponse,
    parcel_identifier: str,
    parcel_geometry: BaseGeometry,
    db: Session,
    context_result: ContextResult | None = None,
    *,
    database_status: str | None = None,
    pending_uchwala_url: str | None = None,
    pending_plan_id: str | None = None,
    pending_zone_symbol_candidates: list[str] | None = None,
    pending_document: DocumentBlob | None = None,
    report_basemap: ReportBasemap | None = None,
) -> Analysis:
    """Atomowo zapisuje wszystkie wypełnione sekcje ``AnalyzeResponse``.

    Geometria musi być oryginalną geometrią działki w EPSG:2180. GeoJSON z
    odpowiedzi API jest przeznaczony dla frontendu i nie jest transformowany
    z powrotem. Każde wywołanie tworzy nowy ``Analysis`` jako element historii;
    ponownie używany jest wyłącznie rekord ``Parcel``.

    ``database_status`` rozdziela status publicznego API od stanu workflow.
    Jest używany tylko dla trybu ręcznego MPZP: API zwraca
    ``waiting_for_user_input``, podczas gdy istniejący endpoint resume wymaga
    w bazie ``waiting_for_zone_symbol``. Pola ``pending_*`` są zapisywane w tej
    samej transakcji, aby gałąź rastrowa nie wykonywała drugiego commita.
    ``pending_document`` (BK-204) przypina bajty i wersję uchwały w tej samej
    transakcji — resume parsuje wyłącznie ten artefakt.

    Jakikolwiek błąd sekcji wycofuje całą transakcję i jest propagowany do
    wywołującego, który odpowiada za mapowanie go na odpowiedź HTTP. Błędy danych i
    ograniczeń bazy (``DataError``/``IntegrityError``) są zamieniane na ``PersistenceError``
    z pełnym kontekstem w logu (``request_id``), który warstwa HTTP mapuje na 503.
    """
    try:
        parcel = get_or_create_parcel(db, parcel_identifier, parcel_geometry)
        cache_signature, data_release_ids = current_cache_signature(db, parcel_identifier)
        # ADR-026: wydania wersji aktów POG użytych w analizie (rekordy audytowe importu) trafiają do jej śladu.
        if result.pog is not None:
            data_release_ids = sorted(
                {
                    *data_release_ids,
                    *(
                        item.data_release_id
                        for item in result.pog.pinned_act_versions
                        if item.data_release_id is not None
                    ),
                }
            )
        # BK-504: macierz jakości jest wystawiana raz, z punktem odniesienia
        # ``analyzed_at``; orkiestrator dołącza ją do odpowiedzi przed zapisem,
        # a wywołania bezpośrednie dostają ją tutaj.
        section_quality = result.section_quality or build_section_quality(result)
        # AU-104: kompletność liczona z tej samej macierzy, którą zapisujemy (bez drugiej oceny).
        completeness = result.completeness or build_completeness(result, matrix=section_quality)
        analysis = Analysis(
            parcel_id=parcel.id,
            analyzed_at=result.analyzed_at,
            status=database_status or result.status,
            buildable_area_sqm=result.buildable_area_sqm,
            warnings=([warning.model_dump(mode="json") for warning in result.warnings] or None),
            utilities_preview=(
                result.utilities_preview.model_dump(mode="json") if result.utilities_preview is not None else None
            ),
            # ``None`` tylko, gdy wynik nie zawiera sekcji NMT — odczyt
            # zinterpretuje to jako ``unknown``, nigdy jako płaski teren.
            terrain=(result.terrain.model_dump(mode="json") if result.terrain is not None else None),
            risk_sections=([section.model_dump(mode="json") for section in result.risk_sections] or None),
            # ``None`` tylko, gdy wynik nie zawiera sekcji (wywołanie bezpośrednie): odczyt da ``unknown``.
            land_cover=result.land_cover.model_dump(mode="json") if result.land_cover else None,
            egib=result.egib.model_dump(mode="json") if result.egib else None,
            optional_contexts=_optional_contexts_snapshot(result),
            # AU-211: ``None`` = analiza pojedynczej działki.
            area_composition=(
                result.area_composition.model_dump(mode="json") if result.area_composition is not None else None
            ),
            road_context=(result.road_context.model_dump(mode="json") if result.road_context is not None else None),
            neighbour_buildings=(
                result.neighbour_buildings.model_dump(mode="json") if result.neighbour_buildings is not None else None
            ),
            mpzp_discovery=(
                result.mpzp_discovery.model_dump(mode="json") if result.mpzp_discovery is not None else None
            ),
            # Zapis stanu razem z aktami: ``NULL`` kolumny aktów ma znaczenie tylko bez stanu (zapis sprzed AU-101).
            mpzp_acts=(
                [act.model_dump(mode="json") for act in result.mpzp_acts] if result.mpzp_status is not None else None
            ),
            mpzp_status=(result.mpzp_status.model_dump(mode="json") if result.mpzp_status is not None else None),
            mpzp_general_provisions=(
                [group.model_dump(mode="json") for group in result.mpzp_general_provisions] or None
            ),
            pending_uchwala_url=pending_uchwala_url,
            pending_plan_id=pending_plan_id,
            pending_zone_symbol_candidates=pending_zone_symbol_candidates,
            section_quality=quality_to_snapshot(section_quality),
            completeness=completeness_to_snapshot(completeness),
            data_release_ids=data_release_ids,
            result_contract_version=RESULT_CONTRACT_VERSION,
            cache_signature=cache_signature,
        )
        db.add(analysis)
        db.flush()

        if pending_document is not None and pending_uchwala_url:
            add_pending_document(
                db,
                analysis.id,
                pending_document,
                requested_url=pending_uchwala_url,
                planning_act_identifier=bounded_act_identifier(pending_plan_id, pending_uchwala_url),
            )

        for zone in result.mpzp_zones:
            add_mpzp_zone_snapshot(db, analysis.id, zone)

        if result.pog is not None:
            pog_source = result.pog.source
            db.add(
                PogData(
                    analysis_id=analysis.id,
                    status=result.pog.legal_status,
                    legal_status=result.pog.legal_status,
                    coverage_status=result.pog.coverage_status,
                    data_availability=result.pog.data_availability,
                    status_confirmed_at=result.pog.status_confirmed_at,
                    planning_zone=result.pog.planning_zone,
                    zone_type=(result.pog.zone_type or result.pog.planning_zone),
                    # ``in_ouz`` jest decyzją domenową z jawnych progów OUZ,
                    # nie prostym testem dodatniego pola przecięcia.
                    in_ouz=result.pog.in_ouz,
                    area_ratio=result.pog.area_ratio,
                    in_downtown_area=result.pog.in_downtown_area,
                    uchwala_nr=result.pog.uchwala_nr,
                    uchwala_date=result.pog.uchwala_date,
                    manual_review_required=(
                        result.pog.manual_review_required
                        or (pog_source.manual_review_required if pog_source else False)
                    ),
                    compatibility_assessment=(
                        result.pog.compatibility_assessment.model_dump(mode="json")
                        if result.pog.compatibility_assessment is not None
                        else None
                    ),
                    raw_attributes=result.pog.raw_attributes,
                    ouz_intersection_area_sqm=(result.pog.ouz_intersection_area_sqm),
                    touches_ouz_boundary=result.pog.touches_ouz_boundary,
                    source_url=pog_source.source_url if pog_source else None,
                    fetched_at=pog_source.fetched_at if pog_source else None,
                    confidence=pog_source.confidence if pog_source else None,
                    schema_version=result.pog.schema_version,
                    result_v2=result.pog.model_dump(mode="json"),
                    legacy_partial=False,
                )
            )

        for infrastructure_item in result.infrastructure:
            db.add(
                Infrastructure(
                    analysis_id=analysis.id,
                    network_type=infrastructure_item.network_type,
                    buffer_m=infrastructure_item.buffer_m,
                    zone_area_sqm=infrastructure_item.zone_area_sqm,
                    rule_source=infrastructure_item.rule_source,
                    rule_confidence=infrastructure_item.rule_confidence,
                    rule_note=infrastructure_item.rule_note,
                    affects_buildable_area=(infrastructure_item.affects_buildable_area),
                    network_geometry_geojson=(infrastructure_item.network_geometry_geojson),
                    protection_zone_geojson=(infrastructure_item.protection_zone_geojson),
                    source_url=infrastructure_item.source.source_url,
                    fetched_at=infrastructure_item.source.fetched_at,
                    confidence=infrastructure_item.source.confidence,
                    manual_review_required=(infrastructure_item.source.manual_review_required),
                )
            )

        for risk_item in result.risks:
            db.add(
                Risk(
                    analysis_id=analysis.id,
                    risk_type=risk_item.risk_type,
                    description=risk_item.description,
                    section=risk_item.section,
                    feature_id=risk_item.feature_id,
                    severity=risk_item.severity,
                    probability_class=risk_item.probability_class,
                    return_period_years=risk_item.return_period_years,
                    protection_type=risk_item.protection_type,
                    name=risk_item.name,
                    intersection_area_sqm=risk_item.intersection_area_sqm,
                    intersection_pct=risk_item.intersection_pct,
                    touches_boundary=risk_item.touches_boundary,
                    result_snapshot=risk_item.model_dump(mode="json"),
                    geometry_geojson=risk_item.geometry_geojson,
                    source_url=risk_item.source.source_url,
                    fetched_at=risk_item.source.fetched_at,
                    confidence=risk_item.source.confidence,
                    manual_review_required=(risk_item.source.manual_review_required),
                )
            )

        # BK-503: mapy raportu są zamrażane razem z analizą — raport nie
        # sięga później po bieżący stan źródeł ani bieżącą konfigurację.
        analysis.report_map_snapshot = freeze_report_map_snapshot(result, parcel, report_basemap)
        analysis.report_basemap_png = report_basemap.png if report_basemap is not None else None

        for source_data in collect_source_records(result, context_result):
            db.add(
                SourceRecord(
                    analysis_id=analysis.id,
                    source_name=source_data.source_name,
                    source_url=source_data.source_url,
                    fetched_at=source_data.fetched_at,
                    response_status=source_data.response_status,
                    confidence=source_data.confidence,
                    manual_review_required=source_data.manual_review_required,
                    warnings=source_data.warnings or None,
                    checksum=source_data.checksum,
                    source_id=source_data.source_id,
                    source_version=source_data.source_version,
                    artifact_sha256=source_data.artifact_sha256,
                    data_release_id=source_data.data_release_id,
                    act_version=source_data.act_version,
                    dataset_metadata=source_data.dataset_metadata,
                )
            )

        db.commit()
        db.refresh(analysis)
        return analysis
    except (DataError, IntegrityError) as exc:
        # AU-001: błąd danych (np. za długa wartość) albo naruszone ograniczenie nie jest błędem
        # serwera — wycofujemy transakcję i zgłaszamy kontrolowany błąd zapisu (HTTP 503).
        db.rollback()
        raise persistence_error_from(
            exc,
            operation="save_analysis",
            parcel_identifier=parcel_identifier,
            analysis_status=database_status or result.status,
        ) from exc
    except Exception:
        db.rollback()
        raise


def freeze_report_map_snapshot(
    result: AnalyzeResponse, parcel: Parcel, basemap: ReportBasemap | None = None
) -> dict[str, Any] | None:
    """Zamrożona specyfikacja map raportu albo ``None`` przy błędzie budowy.

    Błąd zamrożenia nie może wycofać zapisu analizy: mapa jest prezentacją,
    a nie ustaleniem. Raport takiej analizy odtwarza mapy ze snapshotu danych
    i jawnie oznacza brak zamrożonej konfiguracji.

    ``basemap`` to podkład pobrany przed zapisem (#334). Gdy go nie ma, bo pobieranie jest wyłączone, snapshot
    zapisuje jawny powód (``reason_code=disabled``), żeby raport nie milczał o neutralnym tle.
    """
    if basemap is None and not settings.report_map_basemap_enabled and not settings.report_map_basemap_artifact_dir:
        basemap = ReportBasemap(neutral_reference(REASON_DISABLED))
    try:
        return build_report_map_snapshot(result, to_shape(parcel.geometry), basemap=basemap)
    except Exception:  # noqa: BLE001 - mapa jest opcjonalną prezentacją
        logger.exception("report_map_snapshot_freeze_failed parcel=%s", parcel.parcel_identifier)
        return None


def _reusable_basemap(analysis: Analysis, response: AnalyzeResponse) -> ReportBasemap | None:
    """Podkład zapisany z analizą, jeśli nadal obejmuje kadr (wznowienie nie pobiera kafli ponownie)."""
    snapshot = analysis.report_map_snapshot or {}
    reference = (snapshot.get("render_config") or {}).get("basemap")
    if not isinstance(reference, dict):
        return None
    if reference.get("mode") != "artifact" or reference.get("store") != STORE_ANALYSIS:
        # Brak podkładu (wyłączony, niedostępny, katalog artefaktów) zostaje tak, jak zapisano przy analizie.
        return ReportBasemap(reference) if reference.get("mode") in {"neutral", "unavailable"} else None
    frame = compute_report_frame(response, to_shape(analysis.parcel.geometry))
    reused = basemap_from_stored(reference, analysis.report_basemap_png, frame)
    return reused or ReportBasemap(neutral_reference(REASON_FRAME))


def refresh_report_map_snapshot(analysis: Analysis, db: Session) -> None:
    """Ponownie zamraża mapy i wystawia macierz jakości po zmianie treści analizy.

    Wznowienie MPZP zmienia treść analizy i jej ``analyzed_at``, więc poprzednia
    ocena jakości (wstrzymanej analizy) jest zastępowana oceną wznowionej —
    z nowym punktem odniesienia i tym samym mechanizmem zapisu (BK-504).
    """
    db.flush()
    db.expire(analysis)
    response = build_analyze_response_from_analysis(analysis, db)
    basemap = _reusable_basemap(analysis, response)
    analysis.report_map_snapshot = freeze_report_map_snapshot(response, analysis.parcel, basemap)
    analysis.report_basemap_png = basemap.png if basemap is not None else None
    matrix = build_section_quality(response.model_copy(update={"section_quality": None}))
    analysis.section_quality = quality_to_snapshot(matrix)
    analysis.completeness = completeness_to_snapshot(
        build_completeness(response.model_copy(update={"section_quality": matrix, "completeness": None}), matrix=matrix)
    )


def add_pending_document(
    db: Session,
    analysis_id: int,
    document: DocumentBlob,
    *,
    requested_url: str,
    planning_act_identifier: str,
) -> AnalysisPendingDocument:
    """Przypina dokument uchwały do wstrzymanej analizy (tylko ``flush``).

    Rejestruje też artefakt i wersję dokumentu w module dokumentów, aby
    evidence parametrów po wznowieniu wskazywało dokładnie tę wersję.
    """
    content_sha256 = sha256(document.content).hexdigest()
    document_version_id = register_document_artifact(
        db,
        planning_act_identifier=planning_act_identifier,
        document=document,
    )
    record = AnalysisPendingDocument(
        analysis_id=analysis_id,
        requested_url=requested_url,
        final_url=document.source_metadata.source_url,
        media_type=document.media_type,
        filename=document.filename,
        content=document.content,
        content_sha256=content_sha256,
        size_bytes=len(document.content),
        fetched_at=document.source_metadata.fetched_at,
        response_status=document.source_metadata.response_status,
        document_version_id=document_version_id,
    )
    db.add(record)
    db.flush()
    return record


def pending_document_blob(record: AnalysisPendingDocument) -> DocumentBlob:
    """Odtwarza ``DocumentBlob`` z przypiętego artefaktu (bez sieci)."""
    return DocumentBlob(
        content=record.content,
        media_type=record.media_type,
        filename=record.filename,
        source_metadata=SourceMetadata(
            source_name="MPZP_BIP",
            source_url=record.final_url or record.requested_url,
            fetched_at=record.fetched_at,
            response_status=record.response_status,
            artifact_sha256=record.content_sha256,
            confidence=0.9 if record.media_type == "application/pdf" else 0.5,
            manual_review_required=record.media_type != "application/pdf",
        ),
    )


def build_manual_zone_context(analysis: Analysis) -> ManualZoneContext:
    """Materiał pokazywany przed formularzem symbolu (BK-204)."""
    pinned = analysis.pending_document
    document_status: Literal["pinned", "unavailable", "not_provided"]
    if pinned is not None:
        document_status = "pinned"
        document = ManualZoneSourceDocument(
            requested_url=pinned.requested_url,
            media_type=pinned.media_type,
            filename=pinned.filename,
            sha256=pinned.content_sha256,
            size_bytes=pinned.size_bytes,
            fetched_at=pinned.fetched_at,
            document_version_id=pinned.document_version_id,
            preview_path=(
                f"/analyze/{analysis.id}/pending-document"
                # Link w atrybucie ``href`` (nie da się dołączyć nagłówka), więc krótki token pobrania.
                f"?access_token={make_analysis_token(analysis.id, ttl_seconds=settings.access_token_download_ttl_seconds)}"
            ),
        )
    else:
        document = None
        document_status = "unavailable" if analysis.pending_uchwala_url else "not_provided"
    return ManualZoneContext(
        plan_id=analysis.pending_plan_id,
        candidate_zone_symbols=list(analysis.pending_zone_symbol_candidates or []),
        document_status=document_status,
        document=document,
        symbol_max_length=ZONE_SYMBOL_MAX_LENGTH,
        symbol_allowed_pattern=ZONE_SYMBOL_ALLOWED_PATTERN,
        symbol_rules_version=ZONE_SYMBOL_RULES_VERSION,
        notice=MANUAL_ZONE_NOTICE + ("" if pinned is not None else MANUAL_ZONE_NOTICE_NO_DOCUMENT),
    )


def add_mpzp_zone_snapshot(
    db: Session,
    analysis_id: int,
    zone: MpzpZoneResult,
) -> MpzpZone:
    """Dodaje strefę MPZP z pełnym snapshotem i evidence bez zamykania transakcji.

    ``result_snapshot`` jest źródłem prawdy odczytu historycznego (lista
    kandydatur z evidence, geometria przecięcia, provenance wersji aktu), więc
    przełączenie wydania ani ponowne pobranie dokumentu nie zmieniają odczytu.
    """
    zone_record = MpzpZone(
        analysis_id=analysis_id,
        zone_symbol=zone.zone_symbol,
        primary_use=zone.primary_use,
        intersection_area_sqm=zone.intersection_area_sqm,
        intersection_pct=zone.intersection_pct,
        is_dominant=zone.is_dominant,
        source_url=zone.source.source_url,
        fetched_at=zone.source.fetched_at,
        confidence=zone.source.confidence,
        zone_identifier=zone.zone_id,
        act_identifier=zone.act_identifier,
        act_version=zone.act_version,
        act_version_id=zone.act_version_id,
        data_release_id=zone.data_release_id,
        touches_boundary=zone.touches_boundary,
        assignment_method=zone.assignment_method,
        result_snapshot=zone.model_dump(mode="json"),
    )
    db.add(zone_record)
    db.flush()

    if zone.parameters:
        for parameter in zone.parameters:
            db.add(
                MpzpParameter(
                    mpzp_zone_id=zone_record.id,
                    parameter_name=parameter.name,
                    # Kolumna ``ClippedString(255)`` przycina za długą wartość przy zapisie.
                    normalized_value=(
                        str(parameter.normalized_value) if parameter.normalized_value is not None else None
                    ),
                    unit=parameter.unit,
                    source_fragment=parameter.evidence_text,
                    page_number=parameter.page_number,
                    confidence=parameter.confidence,
                    manual_review_required=parameter.manual_review_required,
                    raw_value=parameter.raw_value,
                    segment_id=parameter.segment_id,
                    legal_unit_id=parameter.legal_unit_id,
                    document_sha256=parameter.document_sha256,
                    document_version_id=parameter.document_version_id,
                    parser_version=parameter.parser_version,
                    extraction_method=parameter.extraction_method,
                    conflict_group_id=parameter.conflict_group_id,
                    conditions=[condition.model_dump(mode="json") for condition in parameter.conditions] or None,
                    value_kind=parameter.value_kind,
                    review_status=parameter.review_status,
                    model_id=parameter.model_id,
                    prompt_version=parameter.prompt_version,
                    response_sha256=parameter.response_sha256,
                )
            )
        return zone_record

    for parameter_name in _NUMERIC_ZONE_PARAMETERS:
        value = getattr(zone, parameter_name)
        if value is None:
            continue
        db.add(
            MpzpParameter(
                mpzp_zone_id=zone_record.id,
                parameter_name=parameter_name,
                normalized_value=str(value),
                unit=_parameter_unit(parameter_name),
                confidence=zone.source.confidence,
                manual_review_required=zone.source.manual_review_required,
            )
        )
    return zone_record


def build_analyze_response_from_analysis(
    analysis: Analysis,
    db: Session,
) -> AnalyzeResponse:
    """Odtwarza kontrakt API z zapisanego snapshotu analizy.

    Wszystkie relacje są ładowane jawnie w bieżącej sesji, dlatego wynik cache
    nie zależy od wcześniejszego stanu lazy loading. Geometria działki pozostaje
    w PostGIS jako EPSG:2180; dopiero przy budowaniu odpowiedzi jest zamieniana
    przez ``to_shape`` i istniejący helper GeoJSON na WGS84.

    Obecny schemat snapshotowy nie przechowuje ``supplementary_use`` ani udziału
    OUZ. Pierwsza wartość wraca więc jako ``None``, a udział OUZ jest odtwarzany
    z zapisanego pola przecięcia i powierzchni działki. Docelowo te ograniczenia
    usuwa wersjonowany model provenance z ADR-004/005.
    """
    loaded = db.execute(
        select(Analysis)
        .where(Analysis.id == analysis.id)
        .options(
            selectinload(Analysis.parcel),
            selectinload(Analysis.mpzp_zones).selectinload(MpzpZone.parameters),
            selectinload(Analysis.pog_data),
            selectinload(Analysis.infrastructure_records),
            selectinload(Analysis.risk_records),
            selectinload(Analysis.source_records),
            selectinload(Analysis.pending_document),
        )
    ).scalar_one()

    parcel_geometry = to_shape(loaded.parcel.geometry)
    metrics = calculate_geometry_metrics(parcel_geometry)
    setback = calculate_technical_setback(parcel_geometry)
    sources = [_source_metadata_from_record(record) for record in loaded.source_records]
    # Geometria pochodzi z ULDK (działka, suma działek) albo od użytkownika (wielokąt, AU-211).
    parcel_source_record = next(
        (record for record in loaded.source_records if record.source_name.casefold() in _PARCEL_SOURCE_NAMES),
        None,
    )
    parcel_source = (
        _source_metadata_from_record(parcel_source_record)
        if parcel_source_record is not None
        else SourceMetadata(
            source_name="cache",
            source_url=None,
            fetched_at=loaded.analyzed_at,
            confidence=0.0,
            manual_review_required=True,
        )
    )
    area_composition = area_composition_from_snapshot(loaded.area_composition)
    area_kind = area_composition.kind if area_composition is not None else "parcel"
    parcel_response = build_parcel_geometry_response(
        loaded.parcel.parcel_identifier,
        parcel_geometry,
        parcel_source,
        metrics=metrics,
        setback=setback,
        kind=area_kind,
    )

    zones = [_mpzp_zone_response(zone, loaded.source_records) for zone in loaded.mpzp_zones]
    pog = (
        pog_result_from_record(
            loaded.pog_data[0],
            loaded.source_records,
            metrics.area_sqm,
        )
        if loaded.pog_data
        else None
    )
    infrastructure = [
        InfrastructureResult(
            network_type=item.network_type,
            buffer_m=item.buffer_m or 0.0,
            zone_area_sqm=item.zone_area_sqm or 0.0,
            rule_source=item.rule_source,
            rule_confidence=item.rule_confidence,
            rule_note=item.rule_note,
            affects_buildable_area=item.affects_buildable_area,
            network_geometry_geojson=item.network_geometry_geojson,
            protection_zone_geojson=item.protection_zone_geojson,
            source=_source_for_child(
                loaded.source_records,
                item.source_url,
                item.fetched_at,
                fallback_name="KIUT",
                confidence=item.confidence,
                manual_review_required=item.manual_review_required,
            ),
        )
        for item in loaded.infrastructure_records
    ]
    risks = [
        _risk_response(item, loaded.source_records)
        for item in sorted(loaded.risk_records, key=lambda record: record.id)
    ]
    warnings = [WarningMessage.model_validate(warning) for warning in (loaded.warnings or [])]
    waiting = loaded.status == "waiting_for_zone_symbol"

    response = AnalyzeResponse(
        analysis_id=loaded.id,
        status=loaded.status,
        analyzed_at=loaded.analyzed_at,
        parcel=parcel_response,
        mpzp_zones=zones,
        mpzp_discovery=mpzp_discovery_from_snapshot(loaded.mpzp_discovery),
        mpzp_acts=mpzp_acts_from_snapshot(loaded.mpzp_acts),
        mpzp_status=mpzp_status_from_snapshot(loaded.mpzp_status),
        mpzp_general_provisions=mpzp_general_provisions_from_snapshot(loaded.mpzp_general_provisions),
        pog=pog,
        infrastructure=infrastructure,
        utilities_preview=(
            UtilitiesPreviewResult.model_validate(loaded.utilities_preview)
            if loaded.utilities_preview is not None
            else None
        ),
        risks=risks,
        risk_sections=risk_sections_from_snapshot(loaded.risk_sections),
        terrain=terrain_from_snapshot(loaded.terrain),
        land_cover=land_cover_from_snapshot(loaded.land_cover),
        area_composition=area_composition,
        egib=egib_from_snapshot(loaded.egib),
        market=market_from_snapshot((loaded.optional_contexts or {}).get("market")),
        accessibility=accessibility_from_snapshot((loaded.optional_contexts or {}).get("accessibility")),
        permits=permits_from_snapshot((loaded.optional_contexts or {}).get("permits")),
        additional_constraints=additional_from_snapshot((loaded.optional_contexts or {}).get("additional_constraints")),
        power_lines=power_lines_from_snapshot((loaded.optional_contexts or {}).get("power_lines")),
        landslides=landslides_from_snapshot((loaded.optional_contexts or {}).get("landslides")),
        heritage=heritage_from_snapshot((loaded.optional_contexts or {}).get("heritage")),
        geology=geology_from_snapshot((loaded.optional_contexts or {}).get("geology")),
        soils=soils_from_snapshot((loaded.optional_contexts or {}).get("soils")),
        special_zones=special_zones_from_snapshot((loaded.optional_contexts or {}).get("special_zones")),
        nuisances=nuisances_from_snapshot((loaded.optional_contexts or {}).get("nuisances")),
        road_context=road_context_from_snapshot(loaded.road_context),
        neighbour_buildings=neighbour_buildings_from_snapshot(loaded.neighbour_buildings),
        buildable_area_sqm=loaded.buildable_area_sqm,
        manual_zone_required=waiting,
        manual_zone_context=build_manual_zone_context(loaded) if waiting else None,
        warnings=warnings,
        sources=sources,
    )
    # Ocena jakości pochodzi z zapisu (historyczny stan); stary zapis bez macierzy
    # jest odtwarzany z ``origin=reconstructed`` i nie jest zapisywany wstecz.
    with_quality = response.model_copy(
        update={"section_quality": quality_from_snapshot(loaded.section_quality, response, loaded.analyzed_at)}
    )
    # AU-104: zapisana kompletność albo, dla zapisu sprzed zmiany, odtworzona z macierzy (status zostaje zapisany).
    completeness = completeness_from_snapshot(loaded.completeness, with_quality)
    return with_quality.model_copy(update={"completeness": completeness, "headline": completeness.headline})


def mpzp_discovery_from_snapshot(snapshot: dict | None) -> MpzpDiscoverySection | None:
    """Sekcja discovery MPZP z zapisu; ``NULL`` (zapis sprzed AU-004) → brak sekcji."""
    if snapshot is None:
        return None
    return MpzpDiscoverySection.model_validate(snapshot)


def mpzp_acts_from_snapshot(snapshot: list | None) -> list[MpzpActResult]:
    """Akty MPZP z zapisu; ``NULL`` (zapis sprzed AU-101) → pusta lista, a nie „brak aktu” (decyduje ``mpzp_status``)."""
    return [MpzpActResult.model_validate(item) for item in snapshot or []]


def mpzp_status_from_snapshot(snapshot: dict | None) -> MpzpStatus | None:
    """Stan MPZP z zapisu; ``NULL`` (zapis sprzed AU-103) → brak stanu."""
    if snapshot is None:
        return None
    return MpzpStatus.model_validate(snapshot)


def mpzp_general_provisions_from_snapshot(snapshot: list | None) -> list[MpzpActGeneralProvisions]:
    """Przepisy ogólne z zapisu; ``NULL`` (zapis starszy, tryb legacy albo brak) → pusta lista."""
    return [MpzpActGeneralProvisions.model_validate(item) for item in snapshot or []]


def _source_record_data(
    source: SourceMetadata,
    result: AnalyzeResponse,
) -> SourceRecordData:
    response_status = str(source.response_status) if source.response_status is not None else "available"
    source_warnings = [
        warning.message
        for warning in result.warnings
        if warning.source_name is not None and warning.source_name.casefold() == source.source_name.casefold()
    ]
    return SourceRecordData(
        source_name=source.source_name,
        source_url=source.source_url,
        fetched_at=source.fetched_at,
        response_status=response_status,
        confidence=source.confidence,
        manual_review_required=source.manual_review_required,
        warnings=source_warnings,
        checksum=source.artifact_sha256,
        source_id=source.source_id,
        source_version=source.source_version,
        artifact_sha256=source.artifact_sha256,
        data_release_id=source.data_release_id,
        act_version=source.act_version,
        dataset_metadata=source.model_dump(
            mode="json", include={"data_as_of", "data_as_of_basis", "data_as_of_reason"}
        ),
    )


def _risk_response(item: Risk, source_records: list[SourceRecord]) -> RiskResult:
    """Obiekt ryzyka z bazy: snapshot BK-303 albo pola kolumn starego zapisu.

    Stary zapis nie jest „naprawiany” parsowaniem ``description`` — nieznane
    pola pozostają ``None``.
    """
    if item.result_snapshot is not None:
        return RiskResult.model_validate(item.result_snapshot)
    is_flood = item.section == "flood" or item.risk_type in {"flood", "flood_zone"}
    return RiskResult(
        risk_type=item.risk_type,
        section=item.section,  # type: ignore[arg-type]
        feature_id=item.feature_id,
        severity=item.severity,  # type: ignore[arg-type]
        probability_class=item.probability_class,
        return_period_years=item.return_period_years,
        protection_type=item.protection_type,
        name=item.name,
        intersection_area_sqm=item.intersection_area_sqm,
        intersection_pct=item.intersection_pct,
        touches_boundary=item.touches_boundary,
        description=item.description or "Brak opisu ryzyka.",
        geometry_geojson=item.geometry_geojson,
        source=_source_for_child(
            source_records,
            item.source_url,
            item.fetched_at,
            fallback_name="ISOK" if is_flood else "GDOŚ",
            confidence=item.confidence,
            manual_review_required=item.manual_review_required,
        ),
    )


def _risk_section_source_records(result: AnalyzeResponse) -> list[SourceRecordData]:
    """Provenance sekcji ryzyka ze statusem — także przy ``features=[]``."""
    records: list[SourceRecordData] = []
    for section in result.risk_sections:
        if section.source is None:
            continue
        record = _source_record_data(section.source, result)
        if section.status != "available":
            record = replace(record, response_status=section.status)
        records.append(record)
    return records


def _terrain_source_records(result: AnalyzeResponse) -> list[SourceRecordData]:
    """Źródła sekcji NMT z jawnym statusem — także brak pokrycia i porażka.

    Bez tego nieudana próba (timeout bez kodu HTTP) zostałaby zapisana jako
    ``available``, a brak pokrycia byłby nieodróżnialny od pomiaru.
    """
    terrain = result.terrain
    if terrain is None:
        return []
    records: list[SourceRecordData] = []
    sections = [(terrain.status, terrain.source)]
    if terrain.crosscheck is not None:
        sections.append(("available", terrain.crosscheck.source))
    if terrain.relief is not None:
        sections.append((terrain.relief.status, terrain.relief.source))
    for status, source in sections:
        if source is None:
            continue
        record = _source_record_data(source, result)
        if status != "available":
            record = replace(record, response_status=status)
        records.append(record)
    return records


def _optional_contexts_snapshot(result: AnalyzeResponse) -> dict[str, Any] | None:
    """Sekcje opcjonalne P2 obecne w wyniku; ``None``, gdy żadnej nie obliczono (odczyt zwróci ``unknown``, nie „brak danych”)."""
    sections = {
        "market": result.market,
        "accessibility": result.accessibility,
        "permits": result.permits,
        "additional_constraints": result.additional_constraints,
        "power_lines": result.power_lines,
        "landslides": result.landslides,
        "heritage": result.heritage,
        "geology": result.geology,
        "soils": result.soils,
        "special_zones": result.special_zones,
        "nuisances": result.nuisances,
    }
    present = {key: value.model_dump(mode="json") for key, value in sections.items() if value is not None}
    return present or None


def _bdot_source_records(result: AnalyzeResponse) -> list[SourceRecordData]:
    """Źródła sekcji drogi i zabudowy (BDOT10k) z jawnym statusem — także brak pokrycia i porażka."""
    records: list[SourceRecordData] = []
    for section in (
        result.road_context,
        result.neighbour_buildings,
        result.power_lines,
        result.landslides,
        result.geology,
        result.soils,
        result.land_cover,
        result.egib,
        result.market,
    ):
        if section is None or section.source is None:
            continue
        if section is result.market and not market_sources(result.market):
            continue  # usługa RCN nie była odpytana (sekcja wyłączona/bez kontraktu) — nie zapisujemy jej jako użytego źródła
        if section is result.power_lines:
            sources = power_lines_sources(result.power_lines)
        elif hasattr(section, "releases"):
            sources = [section.source, *secondary_release_sources(section)]
        else:
            sources = [section.source]
        for source in sources:
            record = _source_record_data(source, result)
            if section.status != "available":
                record = replace(record, response_status=section.status)
            records.append(record)
    return records


def _special_zones_source_records(result: AnalyzeResponse) -> list[SourceRecordData]:
    """Źródła podwarstw stref ochronnych (CPK, cmentarze, rejestr uzdrowisk) z jawnym statusem; tereny zamknięte nie mają źródła."""
    section = result.special_zones
    records: list[SourceRecordData] = []
    if section is None:
        return records
    for block in (section.cpk, section.cemeteries, section.spa):
        if block is None or block.source is None:
            continue
        # Tylko cmentarze mają wydania BDOT10k (CPK i rejestr uzdrowisk to inne źródła).
        extra = secondary_release_sources(block) if block is section.cemeteries else []
        for source in (block.source, *extra):
            record = _source_record_data(source, result)
            if block.status != "available":
                record = replace(record, response_status=block.status)
            records.append(record)
    return records


def _nuisances_source_records(result: AnalyzeResponse) -> list[SourceRecordData]:
    """Źródło azbestu (Baza Azbestowa) z jawnym statusem; hałas i powietrze mają rekordy w ``additional_constraints``."""
    section = result.nuisances
    if section is None or section.asbestos is None or section.asbestos.source is None:
        return []
    record = _source_record_data(section.asbestos.source, result)
    if section.asbestos.status != "available":
        record = replace(record, response_status=section.asbestos.status)
    return [record]


def _heritage_source_records(result: AnalyzeResponse) -> list[SourceRecordData]:
    """Źródła sekcji zabytków (NID: WFS i WMS) z jawnym statusem — także gdy rejestru nie sprawdzono."""
    section = result.heritage
    if section is None:
        return []
    records: list[SourceRecordData] = []
    for source, methods in ((section.source, {"wfs_geometry"}), (section.probe_source, {"wms_point_probe"})):
        if source is None:
            continue
        checks = [check for check in section.registers if check.method in methods]
        record = _source_record_data(source, result)
        if any(check.status == "unavailable" for check in checks) or (not checks and section.status == "unavailable"):
            record = replace(record, response_status="unavailable")
        records.append(record)
    return records


def _deduplicate_source_records(
    records: list[SourceRecordData],
) -> list[SourceRecordData]:
    unique: list[SourceRecordData] = []
    indexes: dict[tuple[str, str | None, datetime | None] | tuple[str, str] | tuple[str, str, int], int] = {}
    # #359: BDOT10k przy granicy powiatów ma kilka wydań — każde zostaje osobnym rekordem; rekord bez wydania łączy się
    # z głównym (pierwszym), jak przy jednym powiecie.
    primary_bdot = next(
        (item.data_release_id for item in records if item.source_id == BDOT10K_SOURCE_ID and item.data_release_id), None
    )
    for record in records:
        key: tuple[str, str | None, datetime | None] | tuple[str, str] | tuple[str, str, int] = (
            ("source_id", record.source_id)
            if record.source_id
            else (record.source_name, record.source_url, record.fetched_at)
        )
        if record.source_id == BDOT10K_SOURCE_ID and record.data_release_id not in (None, primary_bdot):
            assert record.data_release_id is not None
            key = ("source_id", BDOT10K_SOURCE_ID, record.data_release_id)
        existing_index = indexes.get(key)
        if existing_index is None:
            indexes[key] = len(unique)
            unique.append(record)
            continue

        existing = unique[existing_index]
        response_status = existing.response_status
        if record.response_status in {"unavailable", "error", "not_attempted", "no_coverage"}:
            response_status = record.response_status
        elif response_status in {None, "available"} and record.response_status:
            response_status = record.response_status

        unique[existing_index] = SourceRecordData(
            source_name=existing.source_name,
            source_url=existing.source_url,
            fetched_at=existing.fetched_at,
            response_status=response_status,
            confidence=(existing.confidence if existing.confidence is not None else record.confidence),
            manual_review_required=(existing.manual_review_required or record.manual_review_required),
            warnings=list(dict.fromkeys([*existing.warnings, *record.warnings])),
            checksum=existing.checksum or record.checksum,
            source_id=existing.source_id or record.source_id,
            source_version=existing.source_version or record.source_version,
            artifact_sha256=existing.artifact_sha256 or record.artifact_sha256,
            data_release_id=existing.data_release_id or record.data_release_id,
            act_version=existing.act_version or record.act_version,
            dataset_metadata=existing.dataset_metadata or record.dataset_metadata,
        )
    return unique


def _parameter_unit(parameter_name: str) -> str | None:
    if parameter_name == "max_building_height_m":
        return "m"
    if parameter_name.endswith("_pct"):
        return "percent"
    return None


def _mpzp_zone_response(
    zone: MpzpZone,
    source_records: list[SourceRecord],
) -> MpzpZoneResult:
    if zone.result_snapshot is not None:
        return MpzpZoneResult.model_validate(zone.result_snapshot)
    parameters = {parameter.parameter_name: parameter for parameter in zone.parameters}
    manual_review_required = any(parameter.manual_review_required for parameter in zone.parameters)
    return MpzpZoneResult(
        zone_symbol=zone.zone_symbol,
        primary_use=zone.primary_use,
        supplementary_use=None,
        max_building_height_m=_parameter_float(parameters.get("max_building_height_m")),
        max_floors=_parameter_int(parameters.get("max_floors")),
        min_biologically_active_pct=_parameter_float(parameters.get("min_biologically_active_pct")),
        max_floor_area_ratio=_parameter_float(parameters.get("max_floor_area_ratio")),
        min_floor_area_ratio=_parameter_float(parameters.get("min_floor_area_ratio")),
        max_building_coverage_pct=_parameter_float(parameters.get("max_building_coverage_pct")),
        intersection_area_sqm=zone.intersection_area_sqm,
        intersection_pct=zone.intersection_pct,
        is_dominant=zone.is_dominant,
        assignment_method="legacy",
        source=_source_for_child(
            source_records,
            zone.source_url,
            zone.fetched_at,
            fallback_name="MPZP",
            confidence=zone.confidence,
            manual_review_required=manual_review_required,
        ),
    )


def pog_result_from_record(
    pog: PogData,
    source_records: list[SourceRecord],
    parcel_area_sqm: float,
) -> PogResult:
    """Odtwarza ``PogResult`` ze snapshotu (v2) albo z płaskich kolumn (v1)."""
    if pog.result_v2 is not None:
        return PogResult.model_validate(pog.result_v2)
    area = pog.ouz_intersection_area_sqm
    area_pct = area_share(area, parcel_area_sqm) * 100.0 if area is not None and parcel_area_sqm > 0 else None
    source_record = _find_source_record(
        source_records,
        pog.source_url,
        pog.fetched_at,
        preferred_name="POG",
    )
    source = _source_metadata_from_record(source_record) if source_record is not None else None
    # Snapshot v1: status prawny jest odtwarzany wspólnym mapperem aliasów —
    # ``adopted`` bez zachowanego potwierdzenia źródłowego daje ``unknown``.
    return PogResult(
        schema_version="1.0",
        # Kolumna DB to ``str``; Pydantic waliduje wartość względem Literal.
        coverage_status=cast(Any, pog.coverage_status),
        status=pog.legacy_status or pog.status,
        planning_zone=pog.planning_zone,
        zone_type=pog.zone_type,
        in_ouz=pog.in_ouz,
        area_ratio=pog.area_ratio,
        in_downtown_area=pog.in_downtown_area,
        uchwala_nr=pog.uchwala_nr,
        uchwala_date=pog.uchwala_date,
        manual_review_required=pog.manual_review_required,
        # JSONB dict jest walidowany przez Pydantic do CompatibilityAssessment.
        compatibility_assessment=cast(Any, pog.compatibility_assessment),
        raw_attributes=pog.raw_attributes,
        ouz_intersection_area_sqm=area,
        ouz_intersection_pct=area_pct,
        touches_ouz_boundary=pog.touches_ouz_boundary,
        source=source,
    )


def _source_for_child(
    source_records: list[SourceRecord],
    source_url: str | None,
    fetched_at: datetime | None,
    *,
    fallback_name: str,
    confidence: float | None,
    manual_review_required: bool,
) -> SourceMetadata:
    matching = _find_source_record(
        source_records,
        source_url,
        fetched_at,
        preferred_name=fallback_name,
    )
    if matching is not None:
        return _source_metadata_from_record(matching)
    return SourceMetadata(
        source_name=fallback_name,
        source_url=source_url,
        fetched_at=fetched_at,
        confidence=confidence or 0.0,
        manual_review_required=manual_review_required,
    )


def _find_source_record(
    source_records: list[SourceRecord],
    source_url: str | None,
    fetched_at: datetime | None,
    *,
    preferred_name: str,
) -> SourceRecord | None:
    preferred = preferred_name.casefold()
    if source_url is not None:
        for record in source_records:
            if record.source_url == source_url and record.fetched_at == fetched_at:
                return record
    return next(
        (record for record in source_records if record.source_name.casefold() == preferred),
        None,
    )


def _source_metadata_from_record(record: SourceRecord) -> SourceMetadata:
    response_status = (
        int(record.response_status) if record.response_status and record.response_status.isdecimal() else None
    )
    return SourceMetadata(
        **(record.dataset_metadata or {}),
        source_id=record.source_id,
        source_version=record.source_version,
        artifact_sha256=record.artifact_sha256 or record.checksum,
        data_release_id=record.data_release_id,
        act_version=record.act_version,
        source_name=record.source_name,
        source_url=record.source_url,
        fetched_at=record.fetched_at,
        response_status=response_status,
        confidence=record.confidence or 0.0,
        manual_review_required=(
            record.manual_review_required or record.response_status in {"unavailable", "error", "not_attempted"}
        ),
    )


def _parameter_float(parameter: MpzpParameter | None) -> float | None:
    if parameter is None or parameter.normalized_value is None:
        return None
    try:
        return float(parameter.normalized_value)
    except ValueError:
        return None


def _parameter_int(parameter: MpzpParameter | None) -> int | None:
    value = _parameter_float(parameter)
    return int(value) if value is not None else None
