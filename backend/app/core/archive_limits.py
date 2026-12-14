"""Konfigurowalne limity ZIP dla ścieżek pobierających archiwa z sieci (D-12, #382).

``app.shared.safe_archive`` jest wolny od konfiguracji, więc wartości z ``settings`` (stopień kompresji) łączy
tutaj cienka fabryka. Rozmiary (pojedynczy wpis, łącznie po rozpakowaniu) podaje każda ścieżka osobno, bo
dokument MPZP (50 MiB) i paczka słownika adresowego (2 GiB) mają inne, uzasadnione budżety.
"""

from __future__ import annotations

from app.core.settings import settings
from app.shared.safe_archive import ArchiveLimits

_MIB = 1024 * 1024


def archive_limits(
    *,
    max_total_uncompressed_bytes: int = 50 * _MIB,
    max_entry_uncompressed_bytes: int | None = None,
    max_entries: int = 512,
) -> ArchiveLimits:
    """Limity archiwum z jawnym budżetem rozmiaru i globalnym, konfigurowalnym limitem stopnia kompresji."""
    return ArchiveLimits(
        max_entries=max_entries,
        max_total_uncompressed_bytes=max_total_uncompressed_bytes,
        max_entry_uncompressed_bytes=(
            max_total_uncompressed_bytes if max_entry_uncompressed_bytes is None else max_entry_uncompressed_bytes
        ),
        max_compression_ratio=settings.archive_max_compression_ratio,
        compression_ratio_floor_bytes=settings.archive_compression_ratio_floor_bytes,
    )
