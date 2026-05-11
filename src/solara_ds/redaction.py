from __future__ import annotations
import re, hmac, hashlib, os
from typing import Any, Dict, List, Union, Tuple

EMAIL_TOKEN = "[EMAIL]"
PHONE_TOKEN = "[PHONE]"
DOB_TOKEN = "[DOB]"
NAME_TOKEN = "[NAME]"
ADDRESS_TOKEN = "[ADDRESS]"
MEDICAL_ID_TOKEN = "[MEDICAL_ID]"
FINANCIAL_TOKEN = "[FINANCIAL]"

EMAIL_RE = re.compile(
    r"""
    (?P<email>\b[\w.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b)
""",
    re.VERBOSE,
)

# Adjusted: allow multiple separators between digits -> ([\s().-]*)
# Structure: start with (+)?digit followed by (sep* + digit) another 7–14 times = total 8–15 digits
PHONE_RE = re.compile(
    r"""
    (?<!\w)
    (?:\+?\d(?:[\s().-]*\d){7,14})
    (?!\w)
""",
    re.VERBOSE,
)

DOB_CUE_RE = re.compile(
    r"""
    (?P<label>\b(?:dob|date\s*of\s*birth|birthdate|born)\b)\s*[:\-]?\s*
    (?:is\s+)?  # Optional "is" after the cue
    (?P<date>
        (?:\d{4}[\/-]\d{1,2}[\/-]\d{1,2}) |
        (?:\d{1,2}[\/-]\d{1,2}[\/-]\d{2,4}) |
        (?:\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{2,4})
    )
""",
    re.IGNORECASE | re.VERBOSE,
)

NAME_CUE_RE = re.compile(
    r"""
    (?:
      (?i:
        \b(?:my\s+)?name(?:\s+is)?\b
        |\bpatient\b|\bperson\b|\bclient\b
        |\bfull\s*name\b|\bfirst\s*name\b|\blast\s*name\b
      )
    )
    \s*[:\-]?\s*
    (?P<name>
      (?-i:[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})
    )
    """,
    re.VERBOSE,
)


TITLE_NAME_RE = re.compile(
    r"""
    \b(?:Mr|Mrs|Ms|Miss|Dr|Prof)\.?(?:\s+[A-Z][a-z]+){1,3}
""",
    re.VERBOSE,
)

JSON_NAME_RE = re.compile(
    r'("(?:(?:name)|first_name|last_name)"\s*:\s*")([^"\\]{1,60})(")', re.IGNORECASE
)

# Enhanced PII patterns for better detection
ADDRESS_RE = re.compile(
    r"""
    \b(?:(?:my\s+)?(?:address|home|residence)(?:\s+is)?\s*[:\-]?\s*)?
    (?P<address>
        \d+\s+                                    # Street number
        (?:[A-Za-z]+\s+){1,4}                     # Street name (1-4 words)
        (?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|Boulevard|Blvd|Place|Pl|Court|Ct|Way|Circle|Cir)\.?\s*
        (?:,\s*[A-Za-z\s]+)?                      # Optional city
    )
    """,
    re.VERBOSE | re.IGNORECASE,
)

# MEDICAL_ID_RE = re.compile(
#     r"""
#     \b(?:
#         (?:medicare|medicaid|patient|medical|health|mrn|record)(?:\s+(?:number|id|#))?
#         |\bmrn\b|\bpatient\s+id\b
#     )\s*[:\-#]?\s*
#     (?P<medical_id>[A-Z0-9]{4,20})
#     """,
#     re.VERBOSE | re.IGNORECASE,
# )

FINANCIAL_RE = re.compile(
    r"""
    (?:
        # Credit card patterns
        \b(?:(?:credit\s+)?card(?:\s+number)?|cc\#?)\s*[:\-]?\s*
        (?P<cc>\d{4}[\s\-]?\d{4}[\s\-]?\d{4}[\s\-]?\d{4})
        |
        # Bank account patterns
        \b(?:(?:bank|account)(?:\s+number)?|bsb|routing)\s*[:\-]?\s*
        (?P<bank>\d{3,4}[\s\-]?\d{6,12})
        |
        # Social Security Number (US format)
        \b(?:ssn|social\s+security)(?:\s+number)?\s*[:\-]?\s*
        (?P<ssn>\d{3}[\s\-]?\d{2}[\s\-]?\d{4})
    )
    """,
    re.VERBOSE | re.IGNORECASE,
)

