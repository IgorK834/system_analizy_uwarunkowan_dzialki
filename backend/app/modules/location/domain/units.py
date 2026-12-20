"""Czysta logika wyszukiwania działki po jednostce ewidencyjnej i obrębie (#330, AU-304).

Identyfikator ULDK składa się z kodu obrębu PRG (``141801_4.0701`` = jednostka ``141801_4`` + numer obrębu ``0701``)
i numeru działki (``23/8``): ``141801_4.0701.23/8``. Moduł nie zna HTTP ani bazy.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

UNIT_CODE_RE: Final = re.compile(r"^\d{6}_\d$")
OBREB_CODE_RE: Final = re.compile(r"^\d{6}_\d\.\d{4}$")
# Kod obrębu na początku identyfikatora działki ULDK (także ``…\.AR_1\.12``).
OBREB_PREFIX_RE: Final = re.compile(r"^(\d{6}_\d\.\d{4})\.")
# Numer działki: liczba z opcjonalnymi członami po ukośniku (ULDK dopuszcza ``23``, ``23/8``, ``431/66``).
PARCEL_NUMBER_RE: Final = re.compile(r"^\d{1,6}(/\d{1,6}){0,2}$")

# Rozmiar sąsiedztwa numerów sprawdzanego w ULDK po nieudanym trafieniu (każdy kandydat = jedno zapytanie).
MAX_SUGGESTION_CANDIDATES: Final = 8


@dataclass(frozen=True)
class UnitRef:
    code: str
    name: str
    county_name: str | None
    voivodeship_name: str | None

    @property
    def label(self) -> str:
        place = ", ".join(part for part in (self.county_name, self.voivodeship_name) if part)
        return f"{self.name} ({place})" if place else self.name


@dataclass(frozen=True)
class ObrebRef:
    code: str
    unit_code: str
    number: str
    name: str

    @property
    def label(self) -> str:
        # Nazwa PRG bywa tylko numerem w innym zapisie („07-01”) albo nazwą wsi („CHMIELÓW”).
        compact = self.name.replace("-", "").replace(" ", "")
        return self.number if compact == self.number else f"{self.number} — {self.name}"


@dataclass(frozen=True)
class ParcelRef:
    parcel_identifier: str
    teryt: str | None


def normalize_parcel_number(raw: str) -> str | None:
    """Zwraca numer działki w postaci kanonicznej albo ``None`` (np. „23 / 8” -> ``23/8``, ``023`` -> ``23``)."""
    compact = re.sub(r"\s+", "", raw.replace("\\", "/"))
    if not PARCEL_NUMBER_RE.fullmatch(compact):
        return None
    return "/".join(str(int(part)) for part in compact.split("/"))


def compose_parcel_identifier(obreb_code: str, number: str) -> str:
    return f"{obreb_code}.{number}"


def neighbour_numbers(number: str, limit: int = MAX_SUGGESTION_CANDIDATES) -> list[str]:
    """Kandydaci „najbliższych” numerów do sprawdzenia w ULDK, od najbliższych.

    Dla ``23/8``: ``23/7``, ``23/9``, ``23/6``, ``23/10``, ``23`` i ``22``/``24``; dla ``23``: ``22``, ``24``, ``21``, ``25``…
    Numer wejściowy nigdy nie jest kandydatem. To tylko podpowiedź — istnienie każdego kandydata potwierdza ULDK.
    """
    parts = [int(p) for p in number.split("/")]
    last = parts[-1]
    head = "/".join(str(p) for p in parts[:-1])
    candidates: list[str] = []

    def add(value: str) -> None:
        if value != number and value not in candidates and PARCEL_NUMBER_RE.fullmatch(value):
            candidates.append(value)

    for delta in (1, 2, 3):
        for sign in (-1, 1):
            neighbour = last + sign * delta
            if neighbour >= 1:
                add(f"{head}/{neighbour}" if head else str(neighbour))
    if head:
        add(head)  # działka macierzysta przed podziałem
        main = int(parts[0])
        for sign in (-1, 1):
            if main + sign >= 1 and len(parts) == 2:
                add(str(main + sign))
    return candidates[: max(0, limit)]


def teryt_from_identifier(parcel_identifier: str) -> str | None:
    """Siedmiocyfrowy TERYT jednostki z identyfikatora działki (``141801_4.0701.23/8`` -> ``1418014``)."""
    match = re.match(r"^(\d{6})_(\d)\.", parcel_identifier)
    return f"{match.group(1)}{match.group(2)}" if match else None
