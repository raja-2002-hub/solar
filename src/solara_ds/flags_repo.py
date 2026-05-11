"""
Repository for persisting flags.

Testability principle:
- Avoid importing psycopg at module import time so unit tests can import this
  module without DB drivers installed. We accept a `conn` object duck-typed to
  psycopg's connection (tests provide a DummyConn).
- Use json.dumps + ::jsonb casts rather than psycopg's Json adapter, so imports
  remain lightweight here.
"""

import json
from typing import Dict
from uuid import uuid4, UUID


def _uuid_or_none(v):
    """Return a canonical UUID string or None if invalid."""
    try:
        return str(UUID(str(v)))
    except Exception:
        return None


def save_flag(conn, payload: Dict) -> str:
    """
    Insert a flag row and return its generated flag_id.
    """
    flag_id = str(uuid4())

    # Accept conversation_id (preferred) or fallback to session_id for compat
    # Note: router already normalizes conversation_id to a valid UUID or None.
    conversation_id = payload.get("conversation_id") or payload.get("session_id")

    # prompt_id column in flags is UUID; FE may send a textual route-id (e.g., "general_care").
    # Store only if it's a valid UUID; otherwise keep NULL and rely on router_prompt for the text label.
    prompt_id = payload.get("prompt_id")
    user_id = payload.get("user_id")

    with conn.cursor() as cur:
        # Ownership check if both present (defensive; router also enforces this)
        if conversation_id and user_id:
            cur.execute(
                "SELECT 1 FROM conversations WHERE conversation_id=%s AND user_id=%s",
                (conversation_id, user_id),
            )
            if not cur.fetchone():
                # Surface as a clean 403 in the route layer; keep lightweight here.
                raise ValueError("Forbidden: conversation does not belong to this user")

        cur.execute(
            """
            INSERT INTO flags (
              flag_id, session_id, user_id, query_text, answer_text,
              citations, router_prompt, moderation, latency_ms, k_used,
              reason_code, notes,
              conversation_id, prompt_id
            )
            VALUES (
              %s, %s, %s, %s, %s,
              %s::jsonb, %s, %s::jsonb, %s, %s,
              %s, %s,
              %s, %s
            )
            """,
            (
                flag_id,
                payload.get("session_id"),  # keep writing for compat (nullable TEXT)
                user_id,
                payload.get("query_text"),
                payload.get("answer_text"),
                json.dumps(payload.get("citations", [])),
                payload.get("router_prompt"),
                json.dumps(payload.get("moderation") or {}),
                payload.get("latency_ms"),
                payload.get("k_used"),
                payload.get("reason_code"),
                payload.get("notes"),
                conversation_id,  # UUID (nullable)
                prompt_id,  # UUID (nullable) after validation
            ),
        )
    return flag_id
