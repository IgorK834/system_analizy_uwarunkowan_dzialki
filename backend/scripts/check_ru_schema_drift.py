#!/usr/bin/env python3
"""Strażnik schematu RU/APP (MP-15): wykrywa, że Rejestr Urbanistyczny zaczął oferować wydzielenia MPZP.

Dziś usługa WFS ``app-mpzp`` ma trzy typy (``AktPlanowaniaPrzestrzennego``, ``DokumentFormalny``,
``RysunekAktuPlanowaniaPrzestrzennego``), a w schemacie APP 3.0 typami pochodnymi
``WydzieleniePlanistyczne``/``Regulacja`` są wyłącznie obiekty planu ogólnego. Skrypt pobiera GetCapabilities
(oraz opcjonalnie ``app-pog``) i schemat wskazany przez DescribeFeatureType, porównuje je z zamrożonymi
kopiami w ``tests/fixtures`` i raportuje różnice.

Uruchomienie (z katalogu ``backend``; tylko odczyt, 3–4 żądania GET, TLS zawsze zweryfikowany)::

    python -m scripts.check_ru_schema_drift [--pog] [--json WYNIK.json] [--baseline-dir KATALOG]

Kody wyjścia:

* ``0`` — bez zmian względem zamrożonych kopii,
* ``1`` — zmiana neutralna dla MPZP (np. nowy typ lub pole poza wydzieleniami MPZP),
* ``2`` — zmiana istotna dla MPZP (nowy typ wydzielenia/regulacji, zmiana ich pól, zmiana przestrzeni nazw,
  zniknięcie typu, na którym polega potok),
* ``3`` — błąd pobrania lub odczytu odpowiedzi; awaria NIGDY nie oznacza „bez zmian”.

Moduł nie importuje ``app.core.settings`` (nie czyta ``.env``); klient sieciowy to ``OgcClient`` (allowlista
hostów, brak przekierowań, limity bajtów i czasu, sprawdzenie DNS/IP, bez DTD i encji).
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.shared.safe_xml import iterparse_safe  # noqa: E402  (jedyna droga parsowania XML z sieci, #382)

from app.core.ru_contracts import RuContractError, exception_report_message, parse_xml_root  # noqa: E402
from app.modules.imports.infrastructure.ogc_client import OgcClient, OgcError  # noqa: E402

LOGGER = logging.getLogger("ru_schema_drift")

EXIT_UNCHANGED = 0
EXIT_NEUTRAL = 1
EXIT_MPZP = 2
EXIT_FETCH_ERROR = 3

SEVERITY_MPZP = "mpzp"
SEVERITY_NEUTRAL = "neutral"

MPZP_WFS_URL = "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-mpzp/wfs"
POG_WFS_URL = "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-pog/wfs"
ALLOWED_HOSTS = frozenset({"rejestr-urbanistyczny.gov.pl", "www.gov.pl"})
XSD_NS = "http://www.w3.org/2001/XMLSchema"

# Typy bazowe wydzieleń i regulacji APP; typy z nich wywiedzione niosą parametry stref.
DERIVATION_ROOTS = ("WydzieleniePlanistyczneType", "RegulacjaType")
_NUMERIC_BUILTIN = frozenset(
    {
        "integer", "int", "long", "short", "byte", "decimal", "double", "float",
        "nonNegativeInteger", "positiveInteger", "nonPositiveInteger", "negativeInteger",
        "unsignedInt", "unsignedLong", "unsignedShort", "unsignedByte",
    }
)
_NUMERIC_SUFFIXES = ("LengthType", "AreaType", "MeasureType", "AngleType", "VolumeType", "ScaleType", "SpeedType")
MAX_INCLUDES = 5
SCHEMA_BYTE_LIMIT = 4 * 1024 * 1024

DEFAULT_BASELINE_DIR = BACKEND_DIR / "tests" / "fixtures"
BASELINE_FILES = {
    "mpzp_capabilities": "source_contracts/mpzp/ru_mpzp_getcapabilities.xml",
    "mpzp_describe": "source_contracts/mpzp/ru_mpzp_describe.xml",
    "pog_capabilities": "ru/wfs_pog_capabilities_2_0_0.xml",
    "schema": "ru/planowaniePrzestrzenne_3_0.xsd",
}


class DriftError(RuntimeError):
    """Pobranie albo odczyt odpowiedzi się nie udały (kod wyjścia 3)."""


@dataclass(frozen=True)
class ElementDef:
    name: str
    type: str
    numeric: bool


@dataclass(frozen=True)
class TypeDef:
    name: str
    base: str | None
    abstract: bool
    elements: tuple[ElementDef, ...]


@dataclass(frozen=True)
class SchemaSnapshot:
    target_namespace: str | None
    types: Mapping[str, TypeDef]


@dataclass(frozen=True)
class CapabilitiesSnapshot:
    version: str | None
    update_sequence: str | None
    # nazwa lokalna typu -> przestrzeń nazw (rozwinięty prefiks z Name)
    feature_types: Mapping[str, str]
    # surowe wartości Name (prefiks:nazwa) do żądania DescribeFeatureType
    raw_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class DescribeWrapper:
    target_namespace: str | None
    includes: tuple[str, ...]


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    scope: str
    subject: str
    message: str
    detail: Mapping[str, Any] = field(default_factory=dict)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _type_local(value: str | None) -> str:
    return (value or "").rsplit(":", 1)[-1]


def _is_numeric(type_name: str) -> bool:
    local = _type_local(type_name)
    return local in _NUMERIC_BUILTIN or local.endswith(_NUMERIC_SUFFIXES)


# --- Parsowanie (czyste, na bajtach) ------------------------------------------------------------------------


def parse_capabilities(content: bytes) -> CapabilitiesSnapshot:
    """Typy cech WFS z rozwiniętą przestrzenią nazw prefiksu użytego w ``Name``."""

    try:
        root = parse_xml_root(content)
    except RuContractError as exc:
        raise DriftError(f"GetCapabilities: {exc}") from exc
    if _local(root.tag) == "ExceptionReport":
        raise DriftError(f"GetCapabilities zwróciło ExceptionReport: {exception_report_message(root)}")
    if _local(root.tag) != "WFS_Capabilities":
        raise DriftError(f"GetCapabilities: element główny {_local(root.tag)!r} zamiast WFS_Capabilities.")

    types: dict[str, str] = {}
    raw: list[str] = []
    scopes: list[dict[str, str]] = [{}]
    pending: dict[str, str] = {}
    names: list[str] = []
    try:
        for event, item in iterparse_safe(io.BytesIO(content), events=("start-ns", "start", "end")):
            if event == "start-ns":
                prefix, uri = item  # type: ignore[misc]
                pending[prefix] = uri
            elif event == "start":
                scopes.append({**scopes[-1], **pending})
                pending = {}
                names.append(_local(item.tag))  # type: ignore[union-attr]
            else:
                element: ElementTree.Element = item  # type: ignore[assignment]
                if _local(element.tag) == "Name" and len(names) >= 2 and names[-2] == "FeatureType":
                    value = (element.text or "").strip()
                    if value:
                        prefix, _, local = value.rpartition(":")
                        namespace = scopes[-1].get(prefix, "")
                        if local in types and types[local] != namespace:
                            raise DriftError(f"GetCapabilities: typ {local!r} zadeklarowano w dwóch przestrzeniach nazw.")
                        types[local] = namespace
                        raw.append(value)
                scopes.pop()
                names.pop()
    except ElementTree.ParseError as exc:
        raise DriftError(f"GetCapabilities: niepoprawny XML: {exc}") from exc
    return CapabilitiesSnapshot(
        version=root.get("version"),
        update_sequence=root.get("updateSequence"),
        feature_types=dict(sorted(types.items())),
        raw_names=tuple(raw),
    )


def _collect_elements(node: ElementTree.Element) -> list[ElementDef]:
    found: list[ElementDef] = []
    for child in node:
        local = _local(child.tag)
        if local == "element":
            name = child.get("name")
            if name:
                type_name = _type_local(child.get("type"))
                found.append(ElementDef(name, type_name, _is_numeric(type_name)))
        elif local in {"complexContent", "extension", "restriction", "sequence", "choice", "all"}:
            found.extend(_collect_elements(child))
    return found


def parse_schema(content: bytes) -> SchemaSnapshot:
    """Typy złożone schematu APP: baza, abstrakcyjność i własne elementy (z flagą liczbową)."""

    try:
        root = parse_xml_root(content)
    except RuContractError as exc:
        raise DriftError(f"Schemat APP: {exc}") from exc
    if root.tag != f"{{{XSD_NS}}}schema":
        raise DriftError(f"Schemat APP: element główny {_local(root.tag)!r} zamiast schema.")
    types: dict[str, TypeDef] = {}
    for node in root:
        if node.tag != f"{{{XSD_NS}}}complexType" or not node.get("name"):
            continue
        name = node.get("name", "")
        base = next(
            (_type_local(ext.get("base")) for ext in node.iter(f"{{{XSD_NS}}}extension") if ext.get("base")),
            None,
        )
        elements = tuple(sorted(_collect_elements(node), key=lambda e: e.name))
        types[name] = TypeDef(name, base, node.get("abstract") == "true", elements)
    return SchemaSnapshot(root.get("targetNamespace"), dict(sorted(types.items())))


def parse_describe_wrapper(content: bytes) -> DescribeWrapper:
    """Obwoluta DescribeFeatureType: przestrzeń nazw i lokalizacje dołączonych schematów."""

    try:
        root = parse_xml_root(content)
    except RuContractError as exc:
        raise DriftError(f"DescribeFeatureType: {exc}") from exc
    if _local(root.tag) == "ExceptionReport":
        raise DriftError(f"DescribeFeatureType zwróciło ExceptionReport: {exception_report_message(root)}")
    if root.tag != f"{{{XSD_NS}}}schema":
        raise DriftError(f"DescribeFeatureType: element główny {_local(root.tag)!r} zamiast schema.")
    includes = tuple(
        sorted(
            node.get("schemaLocation", "")
            for node in root
            if node.tag in (f"{{{XSD_NS}}}include", f"{{{XSD_NS}}}import") and node.get("schemaLocation")
        )
    )
    return DescribeWrapper(root.get("targetNamespace"), includes)


# --- Porównanie (czyste) ------------------------------------------------------------------------------------


def derived_types(schema: SchemaSnapshot, roots: Iterable[str] = DERIVATION_ROOTS) -> frozenset[str]:
    """Typy, których łańcuch ``extension base`` prowadzi do jednego z ``roots`` (bez samych korzeni)."""

    root_set = set(roots)
    result: set[str] = set()
    for name, definition in schema.types.items():
        seen: set[str] = set()
        base = definition.base
        while base and base not in seen:
            if base in root_set:
                result.add(name)
                break
            seen.add(base)
            parent = schema.types.get(base)
            base = parent.base if parent else None
    return frozenset(result)


def feature_name(type_name: str) -> str:
    """``StrefaPlanistycznaType`` -> ``StrefaPlanistyczna`` (nazwa cechy w GetCapabilities)."""

    return type_name[:-4] if type_name.endswith("Type") else type_name


def compare_capabilities(
    baseline: CapabilitiesSnapshot,
    current: CapabilitiesSnapshot,
    *,
    scope: str,
    derived_feature_names: frozenset[str],
    mpzp_service: bool,
) -> list[Finding]:
    """Lista typów i przestrzeń nazw usługi. Dla usługi MPZP: nowy typ wydzielenia/regulacji i zniknięcie typu są istotne."""

    findings: list[Finding] = []
    before, after = baseline.feature_types, current.feature_types
    for name in sorted(set(after) - set(before)):
        derived = name in derived_feature_names
        findings.append(
            Finding(
                "caps.type_added",
                SEVERITY_MPZP if mpzp_service and derived else SEVERITY_NEUTRAL,
                scope,
                name,
                f"Usługa {scope} oferuje nowy typ {name}"
                + (" (typ pochodny wydzielenia/regulacji APP)." if derived else "."),
                {"namespace": after[name], "derived_from_planning_unit": derived},
            )
        )
    for name in sorted(set(before) - set(after)):
        findings.append(
            Finding(
                "caps.type_removed",
                SEVERITY_MPZP if mpzp_service else SEVERITY_NEUTRAL,
                scope,
                name,
                f"Usługa {scope} nie oferuje już typu {name}.",
                {"namespace": before[name]},
            )
        )
    for name in sorted(set(before) & set(after)):
        if before[name] != after[name]:
            findings.append(
                Finding(
                    "caps.namespace_changed",
                    SEVERITY_MPZP if mpzp_service else SEVERITY_NEUTRAL,
                    scope,
                    name,
                    f"Typ {name} usługi {scope} zmienił przestrzeń nazw.",
                    {"before": before[name], "after": after[name]},
                )
            )
    return findings


def _element_map(definition: TypeDef) -> dict[str, ElementDef]:
    return {element.name: element for element in definition.elements}


def compare_schemas(
    baseline: SchemaSnapshot,
    current: SchemaSnapshot,
    *,
    offered_by_mpzp: frozenset[str] = frozenset(),
) -> list[Finding]:
    """Przestrzeń nazw, typy i elementy schematu APP.

    Istotne dla MPZP: zmiana przestrzeni nazw, nowy typ pochodny ``WydzieleniePlanistyczne``/``Regulacja``,
    zmiana elementów samych typów bazowych oraz typów pochodnych oferowanych już przez ``app-mpzp``.
    Nowy element (w tym liczbowy) w typie pochodnym, którego ``app-mpzp`` nie oferuje (dziś: wydzielenia POG), jest neutralny.
    """

    scope = "schema"
    findings: list[Finding] = []
    if baseline.target_namespace != current.target_namespace:
        findings.append(
            Finding(
                "schema.namespace_changed",
                SEVERITY_MPZP,
                scope,
                "targetNamespace",
                "Schemat APP zmienił przestrzeń nazw.",
                {"before": baseline.target_namespace, "after": current.target_namespace},
            )
        )
    derived_before = derived_types(baseline)
    derived_after = derived_types(current)

    def relevant(type_name: str) -> bool:
        return type_name in DERIVATION_ROOTS or (
            type_name in derived_after and feature_name(type_name) in offered_by_mpzp
        )

    for name in sorted(set(current.types) - set(baseline.types)):
        derived = name in derived_after
        findings.append(
            Finding(
                "schema.derived_type_added" if derived else "schema.type_added",
                SEVERITY_MPZP if derived else SEVERITY_NEUTRAL,
                scope,
                name,
                f"Nowy typ schematu {name}"
                + (
                    f" (pochodny wydzielenia/regulacji APP; oferowany przez app-mpzp: "
                    f"{'tak' if feature_name(name) in offered_by_mpzp else 'nie'})."
                    if derived
                    else "."
                ),
                {
                    "base": current.types[name].base,
                    "elements": [e.name for e in current.types[name].elements],
                    "numeric_elements": [e.name for e in current.types[name].elements if e.numeric],
                },
            )
        )
    for name in sorted(set(baseline.types) - set(current.types)):
        findings.append(
            Finding(
                "schema.type_removed",
                SEVERITY_MPZP if name in derived_before and feature_name(name) in offered_by_mpzp else SEVERITY_NEUTRAL,
                scope,
                name,
                f"Typ schematu {name} został usunięty.",
            )
        )
    for name in sorted(set(baseline.types) & set(current.types)):
        old, new = baseline.types[name], current.types[name]
        if old.base != new.base:
            becomes_derived = name in derived_after and name not in derived_before
            findings.append(
                Finding(
                    "schema.base_changed",
                    SEVERITY_MPZP if becomes_derived or relevant(name) else SEVERITY_NEUTRAL,
                    scope,
                    name,
                    f"Typ {name} zmienił typ bazowy.",
                    {"before": old.base, "after": new.base},
                )
            )
        old_elements, new_elements = _element_map(old), _element_map(new)
        severity = SEVERITY_MPZP if relevant(name) else SEVERITY_NEUTRAL
        for element_name in sorted(set(new_elements) - set(old_elements)):
            element = new_elements[element_name]
            findings.append(
                Finding(
                    "schema.numeric_element_added" if element.numeric else "schema.element_added",
                    severity,
                    scope,
                    f"{name}.{element_name}",
                    f"Nowy element {'liczbowy ' if element.numeric else ''}{element_name} ({element.type}) w typie {name}.",
                    {"type": element.type, "numeric": element.numeric},
                )
            )
        for element_name in sorted(set(old_elements) - set(new_elements)):
            findings.append(
                Finding(
                    "schema.element_removed",
                    severity,
                    scope,
                    f"{name}.{element_name}",
                    f"Usunięto element {element_name} z typu {name}.",
                    {"type": old_elements[element_name].type},
                )
            )
        for element_name in sorted(set(old_elements) & set(new_elements)):
            if old_elements[element_name].type != new_elements[element_name].type:
                findings.append(
                    Finding(
                        "schema.element_type_changed",
                        severity,
                        scope,
                        f"{name}.{element_name}",
                        f"Element {element_name} typu {name} zmienił typ.",
                        {"before": old_elements[element_name].type, "after": new_elements[element_name].type},
                    )
                )
    return findings


def compare_describe_wrapper(baseline: DescribeWrapper, current: DescribeWrapper) -> list[Finding]:
    findings: list[Finding] = []
    if baseline.target_namespace != current.target_namespace:
        findings.append(
            Finding(
                "describe.namespace_changed",
                SEVERITY_MPZP,
                "describe",
                "targetNamespace",
                "Obwoluta DescribeFeatureType zmieniła przestrzeń nazw.",
                {"before": baseline.target_namespace, "after": current.target_namespace},
            )
        )
    if baseline.includes != current.includes:
        findings.append(
            Finding(
                "describe.include_changed",
                SEVERITY_NEUTRAL,
                "describe",
                "schemaLocation",
                "DescribeFeatureType wskazuje inny zestaw plików schematu.",
                {"before": list(baseline.includes), "after": list(current.includes)},
            )
        )
    return findings


def exit_code_for(findings: Iterable[Finding], errors: Iterable[str]) -> int:
    """Błąd pobrania ma pierwszeństwo: bez pełnych danych nie wolno orzec „bez zmian”."""

    if any(True for _ in errors):
        return EXIT_FETCH_ERROR
    findings = list(findings)
    if any(item.severity == SEVERITY_MPZP for item in findings):
        return EXIT_MPZP
    return EXIT_NEUTRAL if findings else EXIT_UNCHANGED


_STATUS = {
    EXIT_UNCHANGED: "unchanged",
    EXIT_NEUTRAL: "neutral_change",
    EXIT_MPZP: "mpzp_relevant_change",
    EXIT_FETCH_ERROR: "fetch_error",
}


def build_report(
    findings: list[Finding],
    errors: list[str],
    *,
    services: Mapping[str, Any],
    checked_at: datetime | None = None,
) -> dict[str, Any]:
    code = exit_code_for(findings, errors)
    return {
        "checked_at": (checked_at or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
        "exit_code": code,
        "status": _STATUS[code],
        "errors": list(errors),
        "findings": [asdict(item) for item in findings],
        "services": dict(services),
    }


def render_text(report: Mapping[str, Any]) -> str:
    lines = [
        f"Strażnik schematu RU/APP — {report['checked_at']}",
        f"Wynik: {report['status']} (kod wyjścia {report['exit_code']})",
    ]
    for name, info in report["services"].items():
        if name == "schema":
            derived = ", ".join(info.get("derived_types", [])) or "—"
            lines.append(f"- schema: przestrzeń nazw {info.get('target_namespace')}; typy pochodne wydzieleń/regulacji [{derived}]")
            continue
        types = ", ".join(info.get("feature_types", [])) or "—"
        lines.append(f"- {name}: typy [{types}]; przestrzeń nazw {info.get('namespaces') or '—'}")
    for error in report["errors"]:
        lines.append(f"BŁĄD: {error}")
    if not report["findings"] and not report["errors"]:
        lines.append("Brak różnic względem zamrożonych kopii.")
    for item in report["findings"]:
        marker = "ISTOTNE DLA MPZP" if item["severity"] == SEVERITY_MPZP else "neutralne"
        lines.append(f"[{marker}] {item['code']} {item['subject']}: {item['message']}")
    return "\n".join(lines)


# --- Pobieranie ---------------------------------------------------------------------------------------------


def _wfs_params(request: str, **extra: str) -> dict[str, str]:
    return {"service": "WFS", "version": "2.0.0", "request": request, **extra}


def _fetch(client: OgcClient, url: str, params: Mapping[str, str], operation: str) -> bytes:
    try:
        result = client.fetch_resource(url, params=params, operation=operation, byte_limit=SCHEMA_BYTE_LIMIT)
    except OgcError as exc:
        raise DriftError(f"{operation}: {exc}") from exc
    return result.content


def fetch_service(
    client: OgcClient, wfs_url: str, label: str, *, schema_cache: dict[str, SchemaSnapshot]
) -> tuple[CapabilitiesSnapshot, DescribeWrapper, SchemaSnapshot]:
    """GetCapabilities -> DescribeFeatureType -> pliki schematu z ``schemaLocation`` (host z allowlisty)."""

    caps = parse_capabilities(_fetch(client, wfs_url, _wfs_params("GetCapabilities"), f"{label}:GetCapabilities"))
    if not caps.raw_names:
        raise DriftError(f"{label}: GetCapabilities nie zawiera żadnego typu cechy.")
    wrapper = parse_describe_wrapper(
        _fetch(
            client,
            wfs_url,
            _wfs_params("DescribeFeatureType", typeNames=",".join(caps.raw_names)),
            f"{label}:DescribeFeatureType",
        )
    )
    if not wrapper.includes or len(wrapper.includes) > MAX_INCLUDES:
        raise DriftError(f"{label}: DescribeFeatureType wskazuje {len(wrapper.includes)} plików schematu.")
    types: dict[str, TypeDef] = {}
    namespace: str | None = None
    for location in wrapper.includes:
        absolute = urljoin(wfs_url, location)
        if urlsplit(absolute).scheme != "https":
            raise DriftError(f"{label}: schemaLocation {absolute!r} nie jest adresem HTTPS.")
        if absolute not in schema_cache:
            schema_cache[absolute] = parse_schema(_fetch(client, absolute, {}, f"{label}:schema"))
        snapshot = schema_cache[absolute]
        types.update(snapshot.types)
        namespace = namespace or snapshot.target_namespace
    return caps, wrapper, SchemaSnapshot(namespace, dict(sorted(types.items())))


def load_baselines(baseline_dir: Path) -> dict[str, Any]:
    def read(key: str) -> bytes:
        path = baseline_dir / BASELINE_FILES[key]
        try:
            return path.read_bytes()
        except OSError as exc:
            raise DriftError(f"Brak zamrożonej kopii {path}: {exc}") from exc

    return {
        "mpzp_capabilities": parse_capabilities(read("mpzp_capabilities")),
        "mpzp_describe": parse_describe_wrapper(read("mpzp_describe")),
        "pog_capabilities": parse_capabilities(read("pog_capabilities")),
        "schema": parse_schema(read("schema")),
    }


def run_check(
    client: OgcClient,
    baseline: Mapping[str, Any],
    *,
    include_pog: bool = False,
    mpzp_url: str = MPZP_WFS_URL,
    pog_url: str = POG_WFS_URL,
    checked_at: datetime | None = None,
) -> dict[str, Any]:
    """Pobiera usługi i składa raport; błędy pobrania trafiają do ``errors`` (kod 3), nie do wyjątku."""

    findings: list[Finding] = []
    errors: list[str] = []
    services: dict[str, Any] = {}
    schema_cache: dict[str, SchemaSnapshot] = {}
    current_schema: SchemaSnapshot | None = None
    mpzp_caps: CapabilitiesSnapshot | None = None

    targets = [("app-mpzp", mpzp_url, True)]
    if include_pog:
        targets.append(("app-pog", pog_url, False))
    fetched: list[tuple[str, CapabilitiesSnapshot, bool]] = []
    for label, url, is_mpzp in targets:
        try:
            caps, wrapper, schema = fetch_service(client, url, label, schema_cache=schema_cache)
        except DriftError as exc:
            errors.append(str(exc))
            continue
        fetched.append((label, caps, is_mpzp))
        services[label] = {
            "feature_types": sorted(caps.feature_types),
            "namespaces": sorted(set(caps.feature_types.values())),
            "update_sequence": caps.update_sequence,
            "wfs_version": caps.version,
        }
        if is_mpzp:
            mpzp_caps = caps
            findings.extend(compare_describe_wrapper(baseline["mpzp_describe"], wrapper))
        current_schema = current_schema or schema

    schema_for_derivation = current_schema or baseline["schema"]
    derived_names = frozenset(feature_name(name) for name in derived_types(schema_for_derivation))
    for label, caps, is_mpzp in fetched:
        base_caps = baseline["mpzp_capabilities"] if is_mpzp else baseline["pog_capabilities"]
        findings.extend(
            compare_capabilities(base_caps, caps, scope=label, derived_feature_names=derived_names, mpzp_service=is_mpzp)
        )
    if current_schema is not None:
        offered = frozenset(mpzp_caps.feature_types) if mpzp_caps else frozenset()
        findings.extend(compare_schemas(baseline["schema"], current_schema, offered_by_mpzp=offered))
        services["schema"] = {
            "target_namespace": current_schema.target_namespace,
            "derived_types": sorted(derived_types(current_schema)),
            "type_count": len(current_schema.types),
        }
    return build_report(findings, errors, services=services, checked_at=checked_at)


def make_client(**kwargs: Any) -> OgcClient:
    return OgcClient.for_urls(
        source_id="ru_schema_drift",
        urls=[f"https://{host}/" for host in sorted(ALLOWED_HOSTS)],
        config_overrides={
            "max_response_bytes": SCHEMA_BYTE_LIMIT,
            "total_timeout_seconds": 60.0,
            "retries": 1,
            "backoff_seconds": 1.0,
        },
        **kwargs,
    )


def log_report(report: Mapping[str, Any], log: logging.Logger = LOGGER) -> None:
    """Wpis do logu operacyjnego: różnice są w treści komunikatu, więc alert nie wymaga czytania pliku JSON."""

    code = report["exit_code"]
    if code == EXIT_UNCHANGED:
        log.info("ru_schema_drift: bez zmian (%s).", report["checked_at"])
        return
    summary = "; ".join(f"{f['code']} {f['subject']}" for f in report["findings"]) or "brak różnic"
    if code == EXIT_FETCH_ERROR:
        log.error("ru_schema_drift: błąd pobrania: %s (różnice: %s)", " | ".join(report["errors"]), summary)
    elif code == EXIT_MPZP:
        log.warning("ru_schema_drift: ZMIANA ISTOTNA DLA MPZP: %s", summary)
    else:
        log.warning("ru_schema_drift: zmiana neutralna: %s", summary)


def main(argv: list[str] | None = None, *, client_factory: Callable[[], OgcClient] = make_client) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pog", action="store_true", help="sprawdź także usługę app-pog")
    parser.add_argument("--json", type=Path, help="zapisz raport JSON do pliku")
    parser.add_argument("--baseline-dir", type=Path, default=DEFAULT_BASELINE_DIR)
    parser.add_argument("--quiet", action="store_true", help="bez raportu tekstowego na stdout (zostaje log)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    try:
        baseline = load_baselines(args.baseline_dir)
    except DriftError as exc:
        report = build_report([], [str(exc)], services={})
    else:
        with client_factory() as client:
            report = run_check(client, baseline, include_pog=args.pog)
    log_report(report)
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not args.quiet:
        print(render_text(report))
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
