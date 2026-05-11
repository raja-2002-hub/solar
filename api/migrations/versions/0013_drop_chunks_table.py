"""drop chunks table (migrate to semantic chunking only)

Revision ID: 0013
Revises: 0012
Create Date: 2025-10-15

This migration removes the old character-based chunks table and makes
chunks_semantic the primary chunks table for the system.

Background:
- Migration 0012 created chunks_semantic for semantic chunking
- Both chunks and chunks_semantic existed for A/B testing
- After evaluation, semantic chunking was chosen as the primary strategy
- This migration removes the old chunks table to simplify the schema

Code changes (already applied):
- src/solara_ds/retrieval.py - hardcoded to use chunks_semantic
- scripts/ingest_docs.py - populates chunks_semantic with semantic chunks
- .env - removed CHUNKING_STRATEGY variable
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Drop the old character-based chunks table and its indexes.

    This migration:
    1. Drops RLS policy on chunks table
    2. Drops all indexes on chunks table
    3. Drops chunks table (CASCADE removes foreign key constraints)
    4. Updates comment on chunks_semantic to reflect it's now the primary table
    """
    # Drop RLS policy first
    op.execute("DROP POLICY IF EXISTS chunks_tenant_isolation ON chunks")

    # Drop indexes (explicit for clarity, though DROP TABLE CASCADE would handle them)
    op.execute("DROP INDEX IF EXISTS idx_chunks_embedding_cos")
    op.execute("DROP INDEX IF EXISTS idx_chunks_docid")
    op.execute("DROP INDEX IF EXISTS idx_chunks_created_at")

    # Drop the chunks table (CASCADE handles any remaining dependencies)
    op.execute("DROP TABLE IF EXISTS chunks CASCADE")

    # Update comment on chunks_semantic to reflect it's now the primary table
    op.execute("""
        COMMENT ON TABLE chunks_semantic IS
            'Primary chunks table using LlamaIndex semantic chunking strategy.
             Replaced character-based chunks table as of migration 0013 (2025-10-15).
             Uses ~512 token chunks with semantic sentence grouping for better context.'
    """)


def downgrade() -> None:
    """
    Rollback: Recreate the chunks table with original structure.

    Warning: This only recreates the empty table structure.
    You'll need to re-run ingestion with character-based chunking to populate it.
    """
    # Recreate chunks table (from original 0001 schema)
    op.execute("""
        CREATE TABLE IF NOT EXISTS chunks (
            chunk_id     TEXT PRIMARY KEY,
            doc_id       TEXT NOT NULL,
            text         TEXT NOT NULL,
            start_sec    INTEGER,
            end_sec      INTEGER,
            caption_type TEXT,
            embedding    VECTOR(384) NOT NULL,
            meta         JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at   TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),

            FOREIGN KEY (doc_id) REFERENCES docs(doc_id) ON DELETE CASCADE
        )
    """)

    # Recreate indexes
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_chunks_docid
            ON chunks(doc_id)
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_chunks_created_at
            ON chunks(created_at)
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_chunks_embedding_cos
            ON chunks
            USING ivfflat (embedding vector_cosine_ops)
            WITH (lists = 100)
    """)

    # Recreate RLS policy (from migration 0011)
    op.execute("""
        ALTER TABLE chunks ENABLE ROW LEVEL SECURITY;
        ALTER TABLE chunks FORCE ROW LEVEL SECURITY;

        -- Chunks: visible iff parent doc visible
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
    """)

    # Restore original comment on chunks_semantic
    op.execute("""
        COMMENT ON TABLE chunks_semantic IS
            'Text chunks generated using LlamaIndex semantic chunking strategy.
             Same structure as chunks table for A/B comparison.'
    """)
