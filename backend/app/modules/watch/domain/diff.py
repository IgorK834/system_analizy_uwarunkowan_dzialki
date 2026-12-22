"""Diff dwóch rzutów analizy sekcja po sekcji (#347, ADR-068).

Zasady (wspólne reguły produktu, tu egzekwowane w jednym miejscu):

* **Niedostępne ≠ zmienione.** Węzeł ze ``status`` ``unavailable|unknown|error`` po którejkolwiek stronie jest *pomijany*
  (``Skipped``), a do nowego baseline'u trafia poprzednia, rozstrzygalna wartość — dzięki temu awaria źródła ani jej
  ustąpienie nie wyglądają jak zmiana planistyczna. Dotyczy całej sekcji (status sekcji) i zagnieżdżonych podsekcji.
* **Brak danych ≠ 0.** ``None`` i liczba to różne wartości (``None → 0`` jest zmianą); ``bool`` nie jest liczbą.
* **Nowa sekcja ≠ zmiana.** Sekcja, której baseline nie miał (albo miał nierozstrzygalną), jest tylko *ustalona*
  (``established``) — nie wiemy, czy jej wartość jest nowa, czy po prostu pierwszy raz sprawdzona.
* Liczby porównywane z tolerancją (szum zaokrągleń źródeł), listy obiektów — po tożsamości elementu (strefa, akt, obiekt),
  więc zmiana kolejności nie jest zmianą.

Moduł jest czysty: bez bazy, bez HTTP.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Literal

from app.modules.watch.domain.projection import SECTION_LABELS, UNDECIDABLE_STATUSES, topic_of

ChangeKind = Literal["added", "removed", "changed"]
SectionState = Literal["unchanged", "changed", "unverifiable", "established"]

REL_TOLERANCE: Final[float] = 1e-3
ABS_TOLERANCE: Final[float] = 0.01
"""Tolerancja liczb: różnica poniżej 0,01 albo 0,1% wartości to ta sama wartość (szum zaokrągleń źródeł)."""

_MISSING: Final = object()

# Klucze tożsamości elementów list obiektów: pierwsza para, której wartości są obecne we wszystkich elementach obu list.
_IDENTITY_KEYS: Final[tuple[tuple[str, ...], ...]] = (
    ("zone_symbol", "act_identifier"),
    ("zone_symbol",),
    ("act_identifier", "act_version"),
    ("act_identifier",),
    ("act_version_id",),
    ("feature_id", "risk_type"),
    ("feature_id",),
    ("risk_type",),
    ("section", "relation"),
    ("object_id",),
    ("id",),
    ("code",),
    ("name", "kind"),
    ("name",),
    ("network_type",),
    ("layer",),
)

FIELD_LABELS: Final[Mapping[str, str]] = {
    "zones": "strefy",
    "acts": "akty planistyczne",
    "status": "status",
    "reason_code": "przyczyna",
    "channel_agreement": "zgodność kanałów",
    "selected_act": "wybrany akt",
    "zone_symbol": "symbol strefy",
    "primary_use": "przeznaczenie podstawowe",
    "supplementary_use": "przeznaczenie uzupełniające",
    "max_building_height_m": "maks. wysokość zabudowy [m]",
    "max_floors": "maks. liczba kondygnacji",
    "min_biologically_active_pct": "min. powierzchnia biologicznie czynna [%]",
    "max_floor_area_ratio": "maks. intensywność zabudowy",
    "min_floor_area_ratio": "min. intensywność zabudowy",
    "max_building_coverage_pct": "maks. powierzchnia zabudowy [%]",
    "intersection_area_sqm": "pole przecięcia [m²]",
    "intersection_pct": "udział przecięcia [%]",
    "is_dominant": "strefa dominująca",
    "act_identifier": "identyfikator aktu",
    "act_version": "wersja aktu",
    "act_version_id": "wersja aktu (numer)",
    "document_url": "dokument",
    "touches_boundary": "styka się z granicą",
    "assignment_method": "sposób przypisania",
    "manual_review_required": "wymaga przeglądu ręcznego",
    "title": "tytuł",
    "resolution_number": "numer uchwały",
    "resolution_date": "data uchwały",
    "effective_from": "obowiązuje od",
    "effective_to": "obowiązuje do",
    "legal_status": "status prawny",
    "raw_status": "status ze źródła",
    "precedence": "pierwszeństwo",
    "amendments": "zmiany planu",
    "coverage_status": "pokrycie danymi",
    "act": "akt",
    "pinned_act_versions": "wersje aktów POG",
    "object_version_id": "wersja obiektu",
    "content_hash": "skrót treści wersji",
    "version": "wersja",
    "publication_id": "publikacja",
    "valid_from": "obowiązuje od",
    "valid_to": "obowiązuje do",
    "gml_url": "adres GML",
    "card_url": "karta metadanych",
    "dominant_zone_id": "strefa dominująca",
    "planning_zone": "strefa planistyczna",
    "zone_type": "typ strefy",
    "in_ouz": "w obszarze uzupełnienia zabudowy",
    "in_downtown_area": "w obszarze śródmiejskim",
    "area_ratio": "udział powierzchni",
    "ouz": "obszary uzupełnienia zabudowy",
    "uchwala_nr": "numer uchwały",
    "uchwala_date": "data uchwały",
    "parcel_identifier": "identyfikator działki",
    "metrics": "wymiary",
    "area_sqm": "pole [m²]",
    "perimeter_m": "obwód [m]",
    "features": "obiekty",
    "section": "sekcja",
    "relation": "relacja do działki",
    "feature_count": "liczba obiektów",
    "intersecting_feature_count": "liczba obiektów przecinających działkę",
    "near_feature_count": "liczba obiektów w pobliżu",
    "union_intersection_area_sqm": "pole przecięcia (suma) [m²]",
    "union_intersection_pct": "udział przecięcia (suma) [%]",
    "nearest_distance_m": "najbliższy obiekt [m]",
    "distance_m": "odległość [m]",
    "severity": "stopień",
    "probability_class": "klasa prawdopodobieństwa",
    "protection_type": "forma ochrony",
    "name": "nazwa",
    "risk_type": "rodzaj",
    "summary": "podsumowanie",
    "items": "obiekty",
    "count": "liczba",
    "relation_to_parcel": "relacja do działki",
    "reason": "powód",
    "min_height_m": "wysokość minimalna [m]",
    "max_height_m": "wysokość maksymalna [m]",
    "height_difference_m": "różnica wysokości [m]",
}

_VALUE_MAX_CHARS: Final[int] = 160


@dataclass(frozen=True)
class Change:
    """Jedna zmiana: ścieżka (czytelna), rodzaj, wartości przed/po i opis dla człowieka."""

    section: str
    path: tuple[str, ...]
    kind: ChangeKind
    before: Any
    after: Any
    description: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "section": self.section,
            "section_label": SECTION_LABELS.get(self.section, self.section),
            "topic": topic_of(self.section),
            "path": " › ".join(self.path),
            "kind": self.kind,
            "before": self.before,
            "after": self.after,
            "description": self.description,
        }


@dataclass(frozen=True)
class Skipped:
    """Węzeł pominięty, bo źródło nie odpowiedziało (``reason`` to status: unavailable|unknown|error) — nie zmiana."""

    section: str
    path: tuple[str, ...]
    reason: str
    side: Literal["current", "baseline"]

    def as_dict(self) -> dict[str, Any]:
        return {
            "section": self.section,
            "section_label": SECTION_LABELS.get(self.section, self.section),
            "path": " › ".join(self.path),
            "reason": self.reason,
            "side": self.side,
        }


@dataclass
class SectionOutcome:
    key: str
    state: SectionState
    changes: list[Change] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)


@dataclass
class DiffResult:
    sections: list[SectionOutcome]
    baseline: dict[str, dict[str, Any]]
    """Nowy baseline: rozstrzygalne wartości z bieżącego wyniku, a w miejscach pominiętych — poprzednie."""

    @property
    def changes(self) -> list[Change]:
        return [change for section in self.sections for change in section.changes]

    @property
    def skipped(self) -> list[Skipped]:
        return [item for section in self.sections for item in section.skipped]

    @property
    def established(self) -> list[str]:
        return [section.key for section in self.sections if section.state == "established"]


# --- wartości i opisy ---------------------------------------------------------------------------------------------


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def values_equal(old: Any, new: Any) -> bool:
    """Równość skalarów: ``None`` ≠ 0, ``bool`` ≠ liczba, liczby z tolerancją."""
    if _is_number(old) and _is_number(new):
        return math.isclose(float(old), float(new), rel_tol=REL_TOLERANCE, abs_tol=ABS_TOLERANCE)
    if isinstance(old, bool) or isinstance(new, bool):
        return old is new
    return old == new


def _undecidable(node: Any) -> str | None:
    if isinstance(node, dict):
        status = node.get("status")
        if isinstance(status, str) and status in UNDECIDABLE_STATUSES:
            return status
    return None


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))


def _format_value(value: Any) -> str:
    if value is None:
        return "brak wartości"
    if isinstance(value, bool):
        return "tak" if value else "nie"
    if _is_number(value):
        text = f"{value:.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)
        return text.replace(".", ",")
    if isinstance(value, (dict, list)):
        text = _canonical(value)
    else:
        text = str(value)
    return text if len(text) <= _VALUE_MAX_CHARS else text[: _VALUE_MAX_CHARS - 1] + "…"


def _label(key: str) -> str:
    return FIELD_LABELS.get(key, key.replace("_", " "))


def _describe(section: str, path: tuple[str, ...], kind: ChangeKind, before: Any, after: Any) -> str:
    where = " › ".join(path) if path else ""
    prefix = f"{SECTION_LABELS.get(section, section)}: "
    if kind == "added":
        return f"{prefix}{where + ': ' if where else ''}dodano {_format_value(after)}"
    if kind == "removed":
        return f"{prefix}{where + ': ' if where else ''}usunięto {_format_value(before)}"
    return f"{prefix}{where + ': ' if where else ''}{_format_value(before)} → {_format_value(after)}"


@dataclass
class _Walk:
    section: str
    changes: list[Change] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    established: bool = False

    def change(
        self, path: tuple[str, ...], kind: ChangeKind, before: Any, after: Any, description: str | None = None
    ) -> None:
        text = description or _describe(self.section, path, kind, before, after)
        self.changes.append(Change(self.section, path, kind, before, after, text))


# --- rekurencja ---------------------------------------------------------------------------------------------------


def _identity_function(old: list[Any], new: list[Any]) -> tuple[str, ...] | None:
    items = [*old, *new]
    if not items or not all(isinstance(item, dict) for item in items):
        return None
    for keys in _IDENTITY_KEYS:
        if all(all(item.get(key) is not None for key in keys) for item in items):
            return keys
    return None


def _keyed(items: list[Any], keys: tuple[str, ...]) -> dict[tuple[Any, ...], Any]:
    """Elementy pod kluczem tożsamości; powtórzone klucze dostają kolejny numer (kolejność po treści, nie po pozycji)."""
    seen: dict[tuple[Any, ...], int] = {}
    keyed: dict[tuple[Any, ...], Any] = {}
    for item in sorted(items, key=_canonical):
        base = tuple(item.get(key) for key in keys)
        number = seen.get(base, 0)
        seen[base] = number + 1
        keyed[(*base, number)] = item
    return keyed


def _item_label(identity: tuple[Any, ...], full: bool) -> str:
    """Etykieta elementu: pierwsza wartość tożsamości (np. symbol strefy); pełna tożsamość tylko przy niejednoznaczności."""
    parts = identity[:-1] if full else identity[:1]
    return "[" + ", ".join(str(part) for part in parts) + (f" #{identity[-1] + 1}" if identity[-1] else "") + "]"


def _reconcile_list(old: list[Any], new: list[Any], path: tuple[str, ...], walk: _Walk) -> list[Any]:
    keys = _identity_function(old, new)
    if keys is not None:
        old_by, new_by = _keyed(old, keys), _keyed(new, keys)
        firsts: dict[Any, set[tuple[Any, ...]]] = {}
        for identity in (*old_by, *new_by):
            firsts.setdefault(identity[0], set()).add(identity[:-1])
        full = any(len(variants) > 1 for variants in firsts.values())
        merged: list[Any] = []
        for identity, item in new_by.items():
            item_path = (*path, _item_label(identity, full))
            if identity in old_by:
                merged.append(_reconcile(old_by[identity], item, item_path, walk))
            elif _undecidable(item) is not None:
                walk.skipped.append(Skipped(walk.section, item_path, str(_undecidable(item)), "current"))
                merged.append(item)
            else:
                walk.change(item_path, "added", None, _brief(item, keys))
                merged.append(item)
        for identity, item in old_by.items():
            if identity not in new_by:
                walk.change((*path, _item_label(identity, full)), "removed", _brief(item, keys), None)
        return merged
    # Brak tożsamości: porównanie jako zbiory (wielozbiór) wartości kanonicznych.
    old_counts: dict[str, int] = {}
    for item in old:
        old_counts[_canonical(item)] = old_counts.get(_canonical(item), 0) + 1
    new_counts: dict[str, int] = {}
    for item in new:
        new_counts[_canonical(item)] = new_counts.get(_canonical(item), 0) + 1
    for item in new:
        canonical = _canonical(item)
        if new_counts[canonical] > old_counts.get(canonical, 0):
            walk.change(path, "added", None, item)
            new_counts[canonical] -= 1
    for item in old:
        canonical = _canonical(item)
        if old_counts[canonical] > new_counts.get(canonical, 0):
            walk.change(path, "removed", item, None)
            old_counts[canonical] -= 1
    return list(new)


def _brief(item: Any, keys: tuple[str, ...]) -> Any:
    """Krótki opis dodanego/usuniętego elementu: pola tożsamości plus kilka wartości prostych."""
    if not isinstance(item, dict):
        return item
    brief = {key: item[key] for key in keys if key in item}
    for key, value in item.items():
        if key not in brief and isinstance(value, (str, int, float, bool)) and len(brief) < 6:
            brief[key] = value
    return brief


def _reconcile(old: Any, new: Any, path: tuple[str, ...], walk: _Walk) -> Any:
    undecidable_new = _undecidable(new)
    if undecidable_new is not None:
        walk.skipped.append(Skipped(walk.section, path, undecidable_new, "current"))
        return new if old is _MISSING or _undecidable(old) is not None else old
    undecidable_old = _undecidable(old)
    if undecidable_old is not None:
        walk.skipped.append(Skipped(walk.section, path, undecidable_old, "baseline"))
        walk.established = True
        return new
    if old is _MISSING:
        return new
    if isinstance(old, dict) and isinstance(new, dict):
        merged: dict[str, Any] = {}
        for key in sorted({*old, *new}):
            child_path = (*path, _label(key))
            old_value = old.get(key, _MISSING)
            new_value = new.get(key, _MISSING)
            if new_value is _MISSING:
                if old_value is not None:
                    walk.change(child_path, "removed", old_value, None)
                continue
            if old_value is _MISSING:
                if new_value is not None:
                    walk.change(child_path, "added", None, new_value)
                merged[key] = new_value
                continue
            merged[key] = _reconcile(old_value, new_value, child_path, walk)
        return merged
    if isinstance(old, list) and isinstance(new, list):
        return _reconcile_list(old, new, path, walk)
    if isinstance(old, (dict, list)) != isinstance(new, (dict, list)) or (
        isinstance(old, (dict, list)) and type(old) is not type(new)
    ):
        walk.change(path, "changed", old, new)
        return new
    if not values_equal(old, new):
        walk.change(path, "changed", old, new)
    return new


def compare_projections(
    baseline: Mapping[str, Mapping[str, Any]],
    current: Mapping[str, Mapping[str, Any]],
) -> DiffResult:
    """Porównuje rzut bieżący z baseline'em i zwraca zmiany, pominięcia oraz nowy baseline.

    Sekcje spoza ``current`` są ignorowane (ustawienie mogło zawęzić zestaw); sekcje spoza ``baseline`` są *ustalane*.
    """
    outcomes: list[SectionOutcome] = []
    merged_baseline: dict[str, dict[str, Any]] = {}
    for key, entry in current.items():
        walk = _Walk(section=key)
        previous = baseline.get(key)
        new_status = str(entry.get("status") or "unknown")
        if previous is None:
            # Pierwsze sprawdzenie sekcji: nie wiemy, co było wcześniej — zapisujemy stan, niczego nie raportujemy.
            merged_baseline[key] = dict(entry)
            if new_status in UNDECIDABLE_STATUSES:
                outcomes.append(SectionOutcome(key, "unverifiable", [], [Skipped(key, (), new_status, "current")]))
            else:
                outcomes.append(SectionOutcome(key, "established"))
            continue
        old_status = str(previous.get("status") or "unknown")
        if new_status in UNDECIDABLE_STATUSES:
            # Źródło nie odpowiedziało: brak zmiany, zostaje poprzedni stan rozstrzygalny.
            merged_baseline[key] = dict(entry) if old_status in UNDECIDABLE_STATUSES else dict(previous)
            outcomes.append(SectionOutcome(key, "unverifiable", [], [Skipped(key, (), new_status, "current")]))
            continue
        if old_status in UNDECIDABLE_STATUSES:
            merged_baseline[key] = dict(entry)
            outcomes.append(SectionOutcome(key, "established", [], [Skipped(key, (), old_status, "baseline")]))
            continue
        if old_status != new_status:
            walk.change(
                ("stan sekcji",),
                "changed",
                old_status,
                new_status,
                f"{SECTION_LABELS.get(key, key)}: stan sekcji zmienił się z „{status_label(old_status)}” "
                f"na „{status_label(new_status)}”",
            )
        merged_data = _reconcile(previous.get("data"), entry.get("data"), (), walk)
        merged_baseline[key] = {"status": new_status, "data": merged_data}
        if walk.changes:
            state: SectionState = "changed"
        elif walk.skipped:
            state = "unverifiable"
        elif walk.established:
            state = "established"
        else:
            state = "unchanged"
        outcomes.append(SectionOutcome(key, state, walk.changes, walk.skipped))
    for key, kept in baseline.items():
        if key not in current:
            merged_baseline[key] = dict(kept)  # sekcja poza bieżącym zestawem: zachowana bez zmian
    return DiffResult(outcomes, merged_baseline)


STATUS_LABELS: Final[Mapping[str, str]] = {
    "available": "dane dostępne",
    "no_match": "brak wyniku w zasięgu",
    "no_coverage": "brak pokrycia danymi",
    "ambiguous": "wynik niejednoznaczny",
    "unavailable": "źródło niedostępne",
    "unknown": "nie ustalono",
    "error": "błąd źródła",
    "partial": "pokrycie częściowe",
    "act_without_spatial_data": "akt bez danych przestrzennych",
    "no_act_confirmed": "brak aktu potwierdzony",
    "research": "do zbadania",
}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def summarize(changes: list[Change]) -> str:
    """Jednozdaniowe podsumowanie listy zmian dla listy powiadomień (po sekcjach, bez wartości)."""
    if not changes:
        return "Brak zmian."
    counts: dict[str, int] = {}
    for change in changes:
        counts[change.section] = counts.get(change.section, 0) + 1
    parts = [f"{SECTION_LABELS.get(section, section)} ({count})" for section, count in counts.items()]
    noun = "zmiana" if len(changes) == 1 else "zmiany" if 2 <= len(changes) % 10 <= 4 and not 12 <= len(changes) % 100 <= 14 else "zmian"
    return f"{len(changes)} {noun}: " + ", ".join(parts) + "."
