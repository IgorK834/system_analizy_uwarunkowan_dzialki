"""Przypadek użycia: import jednej partycji pozwoleń z pliku zbiorczego GUNB RWDZ (BK-804).

Port ``PermitFileSource`` ukrywa HTTP, a ``PermitRepository`` — bazę. Przebieg: ``HEAD`` (nagłówki źródła) → pominięcie bez
pobierania, gdy plik się nie zmienił → pobranie z limitem rozmiaru → pominięcie, gdy SHA-256 pliku jest znany → strumieniowy
odczyt CSV z ZIP (jedna transakcja wymiany partycji). Plik tymczasowy jest zawsze usuwany; surowy CSV (z danymi osobowymi) nie jest
nigdzie zapisywany poza strumieniem odczytu.
"""

from __future__ import annotations

import csv
import io
import time
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from app.modules.imports.domain.gunb_permits import (
    CSV_DELIMITER,
    PARSER_VERSION,
    ParseStats,
    PartitionSpec,
    PermitContractError,
    PermitRow,
    header_index,
    parse_row,
)

MAX_UNCOMPRESSED_BYTES = 4 * 1024**3  # największy zmierzony plik: ok. 0,7 GB CSV; limit chroni przed „bombą” ZIP
MAX_COMPRESSION_RATIO = 60  # zmierzone: 312 MB / 35,8 MB = 8,7×; wartość znacznie większa jest podejrzana


