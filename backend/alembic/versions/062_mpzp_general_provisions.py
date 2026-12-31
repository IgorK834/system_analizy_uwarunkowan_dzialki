"""Snapshot przepisów ogólnych planu (parser MPZP 3.17).

Revision ID: 062_mpzp_general_provisions
Revises: 061_bdot_substations
Create Date: 2026-12-31

``analyses.mpzp_general_provisions`` przechowuje ``AnalyzeResponse.mpzp_general_provisions``: listę per akt z zapisami
dotyczącymi całego planu (osobno od parametrów stref). Kolumna jest nullable i nie jest uzupełniana wstecz: ``NULL``
oznacza brak zapisów (także analizę sprzed zmiany i tryb ``legacy``). Rollback usuwa kolumnę.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "062_mpzp_general_provisions"
down_revision: Union[str, None] = "061_bdot_substations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "analyses",
        sa.Column("mpzp_general_provisions", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("analyses", "mpzp_general_provisions")
