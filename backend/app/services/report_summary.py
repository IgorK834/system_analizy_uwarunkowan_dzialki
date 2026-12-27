"""Streszczenie wyniku na początku raportu PDF: „Co wiemy”, „Czego nie wiemy”, „Co sprawdzić ręcznie” (#334).

Lustro ``frontend/lib/resultSummary.ts`` (karta podsumowania, AU-301): te same tematy, te same reguły i te same
zdania, ale wyprowadzone po stronie backendu z ``AnalyzeResponse`` — PDF nie woła frontendu, a karta i raport nie
mogą się rozjechać (test ``test_report_summary_parity`` porównuje oba wyniki na zamrożonych odpowiedziach).

Reguły domenowe (te same co w karcie):

* brak danych ≠ brak ograniczenia, a ``null`` ≠ 0: sekcja bez wyniku (``no_coverage``, ``unavailable``, ``unknown``,
  brak pola w zapisie) trafia do „czego nie wiemy” z powodem i NIGDY nie jest uspokajającym zdaniem w „co wiemy”;
* ``no_match`` (źródło odpowiedziało i niczego nie wskazało) jest wynikiem i może być w „co wiemy”, z zastrzeżeniem;
* status nagłówkowy analizy (kompletność, AU-104) ma pierwszeństwo: sekcja uznana tam za brakującą nie może być
  przedstawiona jako ustalona;
* każda etykieta pochodzi ze wspólnego słownika (``shared/labels.pl.json``), nigdy surowy kod;
* powtórzone ostrzeżenia o weryfikacji są zbijane do jednej pozycji tą samą regułą co lista ostrzeżeń (#329).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final

from app.modules.analysis.domain.environment import BELOW_PRINTED_DISTANCE_TEXT, is_below_printed_distance
from app.modules.reporting.domain import mpzp_texts as mt
from app.modules.reporting.domain.sections import QUALITY_SECTIONS
from app.schemas.analyze import AnalyzeResponse, MpzpZoneResult, PogResult, RiskSectionResult
from app.schemas.warning_consolidation import consolidate_warnings
from app.services.report_sections.common import _format_trimmed
from app.shared.labels import capitalize_first, label as code_label, plain_warning
from app.shared.mpzp_status_text import MPZP_RU_IN_FORCE_UNCONFIRMED
from app.shared.planning_status import COVERAGE_STATUS_LABELS_PL, pog_zone_share_note_pl
from app.shared.provenance import is_verified_https_url

MAX_MANUAL_ITEMS: Final[int] = 8
MISSING_REASON: Final[str] = "przyczyna nieustalona"
NOT_RESTRICTION_NOTE: Final[str] = "brak wyniku nie oznacza braku ograniczeń"
MPZP_STATUS_MISSING_LABEL: Final[str] = "Brak stanu w zapisie"

TOPIC_ORDER: Final[tuple[str, ...]] = ("mpzp", "pog", "flood", "nature", "terrain", "road")
TOPIC_TITLES: Final[dict[str, str]] = {
    "mpzp": "Plan miejscowy (MPZP)",
    "pog": "Plan ogólny gminy (POG)",
    "flood": "Zagrożenie powodziowe",
    "nature": "Ochrona przyrody",
    "terrain": "Teren",
    "road": "Dostęp do drogi",
}
TOPIC_SECTION: Final[dict[str, str]] = {
    "mpzp": "mpzp",
    "pog": "pog",
    "flood": "flood",
    "nature": "nature",
    "terrain": "terrain",
    "road": "transport",
}
_DOCUMENT_KIND_LABELS: Final[dict[str, str]] = {
    "adopting": "Tekst uchwały",
    "commencement": "Uchwała o przystąpieniu (nie tekst planu)",
    "other": "Dokument aktu",
}
# Lustro ``POG_LEGAL_STATUS_SHORT`` z ``frontend/lib/pogStatus.ts``.
POG_LEGAL_STATUS_SHORT: Final[dict[str, str]] = {
    "binding": "obowiązuje",
    "project": "projekt (niewiążący)",
    "in_progress": "w trakcie sporządzania (niewiążący)",
    "superseded": "nieaktualny",
    "unknown": "nieustalony",
}


@dataclass(frozen=True)
class KnownLine:
    topic: str
    title: str
    text: str


@dataclass(frozen=True)
class UnknownItem:
    id: str
    title: str
    reason: str


@dataclass(frozen=True)
class ManualItem:
    id: str
    text: str
    href: str | None = None
    link_label: str | None = None


@dataclass(frozen=True)
class ResultSummary:
    known: list[KnownLine] = field(default_factory=list)
    unknown: list[UnknownItem] = field(default_factory=list)
    manual: list[ManualItem] = field(default_factory=list)

    @property
    def manual_shown(self) -> list[ManualItem]:
        return self.manual[:MAX_MANUAL_ITEMS]

    @property
    def manual_hidden_count(self) -> int:
        return max(0, len(self.manual) - MAX_MANUAL_ITEMS)


@dataclass(frozen=True)
class _Outcome:
    known: str | None = None
    unknown: str | None = None


def _num(value: float) -> str:
    return _format_trimmed(value, 1) or "0"


def _reason_text(code: str | None) -> str:
    return code_label("reason", code) if code else MISSING_REASON


def _join_reasons(codes: Iterable[str]) -> str:
    items = [code_label("reason", code) for code in codes]
    return "; ".join(items) if items else MISSING_REASON


def _gate(response: AnalyzeResponse, section: str) -> tuple[bool, list[str]]:
    """Status nagłówkowy (kompletność AU-104): czy sekcja jest tam uznana za brakującą i z jakich powodów."""
    completeness = response.completeness
    for row in completeness.sections if completeness else []:
        if row.section == section:
            return (True, list(row.reason_codes)) if row.state == "missing" else (False, [])
    return False, []


# --- MPZP ------------------------------------------------------------------------------------------------------


def _zone_share(zone: MpzpZoneResult) -> str:
    # Udział null = nieustalony (nigdy 100% ani 0%).
    return "udział nieustalony" if zone.intersection_pct is None else f"{_num(zone.intersection_pct)}% działki"


def _unconfirmed(response: AnalyzeResponse) -> str | None:
    """Zastrzeżenie, gdy Rejestr Urbanistyczny nie odpowiedział w całości (plan mógł zostać uchylony)."""
    state = response.mpzp_status
    if state is None or MPZP_RU_IN_FORCE_UNCONFIRMED not in state.reason_codes:
        return None
    return mt.UNCONFIRMED_NOTE


def _mpzp_outcome(response: AnalyzeResponse) -> _Outcome:
    zones = [zone for zone in response.mpzp_zones if not zone.touches_boundary]
    if zones:
        shown = ", ".join(f"{zone.zone_symbol} ({_zone_share(zone)})" for zone in zones[:3])
        more = f" i {len(zones) - 3} kolejnych" if len(zones) > 3 else ""
        noun = "strefa" if len(zones) == 1 else "strefy"
        manual = (
            " — symbol podany ręcznie, udział w działce nieustalony"
            if any(zone.assignment_method == "manual_user_input" for zone in zones)
            else ""
        )
        notes = [note for note in (_unconfirmed(response), mt.dominant_note(response)) if note]
        return _Outcome(known=f"{noun} {shown}{more}{manual}", unknown="; ".join(notes) or None)
    if response.manual_zone_required:
        return _Outcome(unknown="wymagany ręcznie podany symbol strefy — analiza wstrzymana")

    status = response.mpzp_status
    label = status.label if status else MPZP_STATUS_MISSING_LABEL
    reason = f"; {_reason_text(status.reason_code)}" if status and status.reason_code else ""
    acts = response.mpzp_acts or []
    if status and status.status == "available" and acts:
        # Akt jest znany, ale strefa i parametry nie zostały ustalone z danych przestrzennych: dwa osobne fakty.
        first = acts[0]
        heading = f"uchwała {first.resolution_number}" if first.resolution_number else "akt planu bez numeru uchwały"
        more = f" (+{len(acts) - 1} kolejne)" if len(acts) > 1 else ""
        return _Outcome(
            known=f"ustalono akt: {heading}{more}",
            unknown="; ".join(
                part
                for part in (
                    _unconfirmed(response),
                    "symbol strefy i parametry nie zostały ustalone z danych przestrzennych — odczytaj je z dokumentu planu",
                )
                if part
            ),
        )
    if status and status.status == "no_match":
        return _Outcome(
            known="w sprawdzonych źródłach nie znaleziono planu miejscowego (to nie dowodzi, że plan nie istnieje)"
        )
    return _Outcome(unknown=f"{label}{reason}")


# --- POG -------------------------------------------------------------------------------------------------------


def _pog_zone_name(zone: object) -> str:
    symbol = getattr(zone, "symbol", None) or getattr(zone, "type", "")
    label = getattr(zone, "label", None)
    return f"{symbol}{f' — {label}' if label else ''}"


def _pog_outcome(response: AnalyzeResponse) -> _Outcome:
    pog: PogResult | None = response.pog
    if pog is None:
        no_local = any("NO_LOCAL_RELEASE" in warning.codes for warning in response.warnings)
        return _Outcome(
            unknown=(
                "POG nie ma lokalnych danych dla tej gminy (to nie oznacza braku planu)"
                if no_local
                else "źródło nie zwróciło wyniku POG dla tej działki"
            )
        )
    if pog.data_availability == "unavailable":
        return _Outcome(unknown="źródło POG było niedostępne przy tej analizie")
    if pog.coverage_status == "no_act_confirmed":
        return _Outcome(known="urzędowo potwierdzony brak aktu POG dla działki")
    if not pog.zones or pog.coverage_status not in {"available", "partial"}:
        coverage = COVERAGE_STATUS_LABELS_PL.get(pog.coverage_status, COVERAGE_STATUS_LABELS_PL["unknown"])
        return _Outcome(unknown=f"{coverage} (to nie oznacza braku planu)")
    dominant = next((zone for zone in pog.zones if zone.id == pog.dominant_zone_id), pog.zones[0])
    others = f" (+{len(pog.zones) - 1} kolejne)" if len(pog.zones) > 1 else ""
    parts = [
        f"strefa {_pog_zone_name(dominant)}{others}",
        f"status prawny: {POG_LEGAL_STATUS_SHORT.get(pog.legal_status, POG_LEGAL_STATUS_SHORT['unknown'])}",
    ]
    if pog.coverage_status == "partial":
        share_note = pog_zone_share_note_pl(zone.area_pct for zone in (*pog.zones, *pog.topological_slivers))
        parts.append(f"dane przestrzenne niepełne: {share_note}" if share_note else "dane przestrzenne niepełne")
    if pog.data_availability == "stale":
        parts.append("ostatnia potwierdzona wartość — źródło było niedostępne")
    return _Outcome(known="; ".join(parts))


# --- Ryzyka ----------------------------------------------------------------------------------------------------


def _risk_outcome(response: AnalyzeResponse, name: str) -> _Outcome:
    section: RiskSectionResult | None = next(
        (item for item in (response.risk_sections or []) if item.section == name), None
    )
    if section is None:
        return _Outcome(unknown=f"brak statusu sekcji w zapisie analizy — {NOT_RESTRICTION_NOTE}")
    if section.status != "available":
        return _Outcome(unknown=f"{_reason_text(section.reason_code)} — {NOT_RESTRICTION_NOTE}")
    hit = [item.label for item in (section.proximities or []) if item.status == "intersection"]
    relation = section.relation
    if relation in {"none_within_radius", "no_match"}:
        return _Outcome(known="w sprawdzonych promieniach nie wykryto obiektów tej warstwy")
    if relation == "intersection":
        share = (
            f" (ok. {_num(section.union_intersection_pct)}% działki)" if section.union_intersection_pct is not None else ""
        )
        unique = list(dict.fromkeys(hit))
        what = f": {', '.join(unique)}" if unique else ""
        return _Outcome(known=f"działka przecina obszar tej warstwy{what}{share}")
    if relation == "boundary_only":
        return _Outcome(known="obiekt tej warstwy tylko styka się z granicą działki")
    if relation == "near":
        if section.nearest_distance_m is not None:
            distance = section.nearest_distance_m
            text = BELOW_PRINTED_DISTANCE_TEXT if is_below_printed_distance(distance) else f"{_num(distance)} m"
            return _Outcome(known=f"najbliższy obiekt {text} od granicy działki")
        return _Outcome(known="obiekt tej warstwy jest w pobliżu działki (odległość nieustalona)")
    return _Outcome(unknown="relacja działki do obiektów warstwy nieustalona")


# --- Teren i droga ---------------------------------------------------------------------------------------------


def _terrain_outcome(response: AnalyzeResponse) -> _Outcome:
    terrain = response.terrain
    if terrain is None:
        return _Outcome(unknown="brak sekcji terenu w zapisie analizy")
    if terrain.status != "available":
        flat = " (to nie oznacza terenu płaskiego)" if terrain.status == "no_coverage" else ""
        return _Outcome(unknown=f"{_reason_text(terrain.reason_code)}{flat}")
    if terrain.height_difference_m is None or terrain.min_height_m is None or terrain.max_height_m is None:
        return _Outcome(unknown="pomiar wysokości bez wartości liczbowych")
    relief = terrain.relief
    slope = (
        f", średnie nachylenie {_num(relief.slope.mean_deg)}°" if relief is not None and relief.slope is not None else ""
    )
    return _Outcome(
        known=(
            f"różnica wysokości {_num(terrain.height_difference_m)} m "
            f"({_num(terrain.min_height_m)}–{_num(terrain.max_height_m)} m n.p.m.){slope}"
        )
    )


def _road_outcome(response: AnalyzeResponse) -> _Outcome:
    road = response.road_context
    if road is None:
        return _Outcome(unknown="brak sekcji drogi w zapisie analizy")
    if road.status == "available" and road.nearest is not None:
        nearest = road.nearest
        name = nearest.street_name or nearest.road_number or nearest.category
        if nearest.relation == "intersects":
            where = "droga przecina działkę"
        elif nearest.relation == "touches":
            where = "droga styka się z działką"
        else:
            where = f"{_num(nearest.distance_m)} m od granicy działki"
        label = f" ({name})" if name else ""
        return _Outcome(known=f"najbliższa droga{label}: {where}; geometria BDOT10k, bez oceny dostępu prawnego")
    if road.status == "no_match":
        radius = road.max_search_radius_m if road.max_search_radius_m is not None else road.search_radius_m
        if radius is not None:
            return _Outcome(known=f"w promieniu {_num(radius)} m nie znaleziono dróg w BDOT10k")
        return _Outcome(known="w sprawdzonym obszarze nie znaleziono dróg w BDOT10k")
    return _Outcome(unknown=_reason_text(road.reason_code))


def _outcome(response: AnalyzeResponse, topic: str) -> _Outcome:
    if topic == "mpzp":
        return _mpzp_outcome(response)
    if topic == "pog":
        return _pog_outcome(response)
    if topic in {"flood", "nature"}:
        return _risk_outcome(response, topic)
    if topic == "terrain":
        return _terrain_outcome(response)
    return _road_outcome(response)


# --- Ręczna weryfikacja ----------------------------------------------------------------------------------------


def _plan_document_link(response: AnalyzeResponse, topic: str) -> tuple[str, str] | None:
    """Pierwszy zweryfikowany (HTTPS) odnośnik do dokumentu planu: akty MPZP, KIMPZP, potem karta aktu POG."""
    if topic == "mpzp":
        for act in response.mpzp_acts or []:
            verified = set(act.verified_links)
            labels = {
                "document_url": _DOCUMENT_KIND_LABELS.get(act.document_kind or "", "Dokument"),
                "legend_url": "Legenda",
                "drawing_url": "Rysunek planu",
            }
            for name in ("document_url", "legend_url", "drawing_url"):
                url = getattr(act, name)
                if url and name in verified:
                    return url, labels[name]
        discovery = response.mpzp_discovery
        for act in discovery.acts if discovery else []:
            verified = set(act.verified_links)
            for name in ("text_url", "bip_url", "www_url"):
                url = getattr(act, name)
                if url and name in verified:
                    return url, "Dokument planu (KIMPZP)"
        return None
    act = response.pog.act if response.pog else None
    if act is not None and act.card_url and act.card_url_verified and is_verified_https_url(act.card_url):
        return act.card_url, "Karta metadanych aktu POG"
    return None


def _manual_sections(response: AnalyzeResponse) -> dict[str, None]:
    """Sekcje wymagające ręcznej weryfikacji (kolejność wstawiania zachowana)."""
    found: dict[str, None] = {}
    for row in response.completeness.sections if response.completeness else []:
        if row.manual_review_required and row.state != "out_of_scope":
            found[row.section] = None
    for row in response.section_quality.sections if response.section_quality else []:
        if row.manual_review_required and row.status != "out_of_scope":
            found[row.section] = None
    if any(zone.manual_review_required for zone in response.mpzp_zones):
        found["mpzp"] = None
    if response.pog is not None and response.pog.manual_review_required:
        found["pog"] = None
    for section in response.risk_sections or []:
        if section.source is not None and section.source.manual_review_required:
            found[section.section] = None
    if response.terrain is not None and response.terrain.source is not None and response.terrain.source.manual_review_required:
        found["terrain"] = None
    if response.road_context is not None and response.road_context.source is not None and response.road_context.source.manual_review_required:
        found["transport"] = None
    return found


def _normalize_warning(text: str) -> str:
    return re.sub(r"[.\s]+$", "", re.sub(r"\s+", " ", plain_warning(text).lower()))


def _section_title(section: str, labels: dict[str, str]) -> str:
    for topic in TOPIC_ORDER:
        if TOPIC_SECTION[topic] == section:
            return TOPIC_TITLES[topic]
    return labels.get(section, "Sekcja analizy")


def _ordered_sections(sections: Iterable[str]) -> list[str]:
    wanted = list(dict.fromkeys(sections))
    topics = [TOPIC_SECTION[topic] for topic in TOPIC_ORDER if TOPIC_SECTION[topic] in wanted]
    return [*topics, *(section for section in wanted if section not in topics)]


def build_result_summary(response: AnalyzeResponse) -> ResultSummary:
    """Streszczenie wyniku — te same reguły i zdania co ``buildResultSummary`` we frontendzie."""
    quality_labels = {item.key: item.label for item in QUALITY_SECTIONS}
    known: list[KnownLine] = []
    unknown: list[UnknownItem] = []
    manual: list[ManualItem] = []
    seen: set[str] = set()

    def add_manual(item: ManualItem) -> None:
        if item.id in seen:
            return
        seen.add(item.id)
        manual.append(item)

    flagged = _manual_sections(response)
    unknown_sections: dict[str, None] = {}

    for topic in TOPIC_ORDER:
        section = TOPIC_SECTION[topic]
        outcome = _outcome(response, topic)
        gate_missing, gate_reasons = _gate(response, section)
        title = TOPIC_TITLES[topic]
        if outcome.known and not gate_missing:
            known.append(KnownLine(topic, title, outcome.known))
        elif outcome.known and gate_missing:
            # Status nagłówkowy uznaje sekcję za brakującą: nie przedstawiamy jej jako ustalonej.
            unknown.append(UnknownItem(topic, title, f"{_join_reasons(gate_reasons)} (status nagłówkowy analizy)"))
            unknown_sections[section] = None
        if outcome.unknown:
            unknown.append(UnknownItem(f"{topic}-unknown", title, capitalize_first(outcome.unknown)))
            unknown_sections[section] = None

    # Sekcje spoza tematów streszczenia, które status nagłówkowy uznaje za brakujące (nic nie jest pomijane po cichu).
    topic_sections = set(TOPIC_SECTION.values())
    for row in response.completeness.sections if response.completeness else []:
        if row.state == "missing" and row.section not in topic_sections:
            unknown.append(UnknownItem(row.section, row.label, capitalize_first(_join_reasons(row.reason_codes))))
            unknown_sections[row.section] = None

    if unknown_sections:
        names = ", ".join(_section_title(s, quality_labels) for s in _ordered_sections(unknown_sections))
        add_manual(ManualItem("sections:unknown", f"Nie ustalono automatycznie — sprawdź w urzędowych źródłach: {names}"))
    review = [section for section in flagged if section not in unknown_sections]
    if review:
        names = ", ".join(_section_title(s, quality_labels) for s in _ordered_sections(review))
        add_manual(ManualItem("sections:review", f"Wynik wymaga ręcznej weryfikacji: {names}"))
    for topic in ("mpzp", "pog"):
        link = _plan_document_link(response, topic)
        if link is None:
            continue
        add_manual(
            ManualItem(
                f"document:{topic}",
                "Ustalenia planu miejscowego sprawdź w treści uchwały"
                if topic == "mpzp"
                else "Akt planu ogólnego sprawdź w urzędowych metadanych",
                href=link[0],
                link_label=link[1],
            )
        )

    # Ostrzeżenia o weryfikacji: to samo grupowanie co w liście ostrzeżeń (#329) — jedna pozycja na treść.
    for warning in consolidate_warnings(response.warnings):
        if not re.search(r"weryfikac", warning.message, flags=re.IGNORECASE):
            continue
        add_manual(ManualItem(f"warning:{_normalize_warning(warning.message)}", plain_warning(warning.message)))

    # Droga znana z geometrii BDOT10k nie jest potwierdzeniem prawnego dostępu do drogi publicznej.
    if any(line.topic == "road" for line in known):
        add_manual(
            ManualItem(
                "road:legal-access",
                "Prawny dostęp do drogi publicznej: geometria BDOT10k go nie potwierdza — sprawdź w księdze wieczystej "
                "i u zarządcy drogi",
            )
        )
    return ResultSummary(known=known, unknown=unknown, manual=manual)
