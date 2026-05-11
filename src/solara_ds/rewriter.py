from __future__ import annotations

import logging
import os
import re
import time
from typing import List, Dict

from .facade_llm import llm_chat

logger = logging.getLogger(__name__)

# === Config (override .env) ===
_COOLDOWN_SEC = int(os.getenv("REWRITER_COOLDOWN_SEC", "300"))  # 5 mins after 429
_MAX_OUT_CHARS = int(os.getenv("REWRITER_MAX_CHARS", "300"))  # limit rewrite length
_USE_LLM = os.getenv("ENABLE_REWRITER", "true").lower() in {"1", "true", "yes"}

# NEW: LLM params (env-driven, with safe defaults)
_REWRITER_MAX_TOKENS = int(os.getenv("REWRITER_MAX_TOKENS", "100"))
_REWRITER_TEMPERATURE = float(os.getenv("REWRITER_TEMPERATURE", "0.2"))


# state for circuit-breaker
_last_fail_ts: float | None = None

# === Prompt for LLM rewriter ===
REWRITE_PROMPT_TEMPLATE = """
You are a query expansion system. Your job is to rewrite user questions into better search queries.

DO NOT answer the question. DO NOT provide explanations or medical advice.
ONLY output a rewritten search query.

Instructions:
- Add relevant keywords and synonyms to improve search results
- Include context from conversation history if needed
- Keep it concise (1-2 sentences maximum)
- Output ONLY the rewritten query, nothing else

Conversation History:
{history}

Latest Question: {question}

Rewritten Query:
""".strip()

_END_MARKERS = [
    "Complete Query:",
    "Rewritten Query:",
    "Rewritten:",
    "Rewrite:",
]

# ---------- helpers ----------


def _format_history(history: List[Dict]) -> str:
    """Convert history -> easy messages"""
    if not history:
        return "No history available."
    formatted = []
    for turn in history:
        role = (turn.get("role") or "").title()
        content = turn.get("content") or ""
        if content.strip():
            formatted.append(f"{role}: {content}")
    return "\n".join(formatted) if formatted else "No history available."


def _cleanup_llm_text(s: str) -> str:
    """Keep only rewritten query (first line only)"""
    s = (s or "").strip()
    if not s:
        return s

    # Detect safety refusals and return empty string to trigger fallback
    refusal_patterns = [
        "cannot be provided for safety reasons",
        "consult a qualified healthcare professional",
        "i cannot provide",
        "i can't provide",
        "i'm not able to",
        "it would be best to contact your healthcare provider",
        "considering that i don't have access",
    ]
    s_lower = s.lower()
    if any(pattern in s_lower for pattern in refusal_patterns):
        logger.warning("Detected safety refusal in rewriter output, triggering fallback")
        return ""  # Return empty to trigger heuristic fallback

    # cut this block ```...```
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", s, flags=re.S)
    # if model repeatly send back prompt -> cut until the very end of marker
    low = s.lower()
    for mk in _END_MARKERS:
        idx = low.rfind(mk.lower())
        if idx != -1:
            s = s[idx + len(mk) :].strip()
            break
    # cut frequently words
    s = re.sub(r"^(Complete\s+)?Query\s*:?\s*", "", s, flags=re.I).strip()

    # NEW: Extract only first line before "Alternative Query:" or similar markers
    # This prevents multi-line outputs from degrading retrieval quality
    multi_line_markers = [
        "alternative query:",
        "alternative queries:",
        "or:",
        "\n-",  # bullet points
        "\n*",  # bullet points
        "\n\n",  # double newline
    ]
    first_line_end = len(s)
    for marker in multi_line_markers:
        idx = s.lower().find(marker)
        if idx != -1 and idx < first_line_end:
            first_line_end = idx

    # Also split on first newline if none of the markers found
    newline_idx = s.find("\n")
    if newline_idx != -1 and newline_idx < first_line_end:
        first_line_end = newline_idx

    s = s[:first_line_end].strip()

    # limited the length
    return s[:_MAX_OUT_CHARS].strip()


def _heuristic_rewrite(
    user_msg: str, last_turns: List[Dict], ctx_chars: int = 300
) -> str:
    """
    Optional LLM: for latest user-turn 1–2 to summarise wordings
    """
    if not last_turns:
        return user_msg
    recent_users = [
        t.get("content", "")
        for t in last_turns
        if (t.get("role", "").lower() == "user")
    ]
    recent_users = [s for s in recent_users if s.strip()][-2:]
    prefix = " ".join(recent_users).strip()[:ctx_chars]
    return f"{prefix} {user_msg}".strip() if prefix else user_msg


def _in_cooldown() -> bool:
    """Between breaking for LLM rewriter or not"""
    if _last_fail_ts is None:
        return False
    return (time.time() - _last_fail_ts) < _COOLDOWN_SEC


# ---------- public API ----------


def rewrite_question(user_msg: str, last_turns: List[Dict]) -> str:
    """
    Try using LLM rewriter if it was enabled or cooldown;
    If failed/was rate-limited → save time + fail then fallback to heuristic immediately
    """
    global _last_fail_ts

    # If not called LLM or in cooldown → use heuristic immediately
    if not _USE_LLM or _in_cooldown():
        out = _heuristic_rewrite(user_msg, last_turns)
        if _in_cooldown():
            logger.info("rewriter: using heuristic (cooldown active)")
        return out

    # use LLM rewriter
    try:
        formatted_history = _format_history(last_turns)
        prompt = REWRITE_PROMPT_TEMPLATE.format(
            history=formatted_history, question=user_msg
        )
        t0 = time.time()

        # SINGLE call; params come from env-backed constants
        response = llm_chat(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=_REWRITER_MAX_TOKENS,
            temperature=_REWRITER_TEMPERATURE,
        )
        latency_ms = int((time.time() - t0) * 1000)  # optional: use in logging

        rewritten = _cleanup_llm_text((response.get("text") or ""))

        if not rewritten:
            logger.warning("rewriter: empty LLM output → fallback heuristic")
            return _heuristic_rewrite(user_msg, last_turns)

        return rewritten

    except Exception as e:
        # If 429/Too Many Requests -> Cooldown
        msg = str(e)
        if "429" in msg or "Too Many Requests" in msg:
            _last_fail_ts = time.time()
            logger.error(
                "rewriter: LLM 429 → entering cooldown %ss, fallback heuristic",
                _COOLDOWN_SEC,
            )
        else:
            logger.error("rewriter: LLM error (%s) → fallback heuristic", e)
        return _heuristic_rewrite(user_msg, last_turns)
