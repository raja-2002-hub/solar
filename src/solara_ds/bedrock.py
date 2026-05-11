"""
Core AWS Bedrock client functionality
Handles basic chat operations and client management with throttling support
"""

import os
import time
import boto3
import logging
from botocore.exceptions import ClientError
from typing import Dict, List, Optional
from .throttling import retry_with_backoff, safe_bedrock_call, get_operation_config

# Setup
logger = logging.getLogger(__name__)
_RAW_REGION = (
    os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-southeast-2"
)
REGION = (_RAW_REGION or "").strip() or "ap-southeast-2"
_DEFAULT_MODEL_RAW = os.getenv("BEDROCK_MODEL_ID", "mistral.mistral-7b-instruct-v0:2")

# Normalize model ID: remove regional prefixes like "au." that may cause connection issues
def _normalize_model_id(model_id: str) -> str:
    """Normalize model ID by removing regional prefixes that may cause connection issues."""
    if not model_id:
        return model_id
    # Remove "au." prefix if present (Australia-specific prefix that may not work in all regions)
    if model_id.startswith("au."):
        normalized = model_id[3:]  # Remove "au." prefix
        logger.info(f"Normalized model ID: {model_id} -> {normalized}")
        return normalized
    return model_id

DEFAULT_MODEL_ID = _normalize_model_id(_DEFAULT_MODEL_RAW)

# Separate guardrails for input/output validation
# Set to empty string in env to disable
_raw_input_gid = os.getenv("BEDROCK_INPUT_GUARDRAIL_ID", "")
_raw_output_gid = os.getenv("BEDROCK_OUTPUT_GUARDRAIL_ID", "")
INPUT_GUARDRAIL_ID = _raw_input_gid if _raw_input_gid else None
INPUT_GUARDRAIL_VERSION = os.getenv("BEDROCK_INPUT_GUARDRAIL_VERSION", "DRAFT")
OUTPUT_GUARDRAIL_ID = _raw_output_gid if _raw_output_gid else None
OUTPUT_GUARDRAIL_VERSION = os.getenv("BEDROCK_OUTPUT_GUARDRAIL_VERSION", "DRAFT")

# Legacy support - fallback to old single guardrail if separate ones not configured
LEGACY_GUARDRAIL_ID = os.getenv("BEDROCK_GUARDRAIL_ID", None)

# Healthcare-specific guardrail (alias for backward compatibility)
HEALTHCARE_GUARDRAIL_ID = INPUT_GUARDRAIL_ID or LEGACY_GUARDRAIL_ID

# Global clients
_client = None
_bedrock_client = None


def _get_client():
    """Lazily create and cache the Bedrock Runtime client"""
    global _client
    if _client is None:
        _client = boto3.client("bedrock-runtime", region_name=REGION)
    return _client


def _get_bedrock_client():
    """Get Bedrock configuration client for guardrail management"""
    global _bedrock_client
    if _bedrock_client is None:
        _bedrock_client = boto3.client("bedrock", region_name=REGION)
    return _bedrock_client


@retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=30.0)
def chat(messages, model=None, max_tokens=700, temperature=0.3, guardrail_type="input"):
    """
    Send a chat request to Mistral on Bedrock via the high-level `converse()` API.

    Args:
        messages (List[Dict]): [{"role": "system"|"user"|"assistant", "content": "<text>"}]
        max_tokens (int): Max tokens to generate.
        temperature (float): Sampling temperature.
        guardrail_type (str): "input" or "output" - which guardrail to apply.
                             "input" validates user queries (blocks prompt injection, PII)
                             "output" validates LLM responses (blocks toxic/sensitive content)

    Returns:
        Dict: {
            "text": str,
            "tokens_in": int,
            "tokens_out": int,
            "latency_ms": int,
            "model_id": str
        }
    """
    t0 = time.time()
    system_msgs = [
        {"text": m["content"]} for m in messages if m.get("role") == "system"
    ]
    convo_messages = [
        {"role": m["role"], "content": [{"text": m["content"]}]}
        for m in messages
        if m.get("role") != "system"
    ]
    MODEL_ID = _normalize_model_id(model or DEFAULT_MODEL_ID)
    kwargs = {
        "modelId": MODEL_ID,
        "messages": convo_messages,
        "inferenceConfig": {
            "temperature": float(temperature),
            "maxTokens": int(max_tokens),
        },
    }
    if system_msgs:
        kwargs["system"] = system_msgs

    # Add appropriate guardrail based on type
    # Only apply guardrails that are explicitly configured (no legacy fallbacks)
    guardrail_id = None
    guardrail_version = "DRAFT"

    if guardrail_type == "input" and INPUT_GUARDRAIL_ID:
        guardrail_id = INPUT_GUARDRAIL_ID
        guardrail_version = INPUT_GUARDRAIL_VERSION
    elif guardrail_type == "output" and OUTPUT_GUARDRAIL_ID:
        guardrail_id = OUTPUT_GUARDRAIL_ID
        guardrail_version = OUTPUT_GUARDRAIL_VERSION
    # No fallback to legacy — if not configured, no guardrail applied

    if guardrail_id:
        kwargs["guardrailConfig"] = {
            "guardrailIdentifier": guardrail_id,
            "guardrailVersion": guardrail_version,
        }
        logger.debug(
            f"Applied {guardrail_type} guardrail: {guardrail_id} (version: {guardrail_version})"
        )

    client = _get_client()
    try:
        resp = client.converse(**kwargs)
    except ClientError as e:
        err_msg = str(e)
        code = getattr(e, "response", {}).get("Error", {}).get("Code", "")
        if (
            code == "ValidationException"
            and "doesn't support system messages" in err_msg
        ):
            sys_text = "\n\n".join(
                s.get("text", "") for s in system_msgs if isinstance(s, dict)
            ).strip()
            kwargs.pop("system", None)
            convo_messages = kwargs["messages"]
            if convo_messages and convo_messages[0].get("role") != "user":
                first_user_idx = next(
                    (
                        i
                        for i, m in enumerate(convo_messages)
                        if m.get("role") == "user"
                    ),
                    None,
                )
                if first_user_idx is not None:
                    first_user = convo_messages.pop(first_user_idx)
                    if sys_text:
                        original = first_user["content"][0].get("text", "")
                        first_user["content"] = [{"text": f"{sys_text}\n\n{original}"}]
                    convo_messages.insert(0, first_user)
                else:
                    if sys_text:
                        convo_messages.insert(
                            0, {"role": "user", "content": [{"text": sys_text}]}
                        )
            else:
                if sys_text and convo_messages:
                    original = convo_messages[0]["content"][0].get("text", "")
                    convo_messages[0]["content"] = [
                        {"text": f"{sys_text}\n\n{original}"}
                    ]
            resp = client.converse(**kwargs)

        else:
            raise
    
    # Check for output guardrail intervention
    stop_reason = resp.get("stopReason", "")
    out_msg = resp.get("output", {}).get("message", {}).get("content", [])
    text = out_msg[0].get("text", "") if out_msg else ""
    
    # If output guardrails intervened, extract details
    guardrail_intervened = stop_reason == "guardrail_intervened"
    intervention_details = {}
    blocked_categories = []
    
    if guardrail_intervened:
        # Extract intervention details
        trace = resp.get("trace", {})
        guardrail_trace = trace.get("guardrail", {})
        intervention_details = guardrail_trace.get("interventionDetails", {})
        
        logger.warning(f"🚫 OUTPUT GUARDRAILS INTERVENED")
        logger.warning(f"   📊 Stop Reason: {stop_reason}")
        logger.warning(f"   🎯 Intervention Details: {intervention_details}")
        
        # Extract blocked categories
        if intervention_details.get("topic"):
            for topic in intervention_details["topic"]:
                topic_name = topic.get("name", "unknown_topic")
                blocked_categories.append(f"topic_{topic_name.lower()}")
                
        if intervention_details.get("content"):
            for content in intervention_details["content"]:
                content_type = content.get("type", "unknown")
                blocked_categories.append(f"content_{content_type.lower()}")
                
        if intervention_details.get("pii"):
            blocked_categories.append("pii_detected")
        
        # If guardrail provided a message, use it; otherwise use the response text
        guardrail_message = intervention_details.get("message") or text
        
        # Log the intervention
        logger.info(f"Output guardrail intervention - Categories: {blocked_categories}, Message: {guardrail_message[:100]}...")

    usage = resp.get("usage", {}) or {}
    latency_ms = int((time.time() - t0) * 1000)
    
    result = {
        "text": text,
        "tokens_in": usage.get("inputTokens", 0),
        "tokens_out": usage.get("outputTokens", 0),
        "latency_ms": latency_ms,
        "model_id": resp.get("modelId", MODEL_ID),
        "stop_reason": stop_reason,
        "guardrail_intervened": guardrail_intervened,
    }
    
    # Add intervention details if guardrails intervened
    if guardrail_intervened:
        result["guardrail_intervention"] = {
            "blocked_categories": blocked_categories,
            "intervention_details": intervention_details,
            "guardrail_message": intervention_details.get("message") or text,
        }
    
    return result


# --- Combined safety checker used by tests ---
try:
    # Use our manual moderator for the combined decision
    from ...moderation import moderate  # relative: solara_ds.moderation
except Exception:
    moderate = None  # fallback