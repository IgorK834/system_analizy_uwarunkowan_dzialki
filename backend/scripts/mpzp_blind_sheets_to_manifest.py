#!/usr/bin/env python3
"""Arkusze anotacji A i B + dziennik rozstrzygnięć C -> rozstrzygnięty manifest korpusu zbioru ślepego (MP-01).

Wejście (układ: ``docs/evaluation/templates``, protokół, część II):

* dwa arkusze anotacji CSV (A, B) — jeden wiersz = jedna wartość, jedno stwierdzenie braku wartości albo jedno
  ustalenie opisowe;
* dziennik rozstrzygnięć CSV (skrót tworzy ``mpzp_blind_agreement.py --adjudication``), uzupełniony przez osobę C;
* opcjonalnie arkusz rozstrzygającego (te same kolumny co arkusz anotacji, ``annotator_id`` osoby C) — dla
  rozstrzygnięć ``other``;
* szkielet manifestu (``documents`` z hashami tekstów i ``samples`` z formatem i podziałem; patrz
  ``mpzp_corpus_tools.py skeleton``);
* opcjonalnie metadane anotatorów (kto, rodzaj, kiedy).

Wyjście: manifest w formacie ewaluatora ``evaluate_mpzp_parser.py``, rozszerzony wstecznie zgodnie o pola, które
dotąd ginęły przy konwersji (strefa: ``absences`` — statusy braku, ``descriptive`` — ustalenia opisowe; anotacja:
``condition`` i ``scope_kind``; próbka: ``annotation_meta``), oraz ``agreement_report.json`` (zgodność A i B przed
rozstrzyganiem) obok manifestu. Nic nie jest uzupełniane z silnika ani zgadywane.

Odmowa (kod 1, lista problemów na stderr, nic nie zapisano), gdy: rozbieżność A/B nie ma rozstrzygnięcia albo
rozstrzygnięcie jest niepełne lub sprzeczne; cytat, kotwica albo strona wiersza nie zgadza się z tekstem źródłowym
(to samo sprawdzenie co walidator korpusu); arkusz łamie reguły protokołu (wartość i brak w jednej parze,
nieznany status, parametr, rodzaj warunku lub niejednoznaczności). Niekompletna anotacja (brak wierszy parametrów)
nie jest odmową: próbka dostaje ``independent_human_review: pending`` z listą przyczyn; ``done`` tylko gdy obie
anotacje są kompletne, anotatorzy są różnymi ludźmi z datą anotacji, a rozstrzygnięcia kompletne.

Reguły rozstrzygania (dla pary dokument × strefa × parametr):

* brak rozbieżności -> wiersze anotatora A;
* ``a`` / ``b`` -> wiersze wskazanego anotatora (brak wierszy = ``not_checked``);
* ``both_acceptable`` -> wartości A pozostają wymagane, wartości B różne od A dostają status ``acceptable``; gdy obaj
  podali tylko brak, status A zostaje, a status B trafia do ``acceptable_statuses``;
* ``other`` -> wiersze z arkusza rozstrzygającego;
* ``*`` (strefa tylko u jednej osoby) rozstrzyga całą strefę; wiersze parametrów tej strefy muszą mieć to samo
  rozstrzygnięcie;
* ``scope_strategy`` rozbieżne między A i B wymaga wiersza dziennika ``parameter = scope_strategy`` (``a`` / ``b``);
* ustalenia opisowe: suma z A i B bez powtórzeń (cytat jest sprawdzony w tekście), z listą ``found_by``.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import json
import os
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts import evaluate_mpzp_parser as ev  # noqa: E402
from scripts import mpzp_blind_agreement as agr  # noqa: E402

MANIFEST_SCHEMA_VERSION = "1.2.0"
BLOCK_FORMAT = "blind_sheets/1"
AGREEMENT_REPORT_NAME = "agreement_report.json"
RESOLUTIONS = ("a", "b", "both_acceptable", "other")
AMBIGUITY_KINDS = (
    "conditional_value", "implicit_percent", "general_clause", "extraction_artifact", "shared_section",
    "applicability_unresolved", "residual_clause", "number_word", "building_line_not_setback_phrase",
    "degenerate_limit", "contradiction_in_source", "symbol_typo_in_source",
)
ZONE_RESOLUTION = "*"
STRATEGY_PARAMETER = "scope_strategy"
LOG_COLUMNS = ("document_id", "zone_symbol", "parameter", "resolution", "resolved_by", "rationale", "resolved_at")
CATALOG = tuple(ev.CATALOG)


class ConversionRefused(Exception):
    """Konwersja odmówiona; ``problems`` to pełna, czytelna lista."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems[:5]))
        self.problems = list(problems)


