#!/usr/bin/env python3
"""Porównanie silników rasteryzacji PDF (``pymupdf`` vs ``pdfium``) na zamrożonym korpusie MPZP (AU-407, ADR-046).

Skrypt niczego nie pobiera. Z zamrożonych stron tekstowych korpusu ewaluacyjnego
(``tests/fixtures/mpzp_evaluation/documents/*/pages.json``) buduje syntetyczne skany: strona tekstu jest
renderowana (PyMuPDF — wyłącznie generator danych testowych), zapisywana jako JPEG z lekkim obrotem i
szumem kompresji i wstawiana do PDF jako sam obraz (bez warstwy tekstowej), jak realny skan. Następnie dla
każdego silnika (tego samego kodu produkcyjnego ``pdf_raster`` + Tesseract ``pol``) mierzy:

* czas rasteryzacji i czas OCR na stronę,
* zgodność tekstu OCR z tekstem wzorcowym (dokładność słów, odsetek znaków błędnych CER),
* odzysk tokenów liczbowych niosących parametry (np. ``12 m``, ``30%``, ``0,4``),
* zgodność wymiarów obrazu między silnikami oraz średnią różnicę pikseli (render bezpośrednio PDF).

Użycie (z katalogu ``backend/``, w obrazie testowym z Tesseract)::

    python -m scripts.compare_pdf_backends --output ../docs/evaluation/results/au-407-pdf-backends.json
"""

from __future__ import annotations

import argparse
import io
import json
import os
import platform
import re
import statistics
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

CORPUS_DIR = BACKEND_DIR / "tests" / "fixtures" / "mpzp_evaluation" / "documents"
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?\s?(?:%|m²|m2|m|kW|kondygnacj\w*)?")
WORD_RE = re.compile(r"\w+", re.UNICODE)
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


def _font() -> str:
    return next(path for path in FONT_CANDIDATES if os.path.exists(path))


def _pages_of(path: Path, per_doc: int) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    pages = data["pages"] if isinstance(data, dict) else data
    texts = [p if isinstance(p, str) else p.get("text", "") for p in pages]
    # Strony o największej gęstości liczb: tam leżą parametry stref.
    texts.sort(key=lambda t: -len(NUMBER_RE.findall(t)))
    return [t[:2600] for t in texts[:per_doc] if len(t) > 400]


def build_scan(text: str, dpi: int = 200) -> bytes:
    """Skan jednej strony: tekst -> obraz JPEG (obrót 0,6°, jakość 60) -> PDF tylko z obrazem."""
    import fitz
    from PIL import Image

    source = fitz.open()
    page = source.new_page()
    page.insert_font(fontname="dv", fontfile=_font())
    page.insert_textbox(fitz.Rect(40, 40, 555, 800), text, fontname="dv", fontsize=9.5)
    pixmap = page.get_pixmap(dpi=dpi, alpha=False)
    image = Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("L")
    image = image.rotate(0.6, resample=Image.BICUBIC, fillcolor=255)
    jpeg = io.BytesIO()
    image.save(jpeg, format="JPEG", quality=60)
    scan = fitz.open()
    target = scan.new_page(width=page.rect.width, height=page.rect.height)
    target.insert_image(target.rect, stream=jpeg.getvalue())
    return scan.tobytes()


def _words(text: str) -> list[str]:
    return [w.casefold() for w in WORD_RE.findall(text)]


def _numbers(text: str) -> list[str]:
    return [re.sub(r"\s+", "", m).replace(",", ".").casefold() for m in NUMBER_RE.findall(text)]


def score(reference: str, hypothesis: str) -> dict[str, float]:
    ref_words, hyp_words = _words(reference), _words(hypothesis)
    word_ratio = SequenceMatcher(None, ref_words, hyp_words, autojunk=False).ratio()
    ref_chars = " ".join(ref_words)
    hyp_chars = " ".join(hyp_words)
    char_ratio = SequenceMatcher(None, ref_chars, hyp_chars, autojunk=False).ratio()
    ref_numbers = _numbers(reference)
    hyp_numbers = list(_numbers(hypothesis))
    hit = 0
    for number in ref_numbers:
        if number in hyp_numbers:
            hyp_numbers.remove(number)
            hit += 1
    return {
        "word_similarity": word_ratio,
        "char_error_rate": 1.0 - char_ratio,
        "number_recall": hit / len(ref_numbers) if ref_numbers else 1.0,
        "numbers": float(len(ref_numbers)),
    }


def run_backend(backend: str, scans: list[tuple[str, str, bytes]], dpi: int) -> dict[str, Any]:
    os.environ["PDF_RENDER_BACKEND"] = backend
    from app.modules.documents.infrastructure.ocr_tesseract import _ocr_pdf_sync, _OcrPayload
    from app.shared.pdf_raster import open_pdf

    rows: list[dict[str, Any]] = []
    for name, reference, pdf in scans:
        started = time.perf_counter()
        with open_pdf(pdf) as document:
            rendered = document.render(0, dpi / 72.0)
        render_s = time.perf_counter() - started
        started = time.perf_counter()
        result = _ocr_pdf_sync(_OcrPayload(pdf, "pol", dpi))
        total_s = time.perf_counter() - started
        text = " ".join(page.text for page in result.pages)
        row = {
            "sample": name,
            "render_s": render_s,
            "ocr_total_s": total_s,
            "mean_confidence": result.quality_score,
            "size_px": [rendered.width_px, rendered.height_px],
            "ocr_text": text,
            **score(reference, text),
        }
        rows.append(row)
    return {"backend": backend, "rows": rows}


