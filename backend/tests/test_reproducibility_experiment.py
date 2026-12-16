"""Eksperyment odtwarzalności (BK-606, #354): skrypt, porównanie środowisk i przebieg na prawdziwej bazie.

Testy jednostkowe nie potrzebują bazy ani sieci. Testy ``integration`` uruchamiają pełny przebieg na
jednorazowej bazie (migracje do ``head``), z zamrożonymi fixtures i strażnikiem sieci.
"""

from __future__ import annotations

import csv
import io
import json
import socket
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.modules.reporting.domain.audit_package import PackageFile
from app.modules.reporting.infrastructure.archive import write_deterministic_zip
from app.services.report import _html_to_pdf
from scripts import reproducibility_experiment as experiment

HTML = "<html><body><h1>Raport: zażółć gęślą jaźń</h1><p>Tekst próbny.</p></body></html>"


def _zip(files: list[PackageFile]) -> bytes:
    result = write_deterministic_zip(files)
    try:
        return result.file.read()
    finally:
        result.close()


def _pdf(epoch: str, monkeypatch: pytest.MonkeyPatch, html: str = HTML) -> bytes:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", epoch)
    return _html_to_pdf(html)


# --- Skróty i opis ZIP ----------------------------------------------------------------------------------


def test_zip_entries_describe_fixed_metadata_and_content_hash_ignores_compression() -> None:
    files = [PackageFile("b.json", b'{"b":1}', "x"), PackageFile("a.json", b'{"a":1}', "x")]
    data = _zip(files)
    entries = experiment.zip_entries(data)
    assert [entry["name"] for entry in entries] == ["a.json", "b.json"]
    assert all(entry["date_time"] == [1980, 1, 1, 0, 0, 0] for entry in entries)
    stored = io.BytesIO()
    with zipfile.ZipFile(stored, "w", zipfile.ZIP_STORED) as archive:  # inna kompresja, ta sama treść
        for name, payload in (("b.json", b'{"b":1}'), ("a.json", b'{"a":1}')):
            archive.writestr(name, payload)
    assert stored.getvalue() != data
    assert experiment.zip_content_sha256(stored.getvalue()) == experiment.zip_content_sha256(data)
    assert experiment.describe_artifact("audit_zip", data)["entries"] == 2


def test_zip_hash_does_not_depend_on_input_order_or_the_clock() -> None:
    files = [PackageFile(f"f{index}.txt", f"treść {index}".encode(), "x") for index in range(5)]
    assert experiment.sha256_hex(_zip(files)) == experiment.sha256_hex(_zip(list(reversed(files))))


def test_explain_difference_for_zip_separates_metadata_from_content() -> None:
    a = _zip([PackageFile("a.txt", b"x" * 400, "x")])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("a.txt", date_time=(2020, 5, 5, 5, 5, 4))
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, b"x" * 400)
    report = experiment.explain_difference("audit_zip", a, buffer.getvalue())
    assert report["same_entry_names_and_order"] is True
    assert report["same_content_sha256"] is True
    assert "date_time" in report["differing_metadata"]
    assert report["bytes"]["first_offset"] >= 0


# --- PDF: opis i różnice --------------------------------------------------------------------------------


