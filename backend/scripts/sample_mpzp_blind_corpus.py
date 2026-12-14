#!/usr/bin/env python3
"""Warstwowe losowanie aktów MPZP z Rejestru Urbanistycznego do zbioru ślepego v2 (MP-01).

Skrypt zbiera wyłącznie **metadane** aktów (`app-mpzp:AktPlanowaniaPrzestrzennego`) i ich
dokumentów uchwalających (`app-mpzp:DokumentFormalny`) z publicznej usługi WFS. Nie pobiera
samych uchwał (PDF/HTML) — lista kandydatów wymaga zatwierdzenia właściciela przed pobraniem
(`docs/evaluation/mpzp_corpus_v2_source_plan.md`).

Plan losowania (wszystko jawne i powtarzalne przy tym samym ziarnie i tym samym stanie rejestru):

1. Warstwa = województwo (dwie pierwsze cyfry TERYT w przestrzeni nazw identyfikatora aktu).
   Liczebność warstwy: jedno żądanie `resultType=hits` z filtrem na przestrzeń nazw.
2. Liczba losowań na województwo ~ pierwiastek z liczebności warstwy (metoda największych reszt),
   żeby duże województwa nie zdominowały próby, a małe były reprezentowane.
3. W warstwie losowane są różne pozycje (`startIndex`, `count=1`) z jawnym ziarnem.
4. Z puli losowań odrzuca się (z zapisanym powodem): gminy już użyte w poprzednich korpusach,
   akty bez dokumentu uchwalającego lub bez łącza, akty inne niż miejscowy plan, akty
   nieobowiązujące, duplikaty aktu i dokumentu.
5. Z ważnej puli wybiera się zachłannie, w kolejności losowania, kandydatów tak, żeby
   zachować limity: liczba aktów na gminę, udział województwa oraz kwoty roku uchwały
   (przed 2004 / 2004–2015 / po 2015) i klasy wielkości gminy.

Ograniczenia, które plik wynikowy powtarza w polu `limitations`:

* **Wielkość gminy** nie wynika z TERYT. Z kodu da się wyprowadzić tylko klasę
  „miasto na prawach powiatu” (kod powiatu >= 61) kontra „gmina w powiecie ziemskim”. Rzeczywiste
  zaludnienie wymaga zewnętrznego pliku (`--population-csv`, kolumny `teryt,population`).
* **Format dokumentu** (tekst PDF / tabela / skan / HTML) jest znany dopiero po pobraniu —
  rozstrzyga go przesiew po zatwierdzeniu, a nie ten skrypt. Wskazuje na niego tylko rozszerzenie łącza.
* Rejestr zawiera wersje aktu; liczebność warstwy liczy wersje, nie akty, więc prawdopodobieństwa
  wyboru są przybliżone. Waga projektowa kandydata = liczebność warstwy / liczba losowań w warstwie.

Zapytania: 16 żądań `hits` + tyle losowań, ile potrzeba (domyślnie ok. 1,5 × liczba kandydatów)
+ kilka paczek dokumentów, z pauzą między żądaniami i twardym limitem `--max-requests`.
TLS jest zawsze weryfikowany. Przykład:

    python3 backend/scripts/sample_mpzp_blind_corpus.py --seed 20261124 --candidates 40 \\
        --output-prefix docs/evaluation/mpzp_blind_stage1_candidates_proposal
"""

from __future__ import annotations

import argparse
import csv
import http.client
import json
import math
import random
import re
import ssl
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.shared.safe_xml import fromstring_safe  # noqa: E402  (jedyna droga parsowania XML z sieci, #382)

