"""Punkt wejścia ``python -m app.modules.analysis worker`` — proces roboczy analiz asynchronicznych (#338, ADR-045).

Proces łączy się z tą samą bazą co API, odbiera zadania z tabeli ``analysis_jobs`` (``FOR UPDATE SKIP LOCKED``) i liczy je
równolegle (``ANALYSIS_WORKER_CONCURRENCY``). SIGTERM kończy łagodnie: trwające analizy wracają do kolejki bez zużycia próby.
Kod wyjścia: ``0`` — zatrzymany sygnałem; ``2`` — błąd użycia.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence

from app.core.logging import configure_logging


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.modules.analysis", description=__doc__)
    parser.add_subparsers(dest="command", required=True).add_parser(
        "worker", help="uruchamia proces roboczy kolejki zadań analizy"
    )
    parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    configure_logging()
    from app.modules.analysis.worker_runtime import run_worker_forever

    return asyncio.run(run_worker_forever())


if __name__ == "__main__":
    raise SystemExit(main())
