"""Polecenia harmonogramu importu (BK-806): ``python -m app.modules.imports scheduler <polecenie> …``.

Polecenia (każde drukuje jedną linię JSON na stdout; kod wyjścia 0 = ok, 1 = błąd, 3 = cykl z niepowodzeniami partycji):

* ``seed --source pog_app`` — zakłada partycje (TERYT gmin z wykazu RU w ``pog_ru_catalog``); ``--source gunb_rwdz`` — 18 plików
  pozwoleń GUNB (BK-804: ``woj-02``…``woj-32``, ``zgl-2016-2021``, ``zgl-2022-up``); ``--source bdot10k`` — 380 powiatów z katalogu
  paczek GUGiK (BK-803: partycja = TERYT powiatu, odświeżanie co 30 dni);
* ``run --source pog_app [--once] [--max-partitions N]`` — cykl harmonogramu (jedna instancja = jedna pętla; wiele instancji dzieli
  partycje dzięki dzierżawom) oraz ocena i wysyłka alertów;
* ``publish --source pog_app --stage pilot|region|national`` — atomowy manifest wydania (aktywny tylko przy komplecie sukcesów);
* ``rollback --source pog_app [--to-release ID]`` — wycofanie aktywnego wskazania (historia zostaje);
* ``status --source pog_app`` — dane panelu operacyjnego.
"""

from __future__ import annotations

import argparse
import json
import socket
import time
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text

from app.core.settings import settings
from app.db.session import SessionLocal
from app.modules.imports.application.scheduler import (
    AlertThresholds,
    ImportScheduler,
    RollbackError,
    build_import_dashboard,
    dispatch_alerts,
    observe_source,
)
from app.modules.imports.composition import (
    BDOT_SOURCE,
    POG_SOURCE,
    BdotPartitionRunner,
    GunbPartitionRunner,
    PogPartitionRunner,
    PostgresSchedulerRepository,
    build_alert_sinks,
    list_bdot_powiat_codes,
)
from app.modules.imports.domain.gunb_permits import GUNB_SOURCE_ID, all_partitions
from app.modules.imports.domain.scheduler import BackoffPolicy, DownloadBudget


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.modules.imports scheduler")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("seed", "run", "publish", "rollback", "status"):
        item = sub.add_parser(name)
        item.add_argument("--source", default=POG_SOURCE)
        if name == "run":
            item.add_argument("--once", action="store_true")
            item.add_argument("--max-partitions", type=int, default=None)
            item.add_argument("--interval", type=int, default=300)
        if name == "publish":
            item.add_argument("--stage", choices=("pilot", "region", "national"), required=True)
            item.add_argument("--note", default=None)
            item.add_argument("--terc-prefix", default="", help="Zakres etapu: prefiks TERYT (np. 12 — województwo); pusty = wszystkie")
        if name == "rollback":
            item.add_argument("--to-release", type=int, default=None)
            item.add_argument("--reason", default=None)
    return parser


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _thresholds() -> AlertThresholds:
    return AlertThresholds(
        failing_partitions=settings.import_alert_failing_partitions,
        consecutive_failures=settings.import_alert_consecutive_failures,
        stale_after=timedelta(hours=settings.import_alert_stale_hours),
        min_coverage_pct=settings.import_alert_min_coverage_pct,
    )


def refresh_hours_for(source: str | None) -> int:
    """Okres odświeżania partycji źródła: GUNB codziennie (HEAD), BDOT10k miesięcznie, POG wg ustawienia domyślnego."""
    if source == GUNB_SOURCE_ID:
        return settings.import_refresh_hours_gunb
    if source == BDOT_SOURCE:
        return settings.import_refresh_hours_bdot
    return settings.import_scheduler_refresh_hours


