"""
Chunk Ingestion Pipeline for Solara Phase 2
=============================================

Loads chunked documents (with embeddings) into PostgreSQL + pgvector.
Creates docs and chunks rows with dense embeddings and BM25 tsvector.

Prerequisites:
    1. Docker running: docker compose up -d db
    2. Embeddings generated: python scripts/generate_embeddings.py --variant medium
    3. .env file with DATABASE_URL

Usage:
    cd solara-ds-dev

    # Ingest medium chunks (default)
    python scripts/ingest_chunks.py

    # Ingest specific variant
    python scripts/ingest_chunks.py --variant medium

    # Ingest from specific file
    python scripts/ingest_chunks.py --input data/chunked/medium/all_chunks_medium_with_embeddings.json

    # Clear and re-ingest
    python scripts/ingest_chunks.py --clear --variant medium

    # Verify ingestion
    python scripts/ingest_chunks.py --verify
"""

import os
import sys
import json
import time
import argparse
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ============================================================
# CONFIGURATION
# ============================================================
CHUNKED_DIR = "data/chunked"
DEFAULT_VARIANT = "medium"
BATCH_SIZE = 50  # Rows per INSERT batch

# DB connection
def get_db_url() -> str:
    """Get database URL from environment."""
    url = os.getenv("DATABASE_URL", "")
    if not url:
        # Try .env file
        env_path = Path(".env")
        if env_path.exists():
            with open(env_path) as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("DATABASE_URL="):
                        url = line.split("=", 1)[1].strip().strip('"').strip("'")
                        break

    if not url:
        # Default local
        user = os.getenv("POSTGRES_USER", "solara")
        password = os.getenv("POSTGRES_PASSWORD", "solara")
        host = os.getenv("POSTGRES_HOST", "localhost")
        port = os.getenv("POSTGRES_PORT", "5432")
        db = os.getenv("POSTGRES_DB", "solara")
        url = f"postgresql://{user}:{password}@{host}:{port}/{db}"

    return url


# ============================================================
# DATABASE OPERATIONS
# ============================================================
def get_connection():
    """Create database connection with pgvector support."""
    try:
        import psycopg
        from pgvector.psycopg import register_vector
    except ImportError:
        print("ERROR: pip install psycopg[binary] pgvector")
        sys.exit(1)

    url = get_db_url()
    logger.info(f"Connecting to: {url.split('@')[1] if '@' in url else url}")

    conn = psycopg.connect(url)
    register_vector(conn)
    return conn


