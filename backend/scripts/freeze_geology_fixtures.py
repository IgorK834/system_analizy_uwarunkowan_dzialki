"""Zamraża rzeczywiste odpowiedzi PIG-PIB (warunki budowlane PmgiP300K, CBDH, CBDG) dla działek kontrolnych (#320).

Użycie (z katalogu ``backend``, wymaga dostępu do internetu)::

    python scripts/freeze_geology_fixtures.py tests/fixtures/source_contracts/pig_geology

Odpowiedzi trafiają do ``<case>/conditions.json``, ``<case>/cbdh.json``, ``<case>/cbdg.json`` oraz ``manifest.json`` (WKT działki,
promień, SHA-256 plików). Adapter jest wołany bez zmian; zapis przechwytuje jego ``fetch_resource``. Działka ``lodz_38_25`` (Łódź, 106105_9.0006.38/25) pochodzi
z ULDK (GetParcelByXY, 2026-12-21); pozostałe dwie z korpusu kontrolnego (SOPO, #315).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from app.core.data_sources import get_catalog
from app.modules.analysis.infrastructure.geology import GeologyRestSource
from app.modules.imports.composition import OgcClient

RADIUS_M = 200.0
FILES = {"geology_conditions": "conditions.json", "geology_cbdh": "cbdh.json", "geology_cbdg": "cbdg.json"}
CASES = {
    "gora_kalwaria_23_8": "POLYGON((652131.49914 460398.698376,652159.798258 460406.037279,652162.371949 460411.358288,652147.068906 460444.158444,652121.452724 460437.443381,652131.49914 460398.698376))",
    "mogilany_151_6": "POLYGON((560141.846735211 231342.715492435,560137.499773701 231341.529641641,560120.657095032 231336.960760105,560122.651563529 231330.785978512,560131.242130356 231301.864528358,560136.493563817 231284.170358056,560140.207056205 231271.653480952,560161.5668373 231276.652989213,560148.994877824 231318.763951659,560141.846735211 231342.715492435))",
}


def main(target: Path, extra_wkt: dict[str, str] | None = None) -> None:
    entry = get_catalog().get("pig_geology_rest")
    cases = {**CASES, **(extra_wkt or {})}
    manifest: dict[str, object] = {"radius_m": RADIUS_M, "cases": {}}
    for name, wkt in cases.items():
        recorded: dict[str, bytes] = {}
        with OgcClient.for_urls(
            source_id="pig_geology_rest", urls=GeologyRestSource.urls(entry),
            config_overrides={"total_timeout_seconds": 90.0, "max_response_bytes": 8 * 1024 * 1024, "retries": 1},
        ) as client:
            source = GeologyRestSource(entry, client)
            original = client.fetch_resource

            def capture(url, *, params=None, operation="HTTP", **kw):  # type: ignore[no-untyped-def]
                result = original(url, params=params, operation=operation, **kw)
                recorded[operation.split(":")[-1]] = result.content
                return result

            client.fetch_resource = capture  # type: ignore[method-assign]
            source.fetch(wkt, RADIUS_M)
        case_dir = target / name
        case_dir.mkdir(parents=True, exist_ok=True)
        hashes = {}
        for role, content in recorded.items():
            (case_dir / FILES[role]).write_bytes(content)
            hashes[FILES[role]] = hashlib.sha256(content).hexdigest()
        manifest["cases"][name] = {"parcel_wkt": wkt, "sha256": hashes}  # type: ignore[index]
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    extra = None
    if len(sys.argv) > 2:
        extra = {"lodz_38_25": Path(sys.argv[2]).read_text(encoding="utf-8").strip()}
    main(Path(sys.argv[1]), extra)
