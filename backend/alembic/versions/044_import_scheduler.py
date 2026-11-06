"""Harmonogram importu krajowego (BK-806): partycje źródło+TERYT, manifesty wydań i pamięć alertów.

Trwała kolejka w PostgreSQL (bez zewnętrznej kolejki, ADR-033): ``import_partitions`` niesie dzierżawę, checkpoint, licznik
niepowodzeń i termin następnej próby; ``import_release_manifests`` zapisuje atomowo wydanie (z rzeczywistym pokryciem) i pozwala
wycofać aktywne wskazanie bez kasowania historii; ``import_alert_state`` deduplikuje alerty (tylko zmiana stanu/progu).
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "044_import_scheduler"
down_revision = "043_optional_contexts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "import_partitions",
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("teryt", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="idle"),
        sa.Column("lease_owner", sa.String(128)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("checkpoint", postgresql.JSONB()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("last_error_code", sa.String(96)),
        sa.Column("content_sha256", sa.String(64)),
        sa.Column("item_count", sa.Integer()),
        sa.Column("bytes_downloaded", sa.BigInteger()),
        sa.Column("failed_runs_total", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("source", "teryt", name="pk_import_partitions"),
        sa.CheckConstraint(
            "status IN ('idle', 'running', 'succeeded', 'failed', 'blocked')", name="ck_import_partitions_status"
        ),
    )
    op.create_index("ix_import_partitions_source_status", "import_partitions", ["source", "status"])
    op.create_table(
        "import_release_manifests",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("complete", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("expected_partitions", sa.Integer(), nullable=False),
        sa.Column("succeeded_partitions", sa.Integer(), nullable=False),
        sa.Column("coverage_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("partitions", postgresql.JSONB(), nullable=False),
        sa.Column("manifest_sha256", sa.String(64), nullable=False),
        sa.Column("previous_manifest_id", sa.Integer()),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("stage IN ('pilot', 'region', 'national')", name="ck_import_release_manifests_stage"),
        sa.CheckConstraint(
            "status IN ('active', 'superseded', 'partial', 'rolled_back')", name="ck_import_release_manifests_status"
        ),
        sa.CheckConstraint("NOT is_active OR complete", name="ck_import_release_manifests_active_complete"),
    )
    op.create_index(
        "uq_import_release_manifests_active", "import_release_manifests", ["source"], unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_table(
        "import_alert_state",
        sa.Column("alert_key", sa.String(160), primary_key=True),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_emitted_at", sa.DateTime(timezone=True)),
        sa.Column("emit_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_value", postgresql.JSONB()),
    )


def downgrade() -> None:
    op.drop_table("import_alert_state")
    op.drop_index("uq_import_release_manifests_active", table_name="import_release_manifests")
    op.drop_table("import_release_manifests")
    op.drop_index("ix_import_partitions_source_status", table_name="import_partitions")
    op.drop_table("import_partitions")
