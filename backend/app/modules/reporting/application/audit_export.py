"""Składanie pakietu audytowego zapisanej analizy (BK-505, ADR-011).

Przypadek użycia przyjmuje gotowe, JSON-owe dane analizy (adapter w
``app.services.audit_package`` odczytuje je z zapisanego snapshotu — bez ponownego
odpytywania źródeł) i zwraca treść pakietu: ``analysis.json``, ``sources.json``,
``parcel.geojson``, dozwolone warstwy pochodne, ``README.md`` oraz
``manifest.json``.

Reguła redystrybucji jest w tym miejscu jedyną bramką dołączania treści:

- warstwa pochodna trafia do pakietu, gdy **każde** jej źródło ma w katalogu
  ``allowed`` albo ``derived_only``;
- surowe dane źródła (np. atrybuty rekordu) — tylko przy ``allowed``;
- ``forbidden`` i ``unconfirmed`` (także źródło spoza katalogu) oznaczają
  pominięcie: w pakiecie zostaje wyłącznie referencja, SHA-256 i powód.

Nic w tym module nie zależy od czasu eksportu ani od środowiska: te same dane
wejściowe dają te same bajty każdego pliku.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Final, Literal

from app.modules.reporting.application.exports import ExportFile
from app.modules.reporting.domain.audit_package import (
    AUDIT_EXPORTER_VERSION,
    AUDIT_PACKAGE_SCHEMA_VERSION,
    MANIFEST_NAME,
    README_NAME,
    REASON_RAW_NOT_ALLOWED,
    REASON_REDISTRIBUTION_FORBIDDEN,
    REASON_REDISTRIBUTION_UNCONFIRMED,
    AuditLimits,
    AuditPackage,
    OmittedArtifact,
    PackageFile,
    build_manifest,
    canonical_bytes,
    render_json,
    sha256_hex,
)
from app.shared.mpzp_status_text import (
    MPZP_STATUS_LABELS,
    MPZP_STATUS_MESSAGES,
    MPZP_STATUS_MISSING_MESSAGE,
    MPZP_STATUS_VALUES,
)
from app.shared.model_reading import (
    EXTRACTION_METHOD_LLM_VERIFIED,
    MODEL_READING_DISCLAIMER,
    MODEL_READING_MARK,
    REVIEW_STATUS_AI_CANDIDATE,
    is_model_reading,
)
from app.shared.data_quality import (
    FRESHNESS_DESCRIPTIONS_PL,
    FRESHNESS_LABELS_PL,
    QUALITY_STATUS_DESCRIPTIONS_PL,
    QUALITY_STATUS_LABELS_PL,
    REDISTRIBUTION_LABELS_PL,
    allows_derived,
    allows_raw,
    reason_label_pl,
)

ANALYSIS_SCHEMA_VERSION: Final[str] = "audit-analysis/1"
MODEL_PROVENANCE_SCHEMA: Final[str] = "audit-model-provenance/1"
# Kody ostrzeżeń ścieżki modelu (``services/mpzp_parser_hybrid``): provenance niepełnego wyniku też jest zapisane.
LLM_WARNING_CODES: Final[frozenset[str]] = frozenset({"MPZP_LLM_UNAVAILABLE", "MPZP_LLM_CANDIDATES_REJECTED"})
# Pola wartości z modelu, które są dosłownym fragmentem uchwały (cytat): podlegają regule redystrybucji źródła.
QUOTE_FIELDS: Final[tuple[str, ...]] = ("evidence_text", "raw_value")
SOURCES_SCHEMA_VERSION: Final[str] = "audit-sources/1"
PARCEL_FILE: Final[str] = "parcel.geojson"
ANALYSIS_FILE: Final[str] = "analysis.json"
EXPORTS_DIR: Final[str] = "exports"
EXPORTS_CHECKSUMS_FILE: Final[str] = f"{EXPORTS_DIR}/SHA256SUMS"
SOURCES_FILE: Final[str] = "sources.json"
GEOJSON_MEDIA: Final[str] = "application/geo+json"
UNRESOLVED_SOURCE: Final[str] = "(nieustalone)"

LayerKind = Literal["parcel", "derived"]


@dataclass(frozen=True)
class AuditLayer:
    """Warstwa GeoJSON (EPSG:4326) wraz ze źródłami, z których pochodzi."""

    name: str
    title: str
    description: str
    features: tuple[Mapping[str, Any], ...]
    source_ids: tuple[str | None, ...]
    kind: LayerKind = "derived"

    @property
    def path(self) -> str:
        return PARCEL_FILE if self.kind == "parcel" else f"layers/{self.name}.geojson"


@dataclass(frozen=True)
class AuditRawBlock:
    """Blok surowych danych źródła wewnątrz ``analysis`` (ścieżka klucz/indeks)."""

    path: tuple[str | int, ...]
    source_id: str | None
    label: str

    @property
    def pointer(self) -> str:
        """Wskaźnik JSON do bloku w ``analysis.json`` (wynik leży pod ``result``)."""
        return "/result/" + "/".join(str(part) for part in self.path)


@dataclass(frozen=True)
class AuditInput:
    """Dane analizy gotowe do pakowania (bez zależności od ORM i Pydantic)."""

    analysis_id: int
    analyzed_at: datetime
    parcel_identifier: str | None
    status: str
    analysis: Mapping[str, Any]
    raw_blocks: tuple[AuditRawBlock, ...]
    sources: tuple[Mapping[str, Any], ...]
    layers: tuple[AuditLayer, ...]
    redistribution: Mapping[str, str]
    quality: Mapping[str, Any] | None
    computation_parcel_2180: Mapping[str, Any] | None
    parcel_source_ids: tuple[str | None, ...] = ()
    # Identyfikatory źródeł stref w kolejności ``analysis["mpzp_zones"]`` (PV3-18); puste = nieustalone.
    zone_source_ids: tuple[str | None, ...] = ()
    extra_context: Mapping[str, Any] = field(default_factory=dict)
    # AU-210: pliki do pobrania (GPX, CSV, TXT, KML, GeoJSON) wygenerowane ze snapshotu; trafiają do ``exports/``.
    exports: tuple[ExportFile, ...] = ()


@dataclass(frozen=True)
class _Decision:
    include: bool
    reason: str | None
    policy: dict[str, str]
    source_ids: tuple[str, ...]


def _policy_of(source_id: str | None, redistribution: Mapping[str, str]) -> str:
    return redistribution.get(source_id, "unconfirmed") if source_id else "unconfirmed"


def _reason_for(policies: Sequence[str], *, raw: bool) -> str | None:
    """Powód pominięcia albo ``None``, gdy wszystkie źródła zezwalają."""
    permits = allows_raw if raw else allows_derived
    if all(permits(policy) for policy in policies):
        return None
    if "forbidden" in policies:
        return REASON_REDISTRIBUTION_FORBIDDEN
    if raw and "derived_only" in policies and "unconfirmed" not in policies:
        return REASON_RAW_NOT_ALLOWED
    return REASON_REDISTRIBUTION_UNCONFIRMED


def _decide(
    source_ids: Sequence[str | None], redistribution: Mapping[str, str], *, raw: bool
) -> _Decision:
    ids = sorted({sid or UNRESOLVED_SOURCE for sid in source_ids}) or [UNRESOLVED_SOURCE]
    policy = {
        sid: _policy_of(None if sid == UNRESOLVED_SOURCE else sid, redistribution) for sid in ids
    }
    reason = _reason_for(list(policy.values()), raw=raw)
    return _Decision(reason is None, reason, policy, tuple(ids))


def _iso(value: datetime) -> str:
    utc = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return utc.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


# --- Warstwy ------------------------------------------------------------------------


def _layer_document(layer: AuditLayer, source: AuditInput) -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "name": layer.name,
        "metadata": {
            "title": layer.title,
            "derivation": layer.description,
            "coordinate_reference_system": "EPSG:4326 (WGS 84, kolejność: długość, szerokość; RFC 7946)",
            "computation_crs": "EPSG:2180",
            "computation_note": (
                "Współrzędne służą prezentacji i wymianie danych. Pola, udziały i "
                "odległości zostały obliczone w EPSG:2180 (opis w analysis.json)."
            ),
            "analysis_id": source.analysis_id,
            "source_ids": sorted({sid for sid in layer.source_ids if sid}),
            "feature_count": len(layer.features),
        },
        "features": [dict(feature) for feature in layer.features],
    }


def _layer_files(
    source: AuditInput,
) -> tuple[list[PackageFile], list[OmittedArtifact], list[dict[str, Any]]]:
    files: list[PackageFile] = []
    omitted: list[OmittedArtifact] = []
    index: list[dict[str, Any]] = []
    for layer in sorted(source.layers, key=lambda item: item.path):
        if not layer.features:
            continue
        document = _layer_document(layer, source)
        decision = _decide(layer.source_ids, source.redistribution, raw=False)
        if decision.include:
            file = PackageFile(layer.path, render_json(document), GEOJSON_MEDIA)
            files.append(file)
            index.append(
                {"name": layer.name, "path": layer.path, "title": layer.title,
                 "features": len(layer.features), "included": True}
            )
            continue
        payload = canonical_bytes(document)
        assert decision.reason is not None
        omitted.append(
            OmittedArtifact(
                name=layer.path,
                kind="derived_layer",
                source_ids=decision.source_ids,
                reason=decision.reason,
                policy=decision.policy,
                sha256=sha256_hex(payload),
                bytes=len(payload),
            )
        )
        index.append(
            {"name": layer.name, "path": layer.path, "title": layer.title,
             "features": len(layer.features), "included": False, "reason": decision.reason}
        )
    return files, omitted, index


# --- analysis.json ------------------------------------------------------------------------


def _get_path(payload: Any, path: Sequence[str | int]) -> Any:
    current = payload
    for part in path:
        try:
            current = current[part]
        except (KeyError, IndexError, TypeError):
            return None
    return current


def _set_path(payload: Any, path: Sequence[str | int], value: Any) -> None:
    parent = _get_path(payload, path[:-1])
    if isinstance(parent, (dict, list)):
        parent[path[-1]] = value  # type: ignore[index]


def _zone_source(source: AuditInput, zone_index: int) -> str | None:
    return source.zone_source_ids[zone_index] if zone_index < len(source.zone_source_ids) else None


def _model_parameters(source: AuditInput) -> list[tuple[int, int, Mapping[str, Any]]]:
    """(indeks strefy, indeks parametru, parametr) dla wartości z modelu językowego w ``analysis``."""
    found: list[tuple[int, int, Mapping[str, Any]]] = []
    for zone_index, zone in enumerate(source.analysis.get("mpzp_zones") or []):
        for parameter_index, parameter in enumerate((zone or {}).get("parameters") or []):
            if is_model_reading(parameter):
                found.append((zone_index, parameter_index, parameter))
    return found


def _model_quote_blocks(source: AuditInput) -> list[AuditRawBlock]:
    """Cytaty wartości z modelu (``evidence_text``, ``raw_value``, cytaty warunków) jako bloki surowe źródła.

    Cytat jest dosłownym fragmentem uchwały, więc trafia do pakietu tylko przy ``allowed``; w pozostałych
    przypadkach (``derived_only``, ``forbidden``, ``unconfirmed``, źródło spoza katalogu) zostaje SHA-256
    i powód, a pole w ``analysis.json`` jest ``null``. Wartość liczbowa, strona, skrót dokumentu i
    provenance modelu (model, wersja instrukcji, skrót odpowiedzi) zostają zawsze.
    """
    blocks: list[AuditRawBlock] = []
    for zone_index, parameter_index, parameter in _model_parameters(source):
        base = ("mpzp_zones", zone_index, "parameters", parameter_index)
        zone = source.analysis["mpzp_zones"][zone_index]
        label = f"zweryfikowany cytat odczytu automatycznego (strefa {zone.get('zone_symbol')}, parametr {parameter.get('name')})"
        source_id = _zone_source(source, zone_index)
        for name in QUOTE_FIELDS:
            blocks.append(AuditRawBlock((*base, name), source_id, f"{label}: {name}"))
        for condition_index, _ in enumerate(parameter.get("conditions") or []):
            blocks.append(AuditRawBlock((*base, "conditions", condition_index, "quote"), source_id, f"{label}: cytat warunku"))
    return blocks


def _model_provenance_document(source: AuditInput, redactions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Blok ``model_provenance`` (PV3-18): provenance każdej wartości z modelu, cytat tylko jeśli źródło pozwala.

    Odpowiedź modelu nigdy nie jest dołączana — tylko jej skrót (``response_sha256``) i zweryfikowany
    cytat. Wartość ma status ``ai_candidate`` (kandydat do ręcznej weryfikacji), nigdy „verified”.
    """
    omitted = {item["pointer"]: item for item in redactions}
    entries: list[dict[str, Any]] = []
    for zone_index, parameter_index, parameter in _model_parameters(source):
        zone = source.analysis["mpzp_zones"][zone_index]
        pointer = f"/result/mpzp_zones/{zone_index}/parameters/{parameter_index}"
        quote_pointer = f"{pointer}/evidence_text"
        quote = parameter.get("evidence_text")
        omission = omitted.get(quote_pointer)
        source_id = _zone_source(source, zone_index)
        entries.append(
            {
                "pointer": pointer,
                "zone_symbol": zone.get("zone_symbol"),
                "zone_id": zone.get("zone_id"),
                "parameter": parameter.get("name"),
                "value": parameter.get("normalized_value"),
                "unit": parameter.get("unit"),
                "review_status": parameter.get("review_status") or REVIEW_STATUS_AI_CANDIDATE,
                "extraction_method": parameter.get("extraction_method") or EXTRACTION_METHOD_LLM_VERIFIED,
                "manual_review_required": True,
                "model_id": parameter.get("model_id"),
                "prompt_version": parameter.get("prompt_version"),
                "response_sha256": parameter.get("response_sha256"),
                "page_number": parameter.get("page_number"),
                "document_sha256": parameter.get("document_sha256"),
                "confidence": parameter.get("confidence"),
                "source_id": source_id,
                "redistribution": _policy_of(source_id, source.redistribution),
                "quote": None if omission is not None else quote,
                "quote_sha256": omission["sha256"] if omission is not None else (
                    sha256_hex(canonical_bytes(quote)) if quote is not None else None
                ),
                "quote_included": omission is None and quote is not None,
                "quote_omitted_reason": omission["reason"] if omission is not None else None,
            }
        )
    warnings = [
        {"code": item.get("code"), "message": item.get("message")}
        for item in (source.analysis.get("warnings") or [])
        if isinstance(item, Mapping) and item.get("code") in LLM_WARNING_CODES
    ]
    return {
        "schema": MODEL_PROVENANCE_SCHEMA,
        "present": bool(entries),
        "mark": MODEL_READING_MARK,
        "disclaimer": MODEL_READING_DISCLAIMER,
        "model_responses_included": False,
        "note": (
            "Pakiet zawiera wyłącznie provenance wartości z modelu językowego: model, wersję instrukcji, "
            "skrót SHA-256 odpowiedzi i zweryfikowany cytat z uchwały (cytat — tylko gdy katalog źródeł "
            "pozwala na redystrybucję surowych danych źródła). Treść odpowiedzi modelu nie jest dołączana."
        ),
        "entries": entries,
        "warnings": warnings,
    }


