"""#340: statyczna kontrola profilu produkcyjnego (docker-compose.prod.yml, deploy/Caddyfile, CI, skrypt nagłówków)."""

from __future__ import annotations

import http.server
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.repo_structure import find_repo_root


class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader znający znaczniki Compose ``!reset`` i ``!override`` (wartość zostaje jako dane)."""


def _tagged(loader: yaml.SafeLoader, tag_suffix: str, node: yaml.Node) -> Any:
    if isinstance(node, yaml.MappingNode):
        return {"__tag__": tag_suffix, "value": loader.construct_mapping(node, deep=True)}
    if isinstance(node, yaml.SequenceNode):
        return {"__tag__": tag_suffix, "value": loader.construct_sequence(node, deep=True)}
    return {"__tag__": tag_suffix, "value": loader.construct_scalar(node)}  # type: ignore[arg-type]


_ComposeLoader.add_multi_constructor("!", _tagged)


@pytest.fixture(scope="module")
def root() -> Path:
    return find_repo_root()


@pytest.fixture(scope="module")
def prod(root: Path) -> dict[str, Any]:
    return yaml.load((root / "docker-compose.prod.yml").read_text(encoding="utf-8"), Loader=_ComposeLoader)  # noqa: S506


@pytest.fixture(scope="module")
def caddyfile(root: Path) -> str:
    return (root / "deploy" / "Caddyfile").read_text(encoding="utf-8")


def test_only_the_proxy_publishes_ports_and_the_others_reset_them(prod: dict[str, Any]) -> None:
    services = prod["services"]
    for name in ("db", "backend", "frontend"):
        assert services[name]["ports"] == {"__tag__": "reset", "value": []}, name
    published = services["caddy"]["ports"]
    assert [p.rsplit(":", 1)[1] for p in published] == ["80", "443"]
    assert [name for name, service in services.items() if name != "caddy" and "ports" in service and service["ports"] != {"__tag__": "reset", "value": []}] == []


def test_production_settings_live_only_in_the_prod_override(root: Path, prod: dict[str, Any]) -> None:
    env = prod["services"]["backend"]["environment"]
    assert env["APP_ENV"] == "production"
    assert env["RATE_LIMIT_TRUST_FORWARDED_FOR"] == "true"
    assert env["TRUSTED_PROXY_COUNT"] == "1"
    assert env["RATE_LIMIT_TRUSTED_PROXIES"]
    # CORS = jedna domena z PUBLIC_ORIGIN; bez domyślnej wartości (brak zmiennej = błąd Compose).
    assert "${PUBLIC_ORIGIN:?" in env["BACKEND_CORS_ORIGINS"]
    base = (root / "docker-compose.yml").read_text(encoding="utf-8")
    assert re.search(r"RATE_LIMIT_TRUST_FORWARDED_FOR: \$\{RATE_LIMIT_TRUST_FORWARDED_FOR:-false\}", base)
    assert "APP_ENV: ${APP_ENV:-development}" in base


def test_secrets_come_from_files_not_from_environment_or_images(prod: dict[str, Any]) -> None:
    secrets = prod["secrets"]
    assert set(secrets) == {"db_password", "database_url", "access_token_secrets"}
    assert all("file" in spec for spec in secrets.values())
    backend_env = prod["services"]["backend"]["environment"]
    assert backend_env["DATABASE_URL"] == "" and backend_env["DATABASE_URL_FILE"] == "/run/secrets/database_url"
    assert backend_env["ACCESS_TOKEN_SECRETS_FILE"] == "/run/secrets/access_token_secrets"
    db_env = prod["services"]["db"]["environment"]
    assert db_env["POSTGRES_PASSWORD"] == {"__tag__": "reset", "value": "null"}
    assert db_env["POSTGRES_PASSWORD_FILE"] == "/run/secrets/db_password"


def test_every_backend_image_service_reads_the_database_url_from_the_secret(root: Path, prod: dict[str, Any]) -> None:
    base = yaml.load((root / "docker-compose.yml").read_text(encoding="utf-8"), Loader=_ComposeLoader)  # noqa: S506
    # Usługi z obrazem backendu (poza testową, której nie ma w produkcji) i z adresem bazy: żadna nie zostaje z `app:app`.
    using_database = {
        name
        for name, service in base["services"].items()
        if name not in {"db", "backend-test"}
        and ("DATABASE_URL" in service.get("environment", {}) or "extends" in service or name == "backend")
    }
    assert using_database
    for name in using_database:
        env = prod["services"][name]["environment"]
        assert env["DATABASE_URL_FILE"] == "/run/secrets/database_url" and env["DATABASE_URL"] == "", name


def test_frontend_api_base_url_is_the_public_origin(prod: dict[str, Any]) -> None:
    frontend = prod["services"]["frontend"]
    assert "${PUBLIC_ORIGIN:?" in frontend["build"]["args"]["NEXT_PUBLIC_API_BASE_URL"]
    assert "${PUBLIC_ORIGIN:?" in frontend["environment"]["NEXT_PUBLIC_API_BASE_URL"]


def test_caddy_image_is_pinned_by_digest_and_has_a_healthcheck(prod: dict[str, Any]) -> None:
    caddy = prod["services"]["caddy"]
    assert re.fullmatch(r"caddy:[\w.\-]+@sha256:[0-9a-f]{64}", caddy["image"])
    assert caddy["healthcheck"]["test"][0] == "CMD"
    assert caddy["depends_on"]["backend"]["condition"] == "service_healthy"


@pytest.mark.parametrize(
    "needle",
    [
        "Strict-Transport-Security",
        "max-age=63072000; includeSubDomains; preload",
        "X-Content-Type-Options",
        "Referrer-Policy",
        "frame-ancestors 'none'",
        "worker-src 'self' blob:",
        "object-src 'none'",
        "tls {$CADDY_TLS:internal}",
        "reverse_proxy backend:8000",
        "reverse_proxy frontend:3000",
    ],
)
def test_caddyfile_contains_the_required_directives(caddyfile: str, needle: str) -> None:
    assert needle in caddyfile


def test_csp_has_no_unsafe_eval_wildcards_or_plain_http(caddyfile: str) -> None:
    match = re.search(r'Content-Security-Policy "([^"]+)"', caddyfile)
    assert match is not None
    csp = match.group(1)
    assert "unsafe-eval" not in csp
    assert not re.search(r"(^|[ ;])\*([ ;]|$)|http:", csp)


def _csp(caddyfile: str) -> str:
    match = re.search(r'Content-Security-Policy "([^"]+)"', caddyfile)
    assert match is not None
    return match.group(1)


def test_csp_has_no_external_sources_so_the_browser_cannot_reach_the_tile_provider(caddyfile: str) -> None:
    """#343 (ADR-047): kafle podkładu idą przez proxy backendu — w CSP nie ma żadnego hosta zewnętrznego."""
    csp = _csp(caddyfile)
    assert "tile.openstreetmap.org" not in csp
    assert not re.search(r"https?://|[a-z0-9-]+\.[a-z]{2,}", csp), csp
    for directive in ("img-src", "connect-src"):
        sources = re.search(rf"{directive} ([^;]+)", csp)
        assert sources is not None and set(sources.group(1).split()) <= {"'self'", "data:", "blob:"}, directive


