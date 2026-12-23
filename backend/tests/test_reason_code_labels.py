"""Każdy kod przyczyny MPZP/KIMPZP ma polską etykietę: bez niej użytkownik widzi „przyczyna bez opisu w słowniku”."""

from __future__ import annotations

import re
from pathlib import Path

from app.shared.data_quality import reason_label_pl
from app.shared.labels import load_labels

APP = Path(__file__).resolve().parents[1] / "app"
# Stała ``…: Final[str] = "KOD"`` w kodzie aplikacji, czyli kod przyczyny albo ostrzeżenia z kanałów MPZP.
_CONSTANT = re.compile(r'^[A-Z][A-Z0-9_]*:\s*Final\[str\]\s*=\s*"((?:KIMPZP|MPZP)_[A-Z0-9_]+)"', re.MULTILINE)


def _codes() -> set[str]:
    return {code for path in APP.rglob("*.py") for code in _CONSTANT.findall(path.read_text(encoding="utf-8"))}


def test_every_mpzp_reason_code_constant_has_a_label() -> None:
    codes = _codes()
    assert "KIMPZP_SERVICE_ERROR" in codes  # korpus: 246101_1.0055.68/13, podsumowanie pokazywało tekst zastępczy
    fallback = load_labels().fallback("reason")

    assert sorted(code for code in codes if reason_label_pl(code) == fallback) == []
