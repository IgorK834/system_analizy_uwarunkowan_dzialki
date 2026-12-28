"""Root kompozycji modułu ``analysis`` — wiązanie adapterów rastra NMT (BK-302).

Plik świadomie leży poza warstwami domain/application/infrastructure/api. Łączy
przypadek użycia ``analyze_parcel_relief`` z adapterem WCS (klient OGC BK-102 i
dekoder GDAL udostępnione przez root kompozycji modułu ``imports``). Endpoint i
identyfikator pokrycia pochodzą z katalogu źródeł — adapter nie uruchomi się bez
potwierdzonego kontraktu ``nmt_wcs``.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
from collections.abc import Sequence
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from pyproj import Transformer
from shapely.geometry.base import BaseGeometry
from sqlalchemy.orm import Session

from app.core.data_sources import (
    AccessType,
    CatalogError,
    DataSourceCatalog,
    ensure_source_runnable,
)
from app.core.settings import settings
from app.modules.analysis.application.egib import EgibOutcome, ParcelRef, analyze_egib
from app.modules.analysis.application.buildings import BuildingContextOutcome, find_building_context
from app.modules.analysis.application.roads import RoadContextOutcome, find_road_context
from app.modules.analysis.application.powerlines import PowerLinesOutcome, find_power_lines
from app.modules.analysis.domain.powerlines import PowerLineSearchPlan
from app.modules.analysis.application.terrain import (
    REASON_SERVICE_TIMEOUT,
    REASON_SOURCE_NOT_RUNNABLE,
    REASON_UNEXPECTED_ERROR,
    ReliefLimits,
    ReliefOutcome,
    analyze_parcel_relief,
)
from app.modules.analysis.domain.bdot import (
    BDOT10K_SOURCE_ID,
    REASON_SOURCE_NOT_RUNNABLE as BDOT_REASON_SOURCE_NOT_RUNNABLE,
    REASON_UNEXPECTED_ERROR as BDOT_REASON_UNEXPECTED_ERROR,
)
from app.modules.analysis.domain.buildings import BuildingSearchPlan
from app.modules.analysis.domain.egib import EGIB_SOURCE_ID, REASON_UNEXPECTED_ERROR as EGIB_UNEXPECTED_ERROR
from app.modules.analysis.infrastructure.egib_wfs import PowiatWfsEgibService
from app.modules.analysis.application.market import MarketOutcome, analyze_market
from app.modules.analysis.domain.market import MARKET_SOURCE_ID, REASON_UNEXPECTED_ERROR as MARKET_UNEXPECTED_ERROR
from app.modules.analysis.infrastructure.market import RcnWfsMarketSource
from app.modules.analysis.application.additional import (
    AirQualityOutcome,
    OverlayOutcome,
    analyze_air_quality,
    analyze_overlay,
)
from app.modules.analysis.domain.additional import AIR_QUALITY_SOURCE_ID, GEOLOGY_SOURCE_ID, NOISE_SOURCE_ID
from app.modules.analysis.infrastructure.additional.air_quality import GiosAirQualitySource
from app.modules.analysis.infrastructure.additional.geology import AtlasRestSource
from app.modules.analysis.infrastructure.additional.noise import NoiseWfsSource
from app.modules.analysis.application.additional import HydrogeologyOutcome, analyze_hydrogeology
from app.modules.analysis.domain.additional import HYDROGEOLOGY_SOURCE_ID, REASON_UNEXPECTED_ERROR as ADDITIONAL_UNEXPECTED_ERROR
from app.modules.analysis.infrastructure.additional.hydrogeology import GzwpWfsSource
from app.modules.analysis.domain.roads import RoadSearchPlan
from app.modules.analysis.application.terrain_tiles import FetchBudget, TerrainTileService
from app.modules.analysis.infrastructure.bdot_repository import PostgisBdotIndex
from app.modules.analysis.infrastructure.terrain_tiles import (
    DiskTileStore,
    GugikRestElevationSource,
    MemoryTileStore,
    encode_png,
    load_demo_region,
)
from app.modules.analysis.infrastructure.terrain_mosaic import DiskReliefMosaic
from app.modules.analysis.infrastructure.terrain_raster import (
    WCS_SOURCE_ID,
    ShapelyParcelFootprint,
    WcsCoverageContract,
    WcsElevationRasterSource,
)
from app.modules.imports.composition import (
    GdalRasterProcessor,
    OgcClient,
    build_ogc_client,
    build_raster_decoder,
)
from app.shared.provenance import Provenance

logger = logging.getLogger(__name__)

SOURCE_ID_NMT = "nmt"

_ELEVATION_ROLE = "elevation"
# Margines ponad limit klienta OGC i GDAL na koszt obliczeń w wątku.
_COMPUTE_MARGIN_SECONDS = 15.0


async def analyze_terrain_relief(parcel_geometry: BaseGeometry) -> ReliefOutcome:
    """Asynchroniczna fasada: blokujące IO i GDAL biegną w wątku z limitem czasu."""
    # Termin łączny obejmuje pobieranie i obliczenia w częściach; limit fasady jest tylko zabezpieczeniem ponad nim.
    timeout = (
        settings.terrain_raster_timeout_seconds * 2
        + settings.terrain_raster_total_deadline_seconds
        + _COMPUTE_MARGIN_SECONDS
    )
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(run_terrain_relief, parcel_geometry), timeout=timeout
        )
    except TimeoutError:
        logger.warning("Analiza rastra NMT przekroczyła limit %.0fs.", timeout)
        return ReliefOutcome(
            status="unavailable",
            reason_code=REASON_SERVICE_TIMEOUT,
            provenance=_attempt_provenance("timeout"),
            warnings=(
                "Analiza rastra NMT przekroczyła limit czasu — spadku i ekspozycji "
                "nie policzono.",
            ),
        )


def run_terrain_relief(
    parcel_geometry: BaseGeometry,
    *,
    catalog: DataSourceCatalog | None = None,
    client: OgcClient | None = None,
    part_client: OgcClient | None = None,
    decoder: GdalRasterProcessor | None = None,
) -> ReliefOutcome:
    """Synchroniczne uruchomienie BK-302; zależności wstrzykiwalne w testach."""
    try:
        entry = ensure_source_runnable(WCS_SOURCE_ID, catalog)
        resource = next(
            item
            for item in entry.resources
            if item.role == _ELEVATION_ROLE and item.access_type is AccessType.WCS
        )
        coverage_id = resource.layer or (entry.layers or [""])[0]
        if not coverage_id:
            raise CatalogError("Katalog nie deklaruje identyfikatora pokrycia WCS.")
    except (CatalogError, StopIteration) as exc:
        logger.warning("Źródło %s nie jest uruchamialne: %s", WCS_SOURCE_ID, exc)
        return ReliefOutcome(
            status="unavailable",
            reason_code=REASON_SOURCE_NOT_RUNNABLE,
            provenance=_attempt_provenance("catalog"),
            warnings=(
                "Kontrakt WCS NMT nie jest potwierdzony w katalogu źródeł — "
                "spadku i ekspozycji nie policzono.",
            ),
        )

    contract = WcsCoverageContract(
        service_url=resource.url,
        coverage_id=coverage_id,
        vertical_datum=_vertical_datum(coverage_id),
    )
    owned_client = client is None
    active_client = client or build_ogc_client(
        source_id=WCS_SOURCE_ID,
        urls=[resource.url],
        total_timeout_seconds=settings.terrain_raster_timeout_seconds,
        max_response_bytes=settings.terrain_raster_max_bytes,
    )
    # Części dużego okna ponawia przypadek użycia (ADR-006), więc ich klient sam nie ponawia.
    owned_part_client = client is None and part_client is None
    if owned_part_client:
        part_client = build_ogc_client(
            source_id=WCS_SOURCE_ID,
            urls=[resource.url],
            total_timeout_seconds=settings.terrain_raster_timeout_seconds,
            max_response_bytes=settings.terrain_raster_max_bytes,
            retries=0,
        )
    try:
        source = WcsElevationRasterSource(
            contract,
            active_client,
            decoder or build_raster_decoder(settings.terrain_raster_timeout_seconds),
            max_bytes=settings.terrain_raster_max_bytes,
            part_client=part_client,
        )
        return analyze_parcel_relief(
            ShapelyParcelFootprint(parcel_geometry),
            source,
            ReliefLimits(
                max_pixels=settings.terrain_raster_max_pixels,
                max_total_pixels=settings.terrain_raster_max_total_pixels,
                max_tiles=settings.terrain_raster_max_tiles,
                total_deadline_s=settings.terrain_raster_total_deadline_seconds,
                concurrency=settings.terrain_raster_concurrency,
            ),
            mosaic_factory=DiskReliefMosaic,
            latitude_deg=_parcel_latitude(parcel_geometry),
        )
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        logger.exception("Nieoczekiwany błąd analizy rastra NMT")
        return ReliefOutcome(
            status="unavailable",
            reason_code=REASON_UNEXPECTED_ERROR,
            provenance=_attempt_provenance(type(exc).__name__),
            warnings=(
                "Wystąpił nieoczekiwany błąd analizy rastra NMT — spadku i "
                "ekspozycji nie policzono.",
            ),
        )
    finally:
        if owned_client:
            active_client.close()
        if owned_part_client and part_client is not None:
            part_client.close()


_EPSG2180_TO_WGS84 = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)


def _parcel_latitude(parcel_geometry: BaseGeometry) -> float | None:
    """Szerokość geograficzna punktu wewnątrz działki (WGS84) do modelu nasłonecznienia; ``None`` przy błędzie transformacji."""
    try:
        point = parcel_geometry.representative_point()
        _, latitude = _EPSG2180_TO_WGS84.transform(point.x, point.y)
        return float(latitude) if -90.0 <= latitude <= 90.0 else None
    except Exception:  # noqa: BLE001 - brak szerokości to „nie policzono nasłonecznienia”, nie awaria sekcji
        return None


def _vertical_datum(coverage_id: str) -> str | None:
    for datum in ("PL-KRON86-NH", "PL-EVRF2007-NH"):
        if datum in coverage_id:
            return datum
    return None


def _attempt_provenance(error_code: str) -> Provenance:
    return Provenance(
        source_id=WCS_SOURCE_ID,
        fetched_at=datetime.now(timezone.utc),
        operation="WCS:GetCoverage",
        complete=False,
        error_code=error_code,
    )


# --- Kontekst z lokalnego wydania BDOT10k: drogi (BK-305) i zabudowa sąsiednia (BK-304) -----------------------------


def _bdot_unavailable_provenance(operation: str, error_code: str) -> Provenance:
    return Provenance(
        source_id=BDOT10K_SOURCE_ID,
        fetched_at=datetime.now(timezone.utc),
        operation=operation,
        complete=False,
        error_code=error_code,
    )


def _bdot_runnable(catalog: DataSourceCatalog | None = None) -> bool:
    try:
        ensure_source_runnable(BDOT10K_SOURCE_ID, catalog)
    except CatalogError as exc:
        logger.warning("Źródło %s nie jest uruchamialne: %s", BDOT10K_SOURCE_ID, exc)
        return False
    return True


def analyze_road_context(
    session: Session, parcel_geometry: BaseGeometry, *, catalog: DataSourceCatalog | None = None
) -> RoadContextOutcome:
    """Najbliższa droga z lokalnego wydania BDOT10k; każdy błąd to jawny wynik ``unavailable``, nigdy wyjątek."""
    plan = RoadSearchPlan(
        radii_m=tuple(settings.road_context_search_radii_m), candidate_limit=settings.road_context_candidate_limit
    )
    if not _bdot_runnable(catalog):
        return RoadContextOutcome(
            status="unavailable",
            reason_code=BDOT_REASON_SOURCE_NOT_RUNNABLE,
            provenance=_bdot_unavailable_provenance("PostGIS:bdot_roads", BDOT_REASON_SOURCE_NOT_RUNNABLE),
            max_search_radius_m=plan.max_radius_m,
            candidate_limit=plan.candidate_limit,
            warnings=("Kontrakt źródła BDOT10k nie jest potwierdzony w katalogu — drogi nie sprawdzono.",),
        )
    try:
        index = PostgisBdotIndex(session, statement_timeout_ms=settings.road_context_statement_timeout_ms)
        return find_road_context(parcel_geometry.wkt, index, plan)
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        logger.exception("Nieoczekiwany błąd kontekstu drogowego")
        return RoadContextOutcome(
            status="unavailable",
            reason_code=BDOT_REASON_UNEXPECTED_ERROR,
            provenance=_bdot_unavailable_provenance("PostGIS:bdot_roads", type(exc).__name__),
            max_search_radius_m=plan.max_radius_m,
            candidate_limit=plan.candidate_limit,
            warnings=("Wystąpił nieoczekiwany błąd kontekstu drogowego — odległości nie policzono.",),
        )


def analyze_building_context(
    session: Session, parcel_geometry: BaseGeometry, *, catalog: DataSourceCatalog | None = None
) -> BuildingContextOutcome:
    """Zabudowa na działce i w buforach z lokalnego wydania BDOT10k; błąd to ``unavailable``, nie „brak budynków”."""
    plan = BuildingSearchPlan(
        buffers_m=tuple(settings.building_context_buffers_m),
        listed_limit=settings.building_context_listed_limit,
        candidate_limit=settings.building_context_candidate_limit,
    )
    if not _bdot_runnable(catalog):
        return BuildingContextOutcome(
            status="unavailable",
            reason_code=BDOT_REASON_SOURCE_NOT_RUNNABLE,
            provenance=_bdot_unavailable_provenance("PostGIS:bdot_buildings", BDOT_REASON_SOURCE_NOT_RUNNABLE),
            plan=plan,
            warnings=("Kontrakt źródła BDOT10k nie jest potwierdzony w katalogu — zabudowy nie sprawdzono.",),
        )
    try:
        index = PostgisBdotIndex(session, statement_timeout_ms=settings.building_context_statement_timeout_ms)
        return find_building_context(parcel_geometry.wkt, index, plan)
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        logger.exception("Nieoczekiwany błąd kontekstu zabudowy")
        return BuildingContextOutcome(
            status="unavailable",
            reason_code=BDOT_REASON_UNEXPECTED_ERROR,
            provenance=_bdot_unavailable_provenance("PostGIS:bdot_buildings", type(exc).__name__),
            plan=plan,
            warnings=("Wystąpił nieoczekiwany błąd kontekstu zabudowy — statystyk nie policzono.",),
        )


def analyze_power_lines(
    session: Session, parcel_geometry: BaseGeometry, *, catalog: DataSourceCatalog | None = None
) -> PowerLinesOutcome:
    """Linie energetyczne z lokalnego wydania BDOT10k; błąd to ``unavailable``, nigdy „brak linii” (#391)."""
    plan = PowerLineSearchPlan(
        radius_m=float(settings.power_lines_radius_m),
        candidate_limit=settings.power_lines_candidate_limit,
        substation_radius_m=float(settings.power_lines_substation_radius_m),
    )
    if not _bdot_runnable(catalog):
        return PowerLinesOutcome(
            status="unavailable",
            reason_code=BDOT_REASON_SOURCE_NOT_RUNNABLE,
            provenance=_bdot_unavailable_provenance("PostGIS:bdot_powerlines", BDOT_REASON_SOURCE_NOT_RUNNABLE),
            plan=plan,
            warnings=("Kontrakt źródła BDOT10k nie jest potwierdzony w katalogu — linii energetycznych nie sprawdzono.",),
        )
    try:
        index = PostgisBdotIndex(session, statement_timeout_ms=settings.power_lines_statement_timeout_ms)
        return find_power_lines(parcel_geometry.wkt, index, plan)
    except Exception as exc:  # noqa: BLE001 - granica sekcji informacyjnej
        logger.exception("Nieoczekiwany błąd kontekstu linii energetycznych")
        return PowerLinesOutcome(
            status="unavailable",
            reason_code=BDOT_REASON_UNEXPECTED_ERROR,
            provenance=_bdot_unavailable_provenance("PostGIS:bdot_powerlines", type(exc).__name__),
            plan=plan,
            warnings=("Wystąpił nieoczekiwany błąd kontekstu linii energetycznych — odległości nie policzono.",),
        )


def analyze_land_cover(session: Session, parcel_geometry: BaseGeometry):
    """Sekcja informacyjna AU-204 — kontrolowana degradacja na granicy modułu."""
    from app.modules.analysis.application.landcover import LandCoverOutcome, find_land_cover
    from app.modules.analysis.infrastructure.landcover import PostgisLandCoverIndex
    if not _bdot_runnable():
        return LandCoverOutcome("unavailable", "SOURCE_NOT_RUNNABLE")
    try:
        index = PostgisLandCoverIndex(session, statement_timeout_ms=settings.land_cover_statement_timeout_ms)
        return find_land_cover(parcel_geometry.wkt, index, forest_radius_m=settings.forest_search_radius_m,
                               candidate_limit=settings.land_cover_candidate_limit)
    except Exception:
        logger.exception("Nieoczekiwany błąd pokrycia terenu")
        return LandCoverOutcome("unavailable", "UNEXPECTED_ERROR")


EGIB_TIMEOUT_SECONDS = 20.0
EGIB_MAX_RESPONSE_BYTES = 1024 * 1024


def analyze_egib_section(
    parcels: Sequence[ParcelRef],
    *,
    catalog: DataSourceCatalog | None = None,
    client: OgcClient | None = None,
):
    """Sekcja EGiB (AU-212): bez potwierdzonego kontraktu źródła nie wykonuje żadnego żądania (``no_coverage``).

    Katalog źródeł jest jedynym przełącznikiem: ``egib_powiat_wfs`` w statusie ``contract_required`` zamyka sekcję
    produkcyjnie, a powiat bez zasobu ``parcels_<kod>`` daje ``no_coverage`` także po potwierdzeniu innych powiatów.
    Błąd budowy klienta jest ``unknown``, nigdy brakiem danych ewidencyjnych.
    """
    now = datetime.now(timezone.utc)
    try:
        entry = ensure_source_runnable(EGIB_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_egib(None, parcels, now=now)
    owns_client = client is None
    try:
        ogc = client or build_ogc_client(
            source_id=EGIB_SOURCE_ID,
            urls=PowiatWfsEgibService.urls(entry),
            total_timeout_seconds=EGIB_TIMEOUT_SECONDS,
            max_response_bytes=EGIB_MAX_RESPONSE_BYTES,
            retries=1,
        )
        try:
            return analyze_egib(PowiatWfsEgibService(entry, ogc), parcels, now=now)
        finally:
            if owns_client:
                ogc.close()
    except Exception:
        logger.exception("Nieoczekiwany błąd sekcji EGiB")
        return EgibOutcome("unknown", EGIB_UNEXPECTED_ERROR, ())


# --- Kafle wysokościowe widoku 3D (BK-801) ---------------------------------------------------------------------------

_TERRAIN_TILE_SERVICE: TerrainTileService | None = None


def build_terrain_tile_service(*, catalog: DataSourceCatalog | None = None) -> TerrainTileService:
    """Serwis kafli Terrarium; wymaga uruchamialnego źródła ``nmt`` w katalogu (brak kontraktu = odmowa)."""
    ensure_source_runnable(SOURCE_ID_NMT, catalog)
    cache_dir = settings.terrain_tiles_cache_dir or str(Path(tempfile.gettempdir()) / "dzialki-terrain-tiles")
    try:
        store: DiskTileStore | MemoryTileStore = DiskTileStore(Path(cache_dir), settings.terrain_tiles_release)
    except OSError:  # pragma: no cover - konstruktor nie dotyka dysku; zabezpieczenie na przyszłość
        store = MemoryTileStore()
    return TerrainTileService(
        GugikRestElevationSource(settings.nmt_base_url, timeout_seconds=settings.terrain_tiles_timeout_seconds),
        store,
        load_demo_region(),
        encode_png,
        release=settings.terrain_tiles_release,
        budget=FetchBudget(settings.terrain_tiles_fetch_budget_per_minute, 60.0),
    )


def get_terrain_tile_service() -> TerrainTileService:
    """Jeden serwis na proces (wspólny budżet pobrań i magazyn)."""
    global _TERRAIN_TILE_SERVICE
    if _TERRAIN_TILE_SERVICE is None:
        _TERRAIN_TILE_SERVICE = build_terrain_tile_service()
    return _TERRAIN_TILE_SERVICE


def reset_terrain_tile_service() -> None:
    """Zerowanie singletona (testy)."""
    global _TERRAIN_TILE_SERVICE
    _TERRAIN_TILE_SERVICE = None


# --- Kontekst rynku nieruchomości z RCN (BK-802) ------------------------------------------------------------------------


def analyze_market_section(
    *,
    parcel_wkt: str | None,
    parcel_identifier: str | None,
    powiat_code: str | None,
    reference_date: date,
    catalog: DataSourceCatalog | None = None,
    client: OgcClient | None = None,
    kinds: Sequence[str] | None = None,
    radius_m: float | None = None,
    window_months: int | None = None,
) -> MarketOutcome:
    """Sekcja rynku: bez potwierdzonego kontraktu ``rcn_wfs`` w katalogu nie wykonuje żadnego żądania (``unavailable``).

    Parametry zapytania (rodzaj, promień, okno) pochodzą z ustawień i są zapisywane w wyniku. Błąd budowy klienta jest
    ``unknown`` — nigdy „pustym rynkiem”.
    """
    selected_kinds = tuple(kinds or settings.market_property_kinds)
    options = {
        "parcel_wkt": parcel_wkt,
        "parcel_identifier": parcel_identifier,
        "powiat_code": powiat_code,
        "kinds": selected_kinds,
        "radius_m": radius_m or settings.market_radius_m,
        "window_months": window_months or settings.market_window_months,
        "reference_date": reference_date,
    }
    try:
        entry = ensure_source_runnable(MARKET_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_market(None, **options)  # type: ignore[arg-type]
    owns_client = client is None
    try:
        ogc = client or OgcClient.for_urls(
            source_id=MARKET_SOURCE_ID,
            urls=RcnWfsMarketSource.urls(entry),
            config_overrides={
                "total_timeout_seconds": settings.market_timeout_seconds,
                "read_timeout_seconds": min(30.0, settings.market_timeout_seconds),
                "max_response_bytes": settings.market_max_response_bytes,
                "max_total_bytes": settings.market_max_response_bytes * 12,
                "max_features": settings.market_max_features,
                "retries": 1,
            },
        )
        try:
            return analyze_market(RcnWfsMarketSource(entry, ogc), **options)  # type: ignore[arg-type]
        finally:
            if owns_client:
                ogc.close()
    except Exception:  # noqa: BLE001 - sekcja opcjonalna nie przerywa analizy
        logger.exception("Nieoczekiwany błąd kontekstu rynku")
        return MarketOutcome("unknown", MARKET_UNEXPECTED_ERROR)


# --- Dodatkowe uwarunkowania: hydrogeologia (GZWP) (BK-805) --------------------------------------------------------------


def analyze_hydrogeology_section(
    parcel_wkt: str | None,
    *,
    catalog: DataSourceCatalog | None = None,
    client: OgcClient | None = None,
) -> HydrogeologyOutcome:
    """Przecięcie działki z GZWP; bez potwierdzonego kontraktu ``gzwp_wfs`` w katalogu nie wykonuje żadnego żądania."""
    try:
        entry = ensure_source_runnable(HYDROGEOLOGY_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_hydrogeology(None, parcel_wkt)
    owns_client = client is None
    try:
        ogc = client or OgcClient.for_urls(
            source_id=HYDROGEOLOGY_SOURCE_ID,
            urls=GzwpWfsSource.urls(entry),
            config_overrides={
                "total_timeout_seconds": settings.additional_hydrogeology_timeout_seconds,
                "read_timeout_seconds": min(30.0, settings.additional_hydrogeology_timeout_seconds),
                "max_response_bytes": settings.additional_hydrogeology_max_response_bytes,
                "max_total_bytes": settings.additional_hydrogeology_max_response_bytes * 4,
                "retries": 1,
            },
        )
        try:
            return analyze_hydrogeology(GzwpWfsSource(entry, ogc), parcel_wkt)
        finally:
            if owns_client:
                ogc.close()
    except Exception:  # noqa: BLE001 - sekcja opcjonalna nie przerywa analizy
        logger.exception("Nieoczekiwany błąd hydrogeologii (GZWP)")
        return HydrogeologyOutcome("unknown", ADDITIONAL_UNEXPECTED_ERROR)


# --- Dodatkowe uwarunkowania: hałas, geologia, jakość powietrza (BK-805) ----------------------------------------------------


def _with_ogc(source_id: str, urls: list[str], overrides: dict[str, object], client: OgcClient | None, action):  # type: ignore[no-untyped-def]
    """Klient OGC z allowlistą hostów źródła (zamykany, gdy powstał tutaj) i wywołanie ``action(client)``."""
    owns = client is None
    ogc = client or OgcClient.for_urls(source_id=source_id, urls=urls, config_overrides=overrides)
    try:
        return action(ogc)
    finally:
        if owns:
            ogc.close()


def analyze_noise_section(
    parcel_wkt: str | None, *, catalog: DataSourceCatalog | None = None, client: OgcClient | None = None
) -> OverlayOutcome:
    """Przecięcie działki z mapami akustycznymi 2017 (Ekoportal WFS); bez potwierdzonego kontraktu nie wykonuje żądania."""
    try:
        entry = ensure_source_runnable(NOISE_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_overlay(None, parcel_wkt)
    try:
        return _with_ogc(
            NOISE_SOURCE_ID, NoiseWfsSource.urls(entry),
            {
                "total_timeout_seconds": settings.additional_noise_timeout_seconds,
                "read_timeout_seconds": min(40.0, settings.additional_noise_timeout_seconds),
                "max_response_bytes": settings.additional_noise_max_response_bytes,
                "max_total_bytes": settings.additional_noise_max_response_bytes * 16,
                "retries": 0,
            },
            client, lambda ogc: analyze_overlay(NoiseWfsSource(entry, ogc, deadline_seconds=settings.additional_noise_deadline_seconds), parcel_wkt),
        )
    except Exception:  # noqa: BLE001 - sekcja opcjonalna nie przerywa analizy
        logger.exception("Nieoczekiwany błąd hałasu (Ekoportal)")
        return OverlayOutcome("unknown", ADDITIONAL_UNEXPECTED_ERROR)


def analyze_geology_section(
    parcel_wkt: str | None, *, catalog: DataSourceCatalog | None = None, client: OgcClient | None = None
) -> OverlayOutcome:
    """Przecięcie działki z atlasem geologiczno-inżynierskim PIG-PIB (REST); poza zasięgiem atlasu — ``no_coverage``."""
    try:
        entry = ensure_source_runnable(GEOLOGY_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_overlay(None, parcel_wkt)
    try:
        return _with_ogc(
            GEOLOGY_SOURCE_ID, AtlasRestSource.urls(entry),
            {
                "total_timeout_seconds": settings.additional_geology_timeout_seconds,
                "read_timeout_seconds": min(30.0, settings.additional_geology_timeout_seconds),
                "max_response_bytes": settings.additional_geology_max_response_bytes,
                "max_total_bytes": settings.additional_geology_max_response_bytes * 8,
                "retries": 1,
            },
            client, lambda ogc: analyze_overlay(AtlasRestSource(entry, ogc), parcel_wkt),
        )
    except Exception:  # noqa: BLE001
        logger.exception("Nieoczekiwany błąd geologii (atlas PIG-PIB)")
        return OverlayOutcome("unknown", ADDITIONAL_UNEXPECTED_ERROR)


def analyze_air_quality_section(
    latitude: float | None, longitude: float | None, *, catalog: DataSourceCatalog | None = None, client: OgcClient | None = None
) -> AirQualityOutcome:
    """Najbliższe stacje GIOŚ i ich bieżący indeks (kontekst punktowy, nie wartość dla działki)."""
    try:
        entry = ensure_source_runnable(AIR_QUALITY_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_air_quality(None, latitude, longitude)
    try:
        return _with_ogc(
            AIR_QUALITY_SOURCE_ID, GiosAirQualitySource.urls(entry),
            {
                "total_timeout_seconds": settings.additional_air_timeout_seconds,
                "read_timeout_seconds": min(20.0, settings.additional_air_timeout_seconds),
                "max_response_bytes": settings.additional_air_max_response_bytes,
                "max_total_bytes": settings.additional_air_max_response_bytes * 6,
                "retries": 1,
            },
            client, lambda ogc: analyze_air_quality(GiosAirQualitySource(entry, ogc), latitude, longitude),
        )
    except Exception:  # noqa: BLE001
        logger.exception("Nieoczekiwany błąd jakości powietrza (GIOŚ)")
        return AirQualityOutcome("unknown", ADDITIONAL_UNEXPECTED_ERROR)


# --- Osuwiska i ruchy masowe: SOPO10k PIG-PIB (#315, AU-209) -----------------------------------------------------------------


def analyze_landslides_section(
    parcel_wkt: str | None, *, catalog: DataSourceCatalog | None = None, client: OgcClient | None = None
):  # type: ignore[no-untyped-def]
    """Strefy aktywności osuwisk i tereny zagrożone w promieniu od działki; bez potwierdzonego kontraktu nie wykonuje żądania."""
    from app.modules.analysis.application.landslides import LandslidesOutcome, analyze_landslides
    from app.modules.analysis.domain.landslides import REASON_UNEXPECTED_ERROR, SOPO_SOURCE_ID
    from app.modules.analysis.infrastructure.landslides import SopoArcGisSource

    radius = float(settings.landslides_radius_m)
    limit = int(settings.landslides_candidate_limit)
    try:
        entry = ensure_source_runnable(SOPO_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_landslides(None, parcel_wkt, radius_m=radius, candidate_limit=limit)
    try:
        return _with_ogc(
            SOPO_SOURCE_ID, SopoArcGisSource.urls(entry),
            {
                "total_timeout_seconds": settings.landslides_timeout_seconds,
                "read_timeout_seconds": min(30.0, settings.landslides_timeout_seconds),
                "max_response_bytes": settings.landslides_max_response_bytes,
                "max_total_bytes": settings.landslides_max_response_bytes * 4,
                "retries": 1,
            },
            client, lambda ogc: analyze_landslides(SopoArcGisSource(entry, ogc), parcel_wkt, radius_m=radius, candidate_limit=limit),
        )
    except Exception:  # noqa: BLE001 - sekcja opcjonalna nie przerywa analizy
        logger.exception("Nieoczekiwany błąd osuwisk (SOPO)")
        return LandslidesOutcome("unknown", REASON_UNEXPECTED_ERROR, radius_m=radius)


# --- Geologia i wody podziemne: PIG-PIB (#320, AU-214) --------------------------------------------------------------------------


def analyze_geology_context_section(
    parcel_wkt: str | None, *, catalog: DataSourceCatalog | None = None, client: OgcClient | None = None
):  # type: ignore[no-untyped-def]
    """Warunki budowlane (PmgiP300K) oraz obiekty CBDH i CBDG w promieniu; bez potwierdzonego kontraktu nie wykonuje żądania."""
    from app.modules.analysis.application.geology import GeologyOutcome, analyze_geology
    from app.modules.analysis.domain.geology import GEOLOGY_SOURCE_ID, REASON_UNEXPECTED_ERROR
    from app.modules.analysis.infrastructure.arcgis_paging import PagingLimits
    from app.modules.analysis.infrastructure.geology import GeologyRestSource

    radius = float(settings.geology_radius_m)
    limit = int(settings.geology_candidate_limit)
    try:
        entry = ensure_source_runnable(GEOLOGY_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_geology(None, parcel_wkt, radius_m=radius, candidate_limit=limit)
    try:
        paging = PagingLimits(
            max_pages=settings.geology_max_pages,
            max_records=settings.geology_max_records,
            max_total_bytes=settings.geology_max_response_bytes * 4,
            total_timeout_seconds=settings.geology_paging_timeout_seconds,
            request_timeout_seconds=settings.geology_timeout_seconds,
        )
        return _with_ogc(
            GEOLOGY_SOURCE_ID, GeologyRestSource.urls(entry),
            {
                "total_timeout_seconds": settings.geology_timeout_seconds,
                "read_timeout_seconds": min(20.0, settings.geology_timeout_seconds),
                "max_response_bytes": settings.geology_max_response_bytes,
                "max_total_bytes": settings.geology_max_response_bytes * 4,
                "retries": 1,
            },
            client, lambda ogc: analyze_geology(GeologyRestSource(entry, ogc, paging), parcel_wkt, radius_m=radius, candidate_limit=limit),
        )
    except Exception:  # noqa: BLE001 - sekcja opcjonalna nie przerywa analizy
        logger.exception("Nieoczekiwany błąd geologii (PIG-PIB)")
        return GeologyOutcome("unknown", REASON_UNEXPECTED_ERROR, radius_m=radius)


# --- Gleby: Mapa glebowo-rolnicza GUGiK, WMS (#321, AU-215) ------------------------------------------------------------------


def analyze_soils_section(
    parcel_wkt: str | None, *, catalog: DataSourceCatalog | None = None, client: OgcClient | None = None
):  # type: ignore[no-untyped-def]
    """Kontury glebowe pod punktami próbkowania działki; bez potwierdzonego kontraktu nie wykonuje żądania."""
    from app.modules.analysis.application.soils import analyze_soils
    from app.modules.analysis.domain.soils import REASON_UNEXPECTED_ERROR, SOILS_SOURCE_ID, SoilsOutcome
    from app.modules.analysis.infrastructure.soils_wms import SoilsWmsSource

    max_points = int(settings.soils_probe_max_points)
    try:
        entry = ensure_source_runnable(SOILS_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_soils(None, parcel_wkt, max_points=max_points)
    try:
        return _with_ogc(
            SOILS_SOURCE_ID, SoilsWmsSource.urls(entry),
            {
                "total_timeout_seconds": settings.soils_timeout_seconds,
                "read_timeout_seconds": min(10.0, settings.soils_timeout_seconds),
                "max_response_bytes": settings.soils_max_response_bytes,
                "max_total_bytes": settings.soils_max_response_bytes * 32,
                "retries": 1,
            },
            client, lambda ogc: analyze_soils(SoilsWmsSource(entry, ogc), parcel_wkt, max_points=max_points),
        )
    except Exception:  # noqa: BLE001 - sekcja opcjonalna nie przerywa analizy
        logger.exception("Nieoczekiwany błąd gleb (Mapa glebowo-rolnicza)")
        return SoilsOutcome("unknown", REASON_UNEXPECTED_ERROR)


async def analyze_heritage_section(
    parcel_geometry: BaseGeometry,
    *,
    catalog: DataSourceCatalog | None = None,
    client: httpx.AsyncClient | None = None,
):
    """Zabytki i ochrona archeologiczna z usług NID (#314, ADR-063); każdy błąd to ``unavailable``, nigdy „brak zabytków”."""
    from app.modules.analysis.application.heritage import find_heritage
    from app.modules.analysis.domain.heritage import (
        HERITAGE_WFS_SOURCE_ID,
        HERITAGE_WMS_SOURCE_ID,
        REASON_SOURCE_NOT_RUNNABLE,
        REASON_UNEXPECTED_ERROR,
        HeritageOutcome,
        HeritageSearchPlan,
    )
    from app.modules.analysis.infrastructure.heritage_nid import NidWfsVectorAdapter, NidWmsProbeAdapter

    plan = HeritageSearchPlan(radius_m=float(settings.heritage_radius_m), probe_max_points=settings.heritage_probe_max_points)
    runnable: dict[str, bool] = {}
    for source_id in (HERITAGE_WFS_SOURCE_ID, HERITAGE_WMS_SOURCE_ID):
        try:
            ensure_source_runnable(source_id, catalog)
            runnable[source_id] = True
        except CatalogError as exc:
            logger.warning("Źródło %s nie jest uruchamialne: %s", source_id, exc)
            runnable[source_id] = False
    if not any(runnable.values()):
        return HeritageOutcome(
            status="unavailable",
            reason_code=REASON_SOURCE_NOT_RUNNABLE,
            plan=plan,
            warnings=("Kontrakt źródeł NID nie jest potwierdzony w katalogu — zabytków nie sprawdzono.",),
        )
    try:
        owned = client is None
        http = client or httpx.AsyncClient(headers={"User-Agent": "dzialki-analiza-zabytki/1.0"})
        try:
            return await find_heritage(
                parcel_geometry.wkt,
                NidWfsVectorAdapter(http) if runnable[HERITAGE_WFS_SOURCE_ID] else None,
                NidWmsProbeAdapter(http) if runnable[HERITAGE_WMS_SOURCE_ID] else None,
                plan,
            )
        finally:
            if owned:
                await http.aclose()
    except Exception:  # noqa: BLE001 - granica sekcji informacyjnej
        logger.exception("Nieoczekiwany błąd kontekstu zabytków")
        return HeritageOutcome(
            status="unavailable",
            reason_code=REASON_UNEXPECTED_ERROR,
            plan=plan,
            warnings=("Wystąpił nieoczekiwany błąd kontekstu zabytków — rejestrów NID nie sprawdzono.",),
        )


# --- Strefy ochronne i ograniczenia specjalne (#322, AU-216) ------------------------------------------------------------------


def analyze_special_zones_cpk_section(
    parcel_wkt: str | None, *, catalog: DataSourceCatalog | None = None, client: OgcClient | None = None
):  # type: ignore[no-untyped-def]
    """Obszary CPK z WFS GUGiK; bez potwierdzonego kontraktu nie wykonuje żądania (``unavailable``)."""
    from app.modules.analysis.application.special_zones import CpkOutcome, analyze_cpk
    from app.modules.analysis.domain.special_zones import CPK_SOURCE_ID, REASON_UNEXPECTED_ERROR as ZONES_UNEXPECTED_ERROR
    from app.modules.analysis.infrastructure.cpk_wfs import CpkWfsSource

    radius = float(settings.special_zones_cpk_radius_m)
    limit = int(settings.special_zones_candidate_limit)
    try:
        entry = ensure_source_runnable(CPK_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_cpk(None, parcel_wkt, radius_m=radius, candidate_limit=limit)
    try:
        return _with_ogc(
            CPK_SOURCE_ID, CpkWfsSource.urls(entry),
            {
                "total_timeout_seconds": settings.special_zones_timeout_seconds,
                "read_timeout_seconds": min(20.0, settings.special_zones_timeout_seconds),
                "max_response_bytes": settings.special_zones_max_response_bytes,
                "max_total_bytes": settings.special_zones_max_response_bytes * 4,
                "retries": 1,
            },
            client, lambda ogc: analyze_cpk(CpkWfsSource(entry, ogc), parcel_wkt, radius_m=radius, candidate_limit=limit),
        )
    except Exception:  # noqa: BLE001 - sekcja opcjonalna nie przerywa analizy
        logger.exception("Nieoczekiwany błąd obszarów CPK")
        return CpkOutcome("unknown", ZONES_UNEXPECTED_ERROR, radius_m=radius)


def analyze_special_zones_cemeteries_section(session: Session, parcel_geometry: BaseGeometry, *, catalog: DataSourceCatalog | None = None):  # type: ignore[no-untyped-def]
    """Cmentarze z lokalnego wydania BDOT10k; błąd to ``unavailable``, nigdy „brak cmentarza”."""
    from app.modules.analysis.application.special_zones import CemeteriesOutcome, analyze_cemeteries
    from app.modules.analysis.domain.special_zones import REASON_UNEXPECTED_ERROR as ZONES_UNEXPECTED_ERROR

    radius = float(settings.special_zones_cemetery_radius_m)
    limit = int(settings.special_zones_candidate_limit)
    if not _bdot_runnable(catalog):
        return analyze_cemeteries(parcel_geometry.wkt, None, radius_m=radius, candidate_limit=limit)
    try:
        index = PostgisBdotIndex(session, statement_timeout_ms=settings.special_zones_statement_timeout_ms)
        return analyze_cemeteries(parcel_geometry.wkt, index, radius_m=radius, candidate_limit=limit)
    except Exception:  # noqa: BLE001 - granica sekcji informacyjnej
        logger.exception("Nieoczekiwany błąd kontekstu cmentarzy")
        return CemeteriesOutcome(
            "unavailable", ZONES_UNEXPECTED_ERROR, radius_m=radius,
            warnings=("Wystąpił nieoczekiwany błąd kontekstu cmentarzy — odległości nie policzono.",),
        )


def analyze_special_zones_spa_section(parcel_identifier: str | None, *, register=None):  # type: ignore[no-untyped-def]
    """Status uzdrowiskowy gminy z migawki rejestru Ministra Zdrowia; polygon i złożenie nie mają gminy (``unknown``)."""
    import re

    from app.modules.analysis.application.special_zones import SpaOutcome, analyze_spa
    from app.modules.analysis.domain.special_zones import REASON_UNEXPECTED_ERROR as ZONES_UNEXPECTED_ERROR
    from app.modules.analysis.infrastructure.spa_register import default_register

    commune = None
    if parcel_identifier:
        match = re.match(r"^(\d{6})_\d\.", parcel_identifier)
        commune = match.group(1) if match else None
    try:
        return analyze_spa(register or default_register(), commune)
    except Exception:  # noqa: BLE001 - uszkodzona migawka to „rejestr niedostępny”
        logger.exception("Nieoczekiwany błąd rejestru uzdrowisk")
        return SpaOutcome("unavailable", ZONES_UNEXPECTED_ERROR, commune)


# --- Zagrożenia i uciążliwości (#319, AU-213) ------------------------------------------------------------------------------------


def analyze_asbestos_section(
    parcel_wkt: str | None, parcel_identifier: str | None = None, *, catalog: DataSourceCatalog | None = None, client: OgcClient | None = None
):  # type: ignore[no-untyped-def]
    """Wpisy Bazy Azbestowej z WFS GeoAzbest; bez potwierdzonego kontraktu nie wykonuje żądania (``unavailable``).

    Gmina (6 cyfr) wynika z identyfikatora działki; teren złożony i narysowany nie ma gminy, więc brak wpisów to ``unknown``, nie ``no_match``.
    """
    import re

    from app.modules.analysis.application.nuisances import AsbestosOutcome, analyze_asbestos
    from app.modules.analysis.domain.nuisances import ASBESTOS_SOURCE_ID, REASON_UNEXPECTED_ERROR as NUISANCES_UNEXPECTED_ERROR
    from app.modules.analysis.infrastructure.asbestos_wfs import AsbestosWfsSource

    radius = float(settings.nuisances_asbestos_radius_m)
    limit = int(settings.nuisances_candidate_limit)
    match = re.match(r"^(\d{6})_\d\.", parcel_identifier) if parcel_identifier else None
    commune = match.group(1) if match else None
    try:
        entry = ensure_source_runnable(ASBESTOS_SOURCE_ID, catalog)
    except CatalogError:
        return analyze_asbestos(None, parcel_wkt, commune, parcel_identifier, radius_m=radius, candidate_limit=limit)
    try:
        return _with_ogc(
            ASBESTOS_SOURCE_ID, AsbestosWfsSource.urls(entry),
            {
                "total_timeout_seconds": settings.nuisances_timeout_seconds,
                "read_timeout_seconds": min(20.0, settings.nuisances_timeout_seconds),
                "max_response_bytes": settings.nuisances_max_response_bytes,
                "max_total_bytes": settings.nuisances_max_response_bytes * 4,
                "retries": 1,
            },
            client,
            lambda ogc: analyze_asbestos(
                AsbestosWfsSource(entry, ogc), parcel_wkt, commune, parcel_identifier, radius_m=radius, candidate_limit=limit
            ),
        )
    except Exception:  # noqa: BLE001 - sekcja opcjonalna nie przerywa analizy
        logger.exception("Nieoczekiwany błąd Bazy Azbestowej")
        return AsbestosOutcome("unknown", NUISANCES_UNEXPECTED_ERROR, radius_m=radius, commune_teryt6=commune)
