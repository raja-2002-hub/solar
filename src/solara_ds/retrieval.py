"""
Solara Phase 2 — Production Retrieval Module
=============================================

Integrates the proven hybrid search pipeline into the production API.

Architecture:
  1. Dense search (exact cosine — no ivfflat, two-stage for hospital)
  2. BM25 search (tsvector with preprocessed query, keywords at weight A)
  3. Dense-primary with rank-weighted BM25 rerank

Performance (eval):
  - Standard eval: 100% hit rate, 0.965 MRR (33 queries)
  - Hard eval:     90.3% hit rate, 0.828 MRR (31 adversarial queries)
  - Previous team: 85% hit rate, 0.733 MRR

Tables:
  - docs:   source documents (PDFs)
  - chunks: heading-grouped chunks with dense + BM25 search

API contract (unchanged):
  retrieve_topk(query, k, filters) -> List[Tuple[doc_row, chunk_row]]
  Same format consumed by rag_chain.answer()
"""

from __future__ import annotations
import os
import re
import logging
import time
from typing import Any, Dict, List, Tuple, Optional, Sequence
from datetime import datetime
from pathlib import Path

import numpy as np
import psycopg
from psycopg import sql as psql
from pgvector.psycopg import register_vector, Vector
from .db_guard import get_db_url

logger = logging.getLogger(__name__)

# ============================================================
# CONFIG
# ============================================================
DEFAULT_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
S3_BUCKET = (os.getenv("S3_BUCKET") or "").strip()
S3_REGION = (
    os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-southeast-2"
).strip()
S3_PRESIGN_TTL = int(os.getenv("S3_PRESIGN_TTL", "900"))

# Search settings
DENSE_TOP_K = 20       # Dense candidates
BM25_TOP_K = 20        # BM25 candidates
HOSPITAL_SLOTS = 5     # Reserved hospital slots in two-stage search
BM25_BOOST_WEIGHT = 0.3  # Weight for BM25 rank-weighted reranking

# Cross-encoder DISABLED — hurts medical docs, proven in ablation
ENABLE_CROSS_ENCODER = False

logger.info(
    f"Retrieval config: hybrid search (exact cosine + BM25 boost, "
    f"cross_encoder={ENABLE_CROSS_ENCODER})"
)

# ============================================================
# S3 PRESIGNING (unchanged from original)
# ============================================================
_s3_client = None


def _s3():
    global _s3_client
    if _s3_client is None:
        try:
            import boto3
            from botocore.config import Config
        except Exception as e:
            raise RuntimeError(
                "boto3/botocore are required for S3 document retrieval."
            ) from e
        _s3_client = boto3.client(
            "s3", region_name=S3_REGION, config=Config(signature_version="s3v4")
        )
    return _s3_client


def _resolve_url(u: Optional[str]) -> Optional[str]:
    if not u:
        return u
    u = u.strip()
    if u.startswith("s3://"):
        path = u[len("s3://"):]
        if "/" in path:
            bucket, key = path.split("/", 1)
        else:
            bucket, key = (S3_BUCKET, path)
        if not bucket or not key:
            return u
        try:
            client = _s3()
            return client.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": key},
                ExpiresIn=S3_PRESIGN_TTL,
            )
        except Exception as e:
            logger.warning("S3 presign failed; returning raw URL: %r", e)
            return u
    return u


# ============================================================
# DB CONNECTION
# ============================================================
def _db_connect() -> psycopg.Connection:
    """Connect and ensure exact cosine search (no ivfflat)."""
    url = get_db_url()
    conn = psycopg.connect(url, autocommit=True)
    register_vector(conn)

    # Drop ivfflat index if it exists — exact search at 4K chunks is <10ms
    # and avoids ANN approximation errors that caused hospital chunk misses
    with conn.cursor() as cur:
        cur.execute("DROP INDEX IF EXISTS idx_chunks_embedding_cos;")

    return conn


# ============================================================
# EMBEDDING MODEL (singleton)
# ============================================================
_embedder = None


def _embedder_model():
    global _embedder
    if _embedder is None:
        try:
            from sentence_transformers import SentenceTransformer
        except Exception as e:
            raise RuntimeError(
                "sentence-transformers (and torch) are required for embeddings."
            ) from e
        _embedder = SentenceTransformer(DEFAULT_MODEL)
    return _embedder


def _embed_query(q: str) -> List[float]:
    model = _embedder_model()
    vec = model.encode(q, normalize_embeddings=True)
    return np.asarray(vec, dtype=np.float32).tolist()