WFS_URL = "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-mpzp/wfs"
TYPE_ACT = "app-mpzp:AktPlanowaniaPrzestrzennego"
TYPE_DOCUMENT = "app-mpzp:DokumentFormalny"
NS = {
    "wfs": "http://www.opengis.net/wfs/2.0",
    "gml": "http://www.opengis.net/gml/3.2",
    "app": "https://www.gov.pl/static/zagospodarowanieprzestrzenne/schemas/app/3.0",
    "xlink": "http://www.w3.org/1999/xlink",
    "gmd": "http://www.isotc211.org/2005/gmd",
    "gco": "http://www.isotc211.org/2005/gco",
}
XLINK_HREF = f"{{{NS['xlink']}}}href"
PLAN_TYPE_LOCAL = "miejscowyPlanZagospodarowaniaPrzestrzennego"
LEGAL_FORCE = "legalForce"

VOIVODESHIPS = {
    "02": "dolnośląskie", "04": "kujawsko-pomorskie", "06": "lubelskie", "08": "lubuskie",
    "10": "łódzkie", "12": "małopolskie", "14": "mazowieckie", "16": "opolskie",
    "18": "podkarpackie", "20": "podlaskie", "22": "pomorskie", "24": "śląskie",
    "26": "świętokrzyskie", "28": "warmińsko-mazurskie", "30": "wielkopolskie", "32": "zachodniopomorskie",
}

# Gminy użyte w poprzednich korpusach (docs/evaluation/mpzp_corpus_v2_source_plan.md, pkt 1).
# Kody TERYT (6 cyfr) podano tylko tam, gdzie są pewne (miasta na prawach powiatu); pozostałe gminy
# wyklucza dopasowanie nazwy w tytule aktu, dokumencie i organie uchwalającym.
EXCLUDED_GMINA_NAMES = (
    "Kraków", "Legnica", "Łódź", "Bielsko-Biała", "Stare Miasto", "Warszawa", "Białystok", "Szczytno",
    "Ostrów Wielkopolski", "Raszków", "Krzemieniewo", "Mogilany", "Pisz",
)
EXCLUDED_TERYT = {
    "126101": "Kraków", "026201": "Legnica", "106101": "Łódź", "246101": "Bielsko-Biała",
    "146501": "Warszawa", "206101": "Białystok",
}

YEAR_BANDS = ("przed 2004", "2004-2015", "po 2015")
SIZE_CLASSES = ("miasto na prawach powiatu", "gmina w powiecie ziemskim")

LIMITATIONS = (
    "Wielkość gminy nie wynika z TERYT: klasa wielkości to tylko miasto na prawach powiatu "
    "(kod powiatu >= 61) kontra gmina w powiecie ziemskim; zaludnienie wymaga pliku --population-csv.",
    "Format dokumentu (tekst PDF, tabela, skan, HTML) jest znany dopiero po pobraniu; skrypt podaje "
    "wyłącznie rozszerzenie łącza jako słabą wskazówkę.",
    "Liczebność warstwy liczy wersje aktów w rejestrze, nie akty; waga projektowa jest przybliżona.",
    "Pozycja startIndex bez sortowania zależy od stanu rejestru: powtórzenie po zmianie danych może "
    "dać inne akty przy tym samym ziarnie; stan z chwili losowania opisuje pole population_by_voivodeship.",
    "Gminy poza rejestrem (np. bez aktów w RU) nie są objęte; dolosowanie z listy usług KIMPZP "
    "jest odrębnym krokiem planu v2.",
)


class RequestBudgetExceeded(RuntimeError):
    """Przekroczono twardy limit żądań do usługi."""


@dataclass
class Candidate:
    act_gml_id: str
    act_local_id: str
    teryt6: str
    voivodeship_code: str
    voivodeship: str
    size_class: str
    population: int | None
    title: str
    status: str
    plan_type: str
    in_force_from: str
    resolution_year: int | None
    year_band: str
    organ: str
    resolution_number: str
    document_gml_id: str
    document_url: str
    url_extension: str
    design_weight: float = 0.0
    draw_order: int = 0
    selection: str = ""  # selected | reserve | rejected
    reason: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


# --- czyste funkcje (testowane bez sieci) -------------------------------------------------------


def clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_name(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold().replace("ł", "l"))
    return re.sub(r"[^a-z0-9]+", " ", "".join(ch for ch in folded if not unicodedata.combining(ch))).strip()


