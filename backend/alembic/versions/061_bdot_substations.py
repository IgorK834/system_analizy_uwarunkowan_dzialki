"""Podstacje elektroenergetyczne BDOT10k (``OT_KUPG_A``/``OT_KUPG_P``) w tabeli ``bdot_network_features`` (#313, ADR-071).

Zmiana jest ograniczona do ograniczenia ``ck_bdot_network_class``: klasy ``OT_KUPG_A`` (poligony) i ``OT_KUPG_P`` (punkty) kompleksu
przemysłowo-gospodarczego dołączają do dotychczasowych; importowany jest wyłącznie rodzaj *podstacja elektroenergetyczna*. Dotychczasowe
wydania nie mają klucza ``substations`` w ``class_stats`` (sekcja linii energetycznych zgłasza wtedy ``no_coverage`` z kodem
``SUBSTATIONS_NOT_IMPORTED``, nie „brak podstacji”); ponowny import tej samej paczki uzupełnia wydanie w miejscu.
Rollback usuwa wiersze podstacji i przywraca poprzednie ograniczenie.
"""

from alembic import op

revision = "061_bdot_substations"
down_revision = "060_bdot_cemeteries"
branch_labels = None
depends_on = None

_OLD = "class_code IN ('OT_SKRP_L', 'OT_OIKM_P', 'OT_KUSC_A')"
_NEW = "class_code IN ('OT_SKRP_L', 'OT_OIKM_P', 'OT_KUSC_A', 'OT_KUPG_A', 'OT_KUPG_P')"


def upgrade() -> None:
    op.drop_constraint("ck_bdot_network_class", "bdot_network_features", type_="check")
    op.create_check_constraint("ck_bdot_network_class", "bdot_network_features", _NEW)


def downgrade() -> None:
    op.execute("DELETE FROM bdot_network_features WHERE class_code IN ('OT_KUPG_A', 'OT_KUPG_P')")
    op.execute("UPDATE bdot_releases SET class_stats = class_stats - 'substations' WHERE class_stats ? 'substations'")
    op.drop_constraint("ck_bdot_network_class", "bdot_network_features", type_="check")
    op.create_check_constraint("ck_bdot_network_class", "bdot_network_features", _OLD)
