"""AU-302: raport (HTML i PDF) bez surowych kodów, jedna pisownia „GDOŚ”, kompletność słownika etykiet.

Testy:

* skan wyrenderowanego HTML i tekstu PDF dla fixture'ów raportu i wariantów odpowiedzi (0 dopasowań
  ``[a-z]+_[a-z_]+`` poza jawną listą dozwolonych tokenów; brak „GDOS” bez znaku diakrytycznego),
* kompletność: każdy kod, który backend potrafi wyemitować (stałe i enumeracje wyprowadzone z kodu,
  katalog źródeł), ma etykietę w ``shared/labels.pl.json`` — nowy kod bez etykiety wywala test,
* zachowanie słownika: kody nieznane dają etykietę zastępczą, nigdy surowy kod.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest
import yaml
from bs4 import BeautifulSoup

from app.core.labels import label, load_labels, plain_warning, term
from app.core.labels import category as label_category
from app.modules.analysis.domain.terrain import SLOPE_CLASSES
from app.modules.planning.domain.quantity_lexicon import PARAMETER_ORDER
from app.schemas.analyze import AspectDirection, WarningMessage
from app.services.gdos import GDOS_PROTECTION_LAYERS
from app.shared.data_quality import FRESHNESS_STATES, QUALITY_STATUSES
from tests.repo_structure import find_repo_root
from tests.report_map_reference import load_fixture
from tests.test_report_v2 import _sparse_response, _text

NBSP = chr(0xA0)
RAW_CODE = re.compile(r"[A-Za-z]+_[A-Za-z_]+")
GDOS_PLAIN = re.compile(r"\bGDOS\b(?!\.)")
APP_DIR = Path(__file__).resolve().parents[1] / "app"

# Jawna lista dozwolonych tokenów (każdy z uzasadnieniem). Załącznik A (mapowanie pól API) jest wyłączony ze skanu
# w całości — z założenia wymienia nazwy pól kontraktu API.
ALLOWED_TOKEN_PATTERNS: dict[str, str] = {
    r"^OT_[A-Z]+_[A-Z]$": "Klasa obiektowa BDOT10k (np. OT_PTLZ_A) cytowana dosłownie jako nazwa klasy w źródle.",
    r"^DTM_PL-KRON86-NH_TIFF$": "Identyfikator pokrycia WCS GUGiK cytowany dosłownie jako dowód pochodzenia rastra.",
    r"^GDOS$": "Początek identyfikatora obiektu GDOŚ (np. GDOS.OChK.12) po rozdzieleniu kropką — sprawdzane osobno.",
}


def _allowed(token: str) -> bool:
    return any(re.match(pattern, token) for pattern in ALLOWED_TOKEN_PATTERNS)


def _strip_noise(text: str) -> str:
    text = re.sub(r"https?://\S+", " ", text)
    return text.replace(NBSP, " ")


def _html_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    appendix = soup.find(id="appendix-mapping")
    if appendix is not None:
        appendix.decompose()
    for node in soup.find_all(["style", "script"]):
        node.decompose()
    body = soup.body or soup
    attrs = " ".join(
        str(value) for tag in body.find_all(True) for key in ("title", "alt", "aria-label") if (value := tag.get(key))
    )
    return _strip_noise(body.get_text("\n") + "\n" + attrs)


def _pdf_text(pdf: bytes) -> str:
    text = _text(pdf)
    index = text.rfind("Załącznik A. Mapowanie")
    return _strip_noise(text[:index] if index > 0 else text)


def _violations(text: str) -> list[str]:
    found = [m.group(0) for m in RAW_CODE.finditer(text) if not _allowed(m.group(0))]
    found += [f"GDOS bez znaku diakrytycznego: {m.group(0)}" for m in GDOS_PLAIN.finditer(text)]
    return sorted(set(found))


def _variants() -> dict[str, Any]:
    from app.services.report import AnalysisRecordMeta  # noqa: F401  (import w teście: ciężki moduł)

    base, _ = load_fixture("multizone")
    project, _ = load_fixture("project")
    long_tables, _ = load_fixture("long_tables")
    reasons = list(label_category("reason"))
    warnings = [
        WarningMessage(code=code, message="Komunikat ostrzeżenia.", severity="info", source_name="mpzp")
        for code in reasons
    ]
    return {
        "multizone": base,
        "project": project,
        "long_tables": long_tables,
        "sparse": _sparse_response(),
        "ostrzezenia_dla_kazdego_kodu": base.model_copy(update={"warnings": warnings}),
    }


@pytest.fixture(scope="module")
def rendered() -> dict[str, tuple[str, bytes]]:
    from app.services.report import _build_report_context, _html_to_pdf, _render_report_html

    out: dict[str, tuple[str, bytes]] = {}
    for name, response in _variants().items():
        html = _render_report_html(_build_report_context(response, None))
        out[name] = (html, _html_to_pdf(html))
    return out


@pytest.mark.parametrize("name", ["multizone", "project", "long_tables", "sparse", "ostrzezenia_dla_kazdego_kodu"])
def test_report_html_and_pdf_have_no_raw_codes(rendered: dict[str, tuple[str, bytes]], name: str) -> None:
    html, pdf = rendered[name]
    assert _violations(_html_text(html)) == [], f"HTML {name}"
    assert _violations(_pdf_text(pdf)) == [], f"PDF {name}"


def test_gdos_spelling_is_consistent_in_report(rendered: dict[str, tuple[str, bytes]]) -> None:
    html, pdf = rendered["multizone"]
    assert not GDOS_PLAIN.search(_html_text(html))
    assert not GDOS_PLAIN.search(_pdf_text(pdf))


def test_terms_use_wydanie_and_stan_na() -> None:
    assert term("gdos") == "GDOŚ"
    assert term("release") == "Wydanie"
    assert term("as_of") == "Stan na"


# ---------------------------------------------------------------- kompletność słownika


def _catalog_source_ids() -> set[str]:
    catalog = yaml.safe_load((find_repo_root() / "docs" / "data_sources" / "catalog.yaml").read_text(encoding="utf-8"))
    entries = catalog.get("sources", catalog) if isinstance(catalog, dict) else catalog
    ids: set[str] = set()
    if isinstance(entries, dict):
        entries = list(entries.values())
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("source_id"), str):
            ids.add(entry["source_id"])
    return ids


def _upper_snake_literals() -> dict[str, set[str]]:
    """Kody przyczyn / statusów z literałów UPPER_SNAKE w stałych `*REASON*`, `*CODE*`, kwargs `reason_code=`."""
    found: dict[str, set[str]] = {"reason": set()}
    upper = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")
    for path in APP_DIR.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and re.search(r"REASON|_CODE$", t.id) and t.id.isupper() for t in node.targets
            ):
                values = [n.value for n in ast.walk(node.value) if isinstance(n, ast.Constant)]
                found["reason"].update(v for v in values if isinstance(v, str) and upper.match(v))
            if isinstance(node, ast.keyword) and node.arg in {"reason_code", "code"} and isinstance(node.value, ast.Constant):
                value = node.value.value
                if isinstance(value, str) and upper.match(value):
                    found["reason"].add(value)
    return found


def _analysis_status_literal() -> Any:
    from app.schemas.analyze import AnalyzeResponse

    return AnalyzeResponse.model_fields["status"].annotation


def test_every_backend_enum_has_a_label() -> None:
    expected: dict[str, set[str]] = {
        "quality_status": set(QUALITY_STATUSES),
        "freshness": set(FRESHNESS_STATES),
        "slope_class": {definition.class_id for definition in SLOPE_CLASSES},
        "aspect": set(get_args(AspectDirection)),
        "parameter": set(PARAMETER_ORDER),
        "protection_type": set(GDOS_PROTECTION_LAYERS.values()),
        "analysis_status": set(get_args(_analysis_status_literal())),
        "source": _catalog_source_ids(),
    }
    assert len(expected["source"]) >= 20 and len(expected["parameter"]) >= 10
    missing = {
        name: sorted(codes - set(label_category(name)))
        for name, codes in expected.items()
        if codes - set(label_category(name))
    }
    assert missing == {}, f"Kody backendu bez etykiety w shared/labels.pl.json: {missing}"


def test_every_reason_code_literal_has_a_label() -> None:
    # Nazwy klas obiektowych BDOT10k (OT_*) są nazwami z zewnętrznego schematu, nie kodami przyczyn.
    reasons = {code for code in _upper_snake_literals()["reason"] if not re.match(r"^OT_[A-Z]+_[A-Z]$", code)}
    missing = sorted(reasons - set(label_category("reason")))
    assert missing == [], f"Kody przyczyn bez etykiety w shared/labels.pl.json: {missing}"


# ---------------------------------------------------------------- słownik i zachowanie etykiet


def test_dictionary_file_is_valid_and_has_no_raw_code_labels() -> None:
    labels = load_labels()
    data = json.loads(Path(labels.path).read_text(encoding="utf-8"))
    assert data["schema"].startswith("labels/")
    for name, mapping in data["categories"].items():
        for code, text in mapping.items():
            assert text.strip(), f"{name}.{code}: pusta etykieta"
            assert not re.fullmatch(r"[a-z]+(?:_[a-z]+)+", text), f"{name}.{code}: etykieta jest surowym kodem"
            assert not GDOS_PLAIN.search(text), f"{name}.{code}: GDOS bez znaku diakrytycznego"
    assert set(data["fallbacks"]) >= set(data["categories"]) - {"chain_outcome"} | {"default"}


def test_unknown_code_falls_back_to_generic_label() -> None:
    for name in load_labels().category_names:
        result = label(name, "TOTALNIE_NOWY_KOD_xyz")
        assert not RAW_CODE.search(result), f"{name}: {result}"
    assert label("reason", None)
    assert label("reason", "Tekst już czytelny") == "Tekst już czytelny"


def test_plain_warning_strips_machine_prefix() -> None:
    assert plain_warning("boundary_touch: działka styka się z granicą.") == "Działka styka się z granicą."
    assert plain_warning("Zwykły komunikat: bez prefiksu") == "Zwykły komunikat: bez prefiksu"
