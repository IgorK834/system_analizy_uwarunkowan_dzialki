#!/usr/bin/env python3
"""Eksperyment odtwarzalności raportu i pakietu audytowego (BK-606, #354, RQ5).

Teza: ten sam zapisany snapshot analizy daje te same bajty raportu PDF, Załącznika technicznego
i pakietu audytowego ZIP (SHA-256) — (a) przy kolejnych renderowaniach (w tym procesie i w świeżym
procesie), (b) w różnych środowiskach (obrazy, CI) oraz (c) po aktywowaniu nowego wydania danych
i po wycofaniu go (rollback). Skrypt działa offline na zamrożonych fixtures: żadnych zapytań HTTP
(strażnik gniazd liczy próby), jedyny zasób zewnętrzny to PostgreSQL/PostGIS z Compose.

Dwa polecenia:

``run``      tworzy jednorazową bazę (z szablonu ``template_postgis``), migruje do ``head``, zapisuje
             analizy z fixtures, renderuje artefakty i zapisuje ``environments/<etykieta>.json``
             (odciski palców środowiska, SHA-256 artefaktów, wyniki kontroli). Opcjonalnie zapisuje
             same pliki (``--artifacts``), żeby ``compare`` mógł wskazać różniące się bajty.
``compare``  czyta ``environments/*.json`` i zapisuje ``results.json`` oraz ``results.csv``: wszystkie
             kontrole (a) i (c) z każdego środowiska oraz porównanie (b) między środowiskami wraz z
             wyjaśnieniem różnic (wersje bibliotek, architektura, metadane PDF, wpisy ZIP).

Kontrole negatywne (``control_*``) dowodzą, że porównanie hashy jest czułe: zmiana
``SOURCE_DATE_EPOCH`` albo ``export_at`` musi zmienić bajty PDF.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import platform
import socket
import subprocess
import sys
import uuid
import zipfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

SCHEMA_VERSION = "reproducibility/1"
DEFAULT_OUT = REPO_ROOT / "docs" / "evaluation" / "results" / "reproducibility"
EXPORT_AT = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
FROZEN_AT = datetime(2026, 9, 20, 9, 31, tzinfo=timezone.utc)
ARTIFACTS = ("report", "annex", "audit_zip")
ARTIFACT_FILES = {"report": "report.pdf", "annex": "annex.pdf", "audit_zip": "audit.zip"}
# Pakiety systemowe, które wpływają na bajty (PDF: podzbiory fontów, układ tekstu; ZIP: zlib; GDAL: odczyt wydań).
SYSTEM_PACKAGES = (
    "libharfbuzz0b", "libpango-1.0-0", "libpangoft2-1.0-0", "libfontconfig1", "libfreetype6", "zlib1g", "libgdal36",
    "libgeos-c1t64", "libproj25", "fonts-dejavu-core",
)
PYTHON_PACKAGES = ("weasyprint", "pydyf", "fonttools", "pillow", "pymupdf", "pdfplumber", "shapely", "pyproj", "pyogrio")
BASEMAP_TILE = "source_contracts/orto_wmts_tile_krakow_z19.jpg"
GORA_KALWARIA_23_8 = (
    "POLYGON((652131.49914 460398.698376,652159.798258 460406.037279,652162.371949 460411.358288,"
    "652147.068906 460444.158444,652121.452724 460437.443381,652131.49914 460398.698376))"
)


class ExperimentError(Exception):
    """Błąd przebiegu eksperymentu (brak bazy, niezgodność fixture)."""


# --- Skróty, odciski środowiska ---------------------------------------------------------------------------


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dist_version(name: str) -> str | None:
    from importlib import metadata

    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _system_package_versions(packages: Sequence[str] = SYSTEM_PACKAGES) -> dict[str, str | None]:
    """Wersje pakietów dpkg (``None`` poza Debianem/Ubuntu lub gdy pakietu nie ma)."""
    versions: dict[str, str | None] = {name: None for name in packages}
    try:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f", "${Package}\t${Version}\n", *packages],
            capture_output=True, text=True, check=False, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return versions
    for line in result.stdout.splitlines():
        name, _, version = line.partition("\t")
        base = name.split(":", 1)[0]
        if base in versions and version:
            versions[base] = version
    return versions


def _font_files() -> dict[str, str]:
    """SHA-256 plików fontów widocznych dla fontconfig (mogą trafić do podzbiorów w PDF)."""
    try:
        result = subprocess.run(["fc-list", "--format", "%{file}\n"], capture_output=True, text=True,
                                check=False, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return {}
    files: dict[str, str] = {}
    for path in sorted({line.strip() for line in result.stdout.splitlines() if line.strip()}):
        try:
            files[path] = sha256_hex(Path(path).read_bytes())
        except OSError:
            continue
    return files


def _pango_version() -> str | None:
    try:
        from weasyprint.text.ffi import pango

        number = int(pango.pango_version())
    except Exception:  # noqa: BLE001 - odcisk środowiska nie może przerwać eksperymentu
        return None
    return f"{number // 10000}.{number // 100 % 100}.{number % 100}"


def _gdal_version() -> str | None:
    try:
        import pyogrio

        return str(pyogrio.__gdal_version_string__)
    except Exception:  # noqa: BLE001
        return None


def environment_fingerprint() -> dict[str, Any]:
    """Wszystko, co może zmienić bajty artefaktów (patrz README wyników, rozdział „Źródła różnic”)."""
    import zlib

    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python_packages": {name: _dist_version(name) for name in PYTHON_PACKAGES},
        "system_packages": _system_package_versions(),
        "pango": _pango_version(),
        "gdal": _gdal_version(),
        "zlib_compiled": zlib.ZLIB_VERSION,
        "zlib_runtime": zlib.ZLIB_RUNTIME_VERSION,
        "font_files": _font_files(),
        "source_date_epoch_env": os.environ.get("SOURCE_DATE_EPOCH"),
    }


# --- Opis bajtów ------------------------------------------------------------------------------------------


def zip_entries(data: bytes) -> list[dict[str, Any]]:
    """Wpisy ZIP w kolejności zapisu, z metadanymi (nazwa, czas, kompresja, atrybuty, CRC, skrót treści)."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return [
            {
                "name": info.filename,
                "date_time": list(info.date_time),
                "compress_type": info.compress_type,
                "create_system": info.create_system,
                "external_attr": info.external_attr,
                "file_size": info.file_size,
                "compress_size": info.compress_size,
                "crc": info.CRC,
                "sha256": sha256_hex(archive.read(info)),
            }
            for info in archive.infolist()
        ]


