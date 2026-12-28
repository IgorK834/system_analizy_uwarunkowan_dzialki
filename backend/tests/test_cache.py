import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
import pytest
import respx
from shapely.geometry import box
from sqlalchemy import delete, select

from app.core.settings import settings
from app.db.session import SessionLocal
from app.models.analysis import Analysis
from app.models.parcel import Parcel
from app.models.versioned import DataRelease, DataSource
from app.services.cache import (
    DEFAULT_CACHE_MAX_AGE_DAYS,
    DEFAULT_PARTIAL_CACHE_MAX_AGE_MINUTES,
    RESULT_CONTRACT_VERSION,
    current_cache_signature,
    get_cached_analysis,
    should_refresh_analysis,
)
from app.services.mpzp import discover_mpzp, discovery_section

pytestmark = pytest.mark.integration

_PREFIX = "CACHE_TEST_"
_NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def _fresh_now() -> None:
    """Bieżący czas dla każdego testu: wartość z importu modułu starzeje się w długim przebiegu (krótkie TTL wyników częściowych)."""
    global _NOW
    _NOW = datetime.now(timezone.utc)


def _cleanup() -> None:
    with SessionLocal() as db:
        parcels = db.query(Parcel).filter(Parcel.parcel_identifier.like(f"{_PREFIX}%"))
        parcel_ids = [parcel.id for parcel in parcels]
        if parcel_ids:
            db.execute(delete(Analysis).where(Analysis.parcel_id.in_(parcel_ids)))
            db.execute(delete(Parcel).where(Parcel.id.in_(parcel_ids)))
        source_ids = select(DataSource.id).where(
            DataSource.source_id.like(f"{_PREFIX}%")
        )
        db.execute(delete(DataRelease).where(DataRelease.data_source_id.in_(source_ids)))
        db.execute(delete(DataSource).where(DataSource.id.in_(source_ids)))
        db.commit()


@pytest.fixture(autouse=True)
def cleanup_cache_rows():
    _cleanup()
    yield
    _cleanup()


def _create_analysis(
    identifier: str,
    *,
    analyzed_at: datetime,
    status: str = "complete",
    parcel_created_at: datetime | None = None,
    mpzp_discovery: dict | None = None,
) -> int:
    with SessionLocal() as db:
        parcel = Parcel(
            parcel_identifier=identifier,
            geometry="SRID=2180;MULTIPOLYGON(((0 0,10 0,10 10,0 10,0 0)))",
            area_sqm=100.0,
            created_at=parcel_created_at or _NOW,
        )
        db.add(parcel)
        db.flush()
        signature, release_ids = current_cache_signature(db)
        analysis = Analysis(
            parcel_id=parcel.id,
            analyzed_at=analyzed_at,
            status=status,
            cache_valid_until=_NOW - timedelta(days=365),
            cache_signature=signature,
            data_release_ids=release_ids,
            result_contract_version=RESULT_CONTRACT_VERSION,
            mpzp_discovery=mpzp_discovery,
        )
        db.add(analysis)
        db.commit()
        return analysis.id


def test_activating_new_data_release_invalidates_existing_cache() -> None:
    identifier = f"{_PREFIX}RELEASE_INVALIDATION"
    analysis_id = _create_analysis(identifier, analyzed_at=_NOW - timedelta(minutes=1))

    with SessionLocal() as db:
        assert get_cached_analysis(identifier, db).id == analysis_id
        source = DataSource(
            source_id=f"{_PREFIX}SOURCE",
            owner="test",
            status="confirmed",
        )
        db.add(source)
        db.flush()
        db.add(
            DataRelease(
                data_source_id=source.id,
                version_label="v1",
                published_at=_NOW,
                is_active=True,
            )
        )
        db.commit()

    with SessionLocal() as db:
        assert get_cached_analysis(identifier, db) is None


def test_analysis_younger_than_default_ttl_is_cache_hit() -> None:
    identifier = f"{_PREFIX}FRESH"
    analysis_id = _create_analysis(
        identifier,
        analyzed_at=_NOW - timedelta(days=1),
    )

    with SessionLocal() as db:
        cached = get_cached_analysis(identifier, db)

    assert DEFAULT_CACHE_MAX_AGE_DAYS == settings.analysis_cache_max_age_days
    assert cached is not None
    assert cached.id == analysis_id
    assert should_refresh_analysis(False, cached) is False


