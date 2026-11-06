"""Snapshot opcjonalnych kontekstów P2 analizy: rynek (RCN), dostępność, pozwolenia, dodatkowe uwarunkowania (BK-802…BK-805)."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "043_optional_contexts"
down_revision = "042_egib_section"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analyses", sa.Column("optional_contexts", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("analyses", "optional_contexts")