def _redact_raw_blocks(
    analysis: dict[str, Any], source: AuditInput
) -> tuple[list[OmittedArtifact], list[dict[str, Any]]]:
    omitted: list[OmittedArtifact] = []
    redactions: list[dict[str, Any]] = []
    for block in [*source.raw_blocks, *_model_quote_blocks(source)]:
        value = _get_path(analysis, block.path)
        if value in (None, {}, []):
            continue
        decision = _decide([block.source_id], source.redistribution, raw=True)
        if decision.include:
            continue
        payload = canonical_bytes(value)
        assert decision.reason is not None
        artifact = OmittedArtifact(
            name=f"{ANALYSIS_FILE}#{block.pointer}",
            kind="raw_attributes",
            source_ids=decision.source_ids,
            reason=decision.reason,
            policy=decision.policy,
            sha256=sha256_hex(payload),
            bytes=len(payload),
        )
        omitted.append(artifact)
        redactions.append(
            {"pointer": block.pointer, "label": block.label, "reason": artifact.reason,
             "source_ids": list(artifact.source_ids), "sha256": artifact.sha256,
             "bytes": artifact.bytes}
        )
        _set_path(analysis, block.path, None)
    return omitted, redactions


def _analysis_document(
    source: AuditInput,
    layer_index: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[OmittedArtifact]]:
    result = copy.deepcopy(dict(source.analysis))
    omitted, redactions = _redact_raw_blocks(result, source)

    computation: dict[str, Any] = {
        "crs": "EPSG:2180",
        "crs_name": "ETRF2000-PL / CS92 (PUWG 1992), jednostka: metr",
        "note": (
            "Pola, udziały i odległości w wyniku zostały obliczone na geometrii w EPSG:2180. "
            "GeoJSON w pakiecie (EPSG:4326) służy prezentacji i wymianie."
        ),
        "parcel_geometry_epsg2180": None,
    }
    if source.computation_parcel_2180 is not None:
        decision = _decide(source.parcel_source_ids, source.redistribution, raw=False)
        if decision.include:
            computation["parcel_geometry_epsg2180"] = dict(source.computation_parcel_2180)
        else:
            payload = canonical_bytes(source.computation_parcel_2180)
            assert decision.reason is not None
            artifact = OmittedArtifact(
                name=f"{ANALYSIS_FILE}#/computation/parcel_geometry_epsg2180",
                kind="derived_geometry",
                source_ids=decision.source_ids,
                reason=decision.reason,
                policy=decision.policy,
                sha256=sha256_hex(payload),
                bytes=len(payload),
            )
            omitted.append(artifact)
            redactions.append(
                {"pointer": "/computation/parcel_geometry_epsg2180",
                 "label": "geometria działki w EPSG:2180", "reason": artifact.reason,
                 "source_ids": list(artifact.source_ids), "sha256": artifact.sha256,
                 "bytes": artifact.bytes}
            )

    document = {
        "schema_version": ANALYSIS_SCHEMA_VERSION,
        "analysis": {
            "analysis_id": source.analysis_id,
            "analyzed_at": _iso(source.analyzed_at),
            "status": source.status,
            "parcel_identifier": source.parcel_identifier,
            **dict(source.extra_context),
        },
        "crs": {
            "computation": "EPSG:2180",
            "geojson_files": "EPSG:4326",
        },
        "computation": computation,
        "result": result,
        "section_quality": dict(source.quality) if source.quality is not None else None,
        "model_provenance": _model_provenance_document(source, redactions),
        "geometry_files": layer_index,
        "redactions": sorted(redactions, key=lambda item: item["pointer"]),
        "sources_file": SOURCES_FILE,
    }
    return document, omitted


