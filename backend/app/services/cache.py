"""Odczyt świeżych, zakończonych analiz z prostego cache bazodanowego."""

from __future__ import annotations

import logging
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Final

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.orm import Session

from app.core.settings import Settings, settings
from app.models.analysis import Analysis
from app.models.parcel import Parcel
from app.models.versioned import DataRelease, DataSource
from app.modules.planning.domain.kimpzp_discovery import KIMPZP_OUTAGE_REASON_CODES
from app.schemas.analyze import (
    GEOMETRY_RESULT_SCHEMA_VERSION,
    MPZP_RESULT_SCHEMA_VERSION,
    POG_RESULT_SCHEMA_VERSION,
    RISK_RESULT_SCHEMA_VERSION,
    TERRAIN_RESULT_SCHEMA_VERSION,
)
from app.schemas.area import AREA_RESULT_SCHEMA_VERSION
from app.schemas.egib import EGIB_RESULT_SCHEMA_VERSION
from app.schemas.optional_contexts import OPTIONAL_CONTEXTS_SCHEMA_VERSION
from app.schemas.land_cover import LAND_COVER_RESULT_SCHEMA_VERSION
from app.schemas.bdot_context import BUILDINGS_RESULT_SCHEMA_VERSION, ROAD_RESULT_SCHEMA_VERSION
from app.schemas.power_lines import POWER_LINES_RESULT_SCHEMA_VERSION
from app.schemas.landslides import LANDSLIDES_RESULT_SCHEMA_VERSION
from app.schemas.heritage import HERITAGE_RESULT_SCHEMA_VERSION
from app.schemas.geology import GEOLOGY_RESULT_SCHEMA_VERSION
from app.schemas.soils import SOILS_RESULT_SCHEMA_VERSION
from app.schemas.special_zones import SPECIAL_ZONES_SCHEMA_VERSION
from app.schemas.nuisances import NUISANCES_SCHEMA_VERSION
from app.schemas.source import (
    COMPLETENESS_RESULT_SCHEMA_VERSION,
    QUALITY_RESULT_SCHEMA_VERSION,
    WARNINGS_RESULT_SCHEMA_VERSION,
)
from app.modules.planning.domain.extraction_contract import PROMPT_VERSION, SCHEMA_VERSION
from app.services.mpzp_parser import MPZP_PARSER_VERSION
from app.services.mpzp_parser_blocks import MPZP_PARSER_VERSION_BLOCKS
from app.services.mpzp_parser_hybrid import LLM_MODES

logger = logging.getLogger(__name__)

# TTL wyniku ``complete``. Podpis cache nie widzi zmian w usługach na żywo
# (ISOK, GDOŚ, NMT), więc TTL ogranicza wiek zamrożonych danych o ryzyku.
DEFAULT_CACHE_MAX_AGE_DAYS: Final[int] = settings.analysis_cache_max_age_days
DEFAULT_PARTIAL_CACHE_MAX_AGE_MINUTES: Final[int] = 15
_CACHEABLE_STATUSES: Final[tuple[str, ...]] = ("complete", "partial")
# Wersja kontraktu wchodzi do sygnatury cache: snapshot zapisany przed zmianą
# semantyki statusu (BK-106), provenance (BK-107), przypisania stref MPZP z
# wektora i evidence parametrów (BK-202/203) albo przed sekcją rzeźby terenu
# (BK-301/302), przed strukturalnymi sekcjami ryzyka (BK-303) albo przed
# trwałą macierzą jakości sekcji (BK-504) albo przed nową definicją statusu nagłówkowego i kompletnością
# analizy (AU-104: ``completeness-v1.0``; stary ``complete`` wymagał wektora MPZP) albo przed sekcjami drogi i zabudowy
# sąsiedniej z BDOT10k (Task 23.2–23.3: ``road-v1.0``, ``buildings-v1.0``, ``quality-v1.1``, ``completeness-v1.1``) nie jest
# serwowany jako trafienie,
# nawet gdy aktywne wydania danych się nie zmieniły. Każda zmiana wartości zwracanych przez parser
# (silnik PV3-07, warunki PV3-08, kalibracja pewności PV3-09, silnik opisowy PV3-21) podnosi
# ``MPZP_RESULT_SCHEMA_VERSION``; od PV3-14 sygnatura zawiera też tryb i wersję parsera
# (``mpzp_parser_signature``), więc zmiana trybu albo wersji parsera sama w sobie jest chybieniem.
# AU-109/AU-111: terrain 1.1 (WCS nadrzędny), quality 1.2 (stan danych + podstawa wieku).
# #383 (D-15): quality 1.5 — pusta odpowiedź KIUT to ``unknown`` z kodem ``KIUT_EMPTY_RESPONSE`` (wcześniej ``not_covered``).
# AU-210/AU-211/AU-212: geometry 1.1 (długość, szerokość, współczynnik kształtu, tabela wierzchołków), area 1.0 (skład terenu)
# i egib 1.0 (nieosobowe dane ewidencyjne). BK-802…BK-805: ctx 1.0 (opcjonalne konteksty P2 w jednym wersjonowanym pakiecie).
RESULT_CONTRACT_VERSION: Final[str] = (
    f"pog-v{POG_RESULT_SCHEMA_VERSION}+mpzp-v{MPZP_RESULT_SCHEMA_VERSION}"
    f"+terrain-v{TERRAIN_RESULT_SCHEMA_VERSION}"
    f"+road-v{ROAD_RESULT_SCHEMA_VERSION}"
    f"+buildings-v{BUILDINGS_RESULT_SCHEMA_VERSION}"
    f"+powerlines-v{POWER_LINES_RESULT_SCHEMA_VERSION}"
    f"+landslides-v{LANDSLIDES_RESULT_SCHEMA_VERSION}"
    f"+landcover-v{LAND_COVER_RESULT_SCHEMA_VERSION}"
    f"+geometry-v{GEOMETRY_RESULT_SCHEMA_VERSION}"
    f"+area-v{AREA_RESULT_SCHEMA_VERSION}"
    f"+egib-v{EGIB_RESULT_SCHEMA_VERSION}"
    f"+ctx-v{OPTIONAL_CONTEXTS_SCHEMA_VERSION}"
    f"+risk-v{RISK_RESULT_SCHEMA_VERSION}"
    f"+warnings-v{WARNINGS_RESULT_SCHEMA_VERSION}"
    f"+quality-v{QUALITY_RESULT_SCHEMA_VERSION}"
    f"+completeness-v{COMPLETENESS_RESULT_SCHEMA_VERSION}"
    f"+heritage-v{HERITAGE_RESULT_SCHEMA_VERSION}"
    f"+geology-v{GEOLOGY_RESULT_SCHEMA_VERSION}"
    f"+soils-v{SOILS_RESULT_SCHEMA_VERSION}"
    f"+zones-v{SPECIAL_ZONES_SCHEMA_VERSION}"
    f"+nuis-v{NUISANCES_SCHEMA_VERSION}"
)


