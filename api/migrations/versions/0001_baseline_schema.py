"""baseline schema

Revision ID: 0001
Revises: None
Create Date: 2025-09-23 03:55 AM AEST

"""

from typing import Sequence, Union

from alembic import op

revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")

    op.execute(
        """
    CREATE TABLE IF NOT EXISTS docs (
      doc_id TEXT PRIMARY KEY,
      source_type TEXT CHECK (source_type IN ('hospital','national','state')),
      hospital_id TEXT,
      source_name TEXT NOT NULL,
      source_year  SMALLINT NULL,
      source_month SMALLINT NULL CHECK (source_month BETWEEN 1 AND 12),
      source_date_precision TEXT NOT NULL DEFAULT 'unknown'
        CHECK (source_date_precision IN ('month','year','unknown')),
      source_date_raw TEXT NULL,
      category TEXT,
      topic TEXT,
      url TEXT,
      media_type TEXT NOT NULL DEFAULT 'document',
      meta JSONB NOT NULL DEFAULT '{}'::jsonb,
      ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
    );"""
    )

    op.execute(
        """
    CREATE TABLE IF NOT EXISTS chunks (
      chunk_id TEXT PRIMARY KEY,
      doc_id   TEXT NOT NULL REFERENCES docs(doc_id) ON DELETE CASCADE,
      text     TEXT NOT NULL,
      start_sec INT,
      end_sec   INT,
      caption_type TEXT,
      embedding vector(384) NOT NULL,
      meta JSONB NOT NULL DEFAULT '{}'::jsonb,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    );"""
    )

    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_docs_type ON docs (source_type, hospital_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_docs_year_month ON docs (source_year, source_month);"
    )
    op.execute(
        """
      CREATE INDEX IF NOT EXISTS idx_chunks_embedding_cos
      ON chunks USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
    """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_chunks_docid ON chunks(doc_id);")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_chunks_created_at ON chunks(created_at);"
    )

    op.execute(
        """
    CREATE TABLE IF NOT EXISTS flags (
      flag_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      session_id     text NOT NULL,
      user_id        text NULL,
      query_text     text NOT NULL,
      answer_text    text NOT NULL,
      citations      jsonb NOT NULL DEFAULT '[]'::jsonb,
      router_prompt  text NULL,
      moderation     jsonb NOT NULL DEFAULT '{}'::jsonb,
      latency_ms     integer NULL,
      k_used         smallint NULL,
      reason_code    text NOT NULL,
      notes          text NULL,
      created_at     timestamptz DEFAULT now()
    );"""
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_flags_created_at ON flags(created_at DESC);"
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_flags_session ON flags(session_id);")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS flags;")
    op.execute("DROP INDEX IF EXISTS idx_chunks_created_at;")
    op.execute("DROP INDEX IF EXISTS idx_chunks_docid;")
    op.execute("DROP INDEX IF EXISTS idx_chunks_embedding_cos;")
    op.execute("DROP TABLE IF EXISTS chunks;")
    op.execute("DROP INDEX IF EXISTS idx_docs_year_month;")
    op.execute("DROP INDEX IF EXISTS idx_docs_type;")
    op.execute("DROP TABLE IF EXISTS docs;")