def test_production_profile_builds_the_frontend_in_proxy_basemap_mode(root: Path, prod: dict[str, Any]) -> None:
    """Profil produkcyjny nie wykonuje żądań do tile.openstreetmap.org: przeglądarka dostaje adres kafli z własnej domeny."""
    args = prod["services"]["frontend"]["build"]["args"]
    assert args["NEXT_PUBLIC_BASEMAP_MODE"] == "proxy"
    assert "tile.openstreetmap.org" not in (root / "docker-compose.prod.yml").read_text(encoding="utf-8")
    backend_env = prod["services"]["backend"]["environment"]
    # Brak klucza dostawcy w repozytorium: wartość tylko z środowiska operatora (pusta domyślnie), nigdy literał.
    assert backend_env["BASEMAP_UPSTREAM_API_KEY"] == "${BASEMAP_UPSTREAM_API_KEY:-}"
    assert backend_env["BASEMAP_UPSTREAM_URL_TEMPLATE"] == "${BASEMAP_UPSTREAM_URL_TEMPLATE:-}"
    dockerfile = (root / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert "ARG NEXT_PUBLIC_BASEMAP_MODE=direct" in dockerfile, "dev i E2E domyślnie bez zmian"


def test_the_e2e_stack_keeps_direct_osm_with_a_stubbed_browser_route(root: Path) -> None:
    e2e = (root / "docker-compose.e2e.yml").read_text(encoding="utf-8")
    assert "NEXT_PUBLIC_BASEMAP_MODE: direct" in e2e


def test_no_basemap_api_key_is_committed(root: Path) -> None:
    for name in (".env.example", "docker-compose.yml", "docker-compose.prod.yml", "docker-compose.e2e.yml"):
        for line in (root / name).read_text(encoding="utf-8").splitlines():
            if "BASEMAP_UPSTREAM_API_KEY" in line and not line.lstrip().startswith("#"):
                value = line.split("=", 1)[1] if "=" in line else line.split(":", 1)[1]
                assert value.strip() in {"", "${BASEMAP_UPSTREAM_API_KEY:-}"}, f"{name}: klucz dostawcy w repozytorium"


def test_the_proxy_does_not_route_api_documentation_to_the_backend(caddyfile: str) -> None:
    matcher = re.search(r"@backend path ([^\n]+)", caddyfile)
    assert matcher is not None
    for forbidden in ("/docs", "/redoc", "/openapi.json", "/operations"):
        assert forbidden not in matcher.group(1)


def test_the_proxy_redacts_access_tokens_in_its_log(caddyfile: str) -> None:
    for name in ("access_token", "replace t REDACTED", "X-Analysis-Token", "X-Admin-Key"):
        assert name in caddyfile


def test_header_check_script_is_executable_and_ci_runs_it_against_the_production_stack(root: Path) -> None:
    script = root / "scripts" / "check_security_headers.sh"
    assert script.is_file()
    ci = (root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    job = yaml.safe_load(ci)["jobs"]["production-profile"]
    commands = "\n".join(str(step.get("run", "")) for step in job["steps"])
    assert "scripts/check_security_headers.sh --insecure" in commands
    assert "--closed-ports" in commands and "--compose" in commands
    assert "docker-compose.prod.yml" in job["env"]["COMPOSE_FILE"]
    assert "down -v" in commands


@pytest.mark.skipif(os.name != "posix", reason="bity wykonywalności tylko na POSIX")
def test_scripts_are_executable(root: Path) -> None:
    for name in ("check_security_headers.sh", "prod-secrets-init.sh"):
        path = root / "scripts" / name
        assert path.stat().st_mode & 0o111, f"{name} nie jest wykonywalny"


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("curl") is None, reason="wymaga bash i curl")
@pytest.mark.parametrize(
    ("csp", "expect_fail"),
    [
        ("default-src 'self'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'", False),
        ("default-src 'self'; img-src 'self' data: blob: https://tile.openstreetmap.org; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'", True),
        ("default-src 'self'; connect-src tile.openstreetmap.org; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'", True),
    ],
)
def test_header_script_fails_on_external_csp_sources(root: Path, csp: str, expect_fail: bool) -> None:
    """#343: skrypt kontrolny odrzuca CSP z zewnętrznym hostem (np. tile.openstreetmap.org), akceptuje CSP samych źródeł własnych."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200)
            for name, value in {
                "Strict-Transport-Security": "max-age=63072000; includeSubDomains; preload",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
                "X-Frame-Options": "DENY",
                "Permissions-Policy": "camera=()",
                "Cross-Origin-Opener-Policy": "same-origin",
                "Content-Security-Policy": csp,
                "Content-Length": "0",
            }.items():
                self.send_header(name, value)
            self.end_headers()

        def log_message(self, *args: Any) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        done = subprocess.run(
            ["bash", str(root / "scripts" / "check_security_headers.sh"), f"http://127.0.0.1:{server.server_address[1]}"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    finally:
        server.shutdown()
    csp_failures = [line for line in done.stdout.splitlines() if line.startswith("FAIL") and "zewnętrzne źródła" in line]
    assert bool(csp_failures) is expect_fail, done.stdout
