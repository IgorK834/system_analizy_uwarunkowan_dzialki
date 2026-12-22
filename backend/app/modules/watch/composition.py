"""Root kompozycji modułu ``watch``: usługa obserwacji na magazynie PostgreSQL i odczycie snapshotów analiz (#347, ADR-068)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from app.core.settings import settings
from app.db.session import SessionLocal
from app.modules.watch.application.service import WatchConfig, WatchService
from app.modules.watch.domain.projection import parse_sections
from app.modules.watch.infrastructure.fingerprint import DbReleaseFingerprints
from app.modules.watch.infrastructure.snapshot import DbSnapshotReader
from app.modules.watch.infrastructure.store import SqlWatchStore

logger = logging.getLogger(__name__)


def watch_config() -> WatchConfig:
    return WatchConfig(
        sections=parse_sections(settings.watch_sections),
        default_interval_days=settings.watch_default_interval_days,
        min_interval_days=settings.watch_min_interval_days,
        max_interval_days=settings.watch_max_interval_days,
        max_active=settings.watch_max_active,
        max_per_parcel=settings.watch_max_per_parcel,
        daily_budget=settings.watch_daily_budget,
        min_recheck_hours=settings.watch_min_recheck_hours,
        release_scan_seconds=settings.watch_release_scan_seconds,
        manual_min_seconds=settings.watch_manual_min_seconds,
        max_failures=settings.watch_max_failures,
        pending_timeout_minutes=settings.watch_pending_timeout_minutes,
        max_queue_depth=settings.analysis_job_queue_max_depth,
        max_attempts=settings.analysis_job_max_attempts,
        batch_size=settings.watch_batch_size,
    )


def watch_service() -> WatchService:
    """Zależność FastAPI i obieg workera (testy podmieniają ją przez ``dependency_overrides``)."""
    return WatchService(
        SqlWatchStore(SessionLocal),
        DbSnapshotReader(SessionLocal),
        DbReleaseFingerprints(SessionLocal),
        watch_config(),
        ttl_days=settings.watch_ttl_days,
    )


def watch_tick_hook() -> Callable[[], object] | None:
    """Obieg obserwacji dla pętli workera: jedna długo żyjąca usługa (pamięta czas skanu wydań), ``None`` gdy wyłączone.

    Hak jest wywoływany co ``housekeeping_interval`` workera, a sam ogranicza się do ``WATCH_TICK_INTERVAL_SECONDS``;
    błąd obiegu jest logowany i nie zatrzymuje pozostałych zadań porządkowych.
    """
    if not settings.watch_enabled:
        return None
    service = watch_service()
    state = {"last": 0.0}

    def hook() -> object:
        now = time.monotonic()
        if state["last"] and now - state["last"] < settings.watch_tick_interval_seconds:
            return None
        state["last"] = now
        try:
            return service.tick()
        except Exception:  # noqa: BLE001 - baza chwilowo niedostępna: ponów w następnym obiegu
            logger.exception("watch_tick_failed")
            return None

    return hook
