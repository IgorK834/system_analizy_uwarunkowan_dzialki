"""Poszerzenie ``analyses.result_contract_version`` z 256 do 512 znaków (#320, ADR-067).

``RESULT_CONTRACT_VERSION`` urósł do 228 znaków po dołożeniu składnika ``geology`` (limit kolumny 256 z zapasem 32 znaków
przestał wystarczać; przekroczenie daje 503 ``PERSISTENCE_FAILED`` dopiero na żywo — patrz 035/036). Poszerzenie
``VARCHAR`` w PostgreSQL nie przepisuje tabeli i niczego nie uzupełnia wstecz. Rollback przycina wartości do 256 znaków
(starsze zapisy mają krótsze kontrakty; przycięty kontrakt i tak nie zgadzałby się z żadnym bieżącym, więc cache go pominie).
"""

import sqlalchemy as sa
from alembic import op

revision = "058_contract_version_512"
down_revision = "057_public_api"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "analyses",
        "result_contract_version",
        existing_type=sa.String(length=256),
        type_=sa.String(length=512),
        existing_nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        "analyses",
        "result_contract_version",
        existing_type=sa.String(length=512),
        type_=sa.String(length=256),
        existing_nullable=True,
        postgresql_using="left(result_contract_version, 256)",
    )
