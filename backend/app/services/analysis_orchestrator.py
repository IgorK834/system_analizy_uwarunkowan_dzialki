"""Orkiestracja pełnego, best-effort przepływu analizy działki.

Krytyczne etapy (identyfikacja działki i geometria EPSG:2180) propagują błędy
do routera. KIUT, ISOK, GDOŚ, MPZP i POG/OUZ degradują wynik do ``partial`` z
ostrzeżeniem. ``complete`` jest dozwolone wyłącznie wtedy, gdy MPZP i wszystkie
krytyczne sekcje są dostępne oraz żadne źródło nie wymaga ręcznej weryfikacji.

TODO: docelowy silnik powinien analizować lokalną, wersjonowaną bazę stref MPZP
zgodnie z ADR-004/005, a nie opierać przypisania stref wyłącznie na live
discovery KIMPZP i dokumencie uchwały.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import replace
from datetime import date, datetime, timezone
from collections.abc import Awaitable, Iterable
from typing import Any, Literal, Sequence, TypeVar

from shapely import from_wkt, make_valid
from shapely.geometry.base import BaseGeometry
from sqlalchemy.orm import Session

from app.core import metrics as prom_metrics
from app.core.logging import log_analysis_event
from app.core.network_rules import load_network_rules
from app.core.settings import settings
from app.core.progress import publish_partial
from app.core.timing import current_trace, stage
from app.models.analysis import Analysis
from app.schemas.analyze import (
    AnalyzeInputRequest,
    AnalyzeResponse,
    InfrastructureResult,
    MpzpActGeneralProvisions,
    MpzpActResult,
    MpzpMunicipalSymbols,
    MpzpStatus,
    MpzpZoneResult,
    ParcelIdAnalyzeRequest,
    PogActResult,
    PogPinnedActVersion,
    PogResult,
    RiskResult,
    UtilitiesPreviewResult,
    WarningMessage,
)
from app.schemas.area import AreaComposition
from app.schemas.egib import EgibResult
from app.schemas.bdot_context import NeighbourBuildingsResult, RoadContextResult
from app.schemas.power_lines import PowerLinesResult
from app.schemas.heritage import HeritageResult
from app.schemas.source import SourceMetadata, warnings_from_domain_messages
from app.schemas.warning_consolidation import unique_sources
from app.services.land_cover import build_land_cover, missing_land_cover
from app.modules.analysis.composition import analyze_land_cover
from app.services.bdot_context import (
    bdot_sources,
    secondary_release_sources,
    bdot_warnings,
    build_neighbour_buildings,
    build_road_context,
    disabled_neighbour_buildings,
    disabled_road_context,
    failed_neighbour_buildings,
    failed_road_context,
)
from app.services.analysis_retention import touch_analysis
from app.services.cache import (
    get_analysis_completed_since,
    get_cached_analysis,
    should_refresh_analysis,
)
from app.services.context import (
    ContextResult,
    ContextSectionResult,
    analyze_context,
    complete_nmt_section,
)
from app.services.geojson import analysis_layer_geometry_to_geojson
from app.services.geometry import (
    NetworkGeometryInput,
    calculate_geometry_metrics,
    calculate_network_protection_zones,
    calculate_technical_setback,
    parse_parcel_geometry,
)
from app.services.area_composition import with_part_breakdown
from app.services.egib import build_egib_result, egib_sources, egib_warnings, missing_egib, not_applicable_egib
from app.services.optional_contexts import finalize_optional_contexts, start_network_contexts
from app.services.power_lines import (
    build_power_lines,
    disabled_power_lines,
    failed_power_lines,
    power_lines_sources,
    power_lines_warnings,
)
from app.services.heritage import (
    build_heritage,
    disabled_heritage,
    failed_heritage,
    heritage_sources,
    heritage_warnings,
)
from app.services.initiation import resolve_parcel
from app.services.parcel_response import build_parcel_geometry_response
from app.shared.refresh_policy import negative_cache_bypass
from app.services.kiut_coverage import (
    check_kiut_coverage_for_geometry,
    unknown_kiut_coverage_result,
)
from app.services.mpzp import MpzpDiscoveryResult, discover_mpzp, discovery_section
from app.modules.planning.domain.mpzp_acts import ru_repository_document_id
from app.modules.planning.domain.mpzp_acts import MpzpActRecord
from app.services.mpzp_document_candidate import MPZP_NO_ACT_AT_PARCEL, DocumentCandidate, select_document_candidate
from app.services.municipal_zone_symbols import apply_municipal_zone_symbols, fetch_municipal_zone_symbols
from app.services.mpzp_resolution_lookup import enrich_resolution_with_lookup
from app.services.mpzp_acts import (
    MpzpActsResolution,
    RuChannelResult,
    acts_to_contract,
    build_mpzp_status,
    fetch_ru_channel,
    resolve_mpzp_acts,
    unresolved_resolution,
)
from app.services.singleflight import analysis_single_flight, lookup_single_flight
from app.services.uldk import ParcelLookupResult
from app.services.mpzp_fetch import (
    DocumentBlob,
    MpzpDocumentShellError,
    MpzpRuRepositoryError,
    fetch_mpzp_document,
)
from app.schemas.mpzp import MpzpParseResult
from app.services.mpzp_parser import parse_mpzp_document
from app.shared.zone_symbol import same_zone_symbol
from app.modules.planning.domain.mpzp_act_chain import (
    MPZP_ACT_TEXT_MAY_BE_AMENDED,
    MPZP_DOMINANT_ACT_PARTIAL_COVERAGE,
)
from app.services.mpzp_index import INDEX_AMENDMENTS_APPLIED, annotate_zone_with_index, serve_or_enqueue, spec_from_analysis
from app.services.mpzp_parser_options import build_mpzp_parser_options
from app.modules.planning.application.llm_pipeline import BudgetTracker
from app.modules.planning.composition import new_analysis_llm_budget
from app.services.mpzp_contract import (
    REASON_DOCUMENT_UNAVAILABLE,
    ZoneContractContext,
    attach_zone_contract,
    parse_context,
)
from app.services.mpzp_zones import (
    DocumentEvidenceContext,
    VectorZoneAssessment,
    apply_parser_zone,
    assess_vector_zones,
    cap_fallback_zone,
    general_provisions_group,
    legal_unit_evidence_from_snapshot,
    map_parser_zone_to_analyze_response,
)
from app.services.ouz import OuzStatusResult, calculate_ouz_status
from app.services.pog import PogDiscoveryResult, PogGminaSources, discover_pog
from app.services.pog_analyzer import (
    PogAnalysisResult,
    with_presentation_style,
    analyze_pog_vectors,
    evidence_result,
    spatial_feature_count,
    to_pog_result,
    zones_cover_parcel,
)
from app.services.pog_fetch import fetch_pog_vector_data
from app.services.pog_fetch import PogVectorData, PogVectorFeature
from app.modules.planning.domain.pog_features import release_feature_attributes
from app.services.pog_on_demand import request_commune_import
from app.services.pog_provenance import act_result_from_provenance, feature_gml_url
from app.services.pog_scenarios import build_pog_scenario_result
from app.services.risks import (
    build_risk_section,
    flood_risk_result,
    nature_risk_result,
)
from app.services.dataset_dates import dataset_date
from app.services.terrain import (
    REASON_UNEXPECTED_ERROR,
    build_terrain_result,
    raster_has_heights,
    terrain_sources,
    terrain_warnings,
)
from app.services.report_basemap_fetch import prefetch_report_basemap
from app.services.persistence import (
    build_analyze_response_from_analysis,
    build_manual_zone_context,
    save_analysis,
)
from app.services.completeness import with_completeness
from app.modules.analysis.application.special_zones import CemeteriesOutcome, SpaOutcome
from app.services.section_quality import with_section_quality
from app.modules.analysis.application.egib import ParcelRef
from app.modules.analysis.application.terrain import ReliefOutcome
from app.modules.analysis.composition import (
    analyze_building_context,
    analyze_egib_section,
    analyze_heritage_section,
    analyze_power_lines,
    analyze_road_context,
    analyze_special_zones_cemeteries_section,
    analyze_special_zones_spa_section,
    analyze_terrain_relief,
)
from app.modules.documents.composition import (
    build_ocr_provider,
    persist_parser_audit,
)
from app.modules.imports.infrastructure.repository import (
    active_pog_state,
    find_mpzp_zone_intersections,
    find_pog_acts_for_parcel,
    last_confirmed_pog_status,
    load_pog_act_provenance,
    load_pog_state_features,
)
from app.shared.act_identifier import bounded_act_identifier
from app.shared.geometry import GeometryPayload
from app.shared.provenance import Provenance
from app.shared.planning_status import (
    ConfirmedPogStatus,
    PogStatusDecision,
    PogStatusObservation,
    StatusEvidence,
    canonical_legal_status,
    is_official_status_code,
    pog_zone_share_note_pl,
    resolve_pog_status,
)

_T = TypeVar("_T")


async def run_analysis(
    request: AnalyzeInputRequest,
    db: Session,
    force_refresh: bool = False,
) -> AnalyzeResponse:
    """Uruchamia identyfikację, cache, GIS, kontekst, MPZP, POG i zapis.

    Metryczne obliczenia oraz zapis geometrii działki odbywają się w EPSG:2180;
    WGS84 jest budowane wyłącznie dla GeoJSON odpowiedzi. Status
    ``waiting_for_user_input`` jest kontraktem API, ale w bazie pozostaje
    ``waiting_for_zone_symbol``, ponieważ na nim opiera się istniejący endpoint
    ``POST /analyze/resume``.

    Cache przed ULDK (#380, D-02): żądanie po identyfikatorze działki szuka ważnego wyniku w cache przed
    identyfikacją; trafienie nie odpytuje ULDK (działa też przy jego awarii), a wynik zachowuje własne „Stan na”.
    ULDK jest wołane przy chybieniu, ``force_refresh`` i żądaniach po współrzędnych/terenie złożonym.

    Single-flight (AU-007): trafienie w cache wraca od razu, bez blokady. Chybienie albo
    ``force_refresh`` wchodzi do blokady per ``parcel_identifier`` — równoległe żądania tej samej
    działki dostają wynik jednego lidera (``force_refresh`` też, o ile wynik powstał po jego
    żądaniu), a inny worker, który czekał na blokadę, najpierw ponownie sprawdza cache.

    ``force_refresh`` pomija także ujemne wpisy cache źródeł (D-16, #383): zapamiętana awaria Rejestru Urbanistycznego
    albo ``unknown`` pokrycia KIUT nie blokuje nowego zapytania. Zwykłe żądanie w oknie TTL nadal jest chronione, a
    limity zapytań i single-flight działają bez zmian.
    """
    with negative_cache_bypass(force_refresh):
        return await _run_analysis(request, db, force_refresh)


async def _run_analysis(
    request: AnalyzeInputRequest,
    db: Session,
    force_refresh: bool,
) -> AnalyzeResponse:
    started = time.monotonic()
    requested_at = datetime.now(timezone.utc)
    log_analysis_event("start", method=request.method)

    # D-02 (#380): żądanie po identyfikatorze działki sprawdza cache PRZED identyfikacją w ULDK, więc gotowy
    # wynik jest dostępny także przy awarii ULDK. Klucz cache to identyfikator z żądania; jeśli ULDK
    # zwróci identyfikator w innej postaci, po identyfikacji cache jest sprawdzany jeszcze raz (niżej).
    # Sesja SQLAlchemy jest synchroniczna, więc każde jej użycie biegnie w wątku roboczym
    # (sekwencyjnie, nigdy równolegle) i nie blokuje pętli zdarzeń.
    probed_identifier: str | None = None
    if isinstance(request, ParcelIdAnalyzeRequest) and not force_refresh:
        probed_identifier = request.parcel_identifier
        early = await _timed("cache_lookup", asyncio.to_thread(get_cached_analysis, probed_identifier, db))
        if early is not None:
            return await _cached_response(early, db, probed_identifier, started)

    # Żądania po współrzędnych (mapa, adres), teren złożony i obrys wymagają identyfikacji w ULDK: punkt nie
    # ma stabilnego klucza cache (podział/scalenie działek zmienia, która działka go zawiera).
    lookup = await _timed("parcel_lookup", _resolve_parcel_shared(request))
    parcel_identifier = lookup.parcel_identifier
    cached: Analysis | None = None
    if probed_identifier != parcel_identifier:  # to samo zapytanie o cache właśnie dało chybienie
        cached = await _timed("cache_lookup", asyncio.to_thread(get_cached_analysis, parcel_identifier, db))
    if not should_refresh_analysis(force_refresh, cached):
        assert cached is not None
        return await _cached_response(cached, db, parcel_identifier, started)

    if not settings.analysis_singleflight_enabled:
        return await _analyze_uncached(lookup, db, started)

    async def reuse() -> AnalyzeResponse | None:
        # Po zdjęciu blokady (także tej między workerami) wynik mógł już zostać zapisany.
        if force_refresh:
            row = await asyncio.to_thread(get_analysis_completed_since, parcel_identifier, db, requested_at)
        else:
            row = await asyncio.to_thread(get_cached_analysis, parcel_identifier, db)
        if row is None:
            return None
        return await _cached_response(row, db, parcel_identifier, started)

    def accept(shared: AnalyzeResponse) -> bool:
        # ``force_refresh`` nie może dostać wyniku starszego niż jego żądanie (np. trafienia w cache lidera).
        return not force_refresh or shared.analyzed_at >= requested_at

    with stage("analysis_singleflight"):  # u lidera obejmuje całą analizę, u czekającego — samo oczekiwanie
        return await analysis_single_flight.run(
            parcel_identifier,
            lambda: _analyze_uncached(lookup, db, started),
            reuse=reuse,
            accept=accept,
        )


async def try_cached_response(
    request: AnalyzeInputRequest, db: Session, *, force_refresh: bool = False
) -> AnalyzeResponse | None:
    """Szybka ścieżka `POST /analyze` (#338): gotowy, świeży wynik dla żądania po identyfikatorze działki albo `None`.

    Tylko jedno zapytanie do bazy — bez ULDK i bez blokad — więc odpowiedź 200 z cache mieści się w budżecie czasu do pierwszej
    odpowiedzi. Żądania po współrzędnych, adresie i terenie złożonym wymagają identyfikacji w ULDK, więc idą do kolejki.
    """
    if force_refresh or not isinstance(request, ParcelIdAnalyzeRequest):
        return None
    started = time.monotonic()
    cached = await _timed("cache_lookup", asyncio.to_thread(get_cached_analysis, request.parcel_identifier, db))
    if cached is None:
        return None
    return await _cached_response(cached, db, request.parcel_identifier, started)


async def _resolve_parcel_shared(request: AnalyzeInputRequest) -> ParcelLookupResult:
    """Identyfikacja działki; identyczne równoległe żądania dzielą jedno zapytanie do ULDK."""
    if not settings.analysis_singleflight_enabled:
        return await resolve_parcel(request)
    return await lookup_single_flight.run(
        request.model_dump_json(),
        lambda: resolve_parcel(request),
        share_errors=True,
        lock_across_processes=False,
    )


async def _cached_response(cached: Analysis, db: Session, parcel_identifier: str, started: float) -> AnalyzeResponse:
    response = await _timed("cache_response_build", asyncio.to_thread(build_analyze_response_from_analysis, cached, db))
    await asyncio.to_thread(touch_analysis, db, cached.id)  # retencja (#342): trafienie w cache to odczyt analizy
    elapsed_ms = _elapsed_ms(started)
    prom_metrics.observe_analysis("hit", response.status, time.monotonic() - started)
    log_analysis_event(
        "cache_hit",
        cache="hit",
        parcel_identifier=parcel_identifier,
        analysis_id=response.analysis_id,
        elapsed_ms=elapsed_ms,
    )
    log_analysis_event(
        "complete",
        parcel_identifier=parcel_identifier,
        analysis_id=response.analysis_id,
        status=response.status,
        elapsed_ms=elapsed_ms,
    )
    return response


async def _analyze_uncached(lookup: ParcelLookupResult, db: Session, started: float) -> AnalyzeResponse:
    """Pełna analiza po chybieniu cache: GIS, kontekst, MPZP, POG, ocena jakości i zapis."""
    parcel_identifier = lookup.parcel_identifier
    log_analysis_event(
        "cache_miss",
        cache="miss",
        parcel_identifier=parcel_identifier,
    )
    with stage("geometry"):
        parcel_geometry = parse_parcel_geometry(lookup.wkt)
        metrics = calculate_geometry_metrics(parcel_geometry)
        setback = calculate_technical_setback(
            parcel_geometry,
            settings.default_technical_setback_m,
        )
        parcel_response = build_parcel_geometry_response(
            parcel_identifier,
            parcel_geometry,
            lookup.source_metadata,
            metrics=metrics,
            setback=setback,
            kind=lookup.composition.kind if lookup.composition is not None else "parcel",
        )

    # Wynik cząstkowy sekcji dla zadania asynchronicznego (#338): działka jest pierwszą rzeczą, którą widzi użytkownik.
    publish_partial("parcel", lambda: {"parcel": parcel_response.model_dump(mode="json")})
    warnings = _geometry_warnings(metrics.repair_warning, setback.warning)
    warnings.extend(_area_warnings(lookup))
    context, utilities_preview, relief = await _timed(
        "context_gather",
        asyncio.gather(
            _analyze_context_safely(parcel_geometry),
            _timed("kiut_coverage", _check_kiut_coverage_safely(parcel_geometry, lookup.teryt)),
            _timed("terrain_relief", _analyze_terrain_relief_safely(parcel_geometry)),
        ),
    )
    context = await _timed(
        "nmt_large_parcel",
        complete_nmt_section(
            context,
            parcel_geometry,
            raster_has_heights=raster_has_heights(relief),
        ),
    )
    (
        infrastructure,
        risks,
        context_warnings,
        context_sources,
        buildable_area_sqm,
    ) = _map_context(
        context,
        parcel_geometry,
        setback.buildable_geometry,
    )
    warnings.extend(context_warnings)
    publish_partial(
        "environment",
        lambda: {
            "infrastructure": [item.model_dump(mode="json") for item in infrastructure],
            "risks": [item.model_dump(mode="json") for item in risks],
            "buildable_area_sqm": buildable_area_sqm,
        },
    )
    # Rzeźba terenu jest sekcją informacyjną (BK-301/302): nie wpływa na status,
    # ale jej provenance — także nieudanej próby — trafia do rejestru źródeł.
    terrain = build_terrain_result(context.nmt, relief)
    warnings.extend(terrain_warnings(terrain))
    # Droga i zabudowa sąsiednia z lokalnego wydania BDOT10k (Task 23.2–23.3): zapytania PostGIS na sesji ``db`` biegną
    # sekwencyjnie w wątku roboczym (sesja nie jest bezpieczna współbieżnie), a ich porażka to jawne ``unavailable``.
    # Opcjonalne konteksty P2 (BK-802…): zapytania sieciowe startują równolegle z lokalnymi zapytaniami PostGIS.
    optional_task = asyncio.create_task(
        _timed(
            "optional_contexts_network",
            start_network_contexts(
                parcel_geometry,
                lookup.parcel_identifier,
                polygon=bool(lookup.composition is not None and lookup.composition.kind == "polygon"),
            ),
        )
    )
    # Zabytki (#314): zapytania do usług NID (WFS i WMS) startują równolegle z lokalnymi zapytaniami PostGIS.
    heritage_task = asyncio.create_task(_timed("heritage", _analyze_heritage_safely(parcel_geometry)))
    road_context, neighbour_buildings, power_lines = await _timed(
        "bdot_context_local", asyncio.to_thread(_analyze_bdot_context_safely, db, parcel_geometry)
    )
    warnings.extend(bdot_warnings(road_context, neighbour_buildings))
    warnings.extend(power_lines_warnings(power_lines))
    # Cmentarze (BDOT10k) i rejestr uzdrowisk (#322): lokalne zapytania, sekwencyjnie na sesji ``db``; składane z CPK w sekcji ``special_zones``.
    zones_cemeteries, zones_spa = await _timed(
        "special_zones_local",
        asyncio.to_thread(
            _analyze_special_zones_local_safely, db, parcel_geometry, lookup.parcel_identifier,
            bool(lookup.composition is not None and lookup.composition.kind == "polygon"),
        ),
    )
    land_cover = missing_land_cover("unavailable", "FEATURE_DISABLED")
    if settings.land_cover_enabled:
        try:
            land_cover = build_land_cover(
                await _timed("land_cover_local", asyncio.to_thread(analyze_land_cover, db, parcel_geometry))
            )
        except Exception as exc:
            log_analysis_event("section_error", section="land_cover", status=type(exc).__name__)
            land_cover = missing_land_cover("unavailable", "UNEXPECTED_ERROR")
    warnings.extend(
        WarningMessage(
            code=f"LAND_COVER_{land_cover.reason_code or 'WARNING'}",
            message=m,
            severity="warning",
            source_name="bdot10k",
        )
        for m in land_cover.warnings
    )
    # Nieosobowe dane ewidencyjne (AU-212): zapytanie sieciowe tylko dla powiatu z potwierdzonym kontraktem w katalogu.
    egib = await _timed("egib", _analyze_egib_safely(lookup, metrics.area_sqm))
    warnings.extend(egib_warnings(egib))
    optional_contexts = finalize_optional_contexts(
        await optional_task, terrain=terrain, land_cover=land_cover, cemeteries=zones_cemeteries, spa=zones_spa
    )
    warnings.extend(optional_contexts.warnings())
    heritage = await heritage_task
    warnings.extend(heritage_warnings(heritage))
    # Status i provenance sekcji ryzyka niezależnie od listy obiektów (BK-303).
    risk_sections = [
        build_risk_section("flood", context.isok, parcel_geometry),
        build_risk_section("nature", context.gdos, parcel_geometry),
    ]

    # Chwila przypięcia wersji aktów MPZP: ten sam ``as_of`` wyznacza zestaw
    # wydzieleń dla całej analizy, a zapisany snapshot nie zależy od
    # późniejszego przełączenia wydania.
    mpzp_as_of = datetime.now(timezone.utc)
    vector, vector_warnings = await _timed(
        "mpzp_vector_local", asyncio.to_thread(_assess_mpzp_vectors_safely, db, parcel_geometry, mpzp_as_of)
    )
    warnings.extend(vector_warnings)
    # Kanały MPZP pytane równolegle (AU-101): KIMPZP (punkty, bez geometrii) i Rejestr Urbanistyczny (granice aktów).
    has_vector_zones = vector is not None and bool(vector.positive_zones)
    (discovery, discovery_warnings), ru_channel, municipal_fetch = await asyncio.gather(
        _timed("mpzp_discovery_kimpzp", _discover_mpzp_safely(parcel_geometry)),
        _timed("mpzp_ru_channel", fetch_ru_channel(parcel_geometry, teryt=lookup.teryt)),
        # Symbole z usługi planów miasta (ADR-076): tylko gminy z wpisem w katalogu i bez lokalnego wektora.
        _timed(
            "mpzp_municipal_symbols",
            fetch_municipal_zone_symbols(parcel_geometry, None if has_vector_zones else lookup.teryt or parcel_identifier),
        ),
    )
    warnings.extend(discovery_warnings)
    mpzp_discovery = discovery_section(discovery)
    resolution = _resolve_mpzp_acts_safely(discovery, ru_channel, parcel_geometry)
    warnings.extend(resolution.warnings)
    # Akt z numerem uchwały, ale bez adresu tekstu: szukanie uchwały po numerze w wykazie RU (Task 28.10, ADR-070).
    resolution, lookup_sources, lookup_warnings = await _timed(
        "mpzp_resolution_lookup", enrich_resolution_with_lookup(resolution, teryt=lookup.teryt, parcel_identifier=parcel_identifier)
    )
    warnings.extend(lookup_warnings)
    mpzp_acts = _acts_contract_safely(resolution)
    if mpzp_acts is None:
        # Pusta tabela przy stanie „ustalono akt” udawałaby brak aktów: cały MPZP przechodzi w „nie ustalono”.
        resolution, mpzp_acts = unresolved_resolution(parcel_geometry), []
    # Strefy z wektora niosą własne akty i udziały, więc reguła aktu dominującego ich nie dotyczy (ADR-036).
    resolution = replace(resolution, has_local_zones=has_vector_zones)
    # Akt rozstrzygnięty regułą pierwszeństwa (np. KIMPZP: dwa obowiązujące, RU: jeden utracił moc) zastępuje
    # brak wyboru z AU-004; przy braku rozstrzygnięcia dokument nadal nie jest wybierany po cichu.
    municipal = None
    if municipal_fetch is not None:
        try:
            municipal = apply_municipal_zone_symbols(parcel_geometry, municipal_fetch, resolution)
        except Exception as exc:  # noqa: BLE001 - dodatkowe źródło nie zmienia reszty wyniku
            log_analysis_event("section_error", section="mpzp_municipal_symbols", status=type(exc).__name__)
        else:
            resolution = municipal.resolution
            warnings.append(municipal.warning)
    candidate = select_document_candidate(resolution)
    discovery = _discovery_with_candidate(discovery, candidate)
    pog, ouz_status, pog_warnings, pog_sources = await _timed(
        "pog_total",
        _analyze_pog_best_effort(
            parcel_geometry,
            lookup.teryt,
            db,
        ),
    )
    warnings.extend(pog_warnings)

    sources = [
        lookup.source_metadata,
        utilities_preview.source,
        *context_sources,
        *pog_sources,
    ]
    if discovery is not None:
        sources.append(discovery.source_metadata)
    if "mpzp_ru" in resolution.sources:
        sources.append(resolution.sources["mpzp_ru"])
    sources.extend(lookup_sources)
    municipal_section = municipal.section if municipal is not None else None
    if municipal_section is not None:
        sources.append(municipal_section.source)

    # Symbol z usługi miasta zastępuje ręczne wskazanie tylko, gdy jego plan jest aktem działki.
    if (
        not has_vector_zones
        and discovery is not None
        and discovery.brak_wektorow
        and candidate.symbols_channel != "municipal_wfs"
    ):
        pog, scenario_warnings = _apply_pog_scenario(
            pog, ouz_status, [], as_of=mpzp_as_of, parcel_area_sqm=metrics.area_sqm
        )
        pog = with_presentation_style(pog)
        warnings.extend(scenario_warnings)
        pending_document, pending_warnings = await _timed(
            "mpzp_document_pin", _pin_pending_document(discovery.uchwala_url, parcel_identifier, discovery.plan_id)
        )
        warnings.extend(pending_warnings)
        # Symbol ze wskazania ręcznego zostanie odczytany z tekstu aktu dominującego — zastrzeżenie zostaje w zapisie.
        warnings.extend(
            item for item in _candidate_warnings(candidate) if item.code == MPZP_DOMINANT_ACT_PARTIAL_COVERAGE
        )
        warnings.append(
            WarningMessage(
                code="MPZP_MANUAL_ZONE_REQUIRED",
                message=(
                    "Gmina nie udostępnia wektorowych danych MPZP. Podaj symbol "
                    "strefy odczytany z mapy rastrowej i wznów analizę."
                ),
                severity="warning",
                source_name="mpzp",
            )
        )
        response = AnalyzeResponse(
            status="waiting_for_user_input",
            analyzed_at=datetime.now(timezone.utc),
            parcel=parcel_response,
            mpzp_zones=[],
            area_composition=_area_composition(lookup, [], pog),
            mpzp_discovery=mpzp_discovery,
            mpzp_acts=mpzp_acts,
            mpzp_status=_mpzp_status_safely(
                resolution, has_zones=False, manual_zone_required=True, municipal=municipal_section
            ),
            pog=pog,
            infrastructure=infrastructure,
            utilities_preview=utilities_preview,
            risks=risks,
            risk_sections=risk_sections,
            terrain=terrain,
            land_cover=land_cover,
            egib=egib,
            **optional_contexts.fields(),
            road_context=road_context,
            neighbour_buildings=neighbour_buildings,
            power_lines=power_lines,
            heritage=heritage,
            buildable_area_sqm=buildable_area_sqm,
            manual_zone_required=True,
            warnings=warnings,
            sources=_unique_sources(
                [
                    *sources,
                    *terrain_sources(terrain),
                    *bdot_sources(road_context, neighbour_buildings),
                    *power_lines_sources(power_lines),
                    *heritage_sources(heritage),
                    *([land_cover.source] if land_cover.source else []),
                    *secondary_release_sources(land_cover),
                    *egib_sources(egib),
                    *optional_contexts.sources(),
                ]
            ),
        )
        # BK-504: ocena jakości z punktem odniesienia analyzed_at trafia do
        # odpowiedzi i do zapisu w tej samej postaci.
        # Analiza wstrzymana zachowuje własny status; kompletność pokazuje, których sekcji jeszcze brakuje.
        with stage("quality_completeness"):
            response = with_completeness(with_section_quality(response), update_status=False)
        report_basemap = await _timed("report_basemap", prefetch_report_basemap(response, parcel_geometry))
        saved = await _timed(
            "save_analysis",
            asyncio.to_thread(
                save_analysis,
                response,
                parcel_identifier,
                parcel_geometry,
                db,
                context_result=context,
                report_basemap=report_basemap,
                database_status="waiting_for_zone_symbol",
                pending_uchwala_url=discovery.uchwala_url,
                pending_plan_id=discovery.plan_id,
                pending_zone_symbol_candidates=discovery.candidate_zone_symbols,
                pending_document=pending_document,
            ),
        )
        # ``pending_document`` jest ładowany leniwie — zapytanie także w wątku.
        manual_zone_context = await asyncio.to_thread(build_manual_zone_context, saved)
        response = response.model_copy(
            update={
                "analysis_id": saved.id,
                "manual_zone_context": manual_zone_context,
            }
        )
        _log_completion(started, parcel_identifier, response)
        return response

    # Jeden budżet modelu na analizę (PV3-14), wspólny dla wszystkich dokumentów aktów.
    llm_budget = new_analysis_llm_budget(started=started)  # termin liczony od startu analizy
    general_provisions: list[MpzpActGeneralProvisions] = []
    if has_vector_zones:
        assert vector is not None
        mpzp_zones, mpzp_warnings, mpzp_sources, parser_status = await _timed(
            "mpzp_zones_total",
            _analyze_mpzp_vector_zones(
                vector, discovery, parcel_identifier, db, llm_budget=llm_budget, general=general_provisions
            ),
        )
    else:
        mpzp_zones, mpzp_warnings, mpzp_sources, parser_status = await _timed(
            "mpzp_zones_total",
            _analyze_mpzp_best_effort(
                discovery,
                metrics.area_sqm,
                parcel_identifier,
                db,
                llm_budget=llm_budget,
                candidate=candidate,
                general=general_provisions,
            ),
        )
        if mpzp_zones:
            mpzp_zones = [cap_fallback_zone(zone, assignment_method="document_candidate") for zone in mpzp_zones]
            mpzp_sources = [
                source.model_copy(
                    update={
                        "confidence": min(source.confidence, 0.5),
                        "manual_review_required": True,
                    }
                )
                for source in mpzp_sources
            ]
            mpzp_warnings.append(
                WarningMessage(
                    code="MPZP_VECTOR_UNAVAILABLE",
                    message=(
                        "Brak wiarygodnego wektora wydzieleń MPZP dla działki. "
                        + (
                            "Symbol strefy pochodzi z usługi planów miasta, a parametry z dokumentu, "
                            if candidate.symbols_channel == "municipal_wfs"
                            else "Strefę przypisano z punktowego discovery i dokumentu, "
                        )
                        + "z obniżoną pewnością — wymaga weryfikacji."
                    ),
                    severity="warning",
                    source_name="mpzp",
                )
            )
    warnings.extend(mpzp_warnings)
    publish_partial(
        "mpzp",
        lambda: {
            "mpzp_zones": [zone.model_dump(mode="json") for zone in mpzp_zones],
            "mpzp_acts": [act.model_dump(mode="json") for act in mpzp_acts],
            "mpzp_general_provisions": [group.model_dump(mode="json") for group in general_provisions],
        },
    )
    sources.extend(mpzp_sources)
    pog, scenario_warnings = _apply_pog_scenario(
        pog, ouz_status, mpzp_zones, as_of=mpzp_as_of, parcel_area_sqm=metrics.area_sqm
    )
    pog = with_presentation_style(pog)
    publish_partial("pog", lambda: {"pog": pog.model_dump(mode="json")})
    warnings.extend(scenario_warnings)
    response = AnalyzeResponse(
        # Status nagłówkowy wynika z kompletności sekcji (AU-104, ADR-022) i jest ustawiany niżej.
        status="partial",
        analyzed_at=datetime.now(timezone.utc),
        parcel=parcel_response,
        mpzp_zones=mpzp_zones,
        area_composition=_area_composition(lookup, mpzp_zones, pog),
        mpzp_discovery=mpzp_discovery,
        mpzp_acts=mpzp_acts,
        mpzp_general_provisions=general_provisions,
        mpzp_status=_mpzp_status_safely(
            resolution,
            has_zones=any(zone.assignment_method == "vector_intersection" for zone in mpzp_zones),
            manual_zone_required=False,
            municipal=municipal_section,
        ),
        pog=pog,
        infrastructure=infrastructure,
        utilities_preview=utilities_preview,
        risks=risks,
        risk_sections=risk_sections,
        terrain=terrain,
        land_cover=land_cover,
        egib=egib,
        **optional_contexts.fields(),
        road_context=road_context,
        neighbour_buildings=neighbour_buildings,
        power_lines=power_lines,
        heritage=heritage,
        buildable_area_sqm=buildable_area_sqm,
        manual_zone_required=False,
        warnings=warnings,
        sources=_unique_sources(
            [
                *sources,
                *terrain_sources(terrain),
                *bdot_sources(road_context, neighbour_buildings),
                *power_lines_sources(power_lines),
                *heritage_sources(heritage),
                *([land_cover.source] if land_cover.source else []),
                *secondary_release_sources(land_cover),
                *optional_contexts.sources(),
            ]
        ),
    )
    with stage("quality_completeness"):
        response = with_completeness(with_section_quality(response))
    report_basemap = await _timed("report_basemap", prefetch_report_basemap(response, parcel_geometry))
    saved = await _timed(
        "save_analysis",
        asyncio.to_thread(
            save_analysis,
            response,
            parcel_identifier,
            parcel_geometry,
            db,
            context_result=context,
            report_basemap=report_basemap,
        ),
    )
    response = response.model_copy(update={"analysis_id": saved.id})
    if parser_status is not None:
        log_analysis_event(
            "mpzp_parser_complete",
            parcel_identifier=parcel_identifier,
            parser_status=parser_status,
        )
    _log_completion(started, parcel_identifier, response)
    return response


async def _analyze_egib_safely(lookup: ParcelLookupResult, parcel_area_sqm: float) -> EgibResult:
    """Sekcja EGiB per działka; wielokąt użytkownika nie jest działką, a błąd sekcji to ``unknown``, nie „brak danych”."""
    try:
        composition = lookup.composition
        if composition is not None and composition.kind == "polygon":
            return not_applicable_egib()
        parcels = (
            [ParcelRef(part.parcel_identifier or part.label, part.area_sqm) for part in composition.parts]
            if composition is not None
            else [ParcelRef(lookup.parcel_identifier, parcel_area_sqm)]
        )
        return build_egib_result(await asyncio.to_thread(analyze_egib_section, parcels))
    except Exception as exc:  # noqa: BLE001 - sekcja pomocnicza nie może przerwać analizy
        log_analysis_event("section_error", section="egib", status=type(exc).__name__)
        return missing_egib("unknown", "UNEXPECTED_ERROR")


def _area_warnings(lookup: ParcelLookupResult) -> list[WarningMessage]:
    """Uwagi o składzie terenu (nakładanie, rozłączne płaty, wielokąt użytkownika) jako ostrzeżenia informacyjne."""
    if lookup.composition is None:
        return []
    return [
        WarningMessage(code="AREA_COMPOSITION", message=note, severity="info", source_name="area")
        for note in lookup.composition.warnings
    ]


def _area_composition(
    lookup: ParcelLookupResult, mpzp_zones: list[MpzpZoneResult], pog: PogResult | None
) -> AreaComposition | None:
    """Skład terenu z rozbiciem stref na części; błąd rozbicia zostawia skład bez rozbicia (warstwy ``unknown``)."""
    if lookup.composition is None:
        return None
    try:
        return with_part_breakdown(lookup.composition, lookup.part_geometries, mpzp_zones, pog)
    except Exception as exc:  # noqa: BLE001 - rozbicie jest sekcją pomocniczą, nie może przerwać analizy
        log_analysis_event("section_error", section="area_composition", status=type(exc).__name__)
        return lookup.composition


def _resolve_mpzp_acts_safely(
    discovery: MpzpDiscoveryResult | None,
    ru_channel: RuChannelResult,
    parcel_geometry: BaseGeometry,
) -> MpzpActsResolution:
    """Scalenie kanałów MPZP; wyjątek daje wynik „nie ustalono”, a nie surowy błąd 500 (AU-101)."""
    try:
        return resolve_mpzp_acts(discovery, ru_channel, parcel=parcel_geometry)
    except Exception as exc:  # noqa: BLE001 - błąd scalenia nie może zatrzymać analizy
        log_analysis_event("section_error", section="mpzp_acts", status=type(exc).__name__)
        return unresolved_resolution(parcel_geometry)


def _acts_contract_safely(resolution: MpzpActsResolution) -> list[MpzpActResult] | None:
    """Akty w kształcie kontraktu; ``None`` = nie udało się ich zbudować (to nie jest „brak aktów”)."""
    try:
        return acts_to_contract(resolution)
    except Exception as exc:  # noqa: BLE001
        log_analysis_event("section_error", section="mpzp_acts_contract", status=type(exc).__name__)
        return None


def _mpzp_status_safely(
    resolution: MpzpActsResolution,
    *,
    has_zones: bool,
    manual_zone_required: bool,
    municipal: MpzpMunicipalSymbols | None = None,
) -> MpzpStatus:
    """Stan MPZP; przy błędzie obliczenia jawne ``unknown`` — nigdy „nie znaleziono planu”."""
    try:
        status = build_mpzp_status(resolution, has_zones=has_zones, manual_zone_required=manual_zone_required)
    except Exception as exc:  # noqa: BLE001
        log_analysis_event("section_error", section="mpzp_status", status=type(exc).__name__)
        status = build_mpzp_status(unresolved_resolution(resolution.parcel), has_zones=False, manual_zone_required=False)
    return status if municipal is None else status.model_copy(update={"municipal_symbols": municipal})


def _discovery_with_candidate(
    discovery: MpzpDiscoveryResult | None, candidate: DocumentCandidate
) -> MpzpDiscoveryResult | None:
    """Gdy łańcuch aktów wskazał akt z tekstem właściwym, dalej używany jest jego adres, numer i symbole.

    Adres pochodzi z RU, a z KIMPZP dopiero gdy RU go nie ma (ADR-036). Bez rozstrzygnięcia (kilka aktów bez
    jawnego sygnału, brak aktu) odkrycie zostaje bez zmian i dokument nie jest wybierany po cichu.
    """
    if discovery is None or candidate.act is None:
        return discovery
    updated = replace(
        discovery,
        plan_id=candidate.plan_id,
        uchwala_url=candidate.url,
        candidate_zone_symbols=list(candidate.symbols),
        multiple_acts_at_point=False,
        multiple_acts_on_parcel=False,
        reason_codes=[code for code in discovery.reason_codes if code != "MPZP_MULTIPLE_ACTS_AT_POINT"],
    )
    return discovery if updated == discovery else updated


def _discovery_with_selected_act(
    discovery: MpzpDiscoveryResult | None, resolution: MpzpActsResolution
) -> MpzpDiscoveryResult | None:
    """Odkrycie po wyborze aktu z wyniku scalenia kanałów (patrz ``_discovery_with_candidate``)."""
    return _discovery_with_candidate(discovery, select_document_candidate(resolution))


async def _analyze_context_safely(parcel_geometry: BaseGeometry) -> ContextResult:
    try:
        return await analyze_context(parcel_geometry)
    except Exception as exc:
        log_analysis_event(
            "section_error",
            section="context",
            status=type(exc).__name__,
        )
        message = (
            "Nie udało się uruchomić analizy kontekstowej. Wszystkie sekcje "
            "KIUT, ISOK, GDOŚ i NMT wymagają ręcznej weryfikacji."
        )
        return ContextResult(
            kiut=ContextSectionResult(section="kiut", status="error", warnings=[message]),
            isok=ContextSectionResult(section="isok", status="error", warnings=[message]),
            gdos=ContextSectionResult(section="gdos", status="error", warnings=[message]),
            nmt=ContextSectionResult(section="nmt", status="error", warnings=[message]),
        )


async def _analyze_terrain_relief_safely(
    parcel_geometry: BaseGeometry,
) -> ReliefOutcome | None:
    """Pochodne rastra NMT (BK-302); ``None``, gdy funkcja jest wyłączona.

    Sekcja jest informacyjna — każdy błąd kończy się jawnym statusem
    ``unavailable`` z provenance próby i nigdy nie przerywa analizy.
    """
    if not settings.terrain_relief_enabled:
        return None
    try:
        return await analyze_terrain_relief(parcel_geometry)
    except Exception as exc:
        log_analysis_event(
            "section_error",
            section="terrain_relief",
            status=type(exc).__name__,
        )
        return ReliefOutcome(
            status="unavailable",
            reason_code=REASON_UNEXPECTED_ERROR,
            provenance=Provenance(
                source_id="nmt_wcs",
                fetched_at=datetime.now(timezone.utc),
                operation="WCS:GetCoverage",
                complete=False,
                error_code=type(exc).__name__,
            ),
            warnings=("Wystąpił nieoczekiwany błąd analizy rastra NMT — spadku i ekspozycji nie policzono.",),
        )


def _analyze_bdot_context_safely(
    db: Session, parcel_geometry: BaseGeometry
) -> tuple[RoadContextResult, NeighbourBuildingsResult, PowerLinesResult]:
    """Droga, zabudowa sąsiednia i linie energetyczne z BDOT10k; żaden błąd nie przerywa analizy ani nie staje się „brakiem”."""
    buffers = list(settings.building_context_buffers_m)
    try:
        road = (
            build_road_context(analyze_road_context(db, parcel_geometry))
            if settings.road_context_enabled
            else disabled_road_context()
        )
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        log_analysis_event("section_error", section="road_context", status=type(exc).__name__)
        road = failed_road_context(type(exc).__name__)
    try:
        buildings = (
            build_neighbour_buildings(analyze_building_context(db, parcel_geometry))
            if settings.building_context_enabled
            else disabled_neighbour_buildings(buffers)
        )
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        log_analysis_event("section_error", section="neighbour_buildings", status=type(exc).__name__)
        buildings = failed_neighbour_buildings(type(exc).__name__, buffers)
    try:
        power_lines = (
            build_power_lines(analyze_power_lines(db, parcel_geometry))
            if settings.power_lines_enabled
            else disabled_power_lines()
        )
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        log_analysis_event("section_error", section="power_lines", status=type(exc).__name__)
        power_lines = failed_power_lines(type(exc).__name__)
    return road, buildings, power_lines


def _analyze_special_zones_local_safely(
    db: Session, parcel_geometry: BaseGeometry, parcel_identifier: str | None, polygon: bool
) -> tuple[CemeteriesOutcome | None, SpaOutcome | None]:
    """Cmentarze i rejestr uzdrowisk; wyjątek to ``None`` (sekcja zgłosi ``unknown``), nigdy „brak cmentarza”."""
    if not settings.special_zones_enabled:
        return None, None
    try:
        cemeteries: CemeteriesOutcome | None = analyze_special_zones_cemeteries_section(db, parcel_geometry)
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        log_analysis_event("section_error", section="special_zones_cemeteries", status=type(exc).__name__)
        cemeteries = None
    try:
        spa: SpaOutcome | None = analyze_special_zones_spa_section(None if polygon else parcel_identifier)
    except Exception as exc:  # noqa: BLE001
        log_analysis_event("section_error", section="special_zones_spa", status=type(exc).__name__)
        spa = None
    return cemeteries, spa


async def _analyze_heritage_safely(parcel_geometry: BaseGeometry) -> HeritageResult:
    """Zabytki i ochrona archeologiczna (NID, #314); żaden błąd nie przerywa analizy ani nie staje się „brakiem zabytków”."""
    if not settings.heritage_enabled:
        return disabled_heritage()
    try:
        return build_heritage(await analyze_heritage_section(parcel_geometry))
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        log_analysis_event("section_error", section="heritage", status=type(exc).__name__)
        return failed_heritage(type(exc).__name__)


async def _check_kiut_coverage_safely(
    parcel_geometry: BaseGeometry,
    county_teryt: str | None,
) -> UtilitiesPreviewResult:
    try:
        return await check_kiut_coverage_for_geometry(
            parcel_geometry,
            county_teryt=county_teryt,
        )
    except Exception as exc:
        # Pokrycie jest sekcją prezentacyjną. Błąd konfiguracji lub parsera nie
        # może przerwać analizy i nigdy nie może być przedstawiony jako brak
        # publikacji danych przez powiat.
        log_analysis_event(
            "section_error",
            section="kiut_coverage",
            status=type(exc).__name__,
        )
        return unknown_kiut_coverage_result()


def _expected_number(document_url: str, resolution_number: str | None) -> dict[str, str]:
    """Adres repozytorium RU wskazuje dokument przez identyfikator, więc fetcher sprawdza numer uchwały (ADR-077)."""
    if resolution_number and ru_repository_document_id(document_url):
        return {"expected_number": resolution_number}
    return {}


def _document_error_detail(exc: Exception) -> str:
    """Powód i adres do ręcznego otwarcia — tylko z wyjątków, których komunikat jest napisany dla użytkownika."""
    return f" {exc}" if isinstance(exc, (MpzpRuRepositoryError, MpzpDocumentShellError)) else ""


async def _pin_pending_document(
    document_url: str | None,
    parcel_identifier: str,
    resolution_number: str | None = None,
) -> tuple[DocumentBlob | None, list[WarningMessage]]:
    """Pobiera uchwałę w chwili wstrzymania, aby resume nie sięgało do sieci.

    Przypięty artefakt (bajty + SHA-256 + wersja dokumentu) jest jedynym
    wejściem parsera przy wznowieniu, więc inna uchwała opublikowana później
    pod tym samym URL nie zmieni wyniku (BK-204). Błąd pobrania nie blokuje
    wstrzymania — zostaje jawnie opisany, a parametry pozostaną nieustalone.
    """
    if not document_url:
        return None, []
    try:
        return await fetch_mpzp_document(document_url, **_expected_number(document_url, resolution_number)), []
    except Exception as exc:
        log_analysis_event(
            "section_error",
            section="mpzp_pending_document",
            status=type(exc).__name__,
            parcel_identifier=parcel_identifier,
        )
        return None, [
            WarningMessage(
                code="MPZP_PENDING_DOCUMENT_UNAVAILABLE",
                message=(
                    "Nie udało się pobrać i przypiąć dokumentu uchwały przy "
                    "wstrzymaniu analizy. Po podaniu symbolu parametry strefy "
                    "pozostaną nieustalone; system nie pobierze dokumentu ponownie."
                    + _document_error_detail(exc)
                ),
                severity="warning",
                source_name="mpzp",
            )
        ]


async def _discover_mpzp_safely(
    parcel_geometry: BaseGeometry,
) -> tuple[MpzpDiscoveryResult | None, list[WarningMessage]]:
    try:
        discovery = await discover_mpzp(parcel_geometry)
    except Exception as exc:
        log_analysis_event(
            "section_error",
            section="mpzp_discovery",
            status=type(exc).__name__,
        )
        return None, [
            WarningMessage(
                code="MPZP_DISCOVERY_ERROR",
                message=("Nie udało się rozpoznać MPZP dla działki. Sekcja wymaga ręcznej weryfikacji."),
                severity="error",
                source_name="mpzp",
            )
        ]
    coded = [
        WarningMessage(
            code=issue.code,
            message=issue.message,
            severity=issue.severity,
            source_name="mpzp",
        )
        for issue in discovery.issues
    ]
    return discovery, [*coded, *warnings_from_domain_messages("mpzp", discovery.warnings)]


def _assess_mpzp_vectors_safely(
    db: Session,
    parcel_geometry: BaseGeometry,
    as_of: datetime,
) -> tuple[VectorZoneAssessment | None, list[WarningMessage]]:
    """Przecięcia pełnego obrysu działki z wersjonowanymi wydzieleniami MPZP."""
    # Zapytanie dostaje geometrię naprawioną (make_valid); ostrzeżenie o
    # naprawie dokłada ``assess_vector_zones`` na podstawie oryginału.
    query_geometry = parcel_geometry if parcel_geometry.is_valid else make_valid(parcel_geometry)
    try:
        rows = find_mpzp_zone_intersections(db, GeometryPayload(query_geometry.wkt), as_of=as_of)
    except Exception as exc:
        db.rollback()
        log_analysis_event("section_error", section="mpzp_vector", status=type(exc).__name__)
        return None, [
            WarningMessage(
                code="MPZP_VECTOR_QUERY_FAILED",
                message=(
                    "Nie udało się odczytać lokalnych wydzieleń MPZP; użyto ścieżki zastępczej z obniżoną pewnością."
                ),
                severity="warning",
                source_name="mpzp",
            )
        ]
    if not rows:
        return None, []
    assessment = assess_vector_zones(parcel_geometry, rows)
    return assessment, list(assessment.warnings)


async def _parse_document_with_audit(
    document_url: str,
    zone_symbols: list[str],
    *,
    planning_act_identifier: str,
    act_version: str | None,
    parcel_identifier: str,
    db: Session,
    llm_budget: BudgetTracker | None = None,
    index_act: MpzpActRecord | None = None,
) -> tuple[
    MpzpParseResult | None,
    SourceMetadata | None,
    DocumentEvidenceContext,
    list[WarningMessage],
]:
    """Pobiera i parsuje uchwałę dla dokładnych symboli oraz zapisuje audyt.

    Zapis stron i jednostek redakcyjnych daje cytowalny dowód każdej wartości;
    odczyt historyczny analizy korzysta z tego audytu i snapshotu, nie z
    ponownego pobrania dokumentu. Gdy włączony jest indeks offline (MP-06) i akt ma w nim aktywną wersję,
    wynik pochodzi z indeksu (bez pobierania i parsowania); akt spoza indeksu idzie dotychczasowym torem i trafia do kolejki.
    """
    if settings.mpzp_index_enabled and db is not None:
        served = await _serve_from_index(
            db, document_url, zone_symbols, planning_act_identifier, act_version, parcel_identifier, index_act
        )
        if served is not None:
            return served
    try:
        expected = _expected_number(document_url, index_act.resolution_number if index_act else None)
        document = await _timed("mpzp_document_fetch", fetch_mpzp_document(document_url, **expected))
        # ``mpzp_parse`` obejmuje OCR (``mpzp_ocr``), warstwę tekstową, segmentację i ewentualny model; parsowanie bez OCR = różnica.
        parsed = await _timed(
            "mpzp_parse",
            parse_mpzp_document(
                document, zone_symbols, _ocr_provider_for_request(), **build_mpzp_parser_options(budget=llm_budget).kwargs()
            ),
        )
    except Exception as exc:
        log_analysis_event(
            "section_error",
            section="mpzp_document",
            status=type(exc).__name__,
            parcel_identifier=parcel_identifier,
        )
        return (
            None,
            None,
            DocumentEvidenceContext(act_version=act_version),
            [
                WarningMessage(
                    code="MPZP_DOCUMENT_UNAVAILABLE",
                    message=(
                        "Nie udało się bezpiecznie pobrać dokumentu MPZP. Pozostałe sekcje analizy są dostępne."
                        + _document_error_detail(exc)
                    ),
                    severity="warning",
                    source_name="mpzp",
                )
            ],
        )

    warnings = [
        WarningMessage(
            code=warning.code,
            message=warning.message,
            severity=warning.severity,
            source_name="mpzp",
        )
        for warning in parsed.warnings
    ]
    snapshot = None
    try:
        snapshot = await _timed(
            "mpzp_parser_audit_persist",
            asyncio.to_thread(
                persist_parser_audit,
                db,
                planning_act_identifier=planning_act_identifier,
                document=document,
                parse_result=parsed,
            ),
        )
    except Exception as exc:
        # Brak zapisu nie może wyglądać jak sukces: wycofujemy niedokończony
        # lineage i dokładamy jawny warning do częściowego wyniku analizy.
        await asyncio.to_thread(db.rollback)
        log_analysis_event(
            "section_error",
            section="mpzp_document_persistence",
            status=type(exc).__name__,
            parcel_identifier=parcel_identifier,
        )
        warnings.append(
            WarningMessage(
                code="MPZP_DOCUMENT_PERSISTENCE_FAILED",
                message=(
                    "Tekst dokumentu został przeanalizowany, ale nie udało się "
                    "zapisać jego cytowalnej struktury. Wynik wymaga ręcznej "
                    "weryfikacji."
                ),
                severity="error",
                source_name="mpzp",
            )
        )
    evidence = DocumentEvidenceContext(
        document_version_id=getattr(snapshot, "document_version_id", None),
        act_version=act_version,
        legal_units=legal_unit_evidence_from_snapshot(snapshot),
    )
    return parsed, document.source_metadata, evidence, warnings


async def _serve_from_index(
    db: Session,
    document_url: str,
    zone_symbols: list[str],
    planning_act_identifier: str,
    act_version: str | None,
    parcel_identifier: str,
    index_act: MpzpActRecord | None,
) -> tuple[MpzpParseResult | None, SourceMetadata | None, DocumentEvidenceContext, list[WarningMessage]] | None:
    """Sekcja MPZP z indeksu offline albo ``None`` (pudło: tor w żądaniu + wpis do kolejki). Błąd indeksu nigdy nie psuje analizy."""
    spec = spec_from_analysis(
        act_key=planning_act_identifier,
        document_url=document_url,
        parcel_identifier=parcel_identifier,
        symbols=zone_symbols,
        act=index_act,
    )
    try:
        read = await _timed("mpzp_index_lookup", asyncio.to_thread(serve_or_enqueue, db, spec, zone_symbols))
    except Exception as exc:
        await asyncio.to_thread(db.rollback)
        log_analysis_event("section_error", section="mpzp_index", status=type(exc).__name__, parcel_identifier=parcel_identifier)
        return None
    if read is None:
        return None
    evidence = DocumentEvidenceContext(act_version=act_version, index_info=read.info)
    return read.parsed, read.source, evidence, list(read.warnings)


def _attach_zone_contract(
    zone: MpzpZoneResult, parser_zone: Any, context: ZoneContractContext, evidence: DocumentEvidenceContext
) -> MpzpZoneResult:
    """``attach_zone_contract`` + pochodzenie z indeksu (``index_ref``), gdy odczyt pochodzi z indeksu offline."""
    attached = attach_zone_contract(zone, parser_zone, context)
    return annotate_zone_with_index(attached, evidence.index_info) if evidence.index_info is not None else attached


def _attach_absent_contract(zones: list[MpzpZoneResult], indexes: list[int], reason: str) -> None:
    """Strefy bez odczytu uchwały dostają jawny powód braku parametrów (``not_checked``), nie same ``null``."""
    for index in indexes:
        if zones[index].touches_boundary:
            continue
        zones[index] = attach_zone_contract(zones[index], None, ZoneContractContext(absent_reason=reason))


async def _analyze_mpzp_vector_zones(
    vector: VectorZoneAssessment,
    discovery: MpzpDiscoveryResult | None,
    parcel_identifier: str,
    db: Session,
    llm_budget: BudgetTracker | None = None,
    general: list[MpzpActGeneralProvisions] | None = None,
) -> tuple[list[MpzpZoneResult], list[WarningMessage], list[SourceMetadata], str | None]:
    """Parametry uchwały dla stref wyznaczonych geometrią (BK-202 → BK-203).

    Symbole stref z wektora są wejściem parsera — osobno dla każdego aktu i
    wersji. Parametr trafia wyłącznie do strefy o identycznym symbolu w tym
    samym akcie. Brak dokumentu zostawia parametry ``null`` z ostrzeżeniem.
    """
    zones = list(vector.zones)
    warnings: list[WarningMessage] = []
    sources: list[SourceMetadata] = [zone.source for zone in vector.positive_zones]
    statuses: list[str] = []
    groups: dict[tuple[str, str | None], list[int]] = {}
    for index, zone in enumerate(zones):
        if zone.touches_boundary:
            continue
        groups.setdefault((zone.act_identifier or "", zone.act_version), []).append(index)

    for (act_identifier, act_version), indexes in groups.items():
        document_url = zones[indexes[0]].document_url
        from_discovery = False
        if not document_url and len(groups) == 1 and discovery and discovery.uchwala_url:
            document_url = discovery.uchwala_url
            from_discovery = True
        if not document_url:
            warnings.append(
                WarningMessage(
                    code="MPZP_ACT_DOCUMENT_MISSING",
                    message=(
                        f"Brak dokumentu uchwały dla planu {act_identifier}; "
                        "parametry stref pozostają nieustalone (null)."
                    ),
                    severity="warning",
                    source_name="mpzp",
                )
            )
            _attach_absent_contract(zones, indexes, REASON_DOCUMENT_UNAVAILABLE)
            continue
        symbols = sorted({zones[index].zone_symbol for index in indexes})
        parsed, document_source, evidence, parse_warnings = await _parse_document_with_audit(
            document_url,
            symbols,
            planning_act_identifier=act_identifier,
            act_version=act_version,
            parcel_identifier=parcel_identifier,
            db=db,
            llm_budget=llm_budget,
        )
        warnings.extend(parse_warnings)
        if parsed is None:
            _attach_absent_contract(zones, indexes, REASON_DOCUMENT_UNAVAILABLE)
            continue
        statuses.append(parsed.status)
        if general is not None and (group := general_provisions_group(
            parsed, evidence, act_identifier=act_identifier or None, act_version=act_version, document_url=document_url
        )):
            general.append(group)
        if document_source is not None:
            sources.append(
                document_source.model_copy(update={"manual_review_required": True})
                if from_discovery
                else document_source
            )
        if from_discovery:
            warnings.append(
                WarningMessage(
                    code="MPZP_DOCUMENT_FROM_DISCOVERY",
                    message=(
                        "Dokument uchwały wskazało punktowe discovery, a nie wersja "
                        "aktu z wektora. Powiązanie wymaga weryfikacji."
                    ),
                    severity="warning",
                    source_name="mpzp",
                )
            )
        parser_zones = {zone.zone_symbol: zone for zone in parsed.zones}
        parse_ctx = parse_context(parsed.warnings)
        for index in indexes:
            parser_zone = parser_zones.get(zones[index].zone_symbol)
            zone_ctx = parse_ctx.for_zone(zones[index].zone_symbol, force_manual_review=from_discovery)
            if parser_zone is None or not parser_zone.parameters:
                zones[index] = _attach_zone_contract(zones[index], parser_zone, zone_ctx, evidence)
                warnings.append(
                    WarningMessage(
                        code="MPZP_ZONE_PARAMETERS_NOT_FOUND",
                        message=(f"Nie znaleziono parametrów strefy {zones[index].zone_symbol} w dokumencie uchwały."),
                        severity="warning",
                        source_name="mpzp",
                    )
                )
                continue
            updated, _skipped, conflicts = apply_parser_zone(zones[index], parser_zone, evidence)
            if from_discovery:
                updated = updated.model_copy(update={"manual_review_required": True})
            zones[index] = _attach_zone_contract(updated, parser_zone, zone_ctx, evidence)
            for field_name in conflicts:
                warnings.append(
                    WarningMessage(
                        code="MPZP_PARAMETER_CONFLICT",
                        message=(
                            f"Strefa {updated.zone_symbol}: parametr {field_name} ma "
                            "sprzeczne wartości w uchwale; żadna nie została wybrana "
                            "automatycznie."
                        ),
                        severity="warning",
                        source_name="mpzp",
                    )
                )
    parser_status = (
        "complete"
        if statuses and all(status == "complete" for status in statuses)
        else (statuses[0] if statuses else None)
    )
    return zones, warnings, sources, parser_status


def _not_found_warning() -> WarningMessage:
    return WarningMessage(
        code="MPZP_NOT_FOUND",
        message=("Nie znaleziono danych MPZP pozwalających przypisać strefę do działki."),
        severity="warning",
        source_name="mpzp",
    )


def _without_amendment_warning_when_applied(warnings: list[WarningMessage]) -> list[WarningMessage]:
    """Odczyt z indeksu, który przeczytał wszystkie uchwały zmieniające (MP-18), zdejmuje ``MPZP_ACT_TEXT_MAY_BE_AMENDED``."""
    if not any(item.code == INDEX_AMENDMENTS_APPLIED for item in warnings):
        return warnings
    return [item for item in warnings if item.code != MPZP_ACT_TEXT_MAY_BE_AMENDED]


def _candidate_warnings(candidate: DocumentCandidate) -> list[WarningMessage]:
    """Ostrzeżenia toru dokumentu (kod + wyjaśnienie) w kształcie odpowiedzi API."""
    return [
        WarningMessage(code=item.code, message=item.message, severity=item.severity, source_name="mpzp")
        for item in candidate.warnings()
    ]


async def _analyze_mpzp_best_effort(
    discovery: MpzpDiscoveryResult | None,
    parcel_area_sqm: float,
    parcel_identifier: str,
    db: Session,
    llm_budget: BudgetTracker | None = None,
    candidate: DocumentCandidate | None = None,
    general: list[MpzpActGeneralProvisions] | None = None,
) -> tuple[
    list[MpzpZoneResult],
    list[WarningMessage],
    list[SourceMetadata],
    str | None,
]:
    """Strefa z dokumentu wskazanego przez kanały aktów, gdy brak wektora (MP-05, ADR-036).

    ``candidate`` pochodzi z ``select_document_candidate`` (RU, potem KIMPZP). Bez niego kandydat jest wyznaczany
    wyłącznie z odkrycia KIMPZP. Każde zatrzymanie toru ma kod: brak aktu (stan MPZP), łańcuch aktów bez
    rozstrzygnięcia, brak dokumentu albo dokument bez symbolu strefy.
    """
    if candidate is None:
        if discovery is None:
            return [], [_not_found_warning()], [], None
        candidate = select_document_candidate(resolve_mpzp_acts(discovery, RuChannelResult(queried=False)))
    if candidate.outcome == "no_act":
        if candidate.gate_code == MPZP_NO_ACT_AT_PARCEL:
            return [], [_not_found_warning()], [], None
        # Brak usługi, błąd źródła i nierozpoznana odpowiedź mają własne kody ze stanu MPZP i z discovery —
        # to nie jest „nie znaleziono planu”; akty bez mocy mają własne ostrzeżenie.
        return [], _candidate_warnings(candidate), [], None
    if not candidate.ready:
        return [], _candidate_warnings(candidate), [], None
    assert candidate.url is not None
    confidence = discovery.source_metadata.confidence if discovery is not None else 0.5

    parsed, document_source, evidence, warnings = await _parse_document_with_audit(
        candidate.url,
        list(candidate.symbols),
        planning_act_identifier=bounded_act_identifier(candidate.plan_id, candidate.url),
        act_version=None,
        parcel_identifier=parcel_identifier,
        db=db,
        llm_budget=llm_budget,
        index_act=candidate.act,
    )
    warnings = _without_amendment_warning_when_applied([*_candidate_warnings(candidate), *warnings])
    if parsed is None or document_source is None:
        return [], warnings, [], None
    if general is not None and (group := general_provisions_group(
        parsed,
        evidence,
        act_identifier=candidate.plan_id,
        resolution_number=candidate.act.resolution_number if candidate.act else None,
        document_url=candidate.url,
    )):
        general.append(group)

    # Sam dokument może być wiarygodny, ale przypisanie kandydata strefy nadal
    # pochodzi z odkrycia kanałów (symbol z KIMPZP), nie z lokalnego przecięcia wektorowego.
    zone_source = document_source.model_copy(
        update={
            "confidence": min(document_source.confidence, confidence),
            "manual_review_required": True,
        }
    )
    zones: list[MpzpZoneResult] = []
    parse_ctx = parse_context(parsed.warnings)
    for parser_zone in parsed.zones:
        if evidence.index_info is not None and candidate.symbols and not any(
            same_zone_symbol(symbol, parser_zone.zone_symbol) for symbol in candidate.symbols
        ):
            continue  # indeks niesie wszystkie strefy aktu; parser w żądaniu zwraca tylko symbole kandydata
        # Parametry bez płaskiego odpowiednika zostają w ``parameters``; stan i ustalenia opisowe niesie kontrakt
        # strefy (ADR-035), dlatego nie ma już ostrzeżenia ``MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT``.
        mapped, _skipped = map_parser_zone_to_analyze_response(
            parser_zone,
            parcel_area_sqm,
            zone_source,
            evidence=evidence,
        )
        zones.append(
            _attach_zone_contract(
                mapped,
                parser_zone,
                parse_ctx.for_zone(parser_zone.zone_symbol, force_manual_review=True),
                evidence,
            )
        )
    if not zones:
        warnings.append(
            WarningMessage(
                code="MPZP_PARSER_EMPTY",
                message="Parser dokumentu MPZP nie zwrócił żadnej strefy.",
                severity="warning",
                source_name="mpzp",
            )
        )
    return zones, warnings, [zone_source], parsed.status


def _map_context(
    context: ContextResult,
    parcel_geometry: BaseGeometry,
    technical_buildable_geometry: BaseGeometry,
) -> tuple[
    list[InfrastructureResult],
    list[RiskResult],
    list[WarningMessage],
    list[SourceMetadata],
    float,
]:
    warnings: list[WarningMessage] = []
    sources: list[SourceMetadata] = []
    for section in context.sections():
        # Znana luka źródła (KIUT bez potwierdzonego kontraktu) to informacja,
        # nie awaria — nie może wyglądać jak błąd przy każdej analizie.
        severity: Literal["warning", "error"] = (
            "error"
            if section.status in {"unavailable", "error"}
            and not (section.is_known_source_gap or section.informational)
            else "warning"
        )
        warnings.extend(
            warnings_from_domain_messages(
                section.section,
                section.warnings,
                severity=severity,
            )
        )
        # Provenance nieudanej próby (np. timeout NMT) jest zapisywane w sekcji
        # i rejestrze źródeł, ale nie wchodzi do źródeł oceniających status.
        if section.status == "available" and section.source_metadata is not None:
            sources.append(section.source_metadata)

    rules = load_network_rules()
    network_result = calculate_network_protection_zones(
        parcel=parcel_geometry,
        buildable_area=technical_buildable_geometry,
        networks=[
            NetworkGeometryInput(
                network_type=feature.network_type,
                geometry=feature.geometry,
                input_index=index,
            )
            for index, feature in enumerate(context.kiut.data)
        ],
        rules=rules,
    )
    warnings.extend(
        WarningMessage(
            code="NETWORK_PROTECTION_RULE_WARNING",
            message=message,
            severity="warning",
            source_name="kiut",
        )
        for message in network_result.warnings
    )
    if network_result.zones:
        warnings.append(
            WarningMessage(
                code="NETWORK_PROTECTION_APPROXIMATION",
                message=(
                    "Obszar zabudowy pomniejszono o konfigurowalne, techniczne "
                    "bufory sieci. Nie zastępują one uzgodnień z gestorami ani "
                    "wiążących stref kontrolowanych."
                ),
                severity="warning",
                source_name="kiut",
            )
        )
    infrastructure: list[InfrastructureResult] = []
    for index, feature in enumerate(context.kiut.data):
        rule = rules.get(feature.network_type)
        if rule is None:
            warnings.append(
                WarningMessage(
                    code="KIUT_NETWORK_RULE_MISSING",
                    message=(f"Brak jawnej reguły bufora dla sieci {feature.network_type!r}; wpis pominięto."),
                    severity="warning",
                    source_name="kiut",
                )
            )
            infrastructure.append(
                InfrastructureResult(
                    network_type=feature.network_type,
                    buffer_m=0.0,
                    zone_area_sqm=0.0,
                    rule_source=None,
                    rule_confidence=None,
                    rule_note="Brak skonfigurowanej reguły bufora.",
                    affects_buildable_area=False,
                    network_geometry_geojson=analysis_layer_geometry_to_geojson(
                        feature.geometry,
                        "network",
                        {
                            "network_type": feature.network_type,
                            "input_index": index,
                        },
                    ),
                    protection_zone_geojson=None,
                    source=feature.source_metadata,
                )
            )
            sources.append(feature.source_metadata)
            continue
        matching_zone = next(
            (zone for zone in network_result.zones if zone.input_index == index),
            None,
        )
        infrastructure.append(
            InfrastructureResult(
                network_type=feature.network_type,
                buffer_m=rule.default_buffer_m,
                zone_area_sqm=(matching_zone.zone_area_sqm if matching_zone is not None else 0.0),
                rule_source=(matching_zone.source if matching_zone is not None else rule.source),
                rule_confidence=(matching_zone.confidence if matching_zone is not None else rule.confidence),
                rule_note=(matching_zone.note if matching_zone is not None else rule.note),
                # Strefa reguły symulacyjnej (bez zweryfikowanej podstawy) jest tylko
                # przybliżeniem — nie pomniejsza obszaru zabudowy (BK-306).
                affects_buildable_area=(
                    matching_zone is not None
                    and matching_zone.affects_buildable_area
                    and matching_zone.zone_area_sqm > 0.0
                ),
                network_geometry_geojson=analysis_layer_geometry_to_geojson(
                    feature.geometry,
                    "network",
                    {
                        "network_type": feature.network_type,
                        "input_index": index,
                    },
                ),
                protection_zone_geojson=(
                    analysis_layer_geometry_to_geojson(
                        matching_zone.geometry,
                        "protection_zone",
                        {
                            "network_type": feature.network_type,
                            "buffer_m": matching_zone.buffer_m,
                            "rule_source": matching_zone.source,
                            "rule_confidence": matching_zone.confidence,
                        },
                    )
                    if matching_zone is not None
                    else None
                ),
                source=feature.source_metadata,
            )
        )
        sources.append(feature.source_metadata)

    # BK-303: obiekty ryzyka niosą wszystkie pola domenowe; opis jest tylko
    # prezentacją zbudowaną z tych pól.
    risks = [flood_risk_result(feature) for feature in context.isok.data]
    risks.extend(nature_risk_result(feature) for feature in context.gdos.data)
    return (
        infrastructure,
        risks,
        warnings,
        _unique_sources(sources),
        network_result.net_buildable_area_sqm,
    )


# Komunikaty dla kodów decyzji BK-106. Żaden nie opisuje braku geometrii ani
# pustej odpowiedzi jako braku planu.
_POG_STATUS_REASON_WARNINGS: dict[str, tuple[str, str]] = {
    "POG_STATUS_STALE": (
        "warning",
        "Źródło POG było niedostępne; pokazano ostatni potwierdzony status wraz z datą potwierdzenia.",
    ),
    "POG_SOURCE_UNAVAILABLE": (
        "error",
        "Źródło POG było niedostępne. Brak wyniku nie oznacza braku planu ani braku ograniczeń.",
    ),
    "POG_STATUS_NOT_OFFICIAL": (
        "warning",
        "Źródło nie podało urzędowego kodu statusu aktu; status prawny pozostaje nieustalony.",
    ),
    "POG_COVERAGE_PARTIAL": (
        "warning",
        "Dane przestrzenne POG są niepełne dla działki; brak strefy nie oznacza braku planu.",
    ),
    "POG_ACT_WITHOUT_PARCEL_FEATURES": (
        "warning",
        "Akt POG ma dane przestrzenne, ale żaden obiekt nie przecina działki; dane wymagają weryfikacji.",
    ),
    "POG_ACT_WITHOUT_SPATIAL_DATA": (
        "warning",
        "Akt POG istnieje w rejestrze, ale nie ma danych przestrzennych dla działki. Brak geometrii nie oznacza braku planu.",
    ),
    "POG_EMPTY_RESPONSE_NOT_ABSENCE": (
        "warning",
        "Źródło nie zwróciło obiektów POG. Pusta odpowiedź nie jest urzędowym potwierdzeniem braku planu.",
    ),
}
_LOCAL_ACT_PRIORITY: dict[str, int] = {
    "binding": 0,
    "project": 1,
    "in_progress": 2,
    "unknown": 3,
    "superseded": 4,
}


def _status_warnings(
    decision: PogStatusDecision, zone_shares_pct: Iterable[float] = ()
) -> list[WarningMessage]:
    warnings: list[WarningMessage] = []
    share_note = pog_zone_share_note_pl(zone_shares_pct)
    for code in decision.reasons:
        severity, message = _POG_STATUS_REASON_WARNINGS[code]
        if code == "POG_COVERAGE_PARTIAL" and share_note:
            message = f"{message} W tym wyniku {share_note}."
        warnings.append(
            WarningMessage(
                code=code,
                message=message,
                severity=severity,  # type: ignore[arg-type]
                source_name="pog",
            )
        )
    return warnings


async def _analyze_pog_best_effort(
    parcel_geometry: BaseGeometry,
    teryt: str | None,
    db: Session | None = None,
) -> tuple[
    PogResult,
    OuzStatusResult,
    list[WarningMessage],
    list[SourceMetadata],
]:
    """Rozstrzyga POG: lokalne wydanie → discovery RU → ostatnia potwierdzona.

    Status prawny, pokrycie i dostępność są ustalane wspólną tabelą decyzyjną
    BK-106. Brak potwierdzonego źródła daje ``unknown``/``unavailable``, a
    awaria źródła przy znanej wcześniejszej wartości — ``stale`` z datą. Żadna
    ścieżka nie zamienia braku danych na brak ograniczeń ani sukces analizy.
    """
    # Wydanie jest przypinane raz przed odczytem cech. Kolejne publikacje nie
    # zmieniają release_id ani SHA historycznego wyniku tej analizy.
    local_error = False
    if db is not None:
        try:
            local = await _timed("pog_local_release", asyncio.to_thread(_analyze_pog_local_release, db, parcel_geometry, teryt))
        except Exception as exc:
            log_analysis_event("section_error", section="pog_local_release", status=type(exc).__name__)
            local = None
            local_error = True
        if local is not None:
            return local

    try:
        discovery = await _timed(
            "pog_ru_discovery",
            discover_pog(
                parcel_geometry,
                PogGminaSources(teryt=teryt),
            ),
        )
    except Exception as exc:
        log_analysis_event(
            "section_error",
            section="pog_discovery",
            status=type(exc).__name__,
        )
        discovery = None

    local_warning = WarningMessage(
        code="POG_LOCAL_RELEASE_UNAVAILABLE" if local_error else "NO_LOCAL_RELEASE",
        message=(
            "Nie udało się sprawdzić lokalnego wydania POG."
            if local_error
            else "Brak lokalnych danych POG (≠ brak planu). Sprawdź pokrycie danych lub poproś o import gminy."
        ),
        severity="warning",
        source_name="pog",
    )
    if discovery is None or not discovery.source_responded:
        failure = await asyncio.to_thread(_pog_upstream_failure, parcel_geometry, teryt, db, discovery)
        failure[2].append(local_warning)
        # Wykaz RU (``pog_ru_catalog``) może wskazywać plan gminy mimo awarii discovery — import jest zlecany w tle.
        queued = await asyncio.to_thread(request_commune_import, db, teryt, discovery_found_act=False)
        if queued is not None:
            failure[2].append(queued.warning())
        return failure

    warnings = [*discovery.warnings, local_warning]
    sources = [discovery.source_metadata]
    parsed_date, date_warning = _parse_pog_date(discovery.uchwala_date)
    if date_warning is not None:
        warnings.append(date_warning)

    checked_at = discovery.source_metadata.fetched_at or datetime.now(timezone.utc)
    ouz_status = calculate_ouz_status(parcel_geometry, None)
    base_observation = PogStatusObservation(
        source_responded=True,
        checked_at=checked_at,
        raw_legal_status=discovery.raw_legal_status,
        legal_evidence=discovery.legal_evidence,
        act_found=discovery.act_found,
        act_has_spatial_data=discovery.preview_features_found > 0,
        # Discovery (WFS RU lub WMS gminy) wskazuje obecność obiektów na działce, ale nie jest
        # analizą powierzchniową stref (to wektory APP/GML z odnośnika), więc pokrycie z samego
        # discovery nigdy nie jest „available”.
        spatial_features_on_parcel=discovery.preview_features_found,
        zones_cover_parcel=False,
    )
    decision = resolve_pog_status(base_observation)
    pog = _pog_from_decision(decision, discovery, discovery.source_metadata)
    status_warnings = _status_warnings(decision)
    if discovery.legal_status == "binding" and discovery.links:
        try:
            vector_data = await _timed("pog_vector_fetch", fetch_pog_vector_data(discovery.links))
            analysis = analyze_pog_vectors(parcel_geometry, vector_data)
            if analysis.status != "analyzed":
                raise ValueError("Analiza wektorów POG nie została wykonana.")
            ouz_status = analysis.ouz_status
            decision = resolve_pog_status(
                PogStatusObservation(
                    source_responded=True,
                    checked_at=checked_at,
                    raw_legal_status=discovery.raw_legal_status,
                    legal_evidence=discovery.legal_evidence,
                    act_found=True,
                    act_has_spatial_data=True,
                    spatial_features_on_parcel=spatial_feature_count(analysis),
                    zones_cover_parcel=zones_cover_parcel(analysis),
                    response_complete=vector_data.status == "available",
                )
            )
            status_warnings = _status_warnings(decision)
            raw_attributes = _pog_raw_attributes(discovery, vector_data.app_metadata, analysis)
            vector_pog = to_pog_result(analysis, decision)
            pog = vector_pog.model_copy(
                update={
                    "uchwala_nr": discovery.uchwala_nr,
                    "uchwala_date": parsed_date,
                    "raw_attributes": raw_attributes,
                }
            )
            warnings.extend(analysis.warnings)
            warnings.extend(ouz_status.warnings)
            sources.append(analysis.source_metadata)
        except Exception as exc:
            # Adaptery POG są best-effort. Zachowujemy potwierdzony status aktu,
            # ale nie udajemy, że jego geometria została przeanalizowana.
            log_analysis_event(
                "section_error",
                section="pog_vector",
                status=type(exc).__name__,
            )
            warnings.append(
                WarningMessage(
                    code="POG_VECTOR_ANALYSIS_ERROR",
                    message=(
                        "Nie udało się przeanalizować danych wektorowych POG; "
                        "status aktu zachowano, a geometria wymaga weryfikacji."
                    ),
                    severity="error",
                    source_name="pog",
                )
            )
            warnings.extend(ouz_status.warnings)
    else:
        if discovery.legal_status == "binding":
            warnings.append(
                WarningMessage(
                    code="POG_VECTOR_LINK_MISSING",
                    message=(
                        "Discovery potwierdza obowiązujący POG, ale nie zwróciło "
                        "odnośnika do APP/GML potrzebnego do analizy powierzchniowej."
                    ),
                    severity="warning",
                    source_name="pog",
                )
            )
        warnings.extend(ouz_status.warnings)
    warnings.extend(status_warnings)

    if parsed_date is not None and pog.uchwala_date is None:
        pog = pog.model_copy(update={"uchwala_date": parsed_date})
    # Issue 300 / ADR-026: RU ma plan tej gminy, a lokalnego stanu brak → import w tle, jawnie w odpowiedzi.
    queued = await asyncio.to_thread(request_commune_import, db, teryt, discovery_found_act=bool(discovery.act_found))
    if queued is not None:
        warnings.append(queued.warning())
    return pog, ouz_status, warnings, _unique_sources(sources)


def _pog_upstream_failure(
    parcel_geometry: BaseGeometry,
    teryt: str | None,
    db: Session | None,
    discovery: PogDiscoveryResult | None,
) -> tuple[PogResult, OuzStatusResult, list[WarningMessage], list[SourceMetadata]]:
    """Awaria źródła: ostatnia potwierdzona wartość jako ``stale`` albo ``unknown``."""
    checked_at = datetime.now(timezone.utc)
    previous = _previous_confirmed_status(db, parcel_geometry, teryt)
    decision = resolve_pog_status(
        PogStatusObservation(
            source_responded=False,
            checked_at=checked_at,
            previous=previous,
        )
    )
    source = (
        discovery.source_metadata
        if discovery is not None
        else SourceMetadata(
            source_name="POG_DISCOVERY",
            source_url=None,
            fetched_at=checked_at,
            confidence=0.0,
            manual_review_required=True,
        )
    )
    ouz_status = calculate_ouz_status(parcel_geometry, None)
    warnings: list[WarningMessage] = (
        list(discovery.warnings)
        if discovery
        else [
            WarningMessage(
                code="POG_DISCOVERY_ERROR",
                message=(
                    "Nie udało się uruchomić discovery POG. Brak wyniku nie oznacza braku ograniczeń planistycznych."
                ),
                severity="error",
                source_name="pog",
            )
        ]
    )
    warnings.extend(ouz_status.warnings)
    warnings.extend(_status_warnings(decision))
    return (
        _pog_from_decision(decision, discovery, source),
        ouz_status,
        warnings,
        [source],
    )


def _previous_confirmed_status(
    db: Session | None,
    parcel_geometry: BaseGeometry,
    teryt: str | None,
) -> ConfirmedPogStatus | None:
    if db is None:
        return None
    try:
        row = last_confirmed_pog_status(db, GeometryPayload(parcel_geometry.wkt), teryt=teryt)
    except Exception as exc:
        log_analysis_event("section_error", section="pog_last_confirmed", status=type(exc).__name__)
        return None
    if row is None or row.get("status_confirmed_at") is None:
        return None
    raw = row.get("raw_legal_status")
    legal = canonical_legal_status(row.get("legal_status"))
    if legal == "unknown" or not is_official_status_code(raw):
        return None
    evidence = StatusEvidence(
        source_name="Rejestr Urbanistyczny (ostatnie potwierdzone wydanie)",
        source_id="pog_app",
        official=True,
        reference=(f"data_release:{row.get('data_release_id')};sha256:{row.get('content_hash')}"),
        raw_value=str(raw),
        confirmed_at=row["status_confirmed_at"],
    )
    return ConfirmedPogStatus(
        legal_status=legal,
        # Pokrycie działki nie zostało ponownie sprawdzone — zachowujemy tylko
        # potwierdzony status prawny aktu.
        coverage_status="unknown",
        confirmed_at=row["status_confirmed_at"],
        legal_evidence=evidence,
    )


def _analyze_pog_local_release(
    db: Session,
    parcel_geometry: BaseGeometry,
    teryt: str | None,
) -> tuple[PogResult, OuzStatusResult, list[WarningMessage], list[SourceMetadata]] | None:
    """Analiza z krajowego stanu POG (ADR-026); ``None`` gdy żaden aktywny akt nie obejmuje działki.

    Stan krajowy jest przypinany raz, przed odczytem cech: późniejsze importy innych gmin ani nowych wersji aktów
    nie zmieniają numeru stanu ani zestawu wersji użytych w tej analizie (zapisanych w ``pinned_act_versions``).
    """
    pinned_state = active_pog_state(db)
    if pinned_state is None:
        return None
    state_id = int(pinned_state["id"])
    parcel_payload = GeometryPayload(parcel_geometry.wkt)
    acts = find_pog_acts_for_parcel(db, parcel_payload, state_id=state_id, teryt=teryt)
    if not acts:
        return None
    acts.sort(
        key=lambda act: (
            _LOCAL_ACT_PRIORITY.get(canonical_legal_status(act.get("legal_status")), 9),
            -int(act.get("features_on_parcel") or 0),
            str(act.get("act_identifier")),
        )
    )
    primary = acts[0]
    rows = [
        row
        for row in load_pog_state_features(db, parcel_payload, state_id=state_id)
        if row.get("act_version_id") == primary["act_version_id"]
    ]
    pinned = {
        "id": primary["data_release_id"],
        "version_label": primary["release_label"],
        "content_hash": primary["artifact_sha256"],
        "fetched_at": primary.get("status_confirmed_at"),
    }
    release_id = int(pinned["id"])  # type: ignore[call-overload]
    pinned_versions = [
        PogPinnedActVersion(
            act_version_id=int(act["act_version_id"]),
            act_identifier=str(act["act_identifier"]),
            object_version_id=act.get("object_version_id"),
            content_hash=str(act["content_hash"]),
            legal_status=canonical_legal_status(act.get("legal_status")),
            data_release_id=int(act["data_release_id"]),
            artifact_sha256=act.get("artifact_sha256"),
        )
        for act in sorted(acts, key=lambda item: str(item["act_identifier"]))
    ]
    vector_data = _local_pog_vector_data(rows, pinned, primary)
    provenance = load_pog_act_provenance(db, int(primary["act_version_id"]))
    act_result = act_result_from_provenance(provenance) if provenance else None
    if act_result is not None and act_result.metadata is not None:
        metadata = act_result.metadata
        day = metadata.revision_date or metadata.publication_date or metadata.creation_date
        basis = (
            "ISO19139:revision"
            if metadata.revision_date
            else "ISO19139:publication"
            if metadata.publication_date
            else "ISO19139:creation"
        )
        if day is not None:
            vector_data = replace(
                vector_data, source_metadata=vector_data.source_metadata.model_copy(update=dataset_date(day, basis))
            )
    raw_status = primary.get("raw_legal_status")
    confirmed_at = primary.get("status_confirmed_at") or pinned.get("fetched_at")
    evidence = StatusEvidence(
        source_name="Rejestr Urbanistyczny (krajowy stan POG)",
        source_id="pog_app",
        official=is_official_status_code(raw_status),
        reference=f"data_release:{release_id};sha256:{pinned['content_hash']}",
        raw_value=raw_status,
        confirmed_at=confirmed_at,
    )
    warnings: list[WarningMessage] = []
    if len(acts) > 1:
        warnings.append(
            WarningMessage(
                code="POG_MULTIPLE_ACTS",
                message=(
                    "Działki dotyczy więcej niż jeden akt POG w stanie krajowym (np. "
                    "obowiązujący i projekt zmiany); wynik przedstawia akt "
                    f"{primary['act_identifier']}, pozostałe wymagają weryfikacji."
                ),
                severity="warning",
                source_name="pog",
            )
        )

    if rows:
        analysis = analyze_pog_vectors(parcel_geometry, vector_data)
        analyzed = analysis.status == "analyzed"
        decision = resolve_pog_status(
            PogStatusObservation(
                source_responded=True,
                checked_at=confirmed_at or datetime.now(timezone.utc),
                raw_legal_status=raw_status,
                legal_evidence=evidence,
                act_found=True,
                act_has_spatial_data=True,
                spatial_features_on_parcel=(spatial_feature_count(analysis) if analyzed else 0),
                zones_cover_parcel=analyzed and zones_cover_parcel(analysis),
                # Import publikuje wyłącznie wydania z potwierdzoną pełną
                # paginacją (PogSourceBatch.complete) i przejściem QA.
                response_complete=True,
            )
        )
        pog = to_pog_result(analysis, decision).model_copy(
            update={"registry_state_id": state_id, "pinned_act_versions": pinned_versions}
        )
        if act_result is not None:
            pog = pog.model_copy(update={"act": act_result})
        warnings.extend(analysis.warnings)
        warnings.extend(
            _status_warnings(decision, (zone.area_pct for zone in (*pog.zones, *pog.topological_slivers)))
        )
        warnings.extend(_provenance_warnings(act_result))
        return pog, analysis.ouz_status, warnings, [analysis.source_metadata]

    decision = resolve_pog_status(
        PogStatusObservation(
            source_responded=True,
            checked_at=confirmed_at or datetime.now(timezone.utc),
            raw_legal_status=raw_status,
            legal_evidence=evidence,
            act_found=True,
            act_has_spatial_data=bool(primary.get("has_spatial_data")),
            spatial_features_on_parcel=0,
            response_complete=True,
        )
    )
    ouz_status = calculate_ouz_status(parcel_geometry, None)
    source = vector_data.source_metadata.model_copy(update={"confidence": 0.5, "manual_review_required": True})
    pog = _pog_from_decision(decision, None, source).model_copy(
        update={
            "act": act_result,
            "registry_state_id": state_id,
            "pinned_act_versions": pinned_versions,
        }
    )
    warnings.extend(ouz_status.warnings)
    warnings.extend(_status_warnings(decision))
    warnings.extend(_provenance_warnings(act_result))
    return pog, ouz_status, warnings, [source]


def _provenance_warnings(act: PogActResult | None) -> list[WarningMessage]:
    """Jawne ostrzeżenia o nieaktualnych/niedostępnych dokumentach i braku CSW."""
    if act is None:
        return []
    warnings: list[WarningMessage] = []
    if act.metadata is None:
        warnings.append(
            WarningMessage(
                code="POG_CSW_METADATA_MISSING",
                message=(
                    "Wydanie nie zawiera metadanych CSW aktu; karta metadanych i data publikacji zbioru są niedostępne."
                ),
                severity="warning",
                source_name="pog",
            )
        )
    for document in act.formal_documents:
        if document.status != "current" or not (document.link_verified or not document.link):
            label = document.title or document.document_identifier
            warnings.append(
                WarningMessage(
                    code=f"POG_DOCUMENT_{document.status.upper()}",
                    message=f"{label}: {document.warning}",
                    severity="warning",
                    source_name="pog",
                )
            )
    return warnings


def _local_pog_vector_data(
    rows: list[dict[str, object]],
    pinned: dict[str, object],
    act: dict[str, object],
) -> PogVectorData:
    release_id = int(pinned["id"])  # type: ignore[call-overload]
    buckets: dict[str, list[PogVectorFeature]] = {
        "planning_zone": [],
        "ouz": [],
        "downtown_area": [],
        "social_infrastructure_standard": [],
    }
    app_metadata: dict[str, object] = {
        "act_identifier": act.get("act_identifier"),
        "act_version": act.get("object_version_id"),
        "legal_status": act.get("legal_status"),
        "raw_legal_status": act.get("raw_legal_status"),
    }
    for row in rows:
        feature_type = str(row["feature_type"])
        if feature_type not in buckets:
            continue
        # Te same reguły składania atrybutów stosuje adapter kafli MVT (BK-401),
        # dlatego mapa i analiza pokazują identyczne parametry strefy.
        attributes = release_feature_attributes(
            row.get("raw_attributes"),  # type: ignore[arg-type]
            feature_identifier=row.get("feature_identifier"),  # type: ignore[arg-type]
            feature_version=row.get("feature_version"),  # type: ignore[arg-type]
            symbol=row.get("symbol"),  # type: ignore[arg-type]
            label=row.get("label"),  # type: ignore[arg-type]
            primary_profiles=row.get("primary_profiles"),
            additional_profiles=row.get("additional_profiles"),
            parameters=row.get("parameters"),  # type: ignore[arg-type]
            gml_url=feature_gml_url(
                row.get("source_reference"),  # type: ignore[arg-type]
                feature_type,
                row.get("feature_identifier"),  # type: ignore[arg-type]
                row.get("feature_version"),  # type: ignore[arg-type]
            ),
        )
        buckets[feature_type].append(
            PogVectorFeature(
                geometry=from_wkt(str(row["geometry_wkt"])),
                attributes=attributes,
                source_crs="EPSG:2180",
                layer_type=feature_type,  # type: ignore[arg-type]
            )
        )
        app_metadata.update(
            {
                "act_name": row.get("act_name"),
                "resolution_number": row.get("resolution_number"),
                "resolution_date": (
                    row["resolution_date"].isoformat()  # type: ignore[attr-defined]
                    if row.get("resolution_date")
                    else None
                ),
            }
        )
    binding = canonical_legal_status(str(act.get("legal_status"))) == "binding"
    source = SourceMetadata(
        source_id="pog_app",
        source_version=str(pinned["version_label"]),
        artifact_sha256=str(pinned["content_hash"]),
        data_release_id=release_id,
        act_version=(str(app_metadata["act_version"]) if app_metadata.get("act_version") else None),
        **dataset_date(app_metadata.get("resolution_date"), "data uchwały APP/GML"),
        source_name="POG_APP_LOCAL_POSTGIS",
        source_url=None,
        fetched_at=pinned.get("fetched_at"),  # type: ignore[arg-type]
        response_status=None,
        confidence=1.0 if binding else 0.6,
        manual_review_required=not binding,
    )
    return PogVectorData(
        planning_zones=buckets["planning_zone"],
        ouz_areas=buckets["ouz"],
        downtown_areas=buckets["downtown_area"],
        app_metadata=app_metadata,
        status="available" if rows else "partial",
        wms_fallback_required=not bool(rows),
        source_metadata=source,
        social_infrastructure_standard_areas=buckets["social_infrastructure_standard"],
        warnings=[],
    )


def _pog_from_decision(
    decision: PogStatusDecision,
    discovery: PogDiscoveryResult | None,
    source: SourceMetadata,
) -> PogResult:
    """Mapuje decyzję statusu bez tworzenia pozornej geometrii POG/OUZ."""
    parsed_date, _ = _parse_pog_date(discovery.uchwala_date if discovery else None)
    return PogResult(
        legal_status=decision.legal_status,
        coverage_status=decision.coverage_status,
        data_availability=decision.data_availability,
        status_confirmed_at=decision.confirmed_at,
        legal_status_evidence=evidence_result(decision.legal_evidence),
        coverage_evidence=evidence_result(decision.coverage_evidence),
        planning_zone=None,
        zone_type=None,
        in_ouz=False,
        area_ratio=None,
        in_downtown_area=False,
        uchwala_nr=discovery.uchwala_nr if discovery else None,
        uchwala_date=parsed_date,
        manual_review_required=True,
        raw_attributes=(_pog_raw_attributes(discovery, None, None) if discovery else None),
        ouz_intersection_area_sqm=None,
        ouz_intersection_pct=None,
        touches_ouz_boundary=False,
        source=source,
    )


def _apply_pog_scenario(
    pog: PogResult,
    ouz_status: OuzStatusResult,
    mpzp_zones: list[MpzpZoneResult],
    *,
    as_of: datetime,
    parcel_area_sqm: float,
) -> tuple[PogResult, list[WarningMessage]]:
    """Dołącza informacyjną ocenę relacji MPZP–POG jako dane pierwszoklasowe.

    Ocena obejmuje wszystkie pary stref (bez wyboru strefy dominującej i bez
    uśredniania) i trafia do ``compatibility_assessment``, nie do
    ``raw_attributes``.
    """
    scenario = build_pog_scenario_result(
        mpzp_zones,
        pog,
        ouz_status,
        as_of=as_of,
        parcel_area_sqm=parcel_area_sqm,
    )
    return (
        pog.model_copy(
            update={
                "compatibility_assessment": scenario.assessment,
                "manual_review_required": (pog.manual_review_required or scenario.manual_review_required),
            }
        ),
        scenario.warnings,
    )


def _pog_raw_attributes(
    discovery: PogDiscoveryResult,
    app_metadata: dict[str, object] | None,
    analysis: PogAnalysisResult | None,
) -> dict[str, object]:
    """Zachowuje dane wejściowe POG bez geometrii i bez obiektów ORM."""
    payload: dict[str, object] = {
        "discovery": {
            "legal_status": discovery.legal_status,
            "raw_legal_status": discovery.raw_legal_status,
            "source_responded": discovery.source_responded,
            "uchwala_nr": discovery.uchwala_nr,
            "uchwala_date": discovery.uchwala_date,
            "links": discovery.links,
            "is_discovery_only": discovery.is_discovery_only,
            "layers": {
                name: {
                    "status": section.status,
                    "raw_legal_status": section.raw_legal_status,
                    "matched_wms_layer": section.matched_wms_layer,
                    "matched_wfs_type": section.matched_wfs_type,
                    "feature_count": section.feature_count,
                }
                for name, section in (
                    ("planning_act", discovery.planning_act),
                    ("downtown_area", discovery.downtown_area),
                    ("ouz", discovery.ouz),
                    ("planning_zones", discovery.planning_zones),
                )
            },
        }
    }
    if app_metadata is not None:
        payload["app_metadata"] = app_metadata
    if analysis is not None:
        payload["zone_intersections"] = [
            {
                "zone_type": zone.zone_type.value,
                "source_zone_type": zone.source_zone_type,
                "area_sqm": zone.area_sqm,
                "area_ratio": zone.area_ratio,
                "parameters": zone.parameters,
                "parameters_informational": zone.parameters_informational,
                "topological_sliver": zone in analysis.topological_slivers,
            }
            for zone in (*analysis.zones, *analysis.topological_slivers)
        ]
        payload["ouz"] = {
            "status": analysis.ouz_status.status,
            "in_ouz": analysis.ouz_status.in_ouz,
            "intersection_area_sqm": analysis.ouz_status.intersection_area_sqm,
            "area_ratio_pct": analysis.ouz_status.area_ratio,
            "touches_boundary": analysis.ouz_status.touches_ouz_boundary,
            "legal_disclaimer": analysis.ouz_status.legal_disclaimer,
        }
    return _json_safe(payload)


def _parse_pog_date(raw_value: str | None) -> tuple[date | None, WarningMessage | None]:
    if not raw_value:
        return None, None
    try:
        return date.fromisoformat(raw_value), None
    except ValueError:
        try:
            return datetime.fromisoformat(raw_value.replace("Z", "+00:00")).date(), None
        except ValueError:
            return None, WarningMessage(
                code="POG_UCHWALA_DATE_INVALID",
                message=(
                    "Źródło POG zwróciło datę uchwały w nierozpoznanym formacie; "
                    "wartość zachowano wyłącznie w surowych danych audytowych."
                ),
                severity="warning",
                source_name="pog",
            )


def _json_safe(value: dict[str, object]) -> dict[str, object]:
    """Normalizuje wartości źródłowe do typów obsługiwanych przez JSONB."""
    normalized: dict[str, object] = json.loads(json.dumps(value, default=str, ensure_ascii=False))
    return normalized


def _geometry_warnings(
    repair_warning: str | None,
    setback_warning: str | None,
) -> list[WarningMessage]:
    warnings: list[WarningMessage] = []
    if repair_warning:
        warnings.append(
            WarningMessage(
                code="PARCEL_GEOMETRY_REPAIRED",
                message=repair_warning,
                severity="warning",
                source_name="parcel",
            )
        )
    if setback_warning:
        warnings.append(
            WarningMessage(
                code="TECHNICAL_SETBACK_WARNING",
                message=setback_warning,
                severity="warning",
                source_name="geometry",
            )
        )
    return warnings


def _unique_sources(
    sources: Sequence[SourceMetadata | None],
) -> list[SourceMetadata]:
    """Źródła bez duplikatów po ``source_id`` + ``data_release_id`` (#329); reguła wspólna z ``AnalyzeResponse``."""
    return unique_sources(sources)


def _log_completion(
    started: float,
    parcel_identifier: str,
    response: AnalyzeResponse,
) -> None:
    # #341: licznik i czas świeżej analizy oraz wynik każdej sekcji per źródło i status (metryki Prometheus).
    prom_metrics.observe_analysis("miss", response.status, time.monotonic() - started)
    if response.section_quality is not None:
        for item in response.section_quality.sections:
            prom_metrics.observe_section(item.section, item.source_id, item.status)
    log_analysis_event(
        "complete",
        parcel_identifier=parcel_identifier,
        analysis_id=response.analysis_id,
        status=response.status,
        elapsed_ms=_elapsed_ms(started),
    )


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


async def _timed(name: str, awaitable: Awaitable[_T]) -> _T:
    """Mierzy oczekiwanie na ``awaitable`` jako etap ``name`` (Task 27.2; bez śladu żądania nic nie robi)."""
    with stage(name):
        return await awaitable


class _TimedOcrProvider:
    """Mierzy wywołania OCR jako etap ``mpzp_ocr`` (zagnieżdżony w ``mpzp_parse``); reszta atrybutów jest delegowana."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    async def extract_text_from_scan(self, pdf_bytes: bytes) -> Any:
        with stage("mpzp_ocr"):
            return await self._inner.extract_text_from_scan(pdf_bytes)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def _ocr_provider_for_request() -> Any:
    provider = build_ocr_provider()
    return _TimedOcrProvider(provider) if current_trace() is not None else provider
