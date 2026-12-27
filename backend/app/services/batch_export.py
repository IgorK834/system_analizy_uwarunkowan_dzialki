"""Raport zbiorczy partii (#348, ADR-066): ``summary.csv`` i archiwum ``results.zip`` z analizami i raportami PDF.

Zawartość archiwum: ``summary.csv`` (jeden wiersz na element partii, także odrzucony i nieudany), ``manifest.json`` (statusy,
kody błędów, skróty SHA-256 plików) oraz ``items/<nr>/analysis.json`` i — gdy wybrano — ``items/<nr>/report.pdf`` dla
elementów zakończonych sukcesem. Brak danych nie jest „brakiem ograniczeń”: kolumna ``status`` mówi, czy element policzono,
a ``risk_sections`` niesie status każdej sekcji ryzyk (``available|unavailable|error|unknown``). Pliki nie zawierają tokenów
dostępu. Komórki CSV zaczynające się od znaku formuły dostają apostrof.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import tempfile
from collections.abc import Callable
from datetime import datetime, timezone
from typing import IO, Any, Final
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from app.modules.analysis.application.batch import BatchItemView, BatchView, csv_cell
from app.schemas.analyze import AnalyzeResponse
from app.shared.mpzp_status_text import MPZP_RU_IN_FORCE_UNCONFIRMED

SUMMARY_COLUMNS: Final[tuple[str, ...]] = (
    "index",
    "ref",
    "parcel_identifier",
    "status",
    "error_code",
    "error_detail",
    "analysis_id",
    "analysis_status",
    "completeness",
    "completeness_headline",
    "area_sqm",
    "mpzp_zones",
    "mpzp_municipal_symbols",
    "pog_legal_status",
    "pog_coverage_status",
    "risks_count",
    "risks",
    "risk_sections",
    "job_sections",
    "report_file",
)
MANIFEST_SCHEMA: Final[str] = "batch-results/1"
_ZIP_EPOCH: Final[tuple[int, int, int, int, int, int]] = (2026, 1, 1, 0, 0, 0)

ResponseLoader = Callable[[int], AnalyzeResponse | None]
PdfRenderer = Callable[[int], bytes]


def _summary_row(item: BatchItemView, response: AnalyzeResponse | None, report_file: str | None) -> list[str]:
    row: dict[str, Any] = {
        "index": item.index,
        "ref": item.ref,
        "parcel_identifier": item.parcel_identifier,
        "status": item.status,
        "error_code": item.error.code if item.error else None,
        "error_detail": item.error.detail if item.error else None,
        "analysis_id": item.analysis_id,
        "job_sections": ";".join(f"{key}:{value.get('status')}" for key, value in item.sections.items()) or None,
        "report_file": report_file,
    }
    if response is not None:
        row["analysis_status"] = response.status
        if response.completeness is not None:
            row["completeness"] = f"{response.completeness.checked}/{response.completeness.total}"
            row["completeness_headline"] = response.completeness.headline
        if response.parcel is not None:
            row["area_sqm"] = response.parcel.metrics.area_sqm
        row["mpzp_zones"] = ";".join(zone.zone_symbol for zone in response.mpzp_zones) or None
        state = response.mpzp_status
        if row["mpzp_zones"] and state is not None and MPZP_RU_IN_FORCE_UNCONFIRMED in state.reason_codes:
            row["mpzp_zones"] += " (obowiązywanie niepotwierdzone)"
        dominant = state.document_selection.dominant_act if state is not None and state.document_selection else None
        if dominant is not None:
            # Także bez stref: wiersz musi mówić, że tekst i parametry nie dotyczą całej działki.
            row["mpzp_zones"] = f"{row['mpzp_zones'] or 'brak stref'} ({dominant.message})"
        municipal = state.municipal_symbols if state is not None else None
        if municipal is not None:
            # Symbole z usługi miasta zawsze ze źródłem, datą i zastrzeżeniem (ADR-076).
            listed = ", ".join(f"{item.symbol} {item.share_pct:.2f}%" for item in municipal.symbols) or "brak symbolu"
            row["mpzp_municipal_symbols"] = f"{listed}. {municipal.message} {municipal.notice}"
        if response.pog is not None:
            row["pog_legal_status"] = response.pog.legal_status
            row["pog_coverage_status"] = response.pog.coverage_status
        row["risks_count"] = len(response.risks)
        row["risks"] = ";".join(f"{risk.risk_type}:{risk.severity or 'n/a'}" for risk in response.risks) or None
        row["risk_sections"] = ";".join(f"{section.section}:{section.status}" for section in response.risk_sections) or None
    return [csv_cell(row.get(column)) for column in SUMMARY_COLUMNS]


def render_summary_csv(rows: list[list[str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(SUMMARY_COLUMNS)
    writer.writerows(rows)
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")  # BOM: Excel poprawnie czyta polskie znaki


def _analysis_json(response: AnalyzeResponse) -> bytes:
    payload = response.model_dump(mode="json")
    payload.pop("access_token", None)  # token dostępu nie trafia do plików archiwum
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")


def build_summary_csv(view: BatchView, load: ResponseLoader) -> bytes:
    rows = [
        _summary_row(item, load(item.analysis_id) if item.status == "succeeded" and item.analysis_id is not None else None, None)
        for item in view.items
    ]
    return render_summary_csv(rows)


def build_results_zip(
    view: BatchView, load: ResponseLoader, render_pdf: PdfRenderer | None
) -> IO[bytes]:
    """Archiwum w pliku tymczasowym (do ``max_size`` w pamięci); wołający zamyka plik po wysłaniu.

    Błąd renderowania PDF jednego elementu nie przerywa archiwum: manifest zapisuje ``report_error`` dla tego elementu."""
    spool = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024)  # noqa: SIM115 - zamyka wołający
    manifest_items: list[dict[str, Any]] = []
    rows: list[list[str]] = []
    with ZipFile(spool, "w", ZIP_DEFLATED) as archive:

        def add(name: str, data: bytes) -> dict[str, Any]:
            info = ZipInfo(name, date_time=_ZIP_EPOCH)
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
            return {"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}

        for item in view.items:
            response = load(item.analysis_id) if item.status == "succeeded" and item.analysis_id is not None else None
            files: list[dict[str, Any]] = []
            report_file: str | None = None
            report_error: str | None = None
            if response is not None:
                base = f"items/{item.index:03d}"
                files.append(add(f"{base}/analysis.json", _analysis_json(response)))
                if render_pdf is not None and item.analysis_id is not None:
                    try:
                        files.append(add(f"{base}/report.pdf", render_pdf(item.analysis_id)))
                        report_file = f"{base}/report.pdf"
                    except Exception as exc:  # noqa: BLE001 - jeden raport nie psuje archiwum; powód trafia do manifestu
                        report_error = type(exc).__name__
            rows.append(_summary_row(item, response, report_file))
            manifest_items.append(
                {
                    "index": item.index,
                    "ref": item.ref,
                    "parcel_identifier": item.parcel_identifier,
                    "status": item.status,
                    "error": {"code": item.error.code, "detail": item.error.detail, "http_status": item.error.http_status}
                    if item.error
                    else None,
                    "analysis_id": item.analysis_id,
                    "files": files,
                    "report_error": report_error,
                }
            )
        summary = add("summary.csv", render_summary_csv(rows))
        manifest = {
            "schema": MANIFEST_SCHEMA,
            "batch_id": view.id,
            "label": view.label,
            "batch_status": view.status,
            "finished": view.finished,
            "counts": view.counts,
            "created_at": view.created_at.isoformat(),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "summary": summary,
            "items": manifest_items,
        }
        add("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    spool.seek(0)
    return spool
