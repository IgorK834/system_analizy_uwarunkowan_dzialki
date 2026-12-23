"""Lejek „od działki” dla toru MPZP na zamrożonych odpowiedziach usług (MP-02).

Moduł przechodzi tor produkcyjny bez sieci i bez podpowiedzi symboli stref::

    odkrycie aktu (KIMPZP GetFeatureInfo + RU WFS) -> wybór aktu -> adres dokumentu -> dokument
    -> symbol strefy z odkrycia -> sekcja strefy -> wartość z cytatem

Kod produkcyjny (``discover_mpzp``, ``fetch_ru_channel``, ``resolve_mpzp_acts``, ``select_document_candidate``,
``parse_mpzp_document``) dostaje wstrzyknięte fałszywe transporty: ``httpx.MockTransport`` odtwarza zapisane odpowiedzi
KIMPZP i RU, a pobranie dokumentu zastępuje rejestr adres -> zamrożony tekst stron. Żadne żądanie nie opuszcza procesu.
Wybór aktu, adresu dokumentu (RU, potem KIMPZP) i symboli oraz kod zatrzymania toru wyznacza publiczna, czysta funkcja
produkcyjna ``select_document_candidate`` (MP-05, ADR-036) — tę samą wywołuje orkiestrator; ewaluator nie trzyma jej
kopii. Test ``test_mpzp_parcel_funnel.py`` pilnuje, że orkiestrator zachowuje się zgodnie z kandydatem.

Etapy lejka (każdy zakłada poprzednie):

``act``       akt wskazany poprawnie (numer uchwały wybranego aktu = prawda podstawowa)
``document``  adres dokumentu prowadzi do właściwego zamrożonego dokumentu
``symbol``    symbole z odkrycia = symbole stref z prawdy podstawowej
``section``   sekcja strefy wskazana poprawnie (dowód strefy i wartości leżą w sekcji z prawdy)
``value``     każda oczekiwana wartość zwrócona poprawnie, ze stroną w sekcji i właściwym cytatem

Statusy etapu: ``pass``, ``fail``, ``not_evaluable`` (brak zamrożonej odpowiedzi lub prawdy — nie jest to
porażka toru) i ``not_reached``. Przedziały: Wilson (95 %) oraz bootstrap po gminach (stałe ziarno).

Kody przyczyn: każde odpadnięcie ma kod z zamkniętego rejestru ``FAIL_REASONS`` / ``NOT_EVALUABLE_REASONS`` (kod
spoza rejestru to błąd, a nie osobna grupa), a obok niego ``mpzp_code`` — kod zatrzymania, który zgłosił sam tor
produkcyjny (taksonomia ``MPZP_*`` / ``KIMPZP_*``). ``mpzp_code = null`` to „cicha pomyłka”: tor nie zgłosił
żadnego kodu dla tego etapu, a porażkę wykryło dopiero porównanie z prawdą.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import random
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_IMPORT_CWD = Path.cwd()
try:
    # app.core.settings czyta względny .env przy imporcie — import zakotwiczony w katalogu backendu.
    os.chdir(BACKEND_DIR)
    from shapely import from_wkt
    from shapely.geometry import Point
    from shapely.geometry.base import BaseGeometry

    from app.modules.imports.infrastructure.ogc_client import OgcClient, OgcClientConfig
    from app.modules.planning.domain.kimpzp_discovery import resolution_key
    from app.modules.planning.domain import mpzp_act_chain, mpzp_status
    from app.modules.planning.infrastructure.ru_mpzp_acts import RuMpzpActsAdapter
    from app.schemas.source import SourceMetadata
    from app.services import mpzp as mpzp_service
    from app.services import mpzp_document_candidate
    from app.services.mpzp import MpzpDiscoveryResult
    from app.services.mpzp_acts import RuChannelResult, fetch_ru_channel, resolve_mpzp_acts
    from app.services.mpzp_document_candidate import DocumentCandidate, select_document_candidate
    from app.services.mpzp_fetch import DocumentBlob
    from app.services.mpzp_parser import MPZP_PARSER_VERSION, MPZP_PARSER_VERSION_BLOCKS, parse_mpzp_document
    from app.services.mpzp_parser_extract import ExtractedTable, TextExtractionResult
finally:
    os.chdir(_IMPORT_CWD)

SCHEMA_VERSION = "1.1.0"
TRUTH_SCHEMA = "mpzp-parcel-funnel-truth/1"
FIXTURES_ROOT = BACKEND_DIR / "tests" / "fixtures"
FUNNEL_DIR = FIXTURES_ROOT / "mpzp_parcel_funnel"
RU_WFS_URL = "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-mpzp/wfs"
PUBLIC_IP = "93.184.216.34"

STAGES = ("act", "document", "symbol", "section", "value")
STAGE_LABELS = {
    "act": "akt wskazany poprawnie",
    "document": "dokument właściwy",
    "symbol": "symbol strefy poprawny",
    "section": "sekcja strefy poprawna",
    "value": "wartość poprawna z cytatem",
}
PASS, FAIL, NOT_EVALUABLE, NOT_REACHED = "pass", "fail", "not_evaluable", "not_reached"
WILSON_Z = 1.959964
CONFIDENCE_LEVEL = 0.95
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 20260001
PARSER_MODES = ("legacy", "v3")
NUMERIC_TOLERANCE = 1e-6
QUOTE_COVERAGE = 0.6
REVIEW_STATES = ("pending", "completed")

# Priorytet kodów przyczyn przy kilku porażkach w jednym przypadku (pierwszy z listy ma pierwszeństwo).
VALUE_REASON_ORDER = (
    "VALUE_NOT_RETURNED",
    "VALUE_WRONG",
    "CITATION_PAGE_OUTSIDE_SECTION",
    "CITATION_TEXT_MISMATCH",
)


class FunnelError(ValueError):
    """Prawda podstawowa albo zamrożone dane są niespójne."""


# --- rejestr kodów przyczyn --------------------------------------------------------------------------------

FAIL_REASONS: dict[str, frozenset[str]] = {
    "act": frozenset(
        {
            "ACT_WRONG",
            "ACT_AMBIGUOUS",
            "ACT_AMBIGUOUS_TRUTH_LISTED",
            "ACT_ONLY_NOT_BINDING",
            "NO_ACT_FOUND",
            "DISCOVERY_UNAVAILABLE",
            "DISCOVERY_NO_COVERAGE",
            "DISCOVERY_UNKNOWN",
            "RU_UNAVAILABLE",
        }
    ),
    "document": frozenset({"DOCUMENT_URL_MISSING", "DOCUMENT_FETCH_FAILED", "DOCUMENT_WRONG"}),
    "symbol": frozenset({"SYMBOL_NOT_PROVIDED", "SYMBOL_MISMATCH", "SYMBOL_EXTRA", "SYMBOL_INCOMPLETE"}),
    "section": frozenset(
        {
            "PARSER_FAILED",
            "ZONE_NOT_FOUND_IN_RESULT",
            "ZONE_EVIDENCE_OUTSIDE_SECTION",
            "VALUES_OUTSIDE_SECTION",
            "ZONE_VALUES_RETURNED_FOR_ABSENT_ZONE",
            "ZONE_REASON_NOT_REPORTED",
        }
    ),
    "value": frozenset({*VALUE_REASON_ORDER, "VALUE_UNEXPECTED"}),
}
NOT_EVALUABLE_REASONS = frozenset({"FROZEN_RESPONSE_MISSING", "FROZEN_DOCUMENT_MISSING"})

# Kody zatrzymania toru produkcyjnego i etap, którego dotyczą. Kod spoza tych zbiorów oznacza, że produkcja
# zyskała nowy powód zatrzymania i ewaluator musi go jawnie przypisać do etapu.
PRODUCTION_CODES: dict[str, frozenset[str]] = {
    "act": frozenset(
        {
            mpzp_act_chain.MPZP_ACT_CHAIN_UNRESOLVED,
            mpzp_act_chain.MPZP_ACT_CHAIN_COMPLEMENTARY_PARTS,
            mpzp_status.MPZP_NO_CHANNEL_QUERIED,
            mpzp_status.MPZP_SOURCE_UNAVAILABLE,
            mpzp_status.MPZP_NOT_DETERMINED,
            mpzp_status.MPZP_ONLY_NON_BINDING_ACTS,
            mpzp_status.MPZP_NO_ACT_AT_PARCEL,
            mpzp_status.KIMPZP_NO_SERVICE_FOR_AREA,
        }
    ),
    "document": frozenset({mpzp_document_candidate.MPZP_DOCUMENT_OR_SYMBOL_MISSING}),
    "symbol": frozenset({mpzp_document_candidate.MPZP_DOCUMENT_WITHOUT_ZONE_SYMBOL}),
    "section": frozenset(),
    "value": frozenset(),
}


def check_reason(stage: str, status: str, code: str | None) -> None:
    """Porażka i „nie do oceny” muszą mieć kod z rejestru; inaczej błąd (nigdy zbiorcze „inne”)."""
    allowed = FAIL_REASONS[stage] if status == FAIL else NOT_EVALUABLE_REASONS if status == NOT_EVALUABLE else None
    if allowed is not None and code not in allowed:
        raise FunnelError(f"nieznany kod przyczyny etapu {stage!r} ({status}): {code!r}")


def production_code_for(stage: str, gate_code: str | None) -> str | None:
    """Kod zatrzymania toru produkcyjnego, gdy dotyczy etapu ``stage`` (``None`` = tor nic tu nie zgłosił)."""
    if gate_code is None:
        return None
    if gate_code not in frozenset().union(*PRODUCTION_CODES.values()):
        raise FunnelError(f"nieznany kod zatrzymania toru produkcyjnego: {gate_code!r}")
    return gate_code if gate_code in PRODUCTION_CODES[stage] else None


# --- statystyka ------------------------------------------------------------------------------------------


def wilson_interval(successes: int, total: int, z: float = WILSON_Z) -> tuple[float, float] | None:
    """Przedział Wilsona dla odsetka; ``None``, gdy mianownik wynosi 0."""
    if total <= 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return (round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4))


def _rate(successes: int, total: int) -> float | None:
    return round(successes / total, 4) if total else None


def bootstrap_by_group(
    items: Sequence[Mapping[str, Any]],
    group_key: str,
    statistic: Callable[[Sequence[Mapping[str, Any]]], Mapping[str, float | None]],
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, tuple[float, float] | None]:
    """Bootstrap percentylowy 95 % z losowaniem grup (gmin) ze zwracaniem; stałe ziarno = powtarzalność.

    ``statistic`` zwraca słownik nazwa -> wartość (``None`` = nieokreślona w tej próbie, pomijana). Gdy jest
    mniej niż dwie grupy, przedział nie ma sensu i wynik to ``None``.
    """
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for item in items:
        groups[str(item[group_key])].append(item)
    names = sorted(groups)
    base = statistic(list(items))
    if len(names) < 2:
        return {key: None for key in base}
    rng = random.Random(seed)
    samples: dict[str, list[float]] = {key: [] for key in base}
    for _ in range(resamples):
        drawn: list[Mapping[str, Any]] = []
        for _ in names:
            drawn.extend(groups[names[rng.randrange(len(names))]])
        for key, value in statistic(drawn).items():
            if value is not None:
                samples[key].append(float(value))
    result: dict[str, tuple[float, float] | None] = {}
    for key, values in samples.items():
        if len(values) < max(10, resamples // 10):
            result[key] = None
            continue
        values.sort()
        low = values[int(0.025 * (len(values) - 1))]
        high = values[int(math.ceil(0.975 * (len(values) - 1)))]
        result[key] = (round(low, 4), round(high, 4))
    return result


# --- tekst i symbole --------------------------------------------------------------------------------------


def norm_text(text: str | None) -> str:
    return " ".join((text or "").replace("\xa0", " ").split()).casefold()


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W\d_]{4,}|\d+", text))


def quote_coverage(quote: str, evidence: str) -> float:
    """Ułamek słów (od 4 liter) i liczb cytatu, które występują w dowodzie."""
    wanted = _words(norm_text(quote))
    return len(wanted & _words(norm_text(evidence))) / len(wanted) if wanted else 0.0


def quote_matches(quote: str, evidence: str) -> bool:
    quote_n, evidence_n = norm_text(quote), norm_text(evidence)
    return bool(quote_n) and (
        quote_n in evidence_n or (bool(evidence_n) and evidence_n in quote_n) or quote_coverage(quote, evidence) >= QUOTE_COVERAGE
    )


def symbol_key(symbol: str) -> str:
    """Klucz porównania symboli: bez spacji, kropek, myślników i ukośników, wielkość liter bez znaczenia."""
    return re.sub(r"[\s.\-/]+", "", symbol).casefold()


def values_equal(expected: Any, actual: Any) -> bool:
    try:
        return abs(float(expected) - float(actual)) <= max(NUMERIC_TOLERANCE, abs(float(expected)) * 1e-3)
    except (TypeError, ValueError):
        return norm_text(str(expected)) == norm_text(str(actual))


# --- wczytanie i walidacja prawdy podstawowej -----------------------------------------------------------


def canonical_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


@dataclass
class LoadedDocument:
    doc_id: str
    directory: Path
    pages: list[str]
    page_numbers: list[int]
    source: dict[str, Any]
    tables: list[ExtractedTable]


@dataclass
class FixtureReader:
    """Czyta pliki zamrożonych danych względem katalogu fixtures i zapamiętuje skróty odczytanych bajtów."""

    root: Path
    digests: dict[str, str] = field(default_factory=dict)

    def read(self, relative: str) -> bytes:
        path = (self.root / relative).resolve()
        if self.root.resolve() not in path.parents:
            raise FunnelError(f"ścieżka poza katalogiem fixtures: {relative}")
        data = path.read_bytes()
        self.digests[relative] = sha256_hex(data)
        return data

    def exists(self, relative: str) -> bool:
        return (self.root / relative).is_file()

    def inputs_sha256(self) -> str:
        return sha256_hex(canonical_json(self.digests).encode("utf-8"))


def load_truth(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text("utf-8"))
    if not isinstance(data, dict):
        raise FunnelError("plik prawdy podstawowej musi być obiektem JSON")
    return data


def load_document(reader: FixtureReader, doc_id: str, entry: Mapping[str, Any]) -> LoadedDocument:
    directory = str(entry["directory"])
    pages = json.loads(reader.read(f"{directory}/pages.json").decode("utf-8"))["pages"]
    source = json.loads(reader.read(f"{directory}/source.json").decode("utf-8"))
    tables: list[ExtractedTable] = []
    if reader.exists(f"{directory}/tables.json"):
        tables = [ExtractedTable(**item) for item in json.loads(reader.read(f"{directory}/tables.json").decode("utf-8"))]
    numbers = list(source.get("source_page_numbers") or range(1, len(pages) + 1))
    if len(numbers) != len(pages):
        numbers = list(range(1, len(pages) + 1))
    return LoadedDocument(doc_id, reader.root / directory, list(pages), [int(n) for n in numbers], dict(source), tables)


def validate_truth(truth: Mapping[str, Any], reader: FixtureReader) -> list[str]:
    """Lista błędów spójności prawdy podstawowej (pusta = spójna). Nie ocenia zgodności z parserem."""
    errors: list[str] = []
    if truth.get("schema") != TRUTH_SCHEMA:
        errors.append(f"schema musi być {TRUTH_SCHEMA!r}")
    documents = truth.get("documents") or {}
    urls = truth.get("document_urls") or {}
    loaded: dict[str, LoadedDocument] = {}
    for doc_id, entry in documents.items():
        try:
            loaded[doc_id] = load_document(reader, doc_id, entry)
        except (OSError, KeyError, ValueError) as exc:
            errors.append(f"dokument {doc_id}: nie można wczytać zamrożonego tekstu ({type(exc).__name__})")
    for url, entry in urls.items():
        if "document" in entry and entry["document"] not in documents:
            errors.append(f"adres {url}: nieznany dokument {entry['document']!r}")
        if ("document" in entry) == ("error" in entry):
            errors.append(f"adres {url}: dokładnie jedno z pól 'document' / 'error'")
    seen: set[str] = set()
    cases = truth.get("cases") or []
    if not cases:
        errors.append("brak przypadków")
    for case in cases:
        case_id = str(case.get("case_id", "?"))
        if case_id in seen:
            errors.append(f"{case_id}: powtórzony case_id")
        seen.add(case_id)
        for key in ("parcel_identifier", "municipality", "annotation", "frozen", "truth"):
            if key not in case:
                errors.append(f"{case_id}: brak pola {key}")
        annotation = case.get("annotation") or {}
        if annotation.get("independent_human_review") not in REVIEW_STATES:
            errors.append(f"{case_id}: independent_human_review musi być jednym z {REVIEW_STATES}")
        if not annotation.get("annotator"):
            errors.append(f"{case_id}: brak annotator")
        frozen = case.get("frozen") or {}
        try:
            date.fromisoformat(str(frozen.get("as_of")))
        except ValueError:
            errors.append(f"{case_id}: frozen.as_of musi być datą ISO")
        for key in ("kimpzp",):
            ref = frozen.get(key)
            if ref and not reader.exists(str(ref.get("file"))):
                errors.append(f"{case_id}: brak pliku {ref.get('file')}")
        ru_ref = frozen.get("ru")
        if ru_ref and not reader.exists(f"{ru_ref.get('dir')}/{ru_ref.get('case')}__acts.xml"):
            errors.append(f"{case_id}: brak pliku RU {ru_ref.get('dir')}/{ru_ref.get('case')}__acts.xml")
        errors.extend(_validate_case_truth(case_id, case.get("truth") or {}, documents, loaded))
    return errors


def _validate_case_truth(
    case_id: str, truth: Mapping[str, Any], documents: Mapping[str, Any], loaded: Mapping[str, LoadedDocument]
) -> list[str]:
    errors: list[str] = []
    if truth.get("status") not in ("complete", "partial"):
        errors.append(f"{case_id}: truth.status musi być 'complete' albo 'partial'")
        return errors
    if truth.get("plan_exists") is False or truth.get("status") == "partial":
        return errors
    if not truth.get("resolution_number"):
        errors.append(f"{case_id}: brak truth.resolution_number")
    doc_id = truth.get("document")
    if doc_id not in documents:
        errors.append(f"{case_id}: truth.document {doc_id!r} nie jest w rejestrze dokumentów")
        return errors
    zones = truth.get("zones") or []
    if not zones:
        errors.append(f"{case_id}: brak stref w prawdzie")
    document = loaded.get(str(doc_id))
    for zone in zones:
        symbol = zone.get("symbol")
        section = zone.get("section")
        reason = zone.get("expected_reason")
        if not symbol:
            errors.append(f"{case_id}: strefa bez symbolu")
        if (section is None) == (reason is None):
            errors.append(f"{case_id}/{symbol}: dokładnie jedno z pól 'section' / 'expected_reason'")
        if reason is not None and zone.get("expected"):
            errors.append(f"{case_id}/{symbol}: strefa z powodem braku nie może mieć oczekiwanych wartości")
        if document is None:
            continue
        numbers = set(document.page_numbers)
        if section:
            if not (section["first_page"] in numbers and section["last_page"] in numbers):
                errors.append(f"{case_id}/{symbol}: sekcja poza stronami dokumentu")
        for expected in zone.get("expected") or []:
            name = expected.get("name")
            quote = expected.get("quote")
            page = expected.get("page")
            if not name or not quote or page not in numbers:
                errors.append(f"{case_id}/{symbol}/{name}: wymagane name, quote i strona dokumentu")
                continue
            if norm_text(quote) not in norm_text(document.pages[document.page_numbers.index(page)]):
                errors.append(f"{case_id}/{symbol}/{name}: cytat nie występuje na stronie {page}")
            if section and not section["first_page"] <= page <= section["last_page"]:
                errors.append(f"{case_id}/{symbol}/{name}: strona cytatu poza sekcją strefy")
    return errors


# --- zamrożone usługi -------------------------------------------------------------------------------------


def _kimpzp_transport(body: bytes, status: int, content_type: str) -> httpx.MockTransport:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=body, headers={"content-type": content_type})

    return httpx.MockTransport(handler)


def _ru_adapter(
    slug: str, reader: FixtureReader, relative_dir: str, acts_http_status: int = 200
) -> RuMpzpActsAdapter:
    empty = (
        '<?xml version="1.0" encoding="UTF-8"?><wfs:FeatureCollection '
        'xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="0" numberReturned="0"/>'
    ).encode()

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if "resourceId" in params:
            kind = "documents" if params.get("typeNames", "").endswith("DokumentFormalny") else "drawings"
            name = f"{slug}__{kind}.xml"
        else:
            name = f"{slug}__acts.xml"
        relative = f"{relative_dir}/{name}"
        content = reader.read(relative) if reader.exists(relative) else empty
        # status HTTP odpowiedzi ``__acts.xml`` jest zamrożony w ``frozen.ru.acts_http_status`` (np. 400 z raportem OWS)
        status = acts_http_status if name.endswith("__acts.xml") else 200
        return httpx.Response(status, content=content, headers={"content-type": "application/gml+xml"})

    def factory() -> OgcClient:
        return OgcClient(
            source_id="mpzp_ru",
            config=OgcClientConfig(
                allowed_hosts=frozenset({"rejestr-urbanistyczny.gov.pl"}),
                retries=0,
                backoff_seconds=0,
                max_response_bytes=2_000_000,
                max_total_bytes=5_000_000,
            ),
            client=httpx.Client(transport=httpx.MockTransport(handler)),
            resolver=lambda _host: (PUBLIC_IP,),
            sleep=lambda _seconds: None,
        )

    return RuMpzpActsAdapter(wfs_url=RU_WFS_URL, client_factory=factory)


def _parcel_geometry(frozen: Mapping[str, Any], reader: FixtureReader) -> BaseGeometry:
    spec = frozen["parcel"]
    if "wkt" in spec:
        return from_wkt(spec["wkt"])
    if "ru_case" in spec:
        manifest = json.loads(reader.read(f"{spec['ru_dir']}/manifest.json").decode("utf-8"))
        return from_wkt(manifest["cases"][spec["ru_case"]]["parcel_wkt_epsg2180"])
    x, y = spec["point_epsg2180"]
    return Point(x, y).buffer(float(spec.get("buffer_m", 5)))


# --- tor produkcyjny na zamrożonych odpowiedziach ----------------------------------------------------------


@dataclass
class Observation:
    """Co zwrócił tor dla jednego przypadku (bez oceny względem prawdy)."""

    discovery: dict[str, Any] | None
    ru: dict[str, Any] | None
    selected_act: str | None
    listed_acts: list[str]
    other_acts: list[str]
    document_url: str | None
    ru_document_url: str | None
    production_gate_code: str | None
    symbols: list[str]
    parse: dict[str, Any] | None
    document_channel: str | None = None
    symbols_channel: str | None = None
    candidate_outcome: str | None = None
    chain_outcome: str | None = None


async def _discover(
    case_frozen: Mapping[str, Any], parcel: BaseGeometry, reader: FixtureReader
) -> MpzpDiscoveryResult | None:
    spec = case_frozen.get("kimpzp")
    if not spec:
        return None
    body = reader.read(str(spec["file"]))
    status = int(spec.get("http_status", 200))
    content_type = str(spec.get("content_type", "text/html; charset=utf-8"))
    real_client = httpx.AsyncClient

    def client_factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = _kimpzp_transport(body, status, content_type)
        return real_client(*args, **kwargs)

    with patch.object(mpzp_service.httpx, "AsyncClient", client_factory):
        return await mpzp_service.discover_mpzp(parcel)


async def _ru_channel(
    case_frozen: Mapping[str, Any], parcel: BaseGeometry, reader: FixtureReader, as_of: date
) -> RuChannelResult:
    spec = case_frozen.get("ru")
    if not spec:
        return RuChannelResult(queried=False)
    adapter = _ru_adapter(str(spec["case"]), reader, str(spec["dir"]), int(spec.get("acts_http_status", 200)))
    return await fetch_ru_channel(parcel, source=adapter, as_of=as_of)


def _extraction(document: LoadedDocument) -> tuple[TextExtractionResult, DocumentBlob]:
    source = document.source
    needs_ocr = bool(source.get("needs_ocr", False))
    quality = float(source.get("quality_score", 1.0))
    extraction = TextExtractionResult(
        pages=list(document.pages),
        tables=list(document.tables),
        page_qualities=[quality] * len(document.pages),
        blocks=[[] for _ in document.pages],
        quality_score=quality,
        needs_ocr=needs_ocr,
        ocr_used=bool(source.get("ocr_used", False)),
        extraction_method=source.get("extraction_method", "pdf_text"),
        ocr_engine_version=source.get("ocr_engine_version"),
        manual_review_required=bool(source.get("manual_review_required", needs_ocr)),
        warnings=["Dokument wymaga OCR, ale OCR nie został użyty; tekst stron jest pusty."] if needs_ocr else [],
    )
    media_type = str(source.get("media_type", "application/pdf"))
    blob = DocumentBlob(
        content=b"%PDF-frozen" if media_type == "application/pdf" else b"<html>",
        media_type=media_type,
        filename=str(source.get("filename", "frozen")),
        source_metadata=SourceMetadata(
            source_name="MPZP_BIP",
            source_url=source.get("url"),
            confidence=0.9,
            manual_review_required=needs_ocr,
        ),
    )
    return extraction, blob


async def _parse(document: LoadedDocument, symbols: Sequence[str], mode: str) -> dict[str, Any]:
    extraction, blob = _extraction(document)
    with patch("app.services.mpzp_parser.extract_document_text", new=AsyncMock(return_value=extraction)):
        result = await parse_mpzp_document(blob, list(symbols), mode=mode)  # type: ignore[arg-type]
    page_of = {index + 1: number for index, number in enumerate(document.page_numbers)}

    def page(value: int | None) -> int | None:
        return page_of.get(value, value) if value is not None else None

    zones = []
    for zone in result.zones:
        evidence = zone.zone_evidence
        zones.append(
            {
                "symbol": zone.zone_symbol,
                "evidence_page": page(evidence.page_number) if evidence else None,
                "parameters": [
                    {
                        "name": parameter.name,
                        "value": parameter.normalized_value,
                        "page": page(parameter.page_number),
                        "source_text": parameter.source_text,
                        "scope_kind": parameter.scope_kind,
                    }
                    for parameter in zone.parameters
                ],
            }
        )
    return {
        "status": result.status,
        "zones": zones,
        "warning_codes": sorted({warning.code for warning in result.warnings}),
        "zone_warning_codes": {
            symbol: sorted({w.code for w in result.warnings if w.zone_symbol == symbol})
            for symbol in {w.zone_symbol for w in result.warnings if w.zone_symbol}
        },
    }


def _discovery_summary(discovery: MpzpDiscoveryResult | None) -> dict[str, Any] | None:
    if discovery is None:
        return None
    return {
        "status": discovery.status,
        "plan_id": discovery.plan_id,
        "uchwala_url": discovery.uchwala_url,
        "candidate_zone_symbols": list(discovery.candidate_zone_symbols),
        "reason_codes": sorted(discovery.reason_codes),
        "multiple_acts": bool(discovery.multiple_acts_at_point or discovery.multiple_acts_on_parcel),
        "acts": sorted(str(act.resolution_number) for act in discovery.acts),
    }


async def observe_case(
    case: Mapping[str, Any],
    mode: str,
    reader: FixtureReader,
    documents: Mapping[str, LoadedDocument],
    document_urls: Mapping[str, Mapping[str, Any]],
) -> Observation:
    """Przechodzi tor produkcyjny dla przypadku; zwraca obserwację bez porównania z prawdą."""
    frozen = case["frozen"]
    as_of = date.fromisoformat(frozen["as_of"])
    parcel = _parcel_geometry(frozen, reader)
    discovery = await _discover(frozen, parcel, reader)
    ru = await _ru_channel(frozen, parcel, reader, as_of)
    resolution = resolve_mpzp_acts(discovery, ru, as_of=as_of, parcel=parcel)
    candidate: DocumentCandidate = select_document_candidate(resolution, as_of=as_of)
    selected = candidate.act
    url = candidate.url
    gate = candidate.gate_code
    symbols = list(candidate.symbols)
    parse: dict[str, Any] | None = None
    entry = document_urls.get(url) if url else None
    document = documents.get(str(entry["document"])) if entry and "document" in entry else None
    if document is not None and symbols:
        parse = await _parse(document, symbols, mode)
    return Observation(
        discovery=_discovery_summary(discovery),
        ru=(
            {"status": ru.status, "reason_codes": sorted(ru.reason_codes), "records": len(ru.records)}
            if ru.queried
            else None
        ),
        selected_act=selected.resolution_number if selected is not None else None,
        listed_acts=sorted(str(r.resolution_number) for r in resolution.records if r.in_force_candidate and r.resolution_number),
        other_acts=sorted(str(r.resolution_number or r.act_identifier) for r in resolution.records if not r.in_force_candidate),
        document_url=url,
        ru_document_url=(selected.ru_document_url if selected is not None else None),
        production_gate_code=gate,
        symbols=symbols,
        parse=parse,
        document_channel=candidate.url_channel,
        symbols_channel=candidate.symbols_channel,
        candidate_outcome=candidate.outcome,
        chain_outcome=candidate.chain.outcome,
    )


# --- ocena przypadku -------------------------------------------------------------------------------------


def _stage(status: str, code: str | None = None, **detail: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"status": status, "code": code}
    out.update(detail)
    return out


def _act_codes(observation: Observation) -> str:
    """Kod porażki etapu „akt”, gdy wybrany akt nie jest aktem z prawdy podstawowej."""
    if observation.selected_act is not None:
        return "ACT_WRONG"
    if observation.listed_acts:
        return "ACT_AMBIGUOUS"
    discovery, ru = observation.discovery, observation.ru
    if discovery is not None and discovery["status"] in ("unavailable", "no_coverage", "unknown"):
        return {
            "unavailable": "DISCOVERY_UNAVAILABLE",
            "no_coverage": "DISCOVERY_NO_COVERAGE",
            "unknown": "DISCOVERY_UNKNOWN",
        }[str(discovery["status"])]
    if ru is not None and ru["status"] in ("unavailable", "unknown") and (discovery is None or discovery["status"] == "no_match"):
        return "RU_UNAVAILABLE"
    if observation.other_acts:
        return "ACT_ONLY_NOT_BINDING"
    return "NO_ACT_FOUND"


def missing_channels(frozen: Mapping[str, Any]) -> list[str]:
    """Kanały odkrycia bez zamrożonej odpowiedzi; ``frozen.channels_complete`` deklaruje scenariusz kompletny."""
    if frozen.get("channels_complete"):
        return []
    return [channel for channel in ("kimpzp", "ru") if not frozen.get(channel)]


def score_case(
    case: Mapping[str, Any],
    observation: Observation | None,
    documents: Mapping[str, LoadedDocument],
    document_urls: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Statusy pięciu etapów dla przypadku z kompletną prawdą; porażki dostają też ``mpzp_code`` z toru."""
    stages = _score_stages(case, observation, documents, document_urls)
    gate = observation.production_gate_code if observation is not None else None
    for name, stage in stages.items():
        check_reason(name, stage["status"], stage["code"])
        if stage["status"] == FAIL:
            stage["mpzp_code"] = production_code_for(name, gate)
    return stages


