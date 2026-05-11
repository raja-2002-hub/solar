from __future__ import annotations
import json
import re
from typing import Dict, List, Tuple
from .facade_llm import llm_chat
from .text_utils import strip_placeholders


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def build_numbered_context(retrieved, n_for_llm: int) -> Tuple[str, Dict[int, str]]:
    """Build context as [1] ... [2] ... and remove placeholders from each snippet."""
    parts, idmap = [], {}
    for i, (_doc, chunk) in enumerate(retrieved[:n_for_llm], start=1):
        text = (chunk.get("text") or chunk.get("content") or "").strip()
        if not text:
            continue
        text = strip_placeholders(text)
        if not text:
            continue
        parts.append(f"[{i}] {text}")
        idmap[i] = text
    return ("\n\n".join(parts) if parts else "No context."), idmap


def ask_llm_structured_answer(
    question: str, expected_hospital: str, numbered_ctx: str
) -> dict:
    system = (
        "You are a cautious assistant for healthcare logistics. Use ONLY the provided Context.\n"
        "Respond in STRICT JSON with keys: answer, claims, entities. No extra text.\n"
        "Rules:\n"
        "- Do NOT add any information not present in Context.\n"
        "- Every claim in 'claims' must list evidence indices that support it.\n"
        "- Do NOT include citations or meta phrases.\n"
        "- Keep 'answer' concise and patient-friendly."
    )
    user = (
        f"Question: {question}\n\n"
        f"Expected hospital: {expected_hospital}\n\n"
        f"Context (index each snippet exactly as shown):\n{numbered_ctx}\n\n"
        "Now produce JSON:\n"
        "{\n"
        '  "answer": "...",\n'
        '  "claims": [{"claim": "...","evidence":[1,2]}],\n'
        '  "entities": ["..."]\n'
        "}\n"
    )
    out = llm_chat(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=300,
        temperature=0.0,
    )
    txt = (out.get("text") or "").strip()
    m = re.search(r"\{.*\}\s*$", txt, flags=re.S)  # tolerant to code fences
    payload = m.group(0) if m else "{}"
    try:
        return json.loads(payload)
    except Exception:
        return {}


def _supported_by_context(
    claim: str, evid_ids: List[int], idmap: Dict[int, str]
) -> bool:
    if not claim or not evid_ids:
        return False
    c = _norm(claim)
    for eid in evid_ids:
        t = _norm(idmap.get(eid, ""))
        if not t:
            continue
        overlap = sum(1 for w in set(c.split()) if w in set(t.split()))
        if overlap >= max(3, len(set(c.split())) // 6):
            return True
    return False


def _aliases_for(name: str) -> set[str]:
    STOP = {
        "the",
        "of",
        "and",
        "for",
        "in",
        "at",
        "to",
        "cancer",
        "centre",
        "center",
        "hospital",
        "health",
        "service",
        "services",
    }
    toks = [t for t in re.findall(r"[A-Za-z]+", name or "") if t]
    core = [t for t in toks if t.lower() not in STOP]
    ac = "".join(t[0] for t in core).lower()
    base = _norm(name or "")
    forms = {base}
    if ac and len(ac) >= 2:
        forms.add(ac)
    return {f for f in forms if f}


def verify_grounding(
    struct: dict,
    expected_hospital: str,
    idmap: Dict[int, str],
    full_ctx: str,
    question: str,
) -> Tuple[str, List[str]]:
    """
    Returns: ('ok' | 'unsupported' | 'mismatch', reasons)
    - 'mismatch': the user explicitly names a different organisation (compared with expected_hospital)
    - 'unsupported': there exists at least one claim that is not sufficiently supported by the context
    """
    reasons: List[str] = []
    if not struct:
        return "unsupported", ["Empty/invalid LLM JSON."]

    answer = (struct.get("answer") or "").strip()
    claims = struct.get("claims") or []
    entities = struct.get("entities") or []

    q_n = _norm(question or "")
    exp_aliases = _aliases_for(expected_hospital or "")
    for ent in entities:
        en = _norm(ent)
        if en and (en in q_n) and (en not in exp_aliases):
            reasons.append(f"Different organisation named by user: '{ent}'")
            return "mismatch", reasons

    any_bad = False
    for c in claims:
        claim = (c.get("claim") or "").strip()
        ev = c.get("evidence") or []
        if not _supported_by_context(claim, ev, idmap):
            any_bad = True
            reasons.append(f"Unsupported claim: '{claim}' (evidence: {ev})")
    if any_bad:
        return "unsupported", reasons

    if "according to the provided context" in (answer or "").lower():
        reasons.append("Meta phrase present in answer.")
    return "ok", reasons
