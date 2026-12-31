from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal, Self, Union

from pydantic import (
    BaseModel,
    Field,
    SerializerFunctionWrapHandler,
    computed_field,
    field_validator,
    model_serializer,
    model_validator,
)

from app.schemas.area import (
    AREA_LABEL_MAX_LENGTH,
    AREA_MAX_HECTARES,
    AREA_MAX_PARCELS,
    AREA_MAX_VERTICES,
    AREA_MIN_PARCELS,
    AreaComposition,
    normalize_polygon_geojson,
)
from app.schemas.egib import EgibResult
from app.schemas.accessibility import AccessibilityResult
from app.schemas.additional import AdditionalConstraintsResult
from app.schemas.permits import PermitsResult
from app.schemas.market import MarketResult
from app.schemas.land_cover import LandCoverResult
from app.schemas.bdot_context import NeighbourBuildingsResult, RoadContextResult
from app.schemas.power_lines import PowerLinesResult
from app.schemas.landslides import LandslidesResult
from app.schemas.heritage import HeritageResult
from app.schemas.geology import GeologyResult
from app.schemas.soils import SoilsResult
from app.schemas.special_zones import SpecialZonesResult
from app.schemas.nuisances import NuisancesResult
from app.schemas.mpzp import (
    EVIDENCE_REGION_FIELD,
    LLM_PROVENANCE_FIELDS,
    REFERENCE_TRACE_FIELD,
    EvidenceRegion,
    MpzpGeneralProvision,
    ReferenceTrace,
)

from app.core.access_control import make_analysis_token
from app.core.request_id import get_request_id

from app.schemas.warning_consolidation import consolidate_warnings, unique_sources
from app.schemas.source import (
    CatalogMetadataSource,
    Completeness,
    FormalDocumentSource,
    SectionQualityMatrix,
    SourceMetadata,
    WarningMessage,
)
from app.shared.planning_compatibility_text import (
    COMPATIBILITY_INFORMATIONAL_NOTICE,
    LEGACY_AGGREGATION_NOTE,
)
from app.shared.mpzp_status_text import MpzpStatusValue
from app.shared.provenance import is_verified_https_url
from app.shared.zone_symbol import (
    ZONE_SYMBOL_MAX_LENGTH,
    ZONE_SYMBOL_MAX_RAW_LENGTH,
    ZONE_SYMBOL_RULES_VERSION,
)
from app.shared.planning_status import (
    COVERAGE_STATUS_ALIASES,
    LEGACY_LEGAL_STATUSES,
    LEGAL_STATUS_ALIASES,
    LEGAL_STATUS_VALUES,
    CoverageStatus,
    DataAvailability,
    LegalStatus,
    canonical_coverage_status,
    official_status_code,
    upgrade_legacy_legal_status,
)

# 2.5 (AU-105, ADR-023): discovery POG w Rejestrze Urbanistycznym przez WFS ``app-pog`` (4 zapytania z ``bbox`` kafla, budżet
# ≤ 6 żądań) zamiast WMS GetFeatureInfo punkt × warstwa. Poprzedni silnik czytał ``bbox`` WMS w osiach wschód,północ, a RU
# oczekuje północ,wschód — odpytywał lustrzane współrzędne, więc wyniki zapisane w 2.4 bywały fałszywe (``binding`` poza
# gminami z POG, przeoczony POG) i nie są serwowane z cache jako trafienie. ``raw_attributes.discovery.layers[*]`` niesie
# ``matched_wfs_type`` (``matched_wms_layer`` jest ``null``), a ``raw_legal_status`` to URI kodu INSPIRE z atrybutu ``status``.
# 2.6 (ADR-026): krajowy stan POG — ``registry_state_id`` (numer stanu rejestru, z którego policzono wynik) i
# ``pinned_act_versions`` (identyfikator i ``content_hash`` każdej wersji aktu użytej w analizie); wyniki sprzed zmiany nie mają
# przypięcia i nie są serwowane z cache jako trafienie.
# 2.7 (AU-110, issue 303): ``topological_slivers`` — artefakty styku sąsiednich stref (udział < ``POG_SLIVER_MIN_PCT`` ORAZ pole <
# ``POG_SLIVER_MIN_SQM``) są poza ``zones``, zachowane z flagą ``topological_sliver``; wcześniejsze wyniki mają je w ``zones``.
POG_RESULT_SCHEMA_VERSION = "2.7"


class MapAnalyzeRequest(BaseModel):
    method: Literal["map"] = Field(
        description="Metoda wejścia oparta o punkt kliknięty na mapie.",
        json_schema_extra={"example": "map"},
    )
    lon: float = Field(
        ge=-180.0,
        le=180.0,
        description=(
            "Długość geograficzna punktu kliknięcia w WGS84 (EPSG:4326). "
            "Wartość zostanie przeliczona do EPSG:2180 przed zapytaniem ULDK."
        ),
        json_schema_extra={"example": 19.9449799},
    )
    lat: float = Field(
        ge=-90.0,
        le=90.0,
        description="Szerokość geograficzna punktu kliknięcia w WGS84 (EPSG:4326).",
        json_schema_extra={"example": 50.0646501},
    )


class AddressAnalyzeRequest(BaseModel):
    method: Literal["address"] = Field(
        description="Metoda wejścia oparta o jawnie wybraną sugestię adresową.",
        json_schema_extra={"example": "address"},
    )
    query: str = Field(
        min_length=3,
        max_length=500,
        description=(
            "Etykieta wybranego adresu (do kontekstu i audytu). NIE jest ponownie "
            "geokodowana — analiza używa jawnie wybranych współrzędnych."
        ),
        json_schema_extra={"example": "Marki, Generała Władysława Andersa 1"},
    )
    # Współrzędne DOKŁADNIE wybranej przez użytkownika sugestii (WGS84). Wymagane,
    # aby analiza nigdy nie wybierała po cichu pierwszego wyniku geokodowania.
    selected_lon: float = Field(
        ge=-180.0,
        le=180.0,
        description="Długość geograficzna wybranej sugestii w WGS84 (EPSG:4326).",
        json_schema_extra={"example": 21.105},
    )
    selected_lat: float = Field(
        ge=-90.0,
        le=90.0,
        description="Szerokość geograficzna wybranej sugestii w WGS84 (EPSG:4326).",
        json_schema_extra={"example": 52.32},
    )
    selected_result_id: str | None = Field(
        default=None,
        max_length=200,
        description="Opcjonalny, stabilny identyfikator wybranej sugestii z wyszukiwarki.",
        json_schema_extra={"example": "hash:9f2c1a0b4d5e6f70"},
    )


class ParcelIdAnalyzeRequest(BaseModel):
    method: Literal["parcel_id"] = Field(
        description="Metoda wejścia oparta o identyfikator działki ewidencyjnej.",
        json_schema_extra={"example": "parcel_id"},
    )
    parcel_identifier: str = Field(
        min_length=5,
        max_length=50,
        description=("Identyfikator działki ewidencyjnej w formacie ULDK, np. 122101_1.0001.1234/2."),
        json_schema_extra={"example": "122101_1.0001.1234/2"},
    )


def _clean_label(value: str | None) -> str | None:
    """Etykieta terenu: zwinięte białe znaki, bez znaków sterujących; pusta po przycięciu → ``None``."""
    if value is None:
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("Etykieta terenu nie może zawierać znaków sterujących.")
    collapsed = " ".join(value.split())
    return collapsed or None


class ParcelsAnalyzeRequest(BaseModel):
    method: Literal["parcels"] = Field(
        description="Metoda wejścia: teren złożony z kilku działek ewidencyjnych (AU-211).",
        json_schema_extra={"example": "parcels"},
    )
    parcel_identifiers: list[str] = Field(
        description=(
            f"Identyfikatory działek ULDK ({AREA_MIN_PARCELS}–{AREA_MAX_PARCELS}, bez powtórzeń). Analiza obejmuje sumę ich "
            f"geometrii (do {AREA_MAX_HECTARES:.0f} ha) i rozbija wynik na działki składowe."
        ),
        json_schema_extra={"example": ["141801_4.0701.23/7", "141801_4.0701.23/8"]},
    )
    label: str | None = Field(
        default=None,
        max_length=AREA_LABEL_MAX_LENGTH,
        description="Opcjonalna nazwa terenu do raportu i plików do pobrania.",
    )

    @field_validator("parcel_identifiers")
    @classmethod
    def validate_parcel_identifiers(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value]
        if len(cleaned) < AREA_MIN_PARCELS:
            raise ValueError(
                f"Podaj co najmniej {AREA_MIN_PARCELS} działki albo użyj metody parcel_id dla pojedynczej działki."
            )
        if len(cleaned) > AREA_MAX_PARCELS:
            raise ValueError(f"Podano {len(cleaned)} działek; limit to {AREA_MAX_PARCELS}.")
        for item in cleaned:
            if not 5 <= len(item) <= 50:
                raise ValueError("Identyfikator działki ma od 5 do 50 znaków.")
        duplicates = sorted({item for item in cleaned if cleaned.count(item) > 1})
        if duplicates:
            raise ValueError("Identyfikatory działek nie mogą się powtarzać: " + ", ".join(duplicates) + ".")
        return cleaned

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: str | None) -> str | None:
        return _clean_label(value)


class PolygonAnalyzeRequest(BaseModel):
    method: Literal["polygon"] = Field(
        description="Metoda wejścia: wielokąt narysowany przez użytkownika (AU-211).",
        json_schema_extra={"example": "polygon"},
    )
    geometry: dict[str, Any] = Field(
        description=(
            f"Geometria GeoJSON typu Polygon albo MultiPolygon w WGS84 (lon, lat): do {AREA_MAX_VERTICES} wierzchołków "
            f"i {AREA_MAX_HECTARES:.0f} ha. Pierścienie muszą być zamknięte. Wielokąt nieprawidłowy (np. samoprzecinający "
            "się) jest odrzucany z kodem 422, a nie naprawiany po cichu."
        ),
        json_schema_extra={
            "example": {
                "type": "Polygon",
                "coordinates": [[[21.0, 52.2], [21.001, 52.2], [21.001, 52.201], [21.0, 52.201], [21.0, 52.2]]],
            }
        },
    )
    label: str | None = Field(
        default=None,
        max_length=AREA_LABEL_MAX_LENGTH,
        description="Opcjonalna nazwa terenu do raportu i plików do pobrania.",
    )

    @field_validator("geometry")
    @classmethod
    def validate_geometry(cls, value: dict[str, Any]) -> dict[str, Any]:
        return normalize_polygon_geojson(value)

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: str | None) -> str | None:
        return _clean_label(value)


AnalyzeInputRequest = Union[
    MapAnalyzeRequest, AddressAnalyzeRequest, ParcelIdAnalyzeRequest, ParcelsAnalyzeRequest, PolygonAnalyzeRequest
]

AnalyzeRequest = Annotated[
    AnalyzeInputRequest,
    Field(discriminator="method"),
]


class AnalyzeResumeRequest(BaseModel):
    analysis_id: int = Field(
        gt=0,
        description=(
            "Identyfikator analizy oczekującej na ręczne podanie symbolu strefy (status='waiting_for_zone_symbol')."
        ),
        json_schema_extra={"example": 123},
    )
    access_token: str | None = Field(
        default=None,
        max_length=512,
        description=(
            "Token dostępu z pola ``access_token`` odpowiedzi analizy (AU-005). "
            "Alternatywnie nagłówek ``X-Analysis-Token``. Bez poprawnego tokenu "
            "endpoint zwraca 403 — niezależnie od tego, czy analiza istnieje."
        ),
        json_schema_extra={"example": "wartość z odpowiedzi POST /analyze"},
    )
    zone_symbol: str = Field(
        min_length=1,
        max_length=ZONE_SYMBOL_MAX_RAW_LENGTH,
        description=(
            "Symbol strefy MPZP odczytany przez użytkownika z mapy rastrowej. "
            "Serwer sprowadza go do formy kanonicznej (NFKC, przycięcie, zwinięcie "
            f"białych znaków) i dopiero ją waliduje: do {ZONE_SYMBOL_MAX_LENGTH} znaków, "
            "litery, cyfry, '. _ / - , + ( )' i pojedyncze spacje wewnętrzne."
        ),
        json_schema_extra={"example": "146 MN"},
    )


# 1.1 (AU-210): ``metrics`` niesie długość, szerokość (minimalny prostokąt obrysu) i współczynnik kształtu, a ``boundary`` —
# numerowaną tabelę wierzchołków obrysu w EPSG:2180 i WGS84 z długościami odcinków. Wartości wynikają z geometrii zapisanej
# z analizą, więc starsze snapshoty odczytane po zmianie je mają, ale cache sprzed zmiany nie jest trafieniem.
GEOMETRY_RESULT_SCHEMA_VERSION = "1.1"
# Tabela w odpowiedzi API jest ograniczona (obrys z ULDK bywa bardzo długi); pełna lista jest w plikach do pobrania.
BOUNDARY_POINTS_API_LIMIT = 2000


class GeometryMetrics(BaseModel):
    area_sqm: float = Field(
        ge=0.0,
        description="Pole powierzchni działki w metrach kwadratowych.",
        json_schema_extra={"example": 1250.5},
    )
    area_ha: float = Field(
        ge=0.0,
        description="Pole powierzchni działki w hektarach.",
        json_schema_extra={"example": 0.12505},
    )
    perimeter_m: float = Field(
        ge=0.0,
        description="Obwód działki w metrach.",
        json_schema_extra={"example": 146.2},
    )
    is_valid: bool = Field(
        description="Czy geometria przeszła walidację Shapely.",
        json_schema_extra={"example": True},
    )
    geometry_repaired: bool = Field(
        description="Czy geometria była naprawiana przed obliczeniami.",
        json_schema_extra={"example": False},
    )
    length_m: float | None = Field(
        default=None,
        ge=0.0,
        description=(
            "Długość: dłuższy bok minimalnego prostokąta obrysu (EPSG:2180), w metrach. null — geometria zdegenerowana "
            "(brak wymiaru to nie 0 m)."
        ),
        json_schema_extra={"example": 47.3},
    )
    width_m: float | None = Field(
        default=None,
        ge=0.0,
        description="Szerokość: krótszy bok minimalnego prostokąta obrysu (EPSG:2180), w metrach. null — jak wyżej.",
        json_schema_extra={"example": 25.4},
    )
    shape_factor: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description=(
            "Współczynnik kształtu 4·π·P / O² (P — pole, O — obwód w EPSG:2180, z otworami): 1 dla koła, im mniej, "
            "tym bardziej wydłużony albo powycinany obrys. null — geometria zdegenerowana."
        ),
        json_schema_extra={"example": 0.81},
    )


class BoundaryPoint(BaseModel):
    """Wierzchołek obrysu geometrii (AU-210): numer, współrzędne w EPSG:2180 i WGS84, długość odcinka do następnego."""

    number: int = Field(ge=1, description="Numer ciągły wierzchołka w obrysie, od 1.")
    part: int = Field(ge=1, description="Numer części obrysu (wielokąta w MultiPolygon), od 1.")
    ring: int = Field(ge=0, description="0 — kontur zewnętrzny, ≥1 — kolejny otwór.")
    x_2180_m: float = Field(description="Współrzędna wschodnia (easting) w EPSG:2180, w metrach.")
    y_2180_m: float = Field(description="Współrzędna północna (northing) w EPSG:2180, w metrach.")
    lon: float = Field(description="Długość geograficzna WGS84 (EPSG:4326).")
    lat: float = Field(description="Szerokość geograficzna WGS84 (EPSG:4326).")
    segment_length_m: float = Field(
        ge=0.0, description="Długość odcinka do następnego wierzchołka pierścienia (ostatni łączy się z pierwszym), w m."
    )


class BoundaryPointsTable(BaseModel):
    """Tabela wierzchołków obrysu z adnotacją o źródle i stanie geometrii (AU-210)."""

    schema_version: str = GEOMETRY_RESULT_SCHEMA_VERSION
    point_count: int = Field(ge=0, description="Liczba wszystkich wierzchołków obrysu (bez powtórzenia zamykającego).")
    ring_count: int = Field(ge=0, description="Liczba pierścieni (konturów zewnętrznych i otworów).")
    truncated: bool = Field(
        default=False,
        description=f"Prawda, gdy ``points`` zawiera tylko pierwsze {BOUNDARY_POINTS_API_LIMIT} wierzchołków; pełną listę niosą pliki do pobrania.",
    )
    geometry_state: Literal["valid", "repaired"] = Field(
        description="Stan geometrii: valid — przeszła walidację OGC; repaired — naprawiona ``make_valid`` przed obliczeniami."
    )
    source_name: str = Field(description="Nazwa źródła geometrii (np. ULDK).")
    fetched_at: datetime | None = Field(default=None, description="Czas pobrania geometrii ze źródła.")
    annotation: str = Field(
        description=(
            "Adnotacja o pochodzeniu: wierzchołki obrysu geometrii ze źródła, a nie numerowane punkty graniczne "
            "z rejestru EGiB; układ EPSG:2180 (x — wschód, y — północ) i WGS84."
        )
    )
    points: list[BoundaryPoint] = Field(default_factory=list)


class ParcelGeometryResponse(BaseModel):
    parcel_identifier: str = Field(
        description="Identyfikator działki ewidencyjnej.",
        json_schema_extra={"example": "122101_1.0001.1234/2"},
    )
    geometry_geojson: dict[str, Any] = Field(
        description="Geometria działki w WGS84 (EPSG:4326) jako GeoJSON dla frontendu.",
        json_schema_extra={
            "example": {
                "type": "MultiPolygon",
                "coordinates": [[[[19.94, 50.06], [19.95, 50.06], [19.94, 50.06]]]],
            }
        },
    )
    metrics: GeometryMetrics = Field(
        description="Metryki geometryczne obliczone w EPSG:2180.",
        json_schema_extra={
            "example": {
                "area_sqm": 1250.5,
                "area_ha": 0.12505,
                "perimeter_m": 146.2,
                "is_valid": True,
                "geometry_repaired": False,
            }
        },
    )
    source: SourceMetadata = Field(
        description="Metadane źródła geometrii działki.",
        json_schema_extra={
            "example": {
                "source_name": "ULDK",
                "source_url": "https://uldk.gugik.gov.pl/",
                "fetched_at": "2026-07-02T12:00:00Z",
                "confidence": 0.95,
                "manual_review_required": False,
            }
        },
    )
    buildable_area_geojson: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Obszar zabudowy po technicznym odsunięciu od granicy działki, "
            "jako GeoJSON Feature w WGS84 (EPSG:4326). To techniczne "
            "przybliżenie (is_technical_approximation=True w properties), "
            "nie ostateczna linia zabudowy z MPZP i nie geometria netto po "
            "odjęciu stref ochronnych sieci. None gdy odsunięcie zredukowało "
            "obszar do zera."
        ),
        json_schema_extra={
            "example": {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[19.941, 50.061], [19.949, 50.061], [19.941, 50.061]]],
                },
                "properties": {
                    "layer": "buildable_area",
                    "setback_m": 4.0,
                    "is_technical_approximation": True,
                },
            }
        },
    )
    boundary: BoundaryPointsTable | None = Field(
        default=None,
        description=(
            "Numerowana tabela wierzchołków obrysu (AU-210) z długościami odcinków, w EPSG:2180 i WGS84, z adnotacją "
            "o źródle i stanie geometrii. null — odpowiedź sprzed tej sekcji."
        ),
    )


