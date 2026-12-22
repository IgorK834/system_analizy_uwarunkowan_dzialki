#!/usr/bin/env python3
"""Pakiet dowodowy wydania (release candidate): manifest skrótów wyników, weryfikacja i raport wydania.

Zadanie #357 (BK-705/706). Tylko biblioteka standardowa; działa na drzewie plików (bez gita i sieci),
a `git`/`docker` są używane tylko do pól informacyjnych raportu wydania i tylko wtedy, gdy są dostępne.

Co jest w repozytorium, a co jest generowane:

* ``docs/evidence/MANIFEST.sha256`` — skróty SHA-256 *zamrożonych wyników* z ``docs/evaluation/results/``
  (format ``sha256sum``: ``<skrót>  <ścieżka od korzenia repozytorium>``). Zmienia się tylko wtedy, gdy zmieniają się
  pliki wyników; odnawia go ``generate``.
* ``docs/evidence/INDEX.md`` — ręcznie utrzymywany wykaz: grupa wyników → co dowodzi → polecenie, które ją wytworzyło.
* raport wydania (``bundle``) — wszystko, co zmienia się z każdym commitem (SHA commita, skróty lockfile'i,
  Dockerfile'i i Compose, przypięte obrazy, identyfikatory zbudowanych obrazów, skróty dołączonych logów testów)
  zapisywany poza gitem, do katalogu wskazanego przez `--out`.

Polecenia::

    python3 backend/scripts/evidence_pack.py generate            # przepisz MANIFEST.sha256
    python3 backend/scripts/evidence_pack.py verify [--strict]   # skróty + kompletność indeksu
    python3 backend/scripts/evidence_pack.py bundle --out DIR    # raport wydania (JSON + Markdown)
    python3 backend/scripts/evidence_pack.py reproduce           # odtworzenie kluczowych tabel offline i porównanie

Kod wyjścia: 0 — zgodne, 1 — niezgodność, 2 — błąd użycia lub środowiska. Niczego nie tworzy w gicie ani w GitHubie.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

RESULTS_REL = "docs/evaluation/results"
EVIDENCE_REL = "docs/evidence"
MANIFEST_REL = f"{EVIDENCE_REL}/MANIFEST.sha256"
INDEX_REL = f"{EVIDENCE_REL}/INDEX.md"
SCHEMA_VERSION = "1.0.0"

# Pliki, które nie są dowodem (lokalne śmieci narzędzi), pomijane przy skanowaniu wyników.
_IGNORED_NAMES = {".DS_Store", "Thumbs.db"}
_IGNORED_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache"}

# Wejścia wydania: ich skróty trafiają do raportu wydania (nie do manifestu w gicie — zmieniają się z commitami).
RELEASE_INPUT_GLOBS: tuple[str, ...] = (
    "backend/requirements.in",
    "backend/requirements.lock",
    "backend/requirements-dev.in",
    "backend/requirements-dev.txt",
    "backend/Dockerfile",
    "backend/mypy-baseline.txt",
    "backend/pyproject.toml",
    "frontend/Dockerfile",
    "frontend/package.json",
    "frontend/package-lock.json",
    "docker-compose.yml",
    "docker-compose.prod.yml",
    "docker-compose.e2e.yml",
    "deploy/docker-compose.observability.yml",
    ".github/workflows/*.yml",
    ".env.example",
    "backend/tests/fixtures/reference_corpus/manifest.json",
    "backend/alembic/versions/*.py",
    "docs/evidence/INDEX.md",
    "docs/evidence/MANIFEST.sha256",
)

# Obrazy zbudowane lokalnie z repozytorium (nazwy z Compose); ich ID zależy od maszyny i commita.
LOCAL_IMAGE_TAGS: tuple[str, ...] = (
    "dzialki-backend-runtime",
    "dzialki-backend-test",
    "dzialki-frontend",
    "dzialki-backend-e2e",
    "dzialki-frontend-e2e",
)

_FROM = re.compile(r"^\s*FROM\s+(?:--platform=\S+\s+)?(?P<ref>\S+)(?:\s+AS\s+(?P<alias>\S+))?\s*$", re.I | re.M)
_COMPOSE_IMAGE = re.compile(r"^\s*image:\s*(?P<ref>[^\s#]+)", re.M)
_DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
_SHA_LINE = re.compile(r"^(?P<sha>[0-9a-f]{64}) {2}(?P<path>\S.*)$")


# --------------------------------------------------------------------------------------------------
# Korzeń repozytorium i skróty
# --------------------------------------------------------------------------------------------------
def find_repo_root(start: Path | None = None) -> Path:
    """`REPO_ROOT` (jeśli wskazuje repozytorium) albo najbliższy katalog nadrzędny z `README.md` i `backend/`."""
    env = os.environ.get("REPO_ROOT")
    if env:
        candidate = Path(env).resolve()
        if (candidate / "README.md").is_file() and (candidate / "backend").is_dir():
            return candidate
    here = (start or Path(__file__)).resolve()
    for candidate in (here, *here.parents):
        if (candidate / "README.md").is_file() and (candidate / "backend").is_dir():
            return candidate
    raise FileNotFoundError("Nie znaleziono katalogu głównego repozytorium.")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_evidence_file(path: Path, base: Path) -> bool:
    rel_parts = path.relative_to(base).parts
    if path.suffix == ".log":  # `*.log` jest w .gitignore: taki plik istnieje tylko lokalnie, nie w czystym checkoucie
        return False
    return path.is_file() and path.name not in _IGNORED_NAMES and not (_IGNORED_PARTS & set(rel_parts))


def result_files(root: Path) -> list[str]:
    """Posortowane ścieżki (od korzenia repozytorium, separator `/`) wszystkich plików wyników."""
    base = root / RESULTS_REL
    if not base.is_dir():
        return []
    return sorted(p.relative_to(root).as_posix() for p in base.rglob("*") if _is_evidence_file(p, base))


def compute_manifest(root: Path) -> dict[str, str]:
    return {rel: sha256_file(root / rel) for rel in result_files(root)}


def render_manifest(entries: dict[str, str]) -> str:
    return "".join(f"{sha}  {rel}\n" for rel, sha in sorted(entries.items()))


def parse_manifest(text: str) -> tuple[dict[str, str], list[str]]:
    """Zwraca (wpisy, błędy składni); zduplikowana ścieżka jest błędem."""
    entries: dict[str, str] = {}
    problems: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        match = _SHA_LINE.match(line)
        if not match:
            problems.append(f"MANIFEST.sha256:{number}: niepoprawny wiersz")
            continue
        rel = match.group("path")
        if rel in entries:
            problems.append(f"MANIFEST.sha256:{number}: zduplikowana ścieżka {rel}")
        entries[rel] = match.group("sha")
    return entries, problems


# --------------------------------------------------------------------------------------------------
# Indeks (INDEX.md)
# --------------------------------------------------------------------------------------------------
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_SCRIPT_TOKEN = re.compile(r"(?<![\w./-])((?:backend/)?scripts/[A-Za-z0-9_./-]+\.(?:py|sh))")
INDEX_MODES = ("offline", "live", "ręczny", "test")


def parse_index_rows(text: str) -> list[dict[str, str]]:
    """Wiersze tabeli „Wykaz wyników”: grupa | ścieżka | dowodzi | polecenie | tryb."""
    rows: list[dict[str, str]] = []
    in_section = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_section = line.strip().lower().startswith("## wykaz wyników")
            continue
        if not in_section or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 5 or set("".join(cells)) <= set("-: "):
            continue
        if cells[0].lower() == "grupa":
            continue
        rows.append(dict(zip(("group", "path", "proves", "command", "mode"), cells, strict=True)))
    return rows


def index_row_prefix(row: dict[str, str]) -> str | None:
    """Ścieżka wiersza względem korzenia repozytorium (z pierwszego fragmentu kodu), bez końcowego `/`."""
    match = _CODE_SPAN.search(row["path"])
    if not match:
        return None
    return match.group(1).strip().rstrip("/")


def referenced_scripts(row: dict[str, str]) -> list[str]:
    scripts: list[str] = []
    for span in _CODE_SPAN.findall(row["command"]):
        scripts.extend(m.group(1) for m in _SCRIPT_TOKEN.finditer(span))
    return scripts


def _covered(rel: str, prefixes: Iterable[str]) -> bool:
    return any(rel == p or rel.startswith(p + "/") for p in prefixes)


def check_index(root: Path, text: str | None = None) -> list[str]:
    """Problemy indeksu: brakujące ścieżki/skrypty, nieznany tryb, pliki wyników bez wiersza."""
    problems: list[str] = []
    index_path = root / INDEX_REL
    if text is None:
        if not index_path.is_file():
            return [f"brak pliku {INDEX_REL}"]
        text = index_path.read_text(encoding="utf-8")
    rows = parse_index_rows(text)
    if not rows:
        return [f"{INDEX_REL}: brak tabeli „Wykaz wyników”"]
    prefixes: list[str] = []
    for row in rows:
        prefix = index_row_prefix(row)
        label = row["group"] or "(bez nazwy)"
        if prefix is None:
            problems.append(f"{label}: brak ścieżki w odwrotnych apostrofach")
            continue
        if not prefix.startswith(RESULTS_REL + "/"):
            problems.append(f"{label}: ścieżka {prefix} spoza {RESULTS_REL}/")
            continue
        if not (root / prefix).exists():
            problems.append(f"{label}: ścieżka {prefix} nie istnieje")
        prefixes.append(prefix)
        tokens = [t for t in re.split(r"[,+/\s]+", row["mode"].lower()) if t]
        if not tokens or any(t not in INDEX_MODES for t in tokens):
            problems.append(f"{label}: tryb „{row['mode']}” spoza {INDEX_MODES}")
        for script in referenced_scripts(row):
            candidate = script if script.startswith(("backend/", "scripts/")) else f"backend/{script}"
            if not (root / candidate).is_file() and not (root / script).is_file():
                problems.append(f"{label}: skrypt {script} nie istnieje")
    for rel in result_files(root):
        if not _covered(rel, prefixes):
            problems.append(f"plik wyniku bez wiersza w indeksie: {rel}")
    return problems


# --------------------------------------------------------------------------------------------------
# Weryfikacja
# --------------------------------------------------------------------------------------------------
def verify(root: Path, *, strict: bool = False) -> list[str]:
    """Niezgodności manifestu z dyskiem i indeksu z wynikami (pusta lista = zgodne).

    Zawsze: poprawna składnia, skróty i istnienie wpisów, kompletność indeksu. `strict` dodatkowo: każdy plik
    wyników musi mieć wpis w manifeście (po dodaniu wyników trzeba uruchomić `generate`).
    """
    manifest_path = root / MANIFEST_REL
    if not manifest_path.is_file():
        return [f"brak pliku {MANIFEST_REL} (uruchom: python3 backend/scripts/evidence_pack.py generate)"]
    entries, problems = parse_manifest(manifest_path.read_text(encoding="utf-8"))
    if not entries:
        problems.append("manifest jest pusty")
    for rel, expected in sorted(entries.items()):
        if not rel.startswith(RESULTS_REL + "/"):
            problems.append(f"wpis poza {RESULTS_REL}/: {rel}")
            continue
        path = root / rel
        if not path.is_file():
            problems.append(f"brak pliku z manifestu: {rel}")
        elif sha256_file(path) != expected:
            problems.append(f"zły skrót SHA-256: {rel}")
    if strict:
        missing = sorted(set(result_files(root)) - set(entries))
        problems.extend(f"plik wyników bez wpisu w manifeście: {rel}" for rel in missing)
    problems.extend(check_index(root))
    return problems


# --------------------------------------------------------------------------------------------------
# Przypięte obrazy i lockfile'e
# --------------------------------------------------------------------------------------------------
def dockerfile_base_images(text: str) -> list[str]:
    """Obrazy zewnętrzne z `FROM` (bez odwołań do wcześniejszych etapów)."""
    stages: set[str] = set()
    refs: list[str] = []
    for match in _FROM.finditer(text):
        ref = match.group("ref")
        if ref not in stages and ref.lower() != "scratch":
            refs.append(ref)
        if match.group("alias"):
            stages.add(match.group("alias"))
    return refs


def compose_images(text: str) -> list[str]:
    return [m.group("ref").strip("'\"") for m in _COMPOSE_IMAGE.finditer(text)]


def is_local_image(ref: str) -> bool:
    return ref.startswith("dzialki-")


def unpinned_external_images(root: Path) -> list[str]:
    """Obrazy zewnętrzne (Dockerfile'e i pliki Compose) bez `@sha256:`; obrazy `dzialki-*` budujemy sami."""
    problems: list[str] = []
    for rel in ("backend/Dockerfile", "frontend/Dockerfile"):
        path = root / rel
        if path.is_file():
            problems.extend(f"{rel}: {ref}" for ref in dockerfile_base_images(path.read_text(encoding="utf-8")) if not _DIGEST.search(ref))
    for path in sorted(root.glob("docker-compose*.yml")) + sorted((root / "deploy").glob("docker-compose*.yml")):
        text = path.read_text(encoding="utf-8")
        for ref in compose_images(text):
            if "${" in ref or is_local_image(ref) or _DIGEST.search(ref):
                continue
            problems.append(f"{path.relative_to(root).as_posix()}: {ref}")
    return problems


def lockfile_summary(root: Path) -> dict[str, object]:
    summary: dict[str, object] = {}
    lock = root / "backend/requirements.lock"
    if lock.is_file():
        text = lock.read_text(encoding="utf-8")
        summary["backend_requirements_lock"] = {
            "packages": len(re.findall(r"^[A-Za-z0-9_.-]+==", text, re.M)),
            "hashed": "--hash=sha256:" in text,
        }
    npm = root / "frontend/package-lock.json"
    if npm.is_file():
        data = json.loads(npm.read_text(encoding="utf-8"))
        packages = data.get("packages", {})
        summary["frontend_package_lock"] = {
            "lockfileVersion": data.get("lockfileVersion"),
            "packages": max(len(packages) - 1, 0),
            "with_integrity": sum(1 for k, v in packages.items() if k and isinstance(v, dict) and v.get("integrity")),
        }
    return summary


def expand_release_inputs(root: Path) -> list[str]:
    found: set[str] = set()
    for pattern in RELEASE_INPUT_GLOBS:
        found.update(p.relative_to(root).as_posix() for p in root.glob(pattern) if p.is_file())
    return sorted(found)


# --------------------------------------------------------------------------------------------------
# Raport wydania
# --------------------------------------------------------------------------------------------------
def _run(args: list[str], cwd: Path) -> str | None:
    if shutil.which(args[0]) is None:
        return None
    try:
        done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def git_state(root: Path) -> dict[str, object]:
    if not (root / ".git").exists():
        return {"available": False}
    status = _run(["git", "status", "--porcelain"], root)
    return {
        "available": True,
        "commit": _run(["git", "rev-parse", "HEAD"], root),
        "branch": _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], root),
        "describe": _run(["git", "describe", "--tags", "--always", "--dirty"], root),
        "dirty": bool(status) if status is not None else None,
        "tags_at_head": (_run(["git", "tag", "--points-at", "HEAD"], root) or "").split(),
    }


