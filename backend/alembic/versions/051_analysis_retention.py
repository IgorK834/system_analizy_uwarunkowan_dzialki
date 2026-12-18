"""Retencja analiz (#342, ADR-042): ostatni dostęp i znaczniki wygaśnięcia.

``analyses.last_accessed_at`` — kiedy ktoś ostatnio odczytał wynik (raport, załącznik, pakiet audytowy, eksport,
wydanie linków, wznowienie); aktualizowany co najwyżej raz na dobę na analizę (``app/services/analysis_retention.py``).
NULL = nikt nie odczytał po zapisie, więc retencja liczy od ``analyzed_at``.

``analysis_tombstones`` — po jednym wierszu na usuniętą analizę (tylko identyfikator, czas i powód, bez treści),
żeby odpowiedź 404 mogła powiedzieć „wygasła” zamiast „nie istnieje”.
"""

from alembic import op

revision = "051_analysis_retention"
down_revision = "050_rate_limit_counters"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE analyses ADD COLUMN last_accessed_at timestamptz")
    op.execute("CREATE INDEX ix_analyses_last_accessed_at ON analyses (last_accessed_at)")
    op.execute("CREATE INDEX ix_analyses_analyzed_at ON analyses (analyzed_at)")
    op.execute(
        """
        CREATE TABLE analysis_tombstones (
            analysis_id bigint PRIMARY KEY,
            expired_at timestamptz NOT NULL DEFAULT now(),
            reason varchar(40) NOT NULL DEFAULT 'retention'
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE analysis_tombstones")
    op.execute("DROP INDEX ix_analyses_analyzed_at")
    op.execute("DROP INDEX ix_analyses_last_accessed_at")
    op.execute("ALTER TABLE analyses DROP COLUMN last_accessed_at")
