"""Nagrywa odpowiedzi usług dla ewaluatora lejka „od działki” (MP-02): KIMPZP GetFeatureInfo i RU WFS ``app-mpzp``.

Uruchomienie w obrazie backendu (łańcuch certyfikatów RU jest zaufany w obrazie; TLS jest zawsze weryfikowany)::

    docker run --rm --entrypoint python -w /app \\
      -v <repo>/backend/scripts:/app/scripts:ro -v <repo>/backend/app:/app/app:ro \\
      -v <repo>/backend/tests:/app/tests:ro \\
      -v <repo>/backend/tests/fixtures/mpzp_parcel_funnel/recorded:/out dzialki-backend-test:latest \\
      -m scripts.capture_mpzp_funnel_fixtures /out [--only SLUG ...] [--dry-run]

Dla każdej działki korpusu referencyjnego (geometria z ``reference_corpus/artifacts/parcels`` — nie trzeba ULDK),
której brakuje zamrożonej odpowiedzi w ``source_contracts``, skrypt wysyła:

* KIMPZP: jedno ``GetFeatureInfo`` w ``representative_point`` działki (parametry z ``_build_get_feature_info_params``);
* RU: ``AktPlanowaniaPrzestrzennego`` dla ``bbox`` działki, a gdy zwrócono akty — ``DokumentFormalny`` i
  ``RysunekAktuPlanowaniaPrzestrzennego`` po ``resourceId`` (tylko odpowiedzi usługi, bez plików uchwał).

Najwyżej 4 żądania na działkę (+ jedno ponowienie po błędzie transportu albo HTTP >= 500), 2 s przerwy między
żądaniami, hosty z allowlisty, limit 2 MB na odpowiedź. Porażki zapisuje jako porażki (``status`` w manifeście:
``ok`` | ``service_exception`` | ``http_error`` | ``transport_error`` | ``too_large``), nie powtarza ich dalej.
Odpowiedzi są zapisywane bajt w bajt; manifesty (``kimpzp/manifest.json``, ``ru/manifest.json``) mają URL,
czas UTC, status HTTP, typ treści, rozmiar i SHA-256. Istniejące pliki nie są nadpisywane.

Zbiór ślepy (issue 371): ``--parcels DZIALKI.json --fixtures-root KATALOG`` nagrywa wskazane działki zamiast korpusu
referencyjnego (``{parcel_id: {"municipality": …, "wkt": "POLYGON(…) w EPSG:2180"}}``; ``target`` musi leżeć w
``KATALOG``) i zapisuje ``target/frozen.json`` dla ``mpzp_blind_parcels_to_funnel_truth.py --frozen``. Kanał bez
odpowiedzi (błąd transportu) nie trafia do ``frozen.json``, a ponowne uruchomienie próbuje go nagrać jeszcze raz.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.shared.safe_xml import fromstring_safe  # noqa: E402  (jedyna droga parsowania XML z sieci, #382)

CORPUS = BACKEND_DIR / "tests/fixtures/reference_corpus"
CONTRACTS = BACKEND_DIR / "tests/fixtures/source_contracts"
ALLOWED_HOSTS = frozenset({"mapy.geoportal.gov.pl", "rejestr-urbanistyczny.gov.pl"})
KIMPZP_URL = (
    "https://mapy.geoportal.gov.pl/wss/ext/KrajowaIntegracjaMiejscowychPlanowZagospodarowaniaPrzestrzennego"
)
RU_WFS_URL = "https://rejestr-urbanistyczny.gov.pl/uslugi-sieciowe/app-mpzp/wfs"
MAX_BYTES = 2_000_000
PAUSE_SECONDS = 2.0
RETRY_PAUSE_SECONDS = 10.0
TIMEOUT_SECONDS = 60.0


def ascii_slug(municipality: str, identifier: str) -> str:
    text = unicodedata.normalize("NFKD", municipality.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return f"{text}_{identifier.replace('/', '_')}"


def classify(status: int, content: bytes) -> str:
    """Zgrubna klasa odpowiedzi do manifestu; ocena merytoryczna należy do kodu produkcyjnego."""
    if status >= 400:
        return "http_error"
    head = content[:4000].lower()
    if b"serviceexceptionreport" in head or b"<oms_error" in head or b"exceptionreport" in head:
        return "service_exception"
    return "ok"


class Recorder:
    def __init__(self, client, pause: float = PAUSE_SECONDS) -> None:  # noqa: ANN001 - httpx.Client
        self.client = client
        self.pause = pause
        self.requests = 0
        self.errors = 0
        self._last = 0.0

    def get(self, url: str, params: dict[str, str]) -> dict:
        """Jedno żądanie GET (z jednym ponowieniem po błędzie transportu/5xx); zwraca opis wyniku."""
        import httpx

        host = urlsplit(url).hostname or ""
        if host not in ALLOWED_HOSTS:
            raise RuntimeError(f"host spoza allowlisty: {host}")
        attempts = 0
        while True:
            attempts += 1
            wait = self.pause - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self.requests += 1
            fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            result: dict = {"fetched_at": fetched_at, "attempts": attempts}
            try:
                with self.client.stream("GET", url, params=params) as response:
                    chunks: list[bytes] = []
                    size = 0
                    too_large = False
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > MAX_BYTES:
                            too_large = True
                            break
                        chunks.append(chunk)
                    content = b"".join(chunks)
                    result.update(
                        request_url=str(response.request.url),
                        http_status=response.status_code,
                        content_type=response.headers.get("content-type"),
                        content=None if too_large else content,
                        status="too_large" if too_large else classify(response.status_code, content),
                    )
            except httpx.HTTPError as exc:
                result.update(
                    request_url=str(self.client.build_request("GET", url, params=params).url),
                    http_status=None,
                    content_type=None,
                    content=None,
                    status="transport_error",
                    error=type(exc).__name__,
                )
            self._last = time.monotonic()
            retryable = result["status"] == "transport_error" or (result["http_status"] or 0) >= 500
            if retryable and attempts < 2:
                time.sleep(RETRY_PAUSE_SECONDS)
                self._last = time.monotonic()
                continue
            if result["status"] != "ok":
                self.errors += 1
            return result


def file_entry(result: dict, **meta: object) -> dict:
    content = result.get("content")
    entry = {
        **meta,
        "request_url": result["request_url"],
        "fetched_at": result["fetched_at"],
        "http_status": result["http_status"],
        "content_type": result["content_type"],
        "status": result["status"],
        "attempts": result["attempts"],
    }
    if result.get("error"):
        entry["error"] = result["error"]
    if content is not None:
        entry["size_bytes"] = len(content)
        entry["sha256"] = hashlib.sha256(content).hexdigest()
    return entry


def covered(manifest_path: Path, key: str) -> set[str]:
    data = json.loads(manifest_path.read_text("utf-8"))
    values = data["files"].values() if key == "files" else data["cases"].values()
    return {item["parcel_identifier"] for item in values if item.get("parcel_identifier")}


def load_manifest(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text("utf-8"))
    return {"files": {}, "cases": {}}


def save_manifest(path: Path, manifest: dict) -> None:
    manifest["files"] = dict(sorted(manifest["files"].items()))
    manifest["cases"] = dict(sorted(manifest["cases"].items()))
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", "utf-8")


def build_frozen(
    plan: list[dict], kim_manifest: dict, ru_manifest: dict, relative: str, as_of: str
) -> tuple[dict[str, dict], list[str]]:
    """``frozen`` dla konwertera prawdy lejka i lista kanałów, których nie udało się nagrać."""
    frozen: dict[str, dict] = {}
    missing: list[str] = []
    for item in plan:
        slug, identifier = item["slug"], item["identifier"]
        entry: dict = {"as_of": as_of, "parcel": {"wkt": item["wkt"]}}
        kimpzp = kim_manifest["files"].get(f"{slug}.html")
        if kimpzp and "sha256" in kimpzp:
            entry["kimpzp"] = {
                "file": f"{relative}/kimpzp/{slug}.html",
                "http_status": kimpzp["http_status"],
                "content_type": kimpzp["content_type"],
            }
        else:
            missing.append(f"{identifier}: kimpzp")
        acts = ru_manifest["files"].get(f"{slug}__acts.xml")
        if acts and "sha256" in acts:
            entry["ru"] = {"case": slug, "dir": f"{relative}/ru", "acts_http_status": acts["http_status"]}
        else:
            missing.append(f"{identifier}: ru")
        frozen[identifier] = entry
    return frozen, missing


def parcel_plan(path: Path) -> list[dict]:
    """Działki z pliku ``--parcels``; obrys w EPSG:2180."""
    data = json.loads(path.read_text("utf-8"))
    return [
        {
            "slug": ascii_slug(spec["municipality"], identifier),
            "municipality": spec["municipality"],
            "identifier": identifier,
            "case_id": None,
            "wkt": spec["wkt"],
        }
        for identifier, spec in data.items()
    ]


def forget_transport_errors(manifest: dict, slugs: set[str]) -> None:
    """Usuwa zapisy bez odpowiedzi (błąd transportu), żeby ponowny bieg spróbował je nagrać."""
    for name, entry in list(manifest["files"].items()):
        slug = name.split("__")[0].removesuffix(".html")
        if slug in slugs and entry["status"] in {"transport_error", "too_large"}:
            del manifest["files"][name]
            if name.endswith("__acts.xml"):
                manifest["cases"].pop(slug, None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", help="katalog wyjścia (podkatalogi kimpzp/ i ru/)")
    parser.add_argument("--only", nargs="*", default=None, help="tylko wskazane slugi")
    parser.add_argument("--dry-run", action="store_true", help="pokaż plan bez żądań")
    parser.add_argument("--pause", type=float, default=PAUSE_SECONDS)
    parser.add_argument("--parcels", type=Path, help="JSON działek zbioru ślepego zamiast korpusu referencyjnego")
    parser.add_argument("--fixtures-root", type=Path, help="(z --parcels) katalog danych lejka, w którym leży target")
    args = parser.parse_args(argv)
    target = Path(args.target).resolve()
    relative = ""
    if args.parcels is not None:
        if args.fixtures_root is None or args.fixtures_root.resolve() not in target.parents:
            parser.error("--parcels wymaga --fixtures-root zawierającego katalog target")
        relative = target.relative_to(args.fixtures_root.resolve()).as_posix()
        args.parcels = args.parcels.resolve()

    os.chdir(BACKEND_DIR)
    import httpx
    from shapely import from_wkt
    from shapely.geometry import shape

    from app.modules.planning.infrastructure.ru_mpzp_acts import (
        SRS_URN_2180,
        TYPE_ACT,
        TYPE_DOCUMENT,
        TYPE_DRAWING,
        _bbox_param,
        gml_id_for,
        parse_act,
    )
    from app.services.mpzp import _build_get_feature_info_params

    if args.parcels is not None:
        plan = parcel_plan(args.parcels)
        have_kimpzp: set[str] = set()
        have_ru: set[str] = set()
    else:
        corpus = json.loads((CORPUS / "manifest.json").read_text("utf-8"))["cases"]
        have_kimpzp = covered(CONTRACTS / "kimpzp/manifest.json", "files")
        have_ru = covered(CONTRACTS / "ru_mpzp_acts/manifest.json", "cases")
        plan = []
        for case in corpus:
            identifier = case.get("parcel_identifier") or case.get("identifier") or case["case_id"]
            municipality = case.get("municipality") or case.get("gmina")
            plan.append(
                {"slug": ascii_slug(municipality, identifier), "municipality": municipality,
                 "identifier": identifier, "case_id": case["case_id"], "wkt": None}
            )
    if args.only is not None:
        plan = [item for item in plan if item["slug"] in args.only]

    kim_dir, ru_dir = target / "kimpzp", target / "ru"
    kim_manifest = load_manifest(kim_dir / "manifest.json")
    ru_manifest = load_manifest(ru_dir / "manifest.json")
    if args.parcels is not None:
        slugs = {item["slug"] for item in plan}
        forget_transport_errors(kim_manifest, slugs)
        forget_transport_errors(ru_manifest, slugs)
    if args.dry_run:
        for item in plan:
            slug, identifier = item["slug"], item["identifier"]
            print(slug, "KIMPZP" if identifier not in have_kimpzp else "-", "RU" if identifier not in have_ru else "-")
        return 0
    kim_dir.mkdir(parents=True, exist_ok=True)
    ru_dir.mkdir(parents=True, exist_ok=True)

    base = {
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "outputFormat": "application/gml+xml; version=3.2", "srsName": SRS_URN_2180,
        "count": "100", "startIndex": "0",
    }
    with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False, verify=True) as client:
        recorder = Recorder(client, pause=args.pause)
        for item in plan:
            slug, municipality, identifier, case_id = (
                item["slug"], item["municipality"], item["identifier"], item["case_id"]
            )
            if item["wkt"] is None:
                feature = json.loads((CORPUS / "artifacts/parcels" / f"{case_id}.geojson").read_text("utf-8"))
                geometry = feature["geometry"] if feature.get("type") == "Feature" else feature
                polygon = shape(geometry)
                wkt = polygon.wkt
            else:
                polygon = from_wkt(item["wkt"])
                wkt = item["wkt"]
            point = polygon.representative_point()
            x, y = round(point.x, 3), round(point.y, 3)
            bbox = tuple(polygon.bounds)

            if identifier not in have_kimpzp and f"{slug}.html" not in kim_manifest["files"]:
                result = recorder.get(KIMPZP_URL, _build_get_feature_info_params(x, y))
                name = f"{slug}.html"
                if result["content"] is not None:
                    (kim_dir / name).write_bytes(result["content"])
                kim_manifest["files"][name] = file_entry(
                    result, municipality=municipality, parcel_identifier=identifier, corpus_case=case_id,
                    point_epsg2180=[x, y],
                )
                print(f"KIMPZP {name}: {result['status']} HTTP {result['http_status']}")

            if identifier in have_ru or slug in ru_manifest["cases"]:
                continue
            entry = {
                "municipality": municipality, "parcel_identifier": identifier, "corpus_case": case_id,
                "parcel_wkt_epsg2180": wkt, "bbox_epsg2180": [round(v, 3) for v in bbox],
            }
            ru_manifest["cases"][slug] = entry
            result = recorder.get(RU_WFS_URL, {**base, "typeNames": TYPE_ACT, "bbox": _bbox_param(bbox)})
            name = f"{slug}__acts.xml"
            if result["content"] is not None:
                (ru_dir / name).write_bytes(result["content"])
            ru_manifest["files"][name] = file_entry(result, case=slug, kind="acts")
            entry["acts_status"] = result["status"]
            print(f"RU {name}: {result['status']} HTTP {result['http_status']}")
            if result["status"] != "ok":
                continue
            document_ids: list[str] = []
            drawing_ids: list[str] = []
            root = fromstring_safe(result["content"])
            for member in root:
                for child in member:
                    act = parse_act(ElementTree.tostring(child, encoding="utf-8"))
                    if act is None:
                        continue
                    document_ids += [gml_id_for(path) for _, path in act.document_refs]
                    drawing_ids += [gml_id_for(path) for path in act.drawing_refs]
            entry["acts_with_documents"] = len(set(document_ids))
            for kind, type_name, ids in (
                ("documents", TYPE_DOCUMENT, document_ids), ("drawings", TYPE_DRAWING, drawing_ids)
            ):
                unique = list(dict.fromkeys(ids))
                if not unique:
                    continue
                result = recorder.get(RU_WFS_URL, {**base, "typeNames": type_name, "resourceId": ",".join(unique)})
                name = f"{slug}__{kind}.xml"
                if result["content"] is not None:
                    (ru_dir / name).write_bytes(result["content"])
                ru_manifest["files"][name] = file_entry(result, case=slug, kind=kind, resource_ids=unique)
                entry[f"{kind}_status"] = result["status"]
                print(f"RU {name}: {result['status']} HTTP {result['http_status']}")
            save_manifest(kim_dir / "manifest.json", kim_manifest)
            save_manifest(ru_dir / "manifest.json", ru_manifest)
        print(f"żądania: {recorder.requests}, błędy usług: {recorder.errors}")
    save_manifest(kim_dir / "manifest.json", kim_manifest)
    save_manifest(ru_dir / "manifest.json", ru_manifest)
    if args.parcels is not None:
        as_of = datetime.now(timezone.utc).date().isoformat()
        frozen, missing = build_frozen(plan, kim_manifest, ru_manifest, relative, as_of)
        (target / "frozen.json").write_text(json.dumps(frozen, ensure_ascii=False, indent=2) + "\n", "utf-8")
        for line in missing:
            print(f"BRAK odpowiedzi — {line}")
        return 1 if missing else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
