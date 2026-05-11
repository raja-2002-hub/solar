"""enable_rls_docs_chunks

Revision ID: 0011
Revises: 0010
Create Date: 2025-10-12 19:27:14.930241+11:00
"""

from typing import Sequence, Union
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0011"
down_revision: Union[str, Sequence[str], None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        -- 0) Ensure helper schema exists (prevents: schema "app" does not exist)
        CREATE SCHEMA IF NOT EXISTS app;

        -- 1) Helper to read the current tenant from GUC safely ('' -> NULL)
        CREATE OR REPLACE FUNCTION app.current_tenant() RETURNS text
        LANGUAGE sql STABLE AS $$
          SELECT NULLIF(current_setting('app.tenant_id', true), '');
        $$;

        -- 2) Enable + FORCE RLS on all relevant tables
        ALTER TABLE tenants       ENABLE ROW LEVEL SECURITY;
        ALTER TABLE docs          ENABLE ROW LEVEL SECURITY;
        ALTER TABLE chunks        ENABLE ROW LEVEL SECURITY;
        ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;

        ALTER TABLE tenants       FORCE ROW LEVEL SECURITY;
        ALTER TABLE docs          FORCE ROW LEVEL SECURITY;
        ALTER TABLE chunks        FORCE ROW LEVEL SECURITY;
        ALTER TABLE conversations FORCE ROW LEVEL SECURITY;

        -- 3) Drop ALL existing policies on target tables (defensive; old names may differ)
        DO $$
        DECLARE p record;
        BEGIN
          FOR p IN
            SELECT schemaname, tablename, policyname
            FROM pg_policies
            WHERE schemaname = 'public'
              AND tablename IN ('tenants','docs','chunks','conversations')
          LOOP
            EXECUTE format('DROP POLICY IF EXISTS %I ON %I.%I', p.policyname, p.schemaname, p.tablename);
          END LOOP;
        END$$;


        -- 4) Tenants: visible only if matches current tenant (no NULL visibility)
        CREATE POLICY tenants_self_read ON tenants
          FOR SELECT
          USING (tenant_id = app.current_tenant());

        -- 5) Docs: shared (national/state) always; hospital only for current tenant
        CREATE POLICY docs_tenant_isolation ON docs
          FOR SELECT
          USING (
            (source_type IN ('national','state') AND hospital_id IS NULL)
            OR (source_type = 'hospital' AND hospital_id = app.current_tenant())
          );

        -- 6) Chunks: visible iff parent doc visible
        CREATE POLICY chunks_tenant_isolation ON chunks
          FOR SELECT
          USING (
            EXISTS (
              SELECT 1 FROM docs d
              WHERE d.doc_id = chunks.doc_id
                AND (
                  (d.source_type IN ('national','state') AND d.hospital_id IS NULL)
                  OR (d.source_type = 'hospital' AND d.hospital_id = app.current_tenant())
                )
            )
          );

        -- 7) Conversations: only rows for current tenant
        CREATE POLICY conversations_by_tenant ON conversations
          FOR SELECT
          USING (hospital_id = app.current_tenant());

        -- 8) Enable RLS for chunks_semantic (if it exists)
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'chunks_semantic') THEN
            ALTER TABLE chunks_semantic ENABLE ROW LEVEL SECURITY;
            ALTER TABLE chunks_semantic FORCE ROW LEVEL SECURITY;

            -- 9) Chunks_semantic: visible iff parent doc visible (same policy as chunks)
            CREATE POLICY chunks_semantic_tenant_isolation ON chunks_semantic
              FOR SELECT
              USING (
                EXISTS (
                  SELECT 1 FROM docs d
                  WHERE d.doc_id = chunks_semantic.doc_id
                    AND (
                      (d.source_type IN ('national','state') AND d.hospital_id IS NULL)
                      OR (d.source_type = 'hospital' AND d.hospital_id = app.current_tenant())
                    )
                )
              );
          END IF;
        END$$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        -- Drop policies (idempotent)
        DROP POLICY IF EXISTS chunks_semantic_tenant_isolation ON chunks_semantic;
        DROP POLICY IF EXISTS conversations_by_tenant    ON conversations;
        DROP POLICY IF EXISTS chunks_tenant_isolation    ON chunks;
        DROP POLICY IF EXISTS docs_tenant_isolation      ON docs;
        DROP POLICY IF EXISTS tenants_self_read          ON tenants;

        -- Disable FORCE RLS then RLS
        ALTER TABLE chunks_semantic NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE conversations NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE chunks        NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE docs          NO FORCE ROW LEVEL SECURITY;
        ALTER TABLE tenants       NO FORCE ROW LEVEL SECURITY;

        ALTER TABLE chunks_semantic DISABLE ROW LEVEL SECURITY;
        ALTER TABLE conversations DISABLE ROW LEVEL SECURITY;
        ALTER TABLE chunks        DISABLE ROW LEVEL SECURITY;
        ALTER TABLE docs          DISABLE ROW LEVEL SECURITY;
        ALTER TABLE tenants       DISABLE ROW LEVEL SECURITY;

        -- Keep schema 'app' and function (safe to leave around), but if you need a clean rollback:
        -- DROP FUNCTION IF EXISTS app.current_tenant();
        -- DROP SCHEMA IF EXISTS app;
        """
    )