def teryt_from_namespace(namespace: str) -> str | None:
    """`PL.ZIPPZP.3953/280703-MPZP` -> `280703` (6 cyfr: województwo, powiat, gmina)."""
    match = re.search(r"/(\d{6,7})-MPZP\b", namespace)
    return match.group(1)[:6] if match else None


def size_class(teryt6: str) -> str:
    return SIZE_CLASSES[0] if int(teryt6[2:4]) >= 61 else SIZE_CLASSES[1]


def year_band(year: int | None) -> str:
    if year is None:
        return ""
    if year < 2004:
        return YEAR_BANDS[0]
    return YEAR_BANDS[1] if year <= 2015 else YEAR_BANDS[2]


def resolution_year(title: str, number: str, in_force_from: str) -> int | None:
    """Rok uchwały: z tytułu („z dnia … 1996 r.”), z numeru („XXXVII/467/1996”), na końcu z daty wejścia w życie."""
    match = re.search(r"z dnia[^\n]*?(\d{4})\s*r", title)
    if match:
        return int(match.group(1))
    tail = number.strip().rsplit("/", 1)[-1] if "/" in number else ""
    if re.fullmatch(r"\d{4}", tail):
        return int(tail)
    if re.fullmatch(r"\d{2}", tail):
        value = int(tail)
        return 1900 + value if value > 30 else 2000 + value
    if re.match(r"\d{4}-", in_force_from):
        return int(in_force_from[:4])
    return None


def url_extension(url: str) -> str:
    path = urllib.parse.urlparse(url).path.lower()
    match = re.search(r"\.([a-z0-9]{2,5})$", path)
    return match.group(1) if match else ""


def gml_id_for(path: str) -> str:
    return clean(path).replace("/", "_")


def allocate_sqrt(sizes: Mapping[str, int], total: int) -> dict[str, int]:
    """Podział `total` losowań proporcjonalnie do pierwiastka z liczebności (największe reszty, każda niepusta warstwa >= 1)."""
    active = {key: size for key, size in sizes.items() if size > 0}
    if not active:
        return {}
    total = max(total, len(active))
    weights = {key: math.sqrt(size) for key, size in active.items()}
    scale = total / sum(weights.values())
    raw = {key: weights[key] * scale for key in active}
    result = {key: max(1, min(active[key], math.floor(value))) for key, value in raw.items()}
    remainder = total - sum(result.values())
    order = sorted(active, key=lambda key: (raw[key] - math.floor(raw[key]), key), reverse=True)
    index = 0
    while remainder > 0 and order:
        key = order[index % len(order)]
        if result[key] < active[key]:
            result[key] += 1
            remainder -= 1
        index += 1
        if index > 10 * len(order) + total:
            break
    return result


def draw_indices(size: int, count: int, rng: random.Random) -> list[int]:
    return rng.sample(range(size), min(size, count))


def excluded_reason(
    teryt6: str, haystack: str, names: Sequence[str] = EXCLUDED_GMINA_NAMES,
    teryt_map: Mapping[str, str] = EXCLUDED_TERYT, extra_teryt: Iterable[str] = (),
) -> str:
    """Powód wykluczenia gminy użytej w poprzednim korpusie albo pusty ciąg."""
    if teryt6 in teryt_map:
        return f"gmina użyta wcześniej ({teryt_map[teryt6]}, TERYT {teryt6})"
    if teryt6 in set(extra_teryt):
        return f"gmina wykluczona z listy TERYT ({teryt6})"
    normalized = f" {normalize_name(haystack)} "
    for name in names:
        if f" {normalize_name(name)} " in normalized:
            return f"gmina użyta wcześniej (nazwa „{name}” w tytule lub organie)"
    return ""


