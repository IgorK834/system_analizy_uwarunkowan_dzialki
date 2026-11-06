"""Domena importu pozwoleń na budowę z plików zbiorczych GUNB RWDZ (BK-804): kontrakt CSV, normalizacja i minimalizacja danych.

Czysty Python (bez HTTP, bazy i GIS). Kontrakt zmierzony na rzeczywistych plikach z 2026-11-05
(``docs/data_sources/building_permits.md``):

* separator kolumn to ``;`` (strona GUNB podaje ``#`` — **rozbieżność z opisem**), kodowanie UTF-8 z BOM, cudzysłowy ``"``;
* jeden wiersz = dokument × działka (jeden dokument może obejmować wiele działek, maks. >1 300 w liniowej infrastrukturze),
  więc rekordem systemu jest para (dokument, działka); powtórzone wiersze są scalane;
* plik decyzji (``wynik_<województwo>.zip``) zawiera wyłącznie decyzje z datą wydania — **bez** pola rodzaju rozstrzygnięcia
  i bez informacji o uchyleniu (w wyszukiwarce uchylone są przekreślone, w pliku tego nie ma); plik zgłoszeń ma ``stan``;
* identyfikator działki składa się z kolumn jednostki ewidencyjnej, obrębu i numeru: ``121801_5.0007.1552/32``.

**Minimalizacja danych.** Parser kopiuje do wiersza wynikowego wyłącznie kolumny z listy dozwolonej. Kolumny osobowe
(``nazwa_inwestor``, dane projektanta) i pola tekstu wolnego (``nazwa_zam_budowlanego`` w decyzjach, ``ulica``…) nie są
czytane do wyniku — w pliku Małopolski 46% wierszy ma niepustego inwestora, z czego ok. 13% to prawdopodobnie osoby fizyczne.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Final, Literal

GUNB_SOURCE_ID: Final[str] = "gunb_rwdz"
PARSER_VERSION: Final[str] = "gunb-csv-1"
CSV_DELIMITER: Final[str] = ";"

DocumentKind = Literal["decision", "notification"]

# Województwa: (slug pliku, kod TERYT) — nazwy plików z https://wyszukiwarka.gunb.gov.pl/pobranie.html (2026-11-05).
VOIVODESHIPS: Final[tuple[tuple[str, str], ...]] = (
    ("dolnoslaskie", "02"), ("kujawsko-pomorskie", "04"), ("lubelskie", "06"), ("lubuskie", "08"), ("lodzkie", "10"),
    ("malopolskie", "12"), ("mazowieckie", "14"), ("opolskie", "16"), ("podkarpackie", "18"), ("podlaskie", "20"),
    ("pomorskie", "22"), ("slaskie", "24"), ("swietokrzyskie", "26"), ("warminsko-mazurskie", "28"),
    ("wielkopolskie", "30"), ("zachodniopomorskie", "32"),
)
NOTIFICATION_FILES: Final[tuple[tuple[str, str], ...]] = (
    ("zgl-2016-2021", "wynik_zgloszenia_2016_2021.zip"), ("zgl-2022-up", "wynik_zgloszenia_2022_up.zip"),
)

# Dozwolone kolumny wejściowe (lista dozwolona) — wszystko inne jest odrzucane już przy odczycie nagłówka.
DECISION_REQUIRED: Final[tuple[str, ...]] = (
    "numer_gunb", "nazwa_organu", "data_wydania_decyzji", "kategoria", "jednosta_numer_ew", "obreb_numer", "numer_dzialki",
)
DECISION_OPTIONAL: Final[tuple[str, ...]] = (
    "numer_urzad", "data_wplywu_wniosku", "numer_decyzji_urzedu", "rodzaj_inwestycji", "nazwa_zamierzenia_bud", "kubatura",
)
NOTIFICATION_REQUIRED: Final[tuple[str, ...]] = (
    "numer_ewidencyjny_system", "nazwa_organu", "data_wplywu_wniosku_do_urzedu", "kategoria", "stan", "jednostki_numer",
    "obreb_numer", "numer_dzialki",
)
NOTIFICATION_OPTIONAL: Final[tuple[str, ...]] = ("numer_ewidencyjny_urzad", "rodzaj_zam_budowlanego", "kubatura")

# Kolumny osobowe i tekst wolny, które znamy z kontraktu i które NIGDY nie trafiają do wyniku (test własności po tej liście).
PERSONAL_COLUMNS: Final[tuple[str, ...]] = (
    "nazwa_inwestor", "projektant_nazwisko", "projektant_imie", "projektant_numer_uprawnien", "nazwisko_projektanta",
    "imie_projektanta", "projektant_pozostali",
)
FREE_TEXT_COLUMNS: Final[tuple[str, ...]] = (
    "nazwa_zam_budowlanego", "adres_organu", "cecha", "ulica", "ulica_dalej", "nr_domu", "miasto", "obiekt_kod_pocztowy",
    "jednostka_stara_numeracja_z_wniosku", "stara_numeracja_obreb_z_wnioskiu", "stara_numeracja_dzialka_z_wniosku",
)

# Status notyfikacji ze słownika ``stan`` (zmierzono: jedyna wartość w plikach to „Brak sprzeciwu”).
NOTIFICATION_STATES: Final[dict[str, str]] = {"brak sprzeciwu": "no_objection", "sprzeciw": "objection"}
# Plik decyzji nie rozróżnia pozwolenia, odmowy ani uchylenia — status „zarejestrowana”, nigdy „pozwolenie”.
DECISION_STATUS: Final[str] = "registered"

INTENT_VOCABULARY: Final[frozenset[str]] = frozenset(
    {
        "budowa nowego/nowych obiektów budowlanych",
        "rozbudowa istniejącego/istniejących obiektów budowlanych",
        "nadbudowa istniejącego/istniejących obiektów budowlanych",
        "odbudowa istniejącego/istniejących obiektów budowlanych",
        "rozbiórka istniejącego obiektu budowlanego",
        "wykonanie robót budowlanych innych niż wymienione powyżej",
    }
)
PROJECT_TYPE_VOCABULARY: Final[frozenset[str]] = frozenset(
    {"Budynek mieszkalny jednorodzinny", "Obiekt budowlany inny niż budynek mieszkalny jednorodzinny"}
)
CATEGORIES: Final[frozenset[str]] = frozenset(
    "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX XXI XXII XXIII XXIV XXV XXVI XXVII XXVIII XXIX XXX".split()
)

REJECT_NO_PARCEL: Final[str] = "no_parcel_reference"
REJECT_BAD_PARCEL: Final[str] = "invalid_parcel_identifier"
REJECT_NO_ID: Final[str] = "no_document_id"
REJECT_NO_DATE: Final[str] = "no_document_date"
REJECT_BAD_STATE: Final[str] = "unknown_notification_state"

_PARCEL_ID = re.compile(r"^\d{6}_\d\.\d{4}\.[0-9A-Za-z/_-]+$")
_SPACE = re.compile(r"\s+")
_DECIMAL = re.compile(r"^\d+(?:[.,]\d+)?$")


class PermitContractError(ValueError):
    """Plik nie spełnia kontraktu CSV (brakuje wymaganej kolumny albo nagłówek jest nie do rozpoznania)."""


@dataclass(frozen=True)
class PartitionSpec:
    """Jedna partycja importu: plik ZIP GUNB, rodzaj dokumentów i klucz partycji (``import_partitions.teryt``)."""

    key: str
    file_name: str
    kind: str
    voivodeship_teryt: str | None

    @property
    def url_path(self) -> str:
        return f"pliki_pobranie/{self.file_name}"


def all_partitions() -> tuple[PartitionSpec, ...]:
    decisions = tuple(
        PartitionSpec(f"woj-{code}", f"wynik_{slug}.zip", "decision", code) for slug, code in VOIVODESHIPS
    )
    notifications = tuple(PartitionSpec(key, name, "notification", None) for key, name in NOTIFICATION_FILES)
    return decisions + notifications


def partition_by_key(key: str) -> PartitionSpec:
    for spec in all_partitions():
        if spec.key == key:
            return spec
    raise KeyError(f"Nieznana partycja pozwoleń: {key}")


def decision_partition_for_parcel(parcel_identifier: str) -> str | None:
    """Klucz partycji decyzji dla działki: dwie pierwsze cyfry jednostki ewidencyjnej to kod województwa."""
    return f"woj-{parcel_identifier[:2]}" if _PARCEL_ID.fullmatch(parcel_identifier) else None


@dataclass(frozen=True)
class PermitRow:
    """Wiersz po normalizacji: tylko pola nieosobowe z listy dozwolonej."""

    permit_id: str
    office_number: str | None
    authority: str
    document_kind: str
    status: str
    filed_date: date | None
    decision_date: date | None
    decision_number: str | None
    parcel_identifier: str
    category: str | None
    project_type: str | None
    scope: str | None
    volume_m3: float | None

    @property
    def dedup_key(self) -> tuple[str, str]:
        return (self.permit_id, self.parcel_identifier)


@dataclass
class ParseStats:
    rows_read: int = 0
    rows_kept: int = 0
    duplicates: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    unknown_vocabulary: dict[str, int] = field(default_factory=dict)

    def reject(self, reason: str) -> None:
        self.rejected[reason] = self.rejected.get(reason, 0) + 1

    def unknown(self, column: str) -> None:
        self.unknown_vocabulary[column] = self.unknown_vocabulary.get(column, 0) + 1


def kind_columns(kind: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if kind == "decision":
        return DECISION_REQUIRED, DECISION_OPTIONAL
    if kind == "notification":
        return NOTIFICATION_REQUIRED, NOTIFICATION_OPTIONAL
    raise ValueError(f"Nieznany rodzaj dokumentu: {kind}")


def header_index(kind: str, header: Sequence[str]) -> dict[str, int]:
    """Indeksy dozwolonych kolumn; powtórzona nazwa (np. dwie kolumny ``cecha``) wskazuje pierwszą. Brak wymaganej — błąd kontraktu."""
    required, optional = kind_columns(kind)
    first: dict[str, int] = {}
    for position, name in enumerate(header):
        first.setdefault(name.strip().lstrip("﻿"), position)
    missing = [name for name in required if name not in first]
    if missing:
        raise PermitContractError(f"W pliku brakuje wymaganych kolumn: {', '.join(missing)}.")
    return {name: first[name] for name in (*required, *optional) if name in first}


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    text = _SPACE.sub(" ", value).strip()
    return text or None


def parse_date(raw: str | None) -> date | None:
    text = _clean(raw)
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def parse_volume(raw: str | None) -> float | None:
    """Kubatura [m³]; pusta lub nieliczbowa to ``None`` (nie zero)."""
    text = _clean(raw)
    if not text or not _DECIMAL.fullmatch(text):
        return None
    value = float(text.replace(",", "."))
    return value if value > 0 else None


def parcel_identifier(unit: str | None, precinct: str | None, number: str | None) -> str | None:
    """Identyfikator działki ``<jednostka>.<obręb>.<numer>``; ``None``, gdy brakuje któregokolwiek członu."""
    parts = (_clean(unit), _clean(precinct), _clean(number))
    if not all(parts):
        return None
    return ".".join(part for part in parts if part)


def _vocabulary(value: str | None, allowed: frozenset[str], column: str, stats: ParseStats) -> str | None:
    text = _clean(value)
    if text is None:
        return None
    if text not in allowed:
        stats.unknown(column)
        return None
    return text


def parse_row(kind: str, index: Mapping[str, int], row: Sequence[str], stats: ParseStats) -> PermitRow | None:
    """Normalizuje wiersz albo zwraca ``None`` z zapisanym powodem odrzucenia. Nie zgaduje brakujących wartości."""
    stats.rows_read += 1

    def cell(name: str) -> str | None:
        position = index.get(name)
        return row[position] if position is not None and position < len(row) else None

    if kind == "decision":
        permit_id = _clean(cell("numer_gunb"))
        unit = cell("jednosta_numer_ew")
        decision_date = parse_date(cell("data_wydania_decyzji"))
        filed = parse_date(cell("data_wplywu_wniosku"))
        status = DECISION_STATUS
        scope = _vocabulary(cell("nazwa_zamierzenia_bud"), INTENT_VOCABULARY, "nazwa_zamierzenia_bud", stats)
        project_type = _vocabulary(cell("rodzaj_inwestycji"), PROJECT_TYPE_VOCABULARY, "rodzaj_inwestycji", stats)
        office_number = _clean(cell("numer_urzad"))
        decision_number = _clean(cell("numer_decyzji_urzedu"))
        if decision_date is None:
            stats.reject(REJECT_NO_DATE)
            return None
    else:
        permit_id = _clean(cell("numer_ewidencyjny_system"))
        unit = cell("jednostki_numer")
        decision_date = None
        filed = parse_date(cell("data_wplywu_wniosku_do_urzedu"))
        state = (_clean(cell("stan")) or "").casefold()
        mapped = NOTIFICATION_STATES.get(state)
        if mapped is None:
            stats.reject(REJECT_BAD_STATE)
            return None
        status = mapped
        scope = _vocabulary(cell("rodzaj_zam_budowlanego"), INTENT_VOCABULARY, "rodzaj_zam_budowlanego", stats)
        project_type = None
        office_number = _clean(cell("numer_ewidencyjny_urzad"))
        decision_number = None
        if filed is None:
            stats.reject(REJECT_NO_DATE)
            return None
    if not permit_id or len(permit_id) > 96:
        stats.reject(REJECT_NO_ID)
        return None
    identifier = parcel_identifier(unit, cell("obreb_numer"), cell("numer_dzialki"))
    if identifier is None:
        stats.reject(REJECT_NO_PARCEL)
        return None
    if len(identifier) > 64 or not _PARCEL_ID.fullmatch(identifier):
        stats.reject(REJECT_BAD_PARCEL)
        return None
    category = _clean(cell("kategoria"))
    if category is not None and category not in CATEGORIES:
        stats.unknown("kategoria")
        category = None
    authority = _clean(cell("nazwa_organu")) or ""
    stats.rows_kept += 1
    return PermitRow(
        permit_id=permit_id,
        office_number=office_number,
        authority=authority,
        document_kind=kind,
        status=status,
        filed_date=filed,
        decision_date=decision_date,
        decision_number=decision_number,
        parcel_identifier=identifier,
        category=category,
        project_type=project_type,
        scope=scope,
        volume_m3=parse_volume(cell("kubatura")),
    )
