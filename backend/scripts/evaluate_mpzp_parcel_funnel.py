#!/usr/bin/env python3
"""Ewaluator MPZP „od działki” bez podpowiedzi symboli: lejek pięciu etapów (MP-02).

Przechodzi tor produkcyjny (odkrycie aktu -> wybór aktu -> dokument -> symbol -> sekcja strefy -> wartość)
na ZAMROŻONYCH odpowiedziach usług — bez sieci i bez wywołań modelu (tryby ``legacy`` i ``v3``). Raportuje
dla każdego etapu licznik/mianownik, przedział Wilsona, bootstrap po gminach i kody przyczyn odpadnięcia.

Uruchomienie (z katalogu ``backend``)::

    python -m scripts.evaluate_mpzp_parcel_funnel [--truth PLIK ...] [--mode legacy v3]
        [--repeat 2] [--json WYNIK.json] [--markdown WYNIK.md] [--validate-only] [--case ID ...]

Domyślnie uruchamia zestaw kontrolny (``control.json``) i wpisy z działek ``mpzp_live``
(``truth_live.json``, prawda podstawowa ``pending_human``). Kod wyjścia 2 oznacza niezgodność skrótów
determinizmu między kolejnymi biegami, 1 — niespójną prawdę podstawową.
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
    load_truth,
    render_markdown,
    run_corpus,
    validate_truth,
)

DEFAULT_TRUTH = (FUNNEL_DIR / "control.json", FUNNEL_DIR / "truth_live.json")


def _summary_line(label: str, mode: str, result: dict[str, Any]) -> str:
    funnel = result["funnel"]
    parts = [f"{name} {funnel['stages'][name]['k']}/{funnel['stages'][name]['n']}" for name in STAGES]
    end = funnel["end_to_end"]
    return f"[{label} {mode}] " + ", ".join(parts) + f"; cały tor {end['k']}/{end['n']}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--truth", nargs="+", type=Path, default=list(DEFAULT_TRUTH))
    parser.add_argument("--mode", nargs="+", default=list(PARSER_MODES), choices=PARSER_MODES)
    parser.add_argument("--repeat", type=int, default=2, help="liczba biegów do sprawdzenia determinizmu (>= 1)")
    parser.add_argument("--case", nargs="*", default=None, help="tylko wskazane case_id")
    parser.add_argument("--json", type=Path, default=None, help="zapis pełnego raportu (jeden plik na prawdę: sufiks nazwy)")
    parser.add_argument("--markdown", type=Path, default=None, help="zapis raportu Markdown (jak wyżej)")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)

    exit_code = 0
    for truth_path in args.truth:
        label = truth_path.stem
        reader = FixtureReader(FIXTURES_ROOT)
        errors = validate_truth(load_truth(truth_path), reader)
        if errors:
            print(f"[{label}] prawda podstawowa niespójna:", *errors, sep="\n- ", file=sys.stderr)
            exit_code = max(exit_code, 1)
            continue
        if args.validate_only:
            print(f"[{label}] prawda podstawowa spójna")
            continue
        try:
            reports = [run_corpus(truth_path, args.mode, only=args.case) for _ in range(max(1, args.repeat))]
        except FunnelError as exc:
            print(exc, file=sys.stderr)
            exit_code = max(exit_code, 1)
            continue
        digests = {report["determinism_digest"] for report in reports}
        report = reports[0]
        for mode, result in report["results"].items():
            print(_summary_line(label, mode, result))
        verdict = "identyczne" if len(digests) == 1 else "RÓŻNE"
        print(f"[{label}] determinizm ({len(reports)} biegi): {verdict}, skrót {report['determinism_digest'][:16]}")
        if len(digests) != 1:
            exit_code = max(exit_code, 2)
        if args.json:
            target = args.json.with_name(f"{args.json.stem}-{label}{args.json.suffix}") if len(args.truth) > 1 else args.json
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True) + "\n", "utf-8")
        if args.markdown:
            target = args.markdown.with_name(f"{args.markdown.stem}-{label}{args.markdown.suffix}") if len(args.truth) > 1 else args.markdown
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(render_markdown(report) + "\n", "utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
