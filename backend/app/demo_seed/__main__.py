"""Punkt wejścia ``python -m app.demo_seed``: jedna komenda zasilająca aplikację danymi demonstracyjnymi.

Kontrakt wyjścia (jak ``python -m app.modules.imports``): **stderr** — postęp, **stdout** — dokładnie jedna linia JSON z
wynikiem; kod wyjścia ``0`` — dane gotowe i zweryfikowane przez API, ``1`` — błąd (import albo kontrola), ``2`` — błąd
użycia, ``3`` — import niepełny (ponów to samo polecenie; zakończone etapy są pomijane).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence

from app.demo_seed.adapters import HttpApi, subprocess_runner
from app.demo_seed.plan import DEMO_COMMUNES
from app.demo_seed.runner import SeedOptions, run_demo_seed

DEFAULT_API_BASE_URL = "http://backend:8000"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Zasilenie danymi demonstracyjnymi (POG + indeks adresowy)")
    parser.add_argument(
        "--api-base-url",
        default=os.environ.get("DEMO_API_BASE_URL", DEFAULT_API_BASE_URL),
        help="Adres API backendu używany do kontroli końcowej (domyślnie DEMO_API_BASE_URL albo http://backend:8000).",
    )
    parser.add_argument("--verify-only", action="store_true", help="Tylko kontrola przez API, bez importu.")
    parser.add_argument("--skip-pog", action="store_true", help="Pomiń import POG.")
    parser.add_argument("--skip-address", action="store_true", help="Pomiń indeks adresowy.")
    return parser


def _emit(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    code, summary = run_demo_seed(
        DEMO_COMMUNES,
        SeedOptions(skip_pog=args.skip_pog, skip_address=args.skip_address, verify_only=args.verify_only),
        run_command=subprocess_runner,
        api=HttpApi(args.api_base_url),
        emit=_emit,
    )
    print(json.dumps(summary, ensure_ascii=False, default=str))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
