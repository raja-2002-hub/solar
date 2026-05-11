from __future__ import annotations
import re

# Generic smalltalk: greet / farewell / "I'm <name> / my name is <name>"
_SMALLTALK_RE = re.compile(
    r"(?ix)"
    r"(?:\b(?:hi|hello|hey|hiya|good\s+(?:morning|afternoon|evening)|how\s+are\s+you(?:\s+\w+)?|how's\s+it\s+going|"
    r"thanks|thank you|thx|bye|goodbye|see\s+(?:ya|you)|cheers)\b)"
    r"|(?:^|\b)(?:i'?m|i am|my name is)\s+[A-Za-z][\w''\-]{1,30}"
)

# Capabilities / “what can you do …”
_CAPS_RE = re.compile(
    r"(?i)\b(what can you do|what do you do|who are you|how (?:do you|does this|can you) (?:work|help)|"
    r"what is this (?:app|service)|capabilities|how can you (?:help|assist|support)\s*(?:me)?|"
    r"what (?:can|do) you (?:help|assist|do) (?:with|for me)|what are you)\b"
)

_HELP_INTENT_RE = re.compile(
    r"(?i)^(?:can you\s+)?(?:help|assist)(?:\s+(?:me|please|me please))?[?.!]*$"
)

_SMALLTALK_FILLER = {"there", "ya", "you", "dear", "again"}


def _looks_like_name_intent(s: str) -> bool:
    """
    Detect explicit nickname intent e.g.:
      - 'call me <name>', 'please call me <name>', 'you can call me <name>'
    Guard against phone cases:
      - 'call me at 04..', 'call me +61..'
    """
    s0 = (s or "").strip()
    # Negatives: phone/contact intent
    if re.search(r"\bcall\s+me\s+at\b", s0, re.I):
        return False
    if re.search(r"\bcall\s+me\s+(\+?\d|\(?\d)", s0, re.I):
        return False
    # English positives
    if re.search(
        r"\b(?:please\s+)?(?:you\s+can\s+)?call\s+me\s+[^\W\d_][\w’'\-]{1,40}\b",
        s0,
        re.I,
    ):
        return True
    return False


def is_smalltalk(s: str) -> bool:
    """True if message is greeting/name smalltalk OR explicit nickname intent."""
    text = (s or "").strip()
    if not text:
        return False
    if _looks_like_name_intent(text):
        return True
    if not _SMALLTALK_RE.search(text):
        return False
    # If there's substantive content beyond the greeting, treat as non-smalltalk.
    stripped = _SMALLTALK_RE.sub(" ", text)
    tokens = re.findall(r"[A-Za-z']+", stripped.lower())
    if tokens:
        for token in tokens:
            if token not in _SMALLTALK_FILLER:
                return False
    return True


def is_capabilities(s: str) -> bool:
    """True if user is asking about the product's capabilities."""
    text = (s or "").strip()
    if not text:
        return False
    if _CAPS_RE.search(text):
        return True
    return bool(_HELP_INTENT_RE.match(text))
