"""#340: profil produkcyjny — dokumentacja API wyłączona (404), ostrzeżenia konfiguracji, ``*_FILE`` w entrypoincie."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.settings import Settings
from app.core.startup_checks import production_warnings

BACKEND_DIR = Path(__file__).resolve().parents[1]
DOC_PATHS = ("/docs", "/redoc", "/openapi.json")


def _config(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


def test_docs_are_enabled_by_default_and_disabled_in_production() -> None:
    assert _config().docs_enabled is True
    assert _config(app_env="production").docs_enabled is False
    assert _config(app_env="PROD").docs_enabled is False


def test_explicit_flag_overrides_the_profile_default() -> None:
    assert _config(app_env="production", api_docs_enabled=True).docs_enabled is True
    assert _config(api_docs_enabled=False).docs_enabled is False


def _probe(env: dict[str, str]) -> dict[str, int]:
    """Status odpowiedzi na ścieżki dokumentacji w prawdziwym procesie z zaimportowanym ``app.main``."""
    code = (
        "import json, sys; sys.argv = ['uvicorn']; from fastapi.testclient import TestClient; import app.main as m;"
        "c = TestClient(m.app);"
        f"print(json.dumps({{p: c.get(p).status_code for p in {DOC_PATHS!r}}}))"
    )
    merged = {k: v for k, v in os.environ.items() if k != "API_DOCS_ENABLED"}
    merged.update({"ACCESS_TOKEN_SECRET": "", "ACCESS_TOKEN_SECRETS": "", **env})
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND_DIR, env=merged, capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_real_app_serves_docs_in_development_and_404_in_production() -> None:
    secret = {"ACCESS_TOKEN_SECRET": "s" * 32}
    dev = _probe({"APP_ENV": "development"})
    prod = _probe({"APP_ENV": "production", **secret})
    forced = _probe({"APP_ENV": "production", "API_DOCS_ENABLED": "true", **secret})

    assert dev == {"/docs": 200, "/redoc": 200, "/openapi.json": 200}
    assert prod == {"/docs": 404, "/redoc": 404, "/openapi.json": 404}
    assert forced == {"/docs": 200, "/redoc": 200, "/openapi.json": 200}


def test_production_warnings_flag_insecure_cors_and_empty_proxy_list() -> None:
    assert production_warnings(_config()) == []
    ok = _config(app_env="production", backend_cors_origins=["https://dzialki.example.pl"])
    assert production_warnings(ok) == []

    bad = _config(app_env="production", rate_limit_trust_forwarded_for=True)
    messages = production_warnings(bad)
    assert any("BACKEND_CORS_ORIGINS" in m and "http://localhost:3000" in m for m in messages)
    assert any("RATE_LIMIT_TRUSTED_PROXIES" in m for m in messages)
    assert any("*" in m for m in production_warnings(_config(app_env="production", backend_cors_origins=["*"])))


_ENTRYPOINT_CANDIDATES = (
    BACKEND_DIR / "docker-entrypoint.sh",
    Path(os.environ.get("REPO_ROOT", "/repo")) / "backend" / "docker-entrypoint.sh",
    Path("/usr/local/bin/dzialki-entrypoint"),
)
ENTRYPOINT = next((path for path in _ENTRYPOINT_CANDIDATES if path.exists()), _ENTRYPOINT_CANDIDATES[0])
FILE_VARIABLES = ("DATABASE_URL", "ACCESS_TOKEN_SECRET", "ACCESS_TOKEN_SECRETS", "ADMIN_API_KEYS", "GEMINI_API_KEY")


def _entrypoint(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    clean = {
        k: v for k, v in os.environ.items() if not k.endswith("_FILE") and k not in FILE_VARIABLES
    }
    return subprocess.run(
        ["sh", str(ENTRYPOINT), "sh", "-c", 'printf "%s|%s" "$DATABASE_URL" "$ACCESS_TOKEN_SECRETS"'],
        env={**clean, "RUN_MIGRATIONS": "false", **env},
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.skipif(not ENTRYPOINT.exists(), reason="entrypoint nie jest częścią kopii repozytorium")
def test_entrypoint_reads_secrets_from_files_and_prefers_them_over_plain_env(tmp_path: Path) -> None:
    (tmp_path / "db").write_text("postgresql+psycopg2://app:s3cret@db/x\n")
    (tmp_path / "tok").write_text("k1:abc\n")

    done = _entrypoint(
        {
            "DATABASE_URL": "postgresql+psycopg2://app:app@db/x",
            "DATABASE_URL_FILE": str(tmp_path / "db"),
            "ACCESS_TOKEN_SECRETS_FILE": str(tmp_path / "tok"),
        }
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout == "postgresql+psycopg2://app:s3cret@db/x|k1:abc"


@pytest.mark.skipif(not ENTRYPOINT.exists(), reason="entrypoint nie jest częścią kopii repozytorium")
def test_entrypoint_fails_when_a_secret_file_is_missing(tmp_path: Path) -> None:
    done = _entrypoint({"ACCESS_TOKEN_SECRETS_FILE": str(tmp_path / "missing")})

    assert done.returncode != 0
    assert "ACCESS_TOKEN_SECRETS_FILE" in done.stderr


@pytest.mark.skipif(not ENTRYPOINT.exists(), reason="entrypoint nie jest częścią kopii repozytorium")
def test_entrypoint_without_file_variables_keeps_plain_env() -> None:
    done = _entrypoint({"DATABASE_URL": "postgresql+psycopg2://app:app@db/x", "ACCESS_TOKEN_SECRETS": "k:v"})

    assert done.returncode == 0, done.stderr
    assert done.stdout == "postgresql+psycopg2://app:app@db/x|k:v"