def build_scheduler(repo: PostgresSchedulerRepository, source: str | None = None) -> ImportScheduler:
    return ImportScheduler(
        repo,
        worker_id=f"{socket.gethostname()}-{time.time_ns() % 10**8}",
        clock=_now,
        monotonic=time.monotonic,
        backoff=BackoffPolicy(settings.import_scheduler_backoff_base_seconds, 2.0, settings.import_scheduler_backoff_max_seconds),
        budget=DownloadBudget(
            settings.import_budget_bytes_per_window, settings.import_budget_window_seconds,
            settings.import_budget_requests_per_host_per_minute,
        ),
        lease_seconds=settings.import_scheduler_lease_seconds,
        refresh_after=timedelta(hours=refresh_hours_for(source)),
    )


def seed_partitions(repo: PostgresSchedulerRepository, source: str) -> dict[str, Any]:
    """Partycje: ``pog_app`` — gminy z bieżącego wykazu RU (6 cyfr TERC); ``gunb_rwdz`` — 18 plików pozwoleń (BK-804).

    Powtórne wywołanie niczego nie dubluje.
    """
    if source == GUNB_SOURCE_ID:
        keys = [spec.key for spec in all_partitions()]
        return {"source": source, "files": len(keys), "created": repo.ensure_partitions(source, keys)}
    if source == BDOT_SOURCE:
        codes = list_bdot_powiat_codes()
        return {"source": source, "powiats": len(codes), "created": repo.ensure_partitions(source, codes)}
    rows = repo._session.execute(  # noqa: SLF001 - jedyne miejsce czytające wykaz RU dla harmonogramu
        text("SELECT DISTINCT substr(terc, 1, 6) AS terc FROM pog_ru_catalog WHERE is_current AND terc IS NOT NULL ORDER BY 1")
    ).scalars().all()
    created = repo.ensure_partitions(source, [str(t) for t in rows])
    return {"source": source, "catalog_communes": len(rows), "created": created}


def _runner_for(source: str):  # type: ignore[no-untyped-def]
    if source == GUNB_SOURCE_ID:
        return GunbPartitionRunner()
    if source == BDOT_SOURCE:
        return BdotPartitionRunner()
    return PogPartitionRunner()


def run_command(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    with SessionLocal() as session:
        repo = PostgresSchedulerRepository(session)
        if args.command == "seed":
            return seed_partitions(repo, args.source), 0
        scheduler = build_scheduler(repo, args.source)
        if args.command == "status":
            return build_import_dashboard(repo, args.source, _now(), thresholds=_thresholds()), 0
        if args.command == "rollback":
            try:
                manifest = scheduler.rollback(args.source, args.to_release, note=args.reason)
            except RollbackError as exc:
                return {"error": str(exc)}, 1
            return {"rolled_back_to": manifest.id, "stage": manifest.stage, "complete": manifest.complete}, 0
        if args.command == "publish":
            expected = [p.key.teryt for p in repo.partitions(args.source) if p.key.teryt.startswith(args.terc_prefix)]
            manifest = scheduler.publish_release(args.source, args.stage, expected, note=args.note)
            return {"manifest_id": manifest.id, "active": manifest.is_active, "complete": manifest.complete,
                    "coverage_pct": manifest.coverage_pct, "note": manifest.note}, 0 if manifest.is_active else 3
        # run
        exit_code = 0
        sinks = build_alert_sinks(settings.import_alert_webhook_url)
        report: dict[str, Any] = {}
        while True:
            runner = _runner_for(args.source)
            cycle = scheduler.run_cycle(args.source, runner, max_partitions=args.max_partitions or settings.import_scheduler_cycle_partitions)
            partitions = repo.partitions(args.source)
            alerts = dispatch_alerts(
                repo, sinks,
                observe_source(args.source, partitions, repo.active_manifest(args.source), len(partitions), _now(), _thresholds()),
                _now(), reminder_after=timedelta(hours=settings.import_alert_reminder_hours),
            )
            report = {"cycle": cycle.__dict__, "alerts_sent": [a.key for a in alerts]}
            if cycle.failed or cycle.blocked:
                exit_code = 3
            if args.once:
                return report, exit_code
            time.sleep(args.interval)


def main(argv: Sequence[str]) -> int:
    args = _parser().parse_args(list(argv))
    payload, code = run_command(args)
    print(json.dumps(payload, ensure_ascii=False, default=str))
    return code
