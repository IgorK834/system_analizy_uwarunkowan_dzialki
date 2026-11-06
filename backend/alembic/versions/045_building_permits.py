"""Pozwolenia na budowę z plików zbiorczych GUNB RWDZ (BK-804): partycje importu i rekordy dokument × działka.

``permit_partitions`` opisuje każdy zaimportowany plik (województwo albo plik zgłoszeń): SHA-256 i nagłówki HTTP źródła,
liczności, odrzucenia i wersję parsera — z tego liczone są pokrycie i data stanu w wyniku analizy. ``building_permits``
niesie wyłącznie pola nieosobowe z listy dozwolonej (bez inwestora, projektanta i tekstu wolnego). Wymiana partycji jest
jedną transakcją (usuń + wstaw), więc czytelnik widzi starą albo nową wersję pliku, nigdy połowę.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "045_building_permits"
down_revision = "044_import_scheduler"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "permit_partitions",
        sa.Column("partition_key", sa.String(16), primary_key=True),
        sa.Column("document_kind", sa.String(16), nullable=False),
        sa.Column("source_file", sa.String(96), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("source_last_modified", sa.DateTime(timezone=True)),
        sa.Column("source_etag", sa.String(128)),
        sa.Column("source_bytes", sa.BigInteger(), nullable=False),
        sa.Column("rows_read", sa.Integer(), nullable=False),
        sa.Column("rows_kept", sa.Integer(), nullable=False),
        sa.Column("rows_stored", sa.Integer(), nullable=False),
        sa.Column("duplicates", sa.Integer(), nullable=False),
        sa.Column("rejected", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("unknown_vocabulary", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("parser_version", sa.String(32), nullable=False),
        sa.Column("data_as_of", sa.Date()),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("document_kind IN ('decision', 'notification')", name="ck_permit_partitions_kind"),
    )
    op.create_table(
        "building_permits",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "partition_key", sa.String(16), sa.ForeignKey("permit_partitions.partition_key", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("permit_id", sa.String(96), nullable=False),
        sa.Column("office_number", sa.String(96)),
        sa.Column("authority", sa.String(160), nullable=False),
        sa.Column("document_kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("filed_date", sa.Date()),
        sa.Column("decision_date", sa.Date()),
        sa.Column("decision_number", sa.String(96)),
        sa.Column("parcel_identifier", sa.String(64), nullable=False),
        sa.Column("category", sa.String(8)),
        sa.Column("project_type", sa.String(80)),
        sa.Column("scope", sa.String(80)),
        sa.Column("volume_m3", sa.Numeric(14, 2)),
        sa.CheckConstraint("document_kind IN ('decision', 'notification')", name="ck_building_permits_kind"),
        sa.CheckConstraint("status IN ('registered', 'no_objection', 'objection')", name="ck_building_permits_status"),
    )
    op.create_index("ix_building_permits_parcel", "building_permits", ["parcel_identifier"])
    op.create_index(
        "uq_building_permits_document_parcel", "building_permits", ["partition_key", "permit_id", "parcel_identifier"], unique=True
    )


def downgrade() -> None:
    op.drop_index("uq_building_permits_document_parcel", table_name="building_permits")
    op.drop_index("ix_building_permits_parcel", table_name="building_permits")
    op.drop_table("building_permits")
    op.drop_table("permit_partitions")