def parse_acts(xml_bytes: bytes) -> tuple[list[dict[str, str]], int | None]:
    """Metadane aktów z odpowiedzi GetFeature (bez geometrii) i `numberMatched`."""
    root = fromstring_safe(xml_bytes)
    if root.tag.endswith("ExceptionReport"):
        message = " ".join(clean(node.text) for node in root.iter() if node.tag.endswith("ExceptionText"))
        raise RuntimeError(f"wyjątek usługi WFS: {message}")
    matched = root.get("numberMatched")
    acts = []
    for act in root.iter(f"{{{NS['app']}}}AktPlanowaniaPrzestrzennego"):
        def text(path: str) -> str:
            node = act.find(path, NS)
            return clean(node.text) if node is not None else ""

        def href(path: str) -> str:
            node = act.find(path, NS)
            return clean(node.get(XLINK_HREF)) if node is not None else ""

        document_href = href("app:dokumentUchwalajacy")
        acts.append({
            "gml_id": clean(act.get(f"{{{NS['gml']}}}id")),
            "namespace": text("app:idIIP/app:Identyfikator/app:przestrzenNazw"),
            "local_id": text("app:idIIP/app:Identyfikator/app:lokalnyId"),
            "title": text("app:tytul"),
            "plan_type": href("app:typPlanu").rsplit("/", 1)[-1],
            "status": href("app:status").rsplit("/", 1)[-1],
            "in_force_from": text("app:obowiazujeOd"),
            "document_path": document_href.split("/DokumentFormalny/", 1)[1] if "/DokumentFormalny/" in document_href else "",
        })
    return acts, int(matched) if matched and matched.isdigit() else None


def parse_documents(xml_bytes: bytes) -> dict[str, dict[str, str]]:
    root = fromstring_safe(xml_bytes)
    if root.tag.endswith("ExceptionReport"):
        message = " ".join(clean(node.text) for node in root.iter() if node.tag.endswith("ExceptionText"))
        raise RuntimeError(f"wyjątek usługi WFS: {message}")
    documents: dict[str, dict[str, str]] = {}
    for doc in root.iter(f"{{{NS['app']}}}DokumentFormalny"):
        def text(path: str) -> str:
            node = doc.find(path, NS)
            return clean(node.text) if node is not None else ""

        documents[clean(doc.get(f"{{{NS['gml']}}}id"))] = {
            "title": text("app:tytul"),
            "number": text("app:numerIdentyfikacyjny"),
            "organ": text("app:organUstanawiajacy"),
            "url": text("app:lacze"),
        }
    return documents


def build_candidate(
    act: Mapping[str, str], documents: Mapping[str, Mapping[str, str]], population: Mapping[str, int],
    extra_teryt: Iterable[str] = (),
) -> Candidate:
    """Kandydat z aktu i dokumentu; gdy akt odpada, ma `selection` = `rejected` i powód."""
    teryt = teryt_from_namespace(act["namespace"]) or ""
    document_id = gml_id_for(act["document_path"]) if act["document_path"] else ""
    document = documents.get(document_id, {})
    number = document.get("number", "")
    title_for_year = document.get("title", "") or act["title"]
    year = resolution_year(title_for_year, number, act["in_force_from"])
    candidate = Candidate(
        act_gml_id=act["gml_id"], act_local_id=act["local_id"], teryt6=teryt,
        voivodeship_code=teryt[:2], voivodeship=VOIVODESHIPS.get(teryt[:2], "?"),
        size_class=size_class(teryt) if teryt else "", population=population.get(teryt),
        title=act["title"], status=act["status"], plan_type=act["plan_type"],
        in_force_from=act["in_force_from"], resolution_year=year, year_band=year_band(year),
        organ=document.get("organ", ""), resolution_number=number, document_gml_id=document_id,
        document_url=document.get("url", ""), url_extension=url_extension(document.get("url", "")),
    )
    reason = ""
    if not teryt:
        reason = "brak kodu TERYT w przestrzeni nazw aktu"
    elif act["plan_type"] != PLAN_TYPE_LOCAL:
        reason = f"akt nie jest miejscowym planem ({act['plan_type'] or 'brak typu'})"
    elif act["status"] != LEGAL_FORCE:
        reason = f"akt nie jest obowiązujący (status: {act['status'] or 'brak'})"
    elif not document_id:
        reason = "akt bez dokumentu uchwalającego"
    elif not document:
        reason = "dokument uchwalający niezwrócony przez usługę"
    elif not re.match(r"https?://", candidate.document_url):
        reason = "dokument bez łącza http(s)"
    else:
        reason = excluded_reason(
            teryt, " ".join((act["title"], candidate.organ, document.get("title", ""))), extra_teryt=extra_teryt
        )
    if reason:
        candidate.selection, candidate.reason = "rejected", reason
    return candidate