def ensure_schema(conn):
    """Create tables if they don't exist."""
    schema_path = Path("db/init/001-schema.sql")
    if not schema_path.exists():
        # Try alternate locations
        for alt in ["db/001-schema.sql", "001-schema.sql"]:
            if Path(alt).exists():
                schema_path = Path(alt)
                break

    if schema_path.exists():
        logger.info(f"Applying schema from {schema_path}")
        with open(schema_path, "r") as f:
            sql = f.read()
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()
        logger.info("Schema applied successfully")
    else:
        # Inline minimal schema
        logger.info("Schema file not found, creating tables inline")
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            cur.execute("""
                CREATE TABLE IF NOT EXISTS docs (
                    doc_id TEXT PRIMARY KEY,
                    source_type TEXT NOT NULL,
                    hospital_id TEXT,
                    source_name TEXT NOT NULL,
                    doc_title TEXT,
                    meta JSONB NOT NULL DEFAULT '{}'::jsonb,
                    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL REFERENCES docs(doc_id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL DEFAULT 0,
                    text TEXT NOT NULL,
                    embed_text TEXT NOT NULL,
                    embedding vector(384) NOT NULL,
                    search_vector tsvector,
                    heading TEXT,
                    subheadings TEXT[],
                    breadcrumb TEXT,
                    keywords TEXT[],
                    meta JSONB NOT NULL DEFAULT '{}'::jsonb,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
            """)
            # Create tsvector trigger
            # tsvector trigger: keywords(A) + breadcrumb(B) + text(C)
            # Keywords array already contains all heading + subheading terms
            # (enriched during chunking — 100% coverage verified).
            # Single source of truth: one weight-A field, no redundant indexing.
            cur.execute("""
                CREATE OR REPLACE FUNCTION chunks_search_vector_update() RETURNS trigger AS $$
                BEGIN
                    NEW.search_vector :=
                        setweight(to_tsvector('english', COALESCE(array_to_string(NEW.keywords, ' '), '')), 'A') ||
                        setweight(to_tsvector('english', COALESCE(NEW.breadcrumb, '')), 'B') ||
                        setweight(to_tsvector('english', COALESCE(NEW.text, '')), 'C');
                    RETURN NEW;
                END;
                $$ LANGUAGE plpgsql;
            """)
            cur.execute("DROP TRIGGER IF EXISTS trg_chunks_search_vector ON chunks;")
            cur.execute("""
                CREATE TRIGGER trg_chunks_search_vector
                    BEFORE INSERT OR UPDATE ON chunks
                    FOR EACH ROW
                    EXECUTE FUNCTION chunks_search_vector_update();
            """)
            # Indexes
            # NOTE: No ivfflat index — we use EXACT cosine search.
            # With only ~4,200 chunks, exact search is <10ms and avoids
            # ANN approximation errors (ivfflat caused 97% -> 87.9% regression
            # by clustering 53 hospital chunks into national-dominated lists).
            # Drop it if it was created by a previous version:
            cur.execute("DROP INDEX IF EXISTS idx_chunks_embedding_cos;")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_chunks_search_vector ON chunks USING gin (search_vector);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_docs_source_type ON docs (source_type, hospital_id);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_chunks_doc_id ON chunks (doc_id);")
        conn.commit()
        logger.info("Tables created successfully")


def clear_data(conn):
    """Remove all existing data."""
    with conn.cursor() as cur:
        cur.execute("DELETE FROM chunks;")
        cur.execute("DELETE FROM docs;")
    conn.commit()
    logger.info("Cleared all existing data")


