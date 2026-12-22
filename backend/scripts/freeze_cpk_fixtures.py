"""Zamraża rzeczywiste odpowiedzi WFS „Port Polska (CPK)” GUGiK dla działek kontrolnych (#322, AU-216).

Użycie (z katalogu ``backend``, wymaga dostępu do internetu; ``manifest.json`` musi już zawierać przypadki z polem ``parcel_wkt``)::

    python scripts/freeze_cpk_fixtures.py tests/fixtures/source_contracts/cpk_wfs

Odpowiedzi trafiają do ``<case>/<warstwa>.xml`` (surowy kształt kolekcji WFS) oraz do ``manifest.json`` (SHA-256 plików). Adapter jest
wołany bez zmian; zapis przechwytuje jego ``fetch_wfs``. Działki pochodzą z ULDK (GetParcelById, 2026-12-22): ``baranow_zaby_83`` leży w
obszarze, ``teresin_seroki_205`` przecina jego granicę, ``teresin_seroki_234_9`` i ``teresin_ludwikow_65`` są ok. 30 i 120 m poza nim,
``gora_kalwaria_23_8`` jest daleko poza obszarem CPK.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from app.core.data_sources import get_catalog
from app.modules.analysis.infrastructure.cpk_wfs import CpkWfsSource
from app.modules.imports.composition import OgcClient


def main(target: Path) -> None:
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    radius = float(manifest["radius_m"])
    entry = get_catalog().get("cpk_wfs")
    for name, case in manifest["cases"].items():
        recorded: dict[str, bytes] = {}
        with OgcClient.for_urls(
            source_id="cpk_wfs", urls=CpkWfsSource.urls(entry),
            config_overrides={"total_timeout_seconds": 90.0, "max_response_bytes": 8 * 1024 * 1024, "retries": 1},
        ) as client:
            source = CpkWfsSource(entry, client)
            original = client._request  # noqa: SLF001 - przechwytujemy surową odpowiedź strony WFS
            layer_of = {f"ms:{layer}": layer for layer in ("Zakazy_inwestycyjne_sz", "Zakazy_inwestycyjne", "Prawo_wykonywania_badan", "Plany_Rezerwacji_Terenu")}

            def capture(url, *, params, **kw):  # type: ignore[no-untyped-def]
                payload = original(url, params=params, **kw)
                layer = layer_of[dict(params)["typeNames"]]
                recorded.setdefault(layer, payload.content)  # pierwsza strona; kolejne są puste albo powtórzone
                return payload

            client._request = capture  # type: ignore[method-assign]  # noqa: SLF001
            fetched = source.fetch(case["parcel_wkt"], radius)
        if fetched.errors:
            raise SystemExit(f"{name}: błędy warstw {fetched.errors}")
        case_dir = target / name
        case_dir.mkdir(parents=True, exist_ok=True)
        case["sha256"] = {}
        for layer, content in sorted(recorded.items()):
            (case_dir / f"{layer}.xml").write_bytes(content)
            case["sha256"][f"{layer}.xml"] = hashlib.sha256(content).hexdigest()
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
