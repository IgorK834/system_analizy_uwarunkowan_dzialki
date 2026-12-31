"""Sekcja raportu PDF: mpzp (wydzielone z report.py, #334)."""

from __future__ import annotations

from datetime import timezone
from typing import Any, Final
from app.modules.reporting.domain import mpzp_texts as mt
from app.modules.reporting.domain.sections import FINDING_KIND_LABELS, NOT_SPECIFIED
from app.schemas.analyze import AnalyzeResponse, MpzpZoneResult
from app.services.mpzp_contract import PROVISION_LABELS, STATUS_LABELS
from app.services.mpzp_zones import PARSER_TO_API_PARAMETER_MAP
from app.shared.labels import label as labels_label
from app.shared.mpzp_status_text import MPZP_RU_IN_FORCE_UNCONFIRMED, MPZP_STATUS_MISSING_MESSAGE
from app.shared.model_reading import (
    EXTRACTION_METHOD_LLM_VERIFIED,
    MODEL_READING_DISCLAIMER,
    MODEL_READING_MARK,
    MODEL_READING_SHORT,
    NO_DATA_NOT_NO_RESTRICTION,
    NULL_NOT_ZERO,
    is_model_reading,
)
from app.services.report_sections.common import (
    _area,
    _confidence_context,
    _format_date,
    _format_datetime,
    _format_percent,
    _format_trimmed,
    _has_model_reading,
    _meters,
    _reason_labels,
    _share,
    _shares_sum,
    _source_brief,
    _unit_suffix,
)

# --- 3. MPZP ---------------------------------------------------------------------


_MPZP_ASSIGNMENT_LABELS: dict[str, str] = {
    "vector_intersection": "przecięcie z wektorem wydzieleń",
    "document_candidate": "kandydat z discovery/dokumentu (bez wektora)",
    "manual_user_input": "symbol podany ręcznie z mapy rastrowej",
    "legacy": "snapshot sprzed wersjonowania stref",
}
_EXTRACTION_LABELS: dict[str, str] = {
    "pdf_text": "tekst PDF",
    "html": "HTML",
    "ocr": "OCR",
    EXTRACTION_METHOD_LLM_VERIFIED: MODEL_READING_SHORT,
}
# (pole API, etykieta, jednostka prezentacji). Wskaźnik intensywności jest
# bezwymiarowy; kondygnacje są liczbą całkowitą.
MPZP_PARAMETER_ROWS: tuple[tuple[str, str, str | None], ...] = (
    ("max_building_height_m", "Maksymalna wysokość zabudowy", "m"),
    ("max_floors", "Maksymalna liczba kondygnacji nadziemnych", "kondygn."),
    ("max_building_coverage_pct", "Maksymalny udział powierzchni zabudowy", "%"),
    ("min_biologically_active_pct", "Minimalny udział powierzchni biologicznie czynnej", "%"),
    ("max_floor_area_ratio", "Maksymalny wskaźnik intensywności zabudowy", None),
    ("min_floor_area_ratio", "Minimalny wskaźnik intensywności zabudowy", None),
)
_MPZP_TEXT_ROWS: tuple[tuple[str, str], ...] = (
    ("primary_use", "Przeznaczenie podstawowe"),
    ("supplementary_use", "Przeznaczenie uzupełniające"),
)
_UNIT_LABELS: dict[str, str] = {"percent": "%", "m": "m", "%": "%"}


_CONDITION_KIND_LABELS: dict[str, str] = {
    "building_type": "rodzaj zabudowy",
    "roof_type": "rodzaj dachu",
    "subzone": "podstrefa",
    "location": "położenie",
    "other": "inny warunek",
}


def _conditions_text(parameter: Any) -> str:
    return "; ".join(condition.label for condition in parameter.conditions)