# Australian-specific patterns
TFN_RE = re.compile(
    r"""
    \b(?:tfn|tax\s+file\s+number)\s*[:\-]?\s*
    (?P<tfn>\d{3}[\s\-]?\d{3}[\s\-]?\d{3})
    """,
    re.VERBOSE | re.IGNORECASE,
)

MEDICARE_AU_RE = re.compile(
    r"""
    \b(?:medicare|health\s+care\s+card)\s*(?:number)?\s*[:\-]?\s*
    (?P<medicare>\d{4}\s?\d{4}\s?\d{4}\s?\d{4})
    """,
    re.VERBOSE | re.IGNORECASE,
)

MEDICAL_ID_RE = re.compile(
    r'(?<![a-zA-Z0-9])'  # Negative Lookbehind
    r'(?:[A-Za-z]{2}\d{7}'
    r'|ID\s?\d{6})'
)


# Mask phone numbers with ≥8 digits; leave shorter sequences unchanged.
def _mask_phone(m: re.Match) -> str:
    s = m.group(0)
    digits = re.sub(r"\D+", "", s)
    if len(digits) < 8:
        return s
    return PHONE_TOKEN


# Create a deterministic pseudonymous fingerprint (not used in default flow).
def _hmac_fingerprint(value: str, key: str, size: int = 16) -> str:
    """Deterministic fingerprint without leaking raw value."""
    mac = hmac.new(
        key.encode("utf-8"), value.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return mac[:size]


# Replace only the captured person name, keeping the cue phrase intact.
def out_name_cue(m: re.Match) -> str:
    text = m.group(0)
    name = m.group("name")
    return text.replace(name, NAME_TOKEN)


# Redact a single text string; order matters to minimize re-matches.
def redact_text(text: str) -> str:
    if not isinstance(text, str) or not text:
        return text

    # Apply redaction in order of specificity to avoid conflicts
    out = text

    # 1. Date of birth patterns first (most specific)
    out = DOB_CUE_RE.sub(lambda m: f"{m.group('label')} {DOB_TOKEN}", out)

    # 2. Financial information (before general number patterns)
    out = FINANCIAL_RE.sub(lambda m: FINANCIAL_TOKEN, out)
    out = TFN_RE.sub(lambda m: FINANCIAL_TOKEN, out)
    out = MEDICARE_AU_RE.sub(lambda m: MEDICAL_ID_TOKEN, out)

    # 3. Medical IDs
    out = MEDICAL_ID_RE.sub(lambda m: MEDICAL_ID_TOKEN, out)

    # 4. Contact information
    out = EMAIL_RE.sub(EMAIL_TOKEN, out)
    out = PHONE_RE.sub(_mask_phone, out)

    # 5. Address information
    out = ADDRESS_RE.sub(lambda m: ADDRESS_TOKEN, out)

    # 6. Names (applied last to catch remaining patterns)
    out = NAME_CUE_RE.sub(out_name_cue, out)
    out = TITLE_NAME_RE.sub(NAME_TOKEN, out)
    out = JSON_NAME_RE.sub(lambda m: f"{m.group(1)}{NAME_TOKEN}{m.group(3)}", out)

    return out


# Apply redaction to a list of chat messages (only the "content" field).
def redact_messages(
    messages: Union[List[Dict[str, Any]], None],
) -> Union[List[Dict[str, Any]], None]:
    if not messages:
        return messages
    out = []
    for msg in messages:
        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
            m = dict(msg)
            m["content"] = redact_text(m["content"])
            out.append(m)
        else:
            out.append(msg)
    return out


# Recursively redact strings inside dicts/lists while preserving structure.
def redact_payload(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        return [redact_payload(x) for x in obj]
    if isinstance(obj, dict):
        return {k: redact_payload(v) for k, v in obj.items()}
    return obj