MpzpAssignmentMethod = Literal["vector_intersection", "document_candidate", "manual_user_input", "legacy"]
# 2.2 (PV3-04): symbole stref ze spacjami i przecinkami są przyjmowane i dopasowywane
# w tekście tolerancyjnie na odstępy, więc wynik parsera dla tego samego dokumentu
# może się różnić od zapisanego przed zmianą; ręczny dowód niesie też oryginał wpisu.
# 2.3 (PV3-07): parametry parsera pochodzą z silnika leksykonu (``mpzp-parser/3.0-det``): inne
# sformułowania są rozpoznawane, a wartości niosą strategię i flagi przeróbek zapisu; wynik
# zapisany parserem ``2.0`` nie jest serwowany z cache jako trafienie.
# 2.5 (PV3-09): ``confidence`` jest skalibrowanym prawdopodobieństwem poprawności z cech dowodu
# (nie iloczynem stałych mnożników), a ``manual_review_required`` odpowiada zmierzonemu progowi;
# evidence niesie ``confidence_band`` i ``confidence_calibration``. Zapisy 2.4 i starsze mają
# pewność z poprzednich reguł (bez pasma) i nie są serwowane z cache jako trafienie.
# 2.4 (PV3-08): evidence parametru niesie ``conditions`` i ``value_kind``; wartości warunkowe
# (inna wysokość dla dachu płaskiego) nie są już sprzecznością, a płaskie pola strefy są ``null``,
# gdy nie ma jednej wartości bezwarunkowej. Snapshot 2.3 i starsze czytają się jako wartości
# bezwarunkowe; ich wyniki nie są serwowane z cache.
# 2.6 (PV3-21): zapisy opisowe (przeznaczenie, zakazy, ochrona środowiska, dachy) z jednego silnika
# domenowego wspólnego z regułami planistycznymi (``mpzp-parser/3.1-det``): przeznaczenie także z etykiety
# i listy podpunktów, zakazy przełamane w wierszu, liczby dziesiętne w zakazie; zapisy 2.5 nie są trafieniem.
# 2.7 (AU-004): odpowiedź niesie sekcję ``mpzp_discovery`` — listę aktów wskazanych przez KIMPZP w punktach
# działki (numer uchwały, daty, linki tekstu/legendy/BIP, zmiany) i rozłączny status źródła; przy kilku aktach
# ``plan_id``/dokument nie są wybierane. Zapisy 2.6 nie mają sekcji i nie są serwowane z cache jako trafienie.
# 2.8 (AU-101, Task 22.1): odpowiedź niesie ``mpzp_acts[]`` — akty MPZP z Rejestru Urbanistycznego i KIMPZP scalone po
# numerze uchwały, z przecięciem granicy aktu z działką (EPSG:2180: ``intersection_area_sqm``/``intersection_pct``),
# dokumentem, statusem prawnym i pierwszeństwem informacyjnym (``mpzp-act-precedence/1.0``). Akty nie są strefami.
# Zapisy 2.7 nie mają pola i nie są serwowane z cache jako trafienie.
# 2.9 (AU-102, Task 22.2): parser (``mpzp-parser/3.2-det``) rozwija zakresy symboli („1KDZ-11KDZ”), rozpoznaje wprowadzenia
# sekcji („Ustalenia szczegółowe dla terenu…”, zdanie wyznaczające strefę) i więcej zapisów opisowych (karty terenu), dowód
# opisowy niesie stronę z bloku strefy, a brak sekcji ma jawny powód (``ZONE_NOT_IN_DOCUMENT``, ``SCANNED_NO_OCR``) zamiast
# ogólnego ``ZONE_SECTION_NOT_FOUND`` — zapis 2.8 nie jest trafieniem cache.
# 3.0 (AU-103, Task 22.3): ``mpzp_status`` — rozłączny stan ustalenia MPZP (``available|ambiguous|no_match|no_coverage|
# unavailable|unknown``) z ``reason_code``, kanałami i źródłem rozstrzygającym; zapis 2.x nie ma stanu.
# 3.1 (MP-03, ADR-035): strefa niesie ``parameter_statuses`` (stan każdej pary strefa–parametr: ``stated``,
# ``not_stated_in_text``, ``on_drawing``, ``unresolved``, ``not_checked``, z powodem i cytatem, wiele wartości z warunkami)
# i ``descriptive_provisions`` (ustalenia opisowe z cytatem i stroną); ostrzeżenie ``MPZP_PARAMETERS_NOT_IN_FLAT_CONTRACT``
# nie jest już emitowane. Pola płaskie i ``parameters`` bez zmian (okres przejściowy) — zapis 3.0 nie jest trafieniem cache.
# 3.2 (MP-05, ADR-036): adres tekstu aktu pochodzi z RU (dokument uchwalający → ``lacze``), a z KIMPZP dopiero gdy RU go
# nie ma — ``mpzp_acts[].document_channel`` mówi, który kanał dał adres; ``mpzp_status.document_selection`` niesie
# łańcuch aktów (plan, zmiany, uchylenia, statusy i daty), akt z tekstem właściwym na dzień analizy albo jawny powód
# (kod + lista aktów) zamiast pustego wyniku; reguła pierwszeństwa 1.1 (jawne uchylenie → ``superseded``). Zapis 3.1
# nie ma tych pól i nie jest trafieniem cache.
# 3.3 (MP-06, ADR-037): wartości odczytane z indeksu offline aktów niosą ``index_ref`` (identyfikator wersji aktu w
# indeksie, data odczytu, identyfikator wartości, status przeglądu ``auto|auto_agreed|needs_review|reviewed`` i oznaczenie
# dla użytkownika) — w ``parameters[]``, ``parameter_statuses[].values[]`` i ``descriptive_provisions[]``; wartość
# z toru w żądaniu nie ma ``index_ref``. (MP-11 dokłada do tej samej wersji pola odwołań §/ust./pkt.) Zapis 3.2 nie jest
# trafieniem cache.
# 3.4 (MP-06, przyrost 2): ``index_ref`` dostaje opcjonalne ``unverified_since``/``verification_label`` (wersja aktu
# „niezweryfikowana od <data>” po 3 nieudanych próbach odczytu dokumentu) i ``review_carried_from`` (odnośnik do decyzji
# przeglądu przeniesionej z poprzedniej wersji aktu); ostrzeżenie ``MPZP_INDEX_UNVERIFIED``. Zapis 3.3 nie jest trafieniem cache.
# 3.5 (MP-08, MP-12, MP-16, 2026-12-06): wartość ze skanu niesie opcjonalne ``evidence_region`` (prostokąt słów wartości na
# stronie, punkty PDF) i flagi jakości strony (``ocr_page_weak``/``ocr_page_unreadable``); tryb ``v3`` czyta tabele macierzowe
# parametrów (``extraction_strategy = table_matrix``, flaga ``table_cell``); leksykon 1.1 (wysokość elewacji/attyki/kalenicy
# budynku). Kanał RU dostaje kod ``MPZP_RU_FEED_ABSENT`` (gmina nieobecna w wykazie RU). Zapis 3.4 nie jest trafieniem cache.
# 3.7 (reguła pierwszeństwa 1.2, ADR-036): uchylenie działa tylko w granicach aktu uchylającego; udział i geometria
# przecięcia aktu częściowo uchylonego nie obejmują części przejętej przez następcę (``MPZP_ACT_REPEAL_PARTIAL``,
# ``MPZP_ACT_REPEAL_SCOPE_UNKNOWN``). Zapis 3.6 nie jest trafieniem cache.
# 3.8 (reguła ``mpzp-dominant-act/1.0``, ADR-036): przy aktach w rozłącznych częściach działki tekst aktu obejmującego
# co najmniej 95% działki jest czytany z zastrzeżeniem ``document_selection.dominant_act``. Zapis 3.7 nie jest
# trafieniem cache.
# 3.9 (ADR-076): ``mpzp_status.municipal_symbols`` — symbole stref z otwartej usługi planów (Wrocław, Poznań) i kanał
# symboli ``municipal_wfs``; status 1.1. Zapis 3.8 nie jest trafieniem cache.
# 3.9 (parser 3.4-det): jednostka parkingowa z podstawy wskaźnika, odsunięcie i przeznaczenie bez znanych fałszywych
# odczytów, listy stref za wartością, weryfikacja przy niepewnej sekcji strefy. Zapis 3.8 nie jest trafieniem cache.
# 3.10 (parser 3.17-det): ``mpzp_general_provisions`` — przepisy ogólne planu per akt, osobno od parametrów stref (tryb
# blokowy; w ``legacy`` pusta lista). Zapis 3.9 nie ma tego pola i nie jest trafieniem cache.
# 3.11 (parser 3.18-det): ``mpzp_general_provisions[].provisions[].parking_for``. Zapis 3.10 nie jest trafieniem cache.
# 3.12 (parser 3.21-det): ``mpzp_general_provisions[].provisions[].share_of`` i ``alternative_group``; dalsze normy zdania,
# udziały i wiersze tabeli. Zapis 3.11 nie jest trafieniem cache.
MPZP_RESULT_SCHEMA_VERSION = "3.12"
MPZP_DISCOVERY_SCHEMA_VERSION = "1.0"
MPZP_ACTS_SCHEMA_VERSION = "1.0"
MPZP_STATUS_SCHEMA_VERSION = "1.1"

MpzpDiscoveryStatus = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]


class MpzpDiscoveryAmendment(BaseModel):
    """Zmiana planu wymieniona przy akcie w KIMPZP — nigdy osobny akt w punkcie."""

    kind: Literal["text_change", "change", "note"] = Field(
        description=(
            "text_change — wiersz tabeli „Zmiany tekstowe”; change — wiersz tabeli „Zmiany”; "
            "note — opis zmian z pola „Zmiany” bez struktury."
        )
    )
    resolution_number: str | None = Field(default=None, description="Numer uchwały zmieniającej.")
    name: str | None = None
    adopted_on: date | None = Field(default=None, description="Data uchwalenia zmiany.")
    valid_from: date | None = Field(default=None, description="Data, od której zmiana obowiązuje.")
    document_url: str | None = Field(default=None, description="Link do tekstu uchwały zmieniającej.")
    bip_url: str | None = None
    raw_text: str | None = Field(default=None, description="Dosłowny opis zmian (tylko kind=note).")

    @computed_field(description="Czy document_url może być klikalnym linkiem HTTPS.")  # type: ignore[prop-decorator]
    @property
    def document_url_verified(self) -> bool:
        return is_verified_https_url(self.document_url)

    @computed_field(description="Czy bip_url może być klikalnym linkiem HTTPS.")  # type: ignore[prop-decorator]
    @property
    def bip_url_verified(self) -> bool:
        return is_verified_https_url(self.bip_url)


class MpzpDiscoveryAct(BaseModel):
    """Akt MPZP obecny w punkcie działki według KIMPZP (discovery, nie przecięcie wektorowe)."""

    resolution_number: str | None = Field(
        description="Numer uchwały (np. IV/30/2024); null, gdy usługa nie podała poprawnego numeru.",
        json_schema_extra={"example": "IV/30/2024"},
    )
    resolution_date: date | None = Field(default=None, description="Data uchwały.")
    name: str | None = Field(default=None, description="Nazwa planu.")
    valid_from: date | None = Field(default=None, description="„Obowiązuje od”.")
    repealed_on: date | None = Field(default=None, description="„Utracił moc”.")
    legal_status: Literal["binding", "not_binding", "unknown"] = Field(
        default="unknown",
        description="Status z nagłówka bloku („Obowiązujące MPZP”) albo pola status usługi gminnej.",
    )
    text_url: str | None = Field(default=None, description="Link „Tekst uchwały”.")
    legend_url: str | None = Field(default=None, description="Link do legendy rysunku planu.")
    drawing_url: str | None = Field(default=None, description="Link do rysunku planu.")
    bip_url: str | None = Field(default=None, description="Strona aktu w BIP.")
    www_url: str | None = Field(default=None, description="Ogólny link WWW aktu podany przez gminę.")
    journal: str | None = Field(default=None, description="Publikacja w dzienniku urzędowym.")
    informatization: Literal["vector", "raster", "unknown"] = "unknown"
    zone_symbols: list[str] = Field(
        default_factory=list, description="Symbole stref podane przy akcie (kandydaci discovery)."
    )
    amendments: list[MpzpDiscoveryAmendment] = Field(default_factory=list)
    source_format: str = Field(
        default="unknown",
        description="Format odpowiedzi gminnej: plan_block, attribute_table, key_value, json.",
    )

    @computed_field(  # type: ignore[prop-decorator]
        description=(
            "Linki aktu, które mogą być klikalne (wyłącznie HTTPS po weryfikacji składniowej); "
            "pozostałe UI pokazuje jako tekst."
        )
    )
    @property
    def verified_links(self) -> list[str]:
        return [
            name
            for name in ("text_url", "legend_url", "drawing_url", "bip_url", "www_url")
            if is_verified_https_url(getattr(self, name))
        ]


class MpzpDiscoverySection(BaseModel):
    """Wynik punktowego rozpoznania aktów MPZP w KIMPZP (AU-004).

    Status jest rozłączny: ``no_coverage`` (KIMPZP nie ma usługi gminnej dla
    obszaru) i ``unavailable`` (błąd usługi) nie są „brakiem planu”
    (``no_match``). Przy kilku obowiązujących aktach ``selected_act`` jest null.
    """

    schema_version: str = Field(default=MPZP_DISCOVERY_SCHEMA_VERSION)
    status: MpzpDiscoveryStatus
    reason_codes: list[str] = Field(default_factory=list)
    acts: list[MpzpDiscoveryAct] = Field(
        default_factory=list,
        description="Akty wskazane w punktach próbki, malejąco wg „obowiązuje od”.",
    )
    selected_act: str | None = Field(
        default=None,
        description=(
            "Numer uchwały aktu użytego dalej przez analizę; tylko przy dokładnie jednym "
            "obowiązującym akcie. Przy kilku aktach null (MPZP_MULTIPLE_ACTS_AT_POINT)."
        ),
    )
    multiple_acts_at_point: bool = False
    multiple_acts_on_parcel: bool = False
    candidate_zone_symbols: list[str] = Field(default_factory=list)
    sampled_points: int = Field(default=0, ge=0)
    failed_points: int = Field(default=0, ge=0)
    is_discovery_only: bool = True
    source: SourceMetadata | None = None


MpzpActLegalStatus = Literal["binding", "not_binding", "not_yet_binding", "unknown"]
MpzpActChannel = Literal["kimpzp", "mpzp_ru"]
MpzpSymbolChannel = Literal["kimpzp", "municipal_wfs"]
MpzpActPrecedence = Literal["applies", "complementary", "superseded", "unresolved", "not_in_force"]
MpzpActRejection = Literal["no_overlap", "boundary_touch_only", "below_min_area", "geometry_unusable"]
MpzpChannelStatusValue = Literal["available", "no_match", "no_coverage", "unavailable", "unknown"]


class MpzpActAmendment(BaseModel):
    """Zmiana planu wymieniona przy akcie (dokument zmieniający) — nigdy samodzielny akt."""

    resolution_number: str | None = None
    effective_from: date | None = None
    document_url: str | None = None
    name: str | None = None
    source: MpzpActChannel = "kimpzp"

    @computed_field(description="Czy document_url może być klikalnym linkiem HTTPS.")  # type: ignore[prop-decorator]
    @property
    def document_url_verified(self) -> bool:
        return is_verified_https_url(self.document_url)


class MpzpActResult(BaseModel):
    """Akt MPZP wskazany dla działki przez Rejestr Urbanistyczny i/lub KIMPZP (AU-101).

    To akt (granica + dokument), nie strefa: parametry przeznaczenia leżą w ``mpzp_zones``. Udział w działce
    jest policzony w EPSG:2180 z granicy aktu RU; akt znany tylko z KIMPZP nie ma geometrii, więc jego udział
    to ``null`` (nie ``0``).
    """

    act_identifier: str | None = Field(
        default=None,
        description="Identyfikator aktu w RU (przestrzeń nazw/lokalny identyfikator); null dla aktu tylko z KIMPZP.",
        json_schema_extra={"example": "PL.ZIPPZP.6728/141801-MPZP/IV_30_2024_P1"},
    )
    title: str | None = None
    resolution_number: str | None = Field(
        default=None,
        description=(
            "Numer uchwały uchwalającej plan. Dla projektu znanego wyłącznie z uchwały o przystąpieniu — null "
            "(numer uchwały o przystąpieniu nie jest numerem planu)."
        ),
        json_schema_extra={"example": "IV/30/2024"},
    )
    resolution_number_basis: Literal["document_number", "document_title", "identifier", "kimpzp"] | None = Field(
        default=None,
        description="Skąd pochodzi numer: pole dokumentu RU, tytuł dokumentu, identyfikator RU albo KIMPZP.",
    )
    resolution_date: date | None = None
    effective_from: date | None = Field(
        default=None,
        description="„Obowiązuje od”. Dla projektu (legal_status=not_yet_binding) to data wersji rekordu, nie data wejścia w życie.",
    )
    effective_to: date | None = Field(default=None, description="„Obowiązuje do” / „utracił moc”.")
    legal_status: MpzpActLegalStatus = "unknown"
    raw_status: str | None = Field(default=None, description="Status wprost ze źródła (np. „w opracowaniu”).")
    document_url: str | None = Field(
        default=None, description="Link do tekstu uchwały (lub uchwały o przystąpieniu — patrz document_kind)."
    )
    document_kind: Literal["adopting", "commencement", "other"] | None = Field(
        default=None,
        description="adopting — uchwała uchwalająca plan; commencement — uchwała o przystąpieniu; other — dokument ogólny.",
    )
    document_channel: MpzpActChannel | None = Field(
        default=None,
        description=(
            "Kanał, który dał adres tekstu (provenance): mpzp_ru — dokument uchwalający z RU (lacze), kimpzp — "
            "adres z KIMPZP, używany gdy RU nie ma aktu albo łącza (ADR-036)."
        ),
    )
    legend_url: str | None = None
    drawing_url: str | None = None
    journal: str | None = None
    amendments: list[MpzpActAmendment] = Field(default_factory=list)
    intersection_area_sqm: float | None = Field(
        default=None, ge=0.0, description="Pole części działki objętej aktem [m², EPSG:2180]; null = brak granicy aktu."
    )
    intersection_pct: float | None = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description="Udział działki objęty aktem [%], po uchyleniu częściowym bez obszaru następcy; null = brak granicy aktu.",
    )
    intersection_geojson: dict[str, Any] | None = Field(
        default=None, description="Część aktu leżąca na działce (GeoJSON Feature, EPSG:4326)."
    )
    boundary_geojson: dict[str, Any] | None = Field(
        default=None,
        description="Granica aktu w oknie wokół działki, uproszczona (GeoJSON Feature, EPSG:4326) — kontekst mapy.",
    )
    sources: list[MpzpActChannel] = Field(
        default_factory=list, description="Kanały, które wskazały ten akt (kimpzp, mpzp_ru)."
    )
    precedence: MpzpActPrecedence = Field(
        default="applies",
        description=(
            "Pierwszeństwo informacyjne wg reguły mpzp-act-precedence: applies, complementary (rozłączne części "
            "działki), unresolved (nakładanie bez rozstrzygnięcia), not_in_force (projekt/utracił moc)."
        ),
    )
    manual_review_required: bool = False
    reason_codes: list[str] = Field(default_factory=list)

    @computed_field(  # type: ignore[prop-decorator]
        description=(
            "Nazwy pól linków aktu, które mogą być klikalne (wyłącznie HTTPS po weryfikacji składniowej); "
            "pozostałe UI pokazuje jako tekst."
        )
    )
    @property
    def verified_links(self) -> list[str]:
        return [
            name for name in ("document_url", "legend_url", "drawing_url") if is_verified_https_url(getattr(self, name))
        ]


