"""Jedna bezpieczna funkcja parsowania XML i test architektoniczny zakazujący obejść (D-12, #382).

Każdy parser danych z sieci (OGC/GML, KIUT, POG, słowniki adresowe, daty zbiorów, BDOT10k) odrzuca DOCTYPE/encje, także
w kodowaniach UTF-16/UTF-32, kontrolowanym błędem domenowym. Test architektoniczny skanuje AST ``app/`` i ``scripts/``
i nie pozwala wywołać ``ElementTree.fromstring``/``iterparse``/``parse`` poza ``app/shared/safe_xml.py``.
"""

from __future__ import annotations

import ast
import io
from pathlib import Path
from xml.etree import ElementTree

import httpx
import pytest

from app.modules.imports.infrastructure.bdot10k.reader import _read_layer  # noqa: F401  (import: ścieżka iterparse)
from app.modules.location.infrastructure.dictionary_import import (
    AddressIndexImportError,
    parse_address_xml,
    parse_update_manifest,
)
from app.services import dataset_dates, kiut, kiut_coverage, pog_fetch
from app.services.gml import GmlResponseError, parse_feature_collection
from app.shared.safe_xml import (
    UnsafeXmlError,
    fromstring_safe,
    iterparse_safe,
    parse_xml_root,
    reject_unsafe_markup,
)

XXE = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>'
LAUGHS = (
    '<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a0 "aaaaaaaaaa">'
    + "".join(f'<!ENTITY a{i} "{f"&a{i - 1};" * 10}">' for i in range(1, 9))
    + "]><l>&a8;</l>"
).encode()
GOOD = '<?xml version="1.0" encoding="UTF-8"?><r a="1"><c>zażółć</c></r>'.encode()


def _wide(document: bytes, codec: str) -> bytes:
    return document.decode().encode(codec)


HOSTILE = {
    "xxe": XXE,
    "laughs": LAUGHS,
    "lowercase-doctype": b"<!doctype x [<!entity e 'boom'>]><x>&e;</x>",
    "spaced-doctype": b"<!  DOCTYPE x><x/>",
    "utf16-le-bom": _wide(XXE, "utf-16"),
    "utf16-le": _wide(XXE, "utf-16-le"),
    "utf16-be": _wide(XXE, "utf-16-be"),
    "utf32-le-bom": _wide(XXE, "utf-32"),
    "utf32-be": _wide(XXE, "utf-32-be"),
    "utf8-bom-xxe": b"\xef\xbb\xbf" + XXE,
}


@pytest.mark.parametrize("document", list(HOSTILE.values()), ids=list(HOSTILE))
def test_every_safe_entry_point_rejects_dtd_entities_and_wide_encodings(document: bytes) -> None:
    for call in (
        lambda: reject_unsafe_markup(document),
        lambda: fromstring_safe(document),
        lambda: parse_xml_root(document),
        lambda: parse_xml_root(document, max_depth=None, max_nodes=None),
        lambda: list(iterparse_safe(io.BytesIO(document))),
    ):
        with pytest.raises(UnsafeXmlError):
            call()


def test_rejection_is_a_parse_error_so_existing_handlers_keep_working() -> None:
    assert issubclass(UnsafeXmlError, ElementTree.ParseError)


def test_valid_documents_still_parse() -> None:
    for root in (fromstring_safe(GOOD), parse_xml_root(GOOD), parse_xml_root(GOOD.decode())):
        assert root.tag == "r" and root[0].text == "zażółć"
    assert [element.tag for _, element in iterparse_safe(io.BytesIO(GOOD))] == ["c", "r"]
    assert fromstring_safe(b"\xef\xbb\xbf<r/>").tag == "r"
    assert parse_xml_root("<r><c/></r>").tag == "r"


def test_doctype_split_across_stream_chunks_is_still_detected() -> None:
    class Slow(io.BytesIO):
        def read(self, size: int | None = -1) -> bytes:  # zwraca po 3 bajty, więc "<!DOCTYPE" jest rozcięte
            return super().read(3)

    with pytest.raises(UnsafeXmlError):
        list(iterparse_safe(Slow(XXE)))  # type: ignore[arg-type]


def test_depth_and_node_limits() -> None:
    with pytest.raises(UnsafeXmlError, match="głębokości"):
        parse_xml_root(b"<a>" * 100 + b"</a>" * 100, max_depth=10)
    with pytest.raises(UnsafeXmlError, match="węzłów"):
        parse_xml_root(b"<r>" + b"<c/>" * 50 + b"</r>", max_nodes=10)


# --- parsery danych z sieci kończą kontrolowanym wynikiem --------------------------------------------------


@pytest.mark.parametrize("document", [XXE, LAUGHS, HOSTILE["utf16-le-bom"]], ids=["xxe", "laughs", "utf16"])
def test_network_parsers_end_in_controlled_domain_results(document: bytes) -> None:
    text = document.decode("utf-8", errors="ignore")
    if document[:2] != b"\xff\xfe":  # parsery GML/KIUT dostają tekst, UTF-16 jako tekst nie występuje
        with pytest.raises(GmlResponseError):
            parse_feature_collection(text)
        with pytest.raises(kiut._MalformedKiutResponse):  # noqa: SLF001
            kiut._parse_gml_networks(text, "https://example.test/wfs", None)  # noqa: SLF001
        assert kiut_coverage._parse_xml(text) is None  # noqa: SLF001
        with pytest.raises(ElementTree.ParseError):
            pog_fetch._parse_gml(document)  # noqa: SLF001
    with pytest.raises(AddressIndexImportError):
        parse_update_manifest(document)
    with pytest.raises(AddressIndexImportError):
        list(parse_address_xml(io.BytesIO(document)))
    fields = dataset_dates.response_dataset_date(
        httpx.Response(200, content=document, headers={"content-type": "application/xml"})
    )
    assert fields["data_as_of"] is None