class _EvidenceRegistry:
    """Numeruje dowody [E#] i dokumenty [D#] w kolejności pierwszego użycia."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.documents: list[dict[str, Any]] = []
        self._doc_refs: dict[str, str] = {}

    def document_ref(self, sha256: str | None, version_id: int | None) -> str | None:
        if not sha256:
            return None
        if sha256 not in self._doc_refs:
            ref = f"D{len(self._doc_refs) + 1}"
            self._doc_refs[sha256] = ref
            self.documents.append({"ref": ref, "sha256": sha256, "version_id": version_id})
        return self._doc_refs[sha256]

    def add(self, zone: MpzpZoneResult, parameter: Any, label: str) -> str:
        ref = f"E{len(self.rows) + 1}"
        value = parameter.normalized_value
        unit = _UNIT_LABELS.get(parameter.unit or "", parameter.unit)
        self.rows.append(
            {
                "ref": ref,
                "zone": zone.zone_symbol,
                "parameter": label,
                "value": (
                    f"{_format_trimmed(float(value), 3)}{_unit_suffix(unit)}"
                    if isinstance(value, (int, float))
                    else value
                    if value is not None
                    else NOT_SPECIFIED
                ),
                "raw_value": parameter.raw_value,
                "page": parameter.page_number,
                "segment": parameter.segment_id,
                "legal_unit": parameter.legal_unit_id,
                "document_ref": self.document_ref(parameter.document_sha256, parameter.document_version_id),
                "extraction": _EXTRACTION_LABELS.get(parameter.extraction_method or "", parameter.extraction_method),
                "parser_version": parameter.parser_version,
                "confidence": _format_percent(parameter.confidence * 100.0),
                "conflict": parameter.value_kind == "conflict",
                "value_kind": parameter.value_kind,
                "conditions": [
                    {
                        "kind": condition.kind,
                        "kind_label": _CONDITION_KIND_LABELS[condition.kind],
                        "label": condition.label,
                        "quote": condition.quote,
                    }
                    for condition in parameter.conditions
                ],
                "manual_review": parameter.manual_review_required,
                "text": parameter.evidence_text,
                # MP-06 (ADR-037) i MP-11: pochodzenie wartości z indeksu aktów i ślad odwołania — przypis w Tabeli 3.3.
                "index_ref": _index_ref_context(parameter.index_ref),
                "via_reference": _via_reference_context(parameter.via_reference),
                # PV3-18: provenance odczytu modelu — tylko dla wartości z modelu (``ai_candidate``); wartość
                # deterministyczna nie niesie tych pól i nie jest oznaczana jako odczyt modelu.
                "model_reading": is_model_reading(parameter),
                "model": (
                    {
                        "model_id": parameter.model_id,
                        "prompt_version": parameter.prompt_version,
                        "response_sha256": parameter.response_sha256,
                    }
                    if is_model_reading(parameter)
                    else None
                ),
            }
        )
        return ref


def _index_ref_context(ref: Any) -> dict[str, Any] | None:
    """Oznaczenie odczytu z indeksu aktów (MP-06, ADR-037) — te same etykiety co w interfejsie (``mpzpIndexRef.ts``)."""
    if ref is None:
        return None
    read_at = ref.read_at
    read_date = (read_at.astimezone(timezone.utc) if read_at.tzinfo else read_at).date()
    unverified: str | None = None
    if ref.unverified_since is not None:
        since = ref.unverified_since
        since_date = (since.astimezone(timezone.utc) if since.tzinfo else since).date()
        unverified = f"niezweryfikowana od {_format_date(since_date)}"
    elif ref.verification_label:
        unverified = ref.verification_label
    return {
        "label": mt.review_label(ref.review_status, ref.review_label),
        "status": ref.review_status,
        "needs_review": ref.review_status == "needs_review",
        "explanation": mt.REVIEW_EXPLANATIONS.get(ref.review_status, mt.REVIEW_EXPLANATIONS["auto"]),
        "read_at": _format_date(read_date),
        "version_id": ref.version_id,
        "value_id": ref.value_id,
        "document_sha256": ref.document_sha256,
        "unverified": unverified,
        "carried_from": ref.review_carried_from,
    }


def _via_reference_context(trace: Any) -> dict[str, Any] | None:
    """Wartość ustalona przez odwołanie (MP-11): znacznik „z § …” i oba cytaty ze stronami (``mpzpReference.ts``)."""
    if trace is None:
        return None
    return {
        "mark": mt.reference_mark(trace),
        "role": trace.role,
        "role_text": mt.REFERENCE_ROLE_TEXT.get(trace.role, ""),
        "hops": [
            {
                "address": hop.address,
                "from_page": mt.page_text(hop.from_page),
                "from_quote": hop.from_quote,
                "to_page": mt.page_text(hop.to_page),
                "to_quote": hop.to_quote,
            }
            for hop in trace.hops
        ],
    }


def _origin_marks(parameter_rows: list[dict[str, Any]], evidence: list[dict[str, Any]]) -> None:
    """Znaczniki pochodzenia przy wartości w Tabeli 3.2 (pełne dane są w przypisie Tabeli 3.3)."""
    by_ref = {item["ref"]: item for item in evidence}
    for row in parameter_rows:
        marks: list[dict[str, Any]] = []
        for ref in row["refs"]:
            item = by_ref.get(ref)
            if item is None or (item["index_ref"] is None and item["via_reference"] is None):
                continue
            index_ref, via = item["index_ref"], item["via_reference"]
            marks.append(
                {
                    "ref": ref,
                    "review": index_ref["label"] if index_ref else None,
                    "needs_review": bool(index_ref and index_ref["needs_review"]),
                    "unverified": index_ref["unverified"] if index_ref else None,
                    "via": via["mark"] if via else None,
                    "via_role": via["role"] if via else None,
                }
            )
        row["origin"] = marks


def _review_explanations(evidence: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Objaśnienia etykiet przeglądu użytych w evidence (stałe teksty jak w interfejsie)."""
    seen: dict[str, str] = {}
    for item in evidence:
        index_ref = item["index_ref"]
        if index_ref is not None and index_ref["status"] not in seen:
            seen[index_ref["status"]] = index_ref["status"]
    return [
        {"label": mt.REVIEW_LABELS[status], "explanation": mt.REVIEW_EXPLANATIONS[status]}
        for status in mt.REVIEW_LABELS
        if status in seen
    ]


