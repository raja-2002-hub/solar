"""
Semantic Chunking Ingestion Pipeline

This script populates ONLY the chunks_semantic table using LlamaIndex semantic chunking.
It reuses all existing extraction, cleaning, and embedding logic from ingest_docs.py.

Differences from original ingest_docs.py:
- Uses semantic chunking (LlamaIndex SentenceSplitter) instead of character-based
- Populates chunks_semantic table instead of chunks table
- Does NOT modify docs table or chunks table (already populated)

Usage:
    python scripts/ingest_docs_semantic.py

    # Or via Docker
    docker compose exec api python scripts/ingest_docs_semantic.py
"""

import os
import sys
import csv
import uuid
import logging
import json
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dotenv import load_dotenv

# Path setup
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
load_dotenv()

# Dependencies
try:
    import psycopg
    from psycopg.types.json import Json
    from src.solara_ds.chunking_semantic import chunk_text_semantic_preset_medium
    from src.solara_ds.embeddings import embed_texts
    from src.solara_ds.db_guard import get_db_url
    from scripts.ensure_schema import ensure_schema

    # Import all the extraction and cleaning functions from original ingest_docs
    from scripts.ingest_docs import (
        load_metadata_map,
        discover_documents,
        _extract_pdf_pages_with_headings,
        read_html,
        read_text,
        read_markdown,
        _ensure_embedding_shape,
        safe_filename,
        parse_simple_date,
        validate_file_path,
    )
    from src.solara_ds.mime import is_pdf_file
    from src.solara_ds.text_clean import (
        sanitize_for_db,
        finalize_for_db,
        clean_text,
    )
    from pdfminer.high_level import extract_text as pdfminer_extract_text
except ImportError as e:
    print(f"Missing required dependency: {e}")
    print("Install with: pip install pdfplumber psycopg[binary] beautifulsoup4 lxml llama-index-core")
    sys.exit(1)

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("ingestion_semantic.log", mode="a", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)

# Suppress pdfminer verbose logs
for name in ("pdfminer", "pdfminer.pdfinterp", "pdfminer.cmapdb"):
    logging.getLogger(name).setLevel(logging.ERROR)