def zip_content_sha256(data: bytes) -> str:
    """Hash treści pakietu niezależny od kompresji: SHA-256 pary (nazwa, SHA-256 treści) w kolejności nazw."""
    lines = sorted(f"{entry['name']}\t{entry['sha256']}" for entry in zip_entries(data))
    return sha256_hex("\n".join(lines).encode("utf-8"))


def pdf_semantics(data: bytes) -> dict[str, Any]:
    """Treść PDF bez zależności od kodowania bajtów: strony, tekst, obrazy (skrót pikseli), metadane."""
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        text = "\n".join(page.get_text() for page in doc)
        images: list[str] = []
        fonts: set[str] = set()
        for page in doc:
            for image in page.get_images(full=True):
                pixmap = pymupdf.Pixmap(doc, image[0])
                images.append(sha256_hex(pixmap.samples))
            for font in page.get_fonts():
                fonts.add(str(font[3]).split("+", 1)[-1])
        metadata = {key: value for key, value in sorted((doc.metadata or {}).items())}
        return {
            "pages": doc.page_count,
            "text_sha256": sha256_hex(text.encode("utf-8")),
            "image_pixels_sha256": sha256_hex("\n".join(images).encode("utf-8")),
            "images": len(images),
            "fonts": sorted(fonts),
            "metadata": metadata,
        }


def describe_artifact(name: str, data: bytes) -> dict[str, Any]:
    info: dict[str, Any] = {"sha256": sha256_hex(data), "size": len(data)}
    if name == "audit_zip":
        info["content_sha256"] = zip_content_sha256(data)
        info["entries"] = len(zip_entries(data))
    else:
        info["semantic"] = pdf_semantics(data)
    return info


def first_difference(left: bytes, right: bytes) -> dict[str, Any]:
    """Pierwszy różniący się bajt i jego otoczenie (tekst ASCII), do wyjaśnienia różnicy."""
    limit = min(len(left), len(right))
    offset = next((index for index in range(limit) if left[index] != right[index]), limit)
    differing = sum(1 for index in range(limit) if left[index] != right[index]) + abs(len(left) - len(right))

    def window(data: bytes) -> str:
        return data[max(0, offset - 24): offset + 24].decode("latin-1").replace("\n", " ")

    return {"first_offset": offset, "differing_bytes": differing, "size_left": len(left),
            "size_right": len(right), "left_window": window(left), "right_window": window(right)}