class MpzpActGeneralProvisions(BaseModel):
    """Przepisy ogólne jednego aktu (dokumentu), osobno od parametrów stref."""

    act_identifier: str | None = None
    act_version: str | None = None
    resolution_number: str | None = None
    document_url: str | None = None
    provisions: list[MpzpGeneralProvision] = Field(default_factory=list)

    @computed_field(description="Czy document_url może być klikalnym linkiem HTTPS.")  # type: ignore[prop-decorator]
    @property
    def document_url_verified(self) -> bool:
        return is_verified_https_url(self.document_url)


class MpzpRejectedAct(BaseModel):
    """Akt zwrócony przez RU dla ``bbox`` działki, ale nieprzecinający jej (diagnostyka odrzucenia)."""

    act_identifier: str
    title: str | None = None
    resolution_number: str | None = None
    legal_status: MpzpActLegalStatus = "unknown"
    raw_status: str | None = None
    reason: MpzpActRejection = Field(
        description=(
            "no_overlap — granica aktu leży poza działką (distance_m); boundary_touch_only — tylko styk; "
            "below_min_area — przecięcie mniejsze od progu; geometry_unusable — brak użytecznej granicy."
        )
    )
    distance_m: float | None = Field(default=None, ge=0.0, description="Odległość granicy aktu od działki [m].")
    area_sqm: float = Field(default=0.0, ge=0.0)
    channel: MpzpActChannel = "mpzp_ru"


class MpzpChannelStatus(BaseModel):
    """Stan jednego kanału (KIMPZP albo RU) dla działki; statusy rozłączne."""

    channel: MpzpActChannel
    label: str
    status: MpzpChannelStatusValue
    status_label: str
    reason_codes: list[str] = Field(default_factory=list)
    acts_found: int = Field(default=0, ge=0)
    source: SourceMetadata | None = None


MpzpChainStepRole = Literal["plan", "amendment", "repeal"]
MpzpChainStepState = Literal["in_force", "not_yet_in_force", "ended", "date_unknown"]
MpzpChainOutcome = Literal["single", "resolved_by_repeal", "complementary_parts", "unresolved", "none"]
MpzpDocumentOutcome = Literal[
    "ready", "document_without_symbol", "no_document", "chain_unresolved", "complementary_parts", "no_act"
]


class MpzpChainStep(BaseModel):
    """Dokument w łańcuchu aktu: plan (uchwała uchwalająca), zmiana albo uchylenie, ze stanem na dzień analizy."""

    role: MpzpChainStepRole
    resolution_number: str | None = None
    name: str | None = None
    document_url: str | None = None
    effective_from: date | None = None
    state: MpzpChainStepState = Field(
        description="Stan na dzień analizy: in_force, not_yet_in_force, ended (dla planu: utracił moc) albo date_unknown."
    )
    channel: MpzpActChannel | None = None


class MpzpChainAct(BaseModel):
    """Akt w łańcuchu z rozstrzygnięciem reguły pierwszeństwa i oznaczeniem aktu z tekstem właściwym."""

    label: str
    resolution_number: str | None = None
    act_identifier: str | None = None
    legal_status: MpzpActLegalStatus = "unknown"
    precedence: MpzpActPrecedence = "applies"
    effective_from: date | None = None
    effective_to: date | None = None
    sources: list[MpzpActChannel] = Field(default_factory=list)
    text_document_url: str | None = None
    text_channel: MpzpActChannel | None = None
    steps: list[MpzpChainStep] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    is_text_act: bool = Field(default=False, description="Akt, którego tekst jest właściwy na dzień analizy.")


MpzpLookupStatus = Literal["found", "ambiguous", "no_match", "no_coverage", "unavailable", "unknown", "not_applicable"]
MpzpLookupChannel = Literal["ru_by_number", "gazette_by_number"]


class MpzpLookupMatch(BaseModel):
    """Dowód dopasowania uchwały po numerze: akt z wykazu RU i jego dokument formalny (Task 28.10)."""

    published_act_id: int = Field(description="Identyfikator pozycji w wykazie RU (``publishedActId``, zmienia się z wersją aktu).")
    act_identifier: str | None = None
    act_title: str | None = None
    commune: str | None = None
    terc: str | None = None
    document_identifier: str
    document_number: str | None = None
    document_title: str | None = None
    document_role: str = Field(description="adopting, amending albo unspecified (tylko takie role są tekstem aktu).")
    adopted_on: date | None = Field(default=None, description="Data uchwalenia odczytana z tytułu dokumentu.")
    journal: str | None = None
    link: str | None = Field(default=None, description="Adres tekstu uchwały z dokumentu formalnego RU, jeśli jest użyteczny.")
    link_issue: str | None = Field(default=None, description="Kod problemu z adresem (brak, strona RU zamiast pliku, schemat).")
    gml_sha256: str | None = None


class MpzpLookupAttempt(BaseModel):
    channel: MpzpLookupChannel
    status: MpzpLookupStatus
    reason_code: str


class MpzpDocumentLookup(BaseModel):
    """Wynik szukania uchwały po numerze, gdy KIMPZP wskazał plan bez linku do tekstu (Task 28.10, ADR-070).

    ``status`` nigdy nie jest „brak planu”: ``no_match``/``no_coverage`` znaczą tylko, że w RU nie znaleziono uchwały o tym
    numerze; ``unavailable`` i ``unknown`` — że źródło nie pozwoliło tego ustalić; ``ambiguous`` — że numer ma kilka aktów
    i system nie wybiera między nimi.
    """

    rule_version: str
    channel: MpzpLookupChannel = Field(description="Kanał rozstrzygający wynik (ru_by_number albo gazette_by_number).")
    status: MpzpLookupStatus
    reason_code: str
    reason_codes: list[str] = Field(default_factory=list)
    query_number: str | None = None
    message: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_label: Literal["high", "medium", "low"] | None = None
    document_url: str | None = None
    listed_acts: int = 0
    examined_acts: int = 0
    downloaded_acts: int = 0
    listing_url: str | None = None
    listing_fetched_at: datetime | None = None
    matches: list[MpzpLookupMatch] = Field(default_factory=list)
    attempts: list[MpzpLookupAttempt] = Field(default_factory=list)


class MpzpActShare(BaseModel):
    act: str
    share_pct: float = Field(ge=0.0, le=100.0, description="Udział działki objęty aktem [%].")


class MpzpDominantAct(BaseModel):
    """Tekst aktu dominującego wybrany mimo aktów w innych częściach działki (reguła ``mpzp-dominant-act``, ADR-036).

    Parametry odczytane z tego aktu NIE dotyczą całej działki: ``remaining_pct`` i ``message`` muszą być pokazane
    razem z nimi. Udział strefy w działce pozostaje nieustalony (``intersection_pct = null``).
    """

    rule_version: str
    threshold_pct: float = Field(description="Próg udziału aktu dominującego [%] — wartość robocza.")
    act: str = Field(description="Etykieta aktu, którego tekst wybrano.")
    share_pct: float = Field(ge=0.0, le=100.0, description="Udział działki objęty wybranym aktem [%].")
    remaining_pct: float = Field(ge=0.0, le=100.0, description="Reszta działki, której parametry nie dotyczą [%].")
    other_acts: list[MpzpActShare] = Field(default_factory=list)
    message: str = Field(description="Zastrzeżenie do pokazania przy parametrach.")


class MpzpDocumentSelection(BaseModel):
    """Wybór dokumentu dla działki: łańcuch aktów, tekst właściwy na dzień analizy i kanały adresu oraz symbolu (MP-05).

    Wynik nigdy nie jest pusty bez kodu: gdy łańcucha nie da się rozstrzygnąć (``chain_unresolved``,
    ``complementary_parts``), ``chain`` zawiera listę aktów, a ``reason_code`` — powód; gdy dokument jest, a symbolu
    strefy brak (``document_without_symbol``), dokument jest zwrócony z kodem ``MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL``.
    """

    chain_rule_version: str
    as_of: date
    outcome: MpzpDocumentOutcome
    reason_code: str | None = Field(default=None, description="Kod zatrzymania toru dokumentu; null = dokument i symbol są.")
    reason_codes: list[str] = Field(default_factory=list)
    message: str | None = None
    chain_outcome: MpzpChainOutcome
    text_act: str | None = Field(default=None, description="Etykieta aktu z tekstem właściwym; null = brak rozstrzygnięcia.")
    document_url: str | None = None
    document_channel: MpzpActChannel | None = Field(default=None, description="Kanał, który dał adres tekstu.")
    zone_symbols: list[str] = Field(default_factory=list)
    zone_symbols_channel: MpzpSymbolChannel | None = Field(
        default=None, description="Kanał symboli stref: kimpzp albo usługa planów miasta (RU ich nie podaje)."
    )
    chain: list[MpzpChainAct] = Field(default_factory=list)
    dominant_act: MpzpDominantAct | None = Field(
        default=None,
        description=(
            "Niepuste, gdy tekst wybrano z aktu dominującego przy chain_outcome = complementary_parts; "
            "null = reguła nie miała zastosowania."
        ),
    )
    document_lookup: MpzpDocumentLookup | None = Field(
        default=None,
        description="Szukanie uchwały po numerze (RU, dziennik urzędowy), gdy KIMPZP nie podał linku; null = nie szukano.",
    )


MunicipalSymbolStatusValue = Literal[
    "matched", "plan_mismatch", "plan_id_missing", "act_not_determined", "several_plans", "no_data", "unavailable"
]


class MpzpMunicipalSymbol(BaseModel):
    symbol: str
    share_pct: float = Field(ge=0.0, le=100.0, description="Udział działki w wydzieleniach usługi z tym symbolem [%].")
    resolution_number: str | None = Field(default=None, description="Numer uchwały planu według usługi miasta.")
    matches_act: bool = Field(description="Czy to numer uchwały aktu ustalonego z RU/KIMPZP.")
    boundary_contact: bool = Field(description="Udział poniżej progu — styk z granicą, symbol nie jest czytany.")
    used_for_reading: bool = Field(description="Czy symbol przekazano do odczytu parametrów z tekstu uchwały.")
    legend: str | None = None


class MpzpMunicipalSymbols(BaseModel):
    """Symbole stref z otwartej usługi planów miasta (ADR-076); tylko gminy z wpisem ``mpzp_symbols_*`` w katalogu."""

    status: MunicipalSymbolStatusValue
    reason_code: str
    message: str = Field(description="Wynik i zastrzeżenie (ten sam tekst w interfejsie, PDF i CSV).")
    notice: str = Field(description="Źródło, daty i zastrzeżenie właściciela usługi (ten sam tekst wszędzie).")
    act_resolution_number: str | None = None
    symbols: list[MpzpMunicipalSymbol] = Field(default_factory=list)
    source: SourceMetadata


class MpzpStatus(BaseModel):
    """Rozłączny stan ustalenia MPZP dla działki (AU-103).

    ``no_match`` występuje wyłącznie wtedy, gdy każdy odpytany kanał odpowiedział poprawnie; błąd źródła daje
    ``unavailable``, brak usługi dla obszaru — ``no_coverage``, kilka planów bez rozstrzygnięcia — ``ambiguous``.
    """

    schema_version: str = Field(default=MPZP_STATUS_SCHEMA_VERSION)
    status: MpzpStatusValue
    reason_code: str
    reason_codes: list[str] = Field(default_factory=list)
    label: str = Field(description="Krótka etykieta stanu (ta sama w UI, PDF i paczce audytowej).")
    message: str = Field(description="Komunikat stanu (ten sam w UI, PDF i paczce audytowej).")
    channels: list[MpzpChannelStatus] = Field(default_factory=list)
    channel_agreement: Literal["agree", "mismatch", "single_channel", "none"] = Field(
        default="none",
        description="Zgodność kanałów: agree, mismatch (MPZP_CHANNEL_MISMATCH), single_channel, none.",
    )
    precedence_rule_version: str
    rejected_acts: list[MpzpRejectedAct] = Field(default_factory=list)
    source: SourceMetadata | None = Field(
        default=None,
        description="Źródło kanału, który rozstrzygnął stan (podstawa source_id w macierzy jakości sekcji).",
    )
    document_selection: MpzpDocumentSelection | None = Field(
        default=None,
        description="Łańcuch aktów, tekst właściwy na dzień analizy i kanały adresu/symbolu (MP-05); brak w zapisach 3.1.",
    )
    municipal_symbols: MpzpMunicipalSymbols | None = Field(
        default=None,
        description="Symbole z usługi planów miasta (ADR-076); null = gmina bez takiej usługi albo zapis sprzed 3.9.",
    )


class ManualZoneSelection(BaseModel):
    """Decyzja użytkownika o symbolu strefy bez wektora (BK-204).

    Zapis jest częścią snapshotu strefy, więc raport i ponowny odczyt pokazują,
    z jakich kandydatów i z której dokładnie wersji dokumentu wybrano symbol.
    Nie zawiera udziału powierzchniowego — ręczny symbol go nie ustala.
    """

    entered_symbol: str = Field(description="Symbol w formie kanonicznej po walidacji.")
    entered_symbol_raw: str | None = Field(
        default=None,
        description=(
            "Symbol dokładnie tak, jak wpisał go użytkownik (przed normalizacją); "
            "dowód wprowadzenia. Brak w zapisach sprzed PV3-04."
        ),
    )
    plan_id: str | None = Field(default=None, description="ID planu z discovery.")
    candidate_zone_symbols: list[str] = Field(
        default_factory=list,
        description="Kandydaci symboli pokazani użytkownikowi przed wyborem.",
    )
    symbol_in_candidates: bool = Field(description="Czy wpisany symbol był jednym z pokazanych kandydatów.")
    document_url: str | None = Field(default=None, description="Adres dokumentu zapisany przy wstrzymaniu analizy.")
    document_sha256: str | None = Field(
        default=None,
        min_length=64,
        max_length=64,
        description="SHA-256 dokumentu przypiętego przy wstrzymaniu analizy.",
    )
    document_version_id: int | None = None
    document_fetched_at: datetime | None = None
    document_pinned: bool = Field(
        description=(
            "Czy parametry odczytano z dokumentu przypiętego przy wstrzymaniu. "
            "False — dokument nie był dostępny i parametry pozostają nieustalone."
        )
    )
    selected_at: datetime


MpzpConditionKind = Literal["building_type", "roof_type", "subzone", "location", "other"]
MpzpValueKind = Literal["unconditional", "conditional", "conflict"]


class MpzpValueCondition(BaseModel):
    """Warunek wartości parametru (PV3-08): rodzaj, nazwa do wyświetlenia i dosłowny cytat."""

    kind: MpzpConditionKind = Field(description="building_type, roof_type, subzone, location albo other.")
    label: str = Field(description="Znormalizowana, krótka nazwa warunku (np. „dach płaski”).")
    quote: str = Field(
        description=(
            "Dosłowny cytat z uchwały wskazujący warunek. Może leżeć w nagłówku nadrzędnej pozycji "
            "listy, więc nie musi należeć do ``evidence_text``."
        )
    )


MpzpIndexReviewStatus = Literal["auto", "auto_agreed", "needs_review", "reviewed"]


class MpzpIndexRef(BaseModel):
    """Pochodzenie wartości z indeksu offline aktów (MP-06, ADR-037): wersja aktu, data odczytu i status przeglądu."""

    version_id: int = Field(description="Identyfikator wersji aktu w indeksie (``mpzp_index_versions.id``).")
    value_id: int = Field(description="Identyfikator wartości w indeksie; do zgłoszenia korekty.")
    read_at: datetime = Field(description="Kiedy dokument został odczytany do indeksu (nie kiedy ruszyła analiza).")
    review_status: MpzpIndexReviewStatus = Field(
        description=(
            "auto — odczyt automatyczny bez przeglądu; auto_agreed — dwa niezależne odczyty zgodne; needs_review — "
            "wartość sporna czeka na przegląd; reviewed — potwierdzona (albo poprawiona) przez człowieka."
        )
    )
    review_label: str = Field(description="Oznaczenie do pokazania użytkownikowi, np. „odczyt automatyczny”.")
    document_sha256: str | None = Field(default=None, description="SHA-256 dokumentu, z którego odczytano wartość.")
    unverified_since: datetime | None = Field(
        default=None,
        description=(
            "MP-06 (przyrost 2): data ostatniego udanego sprawdzenia dokumentu, gdy po 3 kolejnych nieudanych próbach wersja "
            "jest „niezweryfikowana od <data>” (dokument niedostępny; wersja NIE jest unieważniona). Brak — wersja zweryfikowana."
        ),
    )
    verification_label: str | None = Field(
        default=None, description="Oznaczenie dla użytkownika, np. „niezweryfikowana od 2026-11-20”; brak — wersja zweryfikowana."
    )
    review_carried_from: int | None = Field(
        default=None,
        description=(
            "MP-06 (przyrost 2): identyfikator wartości (``value_id``) z poprzedniej wersji aktu, której decyzja przeglądu "
            "przeszła na tę wartość (ten sam cytat, wartość, jednostka i warunek); brak — przegląd nie był przenoszony."
        ),
    )


