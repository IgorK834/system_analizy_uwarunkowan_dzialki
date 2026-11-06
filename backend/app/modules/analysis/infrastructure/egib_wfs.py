"""Adapter powiatowych usług WFS z EGiB (AU-212): tylko atrybuty z listy dozwolonej, odczyt jednej działki po ``ID_DZIALKI``.

Adres, nazwa typu, układ i jednostka powierzchni pochodzą wyłącznie z potwierdzonych zasobów katalogu źródeł
(``resources`` o roli ``parcels_<kod powiatu>``). Klient OGC pilnuje allowlisty hostów, limitów bajtów, czasu i
przekierowań. Zapytanie wymienia atrybuty w ``PROPERTYNAME`` i nie zawiera grupy rejestrowej ani danych osobowych;
gdyby usługa je zwróciła mimo to, parser je odrzuca (zapamiętuje tylko ich nazwy).
"""

from __future__ import annotations

import re
from xml.sax.saxutils import escape

from app.core.data_sources import DataSourceEntry, SourceResource
from app.core.ru_contracts import RuContractError, parse_xml_root
from app.modules.analysis.application.egib import EgibServiceError
from app.modules.analysis.domain.egib import (
    ALLOWED_ATTRIBUTES,
    ATTR_AREA,
    ATTR_LAND_USE,
    ATTR_PARCEL_ID,
    ATTR_UPDATED,
    REASON_CONTRACT_MISMATCH,
    REASON_SERVICE_ERROR,
    REASON_TIMEOUT,
    EgibRecord,
    clean_text,
    keep_allowed_attributes,
)
from app.modules.imports.composition import (
    OgcClient,
    OgcContractError,
    OgcError,
    OgcTransportError,
)

RESOURCE_ROLE_PREFIX = "parcels_"
_IDENTIFIER = re.compile(r"^[0-9A-Za-z_./]+$")
_TIMEOUT_MARKERS = ("timeout", "timed out", "limit czasu")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


class PowiatWfsEgibService:
    """Implementacja ``EgibServicePort`` dla zasobów katalogu ``egib_powiat_wfs``."""

    def __init__(self, entry: DataSourceEntry, client: OgcClient) -> None:
        self._client = client
        self._resources: dict[str, SourceResource] = {
            item.role.removeprefix(RESOURCE_ROLE_PREFIX): item
            for item in entry.resources
            if item.role.startswith(RESOURCE_ROLE_PREFIX)
        }

    @staticmethod
    def urls(entry: DataSourceEntry) -> list[str]:
        return [item.url for item in entry.resources if item.role.startswith(RESOURCE_ROLE_PREFIX)]

    def covers(self, powiat_code: str) -> bool:
        return powiat_code in self._resources

    def area_unit(self, powiat_code: str) -> str | None:
        resource = self._resources.get(powiat_code)
        return resource.field_units.get(ATTR_AREA) if resource else None

    def source_url(self, powiat_code: str) -> str | None:
        resource = self._resources.get(powiat_code)
        return resource.url if resource else None

    def fetch(self, powiat_code: str, parcel_identifier: str) -> EgibRecord | None:
        resource = self._resources[powiat_code]
        if not _IDENTIFIER.fullmatch(parcel_identifier):
            raise EgibServiceError(REASON_CONTRACT_MISMATCH, "Identyfikator działki ma niedozwolone znaki.")
        type_name = resource.type_name or (resource.type_names[0] if resource.type_names else "")
        try:
            result = self._client.fetch_wfs(
                resource.url,
                type_name=type_name,
                srs_name=resource.source_crs,
                extra_params={
                    "PROPERTYNAME": ",".join(ALLOWED_ATTRIBUTES),
                    "FILTER": self._filter(parcel_identifier),
                    # Klient OGC stronicuje (``startIndex``), a GeoServer Warszawy odpowiada 400 na ``startIndex`` bez
                    # ``sortBy`` (zmierzone 2026-10-28); MapServer Legnicy przyjmuje oba warianty.
                    "sortBy": ATTR_PARCEL_ID,
                },
            )
        except OgcContractError as exc:
            raise EgibServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
        except OgcTransportError as exc:
            lowered = str(exc).casefold()
            reason = REASON_TIMEOUT if any(marker in lowered for marker in _TIMEOUT_MARKERS) else REASON_SERVICE_ERROR
            raise EgibServiceError(reason, str(exc)) from exc
        except OgcError as exc:
            raise EgibServiceError(REASON_SERVICE_ERROR, str(exc)) from exc
        records = [self._parse(feature) for feature in result.features]
        matching = [record for record in records if record.parcel_identifier == parcel_identifier]
        if len(matching) > 1:
            raise EgibServiceError(REASON_CONTRACT_MISMATCH, "Usługa zwróciła wiele rekordów dla jednego identyfikatora.")
        return matching[0] if matching else None

    @staticmethod
    def _filter(parcel_identifier: str) -> str:
        """Filtr FES bez deklaracji przestrzeni nazw: serwer Legnicy (nginx) odrzuca 403 parametr z adresem ``http://``.

        Zmierzone 2026-10-28: wariant bez przestrzeni nazw działa w GeoServerze (Warszawa) i MapServerze (Legnica).
        """
        return (
            "<Filter><PropertyIsEqualTo>"
            f"<ValueReference>{ATTR_PARCEL_ID}</ValueReference>"
            f"<Literal>{escape(parcel_identifier)}</Literal>"
            "</PropertyIsEqualTo></Filter>"
        )

    @staticmethod
    def _parse(feature: bytes) -> EgibRecord:
        try:
            root = parse_xml_root(feature)
        except RuContractError as exc:
            raise EgibServiceError(REASON_CONTRACT_MISMATCH, str(exc)) from exc
        attributes = {_local(child.tag): clean_text(child.text) for child in root if _local(child.tag).isupper()}
        kept, ignored = keep_allowed_attributes(attributes)
        identifier = kept.get(ATTR_PARCEL_ID)
        if not identifier:
            # Brak identyfikatora = zmiana schematu usługi; nie zgadujemy, do której działki należy rekord.
            raise EgibServiceError(REASON_CONTRACT_MISMATCH, f"Rekord bez atrybutu {ATTR_PARCEL_ID}.")
        return EgibRecord(
            parcel_identifier=identifier,
            area_raw=kept.get(ATTR_AREA),
            land_use_raw=kept.get(ATTR_LAND_USE),
            updated_raw=kept.get(ATTR_UPDATED),
            ignored_attributes=ignored,
        )