def explain_difference(name: str, left: bytes, right: bytes) -> dict[str, Any]:
    """Opisuje różnicę dwóch artefaktów tego samego rodzaju: co jest równe semantycznie, a co nie."""
    report: dict[str, Any] = {"bytes": first_difference(left, right)}
    if name == "audit_zip":
        a, b = zip_entries(left), zip_entries(right)
        report["same_entry_names_and_order"] = [e["name"] for e in a] == [e["name"] for e in b]
        report["same_content_sha256"] = zip_content_sha256(left) == zip_content_sha256(right)
        report["differing_metadata"] = sorted(
            {key for x, y in zip(a, b) for key in ("date_time", "compress_type", "create_system", "external_attr",
                                                     "compress_size", "crc") if x[key] != y[key]}
        )
        return report
    semantic_a, semantic_b = pdf_semantics(left), pdf_semantics(right)
    report["same_pages"] = semantic_a["pages"] == semantic_b["pages"]
    report["same_text"] = semantic_a["text_sha256"] == semantic_b["text_sha256"]
    report["same_image_pixels"] = semantic_a["image_pixels_sha256"] == semantic_b["image_pixels_sha256"]
    report["same_fonts"] = semantic_a["fonts"] == semantic_b["fonts"]
    report["same_metadata"] = semantic_a["metadata"] == semantic_b["metadata"]
    report["font_programs"] = font_program_differences(left, right)
    return report


def font_program_differences(left: bytes, right: bytes) -> dict[str, Any]:
    """Porównuje rozpakowane programy fontów (po dekompresji strumieni): ile fontów i ilu bajtami się różni.

    Przesunięcie skompresowanego strumienia zmienia „wszystkie” bajty pliku; dopiero po dekompresji widać, że
    różnica to kilka bajtów (znacznik ``head.modified`` podzbioru fontu), a nie inny układ czy inne glify.
    """
    import pymupdf

    def fonts(data: bytes) -> list[bytes]:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            seen: dict[int, bytes] = {}
            for page in doc:
                for font in page.get_fonts(full=True):
                    seen.setdefault(int(font[0]), bytes(doc.extract_font(int(font[0]))[3] or b""))
            return [seen[key] for key in sorted(seen)]

    a, b = fonts(left), fonts(right)
    if len(a) != len(b):
        return {"fonts_left": len(a), "fonts_right": len(b), "comparable": False}
    differing = [sum(1 for x, y in zip(fa, fb) if x != y) + abs(len(fa) - len(fb)) for fa, fb in zip(a, b)]
    return {"fonts": len(a), "comparable": True, "fonts_with_differences": sum(1 for d in differing if d),
            "max_differing_bytes_in_one_font": max(differing, default=0),
            "same_font_program_lengths": all(len(x) == len(y) for x, y in zip(a, b))}


# --- Strażnik sieci ---------------------------------------------------------------------------------------


class NetworkGuard:
    """Zlicza (i blokuje) próby połączeń TCP z poziomu Pythona; libpq (baza) idzie własnym torem."""

    def __init__(self) -> None:
        self.attempts: list[str] = []
        self._connect: Callable[..., Any] | None = None
        self._connect_ex: Callable[..., Any] | None = None

    def __enter__(self) -> NetworkGuard:
        self._connect = socket.socket.connect
        self._connect_ex = socket.socket.connect_ex

        def refuse(sock: socket.socket, address: Any) -> Any:
            if sock.family in (socket.AF_INET, socket.AF_INET6):
                self.attempts.append(repr(address))
                raise OSError(f"Eksperyment odtwarzalności jest offline: {address!r}")
            assert self._connect is not None
            return self._connect(sock, address)

        def refuse_ex(sock: socket.socket, address: Any) -> Any:
            if sock.family in (socket.AF_INET, socket.AF_INET6):
                self.attempts.append(repr(address))
                return 111
            assert self._connect_ex is not None
            return self._connect_ex(sock, address)

        socket.socket.connect = refuse  # type: ignore[method-assign,assignment]
        socket.socket.connect_ex = refuse_ex  # type: ignore[method-assign,assignment]
        return self

    def __exit__(self, *exc: object) -> None:
        assert self._connect is not None and self._connect_ex is not None
        socket.socket.connect = self._connect  # type: ignore[method-assign]
        socket.socket.connect_ex = self._connect_ex  # type: ignore[method-assign]


# --- Baza jednorazowa -------------------------------------------------------------------------------------


def _server_url(database_url: str, dbname: str, *, driver: bool) -> str:
    parts = urlsplit(database_url)
    scheme = parts.scheme if driver else parts.scheme.split("+", 1)[0]
    return urlunsplit((scheme, parts.netloc, f"/{dbname}", "", ""))


