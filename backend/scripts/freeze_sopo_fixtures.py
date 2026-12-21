"""Zamraża rzeczywiste odpowiedzi SOPO (stan prac + identify) dla działek kontrolnych (#315).

Użycie (z katalogu ``backend``, wymaga dostępu do internetu)::

    python scripts/freeze_sopo_fixtures.py tests/fixtures/source_contracts/sopo

Odpowiedzi trafiają do ``<case>/stan.json``, ``<case>/identify_13.json``, ``<case>/identify_12.json`` oraz ``manifest.json``
(WKT działki, promień, SHA-256 plików). Adapter jest wołany bez zmian; zapis przechwytuje jego ``_get_json``.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from app.core.data_sources import get_catalog
from app.modules.analysis.infrastructure.landslides import SopoArcGisSource
from app.modules.imports.composition import OgcClient

RADIUS_M = 500.0
CASES = {
    "gora_kalwaria_23_8": "POLYGON((652131.49914 460398.698376,652159.798258 460406.037279,652162.371949 460411.358288,652147.068906 460444.158444,652121.452724 460437.443381,652131.49914 460398.698376))",
    "mogilany_151_6": "POLYGON((560141.846735211 231342.715492435,560137.499773701 231341.529641641,560120.657095032 231336.960760105,560122.651563529 231330.785978512,560131.242130356 231301.864528358,560136.493563817 231284.170358056,560140.207056205 231271.653480952,560161.5668373 231276.652989213,560148.994877824 231318.763951659,560141.846735211 231342.715492435))",
}


def main(target: Path) -> None:
    entry = get_catalog().get("sopo_rest")
    manifest: dict[str, object] = {"radius_m": RADIUS_M, "cases": {}}
    for name, wkt in CASES.items():
        recorded: dict[str, bytes] = {}
        with OgcClient.for_urls(
            source_id="sopo_rest", urls=SopoArcGisSource.urls(entry),
            config_overrides={"total_timeout_seconds": 90.0, "max_response_bytes": 8 * 1024 * 1024, "retries": 1},
        ) as client:
            source = SopoArcGisSource(entry, client)
            original = client.fetch_resource

            def capture(url, *, params=None, operation="HTTP", **kw):  # type: ignore[no-untyped-def]
                result = original(url, params=params, operation=operation, **kw)
                recorded[operation.split(":")[-1] if "identify" in operation else "stan"] = result.content
                return result

            client.fetch_resource = capture  # type: ignore[method-assign]
            source.fetch(wkt, RADIUS_M)
        case_dir = target / name
        case_dir.mkdir(parents=True, exist_ok=True)
        hashes = {}
        for key, content in recorded.items():
            file_name = "stan.json" if key == "stan" else f"identify_{key}.json"
            (case_dir / file_name).write_bytes(content)
            hashes[file_name] = hashlib.sha256(content).hexdigest()
        manifest["cases"][name] = {"parcel_wkt": wkt, "sha256": hashes}  # type: ignore[index]
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