def image_ids(tags: Iterable[str], root: Path) -> dict[str, str | None]:
    return {tag: _run(["docker", "image", "inspect", "--format", "{{.Id}}", tag], root) for tag in tags}


def build_release_report(root: Path, *, logs: list[Path], with_images: bool) -> dict[str, object]:
    inputs = {rel: sha256_file(root / rel) for rel in expand_release_inputs(root)}
    pinned: dict[str, list[str]] = {}
    for rel in ("backend/Dockerfile", "frontend/Dockerfile"):
        path = root / rel
        if path.is_file():
            pinned[rel] = dockerfile_base_images(path.read_text(encoding="utf-8"))
    for path in sorted(root.glob("docker-compose*.yml")) + sorted((root / "deploy").glob("docker-compose*.yml")):
        refs = [r for r in compose_images(path.read_text(encoding="utf-8")) if not is_local_image(r) and "${" not in r]
        if refs:
            pinned[path.relative_to(root).as_posix()] = refs
    manifest_path = root / MANIFEST_REL
    manifest_entries = parse_manifest(manifest_path.read_text(encoding="utf-8"))[0] if manifest_path.is_file() else {}
    report: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git": git_state(root),
        "host": {"python": platform.python_version(), "platform": platform.platform(), "machine": platform.machine()},
        "evidence": {
            "manifest": MANIFEST_REL,
            "manifest_sha256": sha256_file(manifest_path) if manifest_path.is_file() else None,
            "result_files": len(manifest_entries),
            "verify_problems": verify(root, strict=True),
        },
        "lockfiles": lockfile_summary(root),
        "unpinned_external_images": unpinned_external_images(root),
        "pinned_images": pinned,
        "release_inputs_sha256": inputs,
        "attached_logs": {str(p.name): sha256_file(p) for p in logs if p.is_file()},
        "missing_logs": [str(p) for p in logs if not p.is_file()],
    }
    if with_images:
        report["local_images"] = image_ids(LOCAL_IMAGE_TAGS, root)
    return report


