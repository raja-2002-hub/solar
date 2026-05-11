"""
Extended ingestion script (merged):
- Reads resources from Excel (path or data/<file>.xlsx)
- Robust download with retries + content-type/magic sniff to route into data/pdfs|html|text
- Extracts metadata for Markdown files under data/markdown
- Detects source_type among {'hospital','state','national'} using source_mapping
- Deduplicates entries before saving to data/resources_metadata.json
- Auto-installs required Python dependencies if missing
"""
import sys, subprocess, importlib

def ensure_package(pkg_name: str, import_name: str = None):
    """Ensure a Python package is installed inside the container."""
    try:
        importlib.import_module(import_name or pkg_name)
    except ImportError:
        print(f"📦 Installing missing package: {pkg_name}")
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg_name])
        importlib.import_module(import_name or pkg_name)

# install before use
for pkg in [
    ("pandas", None),
    ("openpyxl", None),          
    ("requests", None),
    ("python-frontmatter", "frontmatter"),
    ("pyyaml", "yaml"),
]:
    ensure_package(pkg[0], pkg[1])


import sys
import subprocess
import importlib
import re
import json
import requests
import pandas as pd
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime

from requests.adapters import HTTPAdapter  # type: ignore
try:
    from urllib3.util.retry import Retry  # type: ignore
except Exception:
    Retry = None  # degrade gracefully if urllib3 shim differs

import frontmatter

# Optional content-type "magic" sniff from DS-413 (degrade gracefully if missing)
try:
    from src.solara_ds.mime import sniff_ext_from_bytes as _sniff_ext_from_bytes  # type: ignore
except Exception:
    _sniff_ext_from_bytes = lambda data: None  # noqa: E731

from src.solara_ds.utils.source_mapping import detect_source_type

# ---- 2️⃣ Base paths ----
BASE_DIR = Path(__file__).resolve().parents[1] / "data"
PDF_DIR = BASE_DIR / "pdfs"
HTML_DIR = BASE_DIR / "html"
TEXT_DIR = BASE_DIR / "text"
MARKDOWN_DIR = BASE_DIR / "markdown"

for d in [PDF_DIR, HTML_DIR, TEXT_DIR, MARKDOWN_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# ---- 3️⃣ Helpers ----
def slugify(value: str) -> str:
    value = str(value).lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-")

def detect_date_precision(date_str: str):
    if not isinstance(date_str, str):
        return None, None, "unknown"
    date_str = date_str.strip()
    if not date_str or date_str.lower() in {"not specified", "n/a", "-"}:
        return None, None, "unknown"
    try:
        if re.match(r"^\d{1,2}/\d{1,2}/\d{4}$", date_str):
            d = datetime.strptime(date_str, "%d/%m/%Y")
            return d.year, d.month, "month"
        if re.match(r"^\d{1,2}/\d{4}$", date_str):
            d = datetime.strptime(date_str, "%m/%Y")
            return d.year, d.month, "month"
        if re.match(r"^\d{4}$", date_str):
            return int(date_str), None, "year"
    except Exception as e:
        print(f"⚠️ Could not parse date '{date_str}': {e}")
    return None, None, "unknown"

# --- robust HTTP session with retries (DS-413) ---
def _build_session() -> requests.Session:
    s = requests.Session()
    if Retry is not None:
        retry = Retry(
            total=3,
            backoff_factor=0.8,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "HEAD", "OPTIONS"],
            raise_on_status=False,
        )
        s.mount("http://", HTTPAdapter(max_retries=retry))
        s.mount("https://", HTTPAdapter(max_retries=retry))
    return s

HTTP = _build_session()

_BASE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/pdf,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en,th;q=0.8",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

_CT2EXT = {
    "application/pdf": ".pdf",
    "application/x-pdf": ".pdf",
    "application/octet-stream": None,  # decide by magic
    "text/html": ".html",
    "application/xhtml+xml": ".html",
    "text/plain": ".txt",
    "text/markdown": ".md",
}
_ALLOWED = {".pdf", ".html", ".htm", ".txt", ".md", ".markdown"}

def _origin_for(url: str) -> str:
    u = urlparse(url)
    return f"{u.scheme}://{u.hostname}" if u.scheme and u.hostname else url

def _decide_ext(url: str, content_type: str, data: bytes) -> str:
    # 1) magic sniff (optional)
    sniffed = _sniff_ext_from_bytes(data)
    if sniffed:
        return sniffed
    # 2) content-type
    ct = (content_type or "").split(";")[0].strip().lower()
    ext = _CT2EXT.get(ct)
    if ext:
        return ext
    # 3) url suffix
    url_ext = Path(urlparse(url).path).suffix.lower()
    if url_ext in _ALLOWED:
        return url_ext
    # 4) default
    return ".html"

def _resolve_excel_path(p: str | Path) -> Path:
    cand = Path(p)
    if cand.exists():
        return cand
    if not cand.is_absolute():
        alt = BASE_DIR / cand.name
        if alt.exists():
            return alt
    raise FileNotFoundError(f"Excel not found at '{p}'. Tried '{cand}' and '{BASE_DIR / cand.name}'.")

