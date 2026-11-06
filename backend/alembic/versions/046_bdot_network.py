"""Ścieżki piesze (OT_SKRP_L) i przystanki (OT_OIKM_P) BDOT10k per wydanie powiatu (BK-803).

Dotychczasowe wydania (``…-v3``) nie mają tych klas: ponowny import tej samej paczki daje wydanie ``…-v4`` z obiektami sieci i je
aktywuje (poprzednie zostaje w historii). Do czasu ponownego importu dostępność nie liczy przystanków i jawnie o tym mówi.
"""

from alembic import op
from geoalchemy2 import Geometry
import sqlalchemy as sa

revision = "046_bdot_network"
down_revision = "045_building_permits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bdot_network_features",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("data_release_id", sa.Integer(), sa.ForeignKey("data_releases.id"), nullable=False),
        sa.Column("class_code", sa.String(16), nullable=False),
        sa.Column("local_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(80), nullable=False),
        sa.Column("position", sa.String(80)),
        sa.Column("existence_category", sa.String(40)),
        sa.Column("feature_version_at", sa.DateTime(timezone=True)),
        sa.Column("geometry", Geometry("GEOMETRY", srid=2180, spatial_index=False), nullable=False),
        sa.UniqueConstraint("data_release_id", "class_code", "local_id", name="uq_bdot_network_release_class_local_id"),
        sa.CheckConstraint("class_code IN ('OT_SKRP_L', 'OT_OIKM_P')", name="ck_bdot_network_class"),
        sa.CheckConstraint("NOT ST_IsEmpty(geometry) AND ST_IsValid(geometry)", name="ck_bdot_network_geometry"),
    )
    op.create_index("ix_bdot_network_geometry_gist", "bdot_network_features", ["geometry"], postgresql_using="gist")
    op.create_index("ix_bdot_network_release_class", "bdot_network_features", ["data_release_id", "class_code"])


def downgrade() -> None:
    op.drop_index("ix_bdot_network_release_class", table_name="bdot_network_features")
    op.drop_index("ix_bdot_network_geometry_gist", table_name="bdot_network_features")
    op.drop_table("bdot_network_features")