def mpzp_parser_signature(app_settings: Settings | None = None) -> dict[str, object]:
    """Składnik sygnatury cache z trybu parsera MPZP (PV3-14).

    Zawiera tryb (``MPZP_PARSER_MODE``), wersję parsera rdzenia oraz — w trybach z modelem —
    wersję promptu i schematu, identyfikator modelu i to, czy ścieżka modelu jest włączona. Analiza
    policzona w innym trybie, innym modelem albo innym promptem nie jest więc trafieniem cache.
    """
    active = app_settings or settings
    mode = active.mpzp_parser_mode
    with_llm = mode in LLM_MODES
    return {
        "mode": mode,
        "parser_version": MPZP_PARSER_VERSION if mode == "legacy" else MPZP_PARSER_VERSION_BLOCKS,
        "prompt_version": PROMPT_VERSION if with_llm else None,
        "schema_version": SCHEMA_VERSION if with_llm else None,
        "model_id": active.mpzp_llm_model if with_llm else None,
        "llm_enabled": bool(active.mpzp_llm_enabled) if with_llm else None,
    }


_PARCEL_TERYT = re.compile(r"^(\d{6})")


def pog_scope_version(db: Session, parcel_identifier: str | None) -> int:
    """Wersja krajowego stanu POG właściwa dla działki (ADR-026): numer ostatniej zmiany rejestru w jej gminie.

    Import innej gminy nie unieważnia cache analiz tej działki; zmiana (nowa wersja, wycofanie, cofnięcie) aktu
    gminy działki — tak. Bez rozpoznanego TERYT (np. identyfikator spoza ULDK) używany jest numer globalny.
    """
    match = _PARCEL_TERYT.match(parcel_identifier or "")
    if match is None:
        value = db.execute(text("SELECT COALESCE(max(id), 0) FROM pog_registry_states")).scalar_one()
        return int(value)
    value = db.execute(
        text(
            """
            SELECT COALESCE(max(GREATEST(e.state_from_id, COALESCE(e.state_to_id, 0))), 0)
            FROM pog_registry_entries e
            JOIN planning_acts pa ON pa.id = e.planning_act_id
            WHERE pa.kind = 'pog' AND pa.teryt LIKE :prefix
            """
        ),
        {"prefix": f"{match.group(1)}%"},
    ).scalar_one()
    return int(value)