def process_document_semantic(
    file_path: str,
    file_type: str,
    metadata_map: Dict[str, Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """
    Process document using SEMANTIC chunking strategy.

    This function is similar to process_document() but uses semantic chunking.
    All extraction and cleaning logic is identical.
    """
    use_type = "pdf" if is_pdf_file(file_path) else file_type

    raw_text = ""
    chunk_side_meta: List[Dict[str, Any]] = []

    # === EXTRACTION (Same as original) ===
    if use_type == "pdf":
        page_blobs = _extract_pdf_pages_with_headings(file_path)
        cleaned_pages: List[Tuple[int, str, List[str]]] = []
        for p in page_blobs:
            ctext = clean_text(p["text"])
            ctext = sanitize_for_db(ctext, keep_paragraphs=True)
            cleaned_pages.append((p["page_num"], ctext, p["headings"]))

        PAGE_SEP = "\n\n"
        raw_text = PAGE_SEP.join(ct for _, ct, _ in cleaned_pages).strip()

        # Fallback for scan-only PDFs
        if not raw_text.strip():
            try:
                alt = pdfminer_extract_text(file_path) or ""
                alt = sanitize_for_db(clean_text(alt), keep_paragraphs=True)
            except Exception:
                alt = ""

            if len(alt.strip()) >= 80:
                raw_text = alt
            else:
                logger.warning(f"PDF has no extractable text: {file_path}")
                return None

    elif use_type == "html":
        raw = read_html(file_path)
        if len((raw or "").strip()) < 80:
            logger.warning(f"HTML too short after extraction: {file_path}")
            return None

        raw_text = sanitize_for_db(clean_text(raw), keep_paragraphs=True)

        if not raw_text or not raw_text.strip():
            logger.warning(f"HTML has no meaningful text: {file_path}")
            return None

    elif use_type in ("txt", "text"):
        raw_text = sanitize_for_db(clean_text(read_text(file_path)), keep_paragraphs=True)

    elif use_type in ("md", "markdown"):
        raw_text = sanitize_for_db(clean_text(read_markdown(file_path)), keep_paragraphs=True)

    else:
        logger.warning(f"Unsupported file_type={file_type} for {file_path}")
        return None

    if not raw_text or not raw_text.strip():
        logger.warning(f"No text extracted from {file_path}")
        return None

    # === SEMANTIC CHUNKING (Different from original) ===
    logger.info(f"Using SEMANTIC chunking for {file_path}")
    try:
        chunks = chunk_text_semantic_preset_medium(raw_text)
    except Exception as e:
        logger.error(f"Semantic chunking failed for {file_path}: {e}")
        return None

    if not chunks:
        logger.warning(f"No chunks generated for {file_path}")
        return None

    # === METADATA MAPPING (Map semantic chunks to pages/sections for PDFs) ===
    if use_type == "pdf" and page_blobs and cleaned_pages:
        # Build index map from the per-page cleaned texts (for page ranges)
        PAGE_SEP = "\n\n"
        page_ranges: List[Tuple[int, int, int, List[str]]] = []
        pos = 0
        for page_num, txt, heads in cleaned_pages:
            start = pos
            pos += len(txt)
            end = pos
            page_ranges.append((start, end, page_num, heads))
            pos += len(PAGE_SEP)

        # Map chunk spans to page ranges + first heading in range
        chunk_positions: List[int] = []
        cursor = 0
        for ch in chunks:
            idx = raw_text.find(ch, cursor)
            if idx < 0:
                idx = cursor
            chunk_positions.append(idx)
            cursor = idx + len(ch)

        def map_chunk_span_to_meta(start: int, ln: int) -> Dict[str, Any]:
            cs, ce = start, start + ln
            span_pages, span_heads = [], []
            for rs, re, pnum, heads in page_ranges:
                if re <= cs or rs >= ce:
                    continue
                span_pages.append(pnum)
                for h in heads:
                    if h and h not in span_heads:
                        span_heads.append(h)
            return dict(
                page_start=min(span_pages) if span_pages else None,
                page_end=max(span_pages) if span_pages else None,
                section=(span_heads[0] if span_heads else None),
                chunking_strategy="semantic_llamaindex_medium"
            )

        chunk_side_meta = [
            map_chunk_span_to_meta(start, len(ch))
            for start, ch in zip(chunk_positions, chunks)
        ]
    else:
        # No page/section info for non-PDF or fallback PDFs
        chunk_side_meta = [
            dict(
                page_start=None,
                page_end=None,
                section=None,
                chunking_strategy="semantic_llamaindex_medium"
            )
            for _ in chunks
        ]

    # === EMBEDDINGS (Same as original) ===
    doc_id = safe_filename(Path(file_path).stem)
    logger.info(f"Embedding {len(chunks)} semantic chunks for doc_id={doc_id}")
    embeddings = embed_texts(chunks)

    # === METADATA (Same as original) ===
    row = metadata_map.get(doc_id, {})

    year = row.get("source_year")
    month = row.get("source_month")
    precision = (row.get("source_date_precision") or "unknown").lower()

    if not year:
        raw_date = (
            row.get("Last updated") or
            row.get("source_date_raw") or
            os.getenv("SOURCE_DATE", "")
        )
        date_info = parse_simple_date(raw_date)
        year, month, precision = date_info["year"], date_info["month"], date_info["precision"]
    else:
        raw_date = row.get("source_date_raw") or ""

    def _norm_source_type(st: Any) -> str:
        stype = (str(st).strip().lower()) if st else ""
        return stype if stype in {"hospital", "national", "state"} else "national"

    metadata = {
        "title": row.get("title") or os.getenv("TITLE") or Path(file_path).stem,
        "source_type": _norm_source_type(row.get("source_type") or os.getenv("SOURCE_TYPE")),
        "hospital_id": row.get("hospital_id") or os.getenv("HOSPITAL_ID"),
        "source_name": row.get("source_name") or os.getenv("SOURCE_NAME", "Unknown"),
        "source_year": year,
        "source_month": month,
        "source_date_precision": precision,
        "source_date_raw": raw_date,
        "category": row.get("category"),
        "topic": row.get("topic"),
        "url": row.get("url") or os.getenv("URL"),
        "media_type": row.get("media_type") or "document",
    }

    return dict(
        doc_id=doc_id,
        file_path=file_path,
        file_type=use_type,
        chunks=chunks,
        embeddings=embeddings,
        chunk_meta=chunk_side_meta,
        metadata=metadata,
    )


def upsert_chunks_semantic_to_db(conn: "psycopg.Connection", doc_data: Dict[str, Any]) -> None:
    """
    Insert semantic chunks into chunks_semantic table.

    Does NOT modify docs table or chunks table.
    """
    doc_id = doc_data.get("doc_id")

    if not doc_id:
        raise ValueError("doc_id is required")

    _ensure_embedding_shape(doc_data, expected_dim=384)

    with conn.cursor() as cur:
        # Lock to prevent concurrent writes
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s));", (f"semantic_{doc_id}",))

        # Delete existing semantic chunks for this doc
        try:
            cur.execute("DELETE FROM chunks_semantic WHERE doc_id = %s", (doc_id,))
            logger.debug(f"Deleted old semantic chunks for {doc_id}")
        except Exception as e:
            logger.error(f"DELETE old semantic chunks failed for {doc_id}: {e}")
            raise

        # Insert new semantic chunks
        try:
            for ch_text, embedding, cmeta in zip(
                doc_data.get("chunks", []),
                doc_data.get("embeddings", []),
                doc_data.get("chunk_meta", []),
            ):
                safe_text = finalize_for_db(ch_text)
                cur.execute(
                    """
                    INSERT INTO chunks_semantic (
                        chunk_id, doc_id, text, start_sec, end_sec, caption_type, embedding, meta
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        str(uuid.uuid4()),
                        doc_id,
                        safe_text,
                        None,
                        None,
                        "text",
                        embedding,
                        Json(cmeta),
                    ),
                )
        except Exception as e:
            logger.error(f"INSERT semantic chunks failed for {doc_id}: {e}")
            raise


def main():
    """Main ingestion pipeline for semantic chunks."""
    logger.info("Starting SEMANTIC chunking ingestion pipeline")
    logger.info("Target table: chunks_semantic")
    logger.info("Chunking strategy: LlamaIndex SentenceSplitter (medium preset, 512 tokens)")

    db_url = get_db_url()

    # Ensure chunks_semantic table exists
    try:
        import psycopg
        with psycopg.connect(db_url) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables
                        WHERE table_schema = 'public'
                        AND table_name = 'chunks_semantic'
                    );
                """)
                table_exists = cur.fetchone()[0]

                if not table_exists:
                    logger.error("chunks_semantic table does not exist!")
                    logger.error("Run migration first: cat db/archive_sql/004-semantic_chunks.sql | docker compose exec -T db psql -U raguser -d rag")
                    sys.exit(1)

                logger.info("✓ chunks_semantic table exists")
    except Exception as e:
        logger.error(f"Failed to check table existence: {e}")
        sys.exit(1)

    # Load metadata
    metadata_map = load_metadata_map()

    # Discover documents
    documents = discover_documents()
    logger.info(f"Discovered {len(documents)} candidate files")

    if not documents:
        logger.error("No documents found in data/pdfs or data/html or data/text")
        sys.exit(1)

    # Process documents
    from pgvector.psycopg import register_vector

    processed, failed = 0, 0
    with psycopg.connect(db_url) as conn:
        register_vector(conn)

        for file_path, file_type in documents:
            logger.info(f"Processing: {file_path} ({file_type})")

            try:
                doc_data = process_document_semantic(file_path, file_type, metadata_map)

                if doc_data is None:
                    logger.warning(f"Skipped (no text/chunks): {file_path}")
                    continue

                _ensure_embedding_shape(doc_data, expected_dim=384)

                with conn.transaction():
                    upsert_chunks_semantic_to_db(conn, doc_data)

                processed += 1
                logger.info(f"✓ Inserted {len(doc_data['chunks'])} semantic chunks: {file_path}")

            except Exception as e:
                failed += 1
                logger.error(f"Failed to process {file_path}: {e}", exc_info=True)
                try:
                    conn.rollback()
                except Exception:
                    pass

        # Count results
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM chunks_semantic")
            total_chunks = cur.fetchone()[0]

        logger.info(f"✅ Semantic ingestion complete!")
        logger.info(f"   Documents processed: {processed}")
        logger.info(f"   Documents failed: {failed}")
        logger.info(f"   Total semantic chunks in DB: {total_chunks:,}")


if __name__ == "__main__":
    main()
