"""Zamraża rzeczywiste odpowiedzi WMS Mapy glebowo-rolniczej GUGiK (GetFeatureInfo) dla działek kontrolnych (#321).

Użycie (z katalogu ``backend``, wymaga dostępu do internetu)::

    python scripts/freeze_soils_fixtures.py tests/fixtures/source_contracts/soil_agri_wms

Dla każdej działki zapisuje bajty odpowiedzi w ``<case>/point_<n>.xml`` (kolejność punktów jak w ``probe_points``) oraz ``manifest.json``
(WKT, współrzędne punktów, SHA-256). Adapter jest wołany bez zmian; zapis przechwytuje jego ``fetch_resource``. Dodatkowo zamraża dwa
punkty odniesienia poza zasięgiem opracowania (Bałtyk, Czechy — ``outside_*``).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from shapely import from_wkt

from app.core.data_sources import get_catalog
from app.modules.analysis.application.heritage import probe_points
from app.modules.analysis.infrastructure.soils_wms import SoilsWmsSource
from app.modules.imports.composition import OgcClient

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
MAX_POINTS = 9
WKT_FILES = {
    "gora_kalwaria_23_8": ROOT / "terrain" / "parcel_23_8" / "gora_kalwaria_23_8.wkt",
    "warszawa_plasko": ROOT / "terrain" / "real" / "warszawa_plasko.wkt",
    "zakopane_stok": ROOT / "terrain" / "real" / "zakopane_stok.wkt",
    "krakow_zakrzowek": ROOT / "terrain" / "real" / "krakow_zakrzowek.wkt",
}
OUTSIDE = {"outside_baltic": (480000.0, 760000.0), "outside_czechia": (500000.0, 120000.0)}


def main(target: Path) -> None:
    entry = get_catalog().get("geoportal_soil_agri_wms")
    manifest: dict[str, object] = {"max_points": MAX_POINTS, "cases": {}}
    cases: dict[str, tuple[str | None, list[tuple[float, float]]]] = {}
    for name, path in WKT_FILES.items():
        wkt = path.read_text(encoding="utf-8").strip()
        cases[name] = (wkt, probe_points(from_wkt(wkt), MAX_POINTS))
    for name, point in OUTSIDE.items():
        cases[name] = (None, [point])
    for name, (wkt, points) in cases.items():
        recorded: list[bytes] = []
        with OgcClient.for_urls(
            source_id="geoportal_soil_agri_wms", urls=SoilsWmsSource.urls(entry), config_overrides={"total_timeout_seconds": 60.0, "retries": 1},
        ) as client:
            source = SoilsWmsSource(entry, client)
            original = client.fetch_resource

            def capture(url, *, params=None, operation="HTTP", **kw):  # type: ignore[no-untyped-def]
                result = original(url, params=params, operation=operation, **kw)
                recorded.append(result.content)
                return result

            client.fetch_resource = capture  # type: ignore[method-assign]
            source.probe(points)
        case_dir = target / name
        case_dir.mkdir(parents=True, exist_ok=True)
        hashes = {}
        for index, content in enumerate(recorded):
            file_name = f"point_{index}.xml"
            (case_dir / file_name).write_bytes(content)
            hashes[file_name] = hashlib.sha256(content).hexdigest()
        manifest["cases"][name] = {"parcel_wkt": wkt, "points_epsg2180": [[round(x, 3), round(y, 3)] for x, y in points], "sha256": hashes}  # type: ignore[index]
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
