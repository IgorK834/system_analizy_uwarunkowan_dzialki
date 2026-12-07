"""Indeks aktów MPZP: eksploatacja cykliczna (MP-06, przyrost 2, ADR-037 aneks „Przyrost 2”).

``mpzp_index_acts`` — liczniki kolejnych nieudanych odczytów dokumentu i stan „niezweryfikowana od …” (decyzja właściciela
pkt 11) oraz dzierżawa aktu (``lease_owner``/``lease_expires_at``); ``mpzp_index_queue`` — dzierżawa wpisu kolejki, żeby
równoległe ``drain-queue``/``recheck`` nie brały tego samego aktu; ``mpzp_index_versions.skipped_symbols`` — symbole odkryte
w akcie i pominięte w indeksie (fragmenty symboli złożonych) z powodem; ``mpzp_index_values.carried_from_value_id`` —
odnośnik do decyzji źródłowej, gdy przegląd przeszedł na nową wersję aktu.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "048_mpzp_index_ops"
down_revision = "047_mpzp_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mpzp_index_acts", sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("mpzp_index_acts", sa.Column("last_failure_at", sa.DateTime(timezone=True)))
    op.add_column("mpzp_index_acts", sa.Column("last_failure_error", sa.String(200)))
    op.add_column("mpzp_index_acts", sa.Column("unverified_since", sa.DateTime(timezone=True)))
    op.add_column("mpzp_index_acts", sa.Column("lease_owner", sa.String(80)))
    op.add_column("mpzp_index_acts", sa.Column("lease_expires_at", sa.DateTime(timezone=True)))

    op.add_column("mpzp_index_queue", sa.Column("lease_owner", sa.String(80)))
    op.add_column("mpzp_index_queue", sa.Column("lease_expires_at", sa.DateTime(timezone=True)))

    op.add_column(
        "mpzp_index_versions", sa.Column("skipped_symbols", postgresql.JSONB(), nullable=False, server_default="[]")
    )

    op.add_column(
        "mpzp_index_values",
        sa.Column(
            "carried_from_value_id",
            sa.BigInteger(),
            sa.ForeignKey("mpzp_index_values.id", ondelete="SET NULL"),
        ),
    )
    op.create_index(
        "ix_mpzp_index_values_carried_from",
        "mpzp_index_values",
        ["carried_from_value_id"],
        postgresql_where=sa.text("carried_from_value_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_mpzp_index_values_carried_from", table_name="mpzp_index_values")
    op.drop_column("mpzp_index_values", "carried_from_value_id")
    op.drop_column("mpzp_index_versions", "skipped_symbols")
    op.drop_column("mpzp_index_queue", "lease_expires_at")
    op.drop_column("mpzp_index_queue", "lease_owner")
    op.drop_column("mpzp_index_acts", "lease_expires_at")
    op.drop_column("mpzp_index_acts", "lease_owner")
    op.drop_column("mpzp_index_acts", "unverified_since")
    op.drop_column("mpzp_index_acts", "last_failure_error")
    op.drop_column("mpzp_index_acts", "last_failure_at")
    op.drop_column("mpzp_index_acts", "consecutive_failures")
