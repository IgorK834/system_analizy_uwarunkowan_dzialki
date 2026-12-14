"""Wykresy raportu PDF jako lokalnie generowane SVG (#334, ADR-039).

Czysty Python, bez bibliotek wykresowych i bez IO: funkcje dostają liczby z zapisanego wyniku analizy i zwracają
``ChartResult`` — albo gotowy, deterministyczny SVG, albo jawną notatkę „brak danych”. Reguły domenowe:

* ``null`` ≠ 0: brak wartości nigdy nie jest rysowany jako zero. Brak całej serii zastępuje wykres notatką, a brak
  pojedynczej wartości (próbka bez danych, klasa bez udziału) jest luką z napisem „brak”;
* wykres nie ukrywa niepewności: przewyższenie skali pionowej profilu jest podane w opisie, a płaski teren nie jest
  przedstawiany jako róża ekspozycji;
* bajty SVG zależą wyłącznie od wejścia (stały format liczb, stała kolejność elementów, brak znaczników czasu).

Wynik jest osadzany w HTML jako ``Markup`` (wszystkie napisy to stałe polskie etykiety i liczby sformatowane tutaj,
żadna wartość tekstowa z wejścia nie trafia do SVG bez escapowania).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
from typing import Final

from markupsafe import Markup

CHART_FONT: Final[str] = "DejaVu Sans, Liberation Sans, sans-serif"
INK: Final[str] = "#1a2027"
MUTED: Final[str] = "#475467"
GRID: Final[str] = "#d0d5dd"
PANEL: Final[str] = "#f9fafb"
LINE: Final[str] = "#155eef"
LINE_INSIDE: Final[str] = "#0d5137"
BAR: Final[str] = "#2e7d5b"
MISSING_FILL: Final[str] = "#fff7ef"
MISSING_STROKE: Final[str] = "#c96a1f"

ASPECT_SECTORS: Final[tuple[str, ...]] = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

PROFILE_MISSING_NOTE: Final[str] = (
    "Profil wysokościowy: brak danych — nie wyznaczono profilu terenu (brak wysokości NMT wzdłuż linii profilu). "
    "Brak profilu nie oznacza terenu płaskiego."
)
SLOPE_MISSING_NOTE: Final[str] = (
    "Histogram nachyleń: brak danych — nie obliczono klas nachylenia z rastra NMT. Brak wyniku nie oznacza terenu "
    "płaskiego."
)
ASPECT_MISSING_NOTE: Final[str] = (
    "Róża ekspozycji: brak danych — nie wyznaczono udziałów kierunków spadku. Brak wyniku nie oznacza terenu płaskiego."
)
ASPECT_FLAT_NOTE: Final[str] = (
    "Róża ekspozycji: nie wyznaczono — nachylona część terenu jest zbyt mała, by kierunek spadku miał sens (teren "
    "praktycznie płaski w rozdzielczości danych)."
)


@dataclass(frozen=True)
class ChartResult:
    """Wykres albo jawna notatka o jego braku (zawsze dokładnie jedno z dwóch)."""

    svg: Markup | None
    note: str | None
    caption: str | None = None

    @property
    def available(self) -> bool:
        return self.svg is not None


@dataclass(frozen=True)
class ProfileSample:
    distance_m: float
    height_m: float | None
    inside_parcel: bool = True


@dataclass(frozen=True)
class SlopeClassBar:
    label: str
    range_text: str
    share_pct: float | None


# --- Formatowanie i osie --------------------------------------------------------------------------------------


def fmt_number(value: float, decimals: int = 1) -> str:
    """Liczba po polsku (przecinek), bez „-0”."""
    text = f"{value:.{decimals}f}"
    if float(text) == 0.0:
        text = f"{0.0:.{decimals}f}"
    return text.replace(".", ",")


def _coord(value: float) -> str:
    return f"{value:.1f}"


def nice_ticks(low: float, high: float, target: int = 5) -> list[float]:
    """Równe, „ładne” (1-2-5 × 10ⁿ) podziałki osi pokrywające ``[low, high]``."""
    span = high - low
    if span <= 0 or not math.isfinite(span):
        return [low]
    raw = span / max(1, target)
    exponent = math.floor(math.log10(raw))
    base = 10.0**exponent
    step = base
    for factor in (1.0, 2.0, 5.0, 10.0):
        step = factor * base
        if raw <= step:
            break
    start = math.floor(low / step) * step
    ticks: list[float] = []
    value = start
    while value <= high + step * 1e-9:
        ticks.append(round(value, 10))
        value += step
    return ticks


def _text(
    x: float,
    y: float,
    content: str,
    *,
    size: float = 9.0,
    anchor: str = "start",
    fill: str = MUTED,
    weight: str = "normal",
    rotate: float | None = None,
) -> str:
    transform = f' transform="rotate({_coord(rotate)} {_coord(x)} {_coord(y)})"' if rotate is not None else ""
    return (
        f'<text x="{_coord(x)}" y="{_coord(y)}" font-size="{_coord(size)}" text-anchor="{anchor}" '
        f'fill="{fill}" font-weight="{weight}"{transform}>{escape(content)}</text>'
    )


def _svg(width: float, height: float, body: Sequence[str], *, title: str) -> Markup:
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" class="chart" viewBox="0 0 {_coord(width)} {_coord(height)}" '
        f'width="{_coord(width)}" height="{_coord(height)}" font-family="{CHART_FONT}" role="img" '
        f'aria-label="{escape(title, quote=True)}">'
    )
    return Markup(head + f'<rect x="0" y="0" width="{_coord(width)}" height="{_coord(height)}" fill="{PANEL}"/>' + "".join(body) + "</svg>")


def _missing(note: str) -> ChartResult:
    return ChartResult(svg=None, note=note)


# --- Profil terenu ------------------------------------------------------------------------------------------------


def terrain_profile_chart(
    samples: Sequence[ProfileSample] | None,
    length_m: float | None,
) -> ChartResult:
    """Profil wysokościowy: linia z lukami w próbkach bez danych, odcinek w obrysie działki pogrubiony."""
    if not samples or length_m is None or length_m <= 0:
        return _missing(PROFILE_MISSING_NOTE)
    valid = [s for s in samples if s.height_m is not None and math.isfinite(s.height_m)]
    if len(valid) < 2:
        return _missing(PROFILE_MISSING_NOTE)
    heights = [float(s.height_m) for s in valid if s.height_m is not None]
    low, high = min(heights), max(heights)
    # Oś pionowa nie jest ściśnięta do zera: minimalny zakres 1 m, żeby szum interpolacji nie wyglądał jak urwisko.
    span = max(high - low, 1.0)
    pad = span * 0.12
    y_low, y_high = low - pad, low + span + pad
    width, height = 600.0, 230.0
    left, right, top, bottom = 52.0, 14.0, 14.0, 42.0
    plot_w, plot_h = width - left - right, height - top - bottom

    def sx(distance: float) -> float:
        return left + plot_w * distance / length_m

    def sy(value: float) -> float:
        return top + plot_h * (1.0 - (value - y_low) / (y_high - y_low))

    body: list[str] = []
    y_ticks = [t for t in nice_ticks(y_low, y_high, 4) if y_low <= t <= y_high]
    decimals = 0 if (y_ticks and all(float(t).is_integer() for t in y_ticks)) else 1
    for tick in y_ticks:
        body.append(f'<line x1="{_coord(left)}" y1="{_coord(sy(tick))}" x2="{_coord(left + plot_w)}" y2="{_coord(sy(tick))}" stroke="{GRID}" stroke-width="0.6"/>')
        body.append(_text(left - 5, sy(tick) + 3, fmt_number(tick, decimals), anchor="end"))
    x_ticks = [t for t in nice_ticks(0.0, length_m, 5) if 0 <= t <= length_m]
    for tick in x_ticks:
        body.append(f'<line x1="{_coord(sx(tick))}" y1="{_coord(top + plot_h)}" x2="{_coord(sx(tick))}" y2="{_coord(top + plot_h + 3)}" stroke="{MUTED}" stroke-width="0.8"/>')
        body.append(_text(sx(tick), top + plot_h + 13, fmt_number(tick, 0), anchor="middle"))
    body.append(f'<rect x="{_coord(left)}" y="{_coord(top)}" width="{_coord(plot_w)}" height="{_coord(plot_h)}" fill="none" stroke="{MUTED}" stroke-width="0.8"/>')

    # Odcinki ciągłe (luka = próbka bez danych); osobno kolor odcinków w obrysie i poza nim.
    segment: list[ProfileSample] = []
    segments: list[list[ProfileSample]] = []
    for sample in samples:
        if sample.height_m is None or not math.isfinite(sample.height_m):
            if len(segment) > 1:
                segments.append(segment)
            segment = []
            continue
        segment.append(sample)
    if len(segment) > 1:
        segments.append(segment)
    for part in segments:
        points = " ".join(f"{_coord(sx(s.distance_m))},{_coord(sy(float(s.height_m or 0.0)))}" for s in part)
        body.append(f'<polyline points="{points}" fill="none" stroke="{LINE}" stroke-width="1.4" stroke-linejoin="round"/>')
        inside: list[str] = []
        for s in part:
            if s.inside_parcel:
                inside.append(f"{_coord(sx(s.distance_m))},{_coord(sy(float(s.height_m or 0.0)))}")
            else:
                if len(inside) > 1:
                    body.append(f'<polyline points="{" ".join(inside)}" fill="none" stroke="{LINE_INSIDE}" stroke-width="3" stroke-linejoin="round"/>')
                inside = []
        if len(inside) > 1:
            body.append(f'<polyline points="{" ".join(inside)}" fill="none" stroke="{LINE_INSIDE}" stroke-width="3" stroke-linejoin="round"/>')
    body.append(_text(left + plot_w / 2, height - 6, "Odległość wzdłuż linii profilu [m]", anchor="middle"))
    body.append(_text(12, top + plot_h / 2, "Wysokość [m n.p.m.]", anchor="middle", rotate=-90.0))

    missing = len(samples) - len(valid)
    exaggeration = (plot_h / (y_high - y_low)) / (plot_w / length_m)
    caption_parts = [
        f"Profil terenu z NMT: {len(samples)} próbek, zakres wysokości {fmt_number(low, 1)}–{fmt_number(high, 1)} m n.p.m.",
        f"Skala pionowa jest przewyższona ok. {fmt_number(exaggeration, 1)}× względem poziomej.",
        "Pogrubiony odcinek leży w obrysie działki.",
    ]
    if missing:
        caption_parts.append(f"{missing} próbek bez danych (luki w linii — to nie jest wysokość 0 m).")
    return ChartResult(svg=_svg(width, height, body, title="Profil wysokościowy terenu"), note=None, caption=" ".join(caption_parts))


# --- Histogram nachyleń -------------------------------------------------------------------------------------------


def slope_histogram_chart(bars: Sequence[SlopeClassBar] | None) -> ChartResult:
    """Udział powierzchni w klasach nachylenia; klasa bez udziału (``None``) jest luką „brak”, nie słupkiem 0."""
    if not bars or all(bar.share_pct is None for bar in bars):
        return _missing(SLOPE_MISSING_NOTE)
    width, height = 600.0, 230.0
    left, right, top, bottom = 52.0, 14.0, 22.0, 52.0
    plot_w, plot_h = width - left - right, height - top - bottom
    peak = max((bar.share_pct for bar in bars if bar.share_pct is not None), default=0.0)
    if peak > 50.0:
        axis_max = 100.0
    elif peak > 20.0:
        axis_max = math.ceil(peak / 10.0) * 10.0
    else:
        axis_max = max(5.0, math.ceil(peak / 5.0) * 5.0)
    body: list[str] = []
    for tick in nice_ticks(0.0, axis_max, 4):
        if tick > axis_max:
            continue
        y = top + plot_h * (1.0 - tick / axis_max)
        body.append(f'<line x1="{_coord(left)}" y1="{_coord(y)}" x2="{_coord(left + plot_w)}" y2="{_coord(y)}" stroke="{GRID}" stroke-width="0.6"/>')
        body.append(_text(left - 5, y + 3, f"{fmt_number(tick, 0)}%", anchor="end"))
    slot = plot_w / len(bars)
    bar_w = min(slot * 0.62, 70.0)
    for index, bar in enumerate(bars):
        cx = left + slot * (index + 0.5)
        if bar.share_pct is None:
            body.append(f'<rect x="{_coord(cx - bar_w / 2)}" y="{_coord(top + plot_h - 14)}" width="{_coord(bar_w)}" height="14" fill="{MISSING_FILL}" stroke="{MISSING_STROKE}" stroke-width="0.8" stroke-dasharray="3 2"/>')
            body.append(_text(cx, top + plot_h - 4, "brak", size=8.0, anchor="middle", fill=MISSING_STROKE))
        else:
            h = plot_h * min(bar.share_pct, axis_max) / axis_max
            body.append(f'<rect x="{_coord(cx - bar_w / 2)}" y="{_coord(top + plot_h - h)}" width="{_coord(bar_w)}" height="{_coord(h)}" fill="{BAR}"/>')
            body.append(_text(cx, top + plot_h - h - 4, f"{fmt_number(bar.share_pct, 1)}%", size=8.5, anchor="middle", fill=INK, weight="bold"))
        body.append(_text(cx, top + plot_h + 13, bar.label, size=8.5, anchor="middle", fill=INK))
        body.append(_text(cx, top + plot_h + 24, bar.range_text, size=7.5, anchor="middle"))
    body.append(f'<line x1="{_coord(left)}" y1="{_coord(top + plot_h)}" x2="{_coord(left + plot_w)}" y2="{_coord(top + plot_h)}" stroke="{MUTED}" stroke-width="0.8"/>')
    body.append(_text(left + plot_w / 2, height - 6, "Klasa nachylenia terenu (spadek w procentach)", anchor="middle"))
    caption = "Udział zmierzonej powierzchni działki w klasach nachylenia (raster NMT); suma słupków obejmuje wyłącznie piksele z danymi."
    return ChartResult(svg=_svg(width, height, body, title="Histogram klas nachylenia"), note=None, caption=caption)


# --- Róża ekspozycji ----------------------------------------------------------------------------------------------


def _polar(cx: float, cy: float, radius: float, azimuth_deg: float) -> tuple[float, float]:
    """Punkt dla azymutu geograficznego (0° = północ, zgodnie z zegarem)."""
    angle = math.radians(azimuth_deg)
    return cx + radius * math.sin(angle), cy - radius * math.cos(angle)


def aspect_rose_chart(
    sector_shares_pct: Mapping[str, float] | None,
    *,
    status: str | None,
    mean_azimuth_deg: float | None = None,
) -> ChartResult:
    """Róża ekspozycji: udziały 8 sektorów; płaski teren i brak danych mają osobne, jawne notatki."""
    if status == "flat":
        return _missing(ASPECT_FLAT_NOTE)
    if not sector_shares_pct:
        return _missing(ASPECT_MISSING_NOTE)
    shares = {key: sector_shares_pct.get(key) for key in ASPECT_SECTORS}
    known = [value for value in shares.values() if value is not None and math.isfinite(value)]
    if not known:
        return _missing(ASPECT_MISSING_NOTE)
    peak = max(known)
    axis_max = max(5.0, math.ceil(peak / 5.0) * 5.0)
    size = 250.0
    cx = cy = size / 2
    radius = size / 2 - 34.0
    body: list[str] = []
    for fraction in (0.5, 1.0):
        r = radius * fraction
        body.append(f'<circle cx="{_coord(cx)}" cy="{_coord(cy)}" r="{_coord(r)}" fill="none" stroke="{GRID}" stroke-width="0.7"/>')
        body.append(_text(cx + 3, cy - r + 9, f"{fmt_number(axis_max * fraction, 1 if axis_max * fraction % 1 else 0)}%", size=7.5))
    for index, key in enumerate(ASPECT_SECTORS):
        center = index * 45.0
        x2, y2 = _polar(cx, cy, radius, center)
        body.append(f'<line x1="{_coord(cx)}" y1="{_coord(cy)}" x2="{_coord(x2)}" y2="{_coord(y2)}" stroke="{GRID}" stroke-width="0.5"/>')
        lx, ly = _polar(cx, cy, radius + 13.0, center)
        body.append(_text(lx, ly + 3, key, size=9.5, anchor="middle", fill=INK, weight="bold"))
        value = shares[key]
        if value is None or not math.isfinite(value):
            tx, ty = _polar(cx, cy, radius * 0.45, center)
            body.append(_text(tx, ty + 3, "brak", size=7.5, anchor="middle", fill=MISSING_STROKE))
            continue
        if value <= 0:
            continue  # udział 0% jest realnym zerem — brak klina, bez zmyślonej szerokości
        r = radius * min(value, axis_max) / axis_max
        x_a, y_a = _polar(cx, cy, r, center - 22.5)
        x_b, y_b = _polar(cx, cy, r, center + 22.5)
        body.append(
            f'<path d="M {_coord(cx)} {_coord(cy)} L {_coord(x_a)} {_coord(y_a)} A {_coord(r)} {_coord(r)} 0 0 1 {_coord(x_b)} {_coord(y_b)} Z" '
            f'fill="{BAR}" fill-opacity="0.78" stroke="#ffffff" stroke-width="0.8"/>'
        )
        tx, ty = _polar(cx, cy, max(r - 11.0, r * 0.55), center)
        if r >= 22.0:
            body.append(_text(tx, ty + 3, f"{fmt_number(value, 1)}%", size=7.5, anchor="middle", fill="#ffffff", weight="bold"))
    if status == "defined" and mean_azimuth_deg is not None and math.isfinite(mean_azimuth_deg):
        x2, y2 = _polar(cx, cy, radius * 0.92, mean_azimuth_deg)
        body.append(f'<line x1="{_coord(cx)}" y1="{_coord(cy)}" x2="{_coord(x2)}" y2="{_coord(y2)}" stroke="{INK}" stroke-width="1.6" stroke-dasharray="4 2"/>')
        body.append(f'<circle cx="{_coord(x2)}" cy="{_coord(y2)}" r="2.6" fill="{INK}"/>')
    body.append(f'<circle cx="{_coord(cx)}" cy="{_coord(cy)}" r="2" fill="{INK}"/>')
    caption = (
        "Róża ekspozycji: udział pikseli nachylonych w ośmiu sektorach kierunku spadku (0° = północ). "
        "Długość klina jest proporcjonalna do udziału"
        + (f"; linia przerywana — średni azymut {fmt_number(mean_azimuth_deg, 0)}°." if status == "defined" and mean_azimuth_deg is not None else ".")
        + (" Teren nachylony, ale bez dominującego kierunku." if status == "dispersed" else "")
    )
    return ChartResult(svg=_svg(size, size, body, title="Róża ekspozycji stoków"), note=None, caption=caption)
