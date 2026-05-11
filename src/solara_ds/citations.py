from __future__ import annotations
from typing import Optional, Any, Dict, Iterable, List, Tuple
import calendar
from datetime import date
import json
from pathlib import Path

__all__ = ["format_date", "format_citation", "format_citations"]

# ---------------------------
# Lightweight HTML-first resolution
# ---------------------------

_METADATA_PATH = Path("data/resources_metadata.json")
_META_INDEX_LOADED = False
_META_BY_DOCID: Dict[str, Dict[str, Any]] = {}
_HTML_URLS_BY_TITLE: Dict[str, List[str]] = {}  # normalized_title -> [html_urls]

def _normalize_title(t: str) -> str:
    return " ".join((t or "").strip().lower().split())

def _is_http(u: Any) -> bool:
    return isinstance(u, str) and (u.startswith("http://") or u.startswith("https://"))

def _is_pdf(u: Any) -> bool:
    if not isinstance(u, str):
        return False
    # strip query/fragment when checking extension
    base = u.split("#", 1)[0].split("?", 1)[0]
    return base.lower().endswith(".pdf")

def _load_meta_index_once() -> None:
    """Populate quick lookup structures from resources_metadata.json (if present)."""
    global _META_INDEX_LOADED, _META_BY_DOCID, _HTML_URLS_BY_TITLE
    if _META_INDEX_LOADED:
        return
    _META_INDEX_LOADED = True

    if not _METADATA_PATH.exists():
        _META_BY_DOCID = {}
        _HTML_URLS_BY_TITLE = {}
        return

    try:
        data = json.loads(_METADATA_PATH.read_text(encoding="utf-8"))
    except Exception:
        _META_BY_DOCID = {}
        _HTML_URLS_BY_TITLE = {}
        return

    by_docid: Dict[str, Dict[str, Any]] = {}
    by_title: Dict[str, List[str]] = {}

    for row in data:
        try:
            did = (row.get("doc_id") or "").strip()
            if did:
                by_docid[did] = row
            url = row.get("url") or ""
            title = _normalize_title(row.get("title") or "")
            if title and _is_http(url) and not _is_pdf(url):
                by_title.setdefault(title, []).append(url)
        except Exception:
            continue

    _META_BY_DOCID = by_docid
    _HTML_URLS_BY_TITLE = by_title

def _preferred_citation_url(doc: Dict[str, Any]) -> Optional[str]:
    """
    HTML-first selection:
      1) If doc.url is HTML → keep it
      2) If doc.url is PDF → try to swap to HTML using metadata:
         a) exact doc_id match with HTML url
         b) title match (case-insensitive) with any HTML url
      3) If url is local://… → try metadata by doc_id/title; else omit URL
      4) Else return original (if http), or None
    """
    _load_meta_index_once()

    url = doc.get("url") or ""
    doc_id = (doc.get("doc_id") or doc.get("id") or "").strip()
    title_norm = _normalize_title(doc.get("title") or "")

    # 1) Already an HTTP HTML → accept
    if _is_http(url) and not _is_pdf(url):
        return url

    # 2) If it's a PDF, look for an HTML alternative in metadata
    if _is_pdf(url):
        # 2a) exact doc_id → prefer HTML if present there
        if doc_id:
            meta = _META_BY_DOCID.get(doc_id)
            if meta:
                mu = meta.get("url")
                if _is_http(mu) and not _is_pdf(mu):
                    return mu
        # 2b) title-level HTML candidate(s)
        if title_norm:
            candidates = _HTML_URLS_BY_TITLE.get(title_norm) or []
            if candidates:
                return candidates[0]  # first HTML candidate

        # otherwise keep the PDF (no HTML known)
        return url if _is_http(url) else None

    # 3) local://… → attempt to surface a public HTML from metadata
    if isinstance(url, str) and url.startswith("local://"):
        if doc_id:
            meta = _META_BY_DOCID.get(doc_id)
            if meta:
                mu = meta.get("url")
                if _is_http(mu):
                    return mu if not _is_pdf(mu) else mu  # prefer HTML, but allow PDF if that's all
        if title_norm:
            candidates = _HTML_URLS_BY_TITLE.get(title_norm) or []
            if candidates:
                return candidates[0]
        return None

    # 4) Fallback: return original if it's an HTTP url
    return url if _is_http(url) else None

# ---------------------------
# Helpers
# ---------------------------

def _coalesce(d: Dict[str, Any], keys: Iterable[str]) -> Optional[Any]:
    for k in keys:
        v = d.get(k)
        if v not in (None, "", "null"):
            return v
    return None