def test_analysis_older_than_default_ttl_requires_refresh() -> None:
    identifier = f"{_PREFIX}STALE"
    _create_analysis(identifier, analyzed_at=_NOW - timedelta(days=31))

    with SessionLocal() as db:
        cached = get_cached_analysis(identifier, db)

    assert cached is None
    assert should_refresh_analysis(False, cached) is True


def test_force_refresh_always_bypasses_fresh_cache() -> None:
    identifier = f"{_PREFIX}FORCE"
    _create_analysis(identifier, analyzed_at=_NOW - timedelta(hours=1))

    with SessionLocal() as db:
        cached = get_cached_analysis(identifier, db)

    assert cached is not None
    assert should_refresh_analysis(True, cached) is True


def test_cache_uses_analysis_time_not_old_parcel_created_at() -> None:
    identifier = f"{_PREFIX}PARCEL_AGE"
    analysis_id = _create_analysis(
        identifier,
        analyzed_at=_NOW - timedelta(days=1),
        parcel_created_at=_NOW - timedelta(days=3650),
    )

    with SessionLocal() as db:
        cached = get_cached_analysis(identifier, db)

    assert cached is not None
    assert cached.id == analysis_id


@pytest.mark.parametrize("status", ["failed", "waiting_for_zone_symbol"])
def test_non_cacheable_status_is_ignored(status: str) -> None:
    identifier = f"{_PREFIX}{status.upper()}"
    _create_analysis(
        identifier,
        analyzed_at=_NOW - timedelta(hours=1),
        status=status,
    )

    with SessionLocal() as db:
        assert get_cached_analysis(identifier, db) is None


def test_stale_partial_does_not_hide_fresh_complete_analysis() -> None:
    identifier = f"{_PREFIX}NEWEST"
    older_id = _create_analysis(
        identifier,
        analyzed_at=_NOW - timedelta(days=2),
    )
    with SessionLocal() as db:
        parcel = db.query(Parcel).filter_by(parcel_identifier=identifier).one()
        signature, release_ids = current_cache_signature(db)
        newer = Analysis(
            parcel_id=parcel.id,
            analyzed_at=_NOW - timedelta(hours=1),
            status="partial",
            cache_signature=signature,
            data_release_ids=release_ids,
            result_contract_version=RESULT_CONTRACT_VERSION,
        )
        db.add(newer)
        db.commit()
        newer_id = newer.id

    with SessionLocal() as db:
        cached = get_cached_analysis(identifier, db)

    assert DEFAULT_PARTIAL_CACHE_MAX_AGE_MINUTES == 15
    assert cached.id == older_id
    assert cached.id != newer_id


def test_recent_partial_is_short_lived_cache_hit() -> None:
    identifier = f"{_PREFIX}RECENT_PARTIAL"
    analysis_id = _create_analysis(
        identifier,
        analyzed_at=_NOW - timedelta(minutes=5),
        status="partial",
    )

    with SessionLocal() as db:
        cached = get_cached_analysis(identifier, db)

    assert cached is not None
    assert cached.id == analysis_id


def test_partial_older_than_short_ttl_requires_refresh() -> None:
    identifier = f"{_PREFIX}STALE_PARTIAL"
    _create_analysis(
        identifier,
        analyzed_at=_NOW - timedelta(minutes=16),
        status="partial",
    )

    with SessionLocal() as db:
        cached = get_cached_analysis(identifier, db)

    assert cached is None


def test_cache_logs_hit_and_miss(caplog: pytest.LogCaptureFixture) -> None:
    identifier = f"{_PREFIX}LOG"
    _create_analysis(identifier, analyzed_at=_NOW - timedelta(hours=1))

    cache_logger = logging.getLogger("app.services.cache")
    caplog.set_level(logging.INFO, logger=cache_logger.name)
    # Alembic uruchamiany wcześniej w tym samym procesie stosuje fileConfig,
    # który wyłącza istniejące, nienazwane w alembic.ini loggery aplikacji.
    with patch.object(cache_logger, "disabled", False), SessionLocal() as db:
        get_cached_analysis(identifier, db)
        get_cached_analysis(f"{_PREFIX}MISSING", db)

    assert "cache_hit" in caplog.text
    assert "cache_miss" in caplog.text
    assert identifier in caplog.text


