"""Wspólne liczniki limitera zapytań (#339, ADR-041).

Tabela ``UNLOGGED`` (bez WAL; po awarii bazy liczniki startują od zera): jeden wiersz na parę (polityka, klient) z
początkiem okna stałego i licznikiem. Aktualizacja to jedno atomowe ``INSERT … ON CONFLICT DO UPDATE``
(``app/core/rate_limit_store.py``). Tabela nie ma modelu ORM — jest wyłącznie magazynem limitera.
"""

from alembic import op

revision = "050_rate_limit_counters"
down_revision = "049_report_basemap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE UNLOGGED TABLE rate_limit_counters (
            policy varchar(160) NOT NULL,
            client_key varchar(80) NOT NULL,
            window_start timestamptz NOT NULL,
            hits integer NOT NULL,
            PRIMARY KEY (policy, client_key)
        )
        """
    )
    op.execute("CREATE INDEX ix_rate_limit_counters_window_start ON rate_limit_counters (window_start)")


def downgrade() -> None:
    op.execute("DROP TABLE rate_limit_counters")
