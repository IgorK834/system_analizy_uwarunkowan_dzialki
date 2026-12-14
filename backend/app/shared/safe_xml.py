"""Jedyna dozwolona droga parsowania XML pochodzącego z sieci (D-12, #382).

Każdy parser danych zewnętrznych (OGC/GML, KIUT, POG, SOAP słowników, metadane CSW) przechodzi przez
funkcje tego modułu zamiast wołać ``ElementTree.fromstring``/``iterparse`` bezpośrednio. Test architektoniczny
(``tests/test_architecture_safe_xml.py``) pilnuje, że nikt tego nie obchodzi.

Odrzucane są:

* deklaracje ``<!DOCTYPE`` i ``<!ENTITY`` (XXE, billion laughs, quadratic blowup) — przed parsowaniem na
  bajtach/znakach oraz drugi raz w trakcie, przez ``TreeBuilder.doctype`` (obrona warstwowa),
* kodowania UTF-16/UTF-32 (BOM albo bajty zerowe na początku): kontrola DTD na bajtach ASCII dałaby się
  ominąć dokumentem w innym kodowaniu, a oficjalne usługi nie zwracają takiego XML,
* nadmierna głębokość i liczba węzłów (opcjonalnie), sprawdzane w trakcie ``iterparse``.

Moduł używa wyłącznie biblioteki standardowej, więc wolno go importować z każdej warstwy (ADR-001).
Błąd odrzucenia ``UnsafeXmlError`` dziedziczy po ``ElementTree.ParseError``: istniejące ``except ParseError``
w parserach traktują więc hostylny dokument tak samo jak uszkodzony, czyli kontrolowanym błędem domenowym.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from typing import IO, Any
from xml.etree import ElementTree

DEFAULT_MAX_DEPTH = 64
DEFAULT_MAX_NODES = 100_000

_DOCTYPE_BYTES = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)", re.IGNORECASE)
_DOCTYPE_TEXT = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)", re.IGNORECASE)
_WIDE_BOMS = (b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")
# Najdłuższy wzorzec ("<!" + spacje + "DOCTYPE") zmieści się w zakładce między fragmentami strumienia.
_OVERLAP = 64


class UnsafeXmlError(ElementTree.ParseError):
    """Dokument XML został odrzucony ze względów bezpieczeństwa (DTD/encje, kodowanie, limity)."""


class _StrictBuilder(ElementTree.TreeBuilder):
    """Budowniczy drzewa, który odmawia przyjęcia deklaracji DOCTYPE (druga linia obrony po skanie)."""

    def doctype(self, name: Any, pubid: Any, system: Any) -> None:  # noqa: D401 - callback parsera
        raise UnsafeXmlError("XML zawiera zabronioną deklarację DTD lub encji.")


# ``iterparse`` (zdarzenia) przyjmuje wyłącznie domyślny ``TreeBuilder``, więc tam DTD odrzuca skan bajtów
# (``reject_unsafe_markup`` / ``_GuardedStream``); budowniczy ``_StrictBuilder`` działa w ``fromstring_safe``.
def _new_parser() -> ElementTree.XMLParser:
    return ElementTree.XMLParser(target=_StrictBuilder())


def _check_prefix(head: bytes) -> None:
    if head.startswith(_WIDE_BOMS) or b"\x00" in head[:4]:
        raise UnsafeXmlError("XML w kodowaniu UTF-16/UTF-32 jest niedozwolony.")


def reject_unsafe_markup(payload: bytes | str) -> None:
    """Podnosi ``UnsafeXmlError``, gdy dokument zawiera DTD/encje albo szerokie kodowanie."""
    if isinstance(payload, str):
        if _DOCTYPE_TEXT.search(payload):
            raise UnsafeXmlError("XML zawiera zabronioną deklarację DTD lub encji.")
        return
    _check_prefix(payload[:4])
    if _DOCTYPE_BYTES.search(payload):
        raise UnsafeXmlError("XML zawiera zabronioną deklarację DTD lub encji.")


def fromstring_safe(source: bytes | str) -> ElementTree.Element:
    """Bezpieczny odpowiednik ``ElementTree.fromstring`` (bez limitu głębokości i liczby węzłów)."""
    reject_unsafe_markup(source)
    parser = _new_parser()
    parser.feed(source)
    return parser.close()


def parse_xml_root(
    source: bytes | str,
    *,
    max_depth: int | None = DEFAULT_MAX_DEPTH,
    max_nodes: int | None = DEFAULT_MAX_NODES,
) -> ElementTree.Element:
    """Parsuje dokument i zwraca korzeń; bez DTD/encji i z limitami głębokości oraz liczby węzłów.

    Limity ``None`` wyłączają daną kontrolę (parsery GML mają własną obsługę ``RecursionError``).
    """
    if (max_depth is not None and max_depth < 1) or (max_nodes is not None and max_nodes < 1):
        raise ValueError("Limity XML muszą być dodatnie.")
    reject_unsafe_markup(source)
    if max_depth is None and max_nodes is None:
        return fromstring_safe(source)

    depth = 0
    nodes = 0
    data: IO[bytes] = io.BytesIO(source.encode("utf-8") if isinstance(source, str) else source)
    parser = ElementTree.iterparse(data, events=("start", "end"))
    for event, _element in parser:
        if event == "start":
            depth += 1
            nodes += 1
            if max_depth is not None and depth > max_depth:
                raise UnsafeXmlError(f"XML przekracza limit głębokości {max_depth}.")
            if max_nodes is not None and nodes > max_nodes:
                raise UnsafeXmlError(f"XML przekracza limit {max_nodes} węzłów.")
        else:
            depth -= 1
    # ``iterparse`` w CPython udostępnia ``root``, ale stuby typeshed go nie znają.
    root: ElementTree.Element | None = getattr(parser, "root", None)
    if root is None:
        raise UnsafeXmlError("XML nie zawiera elementu głównego.")
    return root


class _GuardedStream:
    """Opakowanie strumienia bajtów, które skanuje przepływające dane pod kątem DTD/encji i szerokich kodowań.

    Skan uwzględnia zakładkę między fragmentami, więc ``<!DOC`` + ``TYPE`` rozdzielone granicą odczytu też
    zostanie wykryte. Odrzucenie następuje przed przekazaniem fragmentu parserowi.
    """

    def __init__(self, stream: IO[bytes]) -> None:
        self._stream = stream
        self._tail = b""
        self._first = True

    def read(self, size: int = -1) -> bytes:
        chunk = self._stream.read(size)
        if not chunk:
            return chunk
        if self._first:
            _check_prefix(chunk[:4])
            self._first = False
        window = self._tail + chunk
        if _DOCTYPE_BYTES.search(window):
            raise UnsafeXmlError("XML zawiera zabronioną deklarację DTD lub encji.")
        self._tail = window[-_OVERLAP:]
        return chunk


def iterparse_safe(
    stream: IO[bytes], events: tuple[str, ...] = ("end",)
) -> Iterator[tuple[str, ElementTree.Element]]:
    """Bezpieczny odpowiednik ``ElementTree.iterparse`` dla strumieni (paczki słowników, pliki GML)."""
    return ElementTree.iterparse(_GuardedStream(stream), events=events)  # type: ignore[arg-type,return-value]
