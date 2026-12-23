#!/usr/bin/env python3
"""Ewaluator MPZP „od działki” bez podpowiedzi symboli: lejek pięciu etapów (MP-02).

Przechodzi tor produkcyjny (odkrycie aktu -> wybór aktu -> dokument -> symbol -> sekcja strefy -> wartość)
na ZAMROŻONYCH odpowiedziach usług — bez sieci i bez wywołań modelu (tryby ``legacy`` i ``v3``). Raportuje
dla każdego etapu licznik/mianownik, przedział Wilsona, bootstrap po gminach i kody przyczyn odpadnięcia.

Uruchomienie (z katalogu ``backend``)::

    python -m scripts.evaluate_mpzp_parcel_funnel [--truth PLIK ...] [--mode legacy v3]
        [--repeat 2] [--json WYNIK.json] [--markdown WYNIK.md] [--validate-only] [--case ID ...]
        [--fixtures-root KATALOG]

Zbiór ślepy (tylko ``--blind``; instrukcja: ``docs/evaluation/mpzp_parcel_funnel_blind_run.md``)::

    python -m scripts.evaluate_mpzp_parcel_funnel --blind --truth PRAWDA.json --fixtures-root KATALOG
        --validate-only                              # gotowość danych, bez uruchamiania toru
    python -m scripts.evaluate_mpzp_parcel_funnel --blind --truth PRAWDA.json --fixtures-root KATALOG
        --output-dir RAPORT --details-dir POZA_REPOZYTORIUM

Domyślnie uruchamia zestaw kontrolny (``control.json``) i wpisy z działek ``mpzp_live``
(``truth_live.json``, prawda podstawowa ``pending_human``) — to dane rozwojowe. Kod wyjścia 2 oznacza niezgodność
skrótów determinizmu między kolejnymi biegami, 1 — niespójną prawdę podstawową albo odmowę.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.mpzp_parcel_funnel import (  # noqa: E402
    FIXTURES_ROOT,
    FUNNEL_DIR,
    PARSER_MODES,
    STAGES,
    FixtureReader,
    FunnelError,
    is_blind_truth,
    load_truth,
    render_markdown,
    run_repeated,
    validate_truth,
)
from scripts.mpzp_parcel_funnel_blind import BlindRefused, blind_problems, check_targets, freeze_report  # noqa: E402

DEFAULT_TRUTH = (FUNNEL_DIR / "control.json", FUNNEL_DIR / "truth_live.json")


def _summary_line(label: str, mode: str, result: dict[str, Any]) -> str:
    funnel = result["funnel"]
    parts = [f"{name} {funnel['stages'][name]['k']}/{funnel['stages'][name]['n']}" for name in STAGES]
    end = funnel["end_to_end"]
    return f"[{label} {mode}] " + ", ".join(parts) + f"; cały tor {end['k']}/{end['n']}"


def _run_blind(args: argparse.Namespace) -> int:
    """Bieg zbioru ślepego: tylko liczby zbiorcze na ekranie, raport zamrożony jednym zapisem."""
    problems: list[str] = []
    if args.truth is None or len(args.truth) != 1:
        problems.append("--blind wymaga dokładnie jednego pliku --truth")
    if args.case is not None or args.json or args.markdown:
        problems.append("--blind nie łączy się z --case, --json ani --markdown (to ujawniałoby pojedyncze przypadki)")
    if sorted(set(args.mode)) != sorted(PARSER_MODES):
        problems.append(f"--blind mierzy zawsze oba tryby: {PARSER_MODES}")
    if not args.validate_only:
        if args.repeat < 2:
            problems.append("--blind wymaga co najmniej dwóch biegów (--repeat >= 2)")
        if args.output_dir is None or args.details_dir is None:
            problems.append("--blind wymaga --output-dir i --details-dir")
    if problems:
        raise BlindRefused(problems)
    truth_path = args.truth[0]
    reader = FixtureReader(args.fixtures_root)
    problems = blind_problems(load_truth(truth_path), reader)
    if problems:
        raise BlindRefused(problems)
    if args.validate_only:
        print("[blind] prawda kompletna i przejrzana — można uruchomić pomiar")
        return 0
    check_targets(args.output_dir, args.details_dir)
    report = run_repeated(truth_path, PARSER_MODES, args.repeat, fixtures_root=args.fixtures_root)
    if not report["determinism"]["identical"]:
        print("[blind] biegi RÓŻNE — raportu nie zapisano", file=sys.stderr)
        return 2
    freeze = freeze_report(report, args.output_dir, args.details_dir)
    for mode, result in report["results"].items():
        print(_summary_line("blind", mode, result))
    print(f"[blind] raport zamrożony: {args.output_dir} (freeze {freeze['freeze_sha256'][:16]}); wpisz otwarcie do rejestru")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--truth", nargs="+", type=Path, default=None)
    parser.add_argument("--mode", nargs="+", default=list(PARSER_MODES), choices=PARSER_MODES)
    parser.add_argument("--repeat", type=int, default=2, help="liczba biegów do sprawdzenia determinizmu (>= 1)")
    parser.add_argument("--case", nargs="*", default=None, help="tylko wskazane case_id")
    parser.add_argument("--json", type=Path, default=None, help="zapis pełnego raportu (jeden plik na prawdę: sufiks nazwy)")
    parser.add_argument("--markdown", type=Path, default=None, help="zapis raportu Markdown (jak wyżej)")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--fixtures-root", type=Path, default=FIXTURES_ROOT, help="katalog zamrożonych danych")
    parser.add_argument("--blind", action="store_true", help="zbiór ślepy: odmowy, wyniki zbiorcze i zamrożenie")
    parser.add_argument("--output-dir", type=Path, default=None, help="(--blind) katalog raportu zbiorczego")
    parser.add_argument("--details-dir", type=Path, default=None, help="(--blind) szczegóły, poza repozytorium")
    args = parser.parse_args(argv)

    if args.blind:
        try:
            return _run_blind(args)
        except BlindRefused as exc:
            print(f"odmowa biegu na zbiorze ślepym ({len(exc.problems)} problemów):", file=sys.stderr)
            for problem in exc.problems:
                print(f"  - {problem}", file=sys.stderr)
            return 1
        except (FunnelError, OSError, ValueError) as exc:
            print(exc, file=sys.stderr)
            return 1
    if args.output_dir or args.details_dir:
        parser.error("--output-dir i --details-dir działają tylko z --blind")

    exit_code = 0
    truth_paths = args.truth or list(DEFAULT_TRUTH)
    for truth_path in truth_paths:
        label = truth_path.stem
        reader = FixtureReader(args.fixtures_root)
        truth = load_truth(truth_path)
        if is_blind_truth(truth):
            print(f"[{label}] to prawda zbioru ślepego — tylko z --blind (bez wyników per przypadek)", file=sys.stderr)
            exit_code = max(exit_code, 1)
            continue
        errors = validate_truth(truth, reader)
        if errors:
            print(f"[{label}] prawda podstawowa niespójna:", *errors, sep="\n- ", file=sys.stderr)
            exit_code = max(exit_code, 1)
            continue
        if args.validate_only:
            print(f"[{label}] prawda podstawowa spójna")
            continue
        try:
            report = run_repeated(truth_path, args.mode, args.repeat, fixtures_root=args.fixtures_root, only=args.case)
        except FunnelError as exc:
            print(exc, file=sys.stderr)
            exit_code = max(exit_code, 1)
            continue
        for mode, result in report["results"].items():
            print(_summary_line(label, mode, result))
        identical = report["determinism"]["identical"]
        verdict = "identyczne" if identical else "RÓŻNE"
        print(f"[{label} dane rozwojowe] determinizm ({report['determinism']['runs']} biegi): {verdict}, "
              f"skrót {report['determinism_digest'][:16]}")
        if not identical:
            exit_code = max(exit_code, 2)
        if args.json:
            target = args.json.with_name(f"{args.json.stem}-{label}{args.json.suffix}") if len(truth_paths) > 1 else args.json
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True) + "\n", "utf-8")
        if args.markdown:
            target = args.markdown.with_name(f"{args.markdown.stem}-{label}{args.markdown.suffix}") if len(truth_paths) > 1 else args.markdown
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(render_markdown(report) + "\n", "utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