def select_candidates(
    pool: Sequence[Candidate], target: int, *, per_gmina: int = 2, voivodeship_share: float = 0.2,
    band_share: float = 0.4, grodzki_share: float = 0.4,
) -> None:
    """Zachłanny wybór w kolejności losowania; ustawia `selection` na `selected` albo `reserve` (zmienia obiekty)."""
    caps = {
        "voivodeship": max(1, math.ceil(target * voivodeship_share)),
        "band": max(1, math.ceil(target * band_share)),
        "grodzki": max(1, math.ceil(target * grodzki_share)),
    }
    counts: dict[str, Counter[str]] = {key: Counter() for key in ("gmina", "voivodeship", "band", "size", "document")}
    chosen = 0
    for item in sorted((c for c in pool if c.selection != "rejected"), key=lambda c: c.draw_order):
        blocked = ""
        if counts["document"][item.document_gml_id]:
            blocked = "ten sam dokument już wybrany"
        elif counts["gmina"][item.teryt6] >= per_gmina:
            blocked = f"limit {per_gmina} aktów na gminę"
        elif counts["voivodeship"][item.voivodeship_code] >= caps["voivodeship"]:
            blocked = "limit udziału województwa"
        elif counts["band"][item.year_band] >= caps["band"]:
            blocked = "limit udziału przedziału roku"
        elif item.size_class == SIZE_CLASSES[0] and counts["size"][item.size_class] >= caps["grodzki"]:
            blocked = "limit udziału miast na prawach powiatu"
        if chosen >= target or blocked:
            item.selection, item.reason = "reserve", blocked or "nadwyżka ponad liczbę kandydatów"
            continue
        item.selection, item.reason = "selected", ""
        chosen += 1
        counts["gmina"][item.teryt6] += 1
        counts["voivodeship"][item.voivodeship_code] += 1
        counts["band"][item.year_band] += 1
        counts["size"][item.size_class] += 1
        counts["document"][item.document_gml_id] += 1


def summarize(candidates: Sequence[Candidate]) -> dict[str, Any]:
    selected = [c for c in candidates if c.selection == "selected"]
    return {
        "selected": len(selected),
        "reserve": sum(1 for c in candidates if c.selection == "reserve"),
        "rejected": sum(1 for c in candidates if c.selection == "rejected"),
        "gminas": len({c.teryt6 for c in selected}),
        "voivodeships": len({c.voivodeship_code for c in selected}),
        "by_voivodeship": dict(sorted(Counter(c.voivodeship for c in selected).items())),
        "by_year_band": dict(Counter(c.year_band for c in selected)),
        "by_size_class": dict(Counter(c.size_class for c in selected)),
        "by_url_extension": dict(Counter(c.url_extension or "brak" for c in selected)),
        "rejection_reasons": dict(Counter(c.reason.split(" (")[0] for c in candidates if c.selection == "rejected")),
    }


# --- sieć -----------------------------------------------------------------------------------------