@contextmanager
def scratch_database(base_url: str) -> Iterator[str]:
    """Jednorazowa baza zmigrowana do ``head`` (szablon ``template_postgis``); zawsze usuwana na końcu."""
    import psycopg2
    from alembic import command as alembic_command
    from alembic.config import Config as AlembicConfig

    name = f"repro_experiment_{uuid.uuid4().hex[:12]}"
    admin_dsn = _server_url(base_url, "postgres", driver=False)
    admin = psycopg2.connect(admin_dsn)
    admin.autocommit = True
    try:
        with admin.cursor() as cursor:
            cursor.execute(f'CREATE DATABASE "{name}" TEMPLATE template_postgis')
    finally:
        admin.close()
    url = _server_url(base_url, name, driver=True)
    previous = os.environ.get("ALEMBIC_DATABASE_URL_OVERRIDE")
    os.environ["ALEMBIC_DATABASE_URL_OVERRIDE"] = url
    cwd = Path.cwd()
    try:
        os.chdir(BACKEND_DIR)
        config = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        alembic_command.upgrade(config, "head")
        yield url
    finally:
        os.chdir(cwd)
        if previous is None:
            os.environ.pop("ALEMBIC_DATABASE_URL_OVERRIDE", None)
        else:
            os.environ["ALEMBIC_DATABASE_URL_OVERRIDE"] = previous
        admin = psycopg2.connect(admin_dsn)
        admin.autocommit = True
        try:
            with admin.cursor() as cursor:
                cursor.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                               "WHERE datname = %s AND pid <> pg_backend_pid()", (name,))
                cursor.execute(f'DROP DATABASE IF EXISTS "{name}"')
        finally:
            admin.close()


def open_session(url: str) -> Any:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine(url, pool_pre_ping=True)
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)()


# --- Dane wejściowe (zamrożone fixtures) -------------------------------------------------------------------


def _frozen_cases() -> list[dict[str, Any]]:
    """Dwa przypadki z fixtures: pełny wynik z podkładem ortofoto i wynik częściowy bez podkładu."""
    import asyncio
    from types import SimpleNamespace

    from shapely import wkt

    from app.services.report_basemap_fetch import fetch_report_basemap
    from app.services.report_map_snapshot import compute_report_frame
    from tests.report_map_reference import load_fixture

    tile = (BACKEND_DIR / "tests" / "fixtures" / BASEMAP_TILE).read_bytes()

    async def get_tile(z: int, x: int, y: int) -> SimpleNamespace:
        return SimpleNamespace(content=tile)

    full, geometry = load_fixture("multizone")
    basemap = asyncio.run(fetch_report_basemap(compute_report_frame(full, geometry), get_tile=get_tile, now=EXPORT_AT))
    parcel = full.parcel.model_copy(update={"parcel_identifier": "141801_4.0701.23/8"})
    partial = full.model_copy(update={
        "parcel": parcel, "mpzp_zones": [], "pog": None, "terrain": None, "risk_sections": [], "risks": [],
        "road_context": None, "neighbour_buildings": None, "infrastructure": [], "status": "partial",
        "manual_zone_required": True,
    })
    return [
        {"case": "multizone_orto", "response": full, "geometry": geometry, "basemap": basemap,
         "identifier": full.parcel.parcel_identifier},
        {"case": "partial_23_8_no_basemap", "response": partial, "geometry": wkt.loads(GORA_KALWARIA_23_8),
         "basemap": None, "identifier": "141801_4.0701.23/8"},
    ]


def _with_release(response: Any, release_id: int) -> Any:
    """Źródła fixture wskazują wydania (7, 12), których nie ma w jednorazowej bazie: przypina je do wydania A."""
    sources = [
        source.model_copy(update={"data_release_id": release_id}) if source.data_release_id else source
        for source in response.sources
    ]
    return response.model_copy(update={"sources": sources})


def _publish_release(db: Any, source_row: Any, label: str, *, active: bool) -> Any:
    from app.models.versioned import DataRelease

    release = DataRelease(data_source_id=source_row.id, version_label=label, published_at=FROZEN_AT,
                          is_active=active, importer_version="reproducibility-experiment")
    db.add(release)
    db.flush()
    return release


def _set_active(db: Any, active: Any, inactive: Any) -> None:
    """Zmiana aktywnego wydania w jednej transakcji: najpierw wyłączenie (indeks unikalny), potem włączenie."""
    inactive.is_active = False
    db.flush()
    active.is_active = True
    db.commit()


