"""Migracja 047: tabele indeksu aktów MPZP (MP-06) — jedna głowa, cykl up/down, jedna aktywna wersja i jeden oczekujący wpis kolejki."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.session import SessionLocal, engine

pytestmark = pytest.mark.integration
TABLES = {
    "mpzp_index_acts",
    "mpzp_index_versions",
    "mpzp_index_zones",
    "mpzp_index_values",
    "mpzp_index_review_events",
    "mpzp_index_queue",
}


def test_upgrade_downgrade_and_single_head() -> None:
    cfg = Config("alembic.ini")
    script = ScriptDirectory.from_config(cfg)
    assert len(script.get_heads()) == 1
    assert script.get_revision("047_mpzp_index").down_revision == "046_bdot_network"
    command.upgrade(cfg, "head")
    assert TABLES <= set(inspect(engine).get_table_names())
    command.downgrade(cfg, "046_bdot_network")
    assert not TABLES & set(inspect(engine).get_table_names())
    command.upgrade(cfg, "head")
    assert TABLES <= set(inspect(engine).get_table_names())


def test_database_allows_one_active_version_per_act_and_one_pending_queue_entry() -> None:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    key = "migration-047-act"
    with SessionLocal() as db:
        db.execute(text("DELETE FROM mpzp_index_acts WHERE act_key = :k"), {"k": key})
        db.execute(text("DELETE FROM mpzp_index_queue WHERE act_key = :k"), {"k": key})
        act_id = db.execute(
            text("INSERT INTO mpzp_index_acts (act_key, document_url) VALUES (:k, 'https://x') RETURNING id"), {"k": key}
        ).scalar_one()

        def version(fingerprint: str) -> None:
            db.execute(
                text(
                    "INSERT INTO mpzp_index_versions (act_id, document_sha256, version_fingerprint, document_url, parser_mode, "
                    "parser_version, parse_status, status) VALUES (:a, :s, :f, 'https://x', 'v3', 'p', 'complete', 'active')"
                ),
                {"a": act_id, "s": "0" * 64, "f": fingerprint},
            )

        version("f1")
        db.commit()
        with pytest.raises(IntegrityError):
            version("f2")
            db.commit()
        db.rollback()
        for _ in range(2):
            try:
                db.execute(
                    text("INSERT INTO mpzp_index_queue (act_key, spec, reason) VALUES (:k, '{}', 'not_in_index')"), {"k": key}
                )
                db.commit()
            except IntegrityError:
                db.rollback()
                break
        else:  # pragma: no cover - drugi pending musi być odrzucony
            pytest.fail("drugi oczekujący wpis kolejki tego samego aktu został przyjęty")
        db.execute(text("DELETE FROM mpzp_index_acts WHERE act_key = :k"), {"k": key})
        db.execute(text("DELETE FROM mpzp_index_queue WHERE act_key = :k"), {"k": key})
        db.commit()
