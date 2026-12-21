"""Generator paczek wzorcowych dla przeglądarkowego weryfikatora paczki audytowej (#349, AU-503).

Buduje 10 paczek ZIP prawdziwym eksporterem (``build_audit_package`` na zamrożonych odpowiedziach raportu): trzy zgodne
i siedem zmodyfikowanych (zmiana jednego bajtu, brak pliku, plik spoza manifestu, zły schemat, niebezpieczna nazwa,
zmieniony rozmiar). Każdą paczkę sprawdza prawdziwy skrypt ``scripts/verify_audit_package.py`` (podproces) i zapisuje jego
kod wyjścia oraz wypisane problemy do ``expected.json``. Test Vitest ``frontend/lib/verifyAudit.test.ts`` porównuje z tym
werdykt logiki przeglądarkowej.

Użycie (z katalogu ``backend``, w środowisku testowym backendu)::

    python -m tests.generate_audit_verifier_fixtures ../frontend/test/fixtures/audit-packages
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

from tests.test_audit_export import _package, _zip_bytes

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_audit_package.py"
FROZEN_DATE = (1980, 1, 1, 0, 0, 0)


def _read(archive: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        return {info.filename: zf.read(info) for info in zf.infolist() if not info.is_dir()}


def _write(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            zf.writestr(zipfile.ZipInfo(name, date_time=FROZEN_DATE), files[name], compress_type=zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def _flip(data: bytes) -> bytes:
    raw = bytearray(data)
    raw[len(raw) // 2] ^= 0x01
    return bytes(raw)


def _manifest_with(files: dict[str, bytes], **changes: Any) -> bytes:
    manifest = json.loads(files["manifest.json"])
    manifest.update(changes)
    return json.dumps(manifest, sort_keys=True).encode("utf-8")


def build_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    base = {name: _read(_zip_bytes(_package(fixture=name))) for name in ("multizone", "project", "long_tables")}

    def add(case_id: str, description: str, files: dict[str, bytes], package_sha256: str | None = None) -> None:
        cases.append({"id": case_id, "description": description, "archive": _write(files), "package_sha256": package_sha256})

    flood = next(name for name in sorted(base["multizone"]) if name.startswith("layers/"))
    add("01-multizone-ok", "zgodna paczka (multizone)", base["multizone"])
    add("02-project-ok-with-hash", "zgodna paczka (project) z poprawną sumą całej paczki", base["project"], "@correct")
    add("03-long-tables-ok-wrong-hash", "zgodna zawartość, błędna suma całej paczki", base["long_tables"], "0" * 64)
    add("04-flip-layer", f"zmieniony jeden bajt w {flood}", {**base["multizone"], flood: _flip(base["multizone"][flood])})
    add("05-flip-analysis", "zmieniony jeden bajt w analysis.json", {**base["project"], "analysis.json": _flip(base["project"]["analysis.json"])})
    add("06-flip-readme", "zmieniony jeden bajt w README.md", {**base["long_tables"], "README.md": _flip(base["long_tables"]["README.md"])})
    missing = {k: v for k, v in base["multizone"].items() if k != "sources.json"}
    add("07-missing-file", "brak sources.json", missing)
    add("08-extra-file", "plik spoza manifestu", {**base["project"], "dodatkowy.txt": b"x"})
    add("09-bad-schema", "nieobsługiwany schemat manifestu",
        {**base["multizone"], "manifest.json": _manifest_with(base["multizone"], schema_version="audit-package/2")})
    files = dict(base["long_tables"])
    files["README.md"] = files["README.md"] + b"x"
    files["../uciekinier.txt"] = b"x"
    add("10-resized-and-unsafe-name", "zmieniony rozmiar README.md i niebezpieczna nazwa wpisu", files)
    return cases


def run_cli(path: Path, package_sha256: str | None) -> dict[str, Any]:
    command = [sys.executable, str(SCRIPT), str(path)]
    if package_sha256:
        command += ["--package-sha256", package_sha256]
    done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    lines = done.stdout.splitlines()
    problems = [line[4:] for line in lines if line.startswith("  - ")]
    return {"exit_code": done.returncode, "problems": problems, "stdout": done.stdout, "stderr": done.stderr}


def main(argv: list[str]) -> int:
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    expected: list[dict[str, Any]] = []
    for case in build_cases():
        path = out / f"{case['id']}.zip"
        path.write_bytes(case["archive"])
        sha = hashlib.sha256(case["archive"]).hexdigest()
        arg = sha if case["package_sha256"] == "@correct" else case["package_sha256"]
        expected.append(
            {
                "id": case["id"],
                "description": case["description"],
                "file": path.name,
                "package_sha256": arg,
                "archive_sha256": sha,
                "cli": run_cli(path, arg),
            }
        )
    (out / "expected.json").write_text(json.dumps(expected, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
