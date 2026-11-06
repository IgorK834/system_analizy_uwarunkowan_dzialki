"""Polecenie ``python -m app.modules.imports permits`` — import plików zbiorczych pozwoleń GUNB RWDZ (BK-804).

stdout — dokładnie jedna linia JSON z wynikiem każdej partycji; stderr — ślad błędu. Kod wyjścia: ``0`` — wszystkie partycje
zaimportowane albo bez zmian, ``1`` — co najmniej jedna zakończyła się błędem, ``2`` — błąd użycia.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from app.modules.imports.domain.gunb_permits import all_partitions


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.modules.imports permits", description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--partition", action="append", metavar="KLUCZ", help="klucz partycji (np. woj-12, zgl-2022-up); można powtórzyć")
    group.add_argument("--all", action="store_true", help="wszystkie 18 plików (16 województw + 2 pliki zgłoszeń)")
    group.add_argument("--list", action="store_true", help="wypisz klucze partycji i zakończ")
    parser.add_argument("--force", action="store_true", help="importuj także, gdy plik się nie zmienił")
    return parser


def main(argv: Sequence[str]) -> int:
    args = build_parser().parse_args(list(argv))
    specs = all_partitions()
    if args.list:
        print(json.dumps({"partitions": [{"key": s.key, "file": s.file_name, "kind": s.kind} for s in specs]}, ensure_ascii=False))
        return 0
    keys = [s.key for s in specs] if args.all else list(args.partition or [])
    unknown = sorted(set(keys) - {s.key for s in specs})
    if unknown:
        raise SystemExit(f"Nieznane partycje: {', '.join(unknown)}. Dozwolone: {', '.join(s.key for s in specs)}")
    from app.modules.imports.composition import run_permits_command

    results = run_permits_command(keys, force=args.force)
    failed = [r for r in results if r.status == "failed"]
    print(json.dumps({"results": [r.as_payload() for r in results], "failed": len(failed)}, ensure_ascii=False, default=str))
    return 1 if failed else 0
