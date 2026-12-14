"""Współdzielona, bezpieczna ekstrakcja archiwów ZIP z niezaufanych źródeł.

Moduł jest jedynym dozwolonym miejscem logiki rozpakowywania ZIP dla wszystkich
warstw (ADR-001: ``app.shared`` mogą importować nawet warstwy ``domain``).
Używa wyłącznie biblioteki standardowej, aby pozostać wolnym od zależności
frameworka/ORM/HTTP i bezpiecznym do importu z każdej warstwy.

Chroni przed trzema klasami ataków na archiwa pobierane z sieci (BIP, WFS,
gminne pliki APP/GML):

1. **Zip Slip** — wpis o ścieżce absolutnej lub z segmentem ``..`` mógłby
   nadpisać plik poza katalogiem docelowym. Każda ścieżka jest normalizowana i
   odrzucana, jeśli wychodzi poza katalog docelowy.
2. **Zip bomb (rozmiar)** — sumaryczny i pojedynczy rozmiar po dekompresji ma
   twardy limit; przekroczenie przerywa ekstrakcję zanim zapełni dysk.
3. **Zip bomb (współczynnik kompresji)** — wpis o skrajnie wysokim stosunku
   rozmiaru rozpakowanego do spakowanego jest odrzucany, nawet jeśli mieści się
   w limicie sumarycznym.

Limity rozmiaru i współczynnika kompresji są egzekwowane **strumieniowo**, na
faktycznie wyprodukowanych bajtach (``ZipBudget``/``BoundedMemberReader``), a nie
tylko z nagłówków: nagłówek ``file_size`` jest deklaracją atakującego, a bomba
potrafi deklarować kilka kilobajtów i rozpakować się do gigabajtów (D-12, #382).
Przerwanie następuje po pierwszym fragmencie, który przekracza limit, zanim
dane trafią na dysk lub do pamięci w całości.

Wszystkie limity są jawne (``ArchiveLimits``), aby żaden odbiorca nie polegał na
magicznych liczbach ukrytych w kodzie (context.md pkt 12.10).
"""

from __future__ import annotations

import io
import os
import shutil
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

# Domyślne, konserwatywne limity. 50 MB jest zgodne z limitem pojedynczego
# dokumentu MPZP (app/services/mpzp_fetch.MPZP_MAX_DOCUMENT_SIZE_BYTES) i
# wystarcza dla realnych paczek GML/APP pojedynczej gminy.
_MB = 1024 * 1024


class UnsafeArchiveError(Exception):
    """Archiwum zostało odrzucone ze względów bezpieczeństwa.

    Podnoszone dla Zip Slip, przekroczenia limitu rozmiaru/liczby wpisów oraz
    podejrzanie wysokiego współczynnika kompresji (zip bomb). Jest to
    kontrolowany błąd bezpieczeństwa — wyższe warstwy nie powinny mylić go z
    błędem dostępności (uszkodzone archiwum sygnalizuje ``BadArchiveError``).
    """


class BadArchiveError(Exception):
    """Zawartość nie jest poprawnym archiwum ZIP."""


@dataclass(frozen=True)
class ArchiveLimits:
    """Jawne limity bezpieczeństwa rozpakowywania archiwum.

    - ``max_entries`` — maksymalna liczba wpisów (plików i katalogów),
    - ``max_total_uncompressed_bytes`` — łączny rozmiar po dekompresji,
    - ``max_entry_uncompressed_bytes`` — rozmiar pojedynczego wpisu,
    - ``max_compression_ratio`` — maksymalny stosunek rozmiaru rozpakowanego do
      spakowanego pojedynczego wpisu; wpisy o rozmiarze poniżej
      ``compression_ratio_floor_bytes`` są zwolnione z tej kontroli, bo bardzo
      małe pliki naturalnie mają wysoki, nieszkodliwy współczynnik.
    """

    max_entries: int = 512
    max_total_uncompressed_bytes: int = 50 * _MB
    max_entry_uncompressed_bytes: int = 50 * _MB
    max_compression_ratio: float = 200.0
    compression_ratio_floor_bytes: int = 4 * 1024


