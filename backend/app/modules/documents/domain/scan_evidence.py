"""Skany: miara jakości strony i miejsce wartości na obrazie strony (MP-08 w zakresie z decyzji właściciela pkt 28).

Decyzja 2026-12-04: bez drugiego odczytu OCR — każda wartość ze skanu idzie do przeglądu człowieka. Ten moduł daje
recenzentowi dwie rzeczy:

* **jakość strony** (``assess_page``) — średnia pewność słów z Tesseracta, udział tokenów „nieczytelnych” (bez
  samogłoski, z mieszaniną liter i cyfr typową dla pomyłek OCR, z przewagą znaków specjalnych) i gęstość cyfr;
  etykieta ``good`` / ``weak`` / ``unreadable`` służy do kolejności w kolejce przeglądu i do ostrzeżenia
  ``OCR_PAGE_WEAK``; progi są **wstępne** (do ustalenia na skanach zbioru ślepego — kryterium MP-08 po zmianie);
* **obszar dowodu** (``region_for``) — prostokąt na stronie (w punktach PDF, 1/72 cala) obejmujący słowa wartości,
  z którego API przeglądu wycina obraz strony. Tekst strony OCR to słowa Tesseracta złączone spacją, więc zakres
  znaków wartości przekłada się dokładnie na słowa; bez zakresu znaków obszar jest szukany po tokenach wartości i
  zwracany tylko wtedy, gdy dopasowanie jest jednoznaczne.

Czysta logika: bez obrazu, bez OCR, bez I/O.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

SCAN_EVIDENCE_VERSION: Final[str] = "scan-evidence/1"
QualityLabel = Literal["good", "weak", "unreadable"]

# Progi wstępne (nie skalibrowane): strona „słaba” poniżej 0,70, „nieczytelna” poniżej 0,45 albo z < 20 tokenami.
WEAK_BELOW: Final[float] = 0.70
UNREADABLE_BELOW: Final[float] = 0.45
MIN_TOKENS: Final[int] = 20
REGION_PADDING_PT: Final[float] = 4.0

_VOWELS = set("aeiouyąęóAEIOUYĄĘÓ")
_LETTER = re.compile(r"[A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]")
_DIGIT = re.compile(r"\d")
_NORMALIZE = re.compile(r"[^0-9a-ząćęłńóśźż%]+")


@dataclass(frozen=True)
class PageQuality:
    score: float
    label: QualityLabel
    mean_confidence: float | None
    garbage_token_share: float
    digit_share: float
    tokens: int


@dataclass(frozen=True)
class EvidenceRegion:
    page_number: int
    left: float
    top: float
    width: float
    height: float
    method: Literal["char_span", "token_match"]

    def as_dict(self) -> dict[str, Any]:
        return {
            "page_number": self.page_number,
            "left": round(self.left, 2),
            "top": round(self.top, 2),
            "width": round(self.width, 2),
            "height": round(self.height, 2),
            "unit": "pt",
            "method": self.method,
        }


def _is_garbage(token: str) -> bool:
    letters = len(_LETTER.findall(token))
    digits = len(_DIGIT.findall(token))
    other = len(token) - letters - digits
    if len(token) >= 2 and other > (letters + digits):
        return True
    if letters >= 3 and not any(char in _VOWELS for char in token):
        return True
    # „l0O”, „1Il5”: litery i cyfry przemieszane w jednym krótkim tokenie (nie „1MN”, „12KDD” — tam cyfry na początku)
    core = token.strip(".,;:()")
    return bool(re.search(r"[A-Za-z]\d[A-Za-z]", core)) and len(core) <= 6


def assess_page(text: str, mean_confidence: float | None) -> PageQuality:
    tokens = [token for token in text.split() if token.strip()]
    if not tokens:
        return PageQuality(0.0, "unreadable", mean_confidence, 1.0, 0.0, 0)
    garbage = sum(1 for token in tokens if _is_garbage(token)) / len(tokens)
    characters = sum(len(token) for token in tokens)
    digits = sum(len(_DIGIT.findall(token)) for token in tokens) / characters if characters else 0.0
    confidence = mean_confidence if mean_confidence is not None else 1.0
    score = max(0.0, min(1.0, confidence * (1.0 - garbage)))
    if len(tokens) < MIN_TOKENS or score < UNREADABLE_BELOW:
        label: QualityLabel = "unreadable"
    elif score < WEAK_BELOW:
        label = "weak"
    else:
        label = "good"
    return PageQuality(round(score, 4), label, mean_confidence, round(garbage, 4), round(digits, 4), len(tokens))


def _word_boxes(blocks: Sequence[Mapping[str, Any]]) -> list[tuple[str, float, float, float, float]]:
    boxes: list[tuple[str, float, float, float, float]] = []
    for block in blocks:
        try:
            boxes.append((str(block["text"]), float(block["left"]), float(block["top"]),
                          float(block["width"]), float(block["height"])))
        except (KeyError, TypeError, ValueError):
            return []
    return boxes


def _union(page: int, boxes: Sequence[tuple[str, float, float, float, float]], scale: float,
           method: Literal["char_span", "token_match"]) -> EvidenceRegion:
    left = min(box[1] for box in boxes) / scale
    top = min(box[2] for box in boxes) / scale
    right = max(box[1] + box[3] for box in boxes) / scale
    bottom = max(box[2] + box[4] for box in boxes) / scale
    pad = REGION_PADDING_PT
    return EvidenceRegion(page, max(0.0, left - pad), max(0.0, top - pad), right - left + 2 * pad, bottom - top + 2 * pad, method)


def _norm(token: str) -> str:
    return _NORMALIZE.sub("", token.lower().replace(",", "."))


def region_for(
    page_number: int,
    page_text: str,
    blocks: Sequence[Mapping[str, Any]],
    *,
    dpi: int,
    char_start: int | None,
    char_end: int | None,
    raw_value: str | None,
) -> EvidenceRegion | None:
    """Prostokąt słów wartości na stronie (punkty PDF) albo ``None``, gdy nie da się go wskazać jednoznacznie."""
    boxes = _word_boxes(blocks)
    if not boxes or dpi <= 0:
        return None
    scale = dpi / 72.0
    words = [box[0] for box in boxes]
    if char_start is not None and char_end is not None and " ".join(words) == page_text and char_end > char_start:
        selected = []
        offset = 0
        for box in boxes:
            start, end = offset, offset + len(box[0])
            if start < char_end and end > char_start:
                selected.append(box)
            offset = end + 1
        if selected:
            return _union(page_number, selected, scale, "char_span")
    tokens = [_norm(token) for token in (raw_value or "").split() if _norm(token)]
    if not tokens:
        return None
    normalized = [_norm(word) for word in words]
    hits = [index for index in range(len(normalized) - len(tokens) + 1) if normalized[index:index + len(tokens)] == tokens]
    if len(hits) != 1:
        return None
    return _union(page_number, boxes[hits[0]:hits[0] + len(tokens)], scale, "token_match")
