"""Zakres uchwały zmieniającej plan miejscowy względem stref planu bazowego (MP-18, decyzja właściciela pkt 32).

Plan zmieniony bez tekstu jednolitego: parser czyta tekst bazowy, a w żądaniu zostaje ostrzeżenie
``MPZP_ACT_TEXT_MAY_BE_AMENDED``. Indeks offline (MP-06) czyta dodatkowo teksty uchwał zmieniających i ten moduł ustala,
których stref dotyczą. Czysta logika (tekst → zakres):

* **instrukcja zmiany** — odwołanie ``w § N`` (opcjonalnie ``ust.``/``pkt``/``lit.``) z czasownikiem zmiany
  (``otrzymuje brzmienie``, ``uchyla się``, ``skreśla się``, ``dodaje się``, ``w brzmieniu``); tekst instrukcji sięga do
  następnej instrukcji;
* **strefy instrukcji** — symbole planu bazowego wymienione w instrukcji oraz strefy, których symbole występują w
  § N planu bazowego; § N bez symbolu to przepis ogólny — zmiana dotyczy **wszystkich** stref; § N, którego w planie
  bazowym nie ma, oznacza zakres nierozstrzygnięty;
* **nowe brzmienie** — cytat po ``otrzymuje brzmienie:`` (w cudzysłowie „…” albo do końca instrukcji) — z niego indeks
  bierze nowe wartości dla stref instrukcji;
* uchwała bez rozpoznanej instrukcji, ale z symbolami planu bazowego (np. zmiana planu „w granicach” części obszaru,
  napisana jak cały plan) — dotyczy wymienionych stref, bez nowego brzmienia przypisanego do §;
* uchwała bez instrukcji i bez symboli — zakres nierozstrzygnięty (indeks oznacza wtedy wszystkie strefy do przeglądu).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

from app.shared.zone_symbol import find_zone_symbol_mentions

AMENDMENT_SCOPE_VERSION: Final[str] = "amendment-scope/1"
ChangeKind = Literal["new_wording", "repeal", "addition", "other"]

_PARAGRAPH = re.compile(r"(?m)^\s*§\s*(\d+[a-z]?)\s*\.")
_INSTRUCTION = re.compile(
    r"w\s+§\s*(?P<par>\d+[a-z]?)"
    r"(?P<tail>(?:\s+(?:ust\.|pkt|lit\.|w\s+ust\.|w\s+pkt|w\s+lit\.)\s*[\w.]+){0,4})"
    r"(?P<body>.{0,240}?)"
    r"(?P<verb>otrzymuj\w*\s+brzmienie|uchyla\s+si[ęe]|skre[śs]la\s+si[ęe]|dodaje\s+si[ęe]|w\s+brzmieniu)",
    re.IGNORECASE | re.DOTALL,
)
_NEW_WORDING_QUOTED = re.compile(r"[:\s]*[„\"](?P<text>.+?)[”\"]", re.DOTALL)
_NEW_WORDING_PLAIN = re.compile(r"[:\s]*(?P<text>.+)", re.DOTALL)


@dataclass(frozen=True)
class AmendmentChange:
    paragraph: str
    address: str
    kind: ChangeKind
    quote: str
    new_wording: str | None
    symbols: tuple[str, ...]
    general: bool
    resolved: bool


@dataclass(frozen=True)
class AmendmentScope:
    changes: tuple[AmendmentChange, ...] = ()
    mentioned_symbols: tuple[str, ...] = ()
    affected: Mapping[str, tuple[AmendmentChange, ...]] = field(default_factory=dict)
    unresolved: bool = False
    reason: str | None = None

    @property
    def all_zones(self) -> bool:
        return self.unresolved or any(change.general for change in self.changes)


def paragraph_zones(base_text: str, symbols: Sequence[str]) -> dict[str, tuple[str, ...]]:
    """§ planu bazowego → symbole stref wymienione w jego treści (pusty zbiór = przepis ogólny)."""
    marks = list(_PARAGRAPH.finditer(base_text))
    result: dict[str, tuple[str, ...]] = {}
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(base_text)
        body = base_text[mark.start():end]
        found = [symbol for symbol in symbols if find_zone_symbol_mentions(body, symbol)]
        key = mark.group(1).lower()
        result[key] = tuple(dict.fromkeys([*result.get(key, ()), *found]))
    return result


def _kind(verb: str) -> ChangeKind:
    lowered = verb.lower()
    if lowered.startswith("otrzymuj") or lowered.startswith("w brzmieniu"):
        return "new_wording"
    if lowered.startswith("uchyla") or lowered.startswith("skre"):
        return "repeal"
    if lowered.startswith("dodaje"):
        return "addition"
    return "other"


def _new_wording(segment_after_verb: str) -> str | None:
    quoted = _NEW_WORDING_QUOTED.match(segment_after_verb)
    if quoted:
        return " ".join(quoted.group("text").split())
    plain = _NEW_WORDING_PLAIN.match(segment_after_verb)
    text = " ".join(plain.group("text").split()) if plain else ""
    return text[:600] or None


def _mentioned(text: str, symbols: Iterable[str]) -> list[str]:
    return [symbol for symbol in symbols if find_zone_symbol_mentions(text, symbol)]


def parse_amendment(amendment_text: str, base_text: str, symbols: Sequence[str]) -> AmendmentScope:
    """Zakres jednej uchwały zmieniającej względem stref planu bazowego (``symbols``)."""
    base_paragraphs = paragraph_zones(base_text, symbols)
    matches = list(_INSTRUCTION.finditer(amendment_text))
    changes: list[AmendmentChange] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else min(len(amendment_text), match.end() + 1500)
        segment = amendment_text[match.start():end]
        paragraph = match.group("par").lower()
        explicit = _mentioned(segment, symbols)
        in_base = paragraph in base_paragraphs
        from_base = list(base_paragraphs.get(paragraph, ()))
        general = in_base and not from_base and not explicit
        kind = _kind(match.group("verb"))
        wording = _new_wording(amendment_text[match.end():end]) if kind == "new_wording" else None
        changes.append(
            AmendmentChange(
                paragraph=paragraph,
                address=" ".join(f"§ {match.group('par')}{match.group('tail') or ''}".split()),
                kind=kind,
                quote=" ".join(segment.split())[:400],
                new_wording=wording,
                symbols=tuple(dict.fromkeys([*explicit, *from_base])),
                general=general,
                resolved=in_base or bool(explicit),
            )
        )
    mentioned = tuple(_mentioned(amendment_text, symbols))
    if not changes and not mentioned:
        return AmendmentScope(unresolved=True, reason="no_instruction_and_no_symbol")
    affected: dict[str, list[AmendmentChange]] = {}
    for change in changes:
        targets = list(symbols) if change.general else list(change.symbols)
        for symbol in targets:
            affected.setdefault(symbol, []).append(change)
    if not changes:
        for symbol in mentioned:
            affected.setdefault(symbol, [])
    unresolved = any(not change.resolved for change in changes)
    return AmendmentScope(
        changes=tuple(changes),
        mentioned_symbols=mentioned,
        affected={symbol: tuple(items) for symbol, items in affected.items()},
        unresolved=unresolved,
        reason="paragraph_not_in_base_plan" if unresolved else None,
    )
