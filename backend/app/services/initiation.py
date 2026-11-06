from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import shapely
from shapely.geometry.base import BaseGeometry

from app.schemas.analyze import (
    AddressAnalyzeRequest,
    AnalyzeInputRequest,
    MapAnalyzeRequest,
    ParcelIdAnalyzeRequest,
    ParcelsAnalyzeRequest,
    PolygonAnalyzeRequest,
    SourceMetadata,
)
from app.services.area_composition import (
    PartInput,
    build_composition,
    parcels_display_name,
    polygon_display_name,
)
from app.services.area_geometry import (
    area_geometry_sha256,
    area_identifier,
    ensure_parcel_count,
    ensure_within_area_limit,
    polygon_geometry_from_geojson,
    repaired_parcel_geometry,
    union_parts,
)
from app.services.geometry import parse_parcel_geometry, to_puwg1992
from app.services.uldk import (
    InvalidUldkResponseError,
    ParcelLookupResult,
    ParcelNotFoundError,
    UldkParcelResult,
    UldkServiceUnavailableError,
    ULDK_BASE_URL,
    get_parcel_by_id,
    get_parcel_by_xy,
)

# Jednoczesne zapytania do publicznego ULDK przy analizie kilku działek — uprzejme obciążenie usługi GUGiK.
ULDK_AREA_CONCURRENCY = 4
# Do ustalenia gminy wielokąta wystarczy kilka punktów reprezentatywnych jego części.
POLYGON_TERYT_SAMPLE_POINTS = 3
USER_POLYGON_SOURCE_NAME = "user_polygon"


class AddressNotFoundError(Exception):
    """Podany adres nie zwrócił żadnych wyników geokodowania UUG."""


async def resolve_parcel(payload: AnalyzeInputRequest) -> ParcelLookupResult:
    """
    Normalizuje ścieżki wejścia użytkownika do jednego ParcelLookupResult.

    Routing jest deterministyczny i oparty wyłącznie o isinstance(), bez heurystyk
    ani interpretowania tekstowych pól metody. Ścieżki mapy i adresu używają
    jawnie wybranych współrzędnych (WGS84) i mogą propagować
    CoordinatesOutsidePolandError, ParcelNotFoundError i UldkServiceUnavailableError.
    Ścieżka identyfikatora może propagować InvalidParcelIdentifierError,
    ParcelNotFoundError i UldkServiceUnavailableError.

    Ścieżki ``parcels`` i ``polygon`` (AU-211) zwracają sumę geometrii z opisem składu terenu; limity i niepoprawna
    geometria kończą się ``AreaLimitExceededError``/``InvalidAreaGeometryError`` (HTTP 422).

    Analiza adresowa NIE geokoduje ponownie tekstu zapytania i nigdy nie wybiera
    po cichu pierwszej sugestii — wymaga współrzędnych jawnie wybranego wyniku.
    """
    if isinstance(payload, MapAnalyzeRequest):
        x, y = to_puwg1992(payload.lon, payload.lat)
        return await get_parcel_by_xy(x, y)

    if isinstance(payload, AddressAnalyzeRequest):
        # Analiza używa DOKŁADNIE wybranej przez użytkownika sugestii — nie
        # geokoduje ponownie tekstu ani nie wybiera po cichu pierwszego wyniku.
        # Współrzędne wybranej sugestii są w WGS84 i tu przeliczane do EPSG:2180.
        x, y = to_puwg1992(payload.selected_lon, payload.selected_lat)
        return await get_parcel_by_xy(x, y)

    if isinstance(payload, ParcelIdAnalyzeRequest):
        raw = await get_parcel_by_id(payload.parcel_identifier)
        source = SourceMetadata(
            source_id="uldk",
            source_name="ULDK",
            source_url=ULDK_BASE_URL,
            fetched_at=datetime.now(timezone.utc),
            confidence=1.0,
            manual_review_required=False,
        )
        return ParcelLookupResult(
            parcel_identifier=raw.parcel_identifier,
            wkt=raw.geometry_wkt,
            teryt=raw.teryt,
            source_metadata=source,
        )

    if isinstance(payload, ParcelsAnalyzeRequest):
        return await resolve_parcels(payload)

    if isinstance(payload, PolygonAnalyzeRequest):
        return await resolve_polygon(payload)

    raise TypeError(f"Nieobsługiwany typ żądania analizy: {type(payload)!r}")


