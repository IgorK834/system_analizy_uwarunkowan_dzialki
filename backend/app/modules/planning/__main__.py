"""Polecenia utrzymaniowe modułu planowania.

``python -m app.modules.planning purge-llm-cache`` — usuwa z ``mpzp_llm_extractions`` zapisy starsze niż
``MPZP_LLM_CACHE_RETENTION_DAYS`` (PV3-13). Zapisy poza retencją i tak nie są serwowane jako trafienie;
polecenie zwalnia miejsce i ogranicza przechowywanie odpowiedzi modelu do okresu retencji.

``python -m app.modules.planning mpzp-index …`` — indeks offline aktów MPZP i kolejka przeglądu (MP-06, ADR-037); zob.
``app.modules.planning.api.mpzp_index_cli``.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence


def main(argv: Sequence[str] | None = None, *, purge: Callable[[], int] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "mpzp-index":
        from app.modules.planning.api.mpzp_index_cli import main as index_main

        return index_main(arguments[1:])
    parser = argparse.ArgumentParser(prog="python -m app.modules.planning", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("purge-llm-cache", help="usuń zapisy cache modelu poza okresem retencji")
    commands.add_parser("mpzp-index", help="indeks offline aktów MPZP i kolejka przeglądu (podpolecenia: --help po nazwie)")
    args = parser.parse_args(arguments)
    if args.command == "purge-llm-cache":  # pragma: no branch - jedyne polecenie
        if purge is None:
            from app.modules.planning.composition import purge_llm_extraction_cache

            purge = purge_llm_extraction_cache
        removed = purge()
        print(f"mpzp_llm_extractions: usunięto {removed} zapisów poza okresem retencji")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
