"""Migracja 048: kolumny eksploatacji indeksu aktów MPZP (MP-06, przyrost 2) — cykl up/down, domyślne wartości i odnośnik do decyzji źródłowej."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.db.session import SessionLocal, engine

pytestmark = pytest.mark.integration

NEW_COLUMNS = {
    "mpzp_index_acts": {"consecutive_failures", "last_failure_at", "last_failure_error", "unverified_since", "lease_owner", "lease_expires_at"},
    "mpzp_index_queue": {"lease_owner", "lease_expires_at"},
    "mpzp_index_versions": {"skipped_symbols"},
    "mpzp_index_values": {"carried_from_value_id"},
}


def columns(table: str) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(table)}


def test_upgrade_downgrade_and_single_head() -> None:
    cfg = Config("alembic.ini")
    script = ScriptDirectory.from_config(cfg)
    assert len(script.get_heads()) == 1
    assert script.get_revision("048_mpzp_index_ops").down_revision == "047_mpzp_index"
    command.upgrade(cfg, "head")
    for table, names in NEW_COLUMNS.items():
        assert names <= columns(table)
    command.downgrade(cfg, "047_mpzp_index")
    for table, names in NEW_COLUMNS.items():
        assert not names & columns(table)
    command.upgrade(cfg, "head")
    for table, names in NEW_COLUMNS.items():
        assert names <= columns(table)


def test_defaults_and_deleting_the_source_decision_keeps_the_carried_value() -> None:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    key = "migration-048-act"
    with SessionLocal() as db:
        db.execute(text("DELETE FROM mpzp_index_acts WHERE act_key = :k"), {"k": key})
        act_id = db.execute(
            text("INSERT INTO mpzp_index_acts (act_key, document_url) VALUES (:k, 'https://x') RETURNING id"), {"k": key}
        ).scalar_one()
        assert db.execute(text("SELECT consecutive_failures, unverified_since FROM mpzp_index_acts WHERE id = :i"), {"i": act_id}).one() == (0, None)
        version_id = db.execute(
            text(
                "INSERT INTO mpzp_index_versions (act_id, document_sha256, version_fingerprint, document_url, parser_mode, parser_version, "
                "parse_status, status) VALUES (:a, :s, 'f1', 'https://x', 'v3', 'p', 'complete', 'active') RETURNING id"
            ),
            {"a": act_id, "s": "0" * 64},
        ).scalar_one()
        assert db.execute(text("SELECT skipped_symbols FROM mpzp_index_versions WHERE id = :i"), {"i": version_id}).scalar_one() == []
        zone_id = db.execute(
            text("INSERT INTO mpzp_index_zones (version_id, zone_symbol) VALUES (:v, '1MN') RETURNING id"), {"v": version_id}
        ).scalar_one()

        def value(ordinal: int, carried: int | None) -> int:
            return int(
                db.execute(
                    text(
                        "INSERT INTO mpzp_index_values (zone_id, ordinal, parameter_name, payload, review_status, carried_from_value_id) "
                        "VALUES (:z, :o, 'max_floors', '{}', 'reviewed', :c) RETURNING id"
                    ),
                    {"z": zone_id, "o": ordinal, "c": carried},
                ).scalar_one()
            )

        source = value(0, None)
        carried = value(1, source)
        db.commit()
        db.execute(text("DELETE FROM mpzp_index_values WHERE id = :i"), {"i": source})
        db.commit()
        assert db.execute(text("SELECT carried_from_value_id FROM mpzp_index_values WHERE id = :i"), {"i": carried}).scalar_one() is None
        db.execute(text("DELETE FROM mpzp_index_acts WHERE act_key = :k"), {"k": key})
        db.commit()
