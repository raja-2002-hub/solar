"""
Migrate local pgvector data → Aurora Serverless v2 (PostgreSQL).

Usage (inside container or venv with deps):
  python -m scripts.migrate_to_aurora --batch-size 2000 --validate

Env (from .env):
  LOCAL_DATABASE_URL=postgresql://raguser:ragpass@db:5432/rag
  AURORA_URL=postgresql://<user>:<pw>@<writer-endpoint>:5432/<db>?sslmode=require

Notes:
- Applies schema to Aurora via Alembic (DATABASE_URL=AURORA_URL).
- Copies data docs/chunks/flags and validates row counts (optional).
- NEW: runs a flags backfill so conversation_id is populated after data copy.
"""

from __future__ import annotations
import os
import argparse
import time
from typing import Tuple, cast

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.abc import Query
from psycopg.types.json import Json
from pgvector.psycopg import register_vector, Vector
import subprocess

# Reuse DB URL resolver for both sides when helpful
from src.solara_ds.db_guard import get_db_url as get_target_url
from scripts.utils import normalize_db_url


def _connect(url: str, autocommit: bool = True) -> psycopg.Connection:
    conn = psycopg.connect(url)
    conn.autocommit = autocommit
    register_vector(conn)
    return conn


def _source_url() -> str:
    # Always use local DSN for source
    url = normalize_db_url(
        os.getenv("LOCAL_DATABASE_URL", "postgresql://raguser:ragpass@db:5432/rag")
    )
    if not url.startswith("postgresql://"):
        raise RuntimeError("Invalid LOCAL_DATABASE_URL for source.")
    return url


def _target_url() -> str:
    # Force aurora mode for target resolution
    os.environ.setdefault("DB_MODE", "aurora")
    return get_target_url()


def _json(v, default):
    """Wrap dict/list as Json for psycopg3; supply default when None."""
    if v is None:
        v = default
    return Json(v) if isinstance(v, (dict, list)) else v


def _count(conn: psycopg.Connection, table: str) -> int:
    with conn.cursor() as cur:
        cur.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(table)))
        row = cur.fetchone()
        return int(row[0]) if row else 0


def _copy_table_docs(
    src: psycopg.Connection, dst: psycopg.Connection, batch: int
) -> Tuple[int, int]:
    cols = (
        "doc_id",
        "source_type",
        "hospital_id",
        "source_name",
        "source_year",
        "source_month",
        "source_date_precision",
        "source_date_raw",
        "category",
        "topic",
        "url",
        "media_type",
        "meta",
        "ingested_at",
    )
    sel = f"SELECT {', '.join(cols)} FROM docs ORDER BY doc_id"
    ins = f"""
        INSERT INTO docs ({', '.join(cols)})
        VALUES ({', '.join(['%s']*len(cols))})
        ON CONFLICT (doc_id) DO UPDATE SET
          source_type=EXCLUDED.source_type,
          hospital_id=EXCLUDED.hospital_id,
          source_name=EXCLUDED.source_name,
          source_year=EXCLUDED.source_year,
          source_month=EXCLUDED.source_month,
          source_date_precision=EXCLUDED.source_date_precision,
          source_date_raw=EXCLUDED.source_date_raw,
          category=EXCLUDED.category,
          topic=EXCLUDED.topic,
          url=EXCLUDED.url,
          media_type=EXCLUDED.media_type,
          meta=EXCLUDED.meta
    """
    moved = 0
    with src.cursor(row_factory=dict_row) as s, dst.cursor() as d:
        s.execute(cast(Query, sel))
        rows = s.fetchmany(batch)
        while rows:
            params = [
                (
                    r.get("doc_id"),
                    r.get("source_type"),
                    r.get("hospital_id"),
                    r.get("source_name"),
                    r.get("source_year"),
                    r.get("source_month"),
                    r.get("source_date_precision"),
                    r.get("source_date_raw"),
                    r.get("category"),
                    r.get("topic"),
                    r.get("url"),
                    r.get("media_type"),
                    _json(r.get("meta"), {}),  # JSONB
                    r.get("ingested_at"),
                )
                for r in rows
            ]
            d.executemany(cast(Query, ins), params)
            moved += len(rows)
            rows = s.fetchmany(batch)
    return moved, 0


def _copy_table_chunks(
    src: psycopg.Connection, dst: psycopg.Connection, batch: int
) -> Tuple[int, int]:
    cols = (
        "chunk_id",
        "doc_id",
        "text",
        "start_sec",
        "end_sec",
        "caption_type",
        "embedding",
        "meta",
        "created_at",
    )
    sel = f"SELECT {', '.join(cols)} FROM chunks ORDER BY doc_id, chunk_id"
    ins = f"""
        INSERT INTO chunks ({', '.join(cols)})
        VALUES ({', '.join(['%s']*len(cols))})
        ON CONFLICT (chunk_id) DO NOTHING
    """
    moved = 0
    with src.cursor(row_factory=dict_row) as s, dst.cursor() as d:
        s.execute(cast(Query, sel))
        rows = s.fetchmany(batch)
        while rows:
            params = []
            for r in rows:
                emb = r.get("embedding")
                if emb is not None and not isinstance(emb, Vector):
                    emb = Vector(list(emb))
                params.append(
                    (
                        r.get("chunk_id"),
                        r.get("doc_id"),
                        r.get("text"),
                        r.get("start_sec"),
                        r.get("end_sec"),
                        r.get("caption_type"),
                        emb,  # vector(384)
                        _json(r.get("meta"), {}),  # JSONB
                        r.get("created_at"),
                    )
                )
            d.executemany(cast(Query, ins), params)
            moved += len(rows)
            rows = s.fetchmany(batch)
    return moved, 0


