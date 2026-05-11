from __future__ import annotations
from typing import Optional, List, Any, Dict
from pydantic import BaseModel


class FlagIn(BaseModel):
    # Both fields are optional — providing either one is sufficient (conversation_id preferred)
    conversation_id: Optional[str] = None
    session_id: Optional[str] = None  # kept for compatibility/analytics; not required

    user_id: Optional[str] = None
    prompt_id: Optional[str] = None

    query_text: Optional[str] = None
    answer_text: Optional[str] = None
    citations: Optional[List[Any]] = None
    router_prompt: Optional[str] = None
    moderation: Optional[Dict[str, Any]] = None
    latency_ms: Optional[int] = None
    k_used: Optional[int] = None

    reason_code: str
    notes: Optional[str] = None


class FlagOut(BaseModel):
    flag_id: str