def render_release_markdown(report: dict[str, object]) -> str:
    git = report["git"]
    assert isinstance(git, dict)
    evidence = report["evidence"]
    assert isinstance(evidence, dict)
    lines = [
        "# Raport wydania (wygenerowany)",
        "",
        f"* Wygenerowano: {report['generated_at']}",
        f"* Commit: `{git.get('commit')}` (gałąź `{git.get('branch')}`, drzewo brudne: {git.get('dirty')})",
        f"* Tagi na HEAD: {', '.join(git.get('tags_at_head') or []) or 'brak'}",
        f"* Manifest wyników: `{evidence['manifest']}`, SHA-256 `{evidence['manifest_sha256']}`, plików: {evidence['result_files']}",
        f"* Niezgodności dowodów: {len(evidence['verify_problems'])}",  # type: ignore[arg-type]
        f"* Obrazy zewnętrzne bez przypięcia: {len(report['unpinned_external_images'])}",  # type: ignore[arg-type]
        "",
        "## Skróty wejść wydania",
        "",
        "| Plik | SHA-256 |",
        "|---|---|",
    ]
    inputs = report["release_inputs_sha256"]
    assert isinstance(inputs, dict)
    migrations = [rel for rel in inputs if rel.startswith("backend/alembic/versions/")]
    lines.extend(f"| `{rel}` | `{sha}` |" for rel, sha in inputs.items() if rel not in migrations)
    lines.append(f"| migracje Alembic ({len(migrations)} plików; skróty w JSON) | — |")
    lines += ["", "## Lockfile'e", "", "```json", json.dumps(report["lockfiles"], indent=2, ensure_ascii=False), "```", ""]
    lines += ["## Przypięte obrazy", ""]
    pinned = report["pinned_images"]
    assert isinstance(pinned, dict)
    for rel, refs in pinned.items():
        lines.append(f"* `{rel}`")
        lines.extend(f"  * `{ref}`" for ref in refs)
    logs = report["attached_logs"]
    assert isinstance(logs, dict)
    lines += ["", "## Dołączone logi testów (SHA-256)", ""]
    lines.extend(f"* `{name}`: `{sha}`" for name, sha in logs.items()) if logs else lines.append("* brak (dołącz `--log plik`)")
    images = report.get("local_images")
    if isinstance(images, dict):
        lines += ["", "## Obrazy lokalne (ID)", ""]
        lines.extend(f"* `{tag}`: `{image or 'niezbudowany'}`" for tag, image in images.items())
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------------------
# Odtworzenie kluczowych tabel (offline)
# --------------------------------------------------------------------------------------------------
_CSV_VOLATILE = {"commit_sha", "timestamps"}
# Metryki czasu i pamięci podręcznej zależą od maszyny i kolejności, nie od wyniku merytorycznego.
_CSV_VOLATILE_METRICS = ("duration_", "cache_")