def _mpzp_section_context(response: AnalyzeResponse) -> dict[str, Any]:
    registry = _EvidenceRegistry()
    zones = []
    parameters = []
    for index, zone in enumerate(response.mpzp_zones, start=1):
        zones.append(_mpzp_zone_row(index, zone, registry))
        parameters.extend(_mpzp_parameter_rows(zone, registry))
    _origin_marks(parameters, registry.rows)
    manual = [
        {"zone": zone.zone_symbol, **_manual_selection_context(zone.manual_selection)}
        for zone in response.mpzp_zones
        if zone.manual_selection is not None
    ]
    context = response.manual_zone_context
    return {
        "zones": zones,
        "parameters": parameters,
        "evidence": registry.rows,
        "documents": registry.documents,
        "review_explanations": _review_explanations(registry.rows),
        "manual_selections": manual,
        "waiting": (
            {
                "plan_id": context.plan_id,
                "candidates": ", ".join(context.candidate_zone_symbols) or "brak kandydatów",
                "document_status": context.document_status,
                "document_sha256": context.document.sha256 if context.document else None,
                "document_fetched_at": (
                    _format_datetime(context.document.fetched_at)
                    if context.document and context.document.fetched_at
                    else None
                ),
                "notice": context.notice,
            }
            if response.manual_zone_required and context is not None
            else None
        ),
        "discovery": _mpzp_discovery_context(response),
        "shares_sum": _shares_sum([zone.intersection_pct for zone in response.mpzp_zones]),
        # PV3-18: oznaczenie odczytu automatycznego i komunikaty o braku danych / null — stałe teksty z jednego miejsca.
        "model_reading": {
            "present": _has_model_reading(response),
            "mark": MODEL_READING_MARK,
            "short": MODEL_READING_SHORT,
            "disclaimer": MODEL_READING_DISCLAIMER,
        },
        "no_data_note": f"{NO_DATA_NOT_NO_RESTRICTION} {NULL_NOT_ZERO}",
        # MP-03 (ADR-035): wersja kontraktu stanu parametrów; ``None`` dla odpowiedzi sprzed kontraktu.
        "contract_version": next((zone.contract_version for zone in response.mpzp_zones if zone.contract_version), None),
        # AU-103: komunikat zależy od rozłącznego stanu MPZP — „brak pokrycia”, „nie znaleziono”, „nie sprawdzono”
        # i „wiele planów” nie są już jednym zdaniem.
        "empty_reason": (
            None
            if response.mpzp_zones
            else "Analiza oczekuje na ręczne podanie symbolu strefy MPZP."
            if response.manual_zone_required
            else _mpzp_empty_reason(response)
        ),
        # RU nie odpowiedział w całości: ostrzeżenie przy strefach i przy odczycie KIMPZP.
        "unconfirmed_note": mt.UNCONFIRMED_NOTE if _in_force_unconfirmed(response) else None,
        "dominant_note": mt.dominant_note(response),
        "status": _mpzp_status_context(response),
        "acts": _mpzp_acts_context(response),
        "document_selection": _mpzp_document_selection_context(response),
        "municipal_symbols": _mpzp_municipal_context(response),
        "general_provisions": _mpzp_general_provisions_context(response),
    }


_PRECEDENCE_LABELS: Final[dict[str, str]] = {
    "applies": "obowiązuje na działce",
    "complementary": "obejmuje inną część działki niż pozostałe akty",
    "superseded": "wyparty przez inny akt",
    "unresolved": "kilka aktów bez rozstrzygnięcia",
    "not_in_force": "nie obowiązuje",
}
_ACT_STATUS_LABELS: Final[dict[str, str]] = {
    "binding": "obowiązujący",
    "not_binding": "utracił moc / nieobowiązujący",
    "not_yet_binding": "projekt lub jeszcze nieobowiązujący",
    "unknown": "status nieustalony",
}
_DOCUMENT_KIND_LABELS: Final[dict[str, str]] = {
    "adopting": "uchwała uchwalająca plan",
    "commencement": "uchwała o przystąpieniu (nie tekst planu)",
    "other": "dokument aktu",
}
_REJECTION_LABELS: Final[dict[str, str]] = {
    "no_overlap": "granica aktu leży poza działką",
    "boundary_touch_only": "akt tylko styka się z działką",
    "below_min_area": "przecięcie poniżej progu (szum granicy)",
    "geometry_unusable": "brak użytecznej granicy aktu",
}
_CHANNEL_AGREEMENT_LABELS: Final[dict[str, str]] = {
    "agree": "kanały wskazują te same akty",
    "mismatch": "kanały wskazują różne akty (MPZP_CHANNEL_MISMATCH)",
    "single_channel": "akt wskazał tylko jeden kanał",
    "none": "żaden kanał nie wskazał aktu",
}


def _in_force_unconfirmed(response: AnalyzeResponse) -> bool:
    state = response.mpzp_status
    return state is not None and MPZP_RU_IN_FORCE_UNCONFIRMED in state.reason_codes


def _act_status_label(legal_status: str, *, unconfirmed: bool) -> str:
    if unconfirmed and legal_status == "binding":
        return mt.UNCONFIRMED_BINDING_LABEL
    return _ACT_STATUS_LABELS.get(legal_status, legal_status)


def _act_precedence_label(precedence: str, *, unconfirmed: bool) -> str:
    if unconfirmed and precedence == "applies":
        return mt.UNCONFIRMED_PRECEDENCE_LABEL
    return _PRECEDENCE_LABELS.get(precedence, precedence)


