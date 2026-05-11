"""
Query embedding + SQL retrieval (top-k) for RAG demo (DEV-ONLY).

Usage:
  ALLOW_DB_DIRECT=1 docker compose exec api python -m scripts.search_db --q "uterine cancer" --k 3
  ALLOW_DB_DIRECT=1 docker compose exec api python -m scripts.search_db --q "..." --k 5
"""

from __future__ import annotations
import os
import sys
import argparse
from typing import Any, Dict, List, cast

import numpy as np
import psycopg
from psycopg.rows import dict_row
from psycopg.abc import Query
from pgvector.psycopg import register_vector, Vector
from sentence_transformers import SentenceTransformer

# --- DEV guard: disable DB-direct unless explicitly enabled ---
if os.getenv("ALLOW_DB_DIRECT", "0") != "1":
    print("⛔ DB-direct search is disabled. Use scripts/search_api.py (API).")
    print("   To enable for dev/demo: ALLOW_DB_DIRECT=1 ...")
    sys.exit(1)

# --- LOCAL-ONLY guard: block when Aurora mode is on ---
if os.getenv("DB_MODE", "").lower() == "aurora":
    sys.exit("⛔ search_db.py is local-only. Set DB_MODE=local to run this tool.")

DEFAULT_DB_URL = "postgresql://raguser:ragpass@db:5432/rag"
DEFAULT_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
DEFAULT_PROBES = int(os.getenv("PGVECTOR_PROBES", "0"))  # 0 = don't set
EXPECTED_DIM = int(os.getenv("EMBEDDING_DIM", "384"))


def embed_query(q: str, model_name: str) -> List[float]:
    try:
        model = SentenceTransformer(model_name)
    except Exception as e:
        sys.exit(f"Failed to load embedding model '{model_name}': {e}")
    vec = model.encode(q, normalize_embeddings=True)  # may be list/tensor/ndarray
    arr = np.asarray(vec, dtype=np.float32).ravel()
    if arr.size != EXPECTED_DIM:
        sys.exit(f"Expected {EXPECTED_DIM}-dim, got {arr.size}")
    return arr.tolist()


def db_connect() -> psycopg.Connection:
    url = os.getenv("LOCAL_DATABASE_URL", DEFAULT_DB_URL)
    if not url or not url.startswith("postgresql://"):
        sys.exit("Invalid LOCAL_DATABASE_URL (must start with 'postgresql://')")
    conn = psycopg.connect(url)
    register_vector(conn)
    return conn


def retrieve_topk(qvec: List[float], k: int) -> List[Dict[str, Any]]:
    """
    docs/chunks schema:
      docs(doc_id PK, source_name, source_year, source_month, source_date_precision, ...)
      chunks(chunk_id PK, doc_id FK->docs, text, embedding)
    """
    with db_connect() as conn:
        # set probes (parameterized to satisfy type checker)
        if DEFAULT_PROBES > 0:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL ivfflat.probes = %s;", (int(DEFAULT_PROBES),))

        sql_text = """
            SELECT
              d.source_name,
              d.source_year,
              d.source_month,
              d.source_date_precision,
              c.text AS chunk_text,
              (c.embedding <=> %s) AS dist
            FROM chunks c
            JOIN docs d ON d.doc_id = c.doc_id
            WHERE c.embedding IS NOT NULL
            ORDER BY dist ASC
            LIMIT %s
        """
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                cast(Query, sql_text), [Vector(qvec), k]
            )  # RHS typed as pgvector
            return list(cur.fetchall())


def _format_date(y: int | None, m: int | None, precision: str | None) -> str:
    if not y:
        return "n.d."
    if precision == "month" and m and 1 <= m <= 12:
        return f"{y:04d}-{m:02d}"
    return f"{y:04d}"


def truncate(s: str, limit: int = 500) -> str:
    s = (s or "").strip().replace("\n", " ")
    return s if len(s) <= limit else s[: limit - 1] + "…"


def main():
    ap = argparse.ArgumentParser(
        description="Query embedding + pgvector retrieval (top-k) [DEV-ONLY, docs/chunks]."
    )
    ap.add_argument("--q", "--query", dest="query", type=str, help="Query string")
    ap.add_argument("--k", type=int, default=3, help="Top-k (default: 3)")
    ap.add_argument(
        "--model",
        type=str,
        default=DEFAULT_MODEL,
        help=f"Embedding model (default: {DEFAULT_MODEL})",
    )

    args = ap.parse_args()
    if args.k <= 0:
        raise SystemExit("k must be > 0")

    query = args.query or input("Enter your query: ").strip()
    if not query:
        raise SystemExit("Empty query.")

    print(
        "\n🧪 [DEV-ONLY] Direct DB search (no safety/disclaimer). Do NOT use in production."
    )
    print(f"🔎 Query: {query}")
    print(f"🧠 Model: {args.model}")

    # 1) Embed the query (unit-normalized → cosine distance via <=>)
    qvec = embed_query(query, args.model)

    # 2) Retrieve top-k rows
    rows = retrieve_topk(qvec, args.k)

    if not rows:
        print(
            "\n(no results) – try running: docker compose exec api python -m scripts.ingest_demo\n"
        )
        return

    # 3) Pretty print
    print(f"\n🎯 Returned {len(rows)} row(s) (requested top-{args.k})")
    for i, r in enumerate(rows, start=1):
        date_str = _format_date(
            r.get("source_year"), r.get("source_month"), r.get("source_date_precision")
        )
        content = truncate(r.get("chunk_text") or "")
        dist = float(r.get("dist") or 0.0)
        sim = 1.0 - dist
        print(
            f"\n[{i}] {r.get('source_name') or 'Unknown Source'} — {date_str}  "
            f"(cosine_dist={dist:.4f}, cosine_sim={sim:.4f})"
        )
        print(f"    {content}")
    print()


if __name__ == "__main__":
    main()