DEFAULT_LIMITS = ArchiveLimits()

# Uszkodzony strumień deflate (zlib.error), przedwczesny koniec danych (EOFError), nieobsługiwana metoda kompresji
# (NotImplementedError) i wpis zaszyfrowany (RuntimeError z zipfile) to wada archiwum, nie błąd programu.
_CORRUPT_ARCHIVE_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError)


class ZipBudget:
    """Łączny budżet bajtów po dekompresji wspólny dla wszystkich wpisów jednego archiwum.

    Licznik rośnie o *faktycznie* odczytane bajty, więc fałszywe nagłówki nie pomagają
    atakującemu. Jeden obiekt na archiwum.
    """

    def __init__(self, limits: ArchiveLimits) -> None:
        self.limits = limits
        self.consumed = 0

    def charge(self, name: str, produced_in_entry: int, chunk: int, compressed_size: int) -> None:
        """Rejestruje ``chunk`` bajtów wpisu ``name``; podnosi ``UnsafeArchiveError`` przy naruszeniu limitu."""
        limits = self.limits
        self.consumed += chunk
        if produced_in_entry > limits.max_entry_uncompressed_bytes:
            raise UnsafeArchiveError(
                f"Wpis {name!r} po dekompresji przekracza limit {limits.max_entry_uncompressed_bytes} B."
            )
        if self.consumed > limits.max_total_uncompressed_bytes:
            raise UnsafeArchiveError(
                f"Rozpakowana zawartość archiwum przekracza limit {limits.max_total_uncompressed_bytes} B."
            )
        if (
            produced_in_entry >= limits.compression_ratio_floor_bytes
            and produced_in_entry > limits.max_compression_ratio * max(compressed_size, 1)
        ):
            raise UnsafeArchiveError(
                f"Wpis {name!r} ma podejrzany współczynnik kompresji "
                f"(limit {limits.max_compression_ratio:g}, zip bomb)."
            )


class BoundedMemberReader(io.RawIOBase):
    """Strumień wpisu ZIP, który liczy bajty po dekompresji i przerywa po przekroczeniu limitów.

    Mianownikiem współczynnika są bajty *faktycznie pobrane* z archiwum (``ZipExtFile._compress_left``),
    a nie ``compress_size`` z nagłówka: atakujący może zawyżyć ten nagłówek (zaniżając stosunek) i dopełnić
    wpis śmieciami, a mała, realna porcja deflate i tak rozpakuje się do gigabajtów. Gdy atrybut jest
    niedostępny (inna wersja stdlib), używany jest rozmiar z nagłówka.
    """

    # Mały fragment ogranicza nadmiar: ``zipfile`` pobiera surowe bajty porcjami proporcjonalnymi do żądanego odczytu,
    # więc przy limicie stosunku R bomba zdąży wyprodukować najwyżej ~R * CHUNK bajtów, zanim zostanie zatrzymana.
    CHUNK = 16 * 1024

    def __init__(self, archive: zipfile.ZipFile, info: zipfile.ZipInfo, name: str, budget: ZipBudget) -> None:
        super().__init__()
        self._source = archive.open(info)
        self._name = name
        self._budget = budget
        self._compressed = info.compress_size
        self._produced = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        view = memoryview(buffer).cast("B")
        chunk = self._source.read(min(len(view), self.CHUNK))
        if chunk:
            self._produced += len(chunk)
            remaining = getattr(self._source, "_compress_left", None)
            pulled = self._compressed if remaining is None else self._compressed - remaining
            self._budget.charge(self._name, self._produced, len(chunk), pulled)
            view[: len(chunk)] = chunk
        return len(chunk)

    def close(self) -> None:
        try:
            source = getattr(self, "_source", None)
            if source is not None:
                source.close()
        finally:
            super().close()