class WfsClient:
    """Cienki klient z licznikiem żądań, pauzą i weryfikacją TLS (domyślny kontekst urllib)."""

    def __init__(self, *, max_requests: int, pause: float = 0.6, timeout: float = 60.0, retries: int = 2) -> None:
        self.max_requests = max_requests
        self.retries = retries
        self.pause = pause
        self.timeout = timeout
        self.requests: list[dict[str, Any]] = []

    def get(self, params: Mapping[str, str]) -> bytes:
        base = {"service": "WFS", "version": "2.0.0", "request": "GetFeature"}
        url = f"{WFS_URL}?{urllib.parse.urlencode({**base, **params})}"
        request = urllib.request.Request(url, headers={"User-Agent": "mpzp-blind-corpus-sampler/1.0"})
        meta = {"kind": params.get("resultType", "results"), "type": params.get("typeNames", ""),
                "start_index": params.get("startIndex")}
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            # każda próba, także nieudana, liczy się do limitu żądań
            if len(self.requests) >= self.max_requests:
                raise RequestBudgetExceeded(f"limit {self.max_requests} żądań wyczerpany")
            started = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310 - stały host https
                    body = response.read()
                    status = response.status
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as exc:
                if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, ssl.SSLCertVerificationError):
                    raise  # błędu certyfikatu się nie obchodzi
                last_error = exc
                self.requests.append({**meta, "http_status": None, "error": type(exc).__name__, "bytes": 0,
                                      "seconds": round(time.monotonic() - started, 2)})
                time.sleep(self.pause * (attempt + 2))
                continue
            self.requests.append({**meta, "http_status": status, "bytes": len(body),
                                  "seconds": round(time.monotonic() - started, 2)})
            time.sleep(self.pause)
            return body
        raise RuntimeError(f"żądanie nieudane po {self.retries + 1} próbach: {type(last_error).__name__}")


def voivodeship_filter(code: str) -> str:
    return (
        '<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0">'
        '<fes:PropertyIsLike wildCard="*" singleChar="?" escapeChar="!">'
        "<fes:ValueReference>idIIP/Identyfikator/przestrzenNazw</fes:ValueReference>"
        f"<fes:Literal>*/{code}*-MPZP</fes:Literal></fes:PropertyIsLike></fes:Filter>"
    )


def load_population(path: Path | None) -> dict[str, int]:
    if path is None:
        return {}
    with path.open(encoding="utf-8", newline="") as handle:
        return {row["teryt"].strip()[:6]: int(row["population"]) for row in csv.DictReader(handle)}


def run_sampling(
    fetch: Callable[[Mapping[str, str]], bytes], *, seed: int, candidates_target: int, oversample: float,
    population: Mapping[str, int], extra_teryt: Iterable[str] = (), per_gmina: int = 2,
    doc_batch: int = 25,
) -> dict[str, Any]:
    rng = random.Random(seed)
    sizes: dict[str, int] = {}
    for code in VOIVODESHIPS:
        body = fetch({"typeNames": TYPE_ACT, "resultType": "hits", "filter": voivodeship_filter(code)})
        _, matched = parse_acts(body)
        sizes[code] = matched or 0
    draws_total = math.ceil(candidates_target * oversample)
    allocation = allocate_sqrt(sizes, draws_total)

    drawn: list[dict[str, str]] = []
    weights: dict[str, float] = {}
    order = 0
    for code in sorted(allocation):
        indices = draw_indices(sizes[code], allocation[code], rng)
        weights[code] = sizes[code] / len(indices) if indices else 0.0
        for index in indices:
            body = fetch({
                "typeNames": TYPE_ACT, "count": "1", "startIndex": str(index), "filter": voivodeship_filter(code),
            })
            acts, _ = parse_acts(body)
            for act in acts:
                act["_order"] = str(order)
                act["_voivodeship"] = code
                drawn.append(act)
                order += 1

    # jeden akt = jedna pozycja (rejestr zawiera wersje); pierwsza w kolejności losowania wygrywa
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, str]] = []
    duplicates: list[dict[str, str]] = []
    for act in drawn:
        key = (act["namespace"], act["local_id"])
        (duplicates if key in seen else unique).append(act)
        seen.add(key)

    paths = sorted({act["document_path"] for act in unique if act["document_path"]})
    documents: dict[str, dict[str, str]] = {}
    for start in range(0, len(paths), doc_batch):
        ids = ",".join(gml_id_for(path) for path in paths[start:start + doc_batch])
        documents.update(parse_documents(fetch({"typeNames": TYPE_DOCUMENT, "resourceId": ids})))

    candidates = []
    for act in unique:
        built = build_candidate(act, documents, population, extra_teryt)
        built.draw_order = int(act["_order"])
        built.design_weight = round(weights.get(act["_voivodeship"], 0.0), 3)
        candidates.append(built)
    select_candidates(candidates, candidates_target, per_gmina=per_gmina)
    return {
        "population_by_voivodeship": {VOIVODESHIPS[code]: size for code, size in sizes.items()},
        "draws_by_voivodeship": {VOIVODESHIPS[code]: n for code, n in allocation.items()},
        "duplicates_dropped": len(duplicates),
        "candidates": candidates,
    }


