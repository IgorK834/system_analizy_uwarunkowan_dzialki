"""Lokalny rejestr jednostek PRG do wyszukiwania gmina -> obręb -> numer działki (#330, AU-304, ADR-060).

``prg_admin_units`` — województwa (A01), powiaty (A02), jednostki ewidencyjne (A05, „gmina” użytkownika; kod ULDK
``TERYT6_rodzaj``) i obręby ewidencyjne (A06, kod ULDK ``jednostka.numer_obrębu``) z Państwowego Rejestru Granic.
Tabela nie przechowuje geometrii (do wyszukiwania i weryfikacji w ULDK wystarczą kod i nazwa), więc import jest mały
(ok. 58 tys. wierszy). ``prg_admin_unit_imports`` — dziennik importów (kiedy, ile wierszy, najnowsza wersja źródła);
ostatni wiersz ze statusem ``succeeded`` jest aktywnym wydaniem.
"""

from alembic import op

revision = "053_prg_admin_units"
down_revision = "052_analysis_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        """
        CREATE TABLE prg_admin_units (
            id bigserial PRIMARY KEY,
            level varchar(12) NOT NULL,
            code varchar(32) NOT NULL,
            name text NOT NULL,
            normalized_name text NOT NULL,
            search_text text NOT NULL,
            parent_code varchar(32),
            voivodeship_name text,
            county_name text,
            obreb_number varchar(8),
            area_ha double precision,
            source_version varchar(40),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_prg_admin_units_level
                CHECK (level IN ('voivodeship', 'county', 'unit', 'obreb')),
            CONSTRAINT ck_prg_admin_units_search_text CHECK (search_text <> ''),
            CONSTRAINT uq_prg_admin_units_level_code UNIQUE (level, code)
        )
        """
    )
    op.execute("CREATE INDEX ix_prg_admin_units_parent ON prg_admin_units (parent_code, code)")
    op.execute(
        "CREATE INDEX ix_prg_admin_units_search_trgm ON prg_admin_units "
        "USING gin (search_text gin_trgm_ops) WHERE level = 'unit'"
    )
    op.execute(
        """
        CREATE TABLE prg_admin_unit_imports (
            id bigserial PRIMARY KEY,
            status varchar(12) NOT NULL,
            started_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz,
            counts jsonb NOT NULL DEFAULT '{}'::jsonb,
            source_version varchar(40),
            error_detail text,
            CONSTRAINT ck_prg_admin_unit_imports_status
                CHECK (status IN ('running', 'succeeded', 'failed'))
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE prg_admin_unit_imports")
    op.execute("DROP TABLE prg_admin_units")
