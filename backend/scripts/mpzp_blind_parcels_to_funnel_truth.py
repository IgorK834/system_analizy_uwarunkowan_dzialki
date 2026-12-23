#!/usr/bin/env python3
"""Arkusz działek zbioru ślepego (MP-01) + rozstrzygnięty manifest -> plik prawdy lejka (`mpzp-parcel-funnel-truth/1`).

Wejście:

* arkusz działek CSV (``docs/evaluation/templates/mpzp_blind_parcels_sheet.csv``): ogniwa „działka”, „uchwała”,
  „symbol” — jeden wiersz = para (działka, strefa); dwa arkusze (A i B) muszą się zgadzać co do działki, dokumentu,
  aktu i symboli, inaczej odmowa (uzgodnienie ogniw „uchwała” i „symbol” jest ręczne, protokół pkt 12);
* rozstrzygnięty manifest z ``mpzp_blind_sheets_to_manifest.py`` — z niego pochodzą gmina, sekcja strefy (zakres stron
  cytatów), oczekiwane wartości z cytatami i ustalenia opisowe;
* opcjonalnie zamrożone odpowiedzi usług per działka (``--frozen``): w arkuszu ich nie ma, więc bez nich przypadek
  jest w lejku ``not_evaluable`` (``FROZEN_RESPONSE_MISSING``) — to samo robi lejek dla każdej działki bez nagrania.

Kod lejka (``mpzp_parcel_funnel.py``) nie jest zmieniany ani uruchamiany poza sprawdzeniem spójności wyniku jego
własnym ``validate_truth`` (``--no-validate`` je pomija, gdy teksty dokumentów leżą poza katalogiem fixtures).

Znaczenie kolumn i różnice względem formatu lejka: ``backend/tests/fixtures/mpzp_blind_control/README.md`` oraz
``docs/evaluation/mpzp_annotation_protocol.md`` (pkt 12 i 16). Skrót:

* ``act_id`` -> ``truth.resolution_number``: z ``--act-numbers`` (JSON ``{act_id: numer}``), z pola
  ``resolution_number`` dokumentu manifestu albo, w ostateczności, sam ``act_id`` (z ostrzeżeniem);
* ``act_id = BRAK_PLANU`` -> przypadek „brak planu” (``plan_exists: false``);
* ``symbol_source`` i ``act_choice_rationale`` nie mają pola w lejku — zapisane jako dodatkowe pola strefy / prawdy;
* do ``expected`` trafiają tylko wartości ``required`` z zakresem ``zone_section`` oraz ustalenia opisowe rodzajów,
  które parser zwraca (``primary_use``, ``prohibition``, ``permission``); ``requirement``, wartości ``acceptable``,
  klauzule ogólne i statusy braku nie mają odpowiednika w prawdzie lejka.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
FIXTURES_ROOT = BACKEND_DIR / "tests" / "fixtures"
TRUTH_SCHEMA = "mpzp-parcel-funnel-truth/1"
PARCEL_COLUMNS = ("parcel_id", "document_id", "act_id", "zone_symbol", "symbol_source", "act_choice_rationale",
                  "annotator_id", "note")
SYMBOL_SOURCES = ("kimpzp_map", "ru_drawing", "text")
NO_PLAN = "BRAK_PLANU"
# rodzaje ustaleń opisowych, które parser zwraca pod tą nazwą (kontrakt ADR-035); ``requirement`` nie ma odpowiednika
FUNNEL_DESCRIPTIVE = ("primary_use", "prohibition", "permission")
PENDING_GAP = "Arkusz działek nie zawiera zamrożonych odpowiedzi usług (KIMPZP, RU); nagranie nie zostało dołączone."


class TruthRefused(Exception):
    """Konwersja odmówiona; ``problems`` to pełna lista."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems[:5]))
        self.problems = list(problems)


@dataclass
class Conversion:
    truth: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)


