"""Cmentarze BDOT10k (``OT_KUSC_A``) w tabeli ``bdot_network_features`` (#322, ADR-069).

Zmiana jest ograniczona do ograniczenia ``ck_bdot_network_class``: klasa ``OT_KUSC_A`` (kompleks sakralny, importowane tylko cmentarze
dla ludzi) dołącza do ``OT_SKRP_L`` i ``OT_OIKM_P``. Dotychczasowe wydania nie mają tej klasy w ``class_stats`` (sekcja strefy
ochronne zgłasza ``unknown``/brak klasy, nie „brak cmentarzy”); ponowny import tej samej paczki uzupełnia wydanie w miejscu.
Rollback usuwa wiersze cmentarzy i przywraca poprzednie ograniczenie.
"""

from alembic import op

revision = "060_bdot_cemeteries"
down_revision = "059_watch_parcels"
branch_labels = None
depends_on = None

_OLD = "class_code IN ('OT_SKRP_L', 'OT_OIKM_P')"
_NEW = "class_code IN ('OT_SKRP_L', 'OT_OIKM_P', 'OT_KUSC_A')"


def upgrade() -> None:
    op.drop_constraint("ck_bdot_network_class", "bdot_network_features", type_="check")
    op.create_check_constraint("ck_bdot_network_class", "bdot_network_features", _NEW)


def downgrade() -> None:
    op.execute("DELETE FROM bdot_network_features WHERE class_code = 'OT_KUSC_A'")
    op.execute("UPDATE bdot_releases SET class_stats = class_stats - 'cemeteries' WHERE class_stats ? 'cemeteries'")
    op.drop_constraint("ck_bdot_network_class", "bdot_network_features", type_="check")
    op.create_check_constraint("ck_bdot_network_class", "bdot_network_features", _OLD)