def current_cache_signature(db: Session, parcel_identifier: str | None = None) -> tuple[str, list[int]]:
    """Hashuje kontrakt odpowiedzi, tryb parsera MPZP, aktywne wydania danych i stan POG gminy działki.

    Wydania źródła ``pog_app`` są rekordami audytowymi (nie są „aktywne”); o POG decyduje ``pog_scope_version``.
    """
    rows = db.execute(
        select(DataSource.source_id, DataRelease.id, DataRelease.version_label)
        .join(DataRelease, DataRelease.data_source_id == DataSource.id)
        .where(DataRelease.is_active.is_(True))
        .order_by(DataSource.source_id, DataRelease.id)
    ).all()
    releases = [
        {"source_id": str(source_id), "release_id": int(release_id), "version": str(version)}
        for source_id, release_id, version in rows
    ]
    encoded = json.dumps(
        {
            "contract": RESULT_CONTRACT_VERSION,
            "mpzp_parser": mpzp_parser_signature(),
            "land_cover": {"enabled": settings.land_cover_enabled,
                           "forest_search_radius_m": settings.forest_search_radius_m,
                           "candidate_limit": settings.land_cover_candidate_limit},
            "releases": releases,
            "pog_state": pog_scope_version(db, parcel_identifier),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest(), [int(row[1]) for row in rows]


def get_cached_analysis(
    parcel_identifier: str,
    db: Session,
    max_age_days: int = DEFAULT_CACHE_MAX_AGE_DAYS,
    partial_max_age_minutes: int = DEFAULT_PARTIAL_CACHE_MAX_AGE_MINUTES,
) -> Analysis | None:
    """Zwraca najnowszą świeżą analizę dla działki albo ``None``.

    Świeżość jest liczona na żywo względem ``Analysis.analyzed_at``. Pole
    ``Parcel.created_at`` i historyczne ``cache_valid_until`` nie wpływają na
    decyzję. Wynik ``complete`` ma dłuższy TTL, natomiast ``partial`` jest
    cache'owany tylko krótko: jego braki często wynikają z przejściowej awarii
    źródła i nie mogą blokować ponownej próby przez cały TTL wyniku ``complete``. Ten sam krótki TTL ma wynik
    ``complete``, którego dotknęła awaria KIMPZP (ADR-078): MPZP bywa wtedy ustalony innym kanałem. Analiza nieudana
    albo oczekująca na symbol nie może wyglądać jak gotowy, aktualny wynik.

    Informacja ``cache_hit``/``cache_miss`` trafia do logu. Kontrakt
    ``AnalyzeResponse`` nie ma osobnego pola metadanych cache i ten moduł go
    nie rozszerza.
    """
    now = datetime.now(timezone.utc)
    complete_cutoff = now - timedelta(days=max_age_days)
    partial_cutoff = now - timedelta(minutes=partial_max_age_minutes)
    signature, _release_ids = current_cache_signature(db, parcel_identifier)
    # Kody powodów z zapisanej sekcji KIMPZP; ``coalesce``, bo brak sekcji albo kodów nie jest awarią.
    kimpzp_outage = func.coalesce(
        Analysis.mpzp_discovery["reason_codes"].has_any(array(KIMPZP_OUTAGE_REASON_CODES)), False
    )
    statement = (
        select(Analysis)
        .join(Parcel, Analysis.parcel_id == Parcel.id)
        .where(
            Parcel.parcel_identifier == parcel_identifier,
            Analysis.status.in_(_CACHEABLE_STATUSES),
            Analysis.cache_signature == signature,
            or_(
                and_(
                    Analysis.status == "complete",
                    Analysis.analyzed_at >= complete_cutoff,
                    ~kimpzp_outage,
                ),
                and_(
                    or_(Analysis.status == "partial", kimpzp_outage),
                    Analysis.analyzed_at >= partial_cutoff,
                ),
            ),
        )
        .order_by(Analysis.analyzed_at.desc())
        .limit(1)
    )
    cached = db.execute(statement).scalar_one_or_none()
    if cached is None:
        logger.info("cache_miss parcel_identifier=%s", parcel_identifier)
    else:
        logger.info("cache_hit parcel_identifier=%s", parcel_identifier)
    return cached


def get_analysis_completed_since(
    parcel_identifier: str,
    db: Session,
    since: datetime,
) -> Analysis | None:
    """Zwraca najnowszą analizę ``complete``/``partial`` tej działki zapisaną nie wcześniej niż ``since``.

    Używana po single-flight (AU-007) przez żądanie z ``force_refresh``: jeśli w czasie jego
    oczekiwania inny lider (także w innym workerze) policzył i zapisał świeży wynik, to jest on
    tak aktualny, jak żądał użytkownik, więc nie liczymy drugi raz. Obowiązuje ta sama sygnatura
    cache (kontrakt, tryb parsera, aktywne wydania danych) co w ``get_cached_analysis``.
    """
    signature, _release_ids = current_cache_signature(db, parcel_identifier)
    statement = (
        select(Analysis)
        .join(Parcel, Analysis.parcel_id == Parcel.id)
        .where(
            Parcel.parcel_identifier == parcel_identifier,
            Analysis.status.in_(_CACHEABLE_STATUSES),
            Analysis.cache_signature == signature,
            Analysis.analyzed_at >= since,
        )
        .order_by(Analysis.analyzed_at.desc())
        .limit(1)
    )
    return db.execute(statement).scalar_one_or_none()


def should_refresh_analysis(
    force_refresh: bool,
    cached: Analysis | None,
) -> bool:
    """Rozstrzyga, czy uruchomić analizę po wcześniejszym odczycie cache.

    Funkcja nie przelicza wieku drugi raz — świeżość rozstrzyga wyłącznie
    ``get_cached_analysis``.
    """
    return force_refresh or cached is None
