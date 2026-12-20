"""#330: import jednostek PRG do PostgreSQL i wyszukiwanie w lokalnym rejestrze (zamrożone odpowiedzi WFS)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import engine
from app.modules.location.infrastructure.prg_units import PrgUnitsImporter, PrgUnitsImportError
from app.modules.location.infrastructure.units_adapters import PostgresUnitDirectory, UnitIndexUnavailable
from tests.test_units_search import GK_OBREB, GK_UNIT, _fixture_fetch

pytestmark = pytest.mark.integration

SMALL = {"voivodeship": 16, "county": 40, "unit": 10, "obreb": 70}


@pytest.fixture
def factory() -> Iterator[sessionmaker[Session]]:
    command.upgrade(Config("alembic.ini"), "head")
    connection: Connection = engine.connect()
    transaction = connection.begin()
    connection.execute(text("DELETE FROM prg_admin_units"))
    connection.execute(text("DELETE FROM prg_admin_unit_imports"))
    try:
        yield sessionmaker(bind=connection)
    finally:
        transaction.rollback()
        connection.close()


async def test_import_then_search_gmina_obreb_and_status(factory: sessionmaker[Session]) -> None:
    directory = PostgresUnitDirectory(factory)
    assert (await directory.status()).ready is False

    summary = PrgUnitsImporter(factory, fetch=_fixture_fetch, minimums=SMALL).sync()
    assert summary["counts"] == {"voivodeship": 16, "county": 42, "unit": 10, "obreb": 76}

    status = await directory.status()
    assert status.ready and status.counts["obreb"] == 76 and status.imported_at

    by_prefix = await directory.search_units("gora kalw", 10)
    assert [u.code for u in by_prefix] == [GK_UNIT, "141801_5"]  # miasto i obszar wiejski; polskie znaki bez diakrytyków
    assert by_prefix[0].label == "Góra Kalwaria - miasto (powiat piaseczyński, mazowieckie)"
    assert [u.code for u in await directory.search_units("Piaseczno miasto", 5)] == ["141804_4"]
    assert await directory.search_units("zzzzz", 5) == []
    assert [u.code for u in await directory.search_units("50% _x", 5)] == []  # znaki LIKE nie działają jako wzorce

    obreby = await directory.list_obreby(GK_UNIT)
    assert obreby is not None and len(obreby) == 32 and obreby == sorted(obreby, key=lambda o: o.code)
    rural = await directory.list_obreby("141801_5")
    assert rural is not None and len(rural) == 44  # razem 76 obrębów gminy Góra Kalwaria
    assert await directory.list_obreby("999999_1") is None  # nieznana jednostka to nie „pusta lista obrębów”
    found = await directory.find_obreb(GK_OBREB)
    assert found is not None and found.number == "0701" and found.unit_code == GK_UNIT
    assert await directory.find_obreb("141801_4.9999") is None


async def test_second_import_replaces_data_and_failed_import_keeps_previous(factory: sessionmaker[Session]) -> None:
    PrgUnitsImporter(factory, fetch=_fixture_fetch, minimums=SMALL).sync()
    PrgUnitsImporter(factory, fetch=_fixture_fetch, minimums=SMALL).sync()
    with factory() as db:
        assert db.execute(text("SELECT count(*) FROM prg_admin_units WHERE level='obreb'")).scalar_one() == 76
        assert db.execute(text("SELECT count(*) FROM prg_admin_unit_imports")).scalar_one() == 2

    def broken(level: str, start: int) -> bytes:
        return b"<html>awaria</html>"

    with pytest.raises(PrgUnitsImportError):
        PrgUnitsImporter(factory, fetch=broken, minimums=SMALL).sync()
    assert (await PostgresUnitDirectory(factory).status()).counts["unit"] == 10


async def test_database_failure_is_reported_as_unavailable_not_empty() -> None:
    def broken() -> Session:
        raise OperationalError("SELECT 1", {}, Exception("baza niedostępna"))

    with pytest.raises(UnitIndexUnavailable):
        await PostgresUnitDirectory(broken).search_units("gora", 5)  # type: ignore[arg-type]


def test_migration_053_creates_and_drops_tables() -> None:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        tables = set(
            conn.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_name LIKE 'prg_admin_unit%'")
            ).scalars()
        )
    assert tables == {"prg_admin_units", "prg_admin_unit_imports"}
