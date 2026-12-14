"""Migracja 049: kolumna ``analyses.report_basemap_png`` (podkład map raportu, #334) — cykl up/down i pojedyncza głowa."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from app.db.session import engine

pytestmark = pytest.mark.integration


def _columns() -> dict[str, object]:
    return {column["name"]: column for column in inspect(engine).get_columns("analyses")}


def test_upgrade_downgrade_cycle_adds_nullable_basemap_column() -> None:
    cfg = Config("alembic.ini")
    script = ScriptDirectory.from_config(cfg)
    assert len(script.get_heads()) == 1
    assert script.get_revision("049_report_basemap").down_revision == "048_mpzp_index_ops"
    command.upgrade(cfg, "head")
    column = _columns()["report_basemap_png"]
    assert column["nullable"] is True  # stare analizy nie mają podkładu; raport pokazuje jawny brak
    command.downgrade(cfg, "048_mpzp_index_ops")
    assert "report_basemap_png" not in _columns()
    command.upgrade(cfg, "head")
    assert "report_basemap_png" in _columns()
