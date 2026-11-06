"""Adaptery importu pozwoleń GUNB (BK-804): pobranie pliku ZIP z allowlisty hosta i atomowa wymiana partycji w PostgreSQL.

Pobranie: wyłącznie ``https`` i host z zasobu katalogu źródeł (``gunb_rwdz``), bez śledzenia przekierowań, z limitem rozmiaru
liczonym nagłówkiem i faktycznym odczytem; SHA-256 liczony w trakcie zapisu. Zapis: ``COPY`` do tabeli tymczasowej, następnie —
w tej samej transakcji — usunięcie starych rekordów partycji i wstawienie scalonych (DISTINCT ON dokument × działka). Błąd w
dowolnym miejscu wycofuje transakcję i zostawia poprzednią wersję partycji.
"""

from __future__ import annotations

import csv
import hashlib
import io
from collections.abc import Callable, Iterator
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import urljoin, urlsplit

import httpx
from sqlalchemy import CursorResult, text
from sqlalchemy.orm import Session

from app.modules.imports.application.gunb_import import (
    LocalFile,
    PermitImportError,
    RemoteFile,
    StoredPartition,
)
from app.modules.imports.domain.gunb_permits import PARSER_VERSION, ParseStats, PartitionSpec, PermitRow

CHUNK_BYTES = 1024 * 1024
DEFAULT_MAX_BYTES = 1024**3  # największy zmierzony plik ma 36 MB; limit chroni przed podmianą na nieproporcjonalnie duży
COPY_BATCH_ROWS = 50_000

_COLUMNS = (
    "permit_id", "office_number", "authority", "document_kind", "status", "filed_date", "decision_date", "decision_number",
    "parcel_identifier", "category", "project_type", "scope", "volume_m3",
)


def _parse_http_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None


