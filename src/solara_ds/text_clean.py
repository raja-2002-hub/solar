from __future__ import annotations
import re, unicodedata
import spacy
from typing import Optional

# --- spaCy: lazy & robust ---
try:
    import spacy  # type: ignore
except Exception:
    spacy = None


def _load_nlp():
    if spacy is None:
        return None
    try:
        return spacy.load("en_core_web_sm")
    except Exception:
        try:
            # minimal fallback for tokenisation only; noun_chunks will not be available
            return spacy.blank("en")
        except Exception:
            return None


_NLP = _load_nlp()

# Optional Unicode fixer (preferred)
try:
    import ftfy  # type: ignore
except Exception:
    ftfy = None

# ---------- artifact patterns (centralized) ----------
ARTIFACT_HEADERS = re.compile(
    r"^\s*(contents|table of contents|treatment|treatment options|figure\s*\d+|table\s*\d+)\s*$",
    re.I,
)
ARTIFACT_BULLETS = re.compile(r"^(▶|►|•)\s*.*$", re.I)
PAGEONLY_NUMBER = re.compile(r"^\s*\d{1,3}\s*$")
SITE_CHROME = re.compile(r"\b(Skip to main content|Print|Listen|Home|Menu)\b", re.I)
CROSSREF = re.compile(r"\b(see (our )?.{0,40}booklet|see page \d+)\.?", re.I)

# Map common bullets/dashes to ASCII-safe equivalents
_SYMBOL_MAP = {
    "\u2022": "-",  # •
    "\u2023": "-",  # ‣
    "\u2043": "-",  # ⁃
    "\u2219": "-",  # ∙
    "\u25aa": "-",  # ▪
    "\u25cf": "-",  # ●
    "\u25e6": "-",  # ◦
    "\u2212": "-",  # −
    "\u2013": "-",  # –
    "\u2014": "-",  # —
    "\u00b7": "-",  # ·
    "\u2027": "-",  # ‧
}

_ALLOWED_PUNCT = set(list(".,;:!?()[]{}'\"-/%°+&@#"))
_ZERO_WIDTH = re.compile(r"[\u200B-\u200D\uFEFF]")  # ZWSP/ZWJ/ZWNJ/BOM
_SOFT_HYPHEN = "\u00ad"

# ----- generic __...__ markers (safe remover used by clean_text only) -----
_RE_MARKER_EMPTY_OR_STACKED = re.compile(r"__\s*__")  # "__   __"
_RE_MARKER_SPACE_AFTER_OPEN = re.compile(r"__(\s+)(?=\S)")  # "__   NUM" → "__NUM"
_RE_MARKER_SPACE_BEFORE_CLOSE = re.compile(r"(?<=\S)(\s+)__")  # "NUM   __" → "NUM__"
_RE_MARKER_FORMS = [
    # TOKEN+NUM complete pair / half forms
    re.compile(r"__\s*[A-Z]{2,12}\s*[_-]?\s*\d{1,6}(?:[./-]\d{1,6}){0,2}\s*__"),
    re.compile(r"__\s*[A-Z]{2,12}\s*[_-]?\s*\d{1,6}(?:[./-]\d{1,6}){0,2}(?=\b|[^\w])"),
    re.compile(r"(?<!_)" r"[A-Z]{2,12}\s*[_-]?\s*\d{1,6}(?:[./-]\d{1,6}){0,2}\s*__"),
]
_RE_MARKER_GENERIC_PAIR = re.compile(r"__\s*([^_\n]{1,120})\s*__")

# --- placeholders used internally by chunker (rarely leak, but keep remover handy) ---
_PLACEHOLDER_STRICT = re.compile(r"\u27e6\s*(?:URL|NUM|ABB)\s*:\s*\d+\s*\u27e7", re.I)
_PLACEHOLDER_ANY = re.compile(r"\u27e6[^\u27e7]{0,120}\u27e7")
_PLACEHOLDER_BARE = re.compile(r"\b(?:URL|NUM|ABB)\s*:\s*\d+\b", re.I)

# ---------- shared STOP words ----------
_STOP_FALLBACK = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "for",
    "to",
    "in",
    "on",
    "at",
    "by",
    "with",
    "from",
    "as",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "that",
    "this",
    "these",
    "those",
    "it",
    "its",
    "into",
    "about",
    "over",
    "under",
    "between",
    "within",
    "without",
    "per",
    "your",
    "our",
    "their",
    "you",
    "we",
    "they",
    "he",
    "she",
    "his",
    "her",
    "them",
    "can",
    "may",
    "might",
    "should",
    "could",
    "would",
    "will",
    "shall",
    "not",
    "no",
    "if",
    "then",
    "than",
    "such",
    "other",
    "more",
    "most",
    "less",
    "least",
    "e.g",
    "i.e",
    "etc",
    "vs",
}


def STOPWORDS_EN() -> set[str]:
    """Return a reusable English stopword set; prefer NLTK if available, fallback otherwise."""
    try:
        from nltk.corpus import stopwords  # type: ignore

        return set(stopwords.words("english"))
    except Exception:
        return set(_STOP_FALLBACK)


