"""
Enhanced deterministic text chunking for document processing.

- Deterministic for same input
- Preserves paragraph & sentence boundaries
- Protects URLs, numbers, abbreviations
- Token-aware overlap (no mid-word cuts)
- Keeps chunks ~700–900 chars with small overlap
"""

from __future__ import annotations
import re, unicodedata
from typing import List, Tuple
from .text_clean import (
    sanitize_for_db,
)  # FINALIZE = sanitize only (no aggressive artifact removal)

# ---------- sentence tokenizers (tiered) ----------
try:
    import spacy  # type: ignore

    _NLP = spacy.blank("en")
    if "sentencizer" not in _NLP.pipe_names:
        _NLP.add_pipe("sentencizer")
except Exception:
    _NLP = None

try:
    import nltk  # type: ignore
    from nltk.tokenize import sent_tokenize as _nltk_sent_tokenize  # type: ignore

    try:
        nltk.data.find("tokenizers/punkt")
    except Exception:
        try:
            nltk.download("punkt", quiet=True)
        except Exception:
            pass
except Exception:
    _nltk_sent_tokenize = None  # type: ignore


def chunk_text(
    text: str, min_chars: int = 700, max_chars: int = 900, overlap: int = 100
) -> List[str]:
    """Split text into deterministic chunks based on sentence boundaries (tiered approach)."""
    if not text or not text.strip():
        return []
    if min_chars <= 0 or max_chars <= min_chars:
        raise ValueError(
            "min_chars must be positive and max_chars must be greater than min_chars"
        )

    text = _normalize_text(text)
    sentences = _split_sentences_safe(text)
    if not sentences:
        return []
    if len(sentences) == 1 and len(sentences[0]) > max_chars:
        sentences = _split_long_sentence(sentences[0], max_chars)

    chunks: List[str] = []
    current: List[str] = []
    cur_len = 0

    for s in sentences:
        s = s.strip()
        if not s:
            continue
        sep = 1 if current else 0
        if cur_len + len(s) + sep > max_chars:
            chunk_str = " ".join(current).strip()
            if chunk_str:
                chunks.append(chunk_str)
            if overlap > 0 and chunks:
                tail = _right_token_window(chunk_str, overlap)
                current = [tail, s] if tail else [s]
                cur_len = len(" ".join(current))
            else:
                current = [s]
                cur_len = len(s)
        else:
            if sep:
                current.append(s)
                cur_len += len(s) + 1
            else:
                current = [s]
                cur_len = len(s)

    if current:
        chunk_str = " ".join(current).strip()
        if chunk_str:
            chunks.append(chunk_str)

    # Merge undersized chunks
    merged: List[str] = []
    buf = ""
    for ch in chunks:
        if not buf:
            buf = ch
            continue
        if len(buf) < min_chars:
            buf = f"{buf} {ch}"
        else:
            merged.append(buf)
            buf = ch
    if buf:
        merged.append(buf)

    # Canonical finalizer: **sanitize only**, no aggressive artifact removal
    merged = [sanitize_for_db(ch, keep_paragraphs=False) for ch in merged]
    return merged


def split_into_chunks(text: str) -> List[str]:
    """Legacy wrapper using default chars and overlap."""
    return chunk_text(text, min_chars=700, max_chars=900, overlap=100)


