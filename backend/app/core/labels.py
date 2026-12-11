"""Fasada wspólnego słownika etykiet (AU-302) dla warstwy aplikacji.

Implementacja i opis kontraktu: ``app.shared.labels``; dane: ``shared/labels.pl.json``.
"""

from __future__ import annotations

from app.shared.labels import (
    LABELS_FILENAME,
    LABELS_SCHEMA,
    Labels,
    LabelsError,
    capitalize_first,
    category,
    label,
    labels_path_candidates,
    load_labels,
    parse_labels,
    plain_warning,
    term,
)

__all__ = [
    "LABELS_FILENAME",
    "LABELS_SCHEMA",
    "Labels",
    "LabelsError",
    "capitalize_first",
    "category",
    "label",
    "labels_path_candidates",
    "load_labels",
    "parse_labels",
    "plain_warning",
    "term",
]