class MpzpParameterEvidence(BaseModel):
    """Jedna kandydatura parametru uchwały z pełnym, cytowalnym dowodem (BK-203).

    Sprzeczne kandydatury tego samego parametru w strefie mają wspólne
    ``conflict_group_id`` i nie są automatycznie rozstrzygane. Od PV3-08 kandydatura niesie też
    ``conditions`` i ``value_kind``: różne wartości z różnymi warunkami (inna wysokość dla dachu
    płaskiego) są ``conditional``, a nie sprzeczne; sprzeczność (``conflict``) oznacza kilka
    wartości tej samej przesłanki. Zapisy sprzed PV3-08 nie mają warunków i czytają się jako
    ``unconditional`` (``conflict``, gdy mają ``conflict_group_id``).
    """

    name: str = Field(description="Znormalizowana nazwa parametru parsera.")
    normalized_value: float | str | None = None
    raw_value: str | None = Field(default=None, description="Wartość dosłownie z dokumentu.")
    unit: str | None = None
    evidence_text: str | None = Field(default=None, description="Fragment uchwały będący dowodem.")
    page_number: int | None = None
    segment_id: str | None = Field(default=None, description="Segment dokumentu (paragraf/tabela).")
    legal_unit_id: int | None = Field(default=None, description="Jednostka redakcyjna uchwały w bazie.")
    document_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    document_version_id: int | None = None
    parser_version: str | None = None
    extraction_method: str | None = Field(
        default=None,
        description="pdf_text, html albo ocr; llm_verified — wartość z modelu po bramkach deterministycznych (PV3-12).",
    )
    confidence: float = Field(ge=0.0, le=1.0)
    conflict_group_id: str | None = None
    manual_review_required: bool = False
    conditions: list[MpzpValueCondition] = Field(
        default_factory=list,
        description="Warunki wartości; pusta lista = wartość bezwarunkowa (także w zapisach sprzed PV3-08).",
    )
    value_kind: MpzpValueKind | None = Field(
        default=None,
        description=(
            "unconditional, conditional albo conflict. Brak w zapisie sprzed PV3-08 jest uzupełniany: "
            "conflict przy conflict_group_id, w przeciwnym razie conditional przy warunkach, inaczej "
            "unconditional."
        ),
    )
    confidence_band: Literal["low", "medium", "high"] | None = Field(
        default=None,
        description=(
            "Pasmo pewności z artefaktu kalibracji (PV3-09). ``confidence`` jest prawdopodobieństwem "
            "poprawności wartości wyprowadzonym z cech dowodu, nie stałym mnożnikiem; ``None`` — wartość "
            "bez skalibrowanej pewności (zapis sprzed PV3-09 albo zapis opisowy)."
        ),
    )
    confidence_calibration: str | None = Field(
        default=None, description="Identyfikator artefaktu kalibracji pewności (wersja + skrót danych)."
    )
    extraction_strategy: str | None = Field(
        default=None, description="Strategia dopasowania silnika ilości (PV3-07), np. comparative."
    )
    normalization_flags: list[str] = Field(
        default_factory=list,
        description="Przeróbki zapisu przy normalizacji (np. ratio_to_percent, degree_artifact).",
    )

    # PV3-13: provenance wartości z modelu językowego. Pola są emitowane WYŁĄCZNIE dla wartości z modelu
    # (``extraction_method = llm_verified``), więc wynik trybów deterministycznych ma bajtowo ten sam JSON co
    # przed PV3-13. Wartość z modelu jest zawsze kandydatem do ręcznej weryfikacji, nigdy „verified”.
    review_status: Literal["ai_candidate"] | None = Field(
        default=None,
        description=(
            "``ai_candidate`` — wartość z modelu językowego po bramkach deterministycznych (PV3-12); "
            "brak — wartość z silnika deterministycznego."
        ),
    )
    model_id: str | None = Field(default=None, description="Model, który zaproponował wartość.")
    prompt_version: str | None = Field(default=None, description="Wersja instrukcji ekstrakcji.")
    response_sha256: str | None = Field(
        default=None, description="SHA-256 odpowiedzi modelu zapisanej w ``mpzp_llm_extractions``."
    )
    index_ref: MpzpIndexRef | None = Field(
        default=None,
        description="Pochodzenie z indeksu offline (MP-06); brak — wartość z toru w żądaniu. Pole pomijane, gdy puste.",
    )
    via_reference: ReferenceTrace | None = Field(
        default=None,
        description=(
            "MP-11: wartość ustalona przez odwołanie §/ust./pkt/lit. (``value_at_target``), zawężona odwołaniem do "
            "obiektu (``scope_of_value``) albo z wyjątku (``exception``); zawiera cytaty miejsca odwołania i miejsca "
            "docelowego ze stronami. Brak — tekst sekcji strefy. Pole pomijane w JSON, gdy puste."
        ),
    )
    evidence_region: EvidenceRegion | None = Field(
        default=None,
        description=(
            "MP-08: obszar słów wartości na obrazie strony skanu, w punktach PDF; wycinek obrazu zwraca API przeglądu "
            "(``/api/v1/operations/mpzp-review/values/{id}/evidence.png``). Pole pomijane w JSON, gdy puste."
        ),
    )

    @model_serializer(mode="wrap")
    def _omit_absent_llm_provenance(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict):
            for key in (*LLM_PROVENANCE_FIELDS, REFERENCE_TRACE_FIELD, EVIDENCE_REGION_FIELD):
                if key in data and data[key] is None:
                    del data[key]
            if "index_ref" in data and data["index_ref"] is None:
                del data["index_ref"]
        return data

    @model_validator(mode="after")
    def _derive_value_kind(self) -> Self:
        if self.value_kind is None:
            if self.conflict_group_id is not None:
                self.value_kind = "conflict"
            elif self.conditions:
                self.value_kind = "conditional"
            else:
                self.value_kind = "unconditional"
        return self


MpzpParameterStatusCode = Literal["stated", "not_stated_in_text", "on_drawing", "unresolved", "not_checked"]
MpzpScopeKind = Literal["zone_section", "general_clause", "residual_clause", "fallback"]
MPZP_ZONE_CONTRACT_VERSION = "1.0"
_MPZP_ZONE_CONTRACT_FIELDS: tuple[str, ...] = ("contract_version", "parameter_statuses", "descriptive_provisions")


class MpzpStatedValue(BaseModel):
    """Jedna wartość parametru ze swoim warunkiem i cytatem (ADR-035).

    Parametr może mieć kilka wartości, każda z własnym warunkiem — warunek nie jest sprzecznością.
    ``parameter_index`` wskazuje pełny dowód w ``MpzpZoneResult.parameters``.
    """

    value: float | str | None = None
    unit: str | None = None
    raw_value: str | None = None
    quote: str | None = Field(default=None, description="Cytat z uchwały będący dowodem wartości.")
    page_number: int | None = None
    conditions: list[MpzpValueCondition] = Field(default_factory=list)
    value_kind: MpzpValueKind = "unconditional"
    scope_kind: MpzpScopeKind | None = Field(
        default=None,
        description="Zakres wartości w parserze; brak — tryb dotychczasowy (bez rozstrzygania zakresu).",
    )
    manual_review_required: bool = False
    review_status: Literal["ai_candidate"] | None = Field(
        default=None, description="ai_candidate — odczyt modelu językowego, wymaga potwierdzenia."
    )
    parameter_index: int | None = Field(default=None, ge=0, description="Indeks w ``MpzpZoneResult.parameters``.")
    via_reference: ReferenceTrace | None = Field(
        default=None,
        description="MP-11: ślad odwołania (rola, głębokość, cytaty miejsca odwołania i docelowego); brak — tekst sekcji.",
    )

    index_ref: MpzpIndexRef | None = Field(
        default=None, description="Pochodzenie z indeksu offline (MP-06): wersja aktu, data odczytu, status przeglądu."
    )

    @model_serializer(mode="wrap")
    def _omit_absent_via_reference(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if isinstance(data, dict) and data.get(REFERENCE_TRACE_FIELD) is None:
            data.pop(REFERENCE_TRACE_FIELD, None)
        return data


class MpzpParameterStatus(BaseModel):
    """Stan pary (strefa, parametr): wartość albo jawny powód jej braku (ADR-035).

    ``not_stated_in_text`` oznacza: sekcja strefy została znaleziona i przeczytana, a parametru nie ma ani w niej, ani
    w miejscach, do których odsyła (MP-11; przy ``references_followed`` = True). Gdy odwołań nie rozwiązano
    (``references_followed`` = False), brak nie dowodzi, że uchwała nie ustala parametru gdzie indziej. ``on_drawing``
    oznacza, że klauzula o parametrze odsyła do rysunku planu (``basis_quote`` = cytat odwołania).
    """

    parameter: str = Field(description="Nazwa parametru w katalogu parsera, np. ``max_building_height_m``.")
    api_field: str | None = Field(default=None, description="Odpowiednik w płaskim polu strefy, jeśli istnieje.")
    status: MpzpParameterStatusCode
    reason_code: str | None = Field(default=None, description="Kod powodu; brak dla ``stated``.")
    reason: str | None = Field(default=None, description="Czytelny powód braku wartości albo zastrzeżenie.")
    values: list[MpzpStatedValue] = Field(
        default_factory=list,
        description="Wszystkie wartości (także warunkowe i kandydujące); puste, gdy nie ma żadnej.",
    )
    basis_quote: str | None = Field(
        default=None,
        description=(
            "Cytat dowodzący przeczytania sekcji strefy (``not_stated_in_text``) albo cytat odwołania do rysunku "
            "planu (``on_drawing``) lub nierozwiązanego odwołania (``unresolved``)."
        ),
    )
    basis_page_number: int | None = None
    references_followed: bool = Field(
        default=False,
        description=(
            "Czy parser rozwiązał wszystkie odwołania wewnętrzne §/ust./pkt/lit. sekcji strefy do głębokości 2 "
            "(MP-11); ``False`` — odwołań nie rozwiązywano (tryb ``legacy``, brak sekcji) albo któregoś nie dało się "
            "rozwiązać. Odwołanie do rysunku planu nie jest „rozwiązywane”: daje status ``on_drawing``."
        ),
    )
    manual_review_required: bool = False


class MpzpDescriptiveProvision(BaseModel):
    """Ustalenie opisowe uchwały (przeznaczenie, zakaz, dopuszczenie…) z cytatem i stroną."""

    kind: str = Field(
        description=(
            "primary_use, supplementary_use, prohibition, permission, environmental_restriction, "
            "parking_requirement_descriptive, roof_geometry, large_retail_restriction albo nazwa inna niż liczbowa."
        )
    )
    text: str | None = Field(default=None, description="Znormalizowana treść ustalenia.")
    quote: str | None = None
    page_number: int | None = None
    legal_unit_id: int | None = None
    conditions: list[MpzpValueCondition] = Field(default_factory=list)
    scope_kind: MpzpScopeKind | None = None
    manual_review_required: bool = False
    review_status: Literal["ai_candidate"] | None = None
    parameter_index: int | None = Field(default=None, ge=0)
    index_ref: MpzpIndexRef | None = None


class MpzpZoneResult(BaseModel):
    zone_symbol: str = Field(
        description="Symbol strefy MPZP przecinającej działkę.",
        json_schema_extra={"example": "MN"},
    )
    primary_use: str | None = Field(
        default=None,
        description="Podstawowe przeznaczenie terenu w strefie MPZP.",
        json_schema_extra={"example": "zabudowa mieszkaniowa jednorodzinna"},
    )
    supplementary_use: str | None = Field(
        default=None,
        description="Uzupełniające przeznaczenie terenu w strefie MPZP.",
        json_schema_extra={"example": "usługi nieuciążliwe"},
    )
    max_building_height_m: float | None = Field(
        default=None,
        ge=0.0,
        description="Maksymalna wysokość zabudowy w metrach.",
        json_schema_extra={"example": 9.0},
    )
    max_floors: int | None = Field(
        default=None,
        ge=0,
        description="Maksymalna liczba kondygnacji.",
        json_schema_extra={"example": 2},
    )
    min_biologically_active_pct: float | None = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description="Minimalny udział powierzchni biologicznie czynnej w procentach.",
        json_schema_extra={"example": 40.0},
    )
    max_floor_area_ratio: float | None = Field(
        default=None,
        ge=0.0,
        description="Maksymalny wskaźnik intensywności zabudowy.",
        json_schema_extra={"example": 0.8},
    )
    min_floor_area_ratio: float | None = Field(
        default=None,
        ge=0.0,
        description="Minimalny wskaźnik intensywności zabudowy.",
        json_schema_extra={"example": 0.01},
    )
    max_building_coverage_pct: float | None = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description="Maksymalna powierzchnia zabudowy w procentach powierzchni działki.",
        json_schema_extra={"example": 30.0},
    )
    intersection_area_sqm: float | None = Field(
        default=None,
        ge=0.0,
        description=(
            "Pole przecięcia działki ze strefą MPZP w metrach kwadratowych. "
            "None — udział nieustalony (brak wektorowej granicy strefy, np. symbol "
            "podany ręcznie); nie oznacza 0 ani całej działki."
        ),
        json_schema_extra={"example": 830.0},
    )
    intersection_pct: float | None = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description=("Udział powierzchni działki w tej strefie MPZP; None — udział nieustalony."),
        json_schema_extra={"example": 66.4},
    )
    is_dominant: bool = Field(
        default=False,
        description=(
            "Pole pomocnicze: strefa o największym dodatnim, USTALONYM udziale. "
            "Nie zastępuje pełnej listy stref; bez udziału zawsze False."
        ),
        json_schema_extra={"example": True},
    )
    zone_id: str | None = Field(default=None, description="Stabilne ID wydzielenia z wersjonowanego wektora.")
    act_identifier: str | None = None
    act_version: str | None = Field(default=None, description="Hash snapshotu wersji aktu użytej w analizie.")
    act_version_id: int | None = None
    data_release_id: int | None = None
    document_url: str | None = None
    touches_boundary: bool = Field(
        default=False,
        description="Wydzielenie tylko styka się z działką (pole ≤ 1e-6 m²).",
    )
    assignment_method: MpzpAssignmentMethod = Field(
        default="document_candidate",
        description=(
            "vector_intersection — przecięcie wektora; document_candidate — "
            "kandydat z discovery/dokumentu bez wektora; manual_user_input — "
            "symbol podany ręcznie; legacy — snapshot sprzed BK-202."
        ),
    )
    intersection_geojson: dict[str, Any] | None = Field(
        default=None, description="Geometria przecięcia w WGS84 jako GeoJSON Feature."
    )
    parameters: list[MpzpParameterEvidence] = Field(
        default_factory=list,
        description="Wszystkie kandydatury parametrów z evidence, także sprzeczne.",
    )
    contract_version: str | None = Field(
        default=None,
        description=(
            "Wersja kontraktu stanu parametrów i ustaleń opisowych (ADR-035). Brak (razem z "
            "``parameter_statuses`` i ``descriptive_provisions``) — odpowiedź sprzed kontraktu albo strefa bez "
            "odczytu uchwały; pola płaskie i ``parameters`` zachowują dotychczasowe znaczenie."
        ),
    )
    parameter_statuses: list[MpzpParameterStatus] | None = Field(
        default=None,
        description=(
            "Dla każdego parametru katalogu: ``stated``, ``not_stated_in_text``, ``on_drawing``, ``unresolved`` "
            "albo ``not_checked`` z powodem i cytatem; wartości warunkowe jako osobne wartości z warunkiem."
        ),
    )
    descriptive_provisions: list[MpzpDescriptiveProvision] | None = Field(
        default=None,
        description="Ustalenia opisowe uchwały dla strefy z cytatem i stroną (zastępują ostrzeżenie o parametrach spoza kontraktu).",
    )
    manual_review_required: bool = False
    manual_selection: ManualZoneSelection | None = Field(
        default=None,
        description=(
            "Zapis decyzji użytkownika w trybie ręcznym (BK-204): wpisany symbol, "
            "plan, kandydaci i przypięta wersja dokumentu. Obecny wyłącznie dla "
            "assignment_method=manual_user_input."
        ),
    )
    intersection_wkt: str | None = Field(
        default=None,
        exclude=True,
        description=(
            "Wewnętrzna geometria przecięcia w EPSG:2180 do obliczeń par MPZP–POG; "
            "nie jest serializowana do API ani snapshotu."
        ),
    )
    source: SourceMetadata = Field(
        description="Metadane źródła danych MPZP.",
        json_schema_extra={
            "example": {
                "source_name": "KIMPZP",
                "source_url": "https://example.local/mpzp",
                "fetched_at": "2026-07-02T12:00:00Z",
                "confidence": 0.8,
                "manual_review_required": True,
            }
        },
    )

    @model_serializer(mode="wrap")
    def _omit_absent_contract(self, handler: SerializerFunctionWrapHandler):  # noqa: ANN202
        # Bez adnotacji zwracanego typu — adnotacja ``Any`` zamieniałaby schemat OpenAPI strefy w ``{}``.
        # Strefa bez odczytu uchwały nie niesie pól kontraktu stanu (ADR-035): JSON strefy zmapowanej wprost
        # z parsera (w tym zamrożony wynik regresji) pozostaje bajtowo taki sam jak przed kontraktem.
        data = handler(self)
        if isinstance(data, dict):
            for key in _MPZP_ZONE_CONTRACT_FIELDS:
                if key in data and data[key] is None:
                    del data[key]
        return data


class ManualZoneSourceDocument(BaseModel):
    """Dokument przypięty przy wstrzymaniu analizy — dokładnie ten, który przeczyta resume."""

    requested_url: str | None = None
    requested_url_verified: bool = Field(
        default=False,
        description="Czy adres źródłowy jest zweryfikowanym HTTPS (tylko wtedy klikalny).",
    )
    media_type: str
    filename: str | None = None
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(ge=0)
    fetched_at: datetime | None = None
    document_version_id: int | None = None
    preview_path: str = Field(
        description=("Względna ścieżka API serwująca przypiętą kopię dokumentu; nie jest adresem zewnętrznym.")
    )

    @model_validator(mode="after")
    def verify_link(self) -> Self:
        self.requested_url_verified = is_verified_https_url(self.requested_url)
        return self


class ManualZoneContext(BaseModel):
    """Materiał, który użytkownik widzi przed podaniem symbolu strefy (BK-204)."""

    plan_id: str | None = None
    candidate_zone_symbols: list[str] = Field(default_factory=list)
    document_status: Literal["pinned", "unavailable", "not_provided"] = Field(
        description=(
            "pinned — dokument przypięty przy wstrzymaniu; unavailable — nie udało "
            "się go pobrać; not_provided — discovery nie wskazało dokumentu."
        )
    )
    document: ManualZoneSourceDocument | None = None
    raster_preview_source_key: Literal["mpzp"] = Field(
        default="mpzp",
        description="Klucz podglądu WMS (proxy /api/v1/map/tiles) z obrazem planu.",
    )
    symbol_max_length: int = ZONE_SYMBOL_MAX_LENGTH
    symbol_allowed_pattern: str = Field(
        description=(
            "Wyrażenie regularne formy kanonicznej symbolu (walidacja UI = API); "
            "stosuje się je po NFKC, przycięciu i zwinięciu białych znaków."
        )
    )
    symbol_rules_version: str = Field(
        default=ZONE_SYMBOL_RULES_VERSION,
        description="Wersja reguł symbolu (kanoniczna forma i wzorzec).",
    )
    notice: str = Field(description="Ograniczenia trybu ręcznego pokazywane przed formularzem.")


CompatibilityStatus = Literal["compatible", "incompatible", "uncertain", "not_applicable", "unknown"]
COMPATIBILITY_ASSESSMENT_SCHEMA_VERSION = "1.0"


class CompatibilitySource(BaseModel):
    """Źródło, na którym opiera się ocena relacji MPZP–POG."""

    kind: Literal["rule_set", "mpzp", "pog"]
    label: str
    reference: str | None = None
    version: str | None = None
    as_of: date | None = None