# --- sources.json ------------------------------------------------------------------------


def _sources_document(source: AuditInput) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for item in source.sources:
        entry = dict(item)
        source_id = entry.get("source_id")
        policy = _policy_of(source_id, source.redistribution)
        entry["redistribution"] = policy
        entry["redistribution_label"] = REDISTRIBUTION_LABELS_PL[policy]
        entry["package_content"] = {
            "derived_layers": allows_derived(policy),
            "raw_data": allows_raw(policy),
        }
        entries.append(entry)
    entries.sort(
        key=lambda item: (
            str(item.get("source_id") or ""),
            str(item.get("source_name") or ""),
            str(item.get("fetched_at") or ""),
            str(item.get("source_url") or ""),
        )
    )
    return {
        "schema_version": SOURCES_SCHEMA_VERSION,
        "analysis_id": source.analysis_id,
        "note": (
            "Rejestr źródeł jest kompletny niezależnie od redystrybucji: dla źródeł, których "
            "treści nie dołączono, zachowano identyfikator, adres, czas pobrania i SHA-256."
        ),
        "sources": entries,
    }


# --- README --------------------------------------------------------------------------------


def _mpzp_status_readme(source: AuditInput) -> list[str]:
    """Sekcja README o stanie ustalenia MPZP i aktach (AU-101, AU-103): sześć rozłącznych stanów."""
    state = source.analysis.get("mpzp_status") if isinstance(source.analysis, Mapping) else None
    lines = [
        "",
        "## Stan ustalenia MPZP i akty",
        "",
        "`analysis.json` zawiera `result.mpzp_status` (jeden z sześciu rozłącznych stanów, kod powodu, stan kanałów "
        "KIMPZP i Rejestru Urbanistycznego, akty odrzucone z diagnostyką) oraz `result.mpzp_acts[]` (akty z "
        "numerem uchwały, statusem, dokumentem, udziałem działki i pierwszeństwem informacyjnym). Akt to granica "
        "i dokument planu, nie strefa. Granice aktów są w `layers/mpzp_acts.geojson` (Rejestr Urbanistyczny, "
        "`redistribution: allowed`); akt znany tylko z KIMPZP nie ma granicy, więc jego udział to `null`, nie zero.",
        "",
        "| Stan | Znaczenie |",
        "| --- | --- |",
    ]
    for key in MPZP_STATUS_VALUES:
        lines.append(f"| `{key}` — {MPZP_STATUS_LABELS[key]} | {MPZP_STATUS_MESSAGES[key]} |")
    lines.append("")
    if isinstance(state, Mapping):
        lines.append(
            f"Stan w tej analizie: `{state.get('status')}` — {state.get('label')} "
            f"(kod powodu: `{state.get('reason_code')}`; reguła pierwszeństwa: "
            f"`{state.get('precedence_rule_version')}`)."
        )
    else:
        lines.append(MPZP_STATUS_MISSING_MESSAGE)
    return lines