@dataclass
class Derived:
    """Wynik rozstrzygania: strefy per próbka, kompletność i raport zgodności A i B."""

    zones: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    samples: dict[str, dict[str, Any]] = field(default_factory=dict)
    complete: dict[str, bool] = field(default_factory=dict)
    pending_reasons: dict[str, list[str]] = field(default_factory=dict)
    sheet_incomplete: dict[str, list[str]] = field(default_factory=dict)
    agreement: dict[str, Any] = field(default_factory=dict)
    annotator_ids: tuple[str, str] = ("", "")
    log_rows: int = 0
    resolved_by: list[str] = field(default_factory=list)
    resolved_at: str = ""


Row = dict[str, Any]
Key = tuple[str, str, str]


# --- wczytanie arkuszy -----------------------------------------------------------------------


def _load_sheet(text: str, label: str, problems: list[str]) -> list[Row]:
    header = next(csv.reader(io.StringIO(text)), [])
    missing = [column for column in agr.SHEET_COLUMNS if column not in header]
    if missing:
        problems.append(f"{label}: brak kolumn {missing} (układ: docs/evaluation/templates/mpzp_blind_annotation_sheet.csv)")
        return []
    try:
        rows: list[Row] = [dict(row) for row in agr.read_sheet(text, label)]
    except agr.SheetError as exc:
        problems.append(str(exc))
        return []
    for number, row in enumerate(rows, start=2):
        row["_label"] = label
        row["_line"] = number
    return rows


def _where(row: Mapping[str, Any]) -> str:
    return f"{row['_label']}, wiersz {row['_line']}"


def _parse_page(row: Row, problems: list[str]) -> int | None:
    raw = row.get("page", "")
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        problems.append(f"{_where(row)}: page '{raw}' nie jest liczbą całkowitą")
        return None


def _is_descriptive(row: Mapping[str, Any]) -> bool:
    return row["parameter"].startswith(agr.DESCRIPTIVE_PREFIX)


def _scope_kind(row: Mapping[str, Any]) -> str:
    if row.get("ambiguity_kind") == "residual_clause":
        return "residual_clause"
    return row.get("applicability") or "zone_section"


def _annotation_item(row: Row, problems: list[str]) -> dict[str, Any]:
    where = _where(row)
    try:
        value = float(row["normalized_value"].replace(",", "."))
    except ValueError:
        problems.append(f"{where}: normalized_value '{row['normalized_value']}' nie jest liczbą")
        value = float("nan")
    status = row.get("status") or "required"
    applicability = row.get("applicability") or "zone_section"
    if status not in ev.STATUSES:
        problems.append(f"{where}: status '{status}' spoza {ev.STATUSES}")
    if applicability not in ev.APPLICABILITY:
        problems.append(f"{where}: applicability '{applicability}' spoza {ev.APPLICABILITY}")
    item: dict[str, Any] = {
        "parameter": row["parameter"], "operator": row.get("operator", ""), "raw_value": row.get("raw_value", ""),
        "normalized_value": value, "unit": row.get("unit", ""), "normalization": row.get("normalization", ""),
        "evidence": row.get("evidence", ""), "anchor": row.get("anchor", ""), "page": _parse_page(row, problems),
        "status": status, "applicability": applicability, "scope_kind": _scope_kind(row),
    }
    _attach_ambiguity(item, row, problems)
    condition_type = row.get("condition_type") or "none"
    if condition_type != "none" or row.get("condition_text"):
        item["condition"] = {"type": condition_type, "text": row.get("condition_text", "")}
    return item


def _attach_ambiguity(item: dict[str, Any], row: Row, problems: list[str]) -> None:
    kind = row.get("ambiguity_kind", "")
    if kind:
        if kind not in AMBIGUITY_KINDS:
            problems.append(f"{_where(row)}: ambiguity_kind '{kind}' spoza protokołu {AMBIGUITY_KINDS}")
        item["ambiguity"] = {"kind": kind, "note": row.get("note", "")}
    elif row.get("note"):
        item["note"] = row["note"]