# ---------------- core helpers (normalization only) ----------------
def _pre_normalize_ws(t: str) -> str:
    # NBSP → space, clear zero-width, tidy newline
    t = t.replace("\u00a0", " ")
    t = re.sub(r"[\u200B-\u200D\uFEFF]", "", t)
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t


def _dehyphenate_linebreaks(t: str) -> str:
    # foo-\nbar -> foobar
    return re.sub(r"(\w+)-\s*\n\s*(\w+)", r"\1\2", t)


def _map_symbols(t: str) -> str:
    for k, v in _SYMBOL_MAP.items():
        t = t.replace(k, v)
    return t


def _strip_controls_but_newlines(t: str) -> str:
    out = []
    for ch in t:
        if ch in ("\n", "\t"):
            out.append(ch)
            continue
        if unicodedata.category(ch).startswith("C"):  # control chars
            continue
        out.append(ch)
    return "".join(out)


def _strip_exotic_symbols(t: str) -> str:
    out = []
    for ch in t:
        if ch in ("\n", "\t", " "):
            out.append(ch)
            continue
        # 'So' = Symbol, other
        if unicodedata.category(ch) == "So" and ch not in _ALLOWED_PUNCT:
            continue
        out.append(ch)
    return "".join(out)


# ---------------- public cleaners ----------------
def sanitize_for_db(text: str, keep_paragraphs: bool = True) -> str:
    """
    SAFE normalizer (no aggressive artifact removal).
      - Unicode normalize (NFKC); optional ftfy
      - remove soft hyphen & zero-width
      - map bullets/dashes to ASCII
      - strip exotic control symbols (keep \\n/\\t)
      - preserve paragraphs by default
    """
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    if ftfy is not None:
        try:
            t = ftfy.fix_text(t)
        except Exception:
            pass

    t = t.replace(_SOFT_HYPHEN, "")
    t = _ZERO_WIDTH.sub("", t)
    t = t.replace("\u00a0", " ")  # NBSP → space
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"\n{3,}", "\n\n", t)

    t = _dehyphenate_linebreaks(t)
    t = _map_symbols(t)
    t = _strip_controls_but_newlines(t)
    t = _strip_exotic_symbols(t)

    # tidy whitespaces while preserving paragraphs
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)

    if not keep_paragraphs:
        # turn single \n into space; keep double \n\n as paragraph
        t = re.sub(r"(?<!\n)\n(?!\n)", " ", t)

    # tidy punctuation spacing
    t = re.sub(r"\s+([!?.,;:])", r"\1", t)
    t = re.sub(r"([!?.,;:])\s+", r"\1 ", t)

    return t.strip()


def finalize_for_db(text: str) -> str:
    """
    Canonical final cleaner before writing to DB (no paragraph newlines).
    NOTE: keep this as a thin wrapper around sanitize_for_db ONLY.
    """
    return sanitize_for_db(text, keep_paragraphs=False)