# ============================================================
# QUERY PREPROCESSING (for BM25)
# ============================================================
QUERY_STOPWORDS = {
    'what', 'how', 'why', 'when', 'where', 'which', 'who', 'whom',
    'is', 'are', 'was', 'were', 'be', 'been', 'being',
    'do', 'does', 'did', 'will', 'would', 'could', 'should', 'can',
    'have', 'has', 'had', 'may', 'might', 'shall',
    'the', 'a', 'an', 'and', 'or', 'but', 'if', 'of', 'at', 'by',
    'for', 'with', 'to', 'from', 'in', 'on', 'it', 'its',
    'this', 'that', 'these', 'those', 'not', 'no', 'as', 'so',
    'than', 'too', 'very', 'just', 'also', 'your', 'you', 'they',
    'them', 'their', 'we', 'our', 'i', 'me', 'my', 'he', 'she',
    'about', 'up', 'out', 'into', 'over', 'after', 'before',
    'between', 'under', 'during', 'through', 'tell', 'know',
    'there', 'any', 'some', 'get', 'make', 'like', 'need',
    'mean', 'way', 'ways', 'help', 'thing', 'things',
    'start', 'most', 'common', 'much', 'many', 'more',
}


def _preprocess_query_for_bm25(query: str) -> str:
    """Strip stopwords from query for cleaner BM25 matching."""
    text = query.lower().strip()
    text = re.sub(r'[^\w\s\-]', ' ', text)
    words = [w for w in text.split() if w not in QUERY_STOPWORDS and len(w) > 1]
    return ' '.join(words) if words else query


# ============================================================
# SIGNAL 1: DENSE SEARCH (exact cosine, two-stage for hospital)
# ============================================================
def _run_dense_query(
    conn, query_embedding, where_sql: str, extra_params: list, top_k: int
) -> List[Dict]:
    """Execute one dense search pass and return raw result dicts."""
    params = [Vector(query_embedding)]
    params.extend(extra_params)

    query_sql = f"""
        SELECT
            c.chunk_id, c.doc_id, c.text, c.embed_text,
            c.heading, c.subheadings, c.breadcrumb, c.keywords,
            d.source_type, d.hospital_id, d.doc_title,
            d.source_name, d.url, d.meta AS doc_meta,
            c.meta AS chunk_meta,
            (c.embedding <=> %s) AS distance
        FROM chunks c
        JOIN docs d ON d.doc_id = c.doc_id
        WHERE {where_sql}
        ORDER BY distance ASC
        LIMIT %s
    """
    params.append(top_k)

    with conn.cursor() as cur:
        cur.execute(query_sql, params)
        rows = cur.fetchall()

    results = []
    for row in rows:
        results.append({
            "chunk_id": row[0],
            "doc_id": row[1],
            "text": row[2],
            "embed_text": row[3],
            "heading": row[4],
            "subheadings": row[5],
            "breadcrumb": row[6],
            "keywords": row[7],
            "source_type": row[8],
            "hospital_id": row[9],
            "doc_title": row[10],
            "source_name": row[11],
            "url": row[12],
            "doc_meta": row[13],
            "chunk_meta": row[14],
            "dense_distance": float(row[15]),
            "dense_similarity": 1.0 - float(row[15]),
        })
    return results


def _dense_search(
    conn,
    query_embedding: List[float],
    top_k: int = DENSE_TOP_K,
    hospital_id: Optional[str] = None,
) -> List[Dict]:
    """
    Exact cosine similarity search.

    TWO-STAGE when hospital_id is set:
      Stage 1: search ONLY this hospital's chunks -> up to HOSPITAL_SLOTS
      Stage 2: search ONLY national chunks -> fill remaining slots
      Merge:   hospital results first, then national (deduped)
    """
    if not hospital_id:
        return _run_dense_query(conn, query_embedding, "TRUE", [], top_k)

    # Stage 1: hospital chunks ONLY
    hospital_results = _run_dense_query(
        conn, query_embedding,
        "d.source_type = 'hospital' AND d.hospital_id = %s",
        [hospital_id],
        HOSPITAL_SLOTS,
    )

    # Stage 2: national chunks — fill remaining slots
    national_slots = top_k - len(hospital_results)
    national_results = _run_dense_query(
        conn, query_embedding,
        "d.source_type = 'national'",
        [],
        national_slots,
    )

    # Merge: hospital first, then national (deduped)
    seen = set(r["chunk_id"] for r in hospital_results)
    merged = list(hospital_results)
    for r in national_results:
        if r["chunk_id"] not in seen:
            merged.append(r)
            seen.add(r["chunk_id"])

    return merged[:top_k]


