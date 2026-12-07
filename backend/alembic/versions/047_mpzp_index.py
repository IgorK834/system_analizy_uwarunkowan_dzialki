"""Indeks offline aktów MPZP z wersjonowaniem i kolejką przeglądu (MP-06, ADR-037).

``mpzp_index_acts`` — akt (klucz = ``bounded_act_identifier``, TERYT); ``mpzp_index_versions`` — wersja odczytu (skrót dokumentu,
daty z RU, ``dokumentZmieniajacy``, wersja parsera; w danym momencie najwyżej jedna ``active`` na akt); ``mpzp_index_zones`` —
strefy wersji (``zone_payload`` = wynik parsera strefy bez parametrów) z migawką kontraktu stanu parametrów; ``mpzp_index_values`` — wartości z dowodem (strona, cytat, zakres znaków)
i statusem przeglądu; ``mpzp_index_review_events`` — dziennik decyzji (kto, kiedy, dlaczego); ``mpzp_index_queue`` — kolejka
indeksowania aktów spoza indeksu (zliczana wg ruchu).
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "047_mpzp_index"
down_revision = "046_bdot_network"
branch_labels = None
depends_on = None

_REVIEW = "('auto', 'auto_agreed', 'needs_review', 'reviewed', 'rejected')"


def upgrade() -> None:
    op.create_table(
        "mpzp_index_acts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("act_key", sa.String(200), nullable=False),
        sa.Column("teryt", sa.String(7)),
        sa.Column("ru_identifier", sa.String(200)),
        sa.Column("kimpzp_identifier", sa.String(200)),
        sa.Column("title", sa.Text()),
        sa.Column("document_url", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_checked_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("act_key", name="uq_mpzp_index_acts_act_key"),
    )
    op.create_index("ix_mpzp_index_acts_teryt", "mpzp_index_acts", ["teryt"])

    op.create_table(
        "mpzp_index_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("act_id", sa.Integer(), sa.ForeignKey("mpzp_index_acts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_sha256", sa.String(64), nullable=False),
        sa.Column("version_fingerprint", sa.String(64), nullable=False),
        sa.Column("document_url", sa.Text(), nullable=False),
        sa.Column("media_type", sa.String(128)),
        sa.Column("extraction_method", sa.String(24)),
        sa.Column("parser_mode", sa.String(16), nullable=False),
        sa.Column("parser_version", sa.String(64), nullable=False),
        sa.Column("parse_status", sa.String(16), nullable=False),
        sa.Column("parse_warnings", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("result_payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("ru_dates", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("amending_documents", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("invalidated_at", sa.DateTime(timezone=True)),
        sa.Column("invalidation_reason", sa.String(40)),
        sa.Column("zone_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("value_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="batch"),
        sa.UniqueConstraint("act_id", "version_fingerprint", name="uq_mpzp_index_versions_fingerprint"),
        sa.CheckConstraint("status IN ('active', 'superseded', 'invalidated')", name="ck_mpzp_index_versions_status"),
    )
    op.create_index(
        "uq_mpzp_index_versions_one_active",
        "mpzp_index_versions",
        ["act_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "mpzp_index_zones",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.Integer(), sa.ForeignKey("mpzp_index_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("zone_symbol", sa.String(64), nullable=False),
        sa.Column("zone_payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("parameter_statuses", postgresql.JSONB()),
        sa.UniqueConstraint("version_id", "zone_symbol", name="uq_mpzp_index_zones_symbol"),
    )

    op.create_table(
        "mpzp_index_values",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("zone_id", sa.Integer(), sa.ForeignKey("mpzp_index_zones.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("parameter_name", sa.String(64), nullable=False),
        sa.Column("value_number", sa.Float()),
        sa.Column("value_text", sa.Text()),
        sa.Column("unit", sa.String(32)),
        sa.Column("raw_value", sa.Text()),
        sa.Column("conditions", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("value_kind", sa.String(16), nullable=False, server_default="unconditional"),
        sa.Column("contract_status", sa.String(24)),
        sa.Column("page_number", sa.Integer()),
        sa.Column("quote", sa.Text()),
        sa.Column("char_start", sa.Integer()),
        sa.Column("char_end", sa.Integer()),
        sa.Column("block_id", sa.String(64)),
        sa.Column("scope_kind", sa.String(24)),
        sa.Column("confidence", sa.Float()),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("review_status", sa.String(16), nullable=False),
        sa.Column("review_flags", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("reviewed_by", sa.String(64)),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_reason", sa.Text()),
        sa.Column("correction", postgresql.JSONB()),
        sa.UniqueConstraint("zone_id", "ordinal", name="uq_mpzp_index_values_ordinal"),
        sa.CheckConstraint(f"review_status IN {_REVIEW}", name="ck_mpzp_index_values_review_status"),
    )
    op.create_index("ix_mpzp_index_values_review", "mpzp_index_values", ["review_status"])

    op.create_table(
        "mpzp_index_review_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("value_id", sa.BigInteger(), sa.ForeignKey("mpzp_index_values.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actor", sa.String(64), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("from_status", sa.String(16), nullable=False),
        sa.Column("to_status", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("correction", postgresql.JSONB()),
        sa.CheckConstraint(f"to_status IN {_REVIEW}", name="ck_mpzp_index_review_events_to_status"),
    )
    op.create_index("ix_mpzp_index_review_events_value", "mpzp_index_review_events", ["value_id", "at"])

    op.create_table(
        "mpzp_index_queue",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("act_key", sa.String(200), nullable=False),
        sa.Column("teryt", sa.String(7)),
        sa.Column("spec", postgresql.JSONB(), nullable=False),
        sa.Column("reason", sa.String(24), nullable=False),
        sa.Column("state", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("request_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(200)),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_requested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("state IN ('pending', 'done', 'failed')", name="ck_mpzp_index_queue_state"),
    )
    op.create_index(
        "uq_mpzp_index_queue_pending",
        "mpzp_index_queue",
        ["act_key"],
        unique=True,
        postgresql_where=sa.text("state = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_mpzp_index_queue_pending", table_name="mpzp_index_queue")
    op.drop_table("mpzp_index_queue")
    op.drop_index("ix_mpzp_index_review_events_value", table_name="mpzp_index_review_events")
    op.drop_table("mpzp_index_review_events")
    op.drop_index("ix_mpzp_index_values_review", table_name="mpzp_index_values")
    op.drop_table("mpzp_index_values")
    op.drop_table("mpzp_index_zones")
    op.drop_index("uq_mpzp_index_versions_one_active", table_name="mpzp_index_versions")
    op.drop_table("mpzp_index_versions")
    op.drop_index("ix_mpzp_index_acts_teryt", table_name="mpzp_index_acts")
    op.drop_table("mpzp_index_acts")