def csv_metrics(path: Path) -> dict[str, tuple[str, ...]]:
    """Wiersze metryk (klucz: kolumna `metric`) bez kolumn i metryk zmiennych między przebiegami."""
    import csv

    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        keep = [c for c in (reader.fieldnames or []) if c not in _CSV_VOLATILE and c != "metric"]
        return {
            row["metric"]: tuple(row[c] for c in keep)
            for row in reader
            if not row["metric"].startswith(_CSV_VOLATILE_METRICS)
        }


def compare_metrics(committed: Path, fresh: Path) -> tuple[bool, str]:
    """Każda zamrożona metryka musi mieć identyczny wiersz; metryki dodane później są tylko wykazane."""
    old, new = csv_metrics(committed), csv_metrics(fresh)
    missing = sorted(set(old) - set(new))
    changed = sorted(k for k in old if k in new and old[k] != new[k])
    added = sorted(set(new) - set(old))
    detail = f"metryk zamrożonych {len(old)}, różnych {len(changed)}, brakujących {len(missing)}, dodanych później {len(added)}"
    return not missing and not changed, detail


def _json_value(path: Path, dotted: str) -> object:
    value: object = json.loads(path.read_text(encoding="utf-8"))
    for key in dotted.split("."):
        value = value[int(key)] if isinstance(value, list) else value[key]  # type: ignore[index]
    return value


