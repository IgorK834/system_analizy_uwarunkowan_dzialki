"""Generator PDF-ów testowych tabel parametrów (MP-12). Uruchamiany ręcznie na hoście z ``reportlab``
(nie jest zależnością backendu); wynik — pliki PDF w tym katalogu — jest zamrożony w repozytorium.

    python3 tests/fixtures/mpzp_tables/make_fixtures.py

Treść jest syntetyczna (wzorowana na układzie „karty terenu” planów miejscowych), bez danych z prawdziwej uchwały.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet

HERE = Path(__file__).resolve().parent
FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def _font() -> str:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            pdfmetrics.registerFont(TTFont("Uni", path))
            return "Uni"
    raise SystemExit("brak czcionki z polskimi znakami")


def _table(rows: list[list[str]], font: str) -> Table:
    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), font, 8),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return table


def main() -> None:
    font = _font()
    styles = getSampleStyleSheet()
    styles["Normal"].fontName = font
    header = ["Symbol terenu", "Maksymalna wysokość zabudowy [m]", "Maksymalna powierzchnia zabudowy [%]",
              "Minimalna powierzchnia biologicznie czynna [%]", "Intensywność zabudowy"]
    story = [
        Paragraph("§ 12. Dla terenów oznaczonych symbolami 1MN, 2MN i 1U ustala się parametry zgodnie z tabelą:", styles["Normal"]),
        _table([header, ["1MN", "9", "30", "50", "0,1 – 0,6"], ["2MN", "10,5", "35", "45", "0,2 – 0,8"]], font),
        PageBreak(),
        _table([header, ["1U", "12", "60", "20", "0,4 – 1,5"]], font),
        Paragraph("§ 13. Dla terenu 1ZP ustala się zakaz zabudowy.", styles["Normal"]),
    ]
    SimpleDocTemplate(str(HERE / "zone_rows_two_pages.pdf"), pagesize=A4).build(story)

    story = [
        Paragraph("§ 7. Parametry zabudowy terenów 1MW i 2MW określa tabela:", styles["Normal"]),
        _table([
            ["Parametr", "1MW", "2MW"],
            ["maksymalna wysokość budynków", "16 m", "22 m"],
            ["maksymalny wskaźnik powierzchni zabudowy", "40%", "45%"],
            ["minimalny udział powierzchni biologicznie czynnej", "25%", "20%"],
        ], font),
    ]
    SimpleDocTemplate(str(HERE / "zone_columns.pdf"), pagesize=A4).build(story)


if __name__ == "__main__":
    main()