# ---------- internals ----------
def _normalize_text(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "")
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = t.replace("\u00ad", "")  # soft hyphen
    t = re.sub(r"[\u200B-\u200D\uFEFF]", "", t)  # zero-width
    t = t.replace("\u00a0", " ")
    t = re.sub(r"\n{3,}", "\n\n", t)
    # single newline -> space; keep paragraphs (\n\n)
    t = re.sub(r"(?<!\n)\n(?!\n)", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\s+([!?.,;:])", r"\1", t)
    t = re.sub(r"([!?.,;:])\s+", r"\1 ", t)
    return t.strip()


_ABBREV = r"\b(?:Mr|Mrs|Ms|Mx|Dr|Prof|Sr|Jr|Inc|Ltd|Corp|Co|No|Fig|Eq|vs|etc|e\.g|i\.e|cf|al)\."
_URL = r"(?:https?://|www\.)\S+|[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/\S*)?"
_NUMBER = r"\b\d+(?:\.\d+)?(?:%|[a-zA-Z])?\b"


def _split_sentences_safe(text: str) -> List[str]:
    protected: List[Tuple[str, str]] = []
    t, _ = _protect_patterns(text, _URL, protected, "URL")
    t, _ = _protect_patterns(t, _NUMBER, protected, "NUM")
    t, _ = _protect_patterns(t, _ABBREV, protected, "ABB")

    # spaCy first
    if _NLP is not None:
        try:
            doc = _NLP(t)
            sents = [s.text.strip() for s in doc.sents if s.text.strip()]
            if sents:
                return [_unprotect(s, protected) for s in sents]
        except Exception:
            pass

    # NLTK second
    if _nltk_sent_tokenize is not None:
        try:
            sents = [s.strip() for s in _nltk_sent_tokenize(t) if s.strip()]
            if sents:
                return [_unprotect(s, protected) for s in sents]
        except Exception:
            pass

    # Regex fallback
    parts = re.split(r"([.!?]+)(?=\s+|\Z)", t)
    sents, cur = [], ""
    for part in parts:
        if re.fullmatch(r"[.!?]+", part or ""):
            cur += part
            if cur.strip():
                sents.append(cur.strip())
            cur = ""
        else:
            cur = (cur + " " + part) if cur else part
    if cur.strip():
        sents.append(cur.strip())
    return [_unprotect(s, protected) for s in sents if len(s.strip()) >= 2]


def _unprotect(s: str, protected: List[Tuple[str, str]]) -> str:
    for original, placeholder in protected:
        s = s.replace(placeholder, original)
    return s


def _protect_patterns(
    text: str, pattern: str, protected_items: List[Tuple[str, str]], prefix: str
) -> Tuple[str, List[Tuple[str, str]]]:
    matches = list(re.finditer(pattern, text))
    replacements: List[Tuple[str, str]] = []
    for i, m in enumerate(reversed(matches)):
        original = m.group(0)
        # Use bracketed placeholders so they are easy to strip later: ⟦PREFIX:n⟧
        placeholder = f"\u27e6{prefix}:{len(protected_items) + len(replacements)}\u27e7"
        text = text[: m.start()] + placeholder + text[m.end() :]
        replacements.append((original, placeholder))
        protected_items.append((original, placeholder))
    return text, replacements


def _right_token_window(s: str, approx_chars: int) -> str:
    if not s:
        return ""
    toks = s.split()
    acc, total = [], 0
    for tok in reversed(toks):
        add = len(tok) + (1 if acc else 0)
        if acc and total + add > approx_chars:
            break
        acc.append(tok)
        total += add
    return " ".join(reversed(acc))


def _split_long_sentence(sentence: str, max_chars: int) -> List[str]:
    if len(sentence) <= max_chars:
        return [sentence]
    boundaries = [
        r";\s+",
        r":\s+",
        r",\s+",
        r"\s+and\s+",
        r"\s+but\s+",
        r"\s+or\s+",
        r"\s+",
    ]
    for pat in boundaries:
        parts = re.split(f"({pat})", sentence)
        if len(parts) > 1:
            chunks, cur = [], ""
            for part in parts:
                if len(cur + part) <= max_chars:
                    cur += part
                else:
                    if cur.strip():
                        chunks.append(cur.strip())
                    cur = part
            if cur.strip():
                chunks.append(cur.strip())
            if len(chunks) > 1:
                return [c for c in chunks if c]
    return [
        sentence[i : i + max_chars].rstrip() for i in range(0, len(sentence), max_chars)
    ]

def chunk_markdown(
    text: str,
    min_chars: int = 400,
    max_chars: int = 800,
    overlap: int = 60,
) -> List[str]:
    """
    Chunk Markdown while preserving paragraph and heading structure.

    - Splits on double newlines (paragraphs)
    - Keeps headings (lines starting with '#') attached to following block
    - Builds chunks by concatenating blocks until max_chars, with token overlap
    - Final sanitize removes only excessive spaces; preserves paragraphs
    """
    if not text or not text.strip():
        return []

    # Light normalization: keep paragraph breaks intact
    t = unicodedata.normalize("NFKC", text)
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = t.replace("\u00ad", "")
    t = re.sub(r"[\u200B-\u200D\uFEFF]", "", t)
    t = t.replace("\u00a0", " ")
    t = re.sub(r"\n{3,}", "\n\n", t)
    # Tidy spaces but do NOT collapse single newlines
    t = re.sub(r"[ \t]+", " ", t)

    # Build blocks split by blank lines
    raw_blocks = t.split("\n\n")
    blocks: List[str] = []
    i = 0
    while i < len(raw_blocks):
        b = raw_blocks[i].strip()
        if not b:
            i += 1
            continue
        # If this block is a heading, attach next non-empty block
        if re.match(r"^\s*#+\s+", b):
            j = i + 1
            while j < len(raw_blocks) and not raw_blocks[j].strip():
                j += 1
            if j < len(raw_blocks) and raw_blocks[j].strip():
                b = b + "\n\n" + raw_blocks[j].strip()
                i = j  # advance to content block index
        blocks.append(b)
        i += 1

    # Assemble chunks from blocks
    chunks: List[str] = []
    buf: List[str] = []
    cur_len = 0
    for b in blocks:
        sep = 2 if buf else 0  # two chars for "\n\n"
        if cur_len + len(b) + sep > max_chars:
            chunk_str = "\n\n".join(buf).strip()
            if chunk_str:
                chunks.append(chunk_str)
            if overlap > 0 and chunks:
                tail = _right_token_window(chunk_str, overlap)
                buf = [tail, b] if tail else [b]
                cur_len = len("\n\n".join(buf))
            else:
                buf = [b]
                cur_len = len(b)
        else:
            if sep:
                buf.append(b)
                cur_len += len(b) + sep
            else:
                buf = [b]
                cur_len = len(b)

    if buf:
        chunk_str = "\n\n".join(buf).strip()
        if chunk_str:
            chunks.append(chunk_str)

    # Merge undersized chunks to reach min_chars when possible
    merged: List[str] = []
    acc = ""
    for ch in chunks:
        if not acc:
            acc = ch
            continue
        if len(acc) < min_chars:
            acc = f"{acc}\n\n{ch}"
        else:
            merged.append(acc)
            acc = ch
    if acc:
        merged.append(acc)

    # Final tidy while preserving paragraphs
    return [sanitize_for_db(ch, keep_paragraphs=True) for ch in merged]