def download_file(url: str, slug: str) -> Path:
    """
    Robust download (DS-413) + current routing:
    - Uses referer/origin
    - Retries on 403 with direct referer
    - Routes into pdfs/html/text based on content-type/magic/url
    """
    headers = dict(_BASE_HEADERS)
    headers["Referer"] = _origin_for(url)

    r = HTTP.get(url, headers=headers, timeout=25, allow_redirects=True)
    if r.status_code == 403:
        alt_headers = dict(headers)
        alt_headers["Referer"] = url
        r = HTTP.get(url, headers=alt_headers, timeout=25, allow_redirects=True)

    if r.status_code >= 400:
        r.raise_for_status()

    data = r.content
    ext = _decide_ext(url, r.headers.get("Content-Type", ""), data)

    if ext == ".pdf":
        out_dir = PDF_DIR
    elif ext in {".html", ".htm"}:
        out_dir = HTML_DIR
    else:
        out_dir = TEXT_DIR

    out_path = (out_dir / slug).with_suffix(ext)
    out_path.write_bytes(data)
    ct_disp = (r.headers.get("Content-Type") or "").split(";")[0].lower()
    print(f"✅ Downloaded {url} → {out_path} [{ct_disp}{' + magic' if _sniff_ext_from_bytes(data) else ''}]")
    return out_path

def _dedupe_metadata(entries):
    """Remove duplicate metadata entries (by title + url)."""
    seen = set()
    out = []
    for m in entries:
        key = (m["title"].strip().lower(), (m.get("url") or "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(m)
    print(f"🧹 Deduplicated metadata: {len(entries)} → {len(out)}")
    return out

# ---- 4️⃣ Main logic ----
def process_excel(excel_path: str):
    try:
        excel_resolved = _resolve_excel_path(excel_path)
    except Exception:
        # fall back to original path if resolver fails
        excel_resolved = Path(excel_path)
    print(f"📘 Processing Excel file: {excel_resolved}")
    df = pd.read_excel(excel_resolved)
    all_metadata = []

    # ------- (1) Excel-sourced resources -------
    for _, row in df.iterrows():
        title = str(row.get("Title", "")).strip()
        url = row.get("URL", None)
        source = str(row.get("Source", "")).strip()
        use_flag = str(row.get("Use?", "")).strip().lower()

        if not title or not url or not source or use_flag != "y":
                continue
        if not isinstance(url, str) or not url.startswith("http"):
                continue

        slug = slugify(title)

        # robust download (keeps your behavior; just smarter routing)
        try:
            _ = download_file(url, slug)
        except Exception as e:
            print(f"⚠️ Skip (download error) {url}: {e}")
            continue

        # --- Date extraction ---
        last_val = None
        for key in row.keys():
            if str(key).strip().lower().startswith("last updated"):
                last_val = row.get(key)
                break

        year = month = None
        precision = "unknown"
        raw_date = ""
        if pd.notna(last_val):
            raw_date = str(last_val).strip()
            if hasattr(last_val, "year"):
                year, month = int(last_val.year), int(last_val.month)
                precision = "month"
            else:
                y, m, p = detect_date_precision(str(last_val))
                year, month, precision = y, m, p

        # --- Source type detection (3-class only) ---
        stype = detect_source_type(url=url, source_name=source, text_snippet=None)

        metadata = {
            "doc_id": slug,
            "title": title,
            "source_name": source,
            "url": url,
            "source_type": stype,
            "source_year": year,
            "source_month": month,
            "source_date_precision": precision,
            "source_date_raw": raw_date,
        }
        all_metadata.append(metadata)

    # ------- (2) Markdown files under data/markdown -------
    for md_path in MARKDOWN_DIR.glob("*.md"):
        try:
            post = frontmatter.load(md_path)
            title = (post.get("title") or md_path.stem).strip()
            url = ""
            src_name = post.get("source") or post.get("Source") or "Solara Internal"
            sources = post.get("sources")
            if isinstance(sources, list) and sources:
                u = sources[0].get("url") or sources[0].get("href") or ""
                if isinstance(u, str):
                    url = u.strip()

            snippet = (post.content or "")[:800]
            stype = detect_source_type(url=url or None, source_name=str(src_name), text_snippet=snippet)

            metadata = {
                "doc_id": slugify(title),
                "title": title,
                "source_name": str(src_name),
                "url": url or f"local://{md_path.name}",
                "source_type": stype,
                "source_year": datetime.now().year,
                "source_month": datetime.now().month,
                "source_date_precision": "month",
                "source_date_raw": str(datetime.now().date()),
            }
            print(f"✅ Parsed markdown {md_path.name}")
            all_metadata.append(metadata)
        except Exception as e:
            print(f"⚠️ Failed to parse markdown {md_path.name}: {e}")

    # ------- (3) Deduplicate + save -------
    deduped = _dedupe_metadata(all_metadata)
    meta_path = BASE_DIR / "resources_metadata.json"
    meta_path.write_text(json.dumps(deduped, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"📄 Saved {len(deduped)} metadata entries → {meta_path}")

# ---- 5️⃣ Entry point ----
if __name__ == "__main__":
    if len(sys.argv) > 1:
        excel_path = sys.argv[1]
    else:
        # keep your default; resolver will also try data/<name>
        excel_path = "data/Cancer_Resource_Library_v1.1.xlsx"
    process_excel(excel_path)
