"""Import jednostek PRG (A01/A02/A05/A06) do lokalnych tabel oraz zapytania wyszukiwania (#330, AU-304, ADR-060).

Wyszukiwanie „gmina -> obręb -> numer działki” nigdy nie woła PRG przy pisaniu: lista gmin i obrębów pochodzi z
lokalnej tabeli ``prg_admin_units``. Import to osobny proces utrzymaniowy
(``python -m app.modules.location.infrastructure.prg_units sync``): pobiera z oficjalnego WFS PRG GUGiK
(``mapy.geoportal.gov.pl``) cztery warstwy bez geometrii (``propertyName``), sprawdza kompletność i dopiero wtedy
podmienia dane w jednej transakcji. Przy błędzie (sieć, zły format, zbyt mało rekordów) poprzednie dane zostają.

Kod obrębu ULDK to ``JPT_KOD_JE`` warstwy A06 (``141801_4.0701``), a „gmina” w sensie wyszukiwania to jednostka
ewidencyjna A05 (``141801_4`` = Góra Kalwaria - miasto): tylko ona jest przedrostkiem identyfikatora ULDK.
Warstwa A03 (gminy) nie jest potrzebna — nie niesie rodzaju jednostki (``_4``/``_5``), którego wymaga ULDK.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlparse
from xml.etree import ElementTree

import httpx
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import SessionLocal
from app.modules.location.domain.normalization import fold_text
from app.shared.safe_xml import fromstring_safe

SOURCE_ID: Final = "prg_admin_units"
WFS_URL: Final = "https://mapy.geoportal.gov.pl/wss/service/PZGIK/PRG/WFS/AdministrativeBoundaries"
ALLOWED_HOSTS: Final = frozenset({"mapy.geoportal.gov.pl"})
PAGE_SIZE: Final = 1000
MAX_PAGE_BYTES: Final = 16 * 1024 * 1024
REQUEST_TIMEOUT_S: Final = 120.0
PROPERTY_NAMES: Final = "JPT_KOD_JE,JPT_NAZWA_,JPT_POWIER,WAZNY_DO,WERSJA_DO,IIP_WERSJA,JPT_ID"

LEVEL_LAYERS: Final[dict[str, str]] = {
    "voivodeship": "A01_Granice_wojewodztw",
    "county": "A02_Granice_powiatow",
    "unit": "A05_Granice_jednostek_ewidencyjnych",
    "obreb": "A06_Granice_obrebow_ewidencyjnych",
}
_CODE_PATTERNS: Final[dict[str, re.Pattern[str]]] = {
    "voivodeship": re.compile(r"^\d{2}$"),
    "county": re.compile(r"^\d{4}$"),
    "unit": re.compile(r"^\d{6}_\d$"),
    "obreb": re.compile(r"^\d{6}_\d\.\d{4}$"),
}
# Dolne progi kompletności pełnego importu (stan PRG 2026-12: 16 / 380 / 3227 / 54317); mniej = obcięta odpowiedź.
DEFAULT_MINIMUMS: Final[dict[str, int]] = {"voivodeship": 16, "county": 370, "unit": 3000, "obreb": 50000}


class PrgUnitsImportError(RuntimeError):
    """Kontrolowany błąd pobrania, formatu albo kompletności importu jednostek PRG."""


@dataclass(frozen=True)
class UnitRecord:
    level: str
    code: str
    name: str
    area_ha: float | None
    source_version: str | None

    @property
    def parent_code(self) -> str | None:
        if self.level == "county":
            return self.code[:2]
        if self.level == "unit":
            return self.code[:4]
        if self.level == "obreb":
            return self.code.split(".", 1)[0]
        return None

    @property
    def obreb_number(self) -> str | None:
        return self.code.split(".", 1)[1] if self.level == "obreb" else None


@dataclass(frozen=True)
class ParsedPage:
    records: list[UnitRecord]
    skipped: int
    number_matched: int | None


def fold_name(value: str) -> str:
    return " ".join(fold_text(value).split())


def _local(tag: str) -> str:
    return tag.rsplit("}", maxsplit=1)[-1]


def parse_units_page(xml: bytes, level: str) -> ParsedPage:
    """Parsuje stronę GetFeature jednej warstwy; wiersze nieaktualne lub o złym kodzie są pomijane i liczone."""
    if level not in LEVEL_LAYERS:
        raise PrgUnitsImportError(f"Nieznany poziom jednostek: {level!r}.")
    try:
        root = fromstring_safe(xml)
    except ElementTree.ParseError as exc:
        raise PrgUnitsImportError("Odpowiedź PRG WFS nie jest poprawnym XML.") from exc
    root_name = _local(root.tag)
    if root_name == "ExceptionReport":
        raise PrgUnitsImportError("PRG WFS zwrócił wyjątek OGC zamiast danych.")
    if root_name != "FeatureCollection":
        raise PrgUnitsImportError("Odpowiedź PRG WFS nie jest kolekcją obiektów.")
    matched_raw = root.attrib.get("numberMatched", "")
    number_matched = int(matched_raw) if matched_raw.isdigit() else None

    pattern = _CODE_PATTERNS[level]
    records: list[UnitRecord] = []
    skipped = 0
    for member in root:
        if _local(member.tag) != "member":
            continue
        feature = next(iter(member), None)
        if feature is None:
            continue
        values = {_local(child.tag): (child.text or "").strip() for child in feature}
        code = values.get("JPT_KOD_JE", "")
        name = " ".join(values.get("JPT_NAZWA_", "").split())
        if not pattern.fullmatch(code) or not name or values.get("WAZNY_DO") or values.get("WERSJA_DO"):
            skipped += 1
            continue
        try:
            area = float(values["JPT_POWIER"]) if values.get("JPT_POWIER") else None
        except ValueError:
            area = None
        version = (values.get("IIP_WERSJA") or values.get("WERSJA_OD") or "")[:40] or None
        records.append(UnitRecord(level, code, name, area, version))
    return ParsedPage(records, skipped, number_matched)


def _validate_wfs_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise PrgUnitsImportError("Adres PRG WFS spoza oficjalnego hosta GUGiK jest niedozwolony.")


def fetch_page(client: httpx.Client, level: str, start: int) -> bytes:
    _validate_wfs_url(WFS_URL)
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": f"ms:{LEVEL_LAYERS[level]}",
        "propertyName": PROPERTY_NAMES,
        "sortBy": "JPT_ID",
        "count": str(PAGE_SIZE),
        "startIndex": str(start),
    }
    try:
        response = client.get(WFS_URL, params=params)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise PrgUnitsImportError(f"Nie udało się pobrać warstwy {LEVEL_LAYERS[level]} z PRG WFS.") from exc
    if len(response.content) > MAX_PAGE_BYTES:
        raise PrgUnitsImportError("Odpowiedź PRG WFS przekracza limit rozmiaru strony.")
    return response.content


def collect_level(
    level: str, fetch: Callable[[str, int], bytes], *, max_pages: int = 200
) -> tuple[list[UnitRecord], int]:
    """Pobiera wszystkie strony poziomu; zwraca rekordy (bez duplikatów kodu) i liczbę pominiętych."""
    by_code: dict[str, UnitRecord] = {}
    skipped = 0
    start = 0
    expected: int | None = None
    for _ in range(max_pages):
        page = parse_units_page(fetch(level, start), level)
        if expected is None:
            expected = page.number_matched
        raw_count = len(page.records) + page.skipped
        for record in page.records:
            by_code[record.code] = record
        skipped += page.skipped
        start += raw_count
        if raw_count < PAGE_SIZE:
            break
    else:
        raise PrgUnitsImportError(f"Warstwa {LEVEL_LAYERS[level]} ma więcej stron niż dopuszczalny limit.")
    if expected is not None and start < expected:
        raise PrgUnitsImportError(
            f"Warstwa {LEVEL_LAYERS[level]}: pobrano {start} z {expected} obiektów (odpowiedź obcięta)."
        )
    return list(by_code.values()), skipped


def _county_voivodeship_names(
    voivodeships: Iterable[UnitRecord], counties: Iterable[UnitRecord]
) -> tuple[dict[str, str], dict[str, str]]:
    return ({r.code: r.name for r in voivodeships}, {r.code: r.name for r in counties})


def build_rows(by_level: dict[str, list[UnitRecord]]) -> list[dict[str, object]]:
    """Składa wiersze tabeli; jednostki dostają nazwę powiatu i województwa, a obręby tylko rodzica."""
    voiv, county = _county_voivodeship_names(by_level["voivodeship"], by_level["county"])
    unit_codes = {r.code for r in by_level["unit"]}
    rows: list[dict[str, object]] = []
    for level in ("voivodeship", "county", "unit", "obreb"):
        for record in by_level[level]:
            if level == "obreb" and record.parent_code not in unit_codes:
                continue  # obręb bez jednostki nie da się wskazać w formularzu
            voiv_name = voiv.get(record.code[:2]) if level != "voivodeship" else record.name
            county_name = county.get(record.code[:4]) if level in {"unit"} else None
            normalized = fold_name(record.name)
            search = normalized
            if level == "unit":
                search = " ".join(part for part in (normalized, fold_name(county_name or "")) if part)
            rows.append(
                {
                    "level": level,
                    "code": record.code,
                    "name": record.name,
                    "normalized_name": normalized,
                    "search_text": search,
                    "parent_code": record.parent_code,
                    "voivodeship_name": voiv_name,
                    "county_name": county_name,
                    "obreb_number": record.obreb_number,
                    "area_ha": record.area_ha,
                    "source_version": record.source_version,
                }
            )
    return rows


_INSERT = text(
    """
    INSERT INTO prg_admin_units (
        level, code, name, normalized_name, search_text, parent_code,
        voivodeship_name, county_name, obreb_number, area_ha, source_version
    ) VALUES (
        :level, :code, :name, :normalized_name, :search_text, :parent_code,
        :voivodeship_name, :county_name, :obreb_number, :area_ha, :source_version
    )
    """
)


class PrgUnitsImporter:
    def __init__(
        self,
        session_factory: sessionmaker[Session] = SessionLocal,
        fetch: Callable[[str, int], bytes] | None = None,
        minimums: dict[str, int] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._fetch = fetch
        self._minimums = DEFAULT_MINIMUMS if minimums is None else minimums

    def sync(self) -> dict[str, object]:
        client: httpx.Client | None = None
        fetch = self._fetch
        if fetch is None:
            client = httpx.Client(timeout=REQUEST_TIMEOUT_S, headers={"User-Agent": "parcel-analysis-prg-import"})
            http_client = client

            def fetch(level: str, start: int) -> bytes:
                return fetch_page(http_client, level, start)

        try:
            by_level: dict[str, list[UnitRecord]] = {}
            skipped: dict[str, int] = {}
            for level in ("voivodeship", "county", "unit", "obreb"):
                by_level[level], skipped[level] = collect_level(level, fetch)
                if len(by_level[level]) < self._minimums.get(level, 1):
                    raise PrgUnitsImportError(
                        f"Warstwa {LEVEL_LAYERS[level]}: tylko {len(by_level[level])} rekordów, "
                        f"oczekiwano co najmniej {self._minimums.get(level, 1)}."
                    )
        finally:
            if client is not None:
                client.close()
        rows = build_rows(by_level)
        counts = {level: len(items) for level, items in by_level.items()}
        versions = [r.source_version for items in by_level.values() for r in items if r.source_version]
        latest = max(versions) if versions else None
        self._replace(rows, counts, skipped, latest)
        return {"status": "succeeded", "counts": counts, "skipped": skipped, "source_version": latest}

    def _replace(
        self, rows: list[dict[str, object]], counts: dict[str, int], skipped: dict[str, int], version: str | None
    ) -> None:
        payload = json.dumps({**counts, "skipped": skipped})
        try:
            with self._session_factory() as db, db.begin():
                db.execute(text("DELETE FROM prg_admin_units"))
                db.execute(_INSERT, rows)
                db.execute(
                    text(
                        "INSERT INTO prg_admin_unit_imports (status, finished_at, counts, source_version) "
                        "VALUES ('succeeded', now(), CAST(:counts AS jsonb), :version)"
                    ),
                    {"counts": payload, "version": version},
                )
        except SQLAlchemyError as exc:
            raise PrgUnitsImportError("Nie udało się zapisać jednostek PRG w bazie.") from exc


def _status() -> dict[str, object]:
    with SessionLocal() as db:
        row = db.execute(
            text(
                "SELECT finished_at, counts, source_version FROM prg_admin_unit_imports "
                "WHERE status='succeeded' ORDER BY id DESC LIMIT 1"
            )
        ).mappings().one_or_none()
    return {"ready": row is not None, **(dict(row) if row else {})}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import jednostek PRG (gminy, obręby) do lokalnej bazy.")
    parser.add_argument("command", choices=["sync", "status"])
    args = parser.parse_args(argv)
    try:
        result = PrgUnitsImporter().sync() if args.command == "sync" else _status()
    except PrgUnitsImportError as exc:
        print(f"Błąd importu jednostek PRG: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
