#!/usr/bin/env python3
"""Wykaz gmin zasilających Rejestr Urbanistyczny aktami MPZP (rejestr decyzji pkt 3.6, ADR-036 pkt 3).

Czyta publiczny wykaz RU (``POST /api/public/published/query``, ``planType = LOCAL_SPATIAL_DEVELOPMENT_PLAN``,
bieżące wersje), zlicza akty per gmina (TERC 6 cyfr) i zapisuje migawkę ``app/data/ru_mpzp_coverage.json``, z której
analiza odróżnia „gmina nie zasila RU” od „RU nie wskazał aktu”. Tylko odczyt; ~190 żądań POST rozstawionych co
``--interval`` sekund (RU blokuje powyżej kilku żądań na sekundę), czyli ok. 4 minut.

Uruchomienie (z katalogu ``backend``)::

    python -m scripts.build_ru_mpzp_coverage [--output PLIK] [--interval 1.2] [--check]

``--check`` nie zapisuje; porównuje świeży wykaz z plikiem i drukuje różnice (nowe i zniknięte gminy).
Kody wyjścia: ``0`` — zapisano (albo ``--check`` bez różnic), ``1`` — ``--check`` z różnicami, ``3`` — błąd pobrania
albo wykaz niekompletny (plik NIE jest nadpisywany niekompletnym wykazem).

Moduł nie importuje ``app.core.settings`` (nie czyta ``.env``); klient sieciowy to ``OgcClient`` (allowlista hosta,
brak przekierowań, limity bajtów i czasu).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.modules.imports.domain.ru_catalog import PLAN_TYPE_MPZP  # noqa: E402
from app.modules.imports.infrastructure.ogc_client import OgcClient, OgcError  # noqa: E402
from app.modules.imports.infrastructure.ru_published import RuPublishedClient  # noqa: E402
from app.modules.planning.domain.ru_mpzp_coverage import DEFAULT_COVERAGE_PATH, build_coverage  # noqa: E402

LOGGER = logging.getLogger("ru_mpzp_coverage")
BASE_URL = "https://rejestr-urbanistyczny.gov.pl/api/public/published"
EXIT_OK = 0
EXIT_DIFF = 1
EXIT_FETCH_ERROR = 3


def fetch_listing(interval: float) -> dict:
    http = OgcClient.for_urls(
        source_id="mpzp_ru",
        urls=(BASE_URL,),
        config_overrides={
            "connect_timeout_seconds": 10.0,
            "read_timeout_seconds": 60.0,
            "total_timeout_seconds": 90.0,
            "max_response_bytes": 8 * 1024 * 1024,
            "max_total_bytes": 16 * 1024 * 1024,
            "retries": 2,
            "backoff_seconds": 2.0,
        },
    )
    client = RuPublishedClient(http, base_url=BASE_URL, min_interval_seconds=interval, timeout_seconds=90.0)
    try:
        listing = client.list_acts("CURRENT", plan_type=PLAN_TYPE_MPZP, sort_direction="asc")
    finally:
        client.close()
    LOGGER.info("RU: %s", client.stats)
    return build_coverage(
        listing.acts,
        fetched_at=datetime.now(timezone.utc).replace(microsecond=0),
        complete=listing.complete,
        incomplete_reason=listing.incomplete_reason,
        declared_total=listing.declared_total,
    )


def diff_municipalities(old: dict, new: dict) -> dict[str, list[str]]:
    before = set((old.get("municipalities") or {}))
    after = set((new.get("municipalities") or {}))
    return {"added": sorted(after - before), "removed": sorted(before - after)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_COVERAGE_PATH)
    parser.add_argument("--interval", type=float, default=1.2, help="odstęp między żądaniami w sekundach (≥ 1,0)")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        coverage = fetch_listing(max(args.interval, 1.0))
    except OgcError as exc:
        LOGGER.error("wykaz RU niedostępny: %s", exc)
        return EXIT_FETCH_ERROR
    summary = (
        f"akty MPZP: {coverage['acts_total']} (deklarowane {coverage['declared_total']}), "
        f"gminy: {coverage['municipalities_total']}, kompletny: {coverage['complete']}"
    )
    if not coverage["complete"]:
        LOGGER.error("wykaz niekompletny (%s) — plik nie został zmieniony; %s", coverage["incomplete_reason"], summary)
        return EXIT_FETCH_ERROR
    if args.check:
        try:
            old = json.loads(args.output.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        changes = diff_municipalities(old, coverage)
        print(json.dumps({"summary": summary, **changes}, ensure_ascii=False, indent=2))
        return EXIT_DIFF if changes["added"] or changes["removed"] else EXIT_OK
    args.output.write_text(json.dumps(coverage, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"zapisano {args.output}: {summary}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