# (nazwa, wynik w repozytorium, polecenie (z {out}), sposób porównania)
REPRODUCTIONS: tuple[dict[str, object], ...] = (
    {
        "name": "reference-corpus",
        "title": "Metryki korpusu referencyjnego (BK-004)",
        "committed": f"{RESULTS_REL}/reference-corpus",
        "argv": [
            "backend/scripts/evaluate_reference_corpus.py",
            "--corpus", "backend/tests/fixtures/reference_corpus/manifest.json",
            "--output-dir", "{out}", "--mode", "offline",
        ],
        "compare": ("csv", "metrics.csv"),
    },
    {
        "name": "centroid",
        "title": "Centroid a przecięcie (BK-602, AU-112)",
        "committed": f"{RESULTS_REL}/au112-113/centroid",
        "argv": [
            "backend/scripts/compare_centroid_intersection.py",
            "--corpus", "backend/tests/fixtures/centroid_corpus/manifest.json",
            "--zone-layers", "backend/tests/fixtures/centroid_zone_layers",
            "--repeat", "2", "--output-dir", "{out}",
        ],
        "compare": ("json", "determinism.json", "result_sha256.0"),
    },
    {
        "name": "parser-legacy",
        "title": "Parser MPZP legacy (BK-603)",
        "committed": f"{RESULTS_REL}/parser/legacy",
        "argv": [
            "backend/scripts/evaluate_mpzp_parser.py",
            "--mode", "offline", "--engine", "legacy", "--repeat", "2", "--output-dir", "{out}",
        ],
        "compare": ("json", "determinism.json", "substantive_sha256.0"),
    },
)