def save_case(db: Any, case: Mapping[str, Any], release_id: int) -> int:
    """Zapisuje analizę przez ``save_analysis`` i przypina zamrożoną specyfikację map do czasu fixture.

    ``save_analysis`` zamraża mapy z zegarem (``frozen_at`` = teraz), więc dwa zapisy tej samej analizy
    różniłyby się znacznikiem w snapshocie map. Żeby porównywać ŚRODOWISKA, snapshot jest przepisany z
    ``frozen_at`` = czas fixture; od tego momentu analiza jest niezmienna (to ona jest „snapshotem” RQ5).
    """
    from app.services.persistence import save_analysis
    from app.services.report_map_snapshot import build_report_map_snapshot

    response = _with_release(case["response"], release_id)
    analysis = save_analysis(response, case["identifier"], case["geometry"], db, report_basemap=case["basemap"])
    analysis.report_map_snapshot = build_report_map_snapshot(
        response, case["geometry"], pog_theme="zones", basemap_dir="", basemap=case["basemap"], frozen_at=FROZEN_AT,
    )
    db.commit()
    return int(analysis.id)


# --- Renderowanie -----------------------------------------------------------------------------------------


def render_artifacts(db: Any, analysis_id: int, *, export_at: datetime = EXPORT_AT) -> dict[str, bytes]:
    """Raport, Załącznik techniczny i pakiet audytowy tej samej analizy — wyłącznie ze snapshotu w bazie."""
    from app.services.audit_package import generate_audit_package
    from app.services.report import generate_analysis_annex_pdf, generate_analysis_report_pdf

    archive = generate_audit_package(analysis_id, db)
    try:
        package = archive.file.read()
    finally:
        archive.close()
    return {
        "report": generate_analysis_report_pdf(analysis_id, db, export_at=export_at),
        "annex": generate_analysis_annex_pdf(analysis_id, db, export_at=export_at),
        "audit_zip": package,
    }


def _hashes(artifacts: Mapping[str, bytes]) -> dict[str, str]:
    return {name: sha256_hex(artifacts[name]) for name in ARTIFACTS}


def _fresh_process_hashes(url: str, analysis_id: int) -> dict[str, str]:
    """Renderuje w świeżym procesie Pythona (inny stan pamięci, inne ziarno mieszania, zimne cache fontów)."""
    environment = {**os.environ, "DATABASE_URL": url, "PYTHONHASHSEED": "random"}
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "worker", "--database-url", url,
         "--analysis-id", str(analysis_id)],
        capture_output=True, text=True, check=False, env=environment, cwd=str(BACKEND_DIR), timeout=600,
    )
    if result.returncode != 0:
        raise ExperimentError(f"Proces roboczy nie powiódł się ({result.returncode}): {result.stderr[-600:]}")
    return dict(json.loads(result.stdout.strip().splitlines()[-1]))


def _check(check_id: str, case: str, artifact: str, kind: str, left: str, right: str, *,
           expect_equal: bool = True, note: str = "") -> dict[str, Any]:
    equal = left == right
    return {"check": check_id, "case": case, "artifact": artifact, "kind": kind, "sha256_a": left, "sha256_b": right,
            "equal": equal, "expected": "equal" if expect_equal else "different", "passed": equal == expect_equal,
            "note": note}


@contextmanager
def _env_value(name: str, value: str) -> Iterator[None]:
    previous = os.environ.get(name)
    os.environ[name] = value
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = previous


