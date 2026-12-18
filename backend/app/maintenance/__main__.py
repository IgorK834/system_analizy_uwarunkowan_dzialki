"""Punkt wejścia ``python -m app.maintenance`` (#342, ADR-042).

``python -m app.maintenance purge [--dry-run] [--only KATEGORIA …] [--progi …]``

Kontrakt wyjścia: **stdout** — dokładnie jedna linia JSON z liczbami per kategoria (``found`` — ile elementów
spełnia politykę, ``deleted`` — ile usunięto; w ``--dry-run`` zawsze 0); **stderr** — logi. Kod wyjścia: ``0`` —
gotowe; ``1`` — błąd w co najmniej jednej kategorii (pozostałe wykonano); ``2`` — błąd użycia; ``3`` — inne czyszczenie
trzyma blokadę (nic nie zrobiono, bezpiecznie ponowić).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import sys
from collections.abc import Sequence

from app.maintenance.retention import CATEGORIES, PurgeLockBusyError, RetentionPolicy, purge

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_LOCK_BUSY = 3

_OVERRIDES = {
    "--analysis-days": ("analysis_days", "dni bez odczytu analizy"),
    "--tile-cache-days": ("tile_cache_days", "wiek pliku kafla w dniach"),
    "--artifact-keep-releases": ("artifact_keep_releases", "ile poprzednich wydań (poza aktywnym) zachować"),
    "--artifact-min-age-days": ("artifact_min_age_days", "minimalny wiek pliku artefaktu w dniach"),
    "--rate-limit-counter-hours": ("rate_limit_counter_hours", "wiek licznika limitera w godzinach"),
    "--llm-cache-days": ("llm_cache_days", "wiek wpisu cache modelu w dniach"),
    "--batch-size": ("batch_size", "liczba wierszy na transakcję"),
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.maintenance", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    purge_parser = commands.add_parser("purge", help="usuń dane po okresie retencji (ADR-042)")
    purge_parser.add_argument("--dry-run", action="store_true", help="tylko policz, nic nie usuwaj i nie blokuj")
    purge_parser.add_argument(
        "--only", action="append", choices=CATEGORIES, help="ogranicz do kategorii (można powtarzać)"
    )
    for flag, (_field, description) in _OVERRIDES.items():
        purge_parser.add_argument(flag, type=int, help=f"{description} (domyślnie z ustawień)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    policy = RetentionPolicy.from_settings()
    changes = {
        field: getattr(args, flag.lstrip("-").replace("-", "_"))
        for flag, (field, _description) in _OVERRIDES.items()
        if getattr(args, flag.lstrip("-").replace("-", "_")) is not None
    }
    if any(value < 1 for value in changes.values()):
        print("Progi muszą być dodatnie.", file=sys.stderr)
        return 2
    policy = dataclasses.replace(policy, **changes)
    try:
        report = purge(dry_run=args.dry_run, policy=policy, only=set(args.only) if args.only else None)
    except PurgeLockBusyError:
        print(json.dumps({"dry_run": args.dry_run, "lock_acquired": False, "categories": {}}))
        return EXIT_LOCK_BUSY
    print(json.dumps(report.as_dict(), ensure_ascii=False, sort_keys=True))
    return EXIT_FAILED if report.failed else EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