def _mpzp_empty_reason(response: AnalyzeResponse) -> str:
    state = response.mpzp_status
    if state is None:
        return MPZP_STATUS_MISSING_MESSAGE
    return state.message


def _mpzp_status_context(response: AnalyzeResponse) -> dict[str, Any]:
    """Ramka „Stan ustalenia MPZP” (AU-103) — ten sam stan, kod i komunikat co w API i interfejsie."""
    state = response.mpzp_status
    if state is None:
        return {
            "present": False,
            "status": "missing",
            "label": "Brak stanu w zapisie",
            "message": MPZP_STATUS_MISSING_MESSAGE,
            "reason_code": None,
            "reason_codes": None,
            "source": None,
        }
    return {
        "present": True,
        "status": state.status,
        "label": state.label,
        "message": state.message,
        "reason_code": state.reason_code,
        "reason_codes": _reason_labels(state.reason_codes),
        "source": _source_brief(state.source),
        "agreement": _CHANNEL_AGREEMENT_LABELS.get(state.channel_agreement, state.channel_agreement),
        "agreement_code": state.channel_agreement,
        "rule_version": state.precedence_rule_version,
        "channels": [
            {
                "label": channel.label,
                "status": channel.status,
                "status_label": channel.status_label,
                "reason_codes": _reason_labels(channel.reason_codes),
                "acts_found": channel.acts_found,
                "source": _source_brief(channel.source),
            }
            for channel in state.channels
        ],
        "rejected": [
            {
                "number": item.resolution_number,
                "identifier": item.act_identifier,
                "title": item.title,
                "status": _ACT_STATUS_LABELS.get(item.legal_status, item.legal_status),
                "raw_status": item.raw_status,
                "reason": _REJECTION_LABELS.get(item.reason, item.reason),
                "distance": _meters(item.distance_m, 2) if item.distance_m is not None else NOT_SPECIFIED,
            }
            for item in state.rejected_acts
        ],
    }


def _mpzp_general_provisions_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    """Tabela 3.10 — przepisy ogólne planu per akt; ``None``, gdy nie ma żadnych (to nie znaczy, że plan ich nie ma)."""
    if not response.mpzp_general_provisions:
        return None
    acts = []
    for group in response.mpzp_general_provisions:
        sections: dict[tuple[str, str, tuple[str, ...]], list[dict[str, Any]]] = {}
        for item in group.provisions:
            sections.setdefault((item.kind, mt.general_provision_label(item), tuple(item.context)), []).append(
                {
                    "value": mt.general_provision_value(item),
                    "scope": mt.general_provision_scope(item),
                    "quote": item.quote,
                    "page": item.page_number,
                    "section_ref": item.section_ref,
                }
            )
        acts.append(
            {
                "act": group.resolution_number or group.act_identifier or NOT_SPECIFIED,
                "document_url": group.document_url,
                "sections": [
                    {
                        "label": label,
                        "context": " › ".join(context),
                        "note": mt.GENERAL_PROVISION_BOUNDARY_NOTE if kind == "boundary_distance" else None,
                        "rows": rows,
                    }
                    for (kind, label, context), rows in sections.items()
                ],
            }
        )
    return {
        "heading": mt.GENERAL_PROVISIONS_HEADING,
        "note": mt.GENERAL_PROVISIONS_NOTE,
        "incomplete": mt.GENERAL_PROVISIONS_INCOMPLETE,
        "acts": acts,
    }


def _mpzp_municipal_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    """Tabela 3.9 — symbole z usługi planów miasta (ADR-076); teksty jak w interfejsie (buduje je backend)."""
    state = response.mpzp_status
    section = state.municipal_symbols if state is not None else None
    if section is None:
        return None
    return {
        "status": section.status,
        "message": section.message,
        "notice": section.notice,
        "act": section.act_resolution_number or NOT_SPECIFIED,
        "source_url": section.source.source_url,
        "symbols": [
            {
                "symbol": item.symbol,
                "share": f"{item.share_pct:.2f}".replace(".", ",") + "%",
                "plan": item.resolution_number or NOT_SPECIFIED,
                "used": "tak" if item.used_for_reading else "nie",
                "legend": item.legend,
            }
            for item in section.symbols
        ],
    }