class CompatibilityZonePair(BaseModel):
    """Para strefa MPZP × strefa POG z jawną regułą i uzasadnieniem (BK-205).

    Para rozstrzygnięta (``compatible``/``incompatible``) zawsze ma ``rule_id``,
    ``rule_version``, ``source`` i ``as_of``. Para bez potwierdzonego przestrzennie
    styku stref nie jest rozstrzygana — pozostaje ``uncertain``/``unknown``.
    """

    mpzp_zone_symbol: str
    mpzp_zone_id: str | None = None
    mpzp_assignment_method: MpzpAssignmentMethod
    mpzp_function: str | None = Field(default=None, description="Znormalizowana funkcja MPZP; None — nieustalona.")
    pog_zone_id: str
    pog_zone_symbol: str | None = None
    pog_zone_type: str
    spatially_identified: bool = Field(
        description=(
            "True — obie strefy mają geometrię EPSG:2180, a ich przecięcie w obrębie działki ma dodatnie pole."
        )
    )
    overlap_area_sqm: float | None = Field(default=None, ge=0.0)
    overlap_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    status: CompatibilityStatus
    rule_result: Literal["compatible", "incompatible", "uncertain"] | None = Field(
        default=None,
        description="Wynik samej reguły tabeli, przed uwzględnieniem niepewności przestrzennej.",
    )
    rule_id: str | None = None
    rule_version: str | None = None
    source: str | None = None
    as_of: date | None = None
    rationale: str
    manual_review_required: bool = True

    @model_validator(mode="after")
    def resolved_pair_has_rule(self) -> Self:
        if self.status in {"compatible", "incompatible"}:
            missing = [name for name in ("rule_id", "rule_version", "source", "as_of") if getattr(self, name) is None]
            if missing or not self.spatially_identified:
                raise ValueError(
                    "Rozstrzygnięta para MPZP–POG wymaga reguły (rule_id, "
                    "rule_version, source, as_of) i przestrzennej identyfikacji."
                )
        return self


class LegacyCompatibilityEvidence(BaseModel):
    """Historyczne stwierdzenie sprzed BK-205 — dowód, nie pełna ocena."""

    origin: str = Field(description="Skąd pochodzi zapis, np. pog_data.conflict_with_mpzp.")
    conflict_with_mpzp: bool | None = None
    result: str | None = None
    reasoning: str | None = None
    confidence: float | None = None


class CompatibilityAssessment(BaseModel):
    """Informacyjna ocena relacji MPZP–POG (BK-205), nie opinia prawna.

    Status całości wynika z jawnej reguły agregacji par (najsłabsze ogniwo),
    nigdy ze średniej parametrów różnych stref. ``not_applicable`` opisuje brak
    aktu, który mógłby ustanawiać obowiązek (projekt/procedura, akt nieaktualny,
    potwierdzony brak POG); ``unknown`` — brak danych albo reguły.
    """

    schema_version: str = Field(default=COMPATIBILITY_ASSESSMENT_SCHEMA_VERSION)
    status: CompatibilityStatus
    reason_code: str = Field(description="Stabilny kod ścieżki decyzji.")
    as_of: date | None = Field(default=None, description="Data stanu prawnego, do którego odnosi się ocena.")
    rule_id: str | None = Field(default=None, description="ID zestawu reguł.")
    rule_version: str | None = None
    aggregation: str = Field(description="Jawny opis reguły agregacji par.")
    sources: list[CompatibilitySource] = Field(default_factory=list)
    rationale: str
    manual_review_required: bool = True
    zone_pairs: list[CompatibilityZonePair] = Field(default_factory=list)
    informational_notice: str
    legacy_evidence: LegacyCompatibilityEvidence | None = None

    @model_validator(mode="after")
    def validate_contract(self) -> Self:
        if self.legacy_evidence is not None and self.status != "unknown":
            raise ValueError("Zapis legacy bez danych reguły nie może udawać pełnej oceny zgodności.")
        if self.status in {"compatible", "incompatible"}:
            if not self.zone_pairs or self.rule_id is None or self.rule_version is None:
                raise ValueError("Rozstrzygnięta ocena wymaga zestawu reguł i co najmniej jednej pary.")
            if not any(pair.status == self.status for pair in self.zone_pairs):
                raise ValueError("Status oceny musi wynikać z co najmniej jednej pary.")
        return self


class PogActResult(BaseModel):
    """Akt i jego dokładna wersja z łańcuchem provenance (BK-107).

    Wszystkie pola są zapisywane w snapshotcie analizy w chwili wykonania —
    odczyt starej analizy nie pobiera bieżącej wersji z katalogu.
    """

    id: str
    version: str | None = None
    title: str | None = None
    resolution_number: str | None = None
    resolution_date: date | None = None
    act_identifier: str | None = Field(default=None, description="Stabilny idIIP aktu (przestrzeń nazw/lokalnyId).")
    act_version: str | None = Field(default=None, description="wersjaId idIIP aktu.")
    publication_id: str | None = Field(default=None, description="gml:identifier opublikowanej wersji aktu w RU.")
    version_started_at: datetime | None = Field(default=None, description="poczatekWersjiObiektu z APP.")
    publication_date: date | None = Field(
        default=None, description="Data publikacji zbioru danych aktu z metadanych CSW."
    )
    valid_from: date | None = Field(default=None, description="obowiazujeOd z APP.")
    valid_to: date | None = Field(default=None, description="obowiazujeDo z APP.")
    gml_url: str | None = Field(default=None, description="Oficjalny URL GML dokładnej wersji aktu (WFS RU).")
    gml_url_verified: bool = False
    card_url: str | None = Field(default=None, description="Oficjalny URL karty metadanych aktu (CSW RU).")
    card_url_verified: bool = False
    data_release_id: int | None = None
    release_label: str | None = None
    artifact_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    fetched_at: datetime | None = None
    metadata: CatalogMetadataSource | None = None
    formal_documents: list[FormalDocumentSource] = Field(default_factory=list)

    @model_validator(mode="after")
    def verify_links(self) -> Self:
        self.gml_url_verified = is_verified_https_url(self.gml_url)
        self.card_url_verified = is_verified_https_url(self.card_url)
        return self


class PogProfileResult(BaseModel):
    code: str
    label: str | None = None
    dictionary_source: str


class PogZoneResult(BaseModel):
    id: str
    symbol: str | None = None
    type: str
    label: str | None = None
    area_sqm: float = Field(ge=0.0)
    area_pct: float = Field(ge=0.0, le=100.0)
    max_overground_floor_area_ratio: float | None = Field(default=None, ge=0.0)
    max_building_height_m: float | None = Field(default=None, ge=0.0)
    max_building_coverage_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    min_biologically_active_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    primary_profile: list[PogProfileResult] = Field(default_factory=list)
    additional_profiles: list[PogProfileResult] = Field(default_factory=list)
    source: SourceMetadata | None = None
    topological_sliver: bool = Field(
        default=False,
        description="Artefakt styku sąsiednich stref (AU-110): zachowany w zapisie, poza tabelą główną i obliczeniami.",
    )
    feature_version: str | None = Field(default=None, description="wersjaId obiektu strefy.")
    gml_url: str | None = Field(default=None, description="Oficjalny URL GML obiektu strefy — źródło parametrów.")
    gml_url_verified: bool = False
    geometry_geojson: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Przecięcie strefy z działką jako GeoJSON EPSG:4326 — wyłącznie do "
            "prezentacji (mapa raportu, wykres udziałów); pola liczone są w 2180."
        ),
    )
    intersection_wkt: str | None = Field(
        default=None,
        exclude=True,
        description=(
            "Wewnętrzne przecięcie strefy z działką w EPSG:2180 do oceny par MPZP–POG; nie jest serializowane."
        ),
    )

    @model_validator(mode="after")
    def verify_link(self) -> Self:
        self.gml_url_verified = is_verified_https_url(self.gml_url)
        return self


class PogAreaResult(BaseModel):
    id: str
    symbol: str | None = None
    label: str | None = None
    area_sqm: float = Field(ge=0.0)
    area_pct: float = Field(ge=0.0, le=100.0)
    touches_boundary: bool = False
    source: SourceMetadata | None = None
    feature_version: str | None = None
    gml_url: str | None = None
    gml_url_verified: bool = False
    geometry_geojson: dict[str, Any] | None = Field(
        default=None,
        description="Przecięcie obszaru z działką jako GeoJSON EPSG:4326 (prezentacja).",
    )

    @model_validator(mode="after")
    def verify_link(self) -> Self:
        self.gml_url_verified = is_verified_https_url(self.gml_url)
        return self


class PogPresentationStyle(BaseModel):
    """Zamrożona wersja stylu POG użyta przy analizie (BK-403).

    Snapshot przechowuje wersję i SHA-256 artefaktu ``shared/pog-presentation.json``
    oraz style potrzebne raportowi, aby stary raport rysował się zapisanym
    stylem, a nie bieżącą paletą.
    """

    style_version: str
    style_sha256: str
    zones: dict[str, dict[str, str]]
    unknown_zone: dict[str, Any]
    null_style: dict[str, Any]
    overlays: dict[str, dict[str, Any]]


class PogStatusEvidence(BaseModel):
    """Wskazanie źródła, które potwierdziło status prawny albo pokrycie."""

    source_name: str
    official: bool = Field(description="Czy źródło jest właściwym źródłem urzędowym (RU/organ gminy).")
    reference: str | None = Field(
        default=None,
        description="URL, identyfikator wydania albo sygnatura urzędowego potwierdzenia.",
    )
    source_id: str | None = None
    raw_value: str | None = Field(default=None, description="Surowy urzędowy kod statusu, np. INSPIRE legalForce.")
    confirmed_at: datetime | None = None


class PogPinnedActVersion(BaseModel):
    """Wersja aktu POG użyta w analizie (ADR-026): identyfikatory i skrót treści pozwalają odtworzyć raport.

    Analiza zapisuje ten zestaw w snapshocie, więc zmiana rejestru po analizie (nowa wersja aktu, wycofanie gminy)
    nie zmienia tego, z czego policzono zapisany wynik.
    """

    act_version_id: int = Field(description="Klucz wersji aktu w bazie (``planning_act_versions.id``).")
    act_identifier: str = Field(description="Stabilny idIIP aktu (przestrzeń nazw/lokalnyId).")
    object_version_id: str | None = Field(default=None, description="wersjaId idIIP aktu.")
    content_hash: str = Field(min_length=64, max_length=64, description="SHA-256 snapshotu wersji aktu.")
    legal_status: str = Field(description="Kanoniczny status prawny wersji w chwili analizy.")
    data_release_id: int | None = Field(default=None, description="Wydanie (rekord audytowy importu) wersji.")
    artifact_sha256: str | None = Field(default=None, description="SHA-256 artefaktu źródłowego (GML) wersji.")


class PogResult(BaseModel):
    """Wynik POG v2 z rozdzielonym statusem prawnym i pokryciem (BK-106).

    ``legal_status`` opisuje akt, ``coverage_status`` — dostępność danych
    przestrzennych dla działki, a ``data_availability`` — stan operacyjny źródła
    w chwili analizy. Żadne z tych pól nie zastępuje pozostałych.
    """

    schema_version: str = Field(default=POG_RESULT_SCHEMA_VERSION)
    legal_status: LegalStatus = Field(
        default="unknown",
        description="Status prawny aktu z urzędowego źródła: binding|project|in_progress|superseded|unknown.",
    )
    coverage_status: CoverageStatus = Field(
        default="unknown",
        description=(
            "Pokrycie danymi przestrzennymi: available|partial|act_without_spatial_data|"
            "no_act_confirmed|unknown. Brak geometrii nie oznacza braku aktu."
        ),
    )
    data_availability: DataAvailability = Field(
        default="unavailable",
        description="Stan operacyjny źródła: current|stale|unavailable; nie jest statusem prawnym.",
    )
    status_confirmed_at: datetime | None = Field(
        default=None,
        description="Chwila potwierdzenia statusu w źródle; dla stale — data ostatniego potwierdzenia.",
    )
    legal_status_evidence: PogStatusEvidence | None = None
    coverage_evidence: PogStatusEvidence | None = None
    act: PogActResult | None = None
    zones: list[PogZoneResult] = Field(default_factory=list)
    topological_slivers: list[PogZoneResult] = Field(
        default_factory=list,
        description=(
            "Artefakty styku sąsiednich stref (udział < POG_SLIVER_MIN_PCT i pole < POG_SLIVER_MIN_SQM): poza `zones`, "
            "zachowane z flagą `topological_sliver`; suma udziałów `zones` + okruchów odpowiada pokryciu działki."
        ),
    )
    dominant_zone_id: str | None = None
    ouz: list[PogAreaResult] = Field(default_factory=list)
    downtown_areas: list[PogAreaResult] = Field(default_factory=list)
    social_infrastructure_standard_areas: list[PogAreaResult] = Field(default_factory=list)
    status: str = Field(
        default="unknown",
        description=("Przestarzałe lustro legal_status zachowane dla klientów POG v1; zawsze równe legal_status."),
        json_schema_extra={"example": "binding"},
    )
    planning_zone: str | None = Field(
        default=None,
        description="Strefa planistyczna POG, jeżeli została ustalona.",
        json_schema_extra={"example": "SJ"},
    )
    zone_type: str | None = Field(
        default=None,
        description="Znormalizowany typ dominującej strefy POG.",
        json_schema_extra={"example": "SJ"},
    )
    in_ouz: bool = Field(
        default=False,
        description=(
            "Czy działka ma istotne powierzchniowe przecięcie z OUZ. ``false`` oznacza też „nie ustalono”: brak "
            "przecięcia jest stwierdzony tylko przy ``coverage_status`` ``available`` albo ``no_act_confirmed``."
        ),
    )
    area_ratio: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Udział dominującej strefy POG w powierzchni działki, w skali 0-1.",
    )
    in_downtown_area: bool = Field(
        default=False,
        description=(
            "Czy działka ma powierzchniowe przecięcie z obszarem śródmiejskim POG. ``false`` oznacza też „nie ustalono” "
            "(zasada jak dla ``in_ouz``)."
        ),
    )
    uchwala_nr: str | None = Field(
        default=None,
        description="Numer uchwały POG, jeżeli jest dostępny.",
    )
    uchwala_date: date | None = Field(
        default=None,
        description="Data uchwalenia POG, jeżeli jest dostępna.",
    )
    manual_review_required: bool = Field(
        default=False,
        description="Czy wynik POG wymaga ręcznej weryfikacji.",
    )
    compatibility_assessment: CompatibilityAssessment | None = Field(
        default=None,
        description=(
            "Informacyjna ocena relacji MPZP–POG z datą stanu prawnego, regułami, "
            "źródłami, uzasadnieniem i parami stref (BK-205). Zastępuje "
            "przestarzałe pole conflict_with_mpzp. Nie przesądza o prawnej "
            "możliwości zabudowy."
        ),
    )
    raw_attributes: dict[str, Any] | None = Field(
        default=None,
        description="Surowe atrybuty APP/GML lub WMS zachowane dla audytu parsera.",
    )
    ouz_intersection_area_sqm: float | None = Field(
        default=None,
        ge=0.0,
        description="Pole przecięcia działki z OUZ w metrach kwadratowych.",
        json_schema_extra={"example": 420.0},
    )
    ouz_intersection_pct: float | None = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description="Udział powierzchni działki przecinającej OUZ.",
        json_schema_extra={"example": 33.6},
    )
    touches_ouz_boundary: bool = Field(
        description="Czy działka jedynie dotyka granicy OUZ.",
        json_schema_extra={"example": False},
    )
    registry_state_id: int | None = Field(
        default=None,
        description=(
            "Numer stanu krajowego POG (ADR-026), z którego policzono wynik; null — wynik nie pochodzi z lokalnego "
            "rejestru (discovery RU, błąd źródła) albo zapis sprzed ADR-026."
        ),
    )
    pinned_act_versions: list[PogPinnedActVersion] = Field(
        default_factory=list,
        description="Wersje aktów POG użyte w analizie (identyfikatory i ``content_hash``) — pozwalają odtworzyć raport.",
    )
    presentation_style: PogPresentationStyle | None = Field(
        default=None,
        description=(
            "Wersja i zamrożony podzbiór stylu POG z chwili analizy; brak oznacza "
            "snapshot sprzed BK-403 (raport użyje bieżącego stylu z adnotacją)."
        ),
    )
    source: SourceMetadata | None = Field(
        default=None,
        description="Metadane źródła POG/OUZ, jeżeli dane były dostępne.",
        json_schema_extra={
            "example": {
                "source_name": "PlanyOgolneGmin",
                "source_url": "https://example.local/pog",
                "fetched_at": "2026-07-02T12:00:00Z",
                "confidence": 0.75,
                "manual_review_required": False,
            }
        },
    )

    @model_validator(mode="before")
    @classmethod
    def upgrade_legacy_statuses(cls, data: Any) -> Any:
        """Wsteczna zgodność: aliasy i wartości sprzed BK-106.

        ``adopted`` staje się ``binding`` tylko z zachowanym potwierdzeniem
        (urzędowy kod w ``raw_attributes`` albo przypięte wydanie z SHA i wersją
        aktu); w przeciwnym razie ``unknown``. ``complete`` → ``available``.
        """
        if not isinstance(data, dict):
            return data
        payload = dict(data)
        legal = payload.get("legal_status")
        legacy = legal if legal is not None else payload.get("status")
        if legal not in LEGAL_STATUS_VALUES and (
            legacy is None
            or legacy in LEGACY_LEGAL_STATUSES
            or legacy in LEGAL_STATUS_ALIASES
            or legacy in LEGAL_STATUS_VALUES
        ):
            evidence = _legacy_status_evidence(payload)
            payload["legal_status"] = upgrade_legacy_legal_status(legacy, confirmed=evidence is not None)
            if payload["legal_status"] == "binding" and not payload.get("legal_status_evidence"):
                payload["legal_status_evidence"] = evidence
            if "data_availability" not in payload:
                payload["data_availability"] = "unavailable" if legacy in {None, "unknown"} else "current"
            if "status_confirmed_at" not in payload and evidence is not None:
                payload["status_confirmed_at"] = evidence.get("confirmed_at")
        coverage = payload.get("coverage_status")
        if coverage in COVERAGE_STATUS_ALIASES:
            payload["coverage_status"] = canonical_coverage_status(coverage)
        legacy_conflict = payload.pop("conflict_with_mpzp", None)
        if payload.get("compatibility_assessment") is None:
            payload["compatibility_assessment"] = legacy_compatibility_assessment(
                legacy_conflict, payload.get("raw_attributes")
            )
        return payload

    @model_validator(mode="after")
    def validate_status_contract(self) -> Self:
        # ``status`` jest wyłącznie lustrem kanonicznego statusu prawnego.
        self.status = self.legal_status
        if self.legal_status == "binding" and not (
            self.legal_status_evidence is not None and self.legal_status_evidence.official
        ):
            raise ValueError("legal_status=binding wymaga urzędowego potwierdzenia statusu")
        if self.coverage_status == "no_act_confirmed" and not (
            self.coverage_evidence is not None and self.coverage_evidence.official and self.coverage_evidence.reference
        ):
            raise ValueError("coverage_status=no_act_confirmed wymaga wskazania urzędowego potwierdzenia")
        if self.data_availability == "stale" and self.status_confirmed_at is None:
            raise ValueError("data_availability=stale wymaga daty ostatniego potwierdzenia")
        return self


