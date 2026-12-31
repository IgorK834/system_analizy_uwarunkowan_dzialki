"""Teksty uchwał zmieniających w indeksie offline (MP-18; zakres: ``planning/domain/amendment_scope.py``).

Wywoływane przez ``index_act`` po odczycie tekstu bazowego, gdy akt ma zmiany (``ActIndexSpec.amending_documents``).
Tor w żądaniu niczego dodatkowo nie pobiera — tam zostaje ostrzeżenie ``MPZP_ACT_TEXT_MAY_BE_AMENDED``.

Reguły (kryterium MP-18):

* strefa objęta zmianą: każda jej wartość ``needs_review`` z flagą ``amended_zone``; nowe brzmienie przepisu strefy daje
  wartości z uchwały zmieniającej (flaga ``from_amendment``, strategia ``amendment_new_wording``), a wartości tekstu
  bazowego tego samego parametru w tej strefie są usuwane — także te nowe wartości idą do przeglądu;
* zakres nierozstrzygnięty (§ spoza planu bazowego, uchwała bez instrukcji i symboli) albo tekst zmiany niedostępny
  (brak adresu, błąd pobrania, skan bez warstwy tekstu) → **wszystkie** wartości aktu ``needs_review`` z flagą
  ``amendment_scope_unresolved`` / ``amendment_text_unavailable`` — nigdy ciche pominięcie;
* strefa poza zakresem zmian zachowuje wartości tekstu bazowego bez ostrzeżenia;
* wynik niesie ostrzeżenie ``MPZP_AMENDMENTS_READ`` (wszystkie zmiany przeczytane i przypisane) albo kod braku; odczyt z
  indeksu z ``MPZP_AMENDMENTS_READ`` zdejmuje z odpowiedzi ostrzeżenie ``MPZP_ACT_TEXT_MAY_BE_AMENDED``.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Final

from app.modules.planning.domain.amendment_scope import AmendmentChange, AmendmentScope, parse_amendment
from app.modules.planning.domain.mpzp_index import (
    FLAG_AMENDED_ZONE,
    FLAG_AMENDMENT_SCOPE_UNRESOLVED,
    FLAG_AMENDMENT_TEXT_UNAVAILABLE,
    FLAG_FROM_AMENDMENT,
    ActIndexSpec,
    AmendingDocument,
)
from app.schemas import mpzp as mpzp_schemas
from app.services.mpzp_fetch import DocumentBlob
from app.services.mpzp_parser_extract import extract_document_text
from app.services.mpzp_parser_numeric import extract_numeric_matches
from app.shared.zone_symbol import same_zone_symbol

logger = logging.getLogger(__name__)

AMENDMENTS_READ: Final[str] = "MPZP_AMENDMENTS_READ"
AMENDMENT_TEXT_UNAVAILABLE: Final[str] = "MPZP_AMENDMENT_TEXT_UNAVAILABLE"
AMENDMENT_SCOPE_UNRESOLVED: Final[str] = "MPZP_AMENDMENT_SCOPE_UNRESOLVED"
NEW_WORDING_STRATEGY: Final[str] = "amendment_new_wording"
UNKNOWN_ZONE: Final[str] = "UNKNOWN"

Fetcher = Callable[[str], Awaitable[DocumentBlob]]


@dataclass(frozen=True)
class AmendmentRead:
    document: AmendingDocument
    status: str  # read | no_url | fetch_failed | no_text
    sha256: str | None = None
    scope: AmendmentScope | None = None


@dataclass
class AmendmentReport:
    reads: list[AmendmentRead] = field(default_factory=list)

    @property
    def all_read(self) -> bool:
        return bool(self.reads) and all(item.status == "read" for item in self.reads)

    @property
    def unresolved(self) -> bool:
        return any(item.scope is not None and item.scope.unresolved for item in self.reads)

    def zone_record(self, symbol: str) -> dict[str, Any]:
        """Znacznik strefy do ``zone_payload`` indeksu: czy zmieniona, którymi uchwałami i którymi instrukcjami."""
        documents: list[dict[str, Any]] = []
        for item in self.reads:
            if item.scope is None:
                continue
            changes = [change for key, items in item.scope.affected.items() if same_zone_symbol(key, symbol) for change in items]
            mentioned = any(same_zone_symbol(key, symbol) for key in item.scope.affected)
            if mentioned:
                documents.append({
                    "identifier": item.document.identifier,
                    "document_url": item.document.document_url,
                    "document_sha256": item.sha256,
                    "effective_from": item.document.effective_from.isoformat() if item.document.effective_from else None,
                    "changes": [{"address": change.address, "kind": change.kind, "quote": change.quote} for change in changes],
                })
        return {"amended": bool(documents), "documents": documents}


async def read_amendments(spec: ActIndexSpec, fetcher: Fetcher, base_text: str, symbols: list[str]) -> AmendmentReport:
    report = AmendmentReport()
    for document in spec.amending_documents:
        if not document.document_url:
            report.reads.append(AmendmentRead(document, "no_url"))
            continue
        try:
            blob = await fetcher(document.document_url)
        except Exception as exc:  # noqa: BLE001 - niedostępny tekst zmiany to stan, nie awaria indeksowania
            logger.warning("mpzp_index_amendment_fetch_failed act=%s error=%s", spec.act_key, type(exc).__name__)
            report.reads.append(AmendmentRead(document, "fetch_failed"))
            continue
        sha = hashlib.sha256(blob.content).hexdigest()
        try:
            extraction = await extract_document_text(blob)
        except Exception as exc:  # noqa: BLE001 - uszkodzony lub złośliwy plik to stan „brak tekstu”, nie awaria indeksowania
            logger.warning("mpzp_index_amendment_extract_failed act=%s error=%s", spec.act_key, type(exc).__name__)
            report.reads.append(AmendmentRead(document, "no_text", sha))
            continue
        text = "\n".join(extraction.pages)
        if extraction.needs_ocr or not text.strip():
            report.reads.append(AmendmentRead(document, "no_text", sha))
            continue
        report.reads.append(AmendmentRead(document, "read", sha, parse_amendment(text, base_text, symbols)))
    return report


def _flagged(parameter: mpzp_schemas.MpzpParameter, flags: list[str]) -> mpzp_schemas.MpzpParameter:
    merged = [*parameter.normalization_flags, *(flag for flag in flags if flag not in parameter.normalization_flags)]
    return parameter.model_copy(update={"normalization_flags": merged, "manual_review_required": True})


def _new_wording_values(symbol: str, changes: list[AmendmentChange], flags: list[str]) -> list[mpzp_schemas.MpzpParameter]:
    found: list[mpzp_schemas.MpzpParameter] = []
    for index, change in enumerate(changes):
        if change.general or not change.new_wording:
            continue
        for name, unit, matches in extract_numeric_matches(change.new_wording, symbol):
            for match in matches:
                found.append(
                    mpzp_schemas.MpzpParameter(
                        name=name,
                        normalized_value=match.normalized_value,
                        unit=unit,
                        raw_value=match.raw_value,
                        source_text=f"{change.address}: {change.new_wording[:300]}",
                        page_number=None,
                        confidence=0.6,
                        manual_review_required=True,
                        block_id=f"amendment:{index + 1}:{change.paragraph}",
                        segment_id=f"amendment:{index + 1}:{change.paragraph}",
                        scope_kind="zone_section",
                        extraction_strategy=NEW_WORDING_STRATEGY,
                        normalization_flags=[*match.flags, FLAG_FROM_AMENDMENT, *flags],
                    )
                )
    return found


def apply_amendments(
    result: mpzp_schemas.MpzpParseResult, report: AmendmentReport
) -> tuple[mpzp_schemas.MpzpParseResult, dict[str, dict[str, Any]]]:
    """Wynik parsera po uwzględnieniu zmian + znaczniki stref (``symbol → zone_record``) do ``zone_payload`` indeksu."""
    if not report.reads:
        return result, {}
    unavailable = not report.all_read
    unresolved = report.unresolved
    every_zone = unavailable or unresolved or any(
        item.scope is not None and item.scope.all_zones for item in report.reads
    )
    global_flags = [
        *([FLAG_AMENDMENT_TEXT_UNAVAILABLE] if unavailable else []),
        *([FLAG_AMENDMENT_SCOPE_UNRESOLVED] if unresolved else []),
    ]
    zones: list[mpzp_schemas.MpzpZoneResult] = []
    records: dict[str, dict[str, Any]] = {}
    for zone in result.zones:
        if zone.zone_symbol == UNKNOWN_ZONE:
            zones.append(zone)
            continue
        changes = [
            change
            for item in report.reads if item.scope is not None
            for key, items in item.scope.affected.items() if same_zone_symbol(key, zone.zone_symbol)
            for change in items
        ]
        record = report.zone_record(zone.zone_symbol)
        records[zone.zone_symbol] = record
        specific = record["amended"]
        if not specific and not every_zone:
            zones.append(zone)
            continue
        flags = [*([FLAG_AMENDED_ZONE] if specific else []), *global_flags]
        if not flags:
            flags = [FLAG_AMENDED_ZONE]  # przepis ogólny zmieniony: dotyczy też tej strefy
        replacements = _new_wording_values(zone.zone_symbol, changes, flags)
        replaced = {parameter.name for parameter in replacements}
        kept = [
            _flagged(parameter, flags)
            for parameter in zone.parameters
            if isinstance(parameter.normalized_value, str) or parameter.name not in replaced
        ]
        zones.append(zone.model_copy(update={"parameters": [*kept, *replacements]}))
    warnings = list(result.warnings)
    read = sum(1 for item in report.reads if item.status == "read")
    if unavailable:
        warnings.append(_warning(AMENDMENT_TEXT_UNAVAILABLE, "warning",
                                 f"Przeczytano {read} z {len(report.reads)} uchwał zmieniających; pozostałych tekstów nie pobrano — "
                                 "wszystkie wartości aktu wymagają przeglądu."))
    if unresolved:
        warnings.append(_warning(AMENDMENT_SCOPE_UNRESOLVED, "warning",
                                 "Nie przypisano wszystkich zmian do stref planu (odwołanie do § spoza planu bazowego albo uchwała "
                                 "bez rozpoznanych instrukcji) — wszystkie wartości aktu wymagają przeglądu."))
    if not unavailable and not unresolved:
        amended = sorted(symbol for symbol, record in records.items() if record["amended"])
        warnings.append(_warning(AMENDMENTS_READ, "info",
                                 f"Przeczytano wszystkie uchwały zmieniające ({len(report.reads)}); strefy objęte zmianą: "
                                 + (", ".join(amended) if amended else "brak") + "."))
    # Przepisy ogólne pochodzą z tekstu bazowego, a zmian nie da się na nie nanieść — przy zmienianym planie ich nie ma.
    return result.model_copy(update={"zones": zones, "warnings": warnings, "general_provisions": []}), records


def _warning(code: str, severity: str, message: str) -> mpzp_schemas.MpzpParserWarning:
    return mpzp_schemas.MpzpParserWarning(
        stage="validate_result", code=code, message=message, zone_symbol=None, parameter_name=None,
        page_number=None, severity=severity,  # type: ignore[arg-type]
    )
