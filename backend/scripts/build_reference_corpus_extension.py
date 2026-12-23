#!/usr/bin/env python3
"""Buduje ``manifest_v2.json`` i artefakty rozszerzenia korpusu referencyjnego z zamrożonych wycinków (AU-608).

Działa bez sieci. ``--work`` to katalog po ``capture_reference_corpus_extension.py``; po zbudowaniu wystarczy sam
korpus w repozytorium (test odtwarza wartości z lokalnych, niepublikowanych ``artifacts/excerpts``; ``raw_excerpts_index.json`` podaje ich zapytania i skróty). Manifest korpusu 1.0 nie jest zmieniany.

Uruchomienie: ``python backend/scripts/build_reference_corpus_extension.py --work /ścieżka/robocza``.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import reference_corpus_derive as derive  # noqa: E402
from shapely import wkt  # noqa: E402
from shapely.geometry import mapping  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent
CORPUS = BACKEND / "tests/fixtures/reference_corpus"
CAPTURED_AT = "2026-12-22"
SOURCE_SUFFIX = "_v2"
ANNOTATION = {
    "annotator": "model",
    "blind": False,
    "human_review": "pending",
    "note": "Wartości wyznaczone przez model z zamrożonych urzędowych odpowiedzi, bez ślepej próby i bez przeglądu "
            "człowieka. To nie jest ground truth wyznaczone przez człowieka.",
}
VERIFICATION_METHOD = (
    "Automatyczne wyliczenie z zamrożonych wycinków urzędowych odpowiedzi (scripts/reference_corpus_derive.py, "
    "Shapely/GEOS w EPSG:2180), bez kodu aplikacji. Adnotacja modelu, nie na ślepo, czeka na przegląd człowieka."
)
REDISTRIBUTION = (
    "Wycinek urzędowych danych publicznych (geometrie przycięte do okna działki) i własne pomiary, z atrybucją "
    "źródła; bez danych osobowych. Status redystrybucji według docs/data_sources/catalog.yaml (derived_only dla "
    "części źródeł) wymaga decyzji właściciela przed użyciem komercyjnym."
)
SOURCES = {
    "uldk": ("Usługa Lokalizacji Działek Katastralnych (ULDK), GUGiK", "https://uldk.gugik.gov.pl/",
             "https://www.gov.pl/web/gugik/ponowne-wykorzystanie-informacji-sektora-publicznego"),
    "ru_pog": ("Rejestr Urbanistyczny WFS POG i publiczny wykaz aktów",
               "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-pog/wfs",
               "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe"),
    "isok": ("Mapy Zagrożenia Powodziowego, PGW Wody Polskie",
             "https://wody.isok.gov.pl/wss/INSPIRE/INSPIRE_NZ_HY_MZPMRP_WFS",
             "https://www.gov.pl/web/wody-polskie/udostepnianie-danych-z-systemu-informacyjnego-gospodarowania-wodami"),
    "gdos": ("Formy ochrony przyrody WFS, GDOŚ", "https://sdi.gdos.gov.pl/wfs",
             "https://sdi.gdos.gov.pl/wfs?service=WFS&request=GetCapabilities"),
    "kimpzp": ("Krajowa Integracja MPZP, GUGiK",
               "https://mapy.geoportal.gov.pl/wss/ext/KrajowaIntegracjaMiejscowychPlanowZagospodarowaniaPrzestrzennego",
               "https://www.gov.pl/web/gugik/ponowne-wykorzystanie-informacji-sektora-publicznego"),
    "nmt": ("Numeryczny Model Terenu, GUGiK", "https://services.gugik.gov.pl/nmt/",
            "https://www.gov.pl/web/gugik/ponowne-wykorzystanie-informacji-sektora-publicznego"),
}
COMPACTNESS_THRESHOLD = 0.25


def dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def vertex_count(geometry) -> int:  # noqa: ANN001 - geometria Shapely
    return sum(len(ring.coords) - 1
               for polygon in getattr(geometry, "geoms", [geometry])
               for ring in (polygon.exterior, *polygon.interiors))


def scenario_tags(identifier: str, parcel, derived: dict, listing: str | None, slot: str) -> list[str]:  # noqa: ANN001
    unit = identifier.split("_", 1)[1][0]
    expected = derived["expected"]
    tags = {"urban" if unit in {"1", "4"} else "rural", f"selection_slot_{slot.lower()}"}
    area = parcel.area
    tags.add("parcel_small" if area < 1000 else "parcel_medium" if area < 10_000 else "parcel_large")
    if area > 200_000:
        tags.add("parcel_over_20ha")
    if vertex_count(parcel) >= 100:
        tags.add("vertices_100plus")
    compact = 4 * math.pi * area / parcel.length**2 >= COMPACTNESS_THRESHOLD
    tags.add("shape_compact" if compact else "shape_complex")
    pog = expected["pog"]["values"]
    if expected["pog"]["status"] == "unknown":
        tags.add("pog_unknown")
    else:
        tags.add(f"pog_{pog['legal_status']['value']}")
        tags.add("pog_zones_multiple" if pog["zone_count"]["value"] > 1 else "pog_single_zone")
    listed = {None: "municipality_pog_not_listed", "prawnie wiążący lub realizowany": "municipality_pog_binding"}
    tags.add(listed.get(listing, "municipality_pog_project"))
    tags.add(f"ouz_{expected['ouz']['values']['relation']['value']}")
    mpzp = expected["mpzp"]
    if mpzp["status"] == "unknown":
        tags.add("mpzp_unknown")
    else:
        tags.add("mpzp_discovery")
        if len(mpzp["values"].get("acts", [])) > 1:
            tags.add("mpzp_multiple_acts")
    tags.update(f"kimpzp_format_{name}" for name in derived["kimpzp_formats"])
    tags.update(f"kimpzp_{name}" for name in derived["kimpzp_outcomes"])
    for section in ("flood", "nature"):
        relation = expected[section]["values"]["relation"]["value"]
        tags.add(f"{section}_{relation}")
    tags.add(f"terrain_{expected['terrain']['values']['class']['value']}")
    if slot == "audit":
        tags.add("audit_parcel")
    return sorted(tags)


def write(path: Path, content: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def raw_index_entry(excerpt: dict) -> list[dict]:
    """Zapytania jednego wycinka (adres, czas, status, skrót odpowiedzi) — bez żadnej treści odpowiedzi."""
    sections = {
        "uldk": [excerpt["parcel"]["request"]], "ru_pog": excerpt["ru_pog"]["requests"],
        "isok": excerpt["isok"]["requests"], "gdos": excerpt["gdos"]["requests"], "nmt": excerpt["nmt"]["requests"],
        "kimpzp": excerpt["kimpzp"]["points"],
    }
    return [
        {"source": source, **{key: request.get(key) for key in ("url", "captured_at", "status", "sha256")}}
        for source, requests in sections.items() for request in requests
    ]


def write_raw_index(corpus_dir: Path, excerpts: dict[str, dict]) -> None:
    index = {"note": "Surowe odpowiedzi nie są publikowane (redistribution: derived_only w docs/data_sources/catalog.yaml).",
             "cases": {case_id: raw_index_entry(excerpt) for case_id, excerpt in sorted(excerpts.items())}}
    (corpus_dir / "raw_excerpts_index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", "utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    listing_path = args.work / "ru_pog_listing.json"
    listing_bytes = listing_path.read_bytes()
    listed = {item["tercCode"][:6]: item for item in json.loads(listing_bytes)}

    artifacts: dict[str, dict] = {}
    cases: list[dict] = []
    excerpts: dict[str, dict] = {}
    for path in sorted((args.work / "excerpts").glob("*.json")):
        excerpt = json.loads(path.read_text(encoding="utf-8"))
        case_id = excerpt["case_id"]
        excerpts[case_id] = excerpt
        identifier = excerpt["parcel"]["parcel_identifier"]
        selection = excerpt["selection"]
        act = listed.get(selection["teryt_commune"][:6])
        excerpt["ru_listing"] = {
            "teryt": selection["teryt_commune"][:6],
            "status": act["spatialPlanningActStatus"] if act else None,
            "published_act_id": act["publishedActId"] if act else None,
            "listing_acts": len(listed),
            "listing_sha256": hashlib.sha256(listing_bytes).hexdigest(),
            "captured_at": CAPTURED_AT,
        }
        parcel = wkt.loads(excerpt["parcel"]["wkt"])
        derived = derive.derive_case(excerpt, parcel)
        teryt = identifier[:6] + identifier.split("_", 1)[1][0]

        feature = {"type": "Feature", "crs": {"type": "name", "properties": {"name": "EPSG:2180"}},
                   "geometry": mapping(parcel),
                   "properties": {"captured_at": CAPTURED_AT, "case_id": case_id, "parcel_identifier": identifier,
                                  "source": "ULDK", "teryt": teryt}}
        evidence = {"case_id": case_id, "parcel_identifier": identifier, "verified_at": CAPTURED_AT,
                    "annotation": ANNOTATION, "boundary_touches": derived["boundary_touches"],
                    "observations": derived["observations"],
                    "notes": "Znormalizowane obserwacje wyliczone z wycinka; brak danych osobowych."}
        payloads = {
            "geometry": (f"artifacts/parcels/{case_id}.geojson", dumps(feature).encode(), "application/geo+json",
                         "uldk"),
            "evidence": (f"artifacts/evidence/{case_id}.json", dumps(evidence).encode(), "application/json", "kimpzp"),
            "excerpt": (f"artifacts/excerpts/{case_id}.json.gz",
                        gzip.compress(json.dumps(excerpt, ensure_ascii=False, sort_keys=True,
                                                 separators=(",", ":")).encode(), compresslevel=9, mtime=0),
                        "application/gzip", "ru_pog"),
        }
        for kind, (relative, content, media_type, source) in payloads.items():
            artifacts[f"{kind}:{case_id}"] = {
                "path": relative, "media_type": media_type, "source_id": source + SOURCE_SUFFIX, "crs": "EPSG:2180",
                "sha256": write(CORPUS / relative, content), "redistribution_basis": REDISTRIBUTION}

        notes = [f"{name}: {section['status']}" for name, section in sorted(derived["expected"].items())
                 if section["status"] != "available"]
        notes.extend(f"{name}: styk {len(items)} obiekt(ów) poniżej 1 m²"
                     for name, items in derived["boundary_touches"].items() if items)
        ambiguous = [f"{name}.relation" for name in ("flood", "nature", "ouz")
                     if derived["expected"][name]["values"]["relation"]["value"] == "boundary"]
        case = {
            "case_id": case_id, "parcel_identifier": identifier, "teryt": teryt,
            "municipality": selection["municipality"], "voivodeship": selection["voivodeship"],
            "settlement_type": "urban" if identifier.split("_", 1)[1][0] in {"1", "4"} else "rural",
            "geometry_crs": "EPSG:2180", "artifact_ids": [f"{kind}:{case_id}" for kind in payloads],
            "scenario_tags": scenario_tags(identifier, parcel, derived, excerpt["ru_listing"]["status"],
                                           selection["slot"]),
            "sample_strategy": f"protocol_2.0_slot_{selection['slot'].lower()}", "verified_at": CAPTURED_AT,
            "verification_method": VERIFICATION_METHOD, "annotation": ANNOTATION, "expected": derived["expected"],
            "tolerances": derive.TOLERANCES, "ambiguity_notes": notes, "redistribution_basis": REDISTRIBUTION,
        }
        zones = derived["expected"]["pog"]["values"]["zones"]
        covered = sum(zone["share"]["value"] for zone in zones)
        if zones and covered < 99.0:
            notes.append(f"pog: zwrócone strefy pokrywają {covered:.2f}% powierzchni działki; przyczyny braku reszty "
                         "(np. wody) nie zweryfikowano; to nie jest brak ograniczeń")
        if ambiguous:
            case["ambiguous_metrics"] = ambiguous
        cases.append(case)

    base = (CORPUS / "manifest.json").read_bytes()
    manifest = {
        "schema_version": "1.0.0", "corpus_id": "bk-002-reference", "corpus_version": "2.0",
        "title": "Korpus referencyjny 2.0: rozszerzenie (AU-608) — adnotacje modelu, czekają na przegląd człowieka",
        "created_at": CAPTURED_AT,
        "extends": {"manifest": "manifest.json", "sha256": hashlib.sha256(base).hexdigest()},
        "annotation_policy": ANNOTATION,
        "selection_protocol_v2": "docs/evaluation/corpus_selection_protocol.md",
        "sources": {
            source_id + SOURCE_SUFFIX: {"name": name, "url": url, "official_terms_url": terms,
                                        "captured_at": CAPTURED_AT, "redistribution_basis": REDISTRIBUTION}
            for source_id, (name, url, terms) in SOURCES.items()},
        "artifacts": artifacts, "cases": cases,
    }
    # Status POG gminy według publicznego wykazu RU w dniu zamrożenia, dla wszystkich gmin korpusu 2.0.
    base_cases = json.loads(base)["cases"]
    manifest["municipality_pog_listing"] = {
        "captured_at": CAPTURED_AT,
        "listing_sha256": hashlib.sha256(listing_bytes).hexdigest(),
        "status_by_teryt6": {
            code: (listed[code]["spatialPlanningActStatus"] if code in listed else None)
            for code in sorted({case["teryt"][:6] for case in [*base_cases, *cases]})
        },
    }
    (CORPUS / "manifest_v2.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", "utf-8")
    write_raw_index(CORPUS, excerpts)
    log = (args.work / "selection_log.json").read_text(encoding="utf-8")
    (CORPUS / "selection_log.json").write_text(log, "utf-8")
    print(len(cases), "przypadków rozszerzenia")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