def _read_sheet(text: str, label: str, problems: list[str]) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in PARCEL_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        problems.append(f"{label}: brak kolumn {missing}")
        return []
    rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]
    ids = {row["annotator_id"] for row in rows}
    if len(ids) > 1:
        problems.append(f"{label}: arkusz musi mieć jednego anotatora, jest: {sorted(ids)}")
    for number, row in enumerate(rows, start=2):
        row["_where"] = f"{label}, wiersz {number}"
        if not row["parcel_id"]:
            problems.append(f"{row['_where']}: pusty parcel_id")
        if row["act_id"].upper() != NO_PLAN:
            for column in ("document_id", "act_id", "zone_symbol"):
                if not row[column]:
                    problems.append(f"{row['_where']}: pusta kolumna {column}")
            if row["symbol_source"] not in SYMBOL_SOURCES:
                problems.append(f"{row['_where']}: symbol_source '{row['symbol_source']}' spoza {SYMBOL_SOURCES}")
    return rows


def _signature(rows: Sequence[Mapping[str, str]]) -> set[tuple[str, str, str, str]]:
    return {(r["parcel_id"], r["document_id"], r["act_id"], r["zone_symbol"]) for r in rows}


def _zone_index(manifest: Mapping[str, Any]) -> dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]]:
    index: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    for sample in manifest.get("samples") or []:
        for zone in sample.get("zones") or []:
            index[(sample["document_id"], zone["symbol"])] = (sample, zone)
    return index


def _zone_truth(
    parcel: str, symbol: str, source: str, zone: Mapping[str, Any], skipped: dict[str, int], problems: list[str]
) -> dict[str, Any]:
    pages: list[int] = []
    expected: list[dict[str, Any]] = []
    for item in zone.get("annotations") or []:
        if item.get("applicability", "zone_section") != "zone_section":
            skipped["general_clause"] = skipped.get("general_clause", 0) + 1
            continue
        pages.append(int(item["page"]))
        if item.get("status", "required") != "required":
            skipped["acceptable"] = skipped.get("acceptable", 0) + 1
            continue
        expected.append({"name": item["parameter"], "normalized_value": float(item["normalized_value"]),
                         "page": int(item["page"]), "quote": item["evidence"]})
    for item in zone.get("absences") or []:
        if item.get("page") is not None:
            pages.append(int(item["page"]))
        skipped["absence_status"] = skipped.get("absence_status", 0) + 1
    for item in zone.get("descriptive") or []:
        pages.append(int(item["page"]))
        if item["kind"] not in FUNNEL_DESCRIPTIVE:
            skipped[f"descriptive_{item['kind']}"] = skipped.get(f"descriptive_{item['kind']}", 0) + 1
            continue
        expected.append({"name": item["kind"], "normalized_value": None, "page": int(item["page"]), "quote": item["evidence"]})
    if not pages:
        problems.append(f"{parcel}: strefa {symbol} nie ma w manifeście żadnego cytatu ze stroną — nie da się wyznaczyć sekcji")
        pages = [1]
    return {
        "symbol": symbol,
        "section": {"first_page": min(pages), "last_page": max(pages)},
        "expected_reason": None,
        "expected": expected,
        "symbol_source": source,
    }


