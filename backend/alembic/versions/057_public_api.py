"""Publiczne API (#348, ADR-066): klucze API, analiza wsadowa i priorytet zadań.

* ``api_keys`` — klucz to ``dzk_<key_id>_<sekret>``; w bazie jest wyłącznie SHA-256 całego klucza (``key_hash``) i publiczny
  identyfikator ``key_id`` (do wyszukania wiersza). Zakresy (``scopes``), limit żądań na minutę, dobowy budżet analiz,
  liczba jednocześnie aktywnych zadań i największa partia są per klucz; odwołanie (``revoked_at``) działa od razu.
* ``api_batches`` — partia działek zlecona jednym żądaniem (``Idempotency-Key`` + skrót treści = powtórzenie nie tworzy
  drugiej partii).
* ``api_jobs`` — jedna analiza zlecona kluczem (pojedyncza albo element partii). Element czeka z ``job_id IS NULL``, aż
  dyspozytor (worker) wstawi zadanie do ``analysis_jobs`` w granicach limitu aktywnych zadań klucza; ``rejected_code``
  oznacza element odrzucony przy przyjęciu (nigdy po cichu pominięty), ``cancelled_at`` — anulowany przed zleceniem.
  ``job_id`` ma ``ON DELETE SET NULL``: retencja zadań nie usuwa elementu partii (staje się ``expired``).
* ``analysis_jobs.priority`` — zadania partii (1) ustępują interaktywnym (0) w kolejce.
"""

from alembic import op

revision = "057_public_api"
down_revision = "053_prg_admin_units"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE api_keys (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            key_id varchar(16) NOT NULL UNIQUE,
            key_hash char(64) NOT NULL,
            name varchar(120) NOT NULL,
            scopes text[] NOT NULL,
            rate_limit_per_minute integer NOT NULL,
            daily_quota integer NOT NULL,
            max_active_jobs integer NOT NULL,
            max_batch_items integer NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by varchar(80) NOT NULL,
            expires_at timestamptz,
            revoked_at timestamptz,
            revoked_by varchar(80),
            last_used_at timestamptz,
            CONSTRAINT ck_api_keys_limits CHECK (
                rate_limit_per_minute > 0 AND daily_quota >= 0 AND max_active_jobs > 0 AND max_batch_items > 0
            )
        )
        """
    )
    op.execute(
        """
        CREATE TABLE api_batches (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            api_key_id uuid NOT NULL REFERENCES api_keys (id),
            idempotency_key varchar(128),
            request_sha256 char(64) NOT NULL,
            label varchar(120),
            item_count integer NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_api_batches_idempotency ON api_batches (api_key_id, idempotency_key) "
        "WHERE idempotency_key IS NOT NULL"
    )
    op.execute("CREATE INDEX ix_api_batches_created_at ON api_batches (created_at)")
    op.execute(
        """
        CREATE TABLE api_jobs (
            id bigserial PRIMARY KEY,
            api_key_id uuid NOT NULL REFERENCES api_keys (id),
            batch_id uuid REFERENCES api_batches (id) ON DELETE CASCADE,
            item_index integer,
            item_ref varchar(120),
            parcel_identifier varchar(50),
            request jsonb,
            request_sha256 char(64),
            idempotency_key varchar(128),
            request_id varchar(64),
            job_id uuid UNIQUE REFERENCES analysis_jobs (id) ON DELETE SET NULL,
            dispatched_at timestamptz,
            cancelled_at timestamptz,
            rejected_code varchar(60),
            rejected_detail text,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_api_jobs_batch_item CHECK (batch_id IS NULL OR item_index IS NOT NULL),
            CONSTRAINT uq_api_jobs_batch_item UNIQUE (batch_id, item_index)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_api_jobs_idempotency ON api_jobs (api_key_id, idempotency_key) "
        "WHERE batch_id IS NULL AND idempotency_key IS NOT NULL"
    )
    op.execute("CREATE INDEX ix_api_jobs_key_created ON api_jobs (api_key_id, created_at)")
    op.execute(
        "CREATE INDEX ix_api_jobs_pending ON api_jobs (created_at, item_index) "
        "WHERE job_id IS NULL AND dispatched_at IS NULL AND rejected_code IS NULL AND cancelled_at IS NULL"
    )
    op.execute("ALTER TABLE analysis_jobs ADD COLUMN priority smallint NOT NULL DEFAULT 0")


def downgrade() -> None:
    op.execute("ALTER TABLE analysis_jobs DROP COLUMN priority")
    op.execute("DROP TABLE api_jobs")
    op.execute("DROP TABLE api_batches")
    op.execute("DROP TABLE api_keys")