def _remove_generic_markers(t: str) -> str:
    """
    Soft removal for generic __...__ markers.
    Keeps possibly-real content; removes obvious artifacts only.
    """
    t = _pre_normalize_ws(t)

    # quick fixes
    t = _RE_MARKER_EMPTY_OR_STACKED.sub(" ", t)
    t = _RE_MARKER_SPACE_AFTER_OPEN.sub("", t)
    t = _RE_MARKER_SPACE_BEFORE_CLOSE.sub("", t)
    for rx in _RE_MARKER_FORMS:
        t = rx.sub(" ", t)

    def _maybe_keep(m: re.Match) -> str:
        inner = (m.group(1) or "").strip()
        if not inner:
            return " "
        if len(inner) <= 6:
            return " "
        if re.fullmatch(r"[A-Z]{2,12}", inner):
            return " "
        # very noisy → drop
        nonword_ratio = sum(1 for ch in inner if not ch.isalnum()) / max(1, len(inner))
        if nonword_ratio >= 0.60:
            return " "
        # else keep the whole pair
        return m.group(0)

    t = _RE_MARKER_GENERIC_PAIR.sub(_maybe_keep, t)
    # Tidy up
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def remove_split_placeholders(t: str) -> str:
    """
    Remove placeholders leaked from the protect/unprotect stage:
      - ⟦URL:0⟧, ⟦NUM:400⟧, ⟦ABB:3⟧
      - Bare tokens such as 'NUM:400'
      - Malformed variants still wrapped in ⟦…⟧
    """
    if not t:
        return t
    t = _PLACEHOLDER_STRICT.sub(" ", t)
    t = _PLACEHOLDER_ANY.sub(" ", t)
    t = _PLACEHOLDER_BARE.sub(" ", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def clean_text(raw: str) -> str:
    """Clean raw text from PDF/HTML/TXT before chunking (keeps paragraphs)."""
    if not raw:
        return ""
    t = raw.replace("\r", "\n")
    t = _pre_normalize_ws(t)

    # 1) Remove generic __...__ markers (soft)
    t = _remove_generic_markers(t)

    # 2) Line-based filtering for common artifacts
    lines = []
    for ln in t.splitlines():
        s = (ln or "").strip()
        if not s:
            lines.append("")  # preserve blank line (paragraph)
            continue
        if PAGEONLY_NUMBER.match(s):  # lonely page number
            continue
        if ARTIFACT_HEADERS.match(s):  # contents / figure / table headers
            continue
        if ARTIFACT_BULLETS.match(s):  # special bullet-only lines
            continue
        if SITE_CHROME.search(s):  # site chrome keywords
            continue
        lines.append(ln)
    t = "\n".join(lines)

    # 3) Global tweaks
    t = CROSSREF.sub(" ", t)  # drop "see page X" etc.
    t = re.sub(r"[▶►•]\s*", "", t)  # strip bullet glyphs inline
    t = re.sub(r"\(\s*\)\.?", " ", t)  # orphan "()"
    t = re.sub(r"©\s*Cancer Council.*", " ", t, flags=re.I)
    t = re.sub(r"ISBN\s+\d[\d\s]+", " ", t, flags=re.I)

    # 4) Whitespace tidy (KEEP paragraphs)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)

    # 5) Safety: if any placeholder from sentence-splitter leaked (shouldn't), strip it
    t = remove_split_placeholders(t)

    return t.strip()


def clean_heading_text(h: str) -> Optional[str]:
    if not h:
        return None
    # Remove __...__ if it appears in heading + strip tabs/bullets/©/ISBN
    h = _remove_generic_markers(h)
    h = re.sub(r"[\t•▶©]+", " ", h)
    h = re.sub(r"ISBN\s+\d.*", "", h, flags=re.I)
    h = h.strip(" -–—\n\t")
    if len(h) < 3:
        return None
    return h


def filter_heading_spacy(h: str) -> bool:
    cleaned = clean_heading_text(h)
    if not cleaned:
        return False
    h = cleaned.strip()

    # basic heuristics (to prevent false positives)
    if len(h.split()) > 12 or len(h) > 80:
        return False
    if h.endswith("."):
        return False

    if _NLP is None:
        # no spaCy → use basic approximate rules
        # must contain at least one A–Z word and not be purely numeric
        has_word = bool(re.search(r"[A-Za-z]{2,}", h))
        return has_word and len(h) > 2

    doc = _NLP(h)

    # if the model has no parser → noun_chunks are unavailable, use fallback rule
    has_chunks = hasattr(doc, "noun_chunks")
    if has_chunks:
        try:
            if any(chunk.root.pos_ in ("NOUN", "PROPN") for chunk in doc.noun_chunks):
                return True
        except Exception:
            pass

    # avoid full sentences (containing VERB)
    try:
        if any(getattr(tok, "pos_", "") == "VERB" for tok in doc):
            return False
    except Exception:
        pass

    # Title Case ≥ 2 words → likely a heading
    title_like = sum(1 for tok in doc if getattr(tok, "is_title", False)) >= 2
    if title_like:
        return True

    return len(h) > 2


# Convenience exports
remove_generic_markers = _remove_generic_markers


def _markdown_to_plain(md: str) -> str:
    """
    Convert Markdown → plain text quickly:
    - Remove frontmatter sections delimited by --- ... ---
    - Remove code blocks ```...``` and inline `code`
    - Extract link text from [text](url) → keep only 'text'
    - Extract alt text from images ![alt](url) → keep only 'alt' (or empty if missing)
    - Remove reference-style links [text][id] and definitions [id]: url
    - Remove table rows using pipe |...|
    """
    import re

    if not md:
        return ""

    s = md

    # frontmatter
    s = re.sub(r"(?s)^---\s*.*?^---\s*", "", s, flags=re.M)

    # code blocks
    s = re.sub(r"(?s)```.*?```", " ", s)
    # inline code
    s = re.sub(r"`[^`]+`", " ", s)

    # images ![alt](url) → alt
    s = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", s)

    # links [text](url) → text
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)

    # reference-style [text][id] → text
    s = re.sub(r"\[([^\]]+)\]\[[^\]]+\]", r"\1", s)
    # remove definitions: [id]: url
    s = re.sub(r"^[ \t]*\[[^\]]+\]:\s+\S+.*$", " ", s, flags=re.M)

    # tables (pipe style) → remove borders
    s = re.sub(r"^(\s*\|.*\|)\s*$", " ", s, flags=re.M)
    s = re.sub(r"^\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+$", " ", s, flags=re.M)

    # headings → keep only text
    s = re.sub(r"^#{1,6}\s*", "", s, flags=re.M)

    return s


def clean_markdown_for_db(md: str) -> str:
    """
    Standard pipeline for .md files:
    1) Convert markdown → plain text
    2) Run clean_text() (remove markers/artifacts as defined elsewhere)
    3) Run remove_split_placeholders() to eliminate stray ⟦NUM:..⟧ placeholders
    4) Run sanitize_for_db(keep_paragraphs=True) to normalise spacing/unicode
    """
    if not md:
        return ""
    plain = _markdown_to_plain(md)
    t = clean_text(plain)
    t = remove_split_placeholders(t)
    t = sanitize_for_db(t, keep_paragraphs=True)
    return t.strip()
