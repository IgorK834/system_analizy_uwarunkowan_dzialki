#!/usr/bin/env python3
"""Materiały drugiej sesji ground truth (20% korpusu 2.0) i obliczenie zgodności, AU-608.

``sample``     losuje (z jawnym ziarnem, warstwowo) ``ceil(0,2·N)`` przypadków i zapisuje pusty arkusz CSV. Arkusz
               nie zawiera wartości oczekiwanych.
``agreement``  porównuje WYPEŁNIONY arkusz z manifestem. Odmawia (kod 2), gdy arkusz jest pusty, niepełny albo osoba
               nie potwierdziła, że nie widziała wartości oczekiwanych.

Drugiej sesji nie wolno wykonać modelem, który wyznaczył wartości pierwszej: zgodność z samym sobą niczego nie mówi.
"""

from __future__ import annotations

import argparse
import csv
import math
import random
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from reference_corpus_matrix import CORPUS_DIR, case_facts  # noqa: E402
from tests.parcel_fixtures_config import read_corpus_manifest  # noqa: E402

SEED = 20261222
FRACTION = 0.2
SHEET = BACKEND_DIR.parent / "docs/evaluation/second_session/sheet.csv"
COLUMNS = ("case_id", "parcel_identifier", "metric", "unit", "allowed_values", "value", "notes")
# Kolejność warstw: próba musi zawierać po co najmniej jednym przypadku z każdej, a resztę dopełnia losowanie.
STRATA = (
    "extension", "base", "municipality_pog_binding", "municipality_pog_project", "municipality_pog_not_listed",
    "flood_intersection", "nature_intersection", "parcel_over_20ha", "vertices_100plus", "pog_zones_multiple",
    "mpzp_discovery", "mpzp_vector", "audit_parcel",
)
# Tolerancje ustalone przed drugą sesją (protokół §5: ręczny odczyt).
NUMERIC_TOLERANCE = {"geometry.area": 1.0, "geometry.perimeter": 0.5, "terrain.relief": 0.1}
RELATIONS = "none | intersection | boundary | unknown"
METRICS = (
    ("geometry.area", "m2", "liczba albo unknown"),
    ("geometry.perimeter", "m", "liczba albo unknown"),
    ("pog.legal_status", "-", "legal_force | project | in_progress | unknown"),
    ("pog.zone_symbols", "-", "symbole po średniku (np. SJ;SW) albo unknown"),
    ("ouz.relation", "-", "inside | outside | partial | boundary | unknown"),
    ("mpzp.plan_numbers", "-", "numery uchwał po średniku albo unknown"),
    ("flood.relation", "-", "none | intersection | boundary | intersection_and_boundary | unknown"),
    ("nature.relation", "-", RELATIONS),
    ("terrain.relief", "m", "liczba (Hmax − Hmin) albo unknown"),
)
SESSION_ROWS = (
    ("session.observer", "imię i nazwisko albo inicjały"),
    ("session.observed_on", "data RRRR-MM-DD"),
    ("session.tool", "narzędzie z wersją, np. QGIS 3.44.8"),
    ("session.has_not_seen_expected", "tak | nie"),
)


class SheetError(ValueError):
    """Arkusz nie nadaje się do obliczenia zgodności."""


def select(manifest: dict, seed: int = SEED) -> list[str]:
    facts = case_facts(manifest)
    for item in facts:
        item["tags"].add("extension" if item["extension"] else "base")
    size = math.ceil(FRACTION * len(facts))
    order = sorted(facts, key=lambda item: item["case"]["case_id"])
    random.Random(seed).shuffle(order)
    chosen: list[dict] = []
    for stratum in STRATA:
        if len(chosen) >= size or any(stratum in item["tags"] for item in chosen):
            continue
        match = next((item for item in order if stratum in item["tags"]), None)
        if match is not None:
            chosen.append(match)
    chosen.extend([item for item in order if item not in chosen][: size - len(chosen)])
    return sorted(item["case"]["case_id"] for item in chosen)


def sheet_rows(manifest: dict, case_ids: list[str]) -> list[dict[str, str]]:
    identifiers = {case["case_id"]: case["parcel_identifier"] for case in manifest["cases"]}
    rows = [dict.fromkeys(COLUMNS, "") | {"metric": metric, "unit": "-", "allowed_values": allowed}
            for metric, allowed in SESSION_ROWS]
    for case_id in case_ids:
        rows.extend(
            dict.fromkeys(COLUMNS, "") | {"case_id": case_id, "parcel_identifier": identifiers[case_id],
                                          "metric": metric, "unit": unit, "allowed_values": allowed}
            for metric, unit, allowed in METRICS)
    return rows