def legacy_compatibility_assessment(
    conflict_with_mpzp: bool | None,
    raw_attributes: Any,
) -> dict[str, Any] | None:
    """Zamienia boolean sprzed BK-205 na jawne ``legacy`` evidence.

    Stary zapis nie ma identyfikatora ani wersji reguły, pary stref ani daty
    stanu prawnego, więc nie może udawać pełnej oceny: status zawsze ``unknown``,
    a historyczne stwierdzenie zostaje zachowane jako dowód. Brak jakiegokolwiek
    zapisu zwraca ``None`` (ocena nie była wykonywana).
    """
    scenario = raw_attributes.get("scenario") if isinstance(raw_attributes, dict) else None
    compatibility = scenario.get("compatibility") if isinstance(scenario, dict) else None
    if not isinstance(compatibility, dict):
        compatibility = None
    if conflict_with_mpzp is None and compatibility is None:
        return None
    return {
        "status": "unknown",
        "reason_code": "LEGACY_BOOLEAN_ONLY",
        "aggregation": LEGACY_AGGREGATION_NOTE,
        "rationale": (
            "Snapshot sprzed BK-205 zawiera wyłącznie uproszczone stwierdzenie bez "
            "identyfikatora reguły, par stref i daty stanu prawnego; zachowano je "
            "jako historyczny dowód, a nie pełną ocenę."
        ),
        "manual_review_required": True,
        "zone_pairs": [],
        "sources": [],
        "informational_notice": COMPATIBILITY_INFORMATIONAL_NOTICE,
        "legacy_evidence": {
            "origin": (
                "pog_data.conflict_with_mpzp" if compatibility is None else "raw_attributes.scenario.compatibility"
            ),
            "conflict_with_mpzp": conflict_with_mpzp,
            "result": (compatibility or {}).get("result"),
            "reasoning": (compatibility or {}).get("reasoning"),
            "confidence": (compatibility or {}).get("confidence"),
        },
    }