def _score_stages(
    case: Mapping[str, Any],
    observation: Observation | None,
    documents: Mapping[str, LoadedDocument],
    document_urls: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Statusy pięciu etapów dla przypadku z kompletną prawdą (``plan_exists`` = prawda)."""
    truth = case["truth"]
    stages: dict[str, dict[str, Any]] = {name: _stage(NOT_REACHED) for name in STAGES}
    frozen = case["frozen"]
    if observation is None or not (frozen.get("kimpzp") or frozen.get("ru")):
        stages["act"] = _stage(NOT_EVALUABLE, "FROZEN_RESPONSE_MISSING", note=frozen.get("gap"))
        return stages
    # a) akt
    wanted = resolution_key(str(truth["resolution_number"]))
    if observation.selected_act is not None and resolution_key(observation.selected_act) == wanted:
        stages["act"] = _stage(PASS, selected=observation.selected_act)
    else:
        code = _act_codes(observation)
        if code == "ACT_AMBIGUOUS" and wanted in {resolution_key(item) for item in observation.listed_acts}:
            code = "ACT_AMBIGUOUS_TRUTH_LISTED"
        missing = missing_channels(frozen)
        if missing:
            # Brakujący kanał mógł wskazać właściwy akt — to luka fixtures, a nie porażka toru.
            stages["act"] = _stage(NOT_EVALUABLE, "FROZEN_RESPONSE_MISSING", would_be=code, missing_channels=missing)
        else:
            stages["act"] = _stage(FAIL, code, selected=observation.selected_act, listed=observation.listed_acts)
        return stages
    # b) dokument
    url = observation.document_url
    if not url:
        stages["document"] = _stage(
            FAIL,
            "DOCUMENT_URL_MISSING",
            production_code=observation.production_gate_code,
            ru_link_available=bool(observation.ru_document_url),
        )
        return stages
    entry = document_urls.get(url)
    if entry is None:
        stages["document"] = _stage(NOT_EVALUABLE, "FROZEN_DOCUMENT_MISSING", url=url)
        return stages
    if "error" in entry:
        stages["document"] = _stage(FAIL, "DOCUMENT_FETCH_FAILED", url=url, error=entry["error"])
        return stages
    if entry["document"] != truth["document"]:
        stages["document"] = _stage(FAIL, "DOCUMENT_WRONG", url=url, got=entry["document"], wanted=truth["document"])
        return stages
    stages["document"] = _stage(PASS, url=url)
    # c) symbole
    wanted_symbols = {symbol_key(zone["symbol"]) for zone in truth["zones"]}
    got_symbols = {symbol_key(symbol) for symbol in observation.symbols}
    if not got_symbols:
        stages["symbol"] = _stage(FAIL, "SYMBOL_NOT_PROVIDED", production_code=observation.production_gate_code)
        return stages
    if got_symbols == wanted_symbols:
        stages["symbol"] = _stage(PASS, symbols=sorted(observation.symbols))
    else:
        if got_symbols.isdisjoint(wanted_symbols):
            code = "SYMBOL_MISMATCH"
        elif got_symbols > wanted_symbols:
            code = "SYMBOL_EXTRA"
        elif got_symbols < wanted_symbols:
            code = "SYMBOL_INCOMPLETE"
        else:
            code = "SYMBOL_MISMATCH"
        stages["symbol"] = _stage(FAIL, code, got=sorted(observation.symbols), wanted=sorted(z["symbol"] for z in truth["zones"]))
        return stages
    # d) sekcja
    parse = observation.parse
    if parse is None:
        stages["section"] = _stage(NOT_EVALUABLE, "FROZEN_DOCUMENT_MISSING", url=url)
        return stages
    if parse["status"] == "failed":
        stages["section"] = _stage(FAIL, "PARSER_FAILED", warnings=parse["warning_codes"])
        return stages
    section_codes: list[str | None] = []
    zone_results: dict[str, Mapping[str, Any]] = {}
    for zone in truth["zones"]:
        result = next((z for z in parse["zones"] if symbol_key(z["symbol"]) == symbol_key(zone["symbol"])), None)
        zone_results[zone["symbol"]] = result or {}
        section_codes.append(_section_code(zone, result, parse))
    failing = [code for code in section_codes if code]
    if failing:
        stages["section"] = _stage(FAIL, failing[0], per_zone={z["symbol"]: c for z, c in zip(truth["zones"], section_codes)})
        return stages
    stages["section"] = _stage(PASS)
    # e) wartości
    value_checks: list[dict[str, Any]] = []
    for zone in truth["zones"]:
        result = zone_results[zone["symbol"]]
        for expected in zone.get("expected") or []:
            value_checks.append(_check_value(zone, expected, result))
        if zone.get("expected_reason") and result.get("parameters"):
            value_checks.append({"zone": zone["symbol"], "name": "*", "ok": False, "code": "VALUE_UNEXPECTED"})
    bad = [check for check in value_checks if not check["ok"]]
    matched = len(value_checks) - len(bad)
    if bad:
        order = {code: index for index, code in enumerate(VALUE_REASON_ORDER)}
        code = sorted((c["code"] for c in bad), key=lambda item: order.get(item, len(order)))[0]
        stages["value"] = _stage(FAIL, code, matched=matched, expected=len(value_checks), checks=value_checks)
    else:
        stages["value"] = _stage(PASS, matched=matched, expected=len(value_checks), checks=value_checks)
    return stages


def _section_code(zone: Mapping[str, Any], result: Mapping[str, Any] | None, parse: Mapping[str, Any]) -> str | None:
    """Kod porażki etapu „sekcja” dla jednej strefy z prawdy (``None`` = poprawnie)."""
    symbol = zone["symbol"]
    reason = zone.get("expected_reason")
    parameters = list(result["parameters"]) if result else []
    codes = set(parse.get("zone_warning_codes", {}).get(symbol, [])) | set(parse.get("zone_warning_codes", {}).get(
        (result or {}).get("symbol", symbol), []
    ))
    if reason is not None:
        if parameters:
            return "ZONE_VALUES_RETURNED_FOR_ABSENT_ZONE"
        return None if (reason in codes or reason in parse["warning_codes"]) else "ZONE_REASON_NOT_REPORTED"
    section = zone["section"]
    first, last = int(section["first_page"]), int(section["last_page"])
    if result is None or (not parameters and result.get("evidence_page") is None):
        return "ZONE_NOT_FOUND_IN_RESULT"
    evidence_page = result.get("evidence_page")
    if evidence_page is not None and not first <= evidence_page <= last:
        return "ZONE_EVIDENCE_OUTSIDE_SECTION"
    outside = [p for p in parameters if p["page"] is not None and not first <= p["page"] <= last]
    if outside:
        return "VALUES_OUTSIDE_SECTION"
    return None


def _check_value(zone: Mapping[str, Any], expected: Mapping[str, Any], result: Mapping[str, Any]) -> dict[str, Any]:
    name = expected["name"]
    section = zone["section"]
    first, last = int(section["first_page"]), int(section["last_page"])
    candidates = [p for p in result.get("parameters", []) if p["name"] == name]
    base = {"zone": zone["symbol"], "name": name}
    if not candidates:
        return {**base, "ok": False, "code": "VALUE_NOT_RETURNED"}
    wanted = expected.get("normalized_value")
    if wanted is not None:
        by_value = [p for p in candidates if values_equal(wanted, p["value"])]
    else:
        by_value = [
            p for p in candidates if quote_matches(expected["quote"], f"{p.get('source_text') or ''} {p.get('value') or ''}")
        ]
    if not by_value:
        return {**base, "ok": False, "code": "VALUE_WRONG", "got": [p["value"] for p in candidates][:5]}
    in_section = [p for p in by_value if p["page"] is not None and first <= p["page"] <= last]
    if not in_section:
        return {**base, "ok": False, "code": "CITATION_PAGE_OUTSIDE_SECTION", "pages": sorted({p["page"] for p in by_value if p["page"]})}
    cited = [p for p in in_section if quote_matches(expected["quote"], p.get("source_text") or "")]
    if not cited:
        return {**base, "ok": False, "code": "CITATION_TEXT_MISMATCH"}
    return {**base, "ok": True, "code": None}


NEGATIVE_REASONS = frozenset({"ACT_CLAIMED_WITHOUT_PLAN", "NO_PLAN_INCONCLUSIVE", "FROZEN_RESPONSE_MISSING"})


def score_negative(observation: Observation | None, frozen: Mapping[str, Any]) -> dict[str, Any]:
    """Przypadek bez planu: poprawnie, gdy tor nie wskazuje aktu, a zamrożone kanały odpowiadają „brak wyniku”."""
    if observation is None or not (frozen.get("kimpzp") or frozen.get("ru")):
        return {"status": NOT_EVALUABLE, "code": "FROZEN_RESPONSE_MISSING"}
    if missing_channels(frozen) and not (observation.selected_act or observation.listed_acts):
        return {"status": NOT_EVALUABLE, "code": "FROZEN_RESPONSE_MISSING", "missing_channels": missing_channels(frozen)}
    claimed = observation.selected_act or (observation.discovery or {}).get("plan_id") or (observation.listed_acts or None)
    if claimed:
        return {"status": FAIL, "code": "ACT_CLAIMED_WITHOUT_PLAN", "claimed": claimed}
    statuses = [str(channel["status"]) for channel in (observation.discovery, observation.ru) if channel is not None]
    if any(status != "no_match" for status in statuses):
        # Błąd usługi albo brak serwisu nie jest rozpoznaniem „brak planu”.
        return {"status": FAIL, "code": "NO_PLAN_INCONCLUSIVE", "channel_statuses": statuses}
    return {"status": PASS, "code": None}


# --- lejek i raport -----------------------------------------------------------------------------------------


def _fraction(k: int, n: int, empty_reason: str) -> dict[str, Any]:
    """Odsetek zawsze z licznikiem i mianownikiem; pusty mianownik to ``null`` z powodem, nigdy 0."""
    return {
        "k": k,
        "n": n,
        "rate": _rate(k, n),
        "wilson": wilson_interval(k, n),
        "wilson_level": CONFIDENCE_LEVEL,
        "null_reason": None if n else empty_reason,
    }


def funnel_counts(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Zagnieżdżony lejek z przypadków (każdy ma ``stages``): n, k, nie-do-oceny i odsetki na każdym etapie."""
    entering = list(rows)
    total = len(entering)
    stages_out: dict[str, Any] = {}
    product: float | None = 1.0
    empty_stage: str | None = None
    for name in STAGES:
        for row in entering:
            check_reason(name, row["stages"][name]["status"], row["stages"][name]["code"])
        evaluable = [r for r in entering if r["stages"][name]["status"] in (PASS, FAIL)]
        passed = [r for r in evaluable if r["stages"][name]["status"] == PASS]
        not_evaluable = [r for r in entering if r["stages"][name]["status"] == NOT_EVALUABLE]
        if evaluable:
            empty_reason = None
        elif not_evaluable:
            empty_reason = "ALL_ENTERING_CASES_NOT_EVALUABLE"
        elif total:
            empty_reason = "NO_CASE_PASSED_EARLIER_STAGES"
        else:
            empty_reason = "NO_CASES_IN_FUNNEL"
        stages_out[name] = {
            **_fraction(len(passed), len(evaluable), str(empty_reason)),
            "entering": len(entering),
            "not_evaluable": len(not_evaluable),
            "cumulative_k": len(passed),
            "cumulative_n": total,
            "cumulative_rate": _rate(len(passed), total),
            "reasons": dict(sorted(Counter(r["stages"][name]["code"] for r in evaluable if r["stages"][name]["status"] == FAIL).items())),
            "not_evaluable_reasons": dict(sorted(Counter(r["stages"][name]["code"] for r in not_evaluable).items())),
        }
        if stages_out[name]["rate"] is None:
            product = None
            empty_stage = empty_stage or name
        elif product is not None:
            product *= stages_out[name]["k"] / stages_out[name]["n"]
        entering = passed
    last = stages_out[STAGES[-1]]
    undecided = sum(1 for r in rows if any(r["stages"][name]["status"] == NOT_EVALUABLE for name in STAGES))
    decided = _fraction(last["k"], total - undecided, "NO_CASE_WITH_DECIDED_PATH")
    product_out: dict[str, Any] = {
        "rate": round(product, 4) if product is not None else None,
        "factors": [{"stage": name, "k": stages_out[name]["k"], "n": stages_out[name]["n"]} for name in STAGES],
        "k": None,
        "n": None,
        "wilson": None,
        "wilson_level": CONFIDENCE_LEVEL,
        "null_reason": None if product is not None else f"EMPTY_DENOMINATOR_AT_STAGE:{empty_stage}",
        "wilson_null_reason": None,
    }
    # Iloczyn odsetków ma przedział Wilsona tylko wtedy, gdy sam jest ułamkiem k/n (brak przypadków nie do oceny);
    # inaczej nie jest proporcją z próby i przedział Wilsona nie istnieje (zostaje bootstrap po gminach).
    if product is not None and not undecided:
        product_out.update(k=decided["k"], n=decided["n"], wilson=decided["wilson"])
    else:
        product_out["wilson_null_reason"] = (
            "PRODUCT_UNDEFINED" if product is None else "PRODUCT_IS_NOT_A_SAMPLE_PROPORTION_WITH_NOT_EVALUABLE_CASES"
        )
    return {
        "cases": total,
        "stages": stages_out,
        "product_of_rates": product_out["rate"],
        "product": product_out,
        "path_decided": {**decided, "not_evaluable": undecided},
        "end_to_end": _fraction(last["k"], total, "NO_CASES_IN_FUNNEL"),
    }


def reason_summary(funnel_rows: Sequence[Mapping[str, Any]], negatives: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Wszystkie odpadnięcia pogrupowane: etap, rodzaj, kod oceny i kod zgłoszony przez tor (``null`` = cisza)."""
    counted: Counter[tuple[str, str, str, str]] = Counter()
    for row in funnel_rows:
        for name in STAGES:
            stage = row["stages"][name]
            if stage["status"] in (FAIL, NOT_EVALUABLE):
                counted[(name, stage["status"], stage["code"], stage.get("mpzp_code") or "")] += 1
    for row in negatives:
        if row["status"] in (FAIL, NOT_EVALUABLE):
            counted[("no_plan", row["status"], row["code"], row.get("mpzp_code") or "")] += 1
    order = {name: index for index, name in enumerate((*STAGES, "no_plan"))}
    return [
        {"stage": stage, "status": status, "code": code, "mpzp_code": mpzp or None, "count": counted[(stage, status, code, mpzp)]}
        for stage, status, code, mpzp in sorted(counted, key=lambda key: (order[key[0]], key[1], key[2], key[3]))
    ]


def _bootstrap_statistic(rows: Sequence[Mapping[str, Any]]) -> dict[str, float | None]:
    counts = funnel_counts(rows)
    stats: dict[str, float | None] = {name: counts["stages"][name]["rate"] for name in STAGES}
    stats["end_to_end"] = counts["end_to_end"]["rate"]
    stats["product_of_rates"] = counts["product_of_rates"]
    return stats


def score_corpus(
    truth: Mapping[str, Any], mode: str, reader: FixtureReader, *, only: Iterable[str] | None = None
) -> dict[str, Any]:
    """Pełny bieg lejka dla jednego trybu parsera (``legacy`` albo ``v3``); wynik jest deterministyczny."""
    if mode not in PARSER_MODES:
        raise FunnelError(f"tryb {mode!r} nie jest deterministyczny; dostępne: {PARSER_MODES}")
    documents = {doc_id: load_document(reader, doc_id, entry) for doc_id, entry in (truth.get("documents") or {}).items()}
    document_urls = truth.get("document_urls") or {}
    selected = set(only) if only else None
    funnel_rows: list[dict[str, Any]] = []
    negatives: list[dict[str, Any]] = []
    observed: list[dict[str, Any]] = []
    for case in truth["cases"]:
        if selected is not None and case["case_id"] not in selected:
            continue
        frozen = case["frozen"]
        runnable = bool(frozen.get("kimpzp") or frozen.get("ru"))
        observation = asyncio.run(observe_case(case, mode, reader, documents, document_urls)) if runnable else None
        head = {
            "case_id": case["case_id"],
            "parcel_identifier": case["parcel_identifier"],
            "municipality": case["municipality"],
            "review": case["annotation"]["independent_human_review"],
        }
        truth_case = case["truth"]
        if truth_case["status"] == "partial":
            observed.append({**head, "reason": truth_case.get("partial_reason"), "observation": _observation_dict(observation)})
        elif truth_case["plan_exists"] is False:
            scored = score_negative(observation, frozen)
            if scored["code"] is not None and scored["code"] not in NEGATIVE_REASONS:
                raise FunnelError(f"nieznany kod przyczyny przypadku bez planu: {scored['code']!r}")
            if scored["status"] == FAIL:
                scored["mpzp_code"] = production_code_for("act", observation.production_gate_code if observation else None)
            negatives.append({**head, **scored, "observation": _observation_dict(observation)})
        else:
            funnel_rows.append(
                {**head, "stages": score_case(case, observation, documents, document_urls), "observation": _observation_dict(observation)}
            )
    counts = funnel_counts(funnel_rows)
    intervals = bootstrap_by_group(funnel_rows, "municipality", _bootstrap_statistic)
    for name in STAGES:
        counts["stages"][name]["bootstrap_municipality"] = intervals.get(name)
    counts["end_to_end"]["bootstrap_municipality"] = intervals.get("end_to_end")
    counts["product_bootstrap_municipality"] = intervals.get("product_of_rates")
    counts["municipalities"] = len({row["municipality"] for row in funnel_rows})
    return {
        "mode": mode,
        "funnel": counts,
        "values": _value_metrics(funnel_rows),
        "reason_summary": reason_summary(funnel_rows, negatives),
        "by_municipality": {
            municipality: funnel_counts([r for r in funnel_rows if r["municipality"] == municipality])["end_to_end"]
            for municipality in sorted({r["municipality"] for r in funnel_rows})
        },
        "negatives": _negatives_summary(negatives),
        "observed_only": observed,
        "truth_review": dict(
            sorted(Counter(row["review"] for row in [*funnel_rows, *negatives, *observed]).items())
        ),
        "cases": funnel_rows,
    }


def _observation_dict(observation: Observation | None) -> dict[str, Any] | None:
    if observation is None:
        return None
    return {
        "discovery": observation.discovery,
        "ru": observation.ru,
        "selected_act": observation.selected_act,
        "listed_acts": observation.listed_acts,
        "other_acts": observation.other_acts,
        "document_url": observation.document_url,
        "ru_document_url": observation.ru_document_url,
        "production_gate_code": observation.production_gate_code,
        "document_channel": observation.document_channel,
        "symbols_channel": observation.symbols_channel,
        "candidate_outcome": observation.candidate_outcome,
        "chain_outcome": observation.chain_outcome,
        "symbols": observation.symbols,
        "parse_status": observation.parse["status"] if observation.parse else None,
    }


def _negatives_summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    evaluable = [r for r in rows if r["status"] in (PASS, FAIL)]
    correct = sum(1 for r in evaluable if r["status"] == PASS)
    return {
        "cases": len(rows),
        "n": len(evaluable),
        "correct": correct,
        "rate": _rate(correct, len(evaluable)),
        "wilson": wilson_interval(correct, len(evaluable)),
        "wilson_level": CONFIDENCE_LEVEL,
        "null_reason": None if evaluable else "NO_EVALUABLE_NO_PLAN_CASES",
        "not_evaluable": sum(1 for r in rows if r["status"] == NOT_EVALUABLE),
        "rows": [{k: v for k, v in r.items() if k != "observation"} for r in rows],
    }


def _value_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Poziom parametrów: ile oczekiwanych wartości wróciło poprawnie (z cytatem) na całym torze."""
    expected_total = 0
    matched = 0
    reasons: Counter[str] = Counter()
    for row in rows:
        value_stage = row["stages"]["value"]
        for check in value_stage.get("checks", []):
            if check["name"] == "*":
                continue
            expected_total += 1
            if check["ok"]:
                matched += 1
            else:
                reasons[check["code"]] += 1
    return {
        "reached_stage_value": {
            "expected": expected_total,
            "matched": matched,
            "rate": _rate(matched, expected_total),
            "wilson": wilson_interval(matched, expected_total),
            "wilson_level": CONFIDENCE_LEVEL,
            "null_reason": None if expected_total else "NO_EXPECTED_VALUE_REACHED_STAGE",
            "reasons": dict(sorted(reasons.items())),
        }
    }


BLIND_DATASET = "mpzp-blind"


def is_blind_truth(truth: Mapping[str, Any]) -> bool:
    """Prawda zbioru ślepego: oznaczenie konwertera albo identyfikatory ``blind-*`` (także po usunięciu oznaczenia)."""
    return truth.get("dataset") == BLIND_DATASET or any(
        str(case.get("case_id", "")).startswith("blind-") for case in truth.get("cases") or []
    )


def data_label(truth: Mapping[str, Any]) -> str:
    return "blind" if is_blind_truth(truth) else "development"


def run_repeated(
    truth_path: Path, modes: Sequence[str], repeat: int, *, fixtures_root: Path = FIXTURES_ROOT, only: Iterable[str] | None = None
) -> dict[str, Any]:
    """``repeat`` kolejnych biegów; raport pierwszego z zapisem, ile biegów porównano i czy skróty były równe."""
    selected = list(only) if only else None
    reports = [run_corpus(truth_path, modes, fixtures_root=fixtures_root, only=selected) for _ in range(max(1, repeat))]
    digests = [report["determinism_digest"] for report in reports]
    report = reports[0]
    # poza skrótem: liczba sprawdzeń nie jest częścią wyniku
    report["determinism"] = {"runs": len(digests), "identical": len(set(digests)) == 1, "digests": digests}
    return report


def run_corpus(truth_path: Path, modes: Sequence[str], *, fixtures_root: Path = FIXTURES_ROOT, only: Iterable[str] | None = None) -> dict[str, Any]:
    """Waliduje prawdę, uruchamia tryby i zwraca raport z skrótem determinizmu (bez pól zależnych od czasu)."""
    reader = FixtureReader(fixtures_root)
    truth = load_truth(truth_path)
    errors = validate_truth(truth, reader)
    if errors:
        raise FunnelError("prawda podstawowa niespójna:\n- " + "\n- ".join(errors))
    results = {mode: score_corpus(truth, mode, reader, only=only) for mode in modes}
    payload = {
        "schema_version": SCHEMA_VERSION,
        "data_label": data_label(truth),
        "confidence": {"method": "wilson", "level": CONFIDENCE_LEVEL, "z": WILSON_Z},
        "parser_versions": {"legacy": MPZP_PARSER_VERSION, "v3": MPZP_PARSER_VERSION_BLOCKS},
        "truth_file": truth_path.name,
        "truth_description": truth.get("description"),
        "truth_sha256": sha256_hex(truth_path.read_bytes()),
        "inputs_sha256": reader.inputs_sha256(),
        "results": results,
    }
    payload["determinism_digest"] = sha256_hex(canonical_json(payload).encode("utf-8"))
    return payload


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def _interval(value: Sequence[float] | None) -> str:
    return "—" if not value else f"[{value[0] * 100:.1f}%; {value[1] * 100:.1f}%]"


def _fraction_text(item: Mapping[str, Any]) -> str:
    if item.get("rate") is None:
        return f"{item.get('k', item.get('correct'))}/{item['n']} = — ({item.get('null_reason')})"
    return f"{item['k']}/{item['n']} = {_pct(item['rate'])}"


def render_markdown(report: Mapping[str, Any]) -> str:
    """Raport Markdown; raport bez pól ``cases`` (zbiór ślepy) pokazuje wyłącznie liczby zbiorcze."""
    label = report.get("data_label", "development")
    lines = [
        "# Lejek „od działki” — ewaluator MPZP (MP-02)",
        "",
        "> **Zbiór ślepy v2 — wyłącznie wyniki zbiorcze.** Szczegóły przypadków zapisano poza repozytorium."
        if label == "blind"
        else "> **Dane rozwojowe — to nie jest wynik na zbiorze ślepym** i nie mierzy jakości toru.",
        "",
        f"Prawda podstawowa: `{report['truth_file']}` (`{report['truth_sha256'][:12]}`). "
        f"Skrót determinizmu: `{report['determinism_digest']}`"
        + (
            f" (biegi: {report['determinism']['runs']}, identyczne)."
            if report.get("determinism", {}).get("identical")
            else "."
        ),
        "",
        f"Przedziały: Wilson, poziom ufności {int(CONFIDENCE_LEVEL * 100)}% (z = {WILSON_Z}); bootstrap percentylowy po gminach.",
        "",
    ]
    for mode, result in report["results"].items():
        review = result["truth_review"]
        lines += [f"## Tryb `{mode}`", ""]
        if review.get("pending"):
            lines += [
                f"> Uwaga: {review['pending']} przypadków ma niezweryfikowaną prawdę podstawową "
                "(`independent_human_review: pending`) — liczby nie są wynikiem pomiaru jakości.",
                "",
            ]
        funnel = result["funnel"]
        lines += [
            f"Przypadki w lejku: {funnel['cases']} (gminy: {funnel['municipalities']}). "
            "Mianownik etapu = przypadki, które doszły do etapu i mają zamrożoną odpowiedź.",
            "",
            "| Etap | k/n | odsetek | Wilson 95% | bootstrap po gminach | skumulowany k/N | nie do oceny | przyczyny porażek |",
            "|---|---:|---:|---|---|---:|---:|---|",
        ]
        for name in STAGES:
            stage = funnel["stages"][name]
            reasons = ", ".join(f"{code}={count}" for code, count in stage["reasons"].items()) or "—"
            rate = _pct(stage["rate"]) if stage["rate"] is not None else f"— ({stage['null_reason']})"
            lines.append(
                f"| {name}: {STAGE_LABELS[name]} | {stage['k']}/{stage['n']} | {rate} | "
                f"{_interval(stage['wilson'])} | {_interval(stage['bootstrap_municipality'])} | "
                f"{stage['cumulative_k']}/{stage['cumulative_n']} | {stage['not_evaluable']} | {reasons} |"
            )
        product = funnel["product"]
        factors = " × ".join(f"{f['k']}/{f['n']}" for f in product["factors"])
        product_value = _pct(product["rate"]) if product["rate"] is not None else f"— ({product['null_reason']})"
        product_interval = (
            _interval(product["wilson"]) if product["wilson"] else f"— ({product['wilson_null_reason']})"
        )
        decided = funnel["path_decided"]
        end = funnel["end_to_end"]
        lines += [
            "",
            f"Iloczyn odsetków etapów: {factors} = {product_value}; Wilson {product_interval}; "
            f"bootstrap {_interval(funnel['product_bootstrap_municipality'])}.",
            "",
            f"Cały tor wśród przypadków rozstrzygniętych: {_fraction_text(decided)}, Wilson {_interval(decided['wilson'])} "
            f"(nie do oceny: {decided['not_evaluable']}).",
            "",
            f"Cały tor, przypadki nie do oceny liczone jako porażka: {_fraction_text(end)}, "
            f"Wilson {_interval(end['wilson'])}, bootstrap {_interval(end['bootstrap_municipality'])}.",
            "",
        ]
        values = result["values"]["reached_stage_value"]
        values_rate = _pct(values["rate"]) if values["rate"] is not None else f"— ({values['null_reason']})"
        lines.append(
            f"Wartości oczekiwane w przypadkach, które doszły do etapu „wartość”: {values['matched']}/{values['expected']} "
            f"({values_rate}, Wilson {_interval(values['wilson'])})."
        )
        negatives = result["negatives"]
        if negatives["cases"]:
            lines.append(
                f"Przypadki bez planu: poprawnie {negatives['correct']}/{negatives['n']} "
                f"(nie do oceny: {negatives['not_evaluable']})."
            )
        lines += [
            "",
            "Zestawienie przyczyn (`mpzp_code` = kod zgłoszony przez tor; „—” = tor nie zgłosił nic):",
            "",
            "| Etap | rodzaj | kod | mpzp_code | liczba |",
            "|---|---|---|---|---:|",
        ]
        for item in result["reason_summary"]:
            mpzp = f"`{item['mpzp_code']}`" if item["mpzp_code"] else "—"
            lines.append(f"| {item['stage']} | {item['status']} | `{item['code']}` | {mpzp} | {item['count']} |")
        if result.get("observed_only"):
            lines += ["", "Przypadki z niepełną prawdą (tylko obserwacja, poza liczbami):", ""]
            for row in result["observed_only"]:
                obs = row["observation"] or {}
                lines.append(
                    f"- `{row['case_id']}`: akt wybrany `{obs.get('selected_act')}`, akty `{obs.get('listed_acts')}`, "
                    f"adres `{obs.get('document_url')}`, symbole `{obs.get('symbols')}` — {row['reason']}"
                )
        if result.get("cases"):
            lines += ["", "| Przypadek | akt | dokument | symbol | sekcja | wartość |", "|---|---|---|---|---|---|"]
            for row in result["cases"]:
                cells = []
                for name in STAGES:
                    stage = row["stages"][name]
                    cells.append(stage["status"] if not stage["code"] else f"{stage['status']} `{stage['code']}`")
                lines.append(f"| `{row['case_id']}` | " + " | ".join(cells) + " |")
        lines.append("")
    return "\n".join(lines)
