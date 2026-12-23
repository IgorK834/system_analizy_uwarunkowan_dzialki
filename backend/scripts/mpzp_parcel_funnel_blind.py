"""Rygor zbioru ślepego dla lejka „od działki” (MP-02, issue 371).

Ewaluator odmawia pracy na prawdzie niekompletnej albo nieprzejrzanej i nie pozwala oglądać pojedynczych błędów przed
zamrożeniem raportu: jeden bieg zapisuje raport zbiorczy, szczegóły przypadków (poza repozytorium) i zapis zamrożenia z
ich skrótami (protokół anotacji, pkt 17). Instrukcja uruchomienia: ``docs/evaluation/mpzp_parcel_funnel_blind_run.md``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.mpzp_parcel_funnel import (
    BACKEND_DIR,
    BLIND_DATASET,
    PARSER_MODES,
    FixtureReader,
    canonical_json,
    render_markdown,
    sha256_hex,
    validate_truth,
)

_NOT_HUMAN = ("pending_human", "hand_computed_control")
_CASE_DETAIL_KEYS = ("cases", "observed_only", "by_municipality")
REPORT_JSON, REPORT_MD, FREEZE_JSON, DETAILS_JSON = "report.json", "report.md", "freeze.json", "details.json"


class BlindRefused(Exception):
    """Odmowa biegu na zbiorze ślepym; ``problems`` to pełna lista."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems[:5]))
        self.problems = problems


def blind_problems(truth: Mapping[str, Any], reader: FixtureReader) -> list[str]:
    """Wszystko, czego brakuje, by prawda nadawała się na raport zbioru ślepego (pusta lista = można mierzyć)."""
    problems = [f"spójność: {item}" for item in validate_truth(truth, reader)]
    if truth.get("dataset") != BLIND_DATASET:
        problems.append(
            f"brak oznaczenia \"dataset\": \"{BLIND_DATASET}\" — plik ma powstać z mpzp_blind_parcels_to_funnel_truth.py"
        )
    urls_by_document = {entry.get("document") for entry in (truth.get("document_urls") or {}).values()}
    for case in truth.get("cases") or []:
        case_id = str(case.get("case_id", "?"))
        annotation = case.get("annotation") or {}
        if annotation.get("independent_human_review") != "completed":
            problems.append(f"{case_id}: przegląd niezakończony (independent_human_review != completed)")
        annotators = {item.strip() for item in str(annotation.get("annotator") or "").split("+") if item.strip()}
        if len(annotators) < 2 or annotators & set(_NOT_HUMAN):
            problems.append(f"{case_id}: wymagane dwie różne osoby w polu annotator (A+B)")
        case_truth = case.get("truth") or {}
        if case_truth.get("status") != "complete":
            problems.append(f"{case_id}: prawda niepełna (truth.status != complete)")
        frozen = case.get("frozen") or {}
        for channel in ("kimpzp", "ru"):
            if not frozen.get(channel):
                problems.append(f"{case_id}: brak zamrożonej odpowiedzi usługi „{channel}”")
        if frozen.get("gap"):
            problems.append(f"{case_id}: zapisana luka w zamrożonych danych (frozen.gap)")
        if frozen.get("channels_complete"):
            problems.append(f"{case_id}: channels_complete jest dozwolone tylko w zestawie kontrolnym")
        if case_truth.get("status") == "complete" and case_truth.get("plan_exists") is not False:
            if not str(case.get("municipality") or "").strip():
                problems.append(f"{case_id}: brak gminy (municipality)")
            if case_truth.get("document") not in urls_by_document:
                problems.append(f"{case_id}: żaden adres w document_urls nie prowadzi do dokumentu {case_truth.get('document')!r}")
            zones = case_truth.get("zones") or []
            if zones and not any(zone.get("expected") or zone.get("expected_reason") for zone in zones):
                problems.append(f"{case_id}: żadna strefa nie ma oczekiwanej wartości ani powodu braku")
    return problems


def _inside(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def check_targets(output_dir: Path, details_dir: Path) -> None:
    """Raport nie może być nadpisany, a szczegóły przypadków nie mogą trafić do repozytorium ani obok raportu."""
    output, details = output_dir.resolve(), details_dir.resolve()
    problems: list[str] = []
    for target, name in ((output / REPORT_JSON, "raport"), (output / REPORT_MD, "raport"), (output / FREEZE_JSON, "zapis zamrożenia"),
                         (details / DETAILS_JSON, "plik szczegółów")):
        if target.exists():
            problems.append(f"{name} już istnieje: {target} — zamrożonego wyniku nie nadpisuje się (nowe wydanie = nowy katalog)")
    in_git_tree = any((parent / ".git").exists() for parent in (details, *details.parents))
    if in_git_tree or _inside(details, BACKEND_DIR.resolve()):
        problems.append("--details-dir musi leżeć poza repozytorium (pojedyncze błędy zbioru ślepego, protokół pkt 17.6)")
    if _inside(details, output) or _inside(output, details):
        problems.append("--details-dir i --output-dir muszą być rozłącznymi katalogami")
    if problems:
        raise BlindRefused(problems)


def split_report(report: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Raport zbiorczy (bez niczego per przypadek i per gmina) oraz osobno szczegóły."""
    aggregate = {key: value for key, value in report.items() if key != "results"}
    aggregate["results"] = {}
    details: dict[str, Any] = {"determinism_digest": report["determinism_digest"], "results": {}}
    for mode, result in report["results"].items():
        public = {key: value for key, value in result.items() if key not in _CASE_DETAIL_KEYS}
        public["negatives"] = {key: value for key, value in result["negatives"].items() if key != "rows"}
        aggregate["results"][mode] = public
        details["results"][mode] = {
            **{key: result[key] for key in _CASE_DETAIL_KEYS},
            "negatives": result["negatives"]["rows"],
        }
    return aggregate, details


def freeze_report(report: Mapping[str, Any], output_dir: Path, details_dir: Path) -> dict[str, Any]:
    """Zapisuje raport, szczegóły i zapis zamrożenia; zwraca zapis zamrożenia."""
    aggregate, details = split_report(report)
    files = {
        (output_dir, REPORT_JSON): json.dumps(aggregate, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        (output_dir, REPORT_MD): render_markdown(aggregate) + "\n",
        (details_dir, DETAILS_JSON): json.dumps(details, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
    }
    freeze = {
        "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "determinism_digest": report["determinism_digest"],
        "determinism_runs": report["determinism"]["runs"],
        "truth_sha256": report["truth_sha256"],
        "inputs_sha256": report["inputs_sha256"],
        "modes": list(PARSER_MODES),
        "files_sha256": {name: sha256_hex(text.encode("utf-8")) for (_, name), text in files.items()},
    }
    freeze["freeze_sha256"] = sha256_hex(canonical_json(freeze).encode("utf-8"))
    for (directory, name), text in files.items():
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / name).open("x", encoding="utf-8") as handle:
            handle.write(text)
    with (output_dir / FREEZE_JSON).open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(freeze, ensure_ascii=False, indent=1) + "\n")
    return freeze
