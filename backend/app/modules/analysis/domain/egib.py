"""Domena nieosobowych danych ewidencyjnych (EGiB) działki: użytek, klasa gleby, powierzchnia urzędowa (AU-212).

Moduł jest niezależny od HTTP, Pydantic i GIS. Najważniejsza reguła: system czyta z usług powiatowych WYŁĄCZNIE atrybuty
z listy dozwolonej. Grupa rejestrowa (kategoria podmiotu władającego), właściciele, użytkownicy wieczyści, numery ksiąg
wieczystych i inne dane osobowe nie są ani żądane, ani zapisywane, ani wyświetlane — także gdy usługa zwróci je
mimo ograniczenia ``propertyName``.

Formaty wartości nie są zgadywane: pole powierzchni jest liczbą dopiero po jawnym ustaleniu jednostki w katalogu źródeł
(``field_units``), a klasoużytki są rozbijane na strukturę tylko wtedy, gdy każdy człon pasuje do słownika z
rozporządzenia o EGiB; reszta zostaje w oryginale i wymaga weryfikacji.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

EGIB_SOURCE_ID: Final[str] = "egib_powiat_wfs"

# Atrybuty warstwy ``dzialki`` usług powiatowych, które wolno odczytać (nazwy jak w schemacie usług powiatowych).
ATTR_PARCEL_ID: Final[str] = "ID_DZIALKI"
ATTR_AREA: Final[str] = "POLE_EWIDENCYJNE"
ATTR_LAND_USE: Final[str] = "KLASOUZYTKI_EGIB"
ATTR_UPDATED: Final[str] = "DATA"
ALLOWED_ATTRIBUTES: Final[tuple[str, ...]] = (
    ATTR_PARCEL_ID,
    "NUMER_DZIALKI",
    "NUMER_OBREBU",
    "NAZWA_OBREBU",
    "NAZWA_GMINY",
    ATTR_AREA,
    ATTR_LAND_USE,
    ATTR_UPDATED,
)
# Atrybuty niosące wartość informacyjną; sam identyfikator nie jest danymi ewidencyjnymi do pokazania.
INFORMATIVE_ATTRIBUTES: Final[tuple[str, ...]] = (ATTR_AREA, ATTR_LAND_USE)
# Znane atrybuty z danymi osobowymi albo rejestrowymi podmiotu — nigdy nie żądane (lista obronna, nie wyczerpująca).
PERSONAL_DATA_ATTRIBUTES: Final[tuple[str, ...]] = (
    "GRUPA_REJESTROWA",
    "WLASCICIEL",
    "WLASCICIELE",
    "WLADAJACY",
    "UZYTKOWNIK_WIECZYSTY",
    "NUMER_KW",
    "KSIEGA_WIECZYSTA",
    "PESEL",
    "REGON",
    "NAZWISKO",
    "IMIE",
    "ADRES_ZAMIESZKANIA",
    "UDZIAL",
)
# Wzorzec nazw pól odrzucany w kontrakcie wyniku (test własności po schemacie, AU-212).
PERSONAL_FIELD_PATTERN: Final[str] = (
    r"(wlasc|właśc|owner|wladaj|władaj|uzytkownik_wiecz|użytkownik|grupa_rej|pesel|regon|nazwisk|imie|imię|"
    r"zamieszk|ksiega|księga|numer_kw|\bkw\b|udzial_w)"
)

# Kody użytków gruntowych (OFU/OZU) z rozporządzenia w sprawie EGiB; dłuższe poprzedzają krótsze przy dopasowaniu.
LAND_USE_CODES: Final[tuple[str, ...]] = (
    "Wsr", "Lzr", "Ps", "Br", "Ls", "Lz", "Ba", "Bi", "Bp", "Bz", "Tk", "Ti", "Tp", "Ns", "Wm", "Wp", "Wr", "Ws", "Tr",
    "dr", "R", "S", "Ł", "W", "B", "K", "N",
)
# Klasy bonitacyjne gleb (OZK); dłuższe poprzedzają krótsze.
SOIL_CLASSES: Final[tuple[str, ...]] = ("VIz", "IIIa", "IIIb", "IVa", "IVb", "III", "VI", "IV", "II", "I", "V")
_TOKEN_SPLIT = re.compile(r"[;|]")
_NUMBER = re.compile(r"^\d+(?:[.,]\d+)?$")

AreaUnit = Literal["m2", "ha"]
_AREA_UNITS: Final[dict[str, float]] = {"m2": 1.0, "ha": 10_000.0}

REASON_CONTRACT_REQUIRED: Final[str] = "EGIB_CONTRACT_REQUIRED"
REASON_ATTRIBUTES_EMPTY: Final[str] = "EGIB_ATTRIBUTES_EMPTY"
REASON_PARCEL_NOT_IN_SERVICE: Final[str] = "EGIB_PARCEL_NOT_IN_SERVICE"
REASON_NOT_A_PARCEL: Final[str] = "EGIB_POLYGON_NOT_A_PARCEL"
REASON_DISABLED: Final[str] = "FEATURE_DISABLED"
REASON_TIMEOUT: Final[str] = "EGIB_SERVICE_TIMEOUT"
REASON_SERVICE_ERROR: Final[str] = "EGIB_SERVICE_ERROR"
REASON_CONTRACT_MISMATCH: Final[str] = "EGIB_CONTRACT_MISMATCH"
REASON_UNEXPECTED_ERROR: Final[str] = "UNEXPECTED_ERROR"
REASON_NOT_RECORDED: Final[str] = "SECTION_NOT_RECORDED"
REASON_AREA_UNIT_UNKNOWN: Final[str] = "EGIB_AREA_UNIT_UNKNOWN"
REASON_CLASSIFICATION_UNPARSED: Final[str] = "EGIB_CLASSIFICATION_UNPARSED"

EGIB_INTERPRETATION_NOTE: Final[str] = (
    "Dane ewidencyjne (nieosobowe) z powiatowej usługi WFS: powierzchnia urzędowa, użytki i klasy gleby opisują stan "
    "ewidencji w dniu odczytu i nie są wypisem z rejestru gruntów. Brak danych albo niedostępność usługi nie oznacza "
    "braku użytku, klasy ani ograniczeń."
)
EGIB_PERSONAL_DATA_POLICY: Final[str] = (
    "System odczytuje wyłącznie atrybuty nieosobowe z listy dozwolonej. Grupa rejestrowa, właściciele, władający, "
    "użytkownicy wieczyści i numery ksiąg wieczystych nie są pobierane, zapisywane ani udostępniane."
)


@dataclass(frozen=True)
class EgibRecord:
    """Odczytane z usługi atrybuty działki — tylko z listy dozwolonej, w oryginalnym zapisie tekstowym."""

    parcel_identifier: str
    area_raw: str | None
    land_use_raw: str | None
    updated_raw: str | None
    ignored_attributes: tuple[str, ...] = ()

    @property
    def has_information(self) -> bool:
        return bool(self.area_raw or self.land_use_raw)


@dataclass(frozen=True)
class LandUseToken:
    raw: str
    use_code: str | None
    soil_class: str | None

    @property
    def recognized(self) -> bool:
        return self.use_code is not None


def keep_allowed_attributes(attributes: dict[str, str | None]) -> tuple[dict[str, str | None], tuple[str, ...]]:
    """Zostawia atrybuty z listy dozwolonej; zwraca też NAZWY odrzuconych (wartości nigdy nie są zachowywane)."""
    kept = {name: value for name, value in attributes.items() if name in ALLOWED_ATTRIBUTES}
    ignored = tuple(sorted(name for name in attributes if name not in ALLOWED_ATTRIBUTES))
    return kept, ignored


def clean_text(value: str | None) -> str | None:
    """Tekst z usługi bez białych znaków na brzegach; pusty zapis to brak wartości, nie ``0``."""
    if value is None:
        return None
    collapsed = " ".join(value.split())
    return collapsed or None


def parse_official_area_sqm(raw: str | None, unit: str | None) -> float | None:
    """Pole powierzchni w m² albo ``None``, gdy wartość nie jest liczbą dziesiętną albo jednostka nie jest ustalona."""
    text = clean_text(raw)
    factor = _AREA_UNITS.get(unit or "")
    if text is None or factor is None or not _NUMBER.fullmatch(text):
        return None
    return float(text.replace(",", ".")) * factor


def parse_land_use(raw: str | None) -> list[LandUseToken]:
    """Człony klasoużytków (rozdzielone ``;`` albo ``|``) z kodem użytku i klasą gleby, o ile pasują do słownika.

    Człon nierozpoznany zachowuje oryginał i ma ``use_code=None`` — nie jest dopasowywany „na oko”.
    """
    text = clean_text(raw)
    if text is None:
        return []
    tokens: list[LandUseToken] = []
    for part in _TOKEN_SPLIT.split(text):
        token = clean_text(part)
        if token is None:
            continue
        tokens.append(_classify(token))
    return tokens


def _classify(token: str) -> LandUseToken:
    """Człon ma postać ``<kod użytku>[<klasa>]`` albo ``<kod użytku> <klasa>``, ewentualnie z liczbą (pole) na końcu."""
    words = token.split()
    head = re.split(r"[-–:]", words[0], maxsplit=1)[0]
    for code in LAND_USE_CODES:
        if not head.startswith(code):
            continue
        rest = head[len(code):]
        if rest in SOIL_CLASSES:
            return LandUseToken(token, code, rest)
        if rest == "":
            following = re.split(r"[-–:]", words[1], maxsplit=1)[0] if len(words) > 1 else ""
            return LandUseToken(token, code, following if following in SOIL_CLASSES else None)
    return LandUseToken(token, None, None)
