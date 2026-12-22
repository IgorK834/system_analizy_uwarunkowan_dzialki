"""Opcjonalne konteksty P2 analizy (BK-802…BK-805): obliczenie, źródła i ostrzeżenia w jednym miejscu.

Każda sekcja jest informacyjna: jej brak, awaria ani niepotwierdzony kontrakt nie zmieniają statusu analizy ani kompletności
(nie wchodzą do macierzy jakości). Błąd sekcji to jawny ``unknown`` — nigdy „brak transakcji”, „brak ograniczeń” ani zero.

Zapytania sieciowe (rynek RCN, GZWP) startują wcześnie, równolegle z lokalnymi zapytaniami; sekcja dodatkowych uwarunkowań jest
składana dopiero po NMT i pokryciu terenu, bo lasy i nasłonecznienie korzystają z tych wyników (bez ponownych zapytań).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from pyproj import Transformer
from shapely.geometry.base import BaseGeometry

from app.core.logging import log_analysis_event
from app.core.settings import settings
from app.modules.analysis.application.additional import (
    AirQualityOutcome,
    HydrogeologyOutcome,
    OverlayOutcome,
    SunlightOutcome,
    analyze_sunlight,
)
from app.modules.analysis.composition import (
    analyze_air_quality_section,
    analyze_geology_context_section,
    analyze_asbestos_section,
    analyze_special_zones_cpk_section,
    analyze_geology_section,
    analyze_soils_section,
    analyze_landslides_section,
    analyze_hydrogeology_section,
    analyze_market_section,
    analyze_noise_section,
)
from app.modules.analysis.domain.additional import REASON_UNEXPECTED_ERROR
from app.modules.analysis.domain.market import REASON_NOT_APPLICABLE as MARKET_NOT_APPLICABLE
from app.schemas.additional import AdditionalConstraintsResult
from app.schemas.analyze import TerrainResult, WarningMessage
from app.schemas.land_cover import LandCoverResult
from app.schemas.market import MarketResult
from app.schemas.source import SourceMetadata
from app.db.session import SessionLocal
from app.modules.analysis.application.accessibility import AccessibilityOutcome, analyze_accessibility
from app.modules.analysis.domain.accessibility import (
    REASON_NO_NETWORK,
    REASON_PROVIDER_ERROR,
    ProviderUnavailable,
)
from app.modules.analysis.domain.accessibility import REASON_NOT_APPLICABLE as REASON_ACCESSIBILITY_NOT_APPLICABLE
from app.modules.analysis.infrastructure.accessibility_bdot import load_bdot_accessibility
from app.core.data_sources import CatalogError
from app.schemas.accessibility import AccessibilityResult
from app.schemas.permits import PermitsResult
from app.services.accessibility import accessibility_warnings, build_accessibility_result, missing_accessibility
from app.services.permits import build_permits_result, missing_permits
from app.modules.analysis.application.geology import GeologyOutcome
from app.modules.analysis.application.landslides import LandslidesOutcome
from app.modules.analysis.domain.geology import REASON_UNEXPECTED_ERROR as GEOLOGY_UNEXPECTED_ERROR
from app.schemas.geology import GeologyResult
from app.modules.analysis.domain.soils import REASON_UNEXPECTED_ERROR as SOILS_UNEXPECTED_ERROR, SoilsOutcome
from app.schemas.soils import SoilsResult
from app.services.soils import build_soils, disabled_soils, failed_soils, soils_sources, soils_warnings
from app.modules.analysis.application.special_zones import CemeteriesOutcome, CpkOutcome, SpaOutcome
from app.modules.analysis.domain.special_zones import REASON_UNEXPECTED_ERROR as ZONES_UNEXPECTED_ERROR
from app.schemas.special_zones import SpecialZonesResult
from app.modules.analysis.application.nuisances import AsbestosOutcome
from app.modules.analysis.domain.nuisances import REASON_UNEXPECTED_ERROR as NUISANCES_UNEXPECTED_ERROR
from app.schemas.nuisances import NuisancesResult
from app.services.nuisances import (
    build_nuisances,
    disabled_nuisances,
    failed_nuisances,
    nuisances_sources,
    nuisances_warnings,
)
from app.services.special_zones import (
    build_special_zones,
    disabled_special_zones,
    failed_special_zones,
    special_zones_sources,
    special_zones_warnings,
)
from app.services.geology import build_geology, disabled_geology, failed_geology, geology_sources, geology_warnings
from app.modules.analysis.domain.landslides import REASON_UNEXPECTED_ERROR as LANDSLIDES_UNEXPECTED_ERROR
from app.schemas.landslides import LandslidesResult
from app.services.landslides import (
    build_landslides,
    disabled_landslides,
    failed_landslides,
    landslides_sources,
    landslides_warnings,
)
from app.services.additional_constraints import (
    additional_sources,
    additional_warnings,
    build_additional_constraints,
    missing_additional,
    terrain_slope_aspect,
)
from app.services.market import build_market_result, market_sources, market_warnings, missing_market

_TO_WGS84 = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)


@dataclass(frozen=True)
class NetworkContexts:
    """Wyniki zapytań sieciowych sekcji opcjonalnych (start równoległy z lokalnymi zapytaniami analizy)."""

    market: MarketResult
    hydrogeology: HydrogeologyOutcome | None
    geometry: BaseGeometry
    reference_date: date
    parcel_identifier: str | None = None
    polygon: bool = False
    noise: OverlayOutcome | None = None
    geology: OverlayOutcome | None = None
    air: AirQualityOutcome | None = None
    landslides: LandslidesOutcome | None = None
    geology_context: GeologyOutcome | None = None
    soils_context: SoilsOutcome | None = None
    special_zones_cpk: CpkOutcome | None = None
    nuisances_asbestos: AsbestosOutcome | None = None


@dataclass(frozen=True)
class OptionalContexts:
    market: MarketResult
    additional_constraints: AdditionalConstraintsResult
    accessibility: AccessibilityResult
    permits: PermitsResult
    landslides: LandslidesResult
    geology: GeologyResult
    soils: SoilsResult
    special_zones: SpecialZonesResult | None = None
    nuisances: NuisancesResult | None = None

    def fields(self) -> dict[str, Any]:
        """Pola ``AnalyzeResponse`` z sekcjami opcjonalnymi."""
        return {
            "market": self.market,
            "additional_constraints": self.additional_constraints,
            "accessibility": self.accessibility,
            "permits": self.permits,
            "landslides": self.landslides,
            "geology": self.geology,
            "soils": self.soils,
            "special_zones": self.special_zones,
            "nuisances": self.nuisances,
        }

    def sources(self) -> list[SourceMetadata]:
        return [
            *market_sources(self.market),
            *additional_sources(self.additional_constraints),
            *landslides_sources(self.landslides),
            *geology_sources(self.geology),
            *soils_sources(self.soils),
            *special_zones_sources(self.special_zones),
            *nuisances_sources(self.nuisances),
        ]

    def warnings(self) -> list[WarningMessage]:
        return [
            *market_warnings(self.market),
            *additional_warnings(self.additional_constraints),
            *accessibility_warnings(self.accessibility),
            *landslides_warnings(self.landslides),
            *geology_warnings(self.geology),
            *soils_warnings(self.soils),
            *special_zones_warnings(self.special_zones),
            *nuisances_warnings(self.nuisances),
        ]


def _market_sync(geometry: BaseGeometry, parcel_identifier: str | None, polygon: bool, reference_date: date) -> MarketResult:
    kinds = list(settings.market_property_kinds)
    common = {
        "kinds": kinds,
        "radius_m": settings.market_radius_m,
        "window_months": settings.market_window_months,
        "reference_date": reference_date,
    }
    if polygon or not parcel_identifier:
        # Wielokąt użytkownika nie ma identyfikatora działki, więc nie wiadomo, którego powiatu rejestru dotyczy.
        outcome = analyze_market_section(parcel_wkt=None, parcel_identifier=None, powiat_code=None, reference_date=reference_date)
        result = build_market_result(outcome, **common)
        return result.model_copy(update={"reason_code": MARKET_NOT_APPLICABLE})
    outcome = analyze_market_section(
        parcel_wkt=geometry.wkt, parcel_identifier=parcel_identifier, powiat_code=parcel_identifier[:4], reference_date=reference_date
    )
    return build_market_result(outcome, **common)


async def _guarded(section: str, fn, *args, fallback):  # type: ignore[no-untyped-def]
    """Sekcja sieciowa w wątku; wyjątek nie przerywa analizy (``fallback`` = „nie ustalono”)."""
    try:
        return await asyncio.to_thread(fn, *args)
    except Exception as exc:  # noqa: BLE001 - sekcja pomocnicza nie może przerwać analizy
        log_analysis_event("section_error", section=section, status=type(exc).__name__)
        return fallback


async def start_network_contexts(
    geometry: BaseGeometry, parcel_identifier: str | None, *, polygon: bool = False
) -> NetworkContexts:
    """Zapytania sieciowe sekcji opcjonalnych (równolegle: rynek, hydrogeologia, hałas, geologia, jakość powietrza)."""
    reference_date = datetime.now(timezone.utc).date()
    point = geometry.representative_point()
    lon, lat = _TO_WGS84.transform(point.x, point.y)
    unknown_overlay = OverlayOutcome("unknown", REASON_UNEXPECTED_ERROR)
    tasks: dict[str, Any] = {}
    if settings.market_context_enabled:
        tasks["market"] = _guarded("market", _market_sync, geometry, parcel_identifier, polygon, reference_date, fallback=missing_market("unknown", REASON_UNEXPECTED_ERROR))
    if settings.additional_constraints_enabled:
        tasks["hydrogeology"] = _guarded("hydrogeology", analyze_hydrogeology_section, geometry.wkt, fallback=HydrogeologyOutcome("unknown", REASON_UNEXPECTED_ERROR))
        tasks["noise"] = _guarded("noise", analyze_noise_section, geometry.wkt, fallback=unknown_overlay)
        tasks["geology"] = _guarded("geology", analyze_geology_section, geometry.wkt, fallback=unknown_overlay)
        tasks["air"] = _guarded("air_quality", analyze_air_quality_section, lat, lon, fallback=AirQualityOutcome("unknown", REASON_UNEXPECTED_ERROR))
    if settings.landslides_enabled:
        tasks["landslides"] = _guarded(
            "landslides", analyze_landslides_section, geometry.wkt,
            fallback=LandslidesOutcome("unknown", LANDSLIDES_UNEXPECTED_ERROR, radius_m=float(settings.landslides_radius_m)),
        )
    if settings.soils_enabled:
        tasks["soils_context"] = _guarded("soils", analyze_soils_section, geometry.wkt, fallback=SoilsOutcome("unknown", SOILS_UNEXPECTED_ERROR))
    if settings.geology_enabled:
        tasks["geology_context"] = _guarded(
            "geology", analyze_geology_context_section, geometry.wkt,
            fallback=GeologyOutcome("unknown", GEOLOGY_UNEXPECTED_ERROR, radius_m=float(settings.geology_radius_m)),
        )
    if settings.special_zones_enabled:
        tasks["special_zones_cpk"] = _guarded(
            "special_zones_cpk", analyze_special_zones_cpk_section, geometry.wkt,
            fallback=CpkOutcome("unknown", ZONES_UNEXPECTED_ERROR, radius_m=float(settings.special_zones_cpk_radius_m)),
        )
    if settings.nuisances_enabled:
        tasks["nuisances_asbestos"] = _guarded(
            "nuisances_asbestos", analyze_asbestos_section, geometry.wkt, None if polygon else parcel_identifier,
            fallback=AsbestosOutcome("unknown", NUISANCES_UNEXPECTED_ERROR, radius_m=float(settings.nuisances_asbestos_radius_m)),
        )
    done = dict(zip(tasks, await asyncio.gather(*tasks.values())))
    return NetworkContexts(
        done.get("market", missing_market("unavailable", "FEATURE_DISABLED")), done.get("hydrogeology"), geometry, reference_date,
        parcel_identifier, polygon, done.get("noise"), done.get("geology"), done.get("air"), done.get("landslides"),
        done.get("geology_context"), done.get("soils_context"), done.get("special_zones_cpk"), done.get("nuisances_asbestos"),
    )


def _sunlight(network: NetworkContexts, terrain: TerrainResult | None) -> SunlightOutcome:
    centroid = network.geometry.centroid
    _, latitude = _TO_WGS84.transform(centroid.x, centroid.y)
    slope, aspect, _ = terrain_slope_aspect(terrain)
    outcome = analyze_sunlight(latitude, network.reference_date.year, slope_deg=slope, aspect_deg=aspect)
    return outcome


def _accessibility(network: NetworkContexts) -> AccessibilityResult:
    """Dostępność: sieć dróg i punkty usług z aktywnych wydań BDOT10k (bez pobierania); wyjątek sekcji nie przerywa analizy."""
    if not settings.accessibility_context_enabled:
        return missing_accessibility("unavailable", "FEATURE_DISABLED")
    if network.polygon:
        return missing_accessibility("no_coverage", REASON_ACCESSIBILITY_NOT_APPLICABLE)
    point = network.geometry.representative_point()  # punkt wewnątrz działki (centroid wklęsłej działki może leżeć poza nią)
    origin = (float(point.x), float(point.y))
    try:
        loaded = load_bdot_accessibility(SessionLocal, origin)
        if loaded is None:
            return missing_accessibility("no_coverage", REASON_NO_NETWORK).model_copy(update={"contract_status": "confirmed"})
        outcome = analyze_accessibility(
            loaded.provider, loaded.poi, origin, network_radius_m=loaded.radius_m, data_as_of=loaded.data_as_of, notes=loaded.notes,
            categories=loaded.categories, paths_included=loaded.paths_included,
        )
    except CatalogError:
        return build_accessibility_result(analyze_accessibility(None, None, None))
    except ProviderUnavailable:
        return build_accessibility_result(AccessibilityOutcome("unavailable", REASON_PROVIDER_ERROR, origin=origin))
    except Exception as exc:  # noqa: BLE001 - nieoczekiwany błąd to „nie ustalono”, nie „brak usług”
        log_analysis_event("section_error", section="accessibility", status=type(exc).__name__)
        return missing_accessibility("unknown", REASON_UNEXPECTED_ERROR)
    return build_accessibility_result(outcome)


def _permits(network: NetworkContexts) -> PermitsResult:
    """Pozwolenia z zaimportowanych plików GUNB (odczyt po numerze działki); wyjątek sekcji nie przerywa analizy."""
    if not settings.permits_context_enabled:
        return missing_permits("unavailable", "FEATURE_DISABLED")
    try:
        return build_permits_result(parcel_identifier=network.parcel_identifier, polygon=network.polygon)
    except Exception as exc:  # noqa: BLE001 - sekcja pomocnicza nie może przerwać analizy
        log_analysis_event("section_error", section="permits", status=type(exc).__name__)
        return missing_permits("unknown", REASON_UNEXPECTED_ERROR, confirmed=True)


def _landslides(network: NetworkContexts) -> LandslidesResult:
    """Osuwiska: wynik zapytania sieciowego mapowany na sekcję; wyłączenie i błąd mapowania są jawnym brakiem."""
    if not settings.landslides_enabled or network.landslides is None:
        return disabled_landslides()
    try:
        return build_landslides(network.landslides)
    except Exception as exc:  # noqa: BLE001
        log_analysis_event("section_error", section="landslides", status=type(exc).__name__)
        return failed_landslides(type(exc).__name__)


def _geology(network: NetworkContexts) -> GeologyResult:
    """Geologia: wynik zapytania sieciowego mapowany na sekcję; wyłączenie i błąd mapowania są jawnym brakiem."""
    if not settings.geology_enabled or network.geology_context is None:
        return disabled_geology()
    try:
        return build_geology(network.geology_context)
    except Exception as exc:  # noqa: BLE001
        log_analysis_event("section_error", section="geology", status=type(exc).__name__)
        return failed_geology(type(exc).__name__)


def _special_zones(
    network: NetworkContexts, cemeteries: CemeteriesOutcome | None, spa: SpaOutcome | None
) -> SpecialZonesResult:
    """Strefy ochronne: CPK z zapytania sieciowego, cmentarze (BDOT10k) i rejestr uzdrowisk z lokalnych wyników; wyłączenie i błąd to jawny brak."""
    if not settings.special_zones_enabled or network.special_zones_cpk is None:
        return disabled_special_zones()
    try:
        return build_special_zones(
            network.special_zones_cpk,
            cemeteries or CemeteriesOutcome("unknown", ZONES_UNEXPECTED_ERROR, radius_m=float(settings.special_zones_cemetery_radius_m)),
            spa or SpaOutcome("unknown", ZONES_UNEXPECTED_ERROR),
        )
    except Exception as exc:  # noqa: BLE001
        log_analysis_event("section_error", section="special_zones", status=type(exc).__name__)
        return failed_special_zones(type(exc).__name__)


def _nuisances(network: NetworkContexts, additional: AdditionalConstraintsResult | None) -> NuisancesResult:
    """Zagrożenia i uciążliwości: azbest z zapytania sieciowego, hałas i powietrze z klas ``additional_constraints``; błąd to jawny brak."""
    if not settings.nuisances_enabled or network.nuisances_asbestos is None:
        return disabled_nuisances()
    try:
        return build_nuisances(network.nuisances_asbestos, additional)
    except Exception as exc:  # noqa: BLE001
        log_analysis_event("section_error", section="nuisances", status=type(exc).__name__)
        return failed_nuisances(type(exc).__name__)


def _soils(network: NetworkContexts) -> SoilsResult:
    """Gleby: wynik zapytania sieciowego mapowany na sekcję; wyłączenie i błąd mapowania są jawnym brakiem."""
    if not settings.soils_enabled or network.soils_context is None:
        return disabled_soils()
    try:
        return build_soils(network.soils_context)
    except Exception as exc:  # noqa: BLE001
        log_analysis_event("section_error", section="soils", status=type(exc).__name__)
        return failed_soils(type(exc).__name__)


def finalize_optional_contexts(
    network: NetworkContexts,
    *,
    terrain: TerrainResult | None,
    land_cover: LandCoverResult | None,
    cemeteries: CemeteriesOutcome | None = None,
    spa: SpaOutcome | None = None,
) -> OptionalContexts:
    """Składa sekcję dodatkowych uwarunkowań z wyników sieciowych, NMT i pokrycia terenu (bez dodatkowych zapytań)."""
    if not settings.additional_constraints_enabled:
        additional = missing_additional("unavailable", "FEATURE_DISABLED")
    else:
        try:
            additional = build_additional_constraints(
                hydro=network.hydrogeology, sunlight=_sunlight(network, terrain), land_cover=land_cover,
                noise=network.noise, geology=network.geology, air=network.air,
                landslides=_landslides(network),
            )
        except Exception as exc:  # noqa: BLE001
            log_analysis_event("section_error", section="additional_constraints", status=type(exc).__name__)
            additional = missing_additional("unknown", REASON_UNEXPECTED_ERROR)
    return OptionalContexts(
        market=network.market,
        additional_constraints=additional,
        accessibility=_accessibility(network),
        permits=_permits(network),
        landslides=_landslides(network),
        geology=_geology(network),
        soils=_soils(network),
        special_zones=_special_zones(network, cemeteries, spa),
        nuisances=_nuisances(network, additional),
    )