def test_same_html_gives_same_pdf_and_epoch_change_is_detected(monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = _pdf("1767225600", monkeypatch), _pdf("1767225600", monkeypatch)
    other = _pdf("1", monkeypatch)
    assert first == second
    assert other != first
    report = experiment.explain_difference("report", first, other)
    assert report["same_text"] and report["same_pages"] and report["same_fonts"] and report["same_image_pixels"]
    programs = report["font_programs"]
    assert programs["comparable"] is True
    assert programs["fonts_with_differences"] >= 1
    assert programs["max_differing_bytes_in_one_font"] < 64  # tylko znacznik czasu podzbioru, nie inne glify


def test_explain_difference_flags_different_text(monkeypatch: pytest.MonkeyPatch) -> None:
    first = _pdf("1767225600", monkeypatch)
    second = _pdf("1767225600", monkeypatch, HTML.replace("próbny", "inny"))
    report = experiment.explain_difference("annex", first, second)
    assert report["same_text"] is False


def test_font_program_differences_reports_incomparable_font_sets(monkeypatch: pytest.MonkeyPatch) -> None:
    one = _pdf("1767225600", monkeypatch)
    two = _pdf("1767225600", monkeypatch, "<html><body><p style='font-family: monospace'>x</p><b>y</b></body></html>")
    result = experiment.font_program_differences(one, two)
    assert "comparable" in result


def test_describe_artifact_for_pdf_has_semantics(monkeypatch: pytest.MonkeyPatch) -> None:
    info = experiment.describe_artifact("report", _pdf("1767225600", monkeypatch))
    assert info["semantic"]["pages"] == 1 and info["semantic"]["images"] == 0
    assert info["semantic"]["fonts"] and all(name.startswith("DejaVu") for name in info["semantic"]["fonts"])
    assert len(info["sha256"]) == 64


def test_first_difference_locates_offset_and_size_change() -> None:
    result = experiment.first_difference(b"abcdef", b"abcXefg")
    assert result["first_offset"] == 3 and result["differing_bytes"] == 2
    identical = experiment.first_difference(b"same", b"same")
    assert identical["first_offset"] == 4 and identical["differing_bytes"] == 0


# --- Odcisk środowiska, strażnik sieci -------------------------------------------------------------------


def test_fingerprint_lists_every_known_source_of_byte_differences() -> None:
    fingerprint = experiment.environment_fingerprint()
    assert {"python", "machine", "pango", "gdal", "zlib_compiled", "zlib_runtime", "font_files"} <= set(fingerprint)
    assert fingerprint["python_packages"]["weasyprint"] is not None
    assert set(fingerprint["system_packages"]) == set(experiment.SYSTEM_PACKAGES)


def test_fingerprint_differences_are_flattened() -> None:
    left = {"a": {"x": "1", "y": "2"}, "same": 1}
    right = {"a": {"x": "1", "y": "3"}, "same": 1, "extra": True}
    assert experiment.fingerprint_differences(left, right) == [
        {"field": "a.y", "a": "2", "b": "3"},
        {"field": "extra", "a": None, "b": True},
    ]


def test_network_guard_counts_and_blocks_tcp_but_restores_sockets() -> None:
    original = socket.socket.connect
    with experiment.NetworkGuard() as guard:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            with pytest.raises(OSError, match="offline"):
                sock.connect(("192.0.2.1", 9))
            assert sock.connect_ex(("192.0.2.1", 9)) == 111
        finally:
            sock.close()
        assert len(guard.attempts) == 2
    assert socket.socket.connect is original


def test_network_guard_lets_unix_sockets_through(tmp_path: Path) -> None:
    path = str(tmp_path / "s.sock")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(1)
    try:
        with experiment.NetworkGuard() as guard:
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                client.connect(path)
                assert client.connect_ex(path) in (0, 106, 56)  # już połączone: kod zależy od systemu
            finally:
                client.close()
            assert guard.attempts == []
    finally:
        server.close()


def test_check_marks_expectations() -> None:
    assert experiment._check("x", "c", "report", "k", "a", "a")["passed"] is True
    assert experiment._check("x", "c", "report", "k", "a", "b")["passed"] is False
    control = experiment._check("n", "c", "report", "k", "a", "b", expect_equal=False)
    assert control["passed"] is True and control["expected"] == "different"
    assert experiment._check("n", "c", "report", "k", "a", "a", expect_equal=False)["passed"] is False


def test_env_value_is_restored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REPRO_TEST_VAR", raising=False)
    with experiment._env_value("REPRO_TEST_VAR", "1"):
        import os

        assert os.environ["REPRO_TEST_VAR"] == "1"
    import os

    assert "REPRO_TEST_VAR" not in os.environ
    monkeypatch.setenv("REPRO_TEST_VAR", "old")
    with experiment._env_value("REPRO_TEST_VAR", "new"):
        assert os.environ["REPRO_TEST_VAR"] == "new"
    assert os.environ["REPRO_TEST_VAR"] == "old"


def test_server_url_swaps_database_and_driver() -> None:
    url = "postgresql+psycopg2://app:app@db:5432/dzialki"
    assert experiment._server_url(url, "x", driver=True) == "postgresql+psycopg2://app:app@db:5432/x"
    assert experiment._server_url(url, "postgres", driver=False) == "postgresql://app:app@db:5432/postgres"


# --- Porównanie środowisk -----------------------------------------------------------------------------


def _document(label: str, hashes: dict[str, str], *, zlib_version: str = "1.3.1") -> dict:
    return {
        "label": label,
        "fingerprint": {"machine": "x86_64", "python": "3.13", "zlib_compiled": zlib_version},
        "cases": [{"case": "c1", "artifacts": {name: {"sha256": value} for name, value in hashes.items()}}],
        "checks": [{"check": "a1", "case": "c1", "artifact": "report", "kind": "repeat", "sha256_a": "x",
                    "sha256_b": "x", "equal": True, "expected": "equal", "passed": True, "note": ""}],
    }


def test_compare_environments_reports_equal_and_different_hashes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf_a, pdf_b = _pdf("1767225600", monkeypatch), _pdf("1", monkeypatch)
    zip_bytes = _zip([PackageFile("a.txt", b"a", "x")])
    for label, pdf in (("env-a", pdf_a), ("env-b", pdf_b)):
        target = tmp_path / label / "c1"
        target.mkdir(parents=True)
        (target / "report.pdf").write_bytes(pdf)
        (target / "annex.pdf").write_bytes(pdf_a)
        (target / "audit.zip").write_bytes(zip_bytes)
    left = _document("env-a", {"report": experiment.sha256_hex(pdf_a), "annex": experiment.sha256_hex(pdf_a),
                               "audit_zip": experiment.sha256_hex(zip_bytes)})
    right = _document("env-b", {"report": experiment.sha256_hex(pdf_b), "annex": experiment.sha256_hex(pdf_a),
                                "audit_zip": experiment.sha256_hex(zip_bytes)}, zlib_version="1.3.2")
    comparison = experiment.compare_environments([left, right], tmp_path)
    cross = [row for row in comparison["rows"] if row["check"] == "b_cross_environment"]
    assert {(row["artifact"], row["equal"]) for row in cross} == {("report", False), ("annex", True), ("audit_zip", True)}
    assert comparison["summary"]["cross_environment_equal"] == 2
    assert comparison["pairs"][0]["fingerprint_differences"] == [{"field": "zlib_compiled", "a": "1.3.1", "b": "1.3.2"}]
    [explanation] = comparison["explanations"]
    assert explanation["artifact"] == "report" and explanation["bytes"]["same_text"] is True

    without_files = experiment.compare_environments([left, right], None)
    assert "brak plików" in without_files["explanations"][0]["bytes"]

    experiment.write_results(tmp_path / "out", comparison)
    rows = list(csv.DictReader((tmp_path / "out" / "results.csv").open(encoding="utf-8")))
    assert len(rows) == len(comparison["rows"]) and rows[0]["check"]
    assert json.loads((tmp_path / "out" / "results.json").read_text("utf-8"))["summary"]["checks_total"] == len(rows)


def test_compare_skips_cases_missing_in_the_other_environment() -> None:
    left = _document("a", {"report": "1", "annex": "2", "audit_zip": "3"})
    right = _document("b", {"report": "1", "annex": "2", "audit_zip": "3"})
    right["cases"][0]["case"] = "other"
    comparison = experiment.compare_environments([left, right])
    assert comparison["summary"]["cross_environment_total"] == 0


def test_main_compare_and_environment_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert experiment.main(["compare", "--out", str(tmp_path)]) == 2
    document = _document("only", {"report": "1", "annex": "2", "audit_zip": "3"})
    document["fingerprint"]["machine"] = "arm64"
    path = experiment.write_environment(tmp_path, document)
    assert path == tmp_path / "environments" / "only.json"
    assert experiment.main(["compare", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "results.json").is_file() and "kontrole zgodne" in capsys.readouterr().out


def test_format_summary_lists_hashes_and_failures() -> None:
    document = _document("lbl", {"report": "r" * 64, "annex": "a" * 64, "audit_zip": "z" * 64})
    document["fingerprint"]["machine"] = "arm64"
    document["checks"].append({"check": "bad", "case": "c1", "artifact": "annex", "passed": False})
    text = experiment.format_summary(document)
    assert "r" * 64 in text and "NIEZGODNE: bad c1 annex" in text and "1/2" in text


# --- Przebieg na prawdziwej bazie ---------------------------------------------------------------------------

integration = pytest.mark.integration


@pytest.fixture(scope="module")
def scratch_case():
    """Jednorazowa baza z jedną zapisaną analizą (pełny przypadek z podkładem ortofoto)."""
    from app.core.settings import settings

    with experiment.scratch_database(settings.database_url) as url:
        db = experiment.open_session(url)
        try:
            from app.models.versioned import DataSource

            source = DataSource(source_id="repro-test", owner="test", status="active")
            db.add(source)
            db.flush()
            release = experiment._publish_release(db, source, "A", active=True)
            db.commit()
            case = experiment._frozen_cases()[0]
            analysis_id = experiment.save_case(db, case, release.id)
            yield url, db, analysis_id, source, release
        finally:
            db.close()


@integration
def test_stored_analysis_renders_to_identical_bytes_in_process_and_in_fresh_process(
    scratch_case, capsys: pytest.CaptureFixture[str]
) -> None:
    url, db, analysis_id, _, _ = scratch_case
    first = experiment.render_artifacts(db, analysis_id)
    second = experiment.render_artifacts(db, analysis_id)
    assert first == second
    assert first["report"].startswith(b"%PDF") and first["annex"].startswith(b"%PDF")
    assert zipfile.ZipFile(io.BytesIO(first["audit_zip"])).testzip() is None
    assert experiment._fresh_process_hashes(url, analysis_id) == experiment._hashes(first)
    assert experiment.worker_main(url, analysis_id) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1]) == experiment._hashes(first)