def test_land_cover_settings_invalidate_cached_results(monkeypatch):
    with SessionLocal() as db:
        before, _ = current_cache_signature(db)
        monkeypatch.setattr(settings, "land_cover_enabled", not settings.land_cover_enabled)
        after, _ = current_cache_signature(db)
        assert before != after
        monkeypatch.setattr(settings, "forest_search_radius_m", 1234)
        changed_radius, _ = current_cache_signature(db)
        assert changed_radius != after


# --- awaria KIMPZP przy wyniku ``complete`` (ADR-078) ----------------------------------------------------------

_SMALL = box(0, 0, 20, 20)
_LARGE = box(0, 0, 100, 100)
_ACT = (
    "<hr/><html><body><table><tr><th>numer</th><th>symbol</th></tr>"
    "<tr><td>XII/1/20</td><td>MN</td></tr></table></body></html>"
)
_NO_RESULT = "<hr/>Testowo: brak wyniku dla wskazanego obszaru"
_MUNICIPAL_ERROR = "<hr/><ServerException>blad</ServerException>"
_BARE_ERROR = "<ServiceExceptionReport><ServiceException>blad</ServiceException></ServiceExceptionReport>"


def _replies(*bodies: str | None):
    """Kolejne odpowiedzi punktów próbki (``None`` = przekroczony czas); ostatnia powtarza się."""
    queue = list(bodies)

    def reply(request: httpx.Request) -> httpx.Response:
        body = queue.pop(0) if len(queue) > 1 else queue[0]
        if body is None:
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(200, text=body, request=request)

    return reply


async def _discovery_snapshot(geometry, *bodies: str | None) -> dict:
    """Sekcja ``mpzp_discovery`` tak, jak powstaje w analizie (parser i agregacja, syntetyczne odpowiedzi)."""
    with respx.mock:
        respx.get(settings.kimpzp_wms_base_url).mock(side_effect=_replies(*bodies))
        result = await discover_mpzp(geometry)
    return discovery_section(result).model_dump(mode="json")


_OUTAGES = {
    "national": (_SMALL, (None,)),
    "national_one_point": (_LARGE, (None, _ACT)),
    "municipal": (_SMALL, (_MUNICIPAL_ERROR,)),
    "municipal_one_of_several": (_SMALL, (_ACT + _MUNICIPAL_ERROR,)),
    "undetermined_side": (_SMALL, (_BARE_ERROR,)),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(_OUTAGES))
async def test_complete_result_with_kimpzp_outage_lives_only_the_short_ttl(name: str) -> None:
    geometry, bodies = _OUTAGES[name]
    snapshot = await _discovery_snapshot(geometry, *bodies)
    short = timedelta(minutes=DEFAULT_PARTIAL_CACHE_MAX_AGE_MINUTES)
    fresh, stale = f"{_PREFIX}{name}_FRESH", f"{_PREFIX}{name}_STALE"
    fresh_id = _create_analysis(fresh, analyzed_at=_NOW - short + timedelta(minutes=1), mpzp_discovery=snapshot)
    _create_analysis(stale, analyzed_at=_NOW - short - timedelta(minutes=1), mpzp_discovery=snapshot)

    with SessionLocal() as db:
        assert get_cached_analysis(fresh, db).id == fresh_id
        assert get_cached_analysis(stale, db) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "body"), [("act_found", _ACT), ("no_plan", _NO_RESULT), ("empty_answer", "")]
)
async def test_complete_result_without_kimpzp_outage_keeps_the_long_ttl(name: str, body: str) -> None:
    identifier = f"{_PREFIX}{name}"
    analysis_id = _create_analysis(
        identifier,
        analyzed_at=_NOW - timedelta(days=1),
        mpzp_discovery=await _discovery_snapshot(_SMALL, body),
    )

    with SessionLocal() as db:
        assert get_cached_analysis(identifier, db).id == analysis_id


@pytest.mark.parametrize("snapshot", [{}, {"status": "available"}, {"reason_codes": []}])
def test_snapshot_without_reason_codes_keeps_the_long_ttl(snapshot: dict) -> None:
    identifier = f"{_PREFIX}NO_CODES"
    analysis_id = _create_analysis(identifier, analyzed_at=_NOW - timedelta(days=1), mpzp_discovery=snapshot)

    with SessionLocal() as db:
        assert get_cached_analysis(identifier, db).id == analysis_id
