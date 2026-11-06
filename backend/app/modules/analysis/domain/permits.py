"""Domena kontekstu pozwoleń na budowę (BK-804): rekord, statusy dokumentu i reguły dopasowania do działki.

Moduł jest niezależny od HTTP i GIS. Kanałem danych są **pliki zbiorcze CSV GUNB** (nie ma API; ocena 2026-11-05 w
``docs/data_sources/building_permits.md``), importowane do PostgreSQL (migracja 045) i czytane tu po identyfikatorze działki.

Zasady: wniosek, decyzja (pozwolenie), uchylenie i zmiana są odrębnymi rodzajami/statusami i nigdy się nie mieszają;
plik decyzji nie podaje rodzaju rozstrzygnięcia ani uchylenia, więc jego rekordy mają status ``registered`` (nie „pozwolenie”);
powiązanie po identyfikatorze działki jest jedyną pewną zgodnością, a adres i geometria dają wyłącznie kandydata o niskiej
pewności; dwa podobne adresy (np. ``12`` i ``12A``) nie tworzą dopasowania. Niedostępność źródła nie oznacza braku pozwoleń.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal

from app.shared.provenance import is_verified_https_url

PERMITS_SOURCE_ID: Final[str] = "gunb_rwdz"
# Klucze partycji importu (``permit_partitions``): decyzje per województwo i dwa pliki zgłoszeń z całego kraju.
NOTIFICATION_PARTITIONS: Final[tuple[str, ...]] = ("zgl-2016-2021", "zgl-2022-up")
PARTITION_LABELS: Final[dict[str, str]] = {
    "zgl-2016-2021": "zgłoszenia z całego kraju 2016–2021",
    "zgl-2022-up": "zgłoszenia z całego kraju od 2022",
}
OFFICIAL_SEARCH_URL: Final[str] = "https://wyszukiwarka.gunb.gov.pl/"

DocumentKind = Literal["application", "decision", "notification"]
PermitStatus = Literal[
    "pending", "granted", "refused", "discontinued", "withdrawn", "revoked", "amended", "no_objection", "objection", "registered"
]
MatchMethod = Literal["parcel_id", "address_candidate", "geometry_candidate"]
Confidence = Literal["high", "low"]

DOCUMENT_KIND_LABELS: Final[dict[str, str]] = {
    "application": "wniosek o pozwolenie na budowę",
    "decision": "decyzja o pozwoleniu na budowę",
    "notification": "zgłoszenie zamierzenia budowlanego",
}
STATUS_LABELS: Final[dict[str, str]] = {
    "pending": "w trakcie rozpatrywania",
    "granted": "decyzja pozytywna (pozwolenie)",
    "refused": "decyzja odmowna",
    "discontinued": "decyzja umarzająca",
    "withdrawn": "wycofany przez inwestora",
    "revoked": "uchylone (wyeliminowane z obiegu prawnego)",
    "amended": "zmienione",
    "no_objection": "brak sprzeciwu",
    "objection": "decyzja o sprzeciwie",
    "registered": "decyzja zarejestrowana w pliku GUNB (plik nie rozróżnia pozwolenia, odmowy ani uchylenia)",
}
# Dozwolone pary (rodzaj dokumentu, status): wniosek nie może mieć statusu „pozwolenie”, a decyzja — „w trakcie”.
_ALLOWED_STATUSES: Final[dict[str, frozenset[str]]] = {
    "application": frozenset({"pending", "withdrawn"}),
    "decision": frozenset({"granted", "refused", "discontinued", "revoked", "amended", "registered"}),
    "notification": frozenset({"pending", "no_objection", "objection", "withdrawn"}),
}

REASON_CONTRACT_NOT_CONFIRMED: Final[str] = "PERMITS_CONTRACT_NOT_CONFIRMED"
REASON_PARTITION_NOT_IMPORTED: Final[str] = "PERMITS_PARTITION_NOT_IMPORTED"
REASON_STORE_UNAVAILABLE: Final[str] = "PERMITS_STORE_UNAVAILABLE"
REASON_NO_DOCUMENTS: Final[str] = "PERMITS_NO_DOCUMENTS_FOR_PARCEL"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
REASON_NOT_APPLICABLE: Final[str] = "PERMITS_NOT_APPLICABLE_NO_PARCEL"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"

PERMITS_INTERPRETATION_NOTE: Final[str] = (
    "Informacja o dokumentach z Rejestru Wniosków, Decyzji i Zgłoszeń (GUNB) nie jest informacją o prawie do zabudowy "
    "działki. Powiązanie po adresie lub geometrii jest tylko kandydatem. Niedostępność źródła ani brak powiązania nie "
    "oznacza braku pozwoleń: rejestr nie obejmuje terenów zamkniętych i nie zawiera dokumentów sprzed 2016 r."
)
PERMITS_LIMITATIONS: Final[tuple[str, ...]] = (
    "Źródło: pliki zbiorcze CSV GUNB (nie API), aktualizowane przez GUNB codziennie w nocy; stan w wyniku to czas wygenerowania pliku.",
    "Plik decyzji nie rozróżnia pozwolenia, odmowy i uchylenia — uchylone decyzje są przekreślone tylko w wyszukiwarce GUNB; plik "
    "zgłoszeń zawiera wyłącznie „brak sprzeciwu”.",
    "Wnioski w toku nie występują w plikach (każdy wiersz decyzji ma datę wydania).",
    "Rejestr obejmuje wyłącznie rozstrzygnięcia I instancji, od 01.01.2016, bez terenów zamkniętych; powiązanie tylko po numerze "
    "działki w bieżącej numeracji (stara numeracja z wniosku nie jest używana).",
    "Licencja ponownego wykorzystania nie jest nazwana przez GUNB — wynik zawiera wyłącznie fakty pochodne (data, organ, kategoria).",
    "Dane osobowe (inwestor, projektant) i tekst wolny nie są czytane ani zapisywane.",
)


class PermitValidationError(ValueError):
    """Rekord pozwolenia narusza kontrakt (np. wniosek o statusie „pozwolenie”)."""


@dataclass(frozen=True)
class PermitRecord:
    """Rekord dokumentu z rejestru; pola osobowe nie istnieją w kontrakcie."""

    permit_id: str
    authority: str
    document_kind: str
    status: str
    document_date: date | None
    parcel_identifier: str | None
    location: str | None
    official_url: str | None
    filed_date: date | None = None
    decision_number: str | None = None
    category: str | None = None
    project_type: str | None = None
    scope: str | None = None
    volume_m3: float | None = None

    def __post_init__(self) -> None:
        if not self.permit_id.strip():
            raise PermitValidationError("Rekord wymaga identyfikatora dokumentu.")
        allowed = _ALLOWED_STATUSES.get(self.document_kind)
        if allowed is None or self.status not in allowed:
            raise PermitValidationError(
                f"Status {self.status!r} nie pasuje do rodzaju dokumentu {self.document_kind!r} — wniosek, decyzja i zgłoszenie "
                "pozostają odrębne."
            )
        if self.official_url is not None and not is_verified_https_url(self.official_url):
            raise PermitValidationError("Link urzędowy musi być bezwzględnym adresem https bez danych logowania.")


@dataclass(frozen=True)
class PermitMatch:
    record: PermitRecord
    method: str
    confidence: str
    note: str


_SPACE = re.compile(r"\s+")
_PREFIX = re.compile(r"^(ul\.?|ulica|al\.?|aleja|pl\.?|plac|os\.?|osiedle)\s+")
_PARCEL_ID = re.compile(r"^\d{6}_\d\.\d{4}\.[0-9A-Za-z/_-]+$")


def normalize_address(value: str | None) -> str | None:
    """Znormalizowany adres: bez diakrytyków i wielkości liter, bez przedrostka ulicy; numer z literą pozostaje CAŁY."""
    if value is None:
        return None
    text = unicodedata.normalize("NFKD", value.replace("ł", "l").replace("Ł", "L").casefold())  # ł nie rozkłada się w NFKD
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _SPACE.sub(" ", re.sub(r"[,;]", " ", text)).strip()
    text = _PREFIX.sub("", text)
    return text or None


def is_valid_parcel_identifier(value: str | None) -> bool:
    return bool(value and _PARCEL_ID.fullmatch(value))


def decision_partition_for_parcel(parcel_identifier: str) -> str | None:
    """Klucz partycji decyzji dla działki: dwie pierwsze cyfry jednostki ewidencyjnej to kod województwa."""
    return f"woj-{parcel_identifier[:2]}" if _PARCEL_ID.fullmatch(parcel_identifier) else None


def match_permits(
    records: list[PermitRecord],
    *,
    parcel_identifier: str | None,
    address: str | None = None,
    geometry_hits: frozenset[str] = frozenset(),
) -> list[PermitMatch]:
    """Dopasowuje rekordy do działki; pewna zgodność tylko po identyfikatorze, reszta to kandydaci o niskiej pewności.

    ``geometry_hits`` to identyfikatory dokumentów, których lokalizacja przecina działkę (wyliczone przez adapter).
    """
    wanted = normalize_address(address)
    matches: list[PermitMatch] = []
    for record in records:
        if parcel_identifier and record.parcel_identifier == parcel_identifier:
            matches.append(PermitMatch(record, "parcel_id", "high", "zgodny identyfikator działki"))
        elif wanted and normalize_address(record.location) == wanted:
            matches.append(PermitMatch(record, "address_candidate", "low", "zgodny adres — kandydat, nie pewna zgodność"))
        elif record.permit_id in geometry_hits:
            matches.append(PermitMatch(record, "geometry_candidate", "low", "lokalizacja przecina działkę — kandydat"))
    order = {"parcel_id": 0, "address_candidate": 1, "geometry_candidate": 2}
    return sorted(matches, key=lambda item: (order[item.method], item.record.document_date or date.min, item.record.permit_id))
