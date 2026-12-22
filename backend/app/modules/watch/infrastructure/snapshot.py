"""Odczyt zapisanej analizy jako rzutów sekcji dla obserwacji (#347, ADR-068) — adapter portu ``SnapshotReader``."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence

from sqlalchemy.orm import Session

from app.models.analysis import Analysis
from app.modules.watch.application.service import ACCEPTED_ANALYSIS_STATUSES, SnapshotView
from app.modules.watch.domain.projection import build_projections
from app.services.persistence import build_analyze_response_from_analysis

logger = logging.getLogger(__name__)

_AREA_REASON = "Obserwować można pojedynczą działkę ewidencyjną; teren złożony z kilku działek albo wielokąt nie jest obsługiwany."


class DbSnapshotReader:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def read(self, analysis_id: int, sections: Sequence[str]) -> SnapshotView | None:
        with self._session_factory() as db:
            analysis = db.get(Analysis, analysis_id)
            if analysis is None:
                return None
            identifier = analysis.parcel.parcel_identifier if analysis.parcel is not None else None
            if analysis.area_composition is not None:
                return SnapshotView(analysis_id, analysis.status, identifier, False, _AREA_REASON, {})
            if identifier is None or not re.fullmatch(r"[0-9A-Za-z_.\-/]{3,80}", identifier):
                return SnapshotView(analysis_id, analysis.status, identifier, False, "Analiza nie ma identyfikatora działki.", {})
            if analysis.status not in ACCEPTED_ANALYSIS_STATUSES:
                return SnapshotView(analysis_id, analysis.status, identifier, True, None, {})
            response = build_analyze_response_from_analysis(analysis, db)
            projections = build_projections(response.model_dump(mode="json"), sections)
            return SnapshotView(analysis_id, analysis.status, identifier, True, None, projections)