def run_experiment(base_url: str, label: str, *, artifacts_dir: Path | None = None) -> dict[str, Any]:
    """Pełny przebieg w bieżącym środowisku; zwraca dokument ``environments/<etykieta>.json``."""
    from app.models.versioned import DataSource
    from app.services.cache import current_cache_signature

    checks: list[dict[str, Any]] = []
    cases_out: list[dict[str, Any]] = []
    with NetworkGuard() as guard, scratch_database(base_url) as url:
        db = open_session(url)
        try:
            source = DataSource(source_id="reproducibility-experiment", owner="BK-606", status="active")
            db.add(source)
            db.flush()
            release_a = _publish_release(db, source, "A", active=True)
            db.commit()
            signature_a, active_a = current_cache_signature(db)
            frozen = _frozen_cases()
            saved = [(case, save_case(db, case, release_a.id)) for case in frozen]

            baseline: dict[str, dict[str, bytes]] = {}
            for case, analysis_id in saved:
                name = case["case"]
                first = render_artifacts(db, analysis_id)
                second = render_artifacts(db, analysis_id)
                baseline[name] = first
                worker = _fresh_process_hashes(url, analysis_id)
                for artifact in ARTIFACTS:
                    checks.append(_check("a1_repeat_same_process", name, artifact, "repeat",
                                         sha256_hex(first[artifact]), sha256_hex(second[artifact])))
                    checks.append(_check("a2_fresh_process", name, artifact, "repeat",
                                         sha256_hex(first[artifact]), worker[artifact]))
                cases_out.append({"case": name, "analysis_id": analysis_id,
                                  "artifacts": {a: describe_artifact(a, first[a]) for a in ARTIFACTS}})
                if artifacts_dir is not None:
                    target = artifacts_dir / label / name
                    target.mkdir(parents=True, exist_ok=True)
                    for artifact in ARTIFACTS:
                        (target / ARTIFACT_FILES[artifact]).write_bytes(first[artifact])

            # (c) nowe wydanie danych: stare analizy nie zmieniają bajtów, nowa analiza wskazuje nowe wydanie.
            release_b = _publish_release(db, source, "B", active=False)
            _set_active(db, release_b, release_a)
            signature_b, active_b = current_cache_signature(db)
            after_release: dict[str, dict[str, bytes]] = {}
            new_analyses: dict[str, int] = {}
            for case, analysis_id in saved:
                after_release[case["case"]] = render_artifacts(db, analysis_id)
                new_analyses[case["case"]] = save_case(db, case, release_b.id)
            from app.models.analysis import Analysis

            stored = {name: db.get(Analysis, aid) for name, aid in new_analyses.items()}
            old = {case["case"]: db.get(Analysis, aid) for case, aid in saved}

            # rollback do wydania A: tylko wskazanie aktywnego wydania, historia (wiersz B) zostaje.
            _set_active(db, release_a, release_b)
            signature_c, active_c = current_cache_signature(db)
            after_rollback = {case["case"]: render_artifacts(db, aid) for case, aid in saved}
            from sqlalchemy import func, select

            from app.models.versioned import DataRelease

            release_rows = int(db.scalar(select(func.count()).select_from(DataRelease).where(
                DataRelease.data_source_id == source.id)) or 0)

            for case, _ in saved:
                name = case["case"]
                for artifact in ARTIFACTS:
                    base_hash = sha256_hex(baseline[name][artifact])
                    checks.append(_check("c1_after_new_release", name, artifact, "release", base_hash,
                                         sha256_hex(after_release[name][artifact])))
                    checks.append(_check("c2_after_rollback", name, artifact, "release", base_hash,
                                         sha256_hex(after_rollback[name][artifact])))
            release_facts = {
                "release_a_id": release_a.id, "release_b_id": release_b.id,
                "cache_signature_a": signature_a, "cache_signature_b": signature_b, "cache_signature_rollback": signature_c,
                "active_release_ids_a": active_a, "active_release_ids_b": active_b, "active_release_ids_rollback": active_c,
                "old_analyses_keep_release_a": all(
                    row.cache_signature == signature_a and release_a.id in (row.data_release_ids or [])
                    for row in old.values()),
                "new_analyses_point_to_release_b": all(
                    row.cache_signature == signature_b and release_b.id in (row.data_release_ids or [])
                    and release_a.id not in (row.data_release_ids or []) for row in stored.values()),
                "old_signature_is_not_current_after_publish": signature_a != signature_b,
                "rollback_restores_signature": signature_c == signature_a,
                "release_rows_kept_after_rollback": release_rows,
                "new_analysis_ids": new_analyses,
            }
            for key in ("old_analyses_keep_release_a", "new_analyses_point_to_release_b",
                        "old_signature_is_not_current_after_publish", "rollback_restores_signature"):
                checks.append({"check": f"c3_{key}", "case": "*", "artifact": "-", "kind": "release",
                               "sha256_a": "", "sha256_b": "", "equal": bool(release_facts[key]),
                               "expected": "equal", "passed": bool(release_facts[key]), "note": ""})
            checks.append({"check": "c3_release_rows_kept_after_rollback", "case": "*", "artifact": "-",
                           "kind": "release", "sha256_a": "", "sha256_b": "", "equal": release_rows == 2,
                           "expected": "equal", "passed": release_rows == 2, "note": ""})

            # kontrole negatywne: porównanie musi „widzieć” zmianę wejścia.
            reference = saved[0]
            ref_name = reference[0]["case"]
            ref_id = reference[1]
            with _env_value("SOURCE_DATE_EPOCH", "1"):
                changed_epoch = render_artifacts(db, ref_id)
            changed_export = render_artifacts(db, ref_id, export_at=datetime(2027, 1, 2, 3, 4, tzinfo=timezone.utc))
            for artifact, other, kind, note in (
                ("report", changed_epoch, "control_source_date_epoch", "SOURCE_DATE_EPOCH=1 zmienia znaczniki podzbiorów fontów"),
                ("annex", changed_epoch, "control_source_date_epoch", "SOURCE_DATE_EPOCH=1 zmienia znaczniki podzbiorów fontów"),
                ("report", changed_export, "control_export_at", "export_at wchodzi do znacznika „wygenerowano”"),
                ("annex", changed_export, "control_export_at", "export_at wchodzi do znacznika „wygenerowano”"),
            ):
                checks.append(_check(f"n_{kind}", ref_name, artifact, kind, sha256_hex(baseline[ref_name][artifact]),
                                     sha256_hex(other[artifact]), expect_equal=False, note=note))
            checks.append(_check("n_control_export_at", ref_name, "audit_zip", "control_export_at",
                                 sha256_hex(baseline[ref_name]["audit_zip"]), sha256_hex(changed_export["audit_zip"]),
                                 note="pakiet audytowy nie zależy od czasu eksportu"))
            control_explanation = explain_difference("report", baseline[ref_name]["report"], changed_epoch["report"])
        finally:
            db.close()
        attempts = list(guard.attempts)

    checks.append({"check": "offline_no_network_attempts", "case": "*", "artifact": "-", "kind": "offline",
                   "sha256_a": "", "sha256_b": "", "equal": not attempts, "expected": "equal", "passed": not attempts,
                   "note": f"próby połączeń: {len(attempts)}"})
    return {
        "schema": SCHEMA_VERSION, "label": label, "export_at": EXPORT_AT.isoformat(),
        "fingerprint": environment_fingerprint(), "cases": cases_out, "release_scenario": release_facts,
        "checks": checks, "network_attempts": attempts, "control_source_date_epoch_diff": control_explanation,
    }


