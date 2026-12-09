#!/usr/bin/env python3
"""Monitor dryfu kontraktów usług źródłowych (BK-703, AU-605).

Pobiera na żywo GetCapabilities/DescribeFeatureType usług Rejestru Urbanistycznego (WMS/WFS/CSW) i KIMPZP
oraz próbkowe odpowiedzi KIMPZP (GetFeatureInfo) i ULDK (GetParcelById), po czym porównuje je z zamrożonymi
kopiami w ``tests/fixtures`` w dwóch warstwach:

* **semantycznie** — wersje, układy współrzędnych (CRS), typy cech/warstwy, adresy URL operacji, parametry
  operacji i pola schematu; porównanie nie zależy od kolejności elementów (zbiory i słowniki), więc samo
  przestawienie elementów nie jest zmianą;
* **skrótem SHA-256** — bajty zamrożone i bajty pobrane (stary i nowy skrót trafiają do raportu).

Każdy cel kończy się jednym z rozłącznych wyników: ``unchanged`` (brak różnic), ``cosmetic`` (inny skrót, ta
sama semantyka), ``drift`` (różnica semantyczna wymagająca przeglądu) albo ``unavailable`` (timeout, błąd
transportu, status HTTP, odpowiedź niemożliwa do odczytu — z dowodem). Niedostępność NIGDY nie oznacza
„bez zmian” i nie jest dryfem.

Narzędzie jest tylko do odczytu: nie zapisuje w ``tests/fixtures``, ``docs/data_sources/catalog.yaml`` ani nie
dotyka bazy i aktywnego wydania danych (nie importuje ``app.core.settings``). Nowy kontrakt nigdy nie jest
promowany automatycznie — zatwierdzenie to ręczne odświeżenie fixtures (``scripts/fetch_ru_contracts.py``) po
przeglądzie. Zapisuje wyłącznie pliki raportu wskazane przez ``--output-dir`` (nie wolno wskazać katalogu
fixtures ani ``docs/data_sources``).

Uruchomienie (z katalogu ``backend``; TLS zawsze zweryfikowany, kilkanaście żądań GET)::

    python scripts/check_contract_drift.py --output-dir /tmp/contract-drift [--only ru. --only uldk.]

Kody wyjścia: 0 — brak dryfu (``unchanged``/``cosmetic``); 1 — wykryto dryf; 3 — brak dryfu, ale co najmniej
jeden cel jest niedostępny; 2 — błąd użycia. Opis: ``docs/data_sources/contract_drift.md``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit, urlunsplit
from xml.etree import ElementTree

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.ru_contracts import RuContractError, parse_xml_root  # noqa: E402
from app.modules.imports.infrastructure.ogc_client import (  # noqa: E402
    OgcClient,
    OgcClientConfig,
    OgcError,
)
from app.modules.planning.infrastructure.kimpzp_feature_info import (  # noqa: E402
    parse_kimpzp_feature_info,
)

LOGGER = logging.getLogger("contract_drift")

REPORT_VERSION = 1
FIXTURES_DIR = BACKEND_DIR / "tests" / "fixtures"
RU_BASE_URL = "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe"
KIMPZP_URL = "https://mapy.geoportal.gov.pl/wss/ext/KrajowaIntegracjaMiejscowychPlanowZagospodarowaniaPrzestrzennego"
ULDK_URL = "https://uldk.gugik.gov.pl/"
ULDK_SAMPLE_ID = "146510_8.0502.1/3"
BYTE_LIMIT = 4 * 1024 * 1024

EXIT_OK, EXIT_DRIFT, EXIT_USAGE, EXIT_UNAVAILABLE = 0, 1, 2, 3

STATUS_UNCHANGED = "unchanged"
STATUS_COSMETIC = "cosmetic"
STATUS_DRIFT = "drift"
STATUS_UNAVAILABLE = "unavailable"

SEVERITY_BREAKING = "breaking"
SEVERITY_INFO = "info"

# Zalecany zakres przeglądu po zmianie kontraktu danej usługi (ścieżki względem korzenia repozytorium).
REVIEW_SCOPE: Mapping[str, tuple[str, ...]] = {
    "ru": (
        "backend/app/core/ru_contracts.py",
        "backend/app/modules/imports/infrastructure/ogc_client.py",
        "backend/scripts/fetch_ru_contracts.py (odświeżenie fixtures po przeglądzie)",
        "docs/data_sources/ru_contracts.md",
    ),
    "kimpzp": (
        "backend/app/modules/planning/infrastructure/kimpzp_feature_info.py",
        "backend/app/services/mpzp.py",
        "backend/scripts/capture_kimpzp_fixtures.py (odświeżenie fixtures po przeglądzie)",
        "docs/data_sources/mpzp_contracts.md",
    ),
    "uldk": (
        "backend/app/services/uldk.py",
        "backend/tests/fixtures/source_contracts/uldk/",
        "docs/data_sources/catalog.yaml (tylko przegląd, bez automatycznej zmiany)",
    ),
}

_CRS_TAGS = frozenset({"DefaultCRS", "OtherCRS", "DefaultSRS", "OtherSRS", "SRS", "CRS"})
_MAX_FINDINGS_RENDERED = 200


# --- Cele ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Target:
    target_id: str
    family: str  # klucz REVIEW_SCOPE
    kind: str  # capabilities | schema | kimpzp_sample | uldk_sample
    frozen: Path
    url: str
    params: Mapping[str, str] = field(default_factory=dict)
    # Zamrożona kopia jest przycięta (fixture zanonimizowany): nowe elementy na żywo nie są dryfem.
    trimmed: bool = False

    @property
    def host(self) -> str:
        return (urlsplit(self.url).hostname or "").casefold()


def _split_url(url: str) -> tuple[str, dict[str, str]]:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", "")), dict(parse_qsl(parts.query))


def default_targets(fixtures_dir: Path = FIXTURES_DIR) -> list[Target]:
    """Cele wynikające z zamrożonych kopii: RU (manifest URL), RU MPZP, KIMPZP (Capabilities i próbki), ULDK."""

    targets: list[Target] = []
    ru_dir = fixtures_dir / "ru"
    ru_manifest = _load_json(ru_dir / "manifest.json")
    for filename, target_id, kind in (
        ("wms_pog_capabilities_1_3_0.xml", "ru.wms_pog.capabilities", "capabilities"),
        ("wfs_pog_capabilities_2_0_0.xml", "ru.wfs_pog.capabilities", "capabilities"),
        ("csw_capabilities_2_0_2.xml", "ru.csw.capabilities", "capabilities"),
        ("wfs_pog_describe_feature_type_3_0.xsd", "ru.wfs_pog.describe_feature_type", "schema"),
        ("planowaniePrzestrzenne_3_0.xsd", "ru.app_schema.planowanie_przestrzenne_3_0", "schema"),
    ):
        entry = ru_manifest.get(filename)
        if not isinstance(entry, dict) or not entry.get("url"):
            continue
        url, params = _split_url(str(entry["url"]))
        targets.append(Target(target_id, "ru", kind, ru_dir / filename, url, params))

    mpzp_dir = fixtures_dir / "source_contracts" / "mpzp"
    mpzp_wfs = f"{RU_BASE_URL}/app-mpzp/wfs"
    targets.append(
        Target(
            "ru.wfs_mpzp.capabilities",
            "ru",
            "capabilities",
            mpzp_dir / "ru_mpzp_getcapabilities.xml",
            mpzp_wfs,
            {"service": "WFS", "version": "2.0.0", "request": "GetCapabilities"},
        )
    )
    targets.append(
        Target(
            "ru.wfs_mpzp.describe_feature_type",
            "ru",
            "schema",
            mpzp_dir / "ru_mpzp_describe.xml",
            mpzp_wfs,
            {"service": "WFS", "version": "2.0.0", "request": "DescribeFeatureType"},
        )
    )

    contracts = fixtures_dir / "source_contracts"
    targets.append(
        Target(
            "kimpzp.wms.capabilities",
            "kimpzp",
            "capabilities",
            contracts / "kimpzp_getcapabilities.xml",
            KIMPZP_URL,
            {"service": "WMS", "version": "1.1.1", "request": "GetCapabilities"},
            trimmed=True,
        )
    )
    kimpzp_manifest = _load_json(contracts / "kimpzp" / "manifest.json").get("files", {})
    for filename, entry in sorted(kimpzp_manifest.items()):
        if not isinstance(entry, dict) or not entry.get("request_url"):
            continue
        url, params = _split_url(str(entry["request_url"]))
        targets.append(
            Target(
                f"kimpzp.sample.{Path(filename).stem}",
                "kimpzp",
                "kimpzp_sample",
                contracts / "kimpzp" / filename,
                url,
                params,
            )
        )

    targets.append(
        Target(
            "uldk.sample.get_parcel_by_id",
            "uldk",
            "uldk_sample",
            contracts / "uldk" / "poprawna_146510_8.0502.1_3.txt",
            ULDK_URL,
            {"request": "GetParcelById", "id": ULDK_SAMPLE_ID, "result": "id,geom_wkt,teryt"},
        )
    )
    return targets


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# --- Semantyczne snapshoty ----------------------------------------------------------------------------------


def _ln(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(element: ElementTree.Element | None) -> str | None:
    if element is None or element.text is None:
        return None
    value = " ".join(element.text.split())
    return value or None


def _href(element: ElementTree.Element) -> str | None:
    for key, value in element.attrib.items():
        if _ln(key) == "href" and value.strip():
            return value.strip()
    return None


def _first(root: ElementTree.Element, name: str) -> ElementTree.Element | None:
    return next((item for item in root.iter() if _ln(item.tag) == name), None)


def _declare_xlink(payload: bytes) -> bytes:
    """Przycięty ręcznie fixture KIMPZP używa ``xlink:`` bez deklaracji; dopisuje ją do elementu głównego."""

    if b"xlink:" not in payload or b"xmlns:xlink" in payload:
        return payload
    match = re.search(rb"<(?![?!])[^\s>/]+", payload)
    if match is None:
        return payload
    declaration = b' xmlns:xlink="http://www.w3.org/1999/xlink"'
    return payload[: match.end()] + declaration + payload[match.end() :]


def _service_block(root: ElementTree.Element) -> ElementTree.Element:
    block = _first(root, "Service")
    return block if block is not None else root


def _crs_values(element: ElementTree.Element) -> set[str]:
    values: set[str] = set()
    for node in element.iter():
        if _ln(node.tag) in _CRS_TAGS:
            values.update((node.text or "").split())
    return values


def capabilities_snapshot(payload: bytes) -> dict[str, Any]:
    """Semantyka GetCapabilities (WMS 1.1.1/1.3.0, WFS 2.0, CSW 2.0.2) bez zależności od kolejności elementów."""

    root = parse_xml_root(_declare_xlink(payload))
    snapshot: dict[str, Any] = {
        "root": _ln(root.tag),
        "version": root.attrib.get("version"),
        "service_type": _text(_first(root, "ServiceType")) or _text(_first(_service_block(root), "Name")),
        "service_type_versions": {
            value for item in root.iter() if _ln(item.tag) == "ServiceTypeVersion" and (value := _text(item))
        },
        "fees": _text(_first(root, "Fees")),
        "access_constraints": _text(_first(root, "AccessConstraints")),
        "crs": _crs_values(root),
        "operations": {},
        "types": {},
    }
    operations: dict[str, dict[str, Any]] = snapshot["operations"]
    for item in root.iter():
        name = _ln(item.tag)
        if name == "Operation" and item.attrib.get("name"):
            operations[item.attrib["name"]] = _operation(item)
        elif name == "Request":  # WMS: elementy potomne to operacje
            for child in item:
                operations[_ln(child.tag)] = _operation(child)
    types: dict[str, dict[str, Any]] = snapshot["types"]
    for item in root.iter():
        name = _ln(item.tag)
        if name == "FeatureType":
            type_name = _text(next((c for c in item if _ln(c.tag) == "Name"), None))
            if type_name:
                types[f"feature:{type_name}"] = {
                    "default_crs": _text(next((c for c in item if _ln(c.tag) in {"DefaultCRS", "DefaultSRS"}), None)),
                    "other_crs": {
                        value
                        for c in item
                        if _ln(c.tag) in {"OtherCRS", "OtherSRS"}
                        for value in (c.text or "").split()
                    },
                }
        elif name == "Layer":
            layer_name = _text(next((c for c in item if _ln(c.tag) == "Name"), None))
            if layer_name:
                types[f"layer:{layer_name}"] = {
                    "queryable": item.attrib.get("queryable"),
                    "crs": {value for c in item if _ln(c.tag) in {"SRS", "CRS"} for value in (c.text or "").split()},
                }
    return snapshot


def _operation(element: ElementTree.Element) -> dict[str, Any]:
    urls: set[str] = set()
    formats: set[str] = set()
    parameters: dict[str, set[str]] = {}
    for node in element.iter():
        local = _ln(node.tag)
        link = _href(node)
        if link and local in {"Get", "Post", "OnlineResource"}:
            urls.add(f"{'POST' if local == 'Post' else 'GET'} {link}")
        elif local == "Format" and (value := _text(node)):
            formats.add(value)
        elif local == "Parameter" and node.attrib.get("name"):
            parameters.setdefault(node.attrib["name"], set()).update(
                value for child in node.iter() if _ln(child.tag) == "Value" and (value := _text(child))
            )
    return {"urls": urls, "formats": formats, "parameters": parameters}


def schema_snapshot(payload: bytes) -> dict[str, Any]:
    """Semantyka schematu XSD z DescribeFeatureType: przestrzeń nazw, importy, typy i ich pola."""

    root = parse_xml_root(payload)
    types: dict[str, dict[str, str | None]] = {}
    elements: dict[str, str | None] = {}
    for item in root:
        local = _ln(item.tag)
        if local in {"complexType", "simpleType"} and item.attrib.get("name"):
            fields = {
                node.attrib.get("name") or node.attrib.get("ref") or "?": node.attrib.get("type")
                for node in item.iter()
                if _ln(node.tag) == "element"
            }
            types[item.attrib["name"]] = fields  # type: ignore[assignment]
        elif local == "element" and item.attrib.get("name"):
            elements[item.attrib["name"]] = item.attrib.get("type")
    return {
        "root": _ln(root.tag),
        "target_namespace": root.attrib.get("targetNamespace"),
        "imports": {
            value
            for item in root
            if _ln(item.tag) in {"import", "include"}
            and (value := item.attrib.get("schemaLocation") or item.attrib.get("namespace"))
        },
        "types": types,
        "elements": elements,
    }


def kimpzp_sample_snapshot(payload: bytes) -> dict[str, Any]:
    """Sygnatura próbki GetFeatureInfo: wynik parsera produkcyjnego, nie treść danych."""

    text = payload.decode("utf-8", errors="replace")
    result = parse_kimpzp_feature_info(text)
    stripped = text.lstrip()
    kind = "json" if stripped.startswith(("{", "[")) else "xml" if stripped.startswith("<?xml") else "html"
    return {
        "content_kind": kind,
        "status": result.status,
        "reason_codes": set(result.reason_codes),
        "has_acts": bool(result.acts),
    }


def uldk_sample_snapshot(payload: bytes) -> dict[str, Any]:
    """Sygnatura odpowiedzi ULDK: kod statusu, liczba kolumn, rodzaj geometrii i SRID."""

    lines = payload.decode("utf-8", errors="replace").lstrip("﻿").strip().splitlines()
    code = lines[0].strip().partition(" ")[0] if lines else None
    columns = lines[1].split("|") if len(lines) > 1 else []
    geometry = columns[1].strip() if len(columns) > 1 else ""
    srid = geometry.partition(";")[0] if geometry.upper().startswith("SRID=") else None
    body = geometry.partition(";")[2] if srid else geometry
    return {
        "status_code": code,
        "line_count": len(lines),
        "column_count": len(columns),
        "geometry_type": body.partition("(")[0].strip().upper() or None,
        "srid": srid,
    }


SNAPSHOTS: Mapping[str, Callable[[bytes], dict[str, Any]]] = {
    "capabilities": capabilities_snapshot,
    "schema": schema_snapshot,
    "kimpzp_sample": kimpzp_sample_snapshot,
    "uldk_sample": uldk_sample_snapshot,
}


# --- Diff ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Finding:
    change: str  # removed | added | changed
    path: str
    old: Any
    new: Any
    severity: str

    def render(self) -> str:
        tag = "" if self.severity == SEVERITY_BREAKING else " (informacyjnie)"
        if self.change == "removed":
            return f"usunięto `{self.path}`: {_show(self.old)}{tag}"
        if self.change == "added":
            return f"dodano `{self.path}`: {_show(self.new)}{tag}"
        return f"zmieniono `{self.path}`: {_show(self.old)} -> {_show(self.new)}{tag}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "change": self.change,
            "path": self.path,
            "old": _jsonable(self.old),
            "new": _jsonable(self.new),
            "severity": self.severity,
        }


def _show(value: Any) -> str:
    return json.dumps(_jsonable(value), ensure_ascii=False, sort_keys=True)


def _jsonable(value: Any) -> Any:
    if isinstance(value, (set, frozenset)):
        return sorted(_jsonable(item) for item in value)
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))}
    return value


def semantic_diff(old: Any, new: Any, *, trimmed: bool = False, path: str = "") -> list[Finding]:
    """Różnice semantyczne; zbiory i słowniki nie mają kolejności. ``trimmed``: dodatki są tylko informacją."""

    findings: list[Finding] = []
    added_severity = SEVERITY_INFO if trimmed else SEVERITY_BREAKING
    if isinstance(old, Mapping) and isinstance(new, Mapping):
        for key in sorted(set(old) | set(new), key=str):
            child = f"{path}.{key}" if path else str(key)
            if key not in new:
                findings.append(Finding("removed", child, old[key], None, SEVERITY_BREAKING))
            elif key not in old:
                findings.append(Finding("added", child, None, new[key], added_severity))
            else:
                findings.extend(semantic_diff(old[key], new[key], trimmed=trimmed, path=child))
    elif isinstance(old, (set, frozenset)) and isinstance(new, (set, frozenset)):
        for value in sorted(old - new, key=str):
            findings.append(Finding("removed", path, value, None, SEVERITY_BREAKING))
        for value in sorted(new - old, key=str):
            findings.append(Finding("added", path, None, value, added_severity))
    elif old != new:
        findings.append(Finding("changed", path, old, new, SEVERITY_BREAKING))
    return findings


# --- Pobieranie i ocena celu ---------------------------------------------------------------------------------


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def make_client(allowed_hosts: Iterable[str], *, timeout_seconds: float = 30.0, retries: int = 1) -> OgcClient:
    return OgcClient(
        source_id="contract_drift",
        config=OgcClientConfig(
            allowed_hosts=frozenset(host for host in allowed_hosts if host),
            connect_timeout_seconds=10.0,
            read_timeout_seconds=timeout_seconds,
            total_timeout_seconds=timeout_seconds * 3,
            max_response_bytes=BYTE_LIMIT,
            max_total_bytes=BYTE_LIMIT * 2,
            retries=retries,
            backoff_seconds=1.0,
        ),
    )


def _unavailable(
    target: Target, reason: str, detail: str, checked_at: str, *, http_status: int | None = None
) -> dict[str, Any]:
    return {
        "target": target.target_id,
        "status": STATUS_UNAVAILABLE,
        "url": target.url,
        "frozen_file": target.frozen.name,
        "old_sha256": None,
        "new_sha256": None,
        "findings": [],
        "info_findings": [],
        "evidence": {
            "reason": reason,
            "detail": detail[:500],
            "http_status": http_status,
            "checked_at": checked_at,
            "note": "Brak odpowiedzi nie jest dowodem braku zmiany ani braku ograniczeń.",
        },
    }


def evaluate_target(client: OgcClient, target: Target, checked_at: str) -> dict[str, Any]:
    """Pobiera cel i porównuje z zamrożoną kopią; błąd pobrania daje ``unavailable`` z dowodem, nigdy wyjątek."""

    try:
        frozen = target.frozen.read_bytes()
    except OSError as exc:
        return _unavailable(target, "frozen_unreadable", f"{type(exc).__name__}: {exc}", checked_at)
    try:
        live = client.fetch_resource(
            target.url, params=dict(target.params), operation=target.target_id, byte_limit=BYTE_LIMIT
        )
    except OgcError as exc:
        cause = exc.__cause__
        timeout = isinstance(cause, httpx.TimeoutException) or "timeout" in str(exc).casefold()
        reason = "timeout" if timeout else "limit" if type(exc).__name__ == "OgcLimitError" else "transport"
        return _unavailable(target, reason, f"{type(exc).__name__}: {exc}", checked_at)
    if live.status_code != 200:
        return _unavailable(target, "http_status", f"HTTP {live.status_code}", checked_at, http_status=live.status_code)
    if not live.content.strip():
        return _unavailable(target, "empty_response", "Pusta odpowiedź.", checked_at, http_status=live.status_code)

    snapshot = SNAPSHOTS[target.kind]
    try:
        old_snapshot = snapshot(frozen)
    except (RuContractError, ElementTree.ParseError) as exc:
        return _unavailable(target, "frozen_unreadable", f"Zamrożona kopia: {exc}", checked_at)
    try:
        new_snapshot = snapshot(live.content)
    except (RuContractError, ElementTree.ParseError) as exc:
        preview = live.content[:200].decode("utf-8", errors="replace")
        return _unavailable(
            target,
            "invalid_response",
            f"Nieczytelna odpowiedź ({exc}); początek: {preview!r}",
            checked_at,
            http_status=live.status_code,
        )

    findings = semantic_diff(old_snapshot, new_snapshot, trimmed=target.trimmed)
    breaking = [item for item in findings if item.severity == SEVERITY_BREAKING]
    info = [item for item in findings if item.severity == SEVERITY_INFO]
    old_sha, new_sha = sha256(frozen), sha256(live.content)
    if breaking:
        status = STATUS_DRIFT
    elif target.kind in {"capabilities", "schema"} and not target.trimmed and old_sha != new_sha:
        status = STATUS_COSMETIC
    else:
        # Próbki i przycięte kopie mają inny skrót z natury (dane, brak części elementów).
        status = STATUS_UNCHANGED
    return {
        "target": target.target_id,
        "status": status,
        "url": target.url,
        "frozen_file": target.frozen.name,
        "old_sha256": old_sha,
        "new_sha256": new_sha,
        "findings": [item.as_dict() for item in breaking],
        "info_findings": [item.as_dict() for item in info],
        "evidence": None,
    }


def fixtures_digest(paths: Iterable[Path]) -> dict[str, str]:
    digest: dict[str, str] = {}
    for path in sorted(set(paths)):
        try:
            digest[str(path)] = sha256(path.read_bytes())
        except OSError:
            digest[str(path)] = "missing"
    return digest


def run_check(
    client: OgcClient,
    targets: Sequence[Target],
    *,
    checked_at: datetime | None = None,
    protected_paths: Iterable[Path] = (),
) -> dict[str, Any]:
    """Składa raport; niczego nie zapisuje. ``protected_paths`` są skrótowane przed i po przebiegu."""

    stamp = (checked_at or datetime.now(timezone.utc)).isoformat().replace("+00:00", "Z")
    protected = [*protected_paths, *(target.frozen for target in targets)]
    before = fixtures_digest(protected)
    results = [evaluate_target(client, target, stamp) for target in targets]
    after = fixtures_digest(protected)
    families = {target.family for target, result in zip(targets, results) if result["status"] == STATUS_DRIFT}
    scope = sorted({path for family in families for path in REVIEW_SCOPE[family]})
    statuses = {result["status"] for result in results}
    overall = (
        STATUS_DRIFT if STATUS_DRIFT in statuses else STATUS_UNAVAILABLE if STATUS_UNAVAILABLE in statuses else "ok"
    )
    return {
        "report_version": REPORT_VERSION,
        "checked_at": stamp,
        "status": overall,
        "counts": {
            name: sum(1 for item in results if item["status"] == name)
            for name in (STATUS_UNCHANGED, STATUS_COSMETIC, STATUS_DRIFT, STATUS_UNAVAILABLE)
        },
        "recommended_review_scope": scope,
        "promotion": "Brak automatycznego promowania: nowy kontrakt wymaga ręcznego przeglądu i odświeżenia fixtures.",
        "integrity": {"approved_fixtures_unchanged": before == after},
        "targets": results,
    }


def exit_code(report: Mapping[str, Any]) -> int:
    return {"drift": EXIT_DRIFT, "unavailable": EXIT_UNAVAILABLE}.get(str(report["status"]), EXIT_OK)


# --- Raport -------------------------------------------------------------------------------------------------


def render_markdown(report: Mapping[str, Any]) -> str:
    counts = report["counts"]
    lines = [
        "# Dryf kontraktów źródeł",
        "",
        f"Data sprawdzenia: {report['checked_at']}",
        f"Wynik: **{report['status']}** — bez zmian: {counts['unchanged']}, kosmetyczne: {counts['cosmetic']}, "
        f"dryf: {counts['drift']}, niedostępne: {counts['unavailable']}.",
        "",
    ]
    drifted = [item for item in report["targets"] if item["status"] == STATUS_DRIFT]
    if drifted:
        lines += ["## Dryf (wymaga przeglądu)", ""]
        for item in drifted:
            lines += [
                f"### {item['target']}",
                "",
                f"- URL: {item['url']}",
                f"- Stary SHA-256: `{item['old_sha256']}`",
                f"- Nowy SHA-256: `{item['new_sha256']}`",
                "",
            ]
            rendered = [
                Finding(f["change"], f["path"], f["old"], f["new"], f["severity"]).render() for f in item["findings"]
            ]
            lines += [f"- {text}" for text in rendered[:_MAX_FINDINGS_RENDERED]]
            if len(rendered) > _MAX_FINDINGS_RENDERED:
                lines.append(
                    f"- … oraz {len(rendered) - _MAX_FINDINGS_RENDERED} kolejnych (pełna lista w raporcie JSON)"
                )
            lines.append("")
        lines += (
            ["## Zalecany zakres przeglądu", ""] + [f"- {path}" for path in report["recommended_review_scope"]] + [""]
        )
    unavailable = [item for item in report["targets"] if item["status"] == STATUS_UNAVAILABLE]
    if unavailable:
        lines += ["## Niedostępne (to nie jest „bez zmian”)", ""]
        for item in unavailable:
            evidence = item["evidence"]
            lines.append(f"- {item['target']}: {evidence['reason']} — {evidence['detail']} ({evidence['checked_at']})")
        lines.append("")
    cosmetic = [item["target"] for item in report["targets"] if item["status"] == STATUS_COSMETIC]
    if cosmetic:
        lines += ["## Kosmetyczne (inny skrót, ta sama semantyka)", ""] + [f"- {name}" for name in cosmetic] + [""]
    lines += [
        "## Gwarancje przebiegu",
        "",
        f"- Zatwierdzone fixtures niezmienione: {report['integrity']['approved_fixtures_unchanged']}",
        f"- {report['promotion']}",
        "",
    ]
    return "\n".join(lines)


def _guard_output_dir(output_dir: Path) -> None:
    resolved = output_dir.resolve()
    for forbidden in (FIXTURES_DIR, BACKEND_DIR.parent / "docs" / "data_sources"):
        forbidden = forbidden.resolve()
        if resolved == forbidden or forbidden in resolved.parents:
            raise ValueError(
                f"Katalog wyników nie może leżeć w {forbidden}: raport nie nadpisuje zatwierdzonych kontraktów."
            )


def main(
    argv: Sequence[str] | None = None,
    *,
    client_factory: Callable[[Iterable[str]], OgcClient] = make_client,
    targets: Sequence[Target] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="katalog na contract-drift.json i contract-drift.md"
    )
    parser.add_argument("--only", action="append", default=[], help="prefiks identyfikatora celu (można powtarzać)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        _guard_output_dir(args.output_dir)
    except ValueError as exc:
        LOGGER.error("%s", exc)
        return EXIT_USAGE

    selected = [
        target
        for target in (targets if targets is not None else default_targets())
        if not args.only or any(target.target_id.startswith(prefix) for prefix in args.only)
    ]
    if not selected:
        LOGGER.error("Brak celów do sprawdzenia (zły --only albo brak zamrożonych kopii).")
        return EXIT_USAGE
    with client_factory({target.host for target in selected}) as client:
        report = run_check(client, selected)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "contract-drift.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    markdown = render_markdown(report)
    (args.output_dir / "contract-drift.md").write_text(markdown + "\n", encoding="utf-8")
    print(markdown)
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
