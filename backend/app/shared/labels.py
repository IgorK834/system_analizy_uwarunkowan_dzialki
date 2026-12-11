"""Backendowy adapter wspólnego słownika etykiet (AU-302).

``shared/labels.pl.json`` jest jedynym źródłem etykiet prezentacyjnych kodów
(typ ryzyka, forma ochrony, klasa nachylenia, profil ``KPT-MPZP-*``, źródło,
kod przyczyny itd.) oraz stałych terminów interfejsu („GDOŚ”, „Wydanie”,
„Stan na”). Frontend czyta ten sam plik (``lib/labels.ts``), a obraz Docker
backendu kopiuje go z kontekstu ``shared`` — tak samo jak
``pog-presentation.json``. Raport PDF, eksporty ZIP i interfejs korzystają więc
z jednej wersji słownika.

Implementacja leży w ``app.shared`` (tylko biblioteka standardowa), aby mogły z
niej korzystać warstwy ``domain`` (ADR-001); ``app.core.labels`` jest fasadą
dla warstwy aplikacji.

Wartości kontraktu API pozostają kodami; etykiety służą wyłącznie prezentacji.
Nieznany kod nigdy nie jest pokazywany dosłownie: ``label`` zwraca czytelną
etykietę zastępczą kategorii („przyczyna bez opisu w słowniku…”). Tekst już
czytelny (zawiera spację albo znaki spoza ASCII) przechodzi bez zmian.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

LABELS_FILENAME = "labels.pl.json"
LABELS_SCHEMA = "labels/1"
_CODE_LIKE = re.compile(r"^[A-Za-z0-9_.:/=+\-]+$")
_MACHINE_PREFIX = re.compile(r"^[a-z]+(?:_[a-z]+)+:\s*")


class LabelsError(RuntimeError):
    """Słownik etykiet nie istnieje albo narusza kontrakt."""


class Labels:
    """Niemutowalny widok słownika: kategorie, terminy i etykiety zastępcze."""

    def __init__(self, data: Mapping[str, Any], *, sha256: str, path: str) -> None:
        if data.get("schema") != LABELS_SCHEMA:
            raise LabelsError(f"Nieobsługiwany schemat słownika etykiet: {data.get('schema')!r}.")
        categories = data.get("categories")
        fallbacks = data.get("fallbacks")
        terms = data.get("terms")
        if not isinstance(categories, dict) or not isinstance(fallbacks, dict) or not isinstance(terms, dict):
            raise LabelsError("Słownik etykiet wymaga sekcji categories, fallbacks i terms.")
        if "default" not in fallbacks:
            raise LabelsError("Słownik etykiet wymaga fallbacks.default.")
        for name, mapping in categories.items():
            if not isinstance(mapping, dict) or not all(
                isinstance(key, str) and isinstance(value, str) and value.strip() for key, value in mapping.items()
            ):
                raise LabelsError(f"Kategoria {name!r} musi mapować kody na niepuste teksty.")
        self.version: str = str(data.get("version", ""))
        self.sha256 = sha256
        self.path = path
        self._categories: dict[str, dict[str, str]] = {name: dict(value) for name, value in categories.items()}
        self._fallbacks: dict[str, str] = {str(k): str(v) for k, v in fallbacks.items()}
        self._terms: dict[str, str] = {str(k): str(v) for k, v in terms.items()}

    @property
    def category_names(self) -> tuple[str, ...]:
        return tuple(self._categories)

    def category(self, name: str) -> Mapping[str, str]:
        """Pełna mapa kategorii (kopia) — do testów pokrycia i eksportów."""
        return dict(self._categories[name])

    def has(self, category: str, code: str | None) -> bool:
        return code is not None and code in self._categories.get(category, {})

    def term(self, key: str) -> str:
        return self._terms[key]

    def fallback(self, category: str) -> str:
        return self._fallbacks.get(category, self._fallbacks["default"])

    def label(self, category: str, code: str | None) -> str:
        """Etykieta kodu; nieznany kod daje etykietę zastępczą, nigdy surowy kod."""
        if code is None or not str(code).strip():
            return self.fallback(category)
        value = str(code)
        known = self._categories.get(category, {})
        if value in known:
            return known[value]
        if not _CODE_LIKE.match(value):
            # Czytelny tekst (np. nazwa źródła ze spacjami) — to nie jest kod.
            return value
        return self.fallback(category)


def labels_path_candidates() -> list[Path]:
    configured = os.environ.get("LABELS_PATH")
    if configured:
        return [Path(configured)]
    here = Path(__file__).resolve()
    # Obraz Docker: /app/app/core → /app/shared; repozytorium: backend/app/core → shared.
    return [here.parents[2] / "shared" / LABELS_FILENAME, here.parents[3] / "shared" / LABELS_FILENAME]


def parse_labels(content: bytes, *, path: str = "<memory>") -> Labels:
    try:
        data = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LabelsError(f"Niepoprawny słownik etykiet: {exc}") from exc
    if not isinstance(data, dict):
        raise LabelsError("Słownik etykiet musi być obiektem JSON.")
    return Labels(data, sha256=hashlib.sha256(content).hexdigest(), path=path)


@lru_cache(maxsize=1)
def load_labels() -> Labels:
    for candidate in labels_path_candidates():
        if candidate.is_file():
            return parse_labels(candidate.read_bytes(), path=str(candidate))
    searched = ", ".join(str(path) for path in labels_path_candidates())
    raise LabelsError(f"Nie znaleziono {LABELS_FILENAME} (sprawdzono: {searched}).")


def label(category: str, code: str | None) -> str:
    """Etykieta ``code`` w ``category`` ze wspólnego słownika."""
    return load_labels().label(category, code)


def category(name: str) -> Mapping[str, str]:
    return load_labels().category(name)


def term(key: str) -> str:
    return load_labels().term(key)


def capitalize_first(text: str) -> str:
    """Wielka litera na początku (tytuł pozycji listy); reszta bez zmian."""
    return text[:1].upper() + text[1:] if text else text


def plain_warning(text: str) -> str:
    """Ostrzeżenie bez maszynowego prefiksu (``boundary_touch: …``) — treść zostaje, nazwa reguły znika z widoku."""
    stripped = _MACHINE_PREFIX.sub("", text, count=1)
    return capitalize_first(stripped) if stripped != text else text