def worker_main(url: str, analysis_id: int) -> int:
    """Proces roboczy: renderuje jedną analizę i drukuje SHA-256 artefaktów jako ostatni wiersz JSON."""
    with NetworkGuard() as guard:
        db = open_session(url)
        try:
            hashes = _hashes(render_artifacts(db, analysis_id))
        finally:
            db.close()
    if guard.attempts:
        print(f"próby sieci: {guard.attempts}", file=sys.stderr)
        return 3
    print(json.dumps(hashes))
    return 0


# --- Porównanie środowisk ---------------------------------------------------------------------------------


def _flatten_fingerprint(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, Mapping):
        flat: dict[str, Any] = {}
        for key, item in value.items():
            flat.update(_flatten_fingerprint(item, f"{prefix}{key}." if prefix else f"{key}."))
        return flat
    return {prefix.rstrip("."): value}


def fingerprint_differences(left: Mapping[str, Any], right: Mapping[str, Any]) -> list[dict[str, Any]]:
    a, b = _flatten_fingerprint(left), _flatten_fingerprint(right)
    return [{"field": key, "a": a.get(key), "b": b.get(key)} for key in sorted(set(a) | set(b)) if a.get(key) != b.get(key)]


def _load_artifact(root: Path | None, label: str, case: str, artifact: str) -> bytes | None:
    if root is None:
        return None
    path = root / label / case / ARTIFACT_FILES[artifact]
    return path.read_bytes() if path.is_file() else None


def compare_environments(documents: Sequence[Mapping[str, Any]], artifacts_dir: Path | None = None) -> dict[str, Any]:
    """Porównanie (b): każda para środowisk, dla każdego przypadku i artefaktu — równość SHA-256 i wyjaśnienie różnic."""
    rows: list[dict[str, Any]] = []
    explanations: list[dict[str, Any]] = []
    pairs: list[dict[str, Any]] = []
    for index, left in enumerate(documents):
        for right in documents[index + 1:]:
            differences = fingerprint_differences(left["fingerprint"], right["fingerprint"])
            pairs.append({"a": left["label"], "b": right["label"], "fingerprint_differences": differences})
            right_cases = {item["case"]: item for item in right["cases"]}
            for case in left["cases"]:
                other = right_cases.get(case["case"])
                if other is None:
                    continue
                for artifact in ARTIFACTS:
                    sha_a, sha_b = case["artifacts"][artifact]["sha256"], other["artifacts"][artifact]["sha256"]
                    row: dict[str, Any] = {
                        "check": "b_cross_environment", "case": case["case"], "artifact": artifact,
                        "environment_a": left["label"], "environment_b": right["label"], "sha256_a": sha_a,
                        "sha256_b": sha_b, "equal": sha_a == sha_b, "expected": "equal", "passed": sha_a == sha_b,
                        "note": "",
                    }
                    if sha_a != sha_b:
                        a_bytes = _load_artifact(artifacts_dir, left["label"], case["case"], artifact)
                        b_bytes = _load_artifact(artifacts_dir, right["label"], case["case"], artifact)
                        detail: dict[str, Any] = {"case": case["case"], "artifact": artifact, "a": left["label"],
                                                  "b": right["label"], "fingerprint_differences": differences}
                        if a_bytes is not None and b_bytes is not None:
                            detail["bytes"] = explain_difference(artifact, a_bytes, b_bytes)
                        else:
                            detail["bytes"] = "brak plików artefaktów (--artifacts): tylko porównanie skrótów"
                        explanations.append(detail)
                        row["note"] = "różnica wyjaśniona w explanations"
                    rows.append(row)
    for document in documents:
        for check in document["checks"]:
            rows.append({**check, "environment_a": document["label"], "environment_b": document["label"]})
    summary = {
        "environments": [document["label"] for document in documents],
        "checks_total": len(rows),
        "checks_passed": sum(1 for row in rows if row["passed"]),
        "cross_environment_total": sum(1 for row in rows if row["check"] == "b_cross_environment"),
        "cross_environment_equal": sum(1 for row in rows if row["check"] == "b_cross_environment" and row["equal"]),
    }
    return {"schema": SCHEMA_VERSION, "summary": summary, "pairs": pairs, "rows": rows, "explanations": explanations}


