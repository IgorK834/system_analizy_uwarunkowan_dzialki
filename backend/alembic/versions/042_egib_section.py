"""Snapshot nieosobowych danych ewidencyjnych EGiB analizy (AU-212)."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "042_egib_section"
down_revision = "041_area_analysis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analyses", sa.Column("egib", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("analyses", "egib")
