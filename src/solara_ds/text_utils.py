from __future__ import annotations
import os
import re
import uuid
from typing import Any, Optional

# ===== Placeholders =====
# Match {UPPER_CASE} or [UPPER_CASE]
PLACEHOLDER_RX = re.compile(r"(\{[A-Z][A-Z0-9_]*\}|\[[A-Z][A-Z0-9_]*\])")

# Redaction tokens that should be removed from final output
REDACTION_TOKEN_RX = re.compile(
    r"\[(?:EMAIL|PHONE|DOB|NAME|ADDRESS|MEDICAL_ID|FINANCIAL|REDACTED)\](?:\s+|$)"
)

_PREP_WORDS = (
    "in|at|on|to|for|from|of|with|by|near|about|within|outside|between|into|onto|via"
)


def _sanitize_placeholder_artifacts(s: str) -> str:
    """Clean up leftover fragments after removing placeholders (handles cases like 'in .' or 'at ,')."""
    if not s:
        return s or ""

    # Remove extra spaces before punctuation
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)

    # Remove prepositions left dangling before punctuation after placeholders are deleted (e.g., "in ." -> ".")
    s = re.sub(rf"\b(?:{_PREP_WORDS})\s+(?=[,.;:!?])", "", s, flags=re.I)

    # Remove empty parentheses that may appear
    s = re.sub(r"\(\s*\)", "", s)

    # Collapse repeated spaces or tabs
    s = re.sub(r"[ \t]{2,}", " ", s)

    # Replace sequences of multiple dots with "..."
    s = re.sub(r"\.{3,}", "...", s)
    # Fix abnormal ".." to a single "."
    s = re.sub(r"(?<!\.)\.\.(?!\.)", ".", s)

    # Trim leading and trailing spaces
    return s.strip()


def strip_placeholders(s: str) -> str:
    """Remove placeholders and sanitise remaining text."""
    if not s:
        return s or ""
    # Remove standard placeholders like {PLACEHOLDER} or [PLACEHOLDER]
    s2 = PLACEHOLDER_RX.sub("", s)
    # Remove redaction tokens like [EMAIL], [NAME], etc.
    s2 = REDACTION_TOKEN_RX.sub("", s2)
    return _sanitize_placeholder_artifacts(s2)


def remove_redaction_tokens(s: str) -> str:
    """Remove redaction tokens from text (e.g., [EMAIL], [NAME])."""
    if not s:
        return s or ""
    # Remove redaction tokens with optional trailing whitespace
    s = REDACTION_TOKEN_RX.sub("", s)
    # Also handle tokens without brackets for edge cases
    s = re.sub(r"\b(?:EMAIL|PHONE|DOB|NAME|ADDRESS|MEDICAL_ID|FINANCIAL|REDACTED)\b\s*", "", s, flags=re.I)
    # Clean up extra whitespace
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def squeeze_text(s: str) -> str:
    """Condense excessive newlines and spaces into cleaner formatting."""
    if not s:
        return s or ""
    s = re.sub(r"\n{2,}", "\n\n", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip()


def env_int(name: str, default: int) -> int:
    """Read an integer environment variable safely, with optional inline comment support (e.g., '5 # comment')."""
    raw = os.getenv(name, str(default))
    if raw is None:
        return default
    try:
        cleaned = str(raw).split("#", 1)[0].strip()
        return int(cleaned)
    except Exception:
        m = re.search(r"-?\d+", str(raw))
        return int(m.group(0)) if m else default


def coerce_positive_int(val: Any, fallback: int) -> int:
    """Convert a value into a positive integer, returning a fallback if invalid or non-positive."""
    if isinstance(val, int):
        return val if val > 0 else fallback
    if isinstance(val, str):
        try:
            iv = int(val)
            return iv if iv > 0 else fallback
        except Exception:
            return fallback
    return fallback


def normalize_uuid(u: Optional[str]) -> Optional[str]:
    """Validate and normalise a UUID string; return None if invalid."""
    if not u:
        return None
    try:
        return str(uuid.UUID(str(u)))
    except Exception:
        return None
