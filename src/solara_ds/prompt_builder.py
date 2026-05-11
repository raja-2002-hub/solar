from __future__ import annotations
import os
from typing import List, Dict

ALLOWED_ROLES = {"user", "assistant"}


def _coerce_history(history: List[Dict]) -> List[Dict]:
    """Keep only {role in {'user','assistant'}, content as str}, drop empties."""
    safe = []
    for h in history or []:
        role = (h.get("role") or "").strip().lower()
        if role not in ALLOWED_ROLES:
            continue
        content = str(h.get("content") or "").strip()
        if not content:
            continue
        safe.append({"role": role, "content": content})
    return safe


def _cap(history: List[Dict], max_messages: int) -> List[Dict]:
    """Keep the last N turns (oldest→newest order after cap)."""
    if max_messages is None or max_messages <= 0:
        return history
    # History is already oldest→newest if the client behaved; we just cap from the end
    return history[-max_messages:]


def build_messages(history: List[Dict], system: str, user_prompt: str) -> List[Dict]:
    """
    Single assembly point for all LLM chat calls.

    Order:
        1) system
        2) history (oldest → newest), filtered and capped
        3) user

    Caps:
        HISTORY_CAP (env, default 16) caps the number of *history* messages only.
        System and user are always included.

    Important:
        - All inputs MUST be pre-redacted by callers.
        - Do not log the returned messages anywhere.
    """
    # Read cap (history only)
    history_cap = int(os.getenv("HISTORY_CAP", "16"))

    # Normalise and cap history
    norm = _coerce_history(history)
    kept = _cap(norm, history_cap)

    # Assemble in final order
    msgs: List[Dict] = []
    if system:
        msgs.append({"role": "system", "content": str(system)})
    msgs.extend(kept)
    msgs.append({"role": "user", "content": str(user_prompt)})

    return msgs