def format_date(y, m, precision):
    """Format date based on precision rules, safe fallback for invalid values."""
    if not y:
        return "n.d."
    if precision == "year":
        return str(y)
    if precision == "month":
        # Ensure valid month
        if not m or m < 1 or m > 12:
            return str(y)
        return f"{calendar.month_abbr[m]} {y}"
    return "n.d."

def _parse_date_fields(doc: Dict[str, Any]) -> Tuple[Optional[int], Optional[int], Optional[int], str]:
    y = _coalesce(doc, ("source_year", "year"))
    m = _coalesce(doc, ("source_month", "month"))
    d = _coalesce(doc, ("source_day", "day"))
    precision = str(_coalesce(doc, ("source_date_precision", "precision")) or "unknown").lower()
    return (int(y) if y else None,
            int(m) if m else None,
            int(d) if d else None,
            precision)

# ---------------------------
# Public API
# ---------------------------

def format_citation(doc, chunk):
    """Build formatted citation string (title + link on new line), preferring HTML links."""
    # Try multiple title sources for better alignment
    title = (_coalesce(doc, ("title", "source_title", "name")) or "Untitled").strip()
    if title == "Untitled" or not title:
        # Try to extract from chunk metadata as fallback
        chunk_meta = chunk if isinstance(chunk, dict) else {}
        title = chunk_meta.get("title") or title
    
    # Try multiple source name fields for better hospital source identification
    source = _coalesce(doc, ("source_name", "hospital_name", "tenant_name", "source")) or "Unknown Source"
    source = str(source).strip()
    
    # For hospital sources, try to get the hospital/tenant name more explicitly
    if doc.get("source_type") == "hospital":
        # Prefer tenant_name or hospital_name if available
        hospital_name = _coalesce(doc, ("tenant_name", "hospital_name", "hospital_id"))
        if hospital_name:
            source = str(hospital_name).strip()
    
    year = doc.get("source_year")
    month = doc.get("source_month")
    precision = doc.get("source_date_precision", "unknown")

    # Date - try to get from multiple sources
    if not year:
        year = _coalesce(doc, ("year", "source_year", "last_updated_year"))
    if not month:
        month = _coalesce(doc, ("month", "source_month", "last_updated_month"))
    if precision == "unknown":
        precision = str(_coalesce(doc, ("source_date_precision", "date_precision")) or "unknown").lower()

    # Date
    date_str = format_date(year, month, precision)

    # Core citation text
    citation = f"{title} ({source}, {date_str})"
    if date_str == "n.d.":
        today = date.today().strftime("%d %b %Y")
        citation += f"; accessed {today}"

    # URL (HTML-first)
    final_url = _preferred_citation_url(doc)
    if final_url:
        citation += f"\n{final_url}"

    return citation

def format_citations(pairs: Iterable[Tuple[Dict[str, Any], Dict[str, Any]]], 
                     hide_hospital_citations: bool = False) -> List[str]:
    """
    Deduplicate and format list of citations.
    Input: [(doc_row, chunk_row), ...]
    If hide_hospital_citations=True, filter out hospital citations for hospital-specific queries.
    """
    seen, out = set(), []
    for doc, chunk in pairs:
        # Skip hospital citations if requested
        if hide_hospital_citations and doc.get("source_type") == "hospital":
            continue
            
        c = format_citation(doc, chunk)
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out

class CitationValidator:
    def __init__(self, threshold: float = 0.85, metadata_path: str = "data/resources_metadata.json"):
        self.threshold = threshold
        meta_path = Path(metadata_path)
        if meta_path.exists():
            with meta_path.open(encoding="utf-8") as f:
                self.metadata = {d["doc_id"]: d for d in json.load(f)}
        else:
            self.metadata = {}

    def validate_citation(self, citation: str, source_id: str) -> bool:
        """
        Validate citation against metadata instead of raw chunk text.
        """
        doc = self.metadata.get(source_id)
        if not doc:
            return False

        # Build expected citation string from metadata
        expected = doc.get("title", "Untitled")
        source = doc.get("source_name", "Unknown Source")
        year = doc.get("source_year")
        month = doc.get("source_month")
        precision = doc.get("source_date_precision", "unknown")

        # Format expected date (keep existing behavior here for fuzzy-compatibility)
        if year:
            if precision == "month" and month:
                expected_date = f"{month}/{year}"
            else:
                expected_date = str(year)
        else:
            expected_date = "n.d."

        expected_citation = f"{expected} ({source}, {expected_date})"
        return self._fuzzy_match(citation, expected_citation)

    def _fuzzy_match(self, a: str, b: str) -> bool:
        from difflib import SequenceMatcher
        score = SequenceMatcher(None, a.lower(), b.lower()).ratio()
        return score >= self.threshold