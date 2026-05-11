"""
Flags endpoints:
- POST /ai/flags  : persist a flag row (with redaction) + optional webhook
- GET  /ai/flags  : lightweight retrieval for QA sanity checks (safe subset)

Design for testability:
- Do NOT import heavy DB drivers at module import time.
  We import psycopg *inside* get_conn() so unit tests can run without psycopg installed.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from src.solara_ds.models_flag import FlagIn, FlagOut
from src.solara_ds.notifier import notify_flag
from src.solara_ds.redaction import redact_text
from src.solara_ds.flags_repo import save_flag  # keep lightweight import
from src.solara_ds.db_guard import get_db_url
from uuid import UUID

router = APIRouter()


def get_conn():
    """
    Yield a scoped psycopg connection.

    IMPORTANT:
    - We import psycopg *inside* this function to avoid requiring the driver at import time.
      Unit tests monkeypatch this dependency with a DummyConn.
    """
    import psycopg  # lazy import for testability

    conn = psycopg.connect(get_db_url())
    try:
        # ensure pgvector adapter
        from pgvector.psycopg import register_vector

        register_vector(conn)
    except Exception:
        pass
    try:
        yield conn
    finally:
        conn.close()


def _redact_flag_payload(p: dict) -> dict:
    """Redact only text-bearing fields before DB insert and webhook."""
    for k in ("query_text", "answer_text", "notes", "router_prompt"):
        if p.get(k):
            p[k] = redact_text(p[k])
    return p


def _as_uuid_or_none(v):
    try:
        return str(UUID(str(v)))
    except Exception:
        return None


@router.post("/flags", response_model=FlagOut)
async def post_flag(request: Request, conn=Depends(get_conn)):
    """
    Persist a user-submitted flag. On success:
      - commit the row
      - fire-and-forget a webhook notification (if configured)
    """
    try:
        # 1) Read the raw payload (not yet validated)
        payload = await request.json()

        # 2) Check ownership first (if both conversation_id/session_id and user_id are present)
        conv_raw = payload.get("conversation_id") or payload.get("session_id")
        conv_id = _as_uuid_or_none(conv_raw)
        u_id = payload.get("user_id")

        if conv_id and u_id:
            from psycopg.rows import tuple_row

            with conn.cursor(row_factory=tuple_row) as cur:
                cur.execute(
                    "SELECT 1 FROM conversations WHERE conversation_id = %s::uuid AND user_id = %s LIMIT 1",
                    (conv_id, u_id),
                )
                if cur.fetchone() is None:
                    # ⛔️ Return 403 before hitting Pydantic 422
                    raise HTTPException(
                        status_code=403,
                        detail="Forbidden: conversation does not belong to this user.",
                    )

        # 3) If passed, then redact + validate with Pydantic
        payload = _redact_flag_payload(dict(payload))
        payload["conversation_id"] = conv_id  # Ensure it is normalized

        data = FlagIn(**payload)  # ← validate here

        # 4) Persist
        fid = save_flag(conn, data.model_dump())
        conn.commit()

        # 5) Notify webhook (fire-and-forget)
        notify_flag(payload)
        return {"flag_id": fid}

    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/flags")
def list_flags(limit: int = 50, conn=Depends(get_conn)):
    """
    Minimal retrievable endpoint for QA/DS to verify inserts.
    Returns a safe subset of fields (no long texts).
    """
    from psycopg.rows import dict_row  # lazy import here

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT
              flag_id,
              created_at,
              session_id,          -- compat (may be non-null)
              conversation_id,
              prompt_id,
              user_id,
              reason_code,
              router_prompt,
              latency_ms,
              k_used
            FROM flags
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        return cur.fetchall()