def _locate(out: Path, name: str) -> Path | None:
    direct = out / name
    if direct.is_file():
        return direct
    found = sorted(out.rglob(name))
    return found[0] if found else None


def reproduce(root: Path, *, only: set[str], keep: Path | None) -> list[dict[str, str]]:
    """Uruchamia polecenia offline do katalogu tymczasowego i porównuje istotę wyniku z zamrożoną."""
    results: list[dict[str, str]] = []
    base = keep or Path(tempfile.mkdtemp(prefix="evidence-reproduce-"))
    for spec in REPRODUCTIONS:
        name = str(spec["name"])
        if only and name not in only:
            continue
        out = base / name
        out.mkdir(parents=True, exist_ok=True)
        argv = [sys.executable, *[str(a).replace("{out}", str(out)) for a in spec["argv"]]]  # type: ignore[union-attr]
        done = subprocess.run(argv, cwd=root, capture_output=True, text=True, check=False)
        record = {"name": name, "title": str(spec["title"]), "exit_code": str(done.returncode), "outcome": ""}
        kind, filename, *rest = spec["compare"]  # type: ignore[misc]
        committed = root / str(spec["committed"]) / filename
        fresh = _locate(out, filename)
        if fresh is None or not committed.is_file():
            record["outcome"] = f"BRAK: nie powstał {filename}" if fresh is None else f"BRAK: w repozytorium nie ma {committed}"
            record["detail"] = (done.stderr or done.stdout)[-400:]
        elif kind == "csv":
            same, detail = compare_metrics(committed, fresh)
            record["outcome"] = "ZGODNE" if same else "RÓŻNICA"
            record["detail"] = detail
        else:
            old, new = _json_value(committed, rest[0]), _json_value(fresh, rest[0])
            record["outcome"] = "ZGODNE" if old == new else "RÓŻNICA"
            record["detail"] = f"zamrożony {old} / odtworzony {new}"
        results.append(record)
    return results