def _mean(rows: list[dict[str, Any]], key: str) -> float:
    return statistics.fmean(r[key] for r in rows)


def pixel_difference(pdfs: list[tuple[str, bytes]], dpi: int) -> list[dict[str, Any]]:
    """Różnica obrazów z tego samego PDF (wektorowy tekst) między silnikami."""
    from PIL import Image, ImageChops

    from app.shared.pdf_raster import open_pdf

    out: list[dict[str, Any]] = []
    for name, pdf in pdfs:
        with open_pdf(pdf, "pymupdf") as a, open_pdf(pdf, "pdfium") as b:
            ra, rb = a.render(0, dpi / 72.0), b.render(0, dpi / 72.0)
        ia = Image.open(io.BytesIO(ra.png)).convert("L")
        ib = Image.open(io.BytesIO(rb.png)).convert("L")
        entry: dict[str, Any] = {"sample": name, "size_pymupdf": [ra.width_px, ra.height_px], "size_pdfium": [rb.width_px, rb.height_px]}
        if ia.size == ib.size:
            diff = ImageChops.difference(ia, ib)
            histogram = diff.histogram()
            total = ia.size[0] * ia.size[1]
            entry["mean_abs_diff_0_255"] = sum(i * c for i, c in enumerate(histogram)) / total
        out.append(entry)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=int, default=6, help="liczba dokumentów korpusu")
    parser.add_argument("--pages-per-doc", type=int, default=2)
    parser.add_argument("--dpi", type=int, default=300, help="DPI rasteryzacji przed OCR (produkcja: 300)")
    parser.add_argument("--scan-dpi", type=int, default=200, help="DPI obrazu osadzonego w syntetycznym skanie")
    parser.add_argument("--repeat", type=int, default=3, help="powtórzenia pomiaru czasu (mediana)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    scans: list[tuple[str, str, bytes]] = []
    for doc in sorted(CORPUS_DIR.iterdir())[: args.docs * 2]:
        pages_file = doc / "pages.json"
        if not pages_file.exists() or len(scans) >= args.docs * args.pages_per_doc:
            continue
        for index, text in enumerate(_pages_of(pages_file, args.pages_per_doc)):
            scans.append((f"{doc.name}#{index}", text, build_scan(text, args.scan_dpi)))
    if not scans:
        print("brak próbek", file=sys.stderr)
        return 2

    results: dict[str, Any] = {}
    for backend in ("pymupdf", "pdfium"):
        runs = [run_backend(backend, scans, args.dpi) for _ in range(args.repeat)]
        rows = runs[0]["rows"]
        for key in ("render_s", "ocr_total_s"):
            for i, row in enumerate(rows):
                row[key] = statistics.median(run["rows"][i][key] for run in runs)
        results[backend] = {
            "mean_word_similarity": _mean(rows, "word_similarity"),
            "mean_char_error_rate": _mean(rows, "char_error_rate"),
            "mean_number_recall": _mean(rows, "number_recall"),
            "mean_confidence": _mean(rows, "mean_confidence"),
            "median_render_s": statistics.median(r["render_s"] for r in rows),
            "median_ocr_total_s": statistics.median(r["ocr_total_s"] for r in rows),
            "rows": [{k: v for k, v in r.items() if k != "ocr_text"} for r in rows],
            "identical_ocr_text_to": None,
        }
        results[backend]["_texts"] = [r["ocr_text"] for r in rows]
    same = sum(1 for a, b in zip(results["pymupdf"]["_texts"], results["pdfium"]["_texts"]) if a == b)
    for backend in ("pymupdf", "pdfium"):
        results[backend].pop("_texts")
    texts_identical = {"identical_pages": same, "pages": len(scans)}

    # Wektorowy PDF tekstowy z korpusu: różnica obrazów między silnikami.
    import fitz

    vector: list[tuple[str, bytes]] = []
    for name, text, _pdf in scans[:4]:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_font(fontname="dv", fontfile=_font())
        page.insert_textbox(fitz.Rect(40, 40, 555, 800), text, fontname="dv", fontsize=9.5)
        vector.append((name, doc.tobytes()))
    payload = {
        "dpi": args.dpi,
        "scan_dpi": args.scan_dpi,
        "samples": len(scans),
        "repeat": args.repeat,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ocr_text_identical": texts_identical,
        "backends": results,
        "vector_pixel_difference": pixel_difference(vector, args.dpi),
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    summary = {k: {m: round(v, 4) for m, v in results[k].items() if m.startswith(("mean", "median"))} for k in results}
    print(json.dumps({"samples": len(scans), "ocr_text_identical": texts_identical, "summary": summary}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
