"""Zadania analizy asynchronicznej (#338, ADR-045): kolejka w PostgreSQL z postępem per sekcja.

``analysis_jobs`` to kolejka (``FOR UPDATE SKIP LOCKED``) i jednocześnie stan zadania widziany przez API:

* ``sections`` — status każdej sekcji (``pending|running|done|failed|cancelled``) z czasami;
* ``partials`` — częściowe wyniki sekcji, które już się policzyły (te same kształty co pola ``AnalyzeResponse``);
* ``version`` — licznik zmian (ETag odczytu i wykrywanie zmian w strumieniu zdarzeń);
* ``lease_until``/``attempts`` — dzierżawa procesu roboczego: zadanie ``running`` z wygasłą dzierżawą (proces zginął)
  wraca do kolejki albo, po wyczerpaniu ``max_attempts``, kończy się ``failed`` z kodem ``WORKER_LOST``;
* ``analysis_id`` — wynik (zapisana analiza); ``ON DELETE SET NULL``, bo retencja może usunąć analizę wcześniej niż zadanie.
"""

from alembic import op

revision = "052_analysis_jobs"
down_revision = "051_analysis_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE analysis_jobs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            status varchar(16) NOT NULL DEFAULT 'queued',
            request jsonb NOT NULL,
            force_refresh boolean NOT NULL DEFAULT false,
            sections jsonb NOT NULL DEFAULT '{}'::jsonb,
            partials jsonb NOT NULL DEFAULT '{}'::jsonb,
            version integer NOT NULL DEFAULT 0,
            analysis_id integer REFERENCES analyses (id) ON DELETE SET NULL,
            error_code varchar(60),
            error_status integer,
            error_detail text,
            request_id varchar(64),
            attempts integer NOT NULL DEFAULT 0,
            max_attempts integer NOT NULL DEFAULT 2,
            worker_id varchar(80),
            lease_until timestamptz,
            cancel_requested boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now(),
            started_at timestamptz,
            first_section_at timestamptz,
            finished_at timestamptz,
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_analysis_jobs_status
                CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled'))
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_analysis_jobs_queue ON analysis_jobs (status, created_at) "
        "WHERE status IN ('queued', 'running')"
    )
    op.execute("CREATE INDEX ix_analysis_jobs_finished_at ON analysis_jobs (finished_at)")
    op.execute("CREATE INDEX ix_analysis_jobs_analysis_id ON analysis_jobs (analysis_id)")


def downgrade() -> None:
    op.execute("DROP TABLE analysis_jobs")