CSV_COLUMNS = ("check", "case", "artifact", "environment_a", "environment_b", "kind", "expected", "equal", "passed",
               "sha256_a", "sha256_b", "note")


def write_results(out_dir: Path, comparison: Mapping[str, Any]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(comparison, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                                          encoding="utf-8")
    with (out_dir / "results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(comparison["rows"])


def write_environment(out_dir: Path, document: Mapping[str, Any]) -> Path:
    target = out_dir / "environments"
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"{document['label']}.json"
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return path


def format_summary(document: Mapping[str, Any]) -> str:
    """Krótkie podsumowanie jednego środowiska do logu CI (skróty, które wolno porównać z lokalnymi)."""
    lines = [f"środowisko: {document['label']}  ({document['fingerprint']['machine']}, python {document['fingerprint']['python']})"]
    for case in document["cases"]:
        for artifact in ARTIFACTS:
            lines.append(f"  {case['case']:<26} {artifact:<10} {case['artifacts'][artifact]['sha256']}")
    failed = [check for check in document["checks"] if not check["passed"]]
    lines.append(f"kontrole: {len(document['checks']) - len(failed)}/{len(document['checks'])} zgodne z oczekiwaniem")
    lines.extend(f"  NIEZGODNE: {c['check']} {c['case']} {c['artifact']}" for c in failed)
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="uruchom eksperyment w bieżącym środowisku")
    run.add_argument("--label", required=True, help="nazwa środowiska, np. local-arm64, ci")
    run.add_argument("--out", type=Path, default=DEFAULT_OUT)
    run.add_argument("--artifacts", type=Path, default=None, help="katalog na bajty artefaktów (do wyjaśniania różnic)")
    run.add_argument("--database-url", default=None, help="serwer PostgreSQL (domyślnie DATABASE_URL aplikacji)")
    compare = sub.add_parser("compare", help="porównaj zapisane środowiska i zapisz results.json/csv")
    compare.add_argument("--out", type=Path, default=DEFAULT_OUT)
    compare.add_argument("--artifacts", type=Path, default=None)
    worker = sub.add_parser("worker", help="(wewnętrzne) renderuj jedną analizę w świeżym procesie")
    worker.add_argument("--database-url", required=True)
    worker.add_argument("--analysis-id", type=int, required=True)
    args = parser.parse_args(argv)

    if args.command == "worker":
        return worker_main(args.database_url, args.analysis_id)
    if args.command == "run":
        base_url = args.database_url
        if base_url is None:
            from app.core.settings import settings

            base_url = settings.database_url
        document = run_experiment(base_url, args.label, artifacts_dir=args.artifacts)
        path = write_environment(args.out, document)
        print(format_summary(document))
        print(f"zapisano: {path}")
        return 0 if all(check["passed"] for check in document["checks"]) else 1
    documents = [json.loads(path.read_text(encoding="utf-8"))
                 for path in sorted((args.out / "environments").glob("*.json"))]
    if len(documents) < 1:
        print("brak plików environments/*.json", file=sys.stderr)
        return 2
    comparison = compare_environments(documents, args.artifacts)
    write_results(args.out, comparison)
    summary = comparison["summary"]
    print(f"środowiska: {', '.join(summary['environments'])}; kontrole zgodne: {summary['checks_passed']}/{summary['checks_total']};"
          f" porównania między środowiskami równe: {summary['cross_environment_equal']}/{summary['cross_environment_total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
