"""Adapter RCN (Rejestr Cen Nieruchomości) przez usługę WFS GUGiK dla kontekstu rynku (BK-802).

Kontrakt: rozporządzenie Ministra Finansów i Gospodarki z 6 sierpnia 2026 r. (Dz. U. 2026 poz. 1094, załącznik nr 2) oraz
rzeczywiste zapytania z 2026-11-04 (``docs/data_sources/rcn_contracts.md``). Adres, układ i jednostki pochodzą z zasobu
``rcn_wfs`` katalogu źródeł; adapter nie zna żadnego adresu na stałe.

Rzeczy potwierdzone realnymi odpowiedziami i obsłużone tutaj:

* ``urn:ogc:def:crs:EPSG::2180`` ma kolejność osi (northing, easting) — w ``bbox``, ``gml:Envelope`` i ``gml:posList``;
* filtr FES łączący ``BBOX``, ``DOK_DATA`` i ``NIER_RODZAJ`` działa po stronie serwera (bez niego okolica Krakowa to
  tysiące wierszy), a ``numberMatched`` bywa ``unknown`` — stronicowanie opiera się na ``numberReturned``;
* ``PROPERTYNAME`` jest ignorowane przez serwer (zwraca także twórcę dokumentu, strony i adresy), dlatego minimalizację
  danych zapewnia parser: wartości spoza listy dozwolonej są odrzucane, zachowujemy tylko ich nazwy;
* pokrycie powiatu: ``resultType=hits`` z filtrem ``TERYT`` (warstwa ``ms:powiaty`` zwraca poligon każdego powiatu i nie
  jest wskaźnikiem pokrycia).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from shapely import from_wkt
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from app.core.data_sources import DataSourceEntry, SourceResource
from app.core.ru_contracts import RuContractError, parse_xml_root
from app.modules.analysis.application.market import MarketFetch, MarketServiceError
from app.modules.analysis.infrastructure.gml_geometry import parse_geometry
from app.modules.analysis.domain.market import (
    ALLOWED_ATTRIBUTES,
    LAYER_BY_KIND,
    NIER_BY_KIND,
    REASON_CONTRACT_MISMATCH,
    REASON_RESULT_LIMIT,
    REASON_SERVICE_ERROR,
    REASON_TIMEOUT,
    UNIT_FIELD_BY_KIND,
    MarketQuery,
    RcnRecord,
)
from app.modules.imports.composition import (
    OgcClient,
    OgcContractError,
    OgcError,
    OgcLimitError,
    OgcTransportError,
)

RESOURCE_ROLE = "rcn_wfs"
SRS_NAME = "urn:ogc:def:crs:EPSG::2180"
_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")
_HITS = re.compile(rb'numberMatched="(\d+)"')
_IDENTIFIER = re.compile(r"^[0-9A-Za-z_./-]+$")
_POWIAT = re.compile(r"^\d{4}$")
# Atrybuty znane z kontraktu, które celowo nie są czytane (osobowe lub opisowe) — do licznika odrzuconych nazw.
_KNOWN_DISCARDED = frozenset(
    {
        "TRAN_SPRZEDAJACY", "TRAN_KUPUJACY", "DOK_OZNACZENIE", "DOK_TWORCA", "NIER_OPIS", "DZI_ADRES", "BUD_ADRES",
        "LOK_ADRES", "DZI_INFO", "BUD_INFO", "LOK_INFO", "TRAN_OZNACZENIE_TRANS",
    }
)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def build_filter(nier_kind: str, bounds: tuple[float, float, float, float], radius_m: float, since: date) -> str:
    """Filtr FES: ``BBOX`` (northing easting!) ∧ ``DOK_DATA ≥ since`` ∧ ``NIER_RODZAJ = <rodzaj>``.

    Bez deklaracji przestrzeni nazw ``fes``/``gml`` w osobnych atrybutach serwery za nginx (np. Legnica) odrzucają
    parametr; usługa GUGiK przyjmuje wariant z deklaracjami — sprawdzono 2026-11-04.
    """
    min_e, min_n, max_e, max_n = bounds
    lower = f"{min_n - radius_m:.1f} {min_e - radius_m:.1f}"
    upper = f"{max_n + radius_m:.1f} {max_e + radius_m:.1f}"
    return (
        '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0" xmlns:gml="http://www.opengis.net/gml/3.2"><fes:And>'
        f"<fes:BBOX><fes:ValueReference>GEOMETRIA</fes:ValueReference>"
        f'<gml:Envelope srsName="{SRS_NAME}"><gml:lowerCorner>{lower}</gml:lowerCorner>'
        f"<gml:upperCorner>{upper}</gml:upperCorner></gml:Envelope></fes:BBOX>"
        "<fes:PropertyIsGreaterThanOrEqualTo><fes:ValueReference>DOK_DATA</fes:ValueReference>"
        f"<fes:Literal>{since.isoformat()}</fes:Literal></fes:PropertyIsGreaterThanOrEqualTo>"
        "<fes:PropertyIsEqualTo><fes:ValueReference>NIER_RODZAJ</fes:ValueReference>"
        f"<fes:Literal>{escape(nier_kind)}</fes:Literal></fes:PropertyIsEqualTo>"
        "</fes:And></fes:Filter>"
    )


def _text(element: ElementTree.Element) -> str | None:
    """Tekst atrybutu; daty (``gml:TimeInstant``) mają wartość w zagnieżdżonym ``gml:timePosition``."""
    value = (element.text or "").strip()
    if not value:
        for child in element.iter():
            if _local(child.tag) == "timePosition" and child.text and child.text.strip():
                value = child.text.strip()
                break
    return value or None


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def parse_member(member_xml: bytes, parcel: BaseGeometry) -> RcnRecord | None:
    """Rekord z jednej cechy WFS; ``None`` dla cechy bez identyfikatora transakcji (nie zgadujemy)."""
    try:
        root = parse_xml_root(member_xml)
    except RuContractError as exc:
        raise MarketServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
    kept: dict[str, str | None] = {}
    ignored: set[str] = set()
    for child in root:
        name = _local(child.tag)
        if name in ALLOWED_ATTRIBUTES:
            kept[name] = _text(child)
        elif name in _KNOWN_DISCARDED:
            ignored.add(name)
    transaction_id = kept.get("TRAN_LOKALNY_ID_IIP")
    if not transaction_id:
        return None
    try:
        geometry = parse_geometry(root)
    except (ValueError, TypeError) as exc:
        raise MarketServiceError(REASON_CONTRACT_MISMATCH, f"Niepoprawna geometria GML: {exc}") from exc
    distance = float(parcel.distance(geometry)) if geometry is not None and not geometry.is_empty else None
    area = float(geometry.area) if isinstance(geometry, (Polygon, MultiPolygon)) else None
    return RcnRecord(
        transaction_id=transaction_id,
        version=kept.get("TRAN_WERSJA_ID"),
        transaction_type=kept.get("TRAN_RODZAJ_TRANS"),
        market_type=kept.get("TRAN_RODZAJ_RYNKU"),
        document_date=_parse_date(kept.get("DOK_DATA")),
        nier_kind=kept.get("NIER_RODZAJ"),
        right=kept.get("NIER_PRAWO"),
        share_raw=kept.get("NIER_UDZIAL"),
        land_area_raw=kept.get("NIER_POW_GRUNTU"),
        property_price_raw=kept.get("NIER_CENA_BRUTTO"),
        transaction_price_raw=kept.get("TRAN_CENA_BRUTTO"),
        parcel_identifier=kept.get("DZI_ID_DZIALKI"),
        parcel_area_raw=kept.get("DZI_POW_EWID"),
        unit_area_raw=kept.get("LOK_POW_UZYT"),
        appurtenant_area_raw=kept.get("LOK_POW_PRZYN"),
        layer_price_raw=kept.get("LOK_CENA_BRUTTO") or kept.get("BUD_CENA_BRUTTO"),
        building_area_raw=kept.get("BUD_POW_UZYT"),
        geometry_area_sqm=area,
        distance_m=distance,
        ignored_attributes=tuple(sorted(ignored)),
    )


class RcnWfsMarketSource:
    """Implementacja ``MarketSourcePort`` dla zasobu ``rcn_wfs`` katalogu źródeł."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient) -> None:
        resources = [item for item in entry.resources if item.role == RESOURCE_ROLE]
        if len(resources) != 1:
            raise ValueError("Katalog źródeł musi mieć dokładnie jeden zasób rcn_wfs.")
        resource: SourceResource = resources[0]
        self._client = client
        self._url = resource.url
        self._units = dict(resource.field_units)
        self.source_url: str = resource.url

    def area_unit_for(self, kind: str) -> str | None:
        """Jednostka powierzchni mianownika z katalogu (``field_units``); brak deklaracji = niepotwierdzona."""
        return self._units.get(UNIT_FIELD_BY_KIND[kind])

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role == RESOURCE_ROLE]

    def covers(self, powiat_code: str) -> bool | None:
        """Czy usługa ma jakiekolwiek transakcje powiatu: ``resultType=hits`` z filtrem ``TERYT`` na warstwie działek.

        Warstwa ``ms:powiaty`` NIE jest wskaźnikiem pokrycia (zmierzone 2026-11-04: zwraca poligon każdego z 380 powiatów),
        a kod TERYT powiatu jest atrybutem każdego wiersza. Błąd sprawdzenia to ``None`` — nie „brak pokrycia”.
        """
        if not _POWIAT.fullmatch(powiat_code):
            return None
        filter_xml = (
            '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0"><fes:PropertyIsEqualTo>'
            f"<fes:ValueReference>TERYT</fes:ValueReference><fes:Literal>{powiat_code}</fes:Literal>"
            "</fes:PropertyIsEqualTo></fes:Filter>"
        )
        try:
            result = self._client.fetch_resource(
                self._url,
                params={
                    "service": "WFS",
                    "version": "2.0.0",
                    "request": "GetFeature",
                    "typeNames": "ms:dzialki",
                    "resultType": "hits",
                    "FILTER": filter_xml,
                },
                operation="WFS:GetFeature(hits)",
            )
        except OgcError:
            return None
        match = _HITS.search(result.content)
        return None if match is None else int(match.group(1)) > 0

    def fetch(self, query: MarketQuery, parcel_wkt: str) -> MarketFetch:
        parcel = from_wkt(parcel_wkt)
        if parcel.is_empty:
            raise MarketServiceError(REASON_CONTRACT_MISMATCH, "Pusta geometria działki.")
        layer = LAYER_BY_KIND[query.kind]
        try:
            result = self._client.fetch_wfs(
                self._url,
                type_name=f"ms:{layer}",
                srs_name=SRS_NAME,
                extra_params={
                    "FILTER": build_filter(NIER_BY_KIND[query.kind], parcel.bounds, query.radius_m, query.window_start),
                    "sortBy": "gid",
                },
            )
        except OgcLimitError as exc:
            raise MarketServiceError(REASON_RESULT_LIMIT, str(exc)) from exc
        except OgcContractError as exc:
            raise MarketServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
        except OgcTransportError as exc:
            lowered = str(exc).casefold()
            reason = REASON_TIMEOUT if any(marker in lowered for marker in _TIMEOUT_MARKERS) else REASON_SERVICE_ERROR
            raise MarketServiceError(reason, str(exc)) from exc
        except OgcError as exc:
            raise MarketServiceError(REASON_SERVICE_ERROR, str(exc)) from exc
        records = [record for member in result.features if (record := parse_member(member, parcel)) is not None]
        return MarketFetch(
            records=tuple(records),
            fetched_at=result.source.fetched_at or datetime.now(timezone.utc),
            source_url=self._url,
            artifact_sha256=result.source.content_hash,
            request_count=1,
        )


def is_safe_identifier(value: str) -> bool:
    """Identyfikator działki do porównań/logów: wyłącznie znaki dozwolone w identyfikatorach EGiB."""
    return bool(_IDENTIFIER.fullmatch(value))
