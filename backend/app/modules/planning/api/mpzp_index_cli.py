"""Polecenie ``python -m app.modules.planning mpzp-index`` — indeks offline aktów MPZP i kolejka przeglądu (MP-06, ADR-037).

Podpolecenia: ``index`` (akt, lista aktów z pliku JSON albo — samo ``--teryt <6 cyfr>`` — lista obowiązujących aktów gminy
z RU WFS wstawiona do kolejki), ``drain-queue`` (akty z kolejki, pod dzierżawą), ``recheck`` (ponowne sprawdzenie
dokumentów co 24 h — wykrywa zmianę źródła; niedostępny dokument nie unieważnia wersji), ``review-list``, ``review``
(zatwierdź / odrzuć / popraw / otwórz ponownie), ``stats``. stdout — jedna linia JSON; kod wyjścia ``0`` — bez błędów, ``1`` — co najmniej jeden akt się nie powiódł
albo decyzja została odrzucona, ``2`` — błąd użycia. Operator w ``review --actor`` to etykieta w dzienniku decyzji (dostęp do
powłoki serwera jest tu kontrolą dostępu; API przeglądu bierze operatora z klucza ``X-Admin-Key``).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.modules.planning.domain.mpzp_index import DEFAULT_LEASE_SECONDS, RECHECK_INTERVAL_HOURS, ActIndexSpec, ReviewError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.modules.planning mpzp-index", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="action", required=True)

    index = commands.add_parser(
        "index",
        help="zaindeksuj akt (albo listę aktów z pliku JSON); samo --teryt <6 cyfr> — wstaw akty gminy z RU do kolejki",
    )
    group = index.add_mutually_exclusive_group()
    group.add_argument("--spec-file", type=Path, help="plik JSON: lista specyfikacji aktów (act_key, document_url, teryt, …)")
    group.add_argument("--act-key", help="identyfikator aktu (jak w analizie: bounded_act_identifier)")
    index.add_argument("--url", help="adres dokumentu aktu (wymagany z --act-key)")
    index.add_argument(
        "--teryt",
        help="z --act-key: TERYT gminy (7 cyfr); samodzielnie: TERYT gminy (6 cyfr) do listowania aktów z RU WFS app-mpzp",
    )
    index.add_argument("--dry-run", action="store_true", help="przy listowaniu z RU: pokaż akty, nie wstawiaj ich do kolejki")
    index.add_argument("--symbol", action="append", default=[], help="symbol strefy do dopilnowania (można powtórzyć)")
    index.add_argument("--no-ocr", action="store_true", help="bez OCR (skan zostaje bez odczytu)")

    drain = commands.add_parser("drain-queue", help="zaindeksuj akty zgłoszone przez analizę (najpierw największy ruch)")
    drain.add_argument("--limit", type=int, default=50)
    drain.add_argument("--teryt-prefix", default="")
    drain.add_argument("--no-ocr", action="store_true")
    drain.add_argument("--lease-seconds", type=int, default=DEFAULT_LEASE_SECONDS, help="czas dzierżawy wpisu i aktu (domyślnie 1800)")

    recheck = commands.add_parser("recheck", help="ponownie sprawdź dokumenty aktów (zmiana skrótu/aktu zmieniającego → nowa wersja)")
    recheck.add_argument("--older-than-hours", type=float, default=RECHECK_INTERVAL_HOURS)
    recheck.add_argument("--limit", type=int, default=500)
    recheck.add_argument("--teryt-prefix", default="")
    recheck.add_argument("--no-ocr", action="store_true")
    recheck.add_argument("--lease-seconds", type=int, default=DEFAULT_LEASE_SECONDS, help="czas dzierżawy aktu (domyślnie 1800)")

    listing = commands.add_parser("review-list", help="wartości czekające na przegląd (needs_review)")
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument("--offset", type=int, default=0)
    listing.add_argument("--teryt-prefix", default="")

    review = commands.add_parser("review", help="decyzja przeglądu jednej wartości")
    review.add_argument("decision", choices=["approve", "reject", "correct", "reopen"])
    review.add_argument("value_id", type=int)
    review.add_argument("--actor", required=True, help="kto decyduje (etykieta w dzienniku)")
    review.add_argument("--reason", required=True, help="uzasadnienie (obowiązkowe)")
    review.add_argument("--value", help="poprawiona wartość (dla correct); liczba albo tekst")
    review.add_argument("--unit", help="jednostka poprawionej wartości")

    commands.add_parser("stats", help="liczby wartości wg statusu przeglądu")
    return parser


def _ocr(disabled: bool) -> object | None:
    if disabled:
        return None
    from app.modules.documents.composition import build_ocr_provider

    return build_ocr_provider()


def _parse_value(raw: str) -> float | str:
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return raw


def run(
    argv: Sequence[str],
    *,
    session_factory: Callable[[], Session] | None = None,
    fetcher: Callable[..., Any] | None = None,
    parser: Callable[..., Any] | None = None,
    ru_source: Any | None = None,
) -> tuple[int, dict[str, Any]]:
    """Wykonuje polecenie i zwraca (kod wyjścia, ładunek JSON); ``fetcher``/``parser``/``ru_source`` podstawiają testy."""
    arg_parser = build_parser()
    args = arg_parser.parse_args(list(argv))
    if args.action == "index":
        if args.act_key and not args.url:
            arg_parser.error("--url jest wymagany z --act-key")
        if not args.act_key and not args.spec_file and not (args.teryt and re.fullmatch(r"\d{6}", args.teryt)):
            arg_parser.error("podaj --act-key, --spec-file albo --teryt <6 cyfr> (lista aktów gminy z RU)")
    if session_factory is None:
        from app.db.session import SessionLocal

        session_factory = SessionLocal
    from app.services import mpzp_index

    injected: dict[str, Any] = {}
    if fetcher is not None:
        injected["fetcher"] = fetcher
    if parser is not None:
        injected["parser"] = parser
    with session_factory() as session:
        if args.action == "index":
            if not args.spec_file and not args.act_key:
                return _list_municipality(session, args.teryt, ru_source, dry_run=args.dry_run)
            if args.spec_file:
                specs = [ActIndexSpec.from_json(item) for item in json.loads(args.spec_file.read_text("utf-8"))]
            else:
                specs = [ActIndexSpec(act_key=args.act_key, document_url=args.url, teryt=args.teryt, symbols_hint=tuple(args.symbol))]
            ocr = _ocr(args.no_ocr)
            outcomes = [asyncio.run(mpzp_index.index_act(session, spec, ocr_provider=ocr, **injected)) for spec in specs]
            return _outcomes(outcomes)
        if args.action == "drain-queue":
            outcomes = asyncio.run(
                mpzp_index.drain_queue(
                    session,
                    limit=args.limit,
                    teryt_prefix=args.teryt_prefix,
                    ocr_provider=_ocr(args.no_ocr),
                    lease_seconds=args.lease_seconds,
                    **injected,
                )
            )
            return _outcomes(outcomes)
        if args.action == "recheck":
            outcomes = asyncio.run(
                mpzp_index.recheck_due(
                    session,
                    older_than_hours=args.older_than_hours,
                    limit=args.limit,
                    teryt_prefix=args.teryt_prefix,
                    ocr_provider=_ocr(args.no_ocr),
                    lease_seconds=args.lease_seconds,
                    **injected,
                )
            )
            return _outcomes(outcomes)
        if args.action == "review-list":
            entries = mpzp_index.review_queue_entries(session, limit=args.limit, offset=args.offset, teryt_prefix=args.teryt_prefix)
            return 0, {"entries": [asdict(item) for item in entries], "count": len(entries)}
        if args.action == "stats":
            return 0, {"review_counts": mpzp_index.review_counts(session), **mpzp_index.index_stats(session)}
        # review
        correction = None
        if args.decision == "correct":
            if args.value is None:
                raise SystemExit("--value jest wymagany dla correct")
            correction = {"normalized_value": _parse_value(args.value)}
            if args.unit:
                correction["unit"] = args.unit
        try:
            result = mpzp_index.review_value(
                session, args.value_id, action=args.decision, actor=args.actor, reason=args.reason, correction=correction
            )
        except (ReviewError, mpzp_index.ReviewTargetError) as exc:
            return 1, {"error": str(exc)}
        return 0, result


def _list_municipality(session: Session, teryt: str, ru_source: Any | None, *, dry_run: bool) -> tuple[int, dict[str, Any]]:
    """``index --teryt``: lista obowiązujących aktów gminy z RU → kolejka indeksowania (powód ``ru_listing``)."""
    from app.services import mpzp_index_lister

    listing = asyncio.run(mpzp_index_lister.list_municipality_acts(teryt, source=ru_source))
    queued = None if dry_run or listing.error_code else mpzp_index_lister.enqueue_listing(session, listing)
    payload = mpzp_index_lister.listing_payload(listing, queued)
    payload["dry_run"] = dry_run
    return (0 if listing.ok else 1), payload


def _outcomes(outcomes: Sequence[Any]) -> tuple[int, dict[str, Any]]:
    failed = [item for item in outcomes if item.action == "failed"]
    skipped = [item for item in outcomes if item.action == "skipped_leased"]
    return (1 if failed else 0), {"results": [asdict(item) for item in outcomes], "failed": len(failed), "skipped_leased": len(skipped)}


def main(argv: Sequence[str]) -> int:
    code, payload = run(argv)
    print(json.dumps(payload, ensure_ascii=False, default=str))
    return code