def read_member_bounded(
    archive: zipfile.ZipFile, info: zipfile.ZipInfo, name: str, budget: ZipBudget
) -> bytes:
    """Czyta cały wpis do pamięci pod strumieniowym limitem rozmiaru i współczynnika kompresji."""
    with BoundedMemberReader(archive, info, name, budget) as reader:
        parts: list[bytes] = []
        while True:
            chunk = reader.read(BoundedMemberReader.CHUNK)
            if not chunk:
                break
            parts.append(chunk)
    return b"".join(parts)


def safe_member_path(member_name: str) -> str | None:
    """Zwraca znormalizowaną, bezpieczną ścieżkę wpisu albo ``None``.

    Odrzuca ścieżki absolutne oraz zawierające segment ``..`` (ochrona Zip
    Slip). Backslashe są normalizowane do ``/`` (archiwa z Windows). Zwrócona
    wartość jest relatywną ścieżką POSIX bezpieczną do połączenia z katalogiem
    docelowym.
    """
    normalized = member_name.replace("\\", "/").strip()
    if not normalized:
        return None
    pure = PurePosixPath(normalized)
    if pure.is_absolute():
        return None
    parts = pure.parts
    if any(part == ".." for part in parts):
        return None
    # Pomijamy zbędne segmenty "." i puste, budując czystą ścieżkę relatywną.
    cleaned = [part for part in parts if part not in (".", "")]
    if not cleaned:
        return None
    return "/".join(cleaned)


def _iter_safe_infos(
    archive: zipfile.ZipFile,
    limits: ArchiveLimits,
    allowed_suffixes: tuple[str, ...] | None,
) -> Iterator[tuple[zipfile.ZipInfo, str]]:
    """Waliduje wpisy archiwum i zwraca pary (info, bezpieczna_ścieżka).

    Egzekwuje limity liczby wpisów, rozmiaru sumarycznego/pojedynczego oraz
    współczynnika kompresji. Katalogi i wpisy o rozszerzeniu spoza
    ``allowed_suffixes`` są pomijane (nie wliczają się do plików wynikowych, ale
    wliczają się do limitu liczby wpisów, aby archiwum z milionem pustych
    katalogów również zostało odrzucone).
    """
    infos = archive.infolist()
    if len(infos) > limits.max_entries:
        raise UnsafeArchiveError(
            f"Archiwum ma {len(infos)} wpisów, limit to {limits.max_entries}."
        )

    total = 0
    for info in infos:
        safe_name = safe_member_path(info.filename)
        if safe_name is None:
            raise UnsafeArchiveError(
                "Archiwum zawiera ścieżkę mogącą prowadzić do Zip Slip: "
                f"{info.filename!r}."
            )
        if info.is_dir():
            continue

        if info.file_size > limits.max_entry_uncompressed_bytes:
            raise UnsafeArchiveError(
                f"Wpis {safe_name!r} po dekompresji ma {info.file_size} B, "
                f"limit to {limits.max_entry_uncompressed_bytes} B."
            )
        total += info.file_size
        if total > limits.max_total_uncompressed_bytes:
            raise UnsafeArchiveError(
                "Rozpakowana zawartość archiwum przekracza limit "
                f"{limits.max_total_uncompressed_bytes} B."
            )
        # Współczynnik kompresji liczymy tylko dla wpisów powyżej progu — bardzo
        # małe pliki mają naturalnie wysoki, nieszkodliwy współczynnik.
        if (
            info.file_size >= limits.compression_ratio_floor_bytes
            and info.compress_size > 0
        ):
            ratio = info.file_size / info.compress_size
            if ratio > limits.max_compression_ratio:
                raise UnsafeArchiveError(
                    f"Wpis {safe_name!r} ma podejrzany współczynnik kompresji "
                    f"{ratio:.1f} (limit {limits.max_compression_ratio})."
                )

        if allowed_suffixes is not None and not safe_name.lower().endswith(
            allowed_suffixes
        ):
            continue
        yield info, safe_name