def build_truth(
    sheet_texts: Sequence[str], manifest: Mapping[str, Any], manifest_dir: Path, fixtures_root: Path = FIXTURES_ROOT,
    *, frozen: Mapping[str, Any] | None = None, as_of: str | None = None, act_numbers: Mapping[str, str] | None = None,
) -> Conversion:
    """Prawda lejka z arkusza(y) działek i manifestu; ``TruthRefused`` z listą problemów, gdy się nie da."""
    problems: list[str] = []
    sheets = [_read_sheet(text, f"arkusz działek {index + 1}", problems) for index, text in enumerate(sheet_texts)]
    if problems:
        raise TruthRefused(problems)
    if not 1 <= len(sheets) <= 2:
        raise TruthRefused(["podaj jeden albo dwa arkusze działek (A, B)"])
    if len(sheets) == 2:
        sig_a, sig_b = _signature(sheets[0]), _signature(sheets[1])
        for item in sorted(sig_a - sig_b):
            problems.append(f"działka/akt/symbol {item} jest tylko w arkuszu 1 — uzgodnij ogniwa „uchwała” i „symbol” w dzienniku")
        for item in sorted(sig_b - sig_a):
            problems.append(f"działka/akt/symbol {item} jest tylko w arkuszu 2 — uzgodnij ogniwa „uchwała” i „symbol” w dzienniku")
    rows = sheets[0]
    by_parcel: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        by_parcel[row["parcel_id"]].append(row)
    documents = manifest.get("documents") or {}
    index = _zone_index(manifest)
    frozen = frozen or {}
    act_numbers = act_numbers or {}
    warnings: list[str] = []
    skipped: dict[str, int] = {}
    used_docs: dict[str, dict[str, Any]] = {}
    urls: dict[str, dict[str, Any]] = {}
    cases: list[dict[str, Any]] = []
    for parcel, parcel_rows in by_parcel.items():
        head = parcel_rows[0]
        case_frozen = dict(frozen.get(parcel) or {})
        if "as_of" not in case_frozen:
            if not as_of:
                problems.append(f"{parcel}: brak daty oceny — podaj --as-of albo frozen[{parcel}].as_of")
            case_frozen["as_of"] = as_of or ""
        if not case_frozen.get("kimpzp") and not case_frozen.get("ru"):
            case_frozen.setdefault("gap", PENDING_GAP)
        if head["act_id"].upper() == NO_PLAN:
            doc = documents.get(head["document_id"]) if head["document_id"] else None
            cases.append({
                "case_id": f"blind-{parcel}", "parcel_identifier": parcel,
                "municipality": (doc or {}).get("gmina") or "",
                # „brak planu” nie ma próbki w manifeście: przeglądem są dwa zgodne arkusze działek (A i B)
                "annotation": {"annotator": "+".join(sorted({r["annotator_id"] for s in sheets for r in s})),
                               "independent_human_review": "completed" if len(sheets) == 2 else "pending",
                               "basis": "Działka bez planu (BRAK_PLANU) według "
                               + ("obu arkuszy działek." if len(sheets) == 2 else "jednego arkusza działek.")},
                "frozen": case_frozen,
                "truth": {"status": "complete", "plan_exists": False},
            })
            continue
        acts = {r["act_id"] for r in parcel_rows}
        docs = {r["document_id"] for r in parcel_rows}
        if len(acts) > 1 or len(docs) > 1:
            problems.append(f"{parcel}: wiersze działki wskazują różne akty {sorted(acts)} albo dokumenty {sorted(docs)}")
            continue
        doc_id = head["document_id"]
        document = documents.get(doc_id)
        if document is None:
            problems.append(f"{parcel}: dokument {doc_id} nie występuje w manifeście")
            continue
        directory = os.path.relpath((manifest_dir / document["path"]).resolve(), fixtures_root.resolve()).replace(os.sep, "/")
        if directory.startswith(".."):
            problems.append(f"{parcel}: tekst dokumentu {doc_id} leży poza katalogiem fixtures lejka ({fixtures_root})")
        used_docs[doc_id] = {"directory": directory}
        if document.get("url"):
            urls[document["url"]] = {"document": doc_id}
        act = head["act_id"]
        number = act_numbers.get(act) or document.get("resolution_number")
        if not number:
            number = act
            warnings.append(f"{parcel}: brak numeru uchwały dla act_id {act} (--act-numbers / resolution_number) — użyto act_id")
        zones: list[dict[str, Any]] = []
        samples_done: list[bool] = []
        for row in parcel_rows:
            found = index.get((doc_id, row["zone_symbol"]))
            if found is None:
                problems.append(f"{row['_where']}: strefa {row['zone_symbol']} dokumentu {doc_id} nie występuje w manifeście")
                continue
            sample, zone = found
            if zone.get("parcel_ids") and parcel not in zone["parcel_ids"]:
                problems.append(f"{row['_where']}: działka {parcel} nie jest wskazana w anotacji strefy {row['zone_symbol']} (parcel_ids)")
            who = sample.get("annotator") or {}
            samples_done.append(who.get("independent_human_review") == "done")
            zones.append(_zone_truth(parcel, row["zone_symbol"], row["symbol_source"], zone, skipped, problems))
        completed = bool(samples_done) and all(samples_done) and len(sheets) == 2
        rationale = "; ".join(sorted({r["act_choice_rationale"] for r in parcel_rows if r["act_choice_rationale"]}))
        basis = (
            "Zbiór ślepy v2 (MP-01): akt i symbole z arkusza działek, wartości z rozstrzygniętej anotacji dwóch osób."
            if completed else
            "Zbiór ślepy v2 (MP-01), przegląd niepełny: "
            + ("brak drugiego arkusza działek; " if len(sheets) < 2 else "")
            + ("anotacja wartości nie jest oznaczona jako done." if not all(samples_done) else "")
        ).strip()
        cases.append({
            "case_id": f"blind-{parcel}", "parcel_identifier": parcel, "municipality": document.get("gmina") or "",
            "annotation": {"annotator": "+".join(sorted({r["annotator_id"] for s in sheets for r in s})),
                           "independent_human_review": "completed" if completed else "pending", "basis": basis},
            "frozen": case_frozen,
            "truth": {"status": "complete", "plan_exists": True, "resolution_number": number, "document": doc_id,
                      "act_choice_rationale": rationale or None, "zones": zones},
        })
    if problems:
        raise TruthRefused(problems)
    truth = {
        "schema": TRUTH_SCHEMA,
        "dataset": "mpzp-blind",
        "description": (
            "Prawda lejka ze zbioru ślepego v2 (MP-01), zbudowana z arkusza działek i rozstrzygniętego manifestu "
            "przez mpzp_blind_parcels_to_funnel_truth.py."
        ),
        "documents": used_docs,
        "document_urls": urls,
        "cases": cases,
    }
    return Conversion(truth, warnings, skipped)