def _mpzp_document_selection_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    """Tabela 3.8 — wybór dokumentu uchwały i łańcuch aktów (MP-05, ADR-036); ``None`` dla zapisu sprzed MP-05.

    Sformułowania są te same co w interfejsie (``MpzpDocumentSelectionCard``, ``mpzpChain.ts``).
    """
    state = response.mpzp_status
    selection = state.document_selection if state is not None else None
    if selection is None:
        return None
    channel = mt.channel_name(selection.document_channel)
    symbols_channel = mt.channel_name(selection.zone_symbols_channel)
    show_symbols = bool(selection.zone_symbols) or selection.outcome == "document_without_symbol"
    message = mt.OUTCOME_MESSAGES[selection.outcome]
    label = mt.OUTCOME_LABELS[selection.outcome]
    tone = mt.outcome_tone(selection.outcome)
    if selection.outcome == "ready" and MPZP_RU_IN_FORCE_UNCONFIRMED in selection.reason_codes:
        label, message, tone = mt.UNCONFIRMED_READY_LABEL, mt.UNCONFIRMED_READY_MESSAGE, "warn"
    dominant = selection.dominant_act
    text_act_label = "Akt z tekstem właściwym"
    if dominant is not None:
        text_act_label = mt.DOMINANT_TEXT_ACT_LABEL
        if selection.outcome == "ready" and message == mt.OUTCOME_MESSAGES["ready"]:
            message = mt.DOMINANT_READY_MESSAGE
        tone = "warn"
    chain = []
    for act in selection.chain:
        unconfirmed = MPZP_RU_IN_FORCE_UNCONFIRMED in act.reason_codes
        amendments = mt.active_amendments(act.steps)
        details = ", ".join(mt.channel_name(source) or source for source in act.sources) or "źródło nieznane"
        if act.effective_from:
            details += f"; obowiązuje od {_format_date(act.effective_from)}"
        if act.effective_to:
            details += f"; do {_format_date(act.effective_to)}"
        if act.text_channel and act.text_document_url:
            details += f"; adres tekstu: {mt.channel_name(act.text_channel)}"
        chain.append(
            {
                "label": act.label,
                "identifier": act.act_identifier,
                "is_text_act": act.is_text_act,
                "unconfirmed": unconfirmed,
                "details": details,
                "legal_status": _act_status_label(act.legal_status, unconfirmed=unconfirmed),
                "precedence": _act_precedence_label(act.precedence, unconfirmed=unconfirmed),
                "precedence_code": act.precedence,
                "text_document_url": act.text_document_url,
                "amendments": len(amendments),
                "steps": [
                    {
                        "role": step.role,
                        "state": step.state,
                        "label": mt.step_role_label(step.role)
                        + (f" {step.resolution_number}" if step.resolution_number else ""),
                        "state_label": (
                            mt.UNCONFIRMED_STEP_STATE_LABEL
                            if unconfirmed and step.state == "in_force"
                            else mt.step_state_label(step.role, step.state)
                        ),
                        "from": _format_date(step.effective_from),
                        "name": step.name,
                        "channel": mt.channel_name(step.channel),
                        "url": step.document_url,
                    }
                    for step in act.steps
                ],
                "notes": [
                    {"code": code, "text": mt.REASON_CODE_NOTES[code]}
                    for code in act.reason_codes
                    if code in mt.REASON_CODE_NOTES
                ],
            }
        )
    return {
        "outcome": selection.outcome,
        "chain_outcome": selection.chain_outcome,
        "tone": tone,
        "unconfirmed": MPZP_RU_IN_FORCE_UNCONFIRMED in selection.reason_codes,
        "label": label,
        "message": message,
        "backend_message": selection.message if selection.message and selection.message != message else None,
        "reason_code": selection.reason_code,
        "rule_version": selection.chain_rule_version,
        "text_act": selection.text_act or mt.NO_TEXT_ACT,
        "text_act_label": text_act_label,
        "dominant_note": dominant.message if dominant is not None else None,
        "source": (channel or mt.DOCUMENT_URL_WITHOUT_CHANNEL) if selection.document_url else mt.NO_DOCUMENT_URL,
        "document_url": selection.document_url,
        "symbols": (
            (
                ", ".join(selection.zone_symbols) + (f" ({symbols_channel})" if symbols_channel else "")
                if selection.zone_symbols
                else mt.SYMBOLS_UNKNOWN
            )
            if show_symbols
            else None
        ),
        "as_of": _format_date(selection.as_of),
        "amended": mt.text_may_be_amended(selection),
        "amended_note": mt.AMENDED_TEXT_NOTE,
        "notes": [
            {"code": code, "text": mt.REASON_CODE_NOTES[code]}
            for code in selection.reason_codes
            if code in mt.REASON_CODE_NOTES
        ],
        "chain": chain,
    }


def _mpzp_acts_context(response: AnalyzeResponse) -> list[dict[str, Any]]:
    """Tabela 3.6 — akty MPZP z RU i KIMPZP: udział działki policzony z granicy aktu albo „nie ustalono”."""
    rows: list[dict[str, Any]] = []
    for act in response.mpzp_acts:
        unconfirmed = MPZP_RU_IN_FORCE_UNCONFIRMED in act.reason_codes
        shown_dates = act.legal_status in {"binding", "not_binding"}
        rows.append(
            {
                "number": act.resolution_number,
                "number_basis": act.resolution_number_basis,
                "identifier": act.act_identifier,
                "title": act.title,
                "status": _act_status_label(act.legal_status, unconfirmed=unconfirmed),
                "raw_status": act.raw_status,
                "resolution_date": _format_date(act.resolution_date),
                "valid_from": _format_date(act.effective_from) if shown_dates else None,
                "valid_to": _format_date(act.effective_to),
                "area": _area(act.intersection_area_sqm) if act.intersection_area_sqm is not None else None,
                "share": _share(act.intersection_pct) if act.intersection_pct is not None else None,
                "document_url": act.document_url,
                # MP-05 (ADR-036): kanał, z którego pochodzi adres tekstu aktu (RU albo KIMPZP).
                "document_channel_text": mt.document_channel_text(act.document_url, act.document_channel),
                "document_kind": _DOCUMENT_KIND_LABELS.get(act.document_kind or "", None),
                "legend_url": act.legend_url,
                "drawing_url": act.drawing_url,
                "journal": act.journal,
                "amendments": [
                    {
                        "number": item.resolution_number,
                        "valid_from": _format_date(item.effective_from),
                        "name": item.name,
                        "url": item.document_url,
                    }
                    for item in act.amendments
                ],
                "sources": ", ".join(
                    "KIMPZP" if source == "kimpzp" else "Rejestr Urbanistyczny" for source in act.sources
                ),
                "precedence": _act_precedence_label(act.precedence, unconfirmed=unconfirmed),
                "precedence_code": act.precedence,
                "manual_review": act.manual_review_required,
                "reason_codes": _reason_labels(act.reason_codes),
            }
        )
    return rows