def ingest_chunks(conn, chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Ingest chunks into PostgreSQL.

    1. Group chunks by doc_id
    2. Upsert docs table
    3. Batch insert chunks with embeddings
    """
    from pgvector.psycopg import Vector

    t0 = time.time()

    # Group by doc_id
    doc_chunks = {}
    for chunk in chunks:
        doc_id = chunk.get("doc_id", "unknown")
        if doc_id not in doc_chunks:
            doc_chunks[doc_id] = []
        doc_chunks[doc_id].append(chunk)

    logger.info(f"Ingesting {len(chunks)} chunks from {len(doc_chunks)} documents")

    docs_inserted = 0
    chunks_inserted = 0
    errors = []

    with conn.cursor() as cur:
        # Insert docs
        for doc_id, doc_chunks_list in doc_chunks.items():
            first_chunk = doc_chunks_list[0]
            source_type = first_chunk.get("source_type", "national")
            hospital_id = first_chunk.get("hospital_id")
            doc_title = first_chunk.get("doc_title", doc_id)
            source_name = doc_title

            try:
                cur.execute("""
                    INSERT INTO docs (doc_id, source_type, hospital_id, source_name, doc_title, meta)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (doc_id) DO UPDATE SET
                        source_type = EXCLUDED.source_type,
                        hospital_id = EXCLUDED.hospital_id,
                        source_name = EXCLUDED.source_name,
                        doc_title = EXCLUDED.doc_title
                """, (
                    doc_id, source_type, hospital_id, source_name, doc_title,
                    json.dumps({"chunk_count": len(doc_chunks_list)})
                ))
                docs_inserted += 1
            except Exception as e:
                errors.append(f"Doc {doc_id}: {e}")
                logger.error(f"Failed to insert doc {doc_id}: {e}")

        # Insert chunks in batches
        for doc_id, doc_chunks_list in doc_chunks.items():
            for i in range(0, len(doc_chunks_list), BATCH_SIZE):
                batch = doc_chunks_list[i:i + BATCH_SIZE]

                for chunk in batch:
                    embedding = chunk.get("embedding")
                    if not embedding:
                        errors.append(f"Chunk {chunk.get('chunk_id')}: missing embedding")
                        continue

                    keywords = chunk.get("keywords", [])
                    subheadings = chunk.get("subheadings", [])
                    meta = {
                        "pages": chunk.get("pages", []),
                        "source_type": chunk.get("source_type"),
                        "hospital_id": chunk.get("hospital_id"),
                    }

                    try:
                        cur.execute("""
                            INSERT INTO chunks (
                                chunk_id, doc_id, chunk_index,
                                text, embed_text, embedding,
                                heading, subheadings, breadcrumb, keywords, meta
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (chunk_id) DO UPDATE SET
                                text = EXCLUDED.text,
                                embed_text = EXCLUDED.embed_text,
                                embedding = EXCLUDED.embedding,
                                heading = EXCLUDED.heading,
                                subheadings = EXCLUDED.subheadings,
                                breadcrumb = EXCLUDED.breadcrumb,
                                keywords = EXCLUDED.keywords,
                                meta = EXCLUDED.meta
                        """, (
                            chunk["chunk_id"],
                            doc_id,
                            chunk.get("chunk_index", 0),
                            chunk["text"],
                            chunk["embed_text"],
                            Vector(embedding),
                            chunk.get("heading"),
                            subheadings,
                            chunk.get("breadcrumb"),
                            keywords,
                            json.dumps(meta),
                        ))
                        chunks_inserted += 1
                    except Exception as e:
                        errors.append(f"Chunk {chunk.get('chunk_id')}: {e}")
                        logger.error(f"Failed to insert chunk {chunk.get('chunk_id')}: {e}")

                conn.commit()
                logger.info(f"  Batch committed: {chunks_inserted} chunks so far")

    elapsed = time.time() - t0

    return {
        "docs_inserted": docs_inserted,
        "chunks_inserted": chunks_inserted,
        "errors": errors,
        "elapsed_s": elapsed,
    }


def verify_ingestion(conn):
    """Check what's in the database."""
    with conn.cursor() as cur:
        # Count docs
        cur.execute("SELECT COUNT(*) FROM docs;")
        doc_count = cur.fetchone()[0]

        # Count chunks
        cur.execute("SELECT COUNT(*) FROM chunks;")
        chunk_count = cur.fetchone()[0]

        # Count by source type
        cur.execute("SELECT source_type, hospital_id, COUNT(*) FROM docs GROUP BY source_type, hospital_id ORDER BY source_type;")
        doc_breakdown = cur.fetchall()

        # Check embeddings
        cur.execute("SELECT COUNT(*) FROM chunks WHERE embedding IS NOT NULL;")
        embed_count = cur.fetchone()[0]

        # Check tsvector
        cur.execute("SELECT COUNT(*) FROM chunks WHERE search_vector IS NOT NULL;")
        tsvec_count = cur.fetchone()[0]

        # Sample BM25 search
        cur.execute("""
            SELECT c.chunk_id, c.heading, c.doc_id, ts_rank(c.search_vector, query) AS rank
            FROM chunks c, plainto_tsquery('english', 'chemotherapy side effects') query
            WHERE c.search_vector @@ query
            ORDER BY rank DESC
            LIMIT 3;
        """)
        bm25_sample = cur.fetchall()

        # Sample dense search
        cur.execute("""
            SELECT c.chunk_id, c.heading, c.doc_id
            FROM chunks c
            ORDER BY c.embedding <=> (SELECT embedding FROM chunks LIMIT 1)
            LIMIT 3;
        """)
        dense_sample = cur.fetchall()

    print(f"\n{'='*60}")
    print(f"DATABASE VERIFICATION")
    print(f"{'='*60}")
    print(f"\n  Documents:    {doc_count}")
    print(f"  Chunks:       {chunk_count}")
    print(f"  Embeddings:   {embed_count} ({embed_count/chunk_count*100:.0f}%)" if chunk_count else "")
    print(f"  tsvector:     {tsvec_count} ({tsvec_count/chunk_count*100:.0f}%)" if chunk_count else "")

    print(f"\n  Document breakdown:")
    for source_type, hospital_id, count in doc_breakdown:
        hosp = f"/{hospital_id}" if hospital_id else ""
        print(f"    {source_type}{hosp}: {count} docs")

    if bm25_sample:
        print(f"\n  BM25 sample search: 'chemotherapy side effects'")
        for chunk_id, heading, doc_id, rank in bm25_sample:
            print(f"    [{rank:.4f}] {doc_id} > {heading}")

    if dense_sample:
        print(f"\n  Dense search working: {len(dense_sample)} results returned")

    if chunk_count > 0 and embed_count == chunk_count and tsvec_count == chunk_count:
        print(f"\n  STATUS: ALL GOOD — Hybrid search ready")
    else:
        print(f"\n  STATUS: ISSUES DETECTED — check counts above")

    return {
        "docs": doc_count,
        "chunks": chunk_count,
        "embeddings": embed_count,
        "tsvector": tsvec_count,
    }


# ============================================================
# MAIN
# ============================================================
def main():
    parser = argparse.ArgumentParser(description="Ingest chunks into PostgreSQL")
    parser.add_argument("--variant", type=str, default=DEFAULT_VARIANT,
                        help=f"Chunk variant to ingest (default: {DEFAULT_VARIANT})")
    parser.add_argument("--input", type=str, help="Specific chunks JSON file to ingest")
    parser.add_argument("--clear", action="store_true", help="Clear existing data before ingestion")
    parser.add_argument("--verify", action="store_true", help="Only verify existing ingestion")
    args = parser.parse_args()

    # Connect to DB
    conn = get_connection()
    logger.info("Connected to database")

    # Ensure schema
    ensure_schema(conn)

    if args.verify:
        verify_ingestion(conn)
        conn.close()
        return

    if args.clear:
        clear_data(conn)

    # Load chunks
    if args.input:
        input_path = args.input
    else:
        input_path = os.path.join(CHUNKED_DIR, args.variant, f"all_chunks_{args.variant}_with_embeddings.json")

    if not os.path.exists(input_path):
        print(f"ERROR: File not found: {input_path}")
        print(f"Run: python scripts/generate_embeddings.py --variant {args.variant}")
        sys.exit(1)

    logger.info(f"Loading chunks from: {input_path}")
    with open(input_path, "r", encoding="utf-8") as f:
        chunks = json.load(f)
    logger.info(f"Loaded {len(chunks)} chunks")

    # Check embeddings exist
    missing_embeddings = sum(1 for c in chunks if not c.get("embedding"))
    if missing_embeddings > 0:
        print(f"ERROR: {missing_embeddings} chunks missing embeddings")
        print(f"Run: python scripts/generate_embeddings.py --variant {args.variant}")
        sys.exit(1)

    # Ingest
    result = ingest_chunks(conn, chunks)

    print(f"\n{'='*60}")
    print(f"INGESTION COMPLETE")
    print(f"{'='*60}")
    print(f"\n  Documents: {result['docs_inserted']}")
    print(f"  Chunks:    {result['chunks_inserted']}")
    print(f"  Errors:    {len(result['errors'])}")
    print(f"  Time:      {result['elapsed_s']:.1f}s")

    if result['errors']:
        print(f"\n  Errors:")
        for e in result['errors'][:10]:
            print(f"    - {e}")

    # Verify
    print()
    verify_ingestion(conn)

    conn.close()

    print(f"\n  Next steps:")
    print(f"    1. python scripts/test_hybrid_search.py            (test search)")
    print(f"    2. python scripts/eval_chunk_retrieval.py --variant medium  (re-eval from DB)")


if __name__ == "__main__":
    main()