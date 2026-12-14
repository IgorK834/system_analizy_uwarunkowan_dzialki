"""ZIP: limity stopnia kompresji i łącznego rozmiaru egzekwowane strumieniowo (D-12, #382).

Nagłówki archiwum to deklaracja źródła. Testy budują archiwa, w których nagłówki kłamią (zawyżony ``compress_size``,
zaniżony ``file_size``), oraz klasyczną bombę (mały plik, ogromna treść), i sprawdzają, że ścieżki MPZP, POG i słownika
adresowego kończą kontrolowanym błędem domenowym po przeczytaniu ograniczonej liczby bajtów, a poprawne archiwa przechodzą.
"""

from __future__ import annotations

import io
import random
import struct
import zipfile
from pathlib import Path

import pytest

from app.modules.location.infrastructure.dictionary_import import (
    AddressIndexImportError,
    iter_address_records_from_zip,
)
from app.services.mpzp_fetch import MpzpDocumentSecurityError, _extract_best_pdf_from_zip
from app.services.pog_fetch import PogVectorSecurityError, _extract_vector_entries_from_zip
from app.shared.safe_archive import (
    ArchiveLimits,
    BoundedMemberReader,
    UnsafeArchiveError,
    ZipBudget,
    extract_zip,
    read_zip_members,
)

_MIB = 1024 * 1024


