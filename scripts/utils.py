"""
Helper utilities for document ingestion pipeline.

This module provides utility functions for:
- Date parsing with precision handling
- String slugification
- File path utilities
"""

import re, unicodedata
from typing import Dict, Any, Optional


def parse_simple_date(raw: str) -> Dict[str, Any]:
    """
    Parse simple date string into structured format for Sprint-1.

    Supports formats:
    - "YYYY-MM" -> month precision
    - "YYYY" -> year precision
    - Empty/invalid -> unknown precision
    """
    raw = (raw or "").strip()

    m_ym = re.fullmatch(r"(\d{4})-(\d{2})", raw)
    if m_ym:
        year, month = map(int, m_ym.groups())
        if 1 <= month <= 12:
            return {"year": year, "month": month, "precision": "month", "raw": raw}

    m_y = re.fullmatch(r"(\d{4})", raw)
    if m_y:
        year = int(m_y.group(1))
        return {"year": year, "month": None, "precision": "year", "raw": raw}

    return {
        "year": None,
        "month": None,
        "precision": "unknown",
        "raw": raw if raw else None,
    }


def slugify(text: str, max_length: int = 50) -> str:
    """Convert text to URL-safe slug format."""
    if not text:
        return ""
    slug = re.sub(r"[^\w\s-]", "", text.lower())
    slug = re.sub(r"[-\s]+", "-", slug)
    return slug.strip("-")[:max_length]


def normalize_db_url(url: str) -> str:
    """Normalize a Postgres connection URL for psycopg."""
    if not url:
        raise ValueError("DB URL is required")
    if url.startswith("postgresql+psycopg://"):
        return url.replace("postgresql+psycopg://", "postgresql://", 1)
    if url.startswith("postgresql+psycopg2://"):
        return url.replace("postgresql+psycopg2://", "postgresql://", 1)
    return url


def validate_file_path(
    file_path, allowed_extensions=(".pdf", ".html", ".htm", ".txt", ".md", ".markdown")
):
    """Validate file path and extension. Accepts str or Path."""
    if not file_path:
        return False
    path_str = str(file_path)
    return any(path_str.lower().endswith(ext) for ext in allowed_extensions)


def safe_filename(filename: str) -> str:
    """Generate safe filename by removing problematic characters."""
    if not filename:
        return "untitled"
    safe_name = re.sub(r'[<>:"/\\|?*]', "_", filename)
    safe_name = re.sub(r"\s+", "_", safe_name)
    return safe_name[:100]


def normalize_source_type(source_type: Optional[str]) -> str:
    """Normalize and validate source_type."""
    if not source_type:
        return "national"
    stype = str(source_type).strip().lower()
    return stype if stype in {"hospital", "national", "state"} else "national"


def normalize_source_name(name: str) -> str:
    """Normalize source_name with a fallback."""
    if not name or not name.strip():
        return "unknown_source"
    return name.strip()


def normalize(text: str) -> str:
    """Normalize user text for reliable moderation checks."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = text.lower()
    text = "".join(ch for ch in text if ch.isprintable())
    text = re.sub(r"([!?.,])\1+", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text