def _absence_item(row: Row, problems: list[str]) -> dict[str, Any]:
    item: dict[str, Any] = {"parameter": row["parameter"], "status": row["value_status"], "scope_kind": _scope_kind(row)}
    for name in ("anchor", "evidence", "raw_value"):
        if row.get(name):
            item[name] = row[name]
    page = _parse_page(row, problems)
    if page is not None:
        item["page"] = page
    _attach_ambiguity(item, row, problems)
    if "ambiguity" in item and row.get("note"):
        item["note"] = row["note"]
    return item


def _descriptive_item(row: Row, problems: list[str]) -> dict[str, Any]:
    item: dict[str, Any] = {
        "kind": row["parameter"][len(agr.DESCRIPTIVE_PREFIX):], "evidence": row.get("evidence", ""),
        "anchor": row.get("anchor", ""), "page": _parse_page(row, problems), "scope_kind": _scope_kind(row),
    }
    _attach_ambiguity(item, row, problems)
    return item


def _row_item(row: Row, truth: ev.TruthText | None, problems: list[str]) -> tuple[str, dict[str, Any]]:
    """Wiersz -> (rodzaj, element manifestu) po sprawdzeniu go w tekście źródłowym (jak walidator korpusu)."""
    where = _where(row)
    before = len(problems)
    if _is_descriptive(row) or row["value_status"] == "stated":
        for name in ("evidence", "anchor", "page"):
            if not row.get(name):
                problems.append(f"{where}: wiersz stated wymaga pola {name}")
    if len(problems) > before:
        return "invalid", {}
    if _is_descriptive(row):
        kind, item = "descriptive", _descriptive_item(row, problems)
        zone: dict[str, Any] = {"annotations": [], "descriptive": [item]}
    elif row["value_status"] == "stated":
        kind, item = "annotation", _annotation_item(row, problems)
        zone = {"annotations": [item]}
    else:
        kind, item = "absence", _absence_item(row, problems)
        item["status"] = row["value_status"]
        zone = {"annotations": [], "absences": [item]}
    if truth is not None and len(problems) == before:
        found = list(ev._validate_zone_extensions("s", row["zone_symbol"], zone, truth))
        if kind == "annotation":
            found.extend(ev._validate_annotation("s", item, truth))
        problems.extend(f"{where}: {message.split(': ', 1)[-1]}" for message in found)
    return kind, item


# --- rozstrzygnięcia -------------------------------------------------------------------------


def _load_log(text: str, problems: list[str]) -> list[Row]:
    reader = csv.DictReader(io.StringIO(text))
    missing = [column for column in LOG_COLUMNS if column not in (reader.fieldnames or [])]
    if missing:
        problems.append(f"dziennik rozstrzygnięć: brak kolumn {missing}")
        return []
    rows: list[Row] = []
    for number, raw in enumerate(reader, start=2):
        row: Row = {k: (v or "").strip() for k, v in raw.items() if k}
        row["_line"] = number
        rows.append(row)
    return rows


@dataclass
class _Resolutions:
    pairs: dict[Key, Row]
    zones: dict[tuple[str, str], Row]
    strategies: dict[tuple[str, str], Row]


