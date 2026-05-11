from __future__ import annotations
import time, re
from typing import List, Dict, Tuple, Optional, Any

from .facade_llm import llm_chat
from .prompts import build_system_prompt, USER_TEMPLATE
from .citations import format_citation
from .prompt_builder import build_messages
from .text_utils import PLACEHOLDER_RX, strip_placeholders, squeeze_text
from .hallucination_prevention import add_grounding_instruction
from .multilang import detect_language, add_multilang_instruction


# ---------- compose_context (legacy version that prefixes citations) ----------
def compose_context(
    retrieved: List[Tuple[Dict[str, Any], Dict[str, Any]]],
    n_for_llm: int,
) -> str:
    """
    Formats retrieved docs into a context block for USER_TEMPLATE.
    NOTE: Returns line-by-line as: "[<pretty-citation>] <snippet>"
    """
    lines: List[str] = []
    for doc, chunk in retrieved[:n_for_llm]:
        snippet = (chunk.get("text") or chunk.get("content") or "").strip()
        cite = format_citation(doc, chunk)
        if snippet:
            lines.append(f"[{cite}] {snippet}")
    return "\n\n".join(lines) if lines else "No context."


# ---------- post-process with the lightest possible edits ----------
_META_PHRASES = [
    "according to the provided context",
    "based on the context",
    "according to the context",
]

_PREP = r"(?:in|at|on|to|from|by|for|with|about|near)"


def _scrub_meta(s: str) -> str:
    t = s or ""
    for bad in _META_PHRASES:
        t = t.replace(bad, "").strip()
    return t


def _fix_dangling_preps(s: str) -> str:
    # Remove dangling prepositions left before punctuation, e.g., "in ." → "."
    return re.sub(rf"\b{_PREP}\s*([.,;:])", r"\1", s or "", flags=re.I)


def _final_scrub(s: str) -> str:
    t = squeeze_text(_scrub_meta(s))
    # Guard against the 'in .' case caused by the LLM removing parentheses/brackets itself
    t = _fix_dangling_preps(t)
    # Only treat placeholders of the form {XYZ} / [XYZ] (do not touch regular textual parentheses/brackets)
    if PLACEHOLDER_RX.search(t or ""):
        t = strip_placeholders(squeeze_text(t))
        t = _fix_dangling_preps(t)
    return t.strip()


# ---------- compose_answer (classic) ----------
def compose_answer_classic(
    question: str,
    retrieved: List[Tuple[Dict[str, Any], Dict[str, Any]]],
    n_for_llm: int,
    prompt_id: str,
    history: List[Dict[str, str]],
    answer_max_tokens: int,
    hospital_context: Optional[str] = None,
) -> Tuple[str, Optional[int]]:
    """
    Use system prompt + USER_TEMPLATE (legacy version) + context prefixed with [citation],
    then let the LLM generate the answer (no proactive removal of brackets/citations).
    """
    system_msg = build_system_prompt(prompt_id)
    
    # Add subtle hospital context to system prompt if provided (less aggressive than prefixing)
    if hospital_context and hospital_context != "this hospital":
        # Append a gentle note to system prompt instead of prefixing question
        if "hospital" in system_msg.lower() or "tenant" in system_msg.lower():
            system_msg += f"\n\nNote: When relevant, prioritize information specific to {hospital_context} if available in the context."
    
    # Add hallucination prevention instructions
    system_msg = add_grounding_instruction(system_msg)
    
    # Detect language and add multi-language support if needed
    detected_lang = detect_language(question)
    system_msg = add_multilang_instruction(system_msg, detected_lang)
    
    context_text = compose_context(retrieved, n_for_llm)
    user_msg = USER_TEMPLATE.format(question=question, context=context_text)

    # Attempt to merge history via prompt_builder; if that fails, fall back to raw messages
    try:
        messages = build_messages(
            history=history, system=system_msg, user_prompt=user_msg
        )
    except Exception:
        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ]

    try:
        t0 = time.time()
        out = llm_chat(messages=messages, max_tokens=answer_max_tokens, temperature=0.2)
        latency_ms = out.get("latency_ms") or int((time.time() - t0) * 1000)
        answer_text = (out.get("text") or "").strip()
        
        # Check for output guardrail intervention
        if out.get("guardrail_intervened"):
            logger.warning(f"🚫 OUTPUT GUARDRAILS INTERVENED during answer generation")
            intervention = out.get("guardrail_intervention", {})
            categories = intervention.get("blocked_categories", [])
            logger.warning(f"   📊 Categories: {categories}")
            # Answer text already contains guardrail intervention message
            
    except Exception:
        latency_ms = None
        answer_text = ""

    # Minimal & safe cleanup only (do not remove normal textual brackets)
    answer_text = _final_scrub(answer_text)
    
    # Return tuple with optional guardrail info
    # For backward compatibility, return (text, latency) as tuple
    # But can also check if we need to return guardrail info
    guardrail_info = None
    if out.get("guardrail_intervened"):
        guardrail_info = {
            "guardrail_intervened": True,
            "guardrail_intervention": out.get("guardrail_intervention", {}),
        }
    
    # Return as dict if guardrail intervened, otherwise tuple for compatibility
    if guardrail_info:
        return {
            "text": answer_text,
            "latency_ms": latency_ms,
            "guardrail_intervened": True,
            "guardrail_intervention": guardrail_info["guardrail_intervention"],
        }
    
    return answer_text, latency_ms
