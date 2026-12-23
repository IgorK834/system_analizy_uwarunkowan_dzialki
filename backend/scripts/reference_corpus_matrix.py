#!/usr/bin/env python3
"""Macierz pokrycia przypadków korpusu referencyjnego 2.0 (typ przypadku × działki), AU-608.

``python backend/scripts/reference_corpus_matrix.py`` zapisuje ``docs/evaluation/corpus_coverage_matrix.md``;
``--check`` kończy się kodem 1, gdy plik nie odpowiada manifestom. Cechy geometryczne (wierzchołki, > 20 ha) są
liczone z geometrii także dla korpusu 1.0, którego manifest pozostaje bez zmian.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from shapely.geometry import shape  # noqa: E402
from tests.parcel_fixtures_config import read_corpus_manifest  # noqa: E402

CORPUS_DIR = BACKEND_DIR / "tests/fixtures/reference_corpus"
OUTPUT = BACKEND_DIR.parent / "docs/evaluation/corpus_coverage_matrix.md"
AUDIT_PARCELS = frozenset({"141801_4.0701.23/7", "141801_4.0701.23/8", "126105_9.0001.580/4", "026201_1.0009.1319/4"})
BINDING = "prawnie wiążący lub realizowany"


def case_facts(manifest: dict, corpus_dir: Path = CORPUS_DIR) -> list[dict]:
    """Każdy przypadek z tagami manifestu i cechami policzonymi z geometrii oraz statusem POG gminy."""
    listing = manifest["municipality_pog_listing"]["status_by_teryt6"]
    facts = []
    for case in manifest["cases"]:
        artifact = manifest["artifacts"][f"geometry:{case['case_id']}"]
        geometry = shape(json.loads((corpus_dir / artifact["path"]).read_text("utf-8"))["geometry"])
        polygons = getattr(geometry, "geoms", [geometry])
        vertices = sum(len(ring.coords) - 1 for polygon in polygons for ring in (polygon.exterior, *polygon.interiors))
        tags = set(case["scenario_tags"])
        tags |= {"pog_zones_multiple"} if "pog_multi_zone" in tags else set()
        if vertices >= 100:
            tags.add("vertices_100plus")
        if geometry.area > 200_000:
            tags.add("parcel_over_20ha")
        if case["parcel_identifier"] in AUDIT_PARCELS:
            tags.add("audit_parcel")
        status = listing[case["teryt"][:6]]
        tags.add("municipality_pog_not_listed" if status is None
                 else "municipality_pog_binding" if status == BINDING else "municipality_pog_project")
        facts.append({"case": case, "tags": tags, "extension": "annotation" in case})
    return facts


def _tag(*names: str) -> Callable[[set[str]], bool]:
    return lambda tags: bool(tags & set(names))


ROWS: tuple[tuple[str, Callable[[set[str]], bool]], ...] = (
    ("działki z audytu (4 identyfikatory)", _tag("audit_parcel")),
    ("gmina: POG wiążący w RU", _tag("municipality_pog_binding")),
    ("gmina: POG w RU jako projekt", _tag("municipality_pog_project")),
    ("gmina: brak POG w wykazie RU", _tag("municipality_pog_not_listed")),
    ("działka: strefy POG aktu wiążącego", _tag("pog_legal_force")),
    ("działka: strefy POG projektu", _tag("pog_in_progress", "pog_project")),
    ("działka: POG nieustalony", _tag("pog_unknown")),
    ("wiele stref POG", _tag("pog_zones_multiple")),
    ("OUZ: wewnątrz / częściowo / styk", _tag("ouz_inside", "ouz_partial", "ouz_boundary")),
    ("OUZ: poza", _tag("ouz_outside")),
    ("MPZP: wektor (pomiar udziałów)", _tag("mpzp_vector")),
    ("MPZP: discovery KIMPZP", _tag("mpzp_discovery", "mpzp_document", "mpzp_raster_manual")),
    ("MPZP: wiele aktów", _tag("mpzp_multiple_acts")),
    ("MPZP: nieustalony", _tag("mpzp_unknown")),
    ("KIMPZP HTML: tabela „Obowiązujące MPZP”", _tag("kimpzp_format_tabela_obowiazujace_mpzp")),
    ("KIMPZP HTML: tabela APP FeatureInfo", _tag("kimpzp_format_tabela_app_featureinfo")),
    ("KIMPZP HTML: karta vmpzp (tryb wektorowy)", _tag("kimpzp_format_karta_vmpzp")),
    ("KIMPZP: komunikat „brak wyniku”", _tag("kimpzp_format_komunikat_brak_wyniku")),
    ("KIMPZP: „brak serwisu”", _tag("kimpzp_format_komunikat_brak_serwisu")),
    ("KIMPZP: błąd serwera gminy w HTTP 200", _tag("kimpzp_source_error")),
    ("powódź: przecięcie", _tag("flood_intersection")),
    ("powódź: brak / styk", _tag("flood_none", "flood_boundary")),
    ("ochrona przyrody: przecięcie", _tag("nature_intersection")),
    ("ochrona przyrody: brak", _tag("nature_none")),
    ("obrys ≥ 100 wierzchołków", _tag("vertices_100plus")),
    ("powierzchnia > 20 ha", _tag("parcel_over_20ha")),
    ("kształt złożony", _tag("shape_complex")),
    ("teren: płaski", _tag("terrain_flat")),
    ("teren: umiarkowany / deniwelacja", _tag("terrain_moderate", "terrain_relief")),
    ("teren: nieustalony", _tag("terrain_unknown")),
    ("miejskie", _tag("urban")),
    ("wiejskie", _tag("rural")),
)


def _numbers(items: list[dict]) -> str:
    return ", ".join(item["case"]["case_id"].split("-")[1] for item in items) or "—"


def render(manifest: dict) -> str:
    facts = case_facts(manifest)
    cases = [item["case"] for item in facts]
    municipalities: dict[tuple[str, str, str], list[dict]] = {}
    for item in facts:
        case = item["case"]
        municipalities.setdefault((case["voivodeship"], case["municipality"], case["teryt"][:6]), []).append(item)
    listing = manifest["municipality_pog_listing"]
    lines = [
        "# Macierz pokrycia korpusu referencyjnego 2.0",
        "",
        "Plik generowany: `python backend/scripts/reference_corpus_matrix.py`. Nie edytuj ręcznie.",
        "**Nie otwieraj przed drugą sesją** — zawiera cechy wartości oczekiwanych.",
        "",
        f"{len(cases)} działek, {len(municipalities)} gmin, {len({c['voivodeship'] for c in cases})} województw; "
        f"korpus 1.0: {sum(not i['extension'] for i in facts)}, rozszerzenie: {sum(i['extension'] for i in facts)} "
        "(adnotacje modelu, czekają na przegląd człowieka). Numery to środkowa część `case_id` (`real-NNN-…`).",
        "",
        "## Gminy",
        "",
        f"Status POG według wykazu RU z {listing['captured_at']}.",
        "",
        "| Województwo | Gmina (TERYT) | Status POG w RU | Działki |",
        "|---|---|---|---|",
    ]
    for (voivodeship, name, code), items in sorted(municipalities.items()):
        lines.append(f"| {voivodeship} | {name} ({code}) | {listing['status_by_teryt6'][code] or 'brak w wykazie'} | "
                     f"{_numbers(items)} |")
    lines += ["", "## Typ przypadku × działki", "",
              "| Typ przypadku | 1.0 | rozsz. | Działki |", "|---|---:|---:|---|"]
    for label, predicate in ROWS:
        matching = [item for item in facts if predicate(item["tags"])]
        extension = sum(item["extension"] for item in matching)
        lines.append(f"| {label} | {len(matching) - extension} | {extension} | {_numbers(matching)} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    content = render(read_corpus_manifest(CORPUS_DIR / "manifest_v2.json"))
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text("utf-8") != content:
            print(f"{OUTPUT} jest nieaktualny", file=sys.stderr)
            return 1
        return 0
    OUTPUT.write_text(content, "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
