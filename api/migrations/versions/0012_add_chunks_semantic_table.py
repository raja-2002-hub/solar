"""add chunks_semantic table

Revision ID: 0012
Revises: 0011
Create Date: 2025-10-07

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Create chunks_semantic table for LlamaIndex semantic chunking strategy.
    Same structure as chunks table for A/B comparison.
    """
    # Create chunks_semantic table
    op.execute("""
        CREATE TABLE IF NOT EXISTS chunks_semantic (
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

    # Create indexes
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_chunks_semantic_docid
            ON chunks_semantic(doc_id)
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_chunks_semantic_created_at
            ON chunks_semantic(created_at)
    """)

    # Create vector index for similarity search
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_chunks_semantic_embedding_cos
            ON chunks_semantic
            USING ivfflat (embedding vector_cosine_ops)
            WITH (lists = 100)
    """)

    # Add table comment
    op.execute("""
        COMMENT ON TABLE chunks_semantic IS
            'Text chunks generated using LlamaIndex semantic chunking strategy.
             Same structure as chunks table for A/B comparison.'
    """)

    # Enable RLS for chunks_semantic (matching chunks table setup from 0011)
    op.execute("""
        ALTER TABLE chunks_semantic ENABLE ROW LEVEL SECURITY;
        ALTER TABLE chunks_semantic FORCE ROW LEVEL SECURITY;

        -- Chunks_semantic: visible iff parent doc visible (same policy as chunks)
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
    """)


def downgrade() -> None:
    """Drop chunks_semantic table, its indexes, and RLS policies."""
    # Drop RLS policy first
    op.execute("DROP POLICY IF EXISTS chunks_semantic_tenant_isolation ON chunks_semantic")

    # Drop table (CASCADE will handle indexes)
    op.execute("DROP TABLE IF EXISTS chunks_semantic CASCADE")
