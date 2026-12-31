"""Resolver zakresu strefy: bloki tekstu planu dla symboli, z jawną strategią (PV3-06).

Przypisuje parametry do strefy na poziomie BLOKU drzewa struktury, a nie paragrafu, i nigdy
nie skleja niepowiązanych fragmentów. Każdy blok niesie rodzaj zakresu (``scope_kind``),
strategię 0–6, uzasadnienie, strony i zakres znaków, więc wartość z bloku ma prawdziwe
źródło.

Strategie (numeracja z Task 20.6):

1. osobny § (ustęp) na strefę: węzeł wprowadzający jeden symbol;
2. wspólny § dla listy lub zakresu symboli;
3. numerowane podpunkty „N) dla terenu X:”;
4. wartości przypisane symbolom listą w akapicie: z listy „w terenie X – …” bierzemy
   pozycje dotyczące symbolu (bramkowanie po symbolu), pozycję „w pozostałych terenach”
   jako klauzulę resztową tylko wtedy, gdy symbol nie występuje wprost w liście, a pozycje
   „w strefie …” (zależne od rysunku) jako zakres nierozstrzygnięty;
5. klauzula ogólna: lista poza sekcją strefy, w której symbol jest wymieniony (wartość
   ``general_clause``, nigdy mieszana z sekcją strefy);
6. tabela: sekcja wprowadzająca symbol zawiera wiersze tabeli (``table_row``);
Do strategii 5 należą też wiersze „wartość → lista stref” (``150 m2 dla terenów oznaczonych symbolami 1U-3U, C,``)
pod zdaniem zakończonym dwukropkiem: wiersz musi składać się wyłącznie z wartości, adresu i symboli, a strefa dostaje
tylko wiersz, który ją wymienia. Układ z opisem terenów przed symbolami („w Terenach zabudowy … - 2QE - 5QE: 650 m² -
dla zabudowy …;”) przyjmuje po wartości wyłącznie dopisek o rodzaju zabudowy; dopisek staje się warunkiem wartości.
Strategia 5 obejmuje też ustęp z jedną wartością w „§”, który wyznacza kilka rodzajów terenów („Wyznacza się Tereny …,
z podziałem na:”): dotyczy każdej strefy wyznaczonej w tym „§”, o ile strefa nie ma tego parametru skądinąd.
0. zapas: cały paragraf, gdy nic z powyższego nie rozpoznano — z niską pewnością,
   ostrzeżeniem ``ZONE_SCOPE_AMBIGUOUS`` i ręczną weryfikacją.

Reguły rozstrzygające: sekcja wprowadzająca KILKA symboli jest ``zone_section`` tylko
wtedy, gdy symbol nie ma własnej, jednosymbolowej sekcji (inaczej to ``general_clause``).

Symbol z mapy jest dopasowywany do symbolu W DOKUMENCIE przez słownik aktu (MP-04,
``ZoneSymbolDictionary``): wprost (odstępy tolerowane), a potem — tylko gdy to wskazuje
DOKŁADNIE JEDEN symbol dokumentu — z różnicą w kropkach (``ZONE_SYMBOL_NEAR_MATCH``) albo z pomyłką
OCR z klas I/1/l, O/0, S/5, B/8 (``ZONE_SYMBOL_OCR_MATCH``, tylko dla tekstu z OCR, z karą pewności).
Gdy pasuje kilka symboli dokumentu, symbol jest nierozstrzygnięty (``ZONE_SYMBOL_AMBIGUOUS``): bez bloków,
bez wartości. Bez rozmytego dopasowania poza tymi klasami (ADR-021).

Symbol zapisany bez jednej kropki na styku cyfry i litery (``6.8MW/U`` przy strefie ``6.8.MW/U``), który sam nie jest
wprowadzany jako strefa i występuje wyłącznie w sekcji tej jednej strefy, jest jej literówką (``ScopeResolution.aliases``).

Strategia tekstu ciągłego: gdy struktura dokumentu nie rozpoznała żadnego ustępu wprowadzającego
strefę (typowo skan, w którym OCR zamienił „§” na „$”), sekcją strefy jest tekst od zdania
wprowadzającego („Dla terenu …, oznaczonego symbolem X, ustala się:”) do następnego zdania wprowadzającego
inną strefę ze słownika — z niższą pewnością niż sekcja ze struktury.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from app.modules.planning.domain.zone_blocks import (
    ZONE_SCOPE_AMBIGUOUS,
    DocumentStructureView,
    ScopeKind,
    StructureNodeView,
    ZoneBlock,
    block_from_span,
)
from app.shared.zone_symbol import (
    SymbolLookup,
    ZoneSymbolDictionary,
    expand_symbol_list,
    expand_symbol_range,
    find_zone_symbol_mentions,
    find_zone_symbol_range_mentions,
    is_zone_symbol_token,
    zone_symbol_loose_key,
    zone_symbol_ocr_key,
    split_symbol_range_token,
    same_case_if_required,
    zone_symbol_text_pattern,
    fold_symbol_case,
    zone_symbol_exact_key,
)

ZONE_SECTION_NOT_FOUND: Final[str] = "ZONE_SECTION_NOT_FOUND"
ZONE_SYMBOL_OCR_MATCH: Final[str] = "ZONE_SYMBOL_OCR_MATCH"
ZONE_SYMBOL_NEAR_MATCH: Final[str] = "ZONE_SYMBOL_NEAR_MATCH"
ZONE_SYMBOL_AMBIGUOUS: Final[str] = "ZONE_SYMBOL_AMBIGUOUS"
ZONE_SCOPE_MULTIPLE_SECTIONS: Final[str] = "ZONE_SCOPE_MULTIPLE_SECTIONS"
ZONE_LIST_ROW_UNRESOLVED: Final[str] = "ZONE_LIST_ROW_UNRESOLVED"
OCR_CONFIDENCE_FACTOR: Final[float] = 0.75
NEAR_CONFIDENCE_FACTOR: Final[float] = 0.9
FLAT_SECTION_CONFIDENCE: Final[float] = 0.7
FLAT_SHARED_SECTION_CONFIDENCE: Final[float] = 0.6

_ITEM_TYPES: Final[frozenset[str]] = frozenset({"dash", "letter", "point", "html_list_item", "table_row", "section"})
_CONTAINER_TYPES: Final[tuple[str, ...]] = ("paragraph", "section", "chapter")
_LEAD_LIMIT: Final[int] = 500
_MARKER_PREFIX: Final[re.Pattern[str]] = re.compile(
    r"^\s*(?:(?:§\s*\d+\w*\.?|\d+\w*[.)]|[a-ząćęłńóśźż]\)|[–—-])\s*)+"
)
_INTRO_START: Final[re.Pattern[str]] = re.compile(
    r"^(?:ustalenia\s+(?:szczegółow\w+\s+)?)?(?:dla\s+(?:wszystkich\s+)?(?:teren\w*|obszar\w*|stref\w*|jednostk\w*)"
    r"|w\s+zakresie\b[^:.]{0,240}?\bteren\w*|na\s+teren\w*|teren\w*|obszar\w*|stref[ay]\b"
    r"|(?:ustala|wyznacza|określa)\s+się\b[^:.]{0,300}?\b(?:teren|obszar)\w*)",
    re.IGNORECASE,
)
_SYMBOL_LIKE: Final[str] = (
    r"(?<![\w.])(?=[0-9A-Za-zĄ-ż._/\-]*[A-ZĄĆĘŁŃÓŚŹŻ])(?:[0-9A-ZĄĆĘŁŃÓŚŹŻ][0-9A-Za-ząćęłńóśźż]*"
    r"(?:[._/\-][0-9A-Za-ząćęłńóśźż]+)*(?:,[0-9A-ZĄĆĘŁŃÓŚŹŻ][0-9A-Za-ząćęłńóśźż]*)*)"
)
_SYMBOL_LIKE_RE: Final[re.Pattern[str]] = re.compile(_SYMBOL_LIKE)
_INTRO_END: Final[re.Pattern[str]] = re.compile(
    r":|\b(?:ustala\w*|obowiązuj\w*|przeznacza\w*|przeznaczen\w*|dopuszcza\w*|wprowadza\w*|znajduj\w*|wskazuje\w*)\b"
    r"|\.\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])"
)
# „Wyznacza się teren … oznaczony na rysunku planu symbolem 1MN.” — ustęp składa się z jednego zdania wyznaczającego
# strefę, a jego treścią są kolejne ustępy. Samo „Ustala się … dla terenów 1Up i 2Up.” to odwołanie, nie wprowadzenie.
_DESIGNATION_START: Final[re.Pattern[str]] = re.compile(r"^(?:wyznacza|określa)\s+się\b", re.IGNORECASE)
_LIST_SPLIT: Final[re.Pattern[str]] = re.compile(r"\s*(?:,\s+|[:;–—]|\si\s|\soraz\s)\s*")
_BARE_SYMBOL: Final[re.Pattern[str]] = re.compile(r"[0-9A-ZĄĆĘŁŃÓŚŹŻ][0-9A-Za-ząćęłńóśźż._/()+\-]{0,24}")
_SYMBOL_KEYWORD: Final[re.Pattern[str]] = re.compile(r"\b(?:symbol\w*|oznaczon\w*|wyznaczon\w*)", re.IGNORECASE)
_RANGE: Final[re.Pattern[str]] = re.compile(r"\S\s*[–—]\s*\S|\S\s+-\s+\S")
_SEPARATOR: Final[str] = r"(?:\s+[–—-](?=\s)|\s*[–—](?=\s)|\s*:(?=\s|$))"
_KEYED_BY_TERRAIN: Final[re.Pattern[str]] = re.compile(
    rf"^(?:w|dla|na)\s+(?:terenie|terenach|terenu|terenów|obszarze|obszarach)\s*:?\s*(?P<key>.+?){_SEPARATOR}", re.IGNORECASE | re.DOTALL
)
_KEYED_BARE: Final[re.Pattern[str]] = re.compile(
    rf"^(?P<key>{_SYMBOL_LIKE}(?:\s*(?:,|i|oraz)\s*{_SYMBOL_LIKE})*){_SEPARATOR}"
)
_KEYED_RESIDUAL: Final[re.Pattern[str]] = re.compile(
    r"^(?:w|dla|na)\s+pozosta\w+\s+(?:terenach|terenów|terenie|terenu|obszarach|obszarze|strefach|zakresie)\b", re.IGNORECASE
)
_KEYED_ZONE_AREA: Final[re.Pattern[str]] = re.compile(r"^(?:w|dla)\s+(?:strefie|strefach)\b", re.IGNORECASE)
# Nagłówek listy, której pozycje dotyczą stref wyznaczonych NA RYSUNKU („wprowadza się strefy zwiększonego udziału …
# oznaczone na rysunku planu, dla których ustala się:”): wartości z jej pozycji zależą od rysunku, nie od symbolu terenu.
_ZONE_AREA_HEADER: Final[re.Pattern[str]] = re.compile(
    r"^(?:(?:wprowadza|wyznacza|ustala|określa)\s+się\s+|dla\s+|w\s+)stref\w*\b(?P<rest>[^:;]{0,240}?)"
    r"\boznaczon\w*\s+na\s+rysunku\s+planu[^:;]{0,160}:",
    re.IGNORECASE,
)
_KEY_RANGE: Final[re.Pattern[str]] = re.compile(
    r"^(?:od\s+)?(?P<a>\S+)\s+(?:do|[–—-])\s+(?P<b>\S+)$", re.IGNORECASE
)
_KEY_SPLIT: Final[re.Pattern[str]] = re.compile(r"\s*(?:,\s+|;|\si\s|\soraz\s)\s*")
# Wiersz listy z wartością PRZED adresem („᠆ 15 m2 dla terenów oznaczonych symbolami 1T-2T, W,”). Znacznik wiersza
# (myślnik, „a)”, „1)”) stoi na początku wiersza tekstu; „᠆” nie jest znacznikiem drzewa struktury, stąd własny wzorzec.
_ROW_MARKER_TEXT: Final[str] = r"(?:[᠆•–—-]|[a-ząćęłńóśźż]\)|\d+[a-z]?\))"
_ROW_MARKER: Final[re.Pattern[str]] = re.compile(rf"^[ \t]*{_ROW_MARKER_TEXT}\s+", re.MULTILINE)
_ROW_VALUE: Final[str] = r"\d+(?:[ \xa0]\d{3})*(?:,\d+)?\s*(?:m\s?2|m²|m|%)(?![\w²])"
_ROW_VALUE_RE: Final[re.Pattern[str]] = re.compile(_ROW_VALUE)
_VALUE_ROW: Final[re.Pattern[str]] = re.compile(
    rf"{_ROW_VALUE}\s+(?:dla|w|na)\s+teren(?:ów|ach|ie|u)"
    r"(?:\s+oznaczon\w*(?:\s+na\s+rysunku(?:\s+planu)?)?)?(?:\s+symbol(?:ami|em))?\s*:?\s+"
    r"(?P<list>[^;:]{1,600}?)"
    rf"(?:[;.](?=\s|$)|,?(?=\s*\n\s*(?:{_ROW_MARKER_TEXT}|§|\d+\.\s))|,?(?=\s*$))"
)
# Wiersz z opisem terenów przed symbolami: „w Terenach zabudowy … - 1QE - 3QE: 650 m² - dla zabudowy …;”. Po wartości
# wolno stać tylko dopisek o rodzaju zabudowy (staje się warunkiem); inny dopisek, wyjątek albo liczba odrzucają wiersz.
_ROW_BUILDING_KIND: Final[str] = (
    r"(?:jednorodzinn\w*|wielorodzinn\w*|wolnostoją\w*|bliźniacz\w*|szeregow\w*|mieszkaniow\w*|usługow\w*|"
    r"zagrodow\w*|letniskow\w*)"
)
_ROW_REMARK: Final[str] = (
    rf"dla\s+(?:zabudowy|budynków)(?:(?:\s*,\s*|\s+)(?:(?:i|oraz|lub)\s+)?{_ROW_BUILDING_KIND})+"
)
_TERRAIN_ROW: Final[re.Pattern[str]] = re.compile(
    r"(?i:w\s+teren(?:ie|ach))\s+(?P<desc>[a-ząćęłńóśźż]+(?:\s+[a-ząćęłńóśźż]+){0,9})\s+[–—-]\s+"
    rf"(?P<list>[^;:]{{1,300}}?)\s*:\s+{_ROW_VALUE}(?:\s+[–—-]\s+(?P<remark>{_ROW_REMARK}))?[;.](?=\s|$)"
)
# Opis terenów zawężony położeniem, wyjątkiem albo resztą nie jest samym nazwaniem przeznaczenia.
_TERRAIN_ROW_LIMITS: Final[re.Pattern[str]] = re.compile(
    r"\b(?:stref\w*|pozostał\w*|poza|bez|nie\w*|wyjątk\w*|oprócz|sąsied\w*|przyleg\w*|przy|od|do|wzdłuż|położon\w*)\b"
)
# „§” wyznaczający kilka rodzajów terenów i jego ustęp złożony z jednej wartości dla całego „§”.
_GROUP_DESIGNATION: Final[re.Pattern[str]] = re.compile(r"^wyznacza\s+się\s+tereny\b[^:.]{0,200}?,\s+z\s+podziałem\s+na\s*:", re.IGNORECASE)
_GROUP_SYMBOLS: Final[re.Pattern[str]] = re.compile(r"\boznaczon\w*\s+symbol(?:em|ami)\s+", re.IGNORECASE)
_GROUP_VALUE: Final[re.Pattern[str]] = re.compile(
    r"w\s+zakresie\s+kształtowania\s+zabudowy\s+i\s+zagospodarowania\s+terenu,?\s+ustala\s+się\s+"
    rf"(?:maksymaln|minimaln)\w+\s+[a-ząćęłńóśźż]+(?:\s+[a-ząćęłńóśźż]+){{0,4}}\s*:\s*{_ROW_VALUE}\s*\.",
    re.IGNORECASE,
)
VALUE_ROW_REASON: Final[str] = "klauzula ogólna: wiersz listy „wartość dla terenów …” wymienia symbol"
GROUP_PARAGRAPH_REASON: Final[str] = "ustęp z jedną wartością w „§” wyznaczającym kilka rodzajów terenów, w tym tę strefę"
_ROW_LIST_SPLIT: Final[re.Pattern[str]] = re.compile(r"\s*(?:,|\si\s|\soraz\s)\s*")
_ROW_SPACED_RANGE: Final[re.Pattern[str]] = re.compile(r"^(?P<a>\S+)\s+[–—-]\s+(?P<b>\S+)$")
_ROW_HEAD_LIMIT: Final[int] = 300
# Początek zdania wprowadzającego w tekście ciągłym: po końcu zdania, wierszu albo znaczniku § (OCR czyta go także jako „$”).
_CLAUSE_START: Final[re.Pattern[str]] = re.compile(r"(?:[.;:]\s+|\n+|[§$]\s*\d+\w*\.\s*)")


@dataclass(frozen=True)
class ScopeResolution:
    """Bloki dla wszystkich żądanych symboli, w kolejności deterministycznej."""

    blocks: tuple[ZoneBlock, ...]
    symbol_blocks: tuple[tuple[str, tuple[str, ...]], ...]
    warnings: tuple[tuple[str, tuple[str, ...]], ...]
    # (żądany symbol, strefa dokumentu, której jest literówką, jej bloki)
    aliases: tuple[tuple[str, str, "ScopeResolution"], ...] = ()
    # (początek wiersza, koniec wiersza, początek dopisku, koniec dopisku) w tekście dokumentu
    row_remarks: tuple[tuple[int, int, int, int], ...] = ()

    def blocks_for(self, symbol: str) -> tuple[ZoneBlock, ...]:
        ids = dict(self.symbol_blocks).get(symbol, ())
        by_id = {block.block_id: block for block in self.blocks}
        return tuple(by_id[block_id] for block_id in ids)

    def warnings_for(self, symbol: str) -> tuple[str, ...]:
        return dict(self.warnings).get(symbol, ())


@dataclass(frozen=True)
class _Piece:
    node: StructureNodeView
    segments: tuple[tuple[int, int], ...]
    scope_kind: ScopeKind
    strategy: int
    reason: str
    confidence: float
    warnings: tuple[str, ...] = ()
    node_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Intro:
    """Węzeł wprowadzający strefę wraz z zakresem (ciąg ustępów do następnego wprowadzenia)."""

    node: StructureNodeView
    start: int
    end: int
    shared: bool
    node_ids: tuple[str, ...]


@dataclass(frozen=True)
class _Key:
    kind: str  # symbols | residual | zone_area
    tokens: tuple[str, ...] = ()


def _row_symbols(listed: str) -> tuple[str, ...] | None:
    """Symbole z wiersza „wartość dla terenów …” po rozwinięciu zakresów; ``None``, gdy lista ma coś poza symbolami."""
    symbols: list[str] = []
    # Zakres przełamany na końcu wiersza („1PU-\n6PU”) to jeden token.
    for part in _ROW_LIST_SPLIT.split(re.sub(r"(?<=\S[-–—])\s*\n\s*", "", listed.strip())):
        part = " ".join(part.split())
        spaced = _ROW_SPACED_RANGE.match(part)
        pair = (spaced["a"], spaced["b"]) if spaced else split_symbol_range_token(part)
        tokens = list(pair) if pair else [part]
        # Symbol jednoliterowy („W”, „C”) przyjmujemy tylko wielką literą; inny token musi mieć wielką literę.
        if not all(t.isalpha() and t.isupper() if len(t) == 1 else is_zone_symbol_token(t) and any(ch.isupper() for ch in t) for t in tokens):
            return None
        expanded = expand_symbol_range(*pair) if pair else None
        if spaced and expanded is None:
            return None
        symbols.extend(expanded or [part])
    return tuple(symbols)


class _Resolver:
    def __init__(self, view: DocumentStructureView, *, ocr_confusions: bool = True) -> None:
        self.view = view
        self.ocr_confusions = ocr_confusions
        self._dictionary: ZoneSymbolDictionary | None = None
        self._flat_headings: tuple[int, ...] | None = None
        self._value_rows: tuple[tuple[StructureNodeView, int, int, tuple[str, ...]], ...] | None = None
        self.row_remarks: list[tuple[int, int, int, int]] = []
        self._group_values: tuple[tuple[StructureNodeView, tuple[str, ...]], ...] | None = None

    # --- węzły ----------------------------------------------------------------------------

    def deepest(self, offset: int) -> StructureNodeView:
        best = self.view.nodes[0]
        for node in self.view.nodes:
            if node.start <= offset < node.end and node.depth >= best.depth:
                best = node
        return best

    def owner(self, offset: int) -> StructureNodeView:
        node = self.deepest(offset)
        while node.node_type == "fragment" and node.parent_id is not None:
            node = self.view.node(node.parent_id)
        return node

    def head_span(self, node: StructureNodeView) -> tuple[int, int]:
        """Tekst własny węzła: wstęp przed pierwszym dzieckiem albo cały liść."""
        if not node.children:
            return node.start, node.end
        first = self.view.node(node.children[0])
        if first.node_type == "fragment":
            return first.start, first.end
        return node.start, first.start

    def lead(self, node: StructureNodeView) -> tuple[int, str]:
        """Początek wstępu bez numeracji i jego tekst (do ``_LEAD_LIMIT`` znaków)."""
        start, end = self.head_span(node)
        text = self.view.text[start : min(end, start + _LEAD_LIMIT)]
        prefix = _MARKER_PREFIX.match(text)
        cut = prefix.end() if prefix else 0
        return start + cut, text[cut:]

    def items_of(self, node: StructureNodeView) -> list[StructureNodeView]:
        return [self.view.node(child) for child in node.children if self.view.node(child).node_type in _ITEM_TYPES]

    def contains_node(self, outer: StructureNodeView, inner: StructureNodeView) -> bool:
        return outer.start <= inner.start and inner.end <= outer.end

    def descendants(self, node: StructureNodeView) -> list[StructureNodeView]:
        return [n for n in self.view.nodes if n.node_id != node.node_id and self.contains_node(node, n)]

    # --- wprowadzenie strefy ---------------------------------------------------------------

    @staticmethod
    def symbol_like(token: str) -> bool:
        """Token wygląda na symbol strefy: ma cyfrę albo co najmniej dwie wielkie litery."""
        return any(ch.isdigit() for ch in token) or sum(ch.isupper() for ch in token) >= 2

    @staticmethod
    def intro_end(lead: str, start: int = 0) -> int | None:
        """Gdzie kończy się zdanie wprowadzające strefę (od ``start``); ``None`` — to wyliczenie, nie wprowadzenie."""
        found = _INTRO_END.search(lead, start)
        if found is not None:
            return found.start()
        stripped = lead.rstrip()
        if _DESIGNATION_START.match(lead) and stripped.endswith(".") and len(stripped) - 1 >= start:
            return len(stripped) - 1
        return None

    def is_intro(self, node: StructureNodeView, mention: tuple[int, int]) -> tuple[bool, list[str], bool]:
        """Czy wzmianka jest we wstępie węzła wprowadzającym strefę: (tak/nie, symbole, wspólny).

        Wstęp zaczyna się od frazy o terenie (``Dla terenu…``, ``Teren oznaczony…``), a
        wzmianka leży przed końcem zdania wprowadzającego (``:``, ``ustala się``, ``obowiązują``).
        Symbole wspólne to kolejne symbole albo zakres od frazy „symbolem/symbolami” do końca zdania.
        """
        lead_start, lead = self.lead(node)
        return self.intro_in_lead(lead_start, lead, mention)

    def intro_in_lead(self, lead_start: int, lead: str, mention: tuple[int, int]) -> tuple[bool, list[str], bool]:
        """``is_intro`` dla zdania ``lead`` zaczynającego się w dokumencie na ``lead_start`` (także tekst ciągły)."""
        if not _INTRO_START.match(lead):
            return False, [], False
        rel = mention[0] - lead_start
        if not 0 <= rel < len(lead):
            return False, [], False
        end = self.intro_end(lead, mention[1] - lead_start)
        if end is None:  # „teren X, dla terenu … symbolem Y;” to wyliczenie, nie wprowadzenie sekcji
            return False, [], False
        region = lead[:end]
        keyword = None
        for found in _SYMBOL_KEYWORD.finditer(region):  # ostatnie słowo przed symbolem: „oznaczone symbolami …”
            if found.start() > rel:
                break
            keyword = found
        if keyword is not None:
            # po „symbolem/symbolami” lista: krótkie człony rozdzielone przecinkiem, „i”, „oraz”, dwukropkiem
            zone = region[keyword.end() :]
            parts = (part.strip() for part in _LIST_SPLIT.split(zone))
            tokens = [part for part in parts if _BARE_SYMBOL.fullmatch(part)]
            zone = region[keyword.start() :]
        else:
            zone = region
            tokens = [t.rstrip(".,;") for t in _SYMBOL_LIKE_RE.findall(zone) if self.symbol_like(t.rstrip(".,;"))]
        tokens.append(self.view.text[mention[0] : mention[1]])
        unique = list(dict.fromkeys(" ".join(token.split()).casefold() for token in tokens))
        shared = len(unique) >= 2 or bool(_RANGE.search(zone))
        return True, unique, shared

    def climb(self, node: StructureNodeView) -> StructureNodeView:
        """Jeśli wstęp rodzica to tylko numer, a węzeł jest pierwszym dzieckiem — strefą jest rodzic."""
        current = node
        while current.parent_id is not None:
            parent = self.view.node(current.parent_id)
            if parent.node_type not in {"paragraph", "section"}:
                break
            kids = self.view.children(parent)
            content = [k for k in kids if not (k.node_type == "fragment" and not self.view.text_of(k).strip())]
            head_text = ""
            if kids and kids[0].node_type == "fragment":
                head_text = _MARKER_PREFIX.sub("", self.view.text_of(kids[0])).strip()
            first_item = next((k for k in content if k.node_type != "fragment"), None)
            if head_text or first_item is None or first_item.node_id != current.node_id:
                break
            current = parent
        return current

    def introduces_zone(self, node: StructureNodeView) -> bool:
        """Czy wstęp węzła wprowadza jakąkolwiek strefę (fraza o terenie, symbol, koniec zdania)."""
        _, lead = self.lead(node)
        match = _INTRO_START.match(lead)
        end = self.intro_end(lead) if match else None
        return bool(match and end is not None and any(self.symbol_like(t) for t in _SYMBOL_LIKE_RE.findall(lead[:end])))

    def extend_run(self, node: StructureNodeView) -> tuple[int, tuple[str, ...]]:
        """Ustępy bezpośrednio pod rozdziałem: zakres sięga do następnego wprowadzenia innej strefy.

        W planach bez paragrafów (``Rozdział → 1. 2. 3.``) strefie należą kolejne ustępy aż do
        ustępu wprowadzającego inną strefę (albo do końca rozdziału).
        """
        if node.node_type != "section" or node.parent_id is None:
            return node.end, (node.node_id,)
        parent = self.view.node(node.parent_id)
        if parent.node_type != "chapter":
            return node.end, (node.node_id,)
        siblings = [k for k in self.view.children(parent) if k.node_type != "fragment"]
        position = next(i for i, k in enumerate(siblings) if k.node_id == node.node_id)
        end, ids = node.end, [node.node_id]
        for sibling in siblings[position + 1 :]:
            if sibling.node_type != "section" or self.introduces_zone(sibling) or sibling.label == "1":
                break
            end = sibling.end
            ids.append(sibling.node_id)
        return end, tuple(ids)

    # --- listy bramkowane po symbolu ---------------------------------------------------------

    def item_key(self, item: StructureNodeView) -> _Key | None:
        _, lead = self.lead(item)
        lead = lead.lstrip()
        if _KEYED_RESIDUAL.match(lead):
            return _Key("residual")
        if _KEYED_ZONE_AREA.match(lead):
            return _Key("zone_area")
        match = _KEYED_BY_TERRAIN.match(lead) or _KEYED_BARE.match(lead)
        if match is None:
            return None
        tokens = tuple(token.strip(" .") for token in _KEY_SPLIT.split(match.group("key")) if token.strip(" ."))
        return _Key("symbols", tokens) if tokens else None

    @staticmethod
    def key_forms(key: _Key) -> list[str]:
        """Zapisy symboli klucza pozycji: tokeny oraz symbole rozwiniętych zakresów („od 1.4.MW/U do 1.9.MW/U”)."""
        forms: list[str] = []
        for token in key.tokens:
            forms.append(token)
            if _KEY_RANGE.match(token.strip()) is not None:
                forms.extend(expand_symbol_list(token.strip()))
        return forms

    @staticmethod
    def key_complete(key: _Key) -> bool:
        """Czy każdy token klucza to symbol albo zakres, który da się rozwinąć (inaczej zbioru wiersza nie znamy)."""
        for token in key.tokens:
            token = token.strip()
            ranged = _KEY_RANGE.match(token)
            if ranged is not None and is_zone_symbol_token(ranged["a"]) and is_zone_symbol_token(ranged["b"]):
                if expand_symbol_range(ranged["a"], ranged["b"]) is None:
                    return False
            elif not is_zone_symbol_token(token):
                return False
        return True

    def names(self, key: _Key, symbol: str) -> bool:
        pattern = re.compile(zone_symbol_text_pattern(symbol, with_boundaries=False), re.IGNORECASE)
        return any(
            pattern.fullmatch(" ".join(form.split())) and same_case_if_required(form, symbol) for form in self.key_forms(key)
        )

    def names_loosely(self, key: _Key, symbol: str) -> bool:
        """Symbol w pozycji listy różni się od żądanego tylko kropkami/odstępami (literówka w planie).

        Ta sama normalizacja co krok ``near`` słownika (``zone_symbol_loose_key``): jedna reguła zamiast dwóch.
        """
        wanted = zone_symbol_loose_key(symbol)
        return any(zone_symbol_loose_key(form) == wanted for form in self.key_forms(key)) and not self.names(key, symbol)

    def row_status(self, key: _Key, symbol: str) -> str:
        """Stosunek wiersza listy do symbolu: ``named`` | ``loose`` | ``other`` | ``unresolved_symbols`` | ``unresolved_words``.

        MP-09: gdy nie da się rozstrzygnąć, czy wiersz dotyczy symbolu, „pozostałe tereny” nie są zgadywane.
        ``unresolved_symbols``: wiersz nie nazywa symbolu, ale ma zapis, którego nie da się porównać ze słownikiem
        (token niebędący symbolem obok symboli, zakres bez rozwinięcia) albo zapis równy symbolowi dopiero po klasach
        pomyłek OCR (tylko tekst z OCR). ``unresolved_words``: klucz wiersza to opis terenu bez symboli
        („w terenach zabudowy usługowej – …”) — nie przypisujemy go nikomu, ale zbioru resztowego też nie znamy.
        """
        if self.names(key, symbol):
            return "named"
        if self.names_loosely(key, symbol):
            return "loose"
        if not self.key_complete(key):
            readable = any(
                is_zone_symbol_token(token.strip()) or _KEY_RANGE.match(token.strip()) is not None for token in key.tokens
            )
            return "unresolved_symbols" if readable else "unresolved_words"
        if self.ocr_confusions:
            wanted = zone_symbol_ocr_key(symbol)
            if any(zone_symbol_ocr_key(form) == wanted for form in self.key_forms(key)):
                return "unresolved_symbols"
        return "other"

    @property
    def dictionary(self) -> ZoneSymbolDictionary:
        """Słownik symboli aktu: z tekstu dokumentu oraz z kluczy pozycji list („w terenie X – …”)."""
        if self._dictionary is None:
            keyed = [
                token
                for _holder, items in self.gated_lists(None)
                for _item, key in items
                if key is not None and key.kind == "symbols"
                for token in key.tokens
                if is_zone_symbol_token(token)
            ]
            self._dictionary = ZoneSymbolDictionary.from_text(self.view.text).with_symbols(keyed)
        return self._dictionary

    # --- dopasowanie symbolu z mapy do symbolu w dokumencie ------------------------------------------

    def match_symbol(self, symbol: str) -> tuple[str, float, str | None, tuple[str, ...]]:
        """(zapis w dokumencie, mnożnik pewności, kod ostrzeżenia, kody nierozstrzygnięcia) dla symbolu bez wzmianki wprost."""
        lookup: SymbolLookup = self.dictionary.lookup(symbol, ocr=self.ocr_confusions)
        if lookup.status == "ambiguous":
            return symbol, 0.0, None, (ZONE_SECTION_NOT_FOUND, ZONE_SYMBOL_AMBIGUOUS)
        if lookup.status in {"exact", "near", "ocr"} and lookup.symbol is not None:
            if find_zone_symbol_mentions(self.view.text, lookup.symbol):
                code = {"near": ZONE_SYMBOL_NEAR_MATCH, "ocr": ZONE_SYMBOL_OCR_MATCH}.get(lookup.status)
                return lookup.symbol, {"near": NEAR_CONFIDENCE_FACTOR, "ocr": OCR_CONFIDENCE_FACTOR}.get(lookup.status, 1.0), code, ()
        if self.ocr_confusions:
            # Symbolu nie ma w słowniku (np. wymieniony poza listami): jedyny zapis tekstu po klasach OCR też jest jednoznaczny.
            spans = find_zone_symbol_mentions(self.view.text, symbol, ocr_tolerant=True)
            forms = {"".join(self.view.text[a:b].split()).casefold() for a, b in spans}
            if len(forms) > 1:
                return symbol, 0.0, None, (ZONE_SECTION_NOT_FOUND, ZONE_SYMBOL_AMBIGUOUS)
            if spans:
                a, b = spans[0]
                return " ".join(self.view.text[a:b].split()), OCR_CONFIDENCE_FACTOR, ZONE_SYMBOL_OCR_MATCH, ()
        return symbol, 0.0, None, (ZONE_SECTION_NOT_FOUND,)

    def gated_lists(self, scope: StructureNodeView | None) -> list[tuple[StructureNodeView, list[tuple[StructureNodeView, _Key | None]]]]:
        found = []
        for node in self.view.nodes:
            if scope is not None and not (self.contains_node(scope, node)):
                continue
            if not node.children:
                continue
            keyed = [(item, self.item_key(item)) for item in self.items_of(node)]
            if sum(1 for _, key in keyed if key is not None) >= 2:
                found.append((node, keyed))
        return found

    # --- zakresy symboli („1MN-U – 5MN-U”, „1KDZ-11KDZ”) -----------------------------------------

    def range_mentions(self, symbol: str, literal: list[tuple[int, int]]) -> list[tuple[int, int]]:
        """Zakresy obejmujące symbol (końce włącznie), z pominięciem tych, w których symbol stoi wprost."""
        return [
            span for span in find_zone_symbol_range_mentions(self.view.text, symbol)
            if not any(span[0] <= low and high <= span[1] for low, high in literal)
        ]

    # --- jeden symbol -------------------------------------------------------------------------

    def resolve(self, symbol: str) -> tuple[list[_Piece], list[str]]:
        warnings: list[str] = []
        mentions = list(find_zone_symbol_mentions(self.view.text, symbol))
        ranges = self.range_mentions(symbol, mentions)
        mentions.extend(ranges)
        mentions.sort()
        factor = 1.0
        if not mentions:
            matched, factor, code, unresolved = self.match_symbol(symbol)
            if unresolved:
                return [], list(unresolved)
            if code is not None:
                warnings.append(code)
            symbol = matched  # dalej pracujemy na zapisie z dokumentu; ostrzeżenie niesie różnicę wobec symbolu z mapy
            mentions = list(find_zone_symbol_mentions(self.view.text, symbol))
            ranges = self.range_mentions(symbol, mentions)
            mentions.extend(ranges)
            mentions.sort()
        if not mentions:
            return [], [ZONE_SECTION_NOT_FOUND]
        inexact = bool(warnings)

        found: dict[tuple[int, int], _Intro] = {}
        for mention in mentions:
            owner = self.owner(mention[0])
            if owner.node_type == "document":
                continue
            ok, _tokens, shared = self.is_intro(owner, mention)
            if not ok:
                continue
            shared = shared or mention in ranges  # zakres symboli opisuje wiele stref naraz
            node = self.climb(owner)
            end, ids = self.extend_run(node)
            key = (node.start, end)
            previous = found.get(key)
            found[key] = _Intro(node, node.start, end, shared if previous is None else previous.shared and shared, ids)

        # Punkt-liść wewnątrz wspólnego § („e) dla terenu 2Up dopuszcza się dachy płaskie;”) jest wyjątkiem w tej samej
        # sekcji, a nie własną sekcją strefy: nie ma podpunktów, więc nie niesie zestawu ustaleń. Własną sekcją jest
        # punkt z podpunktami („N) dla terenu MN.11: a) … b) …”) — wtedy wspólny § jest klauzulą ogólną.
        shared_spans = [(i.start, i.end) for i in found.values() if i.shared]
        found = {
            key: intro for key, intro in found.items()
            if intro.shared
            or self.items_of(intro.node)
            or not any(low <= intro.start and intro.end <= high and (low, high) != (intro.start, intro.end) for low, high in shared_spans)
        }

        def outermost(items: list[_Intro]) -> list[_Intro]:
            ordered = sorted(items, key=lambda i: (i.start, -i.end))
            kept_items: list[_Intro] = []
            for item in ordered:
                if not any(o.start <= item.start and item.end <= o.end for o in kept_items):
                    kept_items.append(item)
            return kept_items

        dedicated_intros = outermost([i for i in found.values() if not i.shared])
        shared_intros = [
            i for i in outermost([i for i in found.values() if i.shared])
            if not any(d.start <= i.start and i.end <= d.end for d in dedicated_intros)
        ]
        dedicated = bool(dedicated_intros)
        pieces: list[_Piece] = []
        zone_nodes: list[StructureNodeView] = []
        if not dedicated_intros and not shared_intros:
            pieces.extend(self.flat_pieces(symbol, mentions, tuple(warnings if inexact else ()), factor))
        for intro in sorted([*dedicated_intros, *shared_intros], key=lambda i: (i.start, -i.end)):
            node, shared = intro.node, intro.shared
            zone_nodes.append(node)
            has_rows = sum(
                1 for n in self.descendants(node) if n.node_type == "table_row" and self.informative_row(n)
            ) >= 2
            if shared and dedicated:
                kind: ScopeKind = "general_clause"
                strategy, reason, confidence = 5, "klauzula wspólna dla kilku symboli; strefa ma własną sekcję", 0.65
            elif shared:
                kind, strategy, confidence = "zone_section", 2, 0.8
                reason = "wspólny § dla listy lub zakresu symboli"
            else:
                kind, confidence = "zone_section", 0.9
                numbered = node.node_type in {"point", "letter"}
                strategy = 3 if numbered else 1
                reason = "podpunkt „N) dla terenu X:”" if numbered else "osobny § (ustęp) na strefę"
                if len(intro.node_ids) > 1:
                    reason += "; ustępy do następnego wprowadzenia strefy"
            if has_rows and kind == "zone_section":
                strategy, reason, confidence = 6, reason + "; wiersze tabeli pod odwołaniem do strefy", min(confidence, 0.75)
            inner = [(d.start, d.end) for d in dedicated_intros if shared and d.start >= intro.start and d.end <= intro.end]
            base, extra, notes = self.gate_node(node, symbol, kind, factor, intro.start, intro.end, inner)
            base = base or ((intro.start, intro.end),)
            pieces.append(
                _Piece(node, base, kind, strategy, reason, confidence * factor,
                       (*(warnings if inexact else ()), *notes), intro.node_ids)
            )
            pieces.extend(extra)
        # klauzule ogólne poza sekcjami strefy
        pieces.extend(self.general_clauses(symbol, zone_nodes, factor))
        if not pieces:
            owner = self.owner(mentions[0][0])
            container = owner
            for ancestor_id in self.ancestor_ids(owner):
                ancestor = self.view.node(ancestor_id)
                if ancestor.node_type in _CONTAINER_TYPES:
                    container = ancestor
                    break
            note = "symbol występuje tylko w odwołaniach; zakres nie został rozstrzygnięty (cały paragraf)"
            pieces.append(
                _Piece(container, ((container.start, container.end),), "fallback", 0, note, 0.3 * factor,
                       (ZONE_SCOPE_AMBIGUOUS,), (container.node_id,))
            )
            warnings.append(ZONE_SCOPE_AMBIGUOUS)
        # Po zapasie: wiersz z listą stref niczego nie odbiera, tylko dodaje wartość podaną strefie wprost.
        pieces.extend(self.value_row_clauses(symbol, zone_nodes, factor))
        pieces.extend(self.group_value_clauses(symbol, factor))
        zone_sections = [p for p in pieces if p.scope_kind == "zone_section"]
        if len(zone_sections) > 1 and sum(1 for p in zone_sections if p.strategy in (1, 3)) > 1:
            warnings.append(ZONE_SCOPE_MULTIPLE_SECTIONS)
        return pieces, list(dict.fromkeys(warnings))

    # --- tekst ciągły (struktura nie rozpoznała ustępów) ------------------------------------------------

    def clause_start(self, offset: int) -> int | None:
        """Początek zdania wprowadzającego strefę, w którym leży ``offset`` (tekst ciągły); ``None`` — to nie wprowadzenie."""
        text = self.view.text
        low = max(0, offset - _LEAD_LIMIT)
        candidates = [low + found.end() for found in _CLAUSE_START.finditer(text[low:offset])]
        if low == 0:
            candidates.append(0)
        for start in reversed(candidates):
            sentence = text[start : start + _LEAD_LIMIT]
            if not _INTRO_START.match(sentence):
                continue
            end = self.intro_end(sentence)
            if end is not None and start + end >= offset:
                return start
        return None

    def flat_headings(self) -> tuple[int, ...]:
        """Początki wszystkich zdań wprowadzających strefy ze słownika (granice sekcji w tekście ciągłym)."""
        if self._flat_headings is None:
            text = self.view.text
            starts: set[int] = set()
            for known in self.dictionary.zone_symbols:
                for mention in find_zone_symbol_mentions(text, known):
                    start = self.clause_start(mention[0])
                    if start is not None and self.intro_in_lead(start, text[start : start + _LEAD_LIMIT], mention)[0]:
                        starts.add(start)
            self._flat_headings = tuple(sorted(starts))
        return self._flat_headings

    def flat_pieces(
        self, symbol: str, mentions: list[tuple[int, int]], warnings: tuple[str, ...], factor: float
    ) -> list[_Piece]:
        """Sekcje strefy w tekście ciągłym: od zdania wprowadzającego do następnego zdania wprowadzającego inną strefę."""
        text = self.view.text
        sections: dict[int, bool] = {}
        for mention in mentions:
            start = self.clause_start(mention[0])
            if start is None:
                continue
            ok, _tokens, shared = self.intro_in_lead(start, text[start : start + _LEAD_LIMIT], mention)
            if ok:
                sections[start] = sections.get(start, shared) and shared
        if not sections:
            return []
        headings = self.flat_headings()
        pieces: list[_Piece] = []
        for start in sorted(sections):
            shared = sections[start]
            end = next((heading for heading in headings if heading > start), len(text))
            node = self.owner(start)
            confidence = FLAT_SHARED_SECTION_CONFIDENCE if shared else FLAT_SECTION_CONFIDENCE
            kind: ScopeKind = "zone_section"
            strategy = 2 if shared else 1
            reason = (
                "tekst ciągły bez ustępów w strukturze: sekcja od zdania wprowadzającego strefę do następnego "
                + ("(wspólna dla kilku symboli)" if shared else "wprowadzenia innej strefy")
            )
            base, extra, notes = self.gate_node(node, symbol, kind, factor, start, end, [])
            pieces.append(
                _Piece(node, base or ((start, end),), kind, strategy, reason, confidence * factor,
                       (*warnings, *notes), (node.node_id,))
            )
            pieces.extend(extra)
        return pieces

    def informative_row(self, row: StructureNodeView) -> bool:
        """Wiersz tabeli z literami i cyframi (nie linia podziału ani pusta komórka)."""
        text = self.view.text_of(row)
        return any(ch.isalpha() for ch in text) and any(ch.isdigit() for ch in text) and len(text.strip()) > 10

    def ancestor_ids(self, node: StructureNodeView) -> list[str]:
        chain: list[str] = []
        current = node
        while current.parent_id is not None:
            chain.append(current.parent_id)
            current = self.view.node(current.parent_id)
        return chain

    def gate_node(
        self, node: StructureNodeView, symbol: str, kind: ScopeKind, factor: float,
        start: int, end: int, extra_holes: list[tuple[int, int]],
    ) -> tuple[tuple[tuple[int, int], ...], list[_Piece], tuple[str, ...]]:
        """Segmenty bloku po wyjęciu pozycji list, które nie dotyczą symbolu, klauzule z list i ostrzeżenia."""
        holes: list[tuple[int, int]] = list(extra_holes)
        extra: list[_Piece] = []
        notes: list[str] = []
        scope = StructureNodeView(
            node.node_id, node.node_type, node.label, node.path, node.parent_id, start, end, node.page_from,
            node.page_to, node.depth,
        )
        for holder, keyed in self.gated_lists(scope):
            status = {id(item): self.row_status(key, symbol) for item, key in keyed if key and key.kind == "symbols"}
            exact = [item for item, key in keyed if status.get(id(item)) == "named"]
            loose = [item for item, key in keyed if status.get(id(item)) == "loose"]
            named = [*exact, *loose]
            if loose:
                notes.append(ZONE_SYMBOL_NEAR_MATCH)
            unresolved = [item for item, _key in keyed if status.get(id(item)) == "unresolved_symbols"]
            unread = [item for item, _key in keyed if status.get(id(item)) == "unresolved_words"]
            others = [item for item, _key in keyed if status.get(id(item)) == "other"]
            residual = [item for item, key in keyed if key and key.kind == "residual"]
            zone_area = [item for item, key in keyed if key and key.kind == "zone_area"]
            holes.extend((item.start, item.end) for item in [*others, *unresolved, *unread, *residual, *zone_area])
            head = self.head_span(holder)
            if unresolved or (unread and residual and not named):
                # Zbiór symboli wiersza nie daje się rozstrzygnąć (token spoza słownika, zakres bez rozwinięcia, pomyłka
                # OCR, opis zamiast symboli): ani wiersz, ani „pozostałe tereny” nie są przypisywane strefie.
                rows = [*unresolved, *([] if named else residual)]
                extra.append(self.list_piece(holder, head, rows, "fallback", 4,
                                             "zbioru symboli wiersza listy nie da się rozstrzygnąć ze słownika aktu; "
                                             "klauzula „w pozostałych terenach” i wiersz nierozstrzygnięte", 0.3 * factor,
                                             (ZONE_SCOPE_AMBIGUOUS, ZONE_LIST_ROW_UNRESOLVED)))
            elif residual and not named:
                extra.append(self.list_piece(holder, head, residual, "residual_clause", 4,
                                             "klauzula „w pozostałych terenach”: symbol nie występuje wprost w liście", 0.6 * factor))
            if zone_area:
                extra.append(self.list_piece(holder, head, zone_area, "fallback", 4,
                                             "pozycje „w strefie …” zależą od rysunku planu; zakres nierozstrzygnięty", 0.3 * factor,
                                             (ZONE_SCOPE_AMBIGUOUS,)))
        for node in self.zone_area_headers(scope):
            holes.append((node.start, node.end))
            extra.append(_Piece(node, ((node.start, node.end),), "fallback", 4,
                                "lista stref wyznaczonych na rysunku planu: wartości zależą od rysunku; zakres nierozstrzygnięty",
                                0.3 * factor, (ZONE_SCOPE_AMBIGUOUS,), (node.node_id,)))
        return self.subtract(start, end, holes), extra, tuple(dict.fromkeys(notes))

    def zone_area_headers(self, scope: StructureNodeView) -> list[StructureNodeView]:
        """Najbardziej zewnętrzne węzły w zakresie, których wstęp wprowadza strefy z rysunku („…oznaczone na rysunku planu, dla których ustala się:”).

        Wstęp z wyliczonym symbolem terenu („oznaczonych symbolami …”) jest sekcją strefy, nie strefą z rysunku.
        """
        found: list[StructureNodeView] = []
        for node in self.view.nodes:
            if node.node_id == scope.node_id or not self.contains_node(scope, node) or node.node_type in {"fragment", "document"}:
                continue
            if any(self.contains_node(outer, node) for outer in found):
                continue
            _, lead = self.lead(node)
            match = _ZONE_AREA_HEADER.match(lead.lstrip())
            if match is None or re.search(r"\bsymbol\w*", match.group(0), re.IGNORECASE):
                continue
            found.append(node)
        return found

    def list_piece(
        self, holder: StructureNodeView, head: tuple[int, int], items: list[StructureNodeView], kind: ScopeKind,
        strategy: int, reason: str, confidence: float, warnings: tuple[str, ...] = (),
    ) -> _Piece:
        segments = [head, *((item.start, item.end) for item in items)]
        return _Piece(holder, self.merge(segments), kind, strategy, reason, confidence, warnings, (holder.node_id,))

    def general_clauses(self, symbol: str, zone_nodes: list[StructureNodeView], factor: float) -> list[_Piece]:
        pieces: list[_Piece] = []
        for holder, keyed in self.gated_lists(None):
            if any(self.contains_node(zone, holder) for zone in zone_nodes):
                continue
            named = [item for item, key in keyed if key and key.kind == "symbols" and self.names(key, symbol)]
            named = [item for item in named if not any(self.contains_node(zone, item) for zone in zone_nodes)]
            if not named:
                continue
            pieces.append(
                self.list_piece(holder, self.head_span(holder), named, "general_clause", 5,
                                "klauzula ogólna: lista poza sekcją strefy wymienia symbol", 0.7 * factor)
            )
        return pieces

    # --- wiersze „wartość → lista stref” w przepisach ogólnych -------------------------------------

    def value_rows(self) -> tuple[tuple[StructureNodeView, int, int, tuple[str, ...]], ...]:
        """``(węzeł nagłówka, początek, koniec, symbole)`` wierszy z wartością przed listą stref.

        Wiersze czytane są grupami (jeden bezpośrednio po drugim) pod wspólnym zdaniem zakończonym dwukropkiem.
        Nagłówek z własną liczbą albo dotyczący stref („w strefie …”) odrzuca całą grupę.
        """
        if self._value_rows is None:
            text = self.view.text
            rows: list[tuple[StructureNodeView, int, int, tuple[str, ...]]] = []
            previous_end = -1
            holder: StructureNodeView | None = None
            for marker in _ROW_MARKER.finditer(text):
                match = _VALUE_ROW.match(text, marker.end()) or self.terrain_row(marker.end())
                symbols = _row_symbols(match["list"]) if match else None
                if match is None or symbols is None:
                    continue
                if previous_end < 0 or text[previous_end : marker.start()].strip():
                    holder = self.row_holder(marker.start())
                previous_end = match.end()
                if holder is not None:
                    rows.append((holder, marker.start(), match.end(), symbols))
                    if match.re is _TERRAIN_ROW and match["remark"]:
                        self.row_remarks.append((marker.start(), match.end(), *match.span("remark")))
            self._value_rows = tuple(rows)
        return self._value_rows

    def terrain_row(self, start: int) -> re.Match[str] | None:
        """Wiersz z opisem terenów przed symbolami, o ile opis niczego nie zawęża."""
        match = _TERRAIN_ROW.match(self.view.text, start)
        return None if match is None or _TERRAIN_ROW_LIMITS.search(match["desc"]) else match

    # --- ustęp z jedną wartością w „§” dla kilku rodzajów terenów ------------------------------------

    def group_values(self) -> tuple[tuple[StructureNodeView, tuple[str, ...]], ...]:
        """``(ustęp z wartością, symbole wyznaczone w tym „§”)``."""
        if self._group_values is None:
            found: list[tuple[StructureNodeView, tuple[str, ...]]] = []
            for paragraph in self.view.nodes:
                if paragraph.node_type != "paragraph":
                    continue
                sections = [k for k in self.view.children(paragraph) if k.node_type == "section"]
                if not sections or not _GROUP_DESIGNATION.match(self.lead(sections[0])[1]):
                    continue
                designation = self.view.text_of(sections[0])
                symbols = tuple(
                    symbol
                    for keyword in _GROUP_SYMBOLS.finditer(designation)
                    for symbol in expand_symbol_list(designation[keyword.end() :])
                )
                for section in sections[1:]:
                    _, lead = self.lead(section)
                    if not section.children and _GROUP_VALUE.fullmatch(lead.strip()):
                        found.append((section, symbols))
            self._group_values = tuple(found)
        return self._group_values

    def group_value_clauses(self, symbol: str, factor: float) -> list[_Piece]:
        return [
            _Piece(section, ((section.start, section.end),), "general_clause", 5, GROUP_PARAGRAPH_REASON, 0.65 * factor,
                   node_ids=(section.node_id,))
            for section, symbols in self.group_values()
            if symbols and self.names(_Key("symbols", symbols), symbol)
        ]

    # --- symbol bez jednej kropki --------------------------------------------------------------------

    def dot_variant_target(self, symbol: str) -> str | None:
        """Strefa dokumentu, której ``symbol`` jest zapisem bez jednej kropki; ``None``, gdy to nie jest pewne.

        Warunki łącznie: słownik aktu ma dokładnie jeden inny symbol o tej samej formie bez kropek i różni się on od
        ``symbol`` jedną kropką na styku cyfry i litery; ``symbol`` nigdzie nie jest wprowadzany jako strefa; każde
        jego wystąpienie leży w sekcji tamtej strefy.
        """
        text = self.view.text
        mentions = find_zone_symbol_mentions(text, symbol)
        if not mentions or self.range_mentions(symbol, mentions):
            return None
        written = fold_symbol_case(zone_symbol_exact_key(symbol))
        others = {
            fold_symbol_case(zone_symbol_exact_key(known)): known
            for known in self.dictionary.zone_symbols
            if zone_symbol_loose_key(known) == zone_symbol_loose_key(symbol)
        }
        others.pop(written, None)
        if len(others) != 1:
            return None
        key, target = next(iter(others.items()))
        if not any(
            char == "." and 0 < i < len(key) - 1 and {key[i - 1].isdigit(), key[i + 1].isdigit()} == {True, False}
            and key[i - 1].isalnum() and key[i + 1].isalnum() and key[:i] + key[i + 1 :] == written
            for i, char in enumerate(key)
        ):
            return None
        for mention in mentions:
            owner = self.owner(mention[0])
            start = self.clause_start(mention[0])
            if (owner.node_type != "document" and self.is_intro(owner, mention)[0]) or (
                start is not None and self.intro_in_lead(start, text[start : start + _LEAD_LIMIT], mention)[0]
            ):
                return None
        sections = [s for piece in self.resolve(target)[0] if piece.scope_kind == "zone_section" for s in piece.segments]
        if not all(any(low <= a and b <= high for low, high in sections) for a, b in mentions):
            return None
        return target

    def row_holder(self, start: int) -> StructureNodeView | None:
        """Najgłębszy węzeł, którego tekst przed ``start`` jest samym zdaniem wprowadzającym listę."""
        enclosing = (n for n in self.view.nodes if n.start < start < n.end and n.node_type not in {"document", "fragment"})
        for node in sorted(enclosing, key=lambda n: (-n.start, -n.depth)):
            head = self.view.text[node.start : start].rstrip()
            if len(head) > _ROW_HEAD_LIMIT:
                return None
            if head.endswith(":"):
                return None if _ROW_VALUE_RE.search(head) or re.search(r"\bstref", head, re.IGNORECASE) else node
        return None

    def value_row_clauses(self, symbol: str, zone_nodes: list[StructureNodeView], factor: float) -> list[_Piece]:
        """Klauzula ogólna: zdanie wprowadzające i tylko te wiersze listy, które wymieniają strefę."""
        grouped: dict[str, tuple[StructureNodeView, list[tuple[int, int]]]] = {}
        heads: dict[str, int] = {}
        for holder, start, end, symbols in self.value_rows():
            heads.setdefault(holder.node_id, start)
            if any(zone.start <= start < zone.end for zone in zone_nodes):
                continue
            if self.names(_Key("symbols", symbols), symbol):
                grouped.setdefault(holder.node_id, (holder, []))[1].append((start, end))
        return [
            _Piece(holder, self.merge([(holder.start, heads[node_id]), *rows]), "general_clause", 5,
                   VALUE_ROW_REASON, 0.7 * factor,
                   node_ids=(holder.node_id,))
            for node_id, (holder, rows) in grouped.items()
        ]

    # --- zakresy ---------------------------------------------------------------------------------

    def subtract(self, start: int, end: int, holes: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
        merged: list[tuple[int, int]] = []
        for low, high in sorted(holes):
            if merged and low <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], high))
            else:
                merged.append((low, high))
        segments: list[tuple[int, int]] = []
        cursor = start
        for low, high in merged:
            if low > cursor:
                segments.append((cursor, min(low, end)))
            cursor = max(cursor, high)
        if cursor < end:
            segments.append((cursor, end))
        return tuple(seg for seg in segments if self.view.text[seg[0] : seg[1]].strip())

    def merge(self, segments: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
        merged: list[tuple[int, int]] = []
        for low, high in sorted(seg for seg in segments if seg[0] < seg[1]):
            if merged and low <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], high))
            else:
                merged.append((low, high))
        return tuple(seg for seg in merged if self.view.text[seg[0] : seg[1]].strip())


def zone_introducing_spans(view: DocumentStructureView) -> tuple[tuple[int, int], ...]:
    """Zakresy tekstu należące do sekcji wprowadzających jakąkolwiek strefę (niezależnie od żądanych symboli).

    Nie wpływa na bloki stref; służy przepisom ogólnym planu, które nie mogą pochodzić z takiej sekcji.
    """
    resolver = _Resolver(view, ocr_confusions=False)
    spans: list[tuple[int, int]] = []
    for node in view.nodes:
        if node.node_type in {"document", "fragment"} or not resolver.introduces_zone(node):
            continue
        section = resolver.climb(node)
        end, _ids = resolver.extend_run(section)
        spans.append((section.start, end))
    return tuple(spans)


def resolve_zone_scope(
    view: DocumentStructureView, symbols: Sequence[str], *, ocr_confusions: bool = True
) -> ScopeResolution:
    """Bloki dla symboli: ten sam dokument i symbole dają identyczną, uporządkowaną listę.

    ``ocr_confusions`` dopuszcza pomyłki OCR (I/1/l, O/0, S/5, B/8) przy dopasowaniu symbolu, ale tylko gdy
    wskazują dokładnie jeden symbol dokumentu; parser ustawia je wyłącznie dla tekstu z OCR.
    """
    resolver = _Resolver(view, ocr_confusions=ocr_confusions)
    grouped: dict[tuple[tuple[tuple[int, int], ...], str], tuple[_Piece, list[str]]] = {}
    per_symbol: dict[str, list[tuple[tuple[tuple[int, int], ...], str]]] = {}
    warnings: dict[str, tuple[str, ...]] = {}
    aliases: list[tuple[str, str, ScopeResolution]] = []
    for symbol in dict.fromkeys(symbols):
        pieces, symbol_warnings = resolver.resolve(symbol)
        target = resolver.dot_variant_target(symbol)
        if target is not None:
            other = resolve_zone_scope(view, [target], ocr_confusions=ocr_confusions)
            aliases.append((symbol, target, other))
            # Tylko różnica zapisu: zastrzeżenia zakresu strefy ``target`` zmieniłyby pewność własnych wartości symbolu.
            symbol_warnings = list(dict.fromkeys([*symbol_warnings, ZONE_SYMBOL_NEAR_MATCH]))
        warnings[symbol] = tuple(symbol_warnings)
        per_symbol[symbol] = []
        for piece in pieces:
            key = (piece.segments, piece.scope_kind)
            if key in grouped:
                grouped[key][1].append(symbol)
            else:
                grouped[key] = (piece, [symbol])
            per_symbol[symbol].append(key)
    ordered = sorted(grouped, key=lambda key: (key[0][0][0], key[0][-1][1], key[1], key[0]))
    blocks: dict[tuple[tuple[tuple[int, int], ...], str], ZoneBlock] = {}
    for block_key in ordered:
        piece, block_symbols = grouped[block_key]
        start, end = block_key[0][0][0], block_key[0][-1][1]
        # Ustęp dla całego „§” jest wspólny z definicji; kłopot z zakresem jednej ze stref nie dotyczy pozostałych.
        warned = [] if piece.reason == GROUP_PARAGRAPH_REASON else block_symbols
        shared_warnings = tuple(dict.fromkeys(w for s in warned for w in warnings[s] if w in (ZONE_SCOPE_AMBIGUOUS, ZONE_SYMBOL_OCR_MATCH, ZONE_SYMBOL_NEAR_MATCH)))
        blocks[block_key] = block_from_span(
            view, start, end, symbols=sorted(block_symbols), scope_kind=piece.scope_kind,
            scope_confidence=round(min(1.0, piece.confidence), 4), path=piece.node.path, strategy=piece.strategy,
            strategy_reason=piece.reason, warnings=tuple(dict.fromkeys((*piece.warnings, *shared_warnings))),
            node_ids=piece.node_ids, segments=piece.segments,
        )
    symbol_blocks = tuple(
        (symbol, tuple(dict.fromkeys(blocks[key].block_id for key in keys))) for symbol, keys in per_symbol.items()
    )
    return ScopeResolution(
        blocks=tuple(blocks[key] for key in ordered),
        symbol_blocks=symbol_blocks,
        warnings=tuple(warnings.items()),
        aliases=tuple(aliases),
        row_remarks=tuple(resolver.row_remarks),
    )


__all__ = [
    "GROUP_PARAGRAPH_REASON", "VALUE_ROW_REASON", "OCR_CONFIDENCE_FACTOR", "ScopeResolution", "ZONE_SCOPE_AMBIGUOUS", "ZONE_SCOPE_MULTIPLE_SECTIONS",
    "ZONE_SECTION_NOT_FOUND", "ZONE_SYMBOL_AMBIGUOUS", "ZONE_SYMBOL_NEAR_MATCH", "ZONE_SYMBOL_OCR_MATCH",
    "resolve_zone_scope",
]