def _resolutions(log: Sequence[Row], disagreements: Sequence[Mapping[str, str]], problems: list[str]) -> _Resolutions:
    expected = {(d["document_id"], d["zone_symbol"], d["parameter"]) for d in disagreements}
    resolved = _Resolutions({}, {}, {})
    seen: dict[tuple[str, str, str, str], Row] = {}
    for row in log:
        where = f"dziennik rozstrzygnięć, wiersz {row['_line']}"
        key = (row["document_id"], row["zone_symbol"], row["parameter"])
        is_strategy = key[2] == STRATEGY_PARAMETER
        if key not in expected and not is_strategy:
            problems.append(f"{where}: {key} nie jest rozbieżnością raportu zgodności (obcy wiersz)")
            continue
        if row["resolution"] not in RESOLUTIONS:
            problems.append(f"{where}: resolution '{row['resolution']}' spoza {RESOLUTIONS}")
            continue
        for column in ("resolved_by", "rationale", "resolved_at"):
            if not row[column]:
                problems.append(f"{where}: pusta kolumna {column} (rozstrzygnięcie wymaga osoby, uzasadnienia i daty)")
        if is_strategy and row["resolution"] not in ("a", "b"):
            problems.append(f"{where}: scope_strategy rozstrzyga się wyłącznie przez a albo b")
            continue
        dedupe = (*key, row.get("type", ""))
        if dedupe in seen:
            problems.append(f"{where}: powtórzone rozstrzygnięcie dla {key}")
            continue
        seen[dedupe] = row
        target: dict[Any, Row]
        target_key: Any
        if is_strategy:
            target, target_key = resolved.strategies, (key[0], key[1])
        elif key[2] == ZONE_RESOLUTION:
            target, target_key = resolved.zones, (key[0], key[1])
        else:
            target, target_key = resolved.pairs, key
        earlier = target.get(target_key)
        if earlier is not None and earlier["resolution"] != row["resolution"]:
            problems.append(f"{where}: sprzeczne rozstrzygnięcia ({earlier['resolution']} i {row['resolution']}) dla {key}")
        target.setdefault(target_key, row)
    for (doc, zone), zone_row in resolved.zones.items():
        for pair_key, row in resolved.pairs.items():
            if pair_key[:2] == (doc, zone) and row["resolution"] != zone_row["resolution"]:
                problems.append(
                    f"dziennik rozstrzygnięć, wiersz {row['_line']}: rozstrzygnięcie {row['resolution']} parametru "
                    f"{pair_key[2]} sprzeczne z rozstrzygnięciem strefy {zone} ({zone_row['resolution']})"
                )
    for item in disagreements:
        key = (item["document_id"], item["zone_symbol"], item["parameter"])
        covered = key in resolved.pairs or key[:2] in resolved.zones
        if key[2] == ZONE_RESOLUTION:
            covered = key[:2] in resolved.zones
        if not covered:
            problems.append(
                f"rozbieżność bez rozstrzygnięcia: {key[0]} / {key[1]} / {key[2]} (typ {item['type']}; "
                f"A: {item['annotator_a']}; B: {item['annotator_b']})"
            )
    return resolved


# --- budowa stref ----------------------------------------------------------------------------


def _sort_key(item: Mapping[str, Any]) -> tuple[int, float]:
    return CATALOG.index(item["parameter"]), item["normalized_value"]


@dataclass
class _Side:
    rows: list[Row]
    pairs: dict[Key, list[Row]]
    zones: dict[tuple[str, str], list[Row]]

    @classmethod
    def build(cls, rows: Sequence[Row]) -> _Side:
        pairs: dict[Key, list[Row]] = defaultdict(list)
        zones: dict[tuple[str, str], list[Row]] = {}
        for row in rows:
            zones.setdefault((row["document_id"], row["zone_symbol"]), []).append(row)
            if not _is_descriptive(row):
                pairs[(row["document_id"], row["zone_symbol"], row["parameter"])].append(row)
        return cls(list(rows), dict(pairs), zones)


def _zone_strategy(side: _Side, zone_key: tuple[str, str], problems: list[str]) -> int | None:
    values = {row["scope_strategy"] for row in side.zones.get(zone_key, [])}
    if not values:
        return None
    first = next(iter(values))
    label = side.zones[zone_key][0]["_label"]
    if len(values) > 1 or not first.isdigit() or int(first) not in ev.SCOPE_STRATEGIES:
        problems.append(f"{label}: strefa {zone_key[1]} ({zone_key[0]}) ma niespójną albo niepoprawną scope_strategy {sorted(values)}")
        return None
    return int(first)


def _stated(rows: Sequence[Row]) -> list[Row]:
    return [row for row in rows if row["value_status"] == "stated"]


def _synthetic_absence(sides: str) -> dict[str, Any]:
    return {"status": "not_checked", "note": f"brak wiersza w arkuszu {sides}: para nie została oceniona"}