class HttpPermitFileSource:
    """Pliki zbiorcze GUNB: ``<base_url>pliki_pobranie/<plik>.zip`` (adres bazowy z katalogu źródeł)."""

    def __init__(self, base_url: str, *, client: httpx.Client | None = None, timeout_seconds: float = 600.0, max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        parts = urlsplit(base_url)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("Adres bazowy plików pozwoleń musi być bezwzględnym adresem https.")
        self._base = base_url if base_url.endswith("/") else base_url + "/"
        self._host = parts.hostname
        self._client = client
        self._timeout = timeout_seconds
        self._max_bytes = max_bytes

    def _url(self, spec: PartitionSpec) -> str:
        url = urljoin(self._base, spec.url_path)
        if urlsplit(url).hostname != self._host:
            raise PermitImportError("download_host", "Adres pliku wskazuje host spoza allowlisty.")
        return url

    def _http(self) -> tuple[httpx.Client, bool]:
        if self._client is not None:
            return self._client, False
        return httpx.Client(timeout=httpx.Timeout(self._timeout, connect=10.0), follow_redirects=False), True

    def head(self, spec: PartitionSpec) -> RemoteFile:
        url = self._url(spec)
        client, owned = self._http()
        try:
            response = client.head(url)
        except httpx.HTTPError as exc:
            raise PermitImportError("download_transport", f"Błąd połączenia przy sprawdzaniu pliku ({type(exc).__name__}).") from exc
        finally:
            if owned:
                client.close()
        if response.status_code != 200:
            raise PermitImportError(f"download_http_{response.status_code}", f"Serwer zwrócił HTTP {response.status_code} dla HEAD.")
        length = response.headers.get("content-length")
        return RemoteFile(
            url, int(length) if length and length.isdigit() else None, _parse_http_date(response.headers.get("last-modified")),
            response.headers.get("etag"),
        )

    def download(self, spec: PartitionSpec, directory: Path) -> LocalFile:
        url = self._url(spec)
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{spec.key}.zip"
        digest, size = hashlib.sha256(), 0
        client, owned = self._http()
        try:
            with client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise PermitImportError(f"download_http_{response.status_code}", f"Serwer zwrócił HTTP {response.status_code}.")
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > self._max_bytes:
                    raise PermitImportError("download_too_large", f"Plik ma {declared} B, limit to {self._max_bytes} B.")
                last_modified, etag = _parse_http_date(response.headers.get("last-modified")), response.headers.get("etag")
                with open(target, "wb") as handle:
                    for chunk in response.iter_bytes(CHUNK_BYTES):
                        size += len(chunk)
                        if size > self._max_bytes:
                            raise PermitImportError("download_too_large", f"Plik przekroczył limit {self._max_bytes} B w trakcie pobierania.")
                        digest.update(chunk)
                        handle.write(chunk)
        except httpx.HTTPError as exc:
            target.unlink(missing_ok=True)
            raise PermitImportError("download_transport", f"Błąd połączenia przy pobieraniu pliku ({type(exc).__name__}).") from exc
        except PermitImportError:
            target.unlink(missing_ok=True)
            raise
        finally:
            if owned:
                client.close()
        if size == 0:
            target.unlink(missing_ok=True)
            raise PermitImportError("download_empty", "Serwer zwrócił pusty plik.")
        return LocalFile(target, url, digest.hexdigest(), size, last_modified, etag)


def _row_values(row: PermitRow) -> list[object]:
    return [
        row.permit_id, row.office_number, row.authority, row.document_kind, row.status, row.filed_date, row.decision_date,
        row.decision_number, row.parcel_identifier, row.category, row.project_type, row.scope, row.volume_m3,
    ]


class SqlPermitRepository:
    """Repozytorium rekordów pozwoleń w PostgreSQL (psycopg2 ``COPY``)."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def stored(self, partition_key: str) -> StoredPartition | None:
        with self._session_factory() as session:
            row = session.execute(
                text(
                    "SELECT partition_key, source_sha256, source_last_modified, source_etag, parser_version, rows_stored, imported_at "
                    "FROM permit_partitions WHERE partition_key = :key"
                ),
                {"key": partition_key},
            ).first()
        if row is None:
            return None
        return StoredPartition(row[0], row[1], row[2], row[3], row[4], int(row[5]), row[6])

    def replace_partition(self, spec: PartitionSpec, rows: Iterator[PermitRow], stats: ParseStats, file: LocalFile) -> int:
        with self._session_factory() as session, session.begin():
            cursor = session.connection().connection.cursor()
            cursor.execute(
                "CREATE TEMP TABLE permit_staging (permit_id text, office_number text, authority text, document_kind text, "
                "status text, filed_date date, decision_date date, decision_number text, parcel_identifier text, category text, "
                "project_type text, scope text, volume_m3 numeric(14,2)) ON COMMIT DROP"
            )
            copy_sql = f"COPY permit_staging ({', '.join(_COLUMNS)}) FROM STDIN WITH (FORMAT csv, NULL '')"
            buffer, pending = io.StringIO(), 0
            writer = csv.writer(buffer, lineterminator="\n")
            for row in rows:
                writer.writerow(["" if value is None else value for value in _row_values(row)])
                pending += 1
                if pending >= COPY_BATCH_ROWS:
                    buffer.seek(0)
                    cursor.copy_expert(copy_sql, buffer)
                    buffer.seek(0)
                    buffer.truncate()
                    pending = 0
            if pending:
                buffer.seek(0)
                cursor.copy_expert(copy_sql, buffer)
            cursor.execute("SELECT max(coalesce(decision_date, filed_date)) FROM permit_staging")
            latest = cursor.fetchone()
            data_as_of = latest[0] if latest else None
            session.execute(
                text(
                    "INSERT INTO permit_partitions (partition_key, document_kind, source_file, source_url, source_sha256, "
                    "source_last_modified, source_etag, source_bytes, rows_read, rows_kept, rows_stored, duplicates, rejected, "
                    "unknown_vocabulary, parser_version, data_as_of, imported_at) VALUES (:key, :kind, :file, :url, :sha, :lm, :etag, "
                    ":bytes, :read, :kept, 0, 0, CAST(:rejected AS jsonb), CAST(:unknown AS jsonb), :parser, :as_of, now()) "
                    "ON CONFLICT (partition_key) DO UPDATE SET document_kind = EXCLUDED.document_kind, source_file = EXCLUDED.source_file, "
                    "source_url = EXCLUDED.source_url, source_sha256 = EXCLUDED.source_sha256, "
                    "source_last_modified = EXCLUDED.source_last_modified, source_etag = EXCLUDED.source_etag, "
                    "source_bytes = EXCLUDED.source_bytes, rows_read = EXCLUDED.rows_read, rows_kept = EXCLUDED.rows_kept, "
                    "rejected = EXCLUDED.rejected, unknown_vocabulary = EXCLUDED.unknown_vocabulary, "
                    "parser_version = EXCLUDED.parser_version, data_as_of = EXCLUDED.data_as_of, imported_at = now()"
                ),
                {
                    "key": spec.key, "kind": spec.kind, "file": spec.file_name, "url": file.url, "sha": file.sha256,
                    "lm": file.last_modified, "etag": file.etag, "bytes": file.size_bytes, "read": stats.rows_read,
                    "kept": stats.rows_kept, "rejected": _json(stats.rejected), "unknown": _json(stats.unknown_vocabulary),
                    "parser": PARSER_VERSION, "as_of": data_as_of,
                },
            )
            session.execute(text("DELETE FROM building_permits WHERE partition_key = :key"), {"key": spec.key})
            result = session.execute(
                text(
                    "INSERT INTO building_permits (partition_key, permit_id, office_number, authority, document_kind, status, "
                    "filed_date, decision_date, decision_number, parcel_identifier, category, project_type, scope, volume_m3) "
                    "SELECT DISTINCT ON (permit_id, parcel_identifier) :key, permit_id, left(office_number, 96), left(authority, 160), "
                    "document_kind, status, filed_date, decision_date, left(decision_number, 96), parcel_identifier, category, "
                    "project_type, scope, volume_m3 FROM permit_staging "
                    "ORDER BY permit_id, parcel_identifier, decision_date DESC NULLS LAST, filed_date DESC NULLS LAST"
                ),
                {"key": spec.key},
            )
            stored = int(cast("CursorResult[Any]", result).rowcount or 0)
            session.execute(
                text("UPDATE permit_partitions SET rows_stored = :stored, duplicates = :dups WHERE partition_key = :key"),
                {"stored": stored, "dups": max(stats.rows_kept - stored, 0), "key": spec.key},
            )
        return stored


def _json(value: dict[str, int]) -> str:
    import json

    return json.dumps(value, sort_keys=True)