class PermitImportError(RuntimeError):
    """Błąd importu z kodem przyczyny (``contract_*`` — wada danych źródła, ``download_*`` — transport)."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class RemoteFile:
    url: str
    size_bytes: int | None
    last_modified: datetime | None
    etag: str | None


@dataclass(frozen=True)
class LocalFile:
    path: Path
    url: str
    sha256: str
    size_bytes: int
    last_modified: datetime | None
    etag: str | None


@dataclass(frozen=True)
class StoredPartition:
    partition_key: str
    source_sha256: str
    source_last_modified: datetime | None
    source_etag: str | None
    parser_version: str
    rows_stored: int
    imported_at: datetime | None = None


class PermitFileSource(Protocol):
    def head(self, spec: PartitionSpec) -> RemoteFile: ...

    def download(self, spec: PartitionSpec, directory: Path) -> LocalFile: ...


class PermitRepository(Protocol):
    def stored(self, partition_key: str) -> StoredPartition | None: ...

    def replace_partition(self, spec: PartitionSpec, rows: Iterator[PermitRow], stats: ParseStats, file: LocalFile) -> int:
        """Atomowo wymienia rekordy partycji i jej opis; zwraca liczbę zapisanych rekordów (po scaleniu powtórzeń)."""
        ...


@dataclass
class PermitImportResult:
    partition_key: str
    status: str  # imported | unchanged
    reason: str | None = None
    rows_read: int = 0
    rows_kept: int = 0
    rows_stored: int = 0
    duplicates: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    unknown_vocabulary: dict[str, int] = field(default_factory=dict)
    bytes_downloaded: int = 0
    sha256: str | None = None
    seconds: float = 0.0

    def as_payload(self) -> dict[str, Any]:
        return {
            "partition": self.partition_key, "status": self.status, "reason": self.reason, "rows_read": self.rows_read,
            "rows_kept": self.rows_kept, "rows_stored": self.rows_stored, "duplicates_merged": self.duplicates,
            "rejected": dict(self.rejected), "unknown_vocabulary": dict(self.unknown_vocabulary),
            "bytes_downloaded": self.bytes_downloaded, "sha256": self.sha256, "seconds": round(self.seconds, 1),
        }


def _unchanged(stored: StoredPartition, remote: RemoteFile) -> bool:
    """Plik bez zmian: znane ETag albo ``Last-Modified`` źródła i ta sama wersja parsera (zmiana parsera wymusza ponowny import)."""
    if stored.parser_version != PARSER_VERSION:
        return False
    if remote.etag and stored.source_etag:
        return remote.etag == stored.source_etag
    return bool(remote.last_modified and stored.source_last_modified and remote.last_modified == stored.source_last_modified)


def iter_rows(path: Path, spec: PartitionSpec, stats: ParseStats) -> Iterator[PermitRow]:
    """Strumieniowy odczyt CSV z ZIP: jeden plik CSV, limity rozmiaru, kontrola nagłówka; nic nie jest rozpakowywane na dysk."""
    csv.field_size_limit(10**7)
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise PermitImportError("contract_not_a_zip", "Pobrany plik nie jest archiwum ZIP.") from exc
    with archive:
        members = [info for info in archive.infolist() if info.filename.lower().endswith(".csv") and not info.is_dir()]
        if len(members) != 1:
            raise PermitImportError("contract_zip_members", f"Archiwum ma {len(members)} plików CSV (oczekiwano 1).")
        member = members[0]
        if member.file_size > MAX_UNCOMPRESSED_BYTES:
            raise PermitImportError("contract_csv_too_large", f"CSV ma {member.file_size} B po rozpakowaniu (limit {MAX_UNCOMPRESSED_BYTES}).")
        if member.compress_size and member.file_size / member.compress_size > MAX_COMPRESSION_RATIO:
            raise PermitImportError("contract_compression_ratio", "Stosunek rozpakowania archiwum jest podejrzanie wysoki.")
        with archive.open(member) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            reader = csv.reader(text, delimiter=CSV_DELIMITER, quotechar='"')
            header = next(reader, None)
            if header is None:
                raise PermitImportError("contract_empty_csv", "Plik CSV jest pusty.")
            try:
                index = header_index(spec.kind, header)
            except PermitContractError as exc:
                raise PermitImportError("contract_columns", str(exc)) from exc
            width = len(header)
            for row in reader:
                if len(row) != width:  # uszkodzony wiersz: nie zgadujemy, do którego pola należą dane
                    stats.rows_read += 1
                    stats.reject("malformed_row")
                    continue
                parsed = parse_row(spec.kind, index, row, stats)
                if parsed is not None:
                    yield parsed


def import_partition(
    spec: PartitionSpec,
    source: PermitFileSource,
    repository: PermitRepository,
    workdir: Path,
    *,
    force: bool = False,
    clock: Callable[[], float] = time.monotonic,
) -> PermitImportResult:
    started = clock()
    stored = repository.stored(spec.key)
    remote = source.head(spec)
    if stored is not None and not force and _unchanged(stored, remote):
        return PermitImportResult(
            spec.key, "unchanged", "source_headers_match", rows_stored=stored.rows_stored, sha256=stored.source_sha256,
            seconds=clock() - started,
        )
    workdir.mkdir(parents=True, exist_ok=True)
    local = source.download(spec, workdir)
    try:
        if stored is not None and not force and stored.parser_version == PARSER_VERSION and stored.source_sha256 == local.sha256:
            return PermitImportResult(
                spec.key, "unchanged", "sha256_match", rows_stored=stored.rows_stored, bytes_downloaded=local.size_bytes,
                sha256=local.sha256, seconds=clock() - started,
            )
        stats = ParseStats()
        stored_rows = repository.replace_partition(spec, iter_rows(local.path, spec, stats), stats, local)
        return PermitImportResult(
            spec.key, "imported", rows_read=stats.rows_read, rows_kept=stats.rows_kept, rows_stored=stored_rows,
            duplicates=stats.rows_kept - stored_rows, rejected=dict(stats.rejected),
            unknown_vocabulary=dict(stats.unknown_vocabulary), bytes_downloaded=local.size_bytes, sha256=local.sha256,
            seconds=clock() - started,
        )
    finally:
        local.path.unlink(missing_ok=True)  # surowy plik (z danymi osobowymi) nie zostaje na dysku