class _Builder:
    def __init__(
        self, side_a: _Side, side_b: _Side, side_c: _Side, truths: Mapping[str, ev.TruthText | None],
        resolutions: _Resolutions, problems: list[str], ids: tuple[str, str],
    ) -> None:
        self.a, self.b, self.c = side_a, side_b, side_c
        self.truths, self.resolutions, self.problems, self.ids = truths, resolutions, problems, ids
        self.cache: dict[int, tuple[str, dict[str, Any]]] = {}

    def item(self, row: Row) -> tuple[str, dict[str, Any]]:
        cached = self.cache.get(id(row))
        if cached is None:
            cached = _row_item(row, self.truths.get(row["document_id"]), self.problems)
            self.cache[id(row)] = cached
        return cached[0], copy.deepcopy(cached[1])

    def validate_all(self) -> None:
        for side in (self.a, self.b, self.c):
            for row in side.rows:
                self.item(row)

    def _pair(self, key: Key, mode: Row | None, forced_zone: bool) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        rows_a, rows_b, rows_c = self.a.pairs.get(key, []), self.b.pairs.get(key, []), self.c.pairs.get(key, [])
        resolution = "other" if forced_zone else (mode["resolution"] if mode else None)
        if resolution is None:
            chosen = rows_a or rows_b
        elif resolution == "a":
            chosen = rows_a
        elif resolution == "b":
            chosen = rows_b
        elif resolution == "other":
            chosen = rows_c
            if not chosen and not forced_zone:
                self.problems.append(f"rozstrzygnięcie other dla {key} wymaga wierszy w arkuszu rozstrzygającego (--resolution-sheet)")
        else:
            return self._both_acceptable(rows_a, rows_b, key)
        return self._items(chosen, key, rows_a, rows_b)

    def _items(
        self, chosen: Sequence[Row], key: Key, rows_a: Sequence[Row], rows_b: Sequence[Row]
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        stated = _stated(chosen)
        if stated:
            return [self.item(row)[1] for row in stated], None
        if chosen:
            return [], self.item(chosen[0])[1]
        sides = "A i B" if not rows_a and not rows_b else ("A" if not rows_a else "B")
        return [], {"parameter": key[2], **_synthetic_absence(sides)}

    def _both_acceptable(
        self, rows_a: Sequence[Row], rows_b: Sequence[Row], key: Key
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        stated_a, stated_b = _stated(rows_a), _stated(rows_b)
        if stated_a or stated_b:
            items = [self.item(row)[1] for row in stated_a]
            known = {round(item["normalized_value"], agr.PRECISION) for item in items}
            for row in stated_b:
                item = self.item(row)[1]
                if round(item["normalized_value"], agr.PRECISION) not in known:
                    item["status"] = "acceptable"
                    items.append(item)
            return items, None
        absence_a = self.item(rows_a[0])[1] if rows_a else {"parameter": key[2], **_synthetic_absence("A")}
        if rows_b:
            other = self.item(rows_b[0])[1]["status"]
            if other != absence_a["status"]:
                absence_a["acceptable_statuses"] = [other]
        return [], absence_a

    def zone(self, zone_key: tuple[str, str]) -> dict[str, Any] | None:
        doc, symbol = zone_key
        in_a, in_b = zone_key in self.a.zones, zone_key in self.b.zones
        zone_row = self.resolutions.zones.get(zone_key)
        forced = False
        if zone_row is not None:
            choice = zone_row["resolution"]
            if choice == "a" and not in_a or choice == "b" and not in_b:
                return None
            forced = choice == "other"
            if forced and zone_key not in self.c.zones:
                self.problems.append(f"rozstrzygnięcie other dla strefy {symbol} ({doc}) wymaga wierszy w arkuszu rozstrzygającego")
        strategy = self._strategy(zone_key, in_a, in_b, forced)
        annotations: list[dict[str, Any]] = []
        absences: list[dict[str, Any]] = []
        for parameter in CATALOG:
            key = (doc, symbol, parameter)
            mode = self.resolutions.pairs.get(key)
            if zone_row is not None and zone_row["resolution"] in ("a", "b") and mode is None:
                mode = zone_row
            if zone_row is not None and zone_row["resolution"] == "both_acceptable":
                mode = zone_row
            items, absence = self._pair(key, mode, forced)
            annotations.extend(items)
            if absence is not None:
                absences.append(absence)
        descriptive = self._descriptive(zone_key, forced)
        parcels = sorted({
            row["parcel_id"] for side in (self.a, self.b) for row in side.zones.get(zone_key, []) if row.get("parcel_id")
        })
        return {
            "symbol": symbol, "scope_strategy": strategy,
            "annotations": sorted(annotations, key=_sort_key), "absences": absences,
            "descriptive": descriptive, "parcel_ids": parcels,
        }

    def _strategy(self, zone_key: tuple[str, str], in_a: bool, in_b: bool, forced: bool) -> int | None:
        strategies = [_zone_strategy(side, zone_key, self.problems) for side in (self.a, self.b, self.c)]
        a, b, c = strategies
        if forced and c is not None:
            return c
        if a is not None and b is not None and a != b:
            row = self.resolutions.strategies.get(zone_key)
            if row is None:
                self.problems.append(
                    f"scope_strategy strefy {zone_key[1]} ({zone_key[0]}) rozbieżna: A={a}, B={b}; dopisz do dziennika wiersz "
                    f"parameter={STRATEGY_PARAMETER}, resolution=a|b"
                )
                return None
            return a if row["resolution"] == "a" else b
        return a if a is not None else b

    def _descriptive(self, zone_key: tuple[str, str], forced: bool) -> list[dict[str, Any]]:
        order = {kind: index for index, kind in enumerate(agr.DESCRIPTIVE_KINDS)}
        found: dict[tuple[str, str], dict[str, Any]] = {}
        sources = [(self.ids[0], self.a), (self.ids[1], self.b)] if not forced else [("C", self.c)]
        for who, side in sources:
            for row in side.zones.get(zone_key, []):
                if not _is_descriptive(row) or row["value_status"] != "stated":
                    continue
                _, item = self.item(row)
                key = (item["kind"], ev.normalize_text(item["evidence"]))
                if key in found:
                    found[key]["found_by"].append(who)
                else:
                    found[key] = {**item, "found_by": [who]}
        return sorted(found.values(), key=lambda item: order.get(item["kind"], 99))


# --- kompletność i metadane ------------------------------------------------------------------


def _completeness(side: _Side, other: _Side, sample_docs: set[str], label: str) -> list[str]:
    reasons: list[str] = []
    for zone_key in side.zones:
        if zone_key[0] not in sample_docs:
            continue
        if zone_key not in other.zones:
            reasons.append(f"strefa {zone_key[1]} nie jest anotowana w drugim arkuszu")
        present = {row["parameter"] for row in side.zones[zone_key]}
        for parameter in CATALOG:
            if parameter not in present:
                reasons.append(f"arkusz {label}: strefa {zone_key[1]} bez wiersza parametru {parameter} (= not_checked)")
    return reasons


def _meta_reasons(meta: Mapping[str, Any] | None, ids: tuple[str, str]) -> tuple[list[str], dict[str, Any]]:
    reasons: list[str] = []
    people: dict[str, Any] = {}
    annotators = (meta or {}).get("annotators") or {}
    for sheet_id in ids:
        entry = annotators.get(sheet_id)
        if not isinstance(entry, Mapping):
            reasons.append(f"brak metadanych anotatora {sheet_id} (kto, rodzaj, kiedy)")
            people[sheet_id] = {"id": sheet_id, "kind": None, "annotated_at": None}
            continue
        person = {"id": entry.get("id") or sheet_id, "kind": entry.get("kind"), "annotated_at": entry.get("annotated_at")}
        people[sheet_id] = person
        if person["kind"] != "human":
            reasons.append(f"anotator {sheet_id}: kind musi być human")
        if not person["annotated_at"]:
            reasons.append(f"anotator {sheet_id}: brak annotated_at")
    first, second = (people[ids[0]], people[ids[1]])
    if first["id"] == second["id"]:
        reasons.append("anotatorzy A i B muszą być różnymi osobami")
    return reasons, people


# --- główna funkcja --------------------------------------------------------------------------


def derive(
    first_text: str, second_text: str, log_text: str, resolution_text: str,
    skeleton: Mapping[str, Any], base_dir: Path, meta: Mapping[str, Any] | None = None,
) -> Derived:
    """Rozstrzyga arkusze A i B według dziennika; ``ConversionRefused`` z pełną listą problemów, gdy się nie da."""
    problems: list[str] = []
    documents = skeleton.get("documents") or {}
    samples = {item["sample_id"]: item for item in skeleton.get("samples") or []}
    truths: dict[str, ev.TruthText | None] = {}
    for doc_id, document in documents.items():
        try:
            loaded = ev.load_document(base_dir, document)
            truths[doc_id] = ev.TruthText(loaded["pages"], loaded["page_numbers"])
            if loaded["pages_sha256"] != document.get("pages_sha256"):
                problems.append(f"dokument {doc_id}: skrót pages.json różni się od manifestu")
        except (OSError, KeyError, ValueError) as exc:
            truths[doc_id] = None
            problems.append(f"dokument {doc_id}: nie można wczytać tekstu źródłowego ({exc})")
    rows_a = _load_sheet(first_text, "arkusz A", problems)
    rows_b = _load_sheet(second_text, "arkusz B", problems)
    rows_c = _load_sheet(resolution_text, "arkusz rozstrzygającego", problems) if resolution_text.strip() else []
    log = _load_log(log_text, problems)
    if problems:
        raise ConversionRefused(problems)
    ids = (rows_a[0]["annotator_id"] if rows_a else "A", rows_b[0]["annotator_id"] if rows_b else "B")
    if ids[0] == ids[1]:
        problems.append(f"arkusze A i B mają ten sam annotator_id '{ids[0]}'")
    sheet_samples: dict[str, set[str]] = {}
    for rows in (rows_a, rows_b, rows_c):
        for row in rows:
            sample = samples.get(row.get("sample_id", ""))
            if sample is None:
                problems.append(f"{_where(row)}: sample_id '{row.get('sample_id', '')}' nie występuje w szkielecie manifestu")
            elif sample["document_id"] != row["document_id"]:
                problems.append(f"{_where(row)}: document_id '{row['document_id']}' różni się od dokumentu próbki {sample['sample_id']}")
            else:
                sheet_samples.setdefault(sample["sample_id"], set()).add(row["_label"])
    needed = {sid for sid, sample in samples.items() if sample.get("split") == "final" or sid in sheet_samples}
    for sid in sorted(needed):
        for label in ("arkusz A", "arkusz B"):
            if label not in sheet_samples.get(sid, set()):
                problems.append(f"próbka {sid}: brak anotacji w {label} (zbiór ślepy wymaga podwójnej anotacji 100 %)")
    if problems:
        raise ConversionRefused(problems)

    def in_scope(rows: Sequence[Row]) -> list[Row]:
        return [r for r in rows if r["sample_id"] in needed]

    rows_a, rows_b = in_scope(rows_a), in_scope(rows_b)
    try:
        agreement = agr.compute_agreement(rows_a, rows_b)
    except agr.SheetError as exc:
        raise ConversionRefused([str(exc)]) from exc
    resolutions = _resolutions(log, agreement["disagreements"], problems)
    side_a, side_b, side_c = _Side.build(rows_a), _Side.build(rows_b), _Side.build(in_scope(rows_c))
    builder = _Builder(side_a, side_b, side_c, truths, resolutions, problems, ids)
    builder.validate_all()
    if problems:
        raise ConversionRefused(problems)
    meta_reasons, people = _meta_reasons(meta, ids)
    derived = Derived(agreement=agreement, annotator_ids=ids, log_rows=len(log))
    derived.resolved_by = sorted({row["resolved_by"] for row in log if row["resolved_by"]})
    derived.resolved_at = max((row["resolved_at"] for row in log if row["resolved_at"]), default="")
    order: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for side in (side_a, side_b):
        for zone_key in side.zones:
            sid = next(row["sample_id"] for row in side.zones[zone_key])
            if zone_key not in order[sid]:
                order[sid].append(zone_key)
    for sid in sorted(needed):
        sample = copy.deepcopy(samples[sid])
        zones = [zone for zone_key in order[sid] if (zone := builder.zone(zone_key)) is not None]
        reasons = _completeness(side_a, side_b, {sample["document_id"]}, ids[0])
        reasons += _completeness(side_b, side_a, {sample["document_id"]}, ids[1])
        reasons = sorted(set(reasons))
        derived.sheet_incomplete[sid] = list(reasons)
        reasons += meta_reasons
        derived.zones[sid] = zones
        derived.complete[sid] = not reasons
        derived.pending_reasons[sid] = reasons
        first = people[ids[0]]
        sample["zones"] = zones
        sample["multi_zone"] = len(zones) > 1
        sample["annotator"] = {
            "id": first["id"], "kind": first["kind"] or "unknown",
            "independent_human_review": "done" if not reasons else "pending",
        }
        sample["annotated_at"] = first["annotated_at"]
        sample["annotation_meta"] = {
            "annotators": {"first": people[ids[0]], "second": people[ids[1]]},
            "adjudicated_by": derived.resolved_by,
            "adjudicated_at": derived.resolved_at or None,
            "pending_reasons": reasons,
            "complete": not reasons,
        }
        derived.samples[sid] = sample
    if problems:
        raise ConversionRefused(problems)
    return derived


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_manifest(
    derived: Derived, skeleton: Mapping[str, Any], files: Mapping[str, Path], output: Path, meta: Mapping[str, Any] | None,
    skeleton_dir: Path | None = None,
) -> dict[str, Any]:
    """Manifest z rozstrzygniętymi próbkami i blokiem ``second_annotation`` (ścieżki względem katalogu manifestu).

    ``documents[*].path`` szkieletu jest względem katalogu szkieletu; w manifeście wynikowym — względem jego katalogu.
    """
    manifest = copy.deepcopy(dict(skeleton))
    if skeleton_dir is not None:
        for document in manifest.get("documents", {}).values():
            absolute = (skeleton_dir / document["path"]).resolve()
            document["path"] = os.path.relpath(absolute, output.parent).replace(os.sep, "/")
    manifest["schema_version"] = MANIFEST_SCHEMA_VERSION
    manifest.pop("freeze", None)
    manifest["samples"] = [derived.samples.get(item["sample_id"], item) for item in skeleton["samples"]]
    second = ((meta or {}).get("annotators") or {}).get(derived.annotator_ids[1]) or {}
    block: dict[str, Any] = {
        "format": BLOCK_FORMAT,
        "annotator": {"id": second.get("id") or derived.annotator_ids[1], "kind": second.get("kind"),
                      "annotated_at": second.get("annotated_at")},
        "adjudicated_by": derived.resolved_by,
        "adjudicated_at": derived.resolved_at or None,
        "sample_ids": sorted(derived.samples),
    }
    for key, path in files.items():
        block[key] = os.path.relpath(path, output.parent).replace(os.sep, "/")
        block[f"{key}_sha256"] = _sha256_file(path)
    manifest["second_annotation"] = block
    return manifest


def convert(args: argparse.Namespace) -> int:
    try:
        skeleton = json.loads(args.skeleton.read_text(encoding="utf-8"))
        meta = json.loads(args.meta.read_text(encoding="utf-8")) if args.meta else None
        first = args.first.read_text(encoding="utf-8")
        second = args.second.read_text(encoding="utf-8")
        log = args.adjudication.read_text(encoding="utf-8")
        resolution = args.resolution_sheet.read_text(encoding="utf-8") if args.resolution_sheet else ""
    except (OSError, json.JSONDecodeError) as exc:
        print(f"błąd wejścia: {exc}", file=sys.stderr)
        return 2
    output = args.output.resolve()
    try:
        derived = derive(first, second, log, resolution, skeleton, args.skeleton.resolve().parent, meta)
    except ConversionRefused as exc:
        print(f"odmowa konwersji ({len(exc.problems)} problemów):", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    files = {"first_sheet": args.first.resolve(), "second_sheet": args.second.resolve(),
             "adjudication_log": args.adjudication.resolve()}
    if args.resolution_sheet:
        files["resolution_sheet"] = args.resolution_sheet.resolve()
    report_path = output.parent / AGREEMENT_REPORT_NAME
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(derived.agreement, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    files["agreement_report"] = report_path
    manifest = build_manifest(derived, skeleton, files, output, meta, args.skeleton.resolve().parent)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    done = sum(derived.complete.values())
    print(f"manifest: {output} ({len(derived.samples)} próbek, independent_human_review: done {done}, pending {len(derived.samples) - done})")
    print(f"raport zgodności A/B: {report_path} (rozbieżności: {len(derived.agreement['disagreements'])}, rozstrzygnięć: {derived.log_rows})")
    for sid, reasons in sorted(derived.pending_reasons.items()):
        for reason in reasons:
            print(f"  pending {sid}: {reason}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skeleton", type=Path, required=True,
                        help="szkielet manifestu (documents, samples bez stref); ścieżki dokumentów względem jego katalogu")
    parser.add_argument("--first", type=Path, required=True, help="arkusz anotacji A (CSV)")
    parser.add_argument("--second", type=Path, required=True, help="arkusz anotacji B (CSV)")
    parser.add_argument("--adjudication", type=Path, required=True, help="dziennik rozstrzygnięć C (CSV)")
    parser.add_argument("--resolution-sheet", type=Path, help="arkusz osoby rozstrzygającej dla rozstrzygnięć `other`")
    parser.add_argument("--meta", type=Path, help="JSON: {\"annotators\": {\"A\": {id, kind, annotated_at}, \"B\": {...}}}")
    parser.add_argument("--output", type=Path, required=True, help="manifest wynikowy (agreement_report.json powstaje obok)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    return convert(build_parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