def _zip(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _bomb(size: int) -> bytes:
    """Realna bomba: ``size`` zer deflate'owanych do kilkudziesięciu KB."""
    return _zip({"plan.pdf": b"%PDF-1.4\n" + b"\x00" * size})


def _lying_header(archive: bytes, *, compress_size: int | None = None, file_size: int | None = None) -> bytes:
    """Podmienia rozmiary w nagłówku lokalnym i katalogu centralnym (atakujący kontroluje oba)."""
    data = bytearray(archive)
    for signature, comp_off, size_off in ((b"PK\x03\x04", 18, 22), (b"PK\x01\x02", 20, 24)):
        position = data.find(signature)
        while position != -1:
            if compress_size is not None:
                struct.pack_into("<I", data, position + comp_off, compress_size)
            if file_size is not None:
                struct.pack_into("<I", data, position + size_off, file_size)
            position = data.find(signature, position + 4)
    return bytes(data)


def test_bomb_is_stopped_after_reading_a_small_fraction_of_the_declared_content(tmp_path: Path) -> None:
    bomb = _bomb(200 * _MIB)  # ~200 MiB zer, archiwum ~200 KB
    assert len(bomb) < 400_000
    with zipfile.ZipFile(io.BytesIO(bomb)) as archive:
        info = archive.infolist()[0]
        budget = ZipBudget(ArchiveLimits(max_compression_ratio=100.0))
        reader = BoundedMemberReader(archive, info, info.filename, budget)
        with pytest.raises(UnsafeArchiveError, match="współczynnik kompresji"):
            while reader.read(64 * 1024):
                pass
        reader.close()
    assert budget.consumed < 4 * _MIB  # ~ limit stosunku (100) x fragment (16 KiB)  # przerwane zanim treść urosła do setek MiB


def test_headers_that_hide_the_ratio_do_not_help_the_attacker(tmp_path: Path) -> None:
    """Zawyżony ``compress_size`` obniża stosunek z nagłówka, ale strumień jest liczony po faktycznie pobranych bajtach."""
    honest = _bomb(30 * _MIB)
    real_compressed = len(honest) - 200
    lying = _lying_header(honest, compress_size=real_compressed * 400)  # nagłówkowy stosunek ~ 0,25
    work = tmp_path / "work"
    # Wpis jest uszkodzony (nagłówek kłamie), więc akceptowalne są oba kontrolowane wyniki: limit albo błąd archiwum;
    # niedopuszczalne jest rozpakowanie 30 MiB na dysk.
    from app.shared.safe_archive import BadArchiveError

    with pytest.raises((UnsafeArchiveError, BadArchiveError)):
        extract_zip(lying, work, limits=ArchiveLimits(max_compression_ratio=100.0))
    written = sum(path.stat().st_size for path in work.rglob("*") if path.is_file()) if work.exists() else 0
    assert written < 8 * _MIB


def test_understated_file_size_cannot_smuggle_content_past_total_limit(tmp_path: Path) -> None:
    archive = _lying_header(_zip({"a.gml": b"<r>" + b"x" * (3 * _MIB) + b"</r>"}), file_size=100)
    with pytest.raises((UnsafeArchiveError, Exception)) as caught:
        extract_zip(archive, tmp_path / "w", limits=ArchiveLimits(max_total_uncompressed_bytes=1 * _MIB))
    assert not isinstance(caught.value, MemoryError)
    written = sum(p.stat().st_size for p in (tmp_path / "w").rglob("*") if p.is_file())
    assert written <= 1 * _MIB + 64 * 1024


def test_total_uncompressed_budget_is_shared_across_entries_and_counts_real_bytes() -> None:
    members = {f"{i}.gml": random.Random(i).randbytes(300_000) for i in range(4)}  # 4 x 300 kB nieściśliwych
    with pytest.raises(UnsafeArchiveError, match="limit"):
        read_zip_members(_zip(members), limits=ArchiveLimits(max_total_uncompressed_bytes=1_000_000))
    assert len(read_zip_members(_zip(members), limits=ArchiveLimits(max_total_uncompressed_bytes=2 * _MIB))) == 4


def test_valid_archives_pass_including_highly_compressible_but_legitimate_gml() -> None:
    rng = random.Random(7)
    gml = b"<r>" + b"".join(
        b"<feature><id>%d</id><name>Teren MN.%d</name><pos>%.3f %.3f</pos></feature>\n"
        % (rng.randrange(10**6), rng.randrange(99), rng.uniform(0, 1e6), rng.uniform(0, 1e6))
        for _ in range(5_000)
    ) + b"</r>"  # realistyczny GML: ratio rzędu 3-5
    members = read_zip_members(_zip({"plan.gml": gml}))
    assert members == [("plan.gml", gml)]


# --- ścieżki aplikacyjne --------------------------------------------------------------------------------


def test_mpzp_zip_with_pdf_bomb_is_a_security_error_not_a_memory_blowup() -> None:
    with pytest.raises(MpzpDocumentSecurityError):
        _extract_best_pdf_from_zip(_bomb(60 * _MIB))


def test_mpzp_zip_with_real_looking_pdf_passes() -> None:
    pdf = b"%PDF-1.4\n" + bytes((i * 7919 + i // 3) % 251 for i in range(200_000)) + b"\n%%EOF"
    content, name = _extract_best_pdf_from_zip(_zip({"uchwala.pdf": pdf}))
    assert content == pdf and name == "uchwala.pdf"


def test_pog_zip_with_gml_bomb_is_a_security_error() -> None:
    bomb = _zip({"pog.gml": b"<r>" + b"\x20" * (80 * _MIB) + b"</r>"})
    with pytest.raises(PogVectorSecurityError):
        _extract_vector_entries_from_zip(bomb)


def test_pog_zip_total_limit_is_counted_over_all_entries() -> None:
    noise = bytes((j * 7919 + j // 3) % 251 for j in range(2 * _MIB))
    archive = _zip({f"{i}.gml": noise for i in range(30)})  # 60 MiB nieściśliwych danych > 50 MiB
    with pytest.raises(PogVectorSecurityError):
        _extract_vector_entries_from_zip(archive)


def test_dictionary_zip_bomb_is_a_domain_error_by_ratio_even_under_the_total_limit() -> None:
    xml_bomb = _zip({"slownik.xml": b"<r>" + b"<x>0</x>" * 2_000_000 + b"</r>"})  # ~14 MB z kilkudziesięciu KB
    with pytest.raises(AddressIndexImportError, match="współczynnik"):
        list(iter_address_records_from_zip(xml_bomb, max_uncompressed_bytes=2 * 1024 * _MIB))


def test_dictionary_zip_total_limit_is_enforced_while_streaming() -> None:
    noise_xml = b"<r>" + b"".join(b"<x>%d</x>" % ((j * 7919) % 100003) for j in range(150_000)) + b"</r>"
    with pytest.raises(AddressIndexImportError, match="limit"):
        list(iter_address_records_from_zip(_zip({"a.xml": noise_xml}), max_uncompressed_bytes=500_000))
