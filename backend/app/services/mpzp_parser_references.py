"""Odwołania §/ust./pkt/lit. i rysunek planu w ekstrakcji parametrów strefy (MP-11, ADR-021 aneks MP-11).

Warstwa ``services`` nad grafem odwołań (``planning.domain.reference_graph``): dla jednej strefy bierze zakresy
jej sekcji (bloki ``zone_section``), buduje graf do głębokości 2 i z niego wyprowadza cztery rzeczy.

1. **Wartości z miejsca docelowego** (``role = value_at_target``). Cel odwołania leżący POZA sekcją strefy jest
   przeszukiwany tym samym silnikiem ilości co sekcja (z symbolem strefy, więc wartości innych stref są odrzucane).
   Wartość dostaje ``scope_kind = general_clause``, ręczną weryfikację, ślad ``via_reference`` z cytatem miejsca
   odwołania i miejsca docelowego oraz DZIEDZICZY WARUNKI miejsca odwołania (rodzaj zabudowy, strefa, położenie,
   ``w przypadku …`` z klauzuli odwołania i jej nagłówków). Gdy strefa ma własną, bezwarunkową wartość tego parametru,
   wartość z odwołania nie konkuruje z nią — dostaje warunek „ustalenie ogólne z odwołania” (pierwszeństwo ustalenia
   szczególnego), więc pole płaskie strefy się nie zmienia.
2. **Zawężenie odwołaniem** (``role = scope_of_value``): ``dla obiektu, o którym mowa w pkt 3 ustala się: … max. 6 m`` —
   wartość leży w sekcji, ale dotyczy tylko obiektu z pkt 3; dostaje warunek z cytatem nagłówka i śladem do pkt 3.
3. **Wyjątki** (``role = exception``): wartość w miejscu docelowym ``z zastrzeżeniem …`` albo po zwrocie
   ``z wyjątkiem …`` nie jest ustaleniem bezwarunkowym strefy — dostaje warunek wyjątku.
4. **``ReferenceCheck``**: liczniki i lista odwołań z wynikiem (``followed``, ``target_not_found``, ``on_drawing`` …) —
   z tego kontrakt (``mpzp_contract``) wyprowadza ``references_followed`` i status ``on_drawing``.

Niczego nie zgadujemy: odwołanie bez jednoznacznego celu jest ``unresolved``; wartość z odwołania bez cytatu miejsca
odwołania albo miejsca docelowego nie powstaje.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from app.modules.documents.domain.document_tree import DocumentTree
from app.modules.planning.domain.quantity_engine import find_nouns, mask_text
from app.modules.planning.domain.quantity_lexicon import FAMILY_IGNORE, PARAMETER_FAMILIES
from app.modules.planning.domain.reference_graph import (
    OUTCOME_CYCLE,
    OUTCOME_DEPTH,
    OUTCOME_FOLLOWED,
    REFERENCE_GRAPH_VERSION,
    UNRESOLVED_OUTCOMES,
    ReferenceGraph,
    ReferenceIndex,
    ResolvedReference,
    build_graph,
    find_inline_exceptions,
    norm_text,
)
from app.modules.planning.domain.value_conditions import (
    KIND_BUILDING_TYPE,
    KIND_OTHER,
    VALUE_KIND_CONDITIONAL,
    classify_conditions,
    condition_key,
)
from app.modules.planning.domain.quantity_engine import Qualifier
from app.modules.planning.domain.zone_blocks import DocumentStructureView, StructureNodeView, ZoneBlock, block_from_node
from app.schemas.mpzp import (
    MpzpParameter,
    ReferenceCheck,
    ReferenceHop,
    ReferenceTrace,
    ValueCondition,
    ZoneReference,
)

MAX_ITEMS: Final[int] = 120
TARGET_TEXT_MAX: Final[int] = 60_000
_QUOTE_MAX: Final[int] = 240
_LEAD_WINDOW: Final[int] = 200
_REFERENCE_SCOPE_CONFIDENCE: Final[float] = 0.6
_SETBACK_NOUN: Final[re.Pattern[str]] = re.compile(
    r"linii?\s+zabudowy|linie\s+zabudowy|lini[ąe]\s+zabudowy|nieprzekraczaln\w+\s+lini\w+", re.IGNORECASE
)
_SENTENCE_BOUNDARY: Final[re.Pattern[str]] = re.compile(r";|\.\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ§])")
_OBJECT_WORD: Final[re.Pattern[str]] = re.compile(r"\b(?:obiekt|budyn|zabudow|lokal|budowl)\w*", re.IGNORECASE)
_PARAMETERS_BY_FAMILY: Final[dict[str, tuple[str, ...]]] = {
    family: tuple(dict.fromkeys(name for name in spec.names.values() if name is not None))
    for family, spec in PARAMETER_FAMILIES.items()
}


@dataclass(frozen=True)
class Annotation:
    """Dopisek do wartości z sekcji strefy: dodatkowe warunki i ślad odwołania."""

    conditions: tuple[ValueCondition, ...]
    trace: ReferenceTrace


def reference_index(view: DocumentStructureView) -> ReferenceIndex:
    """Indeks adresów dokumentu, budowany raz na widok (``view`` jest niezmienny)."""
    index = getattr(view, "_reference_index", None)
    if index is None:
        index = ReferenceIndex(view)
        object.__setattr__(view, "_reference_index", index)
    return index  # type: ignore[no-any-return]


def absolute_address(node: StructureNodeView, index: ReferenceIndex) -> str:
    """Adres bezwzględny węzła: ``§ 11 ust. 2 pkt 8 lit. f`` (poziomy z drzewa)."""
    parts: list[str] = []
    for item in reversed([node, *index.ancestors(node)]):
        label = (item.label or "").strip(" .)(")
        if item.node_type == "paragraph":
            parts.append(f"§ {label}")
        elif item.node_type == "section":
            parts.append(f"ust. {label}")
        elif item.node_type == "point":
            parts.append(f"pkt {label}")
        elif item.node_type == "letter":
            parts.append(f"lit. {label}")
    return " ".join(parts) or node.path


def _first_sentence_start(text: str, low: int, high: int, position: int) -> int:
    start = low
    for match in _SENTENCE_BOUNDARY.finditer(text, low, position):
        start = match.end()
    return start


def _sentence_end(text: str, low: int, high: int, position: int) -> int:
    match = _SENTENCE_BOUNDARY.search(text, position, high)
    return match.start() if match is not None else high


class ZoneReferences:
    """Odwołania jednej strefy: graf, ślady wartości, dopiski do wartości sekcji i ``ReferenceCheck``."""

    def __init__(
        self,
        symbol: str,
        blocks: Sequence[ZoneBlock],
        tree: DocumentTree,
        view: DocumentStructureView,
    ) -> None:
        self.symbol = symbol
        self.tree = tree
        self.view = view
        self.index = reference_index(view)
        self.section_spans = self._merge(
            [segment for block in blocks if block.scope_kind == "zone_section" for segment in block.segments]
        )
        self.graph: ReferenceGraph = build_graph(self.index, self.section_spans)
        self._section_edges = [edge for edge in self.graph.edges if edge.depth == 1]
        self._scope_edges = [
            edge
            for edge in self._section_edges
            if edge.mention.scope_cue and edge.kind == "follow" and edge.outcome == OUTCOME_FOLLOWED
        ]
        self._exception_target_nodes = [
            edge.targets[0]
            for edge in self._section_edges
            if edge.kind == "exception"
            and edge.outcome == OUTCOME_FOLLOWED
            and any(start <= edge.targets[0].start and edge.targets[0].end <= end for start, end in self.section_spans)
        ]
        self._exception_ranges = self._build_exception_ranges()

    # --- narzędzia --------------------------------------------------------------------------

    @staticmethod
    def _merge(spans: Sequence[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
        merged: list[tuple[int, int]] = []
        for start, end in sorted(spans):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        return tuple(merged)

    def _quote(self, low: int, high: int) -> str:
        quote = norm_text(self.view.text[low:high])
        return quote if len(quote) <= _QUOTE_MAX else quote[: _QUOTE_MAX - 1].rstrip() + "…"

    def _from_quote(self, edge: ResolvedReference) -> str:
        head_start, head_end = self.index.head_span(edge.owner)
        mention = edge.mention
        low = max(head_start, mention.text_start - 90)
        if low > head_start and self.view.text[low - 1].isalnum():
            gap = re.search(r"\s", self.view.text[low : mention.text_start])  # nie zaczynamy cytatu w środku słowa
            low = low + gap.end() if gap is not None else low
        low = max(low, _first_sentence_start(self.view.text, head_start, head_end, mention.text_start))
        return self._quote(low, min(max(head_end, mention.end), mention.end + 30))

    def _to_quote(self, node: StructureNodeView) -> str:
        return self._quote(node.start, min(node.end, node.start + 400))

    def _hop(self, edge: ResolvedReference) -> ReferenceHop:
        target = edge.targets[0]
        return ReferenceHop(
            address=absolute_address(target, self.index),
            from_quote=self._from_quote(edge),
            from_page=self.view.page_at(edge.mention.start),
            from_path=edge.owner.path,
            to_quote=self._to_quote(target),
            to_page=self.view.page_at(target.start),
            to_path=target.path,
        )

    def _build_exception_ranges(self) -> list[tuple[int, int, str, int]]:
        """Zakresy tekstu po zwrocie wyjątku: ``(początek, koniec, cytat, strona)``."""
        ranges: list[tuple[int, int, str, int]] = []
        for edge in self._section_edges:
            if edge.kind != "exception":
                continue
            head_start, head_end = self.index.head_span(edge.owner)
            end = _sentence_end(self.view.text, head_start, head_end, edge.mention.end)
            ranges.append(
                (edge.mention.text_start, end, self._from_quote(edge), self.view.page_at(edge.mention.start))
            )
        for low, high in self.section_spans:
            for start, end, quote in find_inline_exceptions(self.view.text, low, high):
                owner = self.index.owner(start)
                head_end = self.index.head_span(owner)[1] if owner is not None else high
                stop = _sentence_end(self.view.text, start, max(head_end, end), start)
                ranges.append((start, max(end, stop), self._quote(start, min(max(end, stop), start + 200)), self.view.page_at(start)))
        return ranges

    # --- warunki odziedziczone z miejsca odwołania ------------------------------------------

    def _reference_conditions(self, edge: ResolvedReference) -> list[ValueCondition]:
        """Warunki miejsca odwołania: klauzula przed odwołaniem i nagłówki przodków (bez ``§``)."""
        head_start, head_end = self.index.head_span(edge.owner)
        low = max(head_start, edge.mention.text_start - _LEAD_WINDOW)
        qualifiers = [Qualifier(low, edge.mention.text_start, "lead")]
        for ancestor in self.index.ancestors(edge.owner):
            if ancestor.node_type in {"paragraph", "chapter"}:
                break
            a_start, a_end = self.index.head_span(ancestor)
            qualifiers.append(Qualifier(max(a_start, a_end - _LEAD_WINDOW), a_end, "header"))
        return [
            ValueCondition(kind=c.kind, label=c.label, quote=c.quote)  # type: ignore[arg-type]
            for c in classify_conditions(self.view.text, qualifiers)
        ]

    def _chain_conditions(self, edge: ResolvedReference) -> list[ValueCondition]:
        merged: list[ValueCondition] = []
        for hop in edge.chain:
            for condition in self._reference_conditions(hop):
                if all((condition.kind, condition.label) != (c.kind, c.label) for c in merged):
                    merged.append(condition)
        return merged

    # --- dopiski do wartości sekcji strefy --------------------------------------------------

    def annotation_for(self, doc_start: int, doc_end: int) -> Annotation | None:
        """Zawężenie odwołaniem albo wyjątek dla wartości z sekcji strefy w ``[doc_start, doc_end)``."""
        owner = self.index.owner(doc_start)
        if owner is not None and self._scope_edges:
            chain = [owner, *self.index.ancestors(owner)]
            for edge in self._scope_edges:
                if edge.owner.node_id not in {node.node_id for node in chain}:
                    continue
                if edge.owner.node_id == owner.node_id and edge.mention.end > doc_start:
                    continue
                hop = self._hop(edge)
                head_start, head_end = self.index.head_span(edge.owner)
                head_quote = self._from_quote(edge)
                kind = KIND_BUILDING_TYPE if _OBJECT_WORD.search(head_quote) else KIND_OTHER
                condition = ValueCondition(
                    kind=kind,  # type: ignore[arg-type]
                    label=f"wskazane w {hop.address}",
                    quote=head_quote,
                )
                return Annotation(
                    (condition,), ReferenceTrace(role="scope_of_value", depth=1, hops=[hop])
                )
        for node in self._exception_target_nodes:
            if node.start <= doc_start and doc_end <= node.end:
                edge = next(
                    e
                    for e in self._section_edges
                    if e.kind == "exception" and e.outcome == OUTCOME_FOLLOWED and e.targets[0].node_id == node.node_id
                )
                hop = self._hop(edge)
                condition = ValueCondition(
                    kind="other", label=f"wyjątek wskazany w {hop.address}", quote=hop.from_quote
                )
                return Annotation((condition,), ReferenceTrace(role="exception", depth=1, hops=[hop]))
        for start, end, quote, page in self._exception_ranges:
            if start <= doc_start < end:
                hop = ReferenceHop(
                    address=None,
                    from_quote=quote,
                    from_page=page,
                    from_path=owner.path if owner is not None else None,
                    to_quote=quote,
                    to_page=page,
                    to_path=owner.path if owner is not None else None,
                )
                condition = ValueCondition(kind="other", label="wyjątek od ustalenia", quote=quote)
                return Annotation((condition,), ReferenceTrace(role="exception", depth=1, hops=[hop]))
        return None

    # --- wartości z miejsc docelowych ------------------------------------------------------

    def target_parameters(
        self, own_parameters: Sequence[MpzpParameter], extract
    ) -> list[MpzpParameter]:  # noqa: ANN001
        """Wartości z celów odwołań poza sekcją strefy, z dziedziczonym warunkiem i śladem ``via_reference``.

        ``extract`` to ``extract_block_parameters`` (wstrzyknięte, bo moduł blokowy importuje ten moduł).
        """
        own_unconditional = {
            parameter.name: (parameter.normalized_value, parameter.unit)
            for parameter in own_parameters
            if not parameter.conditions and parameter.scope_kind == "zone_section"
        }
        found: list[MpzpParameter] = []
        seen: set[tuple[str, object, str | None, frozenset, int | None]] = set()
        done_targets: set[str] = set()
        for edge in self.graph.edges:
            if edge.outcome != OUTCOME_FOLLOWED or not edge.targets or edge.kind == "drawing":
                continue
            target = edge.targets[0]
            if any(start <= target.start and target.end <= end for start, end in self.section_spans):
                continue
            if target.node_id in done_targets or target.end - target.start > TARGET_TEXT_MAX:
                continue
            done_targets.add(target.node_id)
            chain = edge.chain
            role = "exception" if any(hop.kind == "exception" for hop in chain) else "value_at_target"
            hops = [self._hop(hop) for hop in chain]
            if any(not hop.from_quote or not hop.to_quote for hop in hops):
                continue
            inherited = self._chain_conditions(edge)
            if role == "exception":
                last = hops[-1]
                inherited.append(
                    ValueCondition(kind="other", label=f"wyjątek wskazany w {last.address}", quote=last.from_quote)
                )
            block = block_from_node(
                self.view,
                target.node_id,
                symbols=(self.symbol,),
                scope_kind="general_clause",
                scope_confidence=_REFERENCE_SCOPE_CONFIDENCE,
                strategy=0,
                strategy_reason=f"reference:{hops[-1].address}",
            )
            for parameter in extract(block, self.tree, self.view, self.symbol):
                conditions = list(parameter.conditions)
                for condition in inherited:
                    if all((condition.kind, condition.label) != (c.kind, c.label) for c in conditions):
                        conditions.append(condition)
                if not conditions and parameter.name in own_unconditional:
                    if own_unconditional[parameter.name] == (parameter.normalized_value, parameter.unit):
                        continue  # odwołanie potwierdza wartość sekcji; duplikat nie wnosi informacji
                    conditions.append(
                        ValueCondition(
                            kind="other",
                            label=f"ustalenie ogólne z odwołania {hops[-1].address}; strefa podaje własną wartość",
                            quote=hops[0].from_quote,
                        )
                    )
                key = (parameter.name, parameter.normalized_value, parameter.unit, condition_key(conditions), parameter.char_start)
                if key in seen:
                    continue
                seen.add(key)
                found.append(
                    parameter.model_copy(
                        update={
                            "conditions": conditions,
                            "value_kind": VALUE_KIND_CONDITIONAL if conditions else parameter.value_kind,
                            "via_reference": ReferenceTrace(role=role, depth=len(hops), hops=hops),  # type: ignore[arg-type]
                        }
                    )
                )
        return found

    # --- rozstrzygnięcie parametrów klauzuli odwołania --------------------------------------

    def _clause_parameters(self, edge: ResolvedReference) -> list[str]:
        """Parametry katalogu, których rzeczownik stoi w zdaniu odwołania albo w zdaniu nagłówka przodka."""
        text = self.view.text
        if self.index.masked is None:
            self.index.masked = mask_text(text)
        masked = self.index.masked
        spans: list[tuple[int, int]] = []
        head_start, head_end = self.index.head_span(edge.owner)
        position = edge.mention.start
        low = _first_sentence_start(text, head_start, head_end, position)
        spans.append((low, _sentence_end(text, head_start, head_end, position)))
        for ancestor in self.index.ancestors(edge.owner):
            if ancestor.node_type in {"paragraph", "chapter"}:
                break
            a_start, a_end = self.index.head_span(ancestor)
            spans.append((_first_sentence_start(text, a_start, a_end, a_end), a_end))
        names: list[str] = []
        for low, high in spans:
            for hit in find_nouns(masked, low, high):
                if hit.family == FAMILY_IGNORE:
                    continue
                names.extend(_PARAMETERS_BY_FAMILY.get(hit.family, ()))
            if _SETBACK_NOUN.search(masked, low, high):
                names.append("setback_m")
        return list(dict.fromkeys(names))

    # --- wynik -----------------------------------------------------------------------------

    def reference_check(self) -> ReferenceCheck:
        items: list[ZoneReference] = []
        followed = unresolved = exceptions = drawing = internal = cycles = deeper = 0
        for edge in self.graph.edges:
            if edge.kind == "drawing":
                drawing += 1
            else:
                internal += 1
                if edge.kind == "exception":
                    exceptions += 1
                if edge.outcome == OUTCOME_FOLLOWED:
                    followed += 1
                elif edge.outcome in UNRESOLVED_OUTCOMES:
                    unresolved += 1
                elif edge.outcome == OUTCOME_CYCLE:
                    cycles += 1
                elif edge.outcome == OUTCOME_DEPTH:
                    deeper += 1
            if len(items) >= MAX_ITEMS:
                continue
            parameters: list[str] = []
            if edge.kind == "drawing" or edge.outcome in UNRESOLVED_OUTCOMES:
                parameters = self._clause_parameters(edge)
            items.append(
                ZoneReference(
                    kind=edge.kind,
                    outcome=edge.outcome,  # type: ignore[arg-type]
                    address=absolute_address(edge.targets[0], self.index) if edge.targets else (edge.address.render() if edge.address else None),
                    quote=self._from_quote(edge) if edge.kind != "drawing" else self._drawing_quote(edge),
                    page_number=self.view.page_at(edge.mention.start),
                    path=edge.owner.path,
                    depth=min(edge.depth, 3),
                    parameters=parameters,
                    target_paths=[node.path for node in edge.targets],
                )
            )
        return ReferenceCheck(
            version=REFERENCE_GRAPH_VERSION,
            internal=internal,
            followed=followed,
            unresolved=unresolved,
            cycles=cycles,
            depth_exceeded=deeper,
            exceptions=exceptions,
            drawing=drawing,
            external_ignored=self.graph.external_ignored,
            items=items,
        )

    def _drawing_quote(self, edge: ResolvedReference) -> str:
        head_start, head_end = self.index.head_span(edge.owner)
        low = _first_sentence_start(self.view.text, head_start, head_end, edge.mention.start)
        high = _sentence_end(self.view.text, head_start, head_end, edge.mention.end)
        return self._quote(low, min(high, low + 600))


def has_zone_section(blocks: Sequence[ZoneBlock]) -> bool:
    return any(block.scope_kind == "zone_section" for block in blocks)