# ============================================================
# SIGNAL 2: BM25 SEARCH (tsvector with preprocessed query)
# ============================================================
def _bm25_search(
    conn,
    query: str,
    top_k: int = BM25_TOP_K,
    hospital_id: Optional[str] = None,
) -> List[Dict]:
    """BM25 full-text search with query preprocessing."""
    cleaned_query = _preprocess_query_for_bm25(query)

    where_clauses = ["c.search_vector @@ query"]
    params = [cleaned_query]

    if hospital_id:
        where_clauses.append(
            "(d.source_type = 'national' OR "
            "(d.source_type = 'hospital' AND d.hospital_id = %s))"
        )
        params.append(hospital_id)

    where_sql = " AND ".join(where_clauses)

    query_sql = f"""
        SELECT
            c.chunk_id, c.doc_id, c.text,
            d.source_type, d.hospital_id, d.doc_title,
            ts_rank_cd(c.search_vector, query, 32) AS bm25_rank
        FROM chunks c
        JOIN docs d ON d.doc_id = c.doc_id,
             websearch_to_tsquery('english', %s) query
        WHERE {where_sql}
        ORDER BY bm25_rank DESC
        LIMIT %s
    """
    params.append(top_k)

    with conn.cursor() as cur:
        try:
            cur.execute(query_sql, params)
            rows = cur.fetchall()
        except Exception:
            conn.rollback() if not conn.autocommit else None
            query_sql_fb = query_sql.replace("websearch_to_tsquery", "plainto_tsquery")
            cur.execute(query_sql_fb, params)
            rows = cur.fetchall()

    return [
        {"chunk_id": row[0], "bm25_rank": float(row[6])}
        for row in rows
    ]


# ============================================================
# FUSION: Dense-primary with rank-weighted BM25 rerank
# ============================================================
def _boost_dense_with_bm25(
    dense_results: List[Dict],
    bm25_results: List[Dict],
    boost_weight: float = BM25_BOOST_WEIGHT,
    top_k: int = 10,
) -> List[Dict]:
    """
    Dense-primary reranking.
    Score = 1/(dense_rank) + boost_weight * 1/(bm25_rank)
    BM25 can only HELP (push up), never HURT (push down).
    """
    bm25_rank_map = {}
    for rank, r in enumerate(bm25_results):
        bm25_rank_map[r["chunk_id"]] = rank + 1

    scored = []
    for rank, result in enumerate(dense_results):
        cid = result["chunk_id"]
        dense_score = 1.0 / (rank + 1)

        bm25_rank = bm25_rank_map.get(cid)
        bm25_score = boost_weight * (1.0 / bm25_rank) if bm25_rank else 0.0

        result["rrf_score"] = dense_score + bm25_score
        result["dense_rank"] = rank + 1
        result["bm25_rank"] = bm25_rank
        result["in_bm25"] = bm25_rank is not None

        scored.append((result["rrf_score"], result))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [r for _, r in scored[:top_k]]


# ============================================================
# MAP RESULTS TO rag_chain FORMAT (doc_row, chunk_row)
# ============================================================
def _map_to_rag_format(
    results: List[Dict],
) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """
    Convert search results to the (doc_row, chunk_row) tuple format
    expected by rag_chain.answer().

    This is the API contract between retrieval and the rest of the pipeline.
    """
    out: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for r in results:
        doc_row: Dict[str, Any] = {
            "id": r.get("doc_id"),
            "title": r.get("doc_title"),
            "source_type": r.get("source_type"),
            "hospital_id": r.get("hospital_id"),
            "source_name": r.get("source_name"),
            "media_type": "document",
            "source_year": None,
            "source_month": None,
            "source_date_precision": "unknown",
            "url": _resolve_url(r.get("url")),
            "meta": r.get("doc_meta") or {},
        }

        text = (r.get("text") or "").strip()
        chunk_row: Dict[str, Any] = {
            "id": r.get("chunk_id"),
            "text": text,
            "content": text,
            "heading": r.get("heading"),
            "meta": r.get("chunk_meta") or {},
        }
        out.append((doc_row, chunk_row))
    return out