@integration
def test_activating_a_new_release_does_not_change_the_old_analysis_bytes(scratch_case) -> None:
    _, db, analysis_id, source, release_a = scratch_case
    before = experiment._hashes(experiment.render_artifacts(db, analysis_id))
    release_b = experiment._publish_release(db, source, "B", active=False)
    experiment._set_active(db, release_b, release_a)
    try:
        assert experiment._hashes(experiment.render_artifacts(db, analysis_id)) == before
    finally:
        experiment._set_active(db, release_a, release_b)
    assert experiment._hashes(experiment.render_artifacts(db, analysis_id)) == before


@integration
def test_export_at_changes_pdfs_but_not_the_audit_package(scratch_case) -> None:
    _, db, analysis_id, _, _ = scratch_case
    base = experiment.render_artifacts(db, analysis_id)
    later = experiment.render_artifacts(db, analysis_id, export_at=datetime(2027, 3, 4, 5, 6, tzinfo=timezone.utc))
    assert base["report"] != later["report"] and base["annex"] != later["annex"]
    assert base["audit_zip"] == later["audit_zip"]


@integration
def test_full_run_passes_every_check_offline_and_is_comparable_with_itself(tmp_path: Path) -> None:
    code = experiment.main(["run", "--label", "t1", "--out", str(tmp_path / "res"), "--artifacts", str(tmp_path / "art")])
    assert code == 0
    document = json.loads((tmp_path / "res" / "environments" / "t1.json").read_text("utf-8"))
    assert document["network_attempts"] == []
    assert all(check["passed"] for check in document["checks"])
    kinds = {check["check"] for check in document["checks"]}
    assert {"a1_repeat_same_process", "a2_fresh_process", "c1_after_new_release", "c2_after_rollback",
            "n_control_source_date_epoch", "n_control_export_at", "offline_no_network_attempts"} <= kinds
    scenario = document["release_scenario"]
    assert scenario["rollback_restores_signature"] and scenario["old_analyses_keep_release_a"]
    assert scenario["release_rows_kept_after_rollback"] == 2
    assert document["control_source_date_epoch_diff"]["same_text"] is True
    for case in document["cases"]:
        assert (tmp_path / "art" / "t1" / case["case"] / "report.pdf").is_file()

    assert experiment.main(["compare", "--out", str(tmp_path / "res"), "--artifacts", str(tmp_path / "art")]) == 0
    results = json.loads((tmp_path / "res" / "results.json").read_text("utf-8"))
    assert results["summary"]["checks_passed"] == results["summary"]["checks_total"]