def _legacy_status_evidence(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Odtwarza potwierdzenie statusu z zachowanego snapshotu sprzed BK-106."""
    raw_attributes = payload.get("raw_attributes") or {}
    app_metadata = (raw_attributes.get("app_metadata") if isinstance(raw_attributes, dict) else None) or {}
    raw_status = app_metadata.get("raw_legal_status") if isinstance(app_metadata, dict) else None
    source = payload.get("source") or {}
    if hasattr(source, "model_dump"):
        source = source.model_dump()
    if not isinstance(source, dict):
        source = {}
    act = payload.get("act") or {}
    if hasattr(act, "model_dump"):
        act = act.model_dump()
    if not isinstance(act, dict):
        act = {}
    if raw_status and official_status_code(str(raw_status)) == "binding":
        return {
            "source_name": source.get("source_name") or "POG",
            "source_id": source.get("source_id"),
            "official": True,
            "reference": source.get("source_url"),
            "raw_value": str(raw_status),
            "confirmed_at": source.get("fetched_at"),
        }
    release_id = source.get("data_release_id")
    sha = source.get("artifact_sha256")
    act_version = act.get("version") or source.get("act_version")
    if release_id and sha and act_version:
        return {
            "source_name": source.get("source_name") or "POG",
            "source_id": source.get("source_id"),
            "official": True,
            "reference": f"data_release:{release_id};sha256:{sha};act_version:{act_version}",
            "raw_value": None,
            "confirmed_at": source.get("fetched_at"),
        }
    return None


class InfrastructureResult(BaseModel):
    network_type: str = Field(
        description="Typ sieci uzbrojenia terenu.",
        json_schema_extra={"example": "water"},
    )
    buffer_m: float = Field(
        ge=0.0,
        description="Bufor techniczny wokół sieci w metrach.",
        json_schema_extra={"example": 4.0},
    )
    zone_area_sqm: float = Field(
        default=0.0,
        ge=0.0,
        description=(
            "Powierzchnia technicznego obszaru zabudowy odjęta przez tę strefę ochronną, w metrach kwadratowych."
        ),
    )
    rule_source: str | None = Field(
        default=None,
        description="Źródło lub podstawa konfiguracji reguły bufora.",
    )
    rule_confidence: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Pewność technicznej reguły bufora w skali 0-1.",
    )
    rule_note: str | None = Field(
        default=None,
        description="Uwagi i ograniczenia zastosowanej reguły bufora.",
    )
    affects_buildable_area: bool = Field(
        default=False,
        description="Czy strefa faktycznie pomniejszyła obszar zabudowy.",
    )
    network_geometry_geojson: dict[str, Any] | None = Field(
        default=None,
        description="Geometria sieci w WGS84 jako GeoJSON Feature.",
    )
    protection_zone_geojson: dict[str, Any] | None = Field(
        default=None,
        description=("Efektywna strefa ochronna pomniejszająca obszar zabudowy, w WGS84 jako GeoJSON Feature."),
    )
    source: SourceMetadata = Field(
        description="Metadane źródła danych o uzbrojeniu terenu.",
        json_schema_extra={
            "example": {
                "source_name": "KIUT",
                "source_url": "https://example.local/kiut",
                "fetched_at": "2026-07-02T12:00:00Z",
                "confidence": 0.7,
                "manual_review_required": True,
            }
        },
    )


class UtilitiesPreviewResult(BaseModel):
    coverage_status: Literal["covered", "not_covered", "unknown"] = Field(
        description=(
            "Czy powiat publikuje dane GESUT w publicznej warstwie podglądowej "
            "KIUT. Wartość unknown oznacza, że nie udało się tego rozstrzygnąć."
        ),
        json_schema_extra={"example": "covered"},
    )
    county_name: str | None = Field(
        default=None,
        description="Nazwa powiatu zwrócona przez KIUT, jeżeli była dostępna.",
        json_schema_extra={"example": "powiat krakowski"},
    )
    layer_available: bool = Field(
        description=(
            "True wyłącznie wtedy, gdy KIUT potwierdził publikację danych GESUT "
            "dla powiatu. Nie opisuje obecności sieci na samej działce."
        ),
        json_schema_extra={"example": True},
    )
    reason_code: str | None = Field(
        default=None,
        description=(
            "Kod przyczyny statusu unknown (np. KIUT_EMPTY_RESPONSE — usługa zwróciła pustą odpowiedź HTTP 200, "
            "brak danych z usługi). Dla innych statusów null."
        ),
        json_schema_extra={"example": None},
    )
    note: str = Field(
        description=("Nota wyjaśniająca ograniczenia podglądu. Nie zawiera odległości ani liczby obiektów sieciowych."),
    )
    source: SourceMetadata = Field(
        description="Metadane zapytania do publicznej warstwy WMS KIUT.",
    )

    @model_validator(mode="after")
    def validate_layer_available(self) -> Self:
        if self.layer_available != (self.coverage_status == "covered"):
            raise ValueError("layer_available musi być True wyłącznie dla statusu covered")
        if self.reason_code is not None and self.coverage_status != "unknown":
            raise ValueError("reason_code jest dozwolony wyłącznie dla statusu unknown")
        return self


RISK_RESULT_SCHEMA_VERSION = "2.0"
# Tolerancja udziałów w procentach (zaokrąglenia do 1e-4 pp).
_RISK_PCT_TOLERANCE = 0.01

RiskSectionName = Literal["flood", "nature"]
RiskSeverity = Literal["low", "medium", "high"]
RiskSectionStatus = Literal["available", "unavailable", "error", "unknown"]
RiskRelation = Literal[
    "no_match",  # wyłącznie snapshoty kontraktu 1.x
    "none_within_radius",
    "near",
    "boundary_only",
    "intersection",
    "unknown",
]
RiskProximityStatus = Literal["intersection", "near", "none_within_radius"]


class RiskProximityResult(BaseModel):
    """Najbliższy wynik jednej klasy powodziowej albo warstwy GDOŚ.

    Odległość jest liczona od poligonu działki do geometrii źródłowej
    w EPSG:2180. ``none_within_radius`` oznacza wyłącznie poprawnie
    sprawdzony brak obiektu w podanym promieniu; ``distance_m`` pozostaje wtedy
    ``null``, nigdy 0.
    """

    category: str
    label: str
    layer_name: str
    status: RiskProximityStatus
    search_radius_m: float = Field(gt=0.0)
    distance_m: float | None = Field(default=None, ge=0.0)
    feature_id: str | None = Field(default=None, max_length=500)
    name: str | None = None
    probability_class: str | None = None
    return_period_years: int | None = Field(default=None, gt=0)
    informational_only: bool = False

    @model_validator(mode="after")
    def validate_measurement(self) -> Self:
        if self.status == "none_within_radius":
            if self.distance_m is not None or self.feature_id is not None:
                raise ValueError("Brak obiektu w promieniu wymaga distance_m=null i feature_id=null.")
        else:
            if self.distance_m is None:
                raise ValueError("Wynik intersection/near wymaga odległości.")
            if self.status == "intersection" and self.distance_m > 1e-6:
                raise ValueError("Przecięcie musi mieć odległość 0 m.")
            if self.status == "near" and self.distance_m <= 0.0:
                raise ValueError("Wynik near wymaga dodatniej odległości.")
        return self


class PreliminaryFloodRiskAssessment(BaseModel):
    """Stan opcjonalnej oceny WORP, niezależny od stref ``HazardArea``."""

    status: Literal["contract_required", "available", "unavailable", "unknown"]
    method: Literal["WORP"] = "WORP"
    reason_code: str
    source_layers: list[str] = Field(default_factory=list)
    value: str | None = None
    note: str


class RiskResult(BaseModel):
    """Pojedynczy obiekt ryzyka (strefa powodziowa lub forma ochrony przyrody).

    Pola strukturalne (BK-303) są jedynym nośnikiem danych — ``description``
    to wyłącznie tekst prezentacyjny budowany z tych pól. ``None`` oznacza
    wartość nieznaną (np. snapshot sprzed BK-303), nigdy 0.
    """

    risk_type: str = Field(
        description="Typ ryzyka środowiskowego lub przestrzennego.",
        json_schema_extra={"example": "flood_zone"},
    )
    section: RiskSectionName | None = Field(
        default=None,
        description="Sekcja: flood (ISOK) albo nature (GDOŚ); None dla starego zapisu.",
    )
    feature_id: str | None = Field(
        default=None,
        max_length=500,
        description="Unikalny identyfikator obiektu w źródle (gml:id).",
    )
    severity: RiskSeverity | None = Field(default=None, description="Poziom istotności low/medium/high.")
    probability_class: str | None = Field(
        default=None,
        description="Klasa prawdopodobieństwa powodzi dosłownie ze źródła.",
        json_schema_extra={"example": "scenariusz Q 1% (raz na 100 lat)"},
    )
    return_period_years: int | None = Field(
        default=None,
        gt=0,
        description=(
            "Okres powtarzalności z atrybutu returnPeriod źródła; nigdy nie "
            "wyliczany z tekstu klasy prawdopodobieństwa."
        ),
    )
    protection_type: str | None = Field(default=None, description="Rodzaj formy ochrony przyrody (warstwa GDOŚ).")
    name: str | None = Field(default=None, description="Nazwa formy ochrony.")
    intersection_area_sqm: float | None = Field(
        default=None, ge=0.0, description="Pole przecięcia z działką w m² (EPSG:2180)."
    )
    intersection_pct: float | None = Field(
        default=None,
        ge=0.0,
        le=100.0 + _RISK_PCT_TOLERANCE,
        description="Udział przecięcia w powierzchni działki, %.",
    )
    touches_boundary: bool | None = Field(
        default=None,
        description="True: obiekt wyłącznie styka się z granicą działki (pole ≈ 0).",
    )
    proximity_status: RiskProximityStatus | None = Field(
        default=None,
        description="Relacja w ograniczonym promieniu wyszukiwania; null dla snapshotu 1.x.",
    )
    distance_m: float | None = Field(
        default=None,
        ge=0.0,
        description="Odległość od poligonu działki do obiektu [m, EPSG:2180]; null = nie zmierzono.",
    )
    search_radius_m: float | None = Field(
        default=None,
        gt=0.0,
        description="Promień, w którym wyszukiwano obiekt [m].",
    )
    layer_name: str | None = Field(default=None, description="Nazwa klasy/warstwy źródłowej.")
    informational_only: bool = Field(
        default=False,
        description="True: wyłącznie informacja geometryczna, bez wyznaczania strefy prawnej.",
    )
    description: str = Field(
        description="Tekst prezentacyjny zbudowany z pól strukturalnych.",
        json_schema_extra={"example": "Część działki znajduje się w obszarze zagrożenia powodziowego."},
    )
    geometry_geojson: dict[str, Any] | None = Field(
        default=None,
        description=("Geometria przecięcia ryzyka z działką w WGS84 jako GeoJSON Feature."),
    )
    warnings: list[str] = Field(default_factory=list)
    source: SourceMetadata = Field(
        description="Metadane źródła danych o ryzyku.",
        json_schema_extra={
            "example": {
                "source_name": "ISOK",
                "source_url": "https://example.local/isok",
                "fetched_at": "2026-07-02T12:00:00Z",
                "confidence": 0.85,
                "manual_review_required": False,
            }
        },
    )

    @model_validator(mode="after")
    def validate_boundary_consistency(self) -> Self:
        if self.touches_boundary is True and (self.intersection_area_sqm or 0.0) > 1e-3:
            raise ValueError("Styk granicy nie może mieć dodatniego pola przecięcia.")
        if self.proximity_status is not None:
            if self.search_radius_m is None or self.distance_m is None:
                raise ValueError("Pomiar bliskości wymaga distance_m i search_radius_m.")
            if self.proximity_status == "intersection" and self.distance_m > 1e-6:
                raise ValueError("Przecięcie musi mieć odległość 0 m.")
            if self.proximity_status == "near" and self.distance_m <= 0.0:
                raise ValueError("Wynik near wymaga dodatniej odległości.")
        return self


class RiskSectionResult(BaseModel):
    """Status i provenance sekcji ryzyka niezależnie od listy obiektów.

    ``features=[]`` z ``status=available`` to potwierdzony brak obiektów;
    ``unavailable``/``error`` to awaria źródła (nigdy „brak ryzyka”), a
    ``unknown`` — zapis sprzed BK-303. Liczniki i pola są ``None``, gdy sekcji
    nie sprawdzono.
    """

    schema_version: str = RISK_RESULT_SCHEMA_VERSION
    section: RiskSectionName
    status: RiskSectionStatus
    reason_code: str | None = Field(default=None, description="Kod przyczyny statusu innego niż available.")
    relation: RiskRelation = Field(
        description=(
            "no_match — brak obiektów; boundary_only — wyłącznie styk granicy; "
            "intersection — wspólna powierzchnia; unknown — nie sprawdzono."
        )
    )
    feature_count: int | None = Field(default=None, ge=0)
    intersecting_feature_count: int | None = Field(default=None, ge=0)
    boundary_feature_count: int | None = Field(default=None, ge=0)
    near_feature_count: int | None = Field(default=None, ge=0)
    union_intersection_area_sqm: float | None = Field(
        default=None,
        ge=0.0,
        description=("Pole sumy mnogościowej przecięć (bez podwójnego liczenia nakładających się obiektów), m²."),
    )
    union_intersection_pct: float | None = Field(
        default=None,
        ge=0.0,
        le=100.0 + _RISK_PCT_TOLERANCE,
        description="Udział sumy mnogościowej przecięć w działce, % (≤ 100).",
    )
    feature_ids: list[str] = Field(default_factory=list, description="Unikalne ID obiektów sekcji.")
    nearest_distance_m: float | None = Field(
        default=None,
        ge=0.0,
        description="Najmniejsza zmierzona odległość w sekcji [m]; null, gdy nic nie znaleziono lub nie sprawdzono.",
    )
    proximities: list[RiskProximityResult] = Field(
        default_factory=list,
        description="Wynik per klasa Q10/Q100/Q500 albo per warstwa GDOŚ, także none_within_radius.",
    )
    preliminary_assessment: PreliminaryFloodRiskAssessment | None = Field(
        default=None,
        description="Warunkowa ocena WORP; contract_required dopóki semantyka produktu nie jest potwierdzona.",
    )
    source: SourceMetadata | None = Field(
        default=None,
        description="Provenance zapytania — także dla pustego i nieudanego wyniku.",
    )
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_status(self) -> Self:
        measured = (
            self.feature_count,
            self.intersecting_feature_count,
            self.boundary_feature_count,
            self.union_intersection_area_sqm,
            self.union_intersection_pct,
        )
        if self.status == "available":
            if any(value is None for value in measured):
                raise ValueError("Sekcja available wymaga liczników i pola sumy.")
            if self.schema_version != "1.0" and self.near_feature_count is None:
                raise ValueError("Sekcja kontraktu 2.x wymaga licznika obiektów bliskich.")
            if self.source is None:
                raise ValueError("Sekcja available wymaga provenance źródła.")
            expected = (
                "intersection"
                if (self.intersecting_feature_count or 0) > 0
                else "boundary_only"
                if (self.boundary_feature_count or 0) > 0
                else "near"
                if (self.near_feature_count or 0) > 0
                else "no_match"
                if self.schema_version == "1.0"
                else "none_within_radius"
            )
            if self.relation != expected:
                raise ValueError("Relacja sekcji nie odpowiada licznikom obiektów.")
        else:
            if self.relation != "unknown" or any(value is not None for value in measured):
                raise ValueError("Sekcja niesprawdzona nie może mieć relacji ani pomiarów (null, nie 0).")
            if self.feature_ids:
                raise ValueError("Sekcja niesprawdzona nie może mieć obiektów.")
            if self.near_feature_count is not None or self.nearest_distance_m is not None or self.proximities:
                raise ValueError("Sekcja niesprawdzona nie może mieć pomiarów bliskości.")
        if self.nearest_distance_m is not None:
            distances = [item.distance_m for item in self.proximities if item.distance_m is not None]
            if distances and abs(self.nearest_distance_m - min(distances)) > 0.01:
                raise ValueError("nearest_distance_m musi odpowiadać minimum pomiarów sekcji.")
        if self.section != "flood" and self.preliminary_assessment is not None:
            raise ValueError("Wstępna ocena WORP dotyczy wyłącznie sekcji flood.")
        return self


# 1.2 (#321, AU-215): ``relief.sunlight`` (sezonowe nasłonecznienie z NMT) i ``relief.earthworks`` (objętość robót ziemnych z NMT).
TERRAIN_RESULT_SCHEMA_VERSION = "1.2"
# Tolerancja spójności ``height_difference_m == max - min``. Usługa podaje
# wysokości z dokładnością 0,1 m, a różnica jest zaokrąglana do 1 mm, więc
# tolerancja pokrywa wyłącznie szum zmiennoprzecinkowy, nie inną wartość.
HEIGHT_DIFFERENCE_TOLERANCE_M = 0.0015
# Tolerancja sumy udziałów klas nachylenia (zaokrąglenia do 0,01 pp).
_SLOPE_CLASS_SHARE_TOLERANCE_PCT = 0.1

TerrainStatus = Literal["available", "no_coverage", "unavailable", "unknown"]
_TERRAIN_STATUS_DESCRIPTION = (
    "available — pomiar wykonany; no_coverage — źródło potwierdziło brak danych "
    "wysokościowych dla obszaru (to NIE jest płaski teren); unavailable — próba "
    "pomiaru nie powiodła się (timeout, błąd usługi, niepoprawny raster); "
    "unknown — snapshot nie zawiera informacji o NMT (np. zapis sprzed BK-301)."
)


class TerrainSlopeStatistics(BaseModel):
    """Statystyki spadku terenu z pikseli, których środek leży w działce."""

    mean_deg: float = Field(ge=0.0, le=90.0, description="Średni spadek w stopniach.")
    median_deg: float = Field(ge=0.0, le=90.0, description="Mediana spadku w stopniach.")
    p90_deg: float = Field(
        ge=0.0,
        le=90.0,
        description="90. percentyl spadku w stopniach (interpolacja liniowa, R-7).",
    )
    max_deg: float = Field(ge=0.0, le=90.0, description="Maksymalny spadek w stopniach.")
    mean_pct: float = Field(ge=0.0, description="Średni spadek w procentach.")
    median_pct: float = Field(ge=0.0, description="Mediana spadku w procentach.")
    p90_pct: float = Field(ge=0.0, description="90. percentyl spadku w procentach.")
    max_pct: float = Field(ge=0.0, description="Maksymalny spadek w procentach.")


class TerrainSlopeClass(BaseModel):
    """Udział powierzchni w jednej jawnej, wersjonowanej klasie nachylenia."""

    class_id: str = Field(description="Stabilny identyfikator klasy, np. gentle.")
    label: str = Field(description="Etykieta klasy po polsku.")
    min_pct: float = Field(ge=0.0, description="Dolna granica klasy (włącznie), %.")
    max_pct: float | None = Field(
        default=None,
        description="Górna granica klasy (rozłącznie), %; None — klasa otwarta.",
    )
    pixel_count: int = Field(ge=0, description="Liczba pikseli klasy w działce.")
    area_sqm: float = Field(ge=0.0, description="Powierzchnia klasy w m².")
    share_pct: float = Field(ge=0.0, le=100.0, description="Udział w zmierzonej powierzchni działki, %.")


AspectDirection = Literal["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


class TerrainAspectResult(BaseModel):
    """Ekspozycja stoku jako statystyka kołowa kierunków spadku.

    ``flat`` — udział terenu nachylonego jest zbyt mały, by kierunek miał sens
    (wszystkie wartości kierunku są null, a nie 0°). ``dispersed`` — teren jest
    nachylony, ale kierunki są rozproszone (brak dominującej ekspozycji).
    """

    status: Literal["defined", "dispersed", "flat"]
    mean_azimuth_deg: float | None = Field(
        default=None,
        ge=0.0,
        lt=360.0,
        description="Średni azymut kierunku spadku (0° = północ, zgodnie z zegarem).",
    )
    resultant_length: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Długość wypadkowej jednostkowych wektorów (0 — brak kierunku, 1 — jednolity).",
    )
    dominant_direction: AspectDirection | None = Field(
        default=None, description="Sektor 45° średniego azymutu; tylko dla defined."
    )
    sector_shares_pct: dict[str, float] = Field(
        default_factory=dict,
        description="Udział pikseli nachylonych w 8 sektorach ekspozycji, %.",
    )
    non_flat_share_pct: float = Field(ge=0.0, le=100.0, description="Udział pikseli ze spadkiem ≥ progu płaskości, %.")
    flat_threshold_pct: float = Field(ge=0.0, description="Próg spadku, poniżej którego piksel jest płaski, %.")

    @model_validator(mode="after")
    def validate_direction_nulls(self) -> Self:
        if self.status == "flat" and (
            self.mean_azimuth_deg is not None
            or self.resultant_length is not None
            or self.dominant_direction is not None
        ):
            raise ValueError("Ekspozycja płaskiego terenu musi mieć null, nie 0°.")
        if self.status != "flat" and (self.mean_azimuth_deg is None or self.resultant_length is None):
            raise ValueError("Ekspozycja terenu nachylonego wymaga azymutu i wypadkowej.")
        if (self.status == "defined") != (self.dominant_direction is not None):
            raise ValueError("Kierunek dominujący jest dozwolony wyłącznie dla defined.")
        return self


class TerrainProfileSample(BaseModel):
    distance_m: float = Field(ge=0.0, description="Odległość od początku linii, m.")
    x: float = Field(description="Easting EPSG:2180.")
    y: float = Field(description="Northing EPSG:2180.")
    height_m: float | None = Field(
        default=None,
        description="Wysokość (interpolacja dwuliniowa); null dla NoData, nigdy 0.",
    )
    inside_parcel: bool = Field(description="Czy próbka leży w obrysie działki.")


class TerrainProfileResult(BaseModel):
    """Deterministyczny profil wysokościowy wzdłuż zapisanej linii."""

    method: str = Field(description="Reguła wyznaczenia linii profilu.")
    crs: Literal["EPSG:2180"] = "EPSG:2180"
    start: tuple[float, float] = Field(description="Początek linii (easting, northing).")
    end: tuple[float, float] = Field(description="Koniec linii (easting, northing).")
    length_m: float = Field(ge=0.0)
    step_m: float = Field(gt=0.0, description="Krok próbkowania, m.")
    interpolation: Literal["bilinear"] = "bilinear"
    samples: list[TerrainProfileSample] = Field(default_factory=list)
    line_geojson: dict[str, Any] | None = Field(
        default=None, description="Linia profilu w WGS84 jako GeoJSON Feature (prezentacja)."
    )


class TerrainRasterMetadata(BaseModel):
    """Parametry rastra źródłowego, na którym wykonano obliczenia."""

    coverage_id: str
    crs: Literal["EPSG:2180"] = "EPSG:2180"
    resolution_m: float = Field(gt=0.0, description="Rozmiar piksela (kwadratowego), m.")
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)
    bbox: tuple[float, float, float, float] = Field(
        description="Zakres pobranego rastra (minx, miny, maxx, maxy) EPSG:2180."
    )
    buffer_m: float = Field(ge=0.0, description="Bufor wokół bbox działki (kernel 3×3).")
    size_bytes: int = Field(ge=0, description="Rozmiar pobranego GeoTIFF.")
    nodata_value: float | None = Field(default=None, description="NoData zadeklarowane w GeoTIFF (GDAL_NODATA).")
    nodata_policy: str = Field(description="Jawna reguła maskowania NoData.")
    vertical_datum: str | None = Field(default=None, description="Układ wysokości.")
    gdal_version: str | None = Field(default=None, description="Wersja GDAL użyta do dekodowania rastra.")


class TerrainSunlightDay(BaseModel):
    """Godziny bezpośredniego Słońca na dobę w jednej z czterech dat charakterystycznych."""

    label: str = Field(description="Nazwa daty charakterystycznej (równonoc, przesilenie).")
    month: int = Field(ge=1, le=12)
    day: int = Field(ge=1, le=31)
    day_length_h: float = Field(ge=0.0, le=24.0, description="Długość dnia nad płaskim horyzontem bez przeszkód, h.")
    mean_sun_hours: float | None = Field(default=None, ge=0.0, le=24.0, description="Średnia godzin Słońca po pikselach działki, h; null — dzień/noc polarna.")
    min_sun_hours: float | None = Field(default=None, ge=0.0, le=24.0, description="Najmniej nasłonecznione piksele, h.")
    max_sun_hours: float | None = Field(default=None, ge=0.0, le=24.0, description="Najbardziej nasłonecznione piksele, h.")
    polar: str | None = Field(default=None, description="Dzień albo noc polarna (poza Polską); wtedy godziny są null.")


class TerrainSunlightResult(BaseModel):
    """Sezonowe nasłonecznienie z rastra NMT (#321, ADR-074): model z jawnymi założeniami, nie dokumentacja WT."""

    model_version: str
    status: TerrainStatus = Field(description="available — policzono; unavailable — nie policzono (kod w reason_code); null godzin nie oznacza 0 h.")
    reason_code: str | None = None
    latitude_deg: float | None = Field(default=None, description="Szerokość geograficzna punktu wewnątrz działki, ° (WGS84).")
    sample_count: int | None = Field(default=None, ge=0, description="Liczba pikseli, po których uśredniono godziny (≤ 400).")
    eligible_pixel_count: int | None = Field(default=None, ge=0, description="Piksele działki z gradientem 3×3, z których wybrano próbkę.")
    time_step_minutes: float = Field(gt=0.0)
    horizon_sector_deg: float = Field(gt=0.0)
    search_distance_m: float = Field(gt=0.0)
    days: list[TerrainSunlightDay] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    relation_note: str = Field(default="", description="Relacja do wiersza „nasłonecznienie” dodatkowych uwarunkowań (BK-805).")

    @model_validator(mode="after")
    def validate_status(self) -> Self:
        if self.status == "available" and (not self.days or self.sample_count is None or self.latitude_deg is None):
            raise ValueError("Wynik available wymaga dni, próbki i szerokości geograficznej.")
        if self.status != "available" and self.days:
            raise ValueError("Wynik bez pomiaru nie może zawierać godzin (null, nie 0).")
        return self


class TerrainEarthworksScenario(BaseModel):
    scenario_id: Literal["level_at_mean_height", "best_fit_plane"]
    label: str
    reference_height_m: float | None = Field(default=None, description="Wysokość płaszczyzny odniesienia (w środku ciężkości), m n.p.m.")
    plane_slope_pct: float | None = Field(default=None, ge=0.0, description="Spadek płaszczyzny najmniejszych kwadratów, %.")
    plane_downslope_azimuth_deg: float | None = Field(default=None, ge=0.0, lt=360.0, description="Kierunek spadku płaszczyzny (0° = N); null dla płaskiej.")
    cut_m3: float = Field(ge=0.0, description="Wykop (teren powyżej poziomu odniesienia), m³.")
    fill_m3: float = Field(ge=0.0, description="Nasyp (teren poniżej poziomu odniesienia), m³.")
    net_m3: float = Field(description="Nasyp − wykop, m³; bilans ≈ 0 z założenia obu scenariuszy.")
    max_cut_depth_m: float = Field(ge=0.0)
    max_fill_height_m: float = Field(ge=0.0)


class TerrainEarthworksResult(BaseModel):
    """Objętość robót ziemnych z rastra NMT (#321, ADR-074): różnica rastra i poziomu albo płaszczyzny odniesienia."""

    model_version: str
    status: TerrainStatus = Field(description="available — policzono; unavailable — nie policzono; null m³ nie oznacza 0 m³.")
    reason_code: str | None = None
    method: str
    pixel_count: int | None = Field(default=None, ge=0, description="Zmierzone piksele działki, z których policzono objętości.")
    analysed_area_m2: float | None = Field(default=None, ge=0.0, description="Pole zmierzonych pikseli (nie pole ewidencyjne), m².")
    valid_area_share_pct: float | None = Field(default=None, ge=0.0, le=100.0, description="Udział zmierzonych pikseli w pikselach działki, %.")
    scenarios: list[TerrainEarthworksScenario] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_status(self) -> Self:
        if self.status == "available" and (not self.scenarios or self.pixel_count is None or self.analysed_area_m2 is None):
            raise ValueError("Wynik available wymaga scenariuszy i pola zmierzonych pikseli.")
        if self.status != "available" and self.scenarios:
            raise ValueError("Wynik bez pomiaru nie może zawierać objętości (null, nie 0 m³).")
        return self


class TerrainReliefResult(BaseModel):
    """Pochodne rastra NMT (BK-302): spadek, klasy, ekspozycja i profil."""

    schema_version: str = TERRAIN_RESULT_SCHEMA_VERSION
    algorithm_version: str = Field(description="Wersja algorytmu pochodnych.")
    slope_classes_version: str = Field(description="Wersja tabeli klas nachylenia.")
    status: TerrainStatus = Field(description=_TERRAIN_STATUS_DESCRIPTION)
    reason_code: str | None = Field(default=None, description="Kod przyczyny statusu innego niż available.")
    resolution_m: float | None = Field(default=None, gt=0.0, description="Rozdzielczość danych źródłowych, m.")
    parcel_pixel_count: int | None = Field(default=None, ge=0, description="Piksele, których środek leży w działce.")
    valid_pixel_count: int | None = Field(default=None, ge=0, description="Piksele działki z poprawnym oknem 3×3.")
    nodata_pixel_count: int | None = Field(default=None, ge=0, description="Piksele działki bez danych (maskowane).")
    valid_area_share_pct: float | None = Field(
        default=None, ge=0.0, le=100.0, description="Udział zmierzonych pikseli działki, %."
    )
    min_height_m: float | None = None
    max_height_m: float | None = None
    mean_height_m: float | None = None
    slope: TerrainSlopeStatistics | None = None
    slope_classes: list[TerrainSlopeClass] = Field(default_factory=list)
    aspect: TerrainAspectResult | None = None
    profile: TerrainProfileResult | None = None
    sunlight: TerrainSunlightResult | None = Field(
        default=None,
        description="Sezonowe nasłonecznienie z NMT (#321): godziny Słońca w 4 datach. null — odpowiedź sprzed #321 albo relief bez pomiaru.",
    )
    earthworks: TerrainEarthworksResult | None = Field(
        default=None,
        description="Objętość robót ziemnych z NMT (#321): wykop i nasyp dla wyrównania do poziomu i płaszczyzny. null — jak sunlight.",
    )
    raster: TerrainRasterMetadata | None = None
    source: SourceMetadata | None = Field(
        default=None, description="Provenance zapytania WCS — także dla wyniku pustego."
    )
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_status_consistency(self) -> Self:
        measured = (
            self.slope,
            self.aspect,
            self.min_height_m,
            self.max_height_m,
            self.mean_height_m,
        )
        if self.status == "available":
            if self.slope is None or self.aspect is None or not self.slope_classes:
                raise ValueError("Wynik available wymaga spadku, klas i ekspozycji.")
            if self.resolution_m is None or self.raster is None or self.source is None:
                raise ValueError("Wynik available wymaga rozdzielczości, rastra i źródła.")
            total = sum(item.share_pct for item in self.slope_classes)
            if abs(total - 100.0) > _SLOPE_CLASS_SHARE_TOLERANCE_PCT:
                raise ValueError("Udziały klas nachylenia muszą sumować się do 100%.")
        else:
            if any(value is not None for value in measured) or self.slope_classes:
                raise ValueError("Wynik bez pomiaru nie może zawierać statystyk (null, nie 0).")
            if self.status in {"no_coverage", "unavailable"} and self.source is None:
                raise ValueError("Pusty wynik musi zachować provenance źródła.")
        return self


class TerrainCrosscheck(BaseModel):
    """Pomiar kontrolny; nie jest drugim nadrzędnym zakresem wysokości."""

    min_height_m: float
    max_height_m: float
    grid_size_m: float | None = None
    source: SourceMetadata
    max_difference_m: float = Field(ge=0)
    threshold_m: float = Field(default=0.5, ge=0)
    warning_code: Literal["NMT_CROSSCHECK_DIFF"] | None = None


class TerrainResult(BaseModel):
    """Rzeźba terenu działki jako pierwszoklasowa sekcja wyniku (BK-301)."""

    schema_version: str = TERRAIN_RESULT_SCHEMA_VERSION
    status: TerrainStatus = Field(description=_TERRAIN_STATUS_DESCRIPTION)
    reason_code: str | None = Field(
        default=None,
        description="Kod przyczyny statusu innego niż available, np. SERVICE_TIMEOUT.",
    )
    min_height_m: float | None = Field(
        default=None,
        description="Najniższa wysokość terenu w obrysie działki, m n.p.m. (może być ujemna).",
        json_schema_extra={"example": 112.3},
    )
    max_height_m: float | None = Field(
        default=None,
        description="Najwyższa wysokość terenu w obrysie działki, m n.p.m.",
        json_schema_extra={"example": 115.7},
    )
    height_difference_m: float | None = Field(
        default=None,
        ge=0.0,
        description="Deniwelacja max − min w metrach; 0 oznacza zmierzony płaski teren.",
        json_schema_extra={"example": 3.4},
    )
    grid_size_m: float | None = Field(
        default=None,
        gt=0.0,
        description="Rozdzielczość siatki próbkowania raportowana przez usługę, m.",
        json_schema_extra={"example": 4.0},
    )
    sampled_points: int | None = Field(
        default=None,
        ge=0,
        description="Liczba punktów siatki próbkowania raportowana przez usługę.",
        json_schema_extra={"example": 676},
    )
    source: SourceMetadata | None = Field(
        default=None,
        description=(
            "Provenance zapytania NMT. Obecne także dla braku pokrycia i "
            "niedostępności; null tylko dla statusu unknown."
        ),
    )
    warnings: list[str] = Field(default_factory=list)
    elevation_method: Literal["wcs_raster", "polygon_service"] | None = None
    elevation_note: str | None = None
    crosscheck: TerrainCrosscheck | None = None
    relief: TerrainReliefResult | None = Field(
        default=None,
        description="Spadek, ekspozycja i profil z rastra NMT (BK-302), jeżeli liczone.",
    )

    @model_validator(mode="after")
    def validate_measurement(self) -> Self:
        heights = (self.min_height_m, self.max_height_m, self.height_difference_m)
        if self.status == "available":
            if any(value is None for value in heights):
                raise ValueError("Wynik available wymaga Hmin, Hmax i deniwelacji.")
            assert self.min_height_m is not None and self.max_height_m is not None
            assert self.height_difference_m is not None
            if self.max_height_m < self.min_height_m:
                raise ValueError("max_height_m nie może być mniejsze od min_height_m.")
            expected = self.max_height_m - self.min_height_m
            if abs(self.height_difference_m - expected) > HEIGHT_DIFFERENCE_TOLERANCE_M:
                raise ValueError("height_difference_m musi równać się max − min.")
        elif any(value is not None for value in heights):
            raise ValueError("Bez pomiaru wysokości muszą być null — brak danych to nie 0 m.")
        if self.status != "unknown" and self.source is None:
            raise ValueError("Wynik NMT musi zachować provenance źródła.")
        return self


class AnalyzeResponse(BaseModel):
    analysis_id: int | None = Field(
        default=None,
        description="Identyfikator analizy, None gdy wynik nie został zapisany.",
        json_schema_extra={"example": 123},
    )
    status: str = Field(
        description=(
            "Status nagłówkowy analizy, zachowany dla zgodności wstecznej: complete, gdy wszystkie sekcje w zakresie "
            "są sprawdzone (completeness.complete, AU-104), w przeciwnym razie partial; waiting_for_user_input przy "
            "wstrzymaniu. Treść niesie completeness/headline, nie ta etykieta."
        ),
        json_schema_extra={"example": "partial"},
    )
    analyzed_at: datetime = Field(
        description="Data i czas wykonania analizy.",
        json_schema_extra={"example": "2026-07-02T12:00:00Z"},
    )
    parcel: ParcelGeometryResponse | None = Field(
        default=None,
        description="Geometria i metryki działki, jeżeli udało się ją ustalić.",
        json_schema_extra={"example": None},
    )
    mpzp_zones: list[MpzpZoneResult] = Field(
        description="Lista stref MPZP przecinających działkę.",
        json_schema_extra={"example": []},
    )
    pog: PogResult | None = Field(
        default=None,
        description="Wynik analizy POG i OUZ, jeżeli dane są dostępne.",
        json_schema_extra={"example": None},
    )
    infrastructure: list[InfrastructureResult] = Field(
        description="Lista wykrytych sieci uzbrojenia terenu.",
        json_schema_extra={"example": []},
    )
    utilities_preview: UtilitiesPreviewResult | None = Field(
        default=None,
        description=(
            "Trzystanowy wynik sprawdzenia, czy powiat publikuje podgląd GESUT "
            "w KIUT. Pole prezentacyjne nie jest analizą odległości do sieci."
        ),
        json_schema_extra={"example": None},
    )
    risks: list[RiskResult] = Field(
        description="Lista ryzyk środowiskowych i przestrzennych.",
        json_schema_extra={"example": []},
    )
    risk_sections: list[RiskSectionResult] = Field(
        default_factory=list,
        description=(
            "Status i provenance sekcji flood (ISOK) i nature (GDOŚ) niezależnie "
            "od listy risks; pusta lista tylko w odpowiedziach sprzed BK-303."
        ),
    )
    terrain: TerrainResult | None = Field(
        default=None,
        description=(
            "Rzeźba terenu z NMT: Hmin, Hmax, deniwelacja i jakość pomiaru. "
            "Status odróżnia brak pokrycia, niedostępność i snapshot bez danych "
            "od zmierzonej zerowej deniwelacji."
        ),
        json_schema_extra={"example": None},
    )
    land_cover: LandCoverResult | None = None
    road_context: RoadContextResult | None = Field(
        default=None,
        description=(
            "Najbliższa droga z lokalnego wydania BDOT10k (Task 23.1–23.2): odległość od działki do osi jezdni w EPSG:2180, "
            "relacja geometryczna, kategoria i klasa ze źródła oraz metadane wyszukiwania. Bliskość geometryczna nie "
            "jest potwierdzeniem prawnego dostępu do drogi publicznej. null — odpowiedź sprzed tej sekcji."
        ),
    )
    neighbour_buildings: NeighbourBuildingsResult | None = Field(
        default=None,
        description=(
            "Kontekst istniejącej zabudowy z obrysów BDOT10k (Task 23.3): budynki na działce i w buforach 50/100/200 m "
            "(pierścień buffer(działka, r) − działka), bez danych osobowych. To opis otoczenia, nie ocena możliwości "
            "zabudowy. null — odpowiedź sprzed tej sekcji."
        ),
    )
    power_lines: PowerLinesResult | None = Field(
        default=None,
        description=(
            "Linie energetyczne z lokalnego wydania BDOT10k, OT_SULN_L (#391): najbliższe istniejące linie w promieniu od "
            "działki z odległością do osi (EPSG:2180), klasą napięcia (średnie/wysokie/najwyższe — bez napięcia znamionowego), "
            "geometrią do mapy i orientacyjnym pasem od osi dla klasy napięcia. Dane BDOT10k nie są kompletne, więc brak linii "
            "w promieniu (no_match) nie dowodzi ich braku, a brak pokrycia (no_coverage) i awaria (unavailable) nie oznaczają "
            "braku linii. To nie jest ocena stref ochronnych ani uzgodnienie z operatorem sieci. Sekcja informacyjna: nie "
            "wchodzi do macierzy jakości ani kompletności. null — odpowiedź sprzed #391."
        ),
    )
    landslides: LandslidesResult | None = Field(
        default=None,
        description=(
            "Osuwiska i ruchy masowe z SOPO10k PIG-PIB (#315): strefy aktywności osuwisk (aktywne ciągle, okresowo, nieaktywne) i "
            "tereny zagrożone w promieniu od działki z położeniem jako pasmem tolerancji ±10 m (within_or_near/outside), odległością "
            "do granicy strefy tylko poza pasmem (zaokrąglona do 10 m) oraz gminami opracowania (aktualność terenowa). SOPO10k ma skalę "
            "1:10 000 (ok. 10 m w terenie), a obrys działki pochodzi z EGiB i jest wielokrotnie dokładniejszy; opis usługi PIG-PIB "
            "odradza łączenie takich danych, dlatego nie podajemy pola ani udziału przecięcia ani dokładnej odległości. Wynik jest "
            "orientacyjny, nie jest oceną stateczności. "
            "Brak stref w promieniu (no_match) nie dowodzi braku osuwiska, a no_coverage (gmina spoza opracowania) i unavailable "
            "nie oznaczają braku osuwisk. null — odpowiedź sprzed #315."
        ),
    )
    geology: GeologyResult | None = Field(
        default=None,
        description=(
            "Geologia i wody podziemne z PIG-PIB (#320): wydzielenia warunków budowlanych z Przeglądowej mapy geologiczno-inżynierskiej "
            "Polski 1:300 000 (przecięcie z działką: opis, pole i udział) oraz obiekty hydrogeologiczne CBDH i otwory wiertnicze CBDG w "
            "promieniu (odległość od obrysu w EPSG:2180, głębokość obiektu, przeznaczenie). Wskazówka regionalna, nie opis gruntu działki; "
            "źródła nie podają głębokości zwierciadła wody ani profilu litologicznego (pole not_covered). Brak poligonu mapy to brak "
            "pokrycia (no_coverage), a brak obiektów w promieniu nie dowodzi braku wody; unavailable nie oznacza braku ograniczeń. "
            "null — odpowiedź sprzed #320."
        ),
    )
    soils: SoilsResult | None = Field(
        default=None,
        description=(
            "Gleby z Mapy glebowo-rolniczej GUGiK (#321): kontury glebowe pod punktami próbkowania działki (kody kompleksu, typu/podtypu, podłoża "
            "i rok stanu opracowania wg źródła, bez interpretacji). Bez pola, udziału procentowego i odległości (dane archiwalne w małej skali). "
            "Brak konturu w zasięgu opracowania to no_match i nie dowodzi braku gleb; no_coverage (poza zasięgiem) i unavailable nie oznaczają "
            "braku ograniczeń. Klimat poza zakresem (contract_required). null — odpowiedź sprzed #321."
        ),
    )
    special_zones: SpecialZonesResult | None = Field(
        default=None,
        description=(
            "Strefy ochronne i ograniczenia specjalne (#322): obszary Portu Polska (CPK; prawo pierwokupu, zakazy inwestycyjne, prawo badań, "
            "plany rezerwacji) z WFS GUGiK, cmentarze z BDOT10k z progami 50 m i 300 m, status uzdrowiskowy gminy z rejestru Ministra Zdrowia "
            "(tylko poziom gminy, bez granic stref A, B, C) oraz tereny zamknięte (brak publicznego źródła: no_coverage). Położenie to pasmo "
            "tolerancji ±10 m (within_or_near/outside), odległości zaokrąglone do 10 m, bez pola i udziału przecięcia, bo mapy źródłowe są "
            "w skali 1:10 000 lub mniejszej, a obrys działki z EGiB jest wielokrotnie dokładniejszy. Sekcja informacyjna, nie opinia prawna: "
            "brak wpisu (no_match), no_coverage, unavailable i unknown nie oznaczają braku ograniczenia. null — odpowiedź sprzed #322."
        ),
    )
    nuisances: NuisancesResult | None = Field(
        default=None,
        description=(
            "Zagrożenia i uciążliwości (#319): sześć podsekcji o rozłącznych statusach. Hałas (mapy akustyczne 2017) i jakość powietrza (stacje GIOŚ) są "
            "odnotowane z klas sekcji additional_constraints; azbest pochodzi z Bazy Azbestowej (WFS GeoAzbest: działki i budynki z wyrobami, odległość "
            "od obrysu działki co 1 m, stopień pilności i rok ze źródła); obiekty uciążliwe, osiadanie terenu i stagnacja wody to contract_required "
            "(no_coverage z jawnym powodem). Sekcja informacyjna, nie opinia prawna: baza azbestowa jest zasilana przez gminy, więc brak wpisu "
            "(no_match, no_coverage), unavailable i unknown nie oznaczają braku azbestu ani innego zagrożenia. null — odpowiedź sprzed #319."
        ),
    )
    heritage: HeritageResult | None = Field(
        default=None,
        description=(
            "Zabytki i ochrona archeologiczna z rejestrów NID (#314): Pomniki Historii i Światowe Dziedzictwo UNESCO (WFS, geometria "
            "w EPSG:2180: przecięcie i odległość) oraz rejestr zabytków nieruchomych i archeologicznych (WMS bez geometrii: obiekty "
            "pod wybranymi punktami działki). Brak wyniku nie dowodzi braku ochrony: Gminna Ewidencja Zabytków, strefy ochrony "
            "konserwatorskiej w MPZP i decyzje konserwatora mogą wprowadzać dodatkową ochronę. Sekcja informacyjna: nie wchodzi do "
            "macierzy jakości ani kompletności. null — odpowiedź sprzed #314."
        ),
    )
    egib: EgibResult | None = Field(
        default=None,
        description=(
            "Nieosobowe dane ewidencyjne działek (AU-212): powierzchnia urzędowa, użytki i klasy gleby z powiatowych usług "
            "WFS, per działka i z rozłącznym statusem. Bez grupy rejestrowej, właścicieli i innych danych osobowych. "
            "Brak potwierdzonego kontraktu powiatu to no_coverage (EGIB_CONTRACT_REQUIRED), nie brak użytku. null — "
            "odpowiedź sprzed AU-212."
        ),
    )
    market: MarketResult | None = Field(
        default=None,
        description=(
            "Opcjonalny kontekst rynku nieruchomości (BK-802): statystyki cen jednostkowych transakcji z RCN w jawnym oknie "
            "czasu, promieniu i rodzaju nieruchomości, z liczebnością próby i okresem. To obserwacje próby, nie wycena "
            "działki; próba mniejsza niż 5 ukrywa statystyki z kodem powodu. Brak pokrycia, awaria usługi i brak transakcji "
            "to rozłączne statusy — żaden nie oznacza ceny 0. null — odpowiedź sprzed BK-802."
        ),
    )
    accessibility: AccessibilityResult | None = Field(
        default=None,
        description=(
            "Opcjonalna dostępność usług i transportu (BK-803): izochrony 5/10/15 min i trasy do punktów usług po sieci, osobno "
            "pieszo i samochodem, z wersją silnika, sieci i profilu. Bez potwierdzonego dostawcy routingu: unavailable z kodem "
            "ACCESSIBILITY_CONTRACT_NOT_CONFIRMED (research) — nie uruchamia się model zastępczy. Odległość w linii prostej, czas "
            "trasy i izochrona są rozdzielone; brak połączenia nie ma czasu 0. null — odpowiedź sprzed BK-803."
        ),
    )
    permits: PermitsResult | None = Field(
        default=None,
        description=(
            "Opcjonalny kontekst pozwoleń na budowę (BK-804). Bez potwierdzonego publicznego API (status research): unavailable z "
            "kodem PERMITS_CONTRACT_NOT_CONFIRMED, urzędowym linkiem do wyszukiwarki GUNB i ograniczeniami. Niedostępność nie "
            "oznacza braku pozwoleń; wniosek, decyzja i uchylenie są odrębne, a adres i geometria dają tylko kandydata. "
            "null — odpowiedź sprzed BK-804."
        ),
    )
    additional_constraints: AdditionalConstraintsResult | None = Field(
        default=None,
        description=(
            "Dodatkowe uwarunkowania (BK-805): macierz ośmiu klas (hałas, jakość powietrza, geologia, hydrogeologia, gleby, lasy, "
            "nasłonecznienie, osuwiska). Klasa bez potwierdzonego kontraktu ma status research i jest wyłączona z wniosków; "
            "włączone: przecięcie z GZWP, lasy (z land_cover) i model nasłonecznienia o jawnych założeniach. Brak danych i "
            "awaria usługi nie oznaczają braku ograniczenia. null — odpowiedź sprzed BK-805."
        ),
    )
    area_composition: AreaComposition | None = Field(
        default=None,
        description=(
            "Skład terenu (AU-211) dla analizy kilku działek albo narysowanego wielokąta: działki składowe z polem, "
            "obwodem i rozbiciem stref MPZP oraz POG, pole sumy i nakładanie, klucz SHA-256 znormalizowanej "
            "geometrii. null — analiza pojedynczej działki (metody map, address, parcel_id) albo odpowiedź sprzed AU-211."
        ),
    )
    section_quality: SectionQualityMatrix | None = Field(
        default=None,
        description=(
            "Macierz kompletności i świeżości sekcji zapisana z analizą (BK-504): "
            "status według kontraktu źródła, źródło, czas pobrania, wydanie, "
            "manual review i świeżość wg reguły źródła w chwili analizy. Ta sama "
            "macierz trafia do UI i raportu PDF. null tylko dla wyniku jeszcze "
            "niezapisanego."
        ),
    )
    completeness: Completeness | None = Field(
        default=None,
        description=(
            "Kompletność analizy (AU-104): liczba sprawdzonych sekcji w zakresie, lista sekcji ze stanem "
            "(checked, missing, out_of_scope) i zastrzeżeniami. complete wymaga, by wszystkie sekcje w zakresie były "
            "sprawdzone (available albo potwierdzone no_match); MPZP może być ustalone z aktu i dokumentu "
            "(assignment_method), a lokalny wektor stref jest wyższą jakością, nie warunkiem. Zapis sprzed AU-104 "
            "jest odtwarzany przy odczycie (origin=reconstructed)."
        ),
    )
    headline: str | None = Field(
        default=None,
        description=(
            "Komunikat nagłówkowy kompletności, np. „6 z 8 sekcji sprawdzono; brak: MPZP, strefy POG”. "
            "Ten sam tekst jest w UI i na stronie 1 raportu PDF."
        ),
        json_schema_extra={"example": "6 z 8 sekcji sprawdzono; brak: MPZP, strefy POG."},
    )
    buildable_area_sqm: float | None = Field(
        default=None,
        ge=0.0,
        description="Szacowana powierzchnia możliwa do zabudowy w metrach kwadratowych.",
        json_schema_extra={"example": 560.0},
    )
    manual_zone_required: bool = Field(
        default=False,
        description=(
            "Czy analiza wymaga ręcznego podania symbolu strefy z mapy "
            "rastrowej (gmina nie udostępnia wektorowych danych MPZP). Jeżeli "
            "True, wznów analizę przez POST /analyze/resume z analysis_id "
            "i odczytanym symbolem strefy."
        ),
        json_schema_extra={"example": False},
    )
    mpzp_discovery: MpzpDiscoverySection | None = Field(
        default=None,
        description=(
            "Akty MPZP wskazane przez KIMPZP w punktach działki (numer uchwały, daty, "
            "linki, zmiany) i status źródła. null — snapshot sprzed AU-004 albo "
            "discovery się nie wykonało."
        ),
    )
    mpzp_acts: list[MpzpActResult] = Field(
        default_factory=list,
        description=(
            "Akty MPZP przecinające działkę, scalone z Rejestru Urbanistycznego i KIMPZP: numer, tytuł, daty, "
            "status prawny, dokument, udział działki objęty aktem (EPSG:2180) i pierwszeństwo informacyjne. "
            "Akt nie jest strefą. Pusta lista bez mpzp_status oznacza zapis sprzed AU-101; ze stanem — brak aktu "
            "(patrz mpzp_status.status)."
        ),
    )
    mpzp_general_provisions: list[MpzpActGeneralProvisions] = Field(
        default_factory=list,
        description=(
            "Przepisy ogólne planu per akt: dotyczą całego planu i nie są przypisane do strefy działki. Pusta lista nie "
            "oznacza, że plan ich nie ma (tryb legacy ich nie czyta)."
        ),
    )
    mpzp_status: MpzpStatus | None = Field(
        default=None,
        description=(
            "Rozłączny stan ustalenia MPZP (available, ambiguous, no_match, no_coverage, unavailable, unknown) z "
            "kodem powodu, stanem kanałów KIMPZP i RU oraz aktami odrzuconymi z diagnostyką. null — zapis sprzed AU-103."
        ),
    )
    manual_zone_context: ManualZoneContext | None = Field(
        default=None,
        description=(
            "Obecne tylko przy manual_zone_required=True: plan, kandydaci "
            "symboli, przypięty dokument i klucz podglądu rastrowego, które UI "
            "pokazuje przed formularzem symbolu."
        ),
    )
    warnings: list[WarningMessage] = Field(
        description="Ostrzeżenia o niepewności lub brakujących sekcjach analizy.",
        json_schema_extra={"example": []},
    )
    sources: list[SourceMetadata] = Field(
        description="Wszystkie zewnętrzne źródła danych użyte w analizie, bez duplikatów po source_id i data_release_id.",
        json_schema_extra={"example": []},
    )

    @model_validator(mode="after")
    def consolidate_warnings_and_sources(self) -> Self:
        """#329: jedno ostrzeżenie na treść (z listą sekcji) i jedno źródło na ``source_id`` + wydanie danych."""
        self.warnings = consolidate_warnings(self.warnings)
        self.sources = unique_sources(self.sources)
        return self

    @computed_field(  # type: ignore[prop-decorator]
        description=(
            "Token dostępu do raportu PDF i dokumentu tej analizy (AU-012): "
            "``v2.<exp>.<kid>.<sig>``, ważny ``ACCESS_TOKEN_TTL_SECONDS`` (domyślnie 30 dni) "
            "i wyliczany przy każdej odpowiedzi — także z cache. Przekazuj go w nagłówku "
            "``X-Analysis-Token``; do adresów URL użyj krótkotrwałego tokenu z "
            "``POST /analyze/{id}/links``. None dla wyniku niezapisanego."
        ),
    )
    @property
    def access_token(self) -> str | None:
        if self.analysis_id is None:
            return None
        return make_analysis_token(self.analysis_id)


class AnalysisLinksRequest(BaseModel):
    """Żądanie linku do raportu PDF i pakietu audytowego (AU-012)."""

    purpose: Literal["download", "share"] = Field(
        default="download",
        description=(
            "``download`` — bezpośrednie pobranie (domyślnie 15 min, ``ACCESS_TOKEN_DOWNLOAD_TTL_SECONDS``); "
            "``share`` — link „Udostępnij” (domyślnie 30 dni, ``ACCESS_TOKEN_TTL_SECONDS``). "
            "Termin nie przekracza ważności tokenu, którym uwierzytelniono żądanie."
        ),
    )


class AnalysisLinksResponse(BaseModel):
    """Krótkotrwałe linki do raportu PDF i pakietu audytowego jednej analizy (AU-012)."""

    analysis_id: int = Field(description="Identyfikator analizy.")
    purpose: Literal["download", "share"] = Field(description="Rodzaj linku z żądania.")
    access_token: str = Field(
        description="Token ``v2.<exp>.<kid>.<sig>`` ważny do ``expires_at``; można go też podać w nagłówku.",
    )
    expires_at: datetime = Field(description="Koniec ważności tokenu (UTC).")
    expires_in_seconds: int = Field(ge=0, description="Pozostały czas ważności w sekundach.")
    report_url: str = Field(description="Ścieżka względem adresu API: raport PDF z tokenem.")
    audit_package_url: str = Field(description="Ścieżka względem adresu API: pakiet audytowy ZIP z tokenem.")


class ErrorResponse(BaseModel):
    error: str = Field(
        description="Krótki kod błędu API.",
        json_schema_extra={"example": "VALIDATION_ERROR"},
    )
    detail: str = Field(
        description="Czytelny komunikat dla użytkownika, bez stack trace.",
        json_schema_extra={"example": "Nie udało się zwalidować danych wejściowych."},
    )
    section: str | None = Field(
        default=None,
        description="Sekcja analizy, której dotyczy błąd.",
        json_schema_extra={"example": "parcel"},
    )
    request_id: str | None = Field(
        default_factory=get_request_id,
        description=(
            "Identyfikator żądania (nagłówek X-Request-ID). Wpis w logu serwera ma ten sam "
            "identyfikator, więc podanie go operatorowi wystarcza do znalezienia przyczyny błędu."
        ),
        json_schema_extra={"example": "5d0c2f3e-6f0e-4b61-9d57-0c5c1f4a1b3e"},
    )