_DISCOVERY_STATUS_LABELS: Final[dict[str, str]] = {
    "available": "KIMPZP wskazało akty w punktach działki",
    "no_match": "usługa gminna nie zwróciła planu w punktach działki (nie dowodzi braku planu)",
    "no_coverage": "KIMPZP nie ma usługi gminnej dla obszaru — brak danych, nie brak planu",
    "unavailable": "błąd usługi MPZP — nie ustalono, czy obowiązuje plan (przyczyna niżej)",
    "unknown": "nie ustalono (nierozpoznana odpowiedź albo discovery nie zostało wykonane)",
}
_ACT_LEGAL_STATUS_LABELS: Final[dict[str, str]] = {
    "binding": "obowiązujący",
    "not_binding": "nieobowiązujący",
    "unknown": "status nieustalony",
}
_INFORMATIZATION_LABELS: Final[dict[str, str | None]] = {
    "vector": "plan wektorowy",
    "raster": "plan rastrowy",
    "unknown": None,
}
_AMENDMENT_KIND_LABELS: Final[dict[str, str]] = {
    "text_change": "zmiana tekstowa",
    "change": "zmiana",
    "note": "opis zmian",
}


def _mpzp_discovery_context(response: AnalyzeResponse) -> dict[str, Any] | None:
    """Tabela 3.5 — akty wskazane przez KIMPZP (AU-004); ``None`` dla zapisu sprzed AU-004."""
    discovery = response.mpzp_discovery
    if discovery is None:
        return None
    return {
        "status": discovery.status,
        "status_label": _DISCOVERY_STATUS_LABELS.get(discovery.status, discovery.status),
        "reason_codes": _reason_labels(discovery.reason_codes),
        "multiple_acts": discovery.multiple_acts_at_point or discovery.multiple_acts_on_parcel,
        "multiple_at_point": discovery.multiple_acts_at_point,
        "selected_act": discovery.selected_act,
        "points": f"{discovery.sampled_points} (nieudane: {discovery.failed_points})",
        "candidates": ", ".join(discovery.candidate_zone_symbols) or None,
        "source": _source_brief(discovery.source) if discovery.source else None,
        "acts": [
            {
                "number": act.resolution_number,
                "name": act.name,
                "resolution_date": _format_date(act.resolution_date),
                "valid_from": _format_date(act.valid_from),
                "repealed_on": _format_date(act.repealed_on),
                "legal_status": (
                    mt.UNCONFIRMED_BINDING_LABEL
                    if act.legal_status == "binding" and _in_force_unconfirmed(response)
                    else _ACT_LEGAL_STATUS_LABELS.get(act.legal_status, act.legal_status)
                ),
                "text_url": act.text_url,
                "legend_url": act.legend_url,
                "drawing_url": act.drawing_url,
                "bip_url": act.bip_url,
                "www_url": act.www_url,
                "journal": act.journal,
                "zone_symbols": ", ".join(act.zone_symbols) or None,
                "informatization": _INFORMATIZATION_LABELS.get(act.informatization),
                "source_format": act.source_format,
                "amendments": [
                    {
                        "kind": _AMENDMENT_KIND_LABELS.get(amendment.kind, amendment.kind),
                        "number": amendment.resolution_number,
                        "valid_from": _format_date(amendment.valid_from),
                        "adopted_on": _format_date(amendment.adopted_on),
                        "text": amendment.raw_text,
                        "name": amendment.name,
                        "url": amendment.document_url,
                        "bip_url": amendment.bip_url,
                    }
                    for amendment in act.amendments
                ],
            }
            for act in discovery.acts
        ],
    }


def _mpzp_zone_row(index: int, zone: MpzpZoneResult, registry: _EvidenceRegistry) -> dict[str, Any]:
    share_known = zone.intersection_pct is not None and zone.intersection_area_sqm is not None
    return {
        "index": index,
        "symbol": zone.zone_symbol,
        "zone_id": zone.zone_id,
        "is_dominant": zone.is_dominant,
        "touches_boundary": zone.touches_boundary,
        "manual_review": zone.manual_review_required or zone.source.manual_review_required,
        "is_manual": zone.assignment_method == "manual_user_input",
        "assignment_label": _MPZP_ASSIGNMENT_LABELS.get(zone.assignment_method, zone.assignment_method),
        "area": _area(zone.intersection_area_sqm) if share_known else None,
        "share": _share(zone.intersection_pct) if share_known else None,
        "share_kind": "computed" if zone.assignment_method == "vector_intersection" else None,
        "act": zone.act_identifier,
        "act_version": zone.act_version,
        "act_version_id": zone.act_version_id,
        "release": zone.data_release_id,
        "document_url": zone.document_url,
        "source": _source_brief(zone.source),
        "confidence": _confidence_context(zone.source),
    }