# ============================================================
# PUBLIC API — called by rag_chain.answer()
# ============================================================
def retrieve_topk(
    query: str,
    k: int,
    filters: Dict[str, Any],
    original_query: Optional[str] = None,
) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """
    Hybrid search: dense (exact cosine, two-stage hospital) + BM25 boost.

    Args:
        query:          Search query (may be rewritten by rewriter)
        k:              Number of results to return
        filters:        Dict with optional hospital_id, source_types
        original_query: Original user query (for logging only)

    Returns:
        List of (doc_row, chunk_row) tuples, same format as before.
    """
    t0 = time.time()

    hospital_id: Optional[str] = filters.get("hospital_id") or None

    conn = _db_connect()
    try:
        # Signal 1: Dense search (PRIMARY — exact cosine, two-stage hospital)
        query_embedding = _embed_query(query)
        dense_results = _dense_search(
            conn, query_embedding, top_k=DENSE_TOP_K, hospital_id=hospital_id
        )

        # Signal 2: BM25 search (BOOST — preprocessed query, keywords at weight A)
        bm25_results = _bm25_search(
            conn, query, top_k=BM25_TOP_K, hospital_id=hospital_id
        )

        # Fusion: rank-weighted BM25 rerank on dense results
        fused = _boost_dense_with_bm25(
            dense_results, bm25_results, top_k=max(k, 5)
        )

        # Take top-k
        final = fused[:k]

    finally:
        conn.close()

    # Map to rag_chain format
    mapped = _map_to_rag_format(final)

    elapsed_ms = int((time.time() - t0) * 1000)

    # Debug logging
    _log_retrieval(
        query, original_query, k, filters, hospital_id,
        dense_results, bm25_results, final, mapped, elapsed_ms
    )

    return mapped


def _log_retrieval(
    query, original_query, k, filters, hospital_id,
    dense_results, bm25_results, final, mapped, elapsed_ms
):
    """Write retrieval debug log."""
    log_dir = Path("data/log_files")
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "retrieval_debug_latest-query.log"

    try:
        with open(log_file, "w", encoding="utf-8") as f:
            f.write("=" * 80 + "\n")
            f.write(f"Timestamp: {datetime.now().isoformat()}\n")
            f.write(f"Search: hybrid (exact cosine + BM25 boost)\n")

            if original_query and original_query != query:
                f.write(f"Original Query: {original_query}\n")
                f.write(f"Rewritten Query: {query}\n")
            else:
                f.write(f"Query: {query}\n")

            f.write(f"k={k}, hospital_id={hospital_id}\n")
            f.write(f"Dense: {len(dense_results)} candidates | "
                    f"BM25: {len(bm25_results)} candidates | "
                    f"Final: {len(final)} results\n")

            if hospital_id:
                hosp_in_dense = sum(
                    1 for r in dense_results if r.get("source_type") == "hospital"
                )
                f.write(f"Two-stage: {hosp_in_dense} hospital + "
                        f"{len(dense_results) - hosp_in_dense} national\n")

            f.write(f"Latency: {elapsed_ms}ms\n\n")

            for i, (doc, chunk) in enumerate(mapped, 1):
                preview = (chunk.get("text") or "")[:200].replace("\n", " ")
                r = final[i - 1] if i <= len(final) else {}
                f.write(f"[{i}] doc_id: {doc.get('id')}\n")
                f.write(f"    source_type: {doc.get('source_type')}\n")
                f.write(f"    hospital_id: {doc.get('hospital_id')}\n")
                f.write(f"    title: {doc.get('title')}\n")
                f.write(f"    heading: {chunk.get('heading')}\n")
                f.write(f"    dense_rank: {r.get('dense_rank')} | "
                        f"bm25_rank: {r.get('bm25_rank')} | "
                        f"score: {r.get('rrf_score', 0):.4f}\n")
                f.write(f"    preview: {preview}...\n\n")

            f.write("=" * 80 + "\n\n")
    except Exception as e:
        logger.warning("Failed to write retrieval debug log: %r", e)


def log_generated_answer(answer_text: str, latency_ms: Optional[int] = None) -> None:
    """Append generated answer to the retrieval debug log."""
    log_file = Path("data/log_files") / "retrieval_debug_latest-query.log"
    if not log_file.exists():
        return

    try:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write("=" * 80 + "\n")
            f.write("GENERATED ANSWER\n")
            f.write("=" * 80 + "\n")
            if latency_ms is not None:
                f.write(f"Latency: {latency_ms}ms\n\n")
            f.write(f"{answer_text}\n\n")
            f.write("=" * 80 + "\n")
    except Exception:
        pass
