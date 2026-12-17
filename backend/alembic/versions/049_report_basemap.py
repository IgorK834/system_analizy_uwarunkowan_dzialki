"""Podkład ortofoto map raportu zapisany z analizą (#334, ADR-039, decyzja właściciela D-01).

``analyses.report_basemap_png`` — PNG w EPSG:2180 zszyty z kafli WMTS przy zapisie analizy; jego SHA-256, zasięg, zoom,
licencja, atrybucja i data pobrania są w ``report_map_snapshot.render_config.basemap``. Kolumna jest nullable: wiersze
sprzed migracji i analizy bez pobranego podkładu mają NULL, a raport opisuje wtedy brak podkładu wprost.
"""

from alembic import op
import sqlalchemy as sa

revision = "049_report_basemap"
down_revision = "048_mpzp_index_ops"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analyses", sa.Column("report_basemap_png", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column("analyses", "report_basemap_png")