def _mpzp_parameter_rows(zone: MpzpZoneResult, registry: _EvidenceRegistry) -> list[dict[str, Any]]:
    kind = "manual" if zone.assignment_method == "manual_user_input" else "source_fact"
    by_field: dict[str, list[Any]] = {}
    unmapped: list[Any] = []
    for parameter in zone.parameters:
        field = PARSER_TO_API_PARAMETER_MAP.get(parameter.name, parameter.name)
        if field in {name for name, _, _ in MPZP_PARAMETER_ROWS} | {name for name, _ in _MPZP_TEXT_ROWS}:
            by_field.setdefault(field, []).append(parameter)
        else:
            unmapped.append(parameter)
    rows: list[dict[str, Any]] = []
    for field, label in _MPZP_TEXT_ROWS:
        value = getattr(zone, field)
        candidates = by_field.get(field, [])
        refs = [registry.add(zone, item, label) for item in candidates]
        rows.append(
            _parameter_row(zone, label, value if value else None, None, refs, kind, "ok" if value else "null", field)
        )

    def candidate_text(item: Any, ref: str, unit: str | None, with_condition: bool = False) -> str:
        number = (
            _format_trimmed(float(item.normalized_value), 3)
            if isinstance(item.normalized_value, (int, float))
            else item.normalized_value
        )
        suffix = f" — {_conditions_text(item)}" if with_condition and item.conditions else ""
        return f"{number}{_unit_suffix(unit)}{suffix} [{ref}]"

    def with_model_reading(row: dict[str, Any], model_pairs: list[tuple[Any, str]], unit: str | None) -> dict[str, Any]:
        """Odczyt modelu (PV3-18) jest osobną linią wiersza z oznaczeniem; nie miesza się z wartością deterministyczną."""
        text = "; ".join(
            candidate_text(item, ref, unit, True) for item, ref in model_pairs if item.normalized_value is not None
        )
        if text:
            row["model_candidates"] = text
            if row["status"] == "null":
                # Brak wartości deterministycznej, jest tylko kandydat modelu: wiersz ma własny rodzaj.
                row.update(status="ai_candidate", kind="model_reading", kind_label=FINDING_KIND_LABELS["model_reading"])
        return row

    for field, label, unit in MPZP_PARAMETER_ROWS:
        value = getattr(zone, field)
        candidates = by_field.get(field, [])
        refs = [registry.add(zone, item, label) for item in candidates]
        all_pairs = list(zip(candidates, refs, strict=True))
        # Wartości z modelu językowego (``ai_candidate``) nigdy nie wchodzą do wartości deterministycznej, do
        # warunkowych ani do sprzecznych — mają własną, oznaczoną linię wiersza.
        model_pairs = [(item, ref) for item, ref in all_pairs if is_model_reading(item)]
        pairs = [(item, ref) for item, ref in all_pairs if not is_model_reading(item)]
        conflicting = [(item, ref) for item, ref in pairs if item.value_kind == "conflict"]
        conditional = [(item, ref) for item, ref in pairs if item.value_kind == "conditional"]

        base_text = (
            (str(int(value)) if field == "max_floors" else _format_trimmed(float(value), 3))
            if value is not None
            else None
        )
        conditional_text = "; ".join(
            candidate_text(item, ref, unit, True) for item, ref in conditional if item.normalized_value is not None
        )
        if conflicting:
            options = "; ".join(
                candidate_text(item, ref, unit, True) for item, ref in conflicting if item.normalized_value is not None
            )
            text = f"wymaga weryfikacji — kandydaci: {options}"
            if conditional_text:
                text += f"; warunkowo: {conditional_text}"
            row = _parameter_row(zone, label, text, None, refs, kind, "conflict")
        elif conditional_text:
            head = (
                f"{base_text}{_unit_suffix(unit)}" if base_text is not None else "brak jednej wartości dla całej strefy"
            )
            row = _parameter_row(zone, label, f"{head}; warunkowo: {conditional_text}", None, refs, kind, "conditional")
        else:
            row = _parameter_row(
                zone, label, base_text, unit, refs, kind, "ok" if value is not None else "null", field
            )
        rows.append(with_model_reading(row, model_pairs, unit))
    for parameter in unmapped:
        label = (
            f"Ustalenie opisowe uchwały: {PROVISION_LABELS[parameter.name]}"
            if parameter.name in PROVISION_LABELS
            else f"Inny zapis uchwały: {labels_label('parameter', parameter.name)}"
        )
        ref = registry.add(zone, parameter, label)
        value = parameter.normalized_value
        if is_model_reading(parameter):
            unit = _UNIT_LABELS.get(parameter.unit or "", parameter.unit)
            if value is None:
                rows.append(_parameter_row(zone, label, None, None, [ref], "model_reading", "null"))
                continue
            row = _parameter_row(zone, label, None, None, [ref], "model_reading", "ai_candidate")
            row["model_candidates"] = candidate_text(parameter, ref, unit, True)
            rows.append(row)
            continue
        shown = _format_trimmed(float(value), 3) if isinstance(value, (int, float)) else value
        if shown is not None and parameter.conditions:
            shown = f"{shown}{_unit_suffix(_UNIT_LABELS.get(parameter.unit or '', parameter.unit))} — {_conditions_text(parameter)}"
            rows.append(_parameter_row(zone, label, shown, None, [ref], kind, "conditional"))
            continue
        rows.append(
            _parameter_row(
                zone,
                label,
                shown,
                _UNIT_LABELS.get(parameter.unit or "", parameter.unit),
                [ref],
                kind,
                "ok" if value is not None else "null",
            )
        )
    flat = {name for name, _, _ in MPZP_PARAMETER_ROWS} | {name for name, _ in _MPZP_TEXT_ROWS}
    rows.extend(_contract_only_rows(zone, kind, flat))
    return rows


