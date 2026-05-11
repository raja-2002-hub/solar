import os, json, logging, random
from .adapters.openrouter import chat as openrouter_chat
from .redaction import redact_payload

logger = logging.getLogger(__name__)


def get_llm_config():
    """Get LLM configuration for the current environment"""
    env = (os.getenv("ENV") or "dev").lower()
    provider = os.getenv("LLM_PROVIDER", "openrouter").lower()
    
    if provider == "bedrock":
        return {
            "provider": "bedrock",
            "model": os.getenv("BEDROCK_MODEL_ID", "mistral.mistral-7b-instruct-v0:2"),
            "region": os.getenv("AWS_REGION", "us-east-1")
        }
    else:
        return {
            "provider": "openrouter",
            "model": os.getenv("OPENROUTER_MODEL", "mistralai/mistral-7b-instruct:free"),
            "api_key": os.getenv("OPENROUTER_API_KEY")
        }


def _pick_route():
    env = (os.getenv("ENV") or "dev").lower()

    # helper: canonicalize provider and map to correct model env var
    def _normalize_provider(p: str) -> str:
        p = (p or "openrouter").lower()
        return p if p in {"openrouter", "bedrock"} else "openrouter"

    def _pick_model_for(provider: str) -> str:
        if provider == "bedrock":
            return os.getenv("BEDROCK_MODEL_ID", "mistral.mistral-7b-instruct-v0:2")
        # default openrouter
        return os.getenv("OPENROUTER_MODEL", "mistralai/mistral-7b-instruct:free")

    # --- DEV/QA: respect ENV but default to openrouter ---
    if env != "prod":
        provider = _normalize_provider(os.getenv("LLM_PROVIDER", "openrouter"))
        model = _pick_model_for(provider)
        return {"provider": provider, "model": model, "route": "dev-forced"}

    # --- PROD: follow ENV + optional experiment split ---
    provider = _normalize_provider(os.getenv("LLM_PROVIDER", "openrouter"))
    base_model = _pick_model_for(provider)

    pct = int(os.getenv("LLM_EXPERIMENT_PCT", "0") or 0)
    exp_provider = _normalize_provider(os.getenv("LLM_EXPERIMENT_PROVIDER", ""))
    exp_model = os.getenv("LLM_EXPERIMENT_MODEL", "") or ""

    if pct > 0 and exp_model and exp_provider in {"openrouter", "bedrock"}:
        if random.randint(1, 100) <= pct:
            return {"provider": exp_provider, "model": exp_model, "route": "experiment"}

    return {"provider": provider, "model": base_model, "route": "control"}


def llm_chat(messages, max_tokens=700, temperature=0.3):
    route = _pick_route()
    provider, model, route_name = route["provider"], route["model"], route["route"]

    log_base = {
        "event": "llm_request",
        "provider": provider,
        "model_id": model,
        "route": route_name,
        "max_tokens": int(max_tokens),
        "temperature": float(temperature),
        "env": (os.getenv("ENV") or "dev").lower(),
    }

    try:
        # Redact at LLM boundary (defense in depth)
        redacted_messages = redact_payload(messages)

        if provider == "bedrock":
            # Lazy import to avoid boto3 client creation in dev containers.
            try:
                from .adapters.bedrock import chat as bedrock_chat
            except Exception as ie:
                raise RuntimeError(f"Bedrock adapter import failed: {ie}") from ie

            out = bedrock_chat(
                redacted_messages,
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                guardrail_type=None,  # No guardrails — KNN handles safety
            )
        else:
            out = openrouter_chat(
                redacted_messages,
                max_tokens=max_tokens,
                temperature=temperature,
                model=model,  # ← use the model from _pick_route
            )

        log_obj = {
            **log_base,
            "event": "llm_success",
            "messages": redacted_messages,  # already redacted
            "usage": {"input": out.get("tokens_in"), "output": out.get("tokens_out")},
            "latency_ms": out.get("latency_ms"),
            "returned_model": out.get(
                "model_id", model
            ),  # adapter should return the real model_id
        }

        logger.info(json.dumps(log_obj))
        return out

    except Exception as e:
        logger.exception(
            json.dumps({**log_base, "event": "llm_error", "error": str(e)})
        )
        raise
