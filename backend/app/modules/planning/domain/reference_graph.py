"""Graf odwołań §/ust./pkt/lit. na drzewie struktury aktu (MP-11, ADR-021 aneks MP-11).

Plan miejscowy często nie podaje wartości w sekcji strefy, tylko odsyła: ``zgodnie z ustaleniami określonymi
w § 11``, ``dla obiektu, o którym mowa w pkt 3 ustala się: … wysokość zabudowy – max. 6 m``, ``zakaz zabudowy,
z zastrzeżeniem pkt 3``, ``oznaczonych na rysunku planu``. Ten moduł robi z takiego zapisu krawędzie grafu:

* **adresy** bezwzględne (``§ 9 ust. 1 pkt 1 lit. a``) i względne (``w ust. 2``, ``o którym mowa w pkt 3``,
  ``w pkt 1 lit. b``) — brakujące wyższe poziomy bierze się z najbliższego przodka miejsca odwołania,
  w obrębie TEGO SAMEGO aktu (drzewa struktury); listy (``pkt 1 i 2``, ``lit. b, c, d``, ``pkt 1–3``) są
  rozwijane;
* **odwołania do przepisów odrębnych** (``art. 15 ust. 2 ustawy …``, ``§ 5 rozporządzenia …``, ``przepisów
  odrębnych``) NIE są odwołaniami wewnętrznymi i są ignorowane (liczone tylko diagnostycznie);
* **krawędzie ujemne** (``z zastrzeżeniem ust. 4``, ``z wyjątkiem …``) — wyjątek od ustalenia, nie jego źródło;
* **odwołania do rysunku planu** (``oznaczon… na rysunku planu``, ``zgodnie z rysunkiem``) — wartość jest
  na rysunku, którego parser nie czyta; zwrot zaprzeczony (``nie wyznaczone na Rysunku Planu``) nie jest
  odwołaniem.

Rozwinięcie ma głębokość ≤ ``MAX_REFERENCE_DEPTH`` (2): odwołanie w sekcji strefy (głębokość 1) i odwołanie
w miejscu docelowym (głębokość 2). Odwołanie głębokości 3 jest odrzucane (``depth_exceeded``), pętla
(cel zawiera miejsce odwołania albo jest już na ścieżce) — ``cycle``. Adres, którego nie da się jednoznacznie
rozwiązać (brak celu albo kilka kandydatów), nie jest zgadywany: ``target_not_found`` / ``ambiguous_target``.

Moduł jest czystą domeną: widzi tylko ``DocumentStructureView``, niczego nie parsuje poza adresami i nie
wyciąga wartości — to robi warstwa ``services`` (``mpzp_parser_references``), która dopisuje do wartości
jawny ślad ``via_reference`` z cytatem miejsca odwołania i miejsca docelowego.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

from app.modules.planning.domain.zone_blocks import DocumentStructureView, StructureNodeView

REFERENCE_GRAPH_VERSION: Final[str] = "reference-graph/1.0"
MAX_REFERENCE_DEPTH: Final[int] = 2
# Górne ograniczenia pracy (ochrona przed rozrostem grafu przy odwołaniach do całych paragrafów).
MAX_ADDRESSES_PER_MENTION: Final[int] = 12
MAX_EXPANSIONS_PER_ZONE: Final[int] = 60

MentionKind = Literal["internal", "external", "drawing"]
EdgeKind = Literal["follow", "exception", "drawing"]
OUTCOME_FOLLOWED: Final[str] = "followed"
OUTCOME_NOT_FOUND: Final[str] = "target_not_found"
OUTCOME_AMBIGUOUS: Final[str] = "ambiguous_target"
OUTCOME_CYCLE: Final[str] = "cycle"
OUTCOME_DEPTH: Final[str] = "depth_exceeded"
OUTCOME_LIMIT: Final[str] = "limit_exceeded"
OUTCOME_DRAWING: Final[str] = "on_drawing"
# Wynik „nierozwiązane”: adresu nie da się rozwiązać do jednego celu (albo przekroczono limit pracy). Pętla (cel zawiera
# miejsce odwołania — jego tekst jest już przeczytany) i głębokość 3 (poza zakresem rozwinięcia z założenia) to osobne,
# jawnie liczone wyniki, które nie podważają stwierdzenia „nie ma w sekcji ani w przepisach, do których odsyła”.
UNRESOLVED_OUTCOMES: Final[frozenset[str]] = frozenset({OUTCOME_NOT_FOUND, OUTCOME_AMBIGUOUS, OUTCOME_LIMIT})

_L: Final[str] = "a-ząćęłńóśźż"
_NUM: Final[str] = rf"\d{{1,3}}[a-z]?(?![{_L}\d])"
# Separator listy etykiet: przecinek, ``i``/``oraz``/``lub`` albo myślnik BEZ spacji (``pkt 1-3``); myślnik ze
# spacjami (``pkt 2 – 20 miejsc``) to początek wartości, nie zakres.
_LIST_SEP: Final[str] = r"(?:\s*,\s*|\s+(?:i|oraz|lub)\s+|(?<=[\da-z])[–—-](?=[\da-z]))"
_NUMLIST: Final[str] = rf"{_NUM}(?:{_LIST_SEP}{_NUM})*"
_LET: Final[str] = rf"[a-z](?![{_L}])"
# Przyimki jednoliterowe (``lit. c, z zastrzeżeniem``) nie są etykietami kolejnych liter listy.
_LETLIST: Final[str] = rf"{_LET}(?:{_LIST_SEP}(?![wzoui](?![{_L}])){_LET})*"

_CHAIN: Final[re.Pattern[str]] = re.compile(
    rf"(?<![\w{_L}])(?=§|\$|ust(?![{_L}])|pkt(?![{_L}])|lit(?![{_L}]))"
    rf"(?:(?:§§?|\$)\s*(?P<par>{_NUMLIST}))?"
    rf"(?:[\s,]*ust(?![{_L}])\.?\s*(?P<ust>{_NUMLIST}))?"
    rf"(?:[\s,]*pkt(?![{_L}])\.?\s*(?P<pkt>{_NUMLIST}))?"
    rf"(?:[\s,]*lit(?![{_L}])\.?\s*(?P<lit>{_LETLIST}))?",
    re.IGNORECASE,
)
_ART_BEFORE: Final[re.Pattern[str]] = re.compile(
    r"(?:\bart\.?|\barty?kuł\w*|\barts\.?)\s*\d+[a-z]?(?:\s*(?:ust|pkt|lit)\.?\s*\w+)*\s*,?\s*$", re.IGNORECASE
)
_EXTERNAL_AFTER: Final[re.Pattern[str]] = re.compile(
    r"^\s*(?:,\s*)?(?:(?:w\s+)?(?:brzmieniu\s+)?)?(?:ustaw\w*|rozporządz\w*|kodeks\w*|dyrektyw\w*|konwencj\w*|"
    r"prawa?\s+(?:budowlan|wodn|ochrony|geolog|energet|o\s+ruchu|łowiec|telekom|geodezyjn)\w*|dz\.?\s*u\b|"
    r"uchwał\w*\s+(?:nr\b|rady\b|sejmiku\b|z\s+dnia\b)|przepis\w*\s+odrębn\w*)",
    re.IGNORECASE,
)
_INTERNAL_AFTER: Final[re.Pattern[str]] = re.compile(r"^\s*(?:,\s*)?niniejsz\w*", re.IGNORECASE)
_NEGATIVE_BEFORE: Final[re.Pattern[str]] = re.compile(
    r"(?:z\s+zastrzeżeniem|z\s+wyjątkiem|za\s+wyjątkiem|z\s+uwzględnieniem\s+wyjątk\w+)\s+"
    r"(?:(?:przepis\w*|ustale\w*|zasad\w*|warunk\w*|wymagań)\s+)?"
    r"(?:(?:określon\w+|zawart\w+|wynikając\w+)\s+(?:w|z)\s+|o\s+których\s+mowa\s+w\s+)?(?:w\s+)?$",
    re.IGNORECASE,
)
_CONJUNCTION_BEFORE: Final[re.Pattern[str]] = re.compile(r"(?:,|\bi\b|\boraz\b|\blub\b)\s*$", re.IGNORECASE)
_SCOPE_CUE_BEFORE: Final[re.Pattern[str]] = re.compile(
    r"\b(?:dla|w\s+odniesieniu\s+do|w\s+stosunku\s+do|w\s+przypadku|dotycząc\w+)\s+[^;:.]{0,100}?"
    r"(?:o\s+(?:którym|której|których|którego)\s+mowa\s+w|określon\w+\s+w|wymienion\w+\s+w)\s*$",
    re.IGNORECASE,
)
_DRAWING: Final[re.Pattern[str]] = re.compile(
    r"(?:\bna|\bzgodnie\s+z|\bwedług|\bwg\.?|\bwynika\s+z|\bprzedstawion\w+\s+na|\bokreślon\w+\s+na)\s+"
    r"(?:załączniku\s+(?:nr\s+\d+\s+)?(?:graficznym\s+)?)?rysunk\w*(?:\s+plan\w*)?(?:\s+nr\s+\d+)?",
    re.IGNORECASE,
)
_DRAWING_NEGATION: Final[re.Pattern[str]] = re.compile(
    r"\bnie\s+(?:\w+\s+){0,2}(?:\w*(?:ozn|wyzn|ustal|okre|zazn|wska|przedst)\w*)\s*$", re.IGNORECASE
)
_INLINE_EXCEPTION: Final[re.Pattern[str]] = re.compile(r"\b(?:z|za)\s+wyjątkiem\s+[^;\n]{0,160}", re.IGNORECASE)
_NODE_LABEL_STRIP: Final[str] = " .)(\t\n"


def normalize_label(label: str | None) -> str:
    return (label or "").strip(_NODE_LABEL_STRIP).lower()


def norm_text(text: str) -> str:
    return " ".join(text.split())


@dataclass(frozen=True)
class Address:
    """Adres jednostki redakcyjnej; brakujące poziomy (``None``) dziedziczy się z miejsca odwołania."""

    paragraph: str | None = None
    ust: str | None = None
    pkt: str | None = None
    lit: str | None = None

    @property
    def is_absolute(self) -> bool:
        return self.paragraph is not None

    def render(self) -> str:
        parts = []
        if self.paragraph is not None:
            parts.append(f"§ {self.paragraph}")
        if self.ust is not None:
            parts.append(f"ust. {self.ust}")
        if self.pkt is not None:
            parts.append(f"pkt {self.pkt}")
        if self.lit is not None:
            parts.append(f"lit. {self.lit}")
        return " ".join(parts)


@dataclass(frozen=True)
class ReferenceMention:
    """Wystąpienie odwołania w tekście dokumentu (zakres znaków dokumentu, ``end`` wyłącznie)."""

    start: int
    end: int
    quote: str
    kind: MentionKind
    addresses: tuple[Address, ...] = ()
    negative: bool = False
    cue_start: int | None = None
    scope_cue: bool = False
    capped: bool = False

    @property
    def edge_kind(self) -> EdgeKind:
        if self.kind == "drawing":
            return "drawing"
        return "exception" if self.negative else "follow"

    @property
    def text_start(self) -> int:
        return self.cue_start if self.cue_start is not None else self.start


def _expand(raw: str | None, *, letters: bool) -> tuple[str, ...]:
    """Lista etykiet z zapisu ``1 i 2``, ``1, 2``, ``1–3``, ``b, c, d``; zakresy rozwijane."""
    if raw is None:
        return ()
    tokens = re.split(_LIST_SEP, raw.lower().strip())
    separators = re.findall(_LIST_SEP, raw.lower().strip())
    labels: list[str] = []
    for index, token in enumerate(tokens):
        token = token.strip()
        if not token:
            continue
        previous_sep = separators[index - 1].strip() if index > 0 and index - 1 < len(separators) else ""
        if previous_sep in {"-", "–", "—"} and labels:
            first, last = labels[-1], token
            if letters and len(first) == 1 and len(last) == 1 and first < last:
                labels.extend(chr(code) for code in range(ord(first) + 1, ord(last) + 1))
                continue
            if not letters and first.isdigit() and last.isdigit() and int(first) < int(last) <= int(first) + 20:
                labels.extend(str(number) for number in range(int(first) + 1, int(last) + 1))
                continue
        labels.append(token)
    return tuple(dict.fromkeys(labels))


def _is_external(text: str, start: int, end: int, has_paragraph: bool) -> bool:
    tail = re.split(r"[;:\n]", text[end : end + 70], maxsplit=1)[0]
    if _INTERNAL_AFTER.match(tail):
        return False
    if not has_paragraph and _ART_BEFORE.search(text[max(0, start - 60) : start]):
        return True
    return _EXTERNAL_AFTER.match(tail) is not None


def scan_references(text: str, start: int, end: int) -> list[ReferenceMention]:
    """Odwołania (adresy i rysunek) w ``text[start:end]``, rosnąco po pozycji; zakresy w układzie ``text``."""
    mentions: list[ReferenceMention] = []
    previous_negative_end: int | None = None
    for match in _CHAIN.finditer(text, start, end):
        if match.end() <= match.start():
            continue
        par, ust, pkt, lit = (match.group(name) for name in ("par", "ust", "pkt", "lit"))
        if not any((par, ust, pkt, lit)):
            continue
        quote = norm_text(match.group(0))
        if _is_external(text, match.start(), match.end(), par is not None):
            mentions.append(ReferenceMention(match.start(), match.end(), quote, "external"))
            previous_negative_end = None
            continue
        levels = [
            _expand(par, letters=False) or (None,),
            _expand(ust, letters=False) or (None,),
            _expand(pkt, letters=False) or (None,),
            _expand(lit, letters=True) or (None,),
        ]
        product = list(itertools.islice(itertools.product(*levels), MAX_ADDRESSES_PER_MENTION + 1))
        capped = len(product) > MAX_ADDRESSES_PER_MENTION
        addresses = tuple(Address(*item) for item in product[:MAX_ADDRESSES_PER_MENTION])
        before = text[max(start, match.start() - 70) : match.start()]
        negative_match = _NEGATIVE_BEFORE.search(before)
        negative = negative_match is not None
        cue_start = match.start() - (len(before) - negative_match.start()) if negative_match is not None else None
        if (
            not negative
            and previous_negative_end is not None
            and _CONJUNCTION_BEFORE.search(text[previous_negative_end : match.start()])
            and len(text[previous_negative_end : match.start()].strip()) <= 6
        ):
            negative = True
        scope = False
        if not negative:
            scope = _SCOPE_CUE_BEFORE.search(text[max(start, match.start() - 140) : match.start()]) is not None
        mentions.append(
            ReferenceMention(
                match.start(), match.end(), quote, "internal", addresses, negative, cue_start, scope, capped
            )
        )
        previous_negative_end = match.end() if negative else None
    for match in _DRAWING.finditer(text, start, end):
        if _DRAWING_NEGATION.search(text[max(start, match.start() - 40) : match.start()]):
            continue
        mentions.append(ReferenceMention(match.start(), match.end(), norm_text(match.group(0)), "drawing"))
    mentions.sort(key=lambda mention: (mention.start, mention.end))
    return mentions


def find_inline_exceptions(text: str, start: int, end: int) -> list[tuple[int, int, str]]:
    """Wyjątki bez adresu (``z wyjątkiem parkingów …``): zakres od zwrotu do końca zdania i cytat."""
    found: list[tuple[int, int, str]] = []
    for match in _INLINE_EXCEPTION.finditer(text, start, end):
        found.append((match.start(), match.end(), norm_text(match.group(0))))
    return found


@dataclass(frozen=True)
class Resolution:
    nodes: tuple[StructureNodeView, ...]
    status: Literal["ok", "not_found", "ambiguous"]


class ReferenceIndex:
    """Indeks adresów drzewa struktury jednego aktu."""

    def __init__(self, view: DocumentStructureView) -> None:
        self.view = view
        self._root = next((node for node in view.nodes if node.parent_id is None), None)
        self._paragraphs: dict[str, list[StructureNodeView]] = {}
        for node in view.nodes:
            if node.node_type == "paragraph":
                self._paragraphs.setdefault(normalize_label(node.label), []).append(node)
        self.paragraph_starts = frozenset(
            node.start for node in view.nodes if node.node_type == "paragraph"
        )
        self.masked: str | None = None

    # --- położenie -------------------------------------------------------------------------

    def owner(self, offset: int) -> StructureNodeView | None:
        """Najgłębszy węzeł strukturalny (bez fragmentów) zawierający ``offset``."""
        node = self._root
        if node is None or not node.start <= offset < node.end:
            return None
        while True:
            nxt = next(
                (
                    child
                    for child in self.view.children(node)
                    if child.start <= offset < child.end
                ),
                None,
            )
            if nxt is None:
                return node
            if nxt.node_type == "fragment":
                return node
            node = nxt

    def ancestors(self, node: StructureNodeView) -> list[StructureNodeView]:
        """Przodkowie od najbliższego, bez korzenia dokumentu."""
        chain: list[StructureNodeView] = []
        parent = self.view.parent(node)
        while parent is not None and parent.node_type != "document":
            chain.append(parent)
            parent = self.view.parent(parent)
        return chain

    def head_span(self, node: StructureNodeView) -> tuple[int, int]:
        """Własny tekst węzła: od początku do pierwszego dziecka strukturalnego (fragmenty wstępne wliczone)."""
        for child in self.view.children(node):
            if child.node_type != "fragment":
                return node.start, child.start
        return node.start, node.end

    def contains(self, outer: StructureNodeView, inner: StructureNodeView) -> bool:
        return outer.start <= inner.start and inner.end <= outer.end

    def paragraph_of(self, node: StructureNodeView) -> StructureNodeView | None:
        if node.node_type == "paragraph":
            return node
        return next((anc for anc in self.ancestors(node) if anc.node_type == "paragraph"), None)

    # --- rozwiązywanie adresów -------------------------------------------------------------

    def _child(self, node: StructureNodeView, node_type: str, label: str) -> list[StructureNodeView]:
        return [
            child
            for child in self.view.children(node)
            if child.node_type == node_type and normalize_label(child.label) == label
        ]

    def _descend(self, base: StructureNodeView, address: Address) -> Resolution:
        nodes = [base]
        for node_type, label in (("section", address.ust), ("point", address.pkt), ("letter", address.lit)):
            if label is None:
                continue
            found = [match for node in nodes for match in self._child(node, node_type, label)]
            if not found:
                return Resolution((), "not_found")
            nodes = found
        if len(nodes) != 1:
            return Resolution(tuple(nodes), "ambiguous")
        return Resolution((nodes[0],), "ok")

    def resolve(self, source: StructureNodeView, address: Address) -> Resolution:
        """Jednostka wskazana adresem z miejsca ``source``; adres względny dziedziczy poziomy po przodkach."""
        if address.paragraph is not None:
            candidates = self._paragraphs.get(address.paragraph, [])
            if not candidates:
                return Resolution((), "not_found")
            if len(candidates) > 1:
                # Numeracja § liczona od nowa w rozdziałach: przy kilku kandydatach liczy się ten sam rozdział.
                chapter = next((anc for anc in self.ancestors(source) if anc.node_type == "chapter"), None)
                same = [c for c in candidates if chapter is not None and self.contains(chapter, c)]
                if len(same) != 1:
                    return Resolution(tuple(candidates), "ambiguous")
                candidates = same
            return self._descend(candidates[0], address)
        chain = [source, *self.ancestors(source)]
        wanted: tuple[str, ...]
        if address.ust is not None:
            wanted = ("paragraph",)
        elif address.pkt is not None:
            wanted = ("section", "paragraph")
        else:
            wanted = ("point", "section", "paragraph")
        for node_type in wanted:
            for node in chain:
                if node.node_type != node_type:
                    continue
                resolution = self._descend(node, address)
                if resolution.status != "not_found":
                    return resolution
                break
        return Resolution((), "not_found")


@dataclass(frozen=True)
class ResolvedReference:
    """Krawędź grafu: odwołanie w ``owner`` do ``targets`` (albo rysunku) z wynikiem rozwiązania."""

    mention: ReferenceMention
    owner: StructureNodeView
    kind: EdgeKind
    address: Address | None
    outcome: str
    targets: tuple[StructureNodeView, ...]
    depth: int
    parent: ResolvedReference | None = None

    @property
    def chain(self) -> tuple[ResolvedReference, ...]:
        hops: list[ResolvedReference] = []
        node: ResolvedReference | None = self
        while node is not None:
            hops.append(node)
            node = node.parent
        return tuple(reversed(hops))


@dataclass
class ReferenceGraph:
    """Krawędzie odwołań sekcji strefy rozwinięte do głębokości ``MAX_REFERENCE_DEPTH``."""

    edges: list[ResolvedReference] = field(default_factory=list)
    external_ignored: int = 0

    def internal(self) -> list[ResolvedReference]:
        return [edge for edge in self.edges if edge.kind != "drawing"]


def _in_spans(node: StructureNodeView, spans: Sequence[tuple[int, int]]) -> bool:
    return any(start <= node.start and node.end <= end for start, end in spans)


def _cycle(index: ReferenceIndex, target: StructureNodeView, chain: Iterable[ResolvedReference], owner: StructureNodeView) -> bool:
    if target.node_id == owner.node_id or index.contains(target, owner):
        return True
    for hop in chain:
        if index.contains(target, hop.owner) or any(t.node_id == target.node_id for t in hop.targets):
            return True
    return False


def build_graph(index: ReferenceIndex, section_spans: Sequence[tuple[int, int]]) -> ReferenceGraph:
    """Odwołania z zakresów sekcji strefy i ich rozwinięcie (głębokość ≤ 2, bez pętli).

    ``section_spans`` — zakresy dokumentu należące do sekcji strefy; cel leżący w całości w sekcji nie jest
    rozwijany ponownie (jego odwołania są już krawędziami głębokości 1).
    """
    graph = ReferenceGraph()
    view = index.view
    expansions = 0
    scanned_targets: set[str] = set()
    seen_edges: set[tuple[int, int, int, str]] = set()

    def resolve_mention(
        mention: ReferenceMention,
        owner: StructureNodeView,
        depth: int,
        parent: ResolvedReference | None,
        local_spans: Sequence[tuple[int, int]],
    ) -> list[ResolvedReference]:
        nonlocal expansions
        edges: list[ResolvedReference] = []
        if mention.kind == "drawing":
            key = (mention.start, mention.end, depth, "")
            if key in seen_edges:
                return []
            seen_edges.add(key)
            return [ResolvedReference(mention, owner, "drawing", None, OUTCOME_DRAWING, (), depth, parent)]
        for address in mention.addresses:
            key = (mention.start, mention.end, depth, address.render())
            if key in seen_edges:
                continue
            seen_edges.add(key)
            if depth > MAX_REFERENCE_DEPTH:
                edges.append(ResolvedReference(mention, owner, mention.edge_kind, address, OUTCOME_DEPTH, (), depth, parent))
                continue
            if mention.capped or expansions >= MAX_EXPANSIONS_PER_ZONE:
                edges.append(ResolvedReference(mention, owner, mention.edge_kind, address, OUTCOME_LIMIT, (), depth, parent))
                continue
            resolution = index.resolve(owner, address)
            if resolution.status != "ok":
                outcome = OUTCOME_AMBIGUOUS if resolution.status == "ambiguous" else OUTCOME_NOT_FOUND
                edges.append(ResolvedReference(mention, owner, mention.edge_kind, address, outcome, (), depth, parent))
                continue
            target = resolution.nodes[0]
            candidate = ResolvedReference(mention, owner, mention.edge_kind, address, OUTCOME_FOLLOWED, (target,), depth, parent)
            if _cycle(index, target, (parent.chain if parent is not None else ()), owner):
                edges.append(
                    ResolvedReference(mention, owner, mention.edge_kind, address, OUTCOME_CYCLE, (target,), depth, parent)
                )
                continue
            expansions += 1
            edges.append(candidate)
        return edges

    def walk(spans: Sequence[tuple[int, int]], depth: int, parent: ResolvedReference | None) -> None:
        for low, high in spans:
            for mention in scan_references(view.text, low, high):
                if mention.kind == "external":
                    graph.external_ignored += 1
                    continue
                # Znacznik własnego paragrafu (``§ 58.`` na początku sekcji) to nagłówek, nie odwołanie.
                if mention.kind == "internal" and mention.start in index.paragraph_starts:
                    continue
                owner = index.owner(mention.start)
                if owner is None:
                    continue
                for edge in resolve_mention(mention, owner, depth, parent, spans):
                    graph.edges.append(edge)
                    if edge.outcome != OUTCOME_FOLLOWED or depth > MAX_REFERENCE_DEPTH:
                        continue
                    target = edge.targets[0]
                    if _in_spans(target, section_spans) or target.node_id in scanned_targets:
                        continue
                    scanned_targets.add(target.node_id)
                    walk(((target.start, target.end),), depth + 1, edge)

    walk(tuple(section_spans), 1, None)
    return graph
