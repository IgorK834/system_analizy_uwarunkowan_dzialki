"""Spójna lista ostrzeżeń i źródeł odpowiedzi ``/analyze`` (#329, AU-303).

* poziomy komunikatów mają ustaloną semantykę: ``error`` to wyłącznie awaria źródła lub systemu, nigdy „brak danych”;
  tabela ``SEVERITY_CAPS`` obniża znane kody stanów informacyjnych także dla zapisów sprzed zmiany;
* ostrzeżenia o tej samej treści (po usunięciu maszynowego prefiksu, wielkości liter i znaków końcowych) są zbijane
  do jednego wpisu z listą sekcji (``sections``) i kodów (``codes``), a poziom wpisu to najwyższy z grupy;
* ``sources`` są deduplikowane po ``source_id`` (bez identyfikatora — po nazwie) i ``data_release_id``; wspólny
  wpis przyjmuje gorszą z ocen (najniższa pewność, flaga weryfikacji, gdy ustawiona choć w jednym).

Lustro w TypeScript: ``frontend/lib/warnings.ts``; oba są sprawdzane na tych samych przypadkach z
``shared/warnings-parity.json``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Final

from app.schemas.source import SourceMetadata, WarningMessage
from app.shared.labels import plain_warning

_SEVERITY_RANK: Final[dict[str, int]] = {"info": 0, "warning": 1, "error": 2}

# Kody, które opisują stan danych (brak danych, wynik nieustalony), a nie awarię: poziom nie może przekroczyć wartości z tabeli.
SEVERITY_CAPS: Final[dict[str, str]] = {
    "OUZ_DATA_UNAVAILABLE": "info",
    "OUZ_GEOMETRY_UNAVAILABLE": "warning",
    "POG_SCENARIO_UNKNOWN": "warning",
    "POG_VECTOR_DATA_REQUIRED": "warning",
}


def normalize_warning_text(text: str) -> str:
    """Klucz grupowania: treść bez prefiksu reguły, wielkości liter, nadmiarowych spacji i kropki końcowej."""
    return re.sub(r"[.\s]+$", "", re.sub(r"\s+", " ", plain_warning(text).lower()))


def capped_severity(code: str, severity: str) -> str:
    cap = SEVERITY_CAPS.get(code)
    if cap is not None and _SEVERITY_RANK[severity] > _SEVERITY_RANK[cap]:
        return cap
    return severity


def consolidate_warnings(warnings: Iterable[WarningMessage]) -> list[WarningMessage]:
    """Zbija ostrzeżenia o tej samej treści; kolejność wyznacza pierwsze wystąpienie."""
    groups: dict[str, list[WarningMessage]] = {}
    for warning in warnings:
        groups.setdefault(normalize_warning_text(warning.message), []).append(warning)
    result: list[WarningMessage] = []
    for members in groups.values():
        first = members[0]
        severities = [capped_severity(member.code, member.severity) for member in members]
        severity = max(severities, key=lambda value: _SEVERITY_RANK[value])
        if len(members) == 1:
            result.append(first.model_copy(update={"severity": severity}))
            continue
        codes = list(dict.fromkeys(code for member in members for code in member.codes))
        sections = list(dict.fromkeys(name for member in members for name in member.sections))
        result.append(
            first.model_copy(
                update={
                    "message": plain_warning(first.message),
                    "severity": severity,
                    "codes": codes,
                    "sections": sections,
                }
            )
        )
    return result


def _source_key(source: SourceMetadata) -> tuple[str, int | None, str | None]:
    identity = source.source_id or f"name:{source.source_name.strip().lower()}"
    return identity, source.data_release_id, source.act_version


def unique_sources(sources: Sequence[SourceMetadata | None]) -> list[SourceMetadata]:
    """Źródła bez duplikatów po ``source_id`` + ``data_release_id`` (+ wersja aktu); pierwsze wystąpienie wyznacza kolejność."""
    kept: dict[tuple[str, int | None, str | None], SourceMetadata] = {}
    for source in sources:
        if source is None:
            continue
        key = _source_key(source)
        existing = kept.get(key)
        if existing is None:
            kept[key] = source
            continue
        if source.confidence < existing.confidence or (source.manual_review_required and not existing.manual_review_required):
            kept[key] = existing.model_copy(
                update={
                    "confidence": min(existing.confidence, source.confidence),
                    "manual_review_required": existing.manual_review_required or source.manual_review_required,
                }
            )
    return list(kept.values())
