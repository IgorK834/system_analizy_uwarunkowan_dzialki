#!/usr/bin/env python3
"""Zgodność dwóch anotatorów zbioru ślepego v2 (MP-01) na arkuszu CSV z pełnymi statusami braku wartości.

Wejście: dwa arkusze CSV w układzie `docs/evaluation/templates/mpzp_blind_annotation_sheet.csv`
(jeden wiersz = jedna wartość albo jedno stwierdzenie braku wartości dla pary strefa × parametr).
Skrypt niczego nie rozstrzyga i nie ocenia silnika; liczy zgodność i wypisuje każdą rozbieżność.
Jest to uzupełnienie `mpzp_annotation_agreement.py` (który działa na manifeście JSON i zna tylko
wartości wymagane), bo MP-01 wprowadza statusy `not_stated_in_text`, `on_drawing`, `unresolved`,
`not_checked`, warunki i ustalenia opisowe.

Jednostka: (dokument, strefa, parametr katalogu). Miary (progi z MP-01):

* **obecność parametru** — para „ma wartość” = status `stated`. Kappa Cohena (próg ≥ 0,8);
* **status** — kappa Cohena na pięciu statusach (informacyjnie: czy anotatorzy zgadzają się co do POWODU braku);
* **wartość** — zgodność dokładna zbiorów wartości w parach, w których obaj podali wartość (próg ≥ 0,95);
* **zakres** i **warunek** — alfa Krippendorffa (nominalna) na jednostkach (para, wartość) obecnych u obu:
  zakres = operator + zastosowanie + status wymagalności, warunek = rodzaj warunku (próg ≥ 0,8 dla każdej).

Wartość podana tylko przez jedną osobę liczy się jako rozbieżność obecności (nie wchodzi do alfa).
Brak wiersza dla pary oznacza `not_checked` i jest raportowany osobno. Ustalenia opisowe
(`descriptive:*`) mają raport obecności bez progu. Nie ma zaokrąglania w górę: wynik podaje liczniki.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

CATALOG = (
    "max_building_height_m", "min_intensity", "max_intensity", "max_building_coverage_percent",
    "min_biologically_active_percent", "roof_angle_min_deg", "roof_angle_max_deg", "max_storeys", "setback_m",
)
DESCRIPTIVE_PREFIX = "descriptive:"
DESCRIPTIVE_KINDS = ("primary_use", "prohibition", "permission", "requirement")
STATUSES = ("stated", "not_stated_in_text", "on_drawing", "unresolved", "not_checked")
CONDITION_TYPES = (
    "none", "roof_type", "building_type", "plot_area", "part_of_zone", "existing_vs_new", "distance", "other",
)
OPERATORS = ("max", "min", "range_lower", "range_upper", "exact")
THRESHOLDS = {"presence_kappa": 0.8, "exact_value": 0.95, "scope_alpha": 0.8, "condition_alpha": 0.8}
PRECISION = 6
SHEET_COLUMNS = (
    "annotator_id", "document_id", "sample_id", "parcel_id", "zone_symbol", "scope_strategy", "parameter",
    "value_status", "operator", "raw_value", "normalized_value", "unit", "normalization", "condition_type",
    "condition_text", "status", "applicability", "evidence", "anchor", "page", "ambiguity_kind", "note",
)
ADJUDICATION_COLUMNS = (
    "document_id", "zone_symbol", "parameter", "type", "annotator_a", "annotator_b",
    "resolution", "resolved_by", "rationale", "resolved_at",
)

Key = tuple[str, str, str]


class SheetError(ValueError):
    """Arkusz jest wewnętrznie sprzeczny albo ma nieznaną wartość słownikową."""


def read_sheet(text: str, label: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in ("document_id", "zone_symbol", "parameter", "value_status") if c not in (reader.fieldnames or [])]
    if missing:
        raise SheetError(f"{label}: brak kolumn {missing}")
    rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]
    ids = {row.get("annotator_id", "") for row in rows}
    if len(ids) > 1:
        raise SheetError(f"{label}: arkusz musi mieć jednego anotatora, jest: {sorted(ids)}")
    for number, row in enumerate(rows, start=2):
        where = f"{label}, wiersz {number}"
        if row["value_status"] not in STATUSES:
            raise SheetError(f"{where}: value_status '{row['value_status']}' spoza {STATUSES}")
        parameter = row["parameter"]
        descriptive = parameter.startswith(DESCRIPTIVE_PREFIX)
        if parameter not in CATALOG and not (descriptive and parameter[len(DESCRIPTIVE_PREFIX):] in DESCRIPTIVE_KINDS):
            raise SheetError(f"{where}: nieznany parametr '{parameter}'")
        if row["value_status"] == "stated" and not descriptive:
            if not row.get("normalized_value"):
                raise SheetError(f"{where}: status stated wymaga normalized_value")
            if row.get("operator") not in OPERATORS:
                raise SheetError(f"{where}: operator '{row.get('operator', '')}' spoza {OPERATORS}")
        if row["value_status"] != "stated" and row.get("normalized_value"):
            raise SheetError(f"{where}: wartość przy statusie {row['value_status']}")
        if row.get("condition_type") and row["condition_type"] not in CONDITION_TYPES:
            raise SheetError(f"{where}: condition_type '{row['condition_type']}' spoza {CONDITION_TYPES}")
    return rows


def group(rows: Sequence[Mapping[str, str]]) -> dict[Key, list[Mapping[str, str]]]:
    grouped: dict[Key, list[Mapping[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[(row["document_id"], row["zone_symbol"], row["parameter"])].append(row)
    return grouped


def pair_status(rows: Sequence[Mapping[str, str]] | None, key: Key) -> str:
    """Status pary: `stated`, jeśli jest wartość; inaczej jedyny status braku; brak wierszy = `not_checked`."""
    if not rows:
        return "not_checked"
    statuses = {row["value_status"] for row in rows}
    if "stated" in statuses:
        if statuses != {"stated"}:
            raise SheetError(f"{key}: wartość i brak wartości w tej samej parze")
        return "stated"
    if len(statuses) > 1:
        raise SheetError(f"{key}: sprzeczne statusy braku {sorted(statuses)}")
    return next(iter(statuses))


def values_of(rows: Sequence[Mapping[str, str]]) -> dict[float, Mapping[str, str]]:
    result: dict[float, Mapping[str, str]] = {}
    for row in rows:
        value = round(float(row["normalized_value"].replace(",", ".")), PRECISION)
        if value in result:
            raise SheetError(f"powtórzona wartość {value:g} w parze {row['document_id']}/{row['zone_symbol']}/{row['parameter']}")
        result[value] = row
    return result


def cohen_kappa(pairs: Sequence[tuple[str, str]]) -> float | None:
    """Kappa Cohena dla dwóch ocen nominalnych; `None`, gdy brak danych albo zgodność losowa jest pełna."""
    total = len(pairs)
    if not total:
        return None
    observed = sum(1 for a, b in pairs if a == b) / total
    count_a, count_b = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(count_a[c] * count_b[c] for c in set(count_a) | set(count_b)) / (total * total)
    if expected >= 1.0:
        return None
    return (observed - expected) / (1 - expected)


def krippendorff_alpha_nominal(pairs: Sequence[tuple[str, str]]) -> float | None:
    """Alfa Krippendorffa (nominalna) dla dwóch kodujących, bez braków; `None` bez wariancji lub danych."""
    units = len(pairs)
    if not units:
        return None
    marginals: Counter[str] = Counter()
    disagreements = 0
    for a, b in pairs:
        marginals[a] += 1
        marginals[b] += 1
        disagreements += a != b
    n = 2 * units
    observed = 2 * disagreements / n  # uporządkowane pary niezgodne / n
    cross = n * n - sum(count * count for count in marginals.values())
    expected = cross / (n * (n - 1))
    if expected == 0:
        return None
    return 1 - observed / expected


def _ratio(numerator: int, denominator: int) -> dict[str, Any]:
    return {"value": numerator / denominator if denominator else None, "numerator": numerator, "denominator": denominator}


def compute_agreement(first: Sequence[Mapping[str, str]], second: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    docs_a, docs_b = {r["document_id"] for r in first}, {r["document_id"] for r in second}
    shared = sorted(docs_a & docs_b)
    grouped_a, grouped_b = group(first), group(second)

    def in_scope(key: Key) -> bool:
        return key[0] in shared

    zones: dict[str, set[str]] = defaultdict(set)
    zone_sides: dict[tuple[str, str], set[str]] = defaultdict(set)
    for side, grouped in (("a", grouped_a), ("b", grouped_b)):
        for key in grouped:
            if in_scope(key):
                zones[key[0]].add(key[1])
                zone_sides[(key[0], key[1])].add(side)

    disagreements: list[dict[str, str]] = []
    presence_pairs: list[tuple[str, str]] = []
    status_pairs: list[tuple[str, str]] = []
    exact_num = exact_den = 0
    scope_pairs: list[tuple[str, str]] = []
    condition_pairs: list[tuple[str, str]] = []
    not_checked = 0

    for doc in shared:
        for zone in sorted(zones[doc]):
            if len(zone_sides[(doc, zone)]) == 1:
                only = "a" if "a" in zone_sides[(doc, zone)] else "b"
                disagreements.append(_issue(doc, zone, "*", "zone_only_one", f"{only} only", "-"))
            for parameter in CATALOG:
                key = (doc, zone, parameter)
                rows_a, rows_b = grouped_a.get(key), grouped_b.get(key)
                status_a, status_b = pair_status(rows_a, key), pair_status(rows_b, key)
                not_checked += (status_a == "not_checked") + (status_b == "not_checked")
                status_pairs.append((status_a, status_b))
                presence_pairs.append(("stated" if status_a == "stated" else "other", "stated" if status_b == "stated" else "other"))
                if (status_a == "stated") != (status_b == "stated"):
                    disagreements.append(_issue(doc, zone, parameter, "presence", _describe(rows_a), _describe(rows_b)))
                    continue
                if status_a != "stated":
                    if status_a != status_b:
                        disagreements.append(_issue(doc, zone, parameter, "status", status_a, status_b))
                    continue
                values_a, values_b = values_of(rows_a or []), values_of(rows_b or [])
                exact_den += 1
                if set(values_a) == set(values_b):
                    exact_num += 1
                else:
                    disagreements.append(_issue(doc, zone, parameter, "value", _describe(rows_a), _describe(rows_b)))
                for value in sorted(set(values_a) & set(values_b)):
                    a, b = values_a[value], values_b[value]
                    label_a, label_b = _scope(a), _scope(b)
                    scope_pairs.append((label_a, label_b))
                    cond_a, cond_b = a.get("condition_type") or "none", b.get("condition_type") or "none"
                    condition_pairs.append((cond_a, cond_b))
                    if label_a != label_b:
                        disagreements.append(_issue(doc, zone, parameter, "scope", f"{value:g}: {label_a}", f"{value:g}: {label_b}"))
                    if cond_a != cond_b:
                        disagreements.append(_issue(doc, zone, parameter, "condition", f"{value:g}: {cond_a}", f"{value:g}: {cond_b}"))

    descriptive = _descriptive(grouped_a, grouped_b, shared, zones)
    report: dict[str, Any] = {
        "documents_compared": shared,
        "documents_only_first": sorted(docs_a - docs_b),
        "documents_only_second": sorted(docs_b - docs_a),
        "pairs": len(presence_pairs),
        "pairs_not_checked_by_annotator": not_checked,
        "presence": {
            "agreement": _ratio(sum(1 for a, b in presence_pairs if a == b), len(presence_pairs)),
            "cohen_kappa": cohen_kappa(presence_pairs),
        },
        "status": {
            "agreement": _ratio(sum(1 for a, b in status_pairs if a == b), len(status_pairs)),
            "cohen_kappa": cohen_kappa(status_pairs),
        },
        "exact_value": _ratio(exact_num, exact_den),
        "scope": {"units": len(scope_pairs), "krippendorff_alpha": krippendorff_alpha_nominal(scope_pairs),
                  "observed_agreement": _ratio(sum(1 for a, b in scope_pairs if a == b), len(scope_pairs))},
        "condition": {"units": len(condition_pairs), "krippendorff_alpha": krippendorff_alpha_nominal(condition_pairs),
                      "observed_agreement": _ratio(sum(1 for a, b in condition_pairs if a == b), len(condition_pairs))},
        "descriptive_presence": descriptive,
        "disagreements": sorted(disagreements, key=lambda d: (d["document_id"], d["zone_symbol"], d["parameter"], d["type"])),
    }
    report["verdict"] = verdict(report)
    return report


def _scope(row: Mapping[str, str]) -> str:
    return f"{row.get('operator', '')}|{row.get('applicability') or 'zone_section'}|{row.get('status') or 'required'}"


def _describe(rows: Sequence[Mapping[str, str]] | None) -> str:
    if not rows:
        return "-"
    return "; ".join(sorted(
        (f"{round(float(r['normalized_value'].replace(',', '.')), PRECISION):g}" if r["value_status"] == "stated" else r["value_status"])
        for r in rows
    ))


def _issue(doc: str, zone: str, parameter: str, kind: str, a: str, b: str) -> dict[str, str]:
    return {"document_id": doc, "zone_symbol": zone, "parameter": parameter, "type": kind, "annotator_a": a, "annotator_b": b}


def _descriptive(
    grouped_a: Mapping[Key, Sequence[Mapping[str, str]]], grouped_b: Mapping[Key, Sequence[Mapping[str, str]]],
    shared: Sequence[str], zones: Mapping[str, set[str]],
) -> dict[str, Any]:
    pairs = []
    for doc in shared:
        for zone in sorted(zones[doc]):
            for kind in DESCRIPTIVE_KINDS:
                key = (doc, zone, DESCRIPTIVE_PREFIX + kind)
                a = any(r["value_status"] == "stated" for r in grouped_a.get(key, ()))
                b = any(r["value_status"] == "stated" for r in grouped_b.get(key, ()))
                pairs.append(("yes" if a else "no", "yes" if b else "no"))
    return {"agreement": _ratio(sum(1 for a, b in pairs if a == b), len(pairs)), "cohen_kappa": cohen_kappa(pairs),
            "threshold": None}


def verdict(report: Mapping[str, Any]) -> dict[str, Any]:
    """Przejście progów MP-01; `None` oznacza „nie do oceny” (brak danych albo brak wariancji), nie zaliczenie."""

    def check(value: float | None, threshold: float, observed_ok: bool = False) -> bool | None:
        if value is None:
            return True if observed_ok else None
        return value >= threshold

    scope, condition = report["scope"], report["condition"]
    items = {
        "presence_kappa": check(report["presence"]["cohen_kappa"], THRESHOLDS["presence_kappa"],
                                observed_ok=report["presence"]["agreement"]["value"] == 1.0),
        "exact_value": check(report["exact_value"]["value"], THRESHOLDS["exact_value"]),
        "scope_alpha": check(scope["krippendorff_alpha"], THRESHOLDS["scope_alpha"],
                             observed_ok=scope["observed_agreement"]["value"] == 1.0),
        "condition_alpha": check(condition["krippendorff_alpha"], THRESHOLDS["condition_alpha"],
                                 observed_ok=condition["observed_agreement"]["value"] == 1.0),
    }
    return {"thresholds": THRESHOLDS, "passed": items, "all_passed": all(v is True for v in items.values())}


def adjudication_skeleton(disagreements: Sequence[Mapping[str, str]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(ADJUDICATION_COLUMNS), extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for item in disagreements:
        writer.writerow(dict(item))
    return buffer.getvalue()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=Path, required=True)
    parser.add_argument("--second", type=Path, required=True)
    parser.add_argument("--report", type=Path, help="zapisz raport JSON")
    parser.add_argument("--adjudication", type=Path, help="zapisz szkielet dziennika rozstrzygnięć (CSV)")
    parser.add_argument("--check", action="store_true", help="kod wyjścia 1, gdy próg MP-01 nie jest spełniony")
    args = parser.parse_args(argv)
    try:
        report = compute_agreement(
            read_sheet(args.first.read_text(encoding="utf-8"), str(args.first)),
            read_sheet(args.second.read_text(encoding="utf-8"), str(args.second)),
        )
    except (SheetError, OSError) as exc:
        print(f"błąd: {exc}", file=sys.stderr)
        return 2
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.adjudication:
        args.adjudication.write_text(adjudication_skeleton(report["disagreements"]), encoding="utf-8")
    summary = {k: report[k] for k in ("pairs", "presence", "status", "exact_value", "scope", "condition", "verdict")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"rozbieżności: {len(report['disagreements'])}")
    return 1 if args.check and not report["verdict"]["all_passed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