def _status_item(zone: MpzpZoneResult, field: str) -> Any | None:
    """Pozycja kontraktu stanu (ADR-035) dla pola płaskiego strefy; ``None`` bez kontraktu stanu albo gdy wartość jest."""
    for item in zone.parameter_statuses or []:
        if item.api_field == field and item.status != "stated":
            return item
    return None


def _missing_reason(zone: MpzpZoneResult, field: str) -> str | None:
    """Status i powód braku wartości pola płaskiego strefy (ADR-035); ``None`` bez kontraktu stanu."""
    item = _status_item(zone, field)
    if item is not None and item.reason:
        return f"{STATUS_LABELS[item.status]} — {item.reason}"
    return None


def _contract_context(item: Any | None) -> dict[str, Any] | None:
    """Status parametru z kontraktu (ADR-035, MP-11) z powodem i podpowiedzią — teksty jak w ``mpzpReference.ts``."""
    if item is None:
        return None
    hint = mt.reason_hint(item.reason_code, item.status, item.references_followed)
    return {
        "status": item.status,
        "label": STATUS_LABELS[item.status],
        "reason_code": item.reason_code,
        "reason": item.reason,
        "hint": hint,
        "basis_quote": item.basis_quote if item.status in {"on_drawing", "unresolved"} else None,
        "basis_page": mt.page_text(item.basis_page_number) if item.basis_quote else None,
        "on_drawing": item.status == "on_drawing",
    }


def _contract_only_rows(zone: MpzpZoneResult, kind: str, covered: set[str]) -> list[dict[str, Any]]:
    """Parametry bez pola płaskiego, których nie ustalono (np. linia zabudowy na rysunku planu) — jawny wiersz ze statusem."""
    rows: list[dict[str, Any]] = []
    for item in zone.parameter_statuses or []:
        if item.status == "stated" or (item.api_field is not None and item.api_field in covered):
            continue
        label = labels_label("parameter", item.parameter)
        row = _parameter_row(zone, label, None, None, [], kind, "null", None, status_item=item)
        row["reason"] = None
        rows.append(row)
    return rows


def _parameter_row(
    zone: MpzpZoneResult,
    label: str,
    value: str | None,
    unit: str | None,
    refs: list[str],
    kind: str,
    status: str,
    field: str | None = None,
    status_item: Any | None = None,
) -> dict[str, Any]:
    if status == "null" and status_item is None and field is not None:
        status_item = _status_item(zone, field)
    return {
        "zone": zone.zone_symbol,
        "zone_id": zone.zone_id,
        "parameter": label,
        "value": value,
        "unit": unit,
        "display": (f"{value}{_unit_suffix(unit)}" if value is not None and status == "ok" else value),
        "refs": refs,
        "kind": kind,
        "kind_label": FINDING_KIND_LABELS[kind],
        "status": status,
        # Linia odczytu modelu (PV3-18) z oznaczeniem; ``None`` dla wartości deterministycznych.
        "model_candidates": None,
        # MP-03 (ADR-035): jawny powód braku wartości z kontraktu stanu strefy; ``None``, gdy wartość jest albo strefa
        # nie niesie kontraktu (odpowiedź sprzed ADR-035).
        "reason": _missing_reason(zone, field) if status == "null" and field is not None else None,
        # MP-11: status z kontraktu (w tym ``on_drawing``) z powodem i podpowiedzią; ``None`` bez kontraktu stanu.
        "contract": _contract_context(status_item) if status == "null" else None,
        # Znaczniki pochodzenia wartości (indeks aktów, odwołanie) — uzupełniane po zbudowaniu evidence.
        "origin": [],
    }


def _manual_selection_context(selection: Any) -> dict[str, Any]:
    return {
        "entered_symbol": selection.entered_symbol,
        "plan_id": selection.plan_id,
        "candidates": ", ".join(selection.candidate_zone_symbols) or "brak kandydatów",
        "symbol_in_candidates": selection.symbol_in_candidates,
        "document_url": selection.document_url,
        "document_pinned": selection.document_pinned,
        "document_sha256": selection.document_sha256,
        "document_version_id": selection.document_version_id,
        "document_fetched_at": (
            _format_datetime(selection.document_fetched_at) if selection.document_fetched_at else None
        ),
        "selected_at": _format_datetime(selection.selected_at),
    }