async def resolve_parcels(payload: ParcelsAnalyzeRequest) -> ParcelLookupResult:
    """Teren z kilku działek ULDK: pobranie, naprawa, suma geometrii, limity i skład terenu.

    Nieznana działka kończy żądanie błędem 404 z jej identyfikatorem, niedostępność ULDK błędem 503; żadna działka nie
    jest po cichu pomijana, bo analiza obejmowałaby inny teren niż wskazany.
    """
    identifiers = payload.parcel_identifiers
    ensure_parcel_count(len(identifiers))
    semaphore = asyncio.Semaphore(ULDK_AREA_CONCURRENCY)

    async def fetch(identifier: str) -> tuple[UldkParcelResult, datetime]:
        async with semaphore:
            fetched_at = datetime.now(timezone.utc)
            try:
                return await get_parcel_by_id(identifier), fetched_at
            except ParcelNotFoundError as exc:
                raise ParcelNotFoundError(f"Nie znaleziono działki {identifier} w ULDK.") from exc

    outcomes = await asyncio.gather(*(fetch(item) for item in identifiers), return_exceptions=True)
    for outcome in outcomes:  # pierwszy błąd w kolejności żądania, niezależnie od kolejności zakończenia
        if isinstance(outcome, BaseException):
            raise outcome
    fetched = [item for item in outcomes if not isinstance(item, BaseException)]

    geometries = [repaired_parcel_geometry(parse_parcel_geometry(raw.geometry_wkt)) for raw, _ in fetched]
    union, overlap = union_parts(geometries)
    ensure_within_area_limit(union)
    gmina_codes = {raw.parcel_identifier[:6] for raw, _ in fetched}
    warnings = []
    if len(gmina_codes) > 1:
        warnings.append(
            "Teren obejmuje działki z różnych gmin — plany MPZP i POG sprawdzono dla geometrii sumy, ale dane "
            "przypisane do gminy (np. import POG na żądanie) nie zostały wybrane dla żadnej z nich."
        )
    composition = build_composition(
        "parcels",
        [
            PartInput(
                label=raw.parcel_identifier,
                geometry=geometry,
                parcel_identifier=raw.parcel_identifier,
                teryt=raw.teryt or None,
                source_name="ULDK",
                fetched_at=fetched_at,
            )
            for (raw, fetched_at), geometry in zip(fetched, geometries, strict=True)
        ],
        union,
        overlap,
        display_name=parcels_display_name([raw.parcel_identifier for raw, _ in fetched], payload.label),
        warnings=warnings,
    )
    source = SourceMetadata(
        source_id="uldk",
        source_name="ULDK",
        source_url=ULDK_BASE_URL,
        fetched_at=max(fetched_at for _, fetched_at in fetched),
        confidence=1.0,
        manual_review_required=False,
    )
    return ParcelLookupResult(
        parcel_identifier=area_identifier("parcels", composition.geometry_sha256),
        wkt=union.wkt,
        teryt=fetched[0][0].teryt if len(gmina_codes) == 1 else None,
        source_metadata=source,
        composition=composition,
        part_geometries=tuple(geometries),
    )


async def resolve_polygon(payload: PolygonAnalyzeRequest) -> ParcelLookupResult:
    """Teren z wielokąta użytkownika: walidacja w EPSG:2180, limity, gmina z ULDK (jeśli da się ustalić) i skład."""
    geometry = polygon_geometry_from_geojson(payload.geometry)
    polygons = [part for part in shapely.get_parts(geometry) if part.geom_type == "Polygon"]
    teryt, teryt_warnings = await _polygon_teryt(polygons)
    now = datetime.now(timezone.utc)
    notes = [
        "Obszar narysowany przez użytkownika nie jest działką ewidencyjną: jego granice nie są urzędowe, a wyniki "
        "dotyczą tej geometrii, nie granic własności.",
        *teryt_warnings,
    ]
    composition = build_composition(
        "polygon",
        [
            PartInput(
                label="Wielokąt" if len(polygons) == 1 else f"Część {index}",
                geometry=polygon,
                source_name=USER_POLYGON_SOURCE_NAME,
                fetched_at=now,
            )
            for index, polygon in enumerate(polygons, start=1)
        ],
        geometry,
        0.0,
        display_name=polygon_display_name(geometry.area, payload.label),
        warnings=notes,
    )
    source = SourceMetadata(
        source_id=None,
        source_name=USER_POLYGON_SOURCE_NAME,
        source_url=None,
        fetched_at=now,
        confidence=1.0,
        manual_review_required=False,
    )
    return ParcelLookupResult(
        parcel_identifier=area_identifier("polygon", area_geometry_sha256(geometry)),
        wkt=geometry.wkt,
        teryt=teryt,
        source_metadata=source,
        composition=composition,
        part_geometries=tuple(polygons),
    )


async def _polygon_teryt(polygons: list[BaseGeometry]) -> tuple[str | None, list[str]]:
    """Gmina wielokąta z ULDK dla punktów reprezentatywnych; niejednoznaczność albo błąd to jawne ostrzeżenie."""

    async def lookup(polygon: BaseGeometry) -> str | None:
        point = polygon.representative_point()
        try:
            result = await get_parcel_by_xy(point.x, point.y)
        except (ParcelNotFoundError, UldkServiceUnavailableError, InvalidUldkResponseError):
            return None
        return result.teryt

    samples = polygons[:POLYGON_TERYT_SAMPLE_POINTS]
    found = [item for item in await asyncio.gather(*(lookup(polygon) for polygon in samples)) if item]
    codes = {item[:6] for item in found}
    if len(codes) == 1:
        return found[0], []
    if not codes:
        return None, [
            "Nie ustalono gminy wielokąta (punkt poza działką albo ULDK niedostępny) — dane przypisane do gminy, np. POG, "
            "mogły nie zostać sprawdzone; wynik tych sekcji należy zweryfikować."
        ]
    return None, [
        "Wielokąt obejmuje obszary z różnych gmin — dane przypisane do gminy (np. import POG na żądanie) nie zostały "
        "wybrane dla żadnej z nich."
    ]
