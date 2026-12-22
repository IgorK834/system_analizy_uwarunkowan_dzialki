"""Adapter Mapy glebowo-rolniczej GUGiK (WMS Geoportalu, GetFeatureInfo) dla portu gleb (#321, AU-215, ADR-074).

Kontrakt potwierdzony realnymi zapytaniami 2026-12-22 (``tests/fixtures/source_contracts/soil_agri_wms/``):

1. Usługa ``…/MapaGlebowoRolnicza/MapServer/WMSServer`` jest anonimowa wyłącznie jako WMS 1.3.0; ArcGIS REST i WFS odpowiadają HTTP 401,
   więc geometrii konturów nie da się pobrać — adapter pyta tylko o atrybuty konturu pod punktem (GetFeatureInfo, ``text/xml``).
2. ``BBOX`` w WMS 1.3.0 i EPSG:2180 ma kolejność (northing, easting) — jak w usługach NID; okno 20 × 20 m, piksel 1 m.
3. Jedno żądanie pyta o warstwy ``0`` (kontury glebowe) i ``1`` (zasięg opracowania). Odpowiedź ``<FIELDS …/>`` niesie atrybuty; kontur
   rozpoznajemy po polu ``KOMPLEKS``, zasięg po obecności jakiegokolwiek ``<FIELDS>``. Pusta ``FeatureInfoResponse`` oznacza punkt
   poza zasięgiem opracowania (np. morze, kraje ościenne), a nie „brak gleb”.
4. ``ESRI_OID`` NIE jest stabilny (serwer generuje go przy każdym zapytaniu), więc identyfikatorem konturu jest ``LOKALNYID``.
5. Wartości puste to tekst ``Null``; daty mają postać ``dd.mm.rrrr`` (``AKTUALNOSC``) albo ``dd.mm.rrrr gg:mm:ss``.
Wyjątek usługi (``ServiceExceptionReport``) bywa zwracany z HTTP 200 i jest zmianą kontraktu, nie pustym wynikiem.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from typing import Final
from xml.etree import ElementTree

from app.core.data_sources import DataSourceEntry
from app.modules.analysis.application.soils import SoilsServiceError
from app.modules.analysis.domain.soils import (
    LAYER_CONTOURS,
    LAYER_COVERAGE,
    REASON_CONTRACT_MISMATCH,
    REASON_SERVICE_ERROR,
    REASON_SERVICE_TIMEOUT,
    ProbeObservation,
    SoilContour,
    SoilsFetch,
    SoilsProvenance,
)
from app.modules.imports.composition import OgcClient, OgcContractError, OgcError, OgcTransportError
from app.shared.safe_xml import fromstring_safe

ROLE_SOILS: Final[str] = "soils_wms"
PROBE_HALF_WINDOW_M: Final[float] = 10.0
PROBE_PIXELS: Final[int] = 21
MAX_CONSECUTIVE_FAILURES: Final[int] = 2
_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")
_REQUIRED_CONTOUR_FIELDS: Final[frozenset[str]] = frozenset({"LOKALNYID", "KOMPLEKS", "TYPPODTYP"})


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _value(attrs: dict[str, str], key: str) -> str | None:
    raw = attrs.get(key)
    if raw is None:
        return None
    text = " ".join(raw.replace("\xa0", " ").split())
    return None if not text or text.casefold() == "null" else text


def _group(attrs: dict[str, str], prefix: str) -> tuple[str, ...]:
    values = [_value(attrs, f"{prefix}{index}") for index in range(1, 6)]
    return tuple(item for item in values if item)


def _date(text: str | None) -> date | None:
    if not text:
        return None
    for pattern in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def parse_probe(body: bytes) -> tuple[tuple[SoilContour, ...], bool]:
    """Kontury i znacznik zasięgu z odpowiedzi GetFeatureInfo; niepoprawna odpowiedź to ``SoilsServiceError`` (zmiana kontraktu)."""
    try:
        root = fromstring_safe(body.decode("utf-8", errors="strict"))
    except (ElementTree.ParseError, UnicodeDecodeError, ValueError) as exc:
        raise SoilsServiceError(REASON_CONTRACT_MISMATCH, "Odpowiedź WMS gleb nie jest poprawnym XML.") from exc
    name = _local(root.tag)
    if name != "FeatureInfoResponse":
        raise SoilsServiceError(REASON_CONTRACT_MISMATCH, f"Nieoczekiwany element główny odpowiedzi WMS gleb: {name}.")
    contours: list[SoilContour] = []
    any_fields = False
    for fields in root:
        if _local(fields.tag) != "FIELDS":
            continue
        any_fields = True
        attrs = dict(fields.attrib)
        if "KOMPLEKS" not in attrs and "TYPPODTYP" not in attrs:
            continue  # warstwa zasięgu (SYS_ID, Shape)
        if not _REQUIRED_CONTOUR_FIELDS <= attrs.keys():
            raise SoilsServiceError(REASON_CONTRACT_MISMATCH, "Kontur glebowy bez wymaganych atrybutów (LOKALNYID, KOMPLEKS, TYPPODTYP).")
        flooded = _value(attrs, "TERENZALEWOWY")
        contours.append(
            SoilContour(
                contour_id=_value(attrs, "LOKALNYID") or _value(attrs, "SYS_ID") or "",
                local_id=_value(attrs, "LOKALNYID"),
                complex_code=_value(attrs, "KOMPLEKS"),
                type_subtype=_value(attrs, "TYPPODTYP"),
                substrate=_group(attrs, "PODLOZE"),
                skeleton=_group(attrs, "SZKIELETOWOSC"),
                organic_soil=_group(attrs, "RODZAJGLEBYORGANICZNEJ"),
                source_study=_value(attrs, "ZRODLO"),
                currency_date=_value(attrs, "AKTUALNOSC"),
                version_date=_date(_value(attrs, "WERSJAOBIEKTU")),
                flooded_area={"true": True, "false": False}.get((flooded or "").casefold()),
                remarks=_value(attrs, "UWAGI"),
            )
        )
    return tuple(contours), any_fields


class SoilsWmsSource:
    """Implementacja ``SoilsPort`` dla zasobu ``soils_wms`` katalogu źródeł."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient) -> None:
        by_role = {item.role: item.url.rstrip("/") for item in entry.resources}
        if ROLE_SOILS not in by_role:
            raise ValueError(f"Katalog źródeł musi mieć zasób {ROLE_SOILS}.")
        self._client = client
        self.source_url: str = by_role[ROLE_SOILS]

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role == ROLE_SOILS]

    def _params(self, easting: float, northing: float) -> dict[str, str]:
        half = PROBE_HALF_WINDOW_M
        layers = f"{LAYER_CONTOURS},{LAYER_COVERAGE}"
        return {
            "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetFeatureInfo", "LAYERS": layers, "QUERY_LAYERS": layers,
            "STYLES": "", "CRS": "EPSG:2180",
            "BBOX": f"{northing - half:.2f},{easting - half:.2f},{northing + half:.2f},{easting + half:.2f}",
            "WIDTH": str(PROBE_PIXELS), "HEIGHT": str(PROBE_PIXELS), "I": str(PROBE_PIXELS // 2), "J": str(PROBE_PIXELS // 2),
            "INFO_FORMAT": "text/xml", "FEATURE_COUNT": "10",
        }

    def _request(self, easting: float, northing: float) -> bytes:
        try:
            result = self._client.fetch_resource(self.source_url, params=self._params(easting, northing), operation="WMS:GetFeatureInfo:soils")
        except OgcContractError as exc:
            raise SoilsServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
        except OgcTransportError as exc:
            lowered = str(exc).casefold()
            raise SoilsServiceError(
                REASON_SERVICE_TIMEOUT if any(marker in lowered for marker in _TIMEOUT_MARKERS) else REASON_SERVICE_ERROR, str(exc)
            ) from exc
        except OgcError as exc:
            raise SoilsServiceError(REASON_SERVICE_ERROR, str(exc)) from exc
        return result.content

    def probe(self, points: list[tuple[float, float]]) -> SoilsFetch:
        observations: list[ProbeObservation] = []
        digests: list[str] = []
        failed = 0
        first_error: str | None = None
        consecutive = 0
        requests = 0
        for index, (easting, northing) in enumerate(points):
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                failed += 1  # usługa nie odpowiada — pozostałych punktów nie męczymy, ale nie udajemy ich sprawdzenia
                continue
            requests += 1
            try:
                body = self._request(easting, northing)
                contours, in_coverage = parse_probe(body)
            except SoilsServiceError as exc:
                failed += 1
                consecutive += 1
                first_error = first_error or exc.reason_code
                continue
            consecutive = 0
            digests.append(hashlib.sha256(body).hexdigest())
            if contours:
                for contour in contours:
                    observations.append(ProbeObservation(index, contour, True))
            else:
                observations.append(ProbeObservation(index, None, in_coverage))
        provenance = SoilsProvenance(
            url=self.source_url, fetched_at=datetime.now(timezone.utc),
            sha256=hashlib.sha256("|".join(sorted(digests)).encode()).hexdigest() if digests else None, request_count=requests,
        )
        return SoilsFetch(tuple(observations), failed, first_error, provenance)
