"""Obserwowanie działek (#347, ADR-068): ``watches`` i ``analysis_diffs`` (dziennik sprawdzeń i zmian).

* ``watches`` — obserwacja jednej działki. Dostęp daje losowy token (``dzw_…``); w bazie jest wyłącznie jego SHA-256
  (``token_hash``). ``baseline`` to rzut ostatniego rozstrzygalnego wyniku każdej sekcji (nie wskaźnik na analizę, więc retencja
  analiz nie psuje porównań). Oczekujące sprawdzenie to ``pending_*`` (zadanie ``analysis_jobs`` bez klucza obcego — retencja zadań
  nie może zablokować obserwacji). ``release_fingerprint`` to odcisk aktywnych wydań danych i stanu rejestru POG gminy z chwili
  ostatniego sprawdzenia (wyzwalacz „zmienił się import”).
* ``analysis_diffs`` — jeden wiersz na zakończone sprawdzenie: wynik (``changed|unchanged|unverified|failed``), zmiany sekcja po
  sekcji, sekcje niesprawdzone (źródło niedostępne — to NIE jest zmiana) i znacznik przeczytania. Wiersze znikają z obserwacją
  (``ON DELETE CASCADE``) i po ``RETENTION_WATCH_DIFF_DAYS``.
"""

from alembic import op

revision = "059_watch_parcels"
down_revision = "058_contract_version_512"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE watches (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            token_hash char(64) NOT NULL,
            parcel_identifier varchar(80) NOT NULL,
            label varchar(120),
            status varchar(12) NOT NULL DEFAULT 'active',
            paused_reason varchar(30),
            interval_days integer NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz,
            next_check_at timestamptz NOT NULL,
            last_check_at timestamptz,
            last_dispatch_at timestamptz,
            last_outcome varchar(12),
            last_detail jsonb NOT NULL DEFAULT '{}'::jsonb,
            consecutive_failures integer NOT NULL DEFAULT 0,
            pending_job_id uuid,
            pending_trigger varchar(12),
            pending_since timestamptz,
            pending_fingerprint varchar(64),
            baseline jsonb NOT NULL,
            baseline_analysis_id integer,
            baseline_at timestamptz NOT NULL DEFAULT now(),
            release_fingerprint varchar(64),
            CONSTRAINT ck_watches_status CHECK (status IN ('active', 'paused')),
            CONSTRAINT ck_watches_interval CHECK (interval_days BETWEEN 1 AND 365),
            CONSTRAINT ck_watches_outcome CHECK (
                last_outcome IS NULL OR last_outcome IN ('changed', 'unchanged', 'unverified', 'failed')
            ),
            CONSTRAINT ck_watches_trigger CHECK (
                pending_trigger IS NULL OR pending_trigger IN ('schedule', 'release', 'manual')
            )
        )
        """
    )
    op.execute("CREATE INDEX ix_watches_parcel ON watches (parcel_identifier)")
    op.execute("CREATE INDEX ix_watches_due ON watches (next_check_at) WHERE status = 'active' AND pending_trigger IS NULL")
    op.execute("CREATE INDEX ix_watches_pending ON watches (pending_since) WHERE pending_trigger IS NOT NULL")
    op.execute(
        """
        CREATE TABLE analysis_diffs (
            id bigserial PRIMARY KEY,
            watch_id uuid NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
            created_at timestamptz NOT NULL DEFAULT now(),
            trigger varchar(12) NOT NULL,
            outcome varchar(12) NOT NULL,
            previous_analysis_id integer,
            new_analysis_id integer,
            job_id uuid,
            change_count integer NOT NULL DEFAULT 0,
            summary text NOT NULL,
            changes jsonb NOT NULL DEFAULT '[]'::jsonb,
            unverified jsonb NOT NULL DEFAULT '[]'::jsonb,
            established jsonb NOT NULL DEFAULT '[]'::jsonb,
            error_code varchar(60),
            seen_at timestamptz,
            CONSTRAINT ck_analysis_diffs_outcome CHECK (outcome IN ('changed', 'unchanged', 'unverified', 'failed')),
            CONSTRAINT ck_analysis_diffs_trigger CHECK (trigger IN ('schedule', 'release', 'manual'))
        )
        """
    )
    op.execute("CREATE INDEX ix_analysis_diffs_watch ON analysis_diffs (watch_id, id DESC)")
    op.execute("CREATE INDEX ix_analysis_diffs_created_at ON analysis_diffs (created_at)")
    op.execute("CREATE UNIQUE INDEX uq_analysis_diffs_job ON analysis_diffs (watch_id, job_id) WHERE job_id IS NOT NULL")


def downgrade() -> None:
    op.execute("DROP TABLE analysis_diffs")
    op.execute("DROP TABLE watches")
