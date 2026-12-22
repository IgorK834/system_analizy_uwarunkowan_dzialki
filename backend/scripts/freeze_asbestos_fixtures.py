"""Zamraża rzeczywiste odpowiedzi WFS GeoAzbest (Baza Azbestowa) dla działek kontrolnych (#319, AU-213).

Użycie (z katalogu ``backend``, wymaga dostępu do internetu; ``manifest.json`` musi już zawierać przypadki z polem ``parcel_wkt``)::

    python scripts/freeze_asbestos_fixtures.py tests/fixtures/source_contracts/bazaazbestowa_wfs

Numery REGON są zerowane (jedyna modyfikacja bajtów źródła). Odpowiedzi trafiają do ``<case>/<warstwa>.xml`` (surowa kolekcja WFS pierwszej strony), ``<case>/commune.xml`` (liczba działek gminy) oraz do
``manifest.json`` (SHA-256 plików). Adapter jest wołany bez zmian; zapis przechwytuje jego żądania HTTP. Przypadki ``commune_only`` zapisują wyłącznie
odpowiedź o pokrycie gminy (gmina bez wpisów).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

from app.core.data_sources import get_catalog
from app.modules.analysis.infrastructure.asbestos_wfs import AsbestosWfsSource
from app.modules.imports.composition import OgcClient


_REGON = re.compile(rb"(<Q1:regon>)[^<]*(</Q1:regon>)")


def scrub(content: bytes) -> bytes:
    """Zerowanie numerów REGON podmiotów (pole nie jest czytane przez adapter i nie powinno trafiać do repozytorium)."""
    return _REGON.sub(rb"\g<1>000000000\g<2>", content)


def main(target: Path) -> None:
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    radius = float(manifest["radius_m"])
    entry = get_catalog().get("bazaazbestowa_wfs")
    for name, case in {**manifest["cases"], **manifest.get("commune_only", {})}.items():
        recorded: dict[str, bytes] = {}
        with OgcClient.for_urls(
            source_id="bazaazbestowa_wfs", urls=AsbestosWfsSource.urls(entry),
            config_overrides={"total_timeout_seconds": 90.0, "max_response_bytes": 8 * 1024 * 1024, "retries": 1},
        ) as client:
            source = AsbestosWfsSource(entry, client)
            original = client._request  # noqa: SLF001 - przechwytujemy surową odpowiedź strony WFS

            def capture(url, *, params, **kw):  # type: ignore[no-untyped-def]
                payload = original(url, params=params, **kw)
                query = dict(params)
                key = "commune" if "cql_filter" in query else query["typeNames"].split(":")[-1]
                recorded.setdefault(key, payload.content)
                return payload

            client._request = capture  # type: ignore[method-assign]  # noqa: SLF001
            if "parcel_wkt" in case:
                fetched = source.fetch(case["parcel_wkt"], radius, case["commune"])
                if fetched.errors or fetched.commune_error:
                    raise SystemExit(f"{name}: błędy {fetched.errors} {fetched.commune_error}")
            else:
                source._commune_records(case["commune"])  # noqa: SLF001
        case_dir = target / name
        case_dir.mkdir(parents=True, exist_ok=True)
        case["sha256"] = {}
        for key, content in sorted(recorded.items()):
            content = scrub(content)
            (case_dir / f"{key}.xml").write_bytes(content)
            case["sha256"][f"{key}.xml"] = hashlib.sha256(content).hexdigest()
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
