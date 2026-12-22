"""Ewaluacja szukania uchwały po numerze (Task 28.10, ADR-070) na działkach korpusu, dla których KIMPZP podaje numer bez linku.

Wejście: zamrożone odpowiedzi KIMPZP działek Legnicy, Pisza i Czarnego Boru (``tests/fixtures/mpzp_parcel_funnel/truth_live.json``
i wskazane w nim pliki) oraz zamrożone odpowiedzi RU (``tests/fixtures/ru_resolution_lookup``, skrypt
``capture_ru_resolution_lookup.py``). Tryb ``--live`` szuka w żywym RU (wymaga sieci; kolejka żądań rozstawiona w czasie).
Odpowiedzi KIMPZP są zawsze zamrożone (2026-11-25) — ewaluator mierzy wyłącznie nowy krok „numer → dokument”.

Dla każdej działki liczy akty KIMPZP z numerem uchwały: ``with_link`` (adres tekstu jest — krok niepotrzebny) i
``without_link`` (szukamy w RU). Wynik szukania: ``found`` (z adresem albo bez), ``ambiguous``, ``no_match``,
``no_coverage``, ``unavailable``, ``unknown``. Raport: JSON (``--json``) i Markdown (``--markdown``); bez ``--live`` jest
deterministyczny. Wyniki nie są oceną jakości na zbiorze ślepym — adnotacje korpusu mają ``independent_human_review: pending``.

Uruchomienie z katalogu ``backend`` w kontenerze ``backend-test``::

    python -m scripts.evaluate_ru_resolution_lookup --json out.json --markdown out.md
    python -m scripts.evaluate_ru_resolution_lookup --live --json live.json --markdown live.md
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.chdir(BACKEND_DIR)  # app.core.settings czyta względny .env przy imporcie

from app.modules.imports.domain.ru_catalog import parse_listing_page  # noqa: E402
from app.modules.planning.application.resolution_lookup import (  # noqa: E402
    CatalogContractError,
    CatalogListing,
    LookupLimits,
    ResolutionLookupService,
)
from app.modules.planning.domain.resolution_lookup import (  # noqa: E402
    ActDocuments,
    LookupQuery,
    ResolutionLookupResult,
    RuListedAct,
    gazette_attempt,
)
from app.modules.planning.infrastructure.kimpzp_feature_info import parse_kimpzp_feature_info  # noqa: E402
from app.modules.planning.infrastructure.ru_act_catalog import parse_act_documents  # noqa: E402

FIXTURES = BACKEND_DIR / "tests" / "fixtures"
RU_FIXTURES = FIXTURES / "ru_resolution_lookup"
TRUTH = FIXTURES / "mpzp_parcel_funnel" / "truth_live.json"
MUNICIPALITIES = ("Legnica", "Pisz", "Czarny Bór")
SCHEMA = "ru-resolution-lookup-evaluation/1"
STATUSES = ("found", "ambiguous", "no_match", "no_coverage", "unavailable", "unknown", "not_applicable")


class FrozenCatalog:
    """Katalog RU z zamrożonych plików (bez sieci); parser dokumentów jest produkcyjny."""

    def __init__(self) -> None:
        self._manifest = json.loads((RU_FIXTURES / "manifest.json").read_text(encoding="utf-8"))
        self._cases = {case["terc"]: case for case in self._manifest["cases"]}
        self._cache: dict[int, ActDocuments] = {}
        self.requests = 0

    def list_commune_acts(self, terc6: str) -> CatalogListing:
        case = self._cases.get(terc6)
        if case is None:
            return CatalogListing(acts=(), complete=True, url="frozen", fetched_at=datetime.now(timezone.utc))
        rows: list[RuListedAct] = []
        for entry in (item for item in case["files"] if item["file"].startswith("listing_page_")):
            page = parse_listing_page(json.loads((RU_FIXTURES / case["case"] / entry["file"]).read_text(encoding="utf-8")),
                                      "LOCAL_SPATIAL_DEVELOPMENT_PLAN")
            rows.extend(
                RuListedAct(act.published_act_id, act.terc, act.title, act.status_text, act.legal_status, act.valid_from,
                            act.publish_date, act.commune)
                for act in page.acts
            )
        return CatalogListing(acts=tuple(rows), complete=True, url=f"{self._manifest['source']} (zamrożone)",
                              fetched_at=datetime.fromisoformat(self._manifest["captured_at"]))

    def parcel_act_ids(self, parcel_identifier: str) -> frozenset[int]:
        for case in self._cases.values():
            if case["parcel_identifier"] == parcel_identifier:
                payload = json.loads((RU_FIXTURES / case["case"] / "parcel_listing.json").read_text(encoding="utf-8"))
                if "publishedActs" in payload:
                    return frozenset(int(row["publishedActId"]) for row in payload["publishedActs"])
        raise CatalogContractError("parcel_listing_not_frozen")

    def cached_documents(self, published_act_id: int) -> ActDocuments | None:
        return self._cache.get(published_act_id)

    def fetch_act_documents(self, act: RuListedAct) -> ActDocuments:
        for case in self._cases.values():
            path = RU_FIXTURES / case["case"] / f"act_{act.published_act_id}.gml"
            if path.exists():
                self.requests += 1
                result = parse_act_documents(
                    path.read_bytes(), published_act_id=act.published_act_id,
                    url=f"https://rejestr-urbanistyczny.gov.pl/api/public/published/{act.published_act_id}/download",
                    fetched_at=datetime.fromisoformat(self._manifest["captured_at"]),
                )
                self._cache[act.published_act_id] = result
                return result
        raise CatalogContractError("act_not_frozen")


@dataclass(frozen=True)
class Parcel:
    case_id: str
    identifier: str
    municipality: str
    kimpzp_file: Path


def corpus_parcels() -> list[Parcel]:
    truth = json.loads(TRUTH.read_text(encoding="utf-8"))
    seen: set[str] = set()
    parcels: list[Parcel] = []
    for case in truth["cases"]:
        if case["municipality"] not in MUNICIPALITIES or case["parcel_identifier"] in seen:
            continue
        seen.add(case["parcel_identifier"])
        parcels.append(Parcel(case["case_id"], case["parcel_identifier"], case["municipality"],
                              FIXTURES / case["frozen"]["kimpzp"]["file"]))
    return parcels


def teryt_of(identifier: str) -> str | None:
    match = re.match(r"^(\d{6})_(\d)\.", identifier)
    return f"{match.group(1)}{match.group(2)}" if match else None


def evaluate(service: ResolutionLookupService) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for parcel in corpus_parcels():
        point = parse_kimpzp_feature_info(parcel.kimpzp_file.read_text(encoding="utf-8", errors="replace"))
        acts = [act for act in point.acts if act.resolution_number]
        row: dict[str, Any] = {
            "case_id": parcel.case_id, "parcel": parcel.identifier, "municipality": parcel.municipality,
            "kimpzp_status": point.status, "acts": [],
        }
        for act in acts:
            entry: dict[str, Any] = {
                "number": act.resolution_number, "name": act.name, "date": act.resolution_date.isoformat() if act.resolution_date else None,
                "kimpzp_text_url": act.document_url,
            }
            if act.document_url:
                entry["lookup"] = None
            else:
                result = service.lookup(
                    LookupQuery(act.resolution_number or "", teryt_of(parcel.identifier), act_name=act.name,
                                resolution_date=act.resolution_date, parcel_identifier=parcel.identifier)
                )
                entry["lookup"] = summarize(result)
            row["acts"].append(entry)
        rows.append(row)
    return {"schema": SCHEMA, "parcels": rows, "counters": counters(rows)}


def summarize(result: ResolutionLookupResult) -> dict[str, Any]:
    selected = result.selected
    gazette = gazette_attempt(result.query_number, result.teryt)
    return {
        "status": result.status, "reason_code": result.reason_code, "channel": result.channel,
        "document_url": result.document_url, "confidence": result.confidence, "confidence_label": result.confidence_label,
        "listed_acts": result.listed_acts, "examined_acts": result.examined_acts, "downloaded_acts": result.downloaded_acts,
        "matches": [
            {"published_act_id": item.published_act_id, "document_number": item.document_number,
             "document_role": item.document_role, "adopted_on": item.adopted_on.isoformat() if item.adopted_on else None,
             "act_title": item.act_title, "link": item.link, "link_issue": item.link_issue}
            for item in result.matches
        ],
        "reason_codes": list(result.reason_codes),
        "gazette": {"status": gazette.status, "reason_code": gazette.reason_code} if not result.document_url else None,
        "selected_act": selected.published_act_id if selected else None,
    }


def counters(rows: list[dict[str, Any]]) -> dict[str, Any]:
    acts = [act for row in rows for act in row["acts"]]
    looked = [act["lookup"] for act in acts if act["lookup"] is not None]
    by_status = Counter(item["status"] for item in looked)
    municipalities: dict[str, Counter[str]] = {}
    for row in rows:
        bucket = municipalities.setdefault(row["municipality"], Counter())
        bucket["parcels"] += 1
        for act in row["acts"]:
            bucket["acts_with_number"] += 1
            if act["lookup"] is None:
                bucket["with_kimpzp_link"] += 1
            else:
                bucket[act["lookup"]["status"]] += 1
                bucket["found_with_url"] += 1 if act["lookup"]["document_url"] else 0
    return {
        "parcels": len(rows),
        "acts_with_number": len(acts),
        "with_kimpzp_link": sum(1 for act in acts if act["lookup"] is None),
        "lookups": len(looked),
        "by_status": {status: by_status.get(status, 0) for status in STATUSES},
        "found_with_fetchable_url": sum(1 for item in looked if item["document_url"]),
        "unique_documents_found": len({(item["selected_act"], item["document_url"]) for item in looked if item["status"] == "found"}),
        "never_no_plan": all(item["status"] in STATUSES for item in looked),
        "by_municipality": {name: dict(value) for name, value in sorted(municipalities.items())},
    }


def markdown(report: dict[str, Any], *, mode: str) -> str:
    c = report["counters"]
    lines = [
        f"# Szukanie uchwały po numerze w RU — wynik ({mode})", "",
        f"Schemat `{SCHEMA}`; odpowiedzi KIMPZP zamrożone 2026-11-25, RU: {mode}. Działki: {c['parcels']}, akty z numerem: "
        f"{c['acts_with_number']} (z linkiem w KIMPZP: {c['with_kimpzp_link']}, szukane w RU: {c['lookups']}).", "",
        "| Status | Liczba |", "|---|---|",
        *[f"| {name} | {count} |" for name, count in c["by_status"].items()],
        "", f"Znalezione z adresem tekstu możliwym do pobrania: **{c['found_with_fetchable_url']}** z {c['lookups']}.", "",
        "| Działka | Gmina | Numer (KIMPZP) | Status | Kod | Akt RU | Adres tekstu | Przejrzano | Pewność |", "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in report["parcels"]:
        for act in row["acts"]:
            look = act["lookup"]
            if look is None:
                lines.append(f"| {row['parcel']} | {row['municipality']} | {act['number']} | (link w KIMPZP) | — | — | {act['kimpzp_text_url']} | — | — |")
            else:
                lines.append(
                    f"| {row['parcel']} | {row['municipality']} | {act['number']} | {look['status']} | `{look['reason_code']}` | "
                    f"{look['selected_act'] or '—'} | {look['document_url'] or '—'} | {look['examined_acts']}/{look['listed_acts']} | "
                    f"{look['confidence_label'] or '—'} |"
                )
    lines += ["", "Brak dokumentu w RU nie jest dowodem braku planu; `unavailable`/`unknown` to brak ustalenia, nie „brak aktu”."]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Szukaj w żywym RU (sieć).")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--max-downloads", type=int, default=12)
    args = parser.parse_args()
    if args.live:
        from app.modules.planning.composition import ru_resolution_lookup_service

        service = ru_resolution_lookup_service()
        if service is None:
            print("Szukanie uchwały jest wyłączone w konfiguracji.", file=sys.stderr)
            return 2
        mode = "żywa usługa"
    else:
        service = ResolutionLookupService(FrozenCatalog(), limits=LookupLimits(max_downloads=args.max_downloads, budget_seconds=600.0))
        mode = "zamrożone odpowiedzi 2026-12-22"
    report = evaluate(service)
    report["mode"] = "live" if args.live else "frozen"
    if args.live:
        report["run_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    text = markdown(report, mode=mode)
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