def test_entity_is_never_expanded_into_parser_output() -> None:
    payload = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "SEKRET">]><x>&e;</x>'
    for call in (lambda: fromstring_safe(payload), lambda: parse_xml_root(payload)):
        with pytest.raises(UnsafeXmlError):
            call()


# --- test architektoniczny ---------------------------------------------------------------------------------

_BACKEND = Path(__file__).resolve().parents[1]
_SAFE_MODULE = _BACKEND / "app" / "shared" / "safe_xml.py"
_PARSING_CALLS = {"fromstring", "XML", "fromstringlist", "iterparse", "parse", "XMLParser", "XMLPullParser", "DTD"}
_XML_PARSER_MODULES = ("lxml", "xml.dom", "xml.sax", "defusedxml", "xml.parsers")
# Skrypty budujące fixtures z plików lokalnych (nie z sieci); lista jest jawna, żeby nowy skrypt nie ominął kontroli.
_LOCAL_FILE_SCRIPTS = frozenset(
    {
        "build_bdot10k_base_fixtures.py",
        "build_bdot10k_fixtures.py",
        "build_bdot10k_road_fixture.py",
        "build_bdot_network_fixtures.py",
        "verify_land_cover_with_qgis.py",
    }
)


def find_direct_xml_parsing(source: str) -> list[tuple[int, str]]:
    """(linia, opis) każdego bezpośredniego parsowania XML: wywołania ElementTree/ET i importów innych parserów."""
    tree = ast.parse(source)
    aliases: set[str] = set()  # nazwy wskazujące moduł ElementTree
    direct: set[str] = set()  # nazwy funkcji zaimportowanych wprost (from xml.etree.ElementTree import fromstring)
    findings: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                if item.name == "xml.etree.ElementTree" or item.name == "xml.etree.cElementTree":
                    aliases.add(item.asname or "xml")
                if item.name.startswith(_XML_PARSER_MODULES):
                    findings.append((node.lineno, f"import {item.name}"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module in ("xml.etree", "xml"):
                for item in node.names:
                    if item.name in ("ElementTree", "cElementTree"):
                        aliases.add(item.asname or item.name)
            elif node.module in ("xml.etree.ElementTree", "xml.etree.cElementTree"):
                for item in node.names:
                    if item.name in _PARSING_CALLS:
                        direct.add(item.asname or item.name)
            elif node.module.startswith(_XML_PARSER_MODULES) and node.module != "xml.sax.saxutils":  # escape/quoteattr
                findings.append((node.lineno, f"from {node.module} import ..."))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in _PARSING_CALLS:
            base = func.value
            chain = []
            while isinstance(base, ast.Attribute):
                chain.append(base.attr)
                base = base.value
            if isinstance(base, ast.Name) and (base.id in aliases or base.id in ("ElementTree", "ET")):
                findings.append((node.lineno, f"{base.id}.{func.attr}()"))
        elif isinstance(func, ast.Name) and func.id in direct:
            findings.append((node.lineno, f"{func.id}()"))
    return sorted(findings)


def test_architecture_checker_detects_every_bypass_form() -> None:
    bad = {
        "from xml.etree import ElementTree\nElementTree.fromstring(x)": 1,
        "import xml.etree.ElementTree as ET\nET.iterparse(f)": 1,
        "from xml.etree import ElementTree as E\nE.XMLParser()": 1,
        "from xml.etree.ElementTree import fromstring as fs\nfs(x)": 1,
        "import lxml.etree": 1,
        "from xml.dom import minidom": 1,
        "from xml.sax import parseString": 1,
        "from xml.etree import ElementTree\nElementTree.parse('f.xml')": 1,
    }
    for source, expected in bad.items():
        assert len(find_direct_xml_parsing(source)) >= expected, source
    good = (
        "from xml.etree import ElementTree\n"
        "def f(e: ElementTree.Element) -> bytes:\n    return ElementTree.tostring(e)\n"
        "ElementTree.register_namespace('a', 'b')\nElementTree.canonicalize('<a/>')\n"
        "from app.shared.safe_xml import fromstring_safe\nfromstring_safe(b'<a/>')\n"
    )
    assert find_direct_xml_parsing(good) == []


def test_no_module_parses_network_xml_without_the_safe_function() -> None:
    offenders: list[str] = []
    paths = [*(_BACKEND / "app").rglob("*.py"), *(_BACKEND / "scripts").glob("*.py")]
    assert len(paths) > 100  # skan obejmuje realne drzewo, nie pusty katalog
    for path in paths:
        if path == _SAFE_MODULE or path.name in _LOCAL_FILE_SCRIPTS:
            continue
        for line, what in find_direct_xml_parsing(path.read_text(encoding="utf-8")):
            offenders.append(f"{path.relative_to(_BACKEND)}:{line}: {what}")
    assert offenders == [], "Użyj app.shared.safe_xml zamiast bezpośredniego parsowania:\n" + "\n".join(offenders)


def test_local_file_script_allowlist_has_no_stale_entries() -> None:
    existing = {path.name for path in (_BACKEND / "scripts").glob("*.py")}
    assert _LOCAL_FILE_SCRIPTS <= existing
