-- Solara Phase 2 — Database Schema
-- PostgreSQL 16 + pgvector
-- Supports: dense search (embedding), BM25 (tsvector), multi-tenant filtering

CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================
-- DOCUMENTS TABLE (one row per source PDF)
-- ============================================================
CREATE TABLE IF NOT EXISTS docs (
    doc_id    TEXT PRIMARY KEY,
    source_type TEXT NOT NULL CHECK (source_type IN ('hospital', 'national', 'state')),
    hospital_id TEXT,
    source_name TEXT NOT NULL,
    doc_title   TEXT,
    category    TEXT,
    url         TEXT,
    meta        JSONB NOT NULL DEFAULT '{}'::jsonb,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================
-- CHUNKS TABLE (retrieval units — hybrid search ready)
-- ============================================================
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id    TEXT PRIMARY KEY,
    doc_id      TEXT NOT NULL REFERENCES docs(doc_id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL DEFAULT 0,

    -- Content fields
    text        TEXT NOT NULL,           -- Full content (sent to LLM)
    embed_text  TEXT NOT NULL,           -- Optimised for embedding model

    -- Search fields
    embedding     vector(384) NOT NULL,  -- Dense search (all-MiniLM-L6-v2)
    search_vector tsvector,              -- BM25 full-text search

    -- Metadata
    heading     TEXT,
    subheadings TEXT[],                  -- Sub-topics under this heading
    breadcrumb  TEXT,
    keywords    TEXT[],                  -- For BM25 boost and filtering
    meta        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================
-- INDEXES
-- ============================================================

-- Dense search: EXACT cosine similarity (no ivfflat ANN index).
-- With ~4,200 chunks, exact search is <10ms and avoids ANN approximation
-- errors that caused hospital chunks to be missed.
-- If upgrading to 100K+ chunks, re-add:
--   CREATE INDEX idx_chunks_embedding_cos ON chunks
--     USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- BM25: full-text search (GIN index on tsvector)
CREATE INDEX IF NOT EXISTS idx_chunks_search_vector
    ON chunks USING gin (search_vector);

-- Multi-tenant filtering
CREATE INDEX IF NOT EXISTS idx_docs_source_type
    ON docs (source_type, hospital_id);

-- Chunk lookups
CREATE INDEX IF NOT EXISTS idx_chunks_doc_id
    ON chunks (doc_id);

CREATE INDEX IF NOT EXISTS idx_chunks_heading
    ON chunks (heading);

-- ============================================================
-- AUTO-UPDATE tsvector on INSERT/UPDATE
-- ============================================================
-- Auto-update tsvector: keywords(A) + breadcrumb(B) + text(C)
-- Keywords array already contains all heading + subheading terms
-- (enriched during chunking), so they're the single source of truth
-- for weight-A search terms.
CREATE OR REPLACE FUNCTION chunks_search_vector_update() RETURNS trigger AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('english', COALESCE(array_to_string(NEW.keywords, ' '), '')), 'A') ||
        setweight(to_tsvector('english', COALESCE(NEW.breadcrumb, '')), 'B') ||
        setweight(to_tsvector('english', COALESCE(NEW.text, '')), 'C');
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_chunks_search_vector ON chunks;
CREATE TRIGGER trg_chunks_search_vector
    BEFORE INSERT OR UPDATE ON chunks
    FOR EACH ROW
    EXECUTE FUNCTION chunks_search_vector_update();

-- ============================================================
-- COMMENTS
-- ============================================================
COMMENT ON TABLE docs IS 'Source documents (PDFs). One row per document.';
COMMENT ON TABLE chunks IS 'Retrieval units. Heading-grouped chunks with dense + BM25 search.';
COMMENT ON COLUMN chunks.embedding IS '384-dim normalised vector from all-MiniLM-L6-v2';
COMMENT ON COLUMN chunks.search_vector IS 'Weighted tsvector: heading(A) + breadcrumb(B) + text(C) + keywords(A)';