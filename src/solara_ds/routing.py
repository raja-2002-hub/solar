from __future__ import annotations
import re
import numpy as np
from typing import Any, cast


_ST_BROKEN = False  # always define

try:
    from sentence_transformers import SentenceTransformer

    _HAS_ST = True
except Exception:
    _HAS_ST = False
    SentenceTransformer = None  # type: ignore[assignment]  # keep the name bound

# regex rules
RULES = [
    (
        "side_effects",
        r"\b("
        r"side effect|nausea|fatigue|neuropathy|hair loss|diarrh(?:o|oe)a|constipation|"
        r"taste(?:s)?|smell(?:s)?|"
        r"metallic\s+taste|"
        r"metallic\b.*\btaste|"
        r"taste(?:s)?\b.*\bmetallic"
        r")\b",
    ),
    (
        "emotional_support",
        r"\b(anxious|anxiety|cope|coping|worried|fear|support group|counselling|mental health|distress)\b",
    ),
    (
        "finance",
        r"\b(PBS|pharmaceutical benefits|costs?|price|pricing|concession|rebate|financial|subsid\w*|out[- ]of[- ]pocket)\b",
    ),
    (
        "logistics",
        r"\b("
        r"parking|appointment|where|when|contact|who to (?:call|talk)|clinic hours|location|directions|"
        r"how (?:do i|to)\s+get there|get there"
        r")\b",
    ),
    (
        "treatment_options",
        r"\b(option|radiation|radiotherapy|chemotherapy|chemo|surgery|immunotherapy|hormone therapy)\b",
    ),
]

# Highest priority first
PRIORITY = [
    "emotional_support",
    "side_effects",
    "finance",
    "logistics",
    "treatment_options",
    "general",
]


def _regex_route(q: str) -> str | None:
    hits = set()
    for pid, pat in RULES:
        if re.search(pat, q, flags=re.I):
            hits.add(pid)
    if not hits:
        return None
    for pid in PRIORITY:
        if pid in hits:
            return pid
    return None


# semantic recall fallback
PROTOTYPES = {
    "side_effects": [
        "nausea and vomiting",
        "fatigue and low energy",
        "metallic taste",
        "mouth sores",
        "diarrhoea",
        "constipation",
        "tingling in hands or feet",
        "hair loss",
        "skin changes",
    ],
    "logistics": [
        "parking information",
        "clinic location",
        "appointment time",
        "who to contact",
        "how to get there",
        "how do i get there",
        "directions",
        "what to bring",
    ],
    "finance": [
        "medicine costs",
        "PBS concessions",
        "rebates",
        "financial help for treatment",
        "out of pocket costs",
    ],
    "treatment_options": [
        "chemotherapy options",
        "radiation therapy options",
        "surgery options",
        "immunotherapy options",
        "treatment plan",
    ],
    "emotional_support": [
        "feeling anxious",
        "coping with fear",
        "support group",
        "counselling services",
        "emotional help",
        "mental health support",
    ],
    "general": ["general cancer information", "follow-up care", "standard advice"],
}

_DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
_SIM_THRESHOLD = 0.35

_EMBED = None
_PROTO_EMBS = None


def _embedder():
    global _EMBED, _ST_BROKEN
    if _EMBED is None:
        if not _HAS_ST or _ST_BROKEN:
            raise RuntimeError("sentence-transformers not available in this runtime")
        try:
            # Try local cache only; if it needs internet, fail fast and mark broken.
            _EMBED = cast(Any, SentenceTransformer)(_DEFAULT_MODEL)  # type: ignore[misc]
        except Exception:
            _ST_BROKEN = True
            raise RuntimeError("sentence-transformers not available in this runtime")
    return _EMBED


def _embed(texts):
    if isinstance(texts, str):
        texts = [texts]
    try:
        return _embedder().encode(texts, normalize_embeddings=True)
    except Exception:
        # Fallback: behave as no semantic support
        raise RuntimeError("semantic embeddings unavailable")


def _prototype_embeddings():
    global _PROTO_EMBS
    if _PROTO_EMBS is None:
        try:
            _PROTO_EMBS = {lid: _embed(phrs) for lid, phrs in PROTOTYPES.items()}
        except Exception:
            _PROTO_EMBS = {}
    return _PROTO_EMBS


def _semantic_route(query: str) -> tuple[str, float]:
    if not _HAS_ST or _ST_BROKEN:
        return "general", -1.0
    try:
        qv = _embed(query)[0]
    except Exception:
        return "general", -1.0

    best_label, best_sim = "general", -1.0
    for label, mats in _prototype_embeddings().items():
        if len(mats) == 0:
            continue
        sims = mats @ qv
        s = float(np.max(sims))
        if s > best_sim:
            best_sim, best_label = s, label
    return best_label, best_sim


def route_prompt(query: str, retrieved=None) -> str:
    q = (query or "").lower()

    # regex routing with priority
    rx = _regex_route(q)
    if rx:
        return rx
    if retrieved:
        topics = " ".join(
            (d.get("topic") or "")
            + " "
            + (d.get("category") or "")
            + " "
            + (d.get("source_name") or "")
            for d, _ in retrieved[:3]
        ).lower()
        if "side effect" in topics:
            return "side_effects"
        if any(k in topics for k in ["parking", "logistics", "clinic"]):
            return "logistics"
        if any(k in topics for k in ["pbs", "cost", "finance"]):
            return "finance"
        if any(
            k in topics for k in ["treatment", "chemotherapy", "radiation", "surgery"]
        ):
            return "treatment_options"
        if any(k in topics for k in ["support", "counselling", "mental health"]):
            return "emotional_support"

    # 3) semantic recall
    label, score = _semantic_route(query)
    if score >= _SIM_THRESHOLD:
        return label

    return "general"