# --------------------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------------------
def _cmd_generate(root: Path, _: argparse.Namespace) -> int:
    entries = compute_manifest(root)
    if not entries:
        sys.stderr.write(f"Brak plików w {RESULTS_REL}\n")
        return 2
    target = root / MANIFEST_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_manifest(entries), encoding="utf-8")
    print(f"Zapisano {MANIFEST_REL}: {len(entries)} plików")
    return 0


def _cmd_verify(root: Path, args: argparse.Namespace) -> int:
    problems = verify(root, strict=args.strict)
    unpinned = unpinned_external_images(root)
    problems.extend(f"obraz zewnętrzny bez @sha256: {item}" for item in unpinned)
    for problem in problems:
        print(f"BŁĄD: {problem}")
    if problems:
        print(f"Niezgodności: {len(problems)}")
        return 1
    print(f"OK: manifest, indeks i przypięcie obrazów zgodne ({len(parse_manifest((root / MANIFEST_REL).read_text(encoding='utf-8'))[0])} plików)")
    return 0


def _cmd_bundle(root: Path, args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report = build_release_report(root, logs=[Path(p) for p in args.log], with_images=args.images)
    (out / "release-evidence.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    (out / "release-evidence.md").write_text(render_release_markdown(report), encoding="utf-8")
    print(f"Zapisano {out / 'release-evidence.json'} i {out / 'release-evidence.md'}")
    problems = report["evidence"]["verify_problems"]  # type: ignore[index]
    return 1 if problems or report["unpinned_external_images"] else 0


def _cmd_reproduce(root: Path, args: argparse.Namespace) -> int:
    results = reproduce(root, only=set(args.only), keep=Path(args.out) if args.out else None)
    if not results:
        sys.stderr.write("Nie wybrano żadnego odtworzenia (--only)\n")
        return 2
    width = max(len(r["name"]) for r in results)
    for r in results:
        print(f"{r['name']:<{width}}  kod={r['exit_code']}  {r['outcome']}  {r.get('detail', '')}".rstrip())
    differs = [r for r in results if r["outcome"] != "ZGODNE"]
    return 0 if not differs or args.allow_drift else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0] if __doc__ else None)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("generate", help="przepisz docs/evidence/MANIFEST.sha256").set_defaults(func=_cmd_generate)
    p_verify = sub.add_parser("verify", help="sprawdź skróty, indeks i przypięcie obrazów")
    p_verify.add_argument("--strict", action="store_true", help="każdy plik wyników musi mieć wpis w manifeście")
    p_verify.set_defaults(func=_cmd_verify)
    p_bundle = sub.add_parser("bundle", help="raport wydania (poza gitem)")
    p_bundle.add_argument("--out", required=True)
    p_bundle.add_argument("--log", action="append", default=[], help="plik logu testów do dołączenia skrótu (wielokrotnie)")
    p_bundle.add_argument("--images", action="store_true", help="dodaj ID lokalnie zbudowanych obrazów (docker)")
    p_bundle.set_defaults(func=_cmd_bundle)
    p_repro = sub.add_parser("reproduce", help="odtwórz kluczowe tabele offline i porównaj z zamrożonymi")
    p_repro.add_argument("--only", action="append", default=[], choices=[str(s["name"]) for s in REPRODUCTIONS])
    p_repro.add_argument("--out", help="katalog na odtworzone wyniki (domyślnie tymczasowy)")
    p_repro.add_argument("--allow-drift", action="store_true", help="różnica nie zmienia kodu wyjścia")
    p_repro.set_defaults(func=_cmd_reproduce)
    args = parser.parse_args(argv)
    try:
        root = find_repo_root()
    except FileNotFoundError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    return int(args.func(root, args))


if __name__ == "__main__":
    raise SystemExit(main())