def validate_with_funnel(truth: Mapping[str, Any], fixtures_root: Path) -> list[str]:
    """Spójność prawdy sprawdzona kodem lejka (tylko odczyt: ``validate_truth``)."""
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from scripts import mpzp_parcel_funnel as funnel  # noqa: PLC0415

    return list(funnel.validate_truth(truth, funnel.FixtureReader(fixtures_root)))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--parcels", type=Path, nargs="+", required=True, help="arkusz działek (jeden albo dwa: A i B)")
    parser.add_argument("--manifest", type=Path, required=True, help="rozstrzygnięty manifest (z mpzp_blind_sheets_to_manifest)")
    parser.add_argument("--fixtures-root", type=Path, default=FIXTURES_ROOT,
                        help="katalog fixtures lejka; ścieżki dokumentów w wyniku są względem niego")
    parser.add_argument("--frozen", type=Path, help="JSON {parcel_id: frozen} (as_of, parcel, kimpzp, ru, channels_complete, gap)")
    parser.add_argument("--as-of", help="data oceny statusu aktów (ISO), gdy --frozen jej nie podaje")
    parser.add_argument("--act-numbers", type=Path, help="JSON {act_id: numer uchwały}")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--no-validate", action="store_true", help="nie sprawdzaj wyniku kodem lejka (teksty poza fixtures)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.as_of:
            date.fromisoformat(args.as_of)
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        texts = [path.read_text(encoding="utf-8") for path in args.parcels]
        frozen = json.loads(args.frozen.read_text(encoding="utf-8")) if args.frozen else None
        acts = json.loads(args.act_numbers.read_text(encoding="utf-8")) if args.act_numbers else None
    except (OSError, ValueError) as exc:
        print(f"błąd wejścia: {exc}", file=sys.stderr)
        return 2
    try:
        result = build_truth(texts, manifest, args.manifest.resolve().parent, args.fixtures_root,
                             frozen=frozen, as_of=args.as_of, act_numbers=acts)
        problems = [] if args.no_validate else validate_with_funnel(result.truth, args.fixtures_root)
        if problems:
            raise TruthRefused([f"walidacja lejka: {item}" for item in problems])
    except TruthRefused as exc:
        print(f"odmowa konwersji ({len(exc.problems)} problemów):", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result.truth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cases = result.truth["cases"]
    print(f"prawda lejka: {args.output} ({len(cases)} przypadków, przegląd completed: "
          f"{sum(c['annotation']['independent_human_review'] == 'completed' for c in cases)})")
    for warning in result.warnings:
        print(f"  ostrzeżenie: {warning}")
    for name, count in sorted(result.skipped.items()):
        print(f"  pominięto (brak odpowiednika w lejku): {name} × {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
