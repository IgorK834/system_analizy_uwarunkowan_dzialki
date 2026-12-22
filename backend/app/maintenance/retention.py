"""Polityka retencji i czyszczenie danych (#342, ADR-042).

Kategorie (kolejność wykonania):

* ``analyses`` — analizy bez odczytu dłużej niż ``RETENTION_ANALYSIS_DAYS`` (ostatni odczyt = ``last_accessed_at``,
  a bez niego ``analyzed_at``). Usuwane są wiersze potomne (strefy, parametry, POG, infrastruktura, ryzyka, rekordy
  źródeł, przypięty dokument) i sama analiza; w ``analysis_tombstones`` zostaje sam identyfikator, żeby raport, załącznik
  i wznowienie zwracały 404 ``ANALYSIS_EXPIRED``. Działka (``parcels``) zostaje — to dane publiczne, nie dane użytkownika.
* ``rate_limit_counters`` — wiersze limitera starsze niż ``RETENTION_RATE_LIMIT_COUNTER_HOURS`` (okno ma 60 s).
* ``analysis_jobs`` — zakończone zadania analizy asynchronicznej (#338) starsze niż ``RETENTION_ANALYSIS_JOB_HOURS``
  (zadania w toku mają ``finished_at`` NULL i nie są ruszane; wynik analizy żyje w ``analyses``, nie w zadaniu).
* ``api_jobs`` — partie i zlecenia publicznego API (#348, ADR-066) starsze niż ``RETENTION_API_JOB_DAYS`` (domyślnie 30; musi
  przekraczać okno dobowego budżetu 24 h). Partia pociąga elementy (``ON DELETE CASCADE``); klucze API nie są usuwane.
* ``watches`` — obserwacje działek (#347, ADR-068), których termin ważności (``expires_at``, przedłużany przy każdym użyciu tokenu o
  ``WATCH_TTL_DAYS``) minął (dziennik zmian znika razem z obserwacją, ``ON DELETE CASCADE``), oraz wpisy dziennika
  (``analysis_diffs``) starsze niż ``RETENTION_WATCH_DIFF_DAYS``.
* ``llm_cache`` — ``mpzp_llm_extractions`` starsze niż ``MPZP_LLM_CACHE_RETENTION_DAYS`` (to samo, co ``purge-llm-cache``).
* ``tile_cache`` — pliki kafli w ``MAP_TILE_CACHE_DIR`` nieodświeżane dłużej niż ``RETENTION_TILE_CACHE_DAYS``
  (siatka kafli NMT pod ``TERRAIN_TILES_CACHE_DIR`` jest przypięta do wydania i nie podlega TTL).
* ``import_artifacts`` — **pliki** oryginałów importu (wiersze ``source_artifacts`` zostają jako dowód pochodzenia):
  tylko artefakty, do których odwołują się wyłącznie wydania spoza zbioru „aktywne + N poprzednich” (na źródło i zakres),
  starsze niż ``RETENTION_IMPORT_ARTIFACT_MIN_AGE_DAYS`` i niewskazywane przez rastry, dokumenty ani słownik adresów.

Bezpieczeństwo współbieżne: czyszczenie (poza ``--dry-run``) trzyma sesyjną blokadę doradczą PostgreSQL
(``pg_try_advisory_lock``), więc dwa uruchomienia nie nakładają się; analizy są usuwane partiami (jedna transakcja =
``RETENTION_BATCH_SIZE`` wierszy, ``FOR UPDATE SKIP LOCKED`` z ponownym sprawdzeniem progu), więc odczyt analizy w
trakcie czyszczenia nie czeka na całość i nie traci znacznika.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from app.core.settings import settings

logger = logging.getLogger(__name__)

LOCK_KEY: Final[str] = "retention-purge"
_LOCK_SQL: Final = text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))")
_UNLOCK_SQL: Final = text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))")

CATEGORIES: Final[tuple[str, ...]] = (
    "analyses",
    "rate_limit_counters",
    "analysis_jobs",
    "api_jobs",
    "watches",
    "llm_cache",
    "tile_cache",
    "import_artifacts",
)

# Analiza jest „nieużywana”, gdy zarówno zapis, jak i ostatni odczyt są starsze niż próg.
_ANALYSIS_IDLE_SQL: Final = (
    "GREATEST(analyzed_at, COALESCE(last_accessed_at, analyzed_at)) < now() - make_interval(days => :days)"
)
_ANALYSIS_CHILDREN: Final[tuple[tuple[str, str], ...]] = (
    ("mpzp_parameters", "mpzp_zone_id IN (SELECT id FROM mpzp_zones WHERE analysis_id = ANY(:ids))"),
    ("mpzp_zones", "analysis_id = ANY(:ids)"),
    ("pog_data", "analysis_id = ANY(:ids)"),
    ("infrastructure_records", "analysis_id = ANY(:ids)"),
    ("risk_records", "analysis_id = ANY(:ids)"),
    ("source_records", "analysis_id = ANY(:ids)"),
    ("analysis_pending_documents", "analysis_id = ANY(:ids)"),
)

# Artefakty, do których odwołują się wiersze wersji (``refs``), i wydania, które zostają (aktywne + N).
_ARTIFACT_CANDIDATES_SQL: Final = text(
    """
    WITH ranked AS (
        SELECT id, row_number() OVER (
            PARTITION BY data_source_id, COALESCE(scope_key, '')
            ORDER BY is_active DESC, published_at DESC, id DESC
        ) AS rn
        FROM data_releases
    ),
    kept AS (SELECT id FROM ranked WHERE rn <= :keep + 1),
    refs AS (
        SELECT source_artifact_id AS aid, data_release_id AS rid FROM parcel_versions
        UNION ALL
        SELECT source_artifact_id, data_release_id FROM planning_act_versions
    )
    SELECT sa.id, sa.uri, COALESCE(sa.size_bytes, 0) AS size_bytes
    FROM source_artifacts sa
    WHERE sa.fetched_at < now() - make_interval(days => :age_days)
      AND EXISTS (SELECT 1 FROM refs WHERE refs.aid = sa.id)
      AND NOT EXISTS (SELECT 1 FROM refs WHERE refs.aid = sa.id AND refs.rid IN (SELECT id FROM kept))
      AND NOT EXISTS (SELECT 1 FROM raster_assets ra
                      WHERE ra.source_artifact_id = sa.id OR ra.cog_artifact_id = sa.id)
      AND NOT EXISTS (SELECT 1 FROM document_versions dv WHERE dv.source_artifact_id = sa.id)
      AND NOT EXISTS (SELECT 1 FROM address_search_entries ase WHERE ase.source_artifact_id = sa.id)
    ORDER BY sa.id
    """
)


@dataclass(frozen=True)
class RetentionPolicy:
    """Progi retencji (domyślne wartości i opisy: ``app/core/settings.py``, ADR-042)."""

    analysis_days: int
    tile_cache_days: int
    artifact_keep_releases: int
    artifact_min_age_days: int
    rate_limit_counter_hours: int
    llm_cache_days: int
    batch_size: int
    analysis_job_hours: int = 24
    api_job_days: int = 30
    watch_diff_days: int = 365

    @classmethod
    def from_settings(cls) -> RetentionPolicy:
        return cls(
            analysis_days=settings.retention_analysis_days,
            tile_cache_days=settings.retention_tile_cache_days,
            artifact_keep_releases=settings.retention_import_artifact_keep_releases,
            artifact_min_age_days=settings.retention_import_artifact_min_age_days,
            rate_limit_counter_hours=settings.retention_rate_limit_counter_hours,
            llm_cache_days=settings.mpzp_llm_cache_retention_days,
            batch_size=settings.retention_batch_size,
            analysis_job_hours=settings.retention_analysis_job_hours,
            api_job_days=settings.retention_api_job_days,
            watch_diff_days=settings.retention_watch_diff_days,
        )


@dataclass
class CategoryReport:
    """Wynik jednej kategorii: ``found`` — ile elementów spełnia politykę; ``deleted`` — ile usunięto (0 w dry-run)."""

    name: str
    found: int = 0
    deleted: int = 0
    bytes_found: int = 0
    bytes_freed: int = 0
    error: str | None = None
    note: str | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"found": self.found, "deleted": self.deleted}
        if self.bytes_found or self.bytes_freed:
            data["bytes_found"] = self.bytes_found
            data["bytes_freed"] = self.bytes_freed
        if self.error is not None:
            data["error"] = self.error
        if self.note is not None:
            data["note"] = self.note
        return data


@dataclass
class RetentionReport:
    dry_run: bool
    locked: bool = True
    categories: dict[str, CategoryReport] = field(default_factory=dict)

    @property
    def failed(self) -> bool:
        return any(category.error is not None for category in self.categories.values())

    def as_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "lock_acquired": self.locked,
            "categories": {name: category.as_dict() for name, category in self.categories.items()},
        }


class PurgeLockBusyError(RuntimeError):
    """Inne czyszczenie trzyma blokadę doradczą."""


# --- analizy -----------------------------------------------------------------------------------------------------


def _purge_analyses(engine: Engine, policy: RetentionPolicy, dry_run: bool) -> CategoryReport:
    report = CategoryReport("analyses")
    params = {"days": policy.analysis_days}
    if dry_run:
        with engine.connect() as connection:
            report.found = int(
                connection.execute(text(f"SELECT count(*) FROM analyses WHERE {_ANALYSIS_IDLE_SQL}"), params).scalar_one()
            )
        return report
    while True:
        with engine.begin() as connection:
            ids = [
                int(row[0])
                for row in connection.execute(
                    text(
                        f"SELECT id FROM analyses WHERE {_ANALYSIS_IDLE_SQL} "
                        "ORDER BY id LIMIT :batch FOR UPDATE SKIP LOCKED"
                    ),
                    {**params, "batch": policy.batch_size},
                )
            ]
            if not ids:
                return report
            for table, condition in _ANALYSIS_CHILDREN:
                connection.execute(text(f"DELETE FROM {table} WHERE {condition}"), {"ids": ids})  # noqa: S608
            connection.execute(
                text(
                    "INSERT INTO analysis_tombstones (analysis_id, reason) "
                    "SELECT unnest(CAST(:ids AS bigint[])), 'retention' ON CONFLICT DO NOTHING"
                ),
                {"ids": ids},
            )
            connection.execute(text("DELETE FROM analyses WHERE id = ANY(:ids)"), {"ids": ids})
        report.found += len(ids)
        report.deleted += len(ids)


# --- tabele bez zależności (liczniki limitera, cache modelu) ---------------------------------------------------------


def _purge_table_by_age(
    engine: Engine, name: str, table: str, column: str, interval_sql: str, params: dict[str, Any], batch: int, dry_run: bool
) -> CategoryReport:
    report = CategoryReport(name)
    where = f"{column} < now() - {interval_sql}"
    if dry_run:
        with engine.connect() as connection:
            report.found = int(connection.execute(text(f"SELECT count(*) FROM {table} WHERE {where}"), params).scalar_one())  # noqa: S608
        return report
    while True:
        with engine.begin() as connection:
            deleted = connection.execute(
                text(  # noqa: S608
                    f"DELETE FROM {table} WHERE ctid IN (SELECT ctid FROM {table} WHERE {where} LIMIT :batch)"
                ),
                {**params, "batch": batch},
            ).rowcount
        report.found += int(deleted)
        report.deleted += int(deleted)
        if deleted < batch:
            return report


def _purge_api_jobs(engine: Engine, policy: RetentionPolicy, dry_run: bool) -> CategoryReport:
    """Partie (z elementami przez CASCADE) i pojedyncze zlecenia publicznego API starsze niż ``api_job_days``."""
    params = {"days": policy.api_job_days}
    interval = "make_interval(days => :days)"
    batches = _purge_table_by_age(engine, "api_jobs", "api_batches", "created_at", interval, params, policy.batch_size, dry_run)
    singles = CategoryReport("api_jobs")
    where = f"batch_id IS NULL AND created_at < now() - {interval}"
    if dry_run:
        with engine.connect() as connection:
            singles.found = int(connection.execute(text(f"SELECT count(*) FROM api_jobs WHERE {where}"), params).scalar_one())  # noqa: S608
    else:
        while True:
            with engine.begin() as connection:
                deleted = connection.execute(
                    text(f"DELETE FROM api_jobs WHERE id IN (SELECT id FROM api_jobs WHERE {where} LIMIT :batch)"),  # noqa: S608
                    {**params, "batch": policy.batch_size},
                ).rowcount
            singles.found += int(deleted)
            singles.deleted += int(deleted)
            if deleted < policy.batch_size:
                break
    return CategoryReport(
        "api_jobs", found=batches.found + singles.found, deleted=batches.deleted + singles.deleted, error=batches.error or singles.error
    )


def _purge_watches(engine: Engine, policy: RetentionPolicy, dry_run: bool) -> CategoryReport:
    """Obserwacje po terminie ważności (z dziennikiem przez CASCADE) i wpisy dziennika starsze niż ``watch_diff_days``."""
    expired = _purge_table_by_age(
        engine, "watches", "watches", "expires_at", "make_interval(days => 0)", {}, policy.batch_size, dry_run
    )
    diffs = _purge_table_by_age(
        engine, "watches", "analysis_diffs", "created_at", "make_interval(days => :days)",
        {"days": policy.watch_diff_days}, policy.batch_size, dry_run,
    )
    return CategoryReport(
        "watches", found=expired.found + diffs.found, deleted=expired.deleted + diffs.deleted, error=expired.error or diffs.error
    )


# --- pliki -------------------------------------------------------------------------------------------------------


def _remove_empty_dirs(root: Path) -> None:
    for directory, _subdirectories, _files in os.walk(root, topdown=False):
        path = Path(directory)
        if path == root:
            continue
        try:
            path.rmdir()  # tylko pusty katalog; niepusty zgłasza OSError
        except OSError:
            continue


def _purge_tile_cache(policy: RetentionPolicy, dry_run: bool, root: Path | None = None, protected: Path | None = None) -> CategoryReport:
    report = CategoryReport("tile_cache")
    cache_root = root if root is not None else Path(settings.map_tile_cache_dir)
    if not cache_root.is_dir():
        report.note = "katalog cache kafli nie istnieje"
        return report
    if protected is None and settings.terrain_tiles_cache_dir:
        protected = Path(settings.terrain_tiles_cache_dir)
    protected_resolved = protected.resolve() if protected is not None else None
    cutoff = time.time() - policy.tile_cache_days * 86_400
    for directory, subdirectories, files in os.walk(cache_root):
        current = Path(directory)
        if protected_resolved is not None:
            subdirectories[:] = [name for name in subdirectories if (current / name).resolve() != protected_resolved]
        for name in files:
            path = current / name
            try:
                stat = path.stat()
                if stat.st_mtime >= cutoff:
                    continue
                report.found += 1
                report.bytes_found += stat.st_size
                if not dry_run:
                    path.unlink()
                    report.deleted += 1
                    report.bytes_freed += stat.st_size
            except FileNotFoundError:
                continue  # usunięty równolegle (np. przez przycinanie w aplikacji)
    if not dry_run:
        _remove_empty_dirs(cache_root)
    return report


def _purge_import_artifacts(engine: Engine, policy: RetentionPolicy, dry_run: bool, root: Path | None = None) -> CategoryReport:
    report = CategoryReport("import_artifacts")
    store_root = (root if root is not None else Path(settings.import_artifact_storage_dir)).resolve()
    with engine.connect() as connection:
        rows = connection.execute(
            _ARTIFACT_CANDIDATES_SQL,
            {"keep": policy.artifact_keep_releases, "age_days": policy.artifact_min_age_days},
        ).all()
    for _artifact_id, uri, size_bytes in rows:
        path = Path(uri)
        try:
            resolved = path.resolve()
            if not resolved.is_relative_to(store_root) or not resolved.is_file():
                continue  # inny magazyn, adres sieciowy albo plik już usunięty
            size = resolved.stat().st_size or int(size_bytes)
            report.found += 1
            report.bytes_found += size
            if dry_run:
                continue
            resolved.unlink()
            report.deleted += 1
            report.bytes_freed += size
            try:
                resolved.parent.rmdir()  # katalog skrótu, jeśli pusty
            except OSError:
                pass
        except FileNotFoundError:
            continue
    return report


# --- całość -----------------------------------------------------------------------------------------------------


def _acquire_lock(lock_engine: Engine, timeout_seconds: float) -> Connection:
    connection = lock_engine.connect()
    deadline = time.monotonic() + timeout_seconds
    while not connection.execute(_LOCK_SQL, {"key": LOCK_KEY}).scalar():
        if time.monotonic() >= deadline:
            connection.close()
            raise PurgeLockBusyError("Inne czyszczenie retencji jest w toku.")
        time.sleep(0.2)
    return connection


def purge(
    *,
    dry_run: bool,
    policy: RetentionPolicy | None = None,
    only: set[str] | None = None,
    engine: Engine | None = None,
    lock_engine: Engine | None = None,
    lock_timeout_seconds: float = 0.0,
    tile_cache_dir: Path | None = None,
    artifact_dir: Path | None = None,
    protected_tile_dir: Path | None = None,
) -> RetentionReport:
    """Wykonuje (albo tylko liczy) czyszczenie; zgłasza ``PurgeLockBusyError``, gdy trwa inne czyszczenie."""
    from app.db.session import advisory_lock_engine
    from app.db.session import engine as default_engine

    active_policy = policy or RetentionPolicy.from_settings()
    db_engine = engine or default_engine
    selected = set(CATEGORIES) if only is None else set(only)
    unknown = selected - set(CATEGORIES)
    if unknown:
        raise ValueError(f"Nieznane kategorie retencji: {', '.join(sorted(unknown))}.")

    report = RetentionReport(dry_run=dry_run)
    lock: Connection | None = None
    if not dry_run:
        lock = _acquire_lock(lock_engine or advisory_lock_engine(), lock_timeout_seconds)
    try:
        steps: dict[str, Callable[[], CategoryReport]] = {
            "analyses": lambda: _purge_analyses(db_engine, active_policy, dry_run),
            "rate_limit_counters": lambda: _purge_table_by_age(
                db_engine, "rate_limit_counters", "rate_limit_counters", "window_start",
                "make_interval(hours => :hours)", {"hours": active_policy.rate_limit_counter_hours},
                active_policy.batch_size, dry_run,
            ),
            "analysis_jobs": lambda: _purge_table_by_age(
                db_engine, "analysis_jobs", "analysis_jobs", "finished_at",
                "make_interval(hours => :hours)", {"hours": active_policy.analysis_job_hours},
                active_policy.batch_size, dry_run,
            ),
            "api_jobs": lambda: _purge_api_jobs(db_engine, active_policy, dry_run),
            "watches": lambda: _purge_watches(db_engine, active_policy, dry_run),
            "llm_cache": lambda: _purge_table_by_age(
                db_engine, "llm_cache", "mpzp_llm_extractions", "created_at",
                "make_interval(days => :days)", {"days": active_policy.llm_cache_days},
                active_policy.batch_size, dry_run,
            ),
            "tile_cache": lambda: _purge_tile_cache(active_policy, dry_run, tile_cache_dir, protected_tile_dir),
            "import_artifacts": lambda: _purge_import_artifacts(db_engine, active_policy, dry_run, artifact_dir),
        }
        for name in CATEGORIES:
            if name not in selected:
                continue
            try:
                category = steps[name]()
            except Exception as exc:  # noqa: BLE001 - jedna kategoria nie zatrzymuje pozostałych
                logger.exception("retention_category_failed category=%s", name)
                category = CategoryReport(name, error=f"{type(exc).__name__}")
            report.categories[name] = category
    finally:
        if lock is not None:
            try:
                lock.execute(_UNLOCK_SQL, {"key": LOCK_KEY})
            finally:
                lock.close()
    return report