def _normalize_suffixes(
    allowed_suffixes: Iterable[str] | None,
) -> tuple[str, ...] | None:
    if allowed_suffixes is None:
        return None
    return tuple(suffix.lower() for suffix in allowed_suffixes)


def _open_zip(content: bytes | str | os.PathLike[str]) -> zipfile.ZipFile:
    """Archiwum z pamięci (bajty) albo z pliku na dysku (duże paczki nie muszą być wczytywane w całości)."""
    if isinstance(content, (bytes, bytearray)):
        return zipfile.ZipFile(io.BytesIO(content))
    return zipfile.ZipFile(content)


def extract_zip(
    content: bytes | str | os.PathLike[str],
    destination: str | Path,
    *,
    limits: ArchiveLimits = DEFAULT_LIMITS,
    allowed_suffixes: Iterable[str] | None = None,
) -> list[Path]:
    """Bezpiecznie rozpakowuje archiwum ZIP z pamięci do katalogu docelowego.

    Zwraca listę ścieżek wypakowanych plików (bez katalogów) w kolejności
    występowania w archiwum. Jeśli podano ``allowed_suffixes``, wypakowywane są
    wyłącznie pliki o tych rozszerzeniach (np. ``('.gml',)``), ale limity
    bezpieczeństwa są liczone dla całego archiwum.

    Podnosi ``UnsafeArchiveError`` przy naruszeniu bezpieczeństwa oraz
    ``BadArchiveError``, gdy dane nie są poprawnym ZIP.
    """
    destination_root = Path(destination).resolve()
    destination_root.mkdir(parents=True, exist_ok=True)
    suffixes = _normalize_suffixes(allowed_suffixes)
    extracted: list[Path] = []
    try:
        with _open_zip(content) as archive:
            budget = ZipBudget(limits)
            for info, safe_name in _iter_safe_infos(archive, limits, suffixes):
                target = (destination_root / safe_name).resolve()
                # Druga linia obrony: nawet po walidacji ścieżki upewniamy się,
                # że rozwiązany cel nie wyszedł poza katalog docelowy.
                if (
                    target != destination_root
                    and destination_root not in target.parents
                ):
                    raise UnsafeArchiveError(
                        f"Ścieżka wpisu {safe_name!r} wychodzi poza katalog docelowy."
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                with BoundedMemberReader(archive, info, safe_name, budget) as source, open(target, "wb") as handle:
                    shutil.copyfileobj(source, handle, BoundedMemberReader.CHUNK)
                extracted.append(target)
    except _CORRUPT_ARCHIVE_ERRORS as exc:
        raise BadArchiveError("Zawartość nie jest poprawnym archiwum ZIP.") from exc
    return extracted


def read_zip_members(
    content: bytes,
    *,
    limits: ArchiveLimits = DEFAULT_LIMITS,
    allowed_suffixes: Iterable[str] | None = None,
) -> list[tuple[str, bytes]]:
    """Zwraca bezpieczne wpisy archiwum jako pary (ścieżka, zawartość) w pamięci.

    Wariant dla odbiorców, którzy nie chcą zapisu na dysk. Egzekwuje te same
    limity co ``extract_zip``.
    """
    suffixes = _normalize_suffixes(allowed_suffixes)
    members: list[tuple[str, bytes]] = []
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            budget = ZipBudget(limits)
            for info, safe_name in _iter_safe_infos(archive, limits, suffixes):
                members.append((safe_name, read_member_bounded(archive, info, safe_name, budget)))
    except _CORRUPT_ARCHIVE_ERRORS as exc:
        raise BadArchiveError("Zawartość nie jest poprawnym archiwum ZIP.") from exc
    return members