def _copy_table_flags(
    src: psycopg.Connection, dst: psycopg.Connection, batch: int
) -> Tuple[int, int]:
    # Keep legacy column set; prompt_id/conversation_id will be backfilled later
    cols = (
        "flag_id",
        "session_id",
        "user_id",
        "query_text",
        "answer_text",
        "citations",
        "router_prompt",
        "moderation",
        "latency_ms",
        "k_used",
        "reason_code",
        "notes",
        "created_at",
    )
    sel = f"SELECT {', '.join(cols)} FROM flags ORDER BY created_at"
    ins = f"""
        INSERT INTO flags ({', '.join(cols)})
        VALUES ({', '.join(['%s']*len(cols))})
        ON CONFLICT (flag_id) DO NOTHING
    """
    moved = 0
    with src.cursor(row_factory=dict_row) as s, dst.cursor() as d:
        try:
            s.execute(cast(Query, sel))
        except Exception as e:
            print(f"(!) Skipping flags (no table?) : {e}")
            return 0, 0
        rows = s.fetchmany(batch)
        while rows:
            params = [
                (
                    r.get("flag_id"),
                    r.get("session_id"),
                    r.get("user_id"),
                    r.get("query_text"),
                    r.get("answer_text"),
                    _json(r.get("citations"), []),  # JSONB
                    r.get("router_prompt"),
                    _json(r.get("moderation"), {}),  # JSONB
                    r.get("latency_ms"),
                    r.get("k_used"),
                    r.get("reason_code"),
                    r.get("notes"),
                    r.get("created_at"),
                )
                for r in rows
            ]
            d.executemany(cast(Query, ins), params)
            moved += len(rows)
            rows = s.fetchmany(batch)
    return moved, 0


def _apply_schema_with_alembic(target_url: str) -> None:
    print("→ Applying schema via Alembic on target...")
    env = os.environ.copy()
    env["DATABASE_URL"] = target_url
    subprocess.check_call(["sh", "-lc", "cd /app/api && alembic upgrade head"], env=env)
    print("✓ Schema applied via Alembic.")


def _backfill_flags_conversation_id(target_url: str) -> None:
    """Populate flags.conversation_id from flags.session_id when safe to cast."""
    print("→ Backfilling flags.conversation_id from session_id (safe cast)...")
    with _connect(target_url) as conn, conn.cursor() as cur:
        cur.execute(
            r"""
            UPDATE flags f
               SET conversation_id = c.conversation_id
              FROM conversations c
             WHERE f.conversation_id IS NULL
               AND f.session_id IS NOT NULL
               AND f.session_id ~* '^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$'
               AND f.session_id::uuid = c.conversation_id;
            """
        )
    print("✓ Backfill complete.")


def migrate(
    batch_size: int = 1000,
    schema: bool = True,
    data: bool = True,
    validate: bool = True,
):
    src_url = _source_url()
    tgt_url = _target_url()

    print(f"SOURCE: {src_url}")
    print(f"TARGET: {tgt_url}")

    # Quick pgvector check on target (optional; Alembic also ensures it)
    with _connect(src_url) as src, _connect(tgt_url) as dst:
        with dst.cursor(row_factory=dict_row) as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            cur.execute("SELECT extversion FROM pg_extension WHERE extname='vector';")
            row = cur.fetchone()
            got = row["extversion"] if row and "extversion" in row else None
            print(f"✓ Target pgvector version: {got or 'unknown'}")

    if schema:
        _apply_schema_with_alembic(tgt_url)

    if not data:
        print("Schema-only mode. Done.")
        return

    # Copy data
    with _connect(src_url) as src, _connect(tgt_url) as dst:
        t0 = time.time()
        m_docs, _ = _copy_table_docs(src, dst, batch_size)
        m_chunks, _ = _copy_table_chunks(src, dst, batch_size)
        m_flags, _ = _copy_table_flags(src, dst, batch_size)
        print(
            f"✓ Copied docs={m_docs}, chunks={m_chunks}, flags={m_flags} in {time.time()-t0:.1f}s"
        )

    # NEW: run backfill after data exists on target
    _backfill_flags_conversation_id(tgt_url)

    if validate:
        with _connect(src_url) as s, _connect(tgt_url) as d:
            s_docs = _count(s, "docs")
            d_docs = _count(d, "docs")
            s_chunks = _count(s, "chunks")
            d_chunks = _count(d, "chunks")
            print(
                f"✓ Validate counts: docs {s_docs} -> {d_docs} | chunks {s_chunks} -> {d_chunks}"
            )
            ok = (s_docs == d_docs) and (s_chunks == d_chunks)
            if not ok:
                raise SystemExit("❌ Validation failed: row counts mismatch")
            print("✓ Validation OK")


def main():
    ap = argparse.ArgumentParser(description="Migrate local pgvector data to Aurora")
    ap.add_argument("--schema-only", action="store_true", help="Apply schema only")
    ap.add_argument("--data-only", action="store_true", help="Transfer data only")
    ap.add_argument(
        "--validate", action="store_true", help="Validate row counts after migrate"
    )
    ap.add_argument(
        "--batch-size", type=int, default=1000, help="Batch size (default 1000)"
    )
    args = ap.parse_args()

    do_schema = True
    do_data = True
    if args.schema_only:
        do_data = False
    if args.data_only:
        do_schema = False
        do_data = True

    migrate(
        batch_size=args.batch_size,
        schema=do_schema,
        data=do_data,
        validate=args.validate,
    )


if __name__ == "__main__":
    main()