def write_sheet(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def expected_value(case: dict, metric: str) -> object:
    """Wartość pierwszej sesji: liczba, tekst, zbiór albo ``None`` (nieustalona)."""
    section, field = metric.split(".", 1)
    values = case["expected"][section]["values"]
    if metric == "pog.zone_symbols":
        return frozenset(zone["symbol"]["value"] for zone in values["zones"]) or None
    if metric == "mpzp.plan_numbers":
        numbers = [act["plan_id"]["value"] for act in values.get("acts", [])] or [values["plan_id"]["value"]]
        return frozenset(number for number in numbers if number) or None
    value = values[field]["value"]
    return None if value == "unknown" else value


def parse_value(metric: str, allowed: str, raw: str) -> object:
    text = raw.strip()
    if text.casefold() == "unknown":
        return None
    if metric in NUMERIC_TOLERANCE:
        try:
            number = float(text.replace(",", "."))
        except ValueError as exc:
            raise SheetError(f"{metric}: „{raw}” nie jest liczbą.") from exc
        if not math.isfinite(number):
            raise SheetError(f"{metric}: „{raw}” nie jest skończoną liczbą.")
        return number
    if metric in {"pog.zone_symbols", "mpzp.plan_numbers"}:
        parts = frozenset(part.strip() for part in text.split(";") if part.strip())
        if not parts:
            raise SheetError(f"{metric}: brak elementów listy.")
        return parts
    options = {option.strip() for option in allowed.split("|")}
    if text not in options:
        raise SheetError(f"{metric}: „{raw}” spoza listy {sorted(options)}.")
    return text


def agreement(manifest: dict, rows: list[dict[str, str]], case_ids: list[str]) -> dict:
    """Zgodność arkusza z wartościami pierwszej sesji; ``SheetError``, gdy arkusz jest niepełny albo niezgodny z próbą."""
    session = {row["metric"]: (row.get("value") or "").strip() for row in rows if not row["case_id"]}
    for metric, _ in SESSION_ROWS:
        if not session.get(metric):
            raise SheetError(f"Brak wartości {metric} — arkusz niewypełniony.")
    if session["session.has_not_seen_expected"].casefold() != "tak":
        raise SheetError("Osoba widziała wartości oczekiwane: to nie jest niezależna druga sesja.")
    answers = {(row["case_id"], row["metric"]): row for row in rows if row["case_id"]}
    wanted = {(case_id, metric) for case_id in case_ids for metric, _, _ in METRICS}
    if set(answers) != wanted:
        raise SheetError(f"Wiersze arkusza nie odpowiadają próbie (brakuje {len(wanted - set(answers))}, "
                         f"nadmiarowych {len(set(answers) - wanted)}).")
    blank = sorted(key for key, row in answers.items() if not (row.get("value") or "").strip())
    if blank:
        raise SheetError(f"Puste odpowiedzi: {len(blank)} (pierwsza: {blank[0]}). Wpisz wartość albo unknown.")
    cases = {case["case_id"]: case for case in manifest["cases"]}
    allowed = {metric: options for metric, _, options in METRICS}
    result: dict = {"compared": 0, "agreed": 0, "both_unknown": 0, "disagreements": [], "by_metric": {}}
    for case_id, metric in sorted(answers):
        human = parse_value(metric, allowed[metric], answers[(case_id, metric)]["value"])
        expected = expected_value(cases[case_id], metric)
        if human is None and expected is None:
            result["both_unknown"] += 1
            continue
        if human is None or expected is None:
            same = False
        elif metric in NUMERIC_TOLERANCE:
            same = abs(float(human) - float(expected)) <= NUMERIC_TOLERANCE[metric]
        else:
            same = human == expected
        bucket = result["by_metric"].setdefault(metric, {"compared": 0, "agreed": 0})
        bucket["compared"] += 1
        bucket["agreed"] += same
        result["compared"] += 1
        result["agreed"] += same
        if not same:
            def show(value: object) -> object:
                return sorted(value) if isinstance(value, frozenset) else value
            result["disagreements"].append(
                {"case_id": case_id, "metric": metric, "first": show(expected), "second": show(human)})
    result["ratio"] = result["agreed"] / result["compared"] if result["compared"] else None
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("sample", "agreement"))
    parser.add_argument("--sheet", type=Path, default=SHEET)
    parser.add_argument("--threshold", type=float, help="Próg zgodności (0–1) ustalony przez właściciela.")
    args = parser.parse_args(argv)
    manifest = read_corpus_manifest(CORPUS_DIR / "manifest_v2.json")
    case_ids = select(manifest)
    if args.command == "sample":
        if args.sheet.exists():
            print(f"{args.sheet} już istnieje; nie nadpisuję (może zawierać odpowiedzi).", file=sys.stderr)
            return 2
        write_sheet(args.sheet, sheet_rows(manifest, case_ids))
        print(f"{len(case_ids)} przypadków -> {args.sheet}")
        return 0
    try:
        with args.sheet.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        result = agreement(manifest, rows, case_ids)
    except (OSError, KeyError, SheetError) as error:
        print(f"Nie obliczono zgodności: {error}", file=sys.stderr)
        return 2
    ratio = "n/d" if result["ratio"] is None else f"{result['ratio']:.3f}"
    print(f"Zgodność: {result['agreed']}/{result['compared']} = {ratio}; obie strony unknown: {result['both_unknown']}")
    for metric, counts in sorted(result["by_metric"].items()):
        print(f"  {metric}: {counts['agreed']}/{counts['compared']}")
    for item in result["disagreements"]:
        print(f"  ROZBIEŻNOŚĆ {item['case_id']} {item['metric']}: pierwsza={item['first']} druga={item['second']}")
    if args.threshold is None:
        print("Próg akceptacji: NIEUSTALONY (otwarta decyzja właściciela; propozycja: ≥ 0.90 ogółem i 1.00 dla "
              "flood.relation oraz nature.relation).")
        return 0
    passed = result["ratio"] is not None and result["ratio"] >= args.threshold
    print(f"Próg {args.threshold:.3f}: {'SPEŁNIONY' if passed else 'NIESPEŁNIONY'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
