"""Skład terenu złożonego z działek albo wielokąta i dłuższy klucz tożsamości (AU-211)."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "041_area_analysis"
down_revision = "040_bdot_powerlines"
branch_labels = None
depends_on = None

# ``MULTI-``/``POLY-`` + SHA-256 w zapisie szesnastkowym (64 znaki) mieści się w 80 znakach; ULDK ma do 50.
_NEW_LENGTH = 80
_OLD_LENGTH = 50


def upgrade() -> None:
    op.add_column("analyses", sa.Column("area_composition", postgresql.JSONB(), nullable=True))
    op.alter_column(
        "parcels",
        "parcel_identifier",
        existing_type=sa.String(_OLD_LENGTH),
        type_=sa.String(_NEW_LENGTH),
        existing_nullable=False,
    )


def downgrade() -> None:
    # Skrócenie klucza przycięłoby tożsamość terenów — odmawiamy, zamiast po cichu uciąć identyfikatory.
    longer = op.get_bind().execute(
        sa.text("SELECT count(*) FROM parcels WHERE length(parcel_identifier) > :limit"), {"limit": _OLD_LENGTH}
    ).scalar_one()
    if longer:
        raise RuntimeError(
            f"{longer} identyfikatorów w parcels ma więcej niż {_OLD_LENGTH} znaków (tereny MULTI-/POLY-): usuń ich "
            "analizy przed cofnięciem migracji 041."
        )
    op.alter_column(
        "parcels",
        "parcel_identifier",
        existing_type=sa.String(_NEW_LENGTH),
        type_=sa.String(_OLD_LENGTH),
        existing_nullable=False,
    )
    op.drop_column("analyses", "area_composition")