CSV_COLUMNS = (
    "selection", "reason", "draw_order", "teryt6", "voivodeship", "size_class", "population", "year_band",
    "resolution_year", "resolution_number", "title", "organ", "in_force_from", "document_url", "url_extension",
    "document_gml_id", "act_gml_id", "design_weight",
)


def write_outputs(prefix: Path, metadata: Mapping[str, Any], candidates: Sequence[Candidate]) -> tuple[Path, Path]:
    ordered = sorted(candidates, key=lambda c: ({"selected": 0, "reserve": 1, "rejected": 2}[c.selection], c.draw_order))
    json_path, csv_path = prefix.with_suffix(".json"), prefix.with_suffix(".csv")
    payload = {**metadata, "summary": summarize(ordered), "candidates": [asdict(c) for c in ordered]}
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CSV_COLUMNS), extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for item in ordered:
            writer.writerow(asdict(item))
    return json_path, csv_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, required=True, help="jawne ziarno losowania (zapisywane w wyniku)")
    parser.add_argument("--candidates", type=int, default=40, help="liczba kandydatów (etap 1: 40 na 20 dokumentów)")
    parser.add_argument("--oversample", type=float, default=1.5, help="liczba losowań = kandydaci × ta wartość")
    parser.add_argument("--per-gmina", type=int, default=2, help="maks. aktów na gminę")
    parser.add_argument("--max-requests", type=int, default=90, help="twardy limit żądań do usługi")
    parser.add_argument("--pause", type=float, default=0.6, help="pauza między żądaniami (s)")
    parser.add_argument("--population-csv", type=Path, help="opcjonalnie: kolumny teryt,population")
    parser.add_argument("--exclude-teryt", action="append", default=[], help="dodatkowy kod TERYT (6 cyfr) do wykluczenia")
    parser.add_argument("--output-prefix", type=Path, required=True, help="ścieżka bez rozszerzenia (.json i .csv)")
    args = parser.parse_args(argv)

    client = WfsClient(max_requests=args.max_requests, pause=args.pause)
    started = datetime.now(timezone.utc)
    try:
        result = run_sampling(
            client.get, seed=args.seed, candidates_target=args.candidates, oversample=args.oversample,
            population=load_population(args.population_csv), extra_teryt=args.exclude_teryt, per_gmina=args.per_gmina,
        )
    except RequestBudgetExceeded as exc:
        print(f"przerwano: {exc}", file=sys.stderr)
        return 2
    metadata = {
        "purpose": "PROPOZYCJA listy kandydatów do zatwierdzenia przez właściciela; nic nie pobrano (tylko metadane WFS)",
        "generated_at": started.isoformat(timespec="seconds"),
        "source": WFS_URL,
        "seed": args.seed,
        "parameters": {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()},
        "excluded_gmina_names": list(EXCLUDED_GMINA_NAMES),
        "excluded_teryt": EXCLUDED_TERYT,
        "population_by_voivodeship": result["population_by_voivodeship"],
        "draws_by_voivodeship": result["draws_by_voivodeship"],
        "duplicates_dropped": result["duplicates_dropped"],
        "requests_total": len(client.requests),
        "requests": client.requests,
        "limitations": list(LIMITATIONS),
    }
    json_path, csv_path = write_outputs(args.output_prefix, metadata, result["candidates"])
    print(json.dumps(summarize(result["candidates"]), ensure_ascii=False, indent=2))
    print(f"żądań: {len(client.requests)}; zapisano {json_path} i {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