def _readme(
    source: AuditInput,
    files: Sequence[PackageFile],
    omitted: Sequence[OmittedArtifact],
    layer_index: Sequence[Mapping[str, Any]],
) -> str:
    lines: list[str] = [
        f"# Pakiet audytowy analizy #{source.analysis_id}",
        "",
        "Pakiet jest samowystarczalnym zapisem wyniku zapisanej analizy działki. Powstał "
        "wyłącznie z zapisanego snapshotu — bez ponownego odpytywania źródeł. Umożliwia "
        "niezależne sprawdzenie wyniku, geometrii i pochodzenia danych.",
        "",
        "## Identyfikacja",
        "",
        f"- Analiza: #{source.analysis_id}; działka: {source.parcel_identifier or 'nie ustalono'}.",
        f"- Data analizy (UTC): {_iso(source.analyzed_at)} — chwila wykonania analizy. "
        "Pakiet nie zawiera czasu eksportu, dzięki czemu ten sam snapshot daje identyczny pakiet.",
        f"- Status analizy: {source.status}.",
    ]
    completeness = source.analysis.get("completeness") if isinstance(source.analysis, dict) else None
    if isinstance(completeness, dict) and completeness.get("headline"):
        lines.append(
            f"- Kompletność analizy ({completeness.get('rule_version')}): {completeness['headline']} "
            "Status nagłówkowy `complete` oznacza, że wszystkie sekcje w zakresie analizy są sprawdzone — "
            "nie wiąże się z obowiązywaniem planów ani z brakiem ograniczeń (`analysis.json`: `completeness`)."
        )
    lines.append(f"- Format: {AUDIT_PACKAGE_SCHEMA_VERSION}; eksporter: {AUDIT_EXPORTER_VERSION}.")
    if source.quality is not None:
        lines.append(
            f"- Polityka jakości: {source.quality.get('policy_version')}; suma kontrolna macierzy "
            f"jakości (SHA-256): {source.quality.get('matrix_sha256')}."
        )
    lines += [
        "",
        "## Układy współrzędnych",
        "",
        "- **Obliczenia** (pola, udziały, odległości): EPSG:2180 (PUWG 1992, metry). "
        "Geometria działki w EPSG:2180 jest w `analysis.json`, w polu "
        "`computation.parcel_geometry_epsg2180`.",
        "- **GeoJSON** (`parcel.geojson`, `layers/*.geojson`): EPSG:4326 (WGS 84, kolejność: "
        "długość, szerokość; RFC 7946) — do prezentacji i wymiany. Nie licz pól ani odległości "
        "na tych współrzędnych.",
        "",
        "## Zawartość",
        "",
        "| Plik | Opis |",
        "| --- | --- |",
        f"| `{ANALYSIS_FILE}` | wynik analizy (sekcje, parametry, statusy, macierz jakości, "
        "ostrzeżenia); geometrie są w plikach GeoJSON |",
        f"| `{SOURCES_FILE}` | rejestr źródeł: identyfikator z katalogu, adres, czas pobrania, wydanie, "
        "SHA-256 artefaktu, licencja i zgoda na redystrybucję |",
        f"| `{PARCEL_FILE}` | obrys działki (EPSG:4326) |",
    ]
    for entry in layer_index:
        if entry["included"] and entry["path"] != PARCEL_FILE:
            lines.append(
                f"| `{entry['path']}` | {entry['title']} — {entry['features']} obiekt(ów), EPSG:4326 |"
            )
    lines += [
        f"| `{MANIFEST_NAME}` | lista plików z rozmiarem i SHA-256 (bez samego manifestu) oraz "
        "pominięte artefakty |",
        f"| `{README_NAME}` | ten opis |",
        "",
        "Brak pliku warstwy nie dowodzi braku ograniczeń: oznacza brak obiektów w wyniku albo "
        "pominięcie warstwy (patrz „Pominięte artefakty”). Brak danych to nie brak ograniczenia, "
        "a `null` to nie zero.",
        "",
        "## Znaczenie statusów sekcji",
        "",
        "Status opisuje wynik sprawdzenia według kontraktu źródła, a nie świeżość danych.",
        "",
        "| Status | Znaczenie |",
        "| --- | --- |",
    ]
    for key, label in QUALITY_STATUS_LABELS_PL.items():
        lines.append(f"| `{key}` — {label} | {QUALITY_STATUS_DESCRIPTIONS_PL[key]} |")
    lines += _mpzp_status_readme(source)
    lines += [
        "",
        "Świeżość jest oceniana osobno, według jawnej reguły wieku przypisanej do źródła i "
        "punktu odniesienia (chwila analizy). Źródło bez reguły ma świeżość `unknown` — system "
        "nie zgaduje terminu ważności.",
        "",
        "| Świeżość | Znaczenie |",
        "| --- | --- |",
    ]
    for key, label in FRESHNESS_LABELS_PL.items():
        lines.append(f"| `{key}` — {label} | {FRESHNESS_DESCRIPTIONS_PL[key]} |")
    lines += [
        "",
        "Flaga `manual_review_required` oznacza, że wynik sekcji wymaga ręcznej weryfikacji "
        "w materiale źródłowym; nie zmienia statusu sekcji.",
        "",
        "## Parametry MPZP: wartości warunkowe i sprzeczności",
        "",
        "Parametry strefy są w `analysis.json` pod `result.mpzp_zones[].parameters[]`; każda wartość to "
        "osobny wpis z dowodem (`evidence_text`, `page_number`, `raw_value`, SHA-256 dokumentu). "
        "Uchwała podaje często kilka wartości tego samego parametru, każdą dla innego przypadku, dlatego "
        "wpis niesie też:",
        "",
        "| Pole | Znaczenie |",
        "| --- | --- |",
        "| `conditions[]` | warunki wartości: `kind` (`building_type`, `roof_type`, `subzone`, `location`, "
        "`other`), `label` (nazwa znormalizowana) i `quote` (dosłowny cytat z uchwały; cytat z nagłówka "
        "nadrzędnej pozycji listy nie musi leżeć w `evidence_text`). Pusta lista = wartość bezwarunkowa |",
        "| `value_kind` | `unconditional` — bez warunku; `conditional` — wartość alternatywna z warunkami "
        "(np. inna wysokość dla dachu płaskiego), **nie sprzeczność**; `conflict` — ta sama przesłanka ma "
        "kilka różnych wartości, wymaga ręcznej weryfikacji (wpisy mają wspólne `conflict_group_id`) |",
        "",
        "Płaskie pole strefy (np. `max_building_height_m`) ma wartość tylko wtedy, gdy uchwała podaje "
        "dokładnie jedną wartość bezwarunkową; w przeciwnym razie jest `null` (brak jednej wartości dla "
        "całej strefy, nie zero), a wartości z warunkami należy czytać z `parameters[]`. Pakiet "
        "z eksportera starszego niż 1.1.0 nie ma tych pól: wartości z takich snapshotów traktuj jako "
        "bezwarunkowe.",
        "",
        "## Parametry MPZP: odczyt automatyczny (model językowy)",
        "",
        "Wartość oznaczona `review_status: ai_candidate` (`extraction_method: llm_verified`) pochodzi z "
        f"odczytu automatycznego modelem językowym: **{MODEL_READING_MARK}**. Model zaproponował wartość, "
        "a program potwierdził wyłącznie, że cytat i liczba występują w tekście uchwały na wskazanej "
        "stronie — wartość jest kandydatem do ręcznej weryfikacji, nigdy „verified”, i nie wypełnia "
        "płaskich pól strefy. " + MODEL_READING_DISCLAIMER,
        "",
        "Provenance wszystkich takich wartości jest zebrany w `analysis.json` pod `model_provenance`:",
        "",
        "| Pole | Znaczenie |",
        "| --- | --- |",
        "| `model_id`, `prompt_version` | model i wersja instrukcji, które zaproponowały wartość |",
        "| `response_sha256` | skrót SHA-256 odpowiedzi modelu zapisanej w systemie (treść odpowiedzi "
        "**nie** jest dołączona: `model_responses_included: false`) |",
        "| `quote`, `quote_sha256`, `quote_included` | zweryfikowany cytat z uchwały i jego skrót (SHA-256 "
        "kanonicznego zapisu JSON cytatu — ten sam co w `redactions`). Cytat jest "
        "dosłownym fragmentem źródła, więc trafia do pakietu tylko wtedy, gdy katalog źródeł pozwala na "
        "redystrybucję surowych danych (`redistribution: allowed`); w przeciwnym razie `quote` i pola "
        "`evidence_text`, `raw_value`, cytaty warunków w `result` są `null`, a pozostaje skrót, powód "
        "(`quote_omitted_reason`) i wpis w `redactions` |",
        "| `redistribution` | zgoda na redystrybucję źródła strefy z katalogu |",
        "| `page_number`, `document_sha256` | strona i skrót dokumentu uchwały |",
        "",
        "Gdy ścieżka modelu była niedostępna albo bramki odrzuciły kandydatów, wynik pochodzi z rdzenia "
        "deterministycznego, a `model_provenance.warnings` zawiera odpowiednie ostrzeżenia "
        "(`MPZP_LLM_UNAVAILABLE`, `MPZP_LLM_CANDIDATES_REJECTED`). Brak wartości (`null`) nie jest zerem, "
        "a brak danych nie oznacza braku ograniczenia. Pakiet z eksportera starszego niż 1.2.0 nie ma "
        "bloku `model_provenance`.",
    ]

    if source.quality is not None:
        lines += [
            "",
            "## Macierz jakości tej analizy",
            "",
            "| Sekcja | Status | Źródło | Pobrano (UTC) | Świeżość | Weryfikacja | Powody |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for section in source.quality.get("sections", []):
            freshness = section.get("freshness", {})
            reasons = "; ".join(reason_label_pl(code) for code in section.get("reason_codes", []))
            lines.append(
                "| {section} | {status} | {src} | {fetched} | {fresh} | {manual} | {reasons} |".format(
                    section=section["section"],
                    status=section["status"],
                    src=section.get("source_id") or section.get("source_name") or "brak",
                    fetched=section.get("fetched_at") or "brak danych",
                    fresh=freshness.get("state", "unknown"),
                    manual="tak" if section.get("manual_review_required") else "nie",
                    reasons=reasons or "—",
                )
            )

    lines += _exports_readme(files)
    lines += _attribution_readme(source)
    lines += ["", "## Pominięte artefakty (redystrybucja)", ""]
    if omitted:
        lines += [
            "Katalog źródeł steruje dołączaniem treści. Poniższych artefaktów nie skopiowano — "
            "pozostała referencja, SHA-256 i powód (szczegóły w `manifest.json`).",
            "",
            "| Artefakt | Źródła | Powód | SHA-256 |",
            "| --- | --- | --- | --- |",
        ]
        for item in sorted(omitted, key=lambda entry: entry.name):
            lines.append(
                f"| `{item.name}` | {', '.join(item.source_ids)} | "
                f"{item.reason} | `{item.sha256}` |"
            )
    else:
        lines.append("Wszystkie artefakty dozwolone przez katalog źródeł zostały dołączone.")

    lines += [
        "",
        "## Weryfikacja integralności",
        "",
        f"1. Rozpakuj archiwum. `{MANIFEST_NAME}` zawiera nazwę, rozmiar i SHA-256 każdego pliku "
        "(poza samym manifestem).",
        "2. Sprawdź każdy plik, np. `sha256sum analysis.json` i porównaj z manifestem. Zmiana "
        "jednego bajtu zmienia sumę.",
        "3. Skrypt `backend/scripts/verify_audit_package.py <plik.zip|katalog>` sprawdza wszystko "
        "offline (tylko biblioteka standardowa Pythona).",
        "4. Hash całej paczki ZIP nie jest w archiwum; podano go w nagłówku odpowiedzi "
        "`X-Audit-Package-SHA256`.",
        "",
        "**Co to potwierdza.** Pakiet nie jest podpisany kryptograficznie. Zgodność sum SHA-256 dowodzi "
        "integralności względem przypadkowego uszkodzenia, a nie autentyczności względem celowego "
        "fałszerstwa: kto zmieni plik, może przeliczyć sumę w manifeście.",
        "",
        "## Zastrzeżenia",
        "",
        "Pakiet nie jest opinią prawną. Podgląd WMS służy wyłącznie prezentacji i nie jest źródłem "
        "obliczeń. Wynik zależy od stanu źródeł w chwili analizy.",
        "",
    ]
    return "\n".join(lines)


def _export_files(source: AuditInput) -> tuple[list[PackageFile], list[OmittedArtifact]]:
    """Pliki do pobrania w ``exports/`` i ``SHA256SUMS`` (format ``sha256sum -c``, uruchamiany w katalogu ``exports``).

    Pliki są pochodne od geometrii działki, więc obowiązuje je ta sama reguła redystrybucji co warstwę ``parcel``: gdy
    katalog źródeł nie zezwala na dane pochodne źródła geometrii, w paczce zostaje tylko referencja, SHA-256 i powód.
    """
    if not source.exports:
        return [], []
    ordered = sorted(source.exports, key=lambda item: item.name)
    decision = _decide(source.parcel_source_ids, source.redistribution, raw=False)
    if not decision.include:
        assert decision.reason is not None
        return [], [
            OmittedArtifact(
                name=f"{EXPORTS_DIR}/{item.name}",
                kind="derived_export",
                source_ids=decision.source_ids,
                reason=decision.reason,
                policy=decision.policy,
                sha256=sha256_hex(item.data),
                bytes=len(item.data),
            )
            for item in ordered
        ]
    files = [PackageFile(f"{EXPORTS_DIR}/{item.name}", item.data, item.media_type) for item in ordered]
    sums = "".join(f"{sha256_hex(item.data)}  {item.name}\n" for item in ordered)
    files.append(PackageFile(EXPORTS_CHECKSUMS_FILE, sums.encode("utf-8"), "text/plain; charset=utf-8"))
    return files, []


def _attribution_readme(source: AuditInput) -> list[str]:
    """Atrybucja źródeł z katalogu; przy redystrybucji opartej na decyzji właściciela projektu — jej zakres (praca niekomercyjna)."""
    rows: dict[str, tuple[str, bool]] = {}
    for item in source.sources:
        catalog = item.get("catalog")
        source_id = item.get("source_id")
        if not isinstance(catalog, Mapping) or not source_id or not catalog.get("attribution"):
            continue
        rows[str(source_id)] = (str(catalog["attribution"]), bool(catalog.get("redistribution_decision")))
    if not rows:
        return []
    lines = [
        "",
        "## Atrybucja źródeł",
        "",
        "Dane źródeł wymagają podania autorstwa. Poniższe zapisy pochodzą z katalogu źródeł.",
        "",
    ]
    for source_id in sorted(rows):
        attribution, decided = rows[source_id]
        lines.append(f"- `{source_id}`: {attribution}")
        if decided:
            lines.append(
                "  Redystrybucja tych danych w pakiecie wynika z decyzji właściciela projektu (2026-12-21) dla użycia niekomercyjnego; "
                "nie jest pisemnym potwierdzeniem właściciela danych — przy użyciu komercyjnym trzeba ją sprawdzić z właścicielem."
            )
    return lines


def _exports_readme(files: Sequence[PackageFile]) -> list[str]:
    exported = [item for item in files if item.name.startswith(f"{EXPORTS_DIR}/") and item.name != EXPORTS_CHECKSUMS_FILE]
    if not exported:
        return []
    lines = [
        "",
        "## Pliki do pobrania (`exports/`)",
        "",
        "Obrys i numerowane wierzchołki w formatach GPX, CSV, TXT, KML i GeoJSON, wygenerowane z zapisanej geometrii "
        "(EPSG:2180 → WGS84). GPX i KML są zdefiniowane tylko w WGS84; CSV, TXT i GeoJSON mają wersje 4326 i 2180 "
        "(GeoJSON w 2180 ma jawny element `crs`). Wierzchołki są numerowane kolejno i nie są punktami granicznymi "
        "z rejestru EGiB. Sumy kontrolne: `exports/SHA256SUMS` (`cd exports && sha256sum -c SHA256SUMS`) oraz "
        "`manifest.json`.",
        "",
        "| Plik | Typ | Bajty | SHA-256 |",
        "| --- | --- | --- | --- |",
    ]
    for item in sorted(exported, key=lambda entry: entry.name):
        lines.append(f"| `{item.name}` | {item.media_type} | {len(item.data)} | `{item.sha256}` |")
    return lines


# --- Przypadek użycia ---------------------------------------------------------------------


def build_audit_package(source: AuditInput, limits: AuditLimits) -> AuditPackage:
    """Składa pakiet audytowy albo zgłasza ``AuditExportLimitError``."""
    layer_files, layer_omitted, layer_index = _layer_files(source)
    analysis_document, analysis_omitted = _analysis_document(source, layer_index)
    export_files, export_omitted = _export_files(source)
    omitted = [*layer_omitted, *analysis_omitted, *export_omitted]

    files = [
        PackageFile(ANALYSIS_FILE, render_json(analysis_document), "application/json"),
        PackageFile(SOURCES_FILE, render_json(_sources_document(source)), "application/json"),
        *layer_files,
        *export_files,
    ]
    files.append(
        PackageFile(
            README_NAME,
            _readme(source, files, omitted, layer_index).encode("utf-8"),
            "text/markdown; charset=utf-8",
        )
    )

    context = {
        "analysis_id": source.analysis_id,
        "analyzed_at": _iso(source.analyzed_at),
        "parcel_identifier": source.parcel_identifier,
        "quality_matrix_sha256": (source.quality or {}).get("matrix_sha256"),
        "quality_policy_version": (source.quality or {}).get("policy_version"),
        "crs": {"computation": "EPSG:2180", "geojson_files": "EPSG:4326"},
    }
    manifest = build_manifest(files, omitted, context, limits)
    all_files = sorted([*files, manifest], key=lambda item: item.name)
    limits.enforce(all_files)
    return AuditPackage(tuple(all_files), tuple(sorted(omitted, key=lambda item: item.name)))
