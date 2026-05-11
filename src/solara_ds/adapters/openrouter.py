import os, time, requests
from typing import List, Dict, Any, Optional

_API = "https://openrouter.ai/api/v1/chat/completions"
_KEY = os.getenv("OPENROUTER_API_KEY")
_DEFAULT_MODEL = os.getenv("OPENROUTER_MODEL", "mistralai/mistral-7b-instruct:free")
_TIMEOUT = int(os.getenv("OPENROUTER_TIMEOUT_SEC", "60"))

def chat(
    messages: List[Dict[str, str]],
    max_tokens: int = 700,
    temperature: float = 0.3,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Send a chat completion request to OpenRouter.

    Args:
        messages: [{"role": "system"|"user"|"assistant", "content": "<text>"}]
        max_tokens: Max tokens to generate.
        temperature: Sampling temperature.
        model: Optional override; defaults to OPENROUTER_MODEL.

    Returns:
        Dict with text, usage, latency, and model_id fields, e.g.:
        {
            "text": str,
            "tokens_in": int,
            "tokens_out": int,
            "latency_ms": int,
            "model_id": str,
            "usage": {...}
        }
    """
    if not _KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    model = model or _DEFAULT_MODEL

    payload = {
        "model": model,
        "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
        "temperature": float(temperature),
        "max_tokens": int(max_tokens),
    }

    # Minimum required headers + optional best-practice headers
    headers = {
        "Authorization": f"Bearer {_KEY}",
        "Content-Type": "application/json",
        # Optional: For routing/analytics on OpenRouter:
        # "HTTP-Referer": os.getenv("OPENROUTER_REFERER", ""),
        # "X-Title": os.getenv("OPENROUTER_TITLE", "solara_ds"),
    }

    t0 = time.time()
    r = requests.post(_API, json=payload, headers=headers, timeout=_TIMEOUT)
    r.raise_for_status()
    dt_ms = int((time.time() - t0) * 1000)

    data = r.json()

    # Defensive checks in case the response is malformed
    choices = data.get("choices") or []
    if not choices or "message" not in choices[0] or "content" not in choices[0]["message"]:
        raise RuntimeError(f"OpenRouter response missing choices/message: {data}")

    text = choices[0]["message"]["content"]

    usage = data.get("usage", {}) or {}
    returned_model = data.get("model", model)  # OpenRouter may include top-level "model"

    return {
        "text": text,
        "tokens_in": usage.get("prompt_tokens", 0),
        "tokens_out": usage.get("completion_tokens", 0),
        "latency_ms": dt_ms,
        "model_id": returned_model,
        "usage": usage,
    }